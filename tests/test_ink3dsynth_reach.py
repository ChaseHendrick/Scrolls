"""The ink-eligible zone (kit.ink3dsynth version 2): the old scored zone labels > 0 | ink > 0 admits gap voxels only
where ink is, so a map that knows the sheets but not the ink beats chance there. Scoring inside ink_reach removes
that, and leakcheck is the standing control that fails when it comes back."""
import json
import os
import tempfile
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
except ImportError:                                     # the stdlib-only CI job: skip the module
    raise unittest.SkipTest("needs numpy and scipy")

from kit import ink3dsynth as I


def _gap_crop(rng, n=24):
    """One sheet along y with an ink layer that sits partly in the gap on its face (as ScrollSim's deposit does),
    inked on a random half of the page; reach is the whole face layer, inked or not."""
    labels = np.zeros((n, n, n), np.uint16)
    labels[:, 8:12, :] = 1
    face = np.zeros((n, n, n), bool)
    face[:, 6:9, :] = True                               # two gap voxels and one sheet voxel deep
    page = rng.random((n, 1, n)) < 0.5                   # the letters: which places on the page carry ink
    ink = (face & page).astype(np.uint16)
    return {"labels": labels, "ink": ink, "reach": face.astype(np.uint8)}


def _zone_auc(score, ink, labels, reach=None):
    zone = I.zone_of(labels, ink, reach)
    iv = np.asarray(ink)[zone] > 0
    s = np.asarray(score, float)[zone]
    return I.rank_auc(s[iv], s[~iv])


class ZoneTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(3)
        self.crops = [_gap_crop(self.rng) for _ in range(4)]

    def test_old_zone_lets_geometry_score_ink(self):
        c = self.crops[0]
        outside = (c["labels"] == 0).astype(float)       # knows the sheet, not the ink
        self.assertGreater(_zone_auc(outside, c["ink"], c["labels"]), 0.65)

    def test_reach_zone_puts_geometry_at_chance(self):
        c = self.crops[0]
        outside = (c["labels"] == 0).astype(float)
        self.assertAlmostEqual(_zone_auc(outside, c["ink"], c["labels"], reach=c["reach"]), 0.5, delta=0.03)

    def test_reach_zone_still_scores_a_real_ink_map(self):
        c = self.crops[0]
        self.assertGreater(_zone_auc(c["ink"].astype(float), c["ink"], c["labels"], reach=c["reach"]), 0.99)

    def test_leak_report_fails_without_reach_and_passes_with_it(self):
        bare = [dict(c, reach=None) for c in self.crops]
        r = I.leak_report(bare)
        self.assertFalse(r["ok"])
        self.assertEqual(r["missing_reach"], 4)
        self.assertGreater(r["zones"]["old"]["mean_auc"]["outside_sheet"], 0.6)
        r = I.leak_report(self.crops)
        self.assertTrue(r["ok"], r)
        for v in r["zones"]["reach"]["mean_auc"].values():
            self.assertTrue(0.45 <= v <= 0.55, r)

    def test_leak_report_flags_a_geometry_leak_inside_reach(self):
        bad = []
        for c in self.crops:                             # ink only on the gap part of the face: geometry predicts it
            ink = c["ink"].copy()
            ink[:, 8, :] = 0
            bad.append(dict(c, ink=ink))
        r = I.leak_report(bad)
        self.assertFalse(r["ok"])
        self.assertIn("outside_sheet", r["outside_band"])

    def test_noisy_map_is_allowed_by_its_standard_error_but_never_below_the_band(self):
        rng = np.random.default_rng(5)
        rows = [_gap_crop(rng) for _ in range(9)]
        r = I.leak_report(rows, k_se=2.5)
        for v in r["zones"]["reach"]["allow"].values():
            self.assertGreaterEqual(v, 0.05)
        self.assertEqual(r["outside_band"], [], r)
        r0 = I.leak_report(rows, k_se=0.0)                # with no allowance for noise only the fixed band is left
        self.assertEqual(set(r0["zones"]["reach"]["allow"].values()), {0.05})

    def test_layers_counts_depth_without_wrapping(self):
        m = np.ones((5, 5, 5), bool)
        d = I._layers(m, steps=4)
        self.assertEqual(int(d[0, 0, 0]), 1)              # an edge voxel survives one erosion only
        self.assertEqual(int(d[2, 2, 2]), 3)


class RenderTest(unittest.TestCase):
    def test_reach_scroll_marks_every_reachable_voxel(self):
        class Fake:
            def ink_cover(self, s, z):
                return np.zeros(np.shape(s))
        f = I.reach_scroll(Fake())
        self.assertTrue(np.all(f.ink_cover(np.zeros(7), np.zeros(7)) == 1))

    def test_shard_writes_reach_and_check_and_leakcheck_read_it(self):
        with tempfile.TemporaryDirectory() as d:
            man = I.shard(d, first=3, scrolls=1, crops=1, crop=32, twin_share=0.0, workers=1, progress=lambda *_: 0)
            self.assertEqual(man["version"], I.VERSION)
            self.assertTrue(man["reach"])
            row = man["scroll_rows"][0]["crops"][0]
            z = np.load(os.path.join(d, row["file"]))
            ink, reach = z["ink"] > 0, z["ink_reach"] > 0
            self.assertFalse((ink & ~reach).any())         # every ink voxel lies inside the reach
            self.assertGreater(int(reach.sum()), int(ink.sum()))   # the reach is wider than the ink
            self.assertTrue(I.check(d)["ok"])
            crops = I.load_shard(d)
            self.assertEqual(len(crops), 1)
            self.assertIsNotNone(crops[0]["reach"])
            # a reach that leaves out an ink voxel fails check (the file is rewritten with a matching sha256)
            if ink.any():
                arrs = {k: z[k] for k in z.files}
                rk = arrs["ink_reach"].copy()
                rk[tuple(np.argwhere(ink)[0])] = 0
                arrs["ink_reach"] = rk
                p = os.path.join(d, row["file"])
                np.savez_compressed(p, **arrs)
                with open(os.path.join(d, "manifest.json")) as f:
                    m = json.load(f)
                m["scroll_rows"][0]["crops"][0]["sha256"] = I._sha(p)
                with open(os.path.join(d, "manifest.json"), "w") as f:
                    json.dump(m, f)
                self.assertFalse(I.check(d)["ok"])

    def test_render_refuses_a_reach_that_misses_ink(self):
        class Empty:
            def density_block(self, z0, z1, y0, y1, x0, x1):
                return None, None, None, np.zeros((z1 - z0, y1 - y0, x1 - x0), bool)

        class Inked:
            def scan_block(self, z0, z1, y0, y1, x0, x1, with_ink=False):
                shape = (z1 - z0, y1 - y0, x1 - x0)
                lab = np.ones(shape, np.uint16)
                return np.zeros(shape, np.uint8), lab, False, np.ones(shape, np.uint8)
        with self.assertRaises(I.SynthError):
            I.render_crop(Inked(), None, (0, 0, 0), 4, reach=Empty())

    def test_leakcheck_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            rng = np.random.default_rng(7)
            rows = []
            for i in range(4):
                c = _gap_crop(rng)
                name = f"c{i}.npz"
                np.savez_compressed(os.path.join(d, name), labels=c["labels"], ink=c["ink"], ink_reach=c["reach"])
                rows.append({"file": name})
            with open(os.path.join(d, "manifest.json"), "w") as f:
                json.dump({"scroll_rows": [{"seed": 0, "crops": rows}]}, f)
            self.assertEqual(I.main(["leakcheck", d]), 0)
            np.savez_compressed(os.path.join(d, "c0.npz"), labels=c["labels"], ink=c["ink"])   # no ink_reach
            self.assertEqual(I.main(["leakcheck", d]), 1)


class CenteredPage(unittest.TestCase):
    """Version 3: the blank left over by whole lines is split evenly, so height in a crop does not hint at ink."""

    @staticmethod
    def page(over):
        """The scroll's page writer alone: building the sheets takes seconds and the layout does not use them."""
        sc = object.__new__(I.s2.Scroll2)
        sc.p2, sc.Z, sc.s_end, sc._inkc = I.s2.params(over), over["shape"][0], 4000.0, None
        return sc

    def ink_rows(self, over):
        """The page's own ink share at each height, from the writer itself (no sheet is built)."""
        sc = self.page(over)
        z = np.arange(over["shape"][0]) + 0.5
        s = np.linspace(0, 3999, 400)
        return sc.ink_cover(s[None, :], z[:, None]).mean(1)

    def test_same_lines_and_even_blanks(self):
        for seed in range(12):
            old, new = I.sample_scroll(seed, center=False), I.sample_scroll(seed)
            n = self.page(new)._ink()["nlines"]
            if n == 0:                                     # letters too tall for one line: a blank page, as before
                self.assertEqual(old, new)
                continue
            self.assertEqual({k for k in old if old[k] != new[k]}, {"ink_margin"})
            self.assertEqual(n, self.page(old)._ink()["nlines"])
            below = new["shape"][0] - new["ink_margin"] - (n - 1) * new["ink_line"] - new["ink_letter"]
            self.assertAlmostEqual(below, new["ink_margin"], places=3)
            self.assertGreaterEqual(new["ink_margin"], old["ink_margin"] - 1e-3)

    def test_height_is_at_chance_only_when_centered(self):
        got = {}
        for center in (False, True):
            aucs = []
            for seed in range(40):
                over = I.sample_scroll(seed, center=center)
                rows = self.ink_rows(over)
                for z0 in np.linspace(0, len(rows) - 256, 5).astype(int):
                    w = rows[z0:z0 + 256]
                    if w.sum() > 0:
                        n = 1 - w
                        aucs.append((w * (np.cumsum(n) - n / 2)).sum() / (w.sum() * n.sum()))
            got[center] = float(np.mean(aucs))
        self.assertLess(got[False], 0.47, got)             # the version 2 page leans, so this check can fail
        self.assertAlmostEqual(got[True], 0.5, delta=0.02, msg=str(got))

    def test_a_page_with_no_room_stays_blank(self):
        over = {"shape": [100, 1, 1], "ink_letter": 90.0, "ink_line": 120.0, "ink_margin": 20.0}
        self.assertEqual(I.center_page(over), 20.0)


if __name__ == "__main__":
    unittest.main()
