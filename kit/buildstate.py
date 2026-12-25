"""Resumable state for long builds that run where they can be killed (python -m kit buildstate).

A build that writes its result once, at the end, loses everything when its machine stops. A build made of independent
units (one file per tile, one row per region, one shard per volume chunk) can record each unit as it finishes and
pick up where it stopped:

    import sys
    from kit.buildstate import Build
    b = Build("STATE", build_id="tiles-1", config={"tiles": TILES})
    for key in b.pending(TILES):                     # skips units already done; stops before the deadline
        with b.output(key, f"rows/{key}.json") as tmp:   # written under a temporary name, then renamed and hashed
            write_rows(tmp, key)
        b.done(key)                                  # the unit's marker names its outputs with size and sha256
    if not b.complete(TILES):
        sys.exit(b.EXIT_RESUME)                      # 75: stopped early; run the same command again to continue
    b.merge(TILES, "all.jsonl")                      # the units' outputs joined in key order, atomically

A unit is done only when its marker is whole and every output it names still has its recorded size and sha256, so a
half-written output or a damaged marker makes the unit run again rather than be trusted. The folder records the build
id and a hash of its config; a folder of another build or config is refused, and so is a folder that holds files but
no build. The deadline comes from `deadline=`, else KIT_BUILD_DEADLINE (epoch seconds); `budget_s=` from the start
counts when it ends earlier. pending() stops yielding once less than `reserve_s` is left, so the build can exit cleanly
instead of being killed in the middle of a unit. Standard library only.

    python -m kit buildstate status DIR [--json]     # units done, outputs that no longer check, the build's identity
    python -m kit buildstate run --state DIR --budget-s 1500 -- CMD ...   # run CMD with KIT_BUILD_DEADLINE set;
                                                     #   exit 75 from CMD means "stopped early: run me again"
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEADLINE_ENV = "KIT_BUILD_DEADLINE"
EXIT_RESUME = 75            # EX_TEMPFAIL: the build stopped before its deadline and resumes when run again
IDENTITY = "build.json"
UNITS = "units"
RESERVE_S = 60.0


class BuildError(RuntimeError):
    """The state folder belongs to somebody else, or a unit's output was not written or has a name in use."""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def config_sha256(config):
    """sha256 of the config as sorted JSON; anything JSON does not know goes in as its str()."""
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()


def _tmp(path):
    """A temporary name beside path that no other run has used. The process id alone is not enough: in containers a
    restarted run often gets the same one, and would take the half file of the killed run for its own."""
    return path.with_name(f".{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")


def _atomic_json(path, doc):
    path = Path(path)
    tmp = _tmp(path)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _seconds(v, what):
    """v as a finite number; None for None or an empty string; BuildError for anything else."""
    if v is None or v == "":
        return None
    try:
        out = float(v)
    except (TypeError, ValueError):
        out = math.nan
    if not math.isfinite(out):
        raise BuildError(f"{what} {v!r}: not a number of seconds")
    return out


def _marker_sha(m):
    return config_sha256({k: v for k, v in m.items() if k != "marker_sha256"})


def _marker_ok(m, key):
    """A marker is trusted only whole: its own hash matches. Without that, one flipped byte in the word "outputs"
    makes a marker that names no outputs, and the unit silently drops out of the merged file."""
    return (isinstance(m, dict) and m.get("key") == str(key) and isinstance(m.get("outputs"), list)
            and m.get("marker_sha256") == _marker_sha(m))


def safe_key(key):
    """The key as a file name; BuildError for one that is not a plain name."""
    s = str(key)
    if not s or s in (".", "..") or "/" in s or "\\" in s or "\0" in s:
        raise BuildError(f"unit key {key!r}: give a plain name (no '/', not '.' or '..')")
    return s


class Build:
    """One build's state in folder `root`: identity, one marker per finished unit, outputs under root."""

    EXIT_RESUME = EXIT_RESUME

    def __init__(self, root, build_id, config=None, deadline=None, budget_s=None, reserve_s=RESERVE_S,
                 clock=time.time, environ=None):
        env = os.environ if environ is None else environ
        self.root = Path(root)
        self.clock = clock
        self.build_id = str(build_id)
        self.config_sha = config_sha256(config if config is not None else {})
        d = _seconds(deadline, "deadline")
        if d is None:
            d = _seconds(env.get(DEADLINE_ENV), DEADLINE_ENV)
        budget_s = _seconds(budget_s, "budget_s")
        if budget_s is not None:
            b = clock() + budget_s
            d = b if d is None else min(d, b)
        self.deadline = d
        self.reserve_s = _seconds(reserve_s, "reserve_s") or 0.0
        self.stopped_early = False
        self._outputs = {}          # unit key -> the outputs written since it started
        self._owner = {}            # output path -> the unit that wrote it, as far as this process has seen
        self._claim()
        self._owner.update(self._marked())

    # ------------------------------------------------------------------ identity
    def _claim(self):
        """Take the folder for this build, or check that it is this build's already. Nothing is written before that."""
        p = self.root / IDENTITY
        mine = {"build_id": self.build_id, "config_sha256": self.config_sha}
        if not self.root.exists() or self.root.is_dir() and not self._holds_anything():
            (self.root / UNITS).mkdir(parents=True, exist_ok=True)
            _atomic_json(p, dict(mine, created=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if self._any_marker():
                _atomic_json(p, dict(mine, rewritten=True))      # a damaged identity beside this build's own markers
                return
            raise BuildError(f"{self.root} holds files but no build this tool can read: give an empty folder") from None
        if not isinstance(old, dict) or "build_id" not in old or "config_sha256" not in old:
            raise BuildError(f"{self.root} holds files but no build this tool can read: give an empty folder")
        if old["build_id"] != self.build_id or old["config_sha256"] != self.config_sha:
            raise BuildError(f"{self.root} holds build {old.get('build_id')!r} with another config or id; a resumed "
                             "build keeps its id and config: give this build its own state folder")
        (self.root / UNITS).mkdir(exist_ok=True)

    def _holds_anything(self):
        """True unless the folder is empty, or holds only what a run killed while it claimed the folder left there."""
        units = self.root / UNITS
        return any(not (p.name.startswith(f".{IDENTITY}.tmp-") or p == units and p.is_dir() and not any(p.iterdir()))
                   for p in self.root.iterdir())

    def _any_marker(self):
        """True when a whole marker of this very build is in the folder."""
        for f in (self.root / UNITS).glob("*.json"):
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if _marker_ok(m, f.stem) and (m.get("build_id"), m.get("config_sha256")) == (self.build_id, self.config_sha):
                return True
        return False

    def _marked(self):
        """{output path: unit} from every whole marker in the folder, so a restarted build knows each name's owner."""
        out = {}
        for f in sorted((self.root / UNITS).glob("*.json")):
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if _marker_ok(m, f.stem):
                out.update({o["path"]: m["key"] for o in m["outputs"] if isinstance(o, dict) and "path" in o})
        return out

    # ------------------------------------------------------------------ time
    def time_left(self):
        return None if self.deadline is None else self.deadline - self.clock()

    def near_deadline(self):
        left = self.time_left()
        return left is not None and left <= self.reserve_s

    # ------------------------------------------------------------------ units
    def _marker(self, key):
        return self.root / UNITS / f"{safe_key(key)}.json"

    def path(self, rel):
        """The full path of an output; BuildError when it leaves the folder or is one of the state's own files."""
        root, p = self.root.resolve(), (self.root / rel).resolve()
        if root not in p.parents:
            raise BuildError(f"output {rel!r} is outside the state folder {self.root}")
        if p == root / IDENTITY or p == root / UNITS or root / UNITS in p.parents:
            raise BuildError(f"output {rel!r} is a name the state itself uses: choose another")
        return p

    def is_done(self, key):
        """True when the unit's marker is this build's and every output it names checks (size and sha256)."""
        try:
            m = json.loads(self._marker(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not _marker_ok(m, key) or m.get("build_id") != self.build_id or m.get("config_sha256") != self.config_sha:
            return False
        for o in m["outputs"]:
            try:
                p = self.path(o["path"])
                if p.stat().st_size != o["bytes"] or _sha256(p) != o["sha256"]:
                    return False
            except (OSError, KeyError, BuildError):
                return False
        for o in m["outputs"]:
            self._owner[o["path"]] = str(key)
        return True

    def pending(self, keys):
        """Yield each key not yet done, in order; stop (stopped_early) once the deadline's reserve is reached."""
        started = 0
        for k in keys:
            if self.is_done(k):
                continue
            self._outputs.pop(str(k), None)
            if self.near_deadline():
                self.stopped_early = True
                print(f"kit buildstate: stopping before the deadline ({self.time_left():.0f} s left); " +
                      ("run the same command again to continue" if started else
                       f"no unit was started: give it more time than the {self.reserve_s:g} s it keeps in reserve"),
                      flush=True)
                return
            started += 1
            yield k

    @contextlib.contextmanager
    def output(self, key, rel):
        """A temporary path for one of the unit's outputs; on a clean exit it is renamed to root/rel and hashed. It
        replaces what an earlier try of the same unit left there; a name another unit has written is refused."""
        dst = self.path(rel)
        name = str(dst.relative_to(self.root.resolve()))
        if os.path.lexists(dst):                    # rare: look again, in case the folder changed since it was opened
            self._owner.update(self._marked())
        if self._owner.get(name, str(key)) != str(key):
            raise BuildError(f"output {rel!r} belongs to unit {self._owner[name]!r} already: give each unit its own")
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = _tmp(dst)
        try:
            yield str(tmp)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise
        if not tmp.is_file():
            raise BuildError(f"unit {key}: nothing was written to {tmp}")
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, dst)
        self._owner[name] = str(key)
        self._outputs.setdefault(str(key), []).append(
            {"path": name, "bytes": dst.stat().st_size, "sha256": _sha256(dst)})

    def done(self, key, **info):
        """Record unit `key` as finished with the outputs written through output() since it started."""
        outs = self._outputs.pop(str(key), [])
        for old in {str(p.relative_to(self.root.resolve())) for p in self.outputs(key)} - {o["path"] for o in outs}:
            if self._owner.get(old) == str(key):    # a name this unit no longer uses is free again
                del self._owner[old]
        m = dict(info, key=str(key), build_id=self.build_id, config_sha256=self.config_sha, outputs=outs,
                 at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        m["marker_sha256"] = _marker_sha(m)
        _atomic_json(self._marker(key), m)

    def outputs(self, key):
        """The paths of a finished unit's outputs; [] when its marker is not whole."""
        try:
            m = json.loads(self._marker(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [self.path(o["path"]) for o in m["outputs"]] if _marker_ok(m, key) else []

    def complete(self, keys):
        """True when every unit is done and still checks."""
        return all(self.is_done(k) for k in keys)

    def merge(self, keys, rel):
        """Join every unit's outputs, in key order, into root/rel atomically; returns its path. Refuses an
        incomplete build, units without any output, and a rel that is the output of any unit. An earlier merge of the same name is replaced."""
        keys = list(keys)
        missing = [k for k in keys if not self.is_done(k)]
        if missing:
            raise BuildError(f"{len(missing)} units not done (first {missing[0]!r}): nothing merged")
        dst = self.path(rel)
        parts = [p for k in keys for p in self.outputs(k)]
        if not parts:
            raise BuildError("no unit, or none with an output: nothing merged")
        if str(dst.relative_to(self.root.resolve())) in {**self._owner, **self._marked()}:
            raise BuildError(f"merge into {rel!r} would replace a unit's output: choose another name")
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = _tmp(dst)
        with open(tmp, "wb") as out:
            for p in parts:
                with open(p, "rb") as f:
                    shutil.copyfileobj(f, out, 1 << 20)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, dst)
        return dst


def status(root):
    """The build in a state folder: its identity (None when there is none), and which units still check."""
    root = Path(root)
    try:
        ident = json.loads((root / IDENTITY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ident = None
    rows = []
    for m in sorted((root / UNITS).glob("*.json")) if (root / UNITS).is_dir() else []:
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows.append({"key": m.stem, "ok": False, "why": "marker unreadable"})
            continue
        if not _marker_ok(d, m.stem):
            rows.append({"key": m.stem, "ok": False, "why": "marker damaged (its own sha256 differs)"})
            continue
        bad = []
        for o in d["outputs"]:
            p = root / o.get("path", "")
            try:
                if p.stat().st_size != o.get("bytes") or _sha256(p) != o.get("sha256"):
                    bad.append(o.get("path"))
            except OSError:
                bad.append(o.get("path"))
        rows.append({"key": d.get("key", m.stem), "ok": not bad, "why": ("outputs differ: " + ", ".join(bad)) if bad else ""})
    return {"root": str(root), "identity": ident, "units": len(rows), "ok": sum(r["ok"] for r in rows),
            "bad": [r for r in rows if not r["ok"]]}


def run_budgeted(state, budget_s, command, run=subprocess.call, clock=time.time):
    """Run command with KIT_BUILD_DEADLINE set budget_s from now; its exit code (128 + N for a signal N, 127 when it
    cannot start). The command opens the state folder itself; `state` is only named in the message."""
    budget_s = _seconds(budget_s, "budget_s") or 0.0
    env = dict(os.environ, **{DEADLINE_ENV: f"{clock() + budget_s:.3f}"})
    try:
        code = run(command, env=env)
    except OSError as exc:
        print(f"kit buildstate: cannot start {command[0]!r}: {exc}", file=sys.stderr)
        return 127
    code = 128 - code if code < 0 else code
    if code == EXIT_RESUME:
        print(f"kit buildstate: stopped before its {budget_s:.0f} s budget with its state in {state}; run the same "
              "command again to continue", flush=True)
    return code


def add_arguments(p):
    sub = p.add_subparsers(dest="buildstate_cmd", required=True)
    s = sub.add_parser("status", help="units done and outputs that no longer check")
    s.add_argument("dir")
    s.add_argument("--json", action="store_true")
    r = sub.add_parser("run", help="run a build command with KIT_BUILD_DEADLINE set; exit 75 means run it again")
    r.add_argument("--state", required=True, help="the build's state folder, for the message")
    r.add_argument("--budget-s", type=float, required=True,
                   help="seconds the build may run; leave a margin under the machine's limit (1500 for 30 minutes)")
    r.add_argument("command", nargs=argparse.REMAINDER)


def run(args):
    if args.buildstate_cmd == "status":
        s = status(args.dir)
        if args.json:
            print(json.dumps(s, indent=1))
        else:
            ident = s["identity"] or {}
            print(f"{s['root']}: build {ident.get('build_id', '?')}; {s['ok']} of {s['units']} units check")
            for b in s["bad"]:
                print(f"  {b['key']}: {b['why']}")
        if not s["identity"]:
            print(f"kit buildstate: {s['root']} holds no build", file=sys.stderr)
            return 2
        if not s["units"]:
            print(f"kit buildstate: {s['root']} has no finished unit yet; nothing was checked", file=sys.stderr)
            return 2
        return 0 if not s["bad"] else 1
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not cmd:
        print("kit buildstate: give the command after --", file=sys.stderr)
        return 2
    try:
        return run_budgeted(args.state, args.budget_s, cmd)
    except BuildError as exc:
        print(f"kit buildstate: {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit buildstate", description=__doc__.split("\n\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
