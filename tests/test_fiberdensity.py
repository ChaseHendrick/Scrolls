"""kit.fiberdensity: planted spacings are recovered, a second sheet is kept out by tau, and the z shuffle makes gaps
less regular. No network."""
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (the neighbour search)
except ImportError:
    np = None

from kit import fiberdensity as fd


@unittest.skipIf(np is None, "numpy and scipy not installed")
class FiberDensityTest(unittest.TestCase):
    def test_selftest_recovers_planted_spacings(self):
        res = fd.selftest()
        self.assertTrue(res["pass"], res)

    def test_wide_slab_lets_the_second_sheet_in(self):
        # The check can fail: with a slab wider than the 20 voxel sheet gap, the second sheet's fibers join the count.
        polys, lo, hi = fd.synthetic(100.0 / 9.0, seed=3)
        tight = fd.measure(polys, lo, hi, 9.0, tau=3.0, seed=1)
        wide = fd.measure(polys, lo, hi, 9.0, tau=25.0, seed=1)
        self.assertGreater(wide["transect_density"], 1.5 * tight["transect_density"])

    def test_z_shuffle_raises_gap_cv(self):
        polys, lo, hi = fd.synthetic(100.0 / 9.0, seed=4, second_sheet=200.0)
        real = fd.measure(polys, lo, hi, 9.0, seed=1)
        shuf = fd.measure(fd.z_shuffle(polys, lo, hi, 9.0, seed=2), lo, hi, 9.0, seed=1)
        self.assertLess(real["cv"], shuf["cv"] - 0.15)

    def test_clip_runs_splits_at_box_exits(self):
        p = np.array([[1, 1, 1], [2, 1, 1], [300, 1, 1], [3, 1, 1], [4, 1, 1]], float)
        runs = fd.clip_runs(p, np.zeros(3), np.full(3, 256.0))
        self.assertEqual([len(r) for r in runs], [2, 2])

    def test_empty_box(self):
        m = fd.measure([], np.zeros(3), np.full(3, 256.0), 9.0)
        self.assertEqual(m["samples"], 0)
        self.assertIsNone(m["gap_density"])

    def test_bars(self):
        rec = {"voxel_um": 9.0, "tau": {str(t): {"with_gap": 300, "gap_density": 100.0, "transect_density": 105.0,
                                                 "duplicate_fraction": 0.05, "cv": 0.4} for t in fd.TAUS},
               "shuffled": {"cv": 0.9}}
        s = fd.scan_summary("X", [rec] * 7)
        self.assertEqual(s["verdict"], "reportable")
        bad = dict(rec, shuffled={"cv": 0.45})
        self.assertIn("5_c2", fd.scan_summary("X", [bad] * 7)["verdict"])

    def test_v2_mean_transect_matches_planted_density(self):
        # Complete traces at 100 um: the mean count over +-0.5 mm (inside the 256 box) is about 100 per cm.
        polys, lo, hi = fd.synthetic(100.0 / 9.0, seed=5)
        m = fd.measure(polys, lo, hi, 9.0, seed=1, windows_mm=(0.5,))
        self.assertAlmostEqual(m["transect_mean"]["0.5"], 100.0, delta=8.0)

    def test_v2_window_never_cut_by_the_box(self):
        polys, lo, hi = fd.synthetic(100.0 / 9.0, seed=5)
        m = fd.measure(polys, lo, hi, 9.0, seed=1, windows_mm=(1.5,))
        self.assertEqual(m["transect_samples"]["1.5"], 0)   # 2 x 167 voxels does not fit a 256 box
        self.assertIsNone(m["transect_mean"]["1.5"])

    def test_v2_coverage_drops_when_traces_are_patchy(self):
        # Fibers kept only in alternating 0.4 mm bands up the sheet: local gaps stay at the planted spacing, the
        # mean count over +-0.5 mm falls, so traced / local drops. (Uniform thinning lowers both and leaves it.)
        polys, lo, hi = fd.synthetic(100.0 / 9.0, seed=6, second_sheet=200.0)
        band = 400.0 / 9.0
        patchy = [p for p in polys if (np.mean(p[:, 2]) // band) % 2 == 0]
        m = fd.measure(patchy, lo, hi, 9.0, seed=1, windows_mm=(0.5,))
        self.assertLess(m["transect_mean"]["0.5"] / m["gap_density"], 0.85)
        self.assertAlmostEqual(m["gap_density"], 100.0, delta=10.0)

    def test_v2_bars(self):
        m = {"with_gap": 300, "gap_density": 100.0, "duplicate_fraction": 0.0, "cv": 0.4,
             "transect_mean": {"1.0": 60.0, "1.5": 62.0}}
        rec = {"voxel_um": 9.0, "tau": {str(t): dict(m) for t in fd.V2_TAUS}, "shuffled": {"cv": 0.9}}
        s = fd.scan_summary_v2("X", [rec] * 7)
        self.assertEqual(s["verdict"], "reportable")
        self.assertAlmostEqual(s["coverage"], 0.6)

    def test_v3_ratio_control_separates_random_from_lattice(self):
        r = fd.ratio_selftest()
        self.assertLess(r["random_excess"], fd.V3_RATIO_MIN)
        self.assertGreaterEqual(r["lattice_excess"], fd.V3_RATIO_MIN)
        self.assertTrue(r["pass"])

    def test_v3_bars(self):
        m = {"with_gap": 300, "gap_density": 33.0, "duplicate_fraction": 0.0, "cv": 0.5, "ratio_mean": 0.56,
             "transect_mean": {"1.0": 14.0}}
        rec = {"voxel_um": 9.0, "tau": {str(t): dict(m) for t in fd.V2_TAUS},
               "shuffled": {"cv": 0.6, "ratio_mean": 0.45}}
        s = fd.scan_summary_v3("PHerc0139", [rec] * 7)
        self.assertEqual(s["verdict"], "reportable")
        self.assertFalse(s["v2_c2_rule_cv"])           # the old CV margin is reported, not a bar
        rec["shuffled"]["ratio_mean"] = 0.53           # excess 0.03: the control fails
        self.assertIn("4_c2_ratio", fd.scan_summary_v3("PHerc0139", [rec] * 7)["verdict"])
        rec["shuffled"]["ratio_mean"] = 0.45
        for t in fd.V2_TAUS:
            rec["tau"][str(t)]["gap_density"] = 40.0   # 21 % above v2's 33.1: does not replicate
        self.assertIn("5_replicates_v2", fd.scan_summary_v3("PHerc0139", [rec] * 7)["verdict"])

    def test_used_shards_reads_earlier_records(self):
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "S.json")
            open(p, "w").write(json.dumps({"boxes": [{"shard": "a"}, {"shard": "b"}, {}]}))
            self.assertEqual(fd.used_shards([p, os.path.join(d, "missing.json")]), {"a", "b"})


if __name__ == "__main__":
    unittest.main()
