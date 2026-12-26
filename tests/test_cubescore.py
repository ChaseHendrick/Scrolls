"""kit cubescore on synthetic cubes: merges and fragments as defined, Dice with axes swapped, the two controls,
the cluster bootstrap and the paired comparison, refusals, and the command line. No scroll data."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

try:
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False

if np is not None:
    from kit import cubescore as C

BACKENDS = (False, None)   # pure numpy, and scipy when installed


def planes(shape=(24, 32, 32), zs=(8, 12), lo=4, hi=28):
    lab = np.zeros(shape, np.uint8)
    for z in zs:
        lab[z, lo:hi, lo:hi] = 1
    return lab


@unittest.skipUnless(np is not None, "numpy missing")
class MergeDefinitionTest(unittest.TestCase):
    def score(self, lab, pred, use_scipy=False, **kw):
        kw.setdefault("dilate_k", 0)
        return C.score_cube(lab, {"zyx": pred}, use_scipy=use_scipy, **kw)["orientations"]["zyx"]

    def test_two_planes_predicted_as_one_component_is_one_merge(self):
        lab = planes()
        pred = lab.astype(bool)
        pred[9:12, 14:18, 14:18] = True          # a bridge between the two sheets
        for us in BACKENDS:
            r = self.score(lab, pred, us)
            self.assertEqual(r["n_pieces"], 1)
            self.assertEqual(r["merges"], 1)
            self.assertEqual(r["merge_pairs_distinct"], 1)
            self.assertEqual(r["fragments"], 0)
            self.assertEqual(r["n_sheets"], 2)

    def test_perfect_prediction(self):
        lab = planes(zs=(4, 10, 16))
        for us in BACKENDS:
            r = self.score(lab, lab.astype(bool), us)
            self.assertEqual(r["dice"], 1.0)
            self.assertEqual(r["merges"], 0)
            self.assertEqual(r["fragments"], 0)
            self.assertEqual(r["n_pieces"], 3)

    def test_three_fused_sheets_are_three_pairs(self):
        lab = planes(zs=(4, 10, 16))
        pred = lab.astype(bool)
        pred[4:17, 15:17, 15:17] = True
        self.assertEqual(self.score(lab, pred)["merges"], 3)

    def test_split_sheet_is_a_fragment_and_small_pieces_are_not(self):
        lab = planes(zs=(8,))
        pred = lab.astype(bool)
        pred[8, :, 15:17] = False                  # cut the sheet into two big halves
        self.assertEqual(self.score(lab, pred)["fragments"], 1)
        pred = lab.astype(bool)
        pred[8, 4:28, 26:28] = False               # a sliver of under 5 % falls off
        pred[8, 4:28, 27] = True
        r = self.score(lab, pred)
        self.assertEqual(r["n_pieces"], 2)
        self.assertEqual(r["fragments"], 0)

    def test_cover_below_thirty_percent_is_not_a_merge(self):
        lab = planes()
        pred = lab.astype(bool)
        pred[12, 4:28, 4:28] = False
        pred[12, 4:10, 4:28] = True                # 25 % of the upper sheet
        pred[9:12, 5:7, 5:7] = True                # joined to the lower sheet
        self.assertEqual(self.score(lab, pred)["merges"], 0)

    def test_small_label_sheets_do_not_count(self):
        lab = planes()
        lab[20, 2:6, 2:6] = 1                      # 16 voxels: below 500
        r = self.score(lab, lab.astype(bool))
        self.assertEqual(r["n_sheets"], 2)

    def test_pair_covered_by_two_pieces_counts_twice_but_once_distinct(self):
        lab = planes()
        pred = lab.astype(bool)
        pred[:, :, 15:17] = False                  # split both sheets into halves
        pred[9:12, 8:10, 8:10] = True              # bridge the left halves
        pred[9:12, 8:10, 22:24] = True             # bridge the right halves
        r = self.score(lab, pred)
        self.assertEqual(r["merges"], 2)
        self.assertEqual(r["merge_pairs_distinct"], 1)
        self.assertEqual(r["fragments"], 2)

    def test_instance_labels_and_instance_predictions(self):
        lab = planes()
        lab[12] *= 2                               # instance ids 1 and 2
        touching = lab.copy()
        touching[9:12, 4:28, 4:28] = 1             # the label sheets touch: as components they are one sheet
        r = C.score_cube(touching, {"zyx": touching > 0}, label_instances=True, dilate_k=0)
        self.assertEqual(r["label_sheets"], 2)
        inst = lab.astype(np.int32) * 7            # ids 7 and 14
        r = C.score_cube(lab, {"zyx": C.Instances(inst)}, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual((r["merges"], r["n_pieces"]), (0, 2))
        one = (lab > 0).astype(np.int32)           # both sheets one instance, no bridge voxel needed
        r = C.score_cube(lab, {"zyx": C.Instances(one)}, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["merges"], 1)

    def test_ignore_value_is_left_out_of_dice(self):
        lab = planes()
        lab[0:3] = 2                               # unlabeled slab
        pred = lab == 1
        pred[0:2] = True                           # predicted surface there is not penalized, nor a miss
        r = C.score_cube(lab, {"zyx": pred}, ignore_value=2, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["dice"], 1.0)
        r = C.score_cube(lab, {"zyx": pred}, dilate_k=0)["orientations"]["zyx"]
        self.assertLess(r["dice"], 1.0)

    def test_dice_undefined_when_both_empty(self):
        lab = np.zeros((8, 8, 8), np.uint8)
        r = C.score_cube(lab, {"zyx": np.zeros((8, 8, 8), bool)}, dilate_k=0)["orientations"]["zyx"]
        self.assertIsNone(r["dice"])
        for k in ("merges", "merge_pairs_distinct", "fragments", "fragments_per_sheet"):
            self.assertIsNone(r[k], k)

    def test_an_empty_prediction_has_no_perfect_merge_score(self):
        lab = planes()
        r = self.score(lab, np.zeros(lab.shape, bool))
        self.assertEqual(r["dice"], 0.0)
        self.assertEqual((r["merges"], r["fragments"], r["fragments_per_sheet"]), (None, None, None))
        one = planes(zs=(8,))
        r = self.score(one, one > 0)
        self.assertEqual((r["merges"], r["fragments"]), (None, 0))      # one sheet cannot be merged, but can be split

    @unittest.skipUnless(HAVE_SCIPY, "scipy missing")
    def test_numpy_components_equal_scipy(self):
        rng = np.random.default_rng(3)
        m = rng.random((20, 22, 24)) < 0.35
        for c in C.CONNECTIVITY:
            a, na = C.label_components(m, c, use_scipy=False)
            b, nb = C.label_components(m, c, use_scipy=True)
            self.assertEqual(na, nb)
            self.assertTrue(np.array_equal(a, b))


@unittest.skipUnless(np is not None, "numpy missing")
class OrientationAndShapeTest(unittest.TestCase):
    def test_swapped_prediction_is_mapped_back(self):
        lab = planes(shape=(20, 26, 30))
        good = C.from_scan_frame(np, lab > 0, "yzx")
        self.assertEqual(good.shape, (26, 20, 30))
        r = C.score_cube(lab, {"zyx": lab > 0, "yzx": good}, dilate_k=0)
        self.assertEqual(list(r["orientations"]), ["zyx", "yzx"])
        for o in r["orientations"].values():
            self.assertEqual((o["dice"], o["merges"]), (1.0, 0))
        miss = np.zeros_like(good)                 # a model that misses sheets lying across the scan axis
        r = C.score_cube(lab, {"zyx": lab > 0, "yzx": miss}, dilate_k=0)
        self.assertEqual(r["orientations"]["yzx"]["dice"], 0.0)

    def test_wrong_shapes_refuse(self):
        lab = planes(shape=(20, 26, 30))
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {"yzx": lab > 0})               # not permuted
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {"zyx": (lab > 0)[:, :, :-1]})
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {"zyx": lab > 0}, ct=np.zeros((20, 26, 29)))
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab[0], {"zyx": lab[0] > 0})          # 2D
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {"zzx": lab > 0})                # not a permutation
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {})

    def test_binarize(self):
        a = np.array([0, 100, 128, 255], np.uint8).reshape(1, 2, 2)
        self.assertEqual(C.binarize(a).ravel().tolist(), [False, False, True, True])
        # the dtype alone sets the scale: a uint8 1 is 1/255, unless the entry is marked as a mask
        self.assertEqual(C.binarize(np.array([0, 1], np.uint8).reshape(1, 1, 2)).ravel().tolist(), [False, False])
        self.assertEqual(C.binarize(np.array([0, 1], np.uint8).reshape(1, 1, 2), mask=True).ravel().tolist(),
                         [False, True])
        v = np.arange(1000, dtype=np.float32).reshape(10, 10, 10) / 1000
        self.assertEqual(int(C.binarize(v, frac=0.1).sum()), 100)
        self.assertEqual(int(C.binarize(v, frac=0).sum()), 0)
        with self.assertRaises(C.CubeScoreError):
            C.binarize(v > 0.5, frac=0.1)


@unittest.skipUnless(np is not None, "numpy missing")
class ControlTest(unittest.TestCase):
    def test_ct_threshold_on_noise_is_near_chance(self):
        rng = np.random.default_rng(0)
        lab = planes(zs=(4, 10, 16))
        ct = rng.normal(size=lab.shape).astype(np.float32)
        r = C.score_cube(lab, {"zyx": lab > 0}, ct=ct, dilate_k=0)
        c = r["controls"]["ct_threshold"]["zyx"]
        model = r["orientations"]["zyx"]
        self.assertEqual(c["fg_voxels"], model["fg_voxels"])   # matched volume, continuous CT: no ties
        self.assertAlmostEqual(c["frac"], model["fg_frac"])
        self.assertAlmostEqual(c["level"], float(np.quantile(ct.astype(np.float64), 1 - model["fg_frac"])))
        self.assertLess(c["dice"], 0.15)                         # chance is about the foreground fraction
        self.assertEqual(model["dice"], 1.0)

    def test_ct_threshold_finds_bright_sheets_and_takes_its_fraction(self):
        rng = np.random.default_rng(1)
        lab = planes(zs=(4, 10, 16))
        ct = rng.normal(size=lab.shape).astype(np.float32) + 6 * (lab > 0)
        r = C.score_cube(lab, {"zyx": lab > 0}, ct=ct, dilate_k=0)
        self.assertGreater(r["controls"]["ct_threshold"]["zyx"]["dice"], 0.95)
        r = C.score_cube(lab, {"zyx": lab > 0}, ct=ct, dilate_k=0, ct_frac=0.5)
        self.assertEqual(r["controls"]["ct_threshold"]["zyx"]["frac_source"], "fixed")
        self.assertAlmostEqual(r["controls"]["ct_threshold"]["zyx"]["fg_frac"], 0.5, places=3)
        with self.assertRaises(C.CubeScoreError):     # --ct-frac reference without reference maps
            C.score_cube(lab, {"zyx": lab > 0}, ct=ct, ct_frac="reference")

    def test_dilated_label_merges_close_sheets_only(self):
        close = planes(zs=(8, 12))                 # 3 empty voxels between: dilation by 2 fuses them
        far = planes(zs=(4, 18))
        for us in BACKENDS:
            r = C.score_cube(close, {"zyx": close > 0}, use_scipy=us)["controls"]["dilated_label"]
            self.assertEqual((r["merges"], r["k"]), (1, 2))
            self.assertLess(r["dice"], 0.5)
            r = C.score_cube(far, {"zyx": far > 0}, use_scipy=us)["controls"]["dilated_label"]
            self.assertEqual(r["merges"], 0)
            self.assertLess(r["dice"], 0.5)
        self.assertNotIn("dilated_label", C.score_cube(far, {"zyx": far > 0}, dilate_k=0)["controls"])

    def test_dilate_is_the_taxicab_ball(self):
        m = np.zeros((9, 9, 9), bool)
        m[4, 4, 4] = True
        d = C.dilate(m, 2)
        z, y, x = np.indices(m.shape)
        self.assertTrue(np.array_equal(d, np.abs(z - 4) + np.abs(y - 4) + np.abs(x - 4) <= 2))


def _records(n=8, seed=0, bridge_every=2):
    rng = np.random.default_rng(seed)
    recs = []
    for i in range(n):
        lab = planes(zs=(6, 12, 18))
        pred = lab > 0
        if i % bridge_every == 0:
            pred[6:19, 15:17, 15:17] = True
        pred &= rng.random(pred.shape) > 0.05 * (i % 3)
        recs.append(C.score_cube(lab, {"zyx": pred}, cube_id=f"c{i}", dilate_k=0))
    return recs


@unittest.skipUnless(np is not None, "numpy missing")
class BootstrapTest(unittest.TestCase):
    def test_reproducible_with_a_seed(self):
        recs = _records()
        a = C.aggregate(recs, draws=300, seed=5)
        b = C.aggregate(recs, draws=300, seed=5)
        self.assertEqual(a, b)
        c = C.aggregate(recs, draws=300, seed=6)
        self.assertNotEqual(a["sources"]["zyx"]["dice"]["ci95"], c["sources"]["zyx"]["dice"]["ci95"])
        d = a["sources"]["zyx"]["dice"]
        self.assertLessEqual(d["ci95"][0], d["point"])
        self.assertLessEqual(d["point"], d["ci95"][1])
        m = a["sources"]["zyx"]["merges"]
        self.assertAlmostEqual(m["point"], np.mean([r["orientations"]["zyx"]["merges"] for r in recs]))

    def test_paired_comparison(self):
        recs = _records()
        same = C.paired(recs, recs, "dice", draws=300, seed=1)
        self.assertEqual(same["difference"], 0.0)
        self.assertEqual(same["ci95"], [0.0, 0.0])
        worse = _records(bridge_every=1)
        p = C.paired(worse, list(reversed(recs)), "merges", draws=300, seed=1)   # order does not matter
        self.assertGreater(p["difference"], 0)
        self.assertGreater(p["ci95"][0], 0)
        self.assertLess(p["share_draws_diff_at_most_0"], 0.05)
        self.assertEqual(p, C.paired(worse, recs, "merges", draws=300, seed=1))

    def test_paired_refuses_different_cubes(self):
        recs = _records()
        with self.assertRaises(C.CubeScoreError):
            C.paired(recs, recs[:-1], "dice", draws=200)
        with self.assertRaises(C.CubeScoreError):
            C.paired(recs, recs + recs[:1], "dice", draws=200)
        with self.assertRaises(C.CubeScoreError):
            C.aggregate(recs[:1], draws=200)
        with self.assertRaises(C.CubeScoreError):
            C.aggregate(recs, draws=10)

    def test_swapped_and_control_sources(self):
        recs = []
        for i in range(4):
            lab = planes(zs=(6, 10, 14))
            sw = C.from_scan_frame(np, lab > 0, "yzx")
            if i % 2:
                sw = np.zeros_like(sw)
            recs.append(C.score_cube(lab, {"zyx": lab > 0, "yzx": sw}, cube_id=f"c{i}"))
        a = C.aggregate(recs, draws=200, seed=0)
        self.assertEqual(set(a["sources"]), {"zyx", "yzx", "swapped", "control:dilated_label"})
        self.assertEqual(a["draws"], 200)
        self.assertAlmostEqual(a["sources"]["swapped"]["dice"]["point"], 0.5)
        p = C.paired(recs, recs, "merges", "zyx", "control:dilated_label", draws=200)
        self.assertLess(p["difference"], 0)


@unittest.skipUnless(np is not None, "numpy missing")
class CommandLineTest(unittest.TestCase):
    def run_cli(self, argv):
        p = argparse.ArgumentParser()
        C.build_parser(p)
        args = p.parse_args(argv)
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = C.cmd_cubescore(args)
        return status, out.getvalue(), err.getvalue()

    def test_score_and_compare(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            cubes = []
            rng = np.random.default_rng(0)
            for i in range(3):
                lab = planes(zs=(6, 12, 18))
                prob = (lab > 0).astype(np.float32) * 0.9
                if i == 0:
                    prob[6:19, 15:17, 15:17] = 0.8
                np.save(d / f"lab{i}.npy", lab)
                np.save(d / f"ct{i}.npy", rng.normal(size=lab.shape).astype(np.float32))
                np.save(d / f"p{i}.npy", prob)
                np.save(d / f"s{i}.npy", C.from_scan_frame(np, (prob * 255).astype(np.uint8), "yzx"))
                cubes.append({"id": f"c{i}", "label": f"lab{i}.npy", "ct": f"ct{i}.npy",
                              "predictions": {"zyx": f"p{i}.npy", "yzx": {"path": f"s{i}.npy"}}})
            (d / "m.json").write_text(json.dumps({"cubes": cubes}))
            status, text, err = self.run_cli(["score", str(d / "m.json"), "--out", str(d / "a.json"),
                                              "--draws", "200"])
            self.assertEqual(status, 0, err)
            self.assertIn("control:ct_threshold", text)
            res = json.loads((d / "a.json").read_text())
            self.assertEqual(len(res["cubes"]), 3)
            self.assertEqual(res["cubes"][0]["orientations"]["zyx"]["merges"], 3)
            self.assertEqual(res["cubes"][1]["orientations"]["yzx"]["dice"], 1.0)
            self.assertEqual(res["aggregate"]["sources"]["zyx"]["merges"]["point"], 1.0)
            status, _, err = self.run_cli(["score", str(d / "m.json"), "--out", str(d / "b.json"), "--draws", "200",
                                           "--match-volume-of", str(d / "a.json"), "--numpy-only"])
            self.assertEqual(status, 0, err)
            b = json.loads((d / "b.json").read_text())
            self.assertEqual(b["settings"]["components"], "numpy")
            self.assertEqual(b["cubes"][2]["orientations"]["zyx"]["frac"],
                             res["cubes"][2]["orientations"]["zyx"]["fg_frac"])
            status, text, err = self.run_cli(["compare", str(d / "a.json"), str(d / "a.json"), "--metric", "merges",
                                              "--b", "control:ct_threshold", "--draws", "200", "--json"])
            self.assertEqual(status, 0, err)
            self.assertEqual(json.loads(text)["a"]["point"], 1.0)
            status, _, err = self.run_cli(["score", str(d / "m.json"), "--connectivity", "6", "--out",
                                           str(d / "c.json"), "--draws", "200"])
            self.assertEqual(status, 0, err)
            status, _, err = self.run_cli(["compare", str(d / "a.json"), str(d / "c.json"), "--draws", "200"])
            self.assertEqual(status, 2)
            self.assertIn("define the metrics differently", err)
            cubes[0]["predictions"]["zyx"] = "s0.npy"          # wrong shape for zyx
            (d / "bad.json").write_text(json.dumps({"cubes": cubes}))
            status, _, err = self.run_cli(["score", str(d / "bad.json")])
            self.assertEqual(status, 2)
            self.assertIn("shape", err)


def full_planes(shape=(28, 20, 20), zs=(10,)):
    """Planes spanning the whole y-x extent, so in-plane dilation adds nothing inside the cube."""
    lab = np.zeros(shape, np.uint8)
    for z in zs:
        lab[z] = 1
    return lab


@unittest.skipUnless(np is not None, "numpy missing")
class GateEvalMetricTest(unittest.TestCase):
    """The rules of ShribyrLabs' gate_eval.py (75a7cf4c) on cubes with known answers."""

    def test_dice_label_is_dilated_before_the_crop(self):
        lab = full_planes(zs=(3,))                 # only outside a crop of 4
        pred = full_planes(zs=(4,)).astype(bool)   # the first plane inside the crop
        r = C.score_cube(lab, {"zyx": pred}, crop=4, dice_dilate=1, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["dice_tol"], 1.0)       # the dilated label reaches z = 4 before the crop
        self.assertEqual(r["dice"], 0.0)           # the exact label holds nothing inside the crop
        # dilating after the crop would see no label at all
        cropped_then_dilated = C.dilate(C.crop_border(lab > 0, 4), 1)
        self.assertEqual(int(cropped_then_dilated.sum()), 0)

    def test_dice_tol_is_against_the_once_dilated_label(self):
        lab = full_planes(zs=(10,))
        pred = full_planes(zs=(11,)).astype(bool)  # one voxel off: inside the 6-cross dilation
        r = C.score_cube(lab, {"zyx": pred}, crop=2, dice_dilate=1, dilate_k=0)["orientations"]["zyx"]
        self.assertAlmostEqual(r["dice_tol"], 2 * 1 / (1 + 3))   # |P| one plane, |D| three planes
        self.assertEqual(r["dice"], 0.0)
        far = full_planes(zs=(12,)).astype(bool)   # two voxels off: outside one dilation
        r = C.score_cube(lab, {"zyx": far}, crop=2, dice_dilate=1, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["dice_tol"], 0.0)

    def test_crop_applies_to_every_array_before_binarizing(self):
        lab = full_planes(shape=(30, 24, 24), zs=(12,))
        prob = np.where(lab > 0, 0.6, 0.01).astype(np.float32)
        prob[:3] = 0.99                            # a bright border the crop removes
        prob[-3:] = 0.99
        n_in = 24 * 18 * 18
        f = float((C.crop_border(lab, 3) > 0).sum()) / n_in
        r = C.score_cube(lab, {"zyx": prob}, fracs={"zyx": f}, crop=3, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["n_voxels"], n_in)
        self.assertEqual(r["dice"], 1.0)           # the quantile was taken on the crop, not the whole cube
        whole = C.binarize(prob, frac=f * n_in / prob.size)
        self.assertLess(C.dice(C.crop_border(whole, 3), C.crop_border(lab > 0, 3)), 0.5)
        ct = (lab * 100 + 1).astype(np.float32)
        ct[:3] = 1000
        r = C.score_cube(lab, {"zyx": prob}, ct=ct, crop=3, dilate_k=0)
        self.assertEqual(r["controls"]["ct_threshold"]["zyx"]["n_voxels"], n_in)

    def test_reference_sets_the_volume_per_view_with_inclusive_threshold(self):
        rng = np.random.default_rng(4)
        lab = planes(shape=(24, 28, 30), zs=(8, 14))
        ref_zyx = rng.random(lab.shape).astype(np.float32) * 0.19
        ref_zyx[8] = 0.2                           # exactly 0.2 counts (>=)
        ref_yzx = np.zeros(lab.shape, np.float32)
        ref_yzx[8:16] = 0.5                        # a different volume in the swapped view
        refs = {"zyx": ref_zyx, "yzx": C.from_scan_frame(np, ref_yzx, "yzx")}
        arm = rng.random(lab.shape).astype(np.float32)
        preds = {"zyx": arm, "yzx": C.from_scan_frame(np, arm, "yzx")}
        r = C.score_cube(lab, preds, references=refs, crop=2, dilate_k=0)
        for key, ref in (("zyx", ref_zyx), ("yzx", ref_yzx)):
            rc = C.crop_border(ref, 2)
            vol = float((rc >= 0.2).mean())
            self.assertAlmostEqual(r["reference"][key]["frac"], vol)
            o = r["orientations"][key]
            self.assertAlmostEqual(o["frac"], vol, places=8)
            ac = C.crop_border(arm, 2)
            th = float(np.quantile(ac, 1 - vol))
            self.assertAlmostEqual(o["level"], th)
            self.assertEqual(o["fg_voxels"], int((ac >= th).sum()))
        self.assertNotEqual(r["reference"]["zyx"]["frac"], r["reference"]["yzx"]["frac"])
        with self.assertRaises(C.CubeScoreError):  # the reference must hold the same views
            C.score_cube(lab, preds, references={"zyx": ref_zyx})
        with self.assertRaises(C.CubeScoreError):  # a binary reference is not probabilities
            C.score_cube(lab, {"zyx": arm}, references={"zyx": ref_zyx >= 0.2})

    def test_ct_control_uses_each_views_own_fraction(self):
        """Each view's CT control is taken at that view's own volume, not at the as-scanned one."""
        rng = np.random.default_rng(5)
        lab = planes(shape=(24, 28, 30), zs=(6, 12, 18))
        ct = rng.random(lab.shape).astype(np.float32) + 0.7 * (lab > 0)
        ref_zyx = np.where(lab > 0, 0.9, 0.0).astype(np.float32)            # about 3 planes of volume
        ref_yzx = np.zeros(lab.shape, np.float32)
        ref_yzx[5:12] = 0.9                                                  # a much larger volume when swapped
        refs = {"zyx": ref_zyx, "yzx": C.from_scan_frame(np, ref_yzx, "yzx")}
        ctp = ct / ct.max()                        # a "model" that is only a CT threshold
        preds = {"zyx": ctp, "yzx": C.from_scan_frame(np, ctp, "yzx")}
        r = C.score_cube(lab, preds, ct=ct, references=refs, crop=2, dilate_k=0)
        ctl = r["controls"]["ct_threshold"]
        for key in ("zyx", "yzx"):
            self.assertEqual(ctl[key]["frac_source"], "reference")
            self.assertAlmostEqual(ctl[key]["frac"], r["reference"][key]["frac"], places=8)
            # matched per view, the CT-only model ties its own view's control exactly: it cannot beat it
            self.assertEqual(r["orientations"][key]["fg_voxels"], ctl[key]["fg_voxels"])
            self.assertEqual(r["orientations"][key]["dice"], ctl[key]["dice"])
        self.assertGreater(ctl["yzx"]["fg_voxels"], 2 * ctl["zyx"]["fg_voxels"])
        self.assertNotEqual(ctl["yzx"]["dice"], ctl["zyx"]["dice"])
        # without a reference (--ct-frac pred) each view still takes its own prediction's fraction
        small = np.where(lab > 0, 0.9, 0.0).astype(np.float32)
        big = np.zeros(lab.shape, np.float32)
        big[4:14] = 0.9
        r = C.score_cube(lab, {"zyx": small, "yzx": C.from_scan_frame(np, big, "yzx")}, ct=ct, dilate_k=0)
        for key in ("zyx", "yzx"):
            self.assertEqual(r["controls"]["ct_threshold"][key]["fg_voxels"], r["orientations"][key]["fg_voxels"])

    def test_paired_swapped_against_its_own_view_control(self):
        recs = []
        rng = np.random.default_rng(6)
        for i in range(4):
            lab = planes(shape=(20, 24, 26), zs=(5, 10, 15))
            ct = rng.random(lab.shape).astype(np.float32) + 0.5 * (lab > 0)
            ref_yzx = np.zeros(lab.shape, np.float32)
            ref_yzx[3:9 + i] = 0.9
            refs = {"zyx": np.where(lab > 0, 0.9, 0.0).astype(np.float32), "yzx": C.from_scan_frame(np, ref_yzx, "yzx")}
            ctp = ct / ct.max()
            recs.append(C.score_cube(lab, {"zyx": ctp, "yzx": C.from_scan_frame(np, ctp, "yzx")}, ct=ct,
                                     references=refs, cube_id=f"c{i}", dilate_k=0))
        p = C.paired(recs, recs, "dice", "swapped", "control:ct_threshold", draws=200, seed=0)
        self.assertEqual(p["b"]["source"], "control:ct_threshold:yzx")
        self.assertEqual(p["difference"], 0.0)

    def test_only_yzx_is_swapped_and_missing_swapped_refuses(self):
        lab = planes(shape=(20, 26, 30))
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(lab, {"xzy": C.from_scan_frame(np, lab > 0, "xzy")})
        with self.assertRaises(C.CubeScoreError):
            C.parse_source("xyz")
        self.assertEqual(C.parse_source("swapped"), ("view", None, "yzx"))
        self.assertEqual(C.orientation_perm("yzx"), (1, 0, 2))
        recs = [C.score_cube(lab, {"zyx": lab > 0}, cube_id=f"c{i}", dilate_k=0) for i in range(3)]
        self.assertNotIn("swapped", C.aggregate(recs, draws=200)["sources"])
        with self.assertRaises(C.CubeScoreError):
            C.per_cube(recs, "swapped", "dice")
        with self.assertRaises(C.CubeScoreError):
            C.paired(recs, recs, "dice", "swapped", "zyx", draws=200)

    def test_merges_are_26_connected_and_sheets_counted_inside_the_crop(self):
        lab = np.zeros((24, 32, 32), np.uint8)
        corner = np.zeros(lab.shape, bool)
        corner[8, 4:16, 4:16] = True
        corner[9, 16:28, 16:28] = True             # meets the first square only at a corner (26-neighbors)
        lab3 = np.zeros_like(lab)
        lab3[8, 4:16, 4:16] = 1                    # sheet A, 144 voxels
        lab3[9, 16:28, 16:28] = 2                  # sheet B, 144 voxels
        r = C.score_cube(lab3, {"zyx": corner}, dilate_k=0, label_instances=True, min_sheet_vox=100,
                         connectivity=26)["orientations"]["zyx"]
        self.assertEqual((r["n_pieces"], r["merges"]), (1, 1))
        r = C.score_cube(lab3, {"zyx": corner}, dilate_k=0, label_instances=True, min_sheet_vox=100,
                         connectivity=6)["orientations"]["zyx"]
        self.assertEqual((r["n_pieces"], r["merges"]), (2, 0))
        # a 24 x 24 sheet (576 voxels) keeps 18 x 18 = 324 inside a crop of 6: not a counted sheet there
        big = planes(shape=(24, 30, 30), zs=(8, 14), lo=3, hi=27)
        self.assertEqual(C.score_cube(big, {"zyx": big > 0}, dilate_k=0)["orientations"]["zyx"]["n_sheets"], 2)
        self.assertEqual(C.score_cube(big, {"zyx": big > 0}, dilate_k=0, crop=6)["orientations"]["zyx"]["n_sheets"],
                         0)

    def test_cover_of_exactly_thirty_percent_merges(self):
        lab = np.zeros((16, 30, 30), np.uint8)
        lab[4, 0:20, 0:30] = 1                     # 600 voxels
        lab[8, 0:20, 0:30] = 1
        pred = np.zeros(lab.shape, bool)
        pred[4, 0:6, 0:30] = True                  # 180 voxels: exactly 0.3 of the lower sheet
        pred[8, 0:6, 0:30] = True
        pred[5:8, 2, 2] = True                     # one piece
        r = C.score_cube(lab, {"zyx": pred}, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual((r["n_pieces"], r["merges"]), (1, 1))
        pred[4, 5, :] = False                      # 150 voxels: 0.25
        r = C.score_cube(lab, {"zyx": pred}, dilate_k=0)["orientations"]["zyx"]
        self.assertEqual(r["merges"], 0)

    def test_numpy_components_match_a_flood_fill(self):
        """The run-based union-find against a plain breadth-first flood fill, numbering in raster order."""
        rng = np.random.default_rng(11)
        for conn in C.CONNECTIVITY:
            offs = [d for d in C._offsets(conn)] + [tuple(-c for c in d) for d in C._offsets(conn)]
            for density in (0.15, 0.3, 0.5):
                m = rng.random((9, 11, 13)) < density
                want = np.zeros(m.shape, np.int32)
                n = 0
                for v in zip(*np.nonzero(m)):        # raster order
                    if want[v]:
                        continue
                    n += 1
                    want[v] = n
                    stack = [v]
                    while stack:
                        z, y, x = stack.pop()
                        for dz, dy, dx in offs:
                            w = (z + dz, y + dy, x + dx)
                            if all(0 <= a < b for a, b in zip(w, m.shape)) and m[w] and not want[w]:
                                want[w] = n
                                stack.append(w)
                got, k = C.label_components(m, conn, use_scipy=False)
                self.assertEqual(k, n)
                self.assertTrue(np.array_equal(got, want), (conn, density))

    def test_numpy_components_on_a_known_pattern(self):
        m = np.zeros((6, 6, 6), bool)
        m[0, 0, 0] = m[1, 1, 1] = True             # diagonal neighbors
        m[4, 4, 4] = m[4, 4, 5] = True             # face neighbors
        m[2, 4, 0] = m[3, 5, 0] = True             # edge neighbors
        for conn, want in ((6, 5), (18, 4), (26, 3)):
            lab, n = C.label_components(m, conn, use_scipy=False)
            self.assertEqual(n, want)
            self.assertEqual(lab[0, 0, 0], 1)      # raster order of first voxel


@unittest.skipUnless(np is not None, "numpy missing")
class ProbabilityAndTiesTest(unittest.TestCase):
    def test_matching_needs_probabilities(self):
        lab = planes()
        with self.assertRaises(C.CubeScoreError):  # logits
            C.score_cube(lab, {"zyx": lab.astype(np.float32) * 5 - 2}, fracs={"zyx": 0.1})
        with self.assertRaises(C.CubeScoreError):  # a binary map stored as float
            C.score_cube(lab, {"zyx": lab.astype(np.float32)}, fracs={"zyx": 0.1})
        with self.assertRaises(C.CubeScoreError):  # a thresholded uint8 map (0 and 255)
            C.score_cube(lab, {"zyx": lab * 255}, fracs={"zyx": 0.1})
        r = C.score_cube(lab, {"zyx": lab * 200}, fracs={"zyx": float((lab > 0).mean())}, dilate_k=0)
        self.assertEqual(r["orientations"]["zyx"]["dice"], 1.0)
        self.assertEqual(r["orientations"]["zyx"]["scale"], 255.0)

    def test_keep_refuses_a_large_tie_overshoot_and_rank_is_exact(self):
        a = np.zeros((10, 10, 10), np.uint8)
        a[:5] = 128                                # half the cube at one value
        a[0, 0, :3] = 200
        with self.assertRaises(C.CubeScoreError):
            C.score_cube(planes(shape=(10, 10, 10), zs=(4,), lo=1, hi=9), {"zyx": a}, fracs={"zyx": 0.1})
        m, info = C.binarize_info(a, frac=0.1, ties="rank")
        self.assertEqual(int(m.sum()), 100)
        self.assertEqual(info["tie_broken"], 97)
        m2, _ = C.binarize_info(a, frac=0.1, ties="rank")
        self.assertTrue(np.array_equal(m, m2))     # fixed tie-break
        v = np.random.default_rng(0).random((10, 10, 10)).astype(np.float32)
        m, info = C.binarize_info(v, frac=0.1, ties="keep", refuse_miss=True)
        self.assertLessEqual(abs(int(m.sum()) - 100), 1)    # float maps: numpy.quantile's rule, within a voxel

    def test_uint8_ct_control_is_scored_and_its_ties_are_reported(self):
        rng = np.random.default_rng(2)
        lab = planes(zs=(4, 10, 16))
        ct = (rng.random(lab.shape) * 4).astype(np.uint8) + 100 * (lab > 0).astype(np.uint8)
        prob = np.where(lab > 0, 0.9, 0.05) + rng.random(lab.shape) * 0.01
        r = C.score_cube(lab, {"zyx": prob.astype(np.float32)}, ct=ct, cube_id="a",
                         fracs={"zyx": 0.02}, dilate_k=0)
        c = r["controls"]["ct_threshold"]["zyx"]
        self.assertGreater(c["excess_voxels"], 0)  # gate_eval's >= quantile keeps every tie on raw CT
        self.assertTrue(any(w["source"] == "control:ct_threshold:zyx" for w in C.tie_warnings([r])))


@unittest.skipUnless(np is not None, "numpy missing")
class BootstrapClusterTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual((C.DEFAULTS["draws"], C.DEFAULTS["seed"]), (10000, 0))
        p = argparse.ArgumentParser()
        C.build_parser(p)
        a = p.parse_args(["score", "m.json"])
        self.assertEqual((a.draws, a.seed, a.cluster), (10000, 0, "cube"))
        a = p.parse_args(["compare", "a.json", "b.json"])
        self.assertEqual((a.draws, a.seed, a.cluster), (10000, 0, "cube"))

    def test_resampling_is_by_cluster(self):
        w = C._weights(np, np.array([0, 0, 1, 1, 2]), 300, 0)
        self.assertTrue(np.array_equal(w[:, 0], w[:, 1]))
        self.assertTrue(np.array_equal(w[:, 2], w[:, 3]))
        self.assertTrue(np.all(w[:, [0, 2, 4]].sum(axis=1) == 3))   # three clusters drawn per resample
        recs = _records(n=6)
        for i, r in enumerate(recs):
            r["chunk"] = f"{i // 2 * 2}.0.0"      # pairs of cubes share a superblock
        self.assertEqual(len(set(C.cluster_labels(recs, "superblock"))), 3)
        self.assertEqual(C.cluster_labels(recs, "cube"), [r["cube"] for r in recs])
        a = C.aggregate(recs, draws=200, seed=1, cluster="superblock")
        self.assertEqual(a["n_clusters"], 3)
        p = C.paired(recs, recs, "dice", draws=200, seed=1, cluster="superblock")
        self.assertEqual(p["n_clusters"], 3)
        with self.assertRaises(C.CubeScoreError):
            C.cluster_labels(recs, "field")         # no manifest cluster
        other = [dict(r) for r in recs]
        other[0]["chunk"] = "40.0.0"
        with self.assertRaises(C.CubeScoreError):
            C.paired(recs, other, "dice", draws=200, cluster="superblock")

    def test_paired_refuses_different_references(self):
        lab = planes(zs=(6, 12, 18))
        rng = np.random.default_rng(3)
        arm = rng.random(lab.shape).astype(np.float32)
        r1, r2 = [], []
        for i in range(3):
            ref = np.where(lab > 0, 0.9, 0.0).astype(np.float32)
            r1.append(C.score_cube(lab, {"zyx": arm}, references={"zyx": ref}, cube_id=f"c{i}", dilate_k=0))
            ref2 = ref.copy()
            ref2[0, 0, 0] = 0.1
            r2.append(C.score_cube(lab, {"zyx": arm}, references={"zyx": ref2}, cube_id=f"c{i}", dilate_k=0))
        self.assertEqual(C.paired(r1, r1, "dice", draws=200)["checked"]["reference_sha256"], 3)
        with self.assertRaises(C.CubeScoreError):
            C.paired(r1, r2, "dice", draws=200)


@unittest.skipUnless(np is not None, "numpy missing")
class PresetCommandLineTest(unittest.TestCase):
    def parse(self, argv):
        p = argparse.ArgumentParser()
        C.build_parser(p)
        return p.parse_args(argv)

    def test_preset_sets_gate_eval_and_refuses_a_clash(self):
        a = self.parse(["score", "m.json", "--preset", "gate_eval"])
        C.apply_preset(a)
        self.assertEqual((a.crop, a.dice_dilate, a.reference_threshold, a.ties), (16, 1, 0.2, "keep"))
        a = self.parse(["score", "m.json", "--preset", "gate_eval", "--crop", "8"])
        with self.assertRaises(C.CubeScoreError):
            C.apply_preset(a)

    def test_manifest_reference_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rng = np.random.default_rng(7)
            cubes = []
            for i in range(3):
                lab = full_planes(shape=(40, 40, 40), zs=(12, 20, 28))
                ref = np.clip(np.where(lab > 0, 0.8, 0.05) + rng.normal(0, 0.05, lab.shape), 0, 1).astype(np.float32)
                arm = np.clip(np.where(lab > 0, 0.7, 0.1) + rng.normal(0, 0.1, lab.shape), 0, 1).astype(np.float32)
                ct = (rng.random(lab.shape) * 50 + 100 * (lab > 0)).astype(np.float32)
                for name, a in (("lab", lab), ("ct", ct), ("ref", ref), ("arm", arm)):
                    np.save(d / f"{name}{i}.npy", a)
                    if name in ("ref", "arm"):
                        np.save(d / f"{name}{i}_s.npy", C.from_scan_frame(np, a, "yzx"))
                cubes.append({"id": f"c{i}", "label": f"lab{i}.npy", "ct": f"ct{i}.npy",
                              "reference": {"zyx": f"ref{i}.npy", "yzx": f"ref{i}_s.npy"},
                              "predictions": {"zyx": f"arm{i}.npy", "yzx": f"arm{i}_s.npy"}})
            (d / "m.json").write_text(json.dumps({"cubes": cubes}))
            args = self.parse(["score", str(d / "m.json"), "--preset", "gate_eval", "--draws", "10000",
                               "--out", str(d / "a.json")])
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = C.cmd_cubescore(args)
            self.assertEqual(status, 0, err.getvalue())
            res = json.loads((d / "a.json").read_text())
            s = res["settings"]
            self.assertEqual((s["crop"], s["dice_dilate"], s["reference"], s["reference_threshold"], s["ct_frac"]),
                             (16, 1, "manifest", 0.2, "reference"))
            self.assertEqual((res["aggregate"]["draws"], res["aggregate"]["seed"]), (10000, 0))
            cube = res["cubes"][0]
            self.assertEqual(cube["scored_shape"], [8, 8, 8])
            self.assertIn("control:ct_threshold:yzx", res["aggregate"]["sources"])
            self.assertIn("swapped", res["aggregate"]["sources"])
            for k in ("zyx", "yzx"):
                self.assertAlmostEqual(cube["orientations"][k]["frac"], cube["reference"][k]["frac"])
            del cubes[1]["reference"]
            (d / "bad.json").write_text(json.dumps({"cubes": cubes}))
            with self.assertRaises(C.CubeScoreError):
                C.score_manifest(d / "bad.json", draws=200)
            for c in cubes:
                c.pop("reference", None)
            (d / "none.json").write_text(json.dumps({"cubes": cubes}))
            with self.assertRaises(C.CubeScoreError):
                C.score_manifest(d / "none.json", draws=200, preset="gate_eval", crop=16, dice_dilate=1)


@unittest.skipUnless(np is not None, "numpy missing")
class RefusalTest(unittest.TestCase):
    """What a stranger may hand it by mistake: each case ends in an error, never in a score."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.lab = planes(zs=(6, 12, 18))
        self.prob = (self.lab * 0.9).astype(np.float32)
        self.cubes = []
        for i in range(2):
            self.save(f"lab{i}", self.lab)
            self.save(f"p{i}", self.prob)
            self.cubes.append({"id": f"c{i}", "label": f"lab{i}.npy", "predictions": {"zyx": f"p{i}.npy"}})

    def save(self, name, a):
        np.save(self.d / f"{name}.npy", a)

    def cli(self, *argv):
        p = argparse.ArgumentParser()
        C.build_parser(p)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = C.cmd_cubescore(p.parse_args([str(a) for a in argv]))
        return code, out.getvalue(), err.getvalue()

    def score(self, *extra, manifest=None):
        (self.d / "m.json").write_text(json.dumps(manifest or {"cubes": self.cubes}))
        return self.cli("score", self.d / "m.json", "--draws", 100, *extra)

    def refused(self, text, *extra, manifest=None):
        code, out, err = self.score(*extra, manifest=manifest)
        self.assertEqual((code, out), (2, ""), text)
        self.assertIn(text, err)

    def test_the_clean_case_scores(self):
        code, out, err = self.score()
        self.assertEqual(code, 0, err)
        self.assertIn("dice 1.0000", out)

    def test_nothing_to_score(self):
        blank = np.zeros_like(self.lab)
        self.save("lab1", blank)
        self.refused("nothing to score")
        self.save("lab1", np.full_like(self.lab, 2))
        self.refused("nothing to score", manifest={"cubes": self.cubes, "ignore_value": 2})
        self.save("lab1", self.lab)
        self.save("p1", blank.astype(np.float32))
        code, out, _ = self.score("--json")
        self.assertEqual((code, json.loads(out)["empty_predictions"]), (0, [{"cube": "c1", "view": "zyx"}]))
        self.assertIn("empty in 1 cube", self.score()[1])
        self.save("p0", blank.astype(np.float32))
        self.refused("empty in every cube")
        self.save("p0", self.lab)                  # 0 and 1 as uint8, not marked as a mask
        self.refused("mask")
        self.save("lab0", np.zeros((0, 4, 4), np.uint8))
        self.save("p0", np.zeros((0, 4, 4), np.float32))
        self.refused("nothing to score")

    def test_nan_and_infinite_values(self):
        for bad in (np.nan, np.inf):
            for name in ("p0", "lab0", "ct0"):
                a = self.prob.copy() if name != "lab0" else self.lab.astype(np.float32)
                a[0, 0, 0] = bad
                self.save("p0", self.prob)
                self.save("lab0", self.lab)
                for i in range(2):
                    self.save(f"ct{i}", self.prob)
                    self.cubes[i]["ct"] = f"ct{i}.npy"
                self.save(name, a)
                self.refused("NaN or infinite")
        self.save("p0", np.full_like(self.prob, np.nan))
        self.save("ct0", self.prob)
        self.refused("NaN or infinite")
        self.cubes[0]["predictions"]["zyx"] = {"path": "p0.npy", "mask": True}      # NaN is not 0, so it would count
        self.refused("NaN or infinite")

    def test_files(self):
        raw = (self.d / "p0.npy").read_bytes()
        for data in (raw[:-100], b""):
            (self.d / "p0.npy").write_bytes(data)
            self.refused("cannot read")
        (self.d / "p0.npy").unlink()
        self.refused("does not exist")
        (self.d / "z.zarr").mkdir()
        (self.d / "z.zarr" / ".zarray").write_text(json.dumps(
            {"shape": [24, 32, 32], "chunks": [24, 32, 32], "dtype": "|u1", "fill_value": 200, "order": "C",
             "filters": None, "compressor": None, "zarr_format": 2}))
        self.cubes[0]["predictions"]["zyx"] = "z.zarr"
        self.refused("holds no chunk")
        (self.d / "z.zarr" / "0.0.0").write_bytes((self.lab * 200).tobytes())
        self.assertEqual(self.score()[0], 0)

    def test_a_cut_tiff(self):
        try:
            import tifffile
        except ImportError:  # pragma: no cover
            self.skipTest("tifffile missing")
        f = self.d / "p0.tif"
        tifffile.imwrite(f, self.prob)
        self.cubes[0]["predictions"]["zyx"] = "p0.tif"
        self.assertEqual(self.score()[0], 0)
        f.write_bytes(f.read_bytes()[:20000])
        self.refused("cannot read")

    def test_scale_and_label_values(self):
        for dtype in (np.float32, np.int32):
            self.save("p0", (self.prob * 255).astype(dtype))
            self.refused("scale")
        self.save("p0", self.prob)
        two = self.lab.copy()
        two[12] = 2
        self.save("lab0", two)
        self.refused("2 different positive values")
        code, _, err = self.score(manifest={"cubes": self.cubes, "label_instances": True})
        self.assertEqual(code, 0, err)
        code, _, err = self.score(manifest={"cubes": self.cubes, "ignore_value": 2})
        self.assertEqual(code, 0, err)
        self.refused("ignore_value", manifest={"cubes": self.cubes, "ignore_value": "2"})

    def test_uneven_cubes(self):
        self.save("s0", C.from_scan_frame(np, self.prob, "yzx"))
        self.cubes[0]["predictions"]["yzx"] = "s0.npy"
        self.refused("different views")
        del self.cubes[0]["predictions"]["yzx"]
        self.cubes[0]["ct"] = "p0.npy"
        self.refused("some cubes name a CT")
        self.save("flat", np.zeros_like(self.prob))
        for c in self.cubes:
            c["ct"] = "flat.npy"
        self.refused("one value")

    def test_settings(self):
        for extra in (["--threshold", "nan"], ["--threshold", 2], ["--merge-cover", 0], ["--fragment-cover", 1.5],
                      ["--min-sheet-vox", 0], ["--seed", -1], ["--draws", 5], ["--crop", 12]):
            self.assertEqual(self.score(*extra)[0], 2, extra)
        with self.assertRaises(C.CubeScoreError) as cm:      # a preset named, its settings not used
            C.score_manifest(self.d / "m.json", preset="gate_eval")
        self.assertIn("crop", str(cm.exception))
        for man in ([], {"cubes": []}, {"cubes": ["a"]}, {"cubes": [{"id": "a"}]},
                    {"cubes": [{"id": "a", "label": 5, "predictions": {"zyx": "p0.npy"}}]}):
            self.assertEqual(self.score(manifest=man or {"x": 1})[0], 2, man)

    def test_output_files(self):
        out = self.d / "out.json"
        self.assertEqual(self.score("--out", out)[0], 0)
        kept = out.read_bytes()
        self.refused("exists", "--out", out)
        self.assertEqual(out.read_bytes(), kept)
        self.assertEqual(self.score("--out", out, "--overwrite")[0], 0)
        for f in ("lab0.npy", "p1.npy", "m.json"):
            before = (self.d / f).read_bytes()
            self.refused("may not replace", "--out", self.d / f, "--overwrite")
            self.assertEqual((self.d / f).read_bytes(), before)
        code, _, err = self.cli("compare", out, out, "--b", "control:dilated_label", "--draws", 100, "--out", out,
                                "--overwrite")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.read_text())["tool"], "kit cubescore")

    def test_compare_with_nothing_to_compare(self):
        a, b = self.d / "a.json", self.d / "b.json"
        self.assertEqual(self.score("--out", a)[0], 0)
        code, _, err = self.cli("compare", a, a, "--draws", 100)
        self.assertEqual(code, 2)
        self.assertIn("nothing to compare", err)
        data = json.loads(a.read_text())
        for c in data["cubes"]:
            c["orientations"]["zyx"].update(dice=0.0, merges=None, fg_voxels=0)
        b.write_text(json.dumps(data))
        for metric in ("dice", "merges"):
            for pair in ((a, b), (b, a), (b, b)):
                code, out, err = self.cli("compare", *pair, "--metric", metric, "--draws", 100)
                self.assertEqual((code, out), (2, ""), (metric, pair))
                self.assertIn("nothing to compare", err)

    def test_compare_uses_only_cubes_defined_on_both_sides(self):
        recs = _records(n=4)
        other = json.loads(json.dumps(recs))
        other[0]["orientations"]["zyx"].update(merges=None, fg_voxels=0, dice=0.0)
        p = C.paired(recs, other, "merges", draws=100)
        self.assertEqual((p["n_cubes"], p["n_cubes_compared"], p["difference"]), (4, 3, 0.0))
        self.assertGreater(C.paired(recs, other, "dice", draws=100)["difference"], 0)


@unittest.skipUnless(np is not None, "numpy missing")
class UnmatchedMaskTest(unittest.TestCase):
    """--unmatched-masks: a binary cut mask scored as given beside a reference."""

    def setUp(self):
        rng = np.random.default_rng(11)
        self.lab = full_planes(shape=(40, 40, 40), zs=(12, 20, 28))
        self.ref = np.clip(np.where(self.lab > 0, 0.8, 0.05) + rng.normal(0, 0.05, self.lab.shape), 0, 1)
        self.ref = self.ref.astype(np.float32)
        self.refs = {"zyx": self.ref, "yzx": C.from_scan_frame(np, self.ref, "yzx")}
        self.mask = np.zeros(self.lab.shape, bool)
        self.mask[12] = True
        self.mask[20, :20] = True                  # half a sheet: fewer voxels than the reference's volume
        self.masks = {"zyx": self.mask, "yzx": C.from_scan_frame(np, self.mask, "yzx")}

    def test_refused_without_the_flag(self):
        with self.assertRaises(C.CubeScoreError) as cm:
            C.score_cube(self.lab, self.masks, references=self.refs, masks=("zyx", "yzx"), crop=2, dilate_k=0)
        self.assertIn("--unmatched-masks", str(cm.exception))

    def test_scored_as_given_and_equal_to_its_instance_map(self):
        r = C.score_cube(self.lab, self.masks, references=self.refs, masks=("zyx", "yzx"), crop=2, dilate_k=0,
                         dice_dilate=1, unmatched_masks=True)
        inst = {k: C.Instances(C.label_components(v, 26)[0]) for k, v in self.masks.items()}
        r_inst = C.score_cube(self.lab, inst, references=self.refs, crop=2, dilate_k=0, dice_dilate=1)
        for key in ("zyx", "yzx"):
            o = r["orientations"][key]
            self.assertIs(o["matched"], False)
            self.assertNotIn("frac", o)
            self.assertEqual(o["fg_voxels"], int(C.crop_border(self.mask, 2).sum()))
            self.assertLess(o["fg_voxels"], int((C.crop_border(self.ref, 2) >= 0.2).sum()))
            for m in ("dice", "dice_tol", "merges", "fragments"):
                self.assertEqual(o[m], r_inst["orientations"][key][m], m)
        self.assertEqual(r["reference"], r_inst["reference"])

    def test_probability_maps_are_still_matched(self):
        r = C.score_cube(self.lab, self.refs, references=self.refs, crop=2, dilate_k=0, unmatched_masks=True)
        for key in ("zyx", "yzx"):
            self.assertAlmostEqual(r["orientations"][key]["frac"], r["reference"][key]["frac"], places=8)

    def test_manifest_and_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            cubes = []
            for i in range(2):
                for name, a in (("lab", self.lab), ("ref", self.ref), ("cut", self.mask.astype(np.uint8))):
                    np.save(d / f"{name}{i}.npy", a)
                    if name != "lab":
                        np.save(d / f"{name}{i}_s.npy", C.from_scan_frame(np, a, "yzx"))
                cubes.append({"id": f"c{i}", "label": f"lab{i}.npy",
                              "reference": {"zyx": f"ref{i}.npy", "yzx": f"ref{i}_s.npy"},
                              "predictions": {"zyx": {"path": f"cut{i}.npy", "mask": True},
                                              "yzx": {"path": f"cut{i}_s.npy", "mask": True}}})
            (d / "m.json").write_text(json.dumps({"cubes": cubes}))
            with self.assertRaises(C.CubeScoreError):
                C.score_manifest(d / "m.json", draws=100, preset="gate_eval", crop=16, dice_dilate=1)
            p = argparse.ArgumentParser()
            C.build_parser(p)
            args = p.parse_args(["score", str(d / "m.json"), "--preset", "gate_eval", "--unmatched-masks",
                                 "--out", str(d / "s.json")])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(C.cmd_cubescore(args), 0)
            res = json.loads((d / "s.json").read_text())
            self.assertIs(res["settings"]["unmatched_masks"], True)
            self.assertIs(res["cubes"][0]["orientations"]["yzx"]["matched"], False)


if __name__ == "__main__":
    unittest.main()
