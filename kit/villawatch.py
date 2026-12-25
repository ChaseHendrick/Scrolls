"""Villa pull request watcher: does an open villa pull request conflict with one of your branches?

`python -m kit villawatch --villa CLONE` lists villa's open pull requests over anonymous git (`git ls-remote` of villa's
`refs/pull/*`, where a pull request with a `merge` ref counts as open), fetches every new or updated head and villa
main into the ref namespace `refs/villawatch/` of your villa clone, and test-merges each one into each of your
branches with `git merge-tree --write-tree`: no worktree, no checkout, and no branch moves.

A conflict counts unless the same file already conflicts between one of the two and villa main: a conflict your branch
already has with villa main is not blamed on the pull request (PR), and a stale PR is not blamed on your branch; it is
tested again when its head moves. A pair is clean without a test merge when, since the one commit the two share, they
changed no file in common, neither made a folder where the other has a file, and neither changed anything in a folder
the other moved away. "New or updated" is a PR whose head is not the one this tool fetched last time; up to --max-new
of them are fetched per run (newest first), the rest wait for the next run. Every run tests all fetched open PRs
against all branches again, so a branch that moved is checked too; a conflict is new when its (PR head, branch head)
pair was not reported by the previous run.

With --vs-main it also test-merges each branch into villa main itself and reports the ones that no longer merge
cleanly. Such a conflict is new when its (branch head, files) were not reported by the previous run.

Your branches: the clone's local branches that match --branch, or all but main and master. The clone: --villa, else
VILLA_DIR, else ~/villa.

Writes: refs under `refs/villawatch/` in the clone (those of closed PRs are deleted again), the objects those fetches
bring and the loose objects the test merges make, and in the work folder `report.json`, `report.md` and `state.json`;
the folder must be new, empty or one this tool made before. It only reads villa: no push, no post, no token, no
credential helper. A shallow clone is refused, because a fetch into it can bring in villa's whole history. A PR or
branch that shares no commit with villa main is one error row, not one per pair. Exit codes: 0 nothing new, 3 a new
conflict or error (with --strict, any conflict or error), or nothing that was asked for could be checked, 75 the time ran out,
villa or a clone of it is not reachable here, or git is older than 2.38, 1 an error.
"""
import argparse
import datetime as dt
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.request

from .patchdrift import LOCAL_GIT_VARIABLES

VILLA_URL = "https://github.com/ScrollPrize/villa.git"
API_URL = "https://api.github.com/repos/ScrollPrize/villa/pulls?state=open&per_page=100&page={page}"
NS = "refs/villawatch"
WORK = Path("work/villawatch")
OWNED = ".kit-villawatch"       # in a work folder this tool made; it writes in no other used folder
NOT_YOURS = ("main", "master")  # local branches left out when no --branch is given
MAX_NEW = 40
API_PAGES = 5
BUDGET_S = 240.0
EXIT_OK, EXIT_ERROR, EXIT_ATTENTION, EXIT_UNREACHABLE = 0, 1, 3, 75
PULL_REF = re.compile(r"^([0-9a-f]{40})\trefs/pull/(\d+)/(head|merge)$")
SOURCES = ("git", "api")
# Anonymous git: no credential helper and no prompt, which would hang a scheduled run; no cleanup of your clone either
ANON = ("-c", "credential.helper=", "-c", "core.askPass=", "-c", "gc.auto=0", "-c", "maintenance.auto=false")


class Unreachable(Exception):
    """Villa, the villa clone or a new enough git is not available here; the caller fails soft."""


def clean_env(env=None):
    """The environment without the variables that point git at another repository, which a git hook sets."""
    return {k: v for k, v in (os.environ if env is None else env).items()
            if k not in LOCAL_GIT_VARIABLES and not k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}


def anon_env(env=None):
    """The environment for git calls that reach villa: never prompt, never ask a credential manager."""
    return dict(clean_env(env), GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")


def git(repo, *args, timeout=60, check=True, env=None):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, encoding="utf-8", errors="replace",
                       timeout=timeout, env=clean_env(env))
    if check and r.returncode:
        raise subprocess.CalledProcessError(r.returncode, ["git", *args], r.stdout, r.stderr)
    return r


def villa_dir(given=None, env=None):
    """The local villa clone to work in, or None. A clone you name is the only one tried."""
    env = os.environ if env is None else env
    for cand in ([given] if given else [env.get("VILLA_DIR"), os.path.expanduser("~/villa")]):
        if cand and (Path(cand) / ".git").exists():
            return Path(cand)
    return None


def own_folder(work):
    """Make the work folder, or take an empty one or one this tool made before; anything else raises
    FileExistsError and is left alone."""
    work = Path(work)
    if work.exists() and not (work / OWNED).is_file() and (not work.is_dir() or any(work.iterdir())):
        raise FileExistsError(f"{work} holds files kit villawatch did not write; name a new or empty folder with --work")
    work.mkdir(parents=True, exist_ok=True)
    (work / OWNED).touch()
    return work


def git_supports_merge_tree():
    out = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout
    m = re.search(r"(\d+)\.(\d+)", out)
    return bool(m) and (int(m.group(1)), int(m.group(2))) >= (2, 38)


def _fetch_json(url, timeout):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "kit-villawatch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def prs_from_api(fetch_json=_fetch_json, timeout=20):
    """{number: {head, title, updated, draft}} from GitHub's REST API (no token)."""
    out = {}
    for page in range(1, API_PAGES + 1):
        batch = fetch_json(API_URL.format(page=page), timeout)
        for p in batch:
            out[int(p["number"])] = {"head": p["head"]["sha"], "title": p.get("title", ""),
                                     "updated": p.get("updated_at", ""), "draft": bool(p.get("draft"))}
        if len(batch) < 100:
            break
    return out


def prs_from_ls_remote(url, timeout=60):
    """{number: {head, ...}} for PRs with a merge ref (GitHub keeps one for open PRs that merge into their base)."""
    r = subprocess.run(["git", *ANON, "ls-remote", url, "refs/pull/*"], capture_output=True, text=True,
                       timeout=timeout, env=anon_env())
    if r.returncode:
        raise Unreachable(f"git ls-remote {url}: {r.stderr.strip()[:200]}")
    heads, merges = {}, set()
    for line in r.stdout.splitlines():
        m = PULL_REF.match(line)
        if m:
            if m.group(3) == "head":
                heads[int(m.group(2))] = m.group(1)
            else:
                merges.add(int(m.group(2)))
    return {n: {"head": heads[n], "title": "", "updated": "", "draft": False} for n in merges if n in heads}


def list_open_prs(url, source="git", api=prs_from_api, ls_remote=prs_from_ls_remote):
    """(source, prs). By default anonymous git, `git ls-remote` (approximate: a PR that conflicts with its base has
    no merge ref and is missed). With source "api", GitHub's API first for villa's URL, falling back to git when it is
    refused."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {', '.join(SOURCES)}, not {source!r}")
    if source == "git":
        return "ls-remote", ls_remote(url)
    if url == VILLA_URL:
        try:
            return "api", api()
        except Exception as error:      # refused, rate limited or offline: fall back to git
            note = f"{type(error).__name__}: {str(error)[:120]}"
    else:
        note = "not villa's GitHub URL"
    return "ls-remote (" + note + ")", ls_remote(url)


def our_branches(villa, patterns=None):
    """The clone's local branches that match a glob pattern, or all but main and master: name -> commit."""
    out = git(villa, "for-each-ref", "--format=%(refname:lstrip=2) %(objectname)", "refs/heads/").stdout
    found = dict(line.rsplit(" ", 1) for line in out.splitlines())
    return {name: sha for name, sha in found.items()
            if (any(fnmatch.fnmatchcase(name, p) for p in patterns) if patterns else name not in NOT_YOURS)}


def local_ref(villa, ref):
    r = git(villa, "rev-parse", "-q", "--verify", ref + "^{commit}", check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def fetch(villa, url, refspecs, timeout):
    if not refspecs:
        return
    r = git(villa, *ANON, "fetch", "-q", "--no-tags", "--no-prune", "--no-recurse-submodules",
            "--no-write-fetch-head", url, *refspecs, timeout=timeout, check=False, env=anon_env())
    if r.returncode:
        raise Unreachable(f"git fetch: {r.stderr.strip()[:300]}")


def merge_bases(villa, a, b):
    """The latest commits both a and b come from: usually one, several when they merged each other's history, or none."""
    return git(villa, "merge-base", "--all", a, b, check=False).stdout.split()


def _above(path):
    """The folders a path lies in, without the top one."""
    parts = path.split("/")
    return {"/".join(parts[:i]) for i in range(1, len(parts))}


def changes(villa, base, tip):
    """(files, folders) from commit BASE to TIP: every path added, changed or deleted, a renamed file under both names,
    and every folder that is gone, which git takes for renamed when its files are found elsewhere."""
    out = git(villa, "diff", "--name-status", "--no-renames", "-z", base, tip).stdout.split("\0")
    rows = list(zip(out[0::2], out[1::2]))
    gone = {d for status, path in rows if status == "D" for d in _above(path)}
    if gone:
        gone -= set(git(villa, "ls-tree", "-r", "-d", "--name-only", "-z", tip).stdout.split("\0"))
    return {path for _, path in rows}, gone


def may_conflict(a, b):
    """False when two sides, as changes() gives them from the commit they share, cannot conflict: no path in common, no
    file of one where the other has a folder, and nothing of one in a folder the other moved away."""
    (files_a, gone_a), (files_b, gone_b) = a, b
    above_a, above_b = (set().union(*map(_above, files)) for files in (files_a, files_b))
    return bool(files_a & files_b or files_a & above_b or files_b & above_a or gone_a & above_b or gone_b & above_a)


def test_merge(villa, ours, theirs):
    """('clean'|'conflict'|'error', files or message) from git merge-tree --write-tree."""
    # a blobless clone fetches the blobs it needs from villa here, so the call is anonymous too
    r = git(villa, *ANON, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs, check=False,
            env=anon_env())
    if r.returncode == 0:
        return "clean", []
    if r.returncode == 1:
        # a file whose name the other side uses for a folder is called NAME~COMMIT there
        labels = tuple("~" + side.replace("/", "_") for side in (ours, theirs))
        names = [f for f in r.stdout.split("\0")[1:] if f.strip()]
        for label in labels:
            names = [f.split(label)[0] for f in names]
        return "conflict", sorted(set(names))
    return "error", (r.stderr.strip() or r.stdout.strip())[:300]


def check_pairs(villa, prs, branches, main_ref, deadline=None):
    """Test-merge every PR (number -> head sha) into every branch (name -> sha). Returns (rows, counts): one row
    per conflict, and one error row per PR or branch with no merge base with villa main here (once, not per pair)
    or per failed test merge."""
    pr_base = {n: merge_bases(villa, main_ref, sha) for n, sha in prs.items()}
    br_base = {b: merge_bases(villa, main_ref, sha) for b, sha in branches.items()}
    found = [{"status": "error", "pr": n, "pr_head": prs[n], "branch": None, "branch_head": None,
              "message": "shares no commit with villa main"} for n in sorted(prs, reverse=True) if not pr_base[n]]
    found += [{"status": "error", "pr": None, "pr_head": None, "branch": b, "branch_head": branches[b],
               "message": "shares no commit with villa main"} for b in sorted(branches) if not br_base[b]]
    counts = {"pairs": 0, "skipped_disjoint": 0, "merged": 0, "main_only": 0, "pr_vs_main": 0, "unfinished": 0,
              "no_base": 0}
    sides, with_main = {}, {}    # (base, tip) -> changes(); tip -> files it conflicts in with villa main itself

    def side(base, tip):
        if (base, tip) not in sides:
            sides[base, tip] = changes(villa, base, tip)
        return sides[base, tip]

    def main_files(tip):
        if tip not in with_main:
            status, detail = test_merge(villa, main_ref, tip)
            with_main[tip] = set(detail) if status == "conflict" else set()
        return with_main[tip]

    for n in sorted(prs, reverse=True):
        for b in sorted(branches):
            counts["pairs"] += 1
            if not pr_base[n] or not br_base[b]:
                counts["no_base"] += 1
                continue
            if deadline is not None and time.monotonic() > deadline:
                counts["unfinished"] += 1
                continue
            bases = merge_bases(villa, branches[b], prs[n])     # with several, git merges those first: always test
            if len(bases) == 1 and not may_conflict(side(bases[0], branches[b]), side(bases[0], prs[n])):
                counts["skipped_disjoint"] += 1
                continue
            counts["merged"] += 1
            status, detail = test_merge(villa, branches[b], prs[n])
            if status == "clean":
                continue
            row = {"pr": n, "pr_head": prs[n], "branch": b, "branch_head": branches[b]}
            if status == "error":
                found.append(dict(row, status="error", message=detail))
                continue
            files = set(detail) - main_files(branches[b])
            if not files:
                counts["main_only"] += 1     # the branch conflicts with villa main there: it must be rebased first
                continue
            files -= main_files(prs[n])
            if not files:
                counts["pr_vs_main"] += 1    # the PR conflicts with villa main there: it must be rebased first
                continue
            found.append(dict(row, status="conflict", files=sorted(files)))
    return found, counts


def check_main(villa, branches, main_ref):
    """The branches that no longer merge cleanly into villa main: one row per branch, with the conflicting files.
    A maintainer sees this as "This branch has conflicts" on your own open PR after villa main moves."""
    rows = []
    for b in sorted(branches):
        status, detail = test_merge(villa, main_ref, branches[b])
        if status == "conflict":
            rows.append({"status": "main", "branch": b, "branch_head": branches[b], "files": sorted(detail)})
        elif status == "error":
            rows.append({"status": "main-error", "branch": b, "branch_head": branches[b], "message": detail})
    return rows


def main_key(row):
    return "|".join([row["status"], row["branch_head"]] + list(row.get("files") or []))


def row_key(row):
    return "|".join(str(row.get(k)) for k in ("status", "pr_head", "branch_head"))


def _is_number(text):
    return text.isascii() and text.isdigit()        # int() refuses some digits that isdigit() takes


def refuse_symbolic_refs(villa, refs):
    """ValueError when a ref under refs/villawatch/, or one of REFS, points at another ref: a fetch would write that
    one, such as a branch. A pointer to a ref that does not exist is only found by asking for it."""
    listed = git(villa, "for-each-ref", "--format=%(refname) %(symref)", NS + "/").stdout.splitlines()
    for ref in [line.split()[0] for line in listed if len(line.split()) == 2] + list(refs):
        target = git(villa, "symbolic-ref", "-q", ref, check=False).stdout.strip()
        if target:
            raise ValueError(f"{ref} in {villa} points at {target}, so a fetch would write there; remove it with "
                             f"git symbolic-ref -d {ref}")


def load_state(work):
    """What the previous run left in state.json; {} when there is none, or somebody edited it into something else."""
    try:
        state = json.loads((work / "state.json").read_text())
        ok = (all(_is_number(n) for n in state["prs"]) and isinstance(state["prs"], dict)
              and all(isinstance(k, str) for key in ("reported", "reported_main") for k in state[key]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    return state if ok else {}


def run_watch(villa, work=WORK, url=VILLA_URL, patterns=None, only=None, max_new=MAX_NEW,
              budget=BUDGET_S, lister=list_open_prs, now=None, source="git", vs_main=False):
    """One watch run. Returns (exit code, report dict)."""
    start = time.monotonic()
    now = now or dt.datetime.now(dt.timezone.utc)
    if not git_supports_merge_tree():
        raise Unreachable("git 2.38 or newer is needed for git merge-tree --write-tree")
    branches = our_branches(villa, patterns)
    if not branches:
        raise ValueError(f"no local branch of {villa} " + ("matches " + ", ".join(patterns) if patterns else
                                                           "besides main; name one with --branch"))
    if git(villa, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        raise ValueError(f"{villa} is a shallow clone, and a fetch into it can bring in villa's whole history; run "
                         "git fetch --unshallow --filter=blob:none in it first")
    work = own_folder(work)
    state = load_state(work)
    source, open_prs = lister(url, source=source)
    every = set(open_prs)
    if only:
        missing = [n for n in only if n not in open_prs]
        open_prs = {n: open_prs[n] for n in only if n in open_prs}
    else:
        missing = []
    seen = {int(k): v for k, v in state.get("prs", {}).items()}

    def fresh(n):
        return seen.get(n) != open_prs[n]["head"] or local_ref(villa, f"{NS}/pr/{n}") != open_prs[n]["head"]

    order = sorted(open_prs, key=lambda n: (open_prs[n]["updated"], n), reverse=True)
    new = [n for n in order if fresh(n)]
    take = new if (only or max_new <= 0) else new[:max_new]
    refuse_symbolic_refs(villa, [f"{NS}/main"] + [f"{NS}/pr/{n}" for n in take])
    fetch(villa, url, [f"+refs/heads/main:{NS}/main"] + [f"+refs/pull/{n}/head:{NS}/pr/{n}" for n in take],
          timeout=max(30.0, budget * 0.6))
    main_sha = local_ref(villa, f"{NS}/main")
    for n in take:
        seen[n] = open_prs[n]["head"]
    # PRs that closed: forget them and drop their refs, also those of a --pr run or of another work folder
    for ref in git(villa, "for-each-ref", "--format=%(refname)", f"{NS}/pr/").stdout.split():
        n = ref[len(f"{NS}/pr/"):]
        if _is_number(n) and int(n) not in every:
            git(villa, "update-ref", "--no-deref", "-d", ref, check=False)
    seen = {n: head for n, head in seen.items() if n in every}
    checkable = {n: open_prs[n]["head"] for n in open_prs if local_ref(villa, f"{NS}/pr/{n}") == open_prs[n]["head"]}
    waiting = [n for n in order if n not in checkable]      # past --max-new, or its head moved since it was listed
    found, counts = check_pairs(villa, checkable, branches, f"{NS}/main", deadline=start + budget)
    before = set(state.get("reported", []))
    for c in found:
        c["new"] = row_key(c) not in before
        c["title"] = open_prs[c["pr"]]["title"] if c["pr"] is not None else ""
    behind = check_main(villa, branches, f"{NS}/main") if vs_main else []
    seen_main = set(state.get("reported_main", []))
    for c in behind:
        c["new"] = main_key(c) not in seen_main
    report = {"tool": "kit villawatch", "checked_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "url": url,
              "source": source, "villa_main": main_sha, "villa_clone": str(villa), "patterns": list(patterns or []),
              "open_prs": len(open_prs), "fetched": take, "waiting": waiting, "missing": missing,
              "checked_prs": sorted(checkable),
              "branches": branches, "counts": counts,
              "conflicts": [c for c in found if c["status"] == "conflict"],
              "errors": [c for c in found if c["status"] == "error"],
              "vs_main": vs_main, "main_conflicts": behind,
              "seconds": round(time.monotonic() - start, 1)}
    if not only:
        state_out = {"version": 1, "checked_at": report["checked_at"], "villa_main": main_sha,
                     "prs": {str(n): h for n, h in sorted(seen.items())}, "branches": branches,
                     "conflicts": report["conflicts"], "reported": sorted(row_key(c) for c in found),
                     "reported_main": sorted(main_key(c) for c in behind) if vs_main
                     else state.get("reported_main", [])}
        (work / "state.json").write_text(json.dumps(state_out, indent=1) + "\n")
    (work / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    (work / "report.md").write_text(markdown(report))
    if any(c["new"] for c in found + behind) or missing or counts["no_base"] == counts["pairs"]:
        return EXIT_ATTENTION, report       # also when not one pair could be compared
    return EXIT_UNREACHABLE if counts["unfinished"] else EXIT_OK, report


def _cell(text):
    """Text for a table cell: a | or a line break in a title or a branch name must not end the cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


def markdown(report):
    c = report["counts"]
    lines = [f"# Villa PR watch {report['checked_at']}", "",
             f"Villa main `{(report['villa_main'] or '?')[:10]}`; {report['open_prs']} open PRs ({report['source']}); "
             f"{len(report['checked_prs'])} checked against {len(report['branches'])} branches "
             f"({c['pairs']} pairs: {c['skipped_disjoint']} that cannot conflict, {c['merged']} test merges, "
             f"{c['main_only']} where the branch conflicts with villa main itself, {c['pr_vs_main']} where the PR "
             f"does, {c['no_base']} without a shared commit, "
             f"{c['unfinished']} past the time budget). "
             f"{len(report['waiting'])} new or updated PRs wait for the next run.", ""]
    if report["conflicts"]:
        lines += ["| PR | Title | Branch | Files | New |", "| --- | --- | --- | --- | --- |"]
        for x in report["conflicts"]:
            lines.append(f"| #{x['pr']} `{x['pr_head'][:9]}` | {_cell(x['title'] or '')} | `{_cell(x['branch'])}` | "
                         f"{', '.join('`' + _cell(f) + '`' for f in x['files'])} | {'yes' if x['new'] else 'no'} |")
    elif not report["checked_prs"]:
        lines.append("No pull request was checked.")
    elif c["no_base"] == c["pairs"]:
        lines.append("Nothing was compared.")
    elif not c["unfinished"] and not report["missing"] and not report["errors"]:
        lines.append("No conflicts with your branches in the pull requests checked.")
    if c["unfinished"]:
        lines.append(f"Not finished: {c['unfinished']} pairs were not tested. Raise --timeout.")
    for x in report["errors"]:
        what = (f"#{x['pr']} into `{x['branch']}`" if x["pr"] and x["branch"] else
                f"#{x['pr']}" if x["pr"] else f"branch `{x['branch']}`")
        lines.append(f"- error{' (new)' if x['new'] else ''}: {what}: {x['message']}")
    if report["missing"]:
        lines.append(f"- not open: {', '.join('#' + str(n) for n in report['missing'])}")
    if report.get("vs_main"):
        lines += ["", "## Your branches against villa main"]
        rows = report.get("main_conflicts") or []
        for x in rows:
            what = (", ".join("`" + f + "`" for f in x["files"]) if x["status"] == "main" else
                    "test merge failed: " + x.get("message", ""))
            lines.append(f"- `{x['branch']}` `{x['branch_head'][:9]}`{' (new)' if x['new'] else ''}: {what}")
        if not rows:
            lines.append(f"Every branch merges cleanly into villa main `{(report['villa_main'] or '?')[:10]}`.")
    return "\n".join(lines) + "\n"


def add_arguments(p):
    p.add_argument("--villa", metavar="CLONE", help="your local villa clone (default: VILLA_DIR, else ~/villa)")
    p.add_argument("--branch", action="append", dest="patterns", metavar="PATTERN",
                   help="your branches to test, as a glob pattern over the clone's local branches; repeatable "
                        "(default: all but main and master)")
    p.add_argument("--pr", action="append", type=int, metavar="N",
                   help="check only these open pull requests; repeatable; what counts as new does not change")
    p.add_argument("--max-new", type=int, default=MAX_NEW, help="new or updated pull requests fetched per run, newest "
                                                                "first (0: all; default %(default)s)")
    p.add_argument("--work", type=Path, default=WORK, help="report folder: new, empty, or from an earlier run "
                                                           "(default %(default)s)")
    p.add_argument("--timeout", type=float, default=BUDGET_S, help="time budget in seconds (default %(default)s)")
    p.add_argument("--strict", action="store_true", help="exit 3 on any conflict or error, not only new ones")
    p.add_argument("--vs-main", action="store_true", help="also test-merge each of your branches into villa main")
    p.add_argument("--source", choices=SOURCES, default="git",
                   help="where the list of open pull requests comes from: git (anonymous, the default) or api "
                        "(GitHub's API without a token, which also gives titles; falls back to git)")
    p.add_argument("--url", default=VILLA_URL, help="the repository to watch (default %(default)s)")
    p.add_argument("--json", action="store_true", help="print the JSON report, or {\"error\": ...} when there is none")


def run(args):
    def stop(code, message):
        print(json.dumps({"error": message}) if args.json else message)
        return code

    villa = villa_dir(args.villa)
    if villa is None:
        return stop(EXIT_UNREACHABLE, f"kit villawatch: no villa clone at {args.villa or 'VILLA_DIR or ~/villa'}; "
                                      "name yours with --villa")
    try:
        code, report = run_watch(villa, work=args.work, url=args.url, patterns=args.patterns, only=args.pr,
                                 max_new=args.max_new, budget=args.timeout, source=args.source, vs_main=args.vs_main)
    except (Unreachable, subprocess.TimeoutExpired) as error:
        return stop(EXIT_UNREACHABLE, f"kit villawatch: villa not reachable here: {str(error)[:300]}")
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        return stop(EXIT_ERROR, f"kit villawatch failed: {type(error).__name__}: {str(error)[:300]}")
    if args.strict and (report["conflicts"] or report["main_conflicts"] or report["errors"]):
        code = EXIT_ATTENTION
    print(json.dumps(report, indent=1) if args.json else markdown(report).rstrip("\n"))
    return code


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit villawatch", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
