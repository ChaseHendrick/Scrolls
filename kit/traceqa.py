"""Check a growing surface trace at every step (sheet jumps, folds, crossings, wrong winding, lost surface) and name
the last good step to go back to, instead of finding the bad patch after the run.

  python3 -m kit traceqa check GOOD NEW [--pitch P --umbilicus Y,X | --umbilicus-file U.json] [--json]
                                one step: NEW against the last good snapshot GOOD
  python3 -m kit traceqa scan DIR [same options] [--json]
                                every snapshot in DIR in name order (s2 before s10), as the watcher would judge them
  python3 -m kit traceqa watch DIR [--every S] [--max-min M] [--stop-file F] [--quarantine] [--events FILE|-]
                               [--overwrite] [same options]
                                follow DIR while a tracer writes snapshots; on a bad one write DIR/rollback.json
                                (the last good snapshot still unchanged in DIR), and with --quarantine move the bad
                                snapshot to DIR/_rejected/ (moved, never deleted, never onto another file)

A snapshot is a tifxyz folder (x.tif, y.tif, z.tif, and mask.tif if there is one, read as VC3D reads them) or a .npy
grid of shape (H, W, 3) in z, y, x order with NaN where the surface has no vertex. In a tracer's own loop:

    guard = traceqa.Guard(pitch=40, umbilicus=(y, x))
    grid = guard.offer(grid)      # the new grid if it passes, else the last good one (guard.last says why)

Checks, on the vertices NEW adds or moves. Each threshold is a fraction of the good snapshot's median edge (step), of
the sheet pitch or of a vertex count, so it does not depend on the voxel size:
  jump      a grid edge at a new vertex longer than --jump (3.0) x the median edge
  fold      a new vertex whose normal is turned by more than 120 degrees from the normals of its old grid neighbors
            (of its new ones where it has no old one), or from the normal 2 or 3 grid steps away along a row or
            column; the step fails when more than --fold-max (0.1) of the judged vertices fold, or when a connected line
            of folds runs over more than half of the surface's rows or columns (--fold-max 1 turns both off)
  cross     the surface passes through itself: a grid edge cuts a triangle more than 3 grid steps away (the edge or the
            triangle is new), or a new vertex lies on top of one that far away. Neighboring wraps that touch are no
            fault; new vertices within --cross (0.5) x median edge of another part are only counted (near)
  winding   with a center line and --pitch: a grid edge at a new vertex whose ends differ in radius by more than
            --wind (0.5) x pitch: one end lies on another wrap
  lost      more than --lost-max (0.5) of the good snapshot's vertices are gone
A step is OK when none of these is found, BAD when one is, and NOTHING when there was no new surface to judge: that is
never a pass. Exit codes: 0 OK, 1 BAD, 2 error, 3 nothing judged.
"""

import argparse
import datetime
import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from . import _surfio

DEFAULTS = {"jump": 3.0, "fold_max": 0.1, "cross": 0.5, "wind": 0.5, "lost_max": 0.5}
NEAR = ((-1, 0), (1, 0), (0, -1), (0, 1))
FOLD_REACH = (2, 3)      # grid steps over which a normal must not turn against itself: beside a crease the direct
                         # neighbors mostly lie on the same side, so they alone would hide the fold
FOLD_COS = -0.5          # normals further apart than 120 degrees: a wrinkle of a real sheet turns less, a fold back 180
FOLD_LINE = (0.5, 5)      # a connected line of folds over more than this share of the surface's rows (or columns), and
                         # more than this many of them, is a sheet folded back: a wrinkle ends sooner
ON_TOP = 0.01            # median edges: a vertex this close to another part of the surface lies on it
OK, BAD, NOTHING = "OK", "BAD", "NOTHING"
EXIT = {OK: 0, BAD: 1, NOTHING: 3}
EXAMPLES = 50            # most examples of each fault kept in a result
APART = 3                # grid steps: vertices this close in the grid may lie close in space
PAIRS = 2_000_000        # candidate pairs measured at once by the cross check
MANY = 10_000            # crossings found before the search stops: a crushed surface has millions


class TraceError(ValueError):
    """A snapshot, a center line or a setting that cannot be used."""


def _np():
    try:
        import numpy as np
    except ImportError as exc:
        raise TraceError("kit traceqa needs numpy: python -m pip install numpy") from exc
    return np


# ------------------------------------------------------------------ io


def as_grid(grid, name="the grid"):
    """An (H, W, 3) float64 grid (z, y, x) with NaN where there is no vertex. An infinite value is refused."""
    np = _np()
    g = np.asarray(grid)
    if g.ndim != 3 or g.shape[-1] != 3 or g.dtype.kind not in "iuf":
        raise TraceError(f"{name}: want an (H, W, 3) grid of numbers, got shape {g.shape} of {g.dtype}")
    g = g.astype("float64")
    if np.isinf(g).any():
        raise TraceError(f"{name}: {int(np.isinf(g).any(-1).sum())} vertices hold an infinite value")
    g[np.isnan(g).any(-1)] = np.nan
    return g


def load(path):
    """The as_grid of a tifxyz folder or a .npy file. A cut or unreadable file raises."""
    np = _np()
    p = Path(path)
    if p.is_dir():
        from . import meshqa
        patch = meshqa.load_patch(p)
        if patch.read_errors:
            raise TraceError(f"{p}: " + "; ".join(f"{k}: {v}" for k, v in sorted(patch.read_errors.items())))
        if not patch.shapes_agree():
            raise TraceError(f"{p}: x, y and z tifs differ in shape")
        g = np.stack([patch.z, patch.y, patch.x], axis=-1).astype("float64")
        g[~patch.valid] = np.nan
        return as_grid(g, p)
    if p.suffix.lower() != ".npy":
        if not p.exists():
            raise TraceError(f"{p}: does not exist")
        raise TraceError(f"{p}: a snapshot is a tifxyz folder or a .npy grid")
    try:
        g = np.load(str(p), allow_pickle=False)
    except OSError:
        raise
    except Exception as exc:  # noqa: BLE001 - an empty or cut file raises EOFError or ValueError
        raise TraceError(f"{p}: cannot read ({type(exc).__name__}: {exc})") from exc
    return as_grid(g, p)


def _order(path):
    """Sort key of a snapshot name: runs of digits by value, so s2 comes before s10."""
    parts = re.split(r"([0-9]+)", path.name)
    return [int(t) if k % 2 else t for k, t in enumerate(parts)], path.name


def snapshots(folder):
    """The snapshots in a folder in name order: .npy files and folders with an x.tif, y.tif or z.tif. Names that start
    with `_` or `.` are skipped."""
    d = Path(folder)
    if not d.is_dir():
        raise TraceError(f"{d}: not a folder")
    return sorted((p for p in d.iterdir() if not p.name.startswith(("_", "."))
                   and (p.suffix.lower() == ".npy" or (p.is_dir() and any((p / f"{a}.tif").exists() for a in "xyz")))),
                  key=_order)


# ------------------------------------------------------------------ geometry


def _valid(g):
    return _np().isfinite(g).all(-1)


def median_edge(g):
    """Median length of the grid edges between valid neighbors (NaN with none)."""
    np = _np()
    v = _valid(g)
    e = [np.linalg.norm(g[1:] - g[:-1], axis=-1)[v[1:] & v[:-1]],
         np.linalg.norm(g[:, 1:] - g[:, :-1], axis=-1)[v[:, 1:] & v[:, :-1]]]
    e = np.concatenate(e)
    return float(np.median(e)) if e.size else float("nan")


def _steps(np, g, axis):
    """Central differences along a grid axis, one-sided at the rim and beside holes, NaN where neither side is there."""
    a = np.moveaxis(g, axis, 0)
    fwd = np.full_like(a, np.nan)
    fwd[:-1] = a[1:] - a[:-1]
    back = np.full_like(a, np.nan)
    back[1:] = fwd[:-1]
    d = np.where(np.isfinite(fwd) & np.isfinite(back), (fwd + back) / 2, np.where(np.isfinite(fwd), fwd, back))
    return np.moveaxis(d, 0, axis)


def normals(g):
    """Per-vertex unit normal (NaN where it cannot be formed)."""
    np = _np()
    n = np.cross(_steps(np, g, 0), _steps(np, g, 1))
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ln > 0, n / ln, np.nan)


def radius(g, umb):
    """Distance of each vertex from the center line: umb is (y, x), or [z, y, x] points (interpolated in z; beyond the
    first and last point the center stays where that point is)."""
    np = _np()
    pts = np.asarray(umb, dtype="float64")
    if pts.ndim == 1:
        cy, cx = pts
    else:
        z = np.where(np.isfinite(g[..., 0]), g[..., 0], pts[0, 0])
        cy, cx = np.interp(z, pts[:, 0], pts[:, 1]), np.interp(z, pts[:, 0], pts[:, 2])
    return np.hypot(g[..., 1] - cy, g[..., 2] - cx)


def center_line(umb):
    """A checked center line: (y, x), or an array of [z, y, x] points sorted by z."""
    np = _np()
    try:
        pts = np.asarray(umb, dtype="float64")
    except (TypeError, ValueError) as exc:
        raise TraceError("a center line is Y,X or a list of [z, y, x] points") from exc
    if not np.isfinite(pts).all() or not (pts.shape == (2,) or (pts.ndim == 2 and len(pts) and pts.shape[1] == 3)):
        raise TraceError("a center line is Y,X or a list of [z, y, x] points, all finite")
    if pts.ndim == 1:
        return pts
    pts = pts[np.argsort(pts[:, 0], kind="stable")]
    if (np.diff(pts[:, 0]) == 0).any():
        raise TraceError("the center line has two points at one z")
    return pts


def umbilicus_from_file(path):
    """The center line of a JSON file that holds a list of [z, y, x] points."""
    try:
        return center_line(json.loads(Path(path).read_text(encoding="utf-8")))
    except ValueError as exc:
        raise TraceError(f"{path}: not a JSON list of [z, y, x] points ({exc})") from exc


# ------------------------------------------------------------------ the step check


def _settings(pitch, umbilicus, cfg):
    cfg = dict(cfg or {})
    extra = set(cfg) - set(DEFAULTS)
    if extra:
        raise TraceError(f"unknown settings {sorted(extra)}; one of {sorted(DEFAULTS)}")
    cfg = dict(DEFAULTS, **cfg)
    for k, v in cfg.items():
        if not math.isfinite(v) or v < 0 or (k in ("fold_max", "lost_max") and v > 1):
            raise TraceError(f"{k} must be " + ("a share from 0 to 1" if k in ("fold_max", "lost_max")
                                               else "a number from 0 up") + f", not {v}")
    if (pitch is None) != (umbilicus is None):
        raise TraceError("the winding check needs both a pitch and a center line; give both or neither")
    if pitch is not None and not (math.isfinite(pitch) and pitch > 0):
        raise TraceError(f"the pitch must be a positive number of voxels, not {pitch}")
    return cfg, None if umbilicus is None else center_line(umbilicus)


def _pad(np, g, h, w):
    out = np.full((h, w, 3), np.nan)
    out[:g.shape[0], :g.shape[1]] = g
    return out


def _side(np, a, d, fill):
    """`a` moved so that each place holds its grid neighbor in direction d, `fill` beyond the rim."""
    out = np.full_like(a, fill)
    di, dj = d
    H, W = a.shape[:2]
    out[max(0, -di):H - max(0, di), max(0, -dj):W - max(0, dj)] = \
        a[max(0, di):H - max(0, -di), max(0, dj):W - max(0, -dj)]
    return out


def _contacts(np, g, valid, moved, lim):
    """[i, j, a, b] for each moved vertex with another vertex within `lim` in space and more than APART grid steps
    away (one partner each). Vertices are sorted into cells of size `lim`, and only the 27 cells around are compared."""
    if lim <= 0:
        return np.zeros((0, 4), np.int64)
    at, pts = np.argwhere(valid), g[valid]
    cell = np.floor((pts - pts.min(axis=0)) / lim).astype(np.int64) + 1
    size = cell.max(axis=0) + 2
    if float(size[0]) * float(size[1]) * float(size[2]) >= 2 ** 62:
        raise TraceError("the surface is too large for its step: a vertex lies far from all others, or the step is "
                         "nearly 0")
    key = (cell[:, 0] * size[1] + cell[:, 1]) * size[2] + cell[:, 2]
    order = np.argsort(key, kind="stable")
    key_s = key[order]
    todo = np.flatnonzero(moved[valid])
    partner = np.full(len(pts), -1, np.int64)

    def compare(a, b):
        hit = (np.abs(at[a] - at[b]).max(axis=1) > APART) & (np.linalg.norm(pts[a] - pts[b], axis=1) < lim)
        partner[a[hit]] = b[hit]

    for dz in (0, -1, 1):
        for dy in (0, -1, 1):
            for dx in (0, -1, 1):
                q = todo[partner[todo] < 0]
                want = key[q] + (dz * size[1] + dy) * size[2] + dx
                lo, hi = np.searchsorted(key_s, want, "left"), np.searchsorted(key_s, want, "right")
                n = hi - lo
                q, lo, n = q[n > 0], lo[n > 0], n[n > 0]
                for end in (lo, lo + n - 1):     # many vertices in one place: the ends of the cell settle most of them
                    compare(q, order[end])
                open_ = (partner[q] < 0) & (n > 2)
                q, lo, n = q[open_], lo[open_], n[open_]
                start = 0
                total = np.cumsum(n)
                while start < len(q):            # in pieces, so many vertices in one cell cannot fill the memory
                    base = total[start - 1] if start else 0
                    stop = max(start + 1, int(np.searchsorted(total, base + PAIRS, "right")))
                    k = n[start:stop]
                    a = np.repeat(q[start:stop], k)
                    b = order[np.repeat(lo[start:stop], k) + np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k)]
                    compare(a, b)
                    start = stop
    a = np.flatnonzero(partner >= 0)
    return np.concatenate([at[a], at[partner[a]]], axis=1)


def _pairs(pair_blocks, refused, a, b, r):
    """pair_blocks over all of `a`, in halves where it refuses a search as too large."""
    try:
        yield from pair_blocks(a, b, r)
    except refused:
        if len(a) < 2:
            raise
        half = len(a) // 2
        yield from _pairs(pair_blocks, refused, a[:half], b, r)
        for i, j in _pairs(pair_blocks, refused, a[half:], b, r):
            yield i + half, j


def _fold_line(np, folds, valid):
    """The longest connected line of folded vertices: (grid steps, share of the surface's rows or columns)."""
    spans = [max(1, int(np.ptp(np.flatnonzero(valid.any(axis=1 - k)))) + 1) for k in (0, 1)] if valid.any() else [1, 1]
    left, best = set(map(tuple, np.argwhere(folds).tolist())), (0, 0.0)
    while left:
        line = [left.pop()]
        for i, j in line:
            for near in ((i + a, j + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if near in left:
                    left.remove(near)
                    line.append(near)
        for k in (0, 1):
            n = max(v[k] for v in line) - min(v[k] for v in line) + 1
            if n > FOLD_LINE[1]:
                best = max(best, (n, round(n / spans[k], 4)), key=lambda x: x[1])
    return best


def _passes(np, g, valid, moved, longest):
    """[i, j, a, b] for each grid edge from (i, j) that cuts one of the two triangles of the quad at (a, b), more than
    APART grid steps away, when a vertex of the edge or of the quad is moved. A quad with one vertex missing has one
    triangle. Edges and quads longer than `longest` are left out: they are a fault of their own (jump). The search stops
    after MANY."""
    from .certify import CertifyError, pair_blocks
    h, w = valid.shape
    index = np.stack(np.meshgrid(np.arange(h), np.arange(w), indexing="ij"), axis=-1)
    none = np.zeros((0, 4), np.int64)
    edges = []
    for d in ((1, 0), (0, 1)):
        ok = valid[:h - d[0], :w - d[1]] & valid[d[0]:, d[1]:]
        at = index[:h - d[0], :w - d[1]][ok]
        edges.append(np.concatenate([at, at + d], axis=1))
    edges = np.concatenate(edges)
    corners = np.stack([valid[:-1, :-1], valid[:-1, 1:], valid[1:, :-1], valid[1:, 1:]], axis=-1)
    use = corners.sum(axis=-1) >= 3
    quads, corners = index[:-1, :-1][use], corners[use]
    if not len(edges) or not len(quads):
        return none
    p, q = g[edges[:, 0], edges[:, 1]], g[edges[:, 2], edges[:, 3]]
    around = [(0, 0), (0, 1), (1, 0), (1, 1)]
    corner = np.stack([g[quads[:, 0] + a, quads[:, 1] + b] for a, b in around], axis=1)
    for gone, stand_in in ((0, 1), (1, 3), (2, 3), (3, 1)):      # then one of the two triangles below has no area
        corner[~corners[:, gone], gone] = corner[~corners[:, gone], stand_in]
    new_e = moved[edges[:, 0], edges[:, 1]] | moved[edges[:, 2], edges[:, 3]]
    new_q = np.any([moved[quads[:, 0] + a, quads[:, 1] + b] for a, b in around], axis=0)
    mid, half = (p + q) / 2, np.linalg.norm(q - p, axis=1) / 2
    center = corner.mean(axis=1)
    reach = np.linalg.norm(corner - center[:, None], axis=2).max(axis=1)
    long_e, long_q = half > 1.5 * np.median(half), reach > 1.5 * np.median(reach)
    hits = [none]
    try:
        sizes = ((~long_e, ~long_q), (long_e, np.ones_like(long_q)), (~long_e, long_q))      # few long ones: apart
        ages = ((new_e, np.ones_like(new_q)), (~new_e, new_q))                               # never old against old
        for (es, qs), (age_e, age_q) in ((x, y) for x in sizes for y in ages):
            es = np.flatnonzero(es & age_e & (2 * half <= longest))
            qs = np.flatnonzero(qs & age_q & (reach <= longest))
            if not len(es) or not len(qs):
                continue
            far = half[es].max() + reach[qs].max()                   # leave out what lies outside the other's box
            es = es[((mid[es] >= center[qs].min(axis=0) - far) & (mid[es] <= center[qs].max(axis=0) + far)).all(axis=1)]
            if not len(es):
                continue
            qs = qs[((center[qs] >= mid[es].min(axis=0) - far) & (center[qs] <= mid[es].max(axis=0) + far)).all(axis=1)]
            if not len(qs):
                continue
            for a, b in _pairs(pair_blocks, CertifyError, mid[es], center[qs], far):
                a, b = es[a], qs[b]
                gap = np.maximum(quads[b] - edges[a, 2:], edges[a, :2] - quads[b] - 1).max(axis=1)
                keep = (gap > APART) & (np.linalg.norm(mid[a] - center[b], axis=1) <= half[a] + reach[b])
                a, b = a[keep], b[keep]
                way, hit = q[a] - p[a], np.zeros(len(a), bool)
                for i0, i1, i2 in ((0, 1, 2), (3, 2, 1)):          # Moeller and Trumbore: does the edge cut the triangle
                    e1, e2 = corner[b, i1] - corner[b, i0], corner[b, i2] - corner[b, i0]
                    s = p[a] - corner[b, i0]
                    n = np.cross(way, e2)
                    det = (e1 * n).sum(axis=1)
                    m = np.cross(s, e1)
                    with np.errstate(divide="ignore", invalid="ignore"):   # det 0: they are parallel
                        u, v, t = (s * n).sum(axis=1) / det, (way * m).sum(axis=1) / det, (e2 * m).sum(axis=1) / det
                        hit |= (det != 0) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)
                hits.append(np.concatenate([edges[a[hit], :2], quads[b[hit]]], axis=1))
                if sum(map(len, hits)) >= MANY:
                    return np.concatenate(hits)
    except CertifyError as exc:
        raise TraceError(f"cannot look for a crossing: {exc}") from exc
    return np.concatenate(hits)


def check_step(good, new, pitch=None, umbilicus=None, cfg=None):
    """Judge NEW against GOOD (None: the first snapshot, judged against itself). Returns a dict: `verdict` OK, BAD or
    NOTHING, `ok`, `faults` (the names of the checks that failed), `why`, counts and examples."""
    np = _np()
    cfg, umb = _settings(pitch, umbilicus, cfg)
    new = as_grid(new, "the new snapshot")
    if good is not None:
        good = as_grid(good, "the good snapshot")
        if not _valid(good).any():
            raise TraceError("the good snapshot has no vertex; there is nothing to compare with")
        h, w = (max(a, b) for a, b in zip(good.shape[:2], new.shape[:2]))
        good, new = _pad(np, good, h, w), _pad(np, new, h, w)
    vn = _valid(new)
    vg = _valid(good) if good is not None else np.zeros_like(vn)
    edge = median_edge(good) if good is not None else float("nan")
    if not (math.isfinite(edge) and edge > 0):
        edge = median_edge(new) if vn.any() else float("nan")
    out = {"verdict": NOTHING, "ok": False, "faults": [], "why": None, "vertices": int(vn.sum()), "new": 0,
           "new_alone": 0, "edge": edge if math.isfinite(edge) else None, "edges_judged": 0, "winding_judged": False,
           "jump": [], "n_jump": 0, "fold": 0.0, "n_fold": 0, "fold_judged": 0, "fold_line": 0.0, "cross": [], "n_cross": 0, "n_near": 0,
           "winding": [], "n_winding": 0, "lost": 0.0, "n_lost": int((vg & ~vn).sum())}
    if vg.any():
        out["lost"] = round(out["n_lost"] / int(vg.sum()), 4)
        if out["n_lost"] / int(vg.sum()) > cfg["lost_max"]:
            out["faults"].append("lost")
    if not (math.isfinite(edge) and edge > 0):
        out["why"] = "no grid edge to measure a step from"
        if out["faults"]:
            out["verdict"] = BAD
        return out
    moved = vn.copy()
    if good is not None:
        moved &= ~vg | (np.linalg.norm(np.nan_to_num(new - good), axis=-1) > 1e-6 * edge)
    out["new"] = int(moved.sum())
    nn = normals(new)
    ref = normals(good) if good is not None else None
    r = radius(new, umb) if umb is not None else None
    old_sum, new_sum = np.zeros_like(new), np.zeros_like(new)
    any_near, jumps, winds = np.zeros_like(vn), [], []
    index = np.stack(np.meshgrid(np.arange(vn.shape[0]), np.arange(vn.shape[1]), indexing="ij"), axis=-1)
    for d in NEAR:
        near = moved & _side(np, vn, d, False)
        any_near |= near
        # an edge between two new vertices is seen from both ends; count it once
        once = near & ~(_side(np, moved, d, False) & (d[0] + d[1] < 0))
        at = index[once]
        out["edges_judged"] += len(at)
        length = np.linalg.norm(_side(np, new, d, np.nan) - new, axis=-1)[once]
        bad = length > cfg["jump"] * edge
        jumps += [[int(i), int(j), int(i + d[0]), int(j + d[1]), round(float(v / edge), 2)]
                  for (i, j), v in zip(at[bad], length[bad])]
        if r is not None:
            dr = (r - _side(np, r, d, np.nan))[once]
            bad = np.abs(dr) > cfg["wind"] * pitch
            winds += [[int(i), int(j), int(i + d[0]), int(j + d[1]), round(float(v), 1)]
                      for (i, j), v in zip(at[bad], dr[bad])]
        new_sum += np.nan_to_num(_side(np, nn, d, np.nan))
        if ref is not None:
            old_sum += np.nan_to_num(_side(np, ref, d, np.nan))
    out["new_alone"] = int((moved & ~any_near).sum())
    out["winding_judged"] = bool(r is not None and out["edges_judged"])
    around = np.where(np.linalg.norm(old_sum, axis=-1, keepdims=True) > 0, old_sum, new_sum)
    size = np.linalg.norm(around, axis=-1)
    judged = moved & np.isfinite(nn).all(-1) & (size > 0)
    unit = np.nan_to_num(nn)
    against = (around * unit).sum(-1) < FOLD_COS * size
    for d in NEAR:
        for k in FOLD_REACH:
            if k < vn.shape[0 if d[0] else 1]:
                against |= (_side(np, unit, (d[0] * k, d[1] * k), 0.0) * unit).sum(-1) < FOLD_COS
    folds = judged & against
    share, line = folds.sum() / max(1, judged.sum()), _fold_line(np, folds, vn)[1]
    cross = np.zeros((0, 4), np.int64)
    if moved.any() and cfg["cross"]:
        out["n_near"] = len(_contacts(np, new, vn, moved, cfg["cross"] * edge))
        cross = np.concatenate([_contacts(np, new, vn, moved, ON_TOP * edge),
                                _passes(np, new, vn, moved, cfg["jump"] * edge)])
    out.update(jump=jumps[:EXAMPLES], n_jump=len(jumps), winding=winds[:EXAMPLES], n_winding=len(winds),
               fold=round(float(share), 4), n_fold=int(folds.sum()), fold_judged=int(judged.sum()), fold_line=line,
               cross=[[int(v) for v in row] for row in cross[:EXAMPLES]], n_cross=len(cross))
    folded = share > cfg["fold_max"] or (line > FOLD_LINE[0] and cfg["fold_max"] < 1)
    out["faults"] += [k for k, hit in (("jump", jumps), ("cross", len(cross)), ("winding", winds),
                                       ("fold", folded)) if hit]
    if out["faults"]:
        out["verdict"] = BAD
    elif not out["new"]:
        out["why"] = "no vertex was added or moved" if vn.any() else "the snapshot has no vertex"
    elif not out["edges_judged"]:
        out["why"] = "no new vertex has a grid neighbor"
    else:
        out["verdict"], out["ok"] = OK, True
    return out


def summary(r):
    """One line about a check_step result."""
    alone = f", {r['new_alone']} of them with no grid neighbor" if r["new_alone"] else ""
    if r["verdict"] == OK:
        near = f", {r['n_near']} near another part of the surface" if r["n_near"] else ""
        return f"OK ({r['new']} new vertices{alone}{near})"
    if r["verdict"] == NOTHING:
        return f"NOTHING judged: {r['why']}"
    said = {"fold": f"fold share {r['fold']} ({r['n_fold']} vertices, a line over {r['fold_line']} of the surface)", "lost": f"lost {r['n_lost']} vertices "
            f"(share {r['lost']})", **{k: f"{k} {r[f'n_{k}']}" for k in ("jump", "cross", "winding")}}
    return "BAD: " + ", ".join(said[k] for k in r["faults"])


class Guard:
    """Rollback inside a tracer's loop: offer each new grid, get back the grid to continue from. `last` is the newest
    check_step result, `good` the last good grid (None before the first). `log`, when given, is called with a dict per
    step."""

    def __init__(self, pitch=None, umbilicus=None, cfg=None, log=None):
        _settings(pitch, umbilicus, cfg)
        self.pitch, self.umbilicus, self.cfg, self.log = pitch, umbilicus, cfg, log
        self.good, self.last = None, None
        self.step = self.rejected = 0

    def offer(self, grid):
        """The new grid when it passes; else a copy of the last good one, or None when no grid has passed yet."""
        self.step += 1
        self.last = check_step(self.good, grid, self.pitch, self.umbilicus, self.cfg)
        if self.log:
            self.log({"step": self.step, "verdict": self.last["verdict"], "summary": summary(self.last)})
        if self.last["ok"]:
            self.good = _np().array(grid)
            return grid
        self.rejected += self.last["verdict"] == BAD
        return None if self.good is None else self.good.copy()


# ------------------------------------------------------------------ folder modes


def scan(folder, pitch=None, umbilicus=None, cfg=None):
    """Judge every snapshot in name order against the last good one; one dict each. An unreadable one raises."""
    good, good_name, out = None, None, []
    for p in snapshots(folder):
        g = load(p)
        r = check_step(good, g, pitch, umbilicus, cfg)
        out.append({"snapshot": p.name, "against": good_name, **r})
        if r["ok"]:
            good, good_name = g, p.name
    return out


def overall(verdicts):
    """BAD when any step is bad, OK when at least one passed and none is bad, else NOTHING."""
    verdicts = list(verdicts)
    return BAD if BAD in verdicts else OK if OK in verdicts else NOTHING


def _state(p):
    """Size and time of a snapshot's files, to see that it changed."""
    files = sorted(p.iterdir()) if p.is_dir() else [p]
    return tuple((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files)


def quarantine(path, folder):
    """Move a snapshot into FOLDER/_rejected/ under a free name and return its new path. A link is refused, and so is a
    _rejected that is not a real folder; nothing is replaced."""
    path, box = Path(path), Path(folder) / "_rejected"
    if path.is_symlink():
        raise TraceError(f"{path}: is a link; not moved")
    if path.resolve().parent != Path(folder).resolve():
        raise TraceError(f"{path}: is not directly in {folder}; not moved")
    if box.is_symlink() or (box.exists() and not box.is_dir()):
        raise TraceError(f"{box}: is a link or a file, not a folder; nothing is moved there")
    box.mkdir(exist_ok=True)
    to, n = box / path.name, 1
    while os.path.lexists(to):
        n += 1
        to = box / f"{path.stem}-{n}{path.suffix}"
    os.rename(path, to)          # a rename inside one folder: no copy, so nothing is deleted
    return to


def _last_good(folder, passed):
    """The newest passed snapshot whose files are still as they were when it passed: (grid, name), or (None, None).
    `passed` is a list of (name, state), oldest first; entries that were changed or removed since are dropped."""
    while passed:
        name, state = passed[-1]
        try:
            if _state(folder / name) == state:
                g = load(folder / name)
                if _state(folder / name) == state:
                    return g, name
        except (OSError, ValueError):
            pass
        passed.pop()
    return None, None


def _write_whole(path, text):
    """Write beside the file and rename, so a reader never sees half of it."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="._")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def watch(folder, pitch=None, umbilicus=None, cfg=None, every=30.0, max_min=None, stop_file=None, move_bad=False,
          log=None, say=print, sleep=time.sleep, now=time.time):
    """Follow a folder until `max_min` minutes have passed, `stop_file` exists or Ctrl-C; one last look is taken after
    either. Returns {"verdict", "good", "judged", "bad", "unreadable"}. rollback.json is replaced at each bad step."""
    folder = Path(folder)
    _settings(pitch, umbilicus, cfg)
    if not (math.isfinite(every) and every > 0) or (max_min is not None and not max_min >= 0):
        raise TraceError("--every must be above 0 and --max-min at least 0")
    snapshots(folder)
    good, good_name, passed, seen, verdicts, bad, unreadable = None, None, [], {}, [], [], {}
    t0 = now()
    try:
        while True:
            last = (max_min is not None and now() - t0 >= max_min * 60) or \
                   (stop_file is not None and Path(stop_file).exists())
            for p in snapshots(folder):
                try:
                    state = _state(p)
                    if seen.get(p.name) == state:
                        continue
                    g = load(p)
                    if _state(p) != state:
                        raise TraceError("it changed while it was read")
                    r = check_step(good, g, pitch, umbilicus, cfg)
                except (OSError, ValueError) as exc:     # perhaps still being written: look again next time
                    if unreadable.get(p.name) != str(exc):
                        say(f"traceqa: {p.name}: not readable yet ({exc})")
                    unreadable[p.name] = str(exc)
                    continue
                unreadable.pop(p.name, None)
                seen[p.name] = state
                verdicts.append(r["verdict"])
                against = good_name
                if r["verdict"] == BAD:       # the good one may have been written over, by this snapshot or another
                    good, good_name = _last_good(folder, passed)
                event = {"snapshot": p.name, "against": against, "verdict": r["verdict"], "summary": summary(r),
                         "rollback_to": good_name if r["verdict"] == BAD else None}
                say(f"traceqa: {p.name}: {summary(r)}")
                if r["ok"]:
                    good, good_name = g, p.name
                    passed = [s for s in passed if s[0] != p.name] + [(p.name, state)]
                elif r["verdict"] == BAD:
                    bad.append(p.name)
                    if move_bad:
                        try:
                            to = quarantine(p, folder)
                            event["moved_to"] = str(to.relative_to(folder))
                            seen.pop(p.name, None)
                        except (OSError, ValueError) as exc:
                            event["not_moved"] = str(exc)
                            say(f"traceqa: {p.name}: not moved ({exc})")
                    rb = {"bad": p.name, "rollback_to": good_name, "at": _utc(), "moved_to": event.get("moved_to"),
                          "problems": r}
                    _write_whole(folder / "rollback.json", json.dumps(rb, indent=2, allow_nan=False) + "\n")
                if log:
                    log(event)
            if last:
                break
            sleep(every)
    except KeyboardInterrupt:
        say("traceqa: stopped")
    good_name = _last_good(folder, passed)[1]        # it may have been written over or removed since it passed
    return {"verdict": overall(verdicts), "good": good_name, "judged": len(verdicts), "bad": bad,
            "unreadable": sorted(unreadable)}


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ CLI


def _common(c):
    c.add_argument("--pitch", type=float, help="sheet pitch in voxels, for the winding check (needs a center line)")
    u = c.add_mutually_exclusive_group()
    u.add_argument("--umbilicus", help="Y,X of a straight center line")
    u.add_argument("--umbilicus-file", help="JSON list of [z, y, x] center points")
    c.add_argument("--jump", type=float, default=DEFAULTS["jump"], help="longest edge, in median edges")
    c.add_argument("--fold-max", type=float, default=DEFAULTS["fold_max"], help="largest share of folded vertices; 1 turns the fold check off")
    c.add_argument("--cross", type=float, default=DEFAULTS["cross"],
                   help="count new vertices this close to another part of the surface, in median edges; it "
                   "is no fault (0: this count and the search for crossings are off)")
    c.add_argument("--wind", type=float, default=DEFAULTS["wind"],
                   help="largest change of radius along an edge, in pitches")
    c.add_argument("--lost-max", type=float, default=DEFAULTS["lost_max"],
                   help="largest share of the good snapshot's vertices that may vanish")


def add_arguments(p):
    sub = p.add_subparsers(dest="action", required=True)
    c = sub.add_parser("check", help="judge one new snapshot against the last good one")
    c.add_argument("good", help="the last good snapshot (tifxyz folder or .npy)")
    c.add_argument("new", help="the new snapshot")
    _common(c)
    c.add_argument("--json", action="store_true", help="print the whole result as JSON")
    c = sub.add_parser("scan", help="judge every snapshot of a folder in name order")
    c.add_argument("folder", help="folder of snapshots")
    _common(c)
    c.add_argument("--json", action="store_true", help="print one object per snapshot as JSON")
    c = sub.add_parser("watch", help="follow a folder while a tracer writes snapshots")
    c.add_argument("folder", help="folder a tracer writes snapshots into")
    c.add_argument("--every", type=float, default=30.0, help="seconds between looks at the folder")
    c.add_argument("--max-min", type=float, help="stop after this many minutes")
    c.add_argument("--stop-file", help="stop when this file exists")
    c.add_argument("--quarantine", action="store_true", help="move a bad snapshot to FOLDER/_rejected/")
    c.add_argument("--events", help="write one JSON line per snapshot to this new file, or - for stdout")
    c.add_argument("--overwrite", action="store_true",
                   help="let this run replace an existing FOLDER/rollback.json and --events file")
    _common(c)
    p.set_defaults(func=run)


def _watch(a, umb, cfg):
    folder = Path(a.folder)
    rollback = folder / "rollback.json"
    to_file = a.events not in (None, "-")
    _surfio.check_outputs([rollback, a.events if to_file else None], [*snapshots(folder), a.umbilicus_file],
                          a.overwrite)
    box = folder / "_rejected"
    if a.quarantine and (box.is_symlink() or (box.exists() and not box.is_dir())):
        raise TraceError(f"{box}: is a link or a file, not a folder; nothing is moved there")
    if a.stop_file and Path(a.stop_file).exists():
        raise TraceError(f"{a.stop_file}: the stop file is already there; remove it first")
    say = (lambda s: print(s, file=sys.stderr, flush=True)) if a.events == "-" else (lambda s: print(s, flush=True))
    out = open(a.events, "w" if a.overwrite else "x", encoding="utf-8") if to_file else sys.stdout
    try:
        if rollback.exists():
            rollback.unlink()          # --overwrite: an earlier run's answer must not stand for this one
        log = None
        if a.events:
            def log(event):
                print(json.dumps({"t": _utc(), **event}, allow_nan=False), file=out, flush=True)
        res = watch(folder, a.pitch, umb, cfg, a.every, a.max_min, a.stop_file, a.quarantine, log, say)
    finally:
        if to_file:
            out.close()
    left = f"; never readable: {', '.join(res['unreadable'])}" if res["unreadable"] else ""
    say(f"traceqa: {res['verdict']}: {res['judged']} judged, {len(res['bad'])} bad, last good {res['good']}{left}")
    return 3 if res["verdict"] == OK and res["unreadable"] else EXIT[res["verdict"]]


def run(a):
    try:
        umb = None
        if a.umbilicus_file:
            umb = umbilicus_from_file(a.umbilicus_file)
        elif a.umbilicus:
            try:
                umb = tuple(float(s) for s in a.umbilicus.split(","))
            except ValueError as exc:
                raise TraceError(f"--umbilicus is Y,X, not {a.umbilicus}") from exc
            if len(umb) != 2:
                raise TraceError(f"--umbilicus is Y,X, not {a.umbilicus}")
        cfg = {k: getattr(a, k) for k in DEFAULTS}
        _settings(a.pitch, umb, cfg)
        if a.action == "watch":
            return _watch(a, umb, cfg)
        if a.action == "check":
            r = check_step(load(a.good), load(a.new), a.pitch, umb, cfg)
            print(json.dumps(r, indent=2, allow_nan=False) if a.json else f"traceqa: {summary(r)}")
            return EXIT[r["verdict"]]
        rows = scan(a.folder, a.pitch, umb, cfg)
        if a.json:
            print(json.dumps(rows, indent=2, allow_nan=False))
        else:
            for r in rows:
                print(f"{r['snapshot']}: {summary(r)}")
        if not rows:
            print(f"traceqa: {a.folder} holds no snapshot (a .npy grid or a tifxyz folder)", file=sys.stderr)
        return EXIT[overall(r["verdict"] for r in rows)]
    except (OSError, ValueError) as exc:
        print(f"traceqa: {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit traceqa",
                                description="Check a growing surface trace at every step and name the last good one.")
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
