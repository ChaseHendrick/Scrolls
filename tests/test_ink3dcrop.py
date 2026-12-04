import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAVE = all(importlib.util.find_spec(m) is not None for m in ("numpy", "tifffile"))
if HAVE:
    import numpy as np
    from kit import ink3dcrop as c


def run(model, **kw):
    d = c.synth(model)
    return c.score(d["pred"], d["origin"], d["xyz"], d["valid"], d["ink"], d["sup"], d["pitch"], **kw), d


@unittest.skipUnless(HAVE, "needs numpy and tifffile")
class ScoreTest(unittest.TestCase):
    def test_controls_all_pass(self):
        ok, rows = c.controls()
        self.assertTrue(ok, rows)

    def test_one_sheet_beats_smeared_only_on_the_controls(self):
        one, _ = run("one-sheet")
        sm, _ = run("smeared")
        self.assertEqual(one["auc0"], sm["auc0"])              # AUC alone cannot tell them apart
        self.assertGreater(one["gap1"], 0.3)
        self.assertLess(abs(sm["gap1"]), 0.05)
        self.assertTrue(one["control"]["depth_ok"])
        self.assertFalse(sm["control"]["depth_ok"])
        self.assertGreater(sm["bleed1"], 0.8)
        self.assertLess(one["bleed1"], 0.2)

    def test_shuffled_depth_is_per_pixel_not_one_global_shift(self):
        # one fixed permutation for every pixel only reads another depth everywhere, which keeps the ranking: the
        # control must permute each pixel's depths on its own
        r, d = run("one-sheet")
        g = c.scoring_grid(d["xyz"], d["valid"], c.footprint(d["xyz"], d["valid"], d["origin"], d["pred"].shape,
                                                               1.0, 30), d["ink"].shape, 4)
        ok = g["ok"]
        reader = c.Reader(d["pred"], d["origin"])
        deep = np.arange(-10, 11, 1.0)
        st = c.depth_stack(reader, g["zyx"][ok], g["nrm"][ok], deep)
        ink = d["ink"][g["lr"][ok], g["lc"][ok]] > 0
        perm = np.random.default_rng(0).permutation(len(deep))
        while not (np.abs(deep[perm[np.abs(deep) <= 2]]) <= 1).any():
            perm = np.roll(perm, 1)
        m = c.reduce_rows(st[:, perm][:, np.abs(deep) <= 2])
        f = np.isfinite(m)
        self.assertGreater(c._auc(m[f & ink], m[f & ~ink]), 0.95)
        self.assertGreater(r["control"]["depth_drop"], 0.05)

    def test_inf_is_refused_nan_is_no_prediction(self):
        d = c.synth("one-sheet")
        p = d["pred"].copy()
        p[48, 10:20, 10:20] = np.inf
        with self.assertRaises(c.CropError):
            c.score(p, d["origin"], d["xyz"], d["valid"], d["ink"], d["sup"], d["pitch"])
        p = d["pred"].copy()
        p[:, :48] = np.nan
        r = c.score(p, d["origin"], d["xyz"], d["valid"], d["ink"], d["sup"], d["pitch"])
        self.assertLess(r["coverage"], 0.6)
        self.assertEqual(r["verdict"], "SCORED")

    def test_crop_size_limit(self):
        self.assertEqual(c.check_crop((256, 256, 256), 9.362), [2.3967] * 3)
        with self.assertRaises(c.CropError):
            c.check_crop((300, 256, 256), 9.362)
        with self.assertRaises(c.CropError):
            c.check_crop((128, 128, 128), 9.362, factor=4)

    def test_surface_outside_crop_is_refused(self):
        d = c.synth("one-sheet")
        with self.assertRaises(c.CropError):
            c.score(d["pred"], (0, 0, 0), d["xyz"], d["valid"], d["ink"], d["sup"], d["pitch"])

    def test_no_labeled_ink_is_void(self):
        d = c.synth("one-sheet")
        r = c.score(d["pred"], d["origin"], d["xyz"], d["valid"], np.zeros_like(d["ink"]), d["sup"], d["pitch"])
        self.assertEqual(r["verdict"], "VOID")

    def test_pitch_from_ct(self):
        d = c.synth("one-sheet")
        self.assertAlmostEqual(c.ct_pitch(d["ct"], d["origin"], d["xyz"], d["valid"]), 10.0, delta=0.6)

    def test_cli_round_trip_and_reserve_check(self):
        with tempfile.TemporaryDirectory() as t:
            c.write_synth(t)
            out = Path(t) / "r.json"
            args = ["score", "--pred", f"{t}/pred.npy", "--origin", "1000,2000,3000", "--voxel-um", "9",
                    "--mesh", f"{t}/mesh", "--labels", f"{t}/inklabels.npy", "--mask", f"{t}/supervision.npy",
                    "--ct", f"{t}/ct.npy", "--volume", "20250521125136", "--out", str(out)]
            self.assertEqual(c.main(args), 0)
            rec = json.loads(out.read_text())
            self.assertEqual(rec["verdict"], "SCORED")
            self.assertEqual(rec["reserve"]["verdict"], "OK")
            self.assertAlmostEqual(rec["pitch_vox"], 10.0, delta=0.6)
            # a crop cut from a reserved volume's top third is reported as such
            args[args.index("--volume") + 1] = "20250521151220"
            args[args.index("--origin") + 1] = "20000,2000,3000"
            # the mesh is not near this origin, so scoring stops; the reserve check ran first
            self.assertEqual(c.main(args), 2)


if __name__ == "__main__":
    unittest.main()
