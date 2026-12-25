"""Carry torch.compile's caches between short-lived machines (python -m kit.compilecache).

A job that calls torch.compile compiles its model again on every fresh machine, while a paid GPU waits. Inductor and
Triton already keep content-addressed caches on disk (the FX graph cache, the AOTAutograd cache and Triton's kernel
cache), so a job that starts with the files an earlier job left behind loads its compiled code instead of building it
again. This tool carries those files between jobs through a store folder, normally on a storage mount.

  python -m kit.compilecache run --store DIR [--key-extra TEXT] [--allow-frozen] -- COMMAND ...
  python -m kit.compilecache status --store DIR [--json]
  python -m kit.compilecache key [--python PY] [--key-extra TEXT] [--json]
  python -m kit.compilecache prune --store DIR [--cap-mb N] [--dry-run]

`run` makes a fresh local folder under $TMPDIR (one per process), points TORCHINDUCTOR_CACHE_DIR and TRITON_CACHE_DIR
there, unpacks every shard of the store's key folder into it, runs COMMAND, and passes COMMAND's exit code through.
After a run that exited 0 and left cache files the restore did not supply (a cold run, or a run whose graph changed),
it writes those files as one new shard: a tar named by the hash of its contents, copied to a .part name in the key
folder, then renamed. A run that hit the cache for everything writes nothing. Two jobs that save at once write two
shards, and the next restore merges both. Each shard is checked against its name when it is restored, so a cut-off or
damaged shard is skipped whole. A missing or unreadable store is a cold start and a failed save only a note: the
command always runs, unless the run is refused as frozen (below).

Use only a store that you alone, or people you trust, can write to: the files are compiled code and Python pickles,
and a job that loads them runs them. The hash in a shard's name catches damage, not a hostile file.

The key folder names the torch, Triton, CUDA (or ROCm) and Python versions and the GPU model and compute capability
(or cpu with the machine and vector instruction set), read by a small probe in COMMAND's Python that never imports
torch, plus a digest of --key-extra when given (such as the commit of your model code). Inside a key, Inductor's and
Triton's own keys decide what a graph may reuse, so the cache should change the compile time and not the numbers;
scripts/compilecache/ccbench.py checks that on your machine.

A run whose name holds heldout, sealed or frozen (from --run, or the KIT_RUN variable) is refused unless
--allow-frozen is given: a frozen run fixes its code and environment, so a cache is a change its plan must allow.
"""
import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

DEFAULT_CAP_MB = 2048               # prune's default cap over every key of a store
COMPACT_AT = 32                     # a writer that restored this many shards or more writes one compacted shard
FROZEN_WORDS = ("heldout", "sealed", "frozen")
SHARD_RE = re.compile(r"^shard-([0-9a-f]{32})\.tar$")
# _place's temporary names, the only .part files prune may remove
PART_RE = re.compile(r"^\.(?:shard-[0-9a-f]{32}\.tar|key\.json)\.[0-9]+\.[0-9a-f]{8}\.part$")
LOCAL_MARK = ".compilecache"          # an empty file in a --local folder: this tool made it
CACHE_PARTS = ("inductor", "triton")  # the two folders env_for() makes; nothing else is read, saved or unpacked
KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
KEY_MAX = 180                       # a longer key is cut and given a digest, so it stays a valid file name
STALE_PART_S = 3600                 # a .part file this old is a writer that died mid-copy
EXIT_REFUSED = 2                    # refused or no command: COMMAND did not run
EXIT_NOT_STARTED = 127              # COMMAND could not be started
KEY_FILE = "key.json"
CACHE_DIRS = ("TORCHINDUCTOR_CACHE_DIR", "TRITON_CACHE_DIR")
CACHE_SWITCHES = ("TORCHINDUCTOR_FX_GRAPH_CACHE", "TORCHINDUCTOR_AUTOGRAD_CACHE")

# The probe runs in COMMAND's Python and prints one JSON line. It never imports torch (so it never touches CUDA
# before COMMAND does and costs well under a second): versions come from package metadata, CUDA's from
# torch/version.py read as text, the GPU from nvidia-smi.
PROBE = r'''
import importlib.metadata as M, importlib.util as U, json, os, platform, re, subprocess, sys
def ver(*names):
    for n in names:
        try:
            return M.version(n)
        except Exception:
            pass
    return None
out = {"python": "%d.%d" % sys.version_info[:2], "machine": platform.machine(), "torch": ver("torch"),
       "triton": ver("triton", "pytorch-triton", "pytorch-triton-rocm", "triton-xpu"), "cuda": None, "hip": None,
       "gpu": None, "cc": None, "cpu_isa": None}
try:
    spec = U.find_spec("torch")
    if spec is not None and spec.submodule_search_locations:
        txt = open(os.path.join(list(spec.submodule_search_locations)[0], "version.py")).read()
        for k in ("cuda", "hip"):
            m = re.search(r"^%s\s*(?::[^=\n]*)?=\s*['\"]([^'\"]+)['\"]" % k, txt, re.M)
            out[k] = m.group(1) if m else None
except Exception:
    pass
for q in ("name,compute_cap", "name"):
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=" + q, "--format=csv,noheader"], capture_output=True,
                           text=True, timeout=30)
    except Exception:
        break
    lines = [l for l in r.stdout.splitlines() if l.strip()]
    if r.returncode == 0 and lines:
        parts = [p.strip() for p in lines[0].split(",")]
        out["gpu"] = parts[0]
        out["cc"] = parts[1] if len(parts) > 1 else None
        break
if out["gpu"] is None:
    flags = ""
    try:
        for l in open("/proc/cpuinfo"):
            if l.startswith("flags"):
                flags = " " + l.split(":", 1)[-1].strip() + " "
                break
    except Exception:
        pass
    out["cpu_isa"] = ("avx512" if " avx512f " in flags else "avx2" if " avx2 " in flags else
                      "neon" if " asimd " in flags or platform.machine() in ("arm64", "aarch64") else "base")
print(json.dumps(out))
'''


class CompileCacheRefused(Exception):
    """The cache was refused for this run (a heldout, sealed or frozen run without allow_frozen)."""


def _say(msg):
    print(f"compilecache: {msg}", file=sys.stderr, flush=True)


def _slug(text):
    return re.sub(r"[^A-Za-z0-9.]+", "-", str(text)).strip("-") or "unknown"


def _sha(text, n=8):
    return hashlib.sha256(str(text).encode()).hexdigest()[:n]


def frozen_run(run):
    """True when the run name holds heldout, sealed or frozen (any case)."""
    return bool(run) and any(w in str(run).lower() for w in FROZEN_WORDS)


def check_run(run, allow_frozen=False):
    """Raise CompileCacheRefused for a frozen-looking run name, unless allow_frozen; returns the run name or None."""
    if frozen_run(run) and not allow_frozen:
        raise CompileCacheRefused(
            f"run {run!r} is named heldout, sealed or frozen: a frozen run fixes its code and environment, so the "
            "compile cache stays off; pass --allow-frozen (allow_frozen=True) if its plan allows it")
    return run or None


def check_key(key):
    """Raise ValueError unless key is one safe folder name (letters, digits, dot, dash, underscore)."""
    if not isinstance(key, str) or not KEY_RE.match(key) or key in (".", ".."):
        raise ValueError(f"not a valid key: {key!r} (letters, digits, '.', '_' and '-' only, at most 200)")
    return key


def resolve_python(command=None, python=None):
    """The Python whose torch the key describes: python if given, else COMMAND's first word when it is a Python
    (python, python3, python3.12, a venv's bin/python), else this interpreter."""
    if python:
        return python
    if command:
        first = command[0]
        if re.match(r"^python[0-9.]*$", os.path.basename(first)):
            return shutil.which(first) or first
    return sys.executable


def probe(python=None, timeout=60):
    """The facts the key is made of, read in python (default this interpreter) by PROBE; {} if the probe fails.
    Runs in a scratch folder so no module beside the caller is picked up."""
    python = python or sys.executable
    with tempfile.TemporaryDirectory(prefix="compilecache-probe-") as cwd:
        try:
            r = subprocess.run([python, "-c", PROBE], capture_output=True, text=True, timeout=timeout, cwd=cwd)
        except (OSError, subprocess.SubprocessError):
            return {}
    if r.returncode != 0:
        return {}
    try:
        facts = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}
    return facts if isinstance(facts, dict) else {}


def key_from_facts(facts, extra=None):
    """The key folder's name: torch, Triton, CUDA (or ROCm) and Python versions, then the GPU model and compute
    capability, or cpu with the machine and vector ISA, then x, a short slug of extra and its digest when extra is
    given. None when torch is not installed there."""
    if not facts or not facts.get("torch"):
        return None
    parts = [f"torch{facts['torch']}", f"triton{facts.get('triton') or 'none'}"]
    parts.append(f"rocm{facts['hip']}" if facts.get("hip") else f"cuda{facts.get('cuda') or 'none'}")
    parts.append(f"py{facts.get('python') or 'unknown'}")
    if facts.get("gpu"):
        parts.append(facts["gpu"])
        if facts.get("cc"):
            parts.append(f"sm{facts['cc']}")
    else:
        parts += ["cpu", facts.get("machine") or "unknown", facts.get("cpu_isa") or "unknown"]
    if extra:
        parts += ["x", _slug(extra)[:40], _sha(extra)]
    key = "-".join(_slug(p) for p in parts)
    return key if len(key) <= KEY_MAX else f"{key[:KEY_MAX - 9]}-{_sha(key)}"


def env_for(local_dir, environ=None):
    """The variables that point Inductor and Triton at local_dir, and switch the FX graph and AOTAutograd caches on
    unless environ (default os.environ) already sets them (a caller that set one to 0 keeps it off)."""
    environ = os.environ if environ is None else environ
    local_dir = Path(local_dir)
    out = {"TORCHINDUCTOR_CACHE_DIR": str(local_dir / "inductor"), "TRITON_CACHE_DIR": str(local_dir / "triton")}
    for k in CACHE_SWITCHES:
        if k not in environ:
            out[k] = "1"
    return out


def _skip(rel):
    """Lock files, temporary files, bytecode and Triton's in-flight folders are never saved."""
    for part in rel.split("/"):
        if part in ("locks", "__pycache__") or part.startswith(("tmp.pid_", ".stage-")) \
                or part.endswith((".lock", ".tmp", ".part")):
            return True
    return False


def scan(local_dir):
    """{relative path: size} of the cache files under local_dir's inductor and triton folders (symbolic links and
    skipped files left out)."""
    root, out = Path(local_dir), {}
    for dirpath, dirnames, filenames in (w for part in CACHE_PARTS for w in os.walk(root / part)):
        for f in filenames:
            p = Path(dirpath) / f
            rel = p.relative_to(root).as_posix()
            if _skip(rel) or p.is_symlink():
                continue
            try:
                out[rel] = p.stat().st_size
            except OSError:
                pass
    return out


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def content_digest(root, rels):
    """The shard name's hash: sha256 over each relative path and its file's sha256, in sorted order (32 hex)."""
    h = hashlib.sha256()
    for rel in sorted(rels):
        h.update(rel.encode() + b"\0" + _file_sha(Path(root) / rel).encode() + b"\n")
    return h.hexdigest()[:32]


def list_shards(key_dir):
    """[(path, size, mtime)] of the shards in key_dir, newest first; [] when it is missing or unreadable."""
    out = []
    try:
        entries = list(os.scandir(key_dir))
    except OSError:
        return out
    for e in entries:
        if not SHARD_RE.match(e.name):
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        out.append((Path(e.path), st.st_size, st.st_mtime))
    out.sort(key=lambda t: (-t[2], t[0].name))
    return out


def _safe_members(tf):
    """Regular files under inductor/ or triton/ only; anything else marks the shard as not ours."""
    members = tf.getmembers()
    for m in members:
        name = m.name
        if (not m.isreg() or name.startswith("/") or ".." in name.split("/") or _skip(name)
                or name.split("/")[0] not in CACHE_PARTS):
            raise tarfile.TarError(f"unexpected member {name!r}")
    return members


def _unpack(shard, stage):
    """Extract one shard into stage and check it against its name; returns the relative paths or raises."""
    m = SHARD_RE.match(shard.name)
    if not m:
        raise tarfile.TarError("not a shard name")
    with tarfile.open(shard, "r:") as tf:
        members = _safe_members(tf)
        if hasattr(tarfile, "data_filter"):
            tf.extractall(stage, members=members, filter="data")
        else:                                                   # Python before the extraction filters
            for mem in members:
                tf.extract(mem, stage)
    rels = [mem.name for mem in members]
    if content_digest(stage, rels) != m.group(1):
        raise tarfile.TarError("contents do not match the shard's name")
    return rels


def check_local(local_dir):
    """Take local_dir for a cache: it must be missing, empty, or carry the mark an earlier run left in it (LOCAL_MARK).
    ValueError otherwise: files under its inductor and triton folders are replaced by the store's and copied to the
    store, and a folder of that name may be somebody's source tree."""
    d = Path(local_dir)
    if d.is_symlink() or os.path.lexists(d) and not d.is_dir():
        raise ValueError(f"{d}: not a folder of its own; give --local a new name")
    names = sorted(e.name for e in os.scandir(d)) if d.is_dir() else []
    if names and LOCAL_MARK not in names:
        raise ValueError(f"{d}: holds files and is no cache of this tool (such as {names[0]}); give --local a new or "
                         "empty folder")
    d.mkdir(parents=True, exist_ok=True)
    (d / LOCAL_MARK).touch()
    return d


def restore(key_dir, local_dir, say=_say):
    """Unpack every shard of key_dir into local_dir, newest last so it wins; each shard is extracted to a staging
    folder and checked against its name first, so a torn or corrupt shard is skipped whole. Never raises for a
    missing, unreadable or corrupt store. Returns {key_dir, hit, shards, read, corrupt, files, bytes, restore_s,
    manifest}."""
    t0, local_dir = time.time(), Path(local_dir)
    local_dir.mkdir(parents=True, exist_ok=True)
    read, corrupt = [], []
    for shard, _size, _mtime in reversed(list_shards(key_dir)):
        stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=local_dir))
        try:
            rels = _unpack(shard, stage)
            for rel in rels:
                dst = local_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(stage / rel, dst)
            read.append(shard.name)
        except (OSError, EOFError, OverflowError, tarfile.TarError, ValueError) as exc:  # Overflow: a damaged timestamp
            corrupt.append(shard.name)
            say(f"skipped shard {shard.name}: {type(exc).__name__}: {exc}")
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    manifest = scan(local_dir)
    out = {"key_dir": str(key_dir), "hit": bool(read), "shards": len(read), "read": read, "corrupt": corrupt,
           "files": len(manifest), "bytes": sum(manifest.values()), "restore_s": round(time.time() - t0, 3),
           "manifest": manifest}
    say(f"{Path(key_dir).name}: " + (f"restored {len(read)} shard(s), {len(manifest)} files, "
                                     f"{out['bytes'] / 1e6:.1f} MB in {out['restore_s']:.1f} s" if read
                                     else "cold start (no readable shard)"))
    return out


def _tar(root, rels, dest):
    """A plain tar of root's rels, owners and modes normalized, so equal contents give equal shards."""
    def norm(ti):
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        ti.mode = 0o755 if ti.mode & 0o111 else 0o644
        return ti
    with tarfile.open(dest, "w:", format=tarfile.PAX_FORMAT) as tf:
        for rel in sorted(rels):
            tf.add(Path(root) / rel, arcname=rel, recursive=False, filter=norm)


def _place(src, final):
    """Copy src to final through a .part name and a rename; on a mount that cannot rename, copy straight over
    (a reader that catches it torn skips it, since its contents will not match its name). True when renamed."""
    part = final.parent / f".{final.name}.{os.getpid()}.{os.urandom(4).hex()}.part"
    shutil.copyfile(src, part)
    try:
        os.replace(part, final)
        return True
    except OSError:
        shutil.copyfile(src, final)
        with contextlib.suppress(OSError):
            part.unlink()
        return False


def _write_key_file(key_dir, info):
    """key.json beside the shards: what the key was made of. Written once (through a .part name), never replaced."""
    target = Path(key_dir) / KEY_FILE
    if target.exists():
        return
    fd, tmp = tempfile.mkstemp(prefix="compilecache-key-", suffix=".json", dir=os.environ.get("TMPDIR"))
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(info, fh, indent=1, sort_keys=True)
        _place(tmp, target)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def save(key_dir, local_dir, restored=None, compact_at=COMPACT_AT, key_info=None, say=_say):
    """Write the cache files that are new since restore (restored is restore()'s result) as one shard named by
    their contents: tar in $TMPDIR, copy to a .part name in key_dir, rename. A shard of the same name already there
    is left as it is, unless restore() found it corrupt. A writer that read compact_at shards or more, and still has
    every file restore() gave it, writes every file instead and then removes the shards it read (never ones written
    since by others). key_info, a dict, is written once as key_dir/key.json.
    When the new shard cannot be seen in the store afterwards at its full size, saved is False; before any shard is
    removed the new one is also read back and checked against its name. Never raises for a store error; returns {saved, reason, ...}."""
    t0, local_dir, key_dir = time.time(), Path(local_dir), Path(key_dir)
    restored = restored or {}
    base, now = restored.get("manifest") or {}, scan(local_dir)
    new = sorted(r for r, s in now.items() if base.get(r) != s)
    if not new:
        say(f"{key_dir.name}: nothing new to save")
        return {"saved": False, "reason": "no new entries", "new_files": 0}
    read = restored.get("read") or []
    compact = len(read) >= compact_at and all(r in now for r in base)       # else entries the command deleted would go
    rels = sorted(now) if compact else new
    tmp, existed, renamed = None, False, None
    try:
        digest = content_digest(local_dir, rels)
        name = f"shard-{digest}.tar"
        final = key_dir / name
        fd, tmp = tempfile.mkstemp(prefix="compilecache-", suffix=".tar.part", dir=os.environ.get("TMPDIR"))
        os.close(fd)
        _tar(local_dir, rels, tmp)
        size = os.path.getsize(tmp)
        key_dir.mkdir(parents=True, exist_ok=True)
        torn = name in (restored.get("corrupt") or ())          # restore() could not read it: write it anew
        if final.exists() and final.stat().st_size == size and not torn:
            existed = True                                      # the same contents, written by another job
            with contextlib.suppress(OSError):
                os.utime(final)
        else:
            renamed = _place(tmp, final)
        if key_info:
            with contextlib.suppress(OSError, TypeError, ValueError):
                _write_key_file(key_dir, key_info)
    except (OSError, tarfile.TarError) as exc:
        say(f"{key_dir.name}: not saved ({type(exc).__name__}: {exc})")
        return {"saved": False, "reason": f"{type(exc).__name__}: {exc}", "new_files": len(new)}
    finally:
        if tmp:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
    landed = False                                              # until the store shows the new shard, whole
    with contextlib.suppress(OSError):
        landed = final.stat().st_size == size
    if landed and compact:                                      # the old shards go next, so read the new one back
        landed = False
        with (contextlib.suppress(OSError, EOFError, OverflowError, ValueError, tarfile.TarError),
              tempfile.TemporaryDirectory(prefix="compilecache-check-", dir=os.environ.get("TMPDIR")) as stage):
            _unpack(final, Path(stage))
            landed = True
    if not landed:                                              # so the old shards stay
        why = "the new shard could not be confirmed in the store"
        say(f"{key_dir.name}: not saved ({why})")
        return {"saved": False, "reason": why, "new_files": len(new), "compacted": False, "removed": []}
    removed = []
    if compact:
        for old in read:
            if old != name:
                with contextlib.suppress(OSError):
                    (key_dir / old).unlink()
                    removed.append(old)
    say(f"{key_dir.name}: " + ("shard already in the store: " if existed else "saved ")
        + f"{name} ({len(rels)} files, {size / 1e6:.1f} MB" + (", compacted" if compact else "")
        + f") in {time.time() - t0:.1f} s")
    return {"saved": True, "shard": name, "existed": existed, "renamed": renamed, "new_files": len(new),
            "files": len(rels), "bytes": size, "compacted": compact, "removed": removed,
            "save_s": round(time.time() - t0, 3)}


def prune(store, cap_mb=DEFAULT_CAP_MB, keep=(), now=None, dry_run=False, say=_say):
    """Keep the newest shards over every key of store up to cap_mb (the newest always stays, and so do keep), and
    remove temporary files a dead writer left more than an hour ago. Only files with this tool's own names are
    touched. Only `prune` calls it; run and save never remove another key's shards. Returns the removed (or, with dry_run, removable) paths, relative to store."""
    if not (math.isfinite(cap_mb) and cap_mb >= 0):
        raise ValueError(f"cap {cap_mb} MB: give a number of 0 or more")
    store, now = Path(store), time.time() if now is None else now
    keep = {Path(k).resolve() for k in keep}
    try:
        keys = [Path(e.path) for e in os.scandir(store) if e.is_dir()]
    except OSError:
        return []
    shards, removed = [], []

    def drop(path):
        if not dry_run:
            path.unlink()
        removed.append(f"{path.parent.name}/{path.name}")

    for kd in keys:
        shards += list_shards(kd)
        with contextlib.suppress(OSError):
            for e in os.scandir(kd):
                if PART_RE.match(e.name) and now - e.stat().st_mtime > STALE_PART_S:
                    with contextlib.suppress(OSError):
                        drop(Path(e.path))
    shards.sort(key=lambda t: -t[2])
    total, cap = 0, cap_mb * 1024 * 1024
    for i, (path, size, _mtime) in enumerate(shards):
        total += size
        if i == 0 or total <= cap or path.resolve() in keep:
            continue
        with contextlib.suppress(OSError):
            drop(path)
    if removed:
        say(("would prune" if dry_run else "pruned") + f" {len(removed)} file(s) to keep the store under {cap_mb} MB")
    return removed


def status(store):
    """[{key, shards, bytes, newest, extra}] for each key folder of store that holds shards, newest first; []
    when the store is missing. extra is the --key-extra text from the key's key.json, or None."""
    try:
        keys = sorted(Path(e.path) for e in os.scandir(store) if e.is_dir())
    except OSError:
        return []
    rows = []
    for kd in keys:
        sh = list_shards(kd)
        if not sh:
            continue
        extra = None
        with contextlib.suppress(OSError, ValueError, AttributeError):
            extra = json.loads((kd / KEY_FILE).read_text()).get("extra")
        rows.append({"key": kd.name, "shards": len(sh), "bytes": sum(s for _, s, _ in sh),
                     "newest": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(sh[0][2])), "extra": extra})
    rows.sort(key=lambda r: r["newest"], reverse=True)
    return rows


@contextlib.contextmanager
def cache(store, run=None, key=None, key_extra=None, allow_frozen=False, python=None, read_only=False,
          local_root=None, keep_local=False, say=_say):
    """Restore, point this process's environment at the cache, yield the restore result, and on the way out save
    what is new when the block raised nothing. Enter it before importing torch (Inductor reads its cache switches at
    import). run defaults to KIT_RUN; a frozen-looking run raises CompileCacheRefused unless allow_frozen. When the
    key cannot be read (no torch, a failed probe) or the store fails, the block runs with no cache. The previous
    values of the four variables come back afterwards."""
    check_run(run if run is not None else os.environ.get("KIT_RUN"), allow_frozen)
    facts = {} if key else probe(python)
    key = check_key(key) if key else key_from_facts(facts, key_extra)
    if not key:
        say("no key (torch not found or the probe failed): running without the compile cache")
        yield {"hit": False, "key": None}
        return
    key_dir, local, info = Path(store) / key, None, None
    try:
        local = Path(tempfile.mkdtemp(prefix="compilecache-", dir=local_root or os.environ.get("TMPDIR")))
        info = dict(restore(key_dir, local, say=say), key=key, local_dir=str(local))
    except Exception as exc:                                    # never let the cache stop the work
        say(f"cache not used ({type(exc).__name__}: {exc})")
        if local is not None:
            shutil.rmtree(local, ignore_errors=True)
    if info is None:
        yield {"hit": False, "key": key}
        return
    old = {k: os.environ.get(k) for k in CACHE_DIRS + CACHE_SWITCHES}
    os.environ.update(env_for(local))
    ok = False
    try:
        yield info
        ok = True
    finally:
        try:
            if ok and not read_only:
                try:
                    info["save"] = save(key_dir, local, info, say=say,
                                        key_info={"key": key, "facts": facts, "extra": key_extra})
                except Exception as exc:
                    say(f"{key}: not saved ({type(exc).__name__}: {exc})")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            if not keep_local:
                shutil.rmtree(local, ignore_errors=True)


def run_command(command, env):
    """Run command with env and return its exit code (128 + N for a signal N, 127 when it cannot start), passing
    TERM, INT and HUP on to it."""
    if sys.stdout.isatty():
        from kit import termstyle                      # the Scrolls look
        if isinstance(sys.stdout, termstyle.StyledStream):
            try:
                code = termstyle.run(command, env=env)
            except OSError as exc:
                _say(f"cannot start {command[0]!r}: {exc}")
                return EXIT_NOT_STARTED
            return 128 - code if code < 0 else code
    try:
        proc = subprocess.Popen(command, env=env)
    except OSError as exc:
        _say(f"cannot start {command[0]!r}: {exc}")
        return EXIT_NOT_STARTED

    def forward(sig, _frame):
        with contextlib.suppress(OSError):
            proc.send_signal(sig)
    old = {}
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        with contextlib.suppress(ValueError, OSError):
            old[s] = signal.signal(s, forward)
    try:
        code = proc.wait()
    finally:
        for s, h in old.items():
            with contextlib.suppress(ValueError, OSError):
                signal.signal(s, h)
    return 128 - code if code < 0 else code


def run_cached(command, store, run=None, key=None, key_extra=None, allow_frozen=False, python=None,
               read_only=False, local=None, keep_local=False, say=_say):
    """The whole of `run`: refuse a frozen-looking run, restore, run command with the cache, save after a run that
    exited 0 and compiled something new. Returns (exit code, report dict). The command runs exactly once unless the
    run is refused (EXIT_REFUSED, nothing run); every store or probe failure is a note in the report."""
    t0 = time.time()
    run = run if run is not None else os.environ.get("KIT_RUN")
    report = {"run": run, "key": None, "store": str(store), "command": list(command)}
    try:
        check_run(run, allow_frozen)
    except CompileCacheRefused as exc:
        say(f"refused: {exc}")
        report.update(exit=EXIT_REFUSED, refused=str(exc))
        return EXIT_REFUSED, report
    local_dir, made, restored, env = None, False, None, dict(os.environ)
    try:
        facts = {} if key else probe(resolve_python(command, python))
        key = check_key(key) if key else key_from_facts(facts, key_extra)
        report.update(key=key, facts=facts, key_extra=key_extra)
        if not key:
            say("no key (torch not found or the probe failed): running without the compile cache")
        else:
            if local:
                local_dir = check_local(local)
            else:
                local_dir, made = Path(tempfile.mkdtemp(prefix="compilecache-", dir=os.environ.get("TMPDIR"))), True
            restored = restore(Path(store) / key, local_dir, say=say)
            report["restore"] = {k: v for k, v in restored.items() if k != "manifest"}
            env.update(env_for(local_dir, env))
            report["env"] = {k: env.get(k) for k in CACHE_DIRS + CACHE_SWITCHES}
    except Exception as exc:                                    # never let the cache stop the work
        say(f"cache not used ({type(exc).__name__}: {exc}): running cold without it")
        report["cache_error"] = f"{type(exc).__name__}: {exc}"
        restored, env = None, dict(os.environ)
    t1 = time.time()
    code = run_command(list(command), env)
    report.update(exit=code, command_s=round(time.time() - t1, 3))
    try:
        if restored is not None and not read_only:
            if code != 0:
                report["save"] = {"saved": False, "reason": f"exit {code}: a shard is saved only after exit 0"}
                say(f"{key}: not saved (the command exited {code})")
            else:
                report["save"] = save(Path(store) / key, local_dir, restored, say=say,
                                      key_info={"key": key, "facts": report.get("facts"), "extra": key_extra})
    except Exception as exc:
        say(f"{key}: not saved ({type(exc).__name__}: {exc})")
        report["save"] = {"saved": False, "reason": f"{type(exc).__name__}: {exc}"}
    finally:
        if made and not keep_local:
            shutil.rmtree(local_dir, ignore_errors=True)
    report["wall_s"] = round(time.time() - t0, 3)
    return code, report


def _write_report(path, report):
    if not path:
        return
    try:
        if os.path.lexists(path):
            old = json.loads(Path(path).read_text())
            if not isinstance(old, dict) or "store" not in old or "command" not in old:
                raise ValueError("a file that is not a report of this tool is there")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    except (OSError, ValueError) as exc:
        _say(f"report not written to {path} ({exc})")


def cmd_run(a):
    command = list(a.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        _say("give the command after --")
        return EXIT_REFUSED
    code, report = run_cached(command, a.store, run=a.run, key=a.key, key_extra=a.key_extra,
                              allow_frozen=a.allow_frozen, python=a.python, read_only=a.read_only,
                              local=a.local, keep_local=a.keep_local)
    _write_report(a.report, report)
    return code


def cmd_key(a):
    facts = probe(a.python)
    key = key_from_facts(facts, a.key_extra)
    if a.json:
        print(json.dumps({"key": key, "facts": facts, "key_extra": a.key_extra}, indent=1, sort_keys=True))
    else:
        print(key or "no key: torch is not installed for that Python, or the probe failed")
        for k, v in sorted(facts.items()):
            print(f"  {k}: {v}")
    return 0 if key else 1


def cmd_status(a):
    rows = status(a.store)
    if a.json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print(f"{a.store}: no shards")
        return 0
    total = sum(r["bytes"] for r in rows)
    print(f"{a.store}: {len(rows)} key(s), {total / 1e6:.1f} MB")
    for r in rows:
        print(f"  {r['key']}  {r['shards']} shard(s)  {r['bytes'] / 1e6:.1f} MB  newest {r['newest']}"
              + (f"  extra {r['extra']}" if r["extra"] else ""))
    return 0


def cmd_prune(a):
    removed = prune(a.store, a.cap_mb, dry_run=a.dry_run)
    print(("would remove" if a.dry_run else "removed") + f" {len(removed)} file(s)")
    for r in removed:
        print(f"  {r}")
    return 0


def _cap(text):
    v = float(text)
    if not (math.isfinite(v) and v >= 0):
        raise argparse.ArgumentTypeError(f"{text}: give a number of 0 or more")
    return v


def add_arguments(p):
    """Adds the run, status, key and prune subcommands."""
    sub = p.add_subparsers(dest="action", required=True)
    r = sub.add_parser("run", help="restore the cache, run COMMAND with it, save what is new after exit 0")
    r.add_argument("--store", required=True, help="the store folder, normally on a storage mount; only you or people you trust may write to it")
    r.add_argument("--key-extra", help="text added to the key (as a slug and a digest), such as the commit of your model code")
    r.add_argument("--allow-frozen", action="store_true", help="use the cache on a heldout, sealed or frozen run")
    r.add_argument("--run", help="the run name (default: KIT_RUN); heldout, sealed or frozen names are refused")
    r.add_argument("--key", help="the key folder's name (default: from a probe of COMMAND's Python)")
    r.add_argument("--python", help="the Python to probe (default: COMMAND's first word if a Python, else this one)")
    r.add_argument("--read-only", action="store_true", help="restore only; never write to the store")
    r.add_argument("--local", help="the local cache folder (default: a fresh one under $TMPDIR, removed after); must be new, empty or an earlier cache")
    r.add_argument("--keep-local", action="store_true", help="leave the fresh local folder in place")
    r.add_argument("--report", help="write a JSON report of the key, restore, save and exit code here (replaces an earlier report only)")
    r.add_argument("command", nargs=argparse.REMAINDER, help="-- then the command")
    r.set_defaults(func=cmd_run)
    s = sub.add_parser("status", help="list the store's keys, shards and sizes")
    s.add_argument("--store", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)
    k = sub.add_parser("key", help="print the key a Python's torch build would use")
    k.add_argument("--python", help="the Python to probe (default: this one)")
    k.add_argument("--key-extra", help="text added to the key, as run takes it")
    k.add_argument("--json", action="store_true")
    k.set_defaults(func=cmd_key)
    q = sub.add_parser("prune", help="keep the newest shards up to the cap")
    q.add_argument("--store", required=True)
    q.add_argument("--cap-mb", type=_cap, default=DEFAULT_CAP_MB)
    q.add_argument("--dry-run", action="store_true", help="list what would be removed; remove nothing")
    q.set_defaults(func=cmd_prune)


def main(argv=None):
    """Entry point for python -m kit.compilecache."""
    if sys.stdout.isatty():                            # the Scrolls look
        from kit import termstyle
        termstyle.script()
    p = argparse.ArgumentParser(prog="python -m kit.compilecache", description=__doc__.split("\n\n")[0])
    add_arguments(p)
    a = p.parse_args(sys.argv[1:] if argv is None else argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
