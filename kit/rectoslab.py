"""rectoslab: look at a 3D ink volume's recto slab as flat image tiles, with no segment mesh.

A 3D ink prediction cannot be judged by eye in 3D: strokes show only on a flattened sheet, and the usual flattening
needs a segment mesh, which a crop-based 3D ink model does not have. This tool flattens from crop-local surfaces only.

    python -m kit.rectoslab synth --out DIR [--edge 128] [--seed 0]          synthetic crop, its truth ink as the volume
    python -m kit.rectoslab crop --ct CT.npy --ink INK.npy --voxel-um UM --out DIR [--origin Z,Y,X] [--stretch]
    python -m kit.rectoslab window --ct-url LEVEL_URL --ink INK --voxel-um UM --z Z0-Z1 --y Y0-Y1 --x X0-X1 --out DIR
        [--ink-origin Z,Y,X] [--edge 256] [--stride 192] [--half 2] [--face 0] [--mirror] [--stretch]

How (Interpretation; nothing here reads a published mesh):
  1. surface  in each crop of at most 2.5 mm (the prize's crop limit), kit.cropsurf's in-crop sheet surface: Hessian
              sheet probability, ridge voxels, sheets joined in sub-boxes, one height field per near-flat piece.
  2. slab     at every patch pixel the ink volume is sampled along the local normal at offsets face + t for t in
              [-half, +half] voxels (step 0.5), reduced by max: the thin slab around the sheet.
  3. stitch   inside one window only, patches that touch (points in the same or a neighboring 2-voxel cell, normals
              agreeing to 0.9, median radii within a third of a pitch, or 3 voxels) are joined into window sheets by
              union-find. Nothing joins across windows: the tiles are window-local charts, not a mesh.
  4. unwrap   each window sheet is laid flat around the scroll axis estimated from the patches' normals (the
              least-squares center of the normal lines in y, x; the axis is taken parallel to z, which the record
              checks by the normals' z share): rows are z, columns arc length at the sheet's median radius, at
              9.362 um per pixel. When the normals do not meet (a flat sheet, center farther than 50 crop edges) the
              sheet is laid on its own principal plane instead.
  5. write    one PNG per window sheet (ink 0..1 to 0..255, fixed scale; --stretch for a per-tile percentile stretch)
              and its validity mask, a contact sheet, and index.json with every tile's place in the scan (z range,
              axis center, radius, angle range), so a tile pixel maps back to scan voxels.
Orientation: tiles are seen from outside the axis with z down the rows; --mirror flips columns (the recto side and
the reading direction are not known inside a crop, so a person checks both).

`window` reads CT from an OME-Zarr level over HTTPS (zarr and fsspec) and first asks kit.ink3dreserve whether the
window touches the 3D Ink Detection Prize's reserved regions; it reads nothing unless the verdict is OK.

Every tile is model output (or synthetic truth, for `synth`), not a reading.
"""

import argparse
import json
import math
import sys
import time
import warnings
from pathlib import Path

SCHEMA = "rectoslab/1"
HALF = 2.0
STEP = 0.5
JOIN_CELL = 2.0          # voxels: patches whose points share a cell of this edge touch
JOIN_MIN = 8             # shared cells to join two patches
JOIN_AGREE = 0.9         # least |n_a . n_b| of joined patches' mean normals
JOIN_DR = 3.0            # voxels: most median-radius difference of joined patches when no pitch is given
FLAT_CENTER = 50.0       # crop edges: a farther axis center lays the sheet on its plane
NOTE = "Model output: a 3D ink prediction sampled on crop-local sheet surfaces. Not a reading."
SYNTH_NOTE = "Synthetic: the truth ink of a synthetic crop, sampled on crop-local sheet surfaces. No scan data."


class Refused(RuntimeError):
    """A CT read the reserved-region check did not clear."""


def say(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 1, 2. crop-local patches and their slab

def crop_patches(ct, voxel_um, p=None, surface="hessian"):
    """Sheet patches of one crop (kit.cropsurf.crop_patches): dicts zyx (h, w, 3), nrm (h, w, 3), ok (h, w) in crop
    voxels. Uses only `ct`."""
    from kit import cropsurf
    return cropsurf.crop_patches(ct, voxel_um, p, surface)


def slab_values(src, zyx, nrm, face=0.0, half=HALF, step=STEP):
    """Max of the ink source over zyx + (face + t) * nrm, t in [-half, half]; NaN where no sample has a value."""
    import numpy as np
    ts = np.arange(-half, half + 1e-9, step) if half > 0 else np.array([0.0])
    acc = np.full(zyx.shape[:-1], np.nan, np.float64)
    for t in ts:
        v = np.asarray(src.values(zyx + (face + t) * nrm), np.float64)
        if np.isinf(v).any():
            raise ValueError("the ink volume holds infinite values (NaN marks no prediction)")
        acc = np.fmax(acc, v)
    return acc.astype(np.float32)


def patch_samples(patches, origin, src, face=0.0, half=HALF, step=STEP):
    """Every patch's valid pixels as global points, normals and slab values: list of dicts pts (N, 3), nrm (N, 3),
    val (N,), mean normal n."""
    import numpy as np
    out = []
    o = np.asarray(origin, np.float64)
    for P in patches:
        ok = P["ok"]
        pts = P["zyx"][ok].astype(np.float64) + o
        nn = P["nrm"][ok].astype(np.float64)
        val = slab_values(src, pts, nn, face, half, step)
        n = nn.mean(0)
        out.append({"pts": pts, "nrm": nn, "val": val, "n": n / max(np.linalg.norm(n), 1e-9)})
    return out


# ---------------------------------------------------------------- 3, 4. stitch and unwrap inside a window

def axis_center(samples):
    """Least-squares (y, x) center of the patches' normal lines, the share of normal length in z, and a flag when the
    lines do not meet (near-parallel normals)."""
    import numpy as np
    A = np.zeros((2, 2))
    b = np.zeros(2)
    zs = []
    for s in samples:
        k = max(1, len(s["pts"]) // 200)
        P, N = s["pts"][::k, 1:], s["nrm"][::k, 1:]
        zs.append(np.abs(s["nrm"][::k, 0]))
        L = np.linalg.norm(N, axis=1, keepdims=True)
        N = N / np.maximum(L, 1e-9)
        for p_, n_ in zip(P, N):
            M = np.eye(2) - np.outer(n_, n_)
            A += M
            b += M @ p_
    zshare = float(np.concatenate(zs).mean()) if zs else 1.0
    w = np.linalg.eigvalsh(A) if A.any() else np.array([0.0, 0.0])
    if w[0] <= 1e-6 * max(w[1], 1e-12):
        return None, zshare
    return np.linalg.solve(A, b), zshare


def join(samples, pitch=None):
    """Union-find groups of touching patches (shared JOIN_CELL cells, agreeing normals, similar radius)."""
    import numpy as np
    parent = list(range(len(samples)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    cells = {}
    offs = np.array([(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)], np.int64)
    for i, s in enumerate(samples):
        own = np.unique(np.floor(s["pts"] / JOIN_CELL).astype(np.int64), axis=0)
        near = np.unique((own[:, None, :] + offs[None]).reshape(-1, 3), axis=0)   # touching: within one cell
        for c in map(tuple, near.tolist()):
            cells.setdefault(c, []).append(i)
    shared = {}
    for ids in cells.values():
        if len(ids) > 1:
            for a in ids:
                for b in ids:
                    if a < b:
                        shared[(a, b)] = shared.get((a, b), 0) + 1
    for (a, b), n in shared.items():
        if n < JOIN_MIN or abs(float(samples[a]["n"] @ samples[b]["n"])) < JOIN_AGREE:
            continue
        if "r" in samples[a] and abs(samples[a]["r"] - samples[b]["r"]) > (pitch / 3.0 if pitch else JOIN_DR):
            continue
        parent[find(a)] = find(b)
    groups = {}
    for i in range(len(samples)):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: -sum(len(samples[i]["pts"]) for i in g))


def unwrap(samples, group, center, px_vox, mirror=False):
    """One window sheet laid flat: (image float32 NaN where empty, record). Rows are z; columns arc length at the
    sheet's median radius (or the sheet's principal in-plane axis when there is no center)."""
    import numpy as np
    pts = np.concatenate([samples[i]["pts"] for i in group])
    val = np.concatenate([samples[i]["val"] for i in group])
    nrm = np.concatenate([samples[i]["nrm"] for i in group])
    rec = {"patches": len(group), "points": int(len(pts)), "z": [float(pts[:, 0].min()), float(pts[:, 0].max())]}
    if center is not None:
        dy, dx = pts[:, 1] - center[0], pts[:, 2] - center[1]
        r = np.hypot(dy, dx)
        th = np.arctan2(dx, dy)
        ref = float(np.angle(np.exp(1j * th).mean()))
        th = np.angle(np.exp(1j * (th - ref)))
        R = float(np.median(r))
        s = th * R
        rec.update(layout="cylinder", center_yx=[float(center[0]), float(center[1])], radius_vox=round(R, 2),
                   angle_rad=[round(float(th.min() + ref), 5), round(float(th.max() + ref), 5)], angle_ref=ref,
                   radius_spread_vox=round(float(np.percentile(r, 95) - np.percentile(r, 5)), 2))
        out_side = ((nrm[:, 1] * dy + nrm[:, 2] * dx) / np.maximum(r, 1e-9))
        rec["normal_outward_share"] = round(float((out_side > 0).mean()), 3)
    else:
        c = pts.mean(0)
        d = pts - c
        n = nrm.mean(0)
        n /= max(np.linalg.norm(n), 1e-9)
        zhat = np.array([1.0, 0, 0]) - n[0] * n
        zhat = zhat / max(np.linalg.norm(zhat), 1e-9) if np.linalg.norm(zhat) > 1e-6 else np.array([0, 1.0, 0])
        v = np.cross(n, zhat)
        s = d @ v
        rec.update(layout="plane", origin=c.tolist(), u=v.tolist(), normal=n.tolist())
    if mirror:
        s = -s
    row = np.floor((pts[:, 0] - pts[:, 0].min()) / px_vox).astype(np.int64)
    col = np.floor((s - s.min()) / px_vox).astype(np.int64)
    H, W = int(row.max()) + 1, int(col.max()) + 1
    acc = np.zeros((H, W))
    cnt = np.zeros((H, W))
    f = np.isfinite(val)
    np.add.at(acc, (row[f], col[f]), val[f])
    np.add.at(cnt, (row[f], col[f]), 1)
    img = np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan).astype(np.float32)
    rec.update(shape=[H, W], s_min_vox=float(s.min()), px_vox=px_vox, mirror=bool(mirror),
               filled=round(float((cnt > 0).mean()), 4))
    return img, rec


def fill_small(img, iters=2):
    """Fill NaN pixels from finite neighbors (at most `iters` passes; a 9.4 um canvas leaves pinholes between
    patch samples). Larger gaps stay empty."""
    import numpy as np
    a = img.copy()
    for _ in range(iters):
        nan = ~np.isfinite(a)
        if not nan.any():
            break
        p = np.pad(a, 1, constant_values=np.nan)
        stack = np.stack([p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3)])
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            m = np.nanmean(np.where(np.isfinite(stack), stack, np.nan), axis=0)
        a = np.where(nan & np.isfinite(m), m, a)
    return a


# ---------------------------------------------------------------- 5. write

def to_png(img, path, stretch=None):
    import numpy as np
    from PIL import Image
    a = np.where(np.isfinite(img), img, 0.0)
    if stretch:
        f = img[np.isfinite(img)]
        lo, hi = (np.percentile(f, stretch[0]), np.percentile(f, stretch[1])) if f.size else (0, 1)
        a = (a - lo) / max(hi - lo, 1e-9)
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(path)


def contact_sheet(imgs, path, gap=8, max_side=4096):
    import numpy as np
    from PIL import Image
    if not imgs:
        return None
    H = max(i.shape[0] for i in imgs)
    W = sum(i.shape[1] for i in imgs) + gap * (len(imgs) - 1)
    canvas = np.full((H, W), 40, np.uint8)
    x = 0
    for i in imgs:
        a = np.where(np.isfinite(i), np.clip(i, 0, 1) * 255, 40).astype(np.uint8)
        canvas[:a.shape[0], x:x + a.shape[1]] = a
        x += a.shape[1] + gap
    im = Image.fromarray(canvas)
    if max(im.size) > max_side:
        k = max_side / max(im.size)
        im = im.resize((max(1, int(im.size[0] * k)), max(1, int(im.size[1] * k))))
    im.save(path)
    return list(im.size)


def render_window(samples, out, voxel_um, canvas_um=9.362, mirror=False, min_points=400, stretch=None, pitch=None,
                  crop_edge=256, meta=None, note=NOTE):
    """Stitch, unwrap and write one window's tiles; returns the index record."""
    import numpy as np
    from PIL import Image
    out = Path(out)
    (out / "tiles").mkdir(parents=True, exist_ok=True)
    for old in (out / "tiles").glob("sheet*.png"):      # a rerun leaves no tile of an earlier run behind
        old.unlink()
    center, zshare = axis_center(samples)
    if center is not None:
        mid = np.concatenate([s["pts"][:, 1:] for s in samples]).mean(0)
        if np.linalg.norm(center - mid) > FLAT_CENTER * crop_edge:
            center = None
        else:
            for s in samples:
                s["r"] = float(np.median(np.hypot(s["pts"][:, 1] - center[0], s["pts"][:, 2] - center[1])))
    groups = join(samples, pitch)
    px_vox = canvas_um / float(voxel_um)
    tiles, imgs = [], []
    for k, g in enumerate(groups):
        if sum(len(samples[i]["pts"]) for i in g) < min_points:
            continue
        img, rec = unwrap(samples, g, center, px_vox, mirror)
        img = fill_small(img)
        name = f"sheet{k:03d}"
        to_png(img, out / "tiles" / f"{name}.png", stretch)
        Image.fromarray(np.isfinite(img).astype(np.uint8) * 255).save(out / "tiles" / f"{name}.valid.png")
        f = img[np.isfinite(img)]
        rec.update(tile=f"tiles/{name}.png", group=[int(i) for i in g], mean=round(float(f.mean()), 4) if f.size else None,
                   finite=bool(np.isfinite(f).all()))
        tiles.append(rec)
        imgs.append(img)
    sheet = contact_sheet(imgs, out / "contact.png")
    idx = {"schema": SCHEMA, "note": note, "voxel_um": voxel_um, "canvas_um": canvas_um, "px_vox": px_vox,
           "axis": {"center_yx": None if center is None else [float(center[0]), float(center[1])],
                    "normal_z_share": round(zshare, 3),
                    "check": "the axis is taken parallel to z; a normal z share above 0.3 says it is not"},
           "patches": len(samples), "sheets": len(tiles), "tiles": tiles, "contact": "contact.png",
           "contact_size": sheet, **(meta or {})}
    (out / "index.json").write_text(json.dumps(idx, indent=1))
    return idx


# ---------------------------------------------------------------- sources

def _scale_of(dtype):
    import numpy as np
    return float(np.iinfo(dtype).max) if np.issubdtype(dtype, np.integer) else 1.0


class ArraySource:
    """A dense ink volume (numpy array, zarr array or anything sliceable with .shape and .dtype) whose voxel [0, 0, 0]
    sits at `origin` in the CT's voxels. Nearest-voxel reads; integer types scaled to 0..1 by their dtype's max;
    NaN outside the array. Each call reads one bounding block."""

    def __init__(self, arr, origin=(0, 0, 0)):
        self.arr = arr
        self.origin = tuple(float(v) for v in origin)
        self.shape = tuple(int(v) for v in arr.shape[-3:])
        self.scale = _scale_of(arr.dtype)

    def values(self, zyx):
        import numpy as np
        zyx = np.asarray(zyx, np.float64)
        out = np.full(zyx.shape[:-1], np.nan, np.float32)
        q = np.rint(zyx - np.asarray(self.origin))
        ok = np.isfinite(q).all(-1)
        qi = np.where(ok[..., None], q, -1).astype(np.int64)
        ok &= ((qi >= 0) & (qi < np.asarray(self.shape))).all(-1)
        if not ok.any():
            return out
        pts = qi[ok]
        lo, hi = pts.min(0), pts.max(0) + 1
        block = np.asarray(self.arr[tuple(slice(int(a), int(b)) for a, b in zip(lo, hi))])
        rel = pts - lo
        out[ok] = block[rel[:, 0], rel[:, 1], rel[:, 2]].astype(np.float32) / self.scale
        return out


NpySource = ArraySource


def unit_range(a, lo_pct=1.0, hi_pct=99.5):
    """A float volume mapped to 0..1 by two percentiles of its finite values (for a model that writes logits or
    contrasts); NaN stays NaN."""
    import numpy as np
    a = np.asarray(a, np.float32)
    f = a[np.isfinite(a)]
    if not f.size:
        return a
    lo, hi = np.percentile(f, lo_pct), np.percentile(f, hi_pct)
    return np.clip((a - lo) / max(float(hi - lo), 1e-9), 0, 1).astype(np.float32)


def slab_views(ct, voxel_um, inks, out, origin=(0, 0, 0), p=None, surface="hessian", face=0.0, half=HALF,
               mirror=False, pitch=None, stretch=None, notes=None):
    """One crop's surface found once, every ink volume in `inks` ({name: array on the CT grid}) laid flat on it:
    OUT/NAME/ for each, as render_window writes. Returns {name: index}."""
    P = crop_patches(ct, voxel_um, p, surface)
    res = {}
    for name, ink in inks.items():
        samples = patch_samples(P, origin, ArraySource(ink, origin), face, half)
        res[name] = render_window(samples, Path(out) / name, voxel_um, mirror=mirror, pitch=pitch,
                                  crop_edge=max(ct.shape), stretch=stretch,
                                  note=(notes or {}).get(name, NOTE))
    return res


# ---------------------------------------------------------------- a window of crops from a URL

def open_level(url):
    """An OME-Zarr level array at `url` (a level folder such as .../volume.zarr/2), read lazily."""
    try:
        import zarr
    except ImportError as exc:
        raise RuntimeError("reading a CT URL needs zarr (and fsspec with aiohttp for HTTPS)") from exc
    a = zarr.open(url, mode="r")
    if not hasattr(a, "shape"):
        raise RuntimeError(f"{url} is a group, not one level: add the level, for example /0 or /2")
    return a


def cleared(url, box, check=None):
    """kit.ink3dreserve's verdict on reading `box` ((z0, z1), (y0, y1), (x0, x1), the level's voxels) of `url`;
    Refused unless the verdict is OK (MARGIN and UNKNOWN are refused too)."""
    if check is None:
        from kit import ink3dreserve
        check = ink3dreserve.check
    v = check(url, tuple(tuple(int(x) for x in b) for b in box))
    if v.get("verdict") != "OK":
        raise Refused(f"{v.get('verdict')}: {v.get('reason')}")
    return v


def window_samples(read_box, src, box, voxel_um, edge=256, stride=192, p=None, surface="hessian", face=0.0,
                   half=HALF, log=None):
    """Every crop of a box: surface patches (CT only) and their slab values from the ink source."""
    from kit import cropsurf
    samples, recs = [], []
    for z in cropsurf.starts(box[0][0], box[0][1], edge, stride):
        for y in cropsurf.starts(box[1][0], box[1][1], edge, stride):
            for x in cropsurf.starts(box[2][0], box[2][1], edge, stride):
                t0 = time.time()
                ct = read_box((z, y, x), edge)
                P = crop_patches(ct, voxel_um, p, surface)
                samples += patch_samples(P, (z, y, x), src, face, half)
                recs.append({"origin": [z, y, x], "patches": len(P), "seconds": round(time.time() - t0, 1)})
                if log:
                    log(f"crop {(z, y, x)}: {len(P)} patches, {recs[-1]['seconds']} s")
    return samples, recs


def run_window(url, ink, box, voxel_um, out, ink_origin=(0, 0, 0), edge=256, stride=192, p=None, surface="hessian",
               face=0.0, half=HALF, mirror=False, stretch=None, check=None, opener=None, log=None):
    """The `window` command as a call: the reserved-region check on the whole box first, then crops read from the
    level array at `url` and the ink array `ink` (its voxel 0 at `ink_origin`). Returns the index."""
    import numpy as np
    for lo, hi in box:
        if hi - lo < edge:
            raise ValueError(f"window side {hi - lo} is smaller than the crop edge {edge}")
    v = cleared(url, box, check)
    arr = (opener or open_level)(url)

    def read_box(o, e):
        a = np.asarray(arr[o[0]:o[0] + e, o[1]:o[1] + e, o[2]:o[2] + e])
        if a.dtype != np.uint8:
            a = (a.astype(np.float32) / (_scale_of(a.dtype) / 255.0)).astype(np.uint8)
        return a
    t0 = time.time()
    samples, recs = window_samples(read_box, ArraySource(ink, ink_origin), box, voxel_um, edge, stride, p, surface,
                                   face, half, log)
    return render_window(samples, out, voxel_um, mirror=mirror, crop_edge=edge, stretch=stretch,
                         meta={"ct_url": url, "box": [list(b) for b in box], "reserve_check": v.get("verdict"),
                               "crops": recs, "seconds": round(time.time() - t0, 1)})


# ---------------------------------------------------------------- CLI

def _rng(s):
    a, b = s.split("-")
    return int(a), int(b)


def _triple(s):
    return tuple(int(v) for v in s.split(",")) if s else (0, 0, 0)


def _params(a):
    from kit import cropsurf
    return cropsurf.Params(**{k: v for k, v in (("box", a.box), ("thr", a.thr)) if v is not None})


def _load(path):
    import numpy as np
    s = str(path)
    if s.endswith(".npy"):
        return np.load(s, mmap_mode="r")
    if s.endswith(".npz"):
        z = np.load(s)
        return z["ink"] if "ink" in z else z[list(z.keys())[0]]
    import zarr
    a = zarr.open(s, mode="r")
    return a if hasattr(a, "shape") else a["0"]


def cmd_synth(a):
    import numpy as np
    from kit import cropsurf
    ct, truth, _ev, _radial, pitch = cropsurf.synth(a.edge, a.seed)
    t0 = time.time()
    P = crop_patches(ct, 8.64, _params(a), a.surface)
    samples = patch_samples(P, (0, 0, 0), ArraySource(truth.astype(np.float32)), a.face, a.half)
    idx = render_window(samples, a.out, 8.64, mirror=a.mirror, pitch=pitch, crop_edge=a.edge, note=SYNTH_NOTE,
                        meta={"source": "cropsurf.synth", "edge": a.edge, "seed": a.seed,
                              "seconds": round(time.time() - t0, 1)})
    print(json.dumps({k: idx[k] for k in ("patches", "sheets", "axis")}))
    return 0


def cmd_crop(a):
    import numpy as np
    ct = np.asarray(_load(a.ct))
    ink = np.asarray(_load(a.ink))
    if ink.dtype.kind == "f" and np.isinf(ink).any():
        raise ValueError("the ink volume holds infinite values (NaN marks no prediction)")
    origin = _triple(a.origin)
    P = crop_patches(ct, a.voxel_um, _params(a), a.surface)
    samples = patch_samples(P, origin, ArraySource(ink, origin), a.face, a.half)
    idx = render_window(samples, a.out, a.voxel_um, mirror=a.mirror, crop_edge=max(ct.shape),
                        stretch=(1, 99.5) if a.stretch else None,
                        meta={"ct": a.ct, "ink": a.ink, "origin": list(origin)})
    print(json.dumps({k: idx[k] for k in ("patches", "sheets")}))
    return 0


def cmd_window(a):
    box = (_rng(a.z), _rng(a.y), _rng(a.x))
    idx = run_window(a.ct_url, _load(a.ink), box, a.voxel_um, a.out, _triple(a.ink_origin), a.edge, a.stride,
                     _params(a), a.surface, a.face, a.half, a.mirror, (1, 99.5) if a.stretch else None, log=say)
    print(json.dumps({k: idx[k] for k in ("patches", "sheets", "axis")}))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.rectoslab", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(s):
        s.add_argument("--out", required=True, help="output folder (overwritten)")
        s.add_argument("--half", type=float, default=HALF, help="slab half thickness, voxels")
        s.add_argument("--face", type=float, default=0.0, help="slab center offset along the normal, voxels")
        s.add_argument("--mirror", action="store_true", help="flip tile columns")
        s.add_argument("--box", type=int, help="cropsurf sheet sub-box edge (default 64)")
        s.add_argument("--thr", type=float, help="cropsurf sheet probability threshold (default 0.45)")
        s.add_argument("--surface", default="hessian", help="a name in kit.cropsurf.SURFACES")
    s = sub.add_parser("synth", help="synthetic crop (cropsurf.synth): its truth ink as the volume")
    common(s)
    s.add_argument("--edge", type=int, default=128)
    s.add_argument("--seed", type=int, default=0)
    c = sub.add_parser("crop", help="one local CT crop and an ink volume on the same grid")
    common(c)
    c.add_argument("--ct", required=True, help="CT crop (.npy, .npz or zarr)")
    c.add_argument("--ink", required=True, help="ink volume (.npy, .npz with key ink, or zarr)")
    c.add_argument("--voxel-um", type=float, required=True)
    c.add_argument("--origin", help="Z,Y,X of the crops' voxel 0 (recorded in the index)")
    c.add_argument("--stretch", action="store_true", help="per-tile 1 to 99.5 percentile stretch")
    w = sub.add_parser("window", help="a window of an OME-Zarr level by URL, after the reserved-region check")
    common(w)
    w.add_argument("--ct-url", required=True, help="one OME-Zarr level, for example .../volume.zarr/2")
    w.add_argument("--ink", required=True, help="ink volume on the same level's grid (.npy, .npz or zarr)")
    w.add_argument("--ink-origin", help="Z,Y,X of the ink volume's voxel 0 in the level (default 0,0,0)")
    w.add_argument("--voxel-um", type=float, required=True)
    w.add_argument("--z", required=True)
    w.add_argument("--y", required=True)
    w.add_argument("--x", required=True)
    w.add_argument("--edge", type=int, default=256)
    w.add_argument("--stride", type=int, default=192)
    w.add_argument("--stretch", action="store_true", help="per-tile 1 to 99.5 percentile stretch")
    a = ap.parse_args(argv)
    try:
        return {"synth": cmd_synth, "crop": cmd_crop, "window": cmd_window}[a.cmd](a)
    except (Refused, ValueError, OSError, RuntimeError) as exc:
        say(f"rectoslab: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
