"""Tests for kit.hardink (ink on ScrollSim Hard Cases), the shared ink helpers it uses, and ink3dsynth's opt-in hard
box choice. Every array here is synthetic."""

import hashlib
import json
import os
import platform
import tempfile
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
except ImportError:                                     # the stdlib-only CI job: skip the module
    raise unittest.SkipTest("needs numpy and scipy")
from scipy import ndimage as nd

from kit import hardcases as hc
from kit import hardink as H
from kit import ink3dsynth as i3
from kit import scrollsim2 as s2

# a dense page: most of each sheet inked, so a small crop holds ink on every sheet
DENSE = {"ink_um": 9.0, "ink_depth_um": 9.0, "ink_rho": 0.5, "ink_tex": 0.4, "ink_letter": 8.0, "ink_advance": 1.0,
         "ink_line": 9.0, "ink_col": 4000.0, "ink_gap": 1.0, "ink_margin": 0.0, "ink_space": 0.0, "ink_stroke": 0.4,
         "ink_glyphs": "strokes", "voxel_um": hc.VOXEL_UM, "seed": 7}


def _dense(recto=1):
    pg = H.InkPage(s2.params(DENSE))
    c = pg.model()
    # s_shift puts the crop's sheets about 400 voxels into a column, before its ragged right edge
    page = {"recto": recto, "z_shift": 0.0, "s_shift": 4001.0 - H.S_BASE % 4001.0 + 400.0, "period": 4001.0}
    return pg, c, page


def _contact_layout(kind, size, seed0=0):
    for seed in range(seed0, seed0 + 200):
        lay = hc.Layout(kind, seed, size=size, extras={"contact": 1.0})
        if lay.contact and lay.c_pairs:
            return lay
    raise AssertionError("no contact layout")


class TestInkTruth(unittest.TestCase):
    def test_ink_sits_on_the_recto_face_of_its_own_sheet(self):
        # every inked voxel lies within the deposit plus the absorbed layer plus the voxel's own extent of the recto
        # face of the sheet its label names, also where two sheets are pressed into contact
        for kind, recto in (("plain", 1), ("hairpin", -1), ("tight_u", 1), ("mush", -1)):
            lay = _contact_layout(kind, (16, 64, 64)) if kind != "mush" else hc.Layout(kind, 2, size=(16, 64, 64))
            r = hc.raster(lay, "vol", (0, 0, 0), (16, 64, 64), extra=True)
            p, c, page = _dense(recto)
            out = H.paint(lay, r, p, page)
            ink = out["ink"]
            self.assertGreater(int((ink > 0).sum()), 200, kind)
            j = ink[ink > 0].astype(int) - 1
            w = recto * (r["f"][ink > 0] - lay.levels[j]) / r["gmag"][ink > 0]
            face = lay.thick[j] / 2
            nrm = np.abs(r["grad"][:, ink > 0]) / r["gmag"][ink > 0]
            ext = 0.5 * (nrm[0] + nrm[1] + nrm[2])
            self.assertTrue(np.all(w < face + c["th"] + ext + 1e-9), kind)
            self.assertTrue(np.all(w > face - c["dep"] - ext - 1e-9), kind)
            # the recto face: on the sheet's recto side of its centre, never the verso
            self.assertTrue(np.all(w > 0), kind)
            # w (and so w4) is recto positive on each sheet voxel
            sheet = r["sheet"] > 0
            self.assertTrue(np.all(np.isfinite(out["w"][sheet])))
            self.assertTrue(np.all(np.abs(out["w"][sheet]) <= lay.thick[r["k"][sheet]] / 2 + 1e-4))

    def test_contact_keeps_ink_on_its_own_sheet(self):
        # pressed contacts squeeze the gap; ink on a neighbour's voxels keeps the label of the sheet it sits on
        lay = _contact_layout("plain", (16, 96, 96))
        r = hc.raster(lay, "vol", (0, 0, 0), (16, 96, 96), extra=True)
        p, c, page = _dense(1)
        ink = H.paint(lay, r, p, page)["ink"]
        zone = (r["zone"] & hc.ZONES["contact"]) > 0
        self.assertGreater(int(((ink > 0) & zone).sum()), 0)
        lab = r["sheet"]
        cross = (ink > 0) & (lab > 0) & (lab != ink)
        # nearest-sheet assignment (ink3dsynth.ink_by_sheet) would give these voxels the neighbour's label
        if cross.any():
            self.assertTrue(np.all(np.abs(ink[cross].astype(int) - lab[cross].astype(int)) == 1))

    def test_no_ink_where_the_sheet_is_gone(self):
        lay = hc.Layout("crack", 5, size=(16, 96, 96))
        r = hc.raster(lay, "vol", (0, 0, 0), (16, 96, 96), extra=True)
        p, c, page = _dense(1)
        ink = H.paint(lay, r, p, page)["ink"]
        self.assertFalse(np.any((ink > 0) & r["crack"]))

    def test_twin_paints_nothing_but_keeps_truth(self):
        lay = hc.Layout("hairpin", 3, size=(8, 48, 48))
        r = hc.raster(lay, "vol", (0, 0, 0), (8, 48, 48), extra=True)
        p, c, page = _dense(1)
        a = H.paint(lay, r, p, page)
        b = H.paint(lay, r, p, page, twin=True)
        self.assertTrue(np.array_equal(a["ink"], b["ink"]))
        self.assertFalse(b["deposit"].any() or b["depth"].any())
        self.assertTrue(a["deposit"].any() and a["depth"].any())


class TestFold(unittest.TestCase):
    def test_fold_keeps_one_id_and_one_page(self):
        # the folded sheet is one connected piece with one id round the fold, its page coordinate runs on round the
        # arc (both arms inked, s of both signs), and its ink stays on one face
        for kind in ("hairpin", "tight_u", "tight_bend"):
            lay = hc.Layout(kind, 11, size=(4, 128, 128))
            r = hc.raster(lay, "vol", (0, 0, 0), (4, 128, 128), extra=True)
            i0 = int(np.argmin(np.abs(lay.levels)))
            sl = r["sheet"][2] == i0 + 1
            fold = (r["zone"][2] & hc.ZONES["fold"]) > 0
            self.assertTrue((sl & fold).any(), kind)
            n = nd.label(sl, np.ones((3, 3)))[1]
            self.assertEqual(n, 1, kind)
            s = np.broadcast_to(r["s"], r["f"].shape)[2][sl]
            self.assertLess(s.min(), -5, kind)
            self.assertGreater(s.max(), 5, kind)
            # s is continuous along the sheet: neighbouring sheet voxels differ by at most a few voxels of arc
            sg = np.broadcast_to(r["s"], r["f"].shape)[2]
            dy = np.abs(np.diff(sg, axis=0))[sl[1:] & sl[:-1]]
            dx = np.abs(np.diff(sg, axis=1))[sl[:, 1:] & sl[:, :-1]]
            self.assertLess(max(dy.max(), dx.max()), 4.0, kind)
            p, c, page = _dense(1)
            ink = H.paint(lay, r, p, page)["ink"][2]
            on = ink == i0 + 1
            self.assertTrue(np.all(r["f"][2][on] > lay.levels[i0]), kind)      # recto +1: the outer face only


class TestRenderTwin(unittest.TestCase):
    def test_twin_differs_only_near_ink(self):
        # ink painted in one corner changes the CT only within the reach of the blur, the rim and the crushed look
        lay = hc.Layout("mush", 4, size=(16, 48, 160))
        r = hc.raster(lay, "vol", (0, 0, 0), (16, 48, 160), extra=True)
        p, c, page = _dense(1)
        out = H.paint(lay, r, p, page)
        corner = np.zeros(out["ink"].shape, bool)
        corner[:, :, :16] = True
        ink = {"deposit": np.where(corner, out["deposit"], 0), "depth": np.where(corner, out["depth"], 0),
               "grain": out["grain"], "rho": c["rho"], "tex": c["tex"]}
        a = hc.render(r, 9, crushed=lay.crushed, ink=ink)
        b = hc.render(r, 9, crushed=lay.crushed)
        self.assertEqual(lay.crushed, 1)                                  # the crushed look's mean path is used
        d = a.astype(int) - b.astype(int)
        self.assertTrue(np.any(d[:, :, :16] != 0))
        self.assertFalse(np.any(d[:, :, 80:] != 0))

    def test_render_without_ink_is_the_default(self):
        lay = hc.Layout("tight_u", 6, size=(8, 48, 48), extras={"contact": 1.0, "crushed_patch": 1.0})
        r = hc.raster(lay, "vol", (0, 0, 0), (8, 48, 48))
        self.assertTrue(np.array_equal(hc.render(r, 3, crushed=lay.crushed),
                                       hc.render(r, 3, crushed=lay.crushed, ink=None)))
        rx = hc.raster(lay, "vol", (0, 0, 0), (8, 48, 48), extra=True)
        for k, v in r.items():
            self.assertTrue(np.array_equal(v, rx[k], equal_nan=v.dtype.kind == "f"), k)


class TestCropsAndShard(unittest.TestCase):
    def test_crop_format_and_shard_round_trip(self):
        arrs, info = H.make_crop(3, crop=32, kind="hairpin")
        self.assertEqual(set(arrs), {"ct", "ct_noink", "labels", "ink", "w4"})
        self.assertEqual(arrs["ct"].dtype, np.uint8)
        self.assertEqual(arrs["w4"].dtype, np.int8)
        self.assertTrue(set(np.unique(arrs["ink"]).tolist()) - {0} <= set(np.unique(arrs["labels"]).tolist()))
        self.assertTrue(np.all(arrs["w4"][arrs["labels"] > 0] > -128))
        self.assertTrue(np.all(arrs["w4"][arrs["labels"] == 0] == -128))
        row = H.crop_row(arrs, info)
        self.assertEqual(row["hard"]["kind"], "hairpin")
        self.assertTrue(row["hard"]["fold_present"])
        with tempfile.TemporaryDirectory() as d:
            man = H.shard(d, 0, 2, crop=32, workers=1, kinds=["mush", "crack"], progress=lambda *_: None)
            self.assertTrue(man["complete"])
            self.assertEqual(i3.check(d), {"ok": True, "checked": 2, "bad": []})
            with open(os.path.join(d, "manifest.json")) as f:
                rows = [c for r in json.load(f)["scroll_rows"] for c in r["crops"]]
            self.assertTrue(all(c["hard"]["kind"] in ("mush", "crack") for c in rows))
            with self.assertRaises(H.HardInkError):
                H.shard(d, 0, 1, crop=32, kinds=["spiral"])

    def test_same_seed_same_crop(self):
        a, _ = H.make_crop(4, crop=24)
        b, _ = H.make_crop(4, crop=24)
        for k in a:
            self.assertTrue(np.array_equal(a[k], b[k]), k)


class TestHardBoxes(unittest.TestCase):
    TINY = {"shape": [64, 208, 208], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
            "squash": 0.5, "contact_share": 0.4}

    def test_hard_pick_ranks_boxes_and_default_is_unchanged(self):
        sc = s2.Scroll2(s2.params(self.TINY))
        sc.prepare()
        plain = i3.pick_boxes(sc, 3, 48, np.random.default_rng(2))
        again = i3.pick_boxes(sc, 3, 48, np.random.default_rng(2), hard=None)
        self.assertEqual(plain, again)
        hard = i3.pick_boxes(sc, 3, 48, np.random.default_rng(2), hard=i3.HARD)
        self.assertEqual(len(hard), 3)
        score = lambda bs: [i3.hard_score(i3.hard_features(sc, b, 48), i3.HARD) for b in bs]
        self.assertGreaterEqual(min(score(hard)), max(sorted(score(plain))[:1]))
        self.assertGreaterEqual(np.mean(score(hard)), np.mean(score(plain)))
        f = i3.hard_features(sc, hard[0], 48)
        self.assertTrue(0 <= f["contact"] <= 1 and f["crush"] >= 1 - 1e-9 and f["bend"] >= 0)

    def test_parse_hard(self):
        self.assertEqual(i3.parse_hard("default"), i3.HARD)
        self.assertEqual(i3.parse_hard("contact=2"), {"contact": 2.0, "crush": 0.0, "bend": 0.0, "end": 0.0})
        with self.assertRaises(i3.SynthError):
            i3.parse_hard("folds=1")


def _h(*arrs):
    m = hashlib.sha256()
    for a in arrs:
        m.update(np.ascontiguousarray(a).tobytes())
    return m.hexdigest()[:16]


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64",
                     "hashes recorded on Linux x86_64 (floating point may round differently elsewhere)")
class TestDefaultsUnchanged(unittest.TestCase):
    # hashes of the default outputs before kit.hardink (s2, hc_*), recorded 2 Dec 2026 on Linux x86_64; i3 recorded
    # 4 Dec 2026 with the public ink strength range INK_SCALE (0.1, 1.0)
    WANT = {"s2": "3f695b0a2e700bc6", "i3": "b7f747243f3bd78e", "hc_hairpin": "cb66d72058a669d3",
            "hc_crack": "4352e8bd39d4ee70", "hc_mush": "d4f1bdc78cdd2a21"}

    def test_scrollsim2_ink3dsynth_and_hardcases_defaults_are_bit_identical(self):
        tiny = {"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
                "squash": 0.7, "contact_share": 0.2, "noise": 6.0, "ink_um": 8.0, "ink_depth_um": 8.0,
                "ink_rho": 0.3, "ink_tex": 0.5, "ink_letter": 14.0, "ink_line": 20.0, "ink_col": 200.0,
                "ink_gap": 40.0, "ink_margin": 4.0, "ink_glyphs": "strokes",
                "seam_fix": 0}                             # the layout these hashes were recorded with
        sc = s2.Scroll2(s2.params(tiny))
        sc.prepare()
        ct, lab, _, ink = sc.scan_block(16, 32, 40, 104, 40, 104, with_ink=True)
        got = {"s2": _h(ct, lab, ink),
               "i3": hashlib.sha256(json.dumps([i3.sample_scroll(s, center=False) for s in range(5)],
                                               sort_keys=True).encode()).hexdigest()[:16]}
        for kind in ("hairpin", "crack", "mush"):
            _, r, ct = hc.volume(kind, 4, shape=(16, 48, 48))
            got["hc_" + kind] = _h(ct, r["sheet"], r["lines"], r["zone"])
        self.assertEqual(got, self.WANT)


if __name__ == "__main__":
    unittest.main()
