"""ink3dcrop: score a 3D ink prediction on one CT crop the way the 3D Ink Detection Prize reads it.

The 3D Ink Detection Prize (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026) runs a model on CT
crops of at most 2.5 mm a side, with no segmentation as input, and judges its 3D ink prediction inside a thin slab
around the recto; ink placed on one sheet is favoured. This scorer is a public stand-in on crops with published 2D
ink labels: it reads the prediction in a thin slab along the normals of a published segment's surface (used only to
score, never as model input), flattens the slab to a 2D map and scores it against the labels, with controls that can
fail:

- one and two sheets away: the same slab moved one and two sheet pitches each way; a model that copies ink onto
  every sheet keeps its AUC there, so gap1 (AUC at the sheet minus AUC one sheet away) falls to about 0;
- shuffled depth: the prediction read at depths shuffled inside one pitch of the surface (a fixed permutation of
  the depth samples, several seeds); a model whose ink sits at the surface loses AUC, one that ignores depth does not;
- bleed1 and onesheet: how much of the sheet's ink shows up one sheet away, and the sheet's share of the excess ink
  over the five shifts (label-free).

Every score is model output on spent, published labels, not a reading and not a held-out test.

CLI (python -m kit.ink3dcrop ...):

  score --pred PRED.npy --origin Z,Y,X --mesh TIFXYZ --labels INK [--mask SUP] --voxel-um UM (--pitch P | --ct CT.npy)
        [--factor F] [--volume V] [--out OUT.json] [--json]
  synth OUT [--model one-sheet|smeared|random|truth] [--seed S]   a small synthetic crop, mesh and labels
  controls                                                         the scorer's own checks on synthetic crops

Needs numpy and tifffile; zarr for zarr labels.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

SCHEMA = "ink3dcrop/1"
MAX_CROP_MM = 2.5          # the prize's crop size limit, per side
HALF = 2.0                 # slab half thickness, level-0 voxels
STEP = 0.5                 # sample step along the normal, voxels
SHIFTS = (-2, -1, 0, 1, 2)
SHUFFLE_SEEDS = (0, 1, 2, 3, 4)
TOP_Q = 0.95
CONTROL_MARGIN = 0.05      # depth_ok: the read beats the shuffled-depth control by at least this much AUC
ROWS = 4096                # scoring pixels per read block


class CropError(Exception):
    pass


def _np():
    try:
        import numpy as np
    except ImportError as exc:
        raise CropError("kit ink3dcrop needs numpy: pip install numpy tifffile") from exc
    return np


# ---------------------------------------------------------------- inputs

def load_pred(path):
    """A 3D prediction: .npy (memory mapped), .npz with array 'ink' (or its only array), or a zarr (array or a
    group's level '0'). NaN marks no prediction; integer types are scaled to 0..1."""
    np = _np()
    s = str(path)
    if s.endswith(".npy"):
        a = np.load(s, mmap_mode="r")
    elif s.endswith(".npz"):
        z = np.load(s)
        keys = list(z.keys())
        if "ink" in keys:
            a = z["ink"]
        elif len(keys) == 1:
            a = z[keys[0]]
        else:
            raise CropError(f"{s}: name the array 'ink' (arrays: {keys})")
    else:
        try:
            import zarr
        except ImportError as exc:
            raise CropError("reading a zarr prediction needs zarr") from exc
        a = zarr.open(s, mode="r")
        if not hasattr(a, "shape"):
            a = a["0"]
    if len(a.shape) != 3:
        raise CropError(f"{s}: a prediction is a 3D array (z, y, x); got shape {tuple(a.shape)}")
    if a.dtype.kind not in "biuf":
        raise CropError(f"{s}: dtype {a.dtype} is not numeric")
    return a


def check_crop(shape, voxel_um, factor=1.0, max_mm=MAX_CROP_MM):
    """The crop's size per side in mm; CropError past the prize's limit."""
    sides = [round(n * factor * voxel_um / 1000.0, 4) for n in shape]
    if any(s > max_mm + 1e-9 for s in sides):
        raise CropError(f"crop {list(shape)} at {factor * voxel_um:g} um is {sides} mm, over the prize's "
                        f"{max_mm} mm per side")
    return sides


def load_labels(ink_path, mask_path=None, level="0"):
    """(ink, supervision) 2D arrays from organizer zarr stores (a level of a group) or images (.npy, .tif, .png).
    Without a mask, every pixel is supervised."""
    np = _np()

    def one(p):
        s = str(p)
        if s.endswith((".npy", ".tif", ".tiff", ".png")):
            from kit.labelsuggest import load_map
            return np.asarray(load_map(s))
        try:
            import zarr
        except ImportError as exc:
            raise CropError("zarr labels need zarr: pip install zarr") from exc
        node = zarr.open(s, mode="r")
        if not hasattr(node, "shape"):
            if str(level) not in node:
                raise CropError(f"{s}: no level {level!r}")
            node = node[str(level)]
        return node

    ink = one(ink_path)
    sup = one(mask_path) if mask_path else None
    if sup is not None and tuple(sup.shape) != tuple(ink.shape):
        raise CropError(f"labels {tuple(ink.shape)} and mask {tuple(sup.shape)} differ in shape")
    return ink, sup


def load_mesh(path):
    """(xyz (H, W, 3) level-0 voxels, valid (H, W)) of a tifxyz folder."""
    from kit import tifxyz
    seg = tifxyz.load(path)
    return seg.xyz, seg.valid


# ---------------------------------------------------------------- geometry

def node_normals(xyz, valid):
    """Unit normals (H, W, 3, x y z order) from central differences of the grid; NaN where undefined."""
    np = _np()
    p = np.where(valid[..., None], xyz, np.nan)
    du = np.full_like(p, np.nan)
    dv = np.full_like(p, np.nan)
    du[:, 1:-1] = (p[:, 2:] - p[:, :-2]) / 2
    du[:, 0], du[:, -1] = p[:, 1] - p[:, 0], p[:, -1] - p[:, -2]
    dv[1:-1] = (p[2:] - p[:-2]) / 2
    dv[0], dv[-1] = p[1] - p[0], p[-1] - p[-2]
    n = np.cross(du, dv)
    norm = np.linalg.norm(n, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        n = n / norm
    n[~np.isfinite(n).all(-1)] = np.nan
    return n


def footprint(xyz, valid, origin, shape, factor, reach):
    """Node window [r0, r1, c0, c1) holding every valid node within `reach` level-0 voxels of the crop box."""
    np = _np()
    o = np.asarray(origin, float)
    hi = o + np.asarray(shape, float) * factor
    zyx = xyz[..., ::-1]
    inside = valid & np.all((zyx >= o - reach) & (zyx < hi + reach), axis=-1)
    if not inside.any():
        raise CropError("the surface does not pass through the crop: no mesh vertex lies within "
                        f"{reach:g} voxels of the box {o.tolist()} to {hi.tolist()}")
    rr, cc = np.nonzero(inside)
    H, W = valid.shape
    return max(int(rr.min()) - 1, 0), min(int(rr.max()) + 2, H), max(int(cc.min()) - 1, 0), min(int(cc.max()) + 2, W)


def _bilinear(a, u, v):
    """a (H, W, ...) sampled at fractional rows u and columns v (1D arrays of one length)."""
    np = _np()
    H, W = a.shape[:2]
    u = np.clip(u, 0, H - 1)
    v = np.clip(v, 0, W - 1)
    u0 = np.minimum(np.floor(u).astype(int), H - 2) if H > 1 else np.zeros(len(u), int)
    v0 = np.minimum(np.floor(v).astype(int), W - 2) if W > 1 else np.zeros(len(v), int)
    fu = (u - u0)[:, None] if H > 1 else np.zeros((len(u), 1))
    fv = (v - v0)[:, None] if W > 1 else np.zeros((len(v), 1))
    u1 = np.minimum(u0 + 1, H - 1)
    v1 = np.minimum(v0 + 1, W - 1)
    return (a[u0, v0] * (1 - fu) * (1 - fv) + a[u0, v1] * (1 - fu) * fv + a[u1, v0] * fu * (1 - fv)
            + a[u1, v1] * fu * fv)


def scoring_grid(xyz, valid, win, labels_shape, px_per_node):
    """Scoring pixels over the node window: fractional node coords (u, v), level-0 zyx points, unit normals (zyx)
    and the label row and column of each, on a grid of px_per_node pixels per node step. Pixels whose four nodes
    are not all valid are dropped."""
    np = _np()
    r0, r1, c0, c1 = win
    n = node_normals(xyz, valid)
    sub_xyz = xyz[r0:r1, c0:c1]
    sub_n = n[r0:r1, c0:c1]
    sub_ok = valid[r0:r1, c0:c1] & np.isfinite(sub_n).all(-1)
    H, W = sub_ok.shape
    k = int(px_per_node)
    uu = np.arange((H - 1) * k + 1) / k
    vv = np.arange((W - 1) * k + 1) / k
    U, V = np.meshgrid(uu, vv, indexing="ij")
    u, v = U.ravel(), V.ravel()
    ui = np.minimum(np.floor(u).astype(int), max(H - 2, 0))
    vi = np.minimum(np.floor(v).astype(int), max(W - 2, 0))
    ok = (sub_ok[ui, vi] & sub_ok[np.minimum(ui + 1, H - 1), vi] & sub_ok[ui, np.minimum(vi + 1, W - 1)]
          & sub_ok[np.minimum(ui + 1, H - 1), np.minimum(vi + 1, W - 1)])
    xyz_s = _bilinear(np.where(sub_ok[..., None], sub_xyz, 0.0), u, v)
    nrm_s = _bilinear(np.where(sub_ok[..., None], sub_n, 0.0), u, v)
    nn = np.linalg.norm(nrm_s, axis=-1, keepdims=True)
    ok &= nn[:, 0] > 1e-6
    with np.errstate(invalid="ignore", divide="ignore"):
        nrm_s = nrm_s / nn
    sy = labels_shape[0] / valid.shape[0]
    sx = labels_shape[1] / valid.shape[1]
    lr = np.clip(np.floor((u + r0) * sy).astype(int), 0, labels_shape[0] - 1)
    lc = np.clip(np.floor((v + c0) * sx).astype(int), 0, labels_shape[1] - 1)
    shape2 = U.shape
    return {"zyx": xyz_s[:, ::-1], "nrm": nrm_s[:, ::-1], "ok": ok, "lr": lr, "lc": lc, "shape": shape2}


# ---------------------------------------------------------------- reading the prediction

class Reader:
    """Nearest-voxel reads of a prediction box whose first voxel sits at `origin` (level-0 z, y, x), one prediction
    voxel = `factor` level-0 voxels. NaN outside the box; integer types scaled to 0..1; Inf refused."""

    def __init__(self, arr, origin=(0, 0, 0), factor=1.0):
        np = _np()
        self.arr = arr
        self.origin = np.asarray(origin, float)
        self.factor = float(factor)
        self.shape = np.asarray(arr.shape, int)
        self.scale = float(np.iinfo(arr.dtype).max) if arr.dtype.kind in "biu" else 1.0
        self._dense = None

    def dense(self):
        np = _np()
        if self._dense is None:
            self._dense = np.asarray(self.arr)
        return self._dense

    def values(self, zyx):
        np = _np()
        q = np.rint((zyx - self.origin) / self.factor)
        ok = np.isfinite(q).all(-1)
        qi = np.where(ok[:, None], q, -1).astype(np.int64)
        ok &= ((qi >= 0) & (qi < self.shape)).all(-1)
        out = np.full(len(zyx), np.nan, np.float64)
        if ok.any():
            p = qi[ok]
            out[ok] = self.dense()[p[:, 0], p[:, 1], p[:, 2]].astype(np.float64) / self.scale
        if np.isinf(out).any():
            raise CropError(f"the prediction holds {int(np.isinf(out).sum())} infinite value(s): fix the model's "
                            "output (NaN marks no prediction)")
        return out


def depth_stack(reader, zyx, nrm, offsets):
    """(N, len(offsets)) values along each normal at the given offsets, in blocks."""
    np = _np()
    out = np.empty((len(zyx), len(offsets)), np.float64)
    for i0 in range(0, len(zyx), ROWS):
        P, N = zyx[i0:i0 + ROWS], nrm[i0:i0 + ROWS]
        for j, t in enumerate(offsets):
            out[i0:i0 + ROWS, j] = reader.values(P + t * N)
    return out


def reduce_rows(vals, how="max"):
    np = _np()
    with np.errstate(invalid="ignore"):
        if how == "max":
            ok = np.isfinite(vals).any(1)
            r = np.full(len(vals), np.nan)
            r[ok] = np.nanmax(vals[ok], 1)
            return r
        return np.nanmean(vals, 1) if vals.size else np.full(len(vals), np.nan)


# ---------------------------------------------------------------- scores

def _auc(a, b):
    np = _np()
    from kit import auc as kauc
    if not len(a) or not len(b):
        return None
    return round(float(kauc.auc_scores(np.asarray(a, np.float64), np.asarray(b, np.float64))), 4)


def recall_at(m, ink, use, fpr=0.05):
    np = _np()
    a, b = m[use & ink], m[use & ~ink]
    if not a.size or not b.size:
        return None
    return round(float((a > np.quantile(b, 1.0 - fpr)).mean()), 4)


def bleed(maps, use, top):
    """Worse side of (mean m_k[top] - median m_k[use]) / (mean m_0[top] - median m_0[use]) for k = +-1, +-2."""
    np = _np()
    out = {"ratio": {}}
    f0 = use & np.isfinite(maps[0])
    for k, m in maps.items():
        if k == 0:
            continue
        u = f0 & np.isfinite(m)
        t = u & top
        if not t.any():
            out["ratio"][str(k)] = None
            continue
        d = float(maps[0][t].mean()) - float(np.median(maps[0][u]))
        out["ratio"][str(k)] = round((float(m[t].mean()) - float(np.median(m[u]))) / d, 4) if d > 0 else None
    for n in (1, 2):
        g = [out["ratio"].get(str(-n)), out["ratio"].get(str(n))]
        out[f"bleed{n}"] = None if any(v is None for v in g) else round(max(g), 4)
    return out


def onesheet(maps, use):
    np = _np()
    u = use.copy()
    for m in maps.values():
        u &= np.isfinite(m)
    if not u.any():
        return None
    ex = {k: float(np.clip(m[u] - np.median(m[u]), 0, None).sum()) for k, m in maps.items()}
    tot = sum(ex.values())
    return round(ex[0] / tot, 4) if tot > 0 else None


def score(pred, origin, xyz, valid, ink_lab, sup_lab, pitch, factor=1.0, half=HALF, step=STEP, reduce="max",
          px_per_node=None, seeds=SHUFFLE_SEEDS, draws=0):
    """The record's numbers for one crop. pred: 3D array; origin: level-0 z, y, x of pred[0, 0, 0]; xyz, valid:
    the reference surface; ink_lab, sup_lab: 2D label arrays on the surface's render grid (sup_lab may be None);
    pitch: sheet pitch in level-0 voxels."""
    np = _np()
    if not (pitch and pitch > 2 * half):
        raise CropError(f"the sheet pitch ({pitch}) must exceed the slab thickness ({2 * half:g} voxels)")
    reader = Reader(pred, origin, factor)
    reach = 2 * pitch + half + 2
    win = footprint(xyz, valid, origin, pred.shape, factor, reach)
    if px_per_node is None:
        r0, r1, c0, c1 = win
        d = np.linalg.norm(np.diff(xyz[r0:r1, c0:c1], axis=1), axis=-1)
        ok = valid[r0:r1, c0 + 1:c1] & valid[r0:r1, c0:c1 - 1]
        spacing = float(np.median(d[ok])) if ok.any() else 1.0
        px_per_node = max(1, min(64, int(round(spacing))))
    g = scoring_grid(xyz, valid, win, ink_lab.shape, px_per_node)
    ok = g["ok"]
    zyx, nrm = g["zyx"][ok], g["nrm"][ok]
    lr, lc = g["lr"][ok], g["lc"][ok]
    lab = np.asarray(ink_lab[int(lr.min()):int(lr.max()) + 1, int(lc.min()):int(lc.max()) + 1])
    ink = lab[lr - lr.min(), lc - lc.min()] > 0
    if sup_lab is not None:
        s = np.asarray(sup_lab[int(lr.min()):int(lr.max()) + 1, int(lc.min()):int(lc.max()) + 1])
        sup = s[lr - lr.min(), lc - lc.min()] > 0
    else:
        sup = np.ones(len(ink), bool)

    slab = np.arange(-half, half + 1e-9, step)
    maps = {k: reduce_rows(depth_stack(reader, zyx, nrm, slab + k * pitch), reduce) for k in SHIFTS}
    read0 = np.isfinite(maps[0])
    use = read0 & sup
    rec = {"pixels": int(len(zyx)), "px_per_node": int(px_per_node),
           "coverage": round(float(read0.mean()), 4) if len(read0) else 0.0,
           "supervised_px": int(use.sum()), "ink_px": int((use & ink).sum())}
    if not (use & ink).any() or not (use & ~ink).any():
        rec.update(verdict="VOID", why="no labeled ink or no labeled background inside the crop's slab")
        return rec
    from kit import finite
    finite.require(maps[0][use], "the sheet map")
    rec["auc0"] = _auc(maps[0][use & ink], maps[0][use & ~ink])
    rec["recall_fpr05"] = recall_at(maps[0], ink, use)
    pairs, side = {}, {}
    for k in SHIFTS:
        if k == 0:
            continue
        u = use & np.isfinite(maps[k])
        a0 = _auc(maps[0][u & ink], maps[0][u & ~ink])
        ak = _auc(maps[k][u & ink], maps[k][u & ~ink])
        gap = round(a0 - ak, 4) if a0 is not None and ak is not None else None
        pairs[str(k)] = {"px": int(u.sum()), "auc0": a0, "auck": ak, "gap": gap}
        side[k] = gap
    rec["pairs"] = pairs
    for n in (1, 2):
        gs = [side.get(-n), side.get(n)]
        rec[f"gap{n}"] = None if any(v is None for v in gs) else round(min(gs), 4)
    b = bleed(maps, use, use & ink)
    rec["bleed1"], rec["bleed2"], rec["bleed_ratio"] = b["bleed1"], b["bleed2"], b["ratio"]
    rec["onesheet"] = onesheet(maps, sup)
    rec["onesheet_chance"] = round(1 / len(SHIFTS), 4)

    # shuffled depth: the slab's samples read at depths permuted within one pitch of the surface
    reach_d = int(math.floor(pitch))
    deep = np.arange(-reach_d, reach_d + 1, 1.0)
    stack = depth_stack(reader, zyx, nrm, deep)
    near = np.abs(deep) <= half
    sh = []
    for sd in seeds:
        # each pixel gets its own permutation of the depth samples: the slab's samples come from random depths
        # within one pitch, so ink placed at the surface is read only by chance
        perm = np.argsort(np.random.default_rng(int(sd)).random(stack.shape), axis=1)[:, :int(near.sum())]
        m = reduce_rows(np.take_along_axis(stack, perm, 1), reduce)
        u = use & np.isfinite(m)
        sh.append(_auc(m[u & ink], m[u & ~ink]))
    sh = [v for v in sh if v is not None]
    rec["control"] = {"shuffled_depth_auc": round(float(np.mean(sh)), 4) if sh else None,
                      "shuffled_depth_each": sh, "seeds": list(seeds), "depth_reach_vox": reach_d}
    if sh:
        rec["control"]["depth_drop"] = round(rec["auc0"] - float(np.mean(sh)), 4)
        rec["control"]["depth_ok"] = bool(rec["control"]["depth_drop"] >= CONTROL_MARGIN)
    if draws:
        from kit import auc as kauc
        H, W = g["shape"]
        full = np.zeros(H * W)
        msk = np.zeros(H * W, bool)
        inkf = np.zeros(H * W, bool)
        idx = np.nonzero(ok)[0]
        full[idx] = np.nan_to_num(maps[0], nan=0.0)
        msk[idx] = use
        inkf[idx] = ink
        try:
            bb = kauc.block_bootstrap(full.reshape(H, W), inkf.reshape(H, W), msk.reshape(H, W), draws=draws,
                                      keep_zero=True)
            rec["auc0_ci95"] = bb.get("ci95")
        except Exception as exc:   # too few blocks in one small crop: recorded, never silently dropped
            rec["auc0_ci95"] = f"none: {type(exc).__name__}: {exc}"
    rec["verdict"] = "SCORED"
    rec["_maps"] = maps
    return rec


def ct_pitch(ct, origin, xyz, valid, factor=1.0, reach=40, samples=4000, seed=0):
    """Sheet pitch in level-0 voxels from a CT box on the prediction's grid: the mean CT profile along the normals
    at up to `samples` surface points; the distance to the nearest clear peak on each side of the surface (beyond 3
    voxels), averaged. None when no side has one."""
    np = _np()
    reader = Reader(ct, origin, factor)
    win = footprint(xyz, valid, origin, ct.shape, factor, 0)
    g = scoring_grid(xyz, valid, win, valid.shape, 1)
    zyx, nrm = g["zyx"][g["ok"]], g["nrm"][g["ok"]]
    if not len(zyx):
        return None
    pick = np.random.default_rng(seed).choice(len(zyx), min(samples, len(zyx)), replace=False)
    ts = np.arange(-reach, reach + 1, 1.0)
    st = depth_stack(reader, zyx[pick], nrm[pick], ts)
    with np.errstate(invalid="ignore"):
        prof = np.nanmean(st, 0)
    found = []
    pos = [j for j in range(1, len(ts) - 1) if ts[j] >= 3]
    neg = [j for j in range(len(ts) - 2, 0, -1) if ts[j] <= -3]
    for order in (pos, neg):
        for j in order:      # outward from the surface: the first local maximum
            if np.isfinite(prof[j - 1:j + 2]).all() and prof[j] > prof[j - 1] and prof[j] >= prof[j + 1]:
                found.append(abs(float(ts[j])))
                break
    return round(float(np.mean(found)), 2) if found else None


# ---------------------------------------------------------------- synthetic crops (tests and quick start)

def synth(model="one-sheet", edge=96, pitch=10.0, seed=0, origin=(1000, 2000, 3000)):
    """A synthetic crop: flat sheets every `pitch` voxels along z, the reference sheet through the middle, ink as
    blocky strokes on it. Returns pred, ct, xyz, valid, ink labels, supervision (labels on a 2x render grid)."""
    np = _np()
    rng = np.random.default_rng(seed)
    z0, y0, x0 = origin
    zc = edge // 2
    n = edge // 4                           # mesh nodes 4 voxels apart, covering the crop and a margin
    ys = y0 - 8 + 4 * np.arange(n + 5)
    xs = x0 - 8 + 4 * np.arange(n + 5)
    Y, X = np.meshgrid(ys, xs, indexing="ij")
    xyz = np.stack([X, Y, np.full_like(X, z0 + zc)], -1).astype(np.float64)
    valid = np.ones(Y.shape, bool)
    H, W = valid.shape
    labels = np.zeros((H * 8, W * 8), np.uint8)
    for _ in range(14):
        r, c = rng.integers(0, H * 8 - 12), rng.integers(0, W * 8 - 12)
        if rng.random() < 0.5:
            labels[r:r + 12, c:c + 3] = 1
        else:
            labels[r:r + 3, c:c + 12] = 1
    sup = np.ones_like(labels)
    zz = np.arange(edge)[:, None, None]
    ct = np.zeros((edge, edge, edge), np.float32)
    for k in range(-5, 6):
        ct += np.exp(-0.5 * ((zz - (zc + k * pitch)) / 1.2) ** 2)
    # ink of the reference sheet on the voxel grid
    yy = np.arange(edge) + y0
    xx = np.arange(edge) + x0
    rr = np.clip(((yy[:, None] - ys[0]) / 4.0 * 8).astype(int), 0, H * 8 - 1)
    cc = np.clip(((xx[None, :] - xs[0]) / 4.0 * 8).astype(int), 0, W * 8 - 1)
    ink2d = labels[rr, cc].astype(np.float32)
    sheet = lambda c: np.exp(-0.5 * ((zz - c) / 1.0) ** 2)     # noqa: E731
    noise = rng.normal(0, 0.05, (edge, edge, edge)).astype(np.float32)
    if model == "truth" or model == "one-sheet":
        pred = sheet(zc) * ink2d[None]
    elif model == "smeared":
        pred = sum(sheet(zc + k * pitch) for k in range(-5, 6)) * ink2d[None]
    elif model == "random":
        pred = rng.random((edge, edge, edge))
    else:
        raise CropError(f"unknown synthetic model {model!r}")
    pred = np.asarray(pred, np.float32)
    if model != "truth":
        pred = np.clip(pred + noise, 0, None)
    return {"pred": pred, "ct": ct, "xyz": xyz, "valid": valid, "ink": labels, "sup": sup,
            "origin": tuple(float(v) for v in origin), "pitch": float(pitch)}


def write_synth(out, model="one-sheet", seed=0):
    """Write a synthetic crop as files: pred.npy, ct.npy, mesh/ (tifxyz), inklabels.png-free .npy labels, crop.json."""
    np = _np()
    import tifffile
    d = synth(model, seed=seed)
    out = Path(out)
    (out / "mesh").mkdir(parents=True, exist_ok=True)
    np.save(out / "pred.npy", d["pred"])
    np.save(out / "ct.npy", d["ct"])
    for i, c in enumerate("xyz"):
        tifffile.imwrite(out / "mesh" / f"{c}.tif", d["xyz"][..., i].astype(np.float32))
    (out / "mesh" / "meta.json").write_text(json.dumps({"type": "seg", "format": "tifxyz", "scale": [0.25, 0.25],
                                                        "uuid": "synthetic"}) + "\n")
    np.save(out / "inklabels.npy", d["ink"])
    np.save(out / "supervision.npy", d["sup"])
    (out / "crop.json").write_text(json.dumps({"origin": list(d["origin"]), "pitch": d["pitch"], "model": model,
                                               "voxel_um": 9.0, "synthetic": True}, indent=1) + "\n")
    return out


def controls(seed=0):
    """The scorer's own checks on synthetic crops; each can fail. Returns (all_ok, rows)."""
    rows = []

    def run(model):
        d = synth(model, seed=seed)
        return score(d["pred"], d["origin"], d["xyz"], d["valid"], d["ink"], d["sup"], d["pitch"])

    one, sm, rnd, tr = run("one-sheet"), run("smeared"), run("random"), run("truth")
    rows.append(("truth scores AUC above 0.99 at the sheet", tr["auc0"] is not None and tr["auc0"] > 0.99,
                 tr["auc0"]))
    rows.append(("one-sheet model: gap1 above 0.3", (one["gap1"] or 0) > 0.3, one["gap1"]))
    rows.append(("smeared model: same AUC, gap1 under 0.05", abs(sm["gap1"] or 0) < 0.05, sm["gap1"]))
    rows.append(("smeared model: bleed1 above 0.8", (sm["bleed1"] or 0) > 0.8, sm["bleed1"]))
    rows.append(("one-sheet model: shuffled-depth control drops AUC by 0.05 or more",
                 bool(one["control"].get("depth_ok")), one["control"].get("depth_drop")))
    rows.append(("smeared model: fails the shuffled-depth control", not sm["control"].get("depth_ok"),
                 sm["control"].get("depth_drop")))
    rows.append(("random volume: AUC within 0.1 of 0.5", abs((rnd["auc0"] or 0) - 0.5) < 0.1, rnd["auc0"]))
    rows.append(("random volume: fails the shuffled-depth control", not rnd["control"].get("depth_ok"),
                 rnd["control"].get("depth_drop")))
    return all(r[1] for r in rows), rows


# ---------------------------------------------------------------- CLI

def _parse_zyx(text):
    try:
        v = [float(x) for x in str(text).split(",")]
    except ValueError:
        v = []
    if len(v) != 3:
        raise CropError(f"want Z,Y,X, got {text!r}")
    return tuple(v)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.ink3dcrop", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("score", help="score one crop's prediction against published labels")
    p.add_argument("--pred", required=True, help="the 3D prediction: .npy, .npz (array 'ink') or zarr")
    p.add_argument("--origin", required=True, help="level-0 Z,Y,X of the prediction's first voxel")
    p.add_argument("--factor", type=float, default=1.0, help="level-0 voxels per prediction voxel")
    p.add_argument("--voxel-um", type=float, required=True, help="the volume's level-0 voxel size")
    p.add_argument("--mesh", required=True, help="the reference surface (a published segment's tifxyz folder)")
    p.add_argument("--labels", required=True, help="ink labels: zarr store or .npy/.tif/.png on the render grid")
    p.add_argument("--mask", help="supervision mask, same grid (default: every pixel)")
    p.add_argument("--label-level", default="0", help="zarr level of the labels and mask")
    p.add_argument("--pitch", type=float, help="sheet pitch in level-0 voxels")
    p.add_argument("--ct", help="a CT box on the prediction's grid and origin, for the pitch when --pitch is absent")
    p.add_argument("--half", type=float, default=HALF, help="slab half thickness, voxels")
    p.add_argument("--step", type=float, default=STEP)
    p.add_argument("--reduce", choices=("max", "mean"), default="max")
    p.add_argument("--px-per-node", type=int, help="scoring pixels per mesh node step (default: about one a voxel)")
    p.add_argument("--draws", type=int, default=0, help="block-bootstrap draws for auc0_ci95 (0: none)")
    p.add_argument("--volume", help="the volume the crop is cut from; checked with kit.ink3dreserve")
    p.add_argument("--allow-large", action="store_true", help="score a crop over 2.5 mm a side")
    p.add_argument("--label", default="", help="the model's name in the record")
    p.add_argument("--out", help="write the JSON record here")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("synth", help="write a small synthetic crop")
    p.add_argument("out")
    p.add_argument("--model", default="one-sheet", choices=("one-sheet", "smeared", "random", "truth"))
    p.add_argument("--seed", type=int, default=0)
    sub.add_parser("controls", help="the scorer's own checks on synthetic crops")
    a = ap.parse_args(argv)
    np = _np()
    try:
        if a.cmd == "synth":
            out = write_synth(a.out, a.model, a.seed)
            print(f"wrote {out}: pred.npy, ct.npy, mesh/, inklabels.npy, supervision.npy, crop.json")
            return 0
        if a.cmd == "controls":
            ok, rows = controls()
            for name, passed, val in rows:
                print(f"{'PASS' if passed else 'FAIL'}  {name}  ({val})")
            return 0 if ok else 1
        t0 = time.time()
        pred = load_pred(a.pred)
        origin = _parse_zyx(a.origin)
        try:
            sides = check_crop(pred.shape, a.voxel_um, a.factor)
        except CropError:
            if not a.allow_large:
                raise
            sides = [round(n * a.factor * a.voxel_um / 1000.0, 4) for n in pred.shape]
        reserve = None
        if a.volume:
            from kit import ink3dreserve
            box = tuple((int(math.floor(o)), int(math.ceil(o + n * a.factor))) for o, n in zip(origin, pred.shape))
            reserve = ink3dreserve.check(a.volume, box, voxel_um=a.voxel_um)
        xyz, valid = load_mesh(a.mesh)
        ink, sup = load_labels(a.labels, a.mask, a.label_level)
        pitch = a.pitch
        if pitch is None:
            if not a.ct:
                raise CropError("give --pitch, or --ct for a pitch from the CT")
            pitch = ct_pitch(load_pred(a.ct), origin, xyz, valid, a.factor)
            if pitch is None:
                raise CropError("no sheet pitch found in the CT profile; give --pitch")
        rec = score(pred, origin, xyz, valid, ink, sup, pitch, a.factor, a.half, a.step, a.reduce, a.px_per_node,
                    draws=a.draws)
        rec.pop("_maps", None)
        doc = {"schema": SCHEMA, "label": a.label, "pred": str(a.pred), "origin": list(origin), "factor": a.factor,
               "voxel_um": a.voxel_um, "crop_mm": sides, "pitch_vox": pitch, "half": a.half, "step": a.step,
               "reduce": a.reduce, "mesh": str(a.mesh), "labels": str(a.labels), "reserve": reserve,
               "claim": "Model output on published labels; not a reading, not a held-out test",
               "seconds": round(time.time() - t0, 2), **rec}
        text = json.dumps(doc, indent=1)
        if a.out:
            Path(a.out).write_text(text + "\n")
        if a.json or not a.out:
            print(text if a.json else json.dumps({k: doc.get(k) for k in ("verdict", "auc0", "gap1", "bleed1",
                                                                           "onesheet", "control")}))
        else:
            c = doc.get("control") or {}
            print(f"{doc['verdict']}: auc0 {doc.get('auc0')}  gap1 {doc.get('gap1')}  bleed1 {doc.get('bleed1')}  "
                  f"onesheet {doc.get('onesheet')}  shuffled-depth {c.get('shuffled_depth_auc')} "
                  f"(drop {c.get('depth_drop')})  -> {a.out}")
        return 0 if doc["verdict"] == "SCORED" else 3
    except CropError as exc:
        print(f"ink3dcrop: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        from kit import finite
        if isinstance(exc, getattr(finite, "NonFinite", ())):
            print(f"ink3dcrop: {exc}", file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
