import errno
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kit import mountsafe as M

EAGAIN = BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")


class Flaky:
    """A call that raises exc the first n times, then returns value."""

    def __init__(self, n, exc=EAGAIN, value="ok"):
        self.n, self.exc, self.value, self.calls = n, exc, value, 0

    def __call__(self, *a, **kw):
        self.calls += 1
        if self.calls <= self.n:
            raise self.exc
        return self.value


class RetryTests(unittest.TestCase):
    def test_transient_errors_are_retried_with_backoff(self):
        slept, f = [], Flaky(3)
        self.assertEqual(M.retry(f, sleep=slept.append), "ok")
        self.assertEqual((f.calls, slept), (4, [1.0, 2.0, 4.0]))

    def test_other_errors_and_the_last_try_are_raised(self):
        with self.assertRaises(FileNotFoundError):
            M.retry(Flaky(1, FileNotFoundError(errno.ENOENT, "gone")), sleep=lambda s: None)
        f = Flaky(10)
        with self.assertRaises(BlockingIOError):
            M.retry(f, tries=3, sleep=lambda s: None)
        self.assertEqual(f.calls, 3)

    def test_backoff_stops_at_its_ceiling(self):
        slept = []
        M.retry(Flaky(7), tries=8, max_s=5, sleep=slept.append)
        self.assertEqual(slept, [1.0, 2.0, 4.0, 5, 5, 5, 5])


class ReadyTests(unittest.TestCase):
    def test_a_readable_folder_is_ready_and_a_missing_one_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(M.ready([d], 1))
            with self.assertRaises(FileNotFoundError):
                M.ready([os.path.join(d, "nope")], 1)

    def test_a_mount_that_keeps_refusing_times_out(self):
        t = [0.0]
        said = []
        with mock.patch.object(M, "_read", side_effect=EAGAIN):
            ok = M.ready(["/data"], 10, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0],
                         say=said.append)
        self.assertFalse(ok)
        self.assertIn("still refuses reads after 10 s", said[-1])

    def test_a_mount_that_comes_up_is_ready(self):
        with mock.patch.object(M, "_read", side_effect=Flaky(2, value=None)):
            self.assertTrue(M.ready(["/data"], 60, sleep=lambda s: None))


class StageTests(unittest.TestCase):
    def test_a_folder_is_copied_once_and_kept_when_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d, "in"), Path(d, "local")
            (src / "a").mkdir(parents=True)
            (src / "a" / "x.bin").write_bytes(b"12345")
            (src / "empty").write_bytes(b"")
            self.assertEqual(M.stage(src, dst), (2, 5))
            self.assertEqual((dst / "a" / "x.bin").read_bytes(), b"12345")
            self.assertEqual(M.stage(src, dst), (0, 0))
            self.assertFalse(list(dst.rglob("*.kitpart")))

    def test_a_copy_that_fails_at_first_is_retried(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "x.bin")
            src.write_bytes(b"abc")
            real = M.shutil.copy2
            f = Flaky(2)
            def copy(a, b):
                f()
                return real(a, b)
            with mock.patch.object(M.shutil, "copy2", copy):
                self.assertEqual(M.stage(src, Path(d, "out", "x.bin"), sleep=lambda s: None), (1, 3))
            self.assertEqual(f.calls, 3)

    def test_a_source_rewritten_during_the_copy_is_copied_again_or_fails(self):
        for times, tries in ((1, 3), (99, 3)):
            with tempfile.TemporaryDirectory() as d:
                src, dst = Path(d, "x.bin"), Path(d, "out", "x.bin")
                src.write_bytes(b"old")
                os.utime(src, (1000, 1000))
                calls = []

                def copy(a, b):                       # the bytes are read, then the source changes at the same size
                    Path(b).write_bytes(Path(a).read_bytes())
                    calls.append(a)
                    if len(calls) <= times:
                        src.write_bytes(b"new")
                        os.utime(src, (2000 + len(calls), 2000 + len(calls)))
                    shutil.copystat(a, b)

                with mock.patch.object(M.shutil, "copy2", copy):
                    if times == 1:
                        self.assertEqual(M.stage(src, dst, tries=tries, sleep=lambda s: None), (1, 3))
                        self.assertEqual(dst.read_bytes(), b"new")
                    else:
                        with self.assertRaisesRegex(OSError, "changed while it was copied"):
                            M.stage(src, dst, tries=tries, sleep=lambda s: None)
                        self.assertEqual((len(calls), list(dst.parent.iterdir())), (tries, []))

    def test_a_source_without_a_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d, "in"), Path(d, "local")
            (src / "sub").mkdir(parents=True)
            with self.assertRaisesRegex(FileNotFoundError, "nothing was staged"):
                M.stage(src, dst)
            self.assertEqual(M.main(["stage", str(src), str(dst)]), 1)
            self.assertFalse(dst.exists())

    def test_somebody_elses_files_are_never_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d, "in"), Path(d, "local")
            (src / "a").mkdir(parents=True)
            (src / "a" / "x.bin").write_bytes(b"12345")
            (src / "b.bin").write_bytes(b"b")
            (dst / "a").mkdir(parents=True)
            (dst / "a" / "x.bin").write_bytes(b"somebody else's")
            (dst / "notes.txt").write_bytes(b"mine")
            before = {p: p.read_bytes() for p in dst.rglob("*") if p.is_file()}
            with self.assertRaisesRegex(FileExistsError, "nothing copied"):
                M.stage(src, dst)
            self.assertEqual({p: p.read_bytes() for p in dst.rglob("*") if p.is_file()}, before)
            self.assertEqual(M.main(["stage", str(src), str(dst)]), 1)
            self.assertEqual(M.stage(src, dst, overwrite=True), (2, 6))          # asked for: only src's own names
            self.assertEqual((dst / "a" / "x.bin").read_bytes(), b"12345")
            self.assertEqual((dst / "notes.txt").read_bytes(), b"mine")

    def test_a_file_that_appears_during_the_copy_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d, "x.bin"), Path(d, "y.bin")
            src.write_bytes(b"abc")
            real = M.shutil.copy2

            def copy(a, b):
                real(a, b)
                dst.write_bytes(b"somebody else's")
            with mock.patch.object(M.shutil, "copy2", copy):
                with self.assertRaisesRegex(FileExistsError, "appeared while the copy ran"):
                    M.stage(src, dst)
                self.assertEqual(dst.read_bytes(), b"somebody else's")
                self.assertEqual(sorted(os.listdir(d)), ["x.bin", "y.bin"])
                M.stage(src, dst, overwrite=True)
            self.assertEqual(dst.read_bytes(), b"abc")

    def test_without_hard_links_it_copies_and_refuses_the_same(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(M.os, "link", side_effect=OSError(1, "Operation not permitted")):
            src, dst = Path(d, "x.bin"), Path(d, "y.bin")
            src.write_bytes(b"abc")
            self.assertEqual(M.stage(src, dst), (1, 3))
            dst.write_bytes(b"theirs")
            with self.assertRaises(FileExistsError):
                M._give(src, dst)
            self.assertEqual((src.read_bytes(), dst.read_bytes()), (b"abc", b"theirs"))

    def test_a_timeout_that_is_no_number_is_refused(self):
        for bad in ("nan", "inf", "-1"):
            with mock.patch.object(M.sys, "stderr"), self.assertRaises(SystemExit):
                M.main(["wait", "/", "--timeout", bad])

    def test_a_folder_at_the_files_name_is_refused_even_with_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "f").write_text("hi")
            Path(d, "out").mkdir()
            with self.assertRaises(FileExistsError):
                M.stage(Path(d, "f"), Path(d, "out"), overwrite=True)

    def test_a_copy_that_comes_up_short_is_tried_again(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "x.bin")
            src.write_bytes(b"abcdef")
            real, calls = M.shutil.copy2, []

            def copy(a, b):
                real(a, b)
                calls.append(1)
                if len(calls) == 1:
                    Path(b).write_bytes(b"abc")
            with mock.patch.object(M.shutil, "copy2", copy):
                M.stage(src, Path(d, "y.bin"), sleep=lambda s: None)
            self.assertEqual((Path(d, "y.bin").read_bytes(), len(calls)), (b"abcdef", 2))

    def test_a_linked_folder_is_an_error_not_a_silent_gap(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "real").mkdir()
            Path(d, "in").mkdir()
            os.symlink(Path(d, "real"), Path(d, "in", "link"))
            with self.assertRaisesRegex(OSError, "linked folder"):
                M.stage(Path(d, "in"), Path(d, "out"))
            self.assertFalse(Path(d, "out").exists())

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "f").write_text("hi")
            self.assertEqual(M.main(["wait", d, "--timeout", "1"]), 0)
            self.assertEqual(M.main(["stage", str(Path(d, "f")), str(Path(d, "g"))]), 0)
            self.assertEqual(Path(d, "g").read_text(), "hi")


class WaitScriptTests(unittest.TestCase):
    def fake_stat(self, d, until=None):
        """A stat on PATH that fails with EAGAIN's text, or only until the file `until` exists."""
        tool = Path(d, "bin", "stat")
        tool.parent.mkdir()
        real = shutil.which("stat")
        gate = f'[ -e "{until}" ] && exec {real} "$@"\n' if until else ""
        tool.write_text("#!/bin/bash\n" + gate
                        + 'echo "stat: cannot stat \'$1\': Resource temporarily unavailable" >&2; exit 1\n')
        tool.chmod(0o755)
        return str(tool.parent)

    def run_wrapped(self, mounts, command, wait_s, path_first=None, timeout=60):
        env = dict(os.environ, KIT_MOUNT_WAIT_S=str(wait_s))
        if path_first:
            env["PATH"] = path_first + ":" + env["PATH"]
        return subprocess.run(M.wrap(command, mounts), env=env, capture_output=True, text=True, timeout=timeout)

    def test_the_command_runs_once_its_mounts_read(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_wrapped([d], ["bash", "-c", "echo ran \"$1\"", "x", "two words"], 5)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ran two words"), r.stderr)

    def test_a_mount_that_keeps_refusing_ends_the_job_with_exit_75(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_wrapped([d], ["bash", "-c", "echo ran"], 1, path_first=self.fake_stat(d))
            self.assertEqual(r.returncode, 75)
            self.assertNotIn("ran", r.stdout)
            self.assertIn("still refuses reads after 1 s", r.stderr)
            self.assertIn("Resource temporarily unavailable", r.stderr)

    def test_a_mount_that_comes_up_late_is_waited_for(self):
        with tempfile.TemporaryDirectory() as d:
            up = os.path.join(d, "up")
            threading.Timer(1.5, Path(up).touch).start()
            r = self.run_wrapped([d], ["bash", "-c", "echo ran"], 20, path_first=self.fake_stat(d, until=up))
            self.assertEqual((r.returncode, r.stdout.splitlines()[-1]), (0, "ran"), r.stderr)
            self.assertIn("not readable yet", r.stderr)
            self.assertIn("mounts readable after", r.stdout)

    def test_other_errors_never_hold_or_fail_the_job(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "cpuinfo")
            f.write_text("x")
            t = time.time()
            r = self.run_wrapped([str(f), os.path.join(d, "missing")], ["bash", "-c", "echo ran"], 600)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ran"), r.stderr)
            self.assertLess(time.time() - t, 10)
            self.assertIn("not a passing fault", r.stderr)

    def test_zero_turns_the_wait_off(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_wrapped([d], ["bash", "-c", "echo ran"], 0, path_first=self.fake_stat(d))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ran"))

    def test_the_commands_exit_code_and_words_pass_through(self):
        r = self.run_wrapped([], ["bash", "-c", "echo \"$1|$2\"; exit 7", "x", "--", "$x"], 5)
        self.assertEqual((r.returncode, r.stdout.strip()), (7, "--|$x"))


class WrapTests(unittest.TestCase):
    def test_wrap_and_unwrap(self):
        w = M.wrap(["python3", "/data/run.py"], ["/data"])
        self.assertEqual(w[3:6], ["kitmount", "/data", "--"])
        self.assertEqual(M.wrap(w, ["/data"]), w)                        # not wrapped twice
        self.assertEqual(M.unwrap(w), ["python3", "/data/run.py"])
        self.assertNotIn("$$", M.SCRIPT)                                 # Kubernetes turns $$ into $

    def test_mounts_of_volumes(self):
        self.assertEqual(M.mounts_of(["hf://datasets/OWNER/NAME:/data", "hf://datasets/a/b:/in:ro", "x"]),
                         ["/data", "/in"])
        self.assertEqual(M.wrap_volumes(["true"], []), ["true"])

if __name__ == "__main__":
    unittest.main()
