"""kit.scrollfast: FastScroll2 renders what kit.scrollsim2.Scroll2 renders, bit for bit, and the noink twin from one
geometry pass equals a separate noink twin scroll's render, bit for bit."""
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

TINY = {"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
        "squash": 0.7, "contact_share": 0.2, "noise": 6.0, "rings": 1.5, "noise_corr": 0.8, "edge": 0.3}
SCAN = dict(TINY, noise=0.0, phase_mm=220.0, db_object=2000.0, nps=[1.0, 2.0, 1.5, 1.0, 0.5, 0.3, 0.2],
            cupping=0.3, slab_z=16, slab_gain=0.05, axis_yx=[70.0, 90.0])
PHYS = {"wave_amp": 1.0, "kolle_every": 500.0, "kolle_len": 120.0, "debris": 0.08, "strands": 0.15, "dust": 0.08,
        "cracks": 2.0, "bubbles": 0.1, "ply_var": 0.25}
INK = {"ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3, "ink_tex": 0.5, "ink_letter": 14.0, "ink_line": 20.0,
       "ink_col": 200.0, "ink_gap": 40.0, "ink_margin": 4.0}
BOX = (8, 40, 20, 140, 20, 140)


def _same(test, a, b):
    test.assertEqual(len(a), len(b))
    for x, y in zip(a, b):
        if isinstance(x, bool):
            test.assertEqual(x, y)
        else:
            test.assertEqual(x.dtype, y.dtype)
            test.assertTrue(np.array_equal(x, y))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class FastScroll2Test(unittest.TestCase):
    def check(self, over, box=BOX):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        ref = s2.Scroll2(dict(over))
        fast = F.FastScroll2(dict(over))
        want = ref.scan_block(*box, with_ink=True)
        got = fast.scan_block(*box, with_ink=True, twin=True)
        _same(self, got[:4], want)                                   # the scroll: CT, labels, air, ink truth
        twin = s2.Scroll2(s2.noink(over)).scan_block(*box, air=want[2])[0]
        self.assertTrue(np.array_equal(got[4], twin))               # the twin from the same pass
        _same(self, fast.scan_block(*box), ref.scan_block(*box))     # no ink truth, no twin
        return got, ref, fast

    def test_scan_model_physics_and_ink(self):
        got, _, _ = self.check(dict(SCAN, **PHYS, **INK))
        self.assertGreater(int(got[3].sum()), 0)                     # the box holds ink
        self.assertFalse(np.array_equal(got[0], got[4]))             # and the twin differs from the scroll

    def test_sheet_ends(self):
        got, _, _ = self.check(dict(SCAN, **INK, ends=6.0, end_len=40.0, end_sag=0.5))
        self.assertGreater(int(got[3].sum()), 0)

    def test_white_noise_edge_and_rings(self):
        self.check(dict(TINY, **INK))

    def test_supersampled(self):
        self.check(dict(TINY, **INK, supersample=2), box=(12, 28, 40, 100, 40, 100))

    def test_density_halo(self):
        from kit import scrollfast as F
        sc = F.FastScroll2(dict(SCAN))
        self.assertLess(sc.density_halo(), sc.halo())                 # the noise bands reach further
        plain = F.FastScroll2(dict(TINY, noise=0.0, rings=0.0, edge=0.0, noise_corr=0.0))
        self.assertEqual(plain.density_halo(), plain.halo())

    def test_library_keeps_the_full_halo(self):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        ct, _, _ = s2.Scroll2(dict(TINY, noise=4.0, seed=9)).scan_block(0, 48, 0, 160, 0, 160)
        lib = s2.build_library(ct, patch=8, count=200, seed=1)
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "lib.npz"
            np.savez_compressed(path, **lib)
            over = dict(SCAN, library=str(path), **INK)
            self.assertEqual(F.FastScroll2(dict(over)).density_halo(), F.FastScroll2(dict(over)).halo())
            self.check(over)

    def test_air_block_and_ink_off(self):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        over = dict(TINY, **INK)
        fast, ref = F.FastScroll2(dict(over)), s2.Scroll2(dict(over))
        air = (0, 16, 0, 4, 0, 4)                                       # a corner no sheet reaches
        got = fast.scan_block(*air, with_ink=True, twin=True)
        _same(self, got[:4], ref.scan_block(*air, with_ink=True))
        self.assertTrue(got[2])
        self.assertTrue(np.array_equal(got[0], got[4]))
        plain = F.FastScroll2(dict(TINY))                               # no ink: the twin is the scroll
        a = plain.scan_block(*BOX, twin=True)
        self.assertTrue(np.array_equal(a[0], a[3]))

    def test_block_independent(self):
        from kit import scrollfast as F
        sc = F.FastScroll2(dict(SCAN, **INK))
        whole = sc.scan_block(8, 40, 20, 140, 20, 140, twin=True)
        part = F.FastScroll2(dict(SCAN, **INK)).scan_block(24, 40, 80, 140, 20, 80, twin=True)
        self.assertTrue(np.array_equal(whole[0][16:, 60:, :60], part[0]))
        self.assertTrue(np.array_equal(whole[3][16:, 60:, :60], part[3]))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class BenchCliTest(unittest.TestCase):
    def test_unknown_crop_refused(self):
        import contextlib
        import io
        from kit import scrollfast as F
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(F.main(["bench", "--crop", "nope"]), 2)
        self.assertIn("unknown crop", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
