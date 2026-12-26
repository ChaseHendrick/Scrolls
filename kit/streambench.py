"""Measure a streaming step: what a run reads, holds and writes, and whether it repeats byte for byte.

Scroll volumes are too large for most local disks, so many tools read OME-Zarr chunks on demand. This module puts
numbers on one such step, against the baseline of downloading the volume first:

  measure   run a command and record wall time, CPU seconds, peak memory (the process tree's resident set and the
            cgroup's), bytes received and sent on the network (every interface but loopback: in a container that is
            the whole container's traffic) and the peak and final size of named folders (outputs, chunk caches)
  manifest  the sha256 of every file under a folder, with a digest over the sorted list
  compare   two manifests of runs from the same plan, and a control whose input was changed on purpose: PASS when the
            two runs are identical and the control differs; FAIL when the two runs differ; VOID when the control is
            identical too or only lacks files (a run that crashed), is missing, or a manifest is empty
  listing   the stored objects and bytes of one zarr level in an S3 bucket (ListObjectsV2), in total and inside a box
            of chunks: the bytes a download would move, without downloading them
  prefetch  a sparse local OME-Zarr holding only the chunks a render along a surface reads, fetched in parallel
  area      the surface area of a tifxyz mesh in cm2, so bytes read can be given per cm2 of surface

Memory and network numbers come from Linux's /proc and cgroup files; elsewhere they are 0 or null. An output file or
folder that already holds something else is refused. Standard library only.
"""

import argparse
import fnmatch
import hashlib
import json
import math
import os
import re
import secrets
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import resource
except ImportError:          # Windows has no resource module; every other command still has to load
    resource = None

S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


PREFETCH_MARK = ".streambench-prefetch.json"      # in a prefetch folder: whose volume it holds and whether it is whole


class StreamBenchError(RuntimeError):
    """An input or an output this module refuses."""


# ---------------------------------------------------------------- probes

def net_bytes(path="/proc/net/dev"):
    """(received, sent) bytes summed over every interface but loopback, or None when the file cannot be read."""
    try:
        lines = Path(path).read_text().splitlines()[2:]
    except OSError:
        return None
    rx = tx = 0
    for line in lines:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        if name.strip() == "lo":
            continue
        f = rest.split()
        if len(f) >= 9:
            rx += int(f[0])
            tx += int(f[8])
    return rx, tx


def _ppid_map(proc="/proc"):
    out = {}
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for n in names:
        if not n.isdigit():
            continue
        try:
            stat = Path(proc, n, "stat").read_text()
        except OSError:
            continue
        # the command name may hold spaces and parentheses: fields resume after the last ')'
        f = stat[stat.rfind(")") + 2:].split()
        if len(f) > 1:
            out[int(n)] = int(f[1])
    return out


def tree_rss(root, proc="/proc"):
    """Resident bytes of a process and all its descendants (VmRSS), 0 when none can be read."""
    pp = _ppid_map(proc)
    kids = {}
    for pid, parent in pp.items():
        kids.setdefault(parent, []).append(pid)
    total, todo, seen = 0, [root], set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        todo.extend(kids.get(pid, ()))
        try:
            for line in Path(proc, str(pid), "status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1]) * 1024
                    break
        except OSError:
            continue
    return total


def cgroup_memory(root="/sys/fs/cgroup"):
    """The cgroup's current memory use in bytes (v2 memory.current, else v1 usage), or None."""
    for rel in ("memory.current", "memory/memory.usage_in_bytes"):
        try:
            v = Path(root, rel).read_text().strip()
        except OSError:
            continue
        if v.isdigit():
            return int(v)
    return None


def dir_bytes(path):
    """Apparent size of every regular file under path (symlinks not followed); 0 for a missing path."""
    p = Path(path)
    if p.is_file():
        return p.stat().st_size
    total = 0
    for dirpath, _dirs, files in os.walk(p):
        for f in files:
            try:
                st = os.lstat(os.path.join(dirpath, f))
            except OSError:
                continue
            if not os.path.islink(os.path.join(dirpath, f)):
                total += st.st_size
    return total


# ---------------------------------------------------------------- measure

class Sampler:
    """Peaks of the process tree's resident set, the cgroup's memory and each watched folder's size, sampled every
    `every` seconds on a thread until stop()."""

    def __init__(self, pid, watch=(), every=1.0, rss=tree_rss, cgroup=cgroup_memory, size=dir_bytes):
        self.pid, self.watch, self.every = pid, [str(w) for w in watch], every
        self._rss, self._cg, self._size = rss, cgroup, size
        self.peak_rss = 0
        self.peak_cgroup = None
        self.peak_disk = {w: 0 for w in self.watch}
        self.peak_disk_total = 0
        self.samples = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def sample(self):
        self.samples += 1
        self.peak_rss = max(self.peak_rss, self._rss(self.pid))
        cg = self._cg()
        if cg is not None:
            self.peak_cgroup = cg if self.peak_cgroup is None else max(self.peak_cgroup, cg)
        total = 0
        for w in self.watch:
            b = self._size(w)
            self.peak_disk[w] = max(self.peak_disk[w], b)
            total += b
        self.peak_disk_total = max(self.peak_disk_total, total)

    def _run(self):
        while not self._stop.wait(self.every):
            self.sample()

    def start(self):
        self.sample()
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._thread.join()
        self.sample()


def measure(cmd, watch=(), every=1.0, env=None, cwd=None, stdout=None, stderr=None, label=None):
    """Run cmd and return its record: exit, wall_s, cpu seconds of the children, peak memory, network bytes in and
    out over the run, and each watched folder's size at the start, its peak and at the end."""
    if not (math.isfinite(every) and every > 0):
        raise StreamBenchError(f"every {every}: give a number of seconds above 0")
    if resource is None:
        raise StreamBenchError("measure needs Python's resource module, which Windows does not have; nothing was run")
    watch = [str(w) for w in watch]
    net0 = net_bytes()
    ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    start_disk = {w: dir_bytes(w) for w in watch}
    t0 = time.monotonic()
    proc = subprocess.Popen([str(c) for c in cmd], env=env, cwd=cwd, stdout=stdout, stderr=stderr)
    s = Sampler(proc.pid, watch, every).start()
    try:
        rc = proc.wait()
    finally:
        s.stop()
    wall = time.monotonic() - t0
    ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    net1 = net_bytes()
    rec = {"label": label, "cmd": [str(c) for c in cmd], "exit": rc, "wall_s": round(wall, 3),
           "cpu_user_s": round(ru1.ru_utime - ru0.ru_utime, 3), "cpu_sys_s": round(ru1.ru_stime - ru0.ru_stime, 3),
           "peak_tree_rss_bytes": s.peak_rss, "peak_cgroup_bytes": s.peak_cgroup,
           # the largest single child ever waited for by this process, not this run alone (KiB, but bytes on macOS)
           "maxrss_child_bytes": ru1.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
           "net_rx_bytes": None if net0 is None or net1 is None else net1[0] - net0[0],
           "net_tx_bytes": None if net0 is None or net1 is None else net1[1] - net0[1],
           "net_scope": "every interface but loopback, whole network namespace",
           "disk": {w: {"start": start_disk[w], "peak": s.peak_disk[w], "end": dir_bytes(w)} for w in watch},
           "disk_peak_total_bytes": s.peak_disk_total, "samples": s.samples, "every_s": every}
    return rec


# ---------------------------------------------------------------- manifests and the repeat check

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def manifest(root, exclude=()):
    """Every regular file under root (relative paths, '/' separated) with its size and sha256, the files left out
    by the exclude globs (matched against the relative path and the file name), and a digest over the sorted list.
    Symbolic links are not followed; those that no glob leaves out are named under "links". Every call gives a new
    "id", so that compare() can tell two manifests from two copies of one. StreamBenchError when a file or folder
    cannot be read, since a manifest without it could still compare as equal."""
    def unreadable(exc):
        raise StreamBenchError(f"{exc.filename}: cannot be read ({exc.strerror}); no manifest") from exc

    root = Path(root)
    if not root.is_dir():
        raise StreamBenchError(f"{root} is not a folder")
    files, skipped, links = {}, [], []
    for dirpath, dirs, names in os.walk(root, onerror=unreadable):
        for n in [d for d in dirs if Path(dirpath, d).is_symlink()] + names:
            p = Path(dirpath, n)
            try:
                mode = os.lstat(p).st_mode
            except OSError as exc:
                unreadable(exc)
            if not stat.S_ISLNK(mode) and not stat.S_ISREG(mode):
                continue
            rel = p.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(n, g) for g in exclude):
                skipped.append(rel)
                continue
            if p.is_symlink():
                links.append(rel)
                continue
            try:
                files[rel] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
            except OSError as exc:
                unreadable(exc)
    return {"id": secrets.token_hex(8), "root": str(root), "exclude": list(exclude), "count": len(files),
            "bytes": sum(f["bytes"] for f in files.values()), "excluded": sorted(skipped), "links": sorted(links),
            "digest": digest_of(files), "files": dict(sorted(files.items()))}


def digest_of(files):
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(f"{rel}\0{files[rel]['bytes']}\0{files[rel]['sha256']}\n".encode())
    return h.hexdigest()


def _diff(a, b):
    fa, fb = a["files"], b["files"]
    return {"only_a": sorted(set(fa) - set(fb)), "only_b": sorted(set(fb) - set(fa)),
            "changed": sorted(k for k in set(fa) & set(fb) if fa[k]["sha256"] != fb[k]["sha256"])}


def _need_manifest(m):
    """Refuse anything that manifest() did not make."""
    ok = (isinstance(m, dict) and isinstance(m.get("id"), str) and isinstance(m.get("files"), dict)
          and isinstance(m.get("exclude"), list) and isinstance(m.get("links"), list)
          and all(isinstance(x, str) for x in m["exclude"] + m["links"])
          and m.get("count") == len(m["files"]) and all(isinstance(f, dict) and isinstance(f.get("bytes"), int)
                                                        and isinstance(f.get("sha256"), str) for f in m["files"].values()))
    if not ok:
        raise StreamBenchError("not a manifest of `streambench manifest`")


def compare(a, b, control=None):
    """The repeat check. a and b are manifests of two runs from one plan; control is a run whose input was perturbed.
    PASS: a and b identical, and a file of the control has the same name and other content. FAIL: a and b differ.
    VOID: a and b are one manifest, the control is missing, identical to a or only lacks files (a run that crashed),
    a manifest is empty, or one names symbolic links, whose targets were not hashed."""
    every = (a, b) + ((control,) if control is not None else ())
    for m in every:
        _need_manifest(m)
        if m.get("digest") != digest_of(m.get("files", {})):
            raise StreamBenchError(f"manifest of {m.get('root')} does not match its own digest")
        if sorted(m.get("exclude") or []) != sorted(a.get("exclude") or []):
            raise StreamBenchError("manifests built with different --exclude globs cannot be compared")
    same = a["digest"] == b["digest"]
    out = {"a": a["digest"], "b": b["digest"], "files": a["count"], "bytes": a["bytes"], "same": same,
           "diff": _diff(a, b)}
    if control is not None:
        cd = _diff(a, control)
        out.update(control=control["digest"], control_differs=bool(cd["changed"]),
                   control_diff_counts={k: len(v) for k, v in cd.items()})
    if a["id"] == b["id"]:
        out.update(verdict="VOID", why="A and B are the same manifest: one run was compared with itself")
    elif any(m["count"] == 0 for m in every):
        out.update(verdict="VOID", why="a manifest is empty (a run wrote nothing): nothing was compared")
    elif not same:
        out.update(verdict="FAIL", why="two runs from the same plan wrote different bytes")
    elif any(m["links"] for m in every):
        out.update(verdict="VOID", why="a manifest names symbolic links, whose targets were not hashed: hash the real "
                                       "folder, or leave the links out with --exclude in every manifest")
    elif control is None:
        out.update(verdict="VOID", why="no control run: identical outputs alone cannot show the check can fail")
    elif control["digest"] != a["digest"] and not cd["changed"]:
        out.update(verdict="VOID", why="the control only lacks files or has others, and no file of the same name has "
                                       "other content: it may have crashed, and shows nothing about the check")
    elif not out["control_differs"]:
        out.update(verdict="VOID", why="the perturbed control wrote the same bytes: the check could not fail")
    else:
        out.update(verdict="PASS", why="identical repeat, and the perturbed control differs")
    return out


# ---------------------------------------------------------------- the download-first baseline, listed

def split_s3_url(url):
    """(listing endpoint, key prefix) of an https virtual-hosted S3 URL or s3://bucket/prefix."""
    u = urllib.parse.urlparse(url)
    if u.scheme == "s3":
        return f"https://{u.netloc}.s3.amazonaws.com/", u.path.lstrip("/")
    if u.scheme in ("http", "https") and ".s3." in u.netloc:
        return f"{u.scheme}://{u.netloc}/", u.path.lstrip("/")
    raise StreamBenchError(f"not an S3 bucket URL: {url}")


def _get(url, attempts=5):
    for k in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except OSError:
            if k == attempts - 1:
                raise
            time.sleep(2 ** k)


def chunk_box(box, chunks):
    """Chunk index ranges [c0, c1) per axis covering a voxel box (z0, z1, y0, y1, x0, x1)."""
    lo, hi = box[0::2], box[1::2]
    return [(int(l) // c, -(-int(h) // c)) for l, h, c in zip(lo, hi, chunks)]


def in_chunks(rel, ranges):
    """True when a level-relative key 'z/y/x' (or 'z.y.x') names a chunk inside the ranges."""
    parts = rel.replace(".", "/").split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return False
    return all(lo <= int(p) < hi for p, (lo, hi) in zip(parts, ranges))


def listing(url, ranges=None, get=_get, max_pages=None):
    """Stored objects and bytes under a zarr level URL in an S3 bucket; with ranges (from chunk_box), also the
    chunks inside that box. Only metadata is read: nothing is downloaded. StreamBenchError when there is no chunk at
    all, as with a mistyped URL."""
    endpoint, prefix = split_s3_url(url)
    prefix = prefix if prefix.endswith("/") else prefix + "/"
    total = {"objects": 0, "bytes": 0}
    box = {"objects": 0, "bytes": 0}
    token, pages = None, 0
    while True:
        q = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token:
            q["continuation-token"] = token
        root = ET.fromstring(get(endpoint + "?" + urllib.parse.urlencode(q)))
        pages += 1
        for c in root.findall(f"{S3_NS}Contents"):
            key, size = c.findtext(f"{S3_NS}Key"), int(c.findtext(f"{S3_NS}Size") or 0)
            rel = key[len(prefix):]
            if rel.startswith(".") or rel.endswith((".zarray", ".zattrs", ".zgroup", "zarr.json")):
                continue
            total["objects"] += 1
            total["bytes"] += size
            if ranges is not None and in_chunks(rel, ranges):
                box["objects"] += 1
                box["bytes"] += size
        token = root.findtext(f"{S3_NS}NextContinuationToken")
        if root.findtext(f"{S3_NS}IsTruncated") != "true" or not token or (max_pages and pages >= max_pages):
            break
    if not total["objects"]:
        raise StreamBenchError(f"no chunk under {url}: check the URL, which names one level such as .../volume.zarr/0")
    out = {"url": url, "pages": pages, "complete": root.findtext(f"{S3_NS}IsTruncated") != "true",
           "level_objects": total["objects"], "level_bytes": total["bytes"]}
    if ranges is not None:
        out.update(box_chunk_ranges=[list(r) for r in ranges], box_objects=box["objects"], box_bytes=box["bytes"])
    return out


# ---------------------------------------------------------------- surface-aware prefetch

def surface_chunks(surface, zarray, margin=16, scale_segmentation=1.0):
    """Level-0 chunk indices (z, y, x) a render along a tifxyz reads: the chunks within half the mesh's sample
    spacing plus one voxel of a vertex, and those within `margin` voxels more (the layers either side), from
    kit.vc3d_audit's footprint. Set margin to at least the number of layers the render takes on each side."""
    from . import vc3d_audit
    samples, spacing, info = vc3d_audit.surface_samples(surface, scale_segmentation)
    core, halo, outside = vc3d_audit.footprint(samples, spacing, zarray["shape"], zarray["chunks"], (1, 1, 1), margin)
    keys = sorted(set(core) | set(halo))
    return keys, {**info, "margin": margin, "core_chunks": len(core), "halo_chunks": len(halo),
                  "samples_outside": outside, "chunks": len(keys)}


def _claim_dest(dest, level_url):
    """Refuse a dest that holds anything but an earlier prefetch of the same level; returns the marker's path."""
    mark = dest / PREFETCH_MARK
    if os.path.lexists(dest) and not dest.is_dir():
        raise StreamBenchError(f"{dest}: not a folder")
    if dest.is_dir() and any(dest.iterdir()):
        try:
            old = json.loads(mark.read_text())["level_url"]
        except (OSError, ValueError, KeyError, TypeError):
            raise StreamBenchError(f"{dest}: holds files this command did not write; give an empty folder") from None
        if old != level_url:
            raise StreamBenchError(f"{dest}: holds a prefetch of another volume ({old}); give an empty folder")
    return mark


def _level_name(name):
    """True for a level's path made of plain names ('0', 'a/0'), which joined to a folder stays inside it."""
    return isinstance(name, str) and all(re.fullmatch(r"[\w-][\w. -]*", part) for part in name.split("/"))


def _put(path, raw):
    """Write raw to path through a temporary name, so a killed run leaves no cut-off chunk under a chunk's name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{os.getpid()}-{secrets.token_hex(4)}.part")
    try:
        part.write_bytes(raw)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def _header(raw, where):
    """A zarr header as a dict; what came over the network may be anything."""
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise StreamBenchError(f"{where}: not JSON ({exc})") from None
    if not isinstance(doc, dict):
        raise StreamBenchError(f"{where}: not a JSON object")
    return doc


def _zarray(raw, where):
    """A level's .zarray whose shape and chunks are three whole numbers each, which surface_chunks reads."""
    doc = _header(raw, where)
    for key, least in (("shape", 0), ("chunks", 1)):
        v = doc.get(key)
        if not (isinstance(v, list) and len(v) == 3 and all(type(n) is int and n >= least for n in v)):
            raise StreamBenchError(f"{where}: {key} is not three whole numbers of {least} or more: {v!r}")
    return doc


def _level_paths(raw, where):
    """The paths of the levels that the first multiscales entry of a .zattrs names."""
    scales = _header(raw, where).get("multiscales") or [{}]
    sets = scales[0].get("datasets", []) if isinstance(scales, list) and isinstance(scales[0], dict) else None
    if not isinstance(sets, list) or not all(isinstance(d, dict) and "path" in d for d in sets):
        raise StreamBenchError(f"{where}: multiscales does not list levels with a path")
    return [d["path"] for d in sets]


def prefetch(surface, level_url, dest, margin=16, workers=64, get=None, scale_segmentation=1.0):
    """A sparse local OME-Zarr holding only what a render along the surface reads: the group headers, every
    level's .zarray and the stored level-0 chunks of surface_chunks(), fetched in parallel. Chunks the bucket
    does not hold (outside the scroll's mask) stay absent, which zarr reads as the fill value, as the remote does.
    dest must be empty or hold an earlier prefetch of the same level, whose chunks stay. A reader cannot tell a chunk
    that was never fetched from an empty one, so dest's PREFETCH_MARK says "complete": false until the last chunk is
    there, and stays so when none is stored. A surface wholly outside the volume is refused before anything is
    written. Returns a record: chunks wanted, fetched, not stored, bytes and seconds."""
    from concurrent.futures import ThreadPoolExecutor
    get = get or _get_or_none
    level_url = level_url.rstrip("/")
    root_url, level = level_url.rsplit("/", 1)
    if not _level_name(level):
        raise StreamBenchError(f"{level_url}: does not end in a level's name, such as /0")
    dest = Path(dest)
    t0 = time.monotonic()
    mark = _claim_dest(dest, level_url)
    zarray_raw = get(f"{level_url}/.zarray")
    if zarray_raw is None:
        raise StreamBenchError(f"{level_url} has no .zarray (zarr v2 only)")
    zarray = _zarray(zarray_raw, f"{level_url}/.zarray")
    sep = zarray.get("dimension_separator", ".")
    if sep not in (".", "/"):                       # it becomes part of a file's path and comes from the network
        raise StreamBenchError(f"{level_url}/.zarray: dimension_separator {sep!r} is neither '.' nor '/'")
    heads = {f"{level}/.zarray": zarray_raw}
    for rel in (".zattrs", ".zgroup"):
        raw = get(f"{root_url}/{rel}")
        if raw is not None:
            heads[rel] = raw
    if ".zattrs" in heads:
        for name in _level_paths(heads[".zattrs"], f"{root_url}/.zattrs"):
            if not _level_name(name):                                # the header comes from the network
                raise StreamBenchError(f"{root_url}/.zattrs names a level outside the volume or by an unsafe path: "
                                       f"{name!r}")
            rel = f"{name}/.zarray"
            if rel not in heads:
                raw = get(f"{root_url}/{rel}")
                if raw is not None:
                    heads[rel] = raw
    keys, info = surface_chunks(surface, zarray, margin, scale_segmentation)
    if not keys or info["samples_outside"] == info["samples"]:
        raise StreamBenchError(f"{surface}: no point lies inside the volume of {zarray['shape']} voxels; is it the "
                               "right volume and scale?")
    state = {"level_url": level_url, "complete": False}
    _put(mark, json.dumps(state).encode())
    for rel, raw in heads.items():
        _put(dest / rel, raw)

    def one(k):
        rel = sep.join(str(v) for v in k)
        raw = get(f"{level_url}/{rel}")
        if raw is None:
            return 0, 0
        _put(dest / level / rel, raw)
        return 1, len(raw)

    with ThreadPoolExecutor(max(1, workers)) as pool:
        got = list(pool.map(one, keys))
    fetched = sum(g[0] for g in got)
    if not fetched:
        raise StreamBenchError(f"none of the {len(keys)} chunks along {surface} is stored under {level_url}: the "
                               "surface lies in an empty part, or the volume or scale is wrong")
    _put(mark, json.dumps(dict(state, complete=True)).encode())
    return {"surface": str(surface), "level_url": level_url, "dest": str(dest), "workers": workers, **info,
            "fetched": fetched, "not_stored": len(keys) - fetched, "bytes": sum(g[1] for g in got),
            "seconds": round(time.monotonic() - t0, 3)}


def _get_or_none(url, attempts=5):
    """The object's bytes, or None when the bucket does not hold it (a 404 that is not S3's false one,
    kit/s3retry.py). Any other failure, a 403 among them, is retried with backoff and raised on the last attempt, never read as absent."""
    import urllib.error
    from . import s3retry
    for k in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 and not s3retry.false_404(404, e.read() or b""):
                return None
            if k == attempts - 1:
                raise
            time.sleep(min(2 ** k, 8))
        except OSError:
            if k == attempts - 1:
                raise
            time.sleep(min(2 ** k, 8))
    raise StreamBenchError(f"{url}: no answer after {attempts} attempts")


# ---------------------------------------------------------------- surface area

def _tri(a, b, c):
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    x = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    return 0.5 * (x[0] * x[0] + x[1] * x[1] + x[2] * x[2]) ** 0.5


def surface_points(xs, ys, zs, mask=None):
    """One bool per point: whether it lies on the surface. As VC3D's loader decides (docs/tools/meshqa.md): not where a
    coordinate is -1, where z is 0 or less, or where `mask` (one bool per point) is false; and never where a coordinate
    is not finite, because such a point has no place."""
    return [x != -1 and y != -1 and z != -1 and z > 0 and math.isfinite(x + y + z) and (mask is None or bool(mask[i]))
            for i, (x, y, z) in enumerate(zip(xs, ys, zs))]


def grid_area(xs, ys, zs, h, w, mask=None):
    """Area (in the coordinates' units squared) of a row-major h x w grid of points, over every quad whose four
    corners are surface_points, as two triangles per quad."""
    ok = surface_points(xs, ys, zs, mask)
    area, quads = 0.0, 0
    for r in range(h - 1):
        for c in range(w - 1):
            i, j, k, m = r * w + c, r * w + c + 1, (r + 1) * w + c, (r + 1) * w + c + 1
            if ok[i] and ok[j] and ok[k] and ok[m]:
                p = [(xs[n], ys[n], zs[n]) for n in (i, j, k, m)]
                area += _tri(p[0], p[1], p[3]) + _tri(p[0], p[3], p[2])
                quads += 1
    return area, quads


def _mask_points(path, h, w):
    """(one bool per point or None, what was done) for a mask.tif: a point stays when every mask pixel over it is 255
    or more. A mask whose size is no whole multiple of the grid is ignored, as in VC3D."""
    from . import vc3d_io
    if not path.is_file():
        return None, "none"
    m = vc3d_io.read_tiff(path)
    sy, sx = m.h // max(1, h), m.w // max(1, w)
    if not sy or not sx or m.h != h * sy or m.w != w * sx:
        return None, f"ignored: {m.h} x {m.w} pixels do not fit the grid of {h} x {w}"
    return [all(m.data[(r * sy + i) * m.w + c * sx + j] >= 255 for i in range(sy) for j in range(sx))
            for r in range(h) for c in range(w)], "applied"


def tifxyz_area(path, voxel_um):
    """Area of a tifxyz mesh (x.tif, y.tif, z.tif in voxels, and mask.tif if there is one) in voxels squared and in
    cm2."""
    from . import vc3d_io
    path = Path(path)
    r = {a: vc3d_io.read_tiff(path / f"{a}.tif") for a in "xyz"}
    h, w = r["x"].h, r["x"].w
    if (r["y"].h, r["y"].w) != (h, w) or (r["z"].h, r["z"].w) != (h, w):
        raise StreamBenchError(f"{path}: x, y and z grids differ in shape")
    xs, ys, zs = (list(r[a].data) for a in "xyz")
    mask, said = _mask_points(path / "mask.tif", h, w)
    area, quads = grid_area(xs, ys, zs, h, w, mask)
    if not math.isfinite(area):
        raise StreamBenchError(f"{path}: the area is no finite number; a coordinate is far too large")
    cm = float(voxel_um) * 1e-4
    return {"grid": [h, w], "points_valid": sum(surface_points(xs, ys, zs, mask)), "mask": said, "quads": quads,
            "area_vox2": round(area, 3), "voxel_um": float(voxel_um), "area_cm2": round(area * cm * cm, 6)}


# ---------------------------------------------------------------- ratios

def ratios(run, baseline, area_cm2=None, items=None, item_name="fiber"):
    """Streamed bytes and disk of one measured run against a listed download-first baseline (bytes a download of
    the whole level, and of the box the run touches, would move and keep on disk)."""
    rx = run.get("net_rx_bytes")
    disk = run.get("disk_peak_total_bytes")
    out = {"streamed_bytes": rx, "disk_peak_bytes": disk, "wall_s": run.get("wall_s"),
           "peak_tree_rss_bytes": run.get("peak_tree_rss_bytes"), "peak_cgroup_bytes": run.get("peak_cgroup_bytes"),
           "baseline": "listed, not run: the bytes a download-first workflow must move and store"}
    for key in ("level_bytes", "box_bytes"):
        b = baseline.get(key)
        if b is not None:
            out[key] = b
            out[f"{key}_over_streamed"] = round(b / rx, 3) if rx else None
            out[f"{key}_over_disk_peak"] = round(b / disk, 3) if disk else None
    if area_cm2:
        out["area_cm2"] = area_cm2
        out["streamed_bytes_per_cm2"] = round(rx / area_cm2) if rx is not None else None
        out["seconds_per_cm2"] = round(run["wall_s"] / area_cm2, 3) if run.get("wall_s") else None
    if items:
        out[f"{item_name}s"] = items
        out[f"streamed_bytes_per_{item_name}"] = round(rx / items, 1) if rx is not None else None
    return out


# ---------------------------------------------------------------- command line

def _write(doc, out):
    text = json.dumps(doc, indent=1)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        with open(out, "x") as fh:
            fh.write(text + "\n")
    print(text if not out else json.dumps({k: v for k, v in doc.items() if k != "files"}))


def cmd_streambench(a):
    """The command line's work; returns the exit code. A refusal is 2, never the 1 that means FAIL."""
    try:
        if a.out and os.path.lexists(a.out):              # before the work, so a long run's record is not lost
            raise StreamBenchError(f"{a.out}: already exists; nothing was run")
        return _cmd(a)
    except (StreamBenchError, OSError, ValueError, KeyError, ET.ParseError) as exc:
        print(f"streambench: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


def _cmd(a):
    if a.action == "measure":
        cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
        if not cmd:
            print("measure needs a command after --", file=sys.stderr)
            return 2
        rec = measure(cmd, a.watch, a.every, label=a.label)
        _write(rec, a.out)
        return 0 if rec["exit"] == 0 else 1
    if a.action == "manifest":
        _write(manifest(a.root, a.exclude), a.out)
        return 0
    if a.action == "compare":
        def load(p):
            return json.loads(Path(p).read_text())
        res = compare(load(a.a), load(a.b), load(a.control) if a.control else None)
        _write(res, a.out)
        return {"PASS": 0, "FAIL": 1}.get(res["verdict"], 3)
    if a.action == "listing":
        ranges = None
        if a.box:
            endpoint, prefix = split_s3_url(a.url)
            meta = json.loads(_get(endpoint + prefix.rstrip("/") + "/.zarray"))
            ranges = chunk_box(a.box, meta["chunks"])
        _write(listing(a.url, ranges, max_pages=a.max_pages), a.out)
        return 0
    if a.action == "prefetch":
        _write(prefetch(a.surface, a.url, a.dest, a.margin, a.workers), a.out)
        return 0
    if a.action == "area":
        _write(tifxyz_area(a.tifxyz, a.voxel_um), a.out)
        return 0
    return 2


def _positive(text):
    v = float(text)
    if not (math.isfinite(v) and v > 0):
        raise argparse.ArgumentTypeError(f"{text}: give a number above 0")
    return v


def build_parser(p):
    sub = p.add_subparsers(dest="action", required=True)
    m = sub.add_parser("measure", help="run a command; record wall, CPU, peak memory, network bytes and folder sizes")
    m.add_argument("--out", help="write the record here (JSON); must not exist")
    m.add_argument("--watch", action="append", default=[], help="folder whose size to track (repeat)")
    m.add_argument("--every", type=_positive, default=1.0, help="seconds between samples (default 1)")
    m.add_argument("--label", help="a name for the run in the record")
    m.add_argument("cmd", nargs=argparse.REMAINDER, help="-- COMMAND ...")
    s = sub.add_parser("manifest", help="sha256 of every file under a folder, with one digest")
    s.add_argument("root")
    s.add_argument("--exclude", action="append", default=[], help="glob of files to leave out (repeat)")
    s.add_argument("--out")
    c = sub.add_parser("compare", help="two runs of one plan and a perturbed control: PASS, FAIL or VOID")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--control", help="manifest of the perturbed-input run")
    c.add_argument("--out")
    l_ = sub.add_parser("listing", help="stored objects and bytes of one zarr level in an S3 bucket (no download)")
    l_.add_argument("url", help="the level's URL, such as https://BUCKET.s3.REGION.amazonaws.com/.../volume.zarr/0")
    l_.add_argument("--box", type=int, nargs=6, metavar=("Z0", "Z1", "Y0", "Y1", "X0", "X1"),
                    help="also count the chunks inside this voxel box")
    l_.add_argument("--max-pages", type=int, help="stop after this many listing pages (the record says incomplete)")
    l_.add_argument("--out")
    f = sub.add_parser("prefetch", help="a sparse local OME-Zarr of only the chunks a render along a surface reads, "
                                       "fetched in parallel")
    f.add_argument("surface", help="tifxyz folder in the level's voxels")
    f.add_argument("url", help="the level's URL (level 0), such as https://.../volume.zarr/0")
    f.add_argument("--dest", required=True, help="the local OME-Zarr folder to write: empty, or an earlier "
                                                    "prefetch of the same level")
    f.add_argument("--margin", type=int, default=16, help="voxels either side of the surface (default 16); at least the layers a render takes on each side")
    f.add_argument("--workers", type=int, default=64, help="parallel fetches (default 64)")
    f.add_argument("--out")
    r = sub.add_parser("area", help="surface area of a tifxyz mesh in cm2")
    r.add_argument("tifxyz")
    r.add_argument("--voxel-um", type=_positive, required=True)
    r.add_argument("--out")
    return p


def main(argv=None):
    p = build_parser(argparse.ArgumentParser(prog="python -m kit streambench"))
    return cmd_streambench(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
