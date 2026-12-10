"""Tests for kit.carbon (ScrollSim physics model 3, carbonization)."""
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from kit import carbon as cb
    from kit import scrollsim2 as s2


def pts(shape, n=20000, seed=0):
    rng = np.random.default_rng(seed)
    return np.c_[rng.uniform(0, shape[2], n), rng.uniform(0, shape[1], n), rng.uniform(0, shape[0], n)]


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class Carbon(unittest.TestCase):
    def test_params(self):
        with self.assertRaises(cb.CarbonError):
            cb.params({"nope": 1})
        with self.assertRaises(cb.CarbonError):
            cb.params({"void_share": 2})

    def test_amp_zero_is_the_base_scroll(self):
        p = s2.params(preset="smoke")
        c = pts(p["shape"], 4000)
        a = cb.carbon_class(s2.Scroll2)(p, carbon={"amp": 0}).voxels(c)[0]
        self.assertTrue(np.array_equal(a, s2.Scroll2(p).voxels(c)[0]))

    def test_labels_kept_density_lowered(self):
        p = s2.params(preset="smoke")
        c = pts(p["shape"])
        A = cb.carbon_class(s2.Scroll2)(p, carbon={"drift_grad": 0, "drift_sd": 0}).voxels(c)
        B = s2.Scroll2(p).voxels(c)
        self.assertTrue(np.array_equal(A[1], B[1]))
        self.assertLess(A[0].sum(), B[0].sum())               # voids, blisters and cracks only remove density
        self.assertTrue(np.isfinite(A[0]).all())

    def test_cracks_run_across_the_fibres(self):
        # a failable check: recto cracks are lines of constant s, so the factor varies along s, not along z
        q = cb.params({"crack_um": 200.0})
        rng = np.random.default_rng(1)
        s, z = rng.uniform(0, 4e3, 3000), rng.uniform(0, 4e3, 3000)
        f = cb.cracks(np, q, 0, 0, s, z)
        ds = np.abs(cb.cracks(np, q, 0, 0, s + 1.0, z) - f).mean()
        dz = np.abs(cb.cracks(np, q, 0, 0, s, z + 1.0) - f).mean()
        self.assertGreater(ds, 3 * dz)
        self.assertLess(f.min(), 0.5)

    def test_blisters_sit_between_the_plies(self):
        q = cb.params({"blister_share": 0.5})
        rng = np.random.default_rng(2)
        s, z = rng.uniform(0, 3e3, 5000), rng.uniform(0, 3e3, 5000)
        t = np.full(5000, 8.0)
        half = t / 4
        at_plane = cb.blisters(np, q, 0, 0, s, z, half, half, t)              # recto face toward the verso
        far_side = cb.blisters(np, q, 0, 0, s, z, -half - 2, half, t)
        self.assertLess(at_plane.mean(), 0.9)
        self.assertEqual(far_side.min(), 1.0)

    def test_voids_and_drift(self):
        q = cb.params({"void_share": 0.3})
        rng = np.random.default_rng(3)
        s, z, c = rng.uniform(0, 2e3, 5000), rng.uniform(0, 2e3, 5000), rng.uniform(-2, 2, 5000)
        v = cb.voids(np, q, 0, 0, s, z, c)
        self.assertLess(v.min(), 0.3)
        self.assertGreater(v.mean(), 0.5)
        d = cb.drift(np, cb.params({"drift_sd": 0}), 0, np.array([0.0, 1000.0]), np.zeros(2), 1000.0)
        self.assertAlmostEqual(d[1] - d[0], 0.15)


if __name__ == "__main__":
    unittest.main()
