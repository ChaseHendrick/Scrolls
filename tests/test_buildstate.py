"""kit.buildstate: resumable unit-by-unit builds."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kit import buildstate
from kit.buildstate import Build, BuildError


def build(root, keys, stop_after=None, **kw):
    b = Build(root, "b1", config={"n": len(keys)}, **kw)
    done = []
    for k in b.pending(keys):
        if stop_after is not None and len(done) >= stop_after:
            break
        with b.output(k, f"rows/{k}.txt") as tmp:
            Path(tmp).write_text(f"row {k}\n")
        b.done(k)
        done.append(k)
    return b, done


class BuildStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "state"
        self.keys = [f"u{i}" for i in range(6)]

    def tearDown(self):
        self.tmp.cleanup()

    def test_resume_skips_finished_units(self):
        _, first = build(self.root, self.keys, stop_after=3)
        self.assertEqual(first, ["u0", "u1", "u2"])
        b, second = build(self.root, self.keys)
        self.assertEqual(second, ["u3", "u4", "u5"])
        out = b.merge(self.keys, "all.txt")
        self.assertEqual(out.read_text(), "".join(f"row {k}\n" for k in self.keys))

    def test_damaged_output_is_redone(self):
        build(self.root, self.keys)
        (self.root / "rows" / "u2.txt").write_text("ro")          # half-written
        _, again = build(self.root, self.keys)
        self.assertEqual(again, ["u2"])

    def test_damaged_marker_is_redone_not_trusted(self):
        build(self.root, self.keys)
        m = self.root / "units" / "u4.json"
        m.write_text(m.read_text().replace('"outputs"', '"outpuus"'))   # still JSON, names no outputs
        b, again = build(self.root, self.keys)
        self.assertEqual(again, ["u4"])
        self.assertIn("row u4", b.merge(self.keys, "all.txt").read_text())

    def test_a_changed_marker_field_fails_its_hash(self):
        build(self.root, self.keys)
        m = self.root / "units" / "u3.json"
        d = json.loads(m.read_text())
        d["at"] = "1999-01-01T00:00:00Z"                  # outputs intact; only the marker's own hash can tell
        m.write_text(json.dumps(d))
        _, again = build(self.root, self.keys)
        self.assertEqual(again, ["u3"])

    def test_merge_refuses_an_incomplete_build(self):
        b, _ = build(self.root, self.keys, stop_after=2)
        with self.assertRaises(BuildError):
            b.merge(self.keys, "all.txt")

    def two_units(self):
        b = Build(self.root, "b1")
        for k in ("a", "b"):
            with b.output(k, f"{k}.out") as tmp:
                Path(tmp).write_text(k)
            b.done(k)
        return b

    def test_merge_never_replaces_the_output_of_a_unit_it_was_not_given(self):
        for b in (self.two_units(), Build(self.root, "b1")):              # also after a restart
            with self.assertRaisesRegex(BuildError, "would replace a unit's output"):
                b.merge(["a"], "b.out")
            self.assertEqual((self.root / "b.out").read_text(), "b")
        self.assertEqual(b.merge(["a"], "all.out").read_text(), "a")
        self.assertEqual(b.merge(["a", "b"], "all.out").read_text(), "ab")      # an earlier merge is replaced

    def test_after_a_restart_another_units_output_is_still_refused(self):
        early = Build(self.root, "b1")                                    # opened before the units were done
        self.two_units()
        for b in (early, Build(self.root, "b1")):
            with self.assertRaisesRegex(BuildError, "belongs to unit 'a' already"):
                with b.output("b", "a.out") as tmp:
                    Path(tmp).write_text("b")
            self.assertEqual((self.root / "a.out").read_text(), "a")
        with b.output("a", "a.out") as tmp:                               # its own name stays free to the unit
            Path(tmp).write_text("a2")
        b.done("a")
        self.assertTrue(b.is_done("a"))

    def test_a_name_its_unit_no_longer_uses_is_free_again(self):
        self.two_units()
        b = Build(self.root, "b1")
        with b.output("a", "a2.out") as tmp:
            Path(tmp).write_text("a")
        b.done("a")
        with b.output("c", "a.out") as tmp:
            Path(tmp).write_text("c")
        b.done("c")
        self.assertTrue(b.complete(["a", "b", "c"]))

    def test_a_merge_of_nothing_is_an_error(self):
        b = self.two_units()
        b.done("empty")                                                   # a unit without outputs
        for keys in ([], ["empty"]):
            with self.assertRaisesRegex(BuildError, "nothing merged"):
                b.merge(keys, "all.out")
        self.assertFalse((self.root / "all.out").exists())

    def test_another_build_or_config_is_refused(self):
        build(self.root, self.keys)
        with self.assertRaises(BuildError):
            Build(self.root, "b2", config={"n": 6})
        with self.assertRaises(BuildError):
            Build(self.root, "b1", config={"n": 7})

    def test_stops_before_the_deadline(self):
        t = [1000.0]
        b = Build(self.root, "b1", config={"n": 6}, deadline=1100, reserve_s=60, clock=lambda: t[0])
        got = []
        for k in b.pending(self.keys):
            with b.output(k, f"rows/{k}.txt") as tmp:
                Path(tmp).write_text(k)
            b.done(k)
            got.append(k)
            t[0] += 20                                             # 20 s a unit; stop when 60 s or less are left
        self.assertEqual(got, ["u0", "u1"])                        # 100 s left, then 80, then 60: stop
        self.assertTrue(b.stopped_early)
        self.assertFalse(b.complete(self.keys))

    def test_a_budget_too_small_for_any_unit_says_so(self):
        b = Build(self.root, "b1", budget_s=30, reserve_s=60)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(list(b.pending(self.keys)), [])
        self.assertIn("no unit was started: give it more time than the 60 s", out.getvalue())

    def test_budget_and_env_deadline(self):
        b = Build(self.root, "b1", budget_s=100, clock=lambda: 50.0, environ={"KIT_BUILD_DEADLINE": "120"})
        self.assertEqual(b.deadline, 120)                          # the earlier of the two
        self.assertFalse(b.near_deadline())                        # 70 s left, more than the 60 s reserve

    def test_key_and_output_paths_are_checked(self):
        b = Build(self.root, "b1")
        with self.assertRaises(BuildError):
            list(b.pending(["../x"]))
        with self.assertRaises(BuildError):
            with b.output("u0", "../../escape.txt") as tmp:
                Path(tmp).write_text("x")

    def tree(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_a_folder_with_somebody_elses_files_is_refused_untouched(self):
        for name, data in (("notes.txt", "mine"), ("build.json", "not json"), ("build.json", '{"steps": 3}'),
                           ("build.json", "[1]")):
            with self.subTest(name=name, data=data):
                self.root.mkdir(exist_ok=True)
                for p in self.root.iterdir():
                    p.unlink()
                (self.root / name).write_text(data)
                before = self.tree()
                with self.assertRaisesRegex(BuildError, "give an empty folder"):
                    Build(self.root, "b1")
                self.assertEqual(self.tree(), before)
                self.assertFalse((self.root / "units").exists())

    def test_a_run_killed_while_it_claimed_the_folder_does_not_block_the_next(self):
        (self.root / "units").mkdir(parents=True)
        (self.root / ".build.json.tmp-7").write_text("{")
        self.assertEqual(len(build(self.root, self.keys)[1]), 6)

    def test_a_damaged_identity_beside_this_builds_markers_is_mended(self):
        build(self.root, self.keys)
        (self.root / "build.json").write_text("{")
        with self.assertRaises(BuildError):
            Build(self.root, "b2", config={"n": 6})
        _, again = build(self.root, self.keys)
        self.assertEqual(again, [])

    def test_two_units_cannot_share_an_output_name(self):
        b, _ = build(self.root, self.keys, stop_after=2)
        for b in (b, Build(self.root, "b1", config={"n": 6})):       # in one process, and after a restart
            b.is_done("u0")
            with self.assertRaisesRegex(BuildError, "belongs to unit 'u0'"):
                with b.output("u5", "rows/u0.txt") as tmp:
                    Path(tmp).write_text("x")
        self.assertEqual((self.root / "rows/u0.txt").read_text(), "row u0\n")

    def test_the_states_own_files_are_not_outputs(self):
        b, _ = build(self.root, self.keys)
        for rel in ("build.json", "units/u0.json", "units"):
            with self.assertRaisesRegex(BuildError, "the state itself uses"):
                b.merge(self.keys, rel)
        with self.assertRaisesRegex(BuildError, "would replace a unit's output"):
            b.merge(self.keys, "rows/u3.txt")
        self.assertTrue(b.complete(self.keys))

    def test_a_killed_process_resumes(self):
        code = ("import os,sys\nfrom pathlib import Path\nfrom kit.buildstate import Build\n"
                "b=Build(sys.argv[1],'k')\nn=0\n"
                "for k in b.pending(['a','b','c']):\n"
                "    with b.output(k,k+'.txt') as t:\n"
                "        Path(t).write_text(k)\n"
                "        if k=='b' and sys.argv[2]=='die': os._exit(9)\n"
                "    b.done(k); print(k)\n"
                "print(b.merge(['a','b','c'],'all.txt').read_text())\n")
        env = dict(os.environ, PYTHONPATH=str(Path(buildstate.__file__).resolve().parents[1]))
        run = lambda how: subprocess.run([sys.executable, "-c", code, str(self.root), how], env=env,  # noqa: E731
                                         capture_output=True, text=True)
        self.assertEqual(run("die").returncode, 9)
        self.assertEqual(run("live").stdout.split(), ["b", "c", "abc"])

    def test_the_half_file_of_a_killed_run_with_the_same_process_id_is_not_taken(self):
        b = Build(self.root, "b1")
        (self.root / "rows").mkdir()
        half = self.root / "rows" / f".u0.txt.tmp-{os.getpid()}"
        half.write_text("ro")
        with self.assertRaisesRegex(BuildError, "nothing was written"):
            with b.output("u0", "rows/u0.txt"):
                pass                                               # a writer that made no file
        self.assertFalse(b.is_done("u0") or (self.root / "rows" / "u0.txt").exists())
        with b.output("u0", "rows/u0.txt") as tmp:
            with open(tmp, "a") as f:                              # or one that appends
                f.write("row u0\n")
        self.assertEqual((self.root / "rows" / "u0.txt").read_text(), "row u0\n")

    def test_times_that_are_no_number_are_refused(self):
        for bad in ("soon", "nan", "inf", float("nan"), float("-inf"), [1]):
            for kw in ({"deadline": bad}, {"budget_s": bad}, {"reserve_s": bad},
                       {"environ": {"KIT_BUILD_DEADLINE": bad}}):
                with self.subTest(**kw), self.assertRaisesRegex(BuildError, "not a number of seconds"):
                    Build(self.root, "b1", **kw)
        self.assertFalse(self.root.exists())
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(buildstate.main(["run", "--state", "s", "--budget-s", "nan", "--", "true"]), 2)
        self.assertIn("not a number of seconds", err.getvalue())

    def test_status_with_no_finished_unit_is_not_a_pass(self):
        Build(self.root, "b1")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(buildstate.main(["status", str(self.root)]), 2)
        self.assertIn("nothing was checked", err.getvalue())

    def test_status_of_a_folder_with_no_build_is_not_a_pass(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(buildstate.main(["status", str(self.root)]), 2)
            build(self.root, self.keys)
            self.assertEqual(buildstate.main(["status", str(self.root)]), 0)
            (self.root / "rows" / "u1.txt").write_text("changed")
            self.assertEqual(buildstate.main(["status", str(self.root)]), 1)
            self.assertEqual(buildstate.main(["run", "--state", "s", "--budget-s", "9", "--", "/no/such/program"]), 127)
        self.assertIn("holds no build", err.getvalue())

    def test_status_names_bad_units(self):
        build(self.root, self.keys)
        (self.root / "rows" / "u1.txt").write_text("changed")
        s = buildstate.status(self.root)
        self.assertEqual((s["units"], s["ok"]), (6, 5))
        self.assertEqual(s["bad"][0]["key"], "u1")

    def test_run_budgeted_passes_the_deadline_and_says_resume(self):
        code = buildstate.run_budgeted(self.root, 30, [sys.executable, "-c",
                                       "import os,sys; sys.exit(75 if os.environ.get('KIT_BUILD_DEADLINE') else 1)"],
                                       run=lambda c, env: subprocess.call(c, env=env))
        self.assertEqual(code, buildstate.EXIT_RESUME)


if __name__ == "__main__":
    unittest.main()
