"""kit.villawatch: test merges of open villa pull requests (PRs) into your branches, on small made-up git repositories.

The controls: a PR that changes only files the branch does not touch must be clean without a test merge; a PR that
changes the same file on other lines must merge clean; a conflict that the branch has with villa main must not be blamed
on a PR; and a known conflict must be flagged (and flagged again only when a head moves).
"""
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import villawatch as vw

ID = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]


def g(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *ID, *args], capture_output=True, text=True, check=True).stdout.strip()


def lines(n, **changed):
    return "".join(changed.get(f"l{i}", f"line {i}") + "\n" for i in range(1, n + 1))


def commit(repo, files, msg, parent=None, branch=None):
    """Commit FILES (name -> text) on top of PARENT (default HEAD) without moving any branch unless BRANCH."""
    if parent:
        g(repo, "checkout", "-q", "--detach", parent)
    for name, text in files.items():
        (Path(repo) / name).parent.mkdir(parents=True, exist_ok=True)
        (Path(repo) / name).write_text(text)
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", msg)
    sha = g(repo, "rev-parse", "HEAD")
    if branch:
        g(repo, "branch", "-f", branch, sha)
    return sha


@unittest.skipUnless(vw.git_supports_merge_tree(), "needs git 2.38 or newer")
class VillaWatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.up, self.villa, self.work = root / "up", root / "villa", root / "work"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.up)], check=True)
        self.base = commit(self.up, {"a.txt": lines(10), "b.txt": lines(5), "c.txt": lines(20)}, "base")
        self.pr(1, {"a.txt": lines(10, l1="pr one")})                 # conflicts with ours on a.txt line 1
        self.pr(2, {"b.txt": lines(5, l2="pr two")})                  # a file ours never touches
        self.pr(3, {"c.txt": lines(20, l20="pr three")})              # same file as ours, other lines
        g(self.up, "checkout", "-q", "main")
        subprocess.run(["git", "clone", "-q", str(self.up), str(self.villa)], check=True)
        g(self.villa, "checkout", "-q", "-b", "mine")
        self.ours = commit(self.villa, {"a.txt": lines(10, l1="ours"), "c.txt": lines(20, l1="ours")}, "ours")

    def tearDown(self):
        self.tmp.cleanup()

    def pr(self, n, files, parent=None, close=False):
        sha = commit(self.up, files, f"pr {n}", parent=parent or self.base)
        g(self.up, "update-ref", f"refs/pull/{n}/head", sha)
        g(self.up, "update-ref", f"refs/pull/{n}/merge", sha)
        return sha

    def watch(self, **kw):
        return vw.run_watch(self.villa, work=self.work, url=str(self.up), **kw)

    def test_flags_the_conflict_and_passes_the_controls(self):
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual(sorted(rep["branches"]), ["mine"])
        self.assertEqual([(c["pr"], c["branch"], c["files"], c["new"]) for c in rep["conflicts"]],
                         [(1, "mine", ["a.txt"], True)])
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["checked_prs"], [1, 2, 3])
        self.assertEqual((rep["counts"]["skipped_disjoint"], rep["counts"]["merged"]), (1, 2))   # PR 2 / PRs 1, 3
        self.assertEqual(rep["source"], "ls-remote")
        self.assertIn("| #1 ", (self.work / "report.md").read_text())

    def test_second_run_is_quiet_until_a_head_moves(self):
        self.watch()
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_OK)
        self.assertEqual(rep["fetched"], [])
        self.assertEqual([(c["pr"], c["new"]) for c in rep["conflicts"]], [(1, False)])
        self.pr(2, {"a.txt": lines(10, l1="pr two now"), "b.txt": lines(5, l2="pr two")})
        g(self.up, "checkout", "-q", "main")
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual(rep["fetched"], [2])
        self.assertEqual(sorted((c["pr"], c["new"]) for c in rep["conflicts"]), [(1, False), (2, True)])
        # our branch moves: the old conflict is a new pair again
        commit(self.villa, {"b.txt": lines(5, l5="ours too")}, "ours 2")    # HEAD is mine
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertTrue(all(c["new"] for c in rep["conflicts"]))

    def test_conflict_with_villa_main_is_not_blamed_on_a_pr(self):
        main2 = commit(self.up, {"a.txt": lines(10, l1="main moved")}, "main", parent="main", branch="main")
        g(self.up, "checkout", "-q", "main")
        self.pr(5, {"c.txt": lines(20, l20="pr five")}, parent=main2)
        code, rep = self.watch(only=[5])
        self.assertEqual(code, vw.EXIT_OK)
        self.assertEqual(rep["conflicts"], [])
        self.assertEqual(rep["counts"]["main_only"], 1)

    def test_vs_main_flags_our_branch_when_villa_main_moves_into_it(self):
        # control: before main moves, our branch merges cleanly into main and --vs-main reports nothing
        self.watch(vs_main=True)
        code, rep = self.watch(vs_main=True)
        self.assertEqual((code, rep["main_conflicts"]), (vw.EXIT_OK, []))
        self.assertIn("merges cleanly", (self.work / "report.md").read_text())
        commit(self.up, {"a.txt": lines(10, l1="main moved")}, "main", parent="main", branch="main")
        g(self.up, "checkout", "-q", "main")
        code, rep = self.watch(vs_main=True)
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual([(c["branch"], c["files"], c["new"]) for c in rep["main_conflicts"]],
                         [("mine", ["a.txt"], True)])
        code, rep = self.watch(vs_main=True)                  # reported once
        self.assertEqual(code, vw.EXIT_OK)
        self.assertEqual([c["new"] for c in rep["main_conflicts"]], [False])
        code, rep = self.watch()                              # without the flag the check does not run
        self.assertEqual(rep["main_conflicts"], [])

    def test_stale_pr_is_not_blamed_on_our_branch(self):
        # PR 8 was opened on the old main; main then changed c.txt line 10, which PR 8 also changes, so PR 8
        # conflicts with villa main itself, although its merge ref, made before, is still there. Our
        # branches on the new main must not be flagged for that: mine-y never changes c.txt, mine-z changes it on
        # line 1 only.
        self.pr(8, {"a.txt": lines(10, l5="pr eight"), "c.txt": lines(20, l10="pr eight")})
        main2 = commit(self.up, {"c.txt": lines(20, l10="main moved")}, "main", parent="main", branch="main")
        g(self.up, "checkout", "-q", "main")
        g(self.villa, "fetch", "-q", "origin", "main")
        commit(self.villa, {"a.txt": lines(10, l1="y")}, "y", parent=main2, branch="mine-y")
        commit(self.villa, {"c.txt": lines(20, l1="z", l10="main moved")}, "z", parent=main2, branch="mine-z")
        g(self.villa, "checkout", "-q", "mine")
        code, rep = self.watch(only=[8])
        self.assertEqual(rep["conflicts"], [])
        self.assertEqual(code, vw.EXIT_OK)
        self.assertEqual((rep["counts"]["main_only"], rep["counts"]["pr_vs_main"]), (0, 2))
        # once PR 8 is rebased on the new main and changes c.txt line 1, which mine and mine-z change too, it is
        # flagged for both; mine-y still is not
        self.pr(8, {"a.txt": lines(10, l5="pr eight"), "c.txt": lines(20, l1="pr eight", l10="main moved")},
                parent=main2)
        g(self.up, "checkout", "-q", "main")
        code, rep = self.watch(only=[8])
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual([(c["branch"], c["files"]) for c in rep["conflicts"]],
                         [("mine", ["c.txt"]), ("mine-z", ["c.txt"])])

    def test_only_mode_leaves_the_state_alone(self):
        code, rep = self.watch(only=[1, 99])
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual(rep["checked_prs"], [1])
        self.assertEqual(rep["missing"], [99])
        self.assertFalse((self.work / "state.json").exists())

    def test_max_new_waits_and_closed_prs_are_pruned(self):
        code, rep = self.watch(max_new=1)
        self.assertEqual(rep["fetched"], [3])          # newest first when the source has no dates
        self.assertEqual(rep["waiting"], [2, 1])
        self.assertEqual(code, vw.EXIT_OK)
        self.watch(max_new=0)
        g(self.up, "update-ref", "-d", "refs/pull/3/merge")   # PR 3 closed
        code, rep = self.watch()
        self.assertEqual(rep["checked_prs"], [1, 2])
        self.assertIsNone(vw.local_ref(self.villa, "refs/villawatch/pr/3"))
        self.assertNotIn("3", json.loads((self.work / "state.json").read_text())["prs"])

    def test_pr_without_merge_base_is_one_error_once(self):
        g(self.up, "checkout", "-q", "--orphan", "lonely")
        g(self.up, "rm", "-rqf", ".")
        lonely = commit(self.up, {"a.txt": "other history\n"}, "lonely")
        g(self.up, "update-ref", "refs/pull/7/head", lonely)
        g(self.up, "update-ref", "refs/pull/7/merge", lonely)
        g(self.up, "checkout", "-q", "-f", "main")
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertEqual([(e["pr"], e["branch"]) for e in rep["errors"]], [(7, None)])
        code, rep = self.watch()
        self.assertEqual(code, vw.EXIT_OK)
        self.assertFalse(rep["errors"][0]["new"])

    def test_a_shallow_clone_is_refused_before_any_fetch(self):
        shallow = Path(self.tmp.name) / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.up.as_uri(), str(shallow)], check=True)
        g(shallow, "branch", "mine")
        with mock.patch.object(vw, "list_open_prs", side_effect=AssertionError("villa was asked")), \
                self.assertRaisesRegex(ValueError, "git fetch --unshallow --filter=blob:none"):
            vw.run_watch(shallow, work=self.work, url=self.up.as_uri(), lister=vw.list_open_prs)
        self.assertEqual((g(shallow, "for-each-ref", "refs/villawatch/"), self.work.exists()), ("", False))

    def folders(self):
        """villa main gains a folder; a branch renames it and adds a file `tool`."""
        main2 = commit(self.up, {f"d/f{i}.txt": lines(9, l2=f"file {i}") for i in range(3)} | {"tool.txt": "t\n"}, "folder",
                       parent="main", branch="main")
        g(self.villa, "fetch", "-q", "origin", "main")
        g(self.villa, "checkout", "-q", "--detach", main2)
        g(self.villa, "mv", "d", "e")
        commit(self.villa, {"e/f0.txt": lines(9, l2="file 0", l8="mine"), "tool": "mine\n"}, "rename", branch="moved")
        return main2

    def test_conflicts_through_a_renamed_file_or_folder_are_found(self):
        main2 = self.folders()
        self.pr(11, {"d/f0.txt": lines(9, l2="file 0", l8="pr")}, parent=main2)       # the same line of the renamed file
        self.pr(12, {"d/new.txt": "new\n"}, parent=main2)                             # a file in the renamed folder
        self.pr(13, {"tool/a.txt": "new\n"}, parent=main2)                            # a folder where the branch has a file
        self.pr(14, {"b.txt": lines(5, l1="pr")}, parent=main2)                       # control: elsewhere
        self.pr(15, {"d/f1.txt": lines(9, l2="file 1", l8="pr")}, parent=main2)       # control: git follows the rename
        g(self.up, "checkout", "-q", "main")
        code, rep = self.watch(only=[11, 12, 13, 14, 15], patterns=["moved"])
        self.assertEqual({c["pr"]: c["files"] for c in rep["conflicts"]}, {11: ["e/f0.txt"], 12: ["e/new.txt"], 13: ["tool"]})
        self.assertEqual((code, rep["counts"]["skipped_disjoint"], rep["errors"]), (vw.EXIT_ATTENTION, 1, []))

    def test_a_file_villa_main_renamed_between_the_two_is_followed(self):
        old = commit(self.villa, {"b.txt": lines(5, l3="mine")}, "old", parent=self.base, branch="old")    # changes b.txt
        g(self.up, "checkout", "-q", "main")
        g(self.up, "mv", "b.txt", "renamed.txt")
        g(self.up, "commit", "-q", "-m", "main renames b.txt")
        self.pr(16, {"renamed.txt": lines(5, l3="pr")}, parent="main")
        g(self.up, "checkout", "-q", "main")
        _, rep = self.watch(only=[16], patterns=["old"])
        self.assertEqual([(c["branch_head"], c["files"]) for c in rep["conflicts"]], [(old, ["renamed.txt"])])

    def test_two_sides_that_merged_each_others_history(self):
        # the branch and each PR share two latest commits, one and two. PR 21 took back what two did, PR 22 what one
        # did, so from one of the two commits alone each looks like it changed nothing the branch did
        one = commit(self.up, {"a.txt": lines(10, l1="one")}, "one", parent=self.base)
        two = commit(self.up, {"b.txt": lines(5, l1="two")}, "two", parent=self.base)

        def merged(a, b):
            tree = commit(self.up, {"a.txt": lines(10, l1=a), "b.txt": lines(5, l1=b)}, "tree", parent=self.base) + "^{tree}"
            return g(self.up, "commit-tree", tree, "-p", one, "-p", two, "-m", "both")
        for name, sha in (("heads/crossed", merged("mine", "mine")), ("pull/21/head", merged("one", "line 1")),
                          ("pull/22/head", merged("line 1", "two"))):
            g(self.up, "update-ref", f"refs/{name}", sha)
            g(self.up, "update-ref", f"refs/{name.replace('head', 'merge')}", sha)
        g(self.up, "checkout", "-q", "main")
        g(self.villa, "fetch", "-q", "origin", "crossed:crossed")
        self.assertEqual(len(g(self.up, "merge-base", "--all", "crossed", "refs/pull/21/head").split()), 2)
        _, rep = self.watch(only=[21, 22], patterns=["crossed"])
        self.assertEqual({c["pr"]: c["files"] for c in rep["conflicts"]}, {21: ["b.txt"], 22: ["a.txt"]})

    def test_a_branch_of_another_history(self):
        g(self.villa, "checkout", "-q", "--orphan", "lonely")
        commit(self.villa, {"a.txt": "other history\n"}, "lonely")
        more = ("--villa", self.villa, "--url", self.up, "--pr", 2)
        self.watch()                                                       # reported once: no longer new
        self.assertEqual(self.cli(*more)[0], vw.EXIT_OK)
        code, out = self.cli(*more, "--strict")
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertNotIn("No conflicts", out)                              # a pair that failed is not a clean one
        code, out = self.cli(*more, "--branch", "lonely")                  # and alone, nothing is compared
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertIn("Nothing was compared.", out)
        self.assertNotIn("No conflicts", out)

    def test_a_ref_that_points_at_another_is_refused(self):
        for ref, target in (("refs/villawatch/main", "refs/heads/mine"), ("refs/villawatch/pr/3", "refs/heads/not-yet"),
                            ("refs/villawatch/other", "refs/heads/mine")):
            g(self.villa, "symbolic-ref", ref, target)
            with self.assertRaisesRegex(ValueError, f"{ref} in .* points at {target}"):
                self.watch()
            self.assertEqual(g(self.villa, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/mine",
                               "refs/heads/not-yet"), f"refs/heads/mine {self.ours}")
            g(self.villa, "symbolic-ref", "-d", ref)
        self.assertEqual(self.watch()[0], vw.EXIT_ATTENTION)               # control: PR 1 conflicts

    def test_a_run_that_checked_less_than_asked_is_not_a_pass(self):
        said = lambda: (self.work / "report.md").read_text()  # noqa: E731
        code, rep = self.watch(budget=0, only=[2, 3])                      # no time for any pair
        self.assertEqual((code, rep["counts"]["unfinished"], rep["conflicts"]), (vw.EXIT_UNREACHABLE, 2, []))
        self.assertIn("Not finished: 2 pairs", said())
        self.assertNotIn("No conflicts", said())
        for only in ([99], [2, 99]):                                       # not open; alone, and beside a clean one
            code, rep = self.watch(only=only)
            self.assertEqual((code, rep["missing"], rep["conflicts"]), (vw.EXIT_ATTENTION, [99], []))
            self.assertNotIn("No conflicts", said())
        code, _ = self.watch(lister=lambda url, source: ("none", {}))      # an empty list
        self.assertEqual(code, vw.EXIT_ATTENTION)
        self.assertIn("No pull request was checked.", said())
        code, _ = self.watch(only=[2])                                     # control
        self.assertEqual(code, vw.EXIT_OK)
        self.assertIn("No conflicts", said())

    def test_a_calling_hook_does_not_send_it_to_another_repository(self):
        other = Path(self.tmp.name) / "other"
        subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
        with mock.patch.dict(vw.os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}):
            code, rep = self.watch()
        self.assertEqual((code, [c["pr"] for c in rep["conflicts"]]), (vw.EXIT_ATTENTION, [1]))
        self.assertEqual(g(other, "for-each-ref"), "")
        self.assertIsNotNone(vw.local_ref(self.villa, "refs/villawatch/main"))

    def test_refs_of_closed_prs_go_whichever_run_made_them(self):
        self.watch(only=[3])                                               # leaves no state behind
        g(self.villa, "update-ref", "refs/villawatch/pr/\u00b2", self.ours)  # no PR number, though isdigit() says so
        vw.run_watch(self.villa, work=Path(self.tmp.name) / "work2", url=str(self.up))
        g(self.up, "update-ref", "-d", "refs/pull/3/merge")
        self.watch()
        self.assertEqual(g(self.villa, "for-each-ref", "--format=%(refname)", "refs/villawatch/").splitlines(),
                         ["refs/villawatch/main", "refs/villawatch/pr/1", "refs/villawatch/pr/2", "refs/villawatch/pr/\u00b2"])

    def test_names_that_are_not_plain(self):
        g(self.villa, "branch", "x|y", self.ours)
        base = commit(self.up, {"d\u00e9j\u00e0.txt": "one\n"}, "accents", parent="main", branch="main")
        g(self.villa, "fetch", "-q", "origin", "main")
        commit(self.villa, {"d\u00e9j\u00e0.txt": "mine\n"}, "mine", parent=base, branch="accents")
        self.pr(17, {"d\u00e9j\u00e0.txt": "pr\n"}, parent=base)
        g(self.up, "checkout", "-q", "main")
        _, rep = self.watch(patterns=["accents", "x|y"])
        self.assertEqual({(c["pr"], c["branch"]): c["files"] for c in rep["conflicts"]},
                         {(17, "accents"): ["d\u00e9j\u00e0.txt"], (1, "x|y"): ["a.txt"]})
        self.assertIn("| `x\\|y` |", (self.work / "report.md").read_text())

    def test_an_edited_state_file_counts_as_none(self):
        self.watch()
        for text in ("[1]", "{", '{"prs": [1]}', '{"prs": {"a": 1}, "reported": [], "reported_main": []}',
                     '{"prs": {}, "reported": 5, "reported_main": []}',
                     '{"prs": {"\u00b2": "x"}, "reported": [], "reported_main": []}'):
            (self.work / "state.json").write_text(text)
            code, rep = self.watch()
            self.assertEqual((code, [c["new"] for c in rep["conflicts"]]), (vw.EXIT_ATTENTION, [True]), text)

    def test_your_clone_is_left_as_it_was(self):
        (self.villa / "a.txt").write_text("not committed\n")
        (self.villa / "notes.txt").write_text("mine\n")
        g(self.villa, "config", "fetch.prune", "true")

        def state():
            refs = g(self.villa, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
            return ([r for r in refs if not r.startswith("refs/villawatch/")], g(self.villa, "status", "--porcelain"),
                    (self.villa / ".git" / "HEAD").read_text(), (self.villa / ".git" / "FETCH_HEAD").exists(),
                    (self.villa / "a.txt").read_text())
        before = state()
        self.watch(vs_main=True)
        g(self.up, "update-ref", "-d", "refs/pull/3/merge")
        self.watch(vs_main=True)
        self.assertEqual(state(), before)

    def test_a_used_work_folder_is_refused(self):
        self.work.mkdir()
        for name in ("report.md", "state.json"):
            (self.work / name).write_text("mine")
        with self.assertRaisesRegex(FileExistsError, "holds files kit villawatch did not write"):
            self.watch()
        self.assertEqual({p.name: p.read_text() for p in self.work.iterdir()}, {"report.md": "mine", "state.json": "mine"})
        self.assertEqual(g(self.villa, "for-each-ref", "refs/villawatch/"), "")

    def test_which_branches(self):
        g(self.villa, "branch", "other", self.ours)
        self.assertEqual(sorted(vw.our_branches(self.villa)), ["mine", "other"])              # not main
        self.assertEqual(sorted(vw.our_branches(self.villa, ["mi*"])), ["mine"])
        with self.assertRaisesRegex(ValueError, "no local branch of .* matches nope"):          # not "no conflicts"
            self.watch(patterns=["nope"])

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = vw.main(["--work", str(self.work), *map(str, args)])
        return code, out.getvalue()

    def test_cli(self):
        here = ("--villa", self.villa, "--url", self.up)
        code, out = self.cli(*here, "--json")
        self.assertEqual((code, [c["pr"] for c in json.loads(out)["conflicts"]]), (vw.EXIT_ATTENTION, [1]))
        code, out = self.cli(*here)
        self.assertEqual(code, vw.EXIT_OK)                       # known by now
        self.assertIn("| #1 ", out)
        self.assertEqual(self.cli(*here, "--strict")[0], vw.EXIT_ATTENTION)
        self.assertEqual(self.cli("--villa", self.villa, "--url", Path(self.tmp.name) / "missing")[0], vw.EXIT_UNREACHABLE)
        code, out = self.cli(*here, "--branch", "nope", "--json")
        self.assertEqual((code, list(json.loads(out))), (vw.EXIT_ERROR, ["error"]))
        # a clone named by hand is the only one tried, so a typing error never lands in another clone
        with mock.patch.dict(vw.os.environ, {"VILLA_DIR": str(self.villa)}):
            self.assertEqual(vw.villa_dir(), self.villa)
            self.assertIsNone(vw.villa_dir(Path(self.tmp.name) / "typo"))
            self.assertEqual(self.cli("--villa", Path(self.tmp.name) / "typo")[0], vw.EXIT_UNREACHABLE)


class ListingTest(unittest.TestCase):
    def test_default_reads_villa_over_git_only(self):
        asked = []

        def api():
            asked.append("api")
            return {6: {"head": "b" * 40}}
        src, prs = vw.list_open_prs(vw.VILLA_URL, api=api, ls_remote=lambda url: {5: {"head": "a" * 40}})
        self.assertEqual((src, list(prs), asked), ("ls-remote", [5], []))
        with self.assertRaises(ValueError):
            vw.list_open_prs(vw.VILLA_URL, source="web")

    def test_api_source_falls_back_to_git(self):
        def refused():
            raise OSError("HTTP Error 403: Forbidden")
        src, prs = vw.list_open_prs(vw.VILLA_URL, source="api", api=refused,
                                    ls_remote=lambda url: {5: {"head": "a" * 40}})
        self.assertTrue(src.startswith("ls-remote (OSError"))
        self.assertEqual(list(prs), [5])
        src, prs = vw.list_open_prs(vw.VILLA_URL, source="api", api=lambda: {6: {"head": "b" * 40}}, ls_remote=None)
        self.assertEqual((src, list(prs)), ("api", [6]))

    def test_git_calls_to_villa_are_anonymous(self):
        seen = []

        def fake_run(cmd, **kw):
            seen.append((cmd, kw.get("env") or {}))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(vw.subprocess, "run", side_effect=fake_run):
            vw.prs_from_ls_remote(vw.VILLA_URL)
            vw.fetch("/nowhere", vw.VILLA_URL, ["+refs/heads/main:refs/villawatch/main"], timeout=5)
            vw.test_merge("/nowhere", "a" * 40, "b" * 40)
        self.assertEqual(len(seen), 3)
        self.assertIn("--no-recurse-submodules", seen[1][0])
        for cmd, env in seen:
            self.assertIn("credential.helper=", cmd)
            self.assertEqual(env.get("GIT_TERMINAL_PROMPT"), "0")

    def test_api_pages(self):
        pages = {1: [{"number": i, "head": {"sha": f"{i:040d}"}, "title": "t", "updated_at": "u"} for i in range(100)],
                 2: [{"number": 100, "head": {"sha": "f" * 40}, "draft": True}]}
        prs = vw.prs_from_api(fetch_json=lambda url, timeout: pages[int(url.rsplit("=", 1)[1])])
        self.assertEqual(len(prs), 101)
        self.assertTrue(prs[100]["draft"])


if __name__ == "__main__":
    unittest.main()
