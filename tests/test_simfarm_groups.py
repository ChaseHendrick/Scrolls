"""kit.simfarm grouped datasets: several specs in one OUT, each a named group with its own seed stream. A group's items
equal the same spec planned alone, adding a spec never changes another group, a changed spec is refused, a run
resumes, and the index and loader carry the group."""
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

PATCHES = {"name": "a", "kind": "patches", "items": 3, "seed": 9, "format": "npz", "pack": 2, "plan": "streamed",
           "set": {"shape": [48, 176, 176]}, "vary": {"pitch": {"uniform": [12, 16]}},
           "patch": {"size": 16, "per_item": 2, "truth": ["contact"]}}
TILES = {"name": "b", "kind": "hardcases", "items": 2, "seed": 3, "format": "npz",
         "hardcases": {"per_item": 3, "size": 64}}


def _rows(ds):
    return [{k: v for k, v in ds[i].items()} for i in range(len(ds))]


def _same(test, a, b):
    test.assertEqual(len(a), len(b))
    for x, y in zip(a, b):
        for k in x:
            if k in ("item", "group"):
                continue
            if isinstance(x[k], np.ndarray):
                np.testing.assert_array_equal(x[k], y[k], err_msg=k)
            else:
                test.assertEqual(x[k], y[k], k)


class NamesTest(unittest.TestCase):
    def test_expand_names_and_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "pa.json").write_text(json.dumps(PATCHES))
            (d / "tb.json").write_text(json.dumps(TILES))
            (d / "all.json").write_text(json.dumps({"specs": ["pa.json", dict(TILES, name="inline")]}))
            got = [n for n, _ in sf.expand_specs([d / "all.json"])]
            self.assertEqual(got, ["pa", "inline"])
            self.assertEqual([n for n, _ in sf.expand_specs([d / "pa.json", d / "tb.json"])], ["pa", "tb"])
            with self.assertRaises(sf.FarmError):                 # two groups of one name
                sf.expand_specs([d / "pa.json", d / "pa.json"])
            with self.assertRaises(sf.FarmError):                 # a name that is not a folder name
                sf.expand_specs([dict(PATCHES, name="../x")])
            with self.assertRaises(sf.FarmError):                 # a specs file with other fields
                sf.expand_specs([{"specs": [PATCHES], "seed": 1}])


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class GroupsTest(unittest.TestCase):
    def test_groups_equal_specs_alone_append_resume_and_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "pa.json").write_text(json.dumps(PATCHES))
            (d / "tb.json").write_text(json.dumps(TILES))
            alone_a, alone_b, grouped = d / "alone_a", d / "alone_b", d / "grouped"
            for spec, out in ((PATCHES, alone_a), (TILES, alone_b)):
                sf.plan(spec, out)
                self.assertTrue(sf.run(out, "0/1", workers=1, progress=None)["complete"])
            # one group first, stopped early, then the second group appended and the run resumed
            r = sf.plan_any([d / "pa.json"], grouped)                   # one spec into an empty folder: no groups
            self.assertNotIn("groups", r)
            with self.assertRaises(sf.FarmError):                       # a single dataset takes no groups
                sf.plan_any([d / "pa.json", d / "tb.json"], grouped)
            grouped = d / "grouped2"
            sf.plan_groups([d / "pa.json"], grouped)
            r = sf.run(grouped, "0/1", workers=1, max_items=1, progress=None)
            self.assertFalse(r["complete"])
            man_a = (sf.group_dir(grouped, "pa") / "manifest.json").read_bytes()
            r = sf.plan_any([d / "pa.json", d / "tb.json"], grouped)
            self.assertEqual([g["planned"] for g in r["groups"]], ["already", "new"])
            self.assertEqual((sf.group_dir(grouped, "pa") / "manifest.json").read_bytes(), man_a)
            self.assertEqual(sf.group_names(grouped), ["pa", "tb"])
            r = sf.run(grouped, "0/1", workers=1, progress=None)
            self.assertTrue(r["complete"])
            self.assertEqual(sf.plan_any([d / "pa.json", d / "tb.json"], grouped)["planned"], "already")
            # each group equals its spec planned alone, row for row
            _same(self, _rows(sf.Patches(grouped, group="pa")), _rows(sf.Patches(alone_a)))
            _same(self, _rows(sf.Patches(grouped, group="tb")), _rows(sf.Patches(alone_b)))
            ds = sf.Patches(grouped)
            self.assertEqual(len(ds), len(sf.Patches(alone_a)) + len(sf.Patches(alone_b)))
            items = {ds[i]["item"] for i in range(len(ds))}
            self.assertTrue(all(i.split("/")[0] in ("pa", "tb") for i in items))
            self.assertEqual(ds[len(ds) - 1]["group"], "tb")
            # a changed spec under a known name is refused; verify, status and index see both groups
            (d / "pa.json").write_text(json.dumps(dict(PATCHES, seed=10)))
            with self.assertRaises(sf.FarmError):
                sf.plan_any([d / "pa.json"], grouped)
            self.assertTrue(sf.verify(grouped)["ok"])
            st = sf.status(grouped)
            self.assertEqual((st["items"], st["left"]), (5, 0))
            ix = sf.index(grouped)
            rows = [json.loads(x) for x in (grouped / "dataset.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), ix["rows"])
            self.assertEqual(len(rows), len(ds))
            self.assertTrue(all(r["shard"].startswith(f"groups/{r['group']}/shards/") for r in rows))
            self.assertTrue(all((grouped / r["shard"]).exists() for r in rows))
            self.assertIn("| pa | patches | 3 |", (grouped / "README.md").read_text())
            with self.assertRaises(sf.FarmError):
                sf.Patches(grouped, group="nope")


if __name__ == "__main__":
    unittest.main()
