"""Tests for kit.simfarm: ScrollSim datasets at scale. All synthetic; small scrolls so the suite stays quick."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import numpy as np
    import scipy  # noqa: F401
    HAVE_NP = True
except ImportError:
    HAVE_NP = False
try:
    import zarr  # noqa: F401
    HAVE_ZARR = True
except ImportError:
    HAVE_ZARR = False

from kit import simfarm as sf  # noqa: E402

SMALL = {"shape": [48, 176, 176]}


def spec(**kw):
    s = {"name": "t", "kind": "patches", "items": 3, "seed": 4, "set": dict(SMALL),
         "vary": {"pitch": {"uniform": [12, 16]}, "contact_share": {"uniform": [0.2, 0.6]}},
         "patch": {"size": 16, "per_item": 2}}
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(s.get(k), dict) and k not in ("set", "vary"):
            s[k] = dict(s[k], **v)
        else:
            s[k] = v
    return s


class SpecTest(unittest.TestCase):

    def test_vary_bounds_at_their_edges(self):
        # each bound of _check_dist at its edge: accepted on the boundary, refused just past it
        ok = [{"uniform": [1.0, 1.0]}, {"int": [2, 2]}, {"loguniform": [0.001, 1.0]}, {"normal": [0.0, 0.0]},
              {"normal": [0.0, 1.0, -1.0, 1.0]}, {"choice": [3]}]
        bad = [{"uniform": [2.0, 1.0]}, {"uniform": [1.0, 2.0, 3.0, 4.0]}, {"uniform": [1.0]},
               {"uniform": [1.0, 2.0, 3.0]}, {"loguniform": [0.0, 1.0]}, {"normal": [0.0, -0.5]},
               {"normal": [0.0, 1.0, 2.0]}, {"choice": []}, {"uniform": [1.0, "x"]}, {"uniform": 1.0},
               {"beta": [1.0, 2.0]}, {"uniform": [0.0, 1.0], "int": [0, 1]}]
        for d in ok:
            with self.subTest(ok=d):
                self.assertIsNone(sf._check_dist("k", d))
        for d in bad:
            with self.subTest(bad=d), self.assertRaises(sf.FarmError):
                sf._check_dist("k", d)
    def test_refusals(self):
        bad = [
            {"nope": 1},
            {"kind": "movies"},
            {"items": 0},
            {"format": "tiff"},
            {"vary": {"pitch": {"gauss": [1, 2]}}},
            {"vary": {"pitch": {"uniform": [3, 1]}}},
            {"vary": {"pitch": {"loguniform": [0, 1]}}},
            {"vary": {"pitch": {"choice": []}}},
            {"vary": {"pitch": [12, 16]}},
            {"vary": {"pitch": {"uniform": [12, 16], "int": [1, 2]}}},
            {"vary": {"pitch": {"uniform": 12}}},
            {"vary": {"pitch": {"uniform": [12, 14, 16]}}},
            {"vary": {"pitch": {"uniform": ["a", "b"]}}},
            {"vary": {"pitch": {"normal": [3, -1]}}},
            {"vary": {"pitch": {"choice": "ab"}}},
            {"patch": {"size": 4}},
            {"patch": {"group": 0}},
            {"patch": {"colour": 1}},
            {"set": {"library": "lib.npz"}},
        ]
        for b in bad:
            with self.subTest(b=b), self.assertRaises(sf.FarmError):
                sf.load_spec(dict(spec(), **b) if "patch" not in b else spec(**b))

    @unittest.skipUnless(HAVE_NP, "needs numpy and scipy")
    def test_boundaries(self):
        ok = sf.load_spec(spec(items=1, seed=0, patch={"size": [8, 8, 8], "per_item": 1, "max_tries": 1, "group": 1,
                                                       "min_sheet": 0}))
        self.assertEqual(ok["patch"]["size"], [8, 8, 8])
        self.assertEqual(sf.load_spec(spec(patch={"size": 12}))["patch"]["size"], [12, 12, 12])
        bad = [spec(items=1.5), spec(seed=-1), spec(seed="1"), spec(patch={"size": [8, 8, 7]}),
               spec(patch={"size": [8, 8]}), spec(patch={"per_item": 0}), spec(patch={"max_tries": 0}),
               spec(patch={"min_sheet": 1}), spec(patch={"min_sheet": -0.1}),
               spec(kind="scrolls", format="npz"), {"kind": "hardcases", "vary": {"pitch": {"uniform": [12, 16]}}}]
        for b in bad:
            with self.subTest(b=b), self.assertRaises(sf.FarmError):
                sf.load_spec(b)
        self.assertEqual(sf.load_spec({"kind": "scrolls", "set": dict(SMALL)})["format"], "zarr")
        self.assertEqual(sf.load_spec(spec(set=dict(SMALL, library="x.npz"), license="cc-by-nc-4.0"))["license"],
                         "cc-by-nc-4.0")

    def test_spec_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_text("{not json")
            with self.assertRaisesRegex(sf.FarmError, "spec"):
                sf.load_spec(str(p))
            with self.assertRaises(sf.FarmError):
                sf.load_spec(str(Path(d) / "missing.json"))

    @unittest.skipUnless(HAVE_NP, "needs numpy and scipy")
    def test_bad_parameter_refused_at_plan(self):
        with self.assertRaises(sf.FarmError):
            sf.load_spec(spec(set={"shape": [48, 176, 176], "pitch": 5, "thick": 7}, vary={}))
        with self.assertRaises(sf.FarmError):
            sf.load_spec(spec(vary={"warp_typo": {"uniform": [1, 2]}}))

    @unittest.skipUnless(HAVE_NP, "needs numpy and scipy")
    def test_library_needs_nc_license(self):
        s = spec(set=dict(SMALL, library="x.npz"))
        with self.assertRaisesRegex(sf.FarmError, "cc-by-nc"):
            sf.load_spec(s)

    @unittest.skipUnless(HAVE_NP, "needs numpy and scipy")
    def test_draws_are_per_item_and_order_free(self):
        s = sf.load_spec(spec(items=50, vary={"pitch": {"uniform": [12, 16]}, "warp": {"loguniform": [1, 8]},
                                              "noise": {"normal": [3, 1, 1, 5]}, "scan": {"choice": ["", "lab"]},
                                              "zone": {"int": [100, 200]}}))
        a = [sf.draw(s, i) for i in range(50)]
        b = [sf.draw(s, i) for i in reversed(range(50))][::-1]
        self.assertEqual(a, b)
        self.assertEqual(len({d["seed"] for d in a}), 50)
        self.assertTrue(all(12 <= d["pitch"] <= 16 and 1 <= d["warp"] <= 8 and 1 <= d["noise"] <= 5 for d in a))
        self.assertTrue(all(isinstance(d["zone"], int) and 100 <= d["zone"] <= 200 for d in a))
        self.assertEqual({d["scan"] for d in a}, {"", "lab"})
        other = sf.load_spec(dict(spec(items=50), seed=5))
        self.assertNotEqual(sf.draw(other, 0)["seed"], a[0]["seed"])
        fixed = sf.load_spec(spec(set=dict(SMALL, seed=9)))
        self.assertEqual({sf.draw(fixed, i)["seed"] for i in range(3)}, {9})

    def test_shards(self):
        self.assertEqual(sf.parse_shard("2/5"), (2, 5))
        for bad in ("5/5", "x", "1/0"):
            with self.assertRaises(sf.FarmError):
                sf.parse_shard(bad)
        self.assertEqual(sf.parse_shard("auto", {"SLURM_ARRAY_TASK_ID": "3", "SLURM_ARRAY_TASK_COUNT": "8"}), (3, 8))
        self.assertEqual(sf.parse_shard("auto", {"KIT_SHARD": "1", "KIT_SHARDS": "4"}), (1, 4))
        self.assertEqual(sf.parse_shard("auto", {}), (0, 1))
        man = {"items": [{"index": i} for i in range(10)]}
        got = sorted(x["index"] for i in range(3) for x in sf.shard_items(man, i, 3))
        self.assertEqual(got, list(range(10)))

    def test_jobs_lines(self):
        lines = sf.jobs("sims/a", 3, flavor="cpu-xl", timeout="45m", bucket="me/sims")
        self.assertEqual(len(lines), 3)
        self.assertIn("--shard 2/3 --workers 16", lines[2])
        self.assertIn("-v hf://buckets/me/sims:/out", lines[0])
        self.assertIn("/out/sims/a", lines[0])
        self.assertIn("T0=$(date +%s) && pip", lines[0])
        self.assertIn("KIT_JOB_DEADLINE=$(( T0 + 2700 ))", lines[0])
        self.assertTrue(all(x.startswith("hf jobs run --detach --flavor cpu-xl --timeout 45m") for x in lines))


@unittest.skipUnless(HAVE_NP and HAVE_ZARR, "needs numpy, scipy and zarr")
class FarmTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="simfarm-test-"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _arrays(self, out, fmt="zarr"):
        man = sf.load_manifest(out)
        res = {}
        for it in man["items"]:
            sh = sf.open_shard(out, it["id"], fmt)
            res[it["id"]] = {k: np.asarray(v[:]) for k, v in sh.items()}
        return res

    def test_patch_equals_crop_of_full_make(self):
        from kit import scrollsim2 as sim
        s = spec(items=1, set=dict(SMALL, seed=21, scan="lab"), vary={},
                 patch={"size": 16, "per_item": 8, "group": 2, "truth": ["contact", "uvw"]})
        out = self.d / "ds"
        sf.plan(s, out)
        r = sf.run(out, "0/1", workers=1, progress=None)
        self.assertTrue(r["complete"], r)
        man = sf.load_manifest(out)
        over = man["items"][0]["over"]
        full = self.d / "full"
        doc = sim.make(full, over=over, workers=1, block=48, chunk=16, levels=0, progress=None,
                       truth=("contact", "uvw"))
        self.assertTrue(doc["complete"])
        ct = np.asarray(zarr.open_group(str(full / "ct.zarr"), mode="r")["0"][:])
        lab = np.asarray(zarr.open_group(str(full / "truth" / "labels.zarr"), mode="r")["0"][:])
        con = np.asarray(zarr.open_group(str(full / "truth" / "contact.zarr"), mode="r")["0"][:])
        w = np.asarray(zarr.open_group(str(full / "truth" / "uvw.zarr"), mode="r")["w"][:])
        rec = json.loads((out / "shards" / "i000000.json").read_text())
        arr = self._arrays(out)["i000000"]
        self.assertEqual(len(rec["rows"]), 8)
        for row in rec["rows"]:
            z, y, x = row["origin"]
            sl = (slice(z, z + 16), slice(y, y + 16), slice(x, x + 16))
            i = row["row"]
            np.testing.assert_array_equal(arr["ct"][i], ct[sl])
            np.testing.assert_array_equal(arr["labels"][i], lab[sl])
            np.testing.assert_array_equal(arr["contact"][i], con[sl])
            np.testing.assert_array_equal(arr["w"][i], w[sl])
        self.assertGreater(max(r["sheet_share"] for r in rec["rows"]), 0.05)
        self.assertEqual(rec["renders"], 1)            # one group of 2^3 patches

    def test_shard_split_gives_the_same_dataset(self):
        s = spec()
        a, b = self.d / "a", self.d / "b"
        sf.plan(s, a)
        sf.plan(s, b)
        self.assertTrue(sf.run(a, "0/1", workers=2, progress=None)["complete"])
        for i in (1, 0):
            r = sf.run(b, f"{i}/2", workers=1, progress=None)
            self.assertTrue(r["complete"], r)
        self.assertEqual(sf.status(b)["done"], 3)
        x, y = self._arrays(a), self._arrays(b)
        self.assertEqual(sorted(x), sorted(y))
        for k in x:
            for name in x[k]:
                np.testing.assert_array_equal(x[k][name], y[k][name])
        self.assertEqual(sf.plan(s, a)["planned"], "already")
        with self.assertRaises(sf.FarmError):
            sf.plan(dict(s, seed=99), a)

    def test_deadline_stop_and_resume(self):
        out = self.d / "ds"
        sf.plan(spec(), out)
        env = {"KIT_JOB_DEADLINE": str(time.time() - 1), "KIT_JOB_SPARE_S": "0"}
        r = sf.run(out, "0/1", workers=2, environ=env, progress=None)
        self.assertEqual((r["stopped"], r["rendered"], r["complete"]), ("deadline", 0, False))
        r = sf.run(out, "0/1", workers=1, max_items=1, progress=None)
        self.assertEqual((r["stopped"], r["rendered"], r["left"]), ("max_items", 1, 2))
        # a shard whose data landed but whose record did not counts as not done and is rendered again
        (out / "shards" / "i000001.zarr").mkdir(parents=True)
        r = sf.run(out, "0/1", workers=2, progress=None)
        self.assertTrue(r["complete"], r)
        self.assertEqual(r["rendered"], 2)
        self.assertTrue(sf.verify(out)["ok"])

    def test_verify_catches_damage(self):
        out = self.d / "ds"
        sf.plan(spec(items=1), out)
        sf.run(out, "0/1", workers=1, progress=None)
        self.assertTrue(sf.verify(out)["ok"])
        p = out / "shards" / "i000000.json"
        rec = json.loads(p.read_text())
        rec["arrays"]["ct"][1][0] = 99
        p.write_text(json.dumps(rec))
        self.assertFalse(sf.verify(out)["ok"])

    def test_npz_loader_index_and_card(self):
        out = self.d / "ds"
        sf.plan(spec(format="npz", patch={"truth": ["uvw"]}), out)
        sf.run(out, "0/1", workers=2, progress=None)
        ds = sf.Patches(out)
        self.assertEqual(len(ds), 6)
        x = ds[-1]
        self.assertEqual(x["ct"].shape, (16, 16, 16))
        self.assertEqual(x["ct"].dtype, np.uint8)
        self.assertTrue(np.isfinite(x["u"][x["labels"] > 0]).all())
        self.assertEqual(sorted(sf.Patches(out, arrays=["labels"])[0]), ["item", "labels", "origin", "row"])
        r = sf.index(out)
        self.assertEqual(r["rows"], 6)
        rows = [json.loads(line) for line in (out / "dataset.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(row["shard"].endswith(".npz") for row in rows))
        card = (out / "README.md").read_text()
        self.assertIn("synthetic", card)
        self.assertIn("not real CT", card)
        self.assertIn("license: cc-by-4.0", card)

    def test_noink_twin(self):
        out = self.d / "ds"
        s = spec(items=1, set=dict(SMALL, seed=3, ink_um=6, ink_depth_um=8, ink_rho=0.4, ink_letter=12,
                                   ink_line=16, ink_margin=4, ink_col=256, ink_gap=8, ink_space=0.0),
                 vary={}, patch={"size": 24, "per_item": 2, "noink_twin": True, "min_sheet": 0.2})
        sf.plan(s, out)
        self.assertTrue(sf.run(out, "0/1", workers=1, progress=None)["complete"])
        a = self._arrays(out)["i000000"]
        self.assertIn("ink", a)
        diff = a["ct"].astype(int) != a["ct_noink"].astype(int)
        self.assertGreater(int(a["ink"].sum()), 0)
        self.assertGreater(int(diff.sum()), 0)
        # the twin comes from the scroll's own geometry pass (kit.scrollfast): equal bit for bit to a separate noink
        # twin scroll's render of the same box, and the CT to scrollsim2's
        from kit import scrollsim2 as s2
        rec = json.loads((out / "shards" / "i000000.json").read_text())
        over = sf.load_manifest(out)["items"][0]["over"]
        for k, row in enumerate(rec["rows"]):
            z, y, x = row["origin"]
            box = (z, z + 24, y, y + 24, x, x + 24)
            self.assertTrue(np.array_equal(a["ct_noink"][k], s2.Scroll2(s2.params(s2.noink(over))).scan_block(*box)[0]))
            self.assertTrue(np.array_equal(a["ct"][k], s2.Scroll2(s2.params(over)).scan_block(*box)[0]))

    def test_hardcases_and_scrolls_kinds(self):
        out = self.d / "hc"
        sf.plan({"kind": "hardcases", "items": 2, "seed": 3, "hardcases": {"per_item": 3, "size": 64}}, out)
        self.assertTrue(sf.run(out, "0/1", workers=2, progress=None)["complete"])
        ds = sf.Patches(out)
        self.assertEqual(len(ds), 6)
        self.assertEqual(ds[0]["image"].shape, (64, 64))
        self.assertTrue(sf.verify(out)["ok"])
        sc = self.d / "sc"
        sf.plan({"kind": "scrolls", "items": 1, "set": dict(SMALL), "scroll": {"block": 64, "chunk": 32, "levels": 1}},
                sc)
        r = sf.run(sc, "0/1", workers=2, progress=None)
        self.assertTrue(r["complete"], r)
        self.assertTrue(sf.verify(sc)["ok"])
        self.assertEqual(sf.index(sc)["rows"], 1)

    def test_cli(self):
        out = self.d / "ds"
        sp = self.d / "spec.json"
        sp.write_text(json.dumps(spec(items=1, patch={"per_item": 1})))
        env = dict(os.environ, PYTHONPATH=str(ROOT))

        def go(*a):
            return subprocess.run([sys.executable, "-m", "kit.simfarm", *a], capture_output=True, text=True, env=env,
                                  cwd=str(ROOT))
        self.assertEqual(go("plan", str(sp), str(out)).returncode, 0)
        r = go("run", str(out), "--shard", "0/1", "--workers", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["complete"])
        self.assertEqual(json.loads(go("status", str(out)).stdout)["done"], 1)
        self.assertEqual(go("verify", str(out)).returncode, 0)
        self.assertEqual(go("plan", str(self.d / "x.json"), str(self.d / "y")).returncode, 2)
        e = go("estimate", str(sp), "--workers", "2", "--hours", "1")
        self.assertEqual(e.returncode, 0, e.stderr)
        self.assertEqual(json.loads(e.stdout)["jobs_for_hours"], 1)


if __name__ == "__main__":
    unittest.main()
