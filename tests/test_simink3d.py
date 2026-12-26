import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAVE = all(importlib.util.find_spec(m) is not None for m in ("numpy", "scipy"))
if HAVE:
    import numpy as np

# a small scroll whose letters fit a 32 x 64 x 64 crop
SMALL_INK = {"ink_letter": 16.0, "ink_line": 24.0, "ink_margin": 4.0, "ink_col": 240.0, "ink_gap": 24.0}


def small(b, cid="s01", seed=7, tier="easy", size=(32, 64, 64)):
    return {"id": cid, "seed": seed, "tier": tier, "shape": [32, 160, 160], "size": list(size)}


class SpecTest(unittest.TestCase):
    def setUp(self):
        from kit import simink3d as b
        self.b = b

    def test_spec_refuses_real_content_by_value(self):
        b = self.b
        p = b.params(b.crops()[0])
        for bad in ({"library": "lib.npz"}, {"scan": "synchrotron"}, {"phase_mm": 220.0}, {"ink_glyphs": "font"},
                    {"ink_glyphs": "auto"}, {"nps_from": "x"}):
            with self.subTest(bad=bad), self.assertRaises(b.BenchError):
                b.check_spec(dict(p, **bad))
        self.assertEqual(b.check_spec(dict(p)), p)

    def test_published_crops_keep_the_layout_they_were_made_with(self):
        from kit import simink3d as si
        for crop in si.crops("test") + si.crops("train"):
            self.assertEqual(si.params(crop)["seam_fix"], 0)

    def test_crops_fixed_and_seeds_apart(self):
        b = self.b
        test = b.crops("test")
        ids = [c["id"] for c in test]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sum(c["size"] == [256, 256, 256] for c in test), 9)
        self.assertEqual({c["tier"] for c in test}, set(b.TIERS))
        train = b.crops("train", 30)
        self.assertFalse({c["seed"] for c in test} & {c["seed"] for c in train})
        self.assertEqual(train, b.crops("train", 30))                      # deterministic
        with self.assertRaises(b.BenchError):
            b.crops("val")


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class ScoreTest(unittest.TestCase):
    def setUp(self):
        from kit import simink3d as b
        self.b = b

    def test_auc_known_values_and_ties(self):
        b = self.b
        self.assertEqual(b.auc([2, 3], [0, 1]), 1.0)
        self.assertEqual(b.auc([0, 1], [2, 3]), 0.0)
        self.assertEqual(b.auc([1, 1], [1, 1]), 0.5)
        self.assertAlmostEqual(b.auc([1, 2], [1, 0]), 0.875)
        self.assertIsNone(b.auc([], [1]))

    def test_class_map_on_a_hand_built_case(self):
        b = self.b
        lab = np.zeros((8, 40, 8), np.uint16)
        lab[:, 4:8] = 1                                    # sheet 1 at y 4..7
        lab[:, 14:18] = 2                                  # sheet 2 at y 14..17, 6 voxels away
        lab[:, 32:36] = 3                                  # sheet 3, far away
        ink = np.zeros(lab.shape, np.uint8)
        ink[:, 8, 2:6] = 1                                 # ink on sheet 1's face, off its label band
        c = b.class_map(ink, lab)
        self.assertTrue((c[ink > 0] == 1).all())
        self.assertTrue((c[:, 6:8, 2:6] == 2).all())       # same sheet, next to the ink
        self.assertTrue((c[:, 14, 2:6] == 3).all())        # the next sheet, one away
        self.assertTrue((c[lab == 3] == 4).all())          # far sheet
        self.assertTrue((c[(lab == 0) & (ink == 0)] == 0).all())
        old = b.SLAB
        try:                                               # slabs give the whole-box answer
            b.SLAB = 3
            self.assertTrue(np.array_equal(b.class_map(ink, lab), c))
        finally:
            b.SLAB = old

    def test_score_crop_controls_and_refusals(self):
        b = self.b
        lab = np.zeros((16, 48, 48), np.uint16)
        for k, y in enumerate((8, 20, 32)):
            lab[:, y:y + 4] = k + 1
        ink = np.zeros(lab.shape, np.uint8)
        ink[2:14, 12, 10:40] = 1
        cls = b.class_map(ink, lab)
        axis = [[24.0, -50.0]] * 16                        # axis far below: radial shift runs along y
        m = b.control_maps(cls, ink)
        s = b.score_crop(m["oracle"], cls, ink, axis)
        self.assertEqual((s["at_sheet_auc"], s["same_sheet_auc"], s["other_sheet_auc"], s["marks_found"]),
                         (1.0, 1.0, 1.0, 1.0))
        self.assertGreater(s["depth_drop"], 0.2)           # an exact map loses when moved half a sheet
        self.assertEqual(b.score_crop(m["sheet"], cls, ink, axis)["at_sheet_auc"], 0.5)
        self.assertLess(b.score_crop(m["wrong_sheet"], cls, ink, axis)["other_sheet_auc"], 0.2)
        self.assertTrue(np.array_equal(b.radial_shift(m["oracle"], axis, 0), m["oracle"]))
        with tempfile.TemporaryDirectory() as t:
            np.save(Path(t) / "a.npy", np.zeros((4, 4, 4)))
            with self.assertRaises(b.BenchError):
                b.load_pred(t, "a", (4, 4, 5))
            bad = np.zeros((4, 4, 4))
            bad[0, 0, 0] = np.nan
            np.save(Path(t) / "n.npy", bad)
            with self.assertRaises(b.BenchError):
                b.load_pred(t, "n", (4, 4, 4))
            with self.assertRaises(b.BenchError):
                b.load_pred(t, "missing", (4, 4, 4))

    def test_board_sorts_and_refuses_other_benchmarks(self):
        b = self.b
        with tempfile.TemporaryDirectory() as t:
            res, readme = Path(t) / "results", Path(t) / "README.md"
            res.mkdir()
            for name, v in (("low", 0.4), ("high", 0.7)):
                summ = {k: v for k in b.METRICS}
                summ["by_tier"] = {k: v for k in b.TIERS}
                (res / f"{name}.json").write_text(json.dumps({"benchmark": b.BENCH, "method": name, "url": "",
                                                              "truth": "exact", "summary": summ}))
            readme.write_text(f"head\n{b.BOARD_BEGIN}\nold\n{b.BOARD_END}\ntail\n")
            self.assertEqual(b.board(res, readme)["entries"], 2)
            text = readme.read_text()
            self.assertLess(text.index("| 1 | high"), text.index("| 2 | low"))
            self.assertTrue(text.startswith("head") and text.rstrip().endswith("tail"))
            (res / "x.json").write_text(json.dumps({"benchmark": "other", "summary": {}}))
            with self.assertRaises(b.BenchError):
                b.board(res, readme)


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class RenderTest(unittest.TestCase):
    def test_small_crop_renders_scores_and_repeats(self):
        from kit import simink3d as b
        old = dict(b.INK)
        b.INK.update(SMALL_INK)
        try:
            with tempfile.TemporaryDirectory() as t:
                crop = small(b)
                ct, ink, lab, cls, rec = b.render_crop(crop)
                self.assertEqual(ct.shape, (32, 64, 64))
                self.assertGreater(int(ink.sum()), 50)
                for k in (1, 2, 3, 4):
                    self.assertGreater(int((cls == k).sum()), 0, b.CLASSES[k])
                self.assertEqual(len(rec["axis_xy"]), 32)
                again = b.render_crop(crop)
                self.assertEqual(again[4]["sha256"], rec["sha256"])          # same seed, same bytes
                d = Path(t) / "bench"
                for name, a in (("ct.npy", ct), ("truth/ink.npy", ink), ("truth/labels.npy", lab),
                                ("truth/classes.npy", cls)):
                    (d / crop["id"] / "truth").mkdir(parents=True, exist_ok=True)
                    np.save(d / crop["id"] / name, a)
                (d / crop["id"] / "crop.json").write_text(json.dumps(rec))
                (d / "manifest.json").write_text(json.dumps({"benchmark": b.BENCH, "split": "test",
                                                             "crops": {crop["id"]: rec}}))
                self.assertTrue(b.controls(d)["ok"])
                b.baseline(d, "zcontrast", Path(t) / "pred")
                r = b.score(d, Path(t) / "pred", "zcontrast", progress=None)
                self.assertEqual(r["benchmark"], b.BENCH)
                self.assertIsNotNone(r["crops"]["s01"]["at_sheet_auc"])
                ref = {"crops": {"s01": {"sha256": rec["sha256"], "counts": rec["counts"], "ct_mean": rec["ct_mean"]}}}
                self.assertEqual(b.verify(d, ref)["crops"]["s01"], "exact")
                ref["crops"]["s01"]["sha256"] = dict(rec["sha256"], ct="0")
                self.assertEqual(b.verify(d, ref)["crops"]["s01"], "close")
                ref["crops"]["s01"]["counts"] = dict(rec["counts"], ink=rec["counts"]["ink"] * 2)
                self.assertEqual(b.verify(d, ref)["crops"]["s01"], "different")
        finally:
            b.INK.clear()
            b.INK.update(old)


if __name__ == "__main__":
    unittest.main()
