"""villa's per-tile robust normalization on the GPU, the same numbers as on the CPU (round 5 of the renderer work).

Reader V3's config normalizes each 17 x 384 x 384 tile by villa's `normalize_robust` (image_normalization mode
robust_mad, percentiles 1 and 99): clip to the tile's 1st and 99th percentiles, subtract the median, divide by
1.4826 times the median absolute deviation. villa runs it in numpy in the loader's worker processes, about 0.12 s a
tile on one core (Measured, 22 October 2026, this container), so a map with villa's 4 workers tops out near 30
tiles a second while the network runs 958 (round 4b). For a uint8 tile every statistic it needs is an order
statistic of at most 258 distinct values (the 256 grey levels, plus the two clip values), so a 256-bin histogram
per tile gives each of them exactly:

- the percentiles are numpy's linear interpolation between two order statistics of the raw values;
- clipping is monotone, so the clipped tile's order statistics are the clipped raw ones, and its median is the
  mean of the two middle ones (the tile has an even number of voxels);
- the absolute deviations from the median take one value per grey level, so their median comes from the same
  counts, sorted by deviation.

`robust_normalize_u8` does that for a batch of uint8 tiles on any device, in float32 where numpy works in float32
(the percentiles' interpolation, the clipped tile, the median, the deviations, the result) and in float64 where numpy
does (the percentiles' index, the fallback statistics). `numpy_reference` is villa's function transcribed (vesuvius/image_proc/intensity/
normalization.py at villa 6723ad15, no mask, the defaults Reader V3 uses), so the tests can check one against the
other without villa; the GPU test checks it against villa's own function on real tiles too.

`GpuNorm` wraps a model so that a uint8 batch is normalized on its device before the forward pass (float input
passes through unchanged), with autocast off for the normalization, as villa's CPU path has none.
"""
import math

import numpy as np

LOWER, UPPER = 1.0, 99.0
MAD_SCALE = 1.4826
CHUNK = 16                       # tiles per histogram pass: the index tensor is int64, 8 bytes a voxel


def numpy_reference(image, percentile_lower=LOWER, percentile_upper=UPPER):
    """villa's normalize_robust(image) with no mask, clip_values=True, float32 target, transcribed."""
    arr = np.asarray(image).astype(np.float32, copy=True)
    valid = arr.reshape(-1)
    if valid.size == 0:
        return arr
    std_preclip = float(np.std(valid))
    min_preclip = float(np.min(valid))
    max_preclip = float(np.max(valid))
    lower_val = float(np.percentile(valid, percentile_lower))
    upper_val = float(np.percentile(valid, percentile_upper))
    np.clip(arr, lower_val, upper_val, out=arr)
    valid = arr.reshape(-1)
    median = float(np.median(valid))
    mad = float(np.median(np.abs(valid - median)))
    scaled_mad = MAD_SCALE * mad
    if not np.isfinite(scaled_mad) or scaled_mad < 1e-6:
        span = upper_val - lower_val
        fallback = []
        if np.isfinite(std_preclip):
            fallback.append(abs(std_preclip))
        if np.isfinite(span):
            fallback.append(abs(span) / 2.0)
        scaled_mad = next((c for c in fallback if c >= 1e-6), None)
        if scaled_mad is None or not np.isfinite(scaled_mad):
            scaled_mad = 1.0
    del min_preclip, max_preclip                    # villa computes them; only its no-clip branch reads them
    arr -= median
    arr /= scaled_mad
    np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
    return arr


def _order_stat(cum, k):
    """The value (bin index) of the k-th smallest element (0-based), per row, from cumulative counts (B, 256)."""
    import torch
    return torch.searchsorted(cum, k.unsqueeze(1), right=True).squeeze(1)


def _percentile(cum, n, q):
    """numpy 2's percentile(q), method linear, on a float32 tile, from cumulative counts: the index (n - 1) q / 100
    and its fraction t in float64, then numpy's _lerp in float32 (t a weak scalar, so each product rounds to
    float32): a + (b - a) t, or b - (b - a) (1 - t) where t >= 0.5. Separate eager ops, so no fused multiply-add."""
    import torch
    idx = (n - 1) * (q / 100.0)
    lo = math.floor(idx)
    t = idx - lo
    hi = min(lo + 1, n - 1)
    rows = cum.shape[0]
    k = lambda i: torch.full((rows,), i, dtype=torch.long, device=cum.device)  # noqa: E731
    a = _order_stat(cum, k(lo)).float()
    b = _order_stat(cum, k(hi)).float()
    d = b - a
    if t >= 0.5:
        return b - d * torch.tensor(1 - t, dtype=torch.float32, device=cum.device)
    return a + d * torch.tensor(t, dtype=torch.float32, device=cum.device)


def _median_from(values, counts, n):
    """numpy's median over a multiset given as per-row values (B, K) and counts (B, K): the middle element, or the
    float32 mean of the two middle ones; values are float32."""
    import torch
    v, order = torch.sort(values, dim=1)
    cum = torch.gather(counts, 1, order).cumsum(1)
    k2 = torch.full((values.shape[0],), n // 2, dtype=torch.long, device=values.device)
    i2 = torch.searchsorted(cum, k2.unsqueeze(1), right=True)
    m2 = torch.gather(v, 1, i2).squeeze(1)
    if n % 2:
        return m2
    i1 = torch.searchsorted(cum, (k2 - 1).unsqueeze(1), right=True)
    m1 = torch.gather(v, 1, i1).squeeze(1)
    return (m1 + m2) / 2


def _stats(x):
    """Per-tile (lo, hi, median, scaled MAD) as float32 tensors of shape (B,), from a uint8 batch (B, ...)."""
    import torch
    b = x.shape[0]
    flat = x.reshape(b, -1)
    n = flat.shape[1]
    dev = x.device
    base = (torch.arange(b, device=dev, dtype=torch.long) * 256).unsqueeze(1)
    counts = torch.bincount((flat.long() + base).reshape(-1), minlength=256 * b).reshape(b, 256)
    cum = counts.cumsum(1)
    lo32 = _percentile(cum, n, LOWER)
    hi32 = _percentile(cum, n, UPPER)
    grey = torch.arange(256, device=dev, dtype=torch.float32).expand(b, 256)
    clipped = torch.minimum(torch.maximum(grey, lo32.unsqueeze(1)), hi32.unsqueeze(1))
    median = _median_from(clipped, counts, n)
    dev_abs = (clipped - median.unsqueeze(1)).abs()
    mad = _median_from(dev_abs, counts, n)
    scaled = MAD_SCALE * mad.double()
    bad = ~torch.isfinite(scaled) | (scaled < 1e-6)
    if bool(bad.any()):
        g = torch.arange(256, device=dev, dtype=torch.float64)
        c = counts.double()
        mean = (c * g).sum(1) / n
        std = torch.sqrt((c * (g - mean.unsqueeze(1)) ** 2).sum(1) / n)
        span = (hi32.double() - lo32.double()).abs() / 2.0
        alt = torch.where(torch.isfinite(std) & (std >= 1e-6), std,
                          torch.where(torch.isfinite(span) & (span >= 1e-6), span, torch.ones_like(span)))
        scaled = torch.where(bad, alt, scaled)
    return lo32, hi32, median, scaled.float()


def robust_normalize_u8(x, chunk=CHUNK):
    """villa's normalize_robust for each tile of a uint8 batch (B, ...), on x's device: float32, same shape."""
    import torch
    if x.dtype != torch.uint8:
        raise TypeError(f"robust_normalize_u8 takes uint8 tiles, got {x.dtype}")
    out = torch.empty(x.shape, dtype=torch.float32, device=x.device)
    for s in range(0, x.shape[0], chunk):
        part = x[s:s + chunk]
        lo, hi, med, scaled = _stats(part)
        shape = (part.shape[0],) + (1,) * (part.dim() - 1)
        y = part.float()
        y = torch.minimum(torch.maximum(y, lo.view(shape)), hi.view(shape))
        y -= med.view(shape)
        y /= scaled.view(shape)
        out[s:s + chunk] = torch.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)
    return out


def make_gpu_norm(model):
    """GpuNorm(model): normalize a uint8 batch on its device first, autocast off; pass float input through."""
    import torch
    from torch import nn

    class GpuNorm(nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner
            self.tiles = 0                      # tiles seen (the batch dimension of every call)
            self.normalized = 0                 # of which normalized here

        def forward(self, x):
            self.tiles += int(x.shape[0])
            if x.dtype == torch.uint8:
                self.normalized += int(x.shape[0])
                with torch.autocast(x.device.type, enabled=False):
                    x = robust_normalize_u8(x)
            return self.inner(x)

    return GpuNorm(model)


def max_rel(a, b):
    """Largest |a - b| over the largest |a|: the check's measure, from two numpy arrays."""
    a = np.asarray(a, np.float64)
    b = np.asarray(b, np.float64)
    top = float(np.abs(a).max()) or 1.0
    return float(np.abs(a - b).max()) / top if math.isfinite(top) else float("inf")
