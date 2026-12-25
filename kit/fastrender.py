"""Resample CT along a traced surface into layers, on the CPU: the plain way and a faster one with the same bytes.

Both take a tile of surface points and normals and a box of CT, and read the CT at point + t * normal for every layer
offset t, with scipy's trilinear map_coordinates. `render_plain` is the textbook loop: for each layer it converts the
whole uint8 box to float32 and samples it. A 65-layer tile therefore copies its box 65 times. `render` hands scipy the
uint8 box as it is and samples the layers on several threads. scipy turns every voxel it reads into a double either
way, and a uint8 value is exact in both types, so the output is the same, byte for byte; tests/test_gpurender.py and
`python3 -m kit.gpurender check` compare them.

Points and normals are x, y, z in voxels; arrays, chunks and origins are z, y, x. The output is CT resampled onto a
surface; a map made from it is model output, not a reading. numpy and scipy. kit/gpurender.py is the same render on a
GPU.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor


class RenderError(ValueError):
    """An input this render cannot use."""


def _np():
    import numpy as np
    return np


def offsets(layers, step=1.0):
    """Layer offsets along the normal in voxels, centered on the surface: (k - (layers - 1) / 2) * step."""
    np = _np()
    if int(layers) < 1 or not 0 < float(step) < float("inf"):
        raise RenderError(f"{layers} layers with step {step}: use 1 or more layers and a step above 0")
    return (np.arange(int(layers), dtype=np.float64) - (int(layers) - 1) / 2.0) * float(step)


def surface(points, normals, ok, offs):
    """(points[ok], normals[ok], ok, offsets) as float64 and bool, checked: (h, w, 3) x, y, z, every value used
    finite."""
    np = _np()
    okm = np.asarray(ok, bool)
    pts, nrm = np.asarray(points, np.float64), np.asarray(normals, np.float64)
    t = np.asarray(offs, np.float64).reshape(-1)
    if okm.ndim != 2 or pts.shape != okm.shape + (3,) or nrm.shape != pts.shape:
        raise RenderError(f"points {pts.shape}, normals {nrm.shape} and ok {okm.shape} must be (h, w, 3), (h, w, 3) "
                          "and (h, w)")
    pts, nrm = pts[okm], nrm[okm]
    if not (np.isfinite(pts).all() and np.isfinite(nrm).all() and np.isfinite(t).all()):
        raise RenderError("a point, normal or offset is NaN or infinite where ok is true: leave that pixel out of ok")
    return pts, nrm, okm, t


def chunk_array(chunks, c, cs):
    """chunks[c] as a (cs, cs, cs) uint8 array, or None for a chunk stored nowhere (its value is None)."""
    np = _np()
    if c not in chunks:
        raise RenderError(f"chunk {c} was not given: read it, or set it to None if the volume does not store it")
    v = chunks[c]
    if v is None:
        return None
    v = np.asarray(v)
    if v.dtype != np.uint8 or v.shape != (cs, cs, cs):
        raise RenderError(f"chunk {c} is {v.dtype} {v.shape}, not uint8 {(cs, cs, cs)}: cut off, or another type")
    return v


def chunks_for(points, normals, ok, offs, shape_zyx, cs=128, flip=False):
    """The chunks (cz, cy, cx) this tile reads from a volume of shape_zyx voxels, sorted; [] when ok is all false.

    A sample moves in a straight line from the first to the last offset, so the two ends bound it on each axis;
    trilinear interpolation also reads the next voxel. Chunks outside the volume are left out. flip must be the
    render's own: with offsets that are not symmetric about 0 a flipped render reads other chunks."""
    np = _np()
    pts, nrm, okm, t = surface(points, normals, ok, offs)
    nrm = -nrm if flip else nrm
    if not len(pts) or not len(t):
        return []
    ends = [pts + v * nrm for v in (t.min(), t.max())]
    lo = np.floor(np.minimum(*ends))[:, ::-1] // cs                      # x, y, z to z, y, x
    hi = (np.floor(np.maximum(*ends))[:, ::-1] + 1) // cs
    last = np.array([-(-int(s) // cs) for s in shape_zyx], np.float64) - 1
    keep = ((hi >= 0) & (lo <= last)).all(1)
    if not keep.any():
        return []
    lo, hi = np.clip(lo[keep], 0, last).astype(np.int64), np.clip(hi[keep], 0, last).astype(np.int64)
    g0 = lo.min(0)
    grid = np.zeros(tuple(hi.max(0) - g0 + 1), bool)
    for a, b in np.unique(np.concatenate([lo - g0, hi - g0], 1), axis=0).reshape(-1, 2, 3):
        grid[a[0]:b[0] + 1, a[1]:b[1] + 1, a[2]:b[2] + 1] = True
    return [tuple(int(v) for v in idx + g0) for idx in np.argwhere(grid)]


def dense_box(chunks, chunk_list, cs=128):
    """(box uint8, origin z, y, x) over the bounding box of chunk_list: each chunk at its place, 0 where a chunk is
    None or not in the list."""
    np = _np()
    idx = np.array([tuple(c) for c in chunk_list], np.int64).reshape(-1, 3)
    if not len(idx):
        raise RenderError("no chunks were given")
    lo, hi = idx.min(0), idx.max(0) + 1
    box = np.zeros(tuple((hi - lo) * cs), np.uint8)
    for c in idx:
        v = chunk_array(chunks, tuple(int(a) for a in c), cs)
        if v is not None:
            s = (c - lo) * cs
            box[s[0]:s[0] + cs, s[1]:s[1] + cs, s[2]:s[2] + cs] = v
    return box, lo * cs


def _box(region):
    np = _np()
    a = np.asarray(region)
    if a.dtype != np.uint8 or a.ndim != 3 or 0 in a.shape:
        raise RenderError(f"the CT box is {a.dtype} {a.shape}; it must be a uint8 array of z, y, x")
    return a


def _coords(p, n, t, o):
    q = p + t * n
    return _np().stack([q[:, 2] - o[0], q[:, 1] - o[1], q[:, 0] - o[2]])


def render_plain(region, origin, points, normals, ok, offs, flip=False):
    """(layers, h, w) uint8, the reference: for each offset t, region sampled at point + t * normal. region is a uint8
    box whose first voxel is origin (z, y, x); a sample outside it is 0, as is a pixel where ok is false. flip turns
    the normals around: layer t is then sampled at point - t * normal. That is the same layers in reverse order only
    when the offsets are symmetric about 0, as those of offsets() are."""
    np = _np()
    from scipy import ndimage
    box = _box(region)
    p, n, okm, offs = surface(points, normals, ok, offs)
    n = -n if flip else n
    o = np.asarray(origin, np.float64)
    out = np.zeros((len(offs),) + okm.shape, np.uint8)
    for i, t in enumerate(offs):
        v = ndimage.map_coordinates(box.astype(np.float32), _coords(p, n, t, o), order=1, mode="constant", cval=0.0)
        out[i][okm] = np.clip(np.rint(v), 0, 255).astype(np.uint8)
    return out


def default_threads(layers):
    """The CPUs this process may run on, at most one per layer."""
    try:
        n = len(os.sched_getaffinity(0))
    except AttributeError:                               # macOS and Windows
        n = os.cpu_count() or 1
    return max(1, min(int(layers), n))


def render(region, origin, points, normals, ok, offs, flip=False, threads=None):
    """render_plain's output, byte for byte, without the copies and on `threads` threads (None: default_threads)."""
    np = _np()
    from scipy import ndimage
    box = _box(region)
    p, n, okm, offs = surface(points, normals, ok, offs)
    n = -n if flip else n
    o = np.asarray(origin, np.float64)
    out = np.zeros((len(offs),) + okm.shape, np.uint8)

    def layer(i):
        v = ndimage.map_coordinates(box, _coords(p, n, offs[i], o), output=np.float32, order=1, mode="constant",
                                    cval=0.0)
        out[i][okm] = np.clip(np.rint(v), 0, 255).astype(np.uint8)

    with ThreadPoolExecutor(default_threads(len(offs) or 1) if threads is None else max(1, int(threads))) as ex:
        list(ex.map(layer, range(len(offs))))
    return out


def made_up_tile(height=256, width=512, layers=65, cs=128, seed=0):
    """(chunks, chunk_list, points, normals, ok, offs) of a curved made-up sheet in a made-up volume, for the check and
    the tests: smooth waves plus noise, about one chunk in eight not stored, 8 % of the pixels not rendered."""
    np = _np()
    rng = np.random.default_rng(seed)
    r, c = np.mgrid[0:height, 0:width].astype(np.float64)
    a = 2 * np.pi * c / 170.0
    pts = np.stack([20.0 + 0.9 * c + rng.normal(0, 0.2, c.shape), 20.0 + 1.1 * r + 0.1 * c,
                    40.0 + layers * 0.6 + 20.0 * np.sin(a) + 0.1 * r], -1)
    nrm = np.stack([-0.8 * np.cos(a), np.full_like(c, -0.1), np.ones_like(c)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    ok = rng.random(c.shape) > 0.08
    offs = offsets(layers, 1.1)
    shape = tuple(int(v) + 2 * cs for v in pts.reshape(-1, 3).max(0)[::-1] + layers)
    where = chunks_for(pts, nrm, ok, offs, shape, cs)
    chunks = {}
    for i, k in enumerate(where):
        if i % 8 == 5:
            chunks[k] = None
            continue
        z, y, x = (np.arange(cs, dtype=np.float32) + v * cs for v in k)
        v = 120 + 50 * np.sin(z / 4)[:, None, None] + 30 * np.cos((x[None, :] + y[:, None]) / 9)[None]
        chunks[k] = np.clip(v + 8 * rng.standard_normal((cs,) * 3, dtype=np.float32), 0, 255).astype(np.uint8)
    return chunks, where, pts, nrm, ok, offs
