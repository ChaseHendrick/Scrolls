"""ScrollSim 4 crushed and folded scrolls (kit.scrollsim2 flat, buckle, overturn): off by default, refusals, an
exact map, kept winding length and sheet thickness, exact labels, and kit.scrollfast equal bit for bit."""
import math
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

SMALL = {"shape": [32, 288, 288], "seed": 5, "pitch": 12.0, "thick": 5.0}


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class CrushTest(unittest.TestCase):
    def sc(self, preset="crushed", **over):
        from kit import scrollsim2 as s2
        return s2.Scroll2(s2.params(dict(SMALL, **over), preset=preset))

    def test_off_by_default_and_refusals(self):
        from kit import scrollsim2 as s2
        self.assertFalse(s2.Scroll2(dict(SMALL)).crushed)
        for bad in ({"flat": 0.3}, {"buckle": 2.0}, {"overturn": 2.0}, {"flat": 0.3, "squash": 1.0, "alpha": 0.5},
                    {"flat": 1.2, "squash": 1.0}, {"flat": 0.3, "squash": 1.0, "buckle_len": 0.0}):
            with self.assertRaises(s2.SimError, msg=str(bad)):
                s2.params(dict(SMALL, **bad))
        with self.assertRaises(s2.SimError):
            self.sc(flat=0.95)                                 # no room for two windings

    def test_map_round_trips(self):
        for preset in ("crushed", "folded"):
            sc = self.sc(preset)
            rng = np.random.default_rng(0)
            out = rng.uniform([20, 20, 0], [268, 268, 31], (3000, 3))
            back, res = sc.forward(sc.rolled(out))
            self.assertLess(float(np.abs(back - out).max()), 1e-6, preset)
            self.assertLess(float(res.max()), 1e-6, preset)

    def test_winding_length_and_thickness_are_kept(self):
        # without warp and folds the flattening keeps each winding's length (2 pi rho) and is a distance map:
        # |grad rho| = 1, so sheets keep their thickness and gaps along the normal; with folds it does not hold
        sc = self.sc(warp=0.0, buckle=0.0)
        for rho in (sc.L / math.pi + 10, sc.L / math.pi + 40):
            ph = np.linspace(0, 2 * math.pi, 20001)
            ring = np.stack([sc.center[0] + rho * np.cos(ph), sc.center[1] + rho * np.sin(ph), np.full_like(ph, 9.0)], 1)
            o = sc.forward(ring)[0]
            length = float(np.hypot(*np.diff(o[:, :2], axis=0).T).sum())
            self.assertAlmostEqual(length / (2 * math.pi * rho), 1.0, delta=1e-3)
        rng = np.random.default_rng(1)
        pts = rng.uniform([30, 30, 5], [258, 258, 25], (4000, 3))

        def grad(s):
            h = 1e-3
            g = []
            for ax in (0, 1):
                e = np.zeros(3)
                e[ax] = h
                r1 = np.hypot(*(s.rolled(pts + e)[:, :2] - s.center).T)
                r0 = np.hypot(*(s.rolled(pts - e)[:, :2] - s.center).T)
                g.append((r1 - r0) / (2 * h))
            return np.hypot(*g)
        g = grad(sc)
        inside = np.hypot(*(sc.rolled(pts)[:, :2] - sc.center).T) > sc.L / math.pi + 1
        self.assertLess(float(np.abs(g[inside] - 1).max()), 1e-4)
        folded = grad(self.sc("folded", warp=0.0))
        self.assertGreater(float(np.abs(folded - 1).max()), 0.05)  # the control: folds do change it

    def test_labels_are_exact(self):
        sc = self.sc("folded")
        zz, yy, xx = np.mgrid[10:12, 0:288, 0:288]
        out = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1).astype(float)
        d1, l1, t1 = sc.voxels_all_turns(out)
        d2, l2, t2, _, _ = sc.voxels(out)
        self.assertTrue((l1 == l2).all())
        self.assertGreater(int((l2 >= 0).sum()), 1000)
        self.assertLess(float(np.abs(d1 - d2).max()), 1e-9)

    def test_scrollfast_equal_and_block_independent(self):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        p = s2.params(dict(SMALL), preset="folded")
        ref, fast = s2.Scroll2(dict(p)), F.FastScroll2(dict(p))
        box = (4, 20, 40, 160, 40, 160)
        a, b = ref.scan_block(*box), fast.scan_block(*box)
        for x, y in zip(a, b):
            self.assertTrue(np.array_equal(x, y) if not isinstance(x, bool) else x == y)
        whole = ref.scan_block(*box)[0]
        part = ref.scan_block(4, 12, 40, 100, 40, 160)[0]
        self.assertTrue(np.array_equal(whole[:8, :60], part))


if __name__ == "__main__":
    unittest.main()
