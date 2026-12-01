"""VC3D's remote cache: its folder for a URL, and checking its empty-chunk markers (kit/vc3d_cache.py)."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import vc3d_fakes as fakes  # noqa: E402

from kit import vc3d_agent, vc3d_audit, vc3d_cache  # noqa: E402

OPEN = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0139/volumes/"


class TestWhere(unittest.TestCase):
    def test_folder_names_match_vc3d(self):
        # folders VC3D (villa e0bbb8b) made for these URLs in this project's cloud, 8 October 2026
        for name, digest in (("20250728140407-9.362um-1.2m-113keV-masked.zarr", "740e7d4163dba61a"),
                             ("20260102150214-2.399um-0.2m-78keV-masked.zarr", "f9800af75caa5598")):
            for url in (OPEN + name, OPEN + name + "/"):
                self.assertEqual(vc3d_cache.volume_dir(url, root="/c"), Path("/c") / f"{name}-{digest}")

    def test_cache_root_follows_vc3d(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, conf = Path(tmp) / "home", Path(tmp) / "conf"
            no_dirs = lambda p: False  # noqa: E731
            self.assertEqual(vc3d_cache.cache_root({"HOME": str(home)}, no_dirs), home / ".VC3D" / "remote_cache")
            self.assertEqual(vc3d_cache.cache_root({"HOME": str(home)}, lambda p: p == "/ephemeral"),
                             Path("/ephemeral/remote_cache"))
            conf.mkdir()
            (conf / "VC3D.ini").write_text('[mainWin]\nremote_cache_dir=/no\n[viewer]\nremote_cache_dir="/x y/c"\n')
            env = {"HOME": str(home), "VC3D_CONFIG_DIR": str(conf)}
            self.assertEqual(vc3d_cache.cache_root(env, no_dirs), Path("/x y/c"))

    def test_marker_layouts(self):
        self.assertEqual(vc3d_cache.parse_marker("level_2/10/6/7.empty"), ("chunk", 2, (10, 6, 7)))
        self.assertEqual(vc3d_cache.parse_marker("0/145/91/71.empty"), ("key", None, "0/145/91/71"))
        self.assertEqual(vc3d_cache.parse_marker(".vc_cache_empty/0/c/1/2/3.empty"), ("key", None, "0/c/1/2/3"))

    def test_marker_of_the_decoded_layout(self):
        # vc_reader marks a missing chunk <key>.missing in its decoded cache (villa baf5e60, layers.cpp)
        self.assertEqual(vc3d_cache.parse_marker("0/1/2/3.missing"), ("key", None, "0/1/2/3"))


class TestAfterVilla2440(unittest.TestCase):
    """villa #2440 (baf5e60): cache.json names the root first, and a volume without its own <name>-<hash> folder is
    cached under <root>/<scheme>/<bucket>/<path>."""

    def test_cache_json_comes_first_and_must_be_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "conf"
            conf.mkdir()
            (conf / "VC3D.ini").write_text("[viewer]\nremote_cache_dir=/ini\n")
            env = {"HOME": tmp, "VC3D_CONFIG_DIR": str(conf)}
            self.assertEqual(vc3d_cache.cache_root(env, lambda p: False), Path("/ini"))
            (conf / "cache.json").write_text(json.dumps({"version": 1, "root": "/global/cache/"}))
            self.assertEqual(vc3d_cache.cache_root(env, lambda p: False), Path("/global/cache"))
            for bad in ({"version": 2, "root": "/x"}, {"version": 1, "root": "rel"}, []):
                (conf / "cache.json").write_text(json.dumps(bad))
                with self.assertRaises(vc3d_cache.CacheError):
                    vc3d_cache.cache_root(env, lambda p: False)

    def test_decoded_folder_keys_public_https_by_s3(self):
        name = "20250728140407-9.362um-1.2m-113keV-masked.zarr"
        want = Path("/c/s3/vesuvius-challenge-open-data/PHerc0139/volumes") / name
        for url in (OPEN + name, OPEN + name + "/", "s3://vesuvius-challenge-open-data/PHerc0139/volumes/" + name):
            self.assertEqual(vc3d_cache.decoded_dir(url, "/c"), want)
        self.assertEqual(vc3d_cache.decoded_dir("https://data.aws.ash2txt.org/samples/PHerc0009B/v.zarr", "/c"),
                         Path("/c/s3/vesuvius-challenge/PHerc0009B/v.zarr"))
        self.assertEqual(vc3d_cache.decoded_dir("http://127.0.0.1:9/vol.zarr?x=1", "/c"),
                         Path("/c/http/127.0.0.1:9/vol.zarr"))
        with self.assertRaises(vc3d_cache.CacheError):
            vc3d_cache.decoded_dir("vol.zarr", "/c")

    def test_folder_vc3d_reads(self):
        url = OPEN + "v.zarr"
        with tempfile.TemporaryDirectory() as tmp:
            own, shared = Path(tmp) / vc3d_cache.volume_id(url), vc3d_cache.decoded_dir(url, tmp)
            self.assertEqual(vc3d_cache.volume_dir(url, root=tmp), own)           # nothing cached yet: as before
            shared.mkdir(parents=True)
            self.assertEqual(vc3d_cache.volume_dir(url, root=tmp), shared)
            own.mkdir()
            self.assertEqual(vc3d_cache.volume_dir(url, root=tmp), own)           # an earlier VC3D's folder wins

    def test_check_repairs_the_decoded_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            fakes.write_group(d / "vol.zarr", [64, 64, 64], fakes.ramp)
            (d / "vol.zarr" / "0" / "1" / "1" / "1").unlink()
            with fakes.S3LikeServer(d, false=1) as srv:
                url = srv.url + "/vol.zarr"
                shared = vc3d_cache.decoded_dir(url, d / "cache")
                for rel in ("0/0/0/1.missing", "0/1/1/1.missing"):
                    (shared / rel).parent.mkdir(parents=True, exist_ok=True)
                    (shared / rel).write_bytes(b"")
                rep = vc3d_cache.check(url, ledger_dir=d / "ledgers", root=d / "cache")
                self.assertEqual(rep["cache"], str(shared))
                self.assertEqual((rep["false"], rep["true"], rep["deleted"]), (["0/0/0/1.missing"], 1, 1))
                self.assertEqual(vc3d_cache.markers(shared), ["0/1/1/1.missing"])
                self.assertTrue((d / "ledgers" / f"{vc3d_cache.volume_id(url)}.json").exists())


class TestCheck(unittest.TestCase):
    """Markers against a local S3-like server: chunk 0/1/1/1 is really missing, the others exist."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        fakes.write_group(self.d / "vol.zarr", [64, 64, 64], fakes.ramp)   # 2 x 2 x 2 chunks of 32
        (self.d / "vol.zarr" / "0" / "1" / "1" / "1").unlink()
        self.root, self.ledgers = self.d / "cache", self.d / "ledgers"
        self.srv = fakes.S3LikeServer(self.d, false=1).__enter__()
        self.url = self.srv.url + "/vol.zarr"
        self.vdir = vc3d_cache.volume_dir(self.url, root=self.root)

    def tearDown(self):
        self.srv.__exit__()
        self.tmp.cleanup()

    def mark(self, *rels):
        for rel in rels:
            (self.vdir / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.vdir / rel).write_bytes(b"")

    def check(self, **kw):
        return vc3d_cache.check(self.url, ledger_dir=self.ledgers, root=self.root, **kw)

    def test_false_markers_are_deleted_and_true_ones_remembered(self):
        false = ["level_0/0/0/0.empty", "0/0/0/1.empty", ".vc_cache_empty/0/1/0/0.empty"]
        true = ["level_0/1/1/1.empty", "0/1/1/1.empty"]
        self.mark(*false, *true, "level_9/0/0/0.empty")
        rep = self.check()
        self.assertEqual((rep["markers"], rep["checked"], rep["true"], rep["deleted"]), (6, 6, 2, 3))
        self.assertEqual(sorted(rep["false"]), sorted(false))
        self.assertEqual(rep["unknown"], ["level_9/0/0/0.empty"])
        self.assertEqual(sorted(vc3d_cache.markers(self.vdir)), sorted(true + ["level_9/0/0/0.empty"]))
        led = json.loads((self.ledgers / f"{self.vdir.name}.json").read_text())
        self.assertEqual((sorted(led["genuine"]), led["url"]), (sorted(true), self.url))
        again = self.check()
        self.assertEqual((again["known_true"], again["checked"]), (2, 1))
        self.assertEqual(self.check(recheck=True)["checked"], 3)

    def test_report_only(self):
        self.mark("level_0/0/0/0.empty")
        rep = self.check(delete=False)
        self.assertEqual((rep["false"], rep["deleted"]), (["level_0/0/0/0.empty"], 0))
        self.assertTrue((self.vdir / "level_0/0/0/0.empty").exists())

    def test_cache_url_names_the_folder(self):
        given = "http://127.0.0.1:1/vol.zarr"
        vdir = vc3d_cache.volume_dir(given, root=self.root)
        (vdir / "level_0" / "0" / "0").mkdir(parents=True)
        (vdir / "level_0" / "0" / "0" / "1.empty").write_bytes(b"")
        rep = self.check(cache_url=given)
        self.assertEqual((rep["cache"], rep["deleted"]), (str(vdir), 1))

    def test_guard_lists_what_a_run_may_have_read(self):
        self.mark("level_0/0/0/0.empty")
        g = vc3d_cache.Guard(self.url, ledger_dir=self.ledgers, root=self.root)
        self.assertEqual(g.before()["deleted"], 1)          # left by an earlier run: repaired, not this run's
        self.mark("level_0/1/0/0.empty", "level_0/1/1/1.empty")   # this run: one false, one true
        led = vc3d_cache.Ledger(self.ledgers / f"{self.vdir.name}.json")
        with led.locked() as data:   # another process deleted a false marker while this run went on
            data["deleted"].append({"marker": "0/0/1/0.empty", "at": time.time()})
        after = g.after()
        self.assertEqual(after["affected"], ["0/0/1/0.empty", "level_0/1/0/0.empty"])
        self.assertEqual(g.after()["affected"], [])
        s = g.summary()
        self.assertEqual((s["checked"], s["false_deleted"], s["unknown"]), (3, 2, []))

    def test_guard_never_raises(self):
        self.mark("level_0/0/0/0.empty")
        g = vc3d_cache.Guard("http://127.0.0.1:9/nothing.zarr", ledger_dir=self.ledgers, root=self.root,
                             cache_url=self.url, store_factory=lambda: None)
        rep = g.before()
        self.assertIn("error", rep)
        self.assertEqual(rep["unknown"], ["level_0/0/0/0.empty"])
        self.assertTrue((self.vdir / "level_0/0/0/0.empty").exists())


class TestGuardTiming(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.volume = fakes.write_group(self.d / "vol.zarr", [32, 32, 32], fakes.ramp)
        self.url = "https://example.invalid/vol.zarr"
        self.root, self.ledgers = self.d / "cache", self.d / "ledgers"
        self.vdir = vc3d_cache.volume_dir(self.url, root=self.root)
        self.markers = ["0/0/0/0.empty", "level_0/0/0/0.empty"]
        self.guard = vc3d_cache.Guard(self.url, ledger_dir=self.ledgers, root=self.root,
                                     store_factory=lambda: vc3d_audit.LocalStore(self.volume))

    def mark(self):
        for rel in self.markers:
            path = self.vdir / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")

    def clock(self, values):
        # Patch only this module's clock, leaving locks and other helpers on real time.
        ticks = iter(values)
        return mock.patch.object(vc3d_cache, "time", SimpleNamespace(time=lambda: next(ticks)))

    def test_repair_before_next_window_does_not_trigger_a_third_render(self):
        calls = []

        def render():
            calls.append(1)
            if len(calls) == 1:
                self.mark()
            return 0, 0.01

        ctx = SimpleNamespace(relay_stats=lambda _: None, say=lambda _: None)
        # Rounding the repair at .0006 to .001 puts it after the next window's
        # real start at .0007, making the same two repairs count a second time.
        with self.clock([100.0, 100.0006, 100.0007, 100.002, 100.003]):
            code, _, report = vc3d_agent._guarded(ctx, self.guard, render)
        self.assertEqual((code, report["runs"], report["false_deleted"]), (0, 2, 2))
        self.assertEqual(len(calls), 2)
        self.assertNotIn("warning", report)
        self.assertEqual(self.guard.reports[-1]["affected"], [])

    def test_recreated_false_marker_is_reported_in_the_next_window(self):
        with self.clock([100.0, 100.0006, 100.0007, 100.0016, 100.0017, 100.003]):
            self.guard.before()
            self.mark()
            self.assertEqual(self.guard.after()["affected"], self.markers)
            # A renderer can cache the same chunk as empty again. Its new repair
            # must still invalidate this run, even though we saw that name before.
            self.mark()
            self.assertEqual(self.guard.after()["affected"], self.markers)
            self.assertEqual(self.guard.after()["affected"], [])
        self.assertEqual(self.guard.summary()["false_deleted"], 4)


if __name__ == "__main__":
    unittest.main()
