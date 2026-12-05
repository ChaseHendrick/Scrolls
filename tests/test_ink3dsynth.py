import json
import os
import tempfile
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
except ImportError:                                     # the stdlib-only CI job: skip the module
    raise unittest.SkipTest("needs numpy and scipy")

from kit import ink3dsynth as S
from kit import scrollsim2 as s2


class TestSample(unittest.TestCase):
    def test_same_seed_same_scroll(self):
        self.assertEqual(S.sample_scroll(5), S.sample_scroll(5))
        self.assertNotEqual(S.sample_scroll(5), S.sample_scroll(6))

    def test_every_seed_passes_scrollsim2(self):
        for seed in range(30):
            over = S.sample_scroll(seed)
            s2.params(over)
            self.assertEqual(over["supersample"], 1)
            self.assertTrue(over["ink_um"] > 0)
            self.assertLessEqual(abs(over["ink_rho"]), 0.8)

    def test_real_option_takes_library_on_a_share(self):
        real = {"library": "/x/lib.npz", "nps": [0, 1, 1, 1, 1, 1, 1],
                "source": {"scroll": "PHerc0343", "volume": "PHerc0343/volumes/v.zarr", "box": [[0, 1], [0, 1], [0, 1]]}}
        got = [S.sample_scroll(k, real).get("library") == "/x/lib.npz" for k in range(40)]
        self.assertTrue(5 < sum(got) < 35)

    def test_shipped_defaults_are_the_documented_generic_values(self):
        # the ink strength range is a plain log-uniform decade, not fitted to any scan (docs/tools/ink3dsynth.md)
        self.assertEqual(S.INK_SCALE, (0.1, 1.0))
        self.assertEqual((S.CROP, S.MIN_SHEET, S.REAL_SHARE), (256, 0.12, 0.5))
        self.assertEqual(S.HARD, {"contact": 1.0, "crush": 1.0, "bend": 1.0, "end": 1.0})

    def test_box_y_is_tight(self):
        X, sq, m, w = 896, 0.4, 10.0, 3.0
        Y = S.box_y(X, sq, m, w)
        base = {"seed": 1, "alpha": 0.0, "squash": sq, "margin": m, "warp": w, "pitch": 16.0}
        s2.Scroll2(s2.params(dict(base, shape=[64, Y, X])))
        with self.assertRaises(s2.SimError):
            s2.Scroll2(s2.params(dict(base, shape=[64, Y - 4, X])))


class TestTextureGuard(unittest.TestCase):
    SRC = {"scroll": "PHerc0268", "volume": "PHerc0268/volumes/v.zarr", "box": [[13056, 13568], [0, 512], [0, 512]]}

    def real(self, **src):
        return {"library": "/x/lib.npz", "nps": [0] * 7, "source": dict(self.SRC, **src)}

    def test_prize_scroll_texture_is_refused_everywhere(self):
        with self.assertRaises(S.SynthError):
            S.check_real(self.real())
        with self.assertRaises(S.SynthError):
            S.sample_scroll(1, self.real())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(S.SynthError):
                S.shard(d, 0, 1, crop=32, real=self.real())
            self.assertFalse(os.listdir(d))            # refused before anything is written
        for name in ("pherc_268", "PHerc1447", "1545", "PHerc0125"):
            self.assertTrue(S.prize_scroll(name), name)
        for name in ("PHerc0343", "PHerc0009B", "PHerc0841"):
            self.assertFalse(S.prize_scroll(name), name)

    def test_a_prize_scroll_in_the_volume_path_or_a_mismatch_is_refused(self):
        for src in ({"scroll": "PHerc0343"},                                  # a prize scroll's path, another name
                    {"scroll": "PHerc0343", "volume": "PHerc0009B/volumes/v.zarr"},   # names another scroll
                    {"scroll": "PHerc0343", "volume": ""}, {"scroll": ""}):           # unnamed
            with self.assertRaises(S.SynthError, msg=str(src)):
                S.check_real(self.real(**src))

    def test_unnamed_source_is_refused(self):
        with self.assertRaises(S.SynthError):
            S.check_real({"library": "/x/lib.npz", "nps": [0] * 7})
        with self.assertRaises(S.SynthError):
            S.check_real({"library": "/x/lib.npz", "nps": [0] * 7, "source": "PHerc0343 somewhere"})

    def test_manifest_names_the_checked_source(self):
        got = S.check_real(self.real(scroll="PHerc0343", volume="PHerc0343/volumes/20250521140437-8.640um.zarr"))
        self.assertEqual(got["scroll"], "PHerc0343")
        self.assertIsNone(got["library_sha256"])        # the library path does not exist here
        with tempfile.TemporaryDirectory() as d:          # the shard call site records the checked source
            vol = np.random.default_rng(0).normal(100, 20, (40, 40, 40))
            for k in range(6):                             # 6-voxel sheets every 12 voxels: sheet and gap patches exist
                vol[:, :, k::12] += 80
            lib = os.path.join(d, "lib.npz")
            s2.save_library(s2.build_library(vol, patch=4, count=20), lib)
            real = self.real(scroll="PHerc0343", volume="PHerc0343/volumes/v.zarr")
            real["library"] = lib
            out = os.path.join(d, "out")
            man = S.shard(out, 3, 1, crops=1, crop=32, twin_share=0.0, real=real, progress=lambda *_: 0)
            self.assertEqual(man["texture_scans"][0]["scroll"], "PHerc0343")
            self.assertTrue(man["reserved_scans_used"].startswith("none: checked"))


class TestTargets(unittest.TestCase):
    def test_ink_goes_to_nearest_sheet(self):
        lab = np.zeros((1, 1, 9), np.uint16)
        lab[0, 0, 1:3] = 5
        lab[0, 0, 6:8] = 6
        ink = np.zeros_like(lab, dtype=np.uint8)
        ink[0, 0, 3] = 1          # beside winding 5
        ink[0, 0, 5] = 1          # beside winding 6
        got = S.ink_by_sheet(lab, ink)
        self.assertEqual(got[0, 0, 3], 5)
        self.assertEqual(got[0, 0, 5], 6)
        self.assertEqual(int(got.sum()), 11)

    def test_no_ink_no_target(self):
        lab = np.ones((4, 4, 4), np.uint16)
        self.assertFalse(S.ink_by_sheet(lab, np.zeros_like(lab)).any())

    def test_paired_auc_sees_a_planted_cue_and_not_its_absence(self):
        rng = np.random.default_rng(0)
        lab = np.zeros((16, 16, 16), np.uint16)
        lab[:, :, 6:9] = 1
        ink = np.zeros_like(lab)
        ink[:, :, 9] = 1
        base = rng.integers(60, 120, lab.shape).astype(np.uint8)
        bright = base.copy()
        bright[:, :, 9] += 40
        self.assertGreater(S.paired_auc(bright, base, ink, lab), 0.3)
        self.assertEqual(S.paired_auc(base, base, ink, lab), 0.0)
        self.assertIsNone(S.paired_auc(base, base, np.zeros_like(ink), lab))

    def test_winding_rows(self):
        lab = np.zeros((8, 8, 8), np.uint16)
        lab[:, :, :4] = 2
        lab[:, :, 4:] = 3
        ink = np.zeros_like(lab)
        ink[0, 0, 0] = 2
        rows = {r["label"]: r for r in S.winding_rows(lab, ink, step=1)}
        self.assertEqual(rows[2]["ink_vox"], 1)
        self.assertEqual(rows[3]["ink_vox"], 0)
        self.assertEqual(rows[2]["sheet_vox"], 256)
        self.assertEqual(lab[tuple(rows[3]["seed_zyx"])], 3)


class TestShard(unittest.TestCase):
    def test_shard_round_trip_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            man = S.shard(d, first=3, scrolls=1, crops=1, crop=32, twin_share=1.0, workers=1, progress=lambda *_: 0)
            self.assertEqual(man["n_crops"], 1)
            row = man["scroll_rows"][0]["crops"][0]
            z = np.load(os.path.join(d, row["file"]))
            self.assertEqual(z["ct"].shape, (32, 32, 32))
            self.assertIn("ct_noink", z.files)
            if row["ink_share"] > 0:          # ink changes the CT only where the twin leaves it out
                self.assertFalse(np.array_equal(z["ct"], z["ct_noink"]))
            self.assertTrue(S.check(d)["ok"])
            with open(os.path.join(d, row["file"]), "ab") as f:
                f.write(b"x")
            self.assertFalse(S.check(d)["ok"])

    def test_recto_side_target(self):
        with tempfile.TemporaryDirectory() as d:
            man = S.shard(d, first=4, scrolls=1, crops=1, crop=32, twin_share=0.0, workers=1, w_share=1.0,
                          progress=lambda *_: 0)
            self.assertTrue(man["complete"])
            self.assertFalse(man["stopped_early"])
            row = man["scroll_rows"][0]["crops"][0]
            z = np.load(os.path.join(d, row["file"]))
            self.assertTrue(row["w4"])
            self.assertTrue(np.array_equal(z["w4"] > -128, z["labels"] > 0))   # w is defined exactly on the sheet
            on = z["w4"][z["labels"] > 0].astype(int)
            self.assertTrue((on > 0).any() and (on < 0).any())                 # both faces present
            self.assertTrue(S.check(d)["ok"])

    def test_stop_holds_while_nothing_finishes(self):
        # the parallel stop must not wait for a scroll to finish (1 Dec 2026: 83 Jobs ran into their timeout)
        with tempfile.TemporaryDirectory() as d:
            man = S.shard(d, first=4, scrolls=2, crops=1, crop=32, twin_share=1.0, workers=2, w_share=1.0,
                          stop_s=0.5, progress=lambda *_: 0)
            self.assertTrue(man["stopped_early"])
            self.assertFalse(man["complete"])
            self.assertEqual(man["n_crops"], 0)
            self.assertFalse([f for f in os.listdir(d) if f.endswith(".partial")])
            self.assertTrue(S.check(d)["ok"])

    def _fake_shard(self, d, arrs, twin=False, w4=False, crop=4):
        np.savez_compressed(os.path.join(d, "c.npz"), **arrs)
        row = {"file": "c.npz", "crop": crop, "twin": twin, "w4": w4, "sha256": S._sha(os.path.join(d, "c.npz"))}
        with open(os.path.join(d, "manifest.json"), "w") as f:
            json.dump({"scroll_rows": [{"crops": [row]}]}, f)
        return S.check(d)

    def test_check_catches_each_inconsistency(self):
        lab = np.zeros((4, 4, 4), np.uint16)
        lab[:, :, :2] = 3
        ink = np.zeros_like(lab)
        ink[0, 0, 2] = 3
        ct = np.full(lab.shape, 100, np.uint8)
        cases = [
            ({"ct": ct, "labels": lab, "ink": ink}, {}, True),
            ({"ct": ct.astype(np.uint16), "labels": lab, "ink": ink}, {}, False),           # dtype
            ({"ct": ct[:3], "labels": lab[:3], "ink": ink[:3]}, {}, False),                 # shape
            ({"ct": ct, "labels": lab, "ink": ink[:3]}, {}, False),                         # one shape
            ({"ct": ct, "labels": lab, "ink": np.where(ink > 0, 9, 0).astype(np.uint16)}, {}, False),  # ink label
            ({"ct": ct, "labels": lab, "ink": ink}, {"twin": True}, False),                 # twin missing
            ({"ct": ct, "labels": lab, "ink": ink, "ct_noink": ct}, {}, False),             # twin unlisted
            ({"ct": ct, "labels": lab, "ink": ink}, {"w4": True}, False),                   # w4 missing
            ({"ct": ct, "labels": lab, "ink": np.zeros_like(ink)}, {}, True),               # no ink is fine
            ({"ct": ct, "labels": np.ones_like(lab), "ink": np.where(ink > 0, 1, 0).astype(np.uint16)}, {}, True),
            ({"ct": ct, "labels": lab + 1, "ink": np.where(ink > 0, 1, 0).astype(np.uint16)}, {}, True),
        ]
        for arrs, kw, want in cases:
            with tempfile.TemporaryDirectory() as d:
                r = self._fake_shard(d, arrs, **kw)
                self.assertEqual(r["ok"], want, (sorted(arrs), kw))
                self.assertEqual(r["checked"], 1)

    def test_refuses_crop_over_prize_size(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(S.SynthError):
                S.shard(d, 0, 1, crop=300)


if __name__ == "__main__":
    unittest.main()
