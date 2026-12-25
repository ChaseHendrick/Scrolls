"""Survive storage mounts that refuse reads at first (python -m kit.mountsafe).

A rented machine can start before its storage mount is ready. A plain os.stat of the mount then fails with errno 11,
"Resource temporarily unavailable", and the job dies before its first step, or after its GPU was paid for. The fault
often passes, so the cure is to wait and try again, and to copy inputs once onto local disk instead of reading them
many times over the mount:

1. wrap(command, mounts) puts a short bash function (WAIT) in front of a job's command. It stats and lists each mount
   and any KIT_MOUNTS (colon separated). On a passing fault (resource temporarily unavailable, busy, timed out, stale
   handle, transport endpoint not connected, interrupted) it tries again with pauses from 1 s to 30 s, for up to
   KIT_MOUNT_WAIT_S seconds in all (600; 0 turns it off). On any other error it says so and goes on, so it never
   stops a job that would have run. When a mount still refuses at the end, the job ends with exit 75 (EX_TEMPFAIL)
   and a line that names the mount and the error.
2. retry(), ready() and stage() for programs: call a function again on a transient OSError (EAGAIN, EBUSY, ETIMEDOUT,
   EINTR, ESTALE, ENOTCONN), wait until paths read, and copy inputs to local disk with each file tried again, so
   later reads never touch the mount. stage() refuses to replace a file that is already there and differs.

  python -m kit.mountsafe wait PATH ... [--timeout S]                    exit 0 once every PATH stats and lists, 75 if
                                                                         not in time
  python -m kit.mountsafe stage SRC DST [--tries N] [--overwrite]        copy a file or folder to local disk

It does not help with a mount that hangs instead of failing: nothing here interrupts a read that never returns.
Standard library only.
"""

import argparse
import errno
import math
import os
import secrets
import shutil
import stat
import sys
import time
from pathlib import Path

TRANSIENT = {errno.EAGAIN, errno.EWOULDBLOCK, errno.EBUSY, errno.ETIMEDOUT, errno.EINTR, errno.ESTALE, errno.ENOTCONN}
EX_TEMPFAIL = 75
WAIT_S = 600

# The bash function. Kubernetes turns $$ into $ in a container's command, so the text holds none.
WAIT = r"""kit_mount_wait() {
  local t=${KIT_MOUNT_WAIT_S:-600} s w=1 m x y e ms=()
  case "$t" in ''|*[!0-9]*) t=600 ;; esac
  [ "$t" -gt 0 ] || return 0
  for x in "$@"; do [ -n "$x" ] && ms+=("$x"); done
  IFS=: read -ra y <<<"${KIT_MOUNTS:-}"; for x in "${y[@]}"; do [ -n "$x" ] && ms+=("$x"); done
  s=$(date +%s)
  for m in "${ms[@]}"; do
    while :; do
      if e=$(LC_ALL=C stat "$m/." 2>&1 >/dev/null) && e=$(LC_ALL=C ls -f "$m" 2>&1 >/dev/null); then break; fi
      case "$(printf %s "$e" | tr '[:upper:]' '[:lower:]')" in
        *"temporarily unavailable"*|*"resource busy"*|*"timed out"*|*"stale file handle"*|*"transport endpoint is not connected"*|*"interrupted system call"*) ;;
        *) echo "kit mountsafe: $m: ${e:-unknown error}; not a passing fault, so not waiting on it" >&2; break ;;
      esac
      if [ $(( $(date +%s) - s )) -ge "$t" ]; then
        echo "kit mountsafe: $m still refuses reads after $t s: $e" >&2; return 75
      fi
      echo "kit mountsafe: $m not readable yet ($e); retry in $w s" >&2
      sleep "$w"; w=$((w * 2)); [ "$w" -le 30 ] || w=30
    done
  done
  [ "$w" = 1 ] || echo "kit mountsafe: mounts readable after $(( $(date +%s) - s )) s"
  return 0
}"""

SCRIPT = WAIT + r"""
a=(); while [ $# -gt 0 ] && [ "$1" != -- ]; do a+=("$1"); shift; done; [ $# -eq 0 ] || shift
kit_mount_wait "${a[@]}" || exit 75
exec "$@"
"""


def wrap(command, mounts=()):
    """command behind the mount wait: bash -c SCRIPT kitmount MOUNT ... -- COMMAND. A command that is wrapped already
    comes back unchanged."""
    command = [str(c) for c in command]
    if command[:2] == ["bash", "-c"] and command[3:4] == ["kitmount"]:
        return command
    return ["bash", "-c", SCRIPT, "kitmount"] + [str(m) for m in mounts] + ["--"] + command


def mounts_of(volumes):
    """The mount paths of --volume values (SRC:DST or SRC:DST:ro, SRC a path or a bucket or dataset address)."""
    out = []
    for v in volumes or ():
        for part in str(v).split(":")[1:]:
            if part.startswith("/") and not part.startswith("//"):
                out.append(part.rstrip("/") or "/")
                break
    return out


def wrap_volumes(command, volumes):
    """wrap(command, mounts_of(volumes)) for a job with volumes; command unchanged for one without."""
    mounts = mounts_of(volumes)
    return wrap(command, mounts) if mounts else [str(c) for c in command]


def unwrap(command):
    """The command a wrap() call was given."""
    c = [str(x) for x in command]
    if c[:2] == ["bash", "-c"] and c[3:4] == ["kitmount"] and "--" in c[4:]:
        return c[c.index("--", 4) + 1:]
    return c


def transient(exc):
    """True for an OSError a mount that is not ready yet raises."""
    return isinstance(exc, OSError) and exc.errno in TRANSIENT


def retry(fn, *args, tries=8, first_s=1.0, max_s=30.0, sleep=time.sleep, say=None, **kw):
    """fn(*args, **kw), called again with backoff (first_s doubling to max_s) while it raises a transient OSError,
    up to tries calls; any other error, and the last transient one, is raised."""
    wait = first_s
    for n in range(1, max(1, int(tries)) + 1):
        try:
            return fn(*args, **kw)
        except OSError as exc:
            if not transient(exc) or n >= tries:
                raise
            if say:
                say(f"kit mountsafe: {exc}; retry {n}/{tries - 1} in {wait:g} s")
            sleep(wait)
            wait = min(max_s, wait * 2)


def _read(path):
    os.stat(path)
    if os.path.isdir(path):
        with os.scandir(path) as it:
            next(it, None)


def ready(paths, timeout_s=WAIT_S, sleep=time.sleep, clock=time.monotonic, say=None):
    """True once every path stats and (for a folder) lists, retrying transient errors for up to timeout_s seconds;
    False when one still refuses then. A path that does not exist is an error, not a wait."""
    end, wait = clock() + float(timeout_s), 1.0
    for p in paths:
        while True:
            try:
                _read(p)
                break
            except OSError as exc:
                if not transient(exc):
                    raise
                if clock() >= end:
                    if say:
                        say(f"kit mountsafe: {p} still refuses reads after {timeout_s:g} s: {exc}")
                    return False
                if say:
                    say(f"kit mountsafe: {p} not readable yet ({exc}); retry in {wait:g} s")
                sleep(wait)
                wait = min(30.0, wait * 2)
    return True


def _same(a, b):
    return stat.S_ISREG(b.st_mode) and a.st_size == b.st_size and int(a.st_mtime) == int(b.st_mtime)


def _give(part, dst):
    """Give the file part the name dst in one step (a hard link), or raise FileExistsError when something has that
    name. Only where the file system has no hard links is dst claimed as an empty file first and renamed over."""
    taken = FileExistsError(errno.EEXIST, "appeared while the copy ran; not replaced", str(dst))
    try:
        os.link(part, dst)
    except FileExistsError:
        raise taken from None
    except OSError:
        try:
            os.close(os.open(dst, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            raise taken from None
        try:
            os.replace(part, dst)
        except BaseException:
            dst.unlink(missing_ok=True)                # the empty file made just above
            raise


def _copy(src, dst, tries, sleep, say, overwrite):
    """Copy one file through a temporary name beside dst; returns its size. Without overwrite a file that appeared
    since the check is not replaced either."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(f".{dst.name}.{os.getpid()}-{secrets.token_hex(4)}.kitpart")

    def once():
        before = os.stat(src)
        shutil.copy2(src, part)
        after = os.stat(src)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError(errno.EAGAIN, "changed while it was copied", str(src))
        want, got = after.st_size, part.stat().st_size
        if want != got:
            raise OSError(errno.EAGAIN, f"copied {got} of {want} bytes", str(src))

    try:
        retry(once, tries=tries, sleep=sleep, say=say)
        if overwrite:
            os.replace(part, dst)
        else:
            _give(part, dst)
    finally:
        part.unlink(missing_ok=True)
    return dst.stat().st_size


def stage(src, dst, tries=8, sleep=time.sleep, say=None, overwrite=False):
    """Copy src (a file or a folder) to dst on local disk, each file and listing tried again on transient errors. A
    file already there with the same size and whole-second mtime is kept. Anything else already at a name this would
    write raises FileExistsError before the first copy, unless overwrite. Files in dst that src does not have are
    never touched. A source that changes during its copy is copied again, up to tries times, then an error; so is a
    folder without any file (FileNotFoundError). Returns (files copied, bytes copied)."""
    src, dst = Path(src), Path(dst)
    again = dict(tries=tries, sleep=sleep, say=say)
    pairs, folders = [], []
    if retry(lambda: stat.S_ISDIR(os.stat(src).st_mode), **again):
        for root, dirs, names in retry(lambda: list(os.walk(src, onerror=_raise)), **again):
            for d in dirs:
                if os.path.islink(os.path.join(root, d)):
                    raise OSError(errno.EINVAL, "a linked folder would be left out; stage it by its own path",
                                  os.path.join(root, d))
            out = dst / Path(root).relative_to(src)
            folders.append(out)
            pairs += [(Path(root) / name, out / name) for name in names]
    else:
        pairs.append((src, dst))
    if not pairs:
        raise FileNotFoundError(errno.ENOENT, "holds no file; nothing was staged", str(src))
    todo = []
    for a, b in pairs:
        if os.path.lexists(b):
            if b.exists() and _same(retry(os.stat, a, **again), b.stat()):
                continue
            if b.is_dir() or not overwrite:
                raise FileExistsError(errno.EEXIST, f"already there and not the same as {a}; nothing copied", str(b))
        todo.append((a, b))
    for f in folders:
        f.mkdir(parents=True, exist_ok=True)
    return len(todo), sum(_copy(a, b, tries, sleep, say, overwrite) for a, b in todo)


def _raise(exc):
    raise exc


def _seconds(text):
    v = float(text)
    if not (math.isfinite(v) and v >= 0):
        raise argparse.ArgumentTypeError(f"{text}: give a number of seconds")
    return v


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.mountsafe", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("wait", help="exit 0 once every path stats and lists, 75 if not in time")
    w.add_argument("paths", nargs="+")
    w.add_argument("--timeout", type=_seconds, default=WAIT_S, help="seconds to keep retrying")
    s = sub.add_parser("stage", help="copy a file or folder to local disk, each file retried")
    s.add_argument("src")
    s.add_argument("dst")
    s.add_argument("--tries", type=int, default=8, help="calls per file before giving up")
    s.add_argument("--overwrite", action="store_true", help="replace files at DST that differ from SRC's")
    a = p.parse_args(argv)

    def say(m):
        print(m, file=sys.stderr)

    try:
        if a.cmd == "wait":
            return 0 if ready(a.paths, a.timeout, say=say) else EX_TEMPFAIL
        n, b = stage(a.src, a.dst, a.tries, say=say, overwrite=a.overwrite)
        print(f"kit mountsafe: staged {n} files, {b / 1e6:.1f} MB, into {a.dst}")
        return 0
    except OSError as exc:
        print(f"kit mountsafe: {exc}", file=sys.stderr)
        return EX_TEMPFAIL if transient(exc) else 1


if __name__ == "__main__":
    sys.exit(main())
