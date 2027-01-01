"""Headless flat ink inference on a pooled surface-volume zarr box, with a TorchScript ink model.

Self-contained (numpy, torch with TorchScript, zarr); no villa import, so it can be copied with a TorchScript
model (a TorchScript export of an ink checkpoint) to a machine outside any repository. It reproduces villa's
flat inference contract for ink_9um (`vesuvius.ink_detection.inference.infer`): per-patch
robust normalisation (clip to the 1st and 99th percentiles, subtract the median, divide by
1.4826 MAD), centre crop of the selected slice window to the model depth, optional depth
reversal, sigmoid, floored Hann blending of 128 px patches, all-zero patches skipped.

Variants: f = forward, r = depth reversed (centre-cropped slices flipped), s = depth shuffled
(the window slices permuted by numpy default_rng(seed).permutation(n) before the centre crop).

Output: uint8 .npy (rint(255 * blended probability)), shape of the box, 0 where no patch.
A JSON sidecar records settings, patch count, wall time and the device.

Resume (--resume): each row of patches keeps its own sums apart and, once the row is finished, writes them whole to
OUT.rows/rowNNNNNN.npz (written under another name and renamed into place). A kill at any point loses at most the
unfinished row, whose sums were never added anywhere, so nothing is counted twice. A rerun with the same arguments
and --resume skips the rows that have files and refuses a folder written with other settings or another model file.
At the end the sums are built from the row files in row order, so a resumed run gives the same bytes as an unbroken
--resume run. Without --resume nothing changes: batches run across rows and add straight into the memory-mapped sums.

  python torchscript_infer.py ZARR MODEL.pt OUT.npy --box r0,r1,c0,c1 --slices 1,22 --variant f [--resume]

torch 2.16 took TorchScript's public names (torch.jit.load and others) away. There this script loads the model through a
hidden part of torch (torch.jit._serialization), which a later torch can drop; requirements-lite.txt pins 2.15.0.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import sys
import time

import numpy as np

PATCH = 128


def normalize_robust(patch: np.ndarray) -> np.ndarray:
    """villa normalize_robust(patch) with default arguments (whole patch, clip 1..99 %)."""
    arr = np.asarray(patch, dtype=np.float32).copy()
    if arr.size == 0:
        return arr
    std_pre = float(arr.std())
    mn, mx = float(arr.min()), float(arr.max())
    lo, hi = np.percentile(arr, [1.0, 99.0])
    np.clip(arr, lo, hi, out=arr)
    med = float(np.median(arr))
    smad = 1.4826 * float(np.median(np.abs(arr - med)))
    if not np.isfinite(smad) or smad < 1e-6:
        cands = [c for c in (abs(std_pre), abs(hi - lo) / 2.0) if np.isfinite(c) and c >= 1e-6]
        smad = cands[0] if cands else 1.0
    arr -= med
    arr /= smad
    np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
    return arr


def slice_order(window: tuple[int, int], depth: int, variant: str, seed: int = 20261007) -> np.ndarray:
    """Indices into the pooled stack fed to the model, in order."""
    idx = np.arange(window[0], window[1])
    if variant == "s":
        idx = idx[np.random.default_rng(seed).permutation(idx.size)]
    if idx.size > depth:
        start = idx.size // 2 - depth // 2
        idx = idx[start:start + depth]
    elif idx.size < depth:
        raise ValueError(f"window has {idx.size} slices, model needs {depth}")
    if variant == "r":
        idx = idx[::-1]
    elif variant not in ("f", "s"):
        raise ValueError(f"variant must be f, r or s, got {variant!r}")
    return idx


def hann2d(n: int = PATCH) -> np.ndarray:
    w = np.hanning(n).astype(np.float32)  # symmetric, same as torch.hann_window(periodic=False)
    m = np.outer(w, w)
    m /= max(float(m.max()), 1e-12)
    return np.maximum(m, 0.001).astype(np.float32)


def positions(lo: int, hi: int, stride: int, patch: int = PATCH) -> list[int]:
    """Top-left positions covering [lo, hi) with the last patch flush to hi (villa style)."""
    n = hi - lo
    if n <= patch:
        return [lo]
    out = list(range(lo, hi - patch + 1, stride))
    if out[-1] != hi - patch:
        out.append(hi - patch)
    return out


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def jit_part(torch, name, home):
    """torch.jit's NAME. torch 2.16 took load, save, trace and script off torch.jit but still ships their code in hidden
    modules (torch.jit.HOME), which a later torch can drop without notice."""
    fn = getattr(torch.jit, name, None)
    if fn is None:
        try:
            fn = getattr(importlib.import_module("torch.jit." + home), name)
        except (ImportError, AttributeError):
            raise SystemExit("torch %s has no TorchScript %s: install torch 2.15.0" % (torch.__version__, name))
    return fn


def run(zarr_path, model_path, out_path, box, window, variant, stride=96, batch=16, device="cpu",
        dtype="fp32", threads=3, seed=20261007, battery_guard=False, log_every=200, resume=False, stop_after_rows=0,
        fail_after_patches=0):
    import torch
    import zarr
    if device == "cpu":
        torch.set_num_threads(int(threads))
    arr = zarr.open_group(zarr_path, mode="r")["0"]
    extra = {"meta.json": ""}
    model = jit_part(torch, "load", "_serialization")(model_path, map_location="cpu", _extra_files=extra).eval()
    meta = json.loads(extra["meta.json"] or "{}")
    depth = int(meta.get("input_depth", 17))
    model = model.to(device)
    order = slice_order(window, depth, variant, seed)
    r0, r1, c0, c1 = box
    H, W = r1 - r0, c1 - c0
    tmp = out_path + ".acc"
    rows_dir = out_path + ".rows"
    settings = {"zarr": os.path.abspath(zarr_path), "model_sha256": _sha256(model_path), "box": list(box),
                "window": list(window), "variant": variant, "stride": stride, "batch": batch, "dtype": dtype,
                "seed": seed, "device_type": str(device).split(":")[0]}
    if resume:
        os.makedirs(rows_dir, exist_ok=True)
        sf = os.path.join(rows_dir, "settings.json")
        if os.path.exists(sf):
            if json.load(open(sf)) != settings:
                raise SystemExit(f"{rows_dir} was written with other settings or another model: remove it, or use "
                                 "another OUT")
        else:
            with open(sf + ".tmp", "w") as f:
                json.dump(settings, f)
            os.replace(sf + ".tmp", sf)
    wmap = hann2d()
    ys, xs = positions(r0, r1, stride), positions(c0, c1, stride)
    amp = None
    if dtype == "bf16":
        amp = torch.autocast(device_type=device if device != "mps" else "mps", dtype=torch.bfloat16)
    elif dtype == "fp16":
        amp = torch.autocast(device_type=device, dtype=torch.float16)
    t0 = time.time()
    n_run = n_skip = 0
    if not resume:
        acc = np.lib.format.open_memmap(tmp + ".sum.npy", mode="w+", dtype=np.float32, shape=(H, W))
        wsum = np.lib.format.open_memmap(tmp + ".w.npy", mode="w+", dtype=np.float32, shape=(H, W))
    band = {}           # with --resume: the current row's sums, kept apart until the row is finished

    def row_file(i):
        return os.path.join(rows_dir, f"row{i:06d}.npz")

    def flush():
        nonlocal n_run
        if not pend_x:
            return
        x = torch.from_numpy(np.stack(pend_x)[:, None]).to(device)
        with torch.inference_mode():
            if amp is not None:
                with amp:
                    lg = model(x)
            else:
                lg = model(x)
            pr = lg.float().sigmoid()
            if pr.shape[-2:] != (PATCH, PATCH):
                pr = torch.nn.functional.interpolate(pr, size=(PATCH, PATCH), mode="bilinear",
                                                     align_corners=False)
            pr = pr.cpu().numpy()[:, 0]
        for p, (y, xx) in zip(pr, pend_pos):
            if resume:
                w = min(PATCH, W - (xx - c0))
                band["acc"][:, xx - c0:xx - c0 + w] += (p * wmap)[:, :w]
                band["w"][:, xx - c0:xx - c0 + w] += wmap[:, :w]
            else:
                h, w = min(PATCH, H - (y - r0)), min(PATCH, W - (xx - c0))
                acc[y - r0:y - r0 + h, xx - c0:xx - c0 + w] += (p * wmap)[:h, :w]
                wsum[y - r0:y - r0 + h, xx - c0:xx - c0 + w] += wmap[:h, :w]
        n_run += len(pend_x)
        if fail_after_patches and n_run >= fail_after_patches:
            raise RuntimeError("simulated kill (fail_after_patches)")
        pend_x.clear()
        pend_pos.clear()

    pend_x, pend_pos = [], []
    total = len(ys) * len(xs)
    k = 0
    written = resumed = 0
    for row, y in enumerate(ys):
        if resume and os.path.exists(row_file(row)):
            resumed += 1
            k += len(xs)
            continue
        if resume:
            band["acc"] = np.zeros((PATCH, W), np.float32)
            band["w"] = np.zeros((PATCH, W), np.float32)
            run0, skip0 = n_run, n_skip
        strip = np.asarray(arr[:, y:y + PATCH, c0:max(c1, c0 + PATCH)])[order]  # (depth, 128, W or 128)
        for xx in xs:
            k += 1
            p = strip[:, :, xx - c0:xx - c0 + PATCH]
            if p.shape[1:] != (PATCH, PATCH):
                q = np.zeros((p.shape[0], PATCH, PATCH), p.dtype)
                q[:, :p.shape[1], :p.shape[2]] = p
                p = q
            if not p.any():
                n_skip += 1
                continue
            pend_x.append(normalize_robust(p))
            pend_pos.append((y, xx))
            if len(pend_x) >= batch:
                flush()
            if log_every and k % log_every == 0:
                el = time.time() - t0
                print(f"{k}/{total} run={n_run} skip={n_skip} {el:.0f}s "
                      f"{el / max(n_run, 1):.3f}s/patch", flush=True)
                if battery_guard:
                    _battery_wait()
        if resume:          # the row's own file, written whole and renamed into place: a kill loses only this row
            flush()
            part = row_file(row)[:-4] + ".tmp.npz"
            np.savez(part, acc=band["acc"], w=band["w"], n_run=n_run - run0, n_skip=n_skip - skip0)
            os.replace(part, row_file(row))
            written += 1
            if stop_after_rows and written >= stop_after_rows and row + 1 < len(ys):
                print(f"stopped after row {row + 1}; rerun with --resume to continue", flush=True)
                return {"partial": True, "rows_done": row + 1, "rows": len(ys)}
    flush()
    if resume:          # the sums from the row files, in row order, so every resumed run gives the same bytes
        acc = np.lib.format.open_memmap(tmp + ".sum.npy", mode="w+", dtype=np.float32, shape=(H, W))
        wsum = np.lib.format.open_memmap(tmp + ".w.npy", mode="w+", dtype=np.float32, shape=(H, W))
        n_run = n_skip = 0
        for row, y in enumerate(ys):
            with np.load(row_file(row)) as d:
                h = min(PATCH, H - (y - r0))
                acc[y - r0:y - r0 + h] += d["acc"][:h]
                wsum[y - r0:y - r0 + h] += d["w"][:h]
                n_run += int(d["n_run"])
                n_skip += int(d["n_skip"])
    out = np.zeros((H, W), np.uint8)
    nz = wsum[:] > 0
    out[nz] = np.rint(255.0 * np.clip(acc[nz] / wsum[nz], 0, 1)).astype(np.uint8)
    np.save(out_path, out)
    del acc, wsum
    for s in (".sum.npy", ".w.npy"):
        if os.path.exists(tmp + s):
            os.remove(tmp + s)
    if resume:
        import shutil
        shutil.rmtree(rows_dir, ignore_errors=True)
    info = {"zarr": zarr_path, "model": os.path.basename(model_path), "model_meta": meta, "box": list(box),
            "window": list(window), "variant": variant, "slice_order": order.tolist(), "stride": stride,
            "batch": batch, "device": device, "dtype": dtype, "threads": threads, "patches_run": n_run, "resume": resume,
            "rows_resumed": resumed if resume else None,
            "patches_skipped_empty": n_skip, "wall_s": round(time.time() - t0, 1)}
    json.dump(info, open(out_path + ".json", "w"), indent=1)
    print(json.dumps(info), flush=True)
    return info


def _battery_wait(min_pct=25, poll_s=120):
    """On a Mac on battery below min_pct, pause until it is charging or above the limit."""
    import subprocess
    while True:
        try:
            s = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
        except OSError:
            return
        if "Battery Power" not in s:
            return
        try:
            pct = int(s.split("%")[0].split()[-1])
        except (ValueError, IndexError):
            return
        if pct >= min_pct:
            return
        print(f"battery {pct}% on battery power: pausing", flush=True)
        time.sleep(poll_s)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("zarr")
    p.add_argument("model")
    p.add_argument("out")
    p.add_argument("--box", required=True, help="canvas r0,r1,c0,c1 (level-2 px)")
    p.add_argument("--slices", default="1,22", help="pooled slice window start,end")
    p.add_argument("--variant", default="f", choices=("f", "r", "s"))
    p.add_argument("--stride", type=int, default=96)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--device", default="cpu")
    p.add_argument("--dtype", default="fp32", choices=("fp32", "bf16", "fp16"))
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--seed", type=int, default=20261007)
    p.add_argument("--battery-guard", action="store_true")
    p.add_argument("--resume", action="store_true", help="finish and record each row, so a rerun continues")
    p.add_argument("--stop-after-rows", type=int, default=0, help="with --resume: stop after this many rows (tests)")
    a = p.parse_args(argv)
    box = tuple(int(v) for v in a.box.split(","))
    win = tuple(int(v) for v in a.slices.split(","))
    run(a.zarr, a.model, a.out, box, win, a.variant, a.stride, a.batch, a.device, a.dtype, a.threads,
        a.seed, a.battery_guard, resume=a.resume, stop_after_rows=a.stop_after_rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
