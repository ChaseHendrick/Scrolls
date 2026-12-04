"""Tests for kit.simpaint: weight pins, condition inputs, z coherence, and the painting flow with a stand-in
synthetic_slices package (no network, no weights). The stand-in tests need torch and skip without it."""

import hashlib
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

try:
    import numpy as np
except ImportError:          # pragma: no cover - the stdlib-only CI job has no numpy
    raise unittest.SkipTest("needs numpy")

from kit import simpaint

try:
    import torch
except ImportError:          # pragma: no cover - depends on the machine
    torch = None


class TestPins(unittest.TestCase):
    def test_pins_are_full_hashes(self):
        self.assertEqual(len(simpaint.PIN_COMMIT), 40)
        int(simpaint.PIN_COMMIT, 16)
        self.assertIn(simpaint.GENERATOR, simpaint.WEIGHTS)
        for h in simpaint.WEIGHTS.values():
            self.assertEqual(len(h), 64)
            int(h, 16)

    def test_unpinned_name_refused(self):
        with self.assertRaises(simpaint.PaintError):
            simpaint.weight("not-pinned.safetensors")

    def test_hash_mismatch_refused_and_match_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "w.safetensors")
            with open(path, "wb") as f:
                f.write(b"not the pinned weights")
            fake = types.ModuleType("huggingface_hub")
            fake.hf_hub_download = lambda repo, name: path
            with mock.patch.dict(sys.modules, {"huggingface_hub": fake}):
                with self.assertRaisesRegex(simpaint.PaintError, "differs from the pin"):
                    simpaint.weight(simpaint.GENERATOR)
                good = hashlib.sha256(b"not the pinned weights").hexdigest()
                with mock.patch.dict(simpaint.WEIGHTS, {simpaint.GENERATOR: good}):
                    self.assertEqual(simpaint.weight(simpaint.GENERATOR), path)

    def test_missing_package_refused(self):
        with mock.patch.dict(sys.modules, {"synthetic_slices": None}):
            with self.assertRaisesRegex(simpaint.PaintError, "pip install --no-deps"):
                simpaint.package()


class TestCondition(unittest.TestCase):
    def test_lines_and_quarter_pixel_distance(self):
        ln = np.zeros((16, 16), np.uint8)
        ln[8] = 1
        l, d = simpaint.condition_arrays(ln)
        self.assertEqual(l.dtype, np.uint8)
        self.assertEqual(d.dtype, np.float32)
        self.assertEqual(int(l.sum()), 16)
        self.assertTrue(np.all(d[8] == 0))
        self.assertAlmostEqual(float(d[0, 0]), 8.0)
        self.assertTrue(np.all((d * 4) == np.round(d * 4)))

    def test_coherence(self):
        rng = np.random.default_rng(0)
        same = np.repeat(rng.integers(0, 255, (1, 32, 32)), 4, axis=0).astype(np.uint8)
        self.assertAlmostEqual(simpaint.coherence(same), 1.0)
        noise = rng.integers(0, 255, (6, 32, 32)).astype(np.uint8)
        self.assertLess(abs(simpaint.coherence(noise)), 0.3)
        self.assertTrue(np.isnan(simpaint.coherence(same[:1])))


def _fake_package(calls):
    """A stand-in for synthetic_slices with its call signatures: the sample is the starting noise plus the lines."""
    S = types.ModuleType("synthetic_slices")
    S.STYLES = ["style_0", "style_1", "style_2", "Paris4"]
    S.NS = len(S.STYLES)
    S.load = lambda path, dev: "net"
    S.pick_dtype = lambda dev: torch.float32
    S.condition = lambda L, D: (L, D)

    def sample(net, cond, styles, H, W, gen, device, dt, steps, churn, guidance):
        calls.append({"styles": styles.tolist(), "guidance": guidance, "churn": churn, "steps": steps})
        L, _ = cond
        noise = torch.rand((L.shape[0], 1, H, W), generator=gen)
        return noise * 0.5 + L[:, None].float() * 0.5

    S.sample = sample
    S.to_uint8 = lambda x: (x.clamp(0, 1) * 255).round().to(torch.uint8)
    v3 = types.ModuleType("synthetic_slices.v3")
    v3.RECIPE_S5 = "s5"
    v3.paint_after = lambda img, lay, seed, j, recipe: (img, {})
    S.v3 = v3
    return S, v3


@unittest.skipIf(torch is None, "needs torch")
class TestPaintFlow(unittest.TestCase):
    def setUp(self):
        self.calls = []
        S, v3 = _fake_package(self.calls)
        self.mods = mock.patch.dict(sys.modules, {"synthetic_slices": S, "synthetic_slices.v3": v3})
        self.mods.start()
        self.w = mock.patch.object(simpaint, "weight", lambda name: "/nonexistent")
        self.w.start()

    def tearDown(self):
        self.w.stop()
        self.mods.stop()

    def _shard(self, n=12):
        rng = np.random.default_rng(1)
        lines = (rng.random((n, 32, 32)) < 0.05).astype(np.uint8)
        return {"image": np.full((n, 32, 32), 7, np.uint8), "lines": lines,
                "guidance": np.array([1.0, 1.6] * (n // 2), np.float32), "crushed": np.zeros(n, np.uint8),
                "crack": np.zeros((n, 32, 32), np.uint8), "air": np.zeros((n, 32, 32), bool)}

    def test_shard_keeps_physics_never_paris4_and_credits(self):
        sh = self._shard()
        out = simpaint.paint_shard(sh, seed=4, device="cpu", steps=3, batch=4, progress=None)
        self.assertTrue(np.all(out["image_phys"] == 7))
        self.assertEqual(out["image"].shape, sh["lines"].shape)
        self.assertEqual(out["image"].dtype, np.uint8)
        self.assertNotIn(3, out["style"].tolist())                 # index of Paris4
        self.assertIn("CC BY-NC 4.0", str(out["credit"]))
        self.assertEqual(sorted({c["guidance"] for c in self.calls}), [1.0, _f32(1.6)])
        self.assertTrue(all(c["steps"] == 3 and c["churn"] == 30.0 for c in self.calls))
        self.assertTrue(all(len(c["styles"]) <= 4 for c in self.calls))
        self.assertFalse(np.shares_memory(out["image"], sh["image"]))

    def test_shard_is_seeded(self):
        a = simpaint.paint_shard(self._shard(), seed=4, device="cpu", progress=None)
        b = simpaint.paint_shard(self._shard(), seed=4, device="cpu", progress=None)
        c = simpaint.paint_shard(self._shard(), seed=5, device="cpu", progress=None)
        self.assertTrue(np.array_equal(a["image"], b["image"]))
        self.assertFalse(np.array_equal(a["image"], c["image"]))

    def test_unknown_style(self):
        out = simpaint.paint_shard(self._shard(4), device="cpu", style="unknown", progress=None)
        self.assertTrue(np.all(out["style"] == 4))                 # NS, the no-style id

    def test_volume_same_noise_every_slice(self):
        ln = np.zeros((5, 32, 32), np.uint8)
        ln[:, 10] = 1
        vol = simpaint.paint_volume(ln, seed=2, device="cpu", steps=2, progress=None)
        self.assertEqual(vol.shape, (5, 32, 32))
        self.assertAlmostEqual(simpaint.coherence(vol), 1.0)
        self.assertTrue(all(c["churn"] == 0.0 for c in self.calls))
        self.assertTrue(all(c["styles"][0] != 3 for c in self.calls))

    def test_cli_tiles_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            inp, out = os.path.join(d, "t.npz"), os.path.join(d, "tp.npz")
            np.savez_compressed(inp, **self._shard(4))
            with mock.patch("builtins.print"):
                self.assertEqual(simpaint.main(["tiles", inp, out, "--device", "cpu", "--steps", "2"]), 0)
            got = np.load(out)
            self.assertIn("image_phys", got.files)
            self.assertIn("credit", got.files)


def _f32(x):
    """The float32 value a guidance of X reads back as."""
    return float(np.float32(x))


class TestCli(unittest.TestCase):
    def test_check_without_package_exits_2(self):
        with mock.patch.dict(sys.modules, {"synthetic_slices": None}), mock.patch("sys.stderr"):
            self.assertEqual(simpaint.main(["check"]), 2)


if __name__ == "__main__":
    unittest.main()
