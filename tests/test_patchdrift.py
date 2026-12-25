"""kit patchdrift against a tiny local git repository standing in for villa (no network)."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from kit import patchdrift as pd


def git(repo, *args, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, input=data).stdout.decode()


def numbered(name, count=30):
    return "".join(name + " line " + str(i) + "\n" for i in range(1, count + 1))


def edit(text, line, new):
    lines = text.splitlines(keepends=True)
    lines[line - 1] = new + "\n"
    return "".join(lines)


class Villa:
    """Base commit, one side commit per patch, and a main branch that moves away from the base."""

    def __init__(self, root, build=True):
        self.repo = root / "villa"
        self.url = self.repo.as_uri()
        self.files = {name: numbered(name) for name in ("a", "b", "c", "d", "e", "f")}
        if not build:
            return
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("uploadpack.allowFilter", "true"),
                           ("uploadpack.allowAnySHA1InWant", "true"), ("commit.gpgsign", "false")):
            git(self.repo, "config", key, value)
        self.base = self.commit(self.files, "base")

    def commit(self, files, message):
        for name, text in files.items():
            (self.repo / (name + ".txt")).write_text(text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", message)
        return git(self.repo, "rev-parse", "HEAD").strip()

    def patch(self, changes, start=None):
        """A patch: a side commit from `start` (default the base), diffed against it."""
        start = start or self.base
        git(self.repo, "checkout", "-q", "--detach", start)
        files = {name: (self.repo / (name + ".txt")).read_text() for name in changes}
        for name, edits in changes.items():
            for line, new in edits:
                files[name] = edit(files[name], line, new)
        side = self.commit(files, "side")
        diff = git(self.repo, "diff", start, side)
        git(self.repo, "checkout", "-q", "main")
        return diff, side


class PatchDriftTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Build villa and the patches once; each test works on its own copy."""
        cls.template = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.template.cleanup)
        cls.build(Path(cls.template.name))

    @classmethod
    def build(cls, root):
        cls.mine = root / "mine"
        cls.villa = v = Villa(root)
        base = v.base
        cls.add("clean", v.patch({"a": [(20, "a line 20 fixed")]})[0], base)
        cls.add("shifted", v.patch({"b": [(20, "b line 20 fixed")]})[0], base)
        cls.add("broken", v.patch({"c": [(10, "c line 10 mine")]})[0], base)
        cls.add("merged", v.patch({"d": [(10, "d line 10 fixed")]})[0], base)
        cls.add("mergeable", v.patch({"e": [(10, "e line 10 mine")]})[0], base)
        cls.add("half", v.patch({"f": [(5, "f line 5 fixed"), (25, "f line 25 fixed")]})[0], base)
        _, clean_side = v.patch({"a": [(20, "a line 20 fixed")]})
        cls.add("stacked", v.patch({"a": [(20, "a line 20 fixed twice")]}, start=clean_side)[0], base, after="clean")
        cls.add("stuck", v.patch({"c": [(10, "c line 10 mine"), (11, "c line 11 mine")]})[0], base, after="broken")
        cls.add("old", v.patch({"c": [(20, "c line 20 old")]})[0], base, tracks_main=False)
        files = dict(v.files)
        files["b"] = "b new 1\nb new 2\nb new 3\n" + files["b"]
        files["c"] = edit(files["c"], 10, "c line 10 theirs")
        files["c"] = edit(files["c"], 20, "c line 20 theirs")
        files["d"] = edit(files["d"], 10, "d line 10 fixed")
        files["e"] = edit(files["e"], 13, "e line 13 theirs")
        files["f"] = edit(files["f"], 5, "f line 5 fixed")
        cls.main = v.commit(files, "main moves on")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        shutil.copytree(self.template.name, self.root, dirs_exist_ok=True, symlinks=True)
        self.villa = Villa(self.root, build=False)
        self.villa.base = type(self).villa.base
        self.mine = self.root / "mine"
        self.work = self.root / "work"

    @classmethod
    def add(cls, name, diff, base, after=None, tracks_main=True):
        folder = cls.mine / name
        folder.mkdir(parents=True)
        (folder / "ok.patch").write_text(diff)
        manifest = {"villa_base": base, "patch_sha256": hashlib.sha256(diff.encode()).hexdigest()}
        if after:
            manifest["applies_after"] = after
        if not tracks_main:
            manifest.update(tracks_main=False, tracks_main_reason="kept for an old pin")
        (folder / "manifest.json").write_text(json.dumps(manifest))

    def check(self, **kwargs):
        kwargs.setdefault("budget", 120)
        return pd.run_check([self.mine], work=self.work, url=self.villa.url, **kwargs)

    def by_name(self, report):
        return {p["name"]: p for p in report["patches"]}

    def test_statuses_against_a_moved_main(self):
        code, report, message = self.check()
        self.assertEqual(code, pd.EXIT_ATTENTION)
        self.assertEqual(report["villa"]["commit"], self.main)
        self.assertTrue(report["villa"]["commit_date"][:4].isdigit())
        got = {name: p["status"] for name, p in self.by_name(report).items()}
        self.assertEqual(got, {"clean": "applies", "shifted": "applies-offset", "broken": "fails", "merged": "upstream",
                               "mergeable": "applies-3way", "half": "partly-upstream", "stacked": "applies",
                               "stuck": "blocked", "old": "fails"})
        patches = self.by_name(report)
        self.assertEqual(patches["shifted"]["offsets"][0]["offset"], 3)
        self.assertEqual([h["status"] for h in patches["broken"]["hunks"]], ["fails"])
        self.assertEqual(patches["broken"]["threeway"]["conflicts"], ["c.txt"])
        self.assertTrue(patches["merged"]["reverse"])
        self.assertEqual([h["status"] for h in patches["half"]["hunks"]], ["upstream", "applies"])
        self.assertIn("broken", patches["stuck"]["detail"])
        self.assertEqual(sorted(report["summary"]["attention"]), ["broken", "half", "mergeable", "merged", "stuck"])
        self.assertEqual(report["summary"]["pinned_elsewhere"], ["old"])
        self.assertIn("broken fails", message)
        md = (self.work / "report.md").read_text()
        self.assertIn(self.main, md)
        self.assertIn("| `merged` | upstream |", md)
        self.assertEqual(json.loads((self.work / "report.json").read_text())["villa"]["commit"], self.main)
        self.assertEqual(sorted(p.name for p in (self.work / "villa").iterdir() if p.name != ".git"),
                         ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt", "f.txt"])

    def test_read_only_git_and_no_writes_outside_the_work_directory(self):
        def tree(root):
            return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts}
        before, villa_head = tree(self.mine), git(self.villa.repo, "rev-parse", "HEAD")
        calls, real = [], pd._git

        def spy(repo, args, *rest, **kwargs):
            calls.append(list(args))
            return real(repo, args, *rest, **kwargs)
        with mock.patch.object(pd, "_git", side_effect=spy):
            self.check(force=True)
        read_only = {"ls-remote", "clone", "fetch", "cat-file", "remote", "sparse-checkout", "checkout", "read-tree",
                     "apply", "ls-files", "show"}
        self.assertTrue(calls)
        self.assertEqual({c[0] for c in calls} - read_only, set())
        self.assertTrue(all("--cached" in c for c in calls if c[0] == "apply"))
        remotes = [a for c in calls if c[0] in ("ls-remote", "clone") for a in c if "://" in a]
        self.assertEqual(set(remotes), {self.villa.url})
        self.assertTrue(all("origin" in c for c in calls if c[0] == "fetch"))
        self.assertEqual(tree(self.mine), before)
        self.assertEqual(git(self.villa.repo, "rev-parse", "HEAD"), villa_head)
        self.assertEqual(git(self.villa.repo, "status", "--porcelain"), "")

    def test_a_base_villa_does_not_hold_is_reported_not_fatal(self):
        # a base that is only in a fork: villa answers "not our ref", and the other patches must still be checked
        folder = self.mine / "bundled"
        folder.mkdir()
        diff = (self.mine / "broken/ok.patch").read_text()
        (folder / "bundled.patch").write_text(diff)
        (folder / "manifest.json").write_text(json.dumps({"villa_base": "0" * 40,
                                                          "patch_sha256": hashlib.sha256(diff.encode()).hexdigest()}))
        code, report, _ = self.check()
        self.assertEqual(code, pd.EXIT_ATTENTION)
        bundled = self.by_name(report)["bundled"]
        self.assertEqual(bundled["status"], "fails")
        self.assertIsNone(bundled["threeway"]["clean"])
        self.assertIn("is not on villa", bundled["threeway"]["detail"])
        self.assertIn("bundled", report["summary"]["attention"])
        self.assertEqual(self.by_name(report)["clean"]["status"], "applies")

    def test_a_network_failure_on_fetch_stays_unreachable(self):
        error = subprocess.CalledProcessError(128, ["git"], stderr="fatal: unable to access: Could not resolve host")
        with mock.patch.object(pd, "_git", side_effect=[subprocess.CompletedProcess([], 1), error]):
            with self.assertRaises(pd.Unreachable) as caught:
                pd.fetch_commit(self.root, "f" * 40, pd.Deadline(60))
        self.assertNotIsInstance(caught.exception, pd.MissingCommit)

    def test_all_clean_is_exit_zero_and_the_old_pin_is_not_attention(self):
        for name in ("broken", "merged", "mergeable", "half", "stuck"):
            for file in (self.mine / name).iterdir():
                file.unlink()
            (self.mine / name).rmdir()
        code, report, message = self.check()
        self.assertEqual(code, pd.EXIT_OK, message)
        self.assertEqual(report["summary"]["attention"], [])
        self.assertIn("apply to villa main " + self.main[:12], message)
        self.assertIn("on purpose: old", message)

    def test_manifest_hash_mismatch_needs_attention(self):
        path = self.mine / "clean/ok.patch"
        path.write_text(path.read_text() + "\n")
        _, report, _ = self.check()
        self.assertIs(self.by_name(report)["clean"]["manifest_sha256_ok"], False)
        self.assertIn("clean", report["summary"]["attention"])

    def test_the_report_is_reused_until_villa_moves(self):
        code, first, _ = self.check()
        with mock.patch.object(pd, "check_all", side_effect=AssertionError("villa did not move")):
            again = self.check()
        self.assertEqual((again[0], again[1]["checked_utc"]), (code, first["checked_utc"]))
        moved = self.villa.commit({"a": edit(self.villa.files["a"], 1, "a line 1 moved")}, "main moves again")
        self.assertEqual(self.check()[1]["villa"]["commit"], moved)

    def test_an_edited_report_counts_as_none(self):
        self.check()
        good = json.loads((self.work / "report.json").read_text())
        for change in ({"summary": 5}, {"villa": []}, {"patches": [1]}, {"checked_utc": None}):
            (self.work / "report.json").write_text(json.dumps(dict(good, **change)))
            code, report, _ = self.check()
            self.assertEqual((code, report["summary"]), (pd.EXIT_ATTENTION, good["summary"]), change)
            with mock.patch.object(pd, "remote_main", side_effect=pd.Unreachable("offline")):
                self.assertEqual(self.check()[0], pd.EXIT_UNREACHABLE)

    def test_a_patch_without_hunks_that_fails_says_why(self):
        (self.mine / "mode").mkdir()
        (self.mine / "mode" / "mode.patch").write_text(
            "diff --git a/gone.txt b/moved.txt\nsimilarity index 100%\nrename from gone.txt\nrename to moved.txt\n")
        entry = self.by_name(self.check()[1])["mode"]
        self.assertEqual((entry["status"], entry["hunks"]), ("fails", []))
        self.assertIn("gone.txt", entry["detail"])

    def test_patch_edits_invalidate_the_cache(self):
        self.check()
        (self.mine / "old").joinpath("manifest.json").unlink()
        with mock.patch.object(pd, "check_all", wraps=pd.check_all) as rerun:
            self.check()
        rerun.assert_called_once()

    def test_offline_is_not_a_pass(self):
        missing = (self.root / "nowhere").as_uri()
        code, report, message = pd.run_check([self.mine], work=self.work, url=missing, budget=10)
        self.assertEqual((code, report), (pd.EXIT_UNREACHABLE, None))
        self.assertIn("ls-remote failed", message)

    def test_unreachable_keeps_the_last_report(self):
        self.check()
        with mock.patch.object(pd, "remote_main", side_effect=pd.Unreachable("offline")):
            code, report, message = self.check(force=True)
        self.assertEqual(code, pd.EXIT_UNREACHABLE)
        self.assertEqual(report["villa"]["commit"], self.main)
        self.assertIn("Last report", message)

    def test_time_budget_stops_the_check(self):
        code, report, message = self.check(budget=0.0)
        self.assertEqual((code, report), (pd.EXIT_UNREACHABLE, None))
        self.assertIn("time budget", message)

    def test_second_checker_backs_off(self):
        pd.own_folder(self.work)
        (self.work / "lock").write_text("")
        code, _, message = self.check()
        self.assertEqual(code, pd.EXIT_UNREACHABLE)
        self.assertIn("another patch drift check", message)

    def test_other_files_are_never_replaced_or_deleted(self):
        self.work.mkdir()
        (self.work / "report.md").write_text("mine")
        with self.assertRaisesRegex(FileExistsError, "holds files kit patchdrift did not write"):
            self.check()
        self.assertEqual([p.name for p in self.work.iterdir()], ["report.md"])
        self.assertEqual((self.work / "report.md").read_text(), "mine")
        # in a work folder of its own, a clone and a leftover it did not make stay too
        own = pd.own_folder(self.root / "own")
        for name in ("villa", "villa.partial"):
            (own / name).mkdir()
            (own / name / "keep.txt").write_text("mine")
        with self.assertRaisesRegex(ValueError, "is not a kit patchdrift cache"):
            pd.run_check([self.mine], work=own, url=self.villa.url)
        shutil.rmtree(own / "villa")
        self.assertEqual(pd.run_check([self.mine], work=own, url=self.villa.url)[0], pd.EXIT_ATTENTION)
        self.assertEqual((own / "villa.partial" / "keep.txt").read_text(), "mine")

    def test_files_and_folders_as_paths_and_their_names(self):
        folder = self.root / "flat"
        folder.mkdir()
        for name in ("0001-a.patch", "0002-b.diff", "notes.txt"):
            (folder / name).write_text((self.mine / "clean/ok.patch").read_text())
        self.assertEqual([s["name"] for s in pd.discover([folder])], ["flat/0001-a", "flat/0002-b"])
        self.assertEqual([s["name"] for s in pd.discover([folder / "0001-a.patch", self.mine / "old", folder / "0001-a.patch"])],
                         ["flat", "old"])
        shutil.copytree(self.mine / "old", self.root / "elsewhere" / "old")
        with self.assertRaisesRegex(ValueError, "two patches would be named old"):
            pd.discover([self.mine, self.root / "elsewhere"])
        for text, words in (("[", "manifest.json is not JSON"), ("[]", "is not a JSON object")):
            (self.mine / "old" / "manifest.json").write_text(text)
            with self.assertRaisesRegex(ValueError, words):
                pd.discover([self.mine])

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pd.main([str(a) for a in args])
        return code, out.getvalue()

    def test_cli(self):
        more = ("--work", self.work, "--url", self.villa.url)
        code, out = self.cli(self.mine, *more)
        self.assertEqual(code, pd.EXIT_ATTENTION)
        self.assertIn("Report: " + str(self.work / "report.md"), out)
        code, out = self.cli(self.mine / "clean", *more, "--json")
        self.assertEqual((code, json.loads(out)["summary"]["counts"]), (pd.EXIT_OK, {"applies": 1}))
        (self.root / "empty").mkdir()                       # no patch is an error, not a pass
        for bad in ("empty", "absent"):
            code, out = self.cli(self.root / bad, *more, "--json")
            self.assertEqual((code, list(json.loads(out))), (pd.EXIT_ERROR, ["error"]))

    def test_split_patch_counts_hunk_lines(self):
        text = ("diff --git a/x.txt b/x.txt\nindex 1..2 100644\n--- a/x.txt\n+++ b/x.txt\n@@ -1,2 +1,2 @@\n a\n"
                "--- not a header\n+++ also not\n@@ -9 +9 @@\n-y\n+z\n\\ No newline at end of file\n"
                "--- /dev/null\n+++ b/new.txt\n@@ -0,0 +1 @@\n+n\n")
        files = pd.split_patch(text)
        self.assertEqual([f["path"] for f in files], ["x.txt", "new.txt"])
        self.assertEqual([len(f["hunks"]) for f in files], [2, 1])
        self.assertEqual(files[0]["hunks"][1][-1], "\\ No newline at end of file\n")


if __name__ == "__main__":
    unittest.main()
