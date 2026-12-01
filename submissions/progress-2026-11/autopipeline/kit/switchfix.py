"""Detect sheet switches in a traced tifxyz and cut the trace back to its seed's winding: `kit switchfix`.

  kit switchfix detect SURF --prediction P [--seed X Y Z] [--json] [--out FILE]
        classify every vertex from the surface prediction along its normal (on a sheet and clear, off every sheet,
        or in a contact zone where another sheet lies within 8 voxels), find jump edges, and flag every vertex that
        the seed's winding cannot reach without crossing one of them
  kit switchfix repair SURF OUT --prediction P [--seed X Y Z] [--record FILE]
        the same, then write OUT: a new tifxyz with the flagged vertices removed and a JSON record; SURF is never
        modified
  kit switchfix triage SURF OUT --prediction P [--seed X Y Z] [--record FILE]
        detect with the frozen parameters; a trace whose off-sheet and contact share is at most TRIAGE's max_share
        is copied whole, one above it is cut with the hard parameters (contact zone 12 voxels); see TRIAGE
  kit switchfix barrier SURF OUT --prediction P [--seed X Y Z] [--record FILE]
        keep the seed's component under kit.sheetgap's one-sheet rule with its contact barrier (BARRIER): cut where
        the touching sheet shows on both sides of the trace; P must be a prediction in the open-data bucket
  kit switchfix barrier2 SURF OUT --prediction P [--seed X Y Z] [--record FILE]
        barrier version 2 (BARRIER2): as barrier, but a hop zone is grouped and cut wider (27 cells, not 9), so a
        hop through a long merge is cut, and a seed whose own part is lost refuses instead of keeping another piece
  kit switchfix params  print the frozen parameters and their digest

What it is. A repair that needs no reference winding and no person: it removes the parts of a trace that could be
on another winding and keeps the part its seed's winding reaches. It does not move any vertex back onto the right
sheet; what it cuts is lost, not mended. That is the best this repository can do without references today
(a note of the source repository, "Survey"): every open method that relabels or regrows switched parts needs references, a fitted
spiral, several traces or a person's corrections.

Why it can work (Interpretation). The tracer keeps a grid trace on the predicted sheet (docs/logs/
2026-10-09-trace-normal-grids.md: 98 % of a grid trace's vertices at offset 0 of the m7 prediction). A trace that
leaves one sheet for another must, at every place it crosses over, either leave the predicted sheets (an off-sheet
vertex), pass where the two sheets lie within a few voxels of each other (a contact zone), or jump from one to the
other across a single grid edge (a jump edge). Removing off-sheet and contact vertices and cutting jump edges
therefore separates every part on another winding from the seed, as far as the prediction resolves the sheets; the
connected part of the seed is kept. The price: a contact zone or a hole in the prediction that runs right across
the trace cuts off the far side even when the trace stayed on its sheet there.

Pieces and their sources:
  - Vertex normals: kit.surfbench.grid_geometry (central differences, one-sided at holes, as kit snap).
  - On the sheet: the prediction at nearest-voxel offsets -24..24 along the normal, foreground at >= 128, the
    threshold of VC3D's tracer (kit/vc3d_prep.py) and of a script of the source repository; on the sheet when a foreground
    sample lies within 4 voxels, surfbench's scoring distance d (2 voxels cut hand-traced windows of the tune
    windings into specks: 15 to 28 % of their vertices off; a note of the source repository, "Design runs").
  - Contact: surfbench's contact zone is another winding within 8 voxels (2 d at its scoring distance d = 4); here
    "another winding" is another foreground run of the prediction along the normal whose center lies within 8
    voxels of the center of the run the vertex is on, or the vertex's own run is thicker than 1.6 times the
    surface's median run thickness (two sheets merged in the prediction).
  - Jump edges: two grid neighbors whose offset from each other's tangent plane exceeds 7 voxels, half the median
    winding step of the PHerc0139 stack (14.1 voxels, a note of the source repository); and sheet-jump edges, where the sheet
    points under the two vertices (vertex + offset of its run center along the normal) break: both second
    differences of the sheet points across the edge exceed the same 7 voxels. The open winding-coordinate audit
    (kit meshqa windaudit, ScrollFiesta's wind_audit.c) was measured first and rejected for this grid: on 20-voxel
    grids of hand windings it flags 27 to 67 % of edges (a note of the source repository).
  - The kept part: the largest 4-connected component of clear vertices (jump edges cut) that reaches within 5 grid
    cells of the seed vertex; a component of
    removed vertices that touches only the kept part (a hole in the prediction inside the trace, a contact patch
    that leads nowhere) is given back, since no path through it reaches another winding. Known gap (found in
    review, 9 Oct 2026; frozen behavior, not changed): the give-back ignores jump edges and does not ask whether
    the component itself lies on the seed's sheet, so a trace end that leaves every predicted sheet and stays off
    it is kept whole however far it strays (tests/test_switchfix.py, test_known_gap_an_off_sheet_end_is_kept).

Coordinates are tifxyz (x, y, z) in level-0 voxels of the volume the trace was made on; the prediction must be in
the same frame. Needs numpy and scipy. A flag is a place where the prediction cannot vouch for the trace; it is not
evidence about ink and never a reading.
"""

import concurrent.futures
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

PARAMS = {
    "version": 1,
    "prediction": {"threshold": 128, "half_vox": 24, "on_tol_vox": 4},
    "contact": {"centre_vox": 8.0, "merge_factor": 1.6},
    "jump": {"normal_offset_vox": 7.0},
    "keep": {"connectivity": 4, "give_back_dead_ends": True, "seed_radius": 5},
}

# Triage (15 Oct 2026, chosen on development data of one sector): a trace whose off-sheet plus contact share of
# vertices under the frozen parameters is at most max_share is kept whole, and one above it is cut with the hard
# parameters (contact zones widened to 12 voxels).
TRIAGE = {
    "version": 1,
    "share_classes": ["off_sheet", "contact"],
    "max_share": 0.12,
    "hard": {"contact": {"centre_vox": 12.0}},
}

# Barrier (22 October 2026, chosen on development data):
# kit.sheetgap's candidate one-sheet rule of 17 October 2026, its numbers unchanged (sheetgap rule digest
# 24da24815958, a note of the source repository), used as a repair: the trace keeps the certified component of
# its seed. Its contact barrier cuts where the touching sheet shows on both sides of the trace (the sign of a hop),
# which the frozen cut does not read.
# The rule counts a certified part smaller than hole_max_vox2 (4 mm2) as a hole, so a seed part under that refuses.
BARRIER = {
    "version": 1,
    "sheetgap": {"on_run_vox": 3, "hole_max_vox2": 45640.0, "hole_robust": True, "hole_smooth_vox": 7.0,
                 "contact_barrier": {"near_vox": 8.0, "dilate_cells": 9, "min_share": 0.15, "min_cells": 20},
                 "max_thick_vox": 4},
    "seed_radius": 5,
}

CLEAR, OFF, CONTACT, NO_NORMAL, INVALID = 0, 1, 2, 3, -1
CLASS_NAMES = {CLEAR: "clear", OFF: "off_sheet", CONTACT: "contact", NO_NORMAL: "no_normal"}
BUCKET = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com"


class SwitchFixError(ValueError):
    """A problem the caller can fix: an unreadable surface, no seed, an empty result."""


def _np():
    try:
        import numpy
    except ImportError as exc:
        raise SwitchFixError("kit switchfix needs numpy and scipy") from exc
    return numpy


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def params_digest(params=None):
    return hashlib.sha256(canonical(PARAMS if params is None else params).encode()).hexdigest()


def hard_params():
    """PARAMS with TRIAGE's "hard" entries laid over them (one level deep)."""
    out = json.loads(canonical(PARAMS))
    for k, v in TRIAGE["hard"].items():
        out[k] = {**out[k], **v}
    return out


def triage_digest():
    return hashlib.sha256(canonical({"triage": TRIAGE, "params": PARAMS}).encode()).hexdigest()


def barrier_rule():
    """kit.sheetgap's GAP_RULE with BARRIER's settings: the rule the barrier certifies with."""
    from . import sheetgap
    return dict(sheetgap.GAP_RULE, **BARRIER["sheetgap"])


def barrier_digest():
    return hashlib.sha256(canonical(BARRIER).encode()).hexdigest()


def _r(x, n=4):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else round(x, n)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- the prediction

class ArraySampler:
    """A prediction held in memory as a (z, y, x) array; outside it reads 0."""

    def __init__(self, arr):
        self.arr = _np().asarray(arr)

    def values(self, zyx):
        np = _np()
        zyx = np.asarray(zyx, dtype=np.int64).reshape(-1, 3)
        out = np.zeros(len(zyx), self.arr.dtype)
        ins = np.all((zyx >= 0) & (zyx < np.array(self.arr.shape)), axis=1)
        q = zyx[ins]
        out[ins] = self.arr[q[:, 0], q[:, 1], q[:, 2]]
        return out


class ChunkSampler:
    """Nearest-voxel values of a chunked level-0 volume. `read(idx)` returns a chunk (or None for a chunk that is
    not stored, which reads 0); chunks are read once per call, in parallel."""

    def __init__(self, read, chunks, shape, workers=4, label=""):
        self.read, self.chunks, self.shape = read, tuple(int(c) for c in chunks), tuple(int(s) for s in shape)
        self.workers = max(1, int(workers))
        self.label = label
        self.chunks_read = 0

    def values(self, zyx):
        np = _np()
        zyx = np.asarray(zyx, dtype=np.int64).reshape(-1, 3)
        # float32 holds uint8 and uint16 values exactly; a uint8 buffer wrapped a uint16 prediction's values modulo
        # 256 (review fix, 9 Oct 2026; the m7 predictions measured are uint8, so no measured number changes)
        out = np.zeros(len(zyx), np.float32)
        ins = np.all((zyx >= 0) & (zyx < np.array(self.shape)), axis=1)
        idx = np.flatnonzero(ins)
        if not idx.size:
            return out
        ch = np.array(self.chunks)
        cid = zyx[idx] // ch
        key = (cid[:, 0] * 1_000_003 + cid[:, 1]) * 1_000_003 + cid[:, 2]
        order = np.argsort(key, kind="stable")
        key_s = key[order]
        starts = np.flatnonzero(np.r_[True, key_s[1:] != key_s[:-1]])
        ends = np.r_[starts[1:], len(order)]

        def one(k):
            sel = idx[order[starts[k]:ends[k]]]
            c = tuple(int(v) for v in zyx[sel[0]] // ch)
            arr = self.read(c)
            if arr is None:
                return sel, None
            loc = zyx[sel] - np.array(c) * ch
            loc = np.minimum(loc, np.array(arr.shape) - 1)
            return sel, arr[loc[:, 0], loc[:, 1], loc[:, 2]]

        with concurrent.futures.ThreadPoolExecutor(self.workers) as ex:
            for sel, vals in ex.map(one, range(len(starts))):
                self.chunks_read += 1
                if vals is not None:
                    out[sel] = vals
        return out


def open_prediction(location, cache_dir=None, workers=4, cache_mb=512):
    """A sampler for a published prediction: a bucket prefix or URL under the open-data bucket (level 0 chunks,
    cached on disk by kit.surfbench.ChunkReader), or any other local or remote OME-Zarr (kit.vc3d_region.Volume),
    whose decoded-chunk memory cache holds about cache_mb MiB (at least 16 chunks): 192 chunks of a 192-voxel
    PHerc0139 package were 1.36 GB, which a small host could not hold (5 Nov 2026)."""
    from . import surfbench
    loc = str(location).rstrip("/")
    if Path(loc).exists() or (loc.startswith("http") and not loc.startswith(BUCKET + "/")):
        from . import vc3d_region
        vol = vc3d_region.Volume(loc, workers=workers)
        meta = vol.levels[0]["meta"]
        vol._cache_n = cache_chunks(meta, cache_mb)
        return ChunkSampler(lambda c: vol._chunk(0, c), meta["chunks"], meta["shape"], workers, loc)
    prefix = loc[len(BUCKET) + 1:] if loc.startswith(BUCKET + "/") else loc
    cr = surfbench.ChunkReader(prefix, cache_dir or surfbench.DEFAULT_CACHE)
    return ChunkSampler(_retrying(cr.read), cr.chunks, cr.meta["shape"], workers, prefix)


def cache_chunks(meta, cache_mb):
    """How many decoded chunks of this level fit in cache_mb MiB, at least 16."""
    np = _np()
    nbytes = int(np.prod([int(c) for c in meta["chunks"]])) * np.dtype(meta.get("dtype", "|u1")).itemsize
    return max(16, int(float(cache_mb) * 2**20 // max(1, nbytes)))


def _retrying(read, tries=4, wait=2.0):
    """A chunk read retried on transfer errors (a cut-off download raises http.client.IncompleteRead); a partial
    file left in the cache by a failed attempt is removed by the reader's own atomic download or read again."""
    def go(idx):
        for k in range(tries):
            try:
                return read(idx)
            except Exception:  # noqa: BLE001 - any transfer error; the last one is raised
                if k == tries - 1:
                    raise
                time.sleep(wait * (k + 1))
    return go


# ---------------------------------------------------------------- per-vertex classes

def profiles(points, normals, sampler, half=None, threshold=None):
    """Foreground (value >= threshold) of the prediction at integer offsets -half..half along each normal, nearest
    voxel: a (N, 2 half + 1) boolean array."""
    np = _np()
    P = PARAMS["prediction"]
    half = int(P["half_vox"] if half is None else half)
    threshold = P["threshold"] if threshold is None else threshold
    offs = np.arange(-half, half + 1, dtype=np.float64)
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    nrm = np.asarray(normals, dtype=np.float64).reshape(-1, 3)
    if not len(pts):
        return np.zeros((0, len(offs)), bool)
    samp = pts[:, None, :] + offs[None, :, None] * nrm[:, None, :]
    zyx = np.rint(samp[..., ::-1]).astype(np.int64).reshape(-1, 3)
    return (sampler.values(zyx) >= threshold).reshape(len(pts), len(offs))


def runs_of(row):
    """(start, end) index pairs of the True runs of a 1-D boolean array, end inclusive."""
    np = _np()
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))


def classify_profiles(fg, params=None):
    """Per profile: on the sheet, own run thickness and center (offset units), and the distance from that center to
    the nearest other run's center on the negative and positive sides (inf when none). Returns a dict of arrays."""
    np = _np()
    p = (params or PARAMS)["prediction"]
    n, L = fg.shape
    half = (L - 1) // 2
    tol = int(p["on_tol_vox"])
    on = np.zeros(n, bool)
    thick = np.full(n, np.nan)
    centre = np.full(n, np.nan)
    dneg = np.full(n, np.inf)
    dpos = np.full(n, np.inf)
    near = fg[:, half - tol:half + tol + 1]
    has = near.any(axis=1)
    order = np.argsort(np.abs(np.arange(-tol, tol + 1)), kind="stable")
    for i in np.flatnonzero(has):
        k0 = half - tol + int(order[np.flatnonzero(near[i][order])[0]])
        rr = runs_of(fg[i])
        own = next(j for j, (a, b) in enumerate(rr) if a <= k0 <= b)
        a, b = rr[own]
        on[i] = True
        thick[i] = b - a + 1
        c = 0.5 * (a + b)
        centre[i] = c - half
        if own > 0:
            a2, b2 = rr[own - 1]
            dneg[i] = c - 0.5 * (a2 + b2)
        if own + 1 < len(rr):
            a2, b2 = rr[own + 1]
            dpos[i] = 0.5 * (a2 + b2) - c
    return {"on": on, "thickness": thick, "centre": centre, "d_neg": dneg, "d_pos": dpos}


def vertex_classes(prof, ok, params=None):
    """(H, W) class per vertex from classify_profiles output for the vertices `ok` (raveled order): CLEAR, OFF,
    CONTACT; NO_NORMAL where valid without a normal is set by the caller. Also the median run thickness and the
    median distance to the nearest other run (a local winding step from the prediction alone)."""
    np = _np()
    c = (params or PARAMS)["contact"]
    on, t = prof["on"], prof["thickness"]
    t_med = float(np.median(t[on])) if on.any() else float("nan")
    merged = on & (t > c["merge_factor"] * t_med) if math.isfinite(t_med) else np.zeros_like(on)
    dmin = np.minimum(prof["d_neg"], prof["d_pos"])
    close = on & (dmin <= c["centre_vox"])
    cls = np.full(on.shape, OFF, np.int8)
    cls[on] = CLEAR
    cls[on & (merged | close)] = CONTACT
    both = np.concatenate([prof["d_neg"][on], prof["d_pos"][on]])
    both = both[np.isfinite(both)]
    step = float(np.median(both)) if both.size else float("nan")
    flat = np.full(ok.shape, INVALID, np.int8).ravel()
    flat[np.flatnonzero(ok.ravel())] = cls
    return flat.reshape(ok.shape), {"median_thickness_vox": _r(t_med, 2), "median_neighbour_step_vox": _r(step, 2),
                                    "merged": int(merged.sum()), "close": int(close.sum())}


def sheet_offsets(prof, ok):
    """(H, W) offset along the normal from each vertex to the center of the prediction run it is on (NaN where it
    is on none): the sheet point under the vertex is xyz + offset * normal."""
    np = _np()
    out = np.full(ok.shape, np.nan).ravel()
    out[np.flatnonzero(ok.ravel())] = np.where(prof["on"], prof["centre"], np.nan)
    return out.reshape(ok.shape)


def jump_edges(xyz, valid, normals, ok, limit=None):
    """Horizontal (H, W-1) and vertical (H-1, W) edges between two vertices with normals whose offset from each
    other's tangent plane is over `limit` voxels."""
    np = _np()
    limit = PARAMS["jump"]["normal_offset_vox"] if limit is None else limit
    nz = np.where(ok[..., None], normals, 0.0)
    out = []
    for ax in (1, 0):
        a = (slice(None), slice(None, -1)) if ax == 1 else (slice(None, -1), slice(None))
        b = (slice(None), slice(1, None)) if ax == 1 else (slice(1, None), slice(None))
        d = xyz[b] - xyz[a]
        o = np.maximum(np.abs(np.einsum("...k,...k", d, nz[a])), np.abs(np.einsum("...k,...k", d, nz[b])))
        out.append(ok[a] & ok[b] & (o > limit))
    return out[0], out[1]


def sheet_jump_edges(C, ok, limit=None):
    """Edges across which the sheet surface C (the prediction's sheet point under each vertex) breaks: for the
    edge (a, b) along a grid line ... p, a, b, q ..., the second differences centered on a (p - 2a + b) and on b
    (a - 2b + q) both exceed `limit` voxels in length; where p or q is missing, the one that exists decides. A
    step of one sheet to the next makes both about the step; a smooth sheet keeps them near L^2 / R for grid step L
    and radius of curvature R; no normal is used, so a ramp that tilts the trace's normals does not hide it."""
    np = _np()
    limit = PARAMS["jump"]["normal_offset_vox"] if limit is None else limit
    out = []
    for ax in (1, 0):
        P = np.moveaxis(np.where(ok[..., None], C, np.nan), ax, 1)      # lines along axis 1
        n = P.shape[1]
        cut = np.zeros((P.shape[0], max(n - 1, 0)), bool)
        if n >= 2:
            a, b = P[:, :-1], P[:, 1:]
            pa = np.full_like(a, np.nan)
            qb = np.full_like(b, np.nan)
            pa[:, 1:] = P[:, :-2]
            qb[:, :-1] = P[:, 2:]
            with np.errstate(invalid="ignore"):
                ea = np.linalg.norm(pa - 2 * a + b, axis=-1)
                eb = np.linalg.norm(a - 2 * b + qb, axis=-1)
            fa, fb = np.isfinite(ea), np.isfinite(eb)
            both = np.isfinite(a).all(-1) & np.isfinite(b).all(-1)
            big_a, big_b = fa & (ea > limit), fb & (eb > limit)
            cut = both & np.where(fa & fb, big_a & big_b, big_a | big_b)
        out.append(np.moveaxis(cut, 1, ax) if ax == 0 else cut)
    return out[0], out[1]


# ---------------------------------------------------------------- components

def _components(mask, cut_h=None, cut_v=None):
    """4-connected components of `mask` (H, W), edges in cut_h / cut_v removed: (labels with -1 outside, count)."""
    np = _np()
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    H, W = mask.shape
    idx = np.arange(H * W).reshape(H, W)
    eh = mask[:, :-1] & mask[:, 1:]
    ev = mask[:-1, :] & mask[1:, :]
    if cut_h is not None:
        eh &= ~cut_h
    if cut_v is not None:
        ev &= ~cut_v
    u = np.concatenate([idx[:, :-1][eh], idx[:-1, :][ev]])
    v = np.concatenate([idx[:, 1:][eh], idx[1:, :][ev]])
    g = coo_matrix((np.ones(len(u), np.int8), (u, v)), shape=(H * W, H * W))
    n, lab = connected_components(g, directed=False)
    lab = lab.reshape(H, W).astype(np.int64)
    m = mask.ravel()
    _, inv = np.unique(lab.ravel()[m], return_inverse=True)
    out = np.full(H * W, -1, np.int64)
    out[m] = inv
    return out.reshape(H, W), int(inv.max() + 1) if m.any() else 0


def seed_vertex(xyz, valid, seed=None, among=None):
    """(row, col) of the vertex nearest the seed point (x, y, z), among `among` when given; the valid vertex nearest
    the grid center when no seed is given."""
    np = _np()
    cand = valid if among is None else (valid & among)
    if not cand.any():
        raise SwitchFixError("no vertex to start from")
    rr, cc = np.nonzero(cand)
    if seed is None:
        H, W = valid.shape
        k = int(np.argmin((rr - (H - 1) / 2) ** 2 + (cc - (W - 1) / 2) ** 2))
    else:
        k = int(np.argmin(((xyz[rr, cc] - np.asarray(seed, dtype=np.float64)) ** 2).sum(-1)))
    return int(rr[k]), int(cc[k])


def keep_mask(cls, cut_h, cut_v, seed_rc, params=None):
    """The vertices kept: the seed's 4-connected clear component (jump edges cut), plus every component of the
    other valid vertices that touches no other clear component. Returns (keep, info)."""
    np = _np()
    k = (params or PARAMS)["keep"]
    valid = cls != INVALID
    clear = cls == CLEAR
    lab, n = _components(clear, cut_h, cut_v)
    r, c = seed_rc
    rad = int(k.get("seed_radius", 0))
    near = lab[max(0, r - rad):r + rad + 1, max(0, c - rad):c + rad + 1]
    near = near[near >= 0]
    if not near.size:
        raise SwitchFixError("no clear vertex near the seed vertex")
    # the largest clear component within seed_radius cells of the seed vertex, so a seed that sits on a speck
    # cut off by a barrier does not decide for the whole trace
    sizes = np.bincount(lab[lab >= 0], minlength=n)
    seed_lab = int(max(np.unique(near), key=lambda x: (sizes[x], -x)))
    keep = lab == seed_lab
    info = {"clear_components": n, "seed_component_vertices": int(keep.sum()), "given_back_components": 0,
            "given_back_vertices": 0, "cut_components": 0, "cut_component_vertices": 0}
    if k["give_back_dead_ends"]:
        other = valid & ~clear
        blab, bn = _components(other)
        if bn:
            # which clear components each barrier component touches (4-neighbors, jump edges ignored)
            touch_other = np.zeros(bn, bool)
            touch_seed = np.zeros(bn, bool)
            H, W = cls.shape
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                a = blab[max(0, -dr):H - max(0, dr), max(0, -dc):W - max(0, dc)]
                b = lab[max(0, dr):H + min(0, dr), max(0, dc):W + min(0, dc)]
                m = (a >= 0) & (b >= 0)
                touch_other[a[m][b[m] != seed_lab]] = True
                touch_seed[a[m][b[m] == seed_lab]] = True
            back = touch_seed & ~touch_other
            gb = np.isin(blab, np.flatnonzero(back)) & (blab >= 0)
            keep |= gb
            info["given_back_components"] = int(back.sum())
            info["given_back_vertices"] = int(gb.sum())
            cutc = touch_seed & touch_other
            info["cut_components"] = int(cutc.sum())
            info["cut_component_vertices"] = int((np.isin(blab, np.flatnonzero(cutc)) & (blab >= 0)).sum())
    return keep, info


# ---------------------------------------------------------------- detect and repair

def detect(xyz, valid, sampler, seed=None, params=None):
    """Classify a trace and flag what the seed's winding cannot reach. Returns (summary, arrays) where arrays holds
    cls (H, W), keep (H, W), flagged (H, W) and the jump edges. With sampler None the prediction is not read and
    only the jump test separates parts (every vertex with a normal counts as clear)."""
    np = _np()
    from . import surfbench
    params = params or PARAMS
    t0 = time.time()
    normals, _, ok, step = surfbench.grid_geometry(xyz, valid)
    if sampler is None:
        # the jump test alone: every vertex with a normal counts as clear (for the planted-seam check)
        cls = np.where(ok, CLEAR, INVALID).astype(np.int8)
        stats = {"median_thickness_vox": None, "median_neighbour_step_vox": None, "merged": 0, "close": 0,
                 "jump_test_only": True}
    else:
        fg = profiles(xyz[ok], normals[ok], sampler, params["prediction"]["half_vox"],
                      params["prediction"]["threshold"])
        prof = classify_profiles(fg, params)
        cls, stats = vertex_classes(prof, ok, params)
    cls[valid & ~ok] = NO_NORMAL
    lim = params["jump"]["normal_offset_vox"]
    cut_h, cut_v = jump_edges(xyz, valid, normals, ok, lim)
    sheet_jumps = 0
    if sampler is not None:
        # the sheet points under the vertices: a trace that slides smoothly from one sheet to another moves its
        # vertices a little per edge, but the sheet under them changes at once
        off = sheet_offsets(prof, ok)
        on_ok = ok & np.isfinite(off)
        C = xyz + np.where(on_ok, off, 0.0)[..., None] * np.where(ok[..., None], normals, 0.0)
        sh, sv = sheet_jump_edges(C, on_ok, lim)
        sheet_jumps = int((sh & ~cut_h).sum() + (sv & ~cut_v).sum())
        cut_h, cut_v = cut_h | sh, cut_v | sv
    seed_rc = seed_vertex(xyz, valid, seed)
    if cls[seed_rc] != CLEAR:
        seed_rc = seed_vertex(xyz, valid, xyz[seed_rc], among=cls == CLEAR)
    keep, info = keep_mask(cls, cut_h, cut_v, seed_rc, params)
    flagged = valid & ~keep
    nv = int(valid.sum())
    summary = {
        "vertices": nv, "grid": list(valid.shape), "grid_step_vox": _r(step, 2),
        "classes": {CLASS_NAMES[k]: int((cls == k).sum()) for k in CLASS_NAMES},
        "class_shares": {CLASS_NAMES[k]: _r((cls == k).sum() / nv) for k in CLASS_NAMES} if nv else {},
        **stats,
        "jump_edges": int(cut_h.sum() + cut_v.sum()), "sheet_jump_edges": sheet_jumps,
        "seed_vertex": list(seed_rc), "seed_point": [float(v) for v in xyz[seed_rc]],
        **info,
        "flagged": int(flagged.sum()), "flagged_share": _r(flagged.sum() / nv) if nv else None,
        "kept": int(keep.sum()), "params_digest": params_digest(params), "seconds": round(time.time() - t0, 1),
    }
    return summary, {"cls": cls, "keep": keep, "flagged": flagged, "cut_h": cut_h, "cut_v": cut_v}


def read_surface(path):
    from . import surfbench
    try:
        return surfbench.read_tifxyz(path)
    except surfbench.BenchError as exc:
        raise SwitchFixError(str(exc)) from exc


def seed_of(meta, seed=None):
    """The seed point: given, else meta.json's "seed" (vc_grow_seg_from_seed writes it), else None."""
    if seed is not None:
        return [float(v) for v in seed]
    s = (meta or {}).get("seed")
    if isinstance(s, (list, tuple)) and len(s) == 3 and all(isinstance(v, (int, float)) for v in s):
        return [float(v) for v in s]
    return None


def surface_area_vx2(xyz):
    """VC3D's computeSurfaceAreaVox2 (villa e0bbb8b, core/include/vc/core/util/SurfaceArea.hpp) of an (H, W, 3)
    grid: each quad split into triangles (p00, p10, p11) and (p00, p11, p01), a
    triangle counting 0 when a corner is non-finite or the (-1, -1, -1) sentinel."""
    np = _np()
    p = np.asarray(xyz, dtype=np.float64)
    if p.ndim != 3 or p.shape[0] < 2 or p.shape[1] < 2:
        return 0.0
    ok = np.isfinite(p).all(axis=-1) & ~(p == -1.0).all(axis=-1)
    p00, p10, p01, p11 = p[:-1, :-1], p[:-1, 1:], p[1:, :-1], p[1:, 1:]
    o00, o10, o01, o11 = ok[:-1, :-1], ok[:-1, 1:], ok[1:, :-1], ok[1:, 1:]

    def tri(a, b, c, keep):
        with np.errstate(invalid="ignore", over="ignore"):
            area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=-1)
        return np.where(keep, area, 0.0)

    return float((tri(p00, p10, p11, o00 & o10 & o11) + tri(p00, p11, p01, o00 & o11 & o01)).sum())


def write_kept(src, out, xyz, keep, meta, record, overwrite=False):
    """Write a copy of the grid with every vertex outside `keep` set to (-1, -1, -1), the same grid shape, meta.json
    from the source with bbox and area recomputed and a "switchfix" record; staged and renamed into place."""
    np = _np()
    from . import meshqa
    src, out = Path(src), Path(os.path.abspath(out))
    rs, ro = src.resolve(), out.resolve()
    if ro == rs or rs in ro.parents or ro in rs.parents:
        raise SwitchFixError(f"{out} must be neither {src}, inside it, nor around it")
    if out.exists() and not overwrite:
        raise SwitchFixError(f"{out} exists; pass --overwrite to replace it")
    if out.exists() and not (out.is_dir() and (meshqa.is_tifxyz_dir(out) or not any(out.iterdir()))):
        raise SwitchFixError(f"{out}: --overwrite replaces only an empty folder or a tifxyz folder")
    if not keep.any():
        raise SwitchFixError("nothing kept")
    sub = np.where(keep[..., None], xyz, -1.0).astype(np.float32)
    area = surface_area_vx2(sub)
    new = {k: v for k, v in (meta or {}).items() if k not in ("bbox", "area_vx2", "area_cm2", "uuid", "switchfix")}
    new.update({"format": new.get("format", "tifxyz"), "type": new.get("type", "seg"),
                "scale": new.get("scale", [0.05, 0.05]), "uuid": out.name,
                "bbox": [[float(v) for v in xyz[keep].min(axis=0)], [float(v) for v in xyz[keep].max(axis=0)]],
                "area_vx2": area})
    vox = (meta or {}).get("vc_gsfs_params", {}).get("voxelsize") if isinstance(meta, dict) else None
    if isinstance(vox, (int, float)) and vox > 0:
        new["area_cm2"] = area * float(vox) ** 2 / 1e8
    new["switchfix"] = record
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.", suffix=".switchfix-partial", dir=out.parent))
    stage, old = work / "copy", work / "old"
    try:
        stage.mkdir()
        for i, name in enumerate("xyz"):
            meshqa._write_grid(stage / f"{name}.tif", sub[..., i])
        (stage / "meta.json").write_text(json.dumps(new, indent=4) + "\n", encoding="utf-8")
        if out.exists():
            os.replace(out, old)
        os.replace(stage, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def repair(src, out, sampler, seed=None, record_path=None, params=None, overwrite=False, prediction_label=None):
    """Detect, then write OUT with the flagged vertices removed and a JSON record (also at record_path)."""
    src = Path(src)
    xyz, valid, meta = read_surface(src)
    seed = seed_of(meta, seed)
    summary, arrays = detect(xyz, valid, sampler, seed, params)
    record = {
        "kind": "kit-switchfix-repair", "tool": "kit switchfix repair", "source": str(src),
        "source_sha256": {f: _sha256(src / f) for f in ("x.tif", "y.tif", "z.tif", "meta.json")
                          if (src / f).is_file()},
        "prediction": prediction_label or getattr(sampler, "label", ""), "seed": seed,
        "params": params or PARAMS, "params_digest": params_digest(params), "detect": summary,
        "method": "cut back: flagged vertices set to (-1, -1, -1); nothing moved; side files (generations.tif, "
                  "mask.tif) not copied",
    }
    write_kept(src, out, xyz, arrays["keep"], meta, record, overwrite)
    record["out"] = str(out)
    if record_path:
        Path(record_path).parent.mkdir(parents=True, exist_ok=True)
        Path(record_path).write_text(json.dumps(record, indent=1) + "\n")
    return record, arrays


def flag_share(summary):
    """The share of a trace's vertices in TRIAGE's classes (off-sheet and contact) under detect's summary."""
    nv = summary.get("vertices") or 0
    if not nv:
        return None
    return sum(int(summary["classes"].get(c, 0)) for c in TRIAGE["share_classes"]) / nv


def triage(src, out, sampler, seed=None, record_path=None, overwrite=False, prediction_label=None):
    """Detect with the frozen PARAMS; write OUT as the whole trace when its flag share is at most TRIAGE's max_share,
    else as kit switchfix's cut under hard_params(). Returns the record (also in OUT's meta.json and at
    record_path)."""
    src = Path(src)
    xyz, valid, meta = read_surface(src)
    seed = seed_of(meta, seed)
    summary, _ = detect(xyz, valid, sampler, seed)
    share = flag_share(summary)
    hard = share is not None and share > TRIAGE["max_share"]
    hard_summary = None
    keep = valid
    if hard:
        hard_summary, arrays = detect(xyz, valid, sampler, seed, hard_params())
        keep = arrays["keep"]
    record = {
        "kind": "kit-switchfix-triage", "tool": "kit switchfix triage", "source": str(src),
        "source_sha256": {f: _sha256(src / f) for f in ("x.tif", "y.tif", "z.tif", "meta.json")
                          if (src / f).is_file()},
        "prediction": prediction_label or getattr(sampler, "label", ""), "seed": seed,
        "triage": TRIAGE, "triage_digest": triage_digest(), "params_digest": params_digest(),
        "flag_share": _r(share), "branch": "hard" if hard else "whole", "detect": summary,
        "hard_params_digest": params_digest(hard_params()) if hard else None, "hard_detect": hard_summary,
        "kept": int(keep.sum()),
        "method": "whole: every valid vertex kept; hard: flagged vertices under hard_params() set to (-1, -1, -1); "
                  "nothing moved; side files (generations.tif, mask.tif) not copied",
    }
    write_kept(src, out, xyz, keep, meta, record, overwrite)
    record["out"] = str(out)
    if record_path:
        Path(record_path).parent.mkdir(parents=True, exist_ok=True)
        Path(record_path).write_text(json.dumps(record, indent=1) + "\n")
    return record


def barrier_keep(xyz, valid, field, seed=None):
    """(keep (H, W), info): the vertices in the seed's component under the barrier rule. `field` is a kit.sheetgap
    Field over the prediction. The rule certifies a dense resampling of the grid (sheetgap.densify); a vertex is kept
    when its own dense point lies in the largest certified component within BARRIER's seed_radius grid cells of the
    seed's nearest certified point."""
    np = _np()
    from . import sheetgap, surfbench
    rule = barrier_rule()
    _, _, _, step = surfbench.grid_geometry(xyz, valid)
    k = max(1, int(math.ceil(step / float(rule["step_vox"])))) if math.isfinite(step) else 1
    up, _, nrm, ok, ustep = sheetgap.densify(xyz, valid, rule["step_vox"])
    cert = sheetgap.check_dense(up, nrm, ok, ustep, field, rule)
    lab = sheetgap.components(cert, rule)
    have = lab >= 0
    if not have.any():
        raise SwitchFixError("barrier: no certified part")
    rr, cc = np.nonzero(have)
    if seed is None:
        H, W = lab.shape
        j = int(np.argmin((rr - (H - 1) / 2) ** 2 + (cc - (W - 1) / 2) ** 2))
    else:
        j = int(np.argmin(((up[rr, cc] - np.asarray(seed, dtype=np.float64)) ** 2).sum(-1)))
    r, c = int(rr[j]), int(cc[j])
    rad = int(BARRIER["seed_radius"]) * k
    near = lab[max(0, r - rad):r + rad + 1, max(0, c - rad):c + rad + 1]
    near = np.unique(near[near >= 0])
    sizes = np.bincount(lab[have])
    best = int(max(near, key=lambda x: (sizes[x], -x)))
    keep = (lab == best)[::k, ::k] & valid
    counts = cert.counts()
    info = {"dense_factor": k, "dense_step_vox": _r(ustep, 3), "dense_points": int(ok.sum()), "status": counts,
            "barrier_points": int(cert.barrier.sum()) if getattr(cert, "barrier", None) is not None else 0,
            "components": int(lab.max() + 1), "seed_dense_point": [r, c],
            "seed_distance_vox": _r(float(np.sqrt(((up[r, c] - np.asarray(seed, dtype=np.float64)) ** 2).sum())), 2)
            if seed is not None else None,
            "vertices": int(valid.sum()), "kept": int(keep.sum())}
    return keep, info


class _Reader:
    """What kit.sheetgap.Field reads: .chunks, .meta["shape"] and .read(chunk index) -> array or None."""

    def __init__(self, read, chunks, shape):
        self.read, self.chunks, self.meta = read, tuple(chunks), {"shape": list(shape)}


def open_field(location, cache_dir=None, workers=4):
    """A kit.sheetgap Field over a prediction at the barrier rule's threshold, read as open_prediction reads it: a
    bucket prefix or URL under the open-data bucket (level 0 chunks cached on disk by kit.surfbench.ChunkReader,
    retried), or any other local or remote OME-Zarr (kit.vc3d_region.Volume)."""
    from . import sheetgap, surfbench
    loc = str(location).rstrip("/")
    if Path(loc).exists() or (loc.startswith("http") and not loc.startswith(BUCKET + "/")):
        from . import vc3d_region
        vol = vc3d_region.Volume(loc, workers=workers)
        meta = vol.levels[0]["meta"]
        reader = _Reader(lambda c: vol._chunk(0, tuple(int(v) for v in c)), meta["chunks"], meta["shape"])
    else:
        prefix = loc[len(BUCKET) + 1:] if loc.startswith(BUCKET + "/") else loc
        cr = surfbench.ChunkReader(prefix, cache_dir or surfbench.DEFAULT_CACHE)
        reader = _Reader(_retrying(cr.read), cr.chunks, cr.meta["shape"])
    return sheetgap.Field(reader, barrier_rule()["threshold"], cache_chunks=96)


def barrier(src, out, field, seed=None, record_path=None, overwrite=False, prediction_label=None):
    """Write OUT with only the seed's component under the barrier rule, and a JSON record (also in OUT's meta.json
    and at record_path). Returns the record."""
    from . import sheetgap
    src = Path(src)
    xyz, valid, meta = read_surface(src)
    seed = seed_of(meta, seed)
    keep, info = barrier_keep(xyz, valid, field, seed)
    record = {
        "kind": "kit-switchfix-barrier", "tool": "kit switchfix barrier", "source": str(src),
        "source_sha256": {f: _sha256(src / f) for f in ("x.tif", "y.tif", "z.tif", "meta.json")
                          if (src / f).is_file()},
        "prediction": prediction_label or "", "seed": seed, "barrier": BARRIER, "barrier_digest": barrier_digest(),
        "sheetgap_rule_digest": sheetgap.rule_digest(barrier_rule()),
        "detect": info, "kept": info["kept"],
        "method": "cut back: vertices outside the seed's certified component set to (-1, -1, -1); nothing moved; "
                  "side files (generations.tif, mask.tif) not copied",
    }
    write_kept(src, out, xyz, keep, meta, record, overwrite)
    record["out"] = str(out)
    if record_path:
        Path(record_path).parent.mkdir(parents=True, exist_ok=True)
        Path(record_path).write_text(json.dumps(record, indent=1) + "\n")
    return record


# ---------------------------------------------------------------- barrier version 2

# Barrier version 2 (experimental: it has not been tested on held-out data). Version 1 groups the points that see a
# touching sheet within near_vox by dilating them 9 cells, so a hop is cut only where the two sides of the merge lie
# within about 2 x 9 dense cells (about 33 voxels) of each other. Where m7 draws the two sheets as one run over a
# longer stretch, the sides fall in separate zones, each touched from one side only, and the hop passes. Version 2
# groups with a wider dilation (zone.group_dilate_cells 27) and marks the whole grouped zone (mark "group"), so the cut
# is wider too. The code also allows marking only a zone's near points (mark "near", dilated mark_dilate_cells).
# kit.sheetgap's rule (24da24815958) and BARRIER are unchanged; with group_dilate_cells 9 and mark "group" and no
# seed guard this reproduces version 1 exactly.
# Seed guard (seed_max_vox): kit.sheetgap drops a component smaller than its hole limit (4 mm2), so when a cut leaves
# the seed's own part smaller than that, version 1 keeps the nearest other component, which can be a different
# winding. Version 2 refuses instead when the nearest certified point is farther than seed_max_vox from the
# seed: no trace is better than one on the wrong winding.
BARRIER2 = {
    "version": 2,
    "sheetgap": dict(BARRIER["sheetgap"]),
    "zone": {"group_dilate_cells": 27, "mark": "group"},
    "seed_radius": BARRIER["seed_radius"],
    "seed_max_vox": 20.0,
}


def barrier2_digest(params=None):
    return hashlib.sha256(canonical(BARRIER2 if params is None else params).encode()).hexdigest()


def _raw_rule(sheetgap_cfg):
    """(rule, contact barrier settings): kit.sheetgap's rule with these settings, its contact barrier set to read
    the neighbor runs (c_lo, c_hi) but mark nothing, so zone_barrier can mark under any zone setting."""
    from . import sheetgap
    rule = dict(sheetgap.GAP_RULE, **sheetgap_cfg)
    cb = dict(rule.get("contact_barrier") or {})
    if not cb:
        raise SwitchFixError("barrier2: the sheetgap settings need a contact_barrier entry")
    rule["contact_barrier"] = dict(cb, min_cells=10 ** 12)
    return rule, cb


def dense_cert(xyz, valid, field, sheetgap_cfg):
    """(cert, dense factor k, dense xyz, rule): kit.sheetgap's check on the trace's dense grid with no barrier
    marked (cert.status_raw keeps that status). Reading the prediction is the costly part; zone_barrier and
    keep_from_cert then run on the cert for any zone setting."""
    from . import sheetgap, surfbench
    rule, cb = _raw_rule(sheetgap_cfg)
    _, _, _, step = surfbench.grid_geometry(xyz, valid)
    k = max(1, int(math.ceil(step / float(rule["step_vox"])))) if math.isfinite(step) else 1
    up, _, nrm, ok, ustep = sheetgap.densify(xyz, valid, rule["step_vox"])
    cert = sheetgap.check_dense(up, nrm, ok, ustep, field, rule)
    cert.status_raw = cert.status.copy()
    return cert, k, up, dict(rule, contact_barrier=cb)


def zone_barrier(cert, cb, zone):
    """The barrier mask (dense grid) under version 2's zone setting, from a cert with c_lo and c_hi. A zone is a
    connected part of the near points dilated by group_dilate_cells (8-connected, inside ok); it is a hop when its
    smaller side holds at least min_share of its near points and at least min_cells of them (version 1's test).
    mark "group" marks the whole dilated zone (version 1); mark "near" marks the zone's near points dilated by
    mark_dilate_cells."""
    np = _np()
    from scipy import ndimage
    st8 = np.ones((3, 3), bool)
    bar = np.zeros(cert.ok.shape, bool)
    if getattr(cert, "c_hi", None) is None:          # nothing on the grid was read
        return bar
    R = float(cb.get("near_vox", 8.0))
    with np.errstate(invalid="ignore"):
        near_p = np.isfinite(cert.c_hi) & (cert.c_hi <= R)
        near_m = np.isfinite(cert.c_lo) & (cert.c_lo >= -R)
    N = (near_p | near_m) & cert.ok
    if not N.any():
        return bar
    G = int(zone["group_dilate_cells"])
    Nd = ndimage.binary_dilation(N, st8, iterations=G) & cert.ok
    lab, n = ndimage.label(Nd, st8)
    cp = np.bincount(lab[near_p & Nd], minlength=n + 1)
    cm = np.bincount(lab[near_m & Nd], minlength=n + 1)
    small = np.minimum(cp, cm)
    mixed = (small >= float(cb.get("min_share", 0.15)) * np.maximum(cp + cm, 1)) & (small >= int(cb.get("min_cells", 20)))
    mixed[0] = False
    if zone.get("mark", "group") == "group":
        return mixed[lab]
    seedpts = N & mixed[lab]
    if not seedpts.any():
        return bar
    M = int(zone.get("mark_dilate_cells", 9))
    return (ndimage.binary_dilation(seedpts, st8, iterations=M) if M > 0 else seedpts) & cert.ok


def keep_from_cert(cert, k, up, valid, rule, bar, seed=None, seed_radius=5, seed_max_vox=None):
    """(keep (H, W), info) as barrier_keep: barrier points turn from ok to gap, then the largest certified component
    within seed_radius grid cells of the seed's nearest certified point is kept. With seed_max_vox (and a seed), a
    nearest certified point farther than that from the seed refuses (SwitchFixError): the seed's own part was lost."""
    np = _np()
    from . import sheetgap
    cert.status = cert.status_raw.copy()
    cert.status[bar & (cert.status == sheetgap.OK)] = sheetgap.GAP
    cert.barrier = bar
    lab = sheetgap.components(cert, rule)
    have = lab >= 0
    if not have.any():
        raise SwitchFixError("barrier2: no certified part")
    rr, cc = np.nonzero(have)
    if seed is None:
        H, W = lab.shape
        j = int(np.argmin((rr - (H - 1) / 2) ** 2 + (cc - (W - 1) / 2) ** 2))
    else:
        j = int(np.argmin(((up[rr, cc] - np.asarray(seed, dtype=np.float64)) ** 2).sum(-1)))
    r, c = int(rr[j]), int(cc[j])
    if seed is not None and seed_max_vox is not None:
        d = float(np.sqrt(((up[r, c] - np.asarray(seed, dtype=np.float64)) ** 2).sum()))
        if d > float(seed_max_vox):
            raise SwitchFixError(f"barrier2: the seed's own part is not certified or lies in a cut zone (nearest "
                                 f"certified point {d:.1f} voxels away, more than {float(seed_max_vox):g}); "
                                 "nothing kept")
    rad = int(seed_radius) * k
    near = lab[max(0, r - rad):r + rad + 1, max(0, c - rad):c + rad + 1]
    near = np.unique(near[near >= 0])
    sizes = np.bincount(lab[have])
    best = int(max(near, key=lambda x: (sizes[x], -x)))
    keep = (lab == best)[::k, ::k] & valid
    info = {"dense_factor": k, "dense_step_vox": _r(cert.step, 3), "dense_points": int(cert.ok.sum()),
            "status": cert.counts(), "barrier_points": int(bar.sum()), "components": int(lab.max() + 1),
            "seed_dense_point": [r, c],
            "seed_distance_vox": _r(float(np.sqrt(((up[r, c] - np.asarray(seed, dtype=np.float64)) ** 2).sum())), 2)
            if seed is not None else None,
            "vertices": int(valid.sum()), "kept": int(keep.sum())}
    return keep, info


def barrier2_keep(xyz, valid, field, seed=None, params=None):
    """(keep (H, W), info): the seed's component under barrier version 2 (BARRIER2, or params). With a seed guard
    (seed_max_vox) a seed is required: without one the guard could not run and another piece could be kept."""
    P = BARRIER2 if params is None else params
    if seed is None and P.get("seed_max_vox") is not None:
        raise SwitchFixError("barrier2: needs a seed (--seed, or a seed in meta.json) for its seed guard")
    cert, k, up, rule = dense_cert(xyz, valid, field, P["sheetgap"])
    bar = zone_barrier(cert, rule["contact_barrier"], P["zone"])
    return keep_from_cert(cert, k, up, valid, rule, bar, seed, P["seed_radius"], P.get("seed_max_vox"))


def barrier2(src, out, field, seed=None, record_path=None, overwrite=False, prediction_label=None, params=None):
    """Write OUT with only the seed's component under barrier version 2, and a JSON record. Returns the record."""
    from . import sheetgap
    P = BARRIER2 if params is None else params
    src = Path(src)
    xyz, valid, meta = read_surface(src)
    seed = seed_of(meta, seed)
    keep, info = barrier2_keep(xyz, valid, field, seed, P)
    record = {
        "kind": "kit-switchfix-barrier2", "tool": "kit switchfix barrier2", "source": str(src),
        "source_sha256": {f: _sha256(src / f) for f in ("x.tif", "y.tif", "z.tif", "meta.json")
                          if (src / f).is_file()},
        "prediction": prediction_label or "", "seed": seed, "barrier2": P, "barrier2_digest": barrier2_digest(P),
        "sheetgap_rule_digest": sheetgap.rule_digest(dict(sheetgap.GAP_RULE, **P["sheetgap"])),
        "detect": info, "kept": info["kept"],
        "method": "cut back: vertices outside the seed's certified component set to (-1, -1, -1); nothing moved; "
                  "side files (generations.tif, mask.tif) not copied",
    }
    write_kept(src, out, xyz, keep, meta, record, overwrite)
    record["out"] = str(out)
    if record_path:
        Path(record_path).parent.mkdir(parents=True, exist_ok=True)
        Path(record_path).write_text(json.dumps(record, indent=1) + "\n")
    return record


# ---------------------------------------------------------------- rejoin: a cut that keeps area (development)

# Rejoin (development on spent PHerc0172 boxes, 4 November 2026; lane switch of the level-5 swarm). Over six
# level-4 reads the barrier never beat its own uncut chain: it keeps only the seed's CERTIFIED component, so every
# vertex kit.sheetgap does not certify (thick, off-run, gap, missing; about a third of the dense points on the sixth
# read's w058) goes with the switched patches, and clean windings lose 13 to 15 % of their area (sixth read, w053
# 1.165 to 0.994 cm2). Rejoin keeps the barrier's cuts and gives the uncertified area back:
#   mode "nearest"       every in-trace dense point that is neither certified nor a barrier point joins the
#                        certified component it reaches first (geodesic, 8-connected, through such points only);
#                        barrier points then join the nearest side; the seed's component (chosen as the barrier
#                        chooses it) is kept. Certified components stay apart as the barrier left them.
#   mode "barrier_only"  only the contact barrier cuts: the seed's part is its connected piece of the in-trace
#                        points that are not barrier points (no certification needed), then barrier points join the
#                        nearest side.
# Ties between two fronts reaching a point in the same step go to the larger label (deterministic, arbitrary).
# Version 2 (4 Nov, after version 1's two modes were scored on the spent y6 box only: they kept area but also every
# switched patch, so no winding that failed the switch gate uncut passed with them) adds two modes that keep the
# barrier's cut only where it meets a contact, since a transverse switch happens where two windings touch:
#   mode "contact"       start from barrier version 1's keep (the seed's certified component); every connected piece
#                        (8-connected) of the in-trace points it drops is given back unless the piece holds or
#                        touches (one step) a barrier point.
#   mode "contact_cert"  as "contact", and a piece that holds a point of another certified component stays cut too.
# Version 2 also fixes what every mode does when the barrier certifies nothing near the trace: the whole trace is
# kept (there is nothing to cut with), where version 1 refused and the trace was lost.
# A candidate only: it must beat its own uncut chain on spent development data before any fresh test.
REJOIN = {"version": 2, "barrier": "version 1 (BARRIER)", "modes": ["nearest", "barrier_only", "contact", "contact_cert"],
          "connect": 8, "no_cert": "keep the whole trace"}


def grow_labels(lab, allowed):
    """Geodesic nearest-label fill on a grid: labels >= 0 spread one 8-connected step at a time into `allowed`
    points still at -1, until nothing changes. A point reached by two labels in one step takes the larger."""
    np = _np()
    from scipy import ndimage
    L = np.asarray(lab).astype(np.int64).copy()
    allowed = np.asarray(allowed, bool)
    fp = np.ones((3, 3), bool)
    while True:
        open_ = allowed & (L < 0)
        if not open_.any():
            break
        grown = ndimage.grey_dilation(np.where(L >= 0, L + 1, 0), footprint=fp) - 1
        take = open_ & (grown >= 0)
        if not take.any():
            break
        L[take] = grown[take]
    return L


def _seed_best(lab, up, seed, rad):
    np = _np()
    have = lab >= 0
    rr, cc = np.nonzero(have)
    if seed is None:
        H, W = lab.shape
        j = int(np.argmin((rr - (H - 1) / 2) ** 2 + (cc - (W - 1) / 2) ** 2))
    else:
        j = int(np.argmin(((up[rr, cc] - np.asarray(seed, dtype=np.float64)) ** 2).sum(-1)))
    r, c = int(rr[j]), int(cc[j])
    near = lab[max(0, r - rad):r + rad + 1, max(0, c - rad):c + rad + 1]
    near = np.unique(near[near >= 0])
    sizes = np.bincount(lab[have])
    return int(max(near, key=lambda x: (sizes[x], -x))), (r, c)


def rejoin_from_cert(cert, lab, k, up, valid, seed=None, mode="nearest", seed_radius=None):
    """(keep (H, W), info) from a barrier cert (cert.ok, cert.barrier) and its certified components `lab`
    (kit.sheetgap.components): the seed's component as barrier_keep picks it, grown back under REJOIN's `mode`."""
    np = _np()
    from scipy import ndimage
    if mode not in REJOIN["modes"]:
        raise SwitchFixError(f"rejoin: mode {mode!r} is not one of {REJOIN['modes']}")
    if not np.asarray(valid, bool).any():
        raise SwitchFixError("rejoin: empty trace")
    if not (lab >= 0).any():
        keep = np.asarray(valid, bool).copy()
        return keep, {"mode": mode, "no_cert": True, "dense_factor": k, "vertices": int(keep.sum()),
                      "kept": int(keep.sum()), "kept_barrier_v1": 0}
    rad = int(BARRIER["seed_radius"] if seed_radius is None else seed_radius) * k
    best, (r, c) = _seed_best(lab, up, seed, rad)
    inside = np.asarray(cert.ok, bool)
    walls = np.asarray(getattr(cert, "barrier", None) if getattr(cert, "barrier", None) is not None
                       else np.zeros(inside.shape, bool), bool) & inside
    if mode == "nearest":
        L = np.where(lab >= 0, lab, -1)
        L = grow_labels(L, inside & ~walls)
        L = grow_labels(L, inside)
        keepd = L == best
    elif mode in ("contact", "contact_cert"):
        eight = np.ones((3, 3), bool)
        kept0 = lab == best
        dropped = inside & ~kept0
        pieces, n = ndimage.label(dropped, eight)
        near_wall = ndimage.binary_dilation(walls, eight)
        bad = np.zeros(n + 1, bool)
        bad[np.unique(pieces[near_wall & dropped])] = True
        if mode == "contact_cert":
            bad[np.unique(pieces[(lab >= 0) & ~kept0 & dropped])] = True
        bad[0] = True
        keepd = kept0 | (dropped & ~bad[pieces])
    else:
        comp, _ = ndimage.label(inside & ~walls, np.ones((3, 3), bool))
        ids = comp[lab == best]
        ids = ids[ids > 0]
        if not len(ids):
            raise SwitchFixError("rejoin: the seed's component lies wholly in a barrier zone")
        cid = int(np.bincount(ids).argmax())
        L = np.where(comp == cid, 1, np.where(inside & ~walls, 0, -1))
        L = grow_labels(L, inside)
        keepd = L == 1
    keep = keepd[::k, ::k] & valid
    info = {"mode": mode, "dense_factor": k, "barrier_points": int(walls.sum()), "components": int(lab.max() + 1),
            "seed_dense_point": [r, c], "vertices": int(valid.sum()), "kept": int(keep.sum()),
            "kept_barrier_v1": int(((lab == best)[::k, ::k] & valid).sum())}
    return keep, info


def barrier_cert(xyz, valid, field):
    """(cert, lab, k, up): barrier version 1's check and certified components on the trace's dense grid; the
    costly part (it reads the prediction), shared by barrier_keep's choice and every rejoin mode."""
    np = _np()
    from . import sheetgap, surfbench
    rule = barrier_rule()
    _, _, _, step = surfbench.grid_geometry(xyz, valid)
    k = max(1, int(math.ceil(step / float(rule["step_vox"])))) if math.isfinite(step) else 1
    up, _, nrm, ok, ustep = sheetgap.densify(xyz, valid, rule["step_vox"])
    cert = sheetgap.check_dense(up, nrm, ok, ustep, field, rule)
    lab = sheetgap.components(cert, rule)
    return cert, lab, k, up


def rejoin_keep(xyz, valid, field, seed=None, mode="nearest"):
    cert, lab, k, up = barrier_cert(xyz, valid, field)
    return rejoin_from_cert(cert, lab, k, up, valid, seed, mode)


# ---------------------------------------------------------------- planted switch and random cuts

def smoothstep(t):
    np = _np()
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def project_onto(points, ref_xyz, ref_valid, workers=2):
    """Each point's projection onto another surface along that surface's normal at its nearest (2x dense) vertex,
    with kit.surfbench's point-to-plane matching: (projected points, inside its footprint, signed offset)."""
    np = _np()
    from . import surfbench
    ref = surfbench.Ref("target", 0, ref_xyz, ref_valid)
    s, inside, _, nrm = surfbench.match(points, ref, workers)
    q = np.asarray(points, dtype=np.float64).reshape(-1, 3) - np.where(np.isfinite(s), s, 0.0)[:, None] * nrm
    return q, inside & np.isfinite(s), s


def splice(xyz, valid, target_xyz, target_ok, col0, ramp):
    """A copy of a grid whose columns from col0 on move onto the target positions (one per vertex, e.g. its
    projection onto the neighboring winding) through a smoothstep ramp over `ramp` columns: fraction 0 before col0,
    1 from col0 + ramp. A vertex past col0 with no target becomes a hole. Returns (xyz, valid, fraction)."""
    np = _np()
    H, W = valid.shape
    cols = np.arange(W, dtype=np.float64)
    f = smoothstep((cols - col0) / float(ramp)) if ramp > 0 else (cols >= col0).astype(np.float64)
    f = np.broadcast_to(f[None, :], (H, W)).copy()
    moving = f > 0
    out = xyz.copy()
    tgt = np.where(target_ok[..., None], target_xyz, xyz)
    out = out + f[..., None] * (tgt - xyz)
    v = valid & ~(moving & ~target_ok)
    return out, v, f


def random_cut(valid, sizes, rng, protect=None):
    """A removal mask of len(sizes) 4-connected blobs of the given vertex counts, each grown breadth-first from a
    random valid vertex not yet removed (random order of neighbors); a blob that runs out of room continues from
    another random vertex until it has its count. `protect` (row, col) is never removed."""
    np = _np()
    H, W = valid.shape
    avail = valid.copy()
    if protect is not None:
        avail[protect] = False
    rem = np.zeros_like(valid)
    for size in sorted((int(s) for s in sizes), reverse=True):
        need = size
        while need > 0 and avail.any():
            cand = np.flatnonzero(avail.ravel())
            start = int(cand[rng.integers(len(cand))])
            queue = [start]
            avail.ravel()[start] = False
            head = 0
            while head < len(queue) and need > 0:
                q = queue[head]
                head += 1
                rem.ravel()[q] = True
                need -= 1
                r, c = divmod(q, W)
                nb = [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
                for k in rng.permutation(4):
                    rr, cc = nb[k]
                    if 0 <= rr < H and 0 <= cc < W and avail[rr, cc]:
                        avail[rr, cc] = False
                        queue.append(rr * W + cc)
            for q in queue[head:]:          # claimed but not used: give back
                avail.ravel()[q] = True
    return rem


def removed_blobs(before, after):
    """Vertex counts of the 4-connected components of the vertices valid before and not after."""
    np = _np()
    lab, n = _components(before & ~after)
    return [int(c) for c in np.bincount(lab[lab >= 0], minlength=n)] if n else []


# ---------------------------------------------------------------- command line

def build_parser(p):
    sub = p.add_subparsers(dest="switchfix_cmd", required=True)
    for name, hlp in (("detect", "flag the vertices the seed's winding cannot reach without crossing a barrier"),
                      ("repair", "write a copy with the flagged vertices removed, and a JSON record"),
                      ("triage", "write the trace whole, or cut with the hard parameters when its flag share is "
                                 "over TRIAGE's max_share, and a JSON record"),
                      ("barrier", "write the seed's component under kit.sheetgap's one-sheet rule with its contact "
                                  "barrier (BARRIER), and a JSON record"),
                      ("barrier2", "barrier version 2 (BARRIER2): hop zones grouped wider so a long merge is cut, "
                                   "cut wider, refuse when the seed's own part is lost; write the seed's component and a JSON record")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("surface")
        if name in ("repair", "triage", "barrier", "barrier2"):
            s.add_argument("out")
            s.add_argument("--record", help="also write the record here")
            s.add_argument("--overwrite", action="store_true")
        s.add_argument("--prediction", required=True,
                       help="the surface prediction the trace was made on: a bucket prefix or URL (cached), or a "
                            "local or remote OME-Zarr")
        s.add_argument("--seed", nargs=3, type=float, metavar=("X", "Y", "Z"),
                       help="seed point (default: meta.json seed, else the grid center)")
        s.add_argument("--cache", help="chunk cache folder (default work/surfbench/cache)")
        s.add_argument("--workers", type=int, default=4)
        s.add_argument("--json", action="store_true")
        if name == "detect":
            s.add_argument("--out", help="also write the summary here")
    sub.add_parser("params", help="print the frozen parameters and their digest")


def cmd_switchfix(args):
    try:
        if args.switchfix_cmd == "params":
            print(json.dumps({"params": PARAMS, "digest": params_digest(), "triage": TRIAGE,
                              "triage_digest": triage_digest(), "barrier": BARRIER,
                              "barrier_digest": barrier_digest(), "barrier2": BARRIER2,
                              "barrier2_digest": barrier2_digest()}, indent=1))
            return 0
        if args.switchfix_cmd == "barrier2":
            rec = barrier2(args.surface, args.out, open_field(args.prediction, args.cache), args.seed, args.record,
                           overwrite=args.overwrite, prediction_label=args.prediction)
            print(json.dumps(rec, indent=1) if args.json else
                  f"{args.out}: kept {rec['kept']} of {rec['detect']['vertices']}")
            return 0
        if args.switchfix_cmd == "barrier":
            rec = barrier(args.surface, args.out, open_field(args.prediction, args.cache), args.seed, args.record,
                          overwrite=args.overwrite, prediction_label=args.prediction)
            print(json.dumps(rec, indent=1) if args.json else
                  f"{args.out}: kept {rec['kept']} of {rec['detect']['vertices']}")
            return 0
        sampler = open_prediction(args.prediction, args.cache, args.workers)
        if args.switchfix_cmd == "detect":
            xyz, valid, meta = read_surface(args.surface)
            summary, _ = detect(xyz, valid, sampler, seed_of(meta, args.seed))
            summary = {"kind": "kit-switchfix-detect", "surface": args.surface, "prediction": sampler.label,
                       **summary}
            if args.out:
                Path(args.out).parent.mkdir(parents=True, exist_ok=True)
                Path(args.out).write_text(json.dumps(summary, indent=1) + "\n")
            print(json.dumps(summary, indent=1) if args.json else
                  f"flagged {summary['flagged']} of {summary['vertices']} ({summary['flagged_share']}); classes "
                  f"{summary['classes']}; jump edges {summary['jump_edges']}")
            return 0
        if args.switchfix_cmd == "triage":
            rec = triage(args.surface, args.out, sampler, args.seed, args.record, overwrite=args.overwrite)
            print(json.dumps(rec, indent=1) if args.json else
                  f"{args.out}: {rec['branch']}, flag share {rec['flag_share']}, kept {rec['kept']} of "
                  f"{rec['detect']['vertices']}")
            return 0
        rec, _ = repair(args.surface, args.out, sampler, args.seed, args.record, overwrite=args.overwrite)
        d = rec["detect"]
        print(json.dumps(rec, indent=1) if args.json else
              f"{args.out}: kept {d['kept']} of {d['vertices']}, flagged {d['flagged']} ({d['flagged_share']})")
        return 0
    except SwitchFixError as exc:
        print(f"switchfix: {exc}", file=sys.stderr)
        return 2
