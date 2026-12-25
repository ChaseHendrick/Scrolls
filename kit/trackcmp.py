"""Compare two sets of surface tracks on a z window, cut a band out of a set, and add one set's new tracks to another.

Surface tracks are what villa's `extract_surface_tracks.py` writes: a DBM (SQLite through Python's `dbm`) whose keys are
`h:<z>` (horizontal ribbons), `vy:<y>` and `vx:<x>` (vertical slabs), each value a pickled list of int32 (z, y, x)
arrays in level-0 voxels. villa's spiral fit reads them. The values are pickles, and unpickling a file from someone
else can run code, so nothing here calls `pickle.loads`: `safe_loads` gives a pickle plain stand-ins in place of
numpy's names, takes only integer arrays of shape (n, 3) from it, builds them itself after the load, and refuses
everything else.

    python3 -m kit trackcmp info DBM
    python3 -m kit trackcmp compare --a A.dbm --b B.dbm --z0 Z0 --z1 Z1 [--b-sha256 SHA] [--max-points N] [--json OUT]
    python3 -m kit trackcmp cut SRC.dbm DST.dbm --z0 Z0 --z1 Z1 [--sha256 SHA]
    python3 -m kit trackcmp union --a A.dbm --b B.dbm DST.dbm --z0 Z0 --z1 Z1 [--a-sha256 S] [--b-sha256 S] [--json OUT]

The DROP-IN readout uses the fixed thresholds in BARS, this repository's own choice (Interpretation), not a villa
rule. Geometry only: tracks are skeletons of a surface prediction (model output); no CT, ink or label is read.
"""
from __future__ import annotations

import argparse
import dbm
import hashlib
import io
import json
import math
import os
import pickle
import re
import sys
from pathlib import Path

FAMILIES = ("h", "v")
RADII = (2, 4)
H_DZ, V_DW = 4, 8                 # slab matching: ribbons within 4 slices, vertical slabs within 8 voxels
MAX_POINTS = 2_000_000            # per family, query side, by a fixed stride
BARS = {"cov_a_to_b": 0.85, "cov_b_to_a": 0.70, "ratio": (0.80, 1.25), "crossings": 0.80}
UNION_RADIUS, UNION_MAX_COVERED = 2.0, 0.5   # union: a B track is novel when under half its points are within 2 of A


class TrackcmpError(ValueError):
    """A refusal of this tool: a digest that differs, a key or file that is not a track set, a missing package."""


def _np():
    try:
        import numpy
    except ImportError as exc:
        raise TrackcmpError("kit trackcmp needs numpy, and scipy for compare and union: "
                            "pip install numpy scipy") from exc
    return numpy


def _tree():
    try:
        from scipy.spatial import cKDTree
    except ImportError as exc:
        raise TrackcmpError("compare and union need scipy: pip install scipy") from exc
    return cKDTree


def _same_file(p, q):
    """Whether two paths name one file, through links too."""
    p, q = Path(p), Path(q)
    return (p.exists() and q.exists() and p.samefile(q)) or p.resolve() == q.resolve()


def check_target(path, *sets):
    """Refuse (TrackcmpError) a record file that is one of the track sets, or an existing file that is not a record
    this tool wrote. Called before any work."""
    if not path:
        return
    path = Path(path)
    for s in sets:
        if _same_file(path, s):
            raise TrackcmpError(f"--json {path} is the track set {s}; refused")
    if os.path.lexists(path):
        start = b""
        if path.is_file():
            with open(path, "rb") as fh:
                start = fh.read(64)
        if not re.match(rb'\s*\{\s*"schema": "trackcmp', start):
            raise TrackcmpError(f"--json {path} exists and is not a trackcmp record; refused")
    elif not path.parent.is_dir():
        raise TrackcmpError(f"--json {path}: no such folder")


def _check_window(z0, z1):
    if not z0 < z1:
        raise TrackcmpError(f"an empty window: z0 {z0} must be below z1 {z1}")


def _check_int32(tracks):
    """Refuse a coordinate that int32, villa's type, cannot hold. Called before a new set is created."""
    for t in tracks:
        if len(t) and (int(t.min()) < -2 ** 31 or int(t.max()) >= 2 ** 31):
            raise TrackcmpError("a coordinate does not fit in int32; refused")


def _dumps(tracks):
    np = _np()
    return pickle.dumps([np.ascontiguousarray(t, dtype=np.int32) for t in tracks])


def _check_new(path):
    if os.path.lexists(path):
        raise TrackcmpError(f"{path} exists; refused")
    if not Path(path).parent.is_dir():
        raise TrackcmpError(f"{path}: no such folder")


def _create(path):
    """A new SQLite DBM, the format villa's track sets use, whatever dbm backend this Python prefers."""
    try:
        import dbm.sqlite3 as backend
    except ImportError as exc:
        raise TrackcmpError("writing a track set needs Python 3.13 or newer (dbm.sqlite3)") from exc
    _check_new(path)
    return backend.open(str(path), "n")


def _plain(text, most=80):
    """The start of TEXT from a file as printable ASCII: no line breaks, no terminal codes, no endless message."""
    return ascii(text[:most])[1:-1]


def _refuse(what):
    raise pickle.UnpicklingError(f"refused {what} in a track value")


class _Name:
    """What a pickle gets for one of the few numpy names a track value uses: an object that can only be called, with
    the arguments numpy's own pickles give, or passed on. It holds nothing, and a pickle cannot change it."""
    __slots__ = ("call",)

    def __init__(self, call=None):
        object.__setattr__(self, "call", call)

    def __call__(self, *args):
        if self.call is None:
            _refuse("a call of numpy.ndarray")
        return self.call(*args)

    def __setattr__(self, name, value):
        _refuse("a change to a numpy name")

    def __setstate__(self, state):
        _refuse("a change to a numpy name")


class _Type:
    """Stand-in for a numpy dtype: an integer type code and a byte order."""
    __slots__ = ("code", "order")

    def __init__(self, code, *flags):
        if not isinstance(code, str):
            _refuse(f"dtype given as a {type(code).__name__}")
        if code not in _INTEGERS:
            _refuse(f"dtype {ascii(code[:20])}")
        self.code, self.order = code, "|"

    def __setstate__(self, state):          # (version, order, subtype, names, fields, itemsize, alignment, flags)
        if not isinstance(state, tuple) or len(state) != 8 or state[1] not in ("<", ">", "|", "=") \
                or any(v is not None for v in state[2:5]):
            _refuse("dtype state")
        self.order = state[1]


class _Track:
    """Stand-in for a numpy array: the checked shape, type, order and bytes. No numpy object exists yet."""
    __slots__ = ("raw", "dtype", "shape", "order")

    def __init__(self):
        self.raw = None

    def fill(self, raw, dtype, shape, order):
        if not isinstance(raw, (bytes, bytearray)) or not isinstance(dtype, _Type) or order not in ("C", "F"):
            _refuse("array data")
        if not isinstance(shape, tuple) or len(shape) > 8 or not all(type(n) is int and 0 <= n < 2 ** 63 for n in shape):
            _refuse("array shape")
        size = 1
        for n in shape:
            size *= n
        if size and (len(shape) != 2 or shape[1] != 3):
            raise pickle.UnpicklingError(f"a track is {dtype.code} {shape}, not (n, 3) integers")
        if size * int(dtype.code[1:]) != len(raw):
            _refuse(f"{len(raw)} bytes for an array of shape {shape}")
        self.raw, self.dtype, self.shape, self.order = raw, dtype, shape, order
        return self

    def __setstate__(self, state):          # (version, shape, dtype, Fortran order, bytes)
        if not isinstance(state, tuple) or len(state) != 5:
            _refuse("array state")
        self.fill(state[4], state[2], state[1], "F" if state[3] else "C")

    def array(self):
        np = _np()
        if self.raw is None:
            _refuse("an array without data")
        if not self.raw:
            return np.zeros((0, 3), self.dtype.code)
        a = np.frombuffer(self.raw, np.dtype(self.dtype.code).newbyteorder(self.dtype.order))
        a = a.reshape(self.shape, order=self.order)
        return np.array(a, dtype=self.dtype.code, order="C")            # a copy in this machine's byte order


def _reconstruct(name, shape, code):        # numpy.core.multiarray._reconstruct: an empty array, filled by its state
    if name is not _NDARRAY or shape != (0,) or code != b"b":
        _refuse("an array of another kind")
    return _Track()


def _frombuffer(raw, dtype, shape, order, axis_order=None):             # numpy.core.numeric, pickle protocol 5
    if axis_order is not None:
        _refuse("an axis order")
    return _Track().fill(raw, dtype, shape, order)


def _encode(text, encoding):                # _codecs.encode: how protocols 0 to 2 write bytes
    if not isinstance(text, str) or encoding != "latin1":
        _refuse("an encoding")
    return text.encode("latin1")


def _no_bytes(*args):                       # bytes(): how protocols 0 to 2 write no bytes at all
    if args:
        _refuse("a call of bytes with arguments")
    return b""


_INTEGERS = ("i1", "i2", "i4", "i8", "u1", "u2", "u4", "u8")
_NDARRAY = _Name()
_NAMES = {("numpy", "ndarray"): _NDARRAY, ("numpy", "dtype"): _Name(_Type), ("_codecs", "encode"): _Name(_encode),
          ("builtins", "bytes"): _Name(_no_bytes), ("__builtin__", "bytes"): _Name(_no_bytes)}
for _m in ("numpy.core", "numpy._core"):
    _NAMES[_m + ".multiarray", "_reconstruct"] = _Name(_reconstruct)
    _NAMES[_m + ".numeric", "_frombuffer"] = _Name(_frombuffer)


class _SafeUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in _NAMES:
            _refuse(f"global {_plain(f'{module[:80]}.{name[:80]}')}")
        return _NAMES[module, name]


def safe_loads(data: bytes):
    """A track value: a list of (n, 3) integer arrays. Everything else, a damaged value included, is refused with
    pickle.UnpicklingError."""
    try:
        out = _SafeUnpickler(io.BytesIO(data)).load()
        if not isinstance(out, (list, tuple)):
            raise pickle.UnpicklingError(f"a track value is a {type(out).__name__}, not a list")
        for e in out:
            if not isinstance(e, _Track):
                raise pickle.UnpicklingError(f"a track is a {type(e).__name__}, not an array")
        return [e.array() for e in out]
    except (pickle.UnpicklingError, TrackcmpError):
        raise
    except Exception as exc:  # noqa: BLE001 - a broken pickle can raise almost anything
        raise pickle.UnpicklingError(f"not a track value ({type(exc).__name__}: {_plain(str(exc))})") from exc


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(64 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_sha(path, want: str | None) -> str | None:
    if not want:
        return None
    want = want.removeprefix("sha256:")
    got = sha256_file(path)
    if got != want:
        raise TrackcmpError(f"{path}: sha256 {got}, not {want}; refused before any value is read")
    return got


def parse_key(key) -> tuple[str, str, int]:
    """(family, prefix, w) of a DBM key: ('h', 'h', z), ('v', 'vy', y) or ('v', 'vx', x)."""
    k = key.decode("utf-8", "backslashreplace") if isinstance(key, bytes) else key
    m = re.fullmatch(r"(h|vy|vx):(0|-?[1-9][0-9]{0,17})", k)
    if m:
        return m[1][0], m[1], int(m[2])
    raise TrackcmpError(f"unknown track key {ascii(k[:80])}")


def wholly_in(tracks, z0: int, z1: int):
    """The tracks whose every point has z0 <= z < z1."""
    out = []
    for t in tracks:
        if len(t):
            z = t[:, 0]
            if z.min() >= z0 and z.max() < z1:
                out.append(t)
    return out


def clipped(tracks, z0: int, z1: int, min_points: int = 10):
    """Each track's runs of consecutive points with z0 <= z < z1, runs under min_points dropped (villa's
    min_path_vertices is 10). A diagnostic cut: it approximates a slab extracted on the window alone."""
    np = _np()
    out = []
    for t in tracks:
        if not len(t):
            continue
        inside = (t[:, 0] >= z0) & (t[:, 0] < z1)
        if inside.all():
            out.append(t)
            continue
        edges = np.flatnonzero(np.diff(np.r_[0, inside.astype(np.int8), 0]))
        for a, b in zip(edges[::2], edges[1::2]):
            if b - a >= min_points:
                out.append(t[a:b])
    return out


def load_window(path, z0: int, z1: int, mode: str = "whole"):
    """{key: [tracks in [z0, z1)]} of a DBM, and the keys read. h keys outside the window are skipped unread.
    mode "whole" keeps the tracks lying wholly in the window; "clip" keeps the in-window runs."""
    keep = wholly_in if mode == "whole" else clipped
    out, seen = {}, 0
    with dbm.open(str(path), "r") as d:
        for key in sorted(d.keys()):
            fam, prefix, w = parse_key(key)
            if fam == "h" and not (z0 - 2 < w < z1):
                continue
            seen += 1
            ts = keep(safe_loads(d[key]), z0, z1)
            if ts:
                out[(prefix, w)] = ts
    return out, seen


def info(path) -> dict:
    """Key counts, the ribbon z range and phase (z mod 8), and the vertical slab starts, without reading any value."""
    np = _np()
    with dbm.open(str(path), "r") as d:
        keys = [parse_key(k) for k in d.keys()]
    hz = sorted(w for f, _, w in keys if f == "h")
    out = {"keys": len(keys), "h_keys": len(hz)}
    if hz:
        out.update(h_z=[hz[0], hz[-1]], h_phase8=sorted({z % 8 for z in hz}),
                   h_stride=int(np.median(np.diff(hz))) if len(hz) > 1 else None)
    for p in ("vy", "vx"):
        ws = sorted(w for _, q, w in keys if q == p)
        out[p] = {"n": len(ws), "first": ws[0] if ws else None, "last": ws[-1] if ws else None,
                  "phase16": sorted({w % 16 for w in ws})}
    return out


def _plane(prefix: str, pts: np.ndarray) -> np.ndarray:
    """The in-slab coordinates: (y, x) for ribbons, (z, x) for vy slabs, (z, y) for vx slabs."""
    np = _np()
    cols = {"h": [1, 2], "vy": [0, 2], "vx": [0, 1]}[prefix]
    return pts[:, cols].astype(np.float64)


def _stack(tracks) -> np.ndarray:
    np = _np()
    return np.concatenate(tracks, axis=0) if tracks else np.zeros((0, 3), np.int64)


def family_points(win: dict, fam: str):
    """[(prefix, w, points)] of one family, in key order."""
    return [(p, w, _stack(ts)) for (p, w), ts in sorted(win.items()) if (p == "h") == (fam == "h")]


def coverage(x_win: dict, y_win: dict, fam: str, radii=RADII, max_points=MAX_POINTS) -> dict:
    """Fraction of X's points (a fixed stride, at most max_points) with a Y point within r in the matched slab plane."""
    np = _np()
    cKDTree = _tree()
    if max_points < 1:
        raise TrackcmpError(f"--max-points must be at least 1, not {max_points}")
    xs = family_points(x_win, fam)
    total = sum(len(p) for _, _, p in xs)
    if total == 0:
        return {f"r{r}": None for r in radii} | {"queried": 0}
    stride = max(1, -(-total // max_points))
    ys = {}
    for p, w, pts in family_points(y_win, fam):
        ys.setdefault(p, []).append((w, pts))
    tol = H_DZ if fam == "h" else V_DW
    hits = {r: 0 for r in radii}
    queried = 0
    offset = 0
    for p, w, pts in xs:
        idx = np.arange((-offset) % stride, len(pts), stride)
        offset += len(pts)
        if not len(idx):
            continue
        q = _plane(p, pts[idx])
        queried += len(q)
        cand = [yp for yw, yp in ys.get(p, []) if abs(yw - w) <= tol]
        if not cand:
            continue
        tree = cKDTree(_plane(p, _stack(cand)))
        d, _ = tree.query(q, k=1, distance_upper_bound=max(radii) + 1e-9)
        for r in radii:
            hits[r] += int((d <= r).sum())
    return {f"r{r}": (hits[r] / queried if queried else None) for r in radii} | {"queried": queried,
                                                                               "stride": stride}


def _voxel_ids(pts: np.ndarray) -> np.ndarray:
    np = _np()
    p = pts.astype(np.int64)
    return np.unique((p[:, 0] << 42) | (p[:, 1] << 21) | p[:, 2])


def crossings(win: dict) -> int:
    """Voxels shared by an h point and a v point (villa main's exact-match crossing definition)."""
    np = _np()
    h = [_stack(ts) for (p, _), ts in win.items() if p == "h"]
    v = [_stack(ts) for (p, _), ts in win.items() if p != "h"]
    if not h or not v:
        return 0
    return int(len(np.intersect1d(_voxel_ids(_stack(h)), _voxel_ids(_stack(v)), assume_unique=True)))


def counts(win: dict) -> dict:
    out = {}
    for fam in FAMILIES:
        ts = [t for (p, _), tl in win.items() if (p == "h") == (fam == "h") for t in tl]
        out[fam] = {"n_tracks": len(ts), "n_points": int(sum(len(t) for t in ts))}
    return out


def readout(rec: dict) -> dict:
    """DROP-IN or DIFFERS under the bars, with every failing measure."""
    fails = []
    for fam in FAMILIES:
        f = rec["families"][fam]
        ab, ba, ratio = f["cov_a_to_b"]["r2"], f["cov_b_to_a"]["r2"], f["point_ratio_b_over_a"]
        if ab is None or ab < BARS["cov_a_to_b"]:
            fails.append(f"{fam} cov(A to B, 2) {ab} < {BARS['cov_a_to_b']}")
        if ba is None or ba < BARS["cov_b_to_a"]:
            fails.append(f"{fam} cov(B to A, 2) {ba} < {BARS['cov_b_to_a']}")
        lo, hi = BARS["ratio"]
        if ratio is None or not lo <= ratio <= hi:
            fails.append(f"{fam} point ratio B/A {ratio} outside [{lo}, {hi}]")
    ca, cb = rec["crossings"]["a"], rec["crossings"]["b"]
    if cb < BARS["crossings"] * ca:
        fails.append(f"crossings B {cb} < {BARS['crossings']} x A {ca}")
    return {"verdict": "DROP-IN" if not fails else "DIFFERS", "fails": fails}


def compare(a_path, b_path, z0: int, z1: int, b_sha256=None, max_points=MAX_POINTS, a_sha256=None,
            b_mode: str = "whole") -> dict:
    _check_window(z0, z1)
    if max_points < 1:
        raise TrackcmpError(f"--max-points must be at least 1, not {max_points}")
    rec = {"schema": "trackcmp/1", "window": [z0, z1], "a": str(a_path), "b": str(b_path), "b_mode": b_mode,
           "a_sha256": check_sha(a_path, a_sha256), "b_sha256": check_sha(b_path, b_sha256),
           "a_info": info(a_path), "b_info": info(b_path)}
    a_win, rec["a_keys_read"] = load_window(a_path, z0, z1)
    b_win, rec["b_keys_read"] = load_window(b_path, z0, z1, mode=b_mode)
    ca, cb = counts(a_win), counts(b_win)
    rec["families"] = {}
    for fam in FAMILIES:
        na, nb = ca[fam]["n_points"], cb[fam]["n_points"]
        rec["families"][fam] = {
            "a": ca[fam], "b": cb[fam], "point_ratio_b_over_a": (round(nb / na, 4) if na else None),
            "cov_a_to_b": coverage(a_win, b_win, fam, max_points=max_points),
            "cov_b_to_a": coverage(b_win, a_win, fam, max_points=max_points)}
    rec["crossings"] = {"a": crossings(a_win), "b": crossings(b_win)}
    rec["readout"] = readout(rec) if b_mode == "whole" else {"verdict": "DIAGNOSTIC", "fails": [],
                                                             "note": "the readout is defined for whole mode only"}
    return rec


def cut(src, dst, z0: int, z1: int, sha256=None, mode: str = "whole") -> dict:
    """Write DST with SRC's tracks in [z0, z1) (mode as load_window); values re-pickled from plain arrays."""
    _check_new(dst)
    _check_window(z0, z1)
    check_sha(src, sha256)
    win, seen = load_window(src, z0, z1, mode=mode)
    for ts in win.values():
        _check_int32(ts)
    fam = {"h": 0, "vy": 0, "vx": 0}
    with _create(dst) as o:
        for (p, w), ts in sorted(win.items()):
            o[f"{p}:{w}"] = _dumps(ts)
            fam[p] += len(ts)
    return {"dst": str(dst), "window": [z0, z1], "mode": mode, "keys": len(win), "keys_read": seen, "tracks": fam,
            "kept": sum(fam.values())}


def novel_tracks(a_slabs: dict, prefix: str, w: int, tracks, radius: float = UNION_RADIUS,
                 max_covered: float = UNION_MAX_COVERED):
    """B's tracks of slab (prefix, w) that A does not already hold: a track is novel when under max_covered of its
    points have an A point within radius (voxels) in the slab plane, among A's slabs of the same prefix within the
    matching tolerance (ribbons 4 slices, vertical slabs 8 voxels). Every point is queried, no stride.
    Returns (novel tracks, covered share of each input track)."""
    if not tracks:
        return [], []
    tol = H_DZ if prefix == "h" else V_DW
    cand = [pts for (p, aw), pts in a_slabs.items() if p == prefix and abs(aw - w) <= tol and len(pts)]
    if not cand:
        return list(tracks), [0.0] * len(tracks)
    cKDTree = _tree()
    tree = cKDTree(_plane(prefix, _stack(cand)))
    q = _plane(prefix, _stack(tracks))
    d, _ = tree.query(q, k=1, distance_upper_bound=radius + 1e-9)
    hit = d <= radius
    out, shares, i = [], [], 0
    for t in tracks:
        n = len(t)
        s = float(hit[i:i + n].mean()) if n else 1.0
        i += n
        shares.append(s)
        if n and s < max_covered:
            out.append(t)
    return out, shares


def union(a, b, dst, z0: int, z1: int, a_sha256=None, b_sha256=None, b_mode: str = "clip",
          radius: float = UNION_RADIUS, max_covered: float = UNION_MAX_COVERED) -> dict:
    """Write DST: every key and value of A unchanged (byte for byte), plus B's novel tracks in [z0, z1) (b_mode as
    load_window): a B track goes in only when under max_covered of its points lie within radius of A's tracks in the
    matched slab (novel_tracks). A slab that gains tracks is re-pickled as A's arrays followed by the novel ones; a B
    slab A lacks becomes a new key. A is never cut."""
    _check_new(dst)
    _check_window(z0, z1)
    if not (math.isfinite(radius) and radius >= 0):
        raise TrackcmpError(f"--radius must be a number of voxels, 0 or more, not {radius}")
    if not 0 <= max_covered <= 1:
        raise TrackcmpError(f"--max-covered must lie between 0 and 1, not {max_covered}")
    rec = {"schema": "trackcmp-union/1", "a": str(a), "b": str(b), "window": [z0, z1], "b_mode": b_mode,
           "radius": radius, "max_covered": max_covered,
           "a_sha256": check_sha(a, a_sha256) or sha256_file(a), "b_sha256": check_sha(b, b_sha256) or sha256_file(b)}
    b_win, rec["b_keys_read"] = load_window(b, z0, z1, mode=b_mode)
    with dbm.open(str(a), "r") as d:
        a_raw = {k: d[k] for k in d.keys()}
    a_slabs = {}
    for k, v in a_raw.items():
        _, p, w = parse_key(k)
        a_slabs[(p, w)] = _stack(safe_loads(v))
    fam = {f: {"b_tracks": 0, "b_points": 0, "novel_tracks": 0, "novel_points": 0} for f in FAMILIES}
    add = {}
    for (p, w), ts in sorted(b_win.items()):
        f = "h" if p == "h" else "v"
        nov, _ = novel_tracks(a_slabs, p, w, ts, radius=radius, max_covered=max_covered)
        fam[f]["b_tracks"] += len(ts)
        fam[f]["b_points"] += int(sum(len(t) for t in ts))
        fam[f]["novel_tracks"] += len(nov)
        fam[f]["novel_points"] += int(sum(len(t) for t in nov))
        if nov:
            add[f"{p}:{w}"] = nov
            _check_int32(nov + ([a_slabs[p, w]] if (p, w) in a_slabs else []))
    rewritten = added = 0
    with _create(dst) as o:
        for k, v in a_raw.items():
            ks = k.decode() if isinstance(k, bytes) else k
            if ks in add:
                o[ks] = _dumps(safe_loads(v) + add.pop(ks))
                rewritten += 1
            else:
                o[k] = v
        for ks, nov in sorted(add.items()):
            o[ks] = _dumps(nov)
            added += 1
    rec.update(a_keys=len(a_raw), keys_rewritten=rewritten, keys_added=added, families=fam,
               novel_tracks=sum(x["novel_tracks"] for x in fam.values()), dst=str(dst), dst_sha256=sha256_file(dst))
    return rec


def add_arguments(p):
    s = p.add_subparsers(dest="trackcmp_cmd", required=True)
    i = s.add_parser("info", help="key counts, ribbon phase and slab starts of a DBM (reads no value)")
    i.add_argument("dbm")
    i.add_argument("--json", action="store_true")
    c = s.add_parser("compare", help="coverage, counts and crossings of two DBMs on a z window, and the readout")
    c.add_argument("--a", required=True, help="reference DBM")
    c.add_argument("--b", required=True, help="candidate DBM (the source to stand in)")
    c.add_argument("--z0", type=int, required=True)
    c.add_argument("--z1", type=int, required=True)
    c.add_argument("--a-sha256")
    c.add_argument("--b-sha256", help="refuse B unless its sha256 is this")
    c.add_argument("--max-points", type=int, default=MAX_POINTS)
    c.add_argument("--b-mode", choices=("whole", "clip"), default="whole",
                   help="whole: B's tracks lying wholly in the window; clip: B's in-window runs "
                        "(a diagnostic, no readout)")
    c.add_argument("--json", help="write the record here")
    k = s.add_parser("cut", help="a band DBM: the tracks lying wholly in [z0, z1)")
    k.add_argument("src")
    k.add_argument("dst")
    k.add_argument("--z0", type=int, required=True)
    k.add_argument("--z1", type=int, required=True)
    k.add_argument("--sha256")
    k.add_argument("--mode", choices=("whole", "clip"), default="whole")
    u = s.add_parser("union", help="A unchanged plus B's tracks in [z0, z1) that A does not already hold")
    u.add_argument("--a", required=True, help="base DBM, copied unchanged")
    u.add_argument("--b", required=True, help="the DBM whose novel tracks are added")
    u.add_argument("dst")
    u.add_argument("--z0", type=int, required=True)
    u.add_argument("--z1", type=int, required=True)
    u.add_argument("--a-sha256")
    u.add_argument("--b-sha256")
    u.add_argument("--b-mode", choices=("whole", "clip"), default="clip")
    u.add_argument("--radius", type=float, default=UNION_RADIUS)
    u.add_argument("--max-covered", type=float, default=UNION_MAX_COVERED)
    u.add_argument("--json", help="write the record here")


def run(a) -> int:
    try:
        return _run(a)
    except (TrackcmpError, pickle.UnpicklingError, OSError, *dbm.error) as exc:
        print(f"trackcmp: {exc}", file=sys.stderr)
    except MemoryError:
        print("trackcmp: not enough memory for this window", file=sys.stderr)
    return 1


def _run(a) -> int:
    if a.trackcmp_cmd == "union":
        _check_new(a.dst)
        check_target(a.json, a.a, a.b, a.dst)
        out = union(a.a, a.b, a.dst, a.z0, a.z1, a_sha256=a.a_sha256, b_sha256=a.b_sha256, b_mode=a.b_mode,
                    radius=a.radius, max_covered=a.max_covered)
        if a.json:
            Path(a.json).write_text(json.dumps(out, indent=1) + "\n")
        print(json.dumps(out))
        return 0
    if a.trackcmp_cmd == "info":
        out = info(a.dbm)
    elif a.trackcmp_cmd == "compare":
        check_target(a.json, a.a, a.b)
        out = compare(a.a, a.b, a.z0, a.z1, b_sha256=a.b_sha256, max_points=a.max_points, a_sha256=a.a_sha256,
                      b_mode=a.b_mode)
        if a.json:
            Path(a.json).write_text(json.dumps(out, indent=1) + "\n")
    else:
        out = cut(a.src, a.dst, a.z0, a.z1, sha256=a.sha256, mode=a.mode)
    print(json.dumps(out if a.trackcmp_cmd != "compare" else
                     {"window": out["window"], "readout": out["readout"],
                      "families": {f: {k: v for k, v in out["families"][f].items()} for f in FAMILIES},
                      "crossings": out["crossings"]}))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m kit trackcmp", description=__doc__.splitlines()[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
