"""kit.compilecache: torch.compile caches carried between machines. Store handling runs everywhere with fake cache
files; the bit-exactness test compiles a small model on CPU and is skipped where torch is not installed."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from kit import compilecache as C

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "scripts" / "compilecache" / "ccbench.py"
QUIET = lambda msg: None
KEY = "torch2.15.0-cpu-tritonnone-cudanone-py3.13-cpu-x86-64-avx512"
WRITE = ("import os,pathlib,sys;p=pathlib.Path(os.environ['TORCHINDUCTOR_CACHE_DIR'])/'fxgraph'/'a';"
         "p.mkdir(parents=True);(p/'x').write_text('hi');sys.exit({code})")


def put(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def child_env(**extra):
    e = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN",) + C.CACHE_DIRS + C.CACHE_SWITCHES}
    e.update(PYTHONPATH=str(ROOT), **extra)
    return e


def cli(*args, env=None):
    """python -m kit.compilecache ARGS in a child, with this repository on the path."""
    return subprocess.run([sys.executable, "-m", "kit.compilecache", *args], capture_output=True, text=True,
                          env=child_env(**(env or {})), cwd=str(ROOT), timeout=300)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cc-test-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.store = self.tmp / "store"
        self.key_dir = self.store / KEY

    def job(self, name, files, restore_first=True, **kw):
        """One writer: restore into a fresh local dir, add files, save. Returns save()'s result."""
        local = self.tmp / f"local-{name}"
        r = C.restore(self.key_dir, local, say=QUIET) if restore_first else {}
        for rel, text in files.items():
            put(local, rel, text)
        return C.save(self.key_dir, local, r, say=QUIET, **kw)


class KeyAndRun(Base):
    def test_frozen_names_refused_unless_allowed(self):
        for run in ("demo-heldout-7", "demo-SEALED-1", "demo-frozen-3", "Frozen"):
            self.assertTrue(C.frozen_run(run))
            with self.assertRaises(C.CompileCacheRefused):
                C.check_run(run)
            self.assertEqual(C.check_run(run, allow_frozen=True), run)
        for run in (None, "", "fit-12", "train-b"):
            self.assertFalse(C.frozen_run(run))
            C.check_run(run)

    def test_the_tool_runs_alone_without_the_rest_of_kit(self):
        alone = self.tmp / "alone" / "kit"
        alone.mkdir(parents=True)
        (alone / "__init__.py").write_text("")
        shutil.copy(C.__file__, alone / "compilecache.py")
        out = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                              "from kit import compilecache as C; print(C.check_run('r1'))",
                              str(alone.parent)], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "r1")

    def test_key_names_every_build_fact(self):
        gpu = {"torch": "2.14.1+cu132", "triton": "3.6.0", "cuda": "13.2", "python": "3.12",
               "gpu": "NVIDIA RTX PRO 6000 Blackwell Server Edition", "cc": "12.0"}
        self.assertEqual(C.key_from_facts(gpu), "torch2.14.1-cu132-triton3.6.0-cuda13.2-py3.12-"
                                                 "NVIDIA-RTX-PRO-6000-Blackwell-Server-Edition-sm12.0")
        cpu = {"torch": "2.15.0+cpu", "triton": None, "cuda": None, "python": "3.13", "machine": "x86_64",
               "cpu_isa": "avx512"}
        self.assertEqual(C.key_from_facts(cpu), KEY)
        for change in ({"cc": "9.0", "gpu": "NVIDIA H200"}, {"triton": "3.5.0"}, {"torch": "2.14.1+cu130"},
                       {"cuda": "13.0"}, {"python": "3.14"}):
            self.assertNotEqual(C.key_from_facts(dict(gpu, **change)), C.key_from_facts(gpu), change)
        self.assertIsNone(C.key_from_facts({}))
        self.assertIsNone(C.key_from_facts({"torch": None, "python": "3.12"}))

    def test_key_extra_changes_key_and_stays_a_safe_name(self):
        cpu = {"torch": "2.15.0+cpu", "python": "3.13", "machine": "x86_64", "cpu_isa": "avx2"}
        plain = C.key_from_facts(cpu)
        a = C.key_from_facts(cpu, "model 0123abcd patch=3f2e")
        b = C.key_from_facts(cpu, "model 0123abcd patch-3f2e")          # the same slug, another digest
        self.assertTrue(a.startswith(plain + "-x-model-0123abcd-patch-3f2e-"))
        self.assertNotEqual(a, b)
        self.assertEqual(a, C.key_from_facts(cpu, "model 0123abcd patch=3f2e"))
        long_key = C.key_from_facts(dict(cpu, gpu="G" * 300), "../../etc/" + "y" * 300)
        self.assertLessEqual(len(long_key), C.KEY_MAX)
        self.assertEqual(C.check_key(long_key), long_key)
        self.assertNotIn("/", a + long_key)
        for bad in ("../x", "a/b", "", ".", "-x", "x" * 201, None):
            with self.assertRaises(ValueError):
                C.check_key(bad)

    def test_probe_reads_this_python_without_torch_import(self):
        facts = C.probe()
        self.assertEqual(facts["python"], "%d.%d" % sys.version_info[:2])
        self.assertIn("torch", facts)
        self.assertEqual(C.probe("/nonexistent/python"), {})
        self.assertNotIn("import torch", C.PROBE)
        self.assertNotIn("__import__", C.PROBE)

    def test_resolve_python(self):
        self.assertEqual(C.resolve_python(["/opt/venv/bin/python", "x.py"]), "/opt/venv/bin/python")
        self.assertEqual(C.resolve_python(["/opt/venv/bin/python3.12", "x.py"]), "/opt/venv/bin/python3.12")
        self.assertEqual(C.resolve_python(["bash", "-c", "x"]), sys.executable)
        self.assertEqual(C.resolve_python(["bash"], python="/p/python"), "/p/python")

    def test_env_for_keeps_a_switch_the_caller_set(self):
        e = C.env_for("/tmp/x", environ={})
        self.assertEqual(e["TORCHINDUCTOR_CACHE_DIR"], "/tmp/x/inductor")
        self.assertEqual(e["TRITON_CACHE_DIR"], "/tmp/x/triton")
        self.assertEqual((e["TORCHINDUCTOR_FX_GRAPH_CACHE"], e["TORCHINDUCTOR_AUTOGRAD_CACHE"]), ("1", "1"))
        e = C.env_for("/tmp/x", environ={"TORCHINDUCTOR_FX_GRAPH_CACHE": "0"})
        self.assertNotIn("TORCHINDUCTOR_FX_GRAPH_CACHE", e)
        self.assertEqual(e["TORCHINDUCTOR_AUTOGRAD_CACHE"], "1")


class Store(Base):
    def test_cold_start_on_missing_or_unusable_store(self):
        r = C.restore(self.store / "nope", self.tmp / "l1", say=QUIET)
        self.assertFalse(r["hit"])
        self.assertEqual(r["files"], 0)
        blocker = put(self.tmp, "file-not-dir", "x")                # a store that is a file: cannot list, cannot save
        r = C.restore(blocker / KEY, self.tmp / "l2", say=QUIET)
        self.assertFalse(r["hit"])
        put(self.tmp / "l2", "inductor/fxgraph/a/b", "graph")
        s = C.save(blocker / KEY, self.tmp / "l2", r, say=QUIET)
        self.assertFalse(s["saved"])
        self.assertIn("Error", s["reason"])

    def test_round_trip_saves_only_new_files(self):
        s1 = self.job("a", {"inductor/fxgraph/aa/k1/e1": "one", "triton/h1/k.cubin": "bin"},
                       key_info={"key": KEY, "extra": "model abc"})
        self.assertTrue(s1["saved"])
        self.assertEqual(s1["files"], 2)
        self.assertEqual(json.loads((self.key_dir / C.KEY_FILE).read_text())["extra"], "model abc")
        local = self.tmp / "local-b"
        r = C.restore(self.key_dir, local, say=QUIET)
        self.assertTrue(r["hit"])
        self.assertEqual((local / "inductor/fxgraph/aa/k1/e1").read_text(), "one")
        self.assertEqual(C.save(self.key_dir, local, r, say=QUIET)["reason"], "no new entries")
        put(local, "inductor/fxgraph/bb/k2/e2", "two")
        put(local, "inductor/locks/x.lock", "")                      # never saved
        put(local, "inductor/aa/__pycache__/c.cpython-313.pyc", "bytecode")
        put(local, "triton/tmp.pid_12_34/k.cubin", "in flight")
        s2 = C.save(self.key_dir, local, r, say=QUIET, key_info={"key": KEY, "extra": "another"})
        self.assertEqual((s2["new_files"], s2["files"]), (1, 1))
        self.assertEqual(len(C.list_shards(self.key_dir)), 2)
        self.assertEqual(json.loads((self.key_dir / C.KEY_FILE).read_text())["extra"], "model abc")  # never replaced
        r3 = C.restore(self.key_dir, self.tmp / "local-c", say=QUIET)
        self.assertEqual(sorted(r3["manifest"]), ["inductor/fxgraph/aa/k1/e1", "inductor/fxgraph/bb/k2/e2",
                                                  "triton/h1/k.cubin"])

    def test_shard_name_is_content_hash(self):
        s1 = self.job("a", {"inductor/x": "same"}, restore_first=False)
        s2 = self.job("b", {"inductor/x": "same"}, restore_first=False)
        self.assertEqual(s1["shard"], s2["shard"])
        self.assertTrue(s2["existed"])
        self.assertEqual(len(C.list_shards(self.key_dir)), 1)

    def test_save_never_touches_another_key(self):
        other = self.store / "torch2.14.1-other-key"
        put(other, "shard-" + "2" * 32 + ".tar", "another key's shard, not checked here")
        before = sorted(os.listdir(other))
        for i in range(3):
            self.job(f"k{i}", {f"inductor/big{i}": "z" * 200_000 + str(i)}, restore_first=False)
        self.assertEqual(sorted(os.listdir(other)), before)

    def test_atomic_save_leaves_no_part_and_rename_fallback_works(self):
        s = self.job("a", {"inductor/x": "x" * 1000})
        self.assertEqual([p for p in os.listdir(self.key_dir) if p.endswith(".part")], [])
        self.assertTrue(C.restore(self.key_dir, self.tmp / "chk", say=QUIET)["hit"])
        real = os.replace
        calls = []

        def no_rename(src, dst):                                     # a mount that cannot rename
            if str(dst).startswith(str(self.key_dir)):
                calls.append(dst)
                raise OSError(38, "Function not implemented")
            return real(src, dst)
        with mock.patch.object(C.os, "replace", side_effect=no_rename):
            s2 = self.job("b", {"inductor/y": "y" * 1000}, restore_first=False)
        self.assertTrue(s2["saved"] and calls, s2)
        self.assertEqual((s["renamed"], s2["renamed"]), (True, False))
        self.assertEqual([p for p in os.listdir(self.key_dir) if p.endswith(".part")], [])
        r = C.restore(self.key_dir, self.tmp / "chk2", say=QUIET)
        self.assertEqual((r["shards"], r["corrupt"]), (2, []))
        self.assertTrue(s["saved"])

    def test_concurrent_jobs_both_kept_and_merged(self):
        """Jobs side by side: each restores the same (empty) store, writes different entries, saves at the same time."""
        results, barrier = {}, threading.Barrier(4)

        def go(i):
            local = self.tmp / f"job{i}"
            r = C.restore(self.key_dir, local, say=QUIET)
            put(local, f"inductor/fxgraph/l{i}/entry", f"job {i}" * 1000)
            barrier.wait()
            results[i] = C.save(self.key_dir, local, r, say=QUIET)
        threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertTrue(all(results[i]["saved"] for i in range(4)))
        self.assertEqual(len(C.list_shards(self.key_dir)), 4)
        self.assertEqual([p for p in os.listdir(self.key_dir) if p.endswith(".part")], [])
        r = C.restore(self.key_dir, self.tmp / "merged", say=QUIET)
        self.assertEqual(r["files"], 4)

    def test_torn_and_tampered_shards_are_skipped_whole(self):
        self.job("good", {"inductor/fxgraph/g/e": "good entry"})
        src = self.tmp / "src"
        put(src, "inductor/fxgraph/t/e", "x" * 50000)
        put(src, "inductor/fxgraph/t/f", "y" * 50000)
        digest = C.content_digest(src, ["inductor/fxgraph/t/e", "inductor/fxgraph/t/f"])
        torn = self.key_dir / f"shard-{digest}.tar"
        C._tar(src, ["inductor/fxgraph/t/e", "inductor/fxgraph/t/f"], torn)
        data = torn.read_bytes()
        torn.write_bytes(data[: len(data) // 2])                     # a writer killed mid-copy (no rename fallback)
        tampered = self.key_dir / ("shard-" + "0" * 32 + ".tar")     # contents that do not match the name
        C._tar(src, ["inductor/fxgraph/t/e"], tampered)
        garbage = self.key_dir / ("shard-" + "3" * 32 + ".tar")      # not a tar at all
        garbage.write_bytes(os.urandom(3000))
        (self.key_dir / "shard-zz.tar").write_text("not a shard")    # ignored: not a shard name
        local = self.tmp / "l"
        msgs = []
        r = C.restore(self.key_dir, local, say=msgs.append)
        self.assertEqual(r["shards"], 1)
        self.assertEqual(sorted(r["corrupt"]), sorted([torn.name, tampered.name, garbage.name]))
        self.assertEqual(sorted(r["manifest"]), ["inductor/fxgraph/g/e"])   # nothing half extracted
        self.assertFalse(any(p.name.startswith(".stage-") for p in local.iterdir()))
        self.assertTrue(any("skipped shard" in m for m in msgs))

    @staticmethod
    def damage_timestamp(shard):
        """The point of the first timestamp becomes an 'e' (1766700000e125), a number far too large for a file."""
        data = bytearray(shard.read_bytes())
        data[data.index(b".", data.index(b" mtime="))] = ord("e")
        shard.write_bytes(bytes(data))

    def test_a_damaged_timestamp_is_a_corrupt_shard_in_restore(self):
        self.job("good", {"inductor/good": "good"})
        src = self.tmp / "src"
        put(src, "inductor/e", "entry")
        os.utime(src / "inductor/e", (1766700000.125, 1766700000.125))
        bad = self.key_dir / f"shard-{C.content_digest(src, ['inductor/e'])}.tar"
        C._tar(src, ["inductor/e"], bad)
        self.damage_timestamp(bad)
        (self.tmp / "stage").mkdir()
        with self.assertRaises(OverflowError):                       # the damage is the one this test is about
            C._unpack(bad, self.tmp / "stage")
        r = C.restore(self.key_dir, self.tmp / "l", say=QUIET)
        self.assertEqual((r["corrupt"], r["shards"], sorted(r["manifest"])), ([bad.name], 1, ["inductor/good"]))

    def test_a_damaged_timestamp_in_the_compacted_shard_keeps_the_old_ones(self):
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        old = sorted(p.name for p, _, _ in C.list_shards(self.key_dir))
        local = self.tmp / "c"
        r = C.restore(self.key_dir, local, say=QUIET)
        put(local, "inductor/new", "new")
        for rel in C.scan(local):
            os.utime(local / rel, (1766700000.125, 1766700000.125))
        place = C._place

        def damaged(src, final):
            out = place(src, final)
            self.damage_timestamp(Path(final))
            return out

        with mock.patch.object(C, "_place", damaged):
            s = C.save(self.key_dir, local, r, compact_at=3, say=QUIET)
        self.assertEqual((s["saved"], s["removed"]), (False, []))
        self.assertTrue(all((self.key_dir / x).is_file() for x in old))

    def test_entries_the_command_deleted_stay_in_the_store(self):
        """With a restored file gone, compaction would drop it from the store with the old shards."""
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        old = sorted(p.name for p, _, _ in C.list_shards(self.key_dir))
        local = self.tmp / "c"
        r = C.restore(self.key_dir, local, say=QUIET)
        (local / "inductor/e1").unlink()
        put(local, "inductor/new", "new")
        s = C.save(self.key_dir, local, r, compact_at=3, say=QUIET)
        self.assertEqual((s["saved"], s["compacted"], s["removed"], s["files"]), (True, False, [], 1))
        self.assertTrue(all((self.key_dir / x).is_file() for x in old))
        after = C.restore(self.key_dir, self.tmp / "after", say=QUIET)
        self.assertEqual(sorted(after["manifest"]), ["inductor/e0", "inductor/e1", "inductor/e2", "inductor/new"])

    def test_unsafe_members_refused(self):
        evil = self.tmp / "evil.tar"
        with tarfile.open(evil, "w") as tf:
            info = tarfile.TarInfo("../escape")
            info.size = 1
            tf.addfile(info, io.BytesIO(b"x"))
            link = tarfile.TarInfo("inductor/link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tf.addfile(link)
        self.key_dir.mkdir(parents=True)
        os.replace(evil, self.key_dir / ("shard-" + "1" * 32 + ".tar"))
        r = C.restore(self.key_dir, self.tmp / "l", say=QUIET)
        self.assertEqual(len(r["corrupt"]), 1)
        self.assertFalse((self.tmp / "escape").exists())

    def test_compaction_replaces_read_shards_only(self):
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        local = self.tmp / "compactor"
        r = C.restore(self.key_dir, local, say=QUIET)
        self.job("late", {"inductor/late": "written after the compactor read"}, restore_first=False)
        put(local, "inductor/new", "new")
        s = C.save(self.key_dir, local, r, compact_at=3, say=QUIET)
        self.assertTrue(s["compacted"])
        self.assertEqual(len(s["removed"]), 3)
        self.assertEqual(len(C.list_shards(self.key_dir)), 2)        # the compacted shard and the late one
        r2 = C.restore(self.key_dir, self.tmp / "after", say=QUIET)
        self.assertEqual(sorted(r2["manifest"]), ["inductor/e0", "inductor/e1", "inductor/e2", "inductor/late",
                                                  "inductor/new"])

    def test_compaction_keeps_the_old_shards_when_the_new_one_is_not_proved(self):
        """The write says it worked, but the shard is missing, cut off, or cannot be looked at (a mount not ready)."""
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        old = sorted(p.name for p, _, _ in C.list_shards(self.key_dir))
        real_stat, real_place, new = Path.stat, C._place, []

        def missing(src, final):
            return True

        def cut(src, final):
            Path(final).write_bytes(Path(src).read_bytes()[:-1])
            return True

        def placed(src, final):
            new.append(Path(final).name)
            return real_place(src, final)

        def refuses(path, **kw):
            if path.name in new:
                raise BlockingIOError(11, "Resource temporarily unavailable")
            return real_stat(path, **kw)

        for n, (place, stat) in enumerate(((missing, real_stat), (cut, real_stat), (placed, refuses))):
            for at in (3, 99):                                       # compacting, and an ordinary save
                with self.subTest(place=place.__name__, compact_at=at):
                    local = self.tmp / f"c{n}-{at}"
                    r = C.restore(self.key_dir, local, say=QUIET)
                    r["read"] = old
                    put(local, "inductor/new", f"new{n}{at}")
                    with mock.patch.object(C, "_place", place), mock.patch.object(Path, "stat", stat):
                        s = C.save(self.key_dir, local, r, compact_at=at, say=QUIET)
                    self.assertEqual((s["saved"], s["compacted"], s["removed"]), (False, False, []))
                    self.assertIn("could not be confirmed", s["reason"])
                    self.assertTrue(all((self.key_dir / x).is_file() for x in old))
        self.assertEqual(len(new), 2)                                # the third case did write its shards

    def test_a_corrupt_shard_of_the_same_name_is_written_anew_before_the_old_ones_go(self):
        """All the shards hold the same files as one that is corrupt on the store at its full size: the compacted
        shard gets that very name. It must be written over, and the old shards may go only after that."""
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        read = sorted(p.name for p, _, _ in C.list_shards(self.key_dir))
        local = self.tmp / "all"
        r = C.restore(self.key_dir, local, say=QUIET)
        put(local, "inductor/new", "new")
        whole = C.save(self.key_dir, local, r, compact_at=99, say=QUIET)["shard"]
        name = f"shard-{C.content_digest(local, sorted(C.scan(local)))}.tar"
        bad = self.key_dir / name
        with tarfile.open(bad, "w:", format=tarfile.PAX_FORMAT) as tf:
            for rel in sorted(C.scan(local)):
                info = tarfile.TarInfo(rel)
                data = b"x" * (local / rel).stat().st_size
                info.size, info.mode = len(data), 0o644
                tf.addfile(info, io.BytesIO(data))
        (self.key_dir / whole).unlink()
        again = self.tmp / "again"
        r = C.restore(self.key_dir, again, say=QUIET)
        self.assertEqual((sorted(r["read"]), r["corrupt"]), (read, [name]))
        put(again, "inductor/new", "new")
        C._tar(again, sorted(C.scan(again)), self.tmp / "same.tar")
        if bad.stat().st_size != (self.tmp / "same.tar").stat().st_size:       # the size alone must not tell them apart
            self.fail("the made-up corrupt shard has another size than the real one")
        s = C.save(self.key_dir, again, r, compact_at=3, say=QUIET)
        self.assertEqual((s["saved"], s["shard"], s["existed"], s["compacted"]), (True, name, False, True))
        after = C.restore(self.key_dir, self.tmp / "after", say=QUIET)
        self.assertEqual((after["corrupt"], sorted(after["manifest"])),
                         ([], ["inductor/e0", "inductor/e1", "inductor/e2", "inductor/new"]))

    def test_compaction_reads_the_new_shard_back_before_it_removes_the_old(self):
        """The new shard has its full size on the store, but its bytes are not the ones written."""
        for i in range(3):
            self.job(f"w{i}", {f"inductor/e{i}": str(i)})
        old = sorted(p.name for p, _, _ in C.list_shards(self.key_dir))
        local = self.tmp / "c"
        r = C.restore(self.key_dir, local, say=QUIET)
        put(local, "inductor/new", "new")

        def scrambled(src, final):
            Path(final).write_bytes(b"\0" * Path(src).stat().st_size)
            return True

        with mock.patch.object(C, "_place", scrambled):
            s = C.save(self.key_dir, local, r, compact_at=3, say=QUIET)
        self.assertEqual((s["saved"], s["removed"]), (False, []))
        self.assertIn("could not be confirmed", s["reason"])
        self.assertTrue(all((self.key_dir / x).is_file() for x in old))

    def test_prune_keeps_newest_under_cap(self):
        big = "z" * 600_000
        names = []
        for i in range(4):
            s = self.job(f"p{i}", {f"inductor/big{i}": big + str(i)}, restore_first=False)
            names.append(s["shard"])
            os.utime(self.key_dir / s["shard"], (1000 + i, 1000 + i))
        old_part = self.key_dir / (".shard-" + "a" * 32 + ".tar.1.0123abcd.part")
        old_part.write_text("dead writer")
        os.utime(old_part, (0, 0))
        would = C.prune(self.store, cap_mb=1.5, dry_run=True, say=QUIET)
        self.assertEqual(len(C.list_shards(self.key_dir)), 4)        # a dry run removes nothing
        removed = C.prune(self.store, cap_mb=1.5, say=QUIET)
        self.assertEqual(sorted(would), sorted(removed))
        left = [p.name for p, _, _ in C.list_shards(self.key_dir)]
        self.assertEqual(left, [names[3], names[2]])
        self.assertIn(f"{KEY}/{old_part.name}", removed)
        C.prune(self.store, cap_mb=0, say=QUIET)                     # the newest always stays
        self.assertEqual([p.name for p, _, _ in C.list_shards(self.key_dir)], [names[3]])

    def test_prune_touches_only_this_tools_own_names(self):
        """A wrong --store: a folder of somebody's downloads and training shards."""
        theirs = [put(self.store, rel, "theirs") for rel in
                  ("downloads/movie.mkv.part", "downloads/.hidden.part", "data/shard-000001.tar", "data/key.json")]
        for p in theirs:
            os.utime(p, (0, 0))
        self.assertEqual(C.prune(self.store, cap_mb=0, say=QUIET), [])
        self.assertTrue(all(p.read_text() == "theirs" for p in theirs))

    def test_a_save_reads_nothing_beside_the_two_cache_folders(self):
        local = self.tmp / "local"
        r = C.restore(self.key_dir, local, say=QUIET)
        put(local, "inductor/a", "a")
        put(local, "secrets.env", "TOKEN=1")
        self.assertEqual(C.save(self.key_dir, local, r, say=QUIET)["files"], 1)
        self.assertEqual(list(C.restore(self.key_dir, self.tmp / "l2", say=QUIET)["manifest"]), ["inductor/a"])

    def test_a_shard_with_files_elsewhere_is_skipped(self):
        put(self.tmp / "src", "home/x", "x")
        self.key_dir.mkdir(parents=True)
        C._tar(self.tmp / "src", ["home/x"],
               self.key_dir / f"shard-{C.content_digest(self.tmp / 'src', ['home/x'])}.tar")
        r = C.restore(self.key_dir, self.tmp / "l", say=QUIET)
        self.assertEqual((r["shards"], len(r["corrupt"])), (0, 1))
        self.assertFalse((self.tmp / "l" / "home").exists())

    def test_status(self):
        self.assertEqual(C.status(self.store), [])
        self.job("s", {"inductor/a": "a"}, key_info={"key": KEY, "extra": "model 0123abcd"})
        rows = C.status(self.store)
        self.assertEqual((rows[0]["key"], rows[0]["shards"], rows[0]["extra"]), (KEY, 1, "model 0123abcd"))
        (self.key_dir / C.KEY_FILE).write_text("not json")
        self.assertIsNone(C.status(self.store)[0]["extra"])

    def test_context_manager_sets_and_restores_env(self):
        with mock.patch.dict(os.environ, {"TORCHINDUCTOR_CACHE_DIR": "/before"}, clear=False):
            for k in ("KIT_RUN", "TRITON_CACHE_DIR") + C.CACHE_SWITCHES:
                os.environ.pop(k, None)
            with C.cache(self.store, key=KEY, say=QUIET) as info:
                self.assertFalse(info["hit"])
                d = Path(os.environ["TORCHINDUCTOR_CACHE_DIR"])
                put(d, "fxgraph/a/b", "graph")
                self.assertEqual(os.environ["TORCHINDUCTOR_FX_GRAPH_CACHE"], "1")
            self.assertEqual(os.environ["TORCHINDUCTOR_CACHE_DIR"], "/before")
            self.assertNotIn("TRITON_CACHE_DIR", os.environ)
            self.assertNotIn("TORCHINDUCTOR_FX_GRAPH_CACHE", os.environ)
            self.assertTrue(info["save"]["saved"])
            self.assertFalse(d.exists())
            with C.cache(self.store, key=KEY, say=QUIET) as info2:
                self.assertTrue(info2["hit"])
            with self.assertRaises(RuntimeError):                    # a block that fails saves nothing
                with C.cache(self.store, key=KEY, say=QUIET) as info3:
                    put(os.environ["TORCHINDUCTOR_CACHE_DIR"], "fxgraph/c/d", "from a failed block")
                    raise RuntimeError("the work failed")
            self.assertNotIn("save", info3)
            self.assertEqual(len(C.list_shards(self.key_dir)), 1)
            with self.assertRaises(C.CompileCacheRefused):
                with C.cache(self.store, run="x-frozen", key=KEY, say=QUIET):
                    pass
            with mock.patch.object(C, "restore", side_effect=RuntimeError("broken mount")):
                with C.cache(self.store, key=KEY, say=QUIET) as info4:
                    self.assertFalse(info4["hit"])
                    self.assertEqual(os.environ["TORCHINDUCTOR_CACHE_DIR"], "/before")


class RunCached(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, child_env(), clear=True)    # no caller cache variables, no KIT_RUN
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_unexpected_store_error_still_runs_the_command_once(self):
        marker = self.tmp / "ran"
        cmd = [sys.executable, "-c", f"import pathlib,sys;p=pathlib.Path({str(marker)!r});"
               "p.write_text(p.read_text()+'x' if p.exists() else 'x');sys.exit(5)"]
        with mock.patch.object(C, "restore", side_effect=RuntimeError("broken mount")):
            code, rep = C.run_cached(cmd, self.store, run="", key=KEY, say=QUIET)
        self.assertEqual((code, marker.read_text()), (5, "x"))
        self.assertIn("broken mount", rep["cache_error"])
        self.assertNotIn("save", rep)
        with mock.patch.object(C, "save", side_effect=RuntimeError("bucket gone")):
            code, rep = C.run_cached([sys.executable, "-c", WRITE.format(code=0)], self.store, run="", key=KEY,
                                     say=QUIET)
        self.assertEqual(code, 0)
        self.assertIn("bucket gone", rep["save"]["reason"])

    def test_bad_key_runs_cold_and_writes_nothing(self):
        code, rep = C.run_cached([sys.executable, "-c", "import os,sys;"
                                  "sys.exit(0 if 'TORCHINDUCTOR_CACHE_DIR' not in os.environ else 9)"],
                                 self.store, run="", key="../evil", say=QUIET)
        self.assertEqual(code, 0)
        self.assertIn("not a valid key", rep["cache_error"])
        self.assertFalse(self.store.exists())
        self.assertFalse((self.tmp / "evil").exists())

    def test_a_local_folder_with_other_work_in_it_is_left_alone(self):
        work = self.tmp / "work"
        put(work, "inductor/fxgraph/mine", "mine")
        put(work, "notes.txt", "mine too")
        self_store = put(self.tmp / "s", "inductor/fxgraph/mine", "from the store")
        C.save(self.key_dir, self_store.parents[2], {}, say=QUIET)
        code, rep = C.run_cached([sys.executable, "-c", "import os,sys;"
                                  "sys.exit(0 if 'TORCHINDUCTOR_CACHE_DIR' not in os.environ else 9)"],
                                 self.store, run="", key=KEY, local=work, say=QUIET)
        self.assertEqual(code, 0)                                    # the command still ran, without the cache
        self.assertIn("is no cache of this tool (such as inductor)", rep["cache_error"])
        self.assertEqual((work / "inductor/fxgraph/mine").read_text(), "mine")
        self.assertEqual(len(C.list_shards(self.key_dir)), 1)

    def test_a_local_folder_named_like_a_cache_is_not_taken_for_one(self):
        src = self.tmp / "src"
        put(src, "triton/setup.py", "somebody's source tree")
        with self.assertRaisesRegex(ValueError, "is no cache of this tool"):
            C.check_local(src)
        self.assertEqual(os.listdir(src), ["triton"])
        cmd = [sys.executable, "-c", WRITE.format(code=0)]
        for name in ("new", "new"):                                        # made by the first run, taken by the second
            code, rep = C.run_cached(cmd if not (self.tmp / name).exists() else [sys.executable, "-c", ""],
                                     self.store, run="", key=KEY, local=self.tmp / name, say=QUIET)
            self.assertEqual((code, "cache_error" in rep), (0, False))

    def test_a_cap_that_is_no_number_removes_nothing(self):
        self.job("a", {"inductor/a": "a"}, restore_first=False)
        for bad in ("nan", "inf", "-1"):
            with self.assertRaises(ValueError):
                C.prune(self.store, cap_mb=float(bad), say=QUIET)
            r = cli("prune", "--store", str(self.store), "--cap-mb", bad)
            self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(C.list_shards(self.key_dir)), 1)

    def test_a_report_never_replaces_another_file(self):
        p = put(self.tmp, "thesis.json", '{"chapter": 1}')
        said = []
        with mock.patch.object(C, "_say", said.append):
            C._write_report(p, {"store": "s", "command": []})
        self.assertEqual(p.read_text(), '{"chapter": 1}')
        self.assertIn("not a report of this tool", said[0])

    def test_no_torch_runs_without_cache(self):
        with mock.patch.object(C, "probe", return_value={}):
            code, rep = C.run_cached([sys.executable, "-c", "import os,sys;"
                                      "sys.exit(0 if 'TORCHINDUCTOR_CACHE_DIR' not in os.environ else 9)"],
                                     self.store, run="", say=QUIET)
        self.assertEqual((code, rep["key"]), (0, None))
        self.assertFalse(self.store.exists())


class Cli(Base):
    def test_exit_code_passes_through_and_failed_runs_save_nothing(self):
        rep = self.tmp / "rep.json"
        r = cli("run", "--store", str(self.store), "--key", KEY, "--report", str(rep), "--", sys.executable, "-c",
                WRITE.format(code=7))
        self.assertEqual(r.returncode, 7, r.stderr)
        report = json.loads(rep.read_text())
        self.assertEqual((report["exit"], report["save"]["saved"]), (7, False))
        self.assertIn("exit 7", report["save"]["reason"])
        self.assertEqual(C.list_shards(self.key_dir), [])
        r = cli("run", "--store", str(self.store), "--key", KEY, "--report", str(rep), "--", sys.executable, "-c",
                WRITE.format(code=0))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(rep.read_text())["save"]["saved"])
        self.assertEqual(len(C.list_shards(self.key_dir)), 1)
        r = cli("run", "--store", str(self.store), "--key", KEY, "--read-only", "--", sys.executable, "-c",
                "import os,pathlib;assert (pathlib.Path(os.environ['TORCHINDUCTOR_CACHE_DIR'])/'fxgraph/a/x')"
                ".read_text()=='hi'")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("restored 1 shard", r.stderr)
        r = cli("run", "--store", str(self.store), "--key", KEY, "--", sys.executable, "-c", "import sys;sys.exit(3)")
        self.assertEqual(r.returncode, 3)

    def test_signal_and_missing_command_exit_codes(self):
        r = cli("run", "--store", str(self.store), "--key", KEY, "--", sys.executable, "-c",
                "import os,signal;os.kill(os.getpid(),signal.SIGTERM)")
        self.assertEqual(r.returncode, 128 + 15)
        r = cli("run", "--store", str(self.store), "--key", KEY, "--", str(self.tmp / "no-such-program"))
        self.assertEqual(r.returncode, C.EXIT_NOT_STARTED)
        self.assertIn("cannot start", r.stderr)
        r = cli("run", "--store", str(self.store), "--key", KEY)
        self.assertEqual(r.returncode, C.EXIT_REFUSED)
        self.assertIn("give the command after --", r.stderr)

    def test_unusable_or_corrupt_store_is_not_an_error(self):
        blocker = put(self.tmp, "blocker", "a file where the store should be")
        r = cli("run", "--store", str(blocker), "--key", KEY, "--", sys.executable, "-c", WRITE.format(code=0))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cold start", r.stderr)
        self.assertIn("not saved", r.stderr)
        self.key_dir.mkdir(parents=True)
        (self.key_dir / ("shard-" + "4" * 32 + ".tar")).write_bytes(os.urandom(5000))
        r = cli("run", "--store", str(self.store), "--key", KEY, "--", sys.executable, "-c", WRITE.format(code=0))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipped shard", r.stderr)
        self.assertEqual(len(C.list_shards(self.key_dir)), 2)        # the corrupt one and the new good one

    def test_frozen_run_refused_from_flag_or_kit_run(self):
        marker = self.tmp / "ran"
        touch = f"import pathlib;pathlib.Path({str(marker)!r}).write_text('ran')"
        r = cli("run", "--store", str(self.store), "--run", "map-heldout-7", "--", sys.executable, "-c", touch)
        self.assertEqual(r.returncode, C.EXIT_REFUSED)
        self.assertIn("refused", r.stderr)
        r = cli("run", "--store", str(self.store), "--", sys.executable, "-c", touch,
                env={"KIT_RUN": "demo-sealed-1"})
        self.assertEqual(r.returncode, C.EXIT_REFUSED)
        self.assertFalse(marker.exists())                            # a refused command never runs
        r = cli("run", "--store", str(self.store), "--key", KEY, "--allow-frozen", "--", sys.executable, "-c", touch,
                env={"KIT_RUN": "demo-sealed-1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(marker.exists())

    def test_jobs_get_their_own_local_dirs(self):
        script = ("import os,pathlib,time;d=os.environ['TORCHINDUCTOR_CACHE_DIR'];"
                  "t=os.environ['TRITON_CACHE_DIR'];p=pathlib.Path(d)/'fxgraph'/str(os.getpid());"
                  "p.mkdir(parents=True);(p/'e').write_text(d);time.sleep(0.5);print(d);print(t)")
        tmpdir = self.tmp / "job-tmp"
        tmpdir.mkdir()
        e = child_env(TMPDIR=str(tmpdir))
        procs = [subprocess.Popen([sys.executable, "-m", "kit.compilecache", "run", "--store", str(self.store),
                                   "--key", KEY, "--", sys.executable, "-c", script], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, env=e) for _ in range(3)]
        outs = [p.communicate(timeout=120) for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0, 0], [o[1] for o in outs])
        dirs = [o[0].split() for o in outs]
        self.assertEqual(len({d[0] for d in dirs}), 3)
        self.assertEqual(len({d[1] for d in dirs}), 3)
        self.assertTrue(all(d[0].startswith(str(tmpdir)) for d in dirs))
        self.assertEqual(len(C.list_shards(self.key_dir)), 3)
        self.assertFalse(any(Path(d[0]).exists() for d in dirs))     # fresh local dirs are removed after the save
        self.assertEqual(C.restore(self.key_dir, self.tmp / "u", say=QUIET)["files"], 3)

    def test_key_status_and_prune_commands(self):
        r = cli("key", "--json", "--key-extra", "model 0123abcd")
        self.assertIn(r.returncode, (0, 1))
        out = json.loads(r.stdout)
        self.assertEqual(out["key_extra"], "model 0123abcd")
        if out["key"]:
            self.assertIn("-x-model-0123abcd-", out["key"])
        r = cli("status", "--store", str(self.store))
        self.assertEqual(r.returncode, 0)
        self.assertIn("no shards", r.stdout)
        self.job("s", {"inductor/a": "a"})
        r = cli("status", "--store", str(self.store), "--json")
        self.assertEqual(json.loads(r.stdout)[0]["key"], KEY)
        r = cli("prune", "--store", str(self.store), "--cap-mb", "0", "--dry-run")
        self.assertEqual(r.returncode, 0)
        self.assertIn("would remove 0 file(s)", r.stdout)


class Bench(Base):
    def test_a_work_folder_or_result_in_use_is_refused_untouched(self):
        mine = put(self.tmp / "w", "default/mine.txt", "mine")
        out = self.tmp / "result.json"
        cmd = [sys.executable, str(BENCH), "suite", "--work", str(self.tmp / "w"), "--out", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True, env=child_env(), timeout=60)
        self.assertEqual((r.returncode, mine.read_text(), out.exists()), (2, "mine", False))
        self.assertIn("already there and not empty", r.stderr)
        out.write_text("an earlier result")
        r = subprocess.run(cmd, capture_output=True, text=True, env=child_env(), timeout=60)
        self.assertEqual((r.returncode, out.read_text()), (2, "an earlier result"))

    def suite(self, equal, exits=0, modes="default"):
        """The suite's exit code with made-up runs: EQUAL says what each comparison gives, in the order made."""
        spec = importlib.util.spec_from_file_location("ccbench_under_test", BENCH)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        work, answers = Path(tempfile.mkdtemp(dir=self.tmp)), iter(equal)
        with mock.patch.object(bench.subprocess, "call", return_value=exits), \
                mock.patch.object(bench, "compare", lambda p, q: {"equal": next(answers), "per_tensor": {}}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return bench.main(["suite", "--work", str(work), "--out", str(work / "r.json"), "--modes", modes])

    def test_the_bench_result_never_lands_on_somebody_elses_part_file(self):
        spec = importlib.util.spec_from_file_location("ccbench_under_test", BENCH)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        (d / "r.json.part").write_text("mine")
        bench._write(d / "r.json", {"a": 1})
        with mock.patch.object(bench.os, "replace", side_effect=OSError("no rename here")):
            bench._write(d / "s.json", {"a": 2})
        self.assertEqual({p.name: p.read_text() for p in d.iterdir()},
                         {"r.json.part": "mine", "r.json": '{\n "a": 1\n}\n', "s.json": '{\n "a": 2\n}\n'})

    def test_the_suite_refuses_an_out_whose_folder_is_missing(self):
        spec = importlib.util.spec_from_file_location("ccbench_under_test", BENCH)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        err = io.StringIO()
        with mock.patch.object(bench.subprocess, "call") as call, contextlib.redirect_stderr(err):
            code = bench.main(["suite", "--work", str(self.tmp / "w2"), "--out", str(self.tmp / "none" / "r.json")])
        self.assertEqual((code, call.called), (2, False))
        self.assertIn("its folder does not exist", err.getvalue())

    def test_the_suite_exit_code_says_what_the_comparisons_gave(self):
        self.assertEqual(self.suite([True, True, True]), 0)
        for unequal in ([False, True, True], [True, False, True], [True, True, False]):
            self.assertEqual(self.suite(unequal), 1)
        self.assertEqual(self.suite([], exits=1), 3)                           # the runs failed: nothing compared
        self.assertEqual(self.suite([], modes=","), 3)
        self.assertEqual(self.suite([True, False, False], modes="max-autotune"), 0)    # only warm against cold counts
        self.assertEqual(self.suite([False, True, True], modes="max-autotune"), 1)


@unittest.skipUnless(importlib.util.find_spec("torch"), "torch is not installed")
class BitExactCPU(unittest.TestCase):
    """torch.compile on CPU (Inductor's C++ backend uses the same FX graph and AOTAutograd caches as on CUDA): no
    cache, a cold cache and a warm cache restored into a fresh process must give bitwise equal outputs and
    gradients, and the warm run must hit the cache, compile nothing new and compile faster."""

    def test_nocache_cold_warm_bitwise_equal(self):
        import torch
        tmp = Path(tempfile.mkdtemp(prefix="cc-bitexact-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        out = tmp / "result.json"
        r = subprocess.run([sys.executable, str(BENCH), "suite", "--device", "cpu", "--modes", "default",
                            "--size", "tiny", "--work", str(tmp / "w"), "--out", str(out)],
                           capture_output=True, text=True, env=child_env(), timeout=1200)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        res = json.loads(out.read_text())["modes"]["default"]
        for arm in ("nocache", "cold", "warm"):
            self.assertEqual(res[arm]["exit"], 0, arm)
            self.assertTrue(res[arm]["case"]["repeat_equal"], arm)
        self.assertTrue(res["warm_vs_cold"]["equal"], res["warm_vs_cold"])
        self.assertTrue(res["cold_vs_nocache"]["equal"], res["cold_vs_nocache"])
        self.assertTrue(res["warm_vs_nocache"]["equal"], res["warm_vs_nocache"])
        grads = [k for k in res["warm_vs_cold"]["per_tensor"] if k.startswith("grad.")]
        self.assertGreaterEqual(len(grads), 10, grads)                   # the input's and every parameter's
        nocache, cold, warm = (res[a]["case"] for a in ("nocache", "cold", "warm"))
        self.assertEqual(nocache["counters"].get("fxgraph_cache_hit", 0), 0, nocache["counters"])
        self.assertGreater(cold["counters"].get("fxgraph_cache_miss", 0), 0, cold["counters"])
        self.assertGreater(warm["counters"].get("fxgraph_cache_hit", 0), 0, warm["counters"])
        self.assertGreater(warm["counters"].get("autograd_cache_hit", 0), 0, warm["counters"])
        self.assertEqual(warm["counters"].get("fxgraph_cache_miss", 0), 0, warm["counters"])
        self.assertTrue(res["cold"]["cache"]["save"]["saved"])
        self.assertTrue(res["warm"]["cache"]["restore"]["hit"])
        self.assertEqual(res["warm"]["cache"]["save"]["reason"], "no new entries")
        self.assertLess(warm["compile_s"], cold["compile_s"])
        # The comparison can fail: a one-ulp change to one saved gradient is caught.
        d = tmp / "w" / "default"
        t = torch.load(d / "warm.pt")
        g = t[grads[0]].view(-1)
        g[0] = torch.nextafter(g[0], torch.tensor(float("inf")))
        torch.save(t, d / "warm-ulp.pt")
        sys.path.insert(0, str(BENCH.parent))
        try:
            import ccbench
        finally:
            sys.path.remove(str(BENCH.parent))
        bad = ccbench.compare(d / "cold.pt", d / "warm-ulp.pt")
        self.assertFalse(bad["equal"])
        self.assertEqual([k for k, v in bad["per_tensor"].items() if not v], [grads[0]])
        print(f"\ncompilecache CPU tiny: nocache compile {nocache['compile_s']} s, cold {cold['compile_s']} s, "
              f"warm {warm['compile_s']} s", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
