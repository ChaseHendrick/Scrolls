"""Known-answer checks for the kollesis odometer (scripts/kodometer/kod.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    HAVE_NP = True
except ImportError:
    np = None
    HAVE_NP = False

try:
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "kodometer"))
kod = None
if HAVE_NP:
    import kod  # noqa: E402


@unittest.skipUnless(HAVE_NP, "needs numpy")
class FwhmTest(unittest.TestCase):
    def test_gaussian_width(self):
        t = np.arange(-kod.T_HALF, kod.T_HALF + 1e-9, kod.T_STEP)
        prof = np.stack([20 + 100 * np.exp(-0.5 * ((t - c) / s) ** 2) for c, s in [(0, 2.0), (1.5, 3.0)]])
        w = kod.fwhm(prof, t)
        np.testing.assert_allclose(w, [2.3548 * 2.0, 2.3548 * 3.0], atol=0.15)

    def test_flat_profile_is_nan(self):
        t = np.arange(-kod.T_HALF, kod.T_HALF + 1e-9, kod.T_STEP)
        self.assertTrue(np.isnan(kod.fwhm(np.full((1, len(t)), 50.0), t)[0]))


@unittest.skipUnless(HAVE_SCIPY, "scipy is not installed")
@unittest.skipUnless(HAVE_NP, "needs numpy")
class SampleTest(unittest.TestCase):
    def test_plane_sheet_thickness(self):
        vol = np.zeros((40, 40, 40), np.uint8)
        vol[:, :, 18:24] = 200               # a sheet 6 voxels thick normal to x
        P = np.array([[20.5, 20.0, 20.0]])
        N = np.array([[1.0, 0.0, 0.0]])
        t = np.arange(-kod.T_HALF, kod.T_HALF + 1e-9, kod.T_STEP)
        prof = kod.sample_profiles(vol, (0, 0, 0), P, N, t)
        self.assertAlmostEqual(float(kod.fwhm(prof, t)[0]), 6.0, delta=0.6)


@unittest.skipUnless(HAVE_NP, "needs numpy")
class ReadoutTest(unittest.TestCase):
    def run_fixture(self, joins):
        rng = np.random.default_rng(11)
        with tempfile.TemporaryDirectory() as d:
            paths = {}
            for name in ("A", "B"):
                T, XY = kod.make_band(rng, K=40, C=256, joins=joins)
                p = os.path.join(d, f"{name}.npz")
                np.savez_compressed(p, T=T, XY=XY, meta=json.dumps({}))
                paths[name] = p
            return kod.readout(paths, os.path.join(d, "r.json"), n_null=99, n_inj=4, n_inj_null=99, procs=2)

    def test_joins_survive(self):
        r = self.run_fixture(True)
        self.assertEqual(r["verdict"], "SURVIVES")
        self.assertAlmostEqual(r["bands"]["A"]["period_cm"], 15.0, delta=1.0)

    def test_noise_dies_with_power(self):
        r = self.run_fixture(False)
        self.assertEqual(r["verdict"], "DIES")
        self.assertGreater(r["bands"]["A"]["p"], kod.ALPHA_A)
        for b in "AB":
            self.assertGreaterEqual(r["bands"][b]["power"], kod.POWER_MIN)   # injections use the injected thickness

    def test_reversed_spiral_joins_at_independent_s(self):
        """A spiral that advances with decreasing column, as the real coils do, with joins placed at an s computed
        here (not by kod.arc_positions): the readout must find their period."""
        rng = np.random.default_rng(3)
        K, C, R, W = 40, 256, 4, 12.0
        th = np.arange(C) * 2 * np.pi / C
        XY = np.zeros((K, C, 2))
        for k in range(K):
            r = 300 + 22 * (k + (C - 1 - np.arange(C)) / C)
            XY[k, :, 0] = 4000 + r * np.cos(th)
            XY[k, :, 1] = 4000 + r * np.sin(th)
        T = 8 + rng.normal(0, 1.0, (K, R, C))
        s0 = 0.0
        prev = None
        for k in range(K):
            for j in range(C - 1, -1, -1):
                p = XY[k, j]
                if prev is not None:
                    s0 += float(np.hypot(*(p - prev))) * kod.VOXEL_CM
                prev = p
                if (s0 % W) < kod.INJ_WIDTH_CM:
                    T[k, :, j] += 2.0
        paths = {}
        with tempfile.TemporaryDirectory() as d:
            for name in ("A", "B"):
                p = os.path.join(d, f"{name}.npz")
                np.savez_compressed(p, T=T.astype(np.float32), XY=XY, meta=json.dumps({}))
                paths[name] = p
            r = kod.readout(paths, os.path.join(d, "r.json"), n_null=99, n_inj=1, n_inj_null=9, procs=2)
        self.assertEqual(r["bands"]["A"]["direction"], -1)
        self.assertLessEqual(r["bands"]["A"]["p"], kod.ALPHA_A)
        self.assertAlmostEqual(r["bands"]["A"]["period_cm"], W, delta=0.5)

    def test_unfindable_injections_are_underpowered(self):
        """With injection gain 0 nothing can be found: power must fall below POWER_MIN and the verdict must be
        UNDERPOWERED, never DIES (guards against an overstated power)."""
        gain = kod.INJ_GAIN
        kod.INJ_GAIN = 0.0
        try:
            r = self.run_fixture(False)
        finally:
            kod.INJ_GAIN = gain
        for b in "AB":
            self.assertLess(r["bands"][b]["power"], kod.POWER_MIN)
        self.assertEqual(r["verdict"], "UNDERPOWERED")
        self.assertEqual(len(r["bands"]["A"]["circumference_cm"]), 2)

    def test_direction_from_geometry(self):
        rng = np.random.default_rng(1)
        T, XY = kod.make_band(rng, K=10, C=128)
        self.assertEqual(kod.chain(XY)[3], 1)
        self.assertEqual(kod.chain(XY[:, ::-1])[3], -1)


@unittest.skipUnless(HAVE_NP, "needs numpy")
class VerdictTest(unittest.TestCase):
    def test_table(self):
        def band(p, per, power):
            return dict(p=p, period_cm=per, power=power)
        V = kod.verdict
        self.assertEqual(V(band(0.005, 15, 0.9), band(0.03, 15.5, 0.9))[0], "SURVIVES")
        self.assertEqual(V(band(0.005, 15, 0.1), band(0.03, 15.5, 0.1))[0], "SURVIVES")
        self.assertEqual(V(band(0.005, 15, 0.9), band(0.03, 17.0, 0.9))[0], "DIES")      # period off by 13 %
        self.assertEqual(V(band(0.005, 15, 0.9), band(0.06, 15.0, 0.9))[0], "DIES")
        self.assertEqual(V(band(0.02, 15, 0.9), band(0.01, 15.0, 0.9))[0], "DIES")
        self.assertEqual(V(band(0.02, 15, 0.9), band(0.5, 15.0, 0.7))[0], "UNDERPOWERED")
        self.assertEqual(V(band(0.02, 15, 0.79), band(0.5, 15.0, 0.9))[0], "UNDERPOWERED")
        # boundaries: alpha, period tolerance and power are inclusive
        self.assertEqual(V(band(0.01, 20, 0.9), band(0.05, 22.0, 0.9))[0], "SURVIVES")
        self.assertEqual(V(band(0.0101, 20, 0.9), band(0.05, 22.0, 0.9))[0], "DIES")
        self.assertEqual(V(band(0.01, 20, 0.9), band(0.0501, 22.0, 0.9))[0], "DIES")
        self.assertEqual(V(band(0.01, 20, 0.9), band(0.05, 22.1, 0.9))[0], "DIES")
        self.assertEqual(V(band(0.5, 20, 0.8), band(0.5, 20.0, 0.8))[0], "DIES")


@unittest.skipUnless(HAVE_NP, "needs numpy")
class PvalueHitTest(unittest.TestCase):
    def test_pvalue_counts_ties_and_adds_one(self):
        self.assertAlmostEqual(kod.pvalue(5.0, [1.0, 5.0, 6.0, 2.0]), 3 / 5)
        self.assertAlmostEqual(kod.pvalue(9.0, [1.0, 5.0, 6.0, 2.0]), 1 / 5)

    def test_pvalue_refuses_non_finite(self):
        with self.assertRaises(SystemExit):
            kod.pvalue(float("nan"), [1.0, 2.0])
        with self.assertRaises(SystemExit):
            kod.pvalue(1.0, [1.0, float("nan")])

    def test_hit_rule(self):
        self.assertTrue(kod.is_hit(kod.ALPHA_A, 22.0, 20.0))         # both bounds inclusive
        self.assertFalse(kod.is_hit(kod.ALPHA_A * 1.01, 20.0, 20.0))  # p above alpha
        self.assertFalse(kod.is_hit(0.001, 22.1, 20.0))               # period off by more than 10 %
        self.assertFalse(kod.is_hit(0.001, 17.9, 20.0))


@unittest.skipUnless(HAVE_NP, "needs numpy")
class ColumnTest(unittest.TestCase):
    def test_min_rows(self):
        T = np.full((1, 4, 3), np.nan)
        T[0, :, 0] = [1, 2, 3, 4]           # 4 of 4 rows
        T[0, :2, 1] = [5, 7]                # 2 of 4: kept (half)
        T[0, :1, 2] = [9]                   # 1 of 4: dropped
        Tc = kod.column_thickness(T)
        self.assertAlmostEqual(Tc[0, 0], 2.5)
        self.assertAlmostEqual(Tc[0, 1], 6.0)
        self.assertTrue(np.isnan(Tc[0, 2]))

    def test_gap_follows_the_ring(self):
        C = 360
        th = np.arange(C) * 2 * np.pi / C
        xy = np.stack([100 * np.cos(th), 100 * np.sin(th)], 1)
        gap = xy.copy()
        gap[30:150] = np.nan
        f = kod.fill_circular(gap, np.zeros(2))
        np.testing.assert_allclose(np.hypot(f[:, 0], f[:, 1]), 100, atol=1e-6)
        np.testing.assert_allclose(f, xy, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
