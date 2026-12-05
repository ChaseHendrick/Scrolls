"""kit.simfarm splits and mixing: each item (a whole scroll) lands in one split, fixed by the seed, without changing any
data; the loader filters by split and a seeded sampler mixes groups by weight."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

TILES = {"name": "a", "kind": "hardcases", "items": 12, "seed": 3, "format": "npz",
         "hardcases": {"per_item": 2, "size": 32}, "split": {"train": 0.5, "val": 0.25, "test": 0.25}}


class SplitTest(unittest.TestCase):
    def test_split_of_is_fixed_shares_hold_and_refusals(self):
        s = {"seed": 7, "split": {"train": 0.8, "val": 0.1, "test": 0.1}}
        got = [sf.split_of(s, i) for i in range(20000)]
        self.assertEqual(got, [sf.split_of(s, i) for i in range(20000)])
        for k, share in s["split"].items():
            self.assertAlmostEqual(got.count(k) / len(got), share, delta=0.015)
        self.assertNotEqual(got, [sf.split_of(dict(s, seed=8), i) for i in range(20000)])
        self.assertIsNone(sf.split_of({"seed": 1, "split": {}}, 0))
        self.assertEqual({sf.split_of({"seed": 1, "split": {"all": 1.0}}, i) for i in range(50)}, {"all"})
        for bad in ({"train": 0.5}, {"train": 1.2, "val": -0.2}, {"1x": 1.0}, ["train"], {"train": True}):
            with self.assertRaises(sf.FarmError):
                sf.load_spec(dict(TILES, split=bad))

    @unittest.skipUnless(HAVE, "needs numpy and scipy (plan draws scrollsim2 parameters)")
    def test_a_split_changes_no_item(self):
        base = {"name": "p", "kind": "patches", "items": 6, "seed": 4, "set": {"shape": [48, 176, 176]},
                "vary": {"pitch": {"uniform": [12, 16]}}, "patch": {"size": 16, "per_item": 1}}
        with tempfile.TemporaryDirectory() as d:
            sf.plan(base, Path(d) / "a")
            sf.plan(dict(base, split={"train": 0.5, "test": 0.5}), Path(d) / "b")
            a = sf.load_manifest(Path(d) / "a")["items"]
            b = sf.load_manifest(Path(d) / "b")["items"]
            self.assertEqual(a, b)


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class LoaderTest(unittest.TestCase):
    def test_split_filter_and_mixing(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            out = d / "ds"
            sf.plan_groups([dict(TILES, name="a"), dict(TILES, name="b", seed=4, items=4)], out)
            self.assertTrue(sf.run(out, "0/1", workers=1, progress=None)["complete"])
            whole = sf.Patches(out)
            parts = {k: sf.Patches(out, split=k) for k in ("train", "val", "test")}
            self.assertEqual(sum(len(p) for p in parts.values()), len(whole))
            seen = {}
            for k, p in parts.items():
                for i in range(len(p)):
                    r = p[i]
                    self.assertEqual(r["split"], k)
                    self.assertEqual(seen.setdefault(r["item"], k), k)       # an item never straddles splits
            two = sf.Patches(out, split=["val", "test"])
            self.assertEqual(len(two), len(parts["val"]) + len(parts["test"]))
            sf.index(out)
            rows = [json.loads(x) for x in (out / "dataset.jsonl").read_text().splitlines()]
            self.assertEqual({r["item"]: r["split"] for r in rows}, seen)
            with self.assertRaises(sf.FarmError):
                sf.Patches(out, split="holdout")
            # mixing: weights choose groups, rows uniform within a group, seeded and epoch-dependent
            na = len(sf.Patches(out, group="a"))
            only_a = list(whole.sampler({"a": 1}, num_samples=500, seed=1))
            self.assertTrue(all(i < na for i in only_a))
            mix = list(whole.sampler({"a": 3, "b": 1}, num_samples=8000, seed=2))
            self.assertAlmostEqual(sum(i < na for i in mix) / len(mix), 0.75, delta=0.02)
            sm = whole.sampler({"a": 1, "b": 1}, num_samples=100, seed=5)
            first = list(sm)
            self.assertEqual(first, list(sm))
            sm.set_epoch(1)
            self.assertNotEqual(first, list(sm))
            self.assertEqual(len(sm), 100)
            for bad in ({"c": 1}, {"a": -1}, {"a": 0, "b": 0}):
                with self.assertRaises(sf.FarmError):
                    whole.sampler(bad)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class EarlierManifestTest(unittest.TestCase):
    def test_a_dataset_planned_before_the_new_fields_still_works(self):
        # a manifest as the first public simfarm wrote it: no later fields in the spec, its hash taken without them
        plain = {k: v for k, v in TILES.items() if k != "split"}   # a spec the first release could plan
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "ds"
            sf.plan(plain, out)
            mp = out / "manifest.json"
            man = json.loads(mp.read_text())
            for k in sf.LATER_FIELDS:
                man["spec"].pop(k, None)
            man["spec_sha256"] = sf._sha(man["spec"])
            mp.write_text(json.dumps(man))
            self.assertEqual(sf.plan(plain, out)["planned"], "already")       # re-plan: no refusal
            self.assertTrue(sf.run(out, "0/1", workers=1, progress=None)["complete"])
            sf.index(out)                                                        # no KeyError on the old spec
            self.assertGreater(len(sf.Patches(out)), 0)
            with self.assertRaises(sf.FarmError):                                # a real change is still refused
                sf.plan(dict(plain, seed=plain["seed"] + 1), out)
