"""ScrollSim 4 truth: the continuous turn coordinate (truth kind turn: turn, wind) and kollesis truth with the glue
band (truth kind kolle, kolle_glue): off by default, refusals, round trips against the generator's own geometry with
controls that must fail, kit.scrollfast equal bit for bit, and make writing and verifying both volumes."""
import json
import math
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    import zarr  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

BASE = {"shape": [32, 240, 240], "seed": 3, "pitch": 12.0, "thick": 5.0}
KOLLE = {"kolle_every": 400.0, "kolle_len": 120.0, "kolle_glue": 0.8}


def _slice(n, z=10):
    yy, xx = np.mgrid[0:n, 0:n]
    return np.stack([xx.ravel(), yy.ravel(), np.full(xx.size, z)], 1).astype(float)


@unittest.skipUnless(HAVE, "needs numpy, scipy and zarr")
class TurnTest(unittest.TestCase):
    def test_wind_is_exact_on_the_center_surface(self):
        # on the generator's own center surface the wind field equals theta / 2 pi; another seed's surface does not
        from kit import scrollsim2 as s2
        for preset in (None, "folded"):
            sc = s2.Scroll2(s2.params(dict(BASE), preset=preset))
            surf = sc.surface(6.0)
            P = surf["P"][surf["valid"]]
            th = surf["theta"][surf["valid"]]
            inner = (th > 2 * math.pi) & (th < sc.theta_end - 2 * math.pi)
            w = sc.wind_field(sc.rolled(P[inner]))
            ok = np.isfinite(w)
            self.assertGreater(int(ok.sum()), 100, preset)
            self.assertLess(float(np.abs(w[ok] - th[inner][ok] / (2 * math.pi)).max()), 1e-6, preset)
            other = s2.Scroll2(s2.params(dict(BASE, seed=4), preset=preset))
            wo = other.wind_field(other.rolled(P[inner]))
            okb = np.isfinite(wo)
            self.assertGreater(float(np.abs(wo[okb] - th[inner][okb] / (2 * math.pi)).max()), 0.05, preset)

    def test_turn_and_wind_agree_on_sheets_and_wind_grows_outward(self):
        from kit import scrollsim2 as s2
        sc = s2.Scroll2(dict(BASE))
        t = sc.truth_points(_slice(240), ("turn",))
        sheet = t["labels"] > 0
        both = sheet & np.isfinite(t["wind"])
        # a sheet voxel lies near its own winding's center surface: within a winding everywhere (pressed zones
        # squeeze the gap, so the label band can reach past half of it) and within a fifth of one at the median
        dev = np.abs(t["wind"][both] - t["turn"][both])
        self.assertLess(float(dev.max()), 1.0)
        self.assertLess(float(np.median(dev)), 0.2)
        self.assertTrue(np.isnan(t["turn"][~sheet]).all())
        # along a ray outward in the rolled frame the wind field never decreases
        r = np.linspace(sc.r_inner + 1, sc.r_outer - 1, 400)
        for ang in (0.3, 2.0, 4.1):
            pts = np.stack([sc.center[0] + r * math.cos(ang), sc.center[1] + r * math.sin(ang), np.full_like(r, 9.0)], 1)
            w = sc.wind_field(pts)
            w = w[np.isfinite(w)]
            self.assertGreater(len(w), 50)
            self.assertGreaterEqual(float(np.diff(w).min()), -1e-9)


@unittest.skipUnless(HAVE, "needs numpy, scipy and zarr")
class KolleTest(unittest.TestCase):
    def test_refusals_and_off_by_default(self):
        from kit import scrollsim2 as s2
        with self.assertRaises(s2.SimError):
            s2.params(dict(BASE, kolle_glue=0.5))                     # glue needs joins
        with self.assertRaises(s2.SimError):
            s2.params(dict(BASE, **dict(KOLLE, kolle_glue_w=0.0)))
        sc = s2.Scroll2(dict(BASE, kolle_every=400.0, kolle_len=120.0))
        t = sc.truth_points(_slice(240), ("kolle",))
        self.assertEqual(int((t["kolle"] == 3).sum()), 0)              # no glue band without kolle_glue

    def test_kolle_truth_matches_the_joins_and_glue_adds_density_only_there(self):
        from kit import scrollsim2 as s2
        on = s2.Scroll2(dict(BASE, **KOLLE))
        off = s2.Scroll2(dict(BASE, **dict(KOLLE, kolle_glue=0.0)))
        o = _slice(240)
        t = on.truth_points(o, ("kolle", "uvw"))
        sheet = t["labels"] > 0
        self.assertTrue(((t["kolle"] > 0) == sheet).all())
        join = on.in_kollesis(t["u"][sheet].astype(np.float64))
        got = t["kolle"][sheet] >= 2
        self.assertGreater(float(np.mean(got == join)), 0.99)            # float32 u at join edges may differ
        self.assertGreater(int(got.sum()), 100)
        self.assertGreater(int((t["kolle"] == 3).sum()), 10)
        d_on, l_on, *_ = on.voxels(o)
        d_off, l_off, *_ = off.voxels(o)
        self.assertTrue((l_on == l_off).all())                          # the glue never moves a label
        added = np.abs(d_on - d_off)
        self.assertGreater(int((added > 1e-3).sum()), 10)
        # the glue's density lies inside joins (only its Gaussian tail reaches a neighbor's voxels)
        self.assertGreater(float(added[t["kolle"] >= 2].sum() / added.sum()), 0.99)

    def test_scrollfast_equal_with_glue(self):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        over = dict(BASE, **KOLLE, ink_um=8.0, ink_depth_um=8.0, ink_rho=0.3, ink_letter=14.0, ink_line=20.0,
                    ink_col=200.0, ink_gap=40.0, ink_margin=4.0)
        box = (4, 20, 40, 200, 40, 200)
        ref, fast = s2.Scroll2(dict(over)), F.FastScroll2(dict(over))
        want = ref.scan_block(*box, with_ink=True)
        got = fast.scan_block(*box, with_ink=True, twin=True)
        for x, y in zip(got[:4], want):
            self.assertTrue(x == y if isinstance(x, bool) else np.array_equal(x, y))
        twin = s2.Scroll2(s2.noink(over)).scan_block(*box, air=want[2])[0]
        self.assertTrue(np.array_equal(got[4], twin))


@unittest.skipUnless(HAVE, "needs numpy, scipy and zarr")
class BlockTest(unittest.TestCase):
    def test_default_kinds_unchanged_and_new_kinds_block_independent(self):
        from kit import scrollsim2 as s2
        sc = s2.Scroll2(s2.params(dict(BASE, **KOLLE), preset="crushed"))
        self.assertEqual(sorted(sc.truth_block(8, 12, 60, 100, 60, 100)), ["contact", "labels", "u", "v", "w"])
        kinds = ("turn", "kolle")
        whole = sc.truth_block(8, 16, 60, 140, 60, 140, kinds=kinds)
        for z0 in (8, 12):
            for y0 in (60, 100):
                part = sc.truth_block(z0, z0 + 4, y0, y0 + 40, 60, 140, kinds=kinds)
                for k, v in part.items():
                    np.testing.assert_array_equal(v, whole[k][z0 - 8:z0 - 4, y0 - 60:y0 - 20], err_msg=k)


@unittest.skipUnless(HAVE, "needs numpy, scipy and zarr")
class MakeTest(unittest.TestCase):
    def test_make_writes_and_verifies_turn_and_kolle(self):
        import zarr
        from kit import scrollsim2 as s2
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sim"
            doc = s2.make(out, over=dict(BASE, **KOLLE), preset=None, workers=1, block=64, chunk=64, levels=1,
                          truth="turn,kolle", progress=lambda *a, **k: None)
            self.assertTrue(doc["complete"])
            self.assertTrue(doc["render"]["verified"]["ok"])
            lab = zarr.open(str(out / "truth" / "labels.zarr" / "0"), mode="r")[:]
            k = zarr.open(str(out / "truth" / "kolle.zarr" / "0"), mode="r")[:]
            tu = zarr.open(str(out / "truth" / "turn.zarr" / "turn"), mode="r")[:]
            self.assertTrue(((k > 0) == (lab > 0)).all())
            self.assertTrue((np.isfinite(tu) == (lab > 0)).all())
            json.loads((out / "truth.json").read_text())


if __name__ == "__main__":
    unittest.main()
