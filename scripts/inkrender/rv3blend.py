"""Round 6 of the renderer work: villa's flat ink maps made in one long-lived process, blended on the GPU.

For our PyTorch CUDA recipes on Hugging Face GPU Jobs; without CUDA the engine runs eager on the CPU (tests, CPU checks).

    import rv3blend
    eng = rv3blend.Engine.from_checkpoint("reader-v3.pth")      # villa's model, loaded (and compiled) once
    maps = eng.run(volume, [(first, +1), (first + 16, -1)])       # one uint8 [H, W] map per window
    maps, cover = eng.run(volume, windows, coverage=True)         # and where any tile landed (bool [H, W])

    python rv3blend.py INPUT CHECKPOINT OUTPUT [villa's flags]   the same maps as villa's flat inference command
    python rv3blend.py --jobs JOBS.json [flags]                   many maps, one model load, reads and writes overlapped

The command is not a full drop-in for villa's: it has no --num-workers or --prefetch-factor (no loader), takes one
surface volume per INPUT (no folder of volumes; use --jobs), and its --batch-size defaults to 16 (villa's to 1).

Round 5 (22 October 2026, one B300) moved villa's per-tile robust
normalization onto the GPU and made Reader V3's real maps 2.70 times faster (gpunorm_infer.py). Its log named the
next lever: villa's command still starts a process, loads and compiles the model and starts a CPU loader for every
map, copies every batch of probabilities back to the host and blends it tile by tile in numpy into zarr chunk
buffers. This module is round 6, on the design of inkrs (praveenperera/inkrs): one process holds the model; the
scan window is read once and sent to the GPU once; every window (depth and direction) is cut, normalized, run and
blended there; only the finished uint8 map comes back, and a writer thread saves it while the next map computes.
The call shape is inkrs-style: an engine loaded once from a checkpoint, then run(volume, windows).

Volume: a uint8 numpy array [Z, H, W] or a zarr path or array (villa's rule for the depth axis: the shortest one).
Windows: (first_layer, step) with step +1 (forward) or -1 (reverse) gives first, first + step, ... for the model's
depth (17 for Reader V3), all inside the volume; villa's --layer-start/--layer-end/--direction windows are
`villa_windows(...)`. A window may also be an explicit list of layers, which may be shorter than the model's depth
(centred among zero layers, as villa's reader does).

Same map as villa (vesuvius/src/vesuvius/ink_detection/inference/infer.py at 6723ad15; unchanged on villa main of
13 November 2026 for everything below except the region-of-interest option, which this module does not offer):
- tiles: patch P from the checkpoint, stride round(P * (1 - overlap)) (overlap 0.5: 192 for 384 px, 64 for 128 px),
  positions 0, s, 2s, ... plus a last one flush with the far edge; blocks with no low-resolution occupancy (or no
  mask pixel) are not scheduled, and a tile whose raw values are all zero is skipped; with fewer pixels than P the
  tile is zero-padded;
- normalization: tifxyz_robust by rv3gpunorm.robust_normalize_u8 on the device (round 5's GPU normalization; the same
  floats as villa's normalize_robust except on tiles whose median absolute deviation is 0, where its fallback
  standard deviation comes from a float64 histogram and villa's from float32 np.std, so the last bit can differ: an
  independent review measured 1 of 28 reverse tiles differing and, against villa's own CPU normalization, 2 pixels
  1 grey level apart), divide_255 as villa's x * (1/255) in float32;
- model: villa's own, under torch.inference_mode and, on CUDA only, torch.autocast with the checkpoint's dtype;
  probabilities by villa's logits_to_probabilities (float32 sigmoid, bilinear back to P) or its mirror TTA;
- blend: villa's floored Hann window (torch.hann_window(P, periodic=False) outer product, divided by its maximum,
  floored at 0.001), or its Gaussian or constant one; float32 sums of probability x weight and of weight, added
  tile after tile in villa's order (each pixel's additions in the same order, so the sums are the same floats);
- map: probability sum / weight sum where weight > float32(1e-6) (elsewhere the sum is kept, 0 where no tile
  landed), clipped to 0..1, times 255, truncated to uint8, as villa's iter_probability_tiles.
Where villa's `vesuvius` package is importable its own functions are used for the window, the stride, the schedule,
the occupancy and the probabilities; otherwise the transcriptions below (checked against villa's source by
rv3blend_check.py). Batches are villa's by default (each run of `batch_size` scheduled blocks, minus the skipped
ones, as villa's loader hands them to the model), so a compiled model sees villa's batch shapes; batching="packed"
fills every batch with kept tiles instead (faster on sparse maps; the map can differ in float rounding only).

Not here: villa's multi-GPU DataParallel (one device per engine), region-of-interest options, non-uint8 volumes
(use gpunorm_infer.py). Parity bar and the GPU check: rv3blend_check.py; results: docs/tools/inkrender.md
(round 6). Tests: tests/test_rv3blend.py.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import itertools
import json
import math
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402

import rv3gpunorm  # noqa: E402

ROBUST, DIVIDE = "tifxyz_robust", "divide_255"
DEFAULT_OVERLAP = 0.5
HANN_FLOOR = 0.001
WEIGHT_EPS = float(np.float32(1e-6))          # villa compares a float32 weight with 1e-6, which numpy makes float32
OCCUPANCY_LEVEL = "3"                          # villa's DEFAULT_OCCUPANCY_SCAN_LEVEL

# ---------------------------------------------------------------------------------------------------------- villa
_VILLA = None


def villa():
    """villa's flat inference module when its `vesuvius` package is importable (or one set by use_villa), else None."""
    global _VILLA
    if _VILLA is None:
        try:
            from vesuvius.ink_detection.inference import infer as mod
        except Exception:                                                    # noqa: BLE001
            mod = False
        _VILLA = mod
    return _VILLA or None


def use_villa(module):
    """Take this module's functions as villa's (the check passes villa's own); False forces the transcriptions,
    None goes back to importing villa when first needed."""
    global _VILLA
    _VILLA = module


def _importance_map_t(patch_size, mode, sigma_scale=0.125):
    """villa compute_importance_map_2d, transcribed."""
    ph, pw = (int(v) for v in patch_size)
    if ph <= 0 or pw <= 0:
        raise ValueError(f"patch_size must be positive, got {patch_size!r}")
    mode = str(mode).strip().lower()
    if mode == "constant":
        return torch.ones((ph, pw), dtype=torch.float32)
    if mode == "hann":
        w = torch.outer(torch.hann_window(ph, periodic=False, dtype=torch.float32),
                        torch.hann_window(pw, periodic=False, dtype=torch.float32))
        w /= torch.clamp(w.max(), min=torch.finfo(w.dtype).eps)
        return torch.clamp(w, min=HANN_FLOOR)
    if mode != "gaussian":
        raise ValueError(f"Unsupported flat blend mode {mode!r}")
    sy, sx = max(ph * float(sigma_scale), 1e-6), max(pw * float(sigma_scale), 1e-6)
    cy = torch.arange(ph, dtype=torch.float32) - (ph - 1) / 2
    cx = torch.arange(pw, dtype=torch.float32) - (pw - 1) / 2
    gy, gx = torch.meshgrid(cy, cx, indexing="ij")
    w = torch.exp(-0.5 * ((gy / sy) ** 2 + (gx / sx) ** 2))
    w /= torch.clamp(w.max(), min=torch.finfo(w.dtype).eps)
    return torch.clamp(w, min=torch.finfo(w.dtype).eps)


def importance_map(patch, mode):
    """villa's blend window for a square patch: a float32 [P, P] CPU tensor."""
    v = villa()
    f = v.compute_importance_map_2d if v else _importance_map_t
    return f(patch_size=(int(patch), int(patch)), mode=mode)


def _stride_t(patch_size, overlap, explicit_stride):
    """villa resolve_patch_stride, transcribed."""
    patch_size = int(patch_size)
    if explicit_stride is not None:
        stride = int(explicit_stride)
        if not 1 <= stride <= patch_size:
            raise ValueError(f"--stride must be in [1, {patch_size}], got {stride}")
        return stride
    overlap = float(overlap)
    if not 0.0 <= overlap < 1.0:
        raise ValueError(f"--overlap must be in [0, 1), got {overlap}")
    return max(1, int(round(patch_size * (1.0 - overlap))))


def patch_stride(patch, overlap=DEFAULT_OVERLAP, stride=None):
    v = villa()
    f = v.resolve_patch_stride if v else _stride_t
    return f(patch_size=int(patch), overlap=overlap, explicit_stride=stride)


def blend_mode_for(mode, stride, patch):
    """villa's 'auto': constant without overlap, Hann with it."""
    mode = str(mode)
    return ("constant" if stride >= patch else "hann") if mode == "auto" else mode


def _positions_t(length, patch, stride):
    """villa _sliding_positions_1d, transcribed."""
    if length <= patch:
        return [0]
    pos = list(range(0, length - patch + 1, max(1, stride)))
    if pos[-1] != length - patch:
        pos.append(length - patch)
    return pos


def _iter_blocks_t(image_shape, patch_size, stride, mask_lowres=None, occupancy_scale=(1, 1)):
    """villa iter_blocks (no region of interest), transcribed; blocks as (y0, x0, valid_h, valid_w)."""
    height, width = (int(v) for v in image_shape)
    sy, sx = (max(1, int(v)) for v in occupancy_scale)
    blocks = []
    for y0 in _positions_t(height, patch_size, stride):
        vh = min(patch_size, height - y0)
        for x0 in _positions_t(width, patch_size, stride):
            vw = min(patch_size, width - x0)
            if mask_lowres is not None:
                ly0, lx0 = y0 // sy, x0 // sx
                ly1 = max(ly0 + 1, math.ceil((y0 + vh) / sy))
                lx1 = max(lx0 + 1, math.ceil((x0 + vw) / sx))
                if not mask_lowres[ly0:ly1, lx0:lx1].any():
                    continue
            blocks.append((y0, x0, vh, vw))
    return blocks


def schedule(height, width, patch, stride, occupancy=None, occupancy_scale=(1, 1)):
    """villa's block schedule, in villa's order: a list of (y0, x0, valid_h, valid_w)."""
    v = villa()
    if v:
        return [(int(b.y0), int(b.x0), int(b.valid_h), int(b.valid_w))
                for b in v.iter_blocks((height, width), patch, stride, occupancy, occupancy_scale)]
    return _iter_blocks_t((height, width), patch, stride, occupancy, occupancy_scale)


def _downsample_any_t(mask, sy, sx):
    mask = np.asarray(mask, dtype=bool)
    if (sy, sx) == (1, 1):
        return mask
    ph, pw = (-mask.shape[0]) % sy, (-mask.shape[1]) % sx
    if ph or pw:
        mask = np.pad(mask, ((0, ph), (0, pw)), constant_values=False)
    return mask.reshape(mask.shape[0] // sy, sy, mask.shape[1] // sx, sx).any(axis=(1, 3))


def _choose_level_t(root, preferred):
    keys = [str(k) for k in root.array_keys()]
    if not keys:
        raise ValueError("No arrays found in Zarr group for occupancy scan")
    if preferred in keys:
        return root[preferred]
    numeric = [k for k in keys if k.isdigit()]
    if numeric and preferred.isdigit():
        return root[min(numeric, key=lambda k: (abs(int(k) - int(preferred)), int(k)))]
    return root[sorted(keys)[0]]


def _lowres_mask_t(root, height, width, user_mask):
    """villa build_lowres_block_mask, transcribed: (occupancy or None, (scale_y, scale_x))."""
    if hasattr(root, "shape"):
        occupancy, oh, ow = None, height, width
    else:
        arr = _choose_level_t(root, OCCUPANCY_LEVEL)
        shape = tuple(int(v) for v in arr.shape)
        values = np.asarray(arr[:])
        if len(shape) == 2:
            occupancy = values != 0
        elif len(shape) == 3:
            occupancy = np.any(values != 0, axis=0 if int(np.argmin(shape)) == 0 else 2)
        else:
            raise ValueError(f"Occupancy array must be rank 2 or 3, got {shape!r}")
        oh, ow = occupancy.shape
    sy, sx = max(1, int(round(height / max(1, oh)))), max(1, int(round(width / max(1, ow))))
    if user_mask is not None:
        pooled = _downsample_any_t(user_mask, sy, sx)
        occupancy = pooled if occupancy is None else np.logical_and(occupancy, pooled)
    return occupancy, (sy, sx)


def lowres_mask(root, height, width, user_mask=None):
    v = villa()
    if v:
        occ, scale, _ = v.build_lowres_block_mask(root, height=height, width=width, user_mask=user_mask)
        return occ, tuple(int(s) for s in scale)
    return _lowres_mask_t(root, height, width, user_mask)


def _select_layers_t(depth, layer_start, layer_end, output_depth, direction):
    """villa select_layer_indices (center crop, upper centre for even excess; reverse flips), transcribed."""
    depth = int(depth)
    start = 0 if layer_start is None else int(layer_start)
    stop = depth if layer_end is None else int(layer_end)
    if start < 0:
        start += depth
    if stop < 0:
        stop += depth
    start, stop = max(0, start), min(depth, stop)
    if stop <= start:
        start, stop = 0, depth
    idx = np.arange(start, stop, dtype=np.int64)
    if idx.size > output_depth:
        s = idx.size // 2 - output_depth // 2
        idx = idx[s:s + output_depth]
    return idx[::-1] if direction == "reverse" else idx


def villa_windows(depth, input_depth, layer_start=None, layer_end=None, direction="both"):
    """The windows villa's command makes for --layer-start/--layer-end/--direction: [(direction, layers), ...]."""
    dirs = ("forward", "reverse") if direction == "both" else (direction,)
    v = villa()
    out = []
    for d in dirs:
        if v:
            idx = v.select_layer_indices(depth, layer_start=layer_start, layer_end=layer_end,
                                         output_depth=input_depth, direction=d)
        else:
            idx = _select_layers_t(depth, layer_start, layer_end, input_depth, d)
        out.append((d, np.asarray(idx, dtype=np.int64)))
    return out


def window_layers(window, depth, input_depth):
    """Source layers of one window in the order the model sees them (int64 array, at most input_depth long). A tuple
    of two ints is (first, step); a list or array is the layers themselves."""
    if isinstance(window, tuple) and len(window) == 2 and all(isinstance(v, (int, np.integer)) for v in window):
        first, step = int(window[0]), int(window[1])
        if step not in (1, -1):
            raise ValueError(f"window {window!r}: step must be +1 or -1")
        idx = first + step * np.arange(int(input_depth), dtype=np.int64)
    else:
        idx = np.asarray(window, dtype=np.int64).reshape(-1)
        if idx.size == 0 or idx.size > input_depth:
            raise ValueError(f"window of {idx.size} layers for a model of depth {input_depth}")
    if idx.min() < 0 or idx.max() >= depth:
        raise ValueError(f"window {window!r} needs layers {int(idx.min())}..{int(idx.max())}; the volume has 0..{depth - 1}")
    return idx


def _mirror_axes_t(shape):
    """villa compute_equal_length_mirror_axes, transcribed."""
    shape = tuple(int(v) for v in shape)
    by = {}
    for axis, n in enumerate(shape):
        by.setdefault(n, []).append(axis)
    return tuple(a for axes in by.values() if len(axes) > 1 for a in axes)


def _logits_to_probabilities_t(logits, *, image_hw):
    """villa logits_to_probabilities, transcribed."""
    if logits.ndim != 4:
        raise ValueError(f"Flat model logits must have shape [B,C,H,W], got {tuple(logits.shape)}")
    p = logits.float().sigmoid_()
    if p.shape[-2:] != image_hw:
        p = F.interpolate(p, size=image_hw, mode="bilinear", align_corners=False)
    return p


def _predict_tta_t(model, x, *, tta_axes, tta_batch_size):
    """villa predict_with_mirror_tta (with inference_runtime's iter_mirror_axes and flip_spatial), transcribed."""
    variants = [a for n in range(len(tta_axes) + 1) for a in itertools.combinations(tuple(tta_axes), n)]
    hw = tuple(int(v) for v in x.shape[-2:])
    flip = (lambda t, axes: t if not axes else torch.flip(t, dims=[int(a) + 2 for a in axes]))
    if len(variants) == 1:
        return _logits_to_probabilities_t(model(x), image_hw=hw)
    b = int(x.shape[0])
    per = len(variants) if tta_batch_size is None else min(int(tta_batch_size), len(variants))
    total = None
    for s in range(0, len(variants), per):
        sel = variants[s:s + per]
        p = _logits_to_probabilities_t(model(torch.cat([flip(x, a) for a in sel])), image_hw=hw)
        p = p.reshape(len(sel), b, *p.shape[1:])
        for i, axes in enumerate(sel):
            dims = [2 if int(a) == 1 else 3 for a in axes if int(a) in {1, 2}]
            r = p[i] if not dims else torch.flip(p[i], dims)
            total = r if total is None else total + r
    return total / float(len(variants))


# ---------------------------------------------------------------------------------------------------------- blend
class DeviceBlend:
    """villa's ChunkAccumulator and iter_probability_tiles, on one device.

    psum and wsum are float32 [H, W] buffers on the device. add() takes a batch of probability tiles (float32
    [B, P, P] on the device, in villa's tile order) and adds probability x weight and weight tile after tile, so every
    pixel receives its additions in villa's order and the sums are villa's floats (IEEE float32 multiply and add are
    exactly rounded on the CPU and on CUDA; nothing here is fused). villa adds into per-chunk buffers and flushes
    them to zarr; the chunking changes no value. Two small kernels a tile (one for each sum) and one product kernel a
    batch: Reader V3's 384 px tiles take about a millisecond each on the network (round 4b: 958 a second on a B300),
    so the blend's launches are about 1 % of that and never wait for the host."""

    def __init__(self, height, width, weight_map, *, device, mask=None):
        self.h, self.w = int(height), int(width)
        self.device = torch.device(device)
        self.psum = torch.zeros((self.h, self.w), dtype=torch.float32, device=self.device)
        self.wsum = torch.zeros((self.h, self.w), dtype=torch.float32, device=self.device)
        self.wmap = torch.as_tensor(weight_map, dtype=torch.float32).to(self.device)
        self.p = int(self.wmap.shape[-1])
        self.mask = None if mask is None else torch.as_tensor(np.asarray(mask, np.float32)).to(self.device)
        self.tiles = 0

    def add(self, probs, blocks):
        """probs: float32 [B, P, P] on the device; blocks: B (y0, x0, valid_h, valid_w), in villa's order."""
        if probs.dtype != torch.float32 or probs.dim() != 3 or probs.shape[0] != len(blocks):
            raise ValueError(f"probabilities {tuple(probs.shape)} {probs.dtype} for {len(blocks)} blocks")
        p = self.p
        full = self.mask is None and all(vh == p and vw == p for _, _, vh, vw in blocks)
        prod = probs * self.wmap if full else None                 # villa: tile[source] * weights, one product each
        for b, (y0, x0, vh, vw) in enumerate(blocks):
            w = self.wmap[:vh, :vw]
            if self.mask is not None:
                w = w * self.mask[y0:y0 + vh, x0:x0 + vw]          # villa: weight_map * mask, then the product
            tp = prod[b] if full else probs[b, :vh, :vw] * w
            self.psum[y0:y0 + vh, x0:x0 + vw] += tp
            self.wsum[y0:y0 + vh, x0:x0 + vw] += w
        self.tiles += len(blocks)

    def encode(self):
        return encode(self.psum, self.wsum)

    def coverage(self):
        return self.wsum > WEIGHT_EPS


def encode(psum, wsum):
    """villa iter_probability_tiles on any device: sum / weight where weight > float32(1e-6) (else the sum), clipped
    to 0..1, times 255, truncated to uint8."""
    have = wsum > WEIGHT_EPS
    p = psum / torch.where(have, wsum, torch.ones_like(wsum))     # x / 1 is x: the kept sum where weight is too small
    return p.clamp_(0, 1).mul_(255).to(torch.uint8)


# ---------------------------------------------------------------------------------------------------------- volume
class Source:
    """A volume as villa opens it: shape (Z, H, W), the root that holds its occupancy pyramid, and a layer reader."""

    def __init__(self, volume, resolution="0"):
        v = villa()
        self.name = str(volume) if isinstance(volume, (str, Path)) else type(volume).__name__
        if isinstance(volume, (str, Path)):
            if v:
                root = v.open_volume_root(volume)
                res = "0" if hasattr(root, "shape") else str(resolution)
                arr = v.select_volume_level(root, res, source=str(volume))
            else:
                import zarr
                root = zarr.open(str(volume), mode="r")
                arr = root if hasattr(root, "shape") else root[str(resolution)]
        else:
            root = arr = volume
        shape = tuple(int(s) for s in arr.shape)
        if len(shape) != 3:
            raise ValueError(f"Flat input array must be rank 3, got {shape!r}")
        self.root, self.array = root, arr
        self.depth_first = int(np.argmin(shape)) == 0
        self.shape = shape if self.depth_first else (shape[2], shape[0], shape[1])
        chunks = tuple(int(c) for c in (getattr(arr, "chunks", None) or shape))
        self.chunks = chunks[1:] if self.depth_first else chunks[:2]
        self.dtype = np.dtype(arr.dtype)

    def layers(self, z0, z1):
        """uint8 [z1 - z0, H, W] of layers z0..z1 - 1."""
        a = np.asarray(self.array[z0:z1] if self.depth_first else np.moveaxis(np.asarray(self.array[:, :, z0:z1]), -1, 0))
        if a.dtype != np.uint8:
            raise TypeError(f"rv3blend takes uint8 volumes (got {a.dtype}); use gpunorm_infer.py for others")
        return np.ascontiguousarray(a)


def load_mask(path, shape):
    """villa load_grayscale_mask: a nonzero-foreground TIFF, cropped or padded at the top left (bool [H, W])."""
    v = villa()
    if v:
        return v.load_grayscale_mask(Path(path), tuple(shape))
    import tifffile
    image = np.squeeze(np.asarray(tifffile.imread(path)))
    if image.ndim == 3:
        image = image[..., 0]
    out = np.zeros(shape, dtype=bool)
    h, w = min(shape[0], image.shape[0]), min(shape[1], image.shape[1])
    out[:h, :w] = image[:h, :w] != 0
    return out


MAX_MAP_PIXELS = 1 << 30          # 32768 x 32768: above this, cut the volume into pieces first


def check_size(shape, *, device=None, free_bytes=None):
    """Refuse a map too large for one engine run: over MAX_MAP_PIXELS, or (on CUDA) more device memory than is free
    for the volume's layers, two float32 sums, the uint8 map and its coverage. Returns the estimated bytes."""
    z, h, w = (int(v) for v in shape)
    if h * w > MAX_MAP_PIXELS:
        raise ValueError(f"map of {h} x {w} is over {MAX_MAP_PIXELS} pixels; run it in pieces")
    need = z * h * w + h * w * (4 + 4 + 1 + 1)
    if free_bytes is None and device is not None and torch.device(device).type == "cuda":
        free_bytes = torch.cuda.mem_get_info(torch.device(device))[0]
    if free_bytes is not None and need > free_bytes:
        raise ValueError(f"map of {z} x {h} x {w} needs about {need / 2**30:.1f} GiB on the device, "
                         f"{free_bytes / 2**30:.1f} GiB free; run it in pieces")
    return need


class Prepared:
    """CPU-side work for one run (read, schedule, occupancy), so it can be done on a thread while the GPU works."""

    def __init__(self, engine, volume, windows, *, resolution="0", mask=None):
        t0 = time.perf_counter()
        src = Source(volume, resolution)
        z, h, w = src.shape
        self.name, self.shape, self.chunks = src.name, (z, h, w), src.chunks
        self.windows = list(windows)
        self.layer_sets = [window_layers(win, z, engine.input_depth) for win in self.windows]
        self.mask = None
        if mask is not None:
            self.mask = load_mask(mask, (h, w)) if isinstance(mask, (str, Path)) else np.asarray(mask, dtype=bool)
            if self.mask.shape != (h, w):
                raise ValueError(f"mask {self.mask.shape} for a volume of {(h, w)}")
        occ, scale = lowres_mask(src.root, h, w, self.mask)
        self.blocks = schedule(h, w, engine.patch, engine.stride, occ, scale)
        used = np.concatenate(self.layer_sets)
        self.z0, self.z1 = int(used.min()), int(used.max()) + 1
        self.host = src.layers(self.z0, self.z1)
        self.read_s = time.perf_counter() - t0


# ---------------------------------------------------------------------------------------------------------- engine
class Engine:
    """One model on one device, kept across maps. run() makes every window of a volume and returns uint8 maps."""

    def __init__(self, model, *, patch_size, input_depth, preprocessing=ROBUST, amp_dtype=None, device=None,
                 batch_size=16, overlap=DEFAULT_OVERLAP, stride=None, blend_mode="auto", tta_mirror=False,
                 tta_batch_size=None, batching="villa"):
        if preprocessing not in (ROBUST, DIVIDE):
            raise ValueError(f"Unsupported flat preprocessing {preprocessing!r}")
        if batching not in ("villa", "packed"):
            raise ValueError(f"batching must be 'villa' or 'packed', got {batching!r}")
        self.model = model
        self.patch, self.input_depth = int(patch_size), int(input_depth)
        self.preprocessing, self.amp_dtype = preprocessing, amp_dtype
        self.device = torch.device(device) if device is not None else _default_device()
        self.batch_size, self.batching = int(batch_size), batching
        self.stride = patch_stride(self.patch, overlap, stride)
        self.blend_mode = blend_mode_for(blend_mode, self.stride, self.patch)
        self.wmap = importance_map(self.patch, self.blend_mode)
        v = villa()
        mirror = v.compute_equal_length_mirror_axes if v else _mirror_axes_t
        self.tta_axes = tuple(mirror((self.input_depth, self.patch, self.patch))) if tta_mirror else ()
        self.tta_batch_size = tta_batch_size
        self.writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rv3blend-write")
        self.stats = {}

    @classmethod
    def from_checkpoint(cls, checkpoint, *, gpus=None, compile_model=True, compile_mode="reduce-overhead",
                        amp_dtype="auto", **kw):
        """villa's model from a checkpoint (weights-only load, as safe_infer.py), prepared as villa's command does on
        CUDA (its device choice, its torch.compile); without CUDA, eager on the CPU."""
        v = villa()
        if not v:
            raise SystemExit("Engine.from_checkpoint needs villa's vesuvius package (vesuvius.ink_detection.inference)")
        if "device" in kw:
            raise TypeError("from_checkpoint takes the device from villa (--gpus or its accelerator); use gpus=")
        _install_weights_only_loader(v)
        if hasattr(torch, "set_float32_matmul_precision"):
            torch.set_float32_matmul_precision("high")                   # as villa's main
        args = argparse.Namespace(checkpoint=Path(checkpoint), amp_dtype=amp_dtype)
        cfg = v.configure_model(args)
        gpu_ids = v.parse_gpu_ids(gpus) if gpus else ()
        if len(gpu_ids) > 1:
            raise ValueError("rv3blend runs one device per engine; give one --gpus id")
        if torch.cuda.is_available() or gpu_ids:                         # villa's own move and compile, on CUDA
            model, device = v.prepare_model_for_inference(cfg.model, gpu_ids=gpu_ids, compile_model=compile_model,
                                                          compile_mode=compile_mode)
        else:                                                            # no CUDA: eager on the CPU (tests, checks)
            model, device = cfg.model.to("cpu").eval(), torch.device("cpu")
        return cls(model, patch_size=cfg.patch_size, input_depth=cfg.input_depth, preprocessing=cfg.preprocessing,
                   amp_dtype=cfg.amp_dtype, device=device, **kw)

    def prepare(self, volume, windows, *, resolution="0", mask=None):
        return Prepared(self, volume, windows, resolution=resolution, mask=mask)

    def run(self, volume, windows, *, coverage=False, sink=None, resolution="0", mask=None):
        """Maps of every window: a list of uint8 [H, W] arrays, or (maps, coverages) with coverage=True. With a sink,
        sink(i, window, map, coverage or None) runs on the writer thread as each map arrives, while the next one
        computes, and run returns None: the engine keeps no map once its sink has taken it."""
        prep = volume if isinstance(volume, Prepared) else self.prepare(volume, windows, resolution=resolution, mask=mask)
        futures = self.submit(prep, coverage=coverage, sink=sink)
        results = [f.result() for f in futures]
        if sink is not None:
            return None
        maps = [r[0] for r in results]
        return (maps, [r[1] for r in results]) if coverage else maps

    def submit(self, prep, *, coverage=False, sink=None):
        """Queue every window of a prepared volume; returns one future per window of (map, coverage or None), or of
        None with a sink (the map and its pinned host buffer are released once the sink has run)."""
        t0 = time.perf_counter()
        z, h, w = prep.shape
        p, dev = self.patch, self.device
        hp, wp = max(h, p), max(w, p)                                    # villa zero-pads a tile past a short edge
        check_size((prep.z1 - prep.z0, hp, wp), device=dev)
        futures, model_tiles, batches = [], 0, 0
        with torch.inference_mode():
            vol = torch.from_numpy(prep.host)
            if (hp, wp) != (h, w):
                vol = F.pad(vol, (0, wp - w, 0, hp - h))
            vol = vol.to(dev)
            up_s = time.perf_counter() - t0
            keep = self._keep(vol, prep, h, w)
            for i, layers in enumerate(prep.layer_sets):
                win = self._window(vol, layers - prep.z0)
                blend = DeviceBlend(h, w, self.wmap, device=dev, mask=prep.mask)
                for batch in self._batches(prep.blocks, keep[i]):
                    x = torch.stack([win[:, y0:y0 + p, x0:x0 + p] for y0, x0, _, _ in batch]).unsqueeze(1)
                    blend.add(self._probabilities(x)[:, 0], batch)
                    model_tiles += len(batch)
                    batches += 1
                out = blend.encode()
                cov = blend.coverage() if coverage else None
                futures.append(self._hand_over(i, prep.windows[i], out, cov, sink))
                del win, blend
        self.stats = {"volume": prep.name, "shape": list(prep.shape), "windows": len(prep.layer_sets),
                      "scheduled": len(prep.blocks), "model_tiles": model_tiles, "batches": batches,
                      "read_s": round(prep.read_s, 3), "upload_s": round(up_s, 3),
                      "queued_s": round(time.perf_counter() - t0, 3), "device": str(dev)}
        return futures

    def _keep(self, vol, prep, h, w):
        """[windows, blocks] bool on the host: the tile has a nonzero raw value in the window's layers (villa's
        nonempty test); one host sync for the whole run."""
        if not prep.blocks:
            return np.zeros((len(prep.layer_sets), 0), dtype=bool)
        b = torch.as_tensor(np.asarray(prep.blocks, dtype=np.int64)).to(vol.device)
        y0, x0 = b[:, 0], b[:, 1]
        y1, x1 = y0 + b[:, 2], x0 + b[:, 3]
        idt = torch.int32 if h * w < 2 ** 31 else torch.int64
        out = []
        for layers in prep.layer_sets:
            occ = (vol[torch.as_tensor(layers - prep.z0).to(vol.device), :h, :w] != 0).any(0)
            ii = F.pad(occ.to(idt).cumsum(0).cumsum(1), (1, 0, 1, 0))
            out.append((ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]) > 0)
        return torch.stack(out).cpu().numpy()

    def _window(self, vol, rel):
        """[D, H, W] uint8 on the device: the window's layers, a short one centred among zero layers (villa's reader)."""
        idx = torch.as_tensor(rel).to(vol.device)
        if rel.size == self.input_depth:
            return vol.index_select(0, idx)
        win = torch.zeros((self.input_depth,) + tuple(vol.shape[1:]), dtype=vol.dtype, device=vol.device)
        s = (self.input_depth - rel.size) // 2
        win[s:s + rel.size] = vol.index_select(0, idx)
        return win

    def _batches(self, blocks, keep):
        bs = self.batch_size
        if self.batching == "villa":                                     # villa's loader batches, minus skipped tiles
            for s in range(0, len(blocks), bs):
                kept = [blocks[j] for j in range(s, min(s + bs, len(blocks))) if keep[j]]
                if kept:
                    yield kept
        else:
            kept = [b for b, k in zip(blocks, keep) if k]
            for s in range(0, len(kept), bs):
                yield kept[s:s + bs]

    def _probabilities(self, x):
        """[B, 1, D, P, P] uint8 tiles -> float32 [B, C, P, P] probabilities, as villa's run_block_inference."""
        if self.preprocessing == ROBUST:
            x = rv3gpunorm.robust_normalize_u8(x)
        else:
            x = x.to(torch.float32).mul_(1.0 / 255.0)
        amp = torch.autocast("cuda", dtype=self.amp_dtype) if self.device.type == "cuda" else nullcontext()
        v = villa()
        with amp:
            if self.tta_axes:
                f = v.predict_with_mirror_tta if v else _predict_tta_t
                return f(self.model, x, tta_axes=self.tta_axes, tta_batch_size=self.tta_batch_size)
            f = v.logits_to_probabilities if v else _logits_to_probabilities_t
            return f(self.model(x), image_hw=tuple(int(s) for s in x.shape[-2:]))

    def _hand_over(self, i, window, out, cov, sink):
        """Copy the finished map to the host without stopping the device queue; the writer thread waits for it."""
        if out.device.type == "cuda":
            host = torch.empty(out.shape, dtype=out.dtype, pin_memory=True)
            host.copy_(out, non_blocking=True)
            hcov = None
            if cov is not None:
                hcov = torch.empty(cov.shape, dtype=cov.dtype, pin_memory=True)
                hcov.copy_(cov, non_blocking=True)
            ev = torch.cuda.Event()
            ev.record(torch.cuda.current_stream(out.device))
        else:
            host, hcov, ev = out.cpu(), (None if cov is None else cov.cpu()), None

        def finish():
            if ev is not None:
                ev.synchronize()
            m = host.numpy()
            c = None if hcov is None else hcov.numpy()
            if sink is not None:
                sink(i, window, m, c)
                return None
            return m, c

        return self.writer.submit(finish)


def _default_device():
    """CUDA when present (Hugging Face GPU Jobs), else the CPU (tests and CPU checks)."""
    return torch.device("cuda") if torch.cuda.is_available() else torch.device("cpu")


def _install_weights_only_loader(v):
    """safe_infer.py's loader: checkpoints load with torch's weights-only unpickler."""
    try:
        from vesuvius.ink_detection.models import checkpoint
    except ImportError:                                                  # a stand-in villa (tests)
        checkpoint = None

    def safe_load_checkpoint(path, *a, **k):
        resolve = getattr(checkpoint, "resolve_checkpoint_path", None)
        return torch.load(str(resolve(path) if resolve else path), map_location="cpu", weights_only=True)

    if checkpoint is not None:
        checkpoint.load_checkpoint = safe_load_checkpoint
    v.load_checkpoint = safe_load_checkpoint


# ---------------------------------------------------------------------------------------------------------- writing
def tiff_tile_shape(patch, chunks):
    """villa's TIFF tile: the patch when it is a multiple of 16, else the input's chunks."""
    return (patch, patch) if patch % 16 == 0 else tuple(int(c) for c in chunks)


def write_tiff(path, image, tile_shape):
    """One tiled, LZW, BigTIFF uint8 map with villa's write_output_tiff options."""
    import tifffile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    tifffile.imwrite(tmp, image, dtype=np.uint8, compression="lzw", tile=tuple(int(v) for v in tile_shape),
                     bigtiff=True, metadata=None, software="scripts/inkrender/rv3blend.py")
    os.replace(tmp, path)


def output_path(output, direction, requested):
    """villa resolve_single_output_path: only a two-direction run's reverse map gets the _reverse suffix."""
    output = Path(output)
    if requested != "both" or direction == "forward":
        return output
    return output.with_name(f"{output.stem}_{direction}{output.suffix}")


# ---------------------------------------------------------------------------------------------------------- command
def parse_args(argv):
    p = argparse.ArgumentParser(description="villa's flat ink maps, one process, blended on the GPU (round 6)")
    p.add_argument("input", nargs="?")
    p.add_argument("checkpoint", nargs="?")
    p.add_argument("output", nargs="?")
    p.add_argument("--jobs", help="JSON list of {input, output, [direction, layer_start, layer_end, mask_path, "
                                  "resolution]}; one checkpoint (positional or --checkpoint-path) for all")
    p.add_argument("--checkpoint-path")
    p.add_argument("--mask-path")
    p.add_argument("--resolution", default="0")
    p.add_argument("--overlap", type=float, default=DEFAULT_OVERLAP)
    p.add_argument("--stride", type=int)
    p.add_argument("--blend-mode", choices=("auto", "constant", "gaussian", "hann"), default="auto")
    p.add_argument("--layer-start", type=int)
    p.add_argument("--layer-end", type=int)
    p.add_argument("--batch-size", type=int, default=16, help="tiles per model call (villa's default is 1)")
    p.epilog = ("Not a full drop-in for villa's command: no --num-workers or --prefetch-factor, one volume per INPUT "
                "(no folders; use --jobs), --batch-size 16 by default (villa: 1).")
    p.add_argument("--batching", choices=("villa", "packed"), default="villa")
    p.add_argument("--direction", choices=("forward", "reverse", "both"), default="forward")
    p.add_argument("--amp-dtype", choices=("auto", "default", "fp16", "bf16"), default="auto")
    p.add_argument("--tta-mirror", action="store_true")
    p.add_argument("--tta-batch-size", type=int)
    p.add_argument("--gpus")
    p.add_argument("--compile-mode", default="reduce-overhead")
    p.add_argument("--no-compile", dest="compile_model", action="store_false")
    p.add_argument("--json", action="store_true", help="print only the JSON record")
    a = p.parse_args(argv)
    if a.jobs is None and not (a.input and a.checkpoint and a.output):
        p.error("give INPUT CHECKPOINT OUTPUT, or --jobs JOBS.json with a checkpoint")
    if a.batch_size <= 0:
        p.error("--batch-size must be positive")
    return a


def _jobs(a):
    if a.jobs is None:
        return [{"input": a.input, "output": a.output}], a.checkpoint
    jobs = json.loads(Path(a.jobs).read_text())
    ckpt = a.checkpoint_path or a.checkpoint or a.input
    if not ckpt:
        raise SystemExit("--jobs needs the checkpoint: --checkpoint-path CKPT")
    return jobs, ckpt


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    a = parse_args(argv)
    if sys.stdout.isatty() and not a.json:                               # the Scrolls look (AGENTS.md rule 16)
        sys.path.insert(0, str(HERE.parents[1]))
        from kit import termstyle
        termstyle.script()
    jobs, ckpt = _jobs(a)
    t0 = time.perf_counter()
    eng = Engine.from_checkpoint(ckpt, gpus=a.gpus, compile_model=a.compile_model, compile_mode=a.compile_mode,
                                 amp_dtype=a.amp_dtype, batch_size=a.batch_size, overlap=a.overlap, stride=a.stride,
                                 blend_mode=a.blend_mode, tta_mirror=a.tta_mirror, tta_batch_size=a.tta_batch_size,
                                 batching=a.batching)
    load_s = time.perf_counter() - t0
    reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rv3blend-read")

    def plan(job):
        src = Source(job["input"], job.get("resolution", a.resolution))
        direction = job.get("direction", a.direction)
        wins = villa_windows(src.shape[0], eng.input_depth, job.get("layer_start", a.layer_start),
                             job.get("layer_end", a.layer_end), direction)
        prep = eng.prepare(job["input"], [w for _, w in wins], resolution=job.get("resolution", a.resolution),
                           mask=job.get("mask_path", a.mask_path))
        outs = [output_path(job["output"], d, direction) for d, _ in wins]
        return prep, outs

    records, pending = [], []

    def collect(wait):
        """Finish jobs whose maps are all written, in order; a failed write raises here, before more jobs run."""
        while pending and (wait or all(f.done() for f in pending[0][1])):
            rec, futs, done = pending.pop(0)
            for f in futs:
                f.result()
            rec["done_s"] = round(done[0], 3)
            records.append(rec)
            if not a.json:
                print("RV3BLEND " + json.dumps(rec), flush=True)

    nxt = reader.submit(plan, jobs[0]) if jobs else None
    for k in range(len(jobs)):
        prep, outs = nxt.result()
        nxt = reader.submit(plan, jobs[k + 1]) if k + 1 < len(jobs) else None   # read the next volume meanwhile
        tile = tiff_tile_shape(eng.patch, prep.chunks)
        t1 = time.perf_counter()
        done = [0.0]                                                     # seconds from submit to the last write

        def sink(i, window, image, cov, outs=outs, tile=tile, t1=t1, done=done):
            write_tiff(outs[i], image, tile)
            done[0] = time.perf_counter() - t1

        futs = eng.submit(prep, sink=sink)
        rec = {"input": str(jobs[k]["input"]), "outputs": [str(o) for o in outs], **eng.stats}
        pending.append((rec, futs, done))
        del prep
        collect(wait=False)
    collect(wait=True)
    summary = {"load_s": round(load_s, 3), "total_s": round(time.perf_counter() - t0, 3), "maps": sum(
        len(r["outputs"]) for r in records), "jobs": records, "patch": eng.patch, "stride": eng.stride,
        "blend_mode": eng.blend_mode, "batch_size": eng.batch_size, "batching": eng.batching, "device": str(eng.device)}
    print(json.dumps(summary) if a.json else "RV3BLEND_DONE " + json.dumps({k: v for k, v in summary.items()
                                                                          if k != "jobs"}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
