"""kit.simjit: the numba kernels equal the numpy code bit for bit, FastScroll2 renders the same bytes with them on and
off, and without numba (or with KIT_SIM_JIT=0) everything falls back to numpy."""
import os
import sys
import unittest
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

try:
    import numba  # noqa: F401
    HAVE_NUMBA = True
except ImportError:
    HAVE_NUMBA = False

from kit import simjit

TINY = {"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
        "squash": 0.7, "contact_share": 0.2, "noise": 0.0, "rings": 1.5, "noise_corr": 0.8, "edge": 0.3,
        "phase_mm": 220.0, "db_object": 2000.0, "nps": [1.0, 2.0, 1.5, 1.0, 0.5, 0.3, 0.2], "cupping": 0.3,
        "slab_z": 16, "slab_gain": 0.05, "bias": 0.1}
MORE = {"wave_amp": 1.0, "kolle_every": 500.0, "kolle_len": 120.0, "debris": 0.08, "cracks": 2.0, "ply_var": 0.25,
        "ends": 6.0, "end_len": 40.0, "end_sag": 0.5, "ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3,
        "ink_letter": 14.0, "ink_line": 20.0, "ink_col": 200.0, "ink_gap": 40.0, "ink_margin": 4.0,
        "quant": 1, "quant_dither": 1.0, "quant_probe": 16}
BOX = (8, 40, 20, 140, 20, 140)


class _flag:
    """Set KIT_SIM_JIT for a block and restore it, touching no other variable."""

    def __init__(self, value):
        self.value = value

    def __enter__(self):
        self.old = os.environ.get(simjit.ENV)
        os.environ[simjit.ENV] = self.value

    def __exit__(self, *exc):
        if self.old is None:
            del os.environ[simjit.ENV]
        else:
            os.environ[simjit.ENV] = self.old


class FallbackTest(unittest.TestCase):
    def test_env_turns_it_off(self):
        self.assertFalse(simjit.enabled({"KIT_SIM_JIT": "0"}))
        with _flag("0"):
            self.assertIsNone(simjit.kernels())

    def test_no_numba_means_numpy(self):
        with mock.patch.dict(sys.modules, {"numba": None}):
            self.assertFalse(simjit.available())
            self.assertFalse(simjit.enabled({}))
            self.assertIsNone(simjit.kernels())


@unittest.skipUnless(HAVE and HAVE_NUMBA, "needs numpy, scipy and numba")
class KernelTest(unittest.TestCase):
    def setUp(self):
        with _flag("1"):
            self.k = simjit.kernels()
        self.rng = np.random.default_rng(1)

    def test_bilinear(self):
        from kit import scrollsim2 as s2
        g = self.rng.standard_normal((300, 40))
        fi, fj = self.rng.uniform(-5, 310, 50000), self.rng.uniform(-3, 45, 50000)
        fi[:20] = np.round(fi[:20])
        want = s2._bilerp(np, g, fi, fj)
        self.assertTrue(np.array_equal(self.k["bilerp"](g, fi, fj), want))
        got = self.k["lookup3"](g, 2 * g, g + 1, fi, fj)
        self.assertTrue(np.array_equal(got[0], want))
        self.assertTrue(np.array_equal(got[2], s2._bilerp(np, g + 1, fi, fj)))
        self.assertFalse(np.array_equal(self.k["bilerp"](g, fi + 0.25, fj), want))   # the check can fail

    def test_trilinear_is_map_coordinates(self):
        from scipy import ndimage as nd
        g = self.rng.standard_normal((20, 30, 40))
        co = np.stack([self.rng.uniform(-2, 22, 50000), self.rng.uniform(-2, 32, 50000),
                       self.rng.uniform(-2, 42, 50000)])
        co[:, :100] = np.round(co[:, :100])
        want = nd.map_coordinates(g, co, order=1, mode="nearest")
        self.assertTrue(np.array_equal(self.k["trilinear"](g, co[0].copy(), co[1].copy(), co[2].copy()), want))

    def test_texture_lookup(self):
        a = self.rng.standard_normal((64, 128)).astype(np.float32)
        z, s = self.rng.uniform(-500, 500, 20000), self.rng.uniform(-1e4, 1e4, 20000)
        z[:50] = np.round(z[:50]) + 0.5                                            # ties round to even
        want = a[np.mod(np.rint(z).astype(np.int64), 64), np.mod(np.rint(s).astype(np.int64), 128)]
        self.assertTrue(np.array_equal(self.k["tex_at"](a, z, s), want))

    def test_render_same_bytes_on_and_off(self):
        from kit.scrollfast import FastScroll2
        over = dict(TINY, **MORE)
        outs = {}
        for flag in ("0", "1"):
            with _flag(flag):
                sc = FastScroll2(dict(over))
                self.assertEqual(sc._jit() is not None, flag == "1")
                outs[flag] = sc.scan_block(*BOX, with_ink=True, twin=True)
                outs[flag + "t"] = sc.truth_block(*BOX, kinds=("contact", "uvw", "turn"))
        for a, b in zip(outs["0"], outs["1"]):
            self.assertTrue(np.array_equal(np.asarray(a), np.asarray(b)))
        for key in outs["0t"]:
            self.assertTrue(np.array_equal(outs["0t"][key], outs["1t"][key], equal_nan=True), key)
        self.assertGreater(int(outs["1"][3].sum()), 0)

    def test_bench_cli(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(simjit.main(["bench", "--edge", "16", "--repeat", "1", "--json"]), 0)
        self.assertIn('"bit_exact": true', buf.getvalue())


if __name__ == "__main__":
    unittest.main()
