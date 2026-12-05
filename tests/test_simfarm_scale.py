"""kit.simfarm at scale: packed shards equal unpacked items bit for bit and do not depend on the shard count, a
streamed plan gives the listed plan's items, and the index and loader handle a million rows without rendering."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

SPEC = {"name": "t", "kind": "patches", "items": 5, "seed": 9, "format": "npz", "set": {"shape": [48, 176, 176]},
        "vary": {"pitch": {"uniform": [12, 16]}, "contact_share": {"uniform": [0.2, 0.6]}},
        "patch": {"size": 16, "per_item": 2, "truth": ["contact"]}}


def _arrays(out, man):
    """{item id: {array: rows}} of a finished dataset, whatever its packing."""
    res = {}
    for uid, rec in sf._records(out, man).items():
        sh = sf.open_shard(out, uid, man["spec"]["format"])
        for r in rec["rows"]:
            iid = r.get("item", uid)
            for k, a in sh.items():
                res.setdefault(iid, {}).setdefault(k, []).append(np.asarray(a[r["row"]]))
    return {i: {k: np.stack(v) for k, v in d.items()} for i, d in res.items()}


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class ScaleTest(unittest.TestCase):
    def test_streamed_plan_matches_listed(self):
        with tempfile.TemporaryDirectory() as d:
            sf.plan(SPEC, Path(d) / "a")
            sf.plan(dict(SPEC, plan="streamed"), Path(d) / "b")
            a, b = sf.load_manifest(Path(d) / "a"), sf.load_manifest(Path(d) / "b")
            self.assertIsNone(b["items"])
            self.assertLess((Path(d) / "b" / "manifest.json").stat().st_size, 4000)
            for i in range(SPEC["items"]):
                self.assertEqual(sf.get_item(a, i), sf.get_item(b, i))
            for man in (a, b):                                  # both plans refuse an index outside the plan
                for bad in (-1, SPEC["items"]):
                    with self.assertRaises(sf.FarmError):
                        sf.get_item(man, bad)
        with self.assertRaises(sf.FarmError):
            sf.load_spec(dict(SPEC, plan="lazy"))
        with self.assertRaises(sf.FarmError):
            sf.load_spec(dict(SPEC, pack=0))
        with self.assertRaises(sf.FarmError):
            sf.load_spec(dict(SPEC, kind="scrolls", format="zarr", pack=2))

    def test_packed_equals_unpacked_and_shard_count_free(self):
        with tempfile.TemporaryDirectory() as d:
            one, packed, split = Path(d) / "one", Path(d) / "packed", Path(d) / "split"
            sf.plan(SPEC, one)
            sf.run(one, "0/1", workers=1, progress=None)
            sp = dict(SPEC, pack=2, plan="streamed")
            sf.plan(sp, packed)
            r = sf.run(packed, "0/1", workers=2, progress=None)
            self.assertTrue(r["complete"])
            self.assertEqual(sorted(os.listdir(packed / "shards")),
                             ["p000000.json", "p000000.npz", "p000001.json", "p000001.npz", "p000002.json",
                              "p000002.npz"])                          # 5 items in packs of 2: three files
            sf.plan(sp, split)
            for i in range(3):
                sf.run(split, f"{i}/3", workers=1, progress=None)
            A = _arrays(one, sf.load_manifest(one))
            for out in (packed, split):
                B = _arrays(out, sf.load_manifest(out))
                self.assertEqual(sorted(A), sorted(B))
                for iid in A:
                    self.assertEqual(sorted(A[iid]), sorted(B[iid]))
                    for k in A[iid]:
                        self.assertTrue(np.array_equal(A[iid][k], B[iid][k]), (out.name, iid, k))
            st = sf.status(packed)
            self.assertEqual((st["done"], st["left"], st["units"]), (5, 0, 3))
            self.assertTrue(sf.verify(packed)["ok"])
            ds = sf.Patches(packed)
            self.assertEqual(len(ds), 10)
            x = ds[7]
            self.assertEqual(x["item"], "i000003")
            self.assertTrue(np.array_equal(x["ct"], A["i000003"]["ct"][1]))
            self.assertEqual(sf.index(packed)["rows"], 10)

    def test_index_and_loader_at_a_million_rows(self):
        # fabricated records and tiny shards: the bookkeeping at 1e6 rows, not a render
        n_items, pack = 1_000_000, 50_000
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            sp = dict(SPEC, items=n_items, pack=pack, plan="streamed", patch=dict(SPEC["patch"], per_item=1))
            sf.plan(sp, out)
            man = sf.load_manifest(out)
            self.assertEqual(sf.n_units(man), 20)
            (out / "shards").mkdir()
            for u in range(sf.n_units(man)):
                i0 = u * pack
                rows = [{"row": r, "item": sf.item_id(i0 + r), "item_index": i0 + r, "item_row": 0,
                         "origin": [0, r % 100, 7]} for r in range(pack)]
                np.savez(out / "shards" / f"{sf.unit_id(man, u)}.npz",
                         ct=(np.arange(pack, dtype=np.int64) + i0).astype(np.uint32).reshape(-1, 1))
                (out / "shards" / f"{sf.unit_id(man, u)}.json").write_text(json.dumps(
                    {"id": sf.unit_id(man, u), "pack": u, "items": [r["item"] for r in rows], "count": pack,
                     "rows": rows, "arrays": {"ct": ["uint32", [pack, 1]]}}))
            t = time.time()
            ds = sf.Patches(out)
            self.assertEqual(len(ds), n_items)
            for i in (0, 1, 49_999, 50_000, 777_777, n_items - 1, -1):
                x = ds[i]
                j = i % n_items
                self.assertEqual(int(x["ct"][0]), j)
                self.assertEqual(x["item"], sf.item_id(j))
                self.assertEqual(x["origin"], [0, j % pack % 100, 7])
            with self.assertRaises(IndexError):
                ds[n_items]
            self.assertLess(ds.item_index.nbytes + ds.origins.nbytes + ds.start.nbytes, 25_000_000)
            self.assertEqual(sf.index(out)["rows"], n_items)
            with open(out / "dataset.jsonl") as f:
                self.assertEqual(sum(1 for _ in f), n_items)
            st = sf.status(out)
            self.assertEqual((st["done"], st["left"]), (n_items, 0))
            self.assertLess(time.time() - t, 240)
            self.assertEqual(sf.get_item(man, n_items - 1)["id"], "i999999")


if __name__ == "__main__":
    unittest.main()
