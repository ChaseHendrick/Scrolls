"""Patch drift: do your villa patches still apply to villa's main branch?

`python -m kit patchdrift PATH ...` reads villa's latest main commit with `git ls-remote`, keeps a
shallow, blobless, sparse clone of villa in the work folder, and checks every `.patch` and `.diff`
file under the paths you give against that commit with `git apply --check`. Each patch is reported as:

- applies: applies as it is;
- applies-offset: applies, with some hunks found a few lines away (listed);
- upstream: the patch applies in reverse, so villa main already contains the change;
- partly-upstream: some hunks are already in villa and the others still apply;
- applies-3way: plain apply fails, a three-way merge from the pinned base commit is clean;
- fails: the failing hunks are listed, with three-way conflicts when a base commit is pinned;
- blocked: a patch it must follow (manifest `applies_after`) does not apply;
- error: the patch could not be read or checked.

A `manifest.json` beside a patch is optional. It can hold `villa_base` (the 40-digit commit the patch
was made on), `applies_after` (names of patches that go first), `patch_sha256`, and
`tracks_main: false` with `tracks_main_reason` for a patch kept on an older villa on purpose.

The report goes to `report.json` and `report.md` in the work folder (default `work/patchdrift`), with
villa's commit and date. A rerun with the same patches and an unchanged villa reuses it.

It only reads villa (public) and writes in the work folder, which must be new, empty or one it made
before, and while it runs in a temporary folder of its own: no push, no post, no token, and your
patches and clones are never changed.
Exit codes: 0 every patch applies, 3 something needs attention, 75 villa could not be reached
(or another check is running), 1 an error, such as no patch found.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

VILLA_URL = "https://github.com/ScrollPrize/villa.git"
BRANCH = "main"
TOOL_VERSION = 1
SUFFIXES = (".patch", ".diff")
WORK = Path("work/patchdrift")
OWNED = ".kit-patchdrift"           # in a work folder this tool made; it writes in no other used folder
MARKER = "kit-patchdrift-cache"     # in the .git folder of its villa clone; it replaces no other folder
OK_STATUSES = ("applies", "applies-offset")
ATTENTION_STATUSES = ("fails", "blocked", "upstream", "partly-upstream", "applies-3way", "error")
BUDGET_S = 240.0
LOCK_STALE_S = 900
EXIT_OK, EXIT_ERROR, EXIT_ATTENTION, EXIT_UNREACHABLE = 0, 1, 3, 75
SHA = re.compile(r"[0-9a-f]{40}")
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
OFFSET = re.compile(r"Hunk #(\d+) succeeded at (\d+) \(offset (-?\d+) lines?\)")
CHECKING = re.compile(r"Checking patch (.+)\.\.\.$")


class Unreachable(Exception):
    """Villa (or the time budget) could not be reached; the caller fails soft."""


class MissingCommit(Unreachable):
    """Villa answered but does not hold the commit (a base that is only in a fork)."""


# What git prints when the server answers but does not have the object we asked for.
MISSING_MARKERS = ("not our ref", "couldn't find remote ref", "unadvertised object", "no such remote ref")


class Deadline:
    def __init__(self, seconds):
        self.end = None if seconds is None else time.monotonic() + seconds

    def left(self, cap):
        if self.end is None:
            return cap
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise Unreachable("time budget used up")
        return min(cap, remaining)


def _utcnow():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


LOCAL_GIT_VARIABLES = ("GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
                       "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE",
                       "GIT_INDEX_FILE", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE", "GIT_PREFIX", "GIT_SHALLOW_FILE",
                       "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES")


def _env(index=None):
    """Git environment without a calling hook's repository variables, tokens or a credential prompt."""
    env = {k: v for k, v in os.environ.items()
           if k not in LOCAL_GIT_VARIABLES and not k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
           and not any(s in k.upper() for s in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "ACCESS_KEY", "CREDENTIAL"))}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"})
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    return env


GIT_CONFIG = ("-c", "core.hooksPath=" + os.devnull, "-c", "credential.helper=", "-c", "advice.detachedHead=false",
              "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "fetch.writeCommitGraph=false")


def _git(repo, args, deadline, cap=60, index=None, data=None, check=True):
    """Run git in its own process group so a timeout also stops git-remote-https."""
    command = ["git", *GIT_CONFIG] + (["-C", str(repo)] if repo is not None else []) + list(args)
    timeout = deadline.left(cap)
    proc = subprocess.Popen(command, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env(index), start_new_session=True)
    try:
        out, err = proc.communicate(data, timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        raise Unreachable("git " + args[0] + " timed out")
    result = subprocess.CompletedProcess(command, proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, command, result.stdout, result.stderr)
    return result


# Patches ---------------------------------------------------------------------------------------

def split_patch(text):
    """Split a unified diff into files, each with its header and hunks, counting hunk lines."""
    files, current, lines, i = [], None, text.splitlines(keepends=True), 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git ") or (line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ ")
                                              and (current is None or current["hunks"] or any(h.startswith("--- ") for h in current["header"]))):
            current = {"header": [], "hunks": []}
            files.append(current)
        if current is None:
            i += 1
            continue
        match = HUNK.match(line)
        if not match:
            if not current["hunks"]:
                current["header"].append(line)
            i += 1
            continue
        old = 1 if match.group(2) is None else int(match.group(2))
        new = 1 if match.group(4) is None else int(match.group(4))
        hunk, i = [line], i + 1
        while i < len(lines) and (old > 0 or new > 0 or lines[i].startswith("\\")):
            body = lines[i]
            if body.startswith("\\"):
                pass
            elif body.startswith("-"):
                old -= 1
            elif body.startswith("+"):
                new -= 1
            else:
                old, new = old - 1, new - 1
            hunk.append(body)
            i += 1
        current["hunks"].append(hunk)
    for entry in files:
        paths = []
        for line in entry["header"]:
            if line.startswith(("--- ", "+++ ")):
                path = line[4:].rstrip("\n").split("\t")[0].strip()
                if path != "/dev/null":
                    paths.append(path[2:] if path[:2] in ("a/", "b/") else path)
        if not paths:
            match = re.match(r"diff --git a/(\S+) b/(\S+)", entry["header"][0]) if entry["header"] else None
            paths = [match.group(2)] if match else []
        entry["paths"] = sorted(set(paths))
        entry["path"] = paths[-1] if paths else "?"
    return [entry for entry in files if entry["hunks"] or entry["paths"]]


def _manifest(path):
    manifest = path.parent / "manifest.json"
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(str(manifest) + " is not JSON: " + str(error)) from None
    if not isinstance(data, dict):
        raise ValueError(str(manifest) + " is not a JSON object")
    return data


def discover(paths):
    """Every patch under the given files and folders, with its pinned base commit, manifest hash and prerequisites.
    A patch is named after its folder, or FOLDER/FILE when the folder holds several."""
    found = []
    for given in paths:
        given = Path(given)
        if given.is_dir():
            here = sorted(p for p in given.rglob("*") if p.suffix in SUFFIXES and p.is_file())
        elif given.is_file():
            here = [given]
        else:
            raise ValueError("no file or folder " + str(given))
        if not here:
            raise ValueError("no .patch or .diff file under " + str(given))
        found += [p for p in here if p.resolve() not in {q.resolve() for q in found}]
    specs, taken = [], {}
    for path in found:
        folder = path.resolve().parent
        alone = sum(q.resolve().parent == folder for q in found) == 1
        name = folder.name if alone else folder.name + "/" + path.stem
        if name in taken:
            raise ValueError("two patches would be named " + name + ": " + str(taken[name]) + " and " + str(path)
                             + "; rename one, or check them in two runs")
        taken[name] = path
        manifest = _manifest(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        base, after, sha_ok, tracks, reason = None, [], None, True, ""
        if manifest:
            if manifest.get("tracks_main") is False:
                tracks, reason = False, str(manifest.get("tracks_main_reason", ""))[:200]
            for key in ("villa_base", "upstream_commit", "base_commit"):
                if isinstance(manifest.get(key), str) and SHA.fullmatch(manifest[key]):
                    base = manifest[key]
                    break
            raw = manifest.get("applies_after", manifest.get("after", []))
            after = [raw] if isinstance(raw, str) else [a for a in raw if isinstance(a, str)] if isinstance(raw, list) else []
            if "patch_sha256" in manifest:
                sha_ok = manifest["patch_sha256"] == digest
        specs.append({"name": name, "path": str(path), "abs": path, "sha256": digest, "base_commit": base, "after": after,
                      "manifest_sha256_ok": sha_ok, "tracks_main": tracks, "tracks_main_reason": reason})
    return specs


def patches_digest(specs):
    h = hashlib.sha256(("kit-patchdrift-v" + str(TOOL_VERSION) + "\n").encode())
    for spec in specs:
        h.update(json.dumps([spec[k] for k in ("name", "path", "sha256", "base_commit", "after", "manifest_sha256_ok", "tracks_main")]).encode() + b"\n")
    return h.hexdigest()


# Villa clone -----------------------------------------------------------------------------------

def remote_main(url, deadline):
    try:
        result = _git(None, ["ls-remote", url, "refs/heads/" + BRANCH], deadline, cap=20)
    except (subprocess.CalledProcessError, OSError) as error:
        raise Unreachable("git ls-remote failed: " + _first_error(error)) from None
    for line in result.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        if ref == "refs/heads/" + BRANCH and SHA.fullmatch(sha):
            return sha
    raise Unreachable("villa has no " + BRANCH + " branch in ls-remote output")


def _first_error(error):
    text = getattr(error, "stderr", None) or str(error)
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1][:200] if lines else type(error).__name__


def ensure_clone(cache, url, commit, paths, deadline):
    """Shallow blobless clone with the touched paths checked out sparsely at `commit`."""
    cache = Path(cache)
    valid = False
    if cache.exists():
        if not (cache / ".git" / MARKER).is_file():
            raise ValueError(str(cache) + " exists and is not a kit patchdrift cache; leaving it alone")
        try:
            valid = _git(cache, ["remote", "get-url", "origin"], deadline, cap=10).stdout.strip() == url
        except subprocess.CalledProcessError:
            valid = False
    if not valid:
        cache.parent.mkdir(parents=True, exist_ok=True)
        partial = Path(tempfile.mkdtemp(prefix=cache.name + "-partial-", dir=cache.parent))
        try:
            _git(None, ["clone", "-q", "--filter=blob:none", "--depth", "1", "--no-checkout", "--single-branch",
                        "--branch", BRANCH, url, str(partial)], deadline, cap=180)
        except (subprocess.CalledProcessError, OSError) as error:
            shutil.rmtree(partial, ignore_errors=True)
            raise Unreachable("git clone failed: " + _first_error(error)) from None
        except Unreachable:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        (partial / ".git" / MARKER).write_text("villa cache of kit patchdrift; safe to delete\n", encoding="utf-8")
        if cache.exists():          # this tool's own clone (the marker above), of another villa address
            shutil.rmtree(cache)
        partial.rename(cache)
    fetch_commit(cache, commit, deadline)
    sparse = sorted({"/" + p for p in paths})
    _git(cache, ["sparse-checkout", "set", "--no-cone", *sparse] if sparse else ["sparse-checkout", "set", "--no-cone", "/.gitattributes"], deadline, cap=60)
    _git(cache, ["checkout", "-q", "--force", "--detach", commit], deadline, cap=180)
    return cache


def fetch_commit(cache, commit, deadline):
    if _git(cache, ["cat-file", "-e", commit + "^{commit}"], deadline, cap=10, check=False).returncode == 0:
        return True
    try:
        _git(cache, ["fetch", "-q", "--depth", "1", "--filter=blob:none", "--no-tags", "origin", commit], deadline, cap=180)
    except (subprocess.CalledProcessError, OSError) as error:
        detail = _first_error(error)
        kind = MissingCommit if any(m in detail.lower() for m in MISSING_MARKERS) else Unreachable
        raise kind("git fetch " + commit[:12] + " failed: " + detail) from None
    return True


# Checks ----------------------------------------------------------------------------------------

class Index:
    """A throwaway index file at a commit, so checks never touch the clone's working tree."""

    def __init__(self, cache, commit, deadline, scratch):
        self.cache, self.deadline = cache, deadline
        handle, name = tempfile.mkstemp(prefix="index-", dir=scratch)
        os.close(handle)
        os.unlink(name)
        self.path = Path(name)
        _git(cache, ["read-tree", commit], deadline, index=self.path)

    def apply(self, data, *flags, check=False):
        args = ["apply", "--cached", "-v", *flags] + (["--check"] if check else [])
        return _git(self.cache, args, self.deadline, index=self.path, data=data, check=False)

    def unmerged(self):
        out = _git(self.cache, ["ls-files", "-u"], self.deadline, index=self.path).stdout
        return sorted({line.split("\t", 1)[1] for line in out.splitlines() if "\t" in line})


def _offsets(output):
    found, current = [], None
    for line in output.splitlines():
        match = CHECKING.match(line.strip())
        if match:
            current = match.group(1)
            continue
        match = OFFSET.search(line)
        if match:
            found.append({"file": current, "hunk": int(match.group(1)), "line": int(match.group(2)), "offset": int(match.group(3))})
    return found


def _errors(output):
    """git apply's error lines, the per-file verdicts first, without its echo of the searched context."""
    errors = [line.strip()[7:] for line in output.splitlines() if line.startswith("error: ") and "while searching for" not in line]
    return sorted(errors, key=lambda e: not e.startswith("patch failed"))[:8]


def _hunk_report(index, files):
    hunks = []
    for entry in files:
        for number, hunk in enumerate(entry["hunks"], 1):
            data = "".join(entry["header"] + hunk).encode()
            if index.apply(data, check=True).returncode == 0:
                state = "applies"
            elif index.apply(data, "-R", check=True).returncode == 0:
                state = "upstream"
            else:
                state = "fails"
            hunks.append({"file": entry["path"], "hunk": number, "header": hunk[0].rstrip("\n")[:160], "status": state})
    return hunks


def _chain(spec, by_name, seen=()):
    """Prerequisites first, in order; a missing or circular prerequisite raises ValueError."""
    chain = []
    for name in spec["after"]:
        if name in seen or name == spec["name"]:
            raise ValueError("circular applies_after at " + name)
        if name not in by_name:
            raise ValueError("applies_after names " + name + ", which is not among the patches given")
        for item in _chain(by_name[name], by_name, seen + (spec["name"],)) + [by_name[name]]:
            if item not in chain:
                chain.append(item)
    return chain


def _three_way(cache, spec, chain, main_index, data, deadline, scratch):
    """Materialize the pinned base's preimages (with prerequisites applied), then merge into main."""
    base = spec["base_commit"]
    if base is None:
        return {"clean": None, "detail": "no base commit pinned in a manifest"}
    try:
        fetch_commit(cache, base, deadline)
        base_index = Index(cache, base, deadline, scratch)
        for item in chain + [spec]:
            for entry in split_patch(item["abs"].read_text(encoding="utf-8", errors="replace")):
                for path in entry["paths"]:
                    _git(cache, ["cat-file", "-e", base + ":" + path], deadline, cap=60, check=False)
        for item in chain:
            if base_index.apply(item["abs"].read_bytes()).returncode != 0:
                return {"clean": None, "detail": "prerequisite " + item["name"] + " does not apply to its own base"}
    except subprocess.CalledProcessError as error:
        return {"clean": None, "detail": "base " + base[:12] + " unavailable: " + _first_error(error)}
    except MissingCommit as error:
        # The base is not on villa (for example a commit of a fork): judge this patch without a three-way merge
        # instead of stopping the whole check.
        return {"clean": None, "detail": "base " + base[:12] + " is not on villa, no three-way merge: " + str(error)}
    result = main_index.apply(data, "--3way")
    conflicts = main_index.unmerged()
    if conflicts:
        return {"clean": False, "conflicts": conflicts}
    if result.returncode == 0:
        return {"clean": True, "conflicts": []}
    if "lacks the necessary blob" in result.stderr:
        return {"clean": None, "detail": "preimage blobs unavailable for a three-way merge"}
    return {"clean": None, "detail": "; ".join(_errors(result.stderr)[:2]) or "three-way merge not possible"}


def check_patch(cache, commit, spec, by_name, results, deadline, scratch):
    entry = {k: spec[k] for k in ("name", "path", "sha256", "base_commit", "after", "manifest_sha256_ok", "tracks_main", "tracks_main_reason")}
    try:
        data = spec["abs"].read_bytes()
        files = split_patch(data.decode("utf-8", errors="replace"))
        if not files:
            raise ValueError("no file sections found")
        chain = _chain(spec, by_name)
    except (OSError, ValueError) as error:
        entry.update(status="error", detail=str(error))
        return entry
    index = Index(cache, commit, deadline, scratch)
    for item in chain:
        prior = results.get(item["name"], {}).get("status")
        if prior == "upstream":
            continue
        if prior in OK_STATUSES and index.apply(item["abs"].read_bytes()).returncode == 0:
            continue
        if prior == "applies-3way":
            index.apply(item["abs"].read_bytes(), "--3way")
            if not index.unmerged():
                continue
        entry.update(status="blocked", detail="needs " + item["name"] + " first, which does not apply to villa main (" + str(prior) + ")")
        return entry
    forward = index.apply(data, check=True)
    entry["forward"] = forward.returncode == 0
    if entry["forward"]:
        offsets = _offsets(forward.stdout + forward.stderr)
        entry.update(status="applies-offset" if offsets else "applies", offsets=offsets)
        entry["reverse"] = False
        return entry
    entry["errors"] = _errors(forward.stderr)
    reverse = index.apply(data, "-R", check=True)
    entry["reverse"] = reverse.returncode == 0
    if entry["reverse"]:
        entry["status"] = "upstream"
        entry["detail"] = "applies in reverse: villa main already contains this change"
        return entry
    entry["hunks"] = _hunk_report(index, files)
    states = [h["status"] for h in entry["hunks"]]
    entry["threeway"] = _three_way(cache, spec, chain, index, data, deadline, scratch)
    if "upstream" in states and "fails" not in states:
        entry["status"] = "partly-upstream"
    elif entry["threeway"].get("clean"):
        entry["status"] = "applies-3way"
    else:
        entry["status"] = "fails"
    failing = [h for h in entry["hunks"] if h["status"] == "fails"]
    if failing:
        entry["detail"] = str(len(failing)) + " of " + str(len(states)) + " hunks fail" + (": " + entry["errors"][0] if entry["errors"] else "")
    elif entry["status"] == "fails":
        entry["detail"] = entry["errors"][0] if entry["errors"] else "each hunk applies alone but not all together"
    return entry


def check_all(url, commit, specs, cache, deadline):
    """Check every patch against `commit` in a cached sparse clone; returns the report dict."""
    paths = sorted({p for spec in specs for entry in _safe_split(spec) for p in entry["paths"]})
    ensure_clone(cache, url, commit, paths, deadline)
    by_name = {s["name"]: s for s in specs}
    ordered, results = _ordered(specs, by_name), {}
    show = _git(cache, ["show", "-s", "--format=%cI%x00%s", commit], deadline, cap=10).stdout.rstrip("\n").split("\x00")
    scratch = Path(tempfile.mkdtemp(prefix="patchdrift-"))
    try:
        for spec in ordered:
            results[spec["name"]] = check_patch(cache, commit, spec, by_name, results, deadline, scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    patches = [results[s["name"]] for s in specs]
    return {"schema_version": 1, "tool": "kit patchdrift", "tool_version": TOOL_VERSION,
            "villa": {"url": url, "branch": BRANCH, "commit": commit, "commit_date": show[0], "subject": show[1] if len(show) > 1 else ""},
            "checked_utc": _utcnow().isoformat().replace("+00:00", "Z"), "patches_digest": patches_digest(specs),
            "summary": summarize(patches), "patches": patches}


def _safe_split(spec):
    try:
        return split_patch(spec["abs"].read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def _ordered(specs, by_name):
    done, out = set(), []

    def visit(spec, depth=0):
        if spec["name"] in done or depth > len(specs):
            return
        for name in spec["after"]:
            if name in by_name:
                visit(by_name[name], depth + 1)
        done.add(spec["name"])
        out.append(spec)
    for spec in specs:
        visit(spec)
    return out


def summarize(patches):
    counts = {}
    for p in patches:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    attention = [p["name"] for p in patches if p.get("manifest_sha256_ok") is False or p["status"] == "error"
                 or (p["status"] in ATTENTION_STATUSES and p.get("tracks_main", True))]
    expected = [p["name"] for p in patches if not p.get("tracks_main", True) and p["name"] not in attention]
    return {"total": len(patches), "counts": counts, "attention": attention, "pinned_elsewhere": expected}


# Report, state and cache -----------------------------------------------------------------------

def markdown(report):
    villa = report["villa"]
    lines = ["# Villa patch drift", "",
             "Generated by `python -m kit patchdrift` at " + report["checked_utc"] + ". Not a review: a patch that applies still needs its own build and tests.", "",
             "- villa: " + villa["url"] + " `" + villa["branch"] + "` at `" + villa["commit"] + "`, committed " + villa["commit_date"] + (" (" + villa["subject"] + ")" if villa.get("subject") else ""),
             "- patches: " + str(report["summary"]["total"]) + "; " + ", ".join(k + " " + str(v) for k, v in sorted(report["summary"]["counts"].items())),
             "- needs attention: " + (", ".join(report["summary"]["attention"]) or "nothing")
             + ("; pinned to an older villa on purpose: " + ", ".join(report["summary"].get("pinned_elsewhere", [])) if report["summary"].get("pinned_elsewhere") else ""), "",
             "| Patch | Status | Pinned base | Detail |", "| --- | --- | --- | --- |"]
    for p in report["patches"]:
        detail = p.get("detail", "")
        if p["status"] == "applies-offset":
            detail = "; ".join((o["file"] or "?").rsplit("/", 1)[-1] + " hunk " + str(o["hunk"]) + " offset " + str(o["offset"]) for o in p["offsets"][:6])
            if len(p["offsets"]) > 6:
                detail += "; and " + str(len(p["offsets"]) - 6) + " more"
        if p.get("manifest_sha256_ok") is False:
            detail = ("manifest patch_sha256 does not match the file. " + detail).strip()
        if not p.get("tracks_main", True):
            detail = ("not expected to follow main (manifest `tracks_main: false`: " + p.get("tracks_main_reason", "") + "). " + detail).strip()
        tw = p.get("threeway") or {}
        if tw.get("clean") is False:
            detail += "; three-way merge conflicts in " + ", ".join(tw.get("conflicts", [])[:4])
        elif tw.get("clean") is None and tw.get("detail") and p["status"] == "fails":
            detail += "; no three-way: " + tw["detail"]
        lines.append("| `" + p["name"] + "` | " + p["status"] + " | " + ("`" + p["base_commit"][:12] + "`" if p.get("base_commit") else "") + " | " + detail.replace("|", "/") + " |")
    failing = [p for p in report["patches"] if p.get("hunks")]
    if failing:
        lines += ["", "## Hunks of the patches that do not apply as they are", ""]
        for p in failing:
            lines.append("- `" + p["name"] + "`: " + "; ".join(h["file"].rsplit("/", 1)[-1] + " hunk " + str(h["hunk"]) + " " + h["status"] + " (`" + h["header"] + "`)" for h in p["hunks"]))
    lines += ["", "Statuses: applies, applies-offset (hunks found some lines away), upstream (applies in reverse: villa already has it), partly-upstream (some hunks already in villa, the rest apply), applies-3way (a merge from the pinned base is clean), fails, blocked (a patch it must follow does not apply), error.", ""]
    return "\n".join(lines)


def summary_line(report):
    s, villa = report["summary"], report["villa"]
    head = "villa main " + villa["commit"][:12] + " (" + villa["commit_date"][:10] + ")"
    if not s["attention"]:
        following = [p for p in report["patches"] if p.get("tracks_main", True)]
        shifted = sum(1 for p in following if p["status"] == "applies-offset")
        return (str(len(following)) + " of " + str(len(following)) + " patches that follow main apply to " + head
                + (" (" + str(shifted) + " with offsets)" if shifted else "") + "."
                + (" Pinned to an older villa on purpose: " + ", ".join(s.get("pinned_elsewhere", [])) + "." if s.get("pinned_elsewhere") else ""))
    by_name = {p["name"]: p for p in report["patches"]}
    parts = []
    for name in s["attention"]:
        p = by_name[name]
        status = p["status"] if p["status"] in ATTENTION_STATUSES else "manifest hash mismatch"
        parts.append(name + " " + status + (" (" + p["detail"] + ")" if p.get("detail") and p["status"] == "fails" else ""))
    return "Needs attention against " + head + ": " + "; ".join(parts) + "."


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".patchdrift-", dir=path.parent)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(text)
    os.replace(name, path)


class Lock:
    def __init__(self, path):
        self.path, self.held = path, False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                self.held = True
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > LOCK_STALE_S:
                        self.path.unlink()
                        continue
                except FileNotFoundError:
                    continue
                break
        return self

    def __exit__(self, *exc):
        if self.held:
            self.path.unlink(missing_ok=True)


def _earlier_report(path):
    """The report an earlier run wrote, or None when there is none or somebody edited it into something else."""
    report = _read_json(path)
    try:
        report["checked_utc"] + summary_line(report) + markdown(report)
        return report if isinstance(report["summary"]["attention"], list) else None
    except (KeyError, TypeError, AttributeError, IndexError):
        return None


def own_folder(work):
    """Make the work folder, or take an empty one or one this tool made before; anything else raises
    FileExistsError and is left alone."""
    work = Path(work)
    if work.exists() and not (work / OWNED).is_file() and (not work.is_dir() or any(work.iterdir())):
        raise FileExistsError(str(work) + " holds files kit patchdrift did not write; name a new or empty folder with --work")
    work.mkdir(parents=True, exist_ok=True)
    (work / OWNED).touch()
    return work


def run_check(paths, work=WORK, url=VILLA_URL, force=False, budget=BUDGET_S):
    """Return (exit code, report or None, one-line message). Network trouble gives EXIT_UNREACHABLE, not an exception."""
    specs = discover(paths)
    work = own_folder(work)
    report_path = work / "report.json"
    report = _earlier_report(report_path)
    digest = patches_digest(specs)
    cached_ok = report is not None and report.get("patches_digest") == digest and report.get("villa", {}).get("url") == url
    deadline = Deadline(budget)
    with Lock(work / "lock") as lock:
        if not lock.held:
            return _unreachable(report if cached_ok else None, "another patch drift check is running.")
        try:
            commit = remote_main(url, deadline)
            if force or not cached_ok or report["villa"]["commit"] != commit:
                report = check_all(url, commit, specs, work / "villa", deadline)
                _write(report_path, json.dumps(report, indent=2, sort_keys=True) + "\n")
                _write(work / "report.md", markdown(report))
        except Unreachable as error:
            return _unreachable(report if cached_ok else None, "villa check skipped: " + str(error) + ".")
    return EXIT_ATTENTION if report["summary"]["attention"] else EXIT_OK, report, summary_line(report)


def _unreachable(report, note):
    if report is None:
        return EXIT_UNREACHABLE, None, note + " No earlier report of these patches."
    return EXIT_UNREACHABLE, report, note + " Last report, " + report["checked_utc"] + ": " + summary_line(report)


def add_arguments(p):
    p.add_argument("paths", nargs="+", type=Path, metavar="PATH", help="a patch file, or a folder searched for .patch and .diff files")
    p.add_argument("--work", type=Path, default=WORK, help="report and villa clone folder: new, empty, or from an earlier run (default %(default)s)")
    p.add_argument("--url", default=VILLA_URL, help="the repository whose main branch to check against (default %(default)s)")
    p.add_argument("--force", action="store_true", help="check again even if villa main and the patches are unchanged")
    p.add_argument("--timeout", type=float, default=BUDGET_S, help="overall time budget in seconds (default %(default)s)")
    p.add_argument("--json", action="store_true", help="print the JSON report, or {\"error\": ...} when there is none")


def run(args):
    try:
        code, report, message = run_check(args.paths, work=args.work, url=args.url, force=args.force, budget=args.timeout)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        code, report, message = EXIT_ERROR, None, "kit patchdrift failed: " + _first_error(error)
    if args.json:
        print(json.dumps(report if report is not None else {"error": message}, indent=2, sort_keys=True))
    else:
        print(message)
        if report is not None:
            print("Report: " + str(args.work / "report.md"))
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m kit patchdrift", description=__doc__.split("\n\n")[0])
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
