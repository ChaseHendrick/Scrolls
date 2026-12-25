import contextlib
import io
import json
import mmap
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from kit import zio

try:
    import zstandard  # noqa: F401
    HAVE_ZSTD = True
except ImportError:
    HAVE_ZSTD = False
try:
    import numpy as np
except ImportError:
    np = None

REPLACE = os.replace          # the real one, for tests that put another in its place


def _text(n=200_000):
    return b"".join(b'{"i": %d, "w": [0.25, 0.5]}\n' % (i % 997) for i in range(n))


@unittest.skipUnless(HAVE_ZSTD, "zstandard not installed")
class ZioZstdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_pack_unpack_is_bit_exact_and_writes_its_row(self):
        data = _text()
        f = self.tmp / "d" / "big.json"
        f.parent.mkdir()
        f.write_bytes(data)
        rows = zio.pack([self.tmp / "d"])
        self.assertEqual([r["status"] for r in rows], ["packed"])
        self.assertFalse(f.exists())
        z = f.with_name("big.json.zst")
        row = json.loads(zio.row_path(z).read_text())
        self.assertEqual(row["bytes"], len(data))
        self.assertEqual(row["sha256"], __import__("hashlib").sha256(data).hexdigest())
        self.assertGreater(row["bytes"] / row["zst_bytes"], 5)
        self.assertEqual(zio.read_bytes(f), data)  # transparent read by the plain path
        self.assertEqual(zio.verify([self.tmp]), [(str(z), True, "ok")])
        zio.unpack([self.tmp / "d"])
        self.assertEqual(f.read_bytes(), data)
        self.assertFalse(z.exists() or zio.row_path(z).exists())

    def test_incompressible_and_small_files_stay_raw(self):
        rnd = __import__("os").urandom(3_000_000)
        (self.tmp / "noise.bin").write_bytes(rnd)
        (self.tmp / "tiny.json").write_bytes(b"{}")
        (self.tmp / "pic.png").write_bytes(_text())
        rows = {Path(r["path"]).name: r for r in zio.pack([self.tmp])}
        self.assertEqual({k: v["status"] for k, v in rows.items()},
                         {"noise.bin": "skipped", "tiny.json": "skipped", "pic.png": "skipped"})
        self.assertEqual((self.tmp / "noise.bin").read_bytes(), rnd)

    def test_keep_leaves_original_and_repack_skips(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f], keep=True)
        self.assertTrue(f.exists() and f.with_name("a.json.zst").exists())
        self.assertEqual(zio.pack([f])[0]["status"], "skipped")

    def test_corrupt_frame_is_caught(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f])
        z = f.with_name("a.json.zst")
        b = bytearray(z.read_bytes())
        b[len(b) // 2] ^= 0xFF
        z.write_bytes(bytes(b))
        self.assertFalse(zio.verify([z])[0][1])
        self.assertEqual(zio.unpack([z])[0]["status"], "failed")
        self.assertFalse(f.exists())
        self.assertTrue(z.exists())

    def test_round_trip_failure_leaves_original(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        orig = zio._check
        zio._check = lambda *a: (_ for _ in ()).throw(zio.RoundTripError("forced"))
        try:
            with self.assertRaises(zio.RoundTripError):
                zio.pack_file(f)
            self.assertEqual(zio.pack([f])[0]["status"], "failed")
        finally:
            zio._check = orig
        self.assertTrue(f.exists())
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.json"])

    def test_file_changed_while_packing_is_left_raw(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        orig = zio._check

        def grow(*a):
            orig(*a)
            with open(f, "ab") as fh:
                fh.write(b"late tail\n")
        zio._check = grow
        try:
            row = zio.pack([f])[0]
        finally:
            zio._check = orig
        self.assertEqual(row["status"], "skipped")
        self.assertTrue(f.read_bytes().endswith(b"late tail\n"))
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.json"])

    def test_failed_unpack_leaves_no_part(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f])
        rp = zio.row_path(f.with_name("a.json.zst"))
        rp.write_text(json.dumps(dict(json.loads(rp.read_text()), sha256="0" * 64)))
        self.assertIn("do not match the sha256", zio.unpack([self.tmp])[0]["why"])
        with self.assertRaises(zio.RoundTripError):
            zio.decompress_file(f.with_name("a.json.zst"))
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.json.zst", "a.json.zst.json"])

    # ---- two runs at once, open files, and the order of the writes

    def kept(self, f, data):
        """The original bytes can still be read, from the file or from a packed copy."""
        return f.is_file() and f.read_bytes() == data or any(
            q.is_file() and zio.read_bytes(q) == data for q in (f.with_name(f.name + e) for e in zio.SUFFIXES))

    def test_two_runs_with_different_settings_never_lose_both_copies(self):
        """Forced order: SLOW has looked for the name and compressed; FAST publishes and is about to remove the
        original; SLOW finishes and finds its own ratio limit missed; FAST removes the original."""
        f, data = self.tmp / "a.json", _text()
        f.write_bytes(data)
        slow_ready, fast_at_removal, slow_done = threading.Event(), threading.Event(), threading.Event()
        check, rename, rows, fired = zio._check, os.rename, {}, []

        def slow_check(*a):
            check(*a)
            if threading.current_thread().name == "slow":
                slow_ready.set()
                fast_at_removal.wait(20)

        def fast_rename(src, dst, *a, **k):          # the original leaves its name by a rename
            if Path(src) == f and threading.current_thread().name == "fast":
                fast_at_removal.set()
                fired.append(slow_done.wait(20))
            return rename(src, dst, *a, **k)

        def slow():
            try:
                with mock.patch.object(zio, "MIN_RATIO", 1.1):
                    rows["slow"] = zio.pack_file(f, min_ratio=1e6)
            except Exception as exc:  # the old code could end in a FileNotFoundError here
                rows["slow"] = exc
            slow_done.set()

        def fast():
            slow_ready.wait(20)
            rows["fast"] = zio.pack_file(f, min_ratio=1.1)
            fast_at_removal.set()
        with mock.patch.object(zio, "ratio_sample", return_value=1e9), mock.patch.object(zio, "_check", slow_check), \
                mock.patch.object(os, "rename", fast_rename):
            ts = [threading.Thread(target=slow, name="slow"), threading.Thread(target=fast, name="fast")]
            [t.start() for t in ts]
            [t.join(60) for t in ts]
        self.assertEqual(fired, [True], "the forced order did not happen")
        self.assertTrue(self.kept(f, data), rows)
        self.assertEqual(rows["fast"]["status"], "packed")
        self.assertEqual(rows["slow"]["status"], "skipped")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.json.zst", "a.json.zst.json"])

    def test_a_short_real_race_of_two_processes(self):
        code = ("import sys\nfrom kit import zio\nzio.ratio_sample = lambda *a, **k: 1e9\nzio.LEVEL = 1\n"
                "for line in sys.stdin:\n"
                "    try: zio.pack([line.strip()], level=1, min_ratio=float(sys.argv[1]))\n"
                "    except zio.ZioError as exc: assert 'no such file' in str(exc)\n"        # the other was that fast
                "    print('x', flush=True)\n")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(zio.__file__).resolve().parents[1]),
                                                           os.environ.get("PYTHONPATH", "")]))
        ps = [subprocess.Popen([sys.executable, "-c", code, m], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, env=env) for m in ("1.1", "1000000")]
        data = os.urandom(300) * 4000
        lost = []
        for i in range(150):
            f = self.tmp / f"{i}.bin"
            f.write_bytes(data)
            for p in ps:
                p.stdin.write(f"{f}\n")
                p.stdin.flush()
            got = [p.stdout.readline() for p in ps]
            if got != ["x\n", "x\n"]:
                break
            if not self.kept(f, data):
                lost.append(i)
        errs = [p.communicate()[1].partition("Traceback")[2] for p in ps]
        self.assertEqual((lost, errs, i), ([], ["", ""], 149))

    def test_a_write_through_a_memory_map_keeps_the_original(self):
        """Such a write need not change the file's time, so only its bytes can tell."""
        f, data = self.tmp / "a.json", _text()
        f.write_bytes(data)
        st, publish = f.stat(), zio._finish

        def late(*a, **k):
            row = publish(*a, **k)
            with open(f, "r+b") as fh, mmap.mmap(fh.fileno(), 0) as m:
                m[100:104] = b"LATE"
            os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
            return row
        with mock.patch.object(zio, "_finish", late):
            row = zio.pack([f])[0]
        self.assertEqual((row["status"], row["why"][:7]), ("skipped", "changed"))
        self.assertEqual(f.read_bytes()[100:104], b"LATE")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["a.json"])

    def test_everything_is_flushed_before_anything_is_removed(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        fsync, unlink, log = os.fsync, Path.unlink, []

        def spy_sync(fd):
            log.append("sync " + os.path.basename(os.readlink(f"/proc/self/fd/{fd}")).split(".part")[0])
            return fsync(fd)

        def spy_unlink(p, *a, **k):
            log.append("unlink " + p.name)
            return unlink(p, *a, **k)

        def spy_rename(a, b):                     # a file is moved to a hidden name before it is removed
            log.append("unlink " + os.path.basename(a))
            return rename(a, b)
        rename = os.rename
        if not os.path.isdir("/proc/self/fd"):
            self.skipTest("needs /proc")
        with mock.patch.object(os, "fsync", spy_sync), mock.patch.object(Path, "unlink", spy_unlink), \
                mock.patch.object(os, "rename", spy_rename):
            zio.pack([f])
            packed, log = log, []
            zio.unpack([self.tmp])
        for steps, gone, parts in ((packed, "unlink a.json", [".a.json.zst.", ".a.json.zst.json."]),
                                   (log, "unlink a.json.zst", [".a.json."])):
            before = steps[:steps.index(gone)]
            for name in parts:
                self.assertTrue(any(x.startswith("sync " + name) for x in before), (name, steps))
            self.assertIn("sync " + self.tmp.name, before)

    def test_a_file_that_appears_while_unpacking_is_not_replaced(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f])
        copymode = shutil.copymode

        def appear(src, dst, **k):                       # the last step before the result gets its name
            f.write_bytes(b"somebody else's")
            return copymode(src, dst, **k)
        with mock.patch.object(zio.shutil, "copymode", appear):
            row = zio.unpack([self.tmp])[0]
        self.assertEqual((row["status"], row["why"]), ("skipped", "a.json exists"))
        self.assertEqual(f.read_bytes(), b"somebody else's")
        self.assertEqual(zio.verify([self.tmp])[0][1:], (True, "ok"))

    def test_a_row_that_cannot_be_written_leaves_nothing_behind(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        def broken(real):
            def f(a, b):
                if str(b).endswith(".zst.json"):
                    raise OSError(28, "No space left on device")
                return real(a, b)
            return f
        with mock.patch.object(zio.os, "replace", broken(os.replace)), mock.patch.object(zio.os, "link", broken(os.link)):
            self.assertEqual(zio.pack([f])[0]["status"], "failed")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["a.json"])

    # ---- names are given and removed in one step: only the very file that was read goes

    @contextlib.contextmanager
    def strike(self, path, *acts):
        """Just before the first step that moves, replaces or removes PATH, another program does acts[0]; just before
        the next step that gives PATH a name, acts[1]."""
        acts, real = list(acts), {n: getattr(os, n) for n in ("rename", "replace", "link")}
        unlink = Path.unlink

        def hook(name):
            def f(a, b, **k):
                if acts and (Path(a) == path or Path(b) == path):
                    acts.pop(0)()
                return real[name](a, b, **k)
            return f

        def hooked_unlink(p, *a, **k):
            if acts and p == path:
                acts.pop(0)()
            return unlink(p, *a, **k)
        with mock.patch.multiple(os, **{n: hook(n) for n in real}), mock.patch.object(Path, "unlink", hooked_unlink):
            yield
        self.assertFalse(acts, "the forced order did not happen")

    def put(self, path, data):
        """What another program does: a new file, renamed over PATH."""
        def act():
            t = path.with_name("other-program.tmp")
            t.write_bytes(data)
            REPLACE(t, path)
        return act

    def no_links(self):
        return mock.patch.object(os, "link", side_effect=OSError(1, "Operation not permitted"))

    def test_pack_never_removes_a_file_that_came_at_the_last_moment(self):
        for links in (contextlib.nullcontext, self.no_links):
            with self.subTest(links=links), links():
                f = self.tmp / "a.json"
                f.write_bytes(_text())
                with self.strike(f, self.put(f, b"newer")):
                    row = zio.pack([f])[0]
                self.assertEqual((row["status"], f.read_bytes()), ("skipped", b"newer"))
                self.assertEqual([p.name for p in self.tmp.iterdir()], ["a.json"])

    def test_a_packed_copy_that_is_removed_at_once_keeps_the_original(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        publish = zio._publish

        def gone(*a, **k):
            out = publish(*a, **k)
            os.remove(str(f) + ".zst")
            return out
        with mock.patch.object(zio, "_publish", gone):
            row = zio.pack([f])[0]
        self.assertEqual((row["status"], [p.name for p in self.tmp.iterdir()]), ("skipped", ["a.json"]))

    def test_a_missing_file_makes_no_noise(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(FileNotFoundError):
            zio._Frames(self.tmp / "missing.zst")
        self.assertEqual(err.getvalue(), "")

    def test_a_file_that_cannot_get_its_name_back_is_kept_and_named(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        with self.strike(f, self.put(f, b"newer"), self.put(f, b"newest")):
            row = zio.pack([f])[0]
        self.assertEqual((row["status"], f.read_bytes()), ("failed", b"newest"))
        aside = Path(row["why"].rsplit("it is now ", 1)[1])
        self.assertEqual(aside.read_bytes(), b"newer")

    @unittest.skipIf(np is None, "numpy not installed")
    def test_unpack_never_removes_an_array_saved_meanwhile(self):
        p, old, new = self.tmp / "v.npy", np.arange(5000), np.arange(5000) * 7
        z = p.with_name("v.npy.zst")
        publish, copymode = zio._publish, shutil.copymode

        def save(codec):
            zio.save_npy(p, new, overwrite=True, codec=codec)

        def run(when, codec, **kw):
            fired = []

            def once(real):
                def f(*a, **k):
                    out = None
                    if when == "before" and not fired:              # the bytes are read, the name is not given yet
                        fired.append(1)
                        save(codec)
                    out = real(*a, **k)
                    if when == "after" and not fired:                # the old array just got the plain name
                        fired.append(1)
                        save(codec)
                    return out
                return f
            hook = (mock.patch.object(zio.shutil, "copymode", once(copymode)) if when == "before"
                    else mock.patch.object(zio, "_publish", once(publish)))
            with hook:
                return zio.unpack([z], **kw)
        for when in ("before", "after"):         # "before" with xz: the save ends while the packed file is unpacked
            for codec in ("zstd", "xz", "raw"):
                for keep in (False, True):
                    with self.subTest(when=when, codec=codec, keep=keep):
                        for q in self.tmp.iterdir():
                            q.unlink()
                        zio.save_npy(p, old)
                        run(when, codec, keep=keep)
                        self.assertTrue(np.array_equal(zio.load_npy(p), new), sorted(x.name for x in self.tmp.iterdir()))
                        self.assertFalse(list(self.tmp.glob(".*")))
        for q in self.tmp.iterdir():
            q.unlink()
        zio.save_npy(p, old)
        with self.strike(z, lambda: save("zstd")):                    # at the very step that removes the packed file
            row = zio.unpack([z])[0]
        self.assertIn("replaced by another program meanwhile", row["why"])
        self.assertTrue(np.array_equal(zio.load_npy(p), new))
        self.assertEqual(zio.verify([self.tmp])[0][1:], (True, "ok"))

    @unittest.skipIf(np is None, "numpy not installed")
    def test_a_save_leaves_what_another_save_just_wrote_and_removes_what_unpack_did(self):
        p, old, one, two = self.tmp / "v.npy", np.zeros(5000), np.ones(5000), np.ones(5000) * 2
        publish = zio._publish

        def between(act, first):
            fired = []

            def f(*a, **k):
                if first and not fired:
                    fired.append(1)
                    act()
                out = publish(*a, **k)
                if not first and not fired:
                    fired.append(1)
                    act()
                return out
            return mock.patch.object(zio, "_publish", f)
        zio.save_npy(p, old)
        with between(lambda: zio.save_npy(p, two, codec="raw", overwrite=True), first=False):
            zio.save_npy(p, one, overwrite=True)
        self.assertTrue(np.array_equal(zio.load_npy(p), two))
        for q in self.tmp.iterdir():
            q.unlink()
        zio.save_npy(p, old)
        with between(lambda: zio.unpack([self.tmp]), first=True):      # it writes the old array under the plain name
            zio.save_npy(p, one, overwrite=True)
        self.assertTrue(np.array_equal(zio.load_npy(p), one))

    @unittest.skipIf(np is None, "numpy not installed")
    def test_a_short_real_race_of_unpack_and_save(self):
        code = ("import sys\nfrom pathlib import Path\nimport numpy as np\nfrom kit import zio\n"
                "for line in sys.stdin:\n    p = Path(line.strip())\n    " "%s\n    print('x', flush=True)\n")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(zio.__file__).resolve().parents[1]),
                                                           os.environ.get("PYTHONPATH", "")]))
        ps = [subprocess.Popen([sys.executable, "-c", code % act], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, env=env)
              for act in ("zio.unpack([p.parent])", "zio.save_npy(p, np.ones(3000), overwrite=True)")]
        bad = []
        for i in range(200):
            p = self.tmp / str(i) / "v.npy"
            p.parent.mkdir()
            zio.save_npy(p, np.zeros(3000))
            for q in ps:
                q.stdin.write(f"{p}\n")
                q.stdin.flush()
            if [q.stdout.readline() for q in ps] != ["x\n", "x\n"]:
                break
            try:
                if not np.array_equal(zio.load_npy(p), np.ones(3000)):
                    bad.append(i)
            except OSError:
                bad.append(i)
        errs = [q.communicate()[1].partition("Traceback")[2] for q in ps]
        self.assertEqual((bad, errs, i), ([], ["", ""], 199))

    KILL = """import os, sys
from pathlib import Path
import numpy as np
from kit import mountsafe, zio
d, n, count = Path(sys.argv[1]), int(sys.argv[2]), 0
def hook(event, args):
    global count
    claim = event == "open" and isinstance(args[2], int) and args[2] & os.O_EXCL
    if claim or event in ("os.link", "os.rename", "os.remove"):
        count += 1
        if count == n:
            os._exit(9)
if sys.argv[3] == "nolinks":
    def refuse(*a, **k): raise OSError(1, "Operation not permitted")
    os.link = refuse
sys.addaudithook(hook)
%s
"""

    def every_kill(self, act, prepare, check, mode="links"):
        """Run ACT in a process that is killed before its first, second, ... step that changes a name, until one run
        gets through; CHECK the folder after each."""
        for n in range(1, 80):
            d = self.tmp / f"{mode}{n}"
            d.mkdir()
            prepare(d)
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(zio.__file__).resolve().parents[1]),
                                                               os.environ.get("PYTHONPATH", "")]))
            r = subprocess.run([sys.executable, "-c", self.KILL % act, str(d), str(n), mode], env=env, timeout=60,
                               capture_output=True, text=True)
            self.assertIn(r.returncode, (0, 9), r.stderr)
            with self.subTest(act=act, step=n):
                check(d)
            if r.returncode == 0:
                return n
        self.fail("it never got through")

    @unittest.skipIf(np is None, "numpy not installed")
    def test_a_kill_at_any_step_leaves_no_empty_or_half_file_under_a_real_name(self):
        data, old, new = _text(20_000), np.zeros(4000), np.ones(4000)

        def whole(d):
            names = [q for q in (d / "a.json", d / "a.json.zst") if q.exists()]
            self.assertTrue(names)
            for q in names:
                self.assertEqual(b"".join(iter(lambda f=zio._reader(q): f.read(1 << 20), b"")), data, q)

        def staged(d):
            self.assertIn((d / "out.bin").read_bytes() if (d / "out.bin").exists() else None, (None, data))

        def packed(d):
            (d / "a.json").write_bytes(data)
            zio.pack([d], min_bytes=1)
        steps = [self.every_kill("zio.pack([d], min_bytes=1)", lambda d: (d / "a.json").write_bytes(data), whole)]
        shutil.rmtree(self.tmp)
        self.tmp.mkdir()
        steps.append(self.every_kill("zio.unpack([d])", packed, whole))
        shutil.rmtree(self.tmp)
        self.tmp.mkdir()
        steps.append(self.every_kill("zio.save_npy(d / 'v.npy', np.ones(4000), overwrite=True)",
                                     lambda d: zio.save_npy(d / "v.npy", old),
                                     lambda d: self.assertIn(zio.load_npy(d / "v.npy").sum(), (old.sum(), new.sum()))))
        shutil.rmtree(self.tmp)
        self.tmp.mkdir()
        steps.append(self.every_kill("mountsafe.stage(d / 'in.bin', d / 'out.bin')",
                                     lambda d: (d / "in.bin").write_bytes(data), staged))
        self.assertGreater(min(steps), 2, steps)

    @unittest.skipIf(np is None, "numpy not installed")
    def test_without_hard_links_everything_still_works(self):
        p = self.tmp / "v.npy"
        with self.no_links():
            zio.save_npy(p, np.arange(9000))
            with self.assertRaises(zio.InUseError):
                zio.save_npy(p, np.ones(3))
            self.assertEqual(zio.unpack([self.tmp])[0]["status"], "unpacked")
            self.assertEqual(zio.pack([p], min_bytes=1)[0]["status"], "packed")
            zio.save_npy(p, np.ones(9000), overwrite=True)
        self.assertEqual(sorted(q.name for q in self.tmp.iterdir()), ["v.npy.zst", "v.npy.zst.json"])
        self.assertEqual(zio.load_npy(p).sum(), 9000)

    # ---- what is left out in silence, and what is cut off

    def test_a_folder_that_cannot_be_read_is_an_error(self):
        (self.tmp / "shut").mkdir()
        (self.tmp / "a.json").write_bytes(_text())
        zio.pack([self.tmp])
        real = os.scandir

        def scandir(path="."):
            if str(path).endswith("shut"):
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)
        for cmd in ("verify", "scan", "pack", "unpack"):
            with mock.patch.object(os, "scandir", scandir), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(zio.main([cmd, str(self.tmp)]), 2, cmd)
            self.assertIn("shut: cannot be read (Permission denied)", err.getvalue())

    def test_a_cut_off_zst_without_a_row_is_no_good_file(self):
        z = zstandard.ZstdCompressor()
        whole = z.compress(_text(3000)) + z.compress(b"second frame" * 50)
        f = self.tmp / "t.txt.zst"
        f.write_bytes(whole)
        self.assertEqual(zio.read_bytes(f), _text(3000) + b"second frame" * 50)
        with zio.open_read(f) as fh:                                    # as much as asked for, over the frame's end
            self.assertEqual(len(fh.read(len(_text(3000)) + 5)), len(_text(3000)) + 5)
        for n in (0, 3, 9, len(whole) // 2, len(whole) - 1):
            f.write_bytes(whole[:n])
            with self.subTest(n=n), contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(zio.main(["unpack", str(f)]), 2)
                self.assertEqual(zio.main(["cat", str(f)]), 2)
            self.assertIn("cut off", err.getvalue())
            self.assertEqual([p.name for p in self.tmp.iterdir()], ["t.txt.zst"])

    def test_overwrite_without_a_row_removes_the_old_row(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.compress_file(f)
        f.write_bytes(b"other bytes" * 99)
        zio.compress_file(f, sidecar=False, overwrite=True)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["a.json", "a.json.zst"])

    # ---- damaged files and rows, and several files at once

    def test_one_damaged_file_does_not_stop_the_others(self):
        import gzip
        for n in "abc":
            (self.tmp / f"{n}.json").write_bytes(_text(50_000))
        zio.pack([self.tmp], min_bytes=1000)
        z = self.tmp / "a.json.zst"
        z.write_bytes(z.read_bytes()[:-30])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(zio.main(["unpack", str(self.tmp)]), 2)
        self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
        self.assertIn("a.json.zst: failed: ", err.getvalue())
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()),
                         ["a.json.zst", "a.json.zst.json", "b.json", "c.json"])
        real = zio.pack_file

        def one_bad(p, *a, **k):
            if p.name == "b.json":
                raise OSError(5, "Input/output error")
            return real(p, *a, **k)
        with mock.patch.object(zio, "pack_file", one_bad), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(zio.main(["pack", "--min-bytes", "1000", str(self.tmp)]), 2)
        self.assertTrue((self.tmp / "b.json").exists() and (self.tmp / "c.json.zst").exists())
        g = bytearray(gzip.compress(os.urandom(5000)))
        g[2000:2100] = bytes(100)
        g[12:20] = b"\xff" * 8
        (self.tmp / "g.bin.gz").write_bytes(bytes(g))
        for cmd in ("cat", "unpack"):                                    # zlib.error, not only gzip's own errors
            with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(zio.main([cmd, str(self.tmp / "g.bin.gz")]), 2)
            self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())

    def test_a_row_file_that_is_no_row_is_one_line_and_exit_2(self):
        import gzip
        (self.tmp / "t.txt.gz").write_bytes(gzip.compress(b"theirs"))
        for text in ("[1, 2]", "5", "{}", "not json", '{"by": "kit zio", "sha256": 3}'):
            (self.tmp / "t.txt.gz.json").write_text(text)
            for cmd in ("cat", "unpack"):
                with self.subTest(text=text, cmd=cmd), \
                        contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())), \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(zio.main([cmd, str(self.tmp / "t.txt.gz")]), 2)
                self.assertEqual(len(err.getvalue().splitlines()), 1)
                self.assertIn("is not a row of kit zio", err.getvalue())
            self.assertFalse(zio.verify([self.tmp])[0][1])
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["t.txt.gz", "t.txt.gz.json"])

    def test_a_file_named_twice_is_packed_once(self):
        f = self.tmp / "d" / "a.json"
        f.parent.mkdir()
        f.write_bytes(_text())
        (self.tmp / "link").symlink_to(f.parent)
        rows = zio.pack([f, f.parent, self.tmp, self.tmp / "link"])
        self.assertEqual([r["status"] for r in rows], ["packed"])

    def test_numbers_that_are_none_are_refused(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        for bad in ("nan", "inf", "0", "-1"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                zio.main(["pack", "--min-ratio", bad, str(f)])
            with self.assertRaisesRegex(zio.ZioError, "above 0"):
                zio.pack([f], min_ratio=float(bad))
        self.assertTrue(f.exists())

    # ---- somebody else's files are never replaced or removed

    def _tree(self):
        return {str(p.relative_to(self.tmp)): p.read_bytes() for p in sorted(self.tmp.rglob("*")) if p.is_file()}

    def test_pack_leaves_a_folder_with_other_files_as_it_was(self):
        (self.tmp / "a.json").write_bytes(_text())
        (self.tmp / "a.json.zst").write_bytes(b"somebody else's")
        (self.tmp / "b.json").write_bytes(_text())
        (self.tmp / "b.json.zst.json").write_bytes(b"somebody else's row")
        (self.tmp / "c.json.zst.part").write_bytes(b"another run's part")
        (self.tmp / "notes.txt").write_bytes(b"mine")
        before = self._tree()
        why = {Path(r["path"]).name: r["why"] for r in zio.pack([self.tmp])}
        self.assertEqual(why["a.json"], "a.json.zst already exists")
        self.assertEqual(why["b.json"], "b.json.zst.json already exists")
        self.assertEqual(self._tree(), before)
        for name in ("a.json", "b.json"):
            with self.assertRaisesRegex(zio.ZioError, "already exists; nothing written"):
                zio.compress_file(self.tmp / name)
        self.assertEqual(self._tree(), before)

    def test_chunks_of_a_zarr_store_are_never_packed(self):
        """Readers would take a packed chunk for a missing one and return zeros."""
        for rel in ("v2.zarr/.zgroup", "v2.zarr/0/.zarray", "v3/zarr.json"):
            (self.tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / rel).write_text("{}")
        for rel in ("n5/attributes.json", "meta/.zmetadata", "attrs/.zattrs"):
            (self.tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / rel).write_text("{}")
        chunks = [self.tmp / c for c in ("v2.zarr/0/1/2/3", "v3/c/0/0/0", "n5/s0/0/0", "meta/0/0.0", "attrs/0/0.0",
                                         "bare.zarr/0/0.0", "bare.N5/0/0")]          # the last two have no header
        for c in chunks:
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_bytes(_text())
        links = self.tmp / "links"
        links.mkdir()
        (links / "chunks").symlink_to(self.tmp / "v3/c/0/0")
        before = self._tree()
        for paths in ([self.tmp], chunks, [links / "chunks"], [links / "chunks/0"]):
            self.assertFalse([r for r in zio.pack(paths) if r["status"] == "packed"])
        self.assertEqual(self._tree(), before)
        self.assertEqual(zio.scan(self.tmp), [])

    def test_unpack_keeps_an_existing_file_and_files_it_did_not_pack(self):
        import gzip
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f])
        f.write_bytes(b"newer, somebody else's")
        (self.tmp / "theirs.txt.gz").write_bytes(gzip.compress(b"theirs"))
        before = self._tree()
        rows = {Path(r["path"]).name: r for r in zio.unpack([self.tmp])}
        self.assertEqual(rows["a.json.zst"]["why"], "a.json exists")
        self.assertEqual(rows["theirs.txt.gz"]["why"], "no row: not packed by kit zio")
        self.assertEqual(self._tree(), before)
        with self.assertRaisesRegex(zio.ZioError, "already exists; nothing written"):
            zio.decompress_file(self.tmp / "a.json.zst")
        row = zio.unpack([self.tmp / "theirs.txt.gz"])[0]          # named directly: unpacked, and kept
        self.assertEqual((row["status"], row["kept"]), ("unpacked", True))
        self.assertEqual(self._tree(), dict(before, **{"theirs.txt": b"theirs"}))

    def test_a_zst_of_several_frames_is_read_whole(self):
        z = zstandard.ZstdCompressor()
        (self.tmp / "a.txt.zst").write_bytes(z.compress(b"first ") + z.compress(b"second"))
        self.assertEqual(zio.read_bytes(self.tmp / "a.txt"), b"first second")

    @unittest.skipIf(np is None, "numpy not installed")
    def test_save_npy_refuses_a_name_in_use_and_overwrite_leaves_one_form(self):
        p = self.tmp / "v.npy"
        np.save(p, np.zeros(3))
        before = self._tree()
        for codec in ("zstd", "xz", "raw"):
            with self.assertRaisesRegex(zio.ZioError, "already exists; nothing written"):
                zio.save_npy(p, np.ones(3), codec=codec)
        self.assertEqual(self._tree(), before)
        zio.save_npy(p, np.ones(3), overwrite=True)
        self.assertEqual(sorted(self._tree()), ["v.npy.zst", "v.npy.zst.json"])
        self.assertTrue(np.array_equal(zio.load_npy(p), np.ones(3)))

    def test_file_mode_is_kept(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        f.chmod(0o600)
        zio.pack([f])
        z = f.with_name("a.json.zst")
        self.assertEqual(z.stat().st_mode & 0o777, 0o600)
        zio.unpack([z])
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_cli_exit_codes(self):
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(zio.main(["verify", str(self.tmp)]), 2)          # nothing to verify is not a pass
            self.assertIn("nothing was verified", err.getvalue())
            self.assertEqual(zio.main(["pack", str(self.tmp)]), 0)
            self.assertEqual(zio.main(["verify", str(self.tmp)]), 0)
            z = f.with_name("a.json.zst")
            z.write_bytes(z.read_bytes()[:-20])
            self.assertEqual(zio.main(["verify", str(self.tmp)]), 1)
            self.assertEqual(zio.main(["unpack", str(self.tmp)]), 2)
            self.assertFalse(f.exists())

    def test_zstd_cli_restores_without_kit(self):
        if not shutil.which("zstd"):
            self.skipTest("zstd command not installed")
        f = self.tmp / "a.json"
        f.write_bytes(_text())
        zio.pack([f])
        out = subprocess.run(["zstd", "-dc", str(f) + ".zst"], capture_output=True, check=True).stdout
        self.assertEqual(out, _text())

    @unittest.skipIf(np is None, "numpy not installed")
    def test_npy_save_load_bit_exact_all_dtypes(self):
        rng = np.random.default_rng(0)
        for arr in (rng.integers(0, 40, (7, 33, 41), dtype=np.uint8),
                    rng.normal(size=(5, 6, 7)).astype(np.float32),
                    np.arange(1000, dtype=np.float16).reshape(10, 100),
                    np.asfortranarray(rng.integers(0, 9, (13, 17), dtype=np.int32)),
                    np.zeros((0, 4), np.uint16)):
            p = self.tmp / "v.npy"
            row = zio.save_npy(p, arr)
            self.assertFalse(p.exists())
            back = zio.load_npy(p)
            self.assertEqual(back.dtype, arr.dtype)
            self.assertTrue(np.array_equal(back, arr))
            raw = self.tmp / "raw.npy"
            np.save(raw, arr)
            self.assertEqual(row["sha256"], zio.sha_file(raw))  # .zst holds exactly the np.save bytes
            mm = zio.load_npy(p, mmap_mode="r", cache=self.tmp / "cache")
            self.assertTrue(np.array_equal(mm, arr))
            for q in (p.with_name("v.npy.zst"), p.with_name("v.npy.zst.json"), raw):
                q.unlink()

    @unittest.skipIf(np is None, "numpy not installed")
    def test_load_prefers_plain_and_reads_xz_and_gz(self):
        import gzip
        import lzma
        arr = np.arange(24, dtype=np.int16).reshape(2, 3, 4)
        np.save(self.tmp / "a.npy", arr)
        raw = (self.tmp / "a.npy").read_bytes()
        (self.tmp / "b.npy.xz").write_bytes(lzma.compress(raw))
        (self.tmp / "c.npy.gz").write_bytes(gzip.compress(raw))
        for n in ("a.npy", "b.npy", "c.npy"):
            self.assertTrue(np.array_equal(zio.load_npy(self.tmp / n), arr))
        with self.assertRaises(FileNotFoundError):
            zio.load_npy(self.tmp / "missing.npy")


class ZioNoZstdTest(unittest.TestCase):
    def test_xz_codec_round_trip(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            f = tmp / "a.json"
            f.write_bytes(_text(50_000))
            rows = zio.pack([f], codec="xz")
            self.assertEqual(rows[0]["status"], "packed")
            self.assertTrue((tmp / "a.json.xz").exists())
            self.assertEqual(zio.read_bytes(f), _text(50_000))
        finally:
            shutil.rmtree(tmp)

    def test_scan_names_the_codec_it_sampled_with(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(zio, "have_zstd", return_value=False):
            (Path(d) / "a.json").write_bytes(_text(50_000))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(zio.main(["scan", d]), 0)
        self.assertIn("xz (zstandard is not installed) would save", out.getvalue())
        self.assertNotIn("zstd would save", out.getvalue())

    def test_lossy_or_unknown_codec_refused(self):
        with self.assertRaises(zio.ZioError):
            zio._pick("jpeg")


class ZioUnpackedTest(unittest.TestCase):
    def test_flags_raw_writers_and_respects_marks(self):
        lines = ["np.save(out / 'x.npy', a)", "np.savez(p, a=a)", "np.savez_compressed(p, a=a)",
                 "tifffile.imwrite(p, a)", "tifffile.imwrite(p, a, compression='zlib')",
                 "tifffile.imwrite(p, a, **zio.tiff_kwargs())", "z = zarr.open(p, compressor=None)",
                 "a.tofile(f)", "np.save(p, a)  # zio: ok, tiny index", "# np.save(p, a)"]
        hits = [ln for _, ln, _ in zio.unpacked_lines("scripts/x/job.py", lines)]
        self.assertEqual(hits, ["np.save(out / 'x.npy', a)", "np.savez(p, a=a)", "tifffile.imwrite(p, a)",
                                "z = zarr.open(p, compressor=None)", "a.tofile(f)"])
        self.assertEqual(zio.unpacked_lines("tests/test_x.py", lines), [])
        self.assertEqual(zio.unpacked_lines("scripts/x/job.sh", lines), [])

    def test_the_cli_says_how_much_it_judged_and_nothing_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.py").write_text("x = 1\ny = 2\n")
            (Path(d) / "notes.txt").write_text("np.save(p, a)\n")
            for files, code, text in ((["a.py"], 0, "0 raw write(s) in 2 line(s) of 1 file(s)"),
                                      (["notes.txt"], 2, "nothing was checked")):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    self.assertEqual(zio.main(["unpacked", *[str(Path(d) / f) for f in files]]), code)
                self.assertIn(text, out.getvalue())

    def test_a_base_git_does_not_know_is_an_error_not_a_pass(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(zio.ZioError, "nothing was checked"):
                zio.unpacked(d, "origin/main")

    def test_cli_parses(self):
        ap = zio.add_arguments(__import__("argparse").ArgumentParser())
        a = ap.parse_args(["pack", "x", "--level", "3", "--keep"])
        self.assertEqual((a.zio_cmd, a.level, a.keep), ("pack", 3, True))


try:
    import tifffile
except ImportError:
    tifffile = None
try:
    import imagecodecs
except ImportError:
    imagecodecs = None


@unittest.skipUnless(np is not None and tifffile is not None and imagecodecs is not None,
                     "numpy, tifffile and imagecodecs needed")
class ZioRetiffTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)

    def _mesh(self):
        yy, xx = np.mgrid[0:200, 0:300].astype(np.float32)
        g = (1000 + 20 * xx + 3 * np.sin(yy / 7)).astype(np.float32)
        g[:30] = -1.0
        g[40, 40] = np.float32("nan")
        return g

    def test_kwargs_unchanged_without_array_and_predictor_for_floats(self):
        self.assertEqual(zio.tiff_kwargs(), {"compression": "zlib"})
        self.assertEqual(zio.tiff_kwargs(np.zeros(3, np.uint8)), {"compression": "zlib"})
        self.assertEqual(zio.tiff_kwargs(np.zeros(3, np.float32)), {"compression": "zlib", "predictor": 3})

    def test_retiff_is_pixel_exact_and_smaller(self):
        g = self._mesh()
        p = self.d / "x.tif"
        tifffile.imwrite(p, g)
        before = p.stat().st_size
        row = zio.retiff(p)
        self.assertEqual(row["status"], "rewritten")
        self.assertLess(p.stat().st_size, before)
        b = tifffile.imread(p)
        self.assertEqual(b.dtype, g.dtype)
        self.assertTrue(np.array_equal(b.view(np.uint8), g.view(np.uint8)))
        self.assertEqual(zio.retiff(p)["status"], "skipped")          # predictor 3 already
        self.assertFalse(list(self.d.glob("*.part")))

    def test_dry_run_and_integer_left_alone(self):
        p = self.d / "x.tif"
        tifffile.imwrite(p, self._mesh())
        raw = p.read_bytes()
        self.assertEqual(zio.retiff(p, dry_run=True)["status"], "would rewrite")
        self.assertEqual(p.read_bytes(), raw)
        q = self.d / "mask.tif"
        tifffile.imwrite(q, np.ones((50, 50), np.uint8))
        self.assertEqual(zio.retiff(q)["why"], "not floating point")

    def test_a_file_with_tags_of_its_own_is_left_alone(self):
        p = self.d / "x.tif"
        tifffile.imwrite(p, self._mesh(), description="scan 7, my notes", resolution=(300, 300))
        raw = p.read_bytes()
        self.assertIn("ImageDescription", zio.retiff(p)["why"])
        self.assertEqual(p.read_bytes(), raw)
        (self.d / "not.tif").write_bytes(b"not a tiff at all")
        self.assertEqual(zio.retiff(self.d / "not.tif")["why"], "not a single-page TIFF")

    def test_tags_that_change_how_pixels_are_shown_are_not_dropped(self):
        for name, kw in (("PhotometricInterpretation", {"photometric": "miniswhite"}),
                         ("Orientation", {"extratags": [(274, "H", 1, 6, True)]}),
                         ("FillOrder", {"extratags": [(274, "H", 1, 2, True)]}),
                         ("NewSubfileType", {"subfiletype": 1})):
            with self.subTest(tag=name):
                p = self.d / f"{name}.tif"
                tifffile.imwrite(p, self._mesh(), **kw)
                raw = p.read_bytes()
                if name == "FillOrder":                              # tifffile does not write this one itself
                    raw = raw.replace(struct.pack("<HHI", 274, 3, 1), struct.pack("<HHI", 266, 3, 1))
                    p.write_bytes(raw)
                row = zio.retiff(p)
                self.assertEqual((row["status"], name in row.get("why", "")), ("skipped", True), row)
                self.assertEqual(p.read_bytes(), raw)
        p = self.d / "plain.tif"
        tifffile.imwrite(p, self._mesh(), extratags=[(274, "H", 1, 1, True)])       # the usual orientation
        self.assertEqual(zio.retiff(p)["status"], "rewritten")

    def test_one_bad_tiff_does_not_stop_the_others(self):
        tifffile.imwrite(self.d / "a.tif", self._mesh())
        tifffile.imwrite(self.d / "b.tif", self._mesh())
        cut = (self.d / "a.tif").read_bytes()
        (self.d / "a.tif").write_bytes(cut[:len(cut) // 2])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(zio.main(["retiff", str(self.d)]), 2)
        self.assertIn("a.tif: failed: ", err.getvalue())
        self.assertEqual((self.d / "a.tif").read_bytes(), cut[:len(cut) // 2])
        self.assertEqual(zio.retiff(self.d / "b.tif")["why"], "already has the floating-point predictor")

    def test_a_tiff_that_came_at_the_last_moment_is_not_replaced(self):
        p = self.d / "x.tif"
        tifffile.imwrite(p, self._mesh())
        real, fired = {n: getattr(os, n) for n in ("rename", "replace")}, []

        def hook(name):
            def f(a, b, **k):
                if not fired and p in (Path(a), Path(b)):
                    fired.append(1)
                    t = self.d / "t"
                    t.write_bytes(b"newer")
                    real["replace"](t, p)
                return real[name](a, b, **k)
            return f
        with mock.patch.multiple(os, **{n: hook(n) for n in real}), self.assertRaisesRegex(zio.ZioError, "changed while"):
            zio.retiff(p)
        self.assertEqual(p.read_bytes(), b"newer")
        self.assertEqual([q.name for q in self.d.iterdir()], ["x.tif"])

    def test_a_memory_mapped_write_during_retiff_is_kept(self):
        p = self.d / "x.tif"
        tifffile.imwrite(p, self._mesh())
        st, real = p.stat(), tifffile.imread

        def late(f, *a, **k):
            with open(p, "r+b") as fh, mmap.mmap(fh.fileno(), 0) as m:
                m[-4:] = b"LATE"
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
            return real(f, *a, **k)
        with mock.patch.object(tifffile, "imread", late), self.assertRaisesRegex(zio.ZioError, "changed while"):
            zio.retiff(p)
        self.assertEqual(p.read_bytes()[-4:], b"LATE")

    def test_mismatch_keeps_original(self):
        p = self.d / "x.tif"
        tifffile.imwrite(p, self._mesh())
        raw = p.read_bytes()
        real = tifffile.imread
        try:
            tifffile.imread = lambda f, *a, **k: real(f, *a, **k) + np.float32(1)
            with self.assertRaises(zio.ZioError):
                zio.retiff(p)
        finally:
            tifffile.imread = real
        self.assertEqual(p.read_bytes(), raw)
        self.assertFalse(list(self.d.glob("*.part")))

    def test_cli_tree(self):
        (self.d / "m.tifxyz").mkdir()
        for c in "xyz":
            tifffile.imwrite(self.d / "m.tifxyz" / f"{c}.tif", self._mesh())
        ap = zio.add_arguments(__import__("argparse").ArgumentParser())
        self.assertEqual(zio.run(ap.parse_args(["retiff", str(self.d), "--json"])), 0)
        for c in "xyz":
            self.assertTrue(np.array_equal(tifffile.imread(self.d / "m.tifxyz" / f"{c}.tif").view(np.uint8),
                                           self._mesh().view(np.uint8)))


if __name__ == "__main__":
    unittest.main()
