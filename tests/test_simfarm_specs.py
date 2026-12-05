"""kit.simfarm spec helpers: `extends` (a base spec plus overrides, resolved at plan time and stored resolved) and
`grid` (one group per combination, named by its values, every group on the base's seed)."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np  # noqa: F401
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

BASE = {"name": "base", "kind": "patches", "items": 2, "seed": 5, "format": "npz",
        "set": {"shape": [48, 176, 176], "pitch": 14.0}, "vary": {"contact_share": {"uniform": [0.2, 0.6]}},
        "patch": {"size": 16, "per_item": 1}}


@unittest.skipUnless(HAVE, "needs numpy and scipy (load_spec checks item 0's scrollsim2 parameters)")
class ExtendsTest(unittest.TestCase):
    def test_extends_merges_and_refuses_cycles(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "base.json").write_text(json.dumps(BASE))
            (d / "sub").mkdir()
            (d / "sub" / "mid.json").write_text(json.dumps({"extends": "../base.json", "items": 3,
                                                            "set": {"warp": 2.0}, "patch": {"per_item": 2}}))
            (d / "sub" / "leaf.json").write_text(json.dumps({"extends": "mid.json", "seed": 8}))
            s = sf.load_spec(d / "sub" / "leaf.json")
            self.assertEqual((s["items"], s["seed"]), (3, 8))
            self.assertEqual(s["set"], {"shape": [48, 176, 176], "pitch": 14.0, "warp": 2.0})
            self.assertEqual(s["patch"]["per_item"], 2)
            self.assertEqual(s["patch"]["size"], [16, 16, 16])                # kept from the base
            self.assertEqual(s["vary"], BASE["vary"])
            self.assertNotIn("extends", s)
            # equal to writing the merged spec out by hand
            hand = dict(BASE, items=3, seed=8, set=dict(BASE["set"], warp=2.0), patch=dict(BASE["patch"], per_item=2))
            self.assertEqual(sf._sha(s), sf._sha(sf.load_spec(hand)))
            (d / "a.json").write_text(json.dumps({"extends": "b.json"}))
            (d / "b.json").write_text(json.dumps({"extends": "a.json"}))
            with self.assertRaises(sf.FarmError):
                sf.load_spec(d / "a.json")
            with self.assertRaises(sf.FarmError):
                sf.load_spec(dict(BASE, extends="missing.json"))

    def test_manifest_stores_the_resolved_spec(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "base.json").write_text(json.dumps(BASE))
            (d / "v.json").write_text(json.dumps({"extends": "base.json", "items": 1}))
            sf.plan(d / "v.json", d / "out")
            man = sf.load_manifest(d / "out")
            self.assertNotIn("extends", man["spec"])
            self.assertEqual(man["spec"]["set"]["pitch"], 14.0)


class GridTest(unittest.TestCase):
    def test_grid_expands_with_readable_names_and_one_seed(self):
        g = sf.expand_specs([dict(BASE, name="sweep", grid={"pitch": [12, 16.5], "preset": ["", "crushed"]})])
        names = [n for n, _ in g]
        self.assertEqual(names, ["sweep-pitch=12,preset=none", "sweep-pitch=12,preset=crushed",
                                 "sweep-pitch=16.5,preset=none", "sweep-pitch=16.5,preset=crushed"])
        self.assertEqual({s["seed"] for _, s in g}, {5})
        self.assertEqual([s["set"]["pitch"] for _, s in g], [12, 12, 16.5, 16.5])
        self.assertEqual([s.get("preset", "") for _, s in g], ["", "crushed", "", "crushed"])
        # a gridded key leaves vary
        g = sf.expand_specs([dict(BASE, name="s", grid={"contact_share": [0.3]})])
        self.assertNotIn("contact_share", g[0][1]["vary"])
        for bad in ({}, {"pitch": []}, {"pitch": 3}):
            with self.assertRaises(sf.FarmError):
                sf.expand_specs([dict(BASE, grid=bad)])
        with self.assertRaises(sf.FarmError):                 # a grid is groups: plan refuses it as one spec
            sf.load_spec(dict(BASE, grid={"pitch": [12]}))

    @unittest.skipUnless(HAVE, "needs numpy and scipy")
    def test_grid_plans_groups_and_items_match_by_seed(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "sweep.json").write_text(json.dumps(dict(BASE, grid={"pitch": [12, 16]})))
            r = sf.plan_any([d / "sweep.json"], d / "out")
            self.assertEqual([x["group"] for x in r["groups"]], ["sweep-pitch=12", "sweep-pitch=16"])
            a = sf.load_manifest(sf.group_dir(d / "out", "sweep-pitch=12"))["items"]
            b = sf.load_manifest(sf.group_dir(d / "out", "sweep-pitch=16"))["items"]
            for x, y in zip(a, b):                            # same scroll seed and draws; only pitch differs
                self.assertEqual(x["over"]["seed"], y["over"]["seed"])
                self.assertEqual(x["over"]["contact_share"], y["over"]["contact_share"])
                self.assertEqual((x["over"]["pitch"], y["over"]["pitch"]), (12, 16))


if __name__ == "__main__":
    unittest.main()
