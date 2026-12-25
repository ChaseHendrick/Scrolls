"""Resample CT along a traced surface into layers on a GPU (or any torch device), from the CT chunks.

The output is meant to be that of kit.fastrender.render on the same tile. That function samples a dense box of CT with
scipy. Here the chunks a tile reads go to the device once, as uint8, into a pool of slots (`ChunkPool`; slot 0 is all
zero and stands for a chunk that is not stored). For each sample the eight neighbors are found through a small table
from chunk to slot, so no dense box is built. A chunk two tiles share is uploaded once while it stays in the pool.

The arithmetic follows scipy's order-1 "constant" mode: coordinates (point + t * normal) - origin in float64, origin
the corner of the chunks' bounding box; a sample below 0 or above the box's last voxel on any axis is 0; per axis
w0 = 1 - (c - floor(c)) and w1 = 1 - w0; the eight corners in C order, each value times w_z, then w_y, then w_x, summed
in float64; the sum as float32, rounded half to even, clipped to 0 to 255. With precision="float64" the tests find no
differing voxel on the CPU device. precision="float32" (the default on Apple's mps, which has no float64) is another
arithmetic and differs in a few voxels.

`parity` judges a render against a reference with a fixed bar: at least 99.9 % of the voxels the same (BAR_IDENTICAL)
and none more than 1 gray level apart (BAR_MAX_ABS). `python3 -m kit.gpurender check` applies it to a made-up tile on
your device and times the CPU and torch renders. numpy, scipy (for the check) and torch.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import fastrender
from .fastrender import RenderError

BAR_IDENTICAL = 0.999
BAR_MAX_ABS = 1
BATCH = 1 << 21          # samples (layers x pixels) per gather batch; about 0.5 GB of float64 temporaries
MAX_CHUNKS = 1024        # chunk slots kept before unused ones are reused (2 GiB at 128^3)


def _np():
    import numpy as np
    return np


def _torch():
    try:
        import torch
    except ImportError:
        raise RenderError("kit.gpurender needs torch: python3 -m pip install torch") from None
    return torch


def pick_device(device="auto"):
    """A torch device name. "auto" is cuda when there is one, else cpu; mps only when asked, since it has no float64."""
    if device in (None, "", "auto"):
        return "cuda" if _torch().cuda.is_available() else "cpu"
    return str(device)


def default_precision(device):
    """"float32" on mps, "float64" elsewhere."""
    return "float32" if str(device).startswith("mps") else "float64"


class ChunkPool:
    """The CT chunks of one volume on the device: a (slots, cs, cs, cs) uint8 tensor, slot 0 all zero, and a map from
    chunk (cz, cy, cx) to slot. Chunks are known by their index alone, so keep one pool per volume and level. When the
    pool holds max_chunks, slots of chunks the present tile does not read are reused; it grows past max_chunks only for
    a tile that needs more by itself."""

    def __init__(self, cs=128, device="cpu", max_chunks=MAX_CHUNKS):
        torch = _torch()
        self.cs, self.device, self.max_chunks = int(cs), pick_device(device), int(max_chunks)
        self.data = torch.zeros((1, self.cs, self.cs, self.cs), dtype=torch.uint8, device=self.device)
        self.slot, self.free = {}, []
        self.uploaded = self.reused = 0

    def _grow(self, n):
        torch = _torch()
        old = self.data.shape[0]
        new = torch.zeros((old + n, self.cs, self.cs, self.cs), dtype=torch.uint8, device=self.device)
        new[:old] = self.data
        self.data = new
        self.free.extend(range(old + n - 1, old - 1, -1))

    def slots(self, chunks, chunk_list):
        """The slot of each chunk in chunk_list, uploading what is not there yet; 0 for a chunk that is None."""
        np, torch = _np(), _torch()
        keys = [tuple(int(a) for a in c) for c in chunk_list]
        new = {c: fastrender.chunk_array(chunks, c, self.cs) for c in dict.fromkeys(keys) if c not in self.slot}
        need = [c for c, v in new.items() if v is not None]
        self.reused += len(set(keys)) - len(new)
        if len(need) > len(self.free) and len(self.slot) + len(need) > self.max_chunks:
            keep = set(keys)
            for c in [c for c in self.slot if c not in keep]:
                self.free.append(self.slot.pop(c))
        short = len(need) - len(self.free)
        if short > 0:
            room = self.max_chunks - len(self.slot) - len(self.free)
            self._grow(max(short, min(room, 2 * short, 256)))
        for c in need:
            s = self.free.pop()
            self.data[s] = torch.from_numpy(np.require(new[c], np.uint8, ["C", "W"])).to(self.device)
            self.slot[c] = s
            self.uploaded += 1
        return [self.slot.get(c, 0) for c in keys]


def render_chunks(chunks, chunk_list, points, normals, ok, offs, flip=False, cs=128, device="auto", pool=None,
                  precision=None, batch=BATCH):
    """(layers, h, w) uint8: kit.fastrender.render on kit.fastrender.dense_box(chunks, chunk_list, cs), without the
    box. chunks: {(cz, cy, cx): cs^3 uint8 array, or None for a chunk the volume does not store}; chunk_list: the
    tile's chunks (kit.fastrender.chunks_for with the same flip); pool: a ChunkPool kept across the tiles of one volume;
    precision: "float64" or "float32" (None: default_precision); batch: samples at a time."""
    np, torch = _np(), _torch()
    device = pool.device if pool is not None and device in (None, "", "auto") else pick_device(device)
    precision = precision or default_precision(device)
    if precision not in ("float64", "float32"):
        raise RenderError(f"precision {precision!r} is not float64 or float32")
    fdt = torch.float64 if precision == "float64" else torch.float32
    cs = int(cs)
    if pool is None:
        pool = ChunkPool(cs, device)
    elif pool.cs != cs or pool.device != device:
        raise RenderError(f"the pool holds {pool.cs}^3 chunks on {pool.device}, not {cs}^3 on {device}")
    pts, nrm, okm, t_np = fastrender.surface(points, normals, ok, offs)
    nrm = -nrm if flip else nrm
    n_layers, n_px = len(t_np), len(pts)
    out = np.zeros((n_layers,) + okm.shape, np.uint8)
    if not n_px or not n_layers:
        return out
    idx = np.array([tuple(c) for c in chunk_list], np.int64).reshape(-1, 3)
    if not len(idx):
        raise RenderError("no chunks were given")
    lo = idx.min(0)
    gshape = idx.max(0) + 1 - lo
    slots = pool.slots(chunks, chunk_list)
    gy, gx = int(gshape[1] * gshape[2]), int(gshape[2])
    grid = torch.zeros(int(np.prod(gshape)), dtype=torch.int64, device=device)
    flat = (idx - lo) @ np.array([gy, gx, 1], np.int64)
    grid[torch.from_numpy(flat).to(device)] = torch.tensor(slots, dtype=torch.int64, device=device)
    origin = lo.astype(np.float64) * cs
    size = gshape * cs                                      # box voxels per axis (z, y, x)
    if precision == "float64":
        p = torch.from_numpy(np.ascontiguousarray(pts)).to(device)
        o = torch.tensor(origin[::-1].copy(), dtype=fdt, device=device)                          # x, y, z
    else:                                                   # subtract the origin first, while there is float64
        p = torch.from_numpy(np.ascontiguousarray(pts - origin[::-1]).astype(np.float32)).to(device)
        o = None
    n = torch.from_numpy(np.ascontiguousarray(nrm).astype(precision)).to(device)
    t_all = torch.from_numpy(t_np.astype(precision)).to(device)
    cs2, cs3 = cs * cs, cs * cs * cs
    vox = pool.data.view(-1)
    res = torch.empty((n_layers, n_px), dtype=torch.uint8, device=device)
    per = max(1, int(batch) // n_px)
    for l0 in range(0, n_layers, per):
        l1 = min(n_layers, l0 + per)
        q = p.unsqueeze(0) + t_all[l0:l1, None, None] * n.unsqueeze(0)         # (layers, pixels, 3) x, y, z
        if o is not None:
            q = q - o
        inside, axes = None, []
        for ax, k in ((2, 0), (1, 1), (0, 2)):                                  # z, y, x
            c = q[..., ax]
            m = (c >= 0) & (c <= float(size[k] - 1))
            inside = m if inside is None else inside & m
            f = torch.floor(c)
            w0 = 1.0 - (c - f)
            w1 = 1.0 - w0
            i0 = f.clamp(0, int(size[k]) - 1).to(torch.int64)
            i1 = (i0 + 1).clamp(max=int(size[k]) - 1)
            axes.append(((i0 // cs, i0 % cs, w0), (i1 // cs, i1 % cs, w1)))
        del q
        acc = None
        for cz, vz, wz in axes[0]:
            for cy, vy, wy in axes[1]:
                for cx, vx, wx in axes[2]:
                    v = vox[grid[cz * gy + cy * gx + cx] * cs3 + vz * cs2 + vy * cs + vx].to(fdt)
                    v = v * wz
                    v = v * wy
                    v = v * wx
                    acc = v if acc is None else acc + v
        r = torch.round(acc.to(torch.float32)).clamp(0, 255)
        res[l0:l1] = torch.where(inside, r, torch.zeros_like(r)).to(torch.uint8)
    out[:, okm] = res.cpu().numpy()
    return out


def parity(ref, new, bar_identical=BAR_IDENTICAL, bar_max_abs=BAR_MAX_ABS):
    """How far a render is from the reference: voxels, how many are not zero in the reference, how many differ, the
    largest difference, the bar and pass. Another shape, or a reference that is all zero, is no pass."""
    np = _np()
    a, b = np.asarray(ref), np.asarray(new)
    rec = {"voxels": int(a.size), "not_zero": int(np.count_nonzero(a)), "differ": None, "identical_frac": None,
           "max_abs": None, "bar": {"identical_min": bar_identical, "max_abs": bar_max_abs}, "pass": False}
    if a.shape != b.shape or a.dtype != np.uint8 or b.dtype != np.uint8 or not a.size:
        return rec
    d = np.maximum(a, b) - np.minimum(a, b)
    differ, mx = int(np.count_nonzero(d)), int(d.max())
    frac = (a.size - differ) / a.size
    rec.update({"differ": differ, "identical_frac": frac, "max_abs": mx,
                "pass": bool(rec["not_zero"] and frac >= bar_identical and mx <= bar_max_abs)})
    return rec


def check(device="auto", precision=None, height=256, width=512, layers=65, threads=None, batch=BATCH, repeats=3):
    """The record of `python3 -m kit.gpurender check`: one made-up tile rendered by fastrender.render_plain, by
    fastrender.render (which must give the same bytes) and, unless device is "none", by render_chunks (which must pass
    the bar); then `repeats` timed runs of each, in alternating order, none when a render did not pass. The box is
    built inside the timed CPU runs and the chunks are uploaded inside the timed torch runs."""
    chunks, where, pts, nrm, ok, offs = fastrender.made_up_tile(int(height), int(width), int(layers))
    tile = (pts, nrm, ok, offs)

    def boxed(f, **kw):
        box, origin = fastrender.dense_box(chunks, where)
        return f(box, origin, *tile, **kw)

    runs = {"render_plain": lambda: boxed(fastrender.render_plain),
            "render": lambda: boxed(fastrender.render, threads=threads)}
    if device != "none":
        device = pick_device(device)
        precision = precision or default_precision(device)
        runs["render_chunks"] = lambda: render_chunks(chunks, where, *tile, device=device, precision=precision,
                                                      batch=batch)
    ref = runs["render_plain"]()
    out = {"render_plain": {"reference": True, "seconds": None}}
    for name in list(runs)[1:]:
        bar = (1.0, 0) if name == "render" else (BAR_IDENTICAL, BAR_MAX_ABS)
        out[name] = {**parity(ref, runs[name](), *bar), "seconds": None}
    good = all(r["pass"] for name, r in out.items() if name != "render_plain")
    for r in range(max(0, int(repeats)) if good else 0):
        for name in list(runs) if r % 2 == 0 else list(runs)[::-1]:
            t0 = time.perf_counter()
            runs[name]()
            out[name]["seconds"] = (out[name]["seconds"] or []) + [round(time.perf_counter() - t0, 4)]
    return {"input": "made up", "tile": [int(height), int(width)], "layers": int(layers), "chunks": len(where),
            "device": device, "precision": precision if device != "none" else None,
            "threads": threads or fastrender.default_threads(int(layers)), "pass": good, "renders": out}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m kit.gpurender",
                                 description="Render CT along a surface on a GPU, checked against the CPU.")
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("check", help="render a made-up tile on the CPU and on a torch device, compare and time")
    p.add_argument("--device", default="auto", help="auto (cuda, else cpu), a torch device, or none for the CPU "
                                                    "renders alone")
    p.add_argument("--precision", choices=("float64", "float32"), help="torch arithmetic (default: float32 on mps, "
                                                                       "else float64)")
    p.add_argument("--size", nargs=2, type=int, default=(256, 512), metavar=("H", "W"), help="tile in pixels")
    p.add_argument("--layers", type=int, default=65, help="layers, 1.1 voxels apart")
    p.add_argument("--threads", type=int, help="threads of the CPU render (default: the CPUs it may use)")
    p.add_argument("--batch", type=int, default=BATCH, help="samples at a time on the device")
    p.add_argument("--repeats", type=int, default=3, help="timed runs of each render after the comparison")
    p.add_argument("--json", action="store_true", help="print the record as JSON")
    a = ap.parse_args(argv)
    if min(a.size) < 1 or a.batch < 1 or (a.threads is not None and a.threads < 1):
        ap.error("--size, --batch and --threads must be 1 or more")
    try:
        rec = check(a.device, a.precision, *a.size, a.layers, a.threads, a.batch, a.repeats)
    except (RenderError, ImportError, RuntimeError, AssertionError, MemoryError) as exc:   # torch raises the last three
        print("gpurender: " + (" ".join(str(exc).split()) or type(exc).__name__), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rec, allow_nan=False))
    else:
        print(f"made-up tile, {a.size[0]} x {a.size[1]} pixels, {rec['layers']} layers, {rec['chunks']} chunks; "
              f"device {rec['device']}")
        for name, r in rec["renders"].items():
            took = "not timed" if r["seconds"] is None else "seconds " + ", ".join(f"{v:.2f}" for v in r["seconds"])
            print(f"{name}: " + ("the reference" if name == "render_plain" else
                                 f"{r['differ']} of {r['voxels']} voxels differ, at most by {r['max_abs']}: "
                                 f"{'pass' if r['pass'] else 'FAIL'}") + f"; {took}")
    return 0 if rec["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
