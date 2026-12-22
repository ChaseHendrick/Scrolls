"""Fused Triton kernels for sliding-window 3D segmentation inference on CT.

The hot path of patch-based 3D inference (nnU-Net style) has four memory-bound steps around the convolutions:

1. gather patches from the CT volume and normalize them (clip to percentiles, subtract mean, divide by std);
2. inside the network, instance norm (affine) followed by LeakyReLU, and in residual blocks instance norm, residual add,
   LeakyReLU;
3. blend each patch prediction into the output volume with a Gaussian weight;
4. finalize: divide by the summed weights, softmax, and write a uint8 probability and a uint8 label.

PyTorch eager runs each of these as several kernels, each a full pass over memory. The kernels here do each step in
one or two passes. Every kernel has a plain PyTorch reference (`*_ref`) that defines the expected result; the tests
compare the two, and run on CPU through Triton's interpreter (TRITON_INTERPRET=1).

The convolutions stay with cuDNN: they are compute bound and cuDNN is hard to beat for them.
"""
from __future__ import annotations

import math

import torch
import triton
import triton.language as tl

__all__ = [
    "gather_ctnorm", "gather_ctnorm_ref",
    "instnorm_act", "instnorm_act_ref",
    "blend", "blend_ref",
    "finalize", "finalize_ref",
    "gaussian_weights", "sliding_window_steps",
]


# --------------------------------------------------------------------------------------------------------------------
# Sliding-window geometry (same rule as nnU-Net v2's compute_steps_for_sliding_window and compute_gaussian)
# --------------------------------------------------------------------------------------------------------------------

def sliding_window_steps(image_size, tile_size, tile_step_size=0.5):
    """Patch start coordinates per axis, matching nnU-Net v2: evenly spaced, first at 0, last at size minus tile."""
    steps = []
    for i, k in zip(image_size, tile_size):
        if i < k:
            raise ValueError(f"image size {image_size} is smaller than the tile {tile_size}")
        n = int(math.ceil((i - k) / (k * tile_step_size))) + 1
        if n > 1:
            step = (i - k) / (n - 1)
            steps.append([int(round(step * j)) for j in range(n)])
        else:
            steps.append([0])
    return steps


def gaussian_weights(tile_size, sigma_scale=1.0 / 8, value_scaling_factor=10.0, device="cpu", dtype=torch.float32):
    """The importance map nnU-Net v2 uses: a separable Gaussian (scipy's gaussian_filter of a centred delta, truncated
    at 4 sigma), scaled so its maximum is value_scaling_factor, with zeros replaced by the smallest nonzero value."""
    responses = []
    for size in tile_size:
        sigma = size * sigma_scale
        c = size // 2
        radius = int(4.0 * sigma + 0.5)
        r = torch.arange(-radius, radius + 1, dtype=torch.float64)
        w = torch.exp(-0.5 * (r / sigma) ** 2)
        w = w / w.sum()
        out = torch.zeros(size, dtype=torch.float64)
        for j in range(size):
            d = j - c
            if -radius <= d <= radius:
                out[j] = w[d + radius]
        responses.append(out)
    g = responses[0]
    for r in responses[1:]:
        g = g[..., None] * r
    g = g / (g.max() / value_scaling_factor)
    nz = g[g > 0]
    g = torch.where(g == 0, nz.min(), g)
    return g.to(device=device, dtype=dtype).contiguous()


def _origins_tensor(origins, device):
    o = torch.as_tensor(origins, dtype=torch.int32, device=device)
    if o.ndim != 2 or o.shape[1] != 3:
        raise ValueError("origins must be an (N, 3) array of z, y, x patch starts")
    return o.contiguous()


def _check_inside(origins, vol_shape, patch):
    o = torch.as_tensor(origins).to("cpu", torch.int64)
    for a in range(3):
        if int(o[:, a].min()) < 0 or int(o[:, a].max()) + patch[a] > vol_shape[a]:
            raise ValueError(f"a patch on axis {a} falls outside the volume {tuple(vol_shape)}")


# --------------------------------------------------------------------------------------------------------------------
# 1. Gather patches and apply CT normalization
# --------------------------------------------------------------------------------------------------------------------

@triton.jit
def _gather_ctnorm_kernel(vol_ptr, org_ptr, out_ptr, H, W, P0, P1, P2, lo, hi, mean, inv_std,
                          BLOCK: tl.constexpr):
    n = tl.program_id(0)
    z = tl.program_id(1)
    pid = tl.program_id(2)
    oz = tl.load(org_ptr + n * 3).to(tl.int64)
    oy = tl.load(org_ptr + n * 3 + 1).to(tl.int64)
    ox = tl.load(org_ptr + n * 3 + 2).to(tl.int64)
    offs = pid * BLOCK + tl.arange(0, BLOCK)
    m = offs < P1 * P2
    y = offs // P2
    x = offs % P2
    src = (oz + z) * H * W + (oy + y) * W + (ox + x)
    v = tl.load(vol_ptr + src, mask=m, other=0).to(tl.float32)
    v = tl.minimum(tl.maximum(v, lo), hi)
    v = (v - mean) * inv_std
    dst = (n.to(tl.int64) * P0 + z) * P1 * P2 + offs
    tl.store(out_ptr + dst, v.to(out_ptr.dtype.element_ty), mask=m)


def gather_ctnorm(vol, origins, patch, lo, hi, mean, std, out_dtype=torch.float16, out=None):
    """Cut N patches of size `patch` at `origins` (N, 3) from a (D, H, W) volume of any integer or float dtype, clip
    to [lo, hi], subtract mean and divide by std, in one pass. Returns (N, 1, *patch) in out_dtype."""
    if vol.ndim != 3:
        raise ValueError("vol must be (D, H, W)")
    vol = vol.contiguous()
    org = _origins_tensor(origins, vol.device)
    _check_inside(org, vol.shape, patch)
    N = org.shape[0]
    P0, P1, P2 = (int(p) for p in patch)
    if out is None:
        out = torch.empty((N, 1, P0, P1, P2), dtype=out_dtype, device=vol.device)
    BLOCK = 1024
    grid = (N, P0, triton.cdiv(P1 * P2, BLOCK))
    _gather_ctnorm_kernel[grid](vol, org, out, vol.shape[1], vol.shape[2], P0, P1, P2,
                                float(lo), float(hi), float(mean), 1.0 / max(float(std), 1e-8), BLOCK=BLOCK)
    return out


def gather_ctnorm_ref(vol, origins, patch, lo, hi, mean, std, out_dtype=torch.float16):
    P0, P1, P2 = patch
    parts = [vol[z:z + P0, y:y + P1, x:x + P2] for z, y, x in torch.as_tensor(origins).tolist()]
    x = torch.stack(parts).float().clamp_(lo, hi).sub_(mean).div_(max(float(std), 1e-8))
    return x.to(out_dtype)[:, None]


# --------------------------------------------------------------------------------------------------------------------
# 2. Instance norm (affine) + optional residual add + LeakyReLU
# --------------------------------------------------------------------------------------------------------------------
# Large planes: a stats kernel writes per-chunk partial sums (shifted by the plane's first value, to avoid
# cancellation in E[x^2] - E[x]^2), and an apply kernel combines the partials and normalizes, adds the residual and
# applies the activation in one pass. Small planes (deep stages) fit in one program and take a single pass.

@triton.jit
def _in_stats_kernel(x_ptr, s1_ptr, s2_ptr, S, CHUNK, SPLIT, BLOCK: tl.constexpr):
    plane = tl.program_id(0)
    part = tl.program_id(1)
    base = plane.to(tl.int64) * S
    k = tl.load(x_ptr + base).to(tl.float32)
    start = part * CHUNK
    acc1 = tl.zeros((BLOCK,), dtype=tl.float32)
    acc2 = tl.zeros((BLOCK,), dtype=tl.float32)
    for off in range(0, CHUNK, BLOCK):
        idx = start + off + tl.arange(0, BLOCK)
        m = (idx < S) & (idx < start + CHUNK)
        v = tl.load(x_ptr + base + idx, mask=m, other=0.0).to(tl.float32)
        d = tl.where(m, v - k, 0.0)
        acc1 += d
        acc2 += d * d
    tl.store(s1_ptr + plane * SPLIT + part, tl.sum(acc1, axis=0))
    tl.store(s2_ptr + plane * SPLIT + part, tl.sum(acc2, axis=0))


@triton.jit
def _in_apply_kernel(x_ptr, res_ptr, y_ptr, w_ptr, b_ptr, s1_ptr, s2_ptr, S, C, CHUNK, SPLIT, eps, slope,
                     HAS_RES: tl.constexpr, HAS_AFFINE: tl.constexpr, SPLIT_P2: tl.constexpr, BLOCK: tl.constexpr):
    plane = tl.program_id(0)
    part = tl.program_id(1)
    c = plane % C
    base = plane.to(tl.int64) * S
    k = tl.load(x_ptr + base).to(tl.float32)
    j = tl.arange(0, SPLIT_P2)
    jm = j < SPLIT
    s1 = tl.sum(tl.load(s1_ptr + plane * SPLIT + j, mask=jm, other=0.0), axis=0)
    s2 = tl.sum(tl.load(s2_ptr + plane * SPLIT + j, mask=jm, other=0.0), axis=0)
    m1 = s1 / S
    var = tl.maximum(s2 / S - m1 * m1, 0.0)
    mean = k + m1
    rstd = 1.0 / tl.sqrt(var + eps)
    if HAS_AFFINE:
        scale = tl.load(w_ptr + c).to(tl.float32) * rstd
        shift = tl.load(b_ptr + c).to(tl.float32)
    else:
        scale = rstd
        shift = 0.0
    start = part * CHUNK
    for off in range(0, CHUNK, BLOCK):
        idx = start + off + tl.arange(0, BLOCK)
        m = (idx < S) & (idx < start + CHUNK)
        v = tl.load(x_ptr + base + idx, mask=m, other=0.0).to(tl.float32)
        o = (v - mean) * scale + shift   # centre first: v * scale - mean * scale cancels when |mean| >> std
        if HAS_RES:
            o += tl.load(res_ptr + base + idx, mask=m, other=0.0).to(tl.float32)
        o = tl.where(o >= 0, o, o * slope)
        tl.store(y_ptr + base + idx, o.to(y_ptr.dtype.element_ty), mask=m)


@triton.jit
def _in_small_kernel(x_ptr, res_ptr, y_ptr, w_ptr, b_ptr, S, C, eps, slope,
                     HAS_RES: tl.constexpr, HAS_AFFINE: tl.constexpr, BLOCK: tl.constexpr):
    plane = tl.program_id(0)
    c = plane % C
    base = plane.to(tl.int64) * S
    idx = tl.arange(0, BLOCK)
    m = idx < S
    v = tl.load(x_ptr + base + idx, mask=m, other=0.0).to(tl.float32)
    mean = tl.sum(v, axis=0) / S
    d = tl.where(m, v - mean, 0.0)
    var = tl.sum(d * d, axis=0) / S
    rstd = 1.0 / tl.sqrt(var + eps)
    o = d * rstd
    if HAS_AFFINE:
        o = o * tl.load(w_ptr + c).to(tl.float32) + tl.load(b_ptr + c).to(tl.float32)
    if HAS_RES:
        o += tl.load(res_ptr + base + idx, mask=m, other=0.0).to(tl.float32)
    o = tl.where(o >= 0, o, o * slope)
    tl.store(y_ptr + base + idx, o.to(y_ptr.dtype.element_ty), mask=m)


SMALL_PLANE = 8192   # planes up to this many voxels take the single-pass kernel
_TARGET_PROGRAMS = 2048


def instnorm_act(x, weight=None, bias=None, eps=1e-5, residual=None, negative_slope=0.01, out=None):
    """y = act(instance_norm(x) * weight + bias + residual) for x of shape (N, C, *spatial).

    negative_slope 0.01 is LeakyReLU's default, 0.0 gives ReLU and 1.0 gives no activation. Statistics are computed in
    float32 whatever the input dtype; the output has the input's dtype. Pass a separate `out`: the
    two-pass path reads each plane's first value in every program, so writing in place over `x` is not safe."""
    if x.ndim < 3:
        raise ValueError("x must be (N, C, *spatial)")
    x = x.contiguous()
    N, C = x.shape[:2]
    S = x[0, 0].numel()
    if residual is not None:
        if residual.shape != x.shape:
            raise ValueError(f"residual shape {tuple(residual.shape)} differs from x {tuple(x.shape)}")
        residual = residual.contiguous()
    y = torch.empty_like(x) if out is None else out
    has_aff = weight is not None
    w = weight if has_aff else x   # dummy pointers when unused
    b = bias if (has_aff and bias is not None) else (torch.zeros_like(weight) if has_aff else x)
    r = residual if residual is not None else x
    planes = N * C
    if S <= SMALL_PLANE:
        BLOCK = max(triton.next_power_of_2(S), 16)
        _in_small_kernel[(planes,)](x, r, y, w, b, S, C, float(eps), float(negative_slope),
                                    HAS_RES=residual is not None, HAS_AFFINE=has_aff, BLOCK=BLOCK,
                                    num_warps=4 if BLOCK <= 2048 else 8)
        return y
    BLOCK = 2048
    split = max(1, min(triton.cdiv(_TARGET_PROGRAMS, planes), triton.cdiv(S, BLOCK * 4), 1024))
    chunk = triton.cdiv(triton.cdiv(S, split), BLOCK) * BLOCK
    split = triton.cdiv(S, chunk)
    s1 = torch.empty((planes, split), dtype=torch.float32, device=x.device)
    s2 = torch.empty_like(s1)
    _in_stats_kernel[(planes, split)](x, s1, s2, S, chunk, split, BLOCK=BLOCK, num_warps=8)
    _in_apply_kernel[(planes, split)](x, r, y, w, b, s1, s2, S, C, chunk, split, float(eps), float(negative_slope),
                                      HAS_RES=residual is not None, HAS_AFFINE=has_aff,
                                      SPLIT_P2=max(triton.next_power_of_2(split), 2), BLOCK=BLOCK, num_warps=8)
    return y


def instnorm_act_ref(x, weight=None, bias=None, eps=1e-5, residual=None, negative_slope=0.01):
    """PyTorch eager: what nnU-Net's ResEnc blocks run (InstanceNorm, optional residual add, LeakyReLU)."""
    y = torch.nn.functional.instance_norm(x.float(), weight=None if weight is None else weight.float(),
                                          bias=None if bias is None else bias.float(), eps=eps)
    if residual is not None:
        y = y + residual.float()
    y = torch.nn.functional.leaky_relu(y, negative_slope)
    return y.to(x.dtype)


# --------------------------------------------------------------------------------------------------------------------
# 3. Gaussian-weighted blend of patch predictions into the output volume
# --------------------------------------------------------------------------------------------------------------------

@triton.jit
def _blend_kernel(pred_ptr, g_ptr, org_ptr, acc_ptr, wsum_ptr, n0, C, H, W, P0, P1, P2, DHW,
                  ATOMIC: tl.constexpr, WITH_W: tl.constexpr, BLOCK: tl.constexpr):
    n = tl.program_id(0) + n0
    z = tl.program_id(1)
    pid = tl.program_id(2)
    oz = tl.load(org_ptr + n * 3).to(tl.int64)
    oy = tl.load(org_ptr + n * 3 + 1).to(tl.int64)
    ox = tl.load(org_ptr + n * 3 + 2).to(tl.int64)
    PP = P1 * P2
    offs = pid * BLOCK + tl.arange(0, BLOCK)
    m = offs < PP
    y = offs // P2
    x = offs % P2
    g = tl.load(g_ptr + z * PP + offs, mask=m, other=0.0)
    dst = (oz + z) * H * W + (oy + y) * W + (ox + x)
    src = (n.to(tl.int64) * C * P0 + z) * PP + offs
    a_ptr = acc_ptr + dst          # 64-bit pointers stepped by one channel per class: no class index times
    p_ptr = pred_ptr + src         # volume size is ever formed in 32-bit arithmetic
    for c in range(C):
        p = tl.load(p_ptr, mask=m, other=0.0).to(tl.float32) * g
        if ATOMIC:
            tl.atomic_add(a_ptr, p, mask=m)
        else:
            a = tl.load(a_ptr, mask=m, other=0.0)
            tl.store(a_ptr, a + p, mask=m)
        a_ptr += DHW
        p_ptr += P0 * PP
    if WITH_W:
        if ATOMIC:
            tl.atomic_add(wsum_ptr + dst, g, mask=m)
        else:
            a = tl.load(wsum_ptr + dst, mask=m, other=0.0)
            tl.store(wsum_ptr + dst, a + g, mask=m)


def blend(pred, origins, gauss, acc, wsum=None, deterministic=False):
    """acc[:, patch] += pred * gauss for each patch, and wsum[patch] += gauss when wsum is given.

    pred: (N, C, *patch) any float dtype; acc: (C, D, H, W) float32; wsum: (D, H, W) float32; gauss: patch-shaped
    float32. Overlapping patches in one call use float32 atomic adds, so the low bits of the sum depend on the order
    in which the GPU applies them; deterministic=True launches one program grid per patch in order (no atomics), which
    gives the same bits on every run."""
    pred = pred.contiguous()
    N, C = pred.shape[:2]
    P0, P1, P2 = pred.shape[2:]
    if acc.dtype != torch.float32 or (wsum is not None and wsum.dtype != torch.float32):
        raise ValueError("acc and wsum must be float32")
    if acc.shape[0] != C:
        raise ValueError("acc must have one channel per prediction channel")
    org = _origins_tensor(origins, pred.device)
    _check_inside(org, acc.shape[1:], (P0, P1, P2))
    D, H, W = acc.shape[1:]
    BLOCK = 1024
    w = wsum if wsum is not None else acc
    if deterministic:
        for i in range(N):
            _blend_kernel[(1, P0, triton.cdiv(P1 * P2, BLOCK))](
                pred, gauss, org, acc, w, i, C, H, W, P0, P1, P2, D * H * W,
                ATOMIC=False, WITH_W=wsum is not None, BLOCK=BLOCK)
    else:
        _blend_kernel[(N, P0, triton.cdiv(P1 * P2, BLOCK))](
            pred, gauss, org, acc, w, 0, C, H, W, P0, P1, P2, D * H * W,
            ATOMIC=True, WITH_W=wsum is not None, BLOCK=BLOCK)
    return acc, wsum


def blend_ref(pred, origins, gauss, acc, wsum=None):
    """PyTorch eager, the nnU-Net loop: one slice add per patch for the prediction and one for the weights."""
    P0, P1, P2 = pred.shape[2:]
    for i, (z, y, x) in enumerate(torch.as_tensor(origins).tolist()):
        acc[:, z:z + P0, y:y + P1, x:x + P2] += pred[i].float() * gauss
        if wsum is not None:
            wsum[z:z + P0, y:y + P1, x:x + P2] += gauss
    return acc, wsum


# --------------------------------------------------------------------------------------------------------------------
# 4. Finalize: weighted mean of logits, softmax, uint8 probability of one class and uint8 argmax label
# --------------------------------------------------------------------------------------------------------------------

@triton.jit
def _finalize_kernel(acc_ptr, wsum_ptr, prob_ptr, lab_ptr, C, S, FG, BLOCK: tl.constexpr):
    offs = tl.program_id(0).to(tl.int64) * BLOCK + tl.arange(0, BLOCK)
    m = offs < S
    inv = 1.0 / tl.load(wsum_ptr + offs, mask=m, other=1.0)
    best = tl.full((BLOCK,), -float("inf"), tl.float32)
    arg = tl.zeros((BLOCK,), dtype=tl.int32)
    c_ptr = acc_ptr + offs         # 64-bit pointer stepped by one channel per class (see _blend_kernel)
    for c in range(C):
        v = tl.load(c_ptr, mask=m, other=0.0) * inv
        upd = v > best
        arg = tl.where(upd, c, arg)
        best = tl.where(upd, v, best)
        c_ptr += S
    tot = tl.zeros((BLOCK,), dtype=tl.float32)
    fg = tl.zeros((BLOCK,), dtype=tl.float32)
    c_ptr = acc_ptr + offs
    for c in range(C):
        e = tl.exp(tl.load(c_ptr, mask=m, other=0.0) * inv - best)
        tot += e
        fg = tl.where(c == FG, e, fg)
        c_ptr += S
    p = fg / tot
    tl.store(prob_ptr + offs, (p * 255.0 + 0.5).to(tl.uint8), mask=m)
    tl.store(lab_ptr + offs, arg.to(tl.uint8), mask=m)


def finalize(acc, wsum, fg=1):
    """From float32 sums acc (C, D, H, W) and wsum (D, H, W): softmax of acc / wsum over C, returning the probability
    of class fg as uint8 (0 to 255, rounded) and the argmax label as uint8 (first maximum wins, as torch.argmax)."""
    C = acc.shape[0]
    S = wsum.numel()
    prob = torch.empty(wsum.shape, dtype=torch.uint8, device=acc.device)
    lab = torch.empty_like(prob)
    BLOCK = 1024
    _finalize_kernel[(triton.cdiv(S, BLOCK),)](acc.contiguous(), wsum.contiguous(), prob, lab, C, S, int(fg),
                                               BLOCK=BLOCK)
    return prob, lab


def finalize_ref(acc, wsum, fg=1):
    logits = acc / wsum
    p = torch.softmax(logits, dim=0)[fg]
    prob = (p * 255.0 + 0.5).to(torch.uint8)
    lab = logits.argmax(0).to(torch.uint8)
    return prob, lab
