"""Container disk: what fills it, and the safe way to give it back.

On 4 Nov 2026 /tmp in a cloud container was at 0 MB with 12 GB of agent worktrees in a session scratchpad (one
1.6 GB, one 0.9 GB); nine handoff notes said "disk full", and /dev/shm filling up caused OOM kills.

    python -m kit scratch status [--json]                          free space and every worktree of this repo
    python -m kit scratch clean [--write] [--idle-min 30] [--caches]   dry run unless --write

status lists the free space on /, /tmp, /dev/shm and the repo's filesystem (statvfs); every worktree from
`git worktree list --porcelain` with its size and newest file time (GNU du with a time limit, else a timed walk),
clean or dirty, the size of its git-ignored files, whether HEAD is in any origin ref, and whether a process has its
cwd inside it (/proc/*/cwd, else lsof); and the sizes of the pip and uv caches.

clean removes a worktree only when it is not the main checkout, not bare, not locked, not prunable, not the
current directory, clean (no tracked change and no untracked file that git does not ignore), holds no file git
ignores (`git worktree remove` would delete outputs in work/ or experiments/), its HEAD is contained
in an origin ref, its newest file and git metadata are older than --idle-min minutes, its scan finished within the
time limit, and no process has its cwd inside it. It removes with `git worktree remove` (never --force, never rm),
re-checking each worktree just before, then runs `git worktree prune`. --caches also runs `pip cache purge` and
`uv cache clean` when they are installed. Without --write it only prints what it would do.

low_space(threshold_gb=5) is the warning helper kit doctor calls.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILESYSTEMS = ("/", "/tmp", "/dev/shm")
LOW_GB = 5.0
IDLE_MIN = 30.0
SCAN_LIMIT_S = 30.0
GB = 1024 ** 3


# ---- facts -----------------------------------------------------------------------------------------------------------

def git(args, cwd, timeout=60):
    """(returncode, stdout, stderr) of a git command; (127, '', reason) when git cannot run."""
    try:
        p = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def free_space(paths=None, statvfs=os.statvfs):
    """[{path, total_gb, free_gb, used_pct, dev}] for each path that exists; free counts what an ordinary user can use."""
    out, seen = [], set()
    for path in paths if paths is not None else FILESYSTEMS:
        path = str(path)
        if path in seen:
            continue
        seen.add(path)
        try:
            st = statvfs(path)
            dev = os.stat(path).st_dev if os.path.exists(path) else None
        except OSError:
            continue
        total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        out.append({"path": path, "total_gb": round(total / GB, 2), "free_gb": round(free / GB, 2),
                    "used_pct": round(100 * (1 - free / total), 1) if total else None, "dev": dev})
    return out


def low_space(threshold_gb=LOW_GB, paths=None, statvfs=os.statvfs):
    """[{path, free_gb, ...}] of the filesystems with less than threshold_gb free. Empty means all is well."""
    return [fs for fs in free_space(paths, statvfs) if fs["free_gb"] < threshold_gb]


def parse_porcelain(text):
    """Entries of `git worktree list --porcelain` as dicts: path, head, branch, detached, bare, locked, prunable."""
    entries, cur = [], None
    for line in text.splitlines() + [""]:
        if not line:
            if cur:
                entries.append(cur)
            cur = None
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            cur = {"path": value, "head": None, "branch": None, "detached": False, "bare": False,
                   "locked": None, "prunable": None}
        elif cur is None:
            continue
        elif key == "HEAD":
            cur["head"] = value
        elif key == "branch":
            cur["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        elif key in ("detached", "bare"):
            cur[key] = True
        elif key in ("locked", "prunable"):
            cur[key] = value or "yes"
    for i, e in enumerate(entries):
        e["main"] = i == 0
    return entries


def parse_du(text):
    """(bytes, newest mtime) from the first line of `du -sk --time --time-style=+%s PATH`, or (None, None)."""
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            try:
                return int(parts[0]) * 1024, float(parts[1])
            except ValueError:
                return None, None
    return None, None


_GNU_DU = None


def gnu_du():
    global _GNU_DU
    if _GNU_DU is None:
        try:
            p = subprocess.run(["du", "--version"], capture_output=True, text=True, timeout=10)
            _GNU_DU = p.returncode == 0 and "GNU" in p.stdout
        except (OSError, subprocess.SubprocessError):
            _GNU_DU = False
    return _GNU_DU


def walk(path, limit=SCAN_LIMIT_S, clock=time.monotonic):
    """(bytes on disk, newest mtime, complete) by a walk that never follows links and stops after limit seconds."""
    deadline, total, newest, stack = clock() + limit, 0, None, [str(path)]
    try:
        newest = os.lstat(path).st_mtime
    except OSError:
        return None, None, False
    while stack:
        if clock() > deadline:
            return total, newest, False
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    total += getattr(st, "st_blocks", 0) * 512 or st.st_size
                    newest = max(newest, st.st_mtime)
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
        except OSError:
            return total, newest, False
    return total, newest, True


def measure(path, limit=SCAN_LIMIT_S):
    """(bytes, newest mtime, complete): GNU du in one C pass when present, else walk(). complete is False when the
    time limit ran out or a directory could not be read, so the caller treats the numbers as lower bounds."""
    if not os.path.isdir(path):
        return None, None, False
    if gnu_du():
        try:
            p = subprocess.run(["du", "-sk", "--time", "--time-style=+%s", str(path)],
                               capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            return None, None, False
        except (OSError, subprocess.SubprocessError):
            return walk(path, limit)
        size, mtime = parse_du(p.stdout)
        return size, mtime, p.returncode == 0 and size is not None
    return walk(path, limit)


def git_meta_mtime(path):
    """Newest mtime of the worktree's own git files (HEAD, index, logs/HEAD), which git touches on checkout,
    commit, add and status refresh; None when unknown."""
    rc, out, _ = git(["rev-parse", "--absolute-git-dir"], path, timeout=20)
    if rc != 0:
        return None
    gitdir, times = Path(out.strip()), []
    for name in ("HEAD", "index", "logs/HEAD"):
        try:
            times.append((gitdir / name).stat().st_mtime)
        except OSError:
            pass
    return max(times) if times else None


def worktree_state(path):
    """(clean, tracked changes, untracked files). Untracked files git ignores are not counted; any other one keeps
    the worktree, as `git worktree remove` without --force would. clean is None when git status fails."""
    # --no-optional-locks: status must not refresh and rewrite the index, which would make the worktree look active.
    rc, out, _ = git(["--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"], path)
    if rc != 0:
        return None, None, None
    lines = [ln for ln in out.splitlines() if ln.strip()]
    untracked = sum(1 for ln in lines if ln.startswith("??"))
    tracked = len(lines) - untracked
    return tracked == 0 and untracked == 0, tracked, untracked


CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def regenerable(entry):
    """True for an ignored entry Python rebuilds on its own (bytecode and tool caches), which never keeps a worktree."""
    parts = [p for p in entry.rstrip("/").split("/") if p]
    return bool(parts) and (parts[-1] in CACHE_DIRS or parts[-1].endswith((".pyc", ".pyo")))


def ignored_files(path, limit=SCAN_LIMIT_S):
    """(entries, bytes, complete) of the files git ignores in worktree path, from
    `git ls-files -o -i --exclude-standard --directory` (an ignored folder counts as one entry), leaving out
    regenerable caches (__pycache__, *.pyc, tool caches). `git worktree remove` deletes them with the worktree, so any
    other entry keeps it. (None, None, False) when git fails."""
    rc, out, _ = git(["ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z"], path)
    if rc != 0:
        return None, None, False
    entries = [e for e in out.split("\0") if e and not regenerable(e)]
    total, complete, deadline = 0, True, time.monotonic() + limit
    for e in entries:
        full = os.path.join(str(path), e.rstrip("/"))
        left = deadline - time.monotonic()
        if left <= 0:
            complete = False
            break
        if os.path.isdir(full) and not os.path.islink(full):
            size, _, done = walk(full, left)
        else:
            try:
                st = os.lstat(full)
                size, done = getattr(st, "st_blocks", 0) * 512 or st.st_size, True
            except OSError:
                size, done = 0, True
        total += size or 0
        complete = complete and done
    return len(entries), total, complete


def origin_refs_containing(repo, sha, timeout=60):
    """Origin remote-tracking refs (refs/remotes/origin/*) that contain sha, as of the last fetch; None on error."""
    if not sha:
        return None
    rc, out, _ = git(["for-each-ref", "--contains", sha, "--format=%(refname:short)", "refs/remotes/origin"],
                     repo, timeout=timeout)
    if rc != 0:
        return None
    return [r for r in out.split() if r and r != "origin/HEAD" and r != "origin"]


def process_cwds(proc="/proc", run=subprocess.run):
    """[(pid, cwd)] of every process whose cwd can be read: /proc/*/cwd on Linux (permission errors skipped), else
    `lsof -d cwd -Fpn`. None when neither works, which callers treat as "maybe in use"."""
    if os.path.isdir(proc):
        out = []
        for pid in os.listdir(proc):
            if not pid.isdigit():
                continue
            try:
                cwd = os.readlink(os.path.join(proc, pid, "cwd"))
            except OSError:
                continue
            out.append((int(pid), cwd[:-len(" (deleted)")] if cwd.endswith(" (deleted)") else cwd))
        return out
    if shutil.which("lsof") is None:
        return None
    try:
        text = run(["lsof", "-d", "cwd", "-Fpn"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    out, pid = [], None
    for line in text.splitlines():
        if line.startswith("p"):
            pid = int(line[1:]) if line[1:].isdigit() else None
        elif line.startswith("n") and pid is not None:
            out.append((pid, line[1:]))
    return out


def inside(child, parent):
    """True when path child is parent or lies under it (both resolved)."""
    try:
        c, p = os.path.realpath(child), os.path.realpath(parent)
        return os.path.commonpath([c, p]) == p
    except ValueError:
        return False


def cache_dirs(environ=None, home=None):
    """{name: path} of the pip and uv caches, from their environment variables or the platform default."""
    env = os.environ if environ is None else environ
    home = Path(home or os.path.expanduser("~"))
    base = Path(env["XDG_CACHE_HOME"]) if env.get("XDG_CACHE_HOME") else (
        home / "Library" / "Caches" if sys.platform == "darwin" else home / ".cache")
    return {"pip": env.get("PIP_CACHE_DIR") or str(base / "pip"), "uv": env.get("UV_CACHE_DIR") or str(base / "uv")}


def caches(limit=SCAN_LIMIT_S, environ=None, home=None):
    out = []
    for name, path in cache_dirs(environ, home).items():
        size, _, complete = measure(path, limit) if os.path.isdir(path) else (0, None, True)
        out.append({"name": name, "path": path, "exists": os.path.isdir(path), "bytes": size,
                    "gb": None if size is None else round(size / GB, 2), "complete": complete})
    return out


# ---- decisions -------------------------------------------------------------------------------------------------------

def keep_reasons(w, idle_min=IDLE_MIN, now=None, cwd=None):
    """Why worktree w (a dict from scan_worktrees) must stay; empty means clean may remove it."""
    now = time.time() if now is None else now
    cwd = os.getcwd() if cwd is None else cwd
    r = []
    if w["main"]:
        r.append("main checkout")
    if w["bare"]:
        r.append("bare")
    if w["prunable"]:
        r.append(f"git marks it prunable ({w['prunable']}); prune clears its record")
        return r
    if w["locked"]:
        r.append("locked")
    if inside(cwd, w["path"]):
        r.append("current directory")
    if w["clean"] is None:
        r.append("git status failed")
    elif not w["clean"]:
        r.append(f"dirty ({w['tracked_changes']} tracked, {w['untracked']} untracked)")
    if w.get("ignored") is None:
        r.append("could not list ignored files")
    elif w["ignored"]:
        r.append("ignored files present (would be deleted)")
    if w["origin_refs"] is None:
        r.append("could not check origin refs")
    elif not w["origin_refs"]:
        r.append("HEAD not in any origin ref")
    if not w["complete"] or w["newest_mtime"] is None:
        r.append("scan did not finish, so its newest file time is unknown")
    elif now - w["newest_mtime"] < idle_min * 60:
        r.append(f"active {w['idle_min']:.0f} min ago")
    if w["users"] is None:
        r.append("could not read process cwds")
    elif w["users"]:
        r.append("in use by pid " + ", ".join(str(p) for p in w["users"][:5]))
    return r


_UNSET = object()


def scan_worktrees(repo, limit=SCAN_LIMIT_S, now=None, cwds=_UNSET, measure_fn=None, only=None):
    """Every worktree of repo with its facts (only: just the worktree at that path). cwds is process_cwds(), read
    when not given; None means unknown, so every worktree counts as maybe in use."""
    now = time.time() if now is None else now
    measure_fn = measure_fn or measure
    rc, out, err = git(["worktree", "list", "--porcelain"], repo)
    if rc != 0:
        raise RuntimeError(f"{repo}: git worktree list failed: {err.strip() or rc}")
    cwds = process_cwds() if cwds is _UNSET else cwds
    found = []
    for w in parse_porcelain(out):
        if only is not None and os.path.realpath(w["path"]) != os.path.realpath(only):
            continue
        w["repo"] = str(repo)
        exists = os.path.isdir(w["path"]) and not w["bare"]
        if exists:
            size, mtime, complete = measure_fn(w["path"], limit)
            meta = git_meta_mtime(w["path"])
            if mtime is not None and meta is not None:
                mtime = max(mtime, meta)
            w["clean"], w["tracked_changes"], w["untracked"] = worktree_state(w["path"])
            w["origin_refs"] = origin_refs_containing(w["path"], w["head"])
            w["ignored"], ign_bytes, ign_complete = ignored_files(w["path"], limit)
        else:
            size, mtime, complete = None, None, False
            w["clean"] = w["tracked_changes"] = w["untracked"] = None
            w["ignored"], ign_bytes, ign_complete = None, None, False
            w["origin_refs"] = None
        w["bytes"], w["newest_mtime"], w["complete"] = size, mtime, complete
        w["gb"] = None if size is None else round(size / GB, 2)
        w["ignored_bytes"] = ign_bytes
        w["ignored_gb"] = None if ign_bytes is None else round(ign_bytes / GB, 3)
        w["ignored_complete"] = ign_complete
        w["idle_min"] = None if mtime is None else max(0.0, round((now - mtime) / 60, 1))
        w["users"] = None if cwds is None else sorted({pid for pid, c in cwds if exists and inside(c, w["path"])})
        found.append(w)
    return found


def repo_roots(repos):
    """Main checkouts of the given repos, one per shared git dir."""
    out, seen = [], set()
    for r in repos:
        rc, common, _ = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], r)
        if rc != 0:
            raise RuntimeError(f"{r}: not a git repository")
        common = os.path.realpath(common.strip())
        if common not in seen:
            seen.add(common)
            out.append(str(r))
    return out


def status(repos=(ROOT,), limit=SCAN_LIMIT_S, idle_min=IDLE_MIN, threshold_gb=LOW_GB, now=None, cwd=None,
           with_caches=True):
    now = time.time() if now is None else now
    paths = list(FILESYSTEMS) + [str(r) for r in repos]
    cwds = process_cwds()
    worktrees = []
    for repo in repo_roots(repos):
        for w in scan_worktrees(repo, limit, now, cwds):
            w["keep"] = keep_reasons(w, idle_min, now, cwd)
            worktrees.append(w)
    worktrees.sort(key=lambda w: -(w["bytes"] or 0))
    fs = free_space(paths)
    return {"filesystems": fs, "low_space": [f["path"] for f in fs if f["free_gb"] < threshold_gb],
            "threshold_gb": threshold_gb, "idle_min": idle_min, "process_cwds_known": cwds is not None,
            "worktrees": worktrees, "worktree_gb": round(sum(w["bytes"] or 0 for w in worktrees) / GB, 2),
            "ignored_gb": round(sum((w["ignored_bytes"] or 0) for w in worktrees) / GB, 3),
            "removable": [w["path"] for w in worktrees if not w["keep"]],
            "removable_gb": round(sum(w["bytes"] or 0 for w in worktrees if not w["keep"]) / GB, 2),
            "caches": caches(limit) if with_caches else []}


# ---- actions ---------------------------------------------------------------------------------------------------------

def cache_commands(which=shutil.which):
    """The cache-clearing commands this machine can run: pip cache purge, uv cache clean."""
    cmds = []
    if which("pip3") or which("pip"):
        cmds.append([which("pip3") or which("pip"), "cache", "purge"])
    elif subprocess.run([sys.executable, "-m", "pip", "--version"], capture_output=True).returncode == 0:
        cmds.append([sys.executable, "-m", "pip", "cache", "purge"])
    if which("uv"):
        cmds.append([which("uv"), "cache", "clean"])
    return cmds


def remove_worktree(w, idle_min=IDLE_MIN, cwd=None, limit=SCAN_LIMIT_S):
    """Re-check w now, then `git worktree remove` it from its main checkout. Returns (removed, message)."""
    fresh = scan_worktrees(w["repo"], limit, only=w["path"])
    if not fresh:
        return False, "no longer listed by git worktree list"
    why = keep_reasons(fresh[0], idle_min, cwd=cwd)
    if why:
        return False, "kept on re-check: " + "; ".join(why)
    rc, out, err = git(["worktree", "remove", w["path"]], w["repo"], timeout=600)
    return rc == 0, (err or out).strip() or "removed"


def clean(repos=(ROOT,), write=False, idle_min=IDLE_MIN, with_caches=False, limit=SCAN_LIMIT_S, say=print,
          cwd=None):
    """Dry run unless write. Returns (exit code, report dict)."""
    st = status(repos, limit, idle_min, cwd=cwd, with_caches=with_caches)
    targets = [w for w in st["worktrees"] if not w["keep"]]
    report = {"write": write, "candidates": [{"path": w["path"], "gb": w["gb"]} for w in targets],
              "removed": [], "failed": [], "prune": [], "caches": []}
    for w in targets:
        if not write:
            say(f"would remove  {w['gb'] or 0:7.2f} GB  {w['path']}")
            continue
        ok, msg = remove_worktree(w, idle_min, cwd, limit)
        (report["removed"] if ok else report["failed"]).append({"path": w["path"], "gb": w["gb"], "message": msg})
        say(f"{'removed' if ok else 'kept':<13} {w['gb'] or 0:7.2f} GB  {w['path']}" + ("" if ok else f"  ({msg})"))
    for repo in repo_roots(repos):
        args = ["worktree", "prune", "--verbose"] + ([] if write else ["--dry-run"])
        rc, out, err = git(args, repo)
        lines = [ln for ln in (out + err).splitlines() if ln.strip()]
        report["prune"].append({"repo": repo, "ok": rc == 0, "lines": lines})
        say(f"{'git worktree prune' if write else 'would prune'} in {repo}: " + (", ".join(lines) or "nothing"))
    if with_caches:
        for cmd in cache_commands():
            text = " ".join(Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd))
            if not write:
                say(f"would run     {text}")
                report["caches"].append({"command": text, "ran": False})
                continue
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                ok, msg = p.returncode == 0, (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
            except (OSError, subprocess.SubprocessError) as exc:
                ok, msg = False, [str(exc)]
            report["caches"].append({"command": text, "ran": True, "ok": ok, "message": msg[0]})
            say(f"{'ran' if ok else 'failed':<13} {text}  {msg[0]}")
    freed = sum(r["gb"] or 0 for r in report["removed"])
    say(f"{'removed' if write else 'would remove'} {len(report['removed']) if write else len(targets)} worktrees, "
        f"{freed if write else sum(w['gb'] or 0 for w in targets):.2f} GB; kept {len(st['worktrees']) - len(targets)}"
        + ("" if write else " (dry run; add --write)"))
    return (1 if report["failed"] else 0), report


# ---- output ----------------------------------------------------------------------------------------------------------

def render_status(st, say=print):
    from . import termstyle as T
    groups = {}
    for fs in st["filesystems"]:
        groups.setdefault(fs["dev"] if fs["dev"] is not None else fs["path"], []).append(fs)
    head = []
    for same in groups.values():
        fs = same[0]
        head.append(T.kv(fs["path"], f"{fs['free_gb']:.1f} GB free of {fs['total_gb']:.1f} GB ({fs['used_pct']}% used)"
                         + ("  LOW" if fs["path"] in st["low_space"] else "")
                         + ("; also holds " + ", ".join(f["path"] for f in same[1:]) if same[1:] else "")))
    head.append(T.kv("worktrees", f"{len(st['worktrees'])}, {st['worktree_gb']:.2f} GB; {len(st['removable'])} "
                                  f"removable by clean ({st['removable_gb']:.2f} GB, idle over {st['idle_min']:g} min)"))
    with_ignored = [w for w in st["worktrees"] if w.get("ignored")]
    head.append(T.kv("ignored files", f"{st['ignored_gb']:.2f} GB in {len(with_ignored)} worktrees; clean keeps those "
                                      "worktrees, since git worktree remove would delete them"))
    for c in st["caches"]:
        head.append(T.kv(f"{c['name']} cache", (f"{c['gb']:.2f} GB" if c["gb"] is not None else "size unknown")
                         + f" at {c['path']}" if c["exists"] else f"none at {c['path']}"))
    if not st["process_cwds_known"]:
        head.append(T.kv("processes", "process cwds unreadable, so every worktree counts as in use"))
    rows = []
    for w in st["worktrees"]:
        state = "ok" if not w["keep"] else "found" if w["clean"] else "error"
        gb = "?" if w["gb"] is None else f"{w['gb']:.2f}" + ("" if w["complete"] else "+")
        ign = "?" if w.get("ignored_gb") is None else (f"{w['ignored_gb']:.2f}" + ("" if w["ignored_complete"] else "+")
                                                       if w["ignored"] else "0")
        rows.append([f"{T.dot(state)} {gb}", ign, "clean" if w["clean"] else "dirty" if w["clean"] is False else "?",
                     "yes" if w["origin_refs"] else "no" if w["origin_refs"] == [] else "?",
                     "" if w["idle_min"] is None else f"{w['idle_min']:.0f}",
                     str(len(w["users"])) if w["users"] is not None else "?",
                     w["path"] + (f" [{w['branch']}]" if w["branch"] else " [detached]")
                     + ("" if not w["keep"] else "  keep: " + "; ".join(w["keep"]))])
    say(T.panel("Scratch disk", head + [""] + T.table(rows, ["GB", "ignored GB", "state", "pushed", "idle min", "procs",
                                                               "worktree [branch]  keep: why"])))


def plain(o):
    """o made JSON-safe."""
    return json.loads(json.dumps(o, default=str))


def add_arguments(p):
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("status", "clean"):
        q = sub.add_parser(name, help={"status": "free space, worktrees, caches (read-only)",
                                       "clean": "remove clean, pushed, idle worktrees; dry run unless --write"}[name])
        q.add_argument("--repo", action="append", default=[],
                       help="a checkout whose worktrees to cover (repeatable; default: this kit's repository)")
        q.add_argument("--idle-min", type=float, default=IDLE_MIN,
                       help=f"minutes since the newest file before a worktree counts as idle (default {IDLE_MIN:g})")
        q.add_argument("--limit", type=float, default=SCAN_LIMIT_S,
                       help=f"seconds allowed to size each worktree or cache (default {SCAN_LIMIT_S:g})")
        q.add_argument("--json", action="store_true")
        if name == "status":
            q.add_argument("--warn-gb", type=float, default=LOW_GB,
                           help=f"free space below which a filesystem is reported low (default {LOW_GB:g})")
        else:
            q.add_argument("--write", action="store_true", help="really remove (default: dry run)")
            q.add_argument("--caches", action="store_true", help="also run pip cache purge and uv cache clean")


def run(args):
    repos = args.repo or [str(ROOT)]
    try:
        if args.action == "status":
            st = status(repos, args.limit, args.idle_min, args.warn_gb)
            if args.json:
                print(json.dumps(plain(st), indent=1))
            else:
                render_status(st)
            return 0
        say = (lambda *_: None) if args.json else print
        code, report = clean(repos, args.write, args.idle_min, args.caches, args.limit, say=say)
        if args.json:
            print(json.dumps(plain(report), indent=1))
        return code
    except RuntimeError as exc:
        print(f"kit scratch: {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit scratch", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
