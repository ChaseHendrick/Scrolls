"""kit.simfarm merge: finished datasets join into one grouped dataset that keeps every group and row, and clashes,
mixed scrollsim2 code and unfinished groups are refused."""
import json
import shutil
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

TILES = {"name": "t", "kind": "hardcases", "items": 3, "seed": 3, "format": "npz",
         "hardcases": {"per_item": 2, "size": 32}}


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class MergeTest(unittest.TestCase):
    def test_merge_keeps_groups_and_rows_and_refuses_clashes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            one, two = d / "one", d / "two"
            sf.plan(TILES, one)
            sf.plan_groups([dict(TILES, name="g1", seed=4), dict(TILES, name="g2", seed=5, items=2)], two)
            for o in (one, two):
                self.assertTrue(sf.run(o, "0/1", workers=1, progress=None)["complete"])
            r = sf.merge([one, two], d / "m")
            gj = (d / "m" / "groups.json").read_text()
            self.assertNotIn(str(d), gj)                         # folder names only, never a builder path
            self.assertEqual(r["groups"], ["one", "g1", "g2"])
            m = sf.Patches(d / "m")
            self.assertEqual(len(m), len(sf.Patches(one)) + len(sf.Patches(two)))
            a, b = sf.Patches(d / "m", group="one"), sf.Patches(one)
            for i in range(len(b)):
                for k, v in b[i].items():
                    if isinstance(v, np.ndarray):
                        np.testing.assert_array_equal(a[i][k], v)
            self.assertTrue(sf.verify(d / "m")["ok"])
            self.assertEqual(sf.index(d / "m")["rows"], len(m))
            self.assertTrue(sf.merge([one], d / "linked", link=True)["linked"])
            # clashes, a busy target, other code and unfinished groups are refused
            with self.assertRaises(sf.FarmError):
                sf.merge([one, one], d / "x1")
            with self.assertRaises(sf.FarmError):
                sf.merge([one, two], d / "m")
            other = d / "other"
            shutil.copytree(one, other)
            man = json.loads((other / "manifest.json").read_text())
            man["scrollsim2_code_sha256"] = "0" * 64
            (other / "manifest.json").write_text(json.dumps(man))
            with self.assertRaises(sf.FarmError):
                sf.merge([two, other], d / "x2")
            fresh = d / "fresh"
            sf.plan(dict(TILES, seed=9), fresh)
            with self.assertRaises(sf.FarmError):
                sf.merge([two, fresh], d / "x3")
            with self.assertRaises(sf.FarmError):
                sf.merge([d / "nothing"], d / "x4")


if __name__ == "__main__":
    unittest.main()
