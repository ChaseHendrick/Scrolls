"""kit.simfarm_viz: preview contact sheets, card stats and histograms (with a reference volume), on synthetic data
only; the reference volumes here are synthetic stand-ins."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    import zarr
    from PIL import Image
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

PATCHES = {"name": "p", "kind": "patches", "items": 3, "seed": 9, "format": "npz",
           "set": {"shape": [48, 176, 176]}, "vary": {"pitch": {"uniform": [12, 16]}},
           "patch": {"size": 24, "per_item": 2, "truth": ["contact", "turn"]}, "split": {"train": 0.5, "test": 0.5}}
TILES = {"name": "t", "kind": "hardcases", "items": 4, "seed": 3, "format": "npz",
         "hardcases": {"per_item": 2, "size": 32}}


@unittest.skipUnless(HAVE, "needs numpy, scipy, zarr and Pillow")
class VizTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.d = Path(cls.tmp.name)
        cls.out = cls.d / "ds"
        sf.plan_groups([PATCHES, TILES], cls.out)
        assert sf.run(cls.out, "0/1", workers=1, progress=None)["complete"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_gray_distance_is_zero_to_itself_and_grows_with_a_shift(self):
        from kit import simfarm_viz as viz
        a = np.random.default_rng(0).integers(40, 200, 50000).astype(np.uint8)
        self.assertEqual(viz.gray_distance(a, a), {"wasserstein_gray_levels": 0.0, "ks": 0.0})
        d = viz.gray_distance(a, (a + 10).astype(np.uint8))
        self.assertAlmostEqual(d["wasserstein_gray_levels"], 10.0, delta=0.01)
        self.assertGreater(d["ks"], 0.05)

    def test_stats_match_the_rows_and_the_card_shows_them(self):
        from kit import simfarm_viz as viz
        st = viz.stats(self.out)
        n = {(r["group"], r["split"]): r["n"] for r in st["rows"] if r["field"] == "sheet_share"}
        for sp in ("train", "test"):
            self.assertEqual(n.get(("p", sp), 0), len(sf.Patches(self.out, group="p", split=sp)), sp)
        self.assertFalse(any(g == "t" for g, _ in n))          # hard-case tile records carry no sheet share
        vox = [r for r in st["rows"] if r["field"] == "voxel_um"]
        self.assertTrue(vox and all(r["group"] == "p" for r in vox))
        sf.index(self.out)
        card = (self.out / "README.md").read_text()
        self.assertIn("## Stats", card)
        self.assertIn("| p | train | sheet_share |", card)
        self.assertTrue((self.out / "stats.png").is_file())

    def test_card_gray_panel_matches_hist(self):
        from kit import simfarm_viz as viz
        sf.index(self.out)
        card = (self.out / "README.md").read_text()
        self.assertIn("### Gray values", card)
        self.assertIn("![CT gray-value histogram per group and split](gray.png)", card)
        self.assertTrue((self.out / "gray.png").is_file())
        ds = sf.Patches(sf.group_dir(self.out, "p"), split="train")
        v = viz._gray_values(ds, 200, "ct", 0)
        gray = card.split("### Gray values", 1)[1].split("![", 1)[0].splitlines()
        row = [l for l in gray if l.startswith("| p | train | ")]
        self.assertEqual(len(row), 1)
        cells = [c.strip() for c in row[0].strip("|").split("|")]
        self.assertEqual(float(cells[3]), round(float(v.mean()), 1))      # the mean of hist's own sample
        self.assertEqual(float(cells[5]), float(np.percentile(v, 50)))
        self.assertTrue(any(l.startswith("| t | ") for l in gray))                # hard-case tiles too
        path, lines = viz.gray_panel(self.out, self.d / "g.png", rows=1, seed=1)
        self.assertNotEqual([l for l in lines if l.startswith("| p | ")],
                            [l for l in gray if l.startswith("| p | ")])           # the sample matters

    def test_hist_with_a_reference_and_its_control(self):
        from kit import simfarm_viz as viz
        ds = sf.Patches(sf.group_dir(self.out, "p"), split="train")
        own = np.concatenate([np.asarray(ds[i]["ct"]).ravel() for i in range(len(ds))])
        # stand-ins: a volume of this dataset's own gray values (the control) and one shifted by 30 levels
        rng = np.random.default_rng(1)
        for name, shift in (("same", 0), ("shifted", 30)):
            v = rng.choice(own, size=96 ** 3).reshape(96, 96, 96).astype(np.int16) + shift
            zarr.save_array(str(self.d / f"{name}.zarr"), np.clip(v, 0, 255).astype(np.uint8))
        same = viz.hist(self.out, group="p", ref=self.d / "same.zarr", path=self.d / "h_same.json")
        shifted = viz.hist(self.out, group="p", ref=self.d / "shifted.zarr", path=self.d / "h_shift.json")
        e1 = [e for e in same["groups"] if e["split"] == "train"][0]      # the train split against both stand-ins
        e2 = [e for e in shifted["groups"] if e["split"] == "train"][0]
        self.assertLess(e1["vs_ref"]["wasserstein_gray_levels"], 2)
        self.assertLess(e1["vs_ref"]["ks"], 0.05)
        self.assertGreater(e2["vs_ref"]["wasserstein_gray_levels"], 25)
        self.assertGreater(e2["vs_ref"]["ks"], 5 * e1["vs_ref"]["ks"])
        e = same["groups"][0]
        self.assertEqual(sum(e["gray"]["counts"]), e["gray"]["n"])
        self.assertIn("turn", e)
        self.assertEqual({x["split"] for x in same["groups"]}, {"train", "test"})
        self.assertTrue(Path(same["png"]).is_file())
        doc = json.loads((self.d / "h_same.json").read_text())
        self.assertEqual(doc["ref"]["samples"], 8 * 64 ** 3)
        # a float reference is scaled and says so
        zarr.save_array(str(self.d / "f.zarr"), rng.normal(0.5, 0.1, (80, 80, 80)).astype(np.float32))
        h = viz.hist(self.out, group="t", ref=self.d / "f.zarr", path=self.d / "h_f.json")
        self.assertIn("scaled from float32", h["ref"]["note"])
        with self.assertRaises(sf.FarmError):
            viz.hist(self.out, group="nope", path=self.d / "x.json")

    def test_overlay_colors_a_border_alike_on_every_side(self):
        """A labelled square on background: the pixels on all four of its borders take the square's color."""
        from kit import simfarm_viz
        lab = np.zeros((8, 8), int)
        lab[2:5, 2:5] = 1
        rgb = simfarm_viz._overlay(np.zeros((8, 8)), lab)
        want = list(simfarm_viz.COLORS[1])
        for where, at in (("top", (2, 3)), ("left", (3, 2)), ("bottom", (5, 3)), ("right", (3, 5))):
            with self.subTest(border=where):
                self.assertEqual(rgb[at].tolist(), want)
        lab = np.zeros((4, 4), int)
        lab[3, 2:] = 2                                    # the last row is not a neighbor of the first
        lab[0, 2:] = 1
        self.assertEqual(simfarm_viz._overlay(np.zeros((4, 4)), lab)[0, 2].tolist(), list(simfarm_viz.COLORS[1]))

    def test_preview_draws_each_group_and_plans_nothing(self):
        from kit import simfarm_viz as viz
        out = self.d / "prev"
        doc = viz.preview([dict(PATCHES, name="a"), dict(TILES, name="b"),
                           dict(PATCHES, name="c", kind="scrolls", format="zarr", split={}, patch={})], out, n=2, size=24)
        self.assertEqual([g["group"] for g in doc["groups"]], ["a", "b", "c"])
        self.assertEqual(doc["groups"][2]["previewed_as"], "patches")
        self.assertTrue(all(len(g["items"]) == 2 for g in doc["groups"]))
        im = Image.open(out / "preview.png")
        self.assertEqual(im.size[0], 8 + 2 * (160 + 8) + 2 * 160 + 8)
        self.assertFalse((out / "manifest.json").exists() or (out / "groups.json").exists())


if __name__ == "__main__":
    unittest.main()
