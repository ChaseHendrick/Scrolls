"""Tests for kit.hardcases: 3D hard-case layouts, rasters, tiles and the physics render."""

import importlib.util
import platform
import unittest

HAVE_SCIPY = importlib.util.find_spec("numpy") is not None and importlib.util.find_spec("scipy") is not None
if HAVE_SCIPY:
    import numpy as np


@unittest.skipUnless(HAVE_SCIPY, "needs numpy and scipy")
class TestLayouts(unittest.TestCase):
    def setUp(self):
        from kit import hardcases
        self.S = hardcases

    def test_every_kind_rasterizes_with_separated_lines(self):
        S = self.S
        for kind in S.KINDS:
            with self.subTest(kind=kind):
                lay = S.Layout(kind, 2, size=(32, 128, 128))
                r = S.raster(lay, "z", (16, 0, 0), (128, 128))
                self.assertEqual(r["sheet"].shape, (128, 128))
                self.assertGreater(int((r["lines"] > 0).sum()), 50)
                # every line pixel lies inside its own sheet's band (or within a voxel of it)
                lp = r["lines"] > 0
                self.assertTrue(np.all(np.isfinite(r["q"][lp & (r["sheet"] > 0)])))
                if kind != "spiral":
                    self.assertGreaterEqual(S.line_separation(r["lines"]), S.LINE_SEP_MIN - 1e-6)

    def test_block_independence(self):
        S = self.S
        for kind in ("hairpin", "crack", "delamination", "spiral"):
            with self.subTest(kind=kind):
                lay = S.Layout(kind, 5, size=(16, 96, 96))
                whole = S.raster(lay, "vol", (0, 0, 0), (16, 96, 96))["sheet"]
                part = S.raster(lay, "vol", (4, 32, 40), (8, 40, 40))["sheet"]
                np.testing.assert_array_equal(whole[4:12, 32:72, 40:80], part)
                ax = S.raster(lay, "z", (7, 0, 0), (96, 96))["sheet"]
                np.testing.assert_array_equal(ax, whole[7])

    def test_same_seed_same_layout(self):
        S = self.S
        a = S.raster(S.Layout("accordion", 9, size=(8, 64, 64)), "z", (4, 0, 0), (64, 64))
        b = S.raster(S.Layout("accordion", 9, size=(8, 64, 64)), "z", (4, 0, 0), (64, 64))
        np.testing.assert_array_equal(a["sheet"], b["sheet"])
        c = S.raster(S.Layout("accordion", 10, size=(8, 64, 64)), "z", (4, 0, 0), (64, 64))
        self.assertFalse(np.array_equal(a["sheet"], c["sheet"]))

    def test_hairpin_keeps_one_id_round_the_fold(self):
        S = self.S
        lay = S.Layout("hairpin", 3, size=(8, 256, 256))
        i0 = int(np.argmin(np.abs(lay.levels)))
        r = S.raster(lay, "z", (4, 0, 0), (256, 256))
        from scipy import ndimage as nd
        lab, n = nd.label(r["sheet"] == i0 + 1, np.ones((3, 3)))
        self.assertGreaterEqual(n, 1)
        self.assertTrue(r["zone"].any())

    def test_crack_cuts_sheets_and_is_air(self):
        S = self.S
        for seed in range(6):
            lay = S.Layout("crack", seed, size=(8, 256, 256))
            r = S.raster(lay, "z", (4, 0, 0), (256, 256))
            if r["crack"].any():
                self.assertFalse((r["sheet"][r["crack"]] > 0).any())
                self.assertFalse((r["lines"][r["crack"]] > 0).any())
                return
        self.fail("no crack opening in six seeds")

    def test_edge_has_air_beyond_the_last_sheet(self):
        S = self.S
        lay = S.Layout("edge", 4, size=(8, 256, 256))
        r = S.raster(lay, "z", (4, 0, 0), (256, 256))
        self.assertTrue(r["air"].any())
        self.assertFalse((r["sheet"][r["air"]] > 0).any())
        self.assertLessEqual(int(r["sheet"].max()), lay.e_last + 1)

    def test_delamination_splits_one_sheet_into_two_plies(self):
        S = self.S
        found = False
        for seed in range(8):
            lay = S.Layout("delamination", seed, size=(8, 256, 256))
            r = S.raster(lay, "z", (4 + lay.d_z0, 0, 0), (256, 256))
            if not r["opening"].any():
                continue
            sid = lay.d_i + 1
            # the opening lies between two parts of the same sheet: both neighbours across it carry its id
            from scipy import ndimage as nd
            ring = nd.binary_dilation(r["opening"], iterations=2) & ~r["opening"]
            ids = set(int(v) for v in np.unique(r["sheet"][ring]) if v)
            self.assertIn(sid, ids)
            self.assertFalse((r["sheet"][r["opening"]] > 0).any())
            found = True
            break
        self.assertTrue(found)

    def test_squeeze_and_open_are_monotone(self):
        S = self.S
        f = np.linspace(-50, 50, 2001)
        g = S._squeeze(np, f, 0.0, 10.0, 8.0)
        self.assertTrue(np.all(np.diff(g) >= 0))
        self.assertTrue(np.allclose(g[f < 0], f[f < 0]))
        self.assertTrue(np.allclose(g[f > 10], f[f > 10] + 8.0))
        o, gap = S._open(np, f, 0.0, 5.0)
        self.assertTrue(np.all(np.diff(o) >= 0))
        self.assertTrue(gap[(f >= 0) & (f < 5)].all())
        self.assertTrue(np.allclose(o[f >= 5], f[f >= 5] - 5.0))

    def test_contact_closes_a_gap_but_keeps_lines_apart(self):
        S = self.S
        for seed in range(20):
            lay = S.Layout("plain", seed, size=(8, 256, 256), extras={"contact": 1.0})
            if not lay.c_pairs:
                continue
            r = S.raster(lay, "z", (4, 0, 0), (256, 256))
            self.assertGreaterEqual(S.line_separation(r["lines"]), S.LINE_SEP_MIN - 1e-6)
            self.assertTrue(((r["zone"] & S.ZONES["contact"]) > 0).any())
            return
        self.fail("no contact pair drawn")

    def test_tiles_shard(self):
        S = self.S
        sh = S.tiles(3, 7, size=128, side=0.5)
        for k in ("image", "lines", "sheet_id", "dist", "crack", "air", "zone"):
            self.assertEqual(sh[k].shape[0], 3)
            self.assertEqual(sh[k].shape[1:], (128, 128))
        self.assertEqual(sh["image"].dtype, np.uint8)
        sh2 = S.tiles(3, 7, size=128, side=0.5)
        np.testing.assert_array_equal(sh["image"], sh2["image"])

    def test_render_dark_air_bright_sheets(self):
        S = self.S
        lay = S.Layout("edge", 4, size=(8, 256, 256))
        r = S.raster(lay, "z", (4, 0, 0), (256, 256))
        img = S.render(r, 1).astype(float)
        self.assertGreater(img[r["sheet"] > 0].mean(), img[r["air"]].mean() + 20)

    def test_unknown_kind_refused(self):
        with self.assertRaises(self.S.SimError):
            self.S.Layout("pretzel", 1)


@unittest.skipUnless(HAVE_SCIPY, "needs numpy and scipy")
class TestSelfCheck(unittest.TestCase):
    def _lay(self, levels, thick):
        from kit import hardcases
        lay = hardcases.Layout("plain", 1)
        lay.levels = np.array(levels, float)
        lay.thick = np.array(thick, float)
        return hardcases, lay

    def test_two_sheets_pass_and_gap_is_exact(self):
        H, lay = self._lay([0.0, 0.5], [0.2, 0.4])
        d = lay._self_check()
        self.assertEqual(d["sheets"], 2)
        self.assertAlmostEqual(d["min_gap_f"], 0.5 - 0.3)
        self.assertAlmostEqual(d["min_thick"], 0.2)

    def test_refusals(self):
        H, lay = self._lay([0.0], [1.0])
        with self.assertRaises(H.SimError):
            lay._self_check()
        H, lay = self._lay([0.0, 3.0, 3.0], [1.0, 1.0, 1.0])
        with self.assertRaises(H.SimError):
            lay._self_check()


@unittest.skipUnless(HAVE_SCIPY, "needs numpy and scipy")
class TestDense(unittest.TestCase):
    """kit.hardcases.dense: denser sheets, the default tiles unchanged without it."""

    def test_default_unchanged_and_dense_fills_more(self):
        import numpy as np
        from kit import hardcases as H
        a = H.tiles(3, 5, 128)
        b = H.tiles(3, 5, 128, dense_look=None)
        self.assertTrue(np.array_equal(a["image"], b["image"]) and np.array_equal(a["lines"], b["lines"]))
        self.assertIsNone(H.FILL)
        fills = {}
        for name, look in (("default", None), ("dense", {"fill": (0.75, 0.95), "core": (0.8, 1.1)})):
            with H.dense(**(look or {})):
                lay = H.Layout("plain", 42, size=(64, 128, 128))
                r = H.raster(lay, "z", (32, 0, 0), (128, 128))
            fills[name] = float(np.isfinite(r["q"]).mean())
            self.assertGreaterEqual(float(lay.thick.min()), H.THICK_MIN - 1e-9)
            self.assertGreater(lay.check["min_gap_f"], 0)
        self.assertGreater(fills["dense"], fills["default"] + 0.1)
        self.assertIsNone(H.FILL)
        self.assertIsNone(H.CORE)

    def test_bounds_checked(self):
        from kit import hardcases as H
        with self.assertRaises(H.SimError):
            with H.dense(fill=(0.9, 1.2)):
                pass


def _hash(*arrays):
    import hashlib
    h = hashlib.sha256()
    for a in arrays:
        h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()[:16]


@unittest.skipUnless(HAVE_SCIPY, "needs numpy and scipy")
class TestExtras(unittest.TestCase):
    """The opt-in extras: the fold's in-sheet coordinate, raster(extra=True), sheet_gone and render(ink=...)."""

    def setUp(self):
        from kit import hardcases
        self.S = hardcases

    def test_fold_keeps_one_id_and_one_page(self):
        # the folded sheet is one connected piece with one id round the fold, and its in-sheet coordinate s runs on
        # round the arc (both arms, s of both signs) without a jump
        from scipy import ndimage as nd
        S = self.S
        for kind in ("hairpin", "tight_u", "tight_bend"):
            lay = S.Layout(kind, 11, size=(4, 128, 128))
            r = S.raster(lay, "vol", (0, 0, 0), (4, 128, 128), extra=True)
            i0 = int(np.argmin(np.abs(lay.levels)))
            sl = r["sheet"][2] == i0 + 1
            fold = (r["zone"][2] & S.ZONES["fold"]) > 0
            self.assertTrue((sl & fold).any(), kind)
            self.assertEqual(nd.label(sl, np.ones((3, 3)))[1], 1, kind)
            sg = np.broadcast_to(r["s"], r["f"].shape)[2]
            self.assertLess(sg[sl].min(), -5, kind)
            self.assertGreater(sg[sl].max(), 5, kind)
            dy = np.abs(np.diff(sg, axis=0))[sl[1:] & sl[:-1]]
            dx = np.abs(np.diff(sg, axis=1))[sl[:, 1:] & sl[:, :-1]]
            self.assertLess(max(dy.max(), dx.max()), 4.0, kind)

    def test_extra_adds_keys_and_changes_none(self):
        S = self.S
        lay = S.Layout("tight_u", 6, size=(8, 48, 48), extras={"contact": 1.0, "crushed_patch": 1.0})
        r = S.raster(lay, "vol", (0, 0, 0), (8, 48, 48))
        rx = S.raster(lay, "vol", (0, 0, 0), (8, 48, 48), extra=True)
        for k, v in r.items():
            self.assertTrue(np.array_equal(v, rx[k], equal_nan=getattr(v, "dtype", None) is not None
                                           and v.dtype.kind == "f"), k)
        self.assertEqual(set(rx) - set(r), {"f", "grad", "gmag", "k", "s", "m", "zyx"})
        self.assertEqual(rx["grad"].shape[0], 3)

    def test_sheet_gone_matches_the_raster(self):
        # where sheet_gone says the nearest sheet is missing, the raster has no sheet; a fold has none missing
        S = self.S
        for kind, some in (("crack", True), ("edge", True), ("hairpin", False)):
            lay = S.Layout(kind, 4, size=(8, 64, 64))
            r = S.raster(lay, "vol", (0, 0, 0), (8, 64, 64), extra=True)
            g = S.sheet_gone(lay, r["m"], r["k"], *r["zyx"]).reshape(r["sheet"].shape)
            self.assertEqual(bool(g.any()), some, kind)
            self.assertFalse(np.any((r["sheet"] > 0) & g), kind)

    def _ink(self, r, where):
        # a hand-built ink layer: a deposit just outside the recto face and an absorbed layer just inside it
        q = np.nan_to_num(r["q"], nan=-9.0)
        on = (r["sheet"] > 0) & where
        depth = np.where(on & (q > 0.6), 1.0, 0.0)
        deposit = np.where(where & (r["sheet"] == 0) & (np.abs(r["f"] - np.round(r["f"])) < 0.5), 0.5, 0.0)
        return {"deposit": deposit, "depth": depth, "rho": 0.4, "tex": 0.5,
                "grain": np.random.default_rng(0).normal(size=r["sheet"].shape)}

    def test_render_without_ink_or_with_zero_ink_is_the_default(self):
        S = self.S
        lay = S.Layout("mush", 4, size=(16, 48, 96))
        self.assertEqual(lay.crushed, 1)                                  # the crushed look's mean path is used
        r = S.raster(lay, "vol", (0, 0, 0), (16, 48, 96), extra=True)
        a = S.render(r, 9, crushed=lay.crushed)
        self.assertTrue(np.array_equal(a, S.render(r, 9, crushed=lay.crushed, ink=None)))
        zero = self._ink(r, np.zeros(r["sheet"].shape, bool))
        self.assertTrue(np.array_equal(a, S.render(r, 9, crushed=lay.crushed, ink=zero)))

    def test_ink_changes_the_ct_only_near_the_ink(self):
        S = self.S
        lay = S.Layout("mush", 4, size=(16, 48, 160))
        r = S.raster(lay, "vol", (0, 0, 0), (16, 48, 160), extra=True)
        corner = np.zeros(r["sheet"].shape, bool)
        corner[:, :, :16] = True
        ink = self._ink(r, corner)
        self.assertGreater(int((ink["depth"] > 0).sum()), 50)
        d = S.render(r, 9, crushed=lay.crushed, ink=ink).astype(int) - S.render(r, 9, crushed=lay.crushed).astype(int)
        self.assertTrue(np.any(d[:, :, :16] != 0))
        self.assertFalse(np.any(d[:, :, 80:] != 0))


@unittest.skipUnless(HAVE_SCIPY, "needs numpy and scipy")
@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64",
                     "hashes recorded on Linux x86_64 (floating point may round differently elsewhere)")
class TestDefaultsUnchanged(unittest.TestCase):
    # default volumes and tiles made by main at eeab147, before the extras existed (2 Dec 2026, Linux x86_64,
    # numpy 2.5.3, scipy 1.18.1)
    WANT = {"hc_hairpin": "cb66d72058a669d3", "hc_crack": "4352e8bd39d4ee70", "hc_mush": "d4f1bdc78cdd2a21",
            "hc_edge": "956d75b03b5d619c", "hc_tight_u": "eb164e46defa79e6", "tiles": "711860eee63b5cbe"}

    def test_defaults_are_bit_identical(self):
        from kit import hardcases as S
        got = {}
        for kind in ("hairpin", "crack", "mush", "edge", "tight_u"):
            _, r, ct = S.volume(kind, 4, shape=(16, 48, 48))
            got["hc_" + kind] = _hash(ct, r["sheet"], r["lines"], r["zone"])
        t = S.tiles(6, 3, size=64)
        got["tiles"] = _hash(*[t[k] for k in sorted(t) if hasattr(t[k], "dtype") and t[k].dtype != object])
        self.assertEqual(got, self.WANT)


if __name__ == "__main__":
    unittest.main()
