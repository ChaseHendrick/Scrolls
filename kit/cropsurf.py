"""cropsurf: crop-local sheet surfaces from CT alone, for looking at 3D ink without a mesh.

The 3D Ink Detection Prize (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026) works on CT crops
of at most 2.5 mm a side. This module finds the papyrus sheets inside one such crop from its own voxels, with no
segment mesh and no training:

  1. surface  a sheet probability and a per-voxel sheet normal (`surface_hessian`: the most negative Hessian
              eigenvalue of a bright sheet, its eigenvector the normal). Another surface plugs in through `SURFACES`.
  2. ridge    voxels above `thr` that are a maximum along their own normal.
  3. sheets   ridge voxels joined where neighbouring normals agree (|n_i . n_j| >= `agree`), so touching windings
              with different normals stay apart; small pieces are dropped.
  4. patch    each near-flat sheet piece becomes a height field over its mean plane (`height_patch`), at `canvas_um`
              per pixel, with a smoothed normal per pixel.

kit.rectoslab uses these patches to lay a 3D ink volume's thin slab flat. `synth` makes a small synthetic crop
(curved sheets, stroke ink on every other sheet) for checks; it holds no scan data.

    python -m kit.cropsurf synth [--edge 96] [--seed 0]     patch count and flatness on the synthetic crop

numpy and scipy only. The patches are a crop-local surface estimate, not a segment, and say nothing about ink.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from dataclasses import asdict, dataclass

MAX_EDGE_UM = 2500.0     # the prize's crop limit, each side


@dataclass
class Params:
    sigma: float = 1.5       # Hessian scale, voxels
    thr: float = 0.45        # sheet probability for a ridge voxel
    agree: float = 0.9       # least |n_i . n_j| to join neighbouring ridge voxels
    min_comp: int = 300      # least ridge voxels of a sheet
    min_flat: float = 0.8    # least mean |n . n_mean| of a sheet (else it is too curved for one height field)
    mv_std: float = 1.5      # a column whose heights spread more (voxels, sd) is dropped
    hsig: float = 1.5        # height field smoothing, px
    wmin: float = 0.3        # least smoothed support of a kept pixel
    canvas_um: float = 9.362 # patch pixel pitch
    box: int = 64            # sheets are joined inside sub-boxes of this edge (0: the whole crop), so touching
                             # windings and curved sheets split into near-flat pieces


def check_crop(shape, voxel_um):
    """Refuse a crop over the prize's 2.5 mm a side."""
    edge = max(shape) * float(voxel_um)
    if edge > MAX_EDGE_UM:
        raise ValueError(f"crop {tuple(shape)} at {voxel_um} um is {edge:.0f} um a side, over {MAX_EDGE_UM:.0f} um")


# ---------------------------------------------------------------- 1. surface

def surface_hessian(ct, p):
    """(prob float32 in [0, 1], normals (3, Z, Y, X) float32) of bright sheets: s = max(0, -l1 - |l2|) with l1 the
    most negative Hessian eigenvalue, scaled by its 99.5th percentile; the normal is l1's eigenvector."""
    import numpy as np
    from scipy import ndimage
    f = ct.astype(np.float32)
    o = [(2, 0, 0), (0, 2, 0), (0, 0, 2), (1, 1, 0), (1, 0, 1), (0, 1, 1)]
    H = [ndimage.gaussian_filter(f, p.sigma, order=k) * p.sigma ** 2 for k in o]
    Z = f.shape[0]
    s = np.zeros(f.shape, np.float32)
    nrm = np.zeros((3,) + f.shape, np.float32)
    step = max(1, 2_000_000 // max(1, f.shape[1] * f.shape[2]))
    for z0 in range(0, Z, step):
        z1 = min(Z, z0 + step)
        hzz, hyy, hxx, hzy, hzx, hyx = (h[z0:z1] for h in H)
        M = np.stack([np.stack([hzz, hzy, hzx], -1), np.stack([hzy, hyy, hyx], -1),
                      np.stack([hzx, hyx, hxx], -1)], -2)
        w, V = np.linalg.eigh(M)            # ascending: w[..., 0] most negative
        s[z0:z1] = np.maximum(0.0, -w[..., 0] - np.abs(w[..., 1]))
        nrm[:, z0:z1] = np.moveaxis(V[..., :, 0], -1, 0)
    q = float(np.percentile(s[s > 0], 99.5)) if (s > 0).any() else 1.0
    return np.clip(s / max(q, 1e-6), 0, 1).astype(np.float32), nrm


SURFACES = {"hessian": surface_hessian}


# ---------------------------------------------------------------- 2, 3. ridge and sheets

def ridge(prob, nrm, p):
    """Ridge voxels: prob above thr and not below its two neighbours along the normal (linear interpolation)."""
    import numpy as np
    from scipy import ndimage
    m = prob >= p.thr
    idx = np.nonzero(m)
    P = np.stack(idx, 1).astype(np.float32)
    n = nrm[:, idx[0], idx[1], idx[2]].T
    v0 = prob[idx]
    keep = np.ones(len(P), bool)
    for sgn in (1, -1):
        q = P + sgn * n
        v = ndimage.map_coordinates(prob, q.T, order=1, mode="nearest")
        keep &= (v0 > v) if sgn > 0 else (v0 >= v)     # strict on one side: a plateau gives one voxel, not three
    out = np.zeros(prob.shape, bool)
    out[idx[0][keep], idx[1][keep], idx[2][keep]] = True
    return out


def sheets(rmask, nrm, p):
    """(label array, count) of sheets: 26-neighbour ridge voxels joined where |n_i . n_j| >= agree; small ones
    dropped (label 0)."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    shape = rmask.shape
    idx = np.flatnonzero(rmask)
    N = len(idx)
    lab = np.zeros(shape, np.int32)
    if N == 0:
        return lab, 0
    pos = np.full(rmask.size, -1, np.int64)
    pos[idx] = np.arange(N)
    zyx = np.stack(np.unravel_index(idx, shape), 1)
    nv = nrm.reshape(3, -1)[:, idx].T
    rows, cols = [], []
    offs = [(dz, dy, dx) for dz in (-1, 0, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dz, dy, dx) > (0, 0, 0)]
    for o in offs:
        q = zyx + np.array(o)
        ok = ((q >= 0) & (q < np.array(shape))).all(1)
        j = np.full(N, -1, np.int64)
        j[ok] = pos[np.ravel_multi_index(q[ok].T, shape)]
        ok &= j >= 0
        i = np.nonzero(ok)[0]
        jj = j[ok]
        good = np.abs((nv[i] * nv[jj]).sum(1)) >= p.agree
        rows.append(i[good])
        cols.append(jj[good])
    r = np.concatenate(rows)
    c = np.concatenate(cols)
    G = coo_matrix((np.ones(len(r), np.int8), (r, c)), shape=(N, N))
    k, comp = connected_components(G, directed=False)
    size = np.bincount(comp, minlength=k)
    big = np.nonzero(size >= p.min_comp)[0]
    remap = np.zeros(k, np.int32)
    remap[big] = np.arange(1, len(big) + 1)
    lab.ravel()[idx] = remap[comp]
    return lab, len(big)


# ---------------------------------------------------------------- 4. height-field patches

def frame(n):
    """An orthonormal frame (u, v, n) with n the given normal."""
    import numpy as np
    n = np.asarray(n, np.float64)
    n = n / np.linalg.norm(n)
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    u = a - (a @ n) * n
    u /= np.linalg.norm(u)
    return u, np.cross(n, u), n


def canonical(n):
    """A sign for a normal fixed inside the crop (no scroll axis is known): the first non-small component positive."""
    for c in n:
        if abs(c) > 1e-3:
            return n if c > 0 else -n
    return n


def height_patch(pts, nv, p, scale):
    """One sheet's points (N, 3) and normals -> (patch, "ok") with patch a dict zyx (h, w, 3), nrm (h, w, 3), ok (h, w)
    and flat, on the sheet's mean plane at `scale` voxels per pixel; or (None, reason)."""
    import numpy as np
    from scipy import ndimage
    ref = nv[0]
    sg = np.sign(nv @ ref)
    sg[sg == 0] = 1
    nm = (nv * sg[:, None]).mean(0)
    nm = canonical(nm / np.linalg.norm(nm))
    flat = float(np.abs(nv @ nm).mean())
    if flat < p.min_flat:
        return None, f"curved {flat:.2f}"
    u, v, n = frame(nm)
    c = pts.mean(0)
    d = pts - c
    a, b, h = d @ u, d @ v, d @ n
    ia = np.floor((a - a.min()) / scale).astype(int)
    ib = np.floor((b - b.min()) / scale).astype(int)
    H, W = ia.max() + 1, ib.max() + 1
    cnt = np.zeros((H, W))
    s1 = np.zeros((H, W))
    s2 = np.zeros((H, W))
    np.add.at(cnt, (ia, ib), 1)
    np.add.at(s1, (ia, ib), h)
    np.add.at(s2, (ia, ib), h * h)
    have = cnt > 0
    mean = np.where(have, s1 / np.maximum(cnt, 1), 0)
    sd = np.sqrt(np.maximum(np.where(have, s2 / np.maximum(cnt, 1), 0) - mean ** 2, 0))
    good = have & (sd <= p.mv_std)
    w = ndimage.gaussian_filter(good.astype(np.float64), p.hsig)
    hs = ndimage.gaussian_filter(np.where(good, mean, 0), p.hsig) / np.maximum(w, 1e-9)
    ok = w >= p.wmin
    if ok.sum() < 16:
        return None, "sparse"
    ga, gb = np.gradient(hs, scale)
    A = (np.arange(H)[:, None] + 0.5) * scale + a.min()
    B = (np.arange(W)[None, :] + 0.5) * scale + b.min()
    zyx = c + A[..., None] * u + B[..., None] * v + hs[..., None] * n
    nl = n[None, None] - ga[..., None] * u - gb[..., None] * v
    nl /= np.linalg.norm(nl, axis=-1, keepdims=True)
    return {"zyx": zyx.astype(np.float32), "nrm": nl.astype(np.float32), "ok": ok, "flat": flat}, "ok"


def crop_patches(ct, voxel_um, p=None, surface="hessian"):
    """Every near-flat sheet patch of one crop, found from `ct` alone: a list of height_patch dicts in crop voxels."""
    import numpy as np
    p = p or Params()
    check_crop(ct.shape, voxel_um)
    prob, nrm = SURFACES[surface](ct, p)
    rm = ridge(prob, nrm, p)
    scale = p.canvas_um / float(voxel_um)
    out = []
    b = p.box if p.box and p.box < max(ct.shape) else max(ct.shape)
    for z0 in range(0, ct.shape[0], b):
        for y0 in range(0, ct.shape[1], b):
            for x0 in range(0, ct.shape[2], b):
                sl = (slice(z0, z0 + b), slice(y0, y0 + b), slice(x0, x0 + b))
                lab, k = sheets(rm[sl], nrm[(slice(None),) + sl], p)
                if not k:
                    continue
                off = np.array([z0, y0, x0], np.float64)
                order = np.argsort(lab.ravel(), kind="stable")
                bounds = np.searchsorted(lab.ravel()[order], np.arange(1, k + 2))
                nflat = nrm[(slice(None),) + sl].reshape(3, -1)
                for s in range(k):
                    ids = order[bounds[s]:bounds[s + 1]]
                    pts = np.stack(np.unravel_index(ids, lab.shape), 1).astype(np.float64) + off
                    P, _why = height_patch(pts, nflat[:, ids].T.astype(np.float64), p, scale)
                    if P is not None:
                        out.append(P)
    return out


def starts(lo, hi, edge, stride):
    """Crop start positions covering [lo, hi) with crops of `edge` every `stride`, the last one flush with hi."""
    s = list(range(lo, max(lo, hi - edge) + 1, stride))
    if s[-1] + edge < hi:
        s.append(hi - edge)
    return s


# ---------------------------------------------------------------- synthetic crop

def synth(edge=128, seed=0, pitch=12.0, ink_gain=35.0, noise=12.0, wobble=3.0):
    """A crop of concentric curved sheets (axis outside the crop, parallel to z) with stroke ink on the outer face of
    every other sheet. Returns ct uint8, truth (ink voxels), evalmask (within 2.5 voxels of an inked sheet's centre),
    the radial unit field (3, Z, Y, X) and the pitch. No scan data."""
    import numpy as np
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    Z = Y = X = edge
    z, y, x = np.meshgrid(np.arange(Z), np.arange(Y), np.arange(X), indexing="ij")
    ay, ax = -1.6 * edge, edge / 2.0
    r = np.hypot(y - ay, x - ax)
    th = np.arctan2(x - ax, y - ay)
    r_eff = r + wobble * np.sin(z / (0.35 * edge) * math.pi) * np.cos(th * 9)
    k = np.rint(r_eff / pitch)
    d = r_eff - k * pitch
    ct = 25 + 140 * np.exp(-(d / 1.3) ** 2)
    arc = th * (1.6 * edge)
    canvas = np.zeros((Z, 2 * edge), bool)
    for _ in range(int(edge / 6)):
        cz, ca = rng.integers(0, Z), rng.integers(0, 2 * edge)
        L, w = rng.integers(10, 30), rng.integers(2, 4)
        if rng.random() < 0.5:
            canvas[max(0, cz - w):cz + w, max(0, ca - L // 2):ca + L // 2] = True
        else:
            canvas[max(0, cz - L // 2):cz + L // 2, max(0, ca - w):ca + w] = True
    ai = np.clip(np.rint(arc - arc.min()).astype(int), 0, 2 * edge - 1)
    letter = canvas[z, ai]
    face = (d > 0.6) & (d < 2.6) & (k % 2 == 0)
    truth_vox = letter & face
    ct = ct + ink_gain * truth_vox * np.exp(-((d - 1.6) / 0.8) ** 2)
    ct = ndimage.gaussian_filter(ct, 0.6) + rng.normal(0, noise, ct.shape)
    ct = np.clip(ct, 0, 255).astype(np.uint8)
    near = np.abs(d) <= 2.5
    truth = letter & near & (k % 2 == 0)
    ev = near & (k % 2 == 0)
    radial = np.stack([np.zeros_like(r), (y - ay) / r, (x - ax) / r]).astype(np.float32)
    return ct, truth, ev, radial, pitch


# ---------------------------------------------------------------- CLI

def summary(patches, radial=None):
    """Patch count, pixels and mean flatness; with the radial field, the mean |n . radial| of the patch normals."""
    import numpy as np
    out = {"patches": len(patches), "pixels": int(sum(int(P["ok"].sum()) for P in patches)),
           "flat_mean": round(float(np.mean([P["flat"] for P in patches])), 4) if patches else None}
    if radial is not None and patches:
        agree = []
        for P in patches:
            q = np.clip(np.rint(P["zyx"][P["ok"]]).astype(int), 0, np.array(radial.shape[1:]) - 1)
            rv = radial[:, q[:, 0], q[:, 1], q[:, 2]].T
            agree.append(np.abs((rv * P["nrm"][P["ok"]]).sum(1)))
        out["normal_radial_agreement"] = round(float(np.concatenate(agree).mean()), 4)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.cropsurf", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth", help="patches of the synthetic crop, with the normals checked against the truth")
    s.add_argument("--edge", type=int, default=96)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--box", type=int, default=Params.box)
    s.add_argument("--thr", type=float, default=Params.thr)
    a = ap.parse_args(argv)
    t0 = time.time()
    ct, _truth, _ev, radial, pitch = synth(a.edge, a.seed)
    p = Params(box=a.box, thr=a.thr)
    P = crop_patches(ct, 9.0, p)
    out = dict(summary(P, radial), edge=a.edge, seed=a.seed, pitch=pitch, params=asdict(p),
               seconds=round(time.time() - t0, 1))
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
