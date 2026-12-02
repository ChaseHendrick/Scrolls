"""Parity and timing for round 6 (rv3blend.py) against round 5's path, villa's flat inference command with its CPU blend.

    rv3blend_check.py parity --checkpoint CKPT --input BOX.zarr [--input ...] --work DIR --out RESULT.json [opts]
    rv3blend_check.py blend --out RESULT.json [--device cpu]          synthetic probabilities, both blends, timed
    rv3blend_check.py fetch-villa DIR [--commit 6723ad15]             villa's own source files for the harness
    rv3blend_check.py harness --villa-src DIR --work DIR --out RESULT.json   everything above on a CPU, no villa install

The bar (fixed 13 November 2026, before any run): for every map, the forward one and its reverse-depth control alike,
at least 99.9 % of pixels identical and no pixel more than 1 grey level apart (uint8), against round 5's map; the
coverage (pixels some tile landed on) the same. Two comparisons are made:
- same logits: the probabilities of every batch are computed once and given to both blends, villa's own
  ChunkAccumulator and iter_probability_tiles (CPU, its zarr chunk stores) and rv3blend.DeviceBlend (on --device);
  this isolates the blend, and is expected to be identical in every pixel;
- end to end: rv3blend.Engine.run against round 5's command, scripts/inkrender/gpunorm_infer.py (villa's command
  with the GPU normalization), run as its own process on the same input, checkpoint, batch size and compile setting.
A looser scoring bar is reported beside it (Pearson r at least 0.9994, 99.9th percentile and largest difference at
most 4 grey levels, `loose_pass`) but does not decide here.

parity is the run for the lead on a CUDA GPU (a Hugging Face Job): villa installed, Reader V3's real checkpoint, a public non-prize crop (the
training kit's PHerc0841 w00 and ag896 development boxes); --timing-size 8192 adds round 5's timing volume (the
first input tiled to 8192 x 8192, all layers) and times both paths on it. harness runs the same code on a CPU with
a stand-in `vesuvius` package built from villa's real infer.py, inference_runtime.py, checkpoint.py, input_padding.py,
normalization.py, get_accelerator.py and cli.py (fetch-villa downloads them) and stubs for the model, config and
volume opener (a tiny randomly initialised network of Reader V3's module types: the depth-fusion stem, a 2D U-Net).
No scroll data is read by harness or blend; parity reads only the inputs it is given.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

BAR_IDENTICAL = 0.999          # fraction of pixels identical, at least
BAR_MAX_DIFF = 1               # grey levels, at most
LOOSE_R, LOOSE_P999, LOOSE_MAX = 0.9994, 4, 4

VILLA_FILES = ("ink_detection/inference/infer.py", "ink_detection/inference/inference_runtime.py",
               "ink_detection/models/input_padding.py", "ink_detection/models/checkpoint.py",
               "models/utilities/get_accelerator.py", "image_proc/intensity/normalization.py", "utils/cli.py")
VILLA_RAW = "https://raw.githubusercontent.com/ScrollPrize/villa/{commit}/vesuvius/src/vesuvius/{path}"


# ------------------------------------------------------------------------------------------------------ comparing
def compare(a, b):
    """Two uint8 maps: the fraction identical, the largest difference, its 99.9th percentile and Pearson r."""
    import numpy as np
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape:
        return {"shape": [list(a.shape), list(b.shape)], "pass": False, "loose_pass": False}
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    r, ma, mb = _pearson(a, b)
    rec = {"pixels": int(d.size), "identical": float((d == 0).mean()), "differ": int((d > 0).sum()),
           "max_diff": int(d.max()) if d.size else 0, "p999_diff": float(np.percentile(d, 99.9)) if d.size else 0.0,
           "pearson_r": r, "mean_a": ma, "mean_b": mb}
    rec["pass"] = rec["identical"] >= BAR_IDENTICAL and rec["max_diff"] <= BAR_MAX_DIFF
    rec["loose_pass"] = r >= LOOSE_R and rec["p999_diff"] <= LOOSE_P999 and rec["max_diff"] <= LOOSE_MAX
    return rec


def _pearson(a, b, rows=512):
    """Pearson r of two equal-shape maps in float64, a band of rows at a time (8192 x 8192 maps stay small)."""
    import numpy as np
    a2, b2 = a.reshape(a.shape[0], -1) if a.ndim > 1 else a[None], b.reshape(b.shape[0], -1) if b.ndim > 1 else b[None]
    n = a2.size
    s = np.zeros(5)
    for i in range(0, a2.shape[0], rows):
        x, y = a2[i:i + rows].astype(np.float64), b2[i:i + rows].astype(np.float64)
        s += (x.sum(), y.sum(), (x * x).sum(), (y * y).sum(), (x * y).sum())
    ma, mb = s[0] / n, s[1] / n
    va, vb, cab = s[2] / n - ma * ma, s[3] / n - mb * mb, s[4] / n - ma * mb
    if va <= 0 or vb <= 0:
        return (1.0 if np.array_equal(a, b) else 0.0), float(ma), float(mb)
    return float(cab / np.sqrt(va * vb)), float(ma), float(mb)


def villa_map(acc_cls, probs_tiles, blocks, shape, wmap, mask, chunks, iter_tiles, tile_shape):
    """villa's CPU blend of given probability tiles: its ChunkAccumulator into float32 zarr chunk stores (as its
    open_temp_zarr_array), then its iter_probability_tiles. Returns (uint8 map, coverage, seconds)."""
    import numpy as np
    import zarr
    t0 = time.perf_counter()
    h, w = shape
    tmp = Path(tempfile.mkdtemp(prefix="rv3blend_villa_"))
    try:
        ch = (min(chunks[0], h), min(chunks[1], w))
        ps = zarr.open(str(tmp / "p.zarr"), mode="w", shape=(h, w), chunks=ch, dtype=np.float32)
        ws = zarr.open(str(tmp / "w.zarr"), mode="w", shape=(h, w), chunks=ch, dtype=np.float32)
        counts = {}
        V = _villa()
        for (y0, x0, vh, vw) in blocks:
            for key in V.iter_overlapping_chunks(y0, x0, vh, vw, ch):
                counts[key] = counts.get(key, 0) + 1
        acc = acc_cls(shape=(h, w), chunk_shape=ch, prob_sum_store=ps, weight_sum_store=ws, contribution_counts=counts)
        mask_f32 = None if mask is None else mask.astype(np.float32, copy=False)
        for probs, batch in probs_tiles:                         # villa's run_block_inference, after the model
            for prob, (y0, x0, vh, vw) in zip(probs, batch):
                weights = wmap[:vh, :vw]
                if mask_f32 is not None:
                    weights = weights * mask_f32[y0:y0 + vh, x0:x0 + vw]
                acc.add_tile(y0=y0, x0=x0, tile=prob[:vh, :vw], tile_weights=weights)
        acc.flush_remaining()
        th, tw = tile_shape
        out = np.zeros((h, w), dtype=np.uint8)
        k = 0
        tiles = list(iter_tiles(ps, ws, tile_shape))
        for y0 in range(0, h, th):
            for x0 in range(0, w, tw):
                t = tiles[k]
                out[y0:y0 + t.shape[0], x0:x0 + t.shape[1]] = t
                k += 1
        cov = np.asarray(ws[:]) > np.float32(1e-6)
        return out, cov, time.perf_counter() - t0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _villa():
    import rv3blend
    v = rv3blend.villa()
    if v is None:
        raise SystemExit("needs villa's flat inference module: install vesuvius, or use the harness subcommand")
    return v


def same_logits(eng, volume, windows, *, mask=None, chunks=None):
    """Every batch's probabilities computed once by the engine, blended by villa (CPU) and by DeviceBlend."""
    import numpy as np
    import torch
    import rv3blend as R
    V = _villa()
    prep = eng.prepare(volume, windows, mask=mask)
    z, h, w = prep.shape
    p = eng.patch
    wmap = eng.wmap.numpy()
    out = []
    with torch.inference_mode():
        vol = torch.from_numpy(prep.host)
        if (max(h, p), max(w, p)) != (h, w):
            vol = torch.nn.functional.pad(vol, (0, max(w, p) - w, 0, max(h, p) - h))
        vol = vol.to(eng.device)
        keep = eng._keep(vol, prep, h, w)
        for i, layers in enumerate(prep.layer_sets):
            win = eng._window(vol, layers - prep.z0)
            blend = R.DeviceBlend(h, w, eng.wmap, device=eng.device, mask=prep.mask)
            tiles = []
            for batch in eng._batches(prep.blocks, keep[i]):
                x = torch.stack([win[:, y0:y0 + p, x0:x0 + p] for y0, x0, _, _ in batch]).unsqueeze(1)
                probs = eng._probabilities(x)[:, 0]
                blend.add(probs, batch)
                tiles.append((probs.cpu().numpy(), batch))
            new = blend.encode().cpu().numpy()
            cov_new = blend.coverage().cpu().numpy()
            tile_shape = R.tiff_tile_shape(p, chunks or prep.chunks)
            old, cov_old, _ = villa_map(V.ChunkAccumulator, tiles, prep.blocks, (h, w), wmap, prep.mask,
                                        tile_shape, V.iter_probability_tiles, tile_shape)
            rec = compare(old, new)
            rec["coverage_same"] = bool(np.array_equal(cov_old, cov_new))
            rec["pass"] = rec["pass"] and rec["coverage_same"]
            rec["tiles"] = int(sum(len(b) for _, b in tiles))
            out.append(rec)
    return out


# ------------------------------------------------------------------------------------------------------ parity
def round5_cmd(args, inp, ckpt, out_tif, *, batch, compile_model, workers):
    cmd = [sys.executable, str(HERE / "gpunorm_infer.py"), str(inp), str(ckpt), str(out_tif), "--batch-size",
           str(batch), "--overlap", "0.5", "--blend-mode", "hann", "--direction", "both", "--num-workers", str(workers)]
    if not compile_model:
        cmd.append("--no-compile")
    return cmd


def run_round5(args, inp, ckpt, out_tif, env):
    import tifffile
    cmd = round5_cmd(args, inp, ckpt, out_tif, batch=args.batch_size, compile_model=args.compile, workers=args.villa_workers)
    t0 = time.perf_counter()
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    sec = time.perf_counter() - t0
    log = Path(str(out_tif) + ".log")
    log.write_text(r.stdout + "\n--- stderr ---\n" + r.stderr)
    if r.returncode != 0:
        raise SystemExit(f"round 5 command failed ({r.returncode}); see {log}")
    rev = out_tif.with_name(f"{out_tif.stem}_reverse{out_tif.suffix}")
    gpunorm = [ln for ln in r.stdout.splitlines() if ln.startswith("GPUNORM ")]
    return {"forward": tifffile.imread(out_tif), "reverse": tifffile.imread(rev)}, sec, (gpunorm[-1] if gpunorm else None)


def villa_coverage(eng, volume, layer_sets, *, resolution="0", mask=None):
    """villa's own coverage per window, built without the engine: villa's open_volume_root, select_volume_level,
    _volume_axes, build_lowres_block_mask and iter_blocks schedule the blocks; villa's FlatPatchReader and
    FlatBlockDataset give each block's nonempty flag (measured before normalization, so normalization is replaced by
    a float32 copy while the flags are read); villa's ChunkAccumulator then sums the weights of the nonempty blocks.
    Returns ([bool [H, W] per window], [nonempty tiles per window], scheduled blocks)."""
    import sys as _sys
    import numpy as np
    V = _villa()
    root = V.open_volume_root(volume)
    level = "0" if hasattr(root, "shape") else str(resolution)
    arr = V.select_volume_level(root, level, source=str(volume))
    depth_first, depth, h, w, ch, cw = V._volume_axes(arr)
    occ, scale, _ = V.build_lowres_block_mask(root, height=h, width=w, user_mask=mask)
    blocks = V.iter_blocks((h, w), eng.patch, eng.stride, occ, scale)
    mod = _sys.modules[V.FlatBlockDataset.__module__]
    norm = mod.normalize_flat_patch
    covs, counts = [], []
    wmap = eng.wmap.cpu().numpy()
    try:
        mod.normalize_flat_patch = lambda a, _p: np.ascontiguousarray(a, dtype=np.float32)
        for layers in layer_sets:
            reader = V.FlatPatchReader(input_path=volume, resolution=level, depth_axis_first=depth_first, height=h,
                                       width=w, layer_indices=np.asarray(layers), output_depth=eng.input_depth,
                                       preprocessing=eng.preprocessing)
            ds = V.FlatBlockDataset(reader=reader, blocks=blocks, patch_size=eng.patch, preprocessing=eng.preprocessing)
            kept = [(b.y0, b.x0, b.valid_h, b.valid_w) for i, b in enumerate(blocks) if int(ds[i][1][4])]
            zeros = [(np.zeros((1, eng.patch, eng.patch), dtype=np.float32), [b]) for b in kept]
            _, cov, _ = villa_map(V.ChunkAccumulator, zeros, kept, (h, w), wmap, mask, (ch, cw),
                                  V.iter_probability_tiles, (ch, cw))
            covs.append(cov)
            counts.append(len(kept))
    finally:
        mod.normalize_flat_patch = norm
    return covs, counts, len(blocks)


def engine_maps(eng, inp, repeat):
    import rv3blend as R
    src = R.Source(inp)
    wins = R.villa_windows(src.shape[0], eng.input_depth, None, None, "both")
    secs, maps, cov = [], None, None
    for _ in range(max(1, repeat)):
        t0 = time.perf_counter()
        maps, cov = eng.run(inp, [w for _, w in wins], coverage=True)
        secs.append(time.perf_counter() - t0)
    return ({d: m for (d, _), m in zip(wins, maps)}, secs, dict(eng.stats), [w for _, w in wins],
            {d: c for (d, _), c in zip(wins, cov)})


def tile_volume(src, dst, size):
    """Round 5's timing volume: level 0 of src tiled to size x size with all its layers, chunks (Z, 128, 128)."""
    import numpy as np
    import zarr
    a = np.asarray(zarr.open_group(str(src), mode="r")["0"][:])
    z, h, w = a.shape
    big = np.tile(a, (1, -(-size // h), -(-size // w)))[:, :size, :size]
    g = zarr.open_group(str(dst), mode="w")
    if hasattr(g, "create_array"):
        g.create_array("0", data=big, chunks=(z, 128, 128))
    else:
        g.create_dataset("0", data=big, chunks=(z, 128, 128))
    return list(big.shape)


def cmd_parity(args):
    import numpy as np
    import torch
    import rv3blend as R
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    if args.gpunorm is not None:
        env["INK_GPU_NORM"] = args.gpunorm
    if args.pythonpath:
        env["PYTHONPATH"] = os.pathsep.join([args.pythonpath] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    t0 = time.perf_counter()
    eng = R.Engine.from_checkpoint(args.checkpoint, compile_model=args.compile, batch_size=args.batch_size)
    load_s = time.perf_counter() - t0
    rec = {"checkpoint": str(args.checkpoint), "sha256": _sha(args.checkpoint), "device": str(eng.device),
           "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None, "torch": torch.__version__,
           "batch_size": args.batch_size, "compile": args.compile, "patch": eng.patch, "stride": eng.stride,
           "blend_mode": eng.blend_mode, "engine_load_s": round(load_s, 3), "bar": {
               "identical_at_least": BAR_IDENTICAL, "max_diff_at_most": BAR_MAX_DIFF,
               "loose": {"pearson_r": LOOSE_R, "p999": LOOSE_P999, "max": LOOSE_MAX}}, "inputs": []}
    inputs = list(args.input)
    if args.timing_size:
        big = work / f"timing{args.timing_size}.zarr"
        if not big.exists():
            rec["timing_volume"] = tile_volume(inputs[0], big, args.timing_size)
        inputs.append(str(big))
    for inp in inputs:
        name = Path(str(inp).rstrip("/")).name.replace(".zarr", "")
        one = {"input": str(inp)}
        ref, villa_s, gpunorm_line = run_round5(args, inp, args.checkpoint, work / f"{name}_r5.tif", env)
        one["round5_s"] = round(villa_s, 3)
        one["round5_gpunorm"] = gpunorm_line
        maps, secs, stats, wins, covs = engine_maps(eng, inp, args.repeat)
        one["engine_s"] = [round(s, 3) for s in secs]
        one["engine_stats"] = stats
        one["speedup_warm"] = round(villa_s / secs[-1], 3) if secs[-1] > 0 else None
        z, h, w = stats["shape"]
        one["engine_mpx_s_warm"] = round(2 * h * w / 1e6 / secs[-1], 3) if secs[-1] > 0 else None
        one["round5_mpx_s"] = round(2 * h * w / 1e6 / villa_s, 3) if villa_s > 0 else None
        one["end_to_end"] = {d: compare(ref[d], maps[d]) for d in ("forward", "reverse")}
        vcov, vtiles, vsched = villa_coverage(eng, inp, wins)
        one["villa_tiles"] = {"scheduled": vsched, "nonempty": vtiles}
        one["tiles_same"] = stats["model_tiles"] == sum(vtiles) and stats["scheduled"] == vsched
        for d, c in zip(("forward", "reverse"), vcov):
            r = one["end_to_end"][d]
            r["coverage_same"] = bool(np.array_equal(c, covs[d]))
            r["pass"] = r["pass"] and r["coverage_same"] and one["tiles_same"]
            r["loose_pass"] = r["loose_pass"] and r["coverage_same"] and one["tiles_same"]
        if not args.skip_same_logits:
            sl = same_logits(eng, inp, wins)
            one["same_logits"] = {d: r for d, r in zip(("forward", "reverse"), sl)}
        rec["inputs"].append(one)
        print("PARITY " + json.dumps({"input": name, "round5_s": one["round5_s"], "engine_s": one["engine_s"],
                                      "e2e": {d: [r["identical"], r["max_diff"], r["coverage_same"], r["pass"]]
                                              for d, r in one["end_to_end"].items()},
                                      "tiles_same": one["tiles_same"],
                                      "same_logits": {d: [r["identical"], r["max_diff"], r["pass"]]
                                                      for d, r in one.get("same_logits", {}).items()}}), flush=True)
    checks = [r for one in rec["inputs"] for part in ("end_to_end", "same_logits") for r in one.get(part, {}).values()]
    rec["pass"] = bool(checks) and all(r["pass"] for r in checks)
    rec["loose_pass"] = bool(checks) and all(r["loose_pass"] for r in checks)
    Path(args.out).write_text(json.dumps(rec, indent=1))
    print("PARITY_DONE " + json.dumps({"pass": rec["pass"], "loose_pass": rec["loose_pass"], "out": str(args.out)}))
    return 0 if rec["pass"] else 1


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------------ blend
BLEND_CASES = (   # (name, H, W, P, mode, skip fraction, mask)
    ("odd_384", 1000, 1210, 384, "hann", 0.15, False),
    ("short_384", 300, 900, 384, "hann", 0.0, False),
    ("masked_128", 517, 777, 128, "hann", 0.1, True),
    ("gauss_128", 400, 650, 128, "gaussian", 0.0, False),
    ("const_384", 800, 800, 384, "constant", 0.0, False),
)
TIMING_CASES = (("t4096_384", 4096, 4096, 384), ("t2048_128", 2048, 2048, 128))


def synthetic_probs(n, p, rng):
    """Probability tiles spread over 0..1 with exact 0 and 1 in places, float32 [n, p, p]."""
    import numpy as np
    base = rng.standard_normal((n, p // 8 + 1, p // 8 + 1)).astype(np.float32) * 3
    up = np.repeat(np.repeat(base, 8, 1), 8, 2)[:, :p, :p]
    probs = 1 / (1 + np.exp(-(up + rng.standard_normal((n, p, p)).astype(np.float32))))
    probs[:, :4, :4] = 0.0
    probs[:, -4:, -4:] = 1.0
    return probs.astype(np.float32)


def blend_pair(V, probs, blocks, shape, p, mode, mask, device, batch=16):
    import numpy as np
    import torch
    import rv3blend as R
    wmap_t = R.importance_map(p, mode)
    wmap = wmap_t.numpy()
    batches = [(probs[s:s + batch], blocks[s:s + batch]) for s in range(0, len(blocks), batch)]
    tile_shape = (p, p) if p % 16 == 0 else (128, 128)
    c0 = time.process_time()
    old, cov_old, old_s = villa_map(V.ChunkAccumulator, batches, blocks, shape, wmap, mask, tile_shape,
                                    V.iter_probability_tiles, tile_shape)
    old_cpu = time.process_time() - c0
    dev = torch.device(device)
    t0, c0 = time.perf_counter(), time.process_time()
    blend = R.DeviceBlend(shape[0], shape[1], wmap_t, device=dev, mask=mask)
    for pr, bl in batches:
        blend.add(torch.from_numpy(pr).to(dev), bl)
    new = blend.encode().cpu().numpy()
    new_s, new_cpu = time.perf_counter() - t0, time.process_time() - c0
    cov_new = blend.coverage().cpu().numpy()
    rec = compare(old, new)
    rec["coverage_same"] = bool(np.array_equal(cov_old, cov_new))
    rec["pass"] = rec["pass"] and rec["coverage_same"]
    return rec, (old_s, old_cpu), (new_s, new_cpu)


def cmd_blend(args):
    import numpy as np
    import torch
    import rv3blend as R
    V = _villa()
    if args.threads:
        torch.set_num_threads(args.threads)
    rng = np.random.default_rng(20261113)
    rec = {"device": args.device, "torch": torch.__version__, "threads": torch.get_num_threads(), "cases": {},
           "timing": {}, "machine": getattr(args, "machine", "")}
    for name, h, w, p, mode, skip, use_mask in BLEND_CASES:
        stride = R.patch_stride(p, 0.5, None)
        blocks = R.schedule(h, w, p, stride)
        keep = rng.random(len(blocks)) >= skip
        blocks = [b for b, k in zip(blocks, keep) if k]
        mask = None
        if use_mask:
            yy, xx = np.mgrid[:h, :w]
            mask = ((yy - h / 2) ** 2 + (xx - w / 3) ** 2 < (min(h, w) / 2.2) ** 2) | (xx > w * 0.8)
        probs = synthetic_probs(len(blocks), p, rng)
        r, _, _ = blend_pair(V, probs, blocks, (h, w), p, mode, mask, args.device)
        r.update({"shape": [h, w], "patch": p, "stride": stride, "mode": mode, "tiles": len(blocks)})
        rec["cases"][name] = r
        print("BLEND " + json.dumps({"case": name, "identical": r["identical"], "max_diff": r["max_diff"],
                                     "coverage_same": r["coverage_same"], "pass": r["pass"]}), flush=True)
    for name, h, w, p in TIMING_CASES:
        stride = R.patch_stride(p, 0.5, None)
        blocks = R.schedule(h, w, p, stride)
        probs = synthetic_probs(len(blocks), p, rng)
        olds, news, last = [], [], None
        for _ in range(args.repeat):
            last, o, n = blend_pair(V, probs, blocks, (h, w), p, "hann", None, args.device)
            olds.append(o)
            news.append(n)
        ow, nw = min(o[0] for o in olds), min(n[0] for n in news)
        oc, nc = min(o[1] for o in olds), min(n[1] for n in news)
        rec["timing"][name] = {"shape": [h, w], "patch": p, "stride": stride, "tiles": len(blocks),
                               "villa_blend_wall_s": round(ow, 4), "device_blend_wall_s": round(nw, 4),
                               "villa_blend_cpu_s": round(oc, 4), "device_blend_cpu_s": round(nc, 4),
                               "wall_ratio": round(ow / nw, 2), "cpu_ratio": round(oc / nc, 2),
                               "identical": last["identical"], "max_diff": last["max_diff"], "repeat": args.repeat}
        print("BLENDTIME " + json.dumps({"case": name, **rec["timing"][name]}), flush=True)
    rec["pass"] = all(r["pass"] for r in rec["cases"].values()) and all(
        t["identical"] >= BAR_IDENTICAL and t["max_diff"] <= BAR_MAX_DIFF for t in rec["timing"].values())
    Path(args.out).write_text(json.dumps(rec, indent=1))
    print("BLEND_DONE " + json.dumps({"pass": rec["pass"], "out": str(args.out)}))
    return 0 if rec["pass"] else 1


# ------------------------------------------------------------------------------------------------------ harness
STUB_CONFIG = '''"""Stand-in of vesuvius.ink_detection.config for rv3blend_check.py harness (not villa's code)."""
from dataclasses import dataclass


@dataclass
class NormalizationConfig:
    mode: str = "robust_mad"
    percentile_lower: float = 1.0
    percentile_upper: float = 99.0
    divisor: float = 255.0


class _NS:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class InkConfig:
    @classmethod
    def from_mapping(cls, m):
        c = cls()
        d, md = m["data"], m["model"]
        c.data = _NS(mode=d.get("mode", "flat"), normalization=NormalizationConfig(**d.get("normalization", {})))
        c.model = _NS(crop_size=tuple(md["crop_size"]), input_pad_depth_to=md.get("input_pad_depth_to"),
                      channels=md.get("channels", 4), out_stride=md.get("out_stride", 1))
        return c
'''

STUB_MODEL = '''"""Stand-in of vesuvius.ink_detection.models.model for rv3blend_check.py harness: a tiny network of Reader V3's
module types (villa's LocalDepthFusionStem from koine_machines hybrid_3d2d, MIT licence, then a small 2D U-Net with
instance norm), returning villa's {"ink": logits} mapping. Not villa's code."""
import torch
from torch import nn


class Stem(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv3d(1, c, 3, padding=1, bias=False), nn.InstanceNorm3d(c, affine=True), nn.LeakyReLU(1e-2, inplace=True),
            nn.Conv3d(c, c, 3, padding=1, bias=False), nn.InstanceNorm3d(c, affine=True), nn.LeakyReLU(1e-2, inplace=True))
        self.attention_logits = nn.Conv3d(c, 1, 1)

    def forward(self, x):
        f = self.features(x)
        w = torch.softmax(self.attention_logits(f).float(), dim=2)
        return torch.cat([(f * w.to(f.dtype)).sum(dim=2), f.amax(dim=2)], dim=1)


def _blk(a, b, s=1):
    return nn.Sequential(nn.Conv2d(a, b, 3, s, 1), nn.InstanceNorm2d(b, affine=True), nn.LeakyReLU(0.01, inplace=True))


class Body(nn.Module):
    def __init__(self, cin, f, out_stride):
        super().__init__()
        self.e0, self.e1 = _blk(cin, f), _blk(f, 2 * f, 2)
        self.up = nn.ConvTranspose2d(2 * f, f, 2, 2)
        self.d0 = _blk(2 * f, f)
        self.out = _blk(f, f, out_stride) if out_stride > 1 else nn.Identity()
        self.head = nn.Conv2d(f, 1, 1)

    def forward(self, x):
        s0 = self.e0(x)
        return self.head(self.out(self.d0(torch.cat([self.up(self.e1(s0)), s0], 1))))


class Net(nn.Module):
    def __init__(self, c=4, out_stride=1):
        super().__init__()
        self.depth_fusion = Stem(c)
        self.network = Body(2 * c, 2 * c, out_stride)

    def forward(self, x):
        return {"ink": self.network(self.depth_fusion(x))}


def make_model(config):
    return Net(int(config.model.channels), int(config.model.out_stride))
'''

STUB_VOLUME_IO = '''"""Stand-in of vesuvius.ink_detection.volume_io for rv3blend_check.py harness: local zarr only (not villa's code)."""
import zarr

ZARR_V3 = int(zarr.__version__.split(".", 1)[0]) >= 3


def open_volume_root(path, *a, **k):
    return zarr.open(str(path), mode="r")


def select_volume_level(root, resolution, *, source, root_array_is_requested_level=False):
    if hasattr(root, "shape"):
        if not root_array_is_requested_level and str(resolution) not in {"0", ""}:
            raise KeyError(f"{source}/{resolution}")
        return root
    return root[str(resolution)]


def open_volume(path, resolution, *a, **k):
    return select_volume_level(open_volume_root(path), resolution, source=str(path))
'''


def cmd_fetch_villa(args):
    import urllib.request
    dst = Path(args.dir)
    rec = {"commit": args.commit, "files": {}}
    for rel in VILLA_FILES:
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(VILLA_RAW.format(commit=args.commit, path=rel), timeout=60) as r:
            data = r.read()
        out.write_bytes(data)
        rec["files"][rel] = hashlib.sha256(data).hexdigest()
    (dst / "fetch.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))
    return 0


def build_fake_villa(src, root):
    """A `vesuvius` package under root: villa's real files from src (fetch-villa's layout), stubs for the rest."""
    src, pkg = Path(src), Path(root) / "vesuvius"
    for rel in VILLA_FILES:
        out = pkg / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, out)
    (pkg / "ink_detection" / "config.py").write_text(STUB_CONFIG)
    (pkg / "ink_detection" / "models" / "model.py").write_text(STUB_MODEL)
    (pkg / "ink_detection" / "volume_io.py").write_text(STUB_VOLUME_IO)
    for d in [pkg] + [p for p in pkg.rglob("*") if p.is_dir()]:
        (d / "__init__.py").touch()
    return Path(root)


def make_checkpoint(path, depth, patch, *, channels=4, out_stride=1, seed=0):
    import torch
    spec = {"data": {"mode": "flat", "normalization": {"mode": "robust_mad"}},
            "model": {"crop_size": [depth, patch, patch], "channels": channels, "out_stride": out_stride}}
    from vesuvius.ink_detection.config import InkConfig
    from vesuvius.ink_detection.models.model import make_model
    torch.manual_seed(seed)
    net = make_model(InkConfig.from_mapping(spec))
    with torch.no_grad():
        net.network.head.weight.mul_(6.0)             # logits spread so probabilities cover 0..1
    torch.save({"config": spec, "state_dict": net.state_dict()}, path)
    return path


def make_volume(path, z, h, w, *, seed):
    """A synthetic uint8 surface volume group (level 0, chunks (z, 128, 128)): texture, a zero block, and a block with
    values only in layers 0..4 (outside a centred 17-layer window, so villa schedules it and then skips its tiles)."""
    import numpy as np
    import zarr
    rng = np.random.default_rng(seed)
    coarse = rng.integers(20, 235, size=(z, h // 16 + 2, w // 16 + 2)).astype(np.float32)
    vol = np.repeat(np.repeat(coarse, 16, 1), 16, 2)[:, :h, :w]
    vol = np.clip(vol + rng.normal(0, 18, size=vol.shape), 0, 255).astype(np.uint8)
    if h > 500 and w > 900:
        vol[:, 0:400, 0:450] = 0
        vol[5:, 600:, 0:420] = 0
    g = zarr.open_group(str(path), mode="w")
    if hasattr(g, "create_array"):
        g.create_array("0", data=vol, chunks=(z, 128, 128))
    else:
        g.create_dataset("0", data=vol, chunks=(z, 128, 128))
    return path


def transcription_check(V):
    """rv3blend's transcriptions against villa's own functions on many inputs."""
    import numpy as np
    import torch
    import rv3blend as R
    rng = np.random.default_rng(7)
    bad = []
    for p in (64, 128, 129, 384):
        for mode in ("hann", "gaussian", "constant"):
            if not torch.equal(R._importance_map_t((p, p), mode), V.compute_importance_map_2d(patch_size=(p, p), mode=mode)):
                bad.append(f"importance {p} {mode}")
        for ov in (0.0, 0.25, 0.5, 0.75, 0.9):
            if R._stride_t(p, ov, None) != V.resolve_patch_stride(patch_size=p, overlap=ov, explicit_stride=None):
                bad.append(f"stride {p} {ov}")
    for _ in range(200):
        h, w = int(rng.integers(1, 3000)), int(rng.integers(1, 3000))
        p = int(rng.choice([64, 128, 384]))
        s = int(rng.integers(1, p + 1))
        sc = (int(rng.integers(1, 9)), int(rng.integers(1, 9)))
        m = rng.random((-(-h // sc[0]), -(-w // sc[1]))) > 0.6 if rng.random() < 0.6 else None
        ours = R._iter_blocks_t((h, w), p, s, m, sc)
        theirs = [(b.y0, b.x0, b.valid_h, b.valid_w) for b in V.iter_blocks((h, w), p, s, m, sc)]
        if ours != theirs:
            bad.append(f"iter_blocks {h} {w} {p} {s}")
    for _ in range(200):
        d = int(rng.integers(1, 70))
        ls = None if rng.random() < 0.3 else int(rng.integers(-d - 3, d + 3))
        le = None if rng.random() < 0.3 else int(rng.integers(-d - 3, d + 3))
        od = int(rng.integers(1, 40))
        for di in ("forward", "reverse"):
            a = R._select_layers_t(d, ls, le, od, di)
            b = V.select_layer_indices(d, layer_start=ls, layer_end=le, output_depth=od, direction=di)
            if not np.array_equal(a, b):
                bad.append(f"layers {d} {ls} {le} {od} {di}")
    for shape in ((17, 384, 384), (17, 128, 128), (8, 8, 9), (5, 6, 7)):
        if tuple(R._mirror_axes_t(shape)) != tuple(V.compute_equal_length_mirror_axes(shape)):
            bad.append(f"mirror {shape}")
    for h, w in ((300, 900), (1000, 1210)):
        for sc in ((1, 1), (4, 4), (8, 3)):
            m = rng.random((h, w)) > 0.97
            a = R._downsample_any_t(m, *sc)
            b = V.downsample_mask_any(m, *sc)
            if not np.array_equal(a, b):
                bad.append(f"downsample {h} {w} {sc}")
    class Flat(torch.nn.Module):                      # [B, 1, Z, H, W] -> [B, 1, H, W]
        def forward(self, t):
            return t.mean(dim=2)

    x = torch.randn(3, 1, 17, 32, 32)
    net = torch.nn.Sequential(torch.nn.Conv3d(1, 1, 3, padding=1), Flat())
    for hw in ((32, 32), (64, 64)):
        lg = torch.randn(3, 1, 16, 16)               # both sigmoid in place: each gets its own copy
        if not torch.equal(R._logits_to_probabilities_t(lg.clone(), image_hw=hw),
                           V.logits_to_probabilities(lg.clone(), image_hw=hw)):
            bad.append(f"probabilities {hw}")
    for tb in (None, 2):
        a = R._predict_tta_t(net, x, tta_axes=(1, 2), tta_batch_size=tb)
        b = V.predict_with_mirror_tta(net, x, tta_axes=(1, 2), tta_batch_size=tb)
        if not torch.equal(a, b):
            bad.append(f"tta {tb}")
    return {"checked": "importance maps, strides, schedules, layer windows, mirror axes, mask pooling, "
                       "probabilities, mirror TTA", "mismatches": bad, "pass": not bad}


def lowres_check(V, work):
    """rv3blend's occupancy builder against villa's on zarr groups with and without a level 3 and a user mask."""
    import numpy as np
    import zarr
    import rv3blend as R
    rng = np.random.default_rng(3)
    bad = []
    for name, levels in (("l0", ("0",)), ("l03", ("0", "1", "3")), ("l02", ("0", "2"))):
        g = zarr.open_group(str(work / f"occ_{name}.zarr"), mode="w")
        h, w = 700, 1000
        for lv in levels:
            f = 2 ** int(lv)
            a = (rng.random((6, -(-h // f), -(-w // f))) > 0.995).astype(np.uint8)
            (g.create_array if hasattr(g, "create_array") else g.create_dataset)(lv, data=a, chunks=a.shape)
        for um in (None, rng.random((h, w)) > 0.999):
            o1, s1 = R._lowres_mask_t(g, h, w, um)
            o2, s2, _ = V.build_lowres_block_mask(g, height=h, width=w, user_mask=um)
            if tuple(s1) != tuple(s2) or (o1 is None) != (o2 is None) or (o1 is not None and not np.array_equal(o1, o2)):
                bad.append(f"lowres {name} mask={um is not None}")
    return {"mismatches": bad, "pass": not bad}


def cmd_harness(args):
    import numpy as np
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    root = build_fake_villa(args.villa_src, work / "fakevilla")
    sys.path.insert(0, str(root))
    import torch
    import rv3blend as R
    R.use_villa(None)
    V = _villa()
    torch.manual_seed(0)
    rec = {"villa_src": str(args.villa_src), "torch": torch.__version__, "threads": torch.get_num_threads(),
           "machine": args.machine}
    fetch = Path(args.villa_src) / "fetch.json"
    if fetch.exists():
        rec["villa_fetch"] = json.loads(fetch.read_text())
    rec["transcriptions"] = transcription_check(V)
    rec["lowres"] = lowres_check(V, work)
    print("TRANSCRIPTIONS " + json.dumps({"pass": rec["transcriptions"]["pass"], "lowres": rec["lowres"]["pass"],
                                          "mismatches": rec["transcriptions"]["mismatches"] + rec["lowres"]["mismatches"]}))
    vol_a = make_volume(work / "vol_a.zarr", 28, 1000, 1210, seed=1)
    vol_b = make_volume(work / "vol_b.zarr", 28, 300, 900, seed=2)
    rec["parity"] = {}
    # gpunorm "1": villa's command with round 5's normalization (the engine's own); "0": villa's own CPU
    # normalize_robust, so a normalization difference shows up too
    for tag, patch, out_stride, inputs, gpunorm in (("p384", 384, 1, [vol_a, vol_b], "1"),
                                                    ("p128s2", 128, 2, [vol_a], "1"),
                                                    ("p384_villanorm", 384, 1, [vol_a, vol_b], "0")):
        ckpt = make_checkpoint(work / f"tiny_{tag.split('_')[0]}.pth", 17, patch, out_stride=out_stride)
        pa = argparse.Namespace(checkpoint=str(ckpt), input=[str(i) for i in inputs], work=str(work / tag),
                                out=str(work / f"parity_{tag}.json"), batch_size=args.batch_size, compile=False,
                                villa_workers=0, repeat=1, timing_size=None, gpunorm=gpunorm, pythonpath=str(root),
                                skip_same_logits=gpunorm == "0")
        cmd_parity(pa)
        rec["parity"][tag] = json.loads(Path(pa.out).read_text())
    ba = argparse.Namespace(out=str(work / "blend.json"), device="cpu", repeat=args.repeat, threads=args.threads,
                            machine=args.machine)
    cmd_blend(ba)
    rec["blend"] = json.loads(Path(ba.out).read_text())
    rec["pass"] = bool(rec["transcriptions"]["pass"] and rec["lowres"]["pass"] and rec["blend"]["pass"]
                       and all(p["pass"] for p in rec["parity"].values()))
    Path(args.out).write_text(json.dumps(rec, indent=1))
    print("HARNESS_DONE " + json.dumps({"pass": rec["pass"], "out": str(args.out)}))
    return 0 if rec["pass"] else 1


# ------------------------------------------------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("parity", help="round 6 against round 5 on real inputs (the GPU check)")
    a.add_argument("--checkpoint", required=True)
    a.add_argument("--input", action="append", required=True, help="a surface volume zarr; repeat for more")
    a.add_argument("--work", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--batch-size", type=int, default=16)
    a.add_argument("--no-compile", dest="compile", action="store_false")
    a.add_argument("--villa-workers", type=int, default=4, help="round 5 command's --num-workers")
    a.add_argument("--repeat", type=int, default=2, help="engine runs per input (the first includes compilation)")
    a.add_argument("--timing-size", type=int, help="add round 5's timing volume: the first input tiled to N x N")
    a.add_argument("--gpunorm", choices=("0", "1"), help="INK_GPU_NORM for the round 5 command (default: its own)")
    a.add_argument("--pythonpath", help="prepended to PYTHONPATH for the round 5 command")
    a.add_argument("--skip-same-logits", action="store_true")
    b = sub.add_parser("blend", help="synthetic probabilities through both blends; CPU timing")
    b.add_argument("--out", required=True)
    b.add_argument("--device", default="cpu")
    b.add_argument("--repeat", type=int, default=3)
    b.add_argument("--threads", type=int, help="torch threads for DeviceBlend on a CPU (villa's numpy blend uses one)")
    b.add_argument("--machine", default="", help="a note on the machine for the record")
    f = sub.add_parser("fetch-villa", help="download villa's source files the harness uses")
    f.add_argument("dir")
    f.add_argument("--commit", default="6723ad15")
    h = sub.add_parser("harness", help="everything on a CPU with a stand-in villa built from its real files")
    h.add_argument("--villa-src", required=True)
    h.add_argument("--work", required=True)
    h.add_argument("--out", required=True)
    h.add_argument("--batch-size", type=int, default=4)
    h.add_argument("--repeat", type=int, default=3)
    h.add_argument("--machine", default="")
    h.add_argument("--threads", type=int, help="torch threads for the blend timing")
    args = p.parse_args(argv)
    if sys.stdout.isatty():                                              # the Scrolls look (AGENTS.md rule 16)
        sys.path.insert(0, str(HERE.parents[1]))
        from kit import termstyle
        termstyle.script()
    return {"parity": cmd_parity, "blend": cmd_blend, "fetch-villa": cmd_fetch_villa, "harness": cmd_harness}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
