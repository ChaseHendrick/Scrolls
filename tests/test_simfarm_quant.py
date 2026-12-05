"""kit.simfarm storage quantization (spec `quant`): every stored float is within its stated worst-case error of the
rendered value, integer arrays round trip exactly, the loader reads values back (raw=True the stored ones), zarr v3
sharding writes and verifies, and estimate reports the bytes saved."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    import zarr  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

INK = {"ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3, "ink_letter": 14.0, "ink_line": 20.0, "ink_col": 200.0,
       "ink_gap": 40.0, "ink_margin": 4.0}
SPEC = {"name": "q", "kind": "patches", "items": 2, "seed": 9, "format": "zarr",
        "set": dict({"shape": [48, 176, 176]}, **INK), "vary": {"pitch": {"uniform": [12, 16]}},
        "patch": {"size": 24, "per_item": 2, "truth": ["contact", "uvw", "turn", "kolle"]}}
QUANT = {"u": {"int32": 0.01}, "v": "float16", "w": {"int16": 0.01}, "turn": {"int16": 0.001}, "wind": "float16",
         "labels": "smallest", "contact": "smallest", "kolle": "smallest", "ink": "bitpack",
         "zarr": {"shard": True, "codec": "zstd", "level": 3, "bitshuffle": True}}


@unittest.skipUnless(HAVE, "needs numpy, scipy and zarr")
class QuantTest(unittest.TestCase):
    def test_bounds_round_trips_and_refusals(self):
        rng = np.random.default_rng(0)
        x = rng.normal(0, 50, (4, 9, 13)).astype(np.float32)
        x[0, 0, :3] = np.nan
        x[1, 1, 1] = 1e6                                         # beyond int16 at this step: clipped and counted
        q, info = sf.quantize({"x": x}, {"x": {"int16": 0.05}})
        self.assertEqual(q["x"].dtype, np.int16)
        self.assertEqual(info["x"]["clipped"], 1)
        y = sf.dequantize("x", q["x"], info)
        ok = np.isfinite(x) & (np.abs(x) < 1000)
        self.assertLessEqual(float(np.abs(y[ok] - x[ok]).max()), 0.025 + 1e-5)
        self.assertTrue(np.isnan(y[~np.isfinite(x)]).all())
        h, info = sf.quantize({"x": x}, {"x": "float16"})
        y = sf.dequantize("x", h["x"], info)
        m = np.isfinite(x) & (np.abs(x) > 1e-3) & (np.abs(x) < 6e4)
        self.assertLessEqual(float((np.abs(y[m] - x[m]) / np.abs(x[m])).max()), 2.0 ** -11)
        b = (rng.random((3, 5, 13)) < 0.3).astype(np.uint8)
        p, info = sf.quantize({"b": b}, {"b": "bitpack"})
        self.assertEqual(p["b"].shape, (3, 5, 2))
        np.testing.assert_array_equal(sf.dequantize("b", p["b"], info), b)
        lab = rng.integers(0, 300, (3, 4, 4)).astype(np.uint16)
        p, info = sf.quantize({"l": lab}, {"l": "smallest"})
        self.assertEqual(p["l"].dtype, np.uint16)
        np.testing.assert_array_equal(sf.dequantize("l", p["l"], info), lab)
        p, _ = sf.quantize({"l": (lab % 200).astype(np.uint16)}, {"l": "smallest"})
        self.assertEqual(p["l"].dtype, np.uint8)
        for arr, how in ((lab, {"int16": 0.1}), (x, "smallest"), (lab, "bitpack"), (lab, "float16")):
            with self.assertRaises(sf.FarmError):
                sf.quantize({"a": arr}, {"a": how})
        for bad in ({"u": {"int8": 1}}, {"u": {"int16": 0}}, {"u": "int16"}, {"zarr": {"chunks": 1}},
                    {"zarr": {"codec": "lzma"}}):
            with self.assertRaises(sf.FarmError):
                sf.load_spec(dict(SPEC, quant=bad))
        with self.assertRaises(sf.FarmError):
            sf.load_spec(dict(SPEC, format="npz", quant={"zarr": {"shard": True}}))

    def test_inf_and_float16_range_are_counted(self):
        a = np.array([1.0, np.inf, -np.inf, np.nan, 2.5], np.float32)
        p, info = sf.quantize({"u": a}, {"u": {"int16": 0.5}})
        self.assertEqual(info["u"]["inf_as_nan"], 2)
        back = sf.dequantize("u", p["u"], info)
        self.assertTrue(np.isnan(back[1:4]).all())
        f = np.array([1e-7, 1.0, 1e5, 3.0], np.float32)
        p, info = sf.quantize({"f": f}, {"f": "float16"})
        self.assertEqual((info["f"]["below_normal"], info["f"]["overflow"]), (1, 1))
        self.assertTrue(np.isinf(p["f"][2]))

    def test_dataset_within_bounds_raw_card_and_estimate(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            sf.plan(SPEC, d / "plain")
            sf.plan(dict(SPEC, quant=QUANT), d / "quant")
            for o in ("plain", "quant"):
                self.assertTrue(sf.run(d / o, "0/1", workers=1, progress=None)["complete"])
            self.assertTrue(sf.verify(d / "quant")["ok"])
            a, b, raw = sf.Patches(d / "plain"), sf.Patches(d / "quant"), sf.Patches(d / "quant", raw=True)
            self.assertEqual(len(a), len(b))
            step = {"u": 0.01, "w": 0.01, "turn": 0.001}
            for i in range(len(a)):
                x, y, r = a[i], b[i], raw[i]
                for k in ("ct", "labels", "contact", "kolle", "ink"):
                    np.testing.assert_array_equal(x[k], y[k], err_msg=k)
                    self.assertEqual(x[k].dtype, y[k].dtype, k)
                for k in ("u", "v", "w", "turn", "wind"):
                    f = np.isfinite(x[k])
                    np.testing.assert_array_equal(f, np.isfinite(y[k]), err_msg=k)
                    err = np.abs(y[k][f].astype(np.float64) - x[k][f])
                    if k in step:
                        tol = step[k] / 2 + np.abs(x[k][f]).astype(np.float64) * 2.0 ** -24   # plus float32 rounding
                        self.assertTrue(bool((err <= tol + 1e-12).all()), k)
                    else:
                        rel = err / np.maximum(np.abs(x[k][f]), 1e-6)
                        self.assertLessEqual(float(rel.max(initial=0)), 2.0 ** -11 + 1e-7, k)
                self.assertEqual(r["w"].dtype, np.int16)
                self.assertEqual(r["ink"].shape[-1], (x["ink"].shape[-1] + 7) // 8)
            import zarr
            g = zarr.open_group(str(next((d / "quant" / "shards").glob("*.zarr"))), mode="r")
            self.assertEqual(g.metadata.zarr_format, 3)
            sf.index(d / "quant")
            card = (d / "quant" / "README.md").read_text()
            self.assertIn("## Storage", card)
            self.assertIn("worst-case error 0.005", card)
            self.assertIn("0 values clipped", card)
            plain = sum(f.stat().st_size for f in (d / "plain" / "shards").rglob("*") if f.is_file())
            quant = sum(f.stat().st_size for f in (d / "quant" / "shards").rglob("*") if f.is_file())
            self.assertLess(quant, plain)
            est = sf.estimate(dict(SPEC, items=1, quant=QUANT), workers=1, progress=None)
            self.assertLess(est["bytes_per_item"]["as_spec"], est["bytes_per_item"]["unquantized"])


if __name__ == "__main__":
    unittest.main()
