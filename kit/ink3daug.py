#!/usr/bin/env python3
"""ink3daug: CT domain randomization for synthetic 3D crops (blur, resolution, noise, contrast, gain, quantization).

A model trained on ScrollSim crops (kit.ink3dsynth, kit.hardink) reads CT through its grey values, and synthetic
crops do not look like any one real scanner. This module widens the synthetic look instead of matching one scanner:
each crop gets a random draw of scanner effects, so a model cannot lean on any one look. The shipped ranges (`BASE`)
are a wide, untuned starting point chosen by hand; they are not fitted to any scan, and nothing here shows that
training with them helps a model on real CT. Set your own ranges with `config(over)`.

Label preserving: every operation is a grey-value change at fixed voxel positions (blurs and the resample down and
back up are centred, the same shape in and out), so sheet, ink, recto-side and normal targets never move. One draw
(`draw`) is a JSON-able dict that fixes every random choice, the noise realisations included (by seed), so the same
draw applied to a crop's `ct` and its `ct_noink` twin (`apply_pair`) keeps the twin pairing: the two differ only
where the ink was, up to the shared monotone grey maps.

Operations, in the order a scan makes them (each on with its own probability `p_*`):

0. phase (4 Dec 2026, off by default): a Paganin retrieval run with the wrong delta/beta. Retrieval is the low-pass
   1 / (1 + c k^2) (c = delta/beta times wavelength times distance over 4 pi, in voxels^2; k in radians per voxel);
   retrieving data made with r c by a filter of c leaves H(k) = (1 + r c k^2) / (1 + c k^2): r above 1 keeps bright
   edge rims (under-retrieved), r below 1 adds blur (over-retrieved). Its on flag and values come from a generator
   of the draw's own seed, so turning it on shifts no other family's draws and old draws apply unchanged.
1. psf: anisotropic Gaussian blur, sigma_xy and sigma_z (voxels).
2. res: resolution change: anti-alias blur, linear resample down by a factor F (1 to about 2.5), and back up to the
   same grid (partial volume).
3. noise: white noise and correlated noise (white noise blurred to a grain sigma), in units of the crop's 1st to 99th
   percentile range; optional ring noise (concentric in each z slice around a random centre, constant along z).
4. gain: a slow multiplicative field from a coarse random grid (amplitude A).
5. contrast: histogram mapping toward a real reference row (rank preserving, blend strength H), then a per-crop window
   (clip to [a, b] in unit range), then gamma.
6. quant: quantization to L grey levels across the window, then the output dtype (uint8 rounds).

The reference (`reference`) holds quantiles of label-free CT boxes you supply, each scaled to its own 1st to 99th
percentiles: grey values, never labels. Keep reference boxes out of any prize-reserved region (`python -m kit
ink3dreserve check`). A numpy reference implementation (`apply`) and a torch path (`apply_torch`) for a GPU sampler
share `draw`.

    cfg = ink3daug.config()                                  # the default ranges, BASE (untuned)
    p = ink3daug.draw(np.random.default_rng(0), cfg)
    ct2, twin2 = ink3daug.apply_pair(ct, twin, p, ref)       # numpy, any dtype; uint8 in, uint8 out

It is a training augmentation, not a reading.
"""
import json
import math

NQ = 65                         # reference quantile levels, 0..1 inclusive
LEVELS = None                   # set lazily: numpy linspace(0, 1, NQ)

# Ranges: each family has a probability and the ranges a draw takes. BASE, the default, is a wide, untuned starting
# point chosen by hand, not fitted to any scan.
BASE = {
    "p_psf": 0.8, "psf_xy": [0.0, 1.2], "psf_z": [0.0, 1.2],
    "p_res": 0.5, "res": [1.0, 2.5],
    "p_noise": 0.9, "white": [0.0, 0.08], "corr": [0.0, 0.06], "corr_sigma": [0.7, 2.0],
    "p_ring": 0.0, "ring": [0.0, 0.03],
    "p_gain": 0.5, "gain": [0.0, 0.15],
    "p_hist": 0.0, "hist": [0.0, 1.0],
    "p_window": 0.5, "win_lo": [-0.1, 0.05], "win_hi": [0.95, 1.1],
    "p_gamma": 0.8, "gamma": [0.7, 1.4],
    "p_quant": 0.5, "levels": [48, 255],
    "p_phase": 0.0, "phase_c": [0.5, 8.0], "phase_r": [0.3, 3.3],
}
KEYS = tuple(BASE)


class AugError(ValueError):
    pass


def _np():
    import numpy as np
    return np


def config(over=None, base=None):
    """The ranges: BASE (or BASE given), updated by OVER (a dict or a JSON file path). Unknown keys are refused, so a
    typo cannot silently leave a family at its default; `note`, `source`, `tuned_by` and `seed` are kept as records."""
    cfg = json.loads(json.dumps(base if base is not None else BASE))
    if isinstance(over, str):
        with open(over) as f:
            over = json.load(f)
    for k, v in (over or {}).items():
        if k in ("note", "source", "tuned_by", "seed"):
            continue
        if k not in BASE:
            raise AugError(f"ink3daug: unknown key {k!r}")
        cfg[k] = v
    for k in KEYS:
        v = cfg[k]
        if k.startswith("p_"):
            if not 0.0 <= float(v) <= 1.0:
                raise AugError(f"ink3daug: {k} must be a probability")
        elif not (isinstance(v, (list, tuple)) and len(v) == 2 and float(v[0]) <= float(v[1])):
            raise AugError(f"ink3daug: {k} must be [low, high]")
    if float(cfg["phase_c"][0]) <= 0 or float(cfg["phase_r"][0]) <= 0:
        raise AugError("ink3daug: phase_c and phase_r are positive")
    if float(cfg["res"][0]) < 1.0:
        raise AugError("ink3daug: res factors are at least 1")
    return cfg


def _u(rng, r):
    return float(rng.uniform(float(r[0]), float(r[1])))


def draw(rng, cfg=None, n_ref=0):
    """One draw: every random choice of one crop's augmentation, as a JSON-able dict. N_REF is the number of rows in
    the reference (a row is picked when histogram mapping is on). Every family draws its values whether it is on or
    not, so changing one probability does not shift the others' draws."""
    cfg = cfg or config()
    on = {f: bool(rng.random() < float(cfg["p_" + f])) for f in
          ("psf", "res", "noise", "ring", "gain", "hist", "window", "gamma", "quant")}
    v = {"psf_xy": _u(rng, cfg["psf_xy"]), "psf_z": _u(rng, cfg["psf_z"]), "res": _u(rng, cfg["res"]),
         "white": _u(rng, cfg["white"]), "corr": _u(rng, cfg["corr"]), "corr_sigma": _u(rng, cfg["corr_sigma"]),
         "ring": _u(rng, cfg["ring"]), "gain": _u(rng, cfg["gain"]), "hist": _u(rng, cfg["hist"]),
         "win_lo": _u(rng, cfg["win_lo"]), "win_hi": _u(rng, cfg["win_hi"]),
         "gamma": math.exp(_u(rng, [math.log(cfg["gamma"][0]), math.log(cfg["gamma"][1])])),
         "levels": int(round(_u(rng, cfg["levels"]))), "seed": int(rng.integers(0, 2 ** 31 - 1)),
         "ref_row": int(rng.integers(0, max(n_ref, 1))),
         "ring_c": [float(rng.uniform(-1.0, 2.0)), float(rng.uniform(-1.0, 2.0))]}
    p = {"on": on}
    p.update(v)
    if p["win_hi"] - p["win_lo"] < 0.2:
        p["win_hi"] = p["win_lo"] + 0.2
    np = _np()
    sub = np.random.default_rng([p["seed"], 4401])        # the phase family's own stream (see step 0)
    p["on"]["phase"] = bool(sub.random() < float(cfg.get("p_phase", 0.0)))
    for k in ("phase_c", "phase_r"):                       # log-uniform: r spans under- and over-retrieval alike
        lo, hi = (math.log(float(v)) for v in cfg.get(k, BASE[k]))
        p[k] = math.exp(sub.uniform(lo, hi))
    if n_ref <= 0:
        p["on"]["hist"] = False
    return p


def identity():
    """A draw with every family off (apply returns the input grey values, up to the dtype round trip)."""
    p = draw(_np().random.default_rng(0), config())
    p["on"] = {k: False for k in p["on"]}
    return p


# ---------------------------------------------------------------- reference

def reference(volumes, n=256, size=64, seed=0, step=1, source=None):
    """Quantile rows of label-free real CT: N random SIZE^3 boxes from VOLUMES (3D arrays, grey values only), each
    box's NQ quantiles after scaling to its own 1st to 99th percentiles. SOURCE (a record of the boxes VOLUMES came
    from) is kept in the result. Returns {"q": (N, NQ) float32[, "source": SOURCE]}."""
    np = _np()
    rng = np.random.default_rng(seed)
    lv = np.linspace(0, 1, NQ)
    rows = []
    for k in range(n):
        v = volumes[k % len(volumes)]
        o = [int(rng.integers(0, s - size + 1)) for s in v.shape]
        b = np.asarray(v[o[0]:o[0] + size:step, o[1]:o[1] + size, o[2]:o[2] + size], np.float32)
        lo, hi = np.percentile(b, [1, 99])
        if hi - lo < 1e-6:
            continue
        rows.append(np.quantile((b - lo) / (hi - lo), lv))
    if not rows:
        raise AugError("ink3daug: no reference box with contrast")
    out = {"q": np.asarray(rows, np.float32)}
    if source is not None:
        out["source"] = source
    return out


def save_reference(ref, path, source):
    """Write REF with SOURCE (a dict naming the boxes it was cut from: scroll, volume, box) as .npz. A SOURCE that is
    not a non-empty dict is refused, so every reference says where its grey values came from."""
    if not isinstance(source, dict) or not source:
        raise AugError("ink3daug: a reference needs a source dict naming the boxes it was cut from")
    np = _np()
    np.savez_compressed(path, q=ref["q"], source=np.array(json.dumps(source)))


def load_reference(path):
    """Read a reference .npz with its source record."""
    np = _np()
    with np.load(path) as z:
        ref = {"q": z["q"].astype(np.float32), "source": json.loads(str(z["source"]))}
    return ref


# ---------------------------------------------------------------- numpy reference implementation

def _scale(np, v):
    s = np.asarray(v[::4, ::4, ::4], np.float32) if v.ndim == 3 and min(v.shape) >= 16 else np.asarray(v, np.float32)
    lo, hi = np.percentile(s, [1, 99])
    return float(lo), float(max(hi - lo, 1e-6))


def _lin_axis(np, x, n_out, axis):
    """Linear resample of X along AXIS to N_OUT samples, half-pixel centres (torch align_corners=False)."""
    n = x.shape[axis]
    src = (np.arange(n_out, dtype=np.float64) + 0.5) * n / n_out - 0.5
    src = np.clip(src, 0, n - 1)
    i0 = np.floor(src).astype(int)
    i1 = np.minimum(i0 + 1, n - 1)
    w = (src - i0).astype(np.float32)
    sh = [1] * x.ndim
    sh[axis] = n_out
    a, b = np.take(x, i0, axis), np.take(x, i1, axis)
    return a + (b - a) * w.reshape(sh)


def _coarse(np, seed, shape=(4, 4, 4)):
    return np.random.default_rng(seed + 3).standard_normal(shape).astype(np.float32)


def _ring_profile(np, seed, n=1024):
    from scipy import ndimage as nd
    r = np.random.default_rng(seed + 5).standard_normal(n).astype(np.float32)
    r = nd.gaussian_filter1d(r, 0.8)
    return r / max(float(r.std()), 1e-6)


def _grey_ops_np(np, u, p, ref, lut_from=None):
    """Steps 5 and 6 on U (unit range). LUT_FROM: the primary's (own quantiles, target quantiles) to reuse."""
    on = p["on"]
    lut = None
    if on["hist"] and ref is not None:
        if lut_from is None:
            lv = np.linspace(0, 1, NQ)
            own = np.quantile(u[::2, ::2, ::2], lv).astype(np.float64)
            own = own + np.arange(NQ) * 1e-6
            row = ref["q"][p["ref_row"] % len(ref["q"])].astype(np.float64)
            tgt = (1 - p["hist"]) * own + p["hist"] * row
            tgt = np.maximum.accumulate(tgt)
            lut = (own, tgt)
        else:
            lut = lut_from
        own, tgt = lut
        # linear extension beyond the end quantiles keeps the map monotone and the tails' grain
        lo_s = (tgt[1] - tgt[0]) / max(own[1] - own[0], 1e-6)
        hi_s = (tgt[-1] - tgt[-2]) / max(own[-1] - own[-2], 1e-6)
        out = np.interp(u, own, tgt).astype(np.float32)
        out = np.where(u < own[0], tgt[0] + (u - own[0]) * lo_s, out)
        u = np.where(u > own[-1], tgt[-1] + (u - own[-1]) * hi_s, out).astype(np.float32)
    if on["window"]:
        u = (u - p["win_lo"]) / (p["win_hi"] - p["win_lo"])
    if on["gamma"] or on["window"] or on["quant"]:
        u = np.clip(u, 0.0, 1.0)
    if on["gamma"]:
        u = u ** np.float32(p["gamma"])
    if on["quant"]:
        L = max(int(p["levels"]), 2) - 1
        u = np.round(u * L) / L
    return u.astype(np.float32), lut


def _field_ops_np(np, u, p, noise_seed_shift=0):
    """Steps 1 to 4 on U (unit range, float32). Same P gives the same noise realisation."""
    from scipy import ndimage as nd
    on = p["on"]
    shape = u.shape
    if on.get("phase") and abs(p["phase_r"] - 1.0) > 1e-3:
        u = _phase_np(np, u, p["phase_c"], p["phase_r"])
    if on["psf"] and (p["psf_xy"] > 0.05 or p["psf_z"] > 0.05):
        u = nd.gaussian_filter(u, (p["psf_z"], p["psf_xy"], p["psf_xy"]), mode="nearest", truncate=3.0)
    if on["res"] and p["res"] > 1.05:
        f = p["res"]
        u = nd.gaussian_filter(u, math.sqrt(f * f - 1) / 2.0, mode="nearest", truncate=3.0)
        small = [max(int(round(s / f)), 2) for s in shape]
        for ax in range(3):
            u = _lin_axis(np, u, small[ax], ax)
        for ax in range(3):
            u = _lin_axis(np, u, shape[ax], ax)
    if on["noise"]:
        rng = np.random.default_rng(p["seed"])
        if p["white"] > 0:
            u = u + rng.standard_normal(shape, dtype=np.float32) * np.float32(p["white"])
        if p["corr"] > 0:
            c = nd.gaussian_filter(rng.standard_normal(shape, dtype=np.float32), p["corr_sigma"], mode="wrap")
            c /= max(float(c.std()), 1e-6)
            u = u + c * np.float32(p["corr"])
    if on["ring"] and p["ring"] > 0:
        u = u + np.float32(p["ring"]) * _ring_np(np, shape, p)[None]
    if on["gain"] and p["gain"] > 0:
        u = u * (1.0 + np.float32(p["gain"]) * _gain_np(np, shape, p))
    return u.astype(np.float32)


def phase_response(np, shape, c, r):
    """H(k) = (1 + r c k^2) / (1 + c k^2) on the rfftn grid of SHAPE (k in radians per voxel)."""
    ks = [2 * math.pi * np.fft.fftfreq(n) for n in shape[:-1]] + [2 * math.pi * np.fft.rfftfreq(shape[-1])]
    k2 = sum(np.meshgrid(*[k * k for k in ks], indexing="ij", sparse=True))
    return ((1 + r * c * k2) / (1 + c * k2)).astype(np.float32)


def _phase_pad(c):
    return int(math.ceil(3 * math.sqrt(c))) + 2


def _phase_np(np, u, c, r):
    m = _phase_pad(c)
    v = np.pad(u, m, mode="edge")
    out = np.fft.irfftn(np.fft.rfftn(v) * phase_response(np, v.shape, c, r), s=v.shape)
    return out[m:-m, m:-m, m:-m].astype(np.float32)


def _ring_np(np, shape, p):
    H, W = shape[1], shape[2]
    prof = _ring_profile(np, p["seed"])
    cy, cx = p["ring_c"][0] * H, p["ring_c"][1] * W
    yy, xx = np.indices((H, W), dtype=np.float32)
    r = np.hypot(yy - cy, xx - cx)
    return np.interp(r, np.arange(len(prof)), prof).astype(np.float32)


def _gain_np(np, shape, p):
    g = _coarse(np, p["seed"])
    for ax in range(3):
        g = _lin_axis(np, g, shape[ax], ax)
    return np.tanh(g).astype(np.float32)


def apply(vol, p, ref=None, scale=None):
    """Draw P applied to VOL (3D numpy array, any dtype). Returns the same dtype and shape (uint8 is rounded and
    clipped; floats are left unclipped). SCALE: (lo, width) of the unit range; default the volume's own 1st to 99th
    percentiles."""
    out, _ = _apply_np(vol, p, ref, scale)
    return out


def _apply_np(vol, p, ref, scale, lut=None):
    np = _np()
    vol = np.asarray(vol)
    if vol.ndim != 3:
        raise AugError("ink3daug: a 3D volume is needed")
    lo, wd = scale or _scale(np, vol)
    u = (vol.astype(np.float32) - np.float32(lo)) / np.float32(wd)
    u = _field_ops_np(np, u, p)
    u, lut = _grey_ops_np(np, u, p, ref, lut)
    v = u * np.float32(wd) + np.float32(lo)
    if vol.dtype == np.uint8:
        v = np.clip(np.rint(v), 0, 255).astype(np.uint8)
    elif np.issubdtype(vol.dtype, np.integer):
        info = np.iinfo(vol.dtype)
        v = np.clip(np.rint(v), info.min, info.max).astype(vol.dtype)
    else:
        v = v.astype(vol.dtype)
    return v, ((lo, wd), lut)


def apply_pair(ct, twin, p, ref=None):
    """The same draw on CT and its no-ink TWIN: same unit scale (from CT), same noise, gain and ring realisations,
    same histogram map (fitted on CT). Returns (ct2, twin2)."""
    a, (scale, lut) = _apply_np(ct, p, ref, None)
    b, _ = _apply_np(twin, p, ref, scale, lut)
    return a, b


# ---------------------------------------------------------------- torch path

def _gauss1d(torch, sigma, device, truncate=3.0):
    r = max(int(truncate * sigma + 0.5), 1)
    x = torch.arange(-r, r + 1, device=device, dtype=torch.float32)
    k = torch.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def _blur_t(torch, x, sig, mode="replicate"):
    """Separable Gaussian blur of X (D, H, W) with per-axis sigmas SIG (z, y, x); MODE replicate or circular."""
    F = torch.nn.functional
    y = x[None, None]
    for ax, s in enumerate(sig):
        if s <= 0.05:
            continue
        k = _gauss1d(torch, float(s), x.device)
        r = (len(k) - 1) // 2
        shape = [1, 1, 1, 1, 1]
        shape[2 + ax] = len(k)
        pad = [0, 0, 0, 0, 0, 0]
        pad[2 * (2 - ax)] = r
        pad[2 * (2 - ax) + 1] = r
        if mode == "replicate" and r >= y.shape[2 + ax]:
            continue
        if mode == "circular" and r > y.shape[2 + ax]:
            continue
        y = F.conv3d(F.pad(y, pad, mode=mode), k.reshape(shape))
    return y[0, 0]


def apply_torch(x, p, ref=None, scale=None, lut=None, return_state=False):
    """Draw P on X, a torch (D, H, W) float tensor of grey values (any scale), on X's device. Returns float32 in the
    same scale (uint8 quantization is left to the caller; the levels step still applies). The noise realisations
    come from a torch generator seeded by P (not bit-equal to the numpy path); the coarse gain grid and ring profile
    are the numpy ones, so those match. RETURN_STATE gives (out, (scale, lut)) for a twin."""
    import torch
    np = _np()
    F = torch.nn.functional
    dev = x.device
    x = x.float()
    shape = tuple(x.shape)
    if scale is None:
        flat = x.reshape(-1)
        g = torch.Generator(device="cpu").manual_seed(int(p["seed"]) + 11)
        k = flat[torch.randint(0, flat.numel(), (min(65536, flat.numel()),), generator=g).to(dev)]
        lo, hi = float(torch.quantile(k, 0.01)), float(torch.quantile(k, 0.99))
        scale = (lo, max(hi - lo, 1e-6))
    lo, wd = scale
    u = (x - lo) / wd
    on = p["on"]
    if on.get("phase") and abs(p["phase_r"] - 1.0) > 1e-3:
        m = _phase_pad(p["phase_c"])
        v = F.pad(u[None, None], (m,) * 6, mode="replicate")[0, 0]
        H = torch.from_numpy(phase_response(np, tuple(v.shape), p["phase_c"], p["phase_r"])).to(dev)
        u = torch.fft.irfftn(torch.fft.rfftn(v) * H, s=tuple(v.shape))[m:-m, m:-m, m:-m]
    if on["psf"] and (p["psf_xy"] > 0.05 or p["psf_z"] > 0.05):
        u = _blur_t(torch, u, (p["psf_z"], p["psf_xy"], p["psf_xy"]))
    if on["res"] and p["res"] > 1.05:
        f = p["res"]
        s = math.sqrt(f * f - 1) / 2.0
        u = _blur_t(torch, u, (s, s, s))
        small = [max(int(round(d / f)), 2) for d in shape]
        u = F.interpolate(u[None, None], size=small, mode="trilinear", align_corners=False)
        u = F.interpolate(u, size=shape, mode="trilinear", align_corners=False)[0, 0]
    if on["noise"]:
        g = torch.Generator(device="cpu").manual_seed(int(p["seed"]))
        if p["white"] > 0:
            u = u + torch.randn(shape, generator=g).to(dev) * p["white"]
        if p["corr"] > 0:
            c = _blur_t(torch, torch.randn(shape, generator=g).to(dev), (p["corr_sigma"],) * 3, mode="circular")
            u = u + c / c.std().clamp_min(1e-6) * p["corr"]
    if on["ring"] and p["ring"] > 0:
        u = u + p["ring"] * torch.from_numpy(_ring_np(np, shape, p)).to(dev)[None]
    if on["gain"] and p["gain"] > 0:
        gc = torch.from_numpy(_coarse(np, p["seed"])).to(dev)[None, None]
        gf = F.interpolate(gc, size=shape, mode="trilinear", align_corners=False)[0, 0]
        u = u * (1.0 + p["gain"] * torch.tanh(gf))
    if on["hist"] and ref is not None:
        if lut is None:
            lv = torch.linspace(0, 1, NQ, device=dev)
            sub = u[::2, ::2, ::2].reshape(-1)
            if sub.numel() > 2 ** 20:
                sub = sub[:: (sub.numel() // 2 ** 20) + 1]
            own = torch.quantile(sub, lv) + torch.arange(NQ, device=dev) * 1e-6
            row = torch.as_tensor(ref["q"][p["ref_row"] % len(ref["q"])], device=dev, dtype=torch.float32)
            tgt = torch.cummax((1 - p["hist"]) * own + p["hist"] * row, 0).values
            lut = (own, tgt)
        own, tgt = lut
        i = torch.searchsorted(own, u.contiguous()).clamp(1, NQ - 1)
        x0, x1, y0, y1 = own[i - 1], own[i], tgt[i - 1], tgt[i]
        u = y0 + (u - x0) * (y1 - y0) / (x1 - x0).clamp_min(1e-9)   # linear, and extended past both ends
    if on["window"]:
        u = (u - p["win_lo"]) / (p["win_hi"] - p["win_lo"])
    if on["gamma"] or on["window"] or on["quant"]:
        u = u.clamp(0.0, 1.0)
    if on["gamma"]:
        u = u ** p["gamma"]
    if on["quant"]:
        L = max(int(p["levels"]), 2) - 1
        u = torch.round(u * L) / L
    out = u * wd + lo
    return (out, (scale, lut)) if return_state else out


def augment_shard(src, dst, cfg=None, ref=None, seed=0, progress=print):
    """Shard-time option: a copy of the ink3dsynth shard SRC in DST with every crop's `ct` (and its `ct_noink` twin,
    by the same draw) randomized; labels and every other array are copied unchanged. The manifest keeps its rows,
    with each crop's new sha256 and its draw, and a `domainrand` block (ranges, reference source, seed); the source
    shard's sha256 per crop is kept as `source_sha256`."""
    import hashlib
    import os
    np = _np()
    cfg = cfg or config()
    with open(os.path.join(src, "manifest.json")) as f:
        man = json.load(f)
    if os.path.abspath(src) == os.path.abspath(dst):
        raise AugError("ink3daug: DST must differ from SRC")
    os.makedirs(dst, exist_ok=True)
    nref = len(ref["q"]) if ref is not None else 0
    for r in man["scroll_rows"]:
        for c in r["crops"]:
            with np.load(os.path.join(src, c["file"])) as z:
                d = {k: z[k] for k in z.files}
            p = draw(np.random.default_rng([int(seed), int(c["seed"]), int(c["index"])]), cfg, nref)
            if "ct_noink" in d:
                d["ct"], d["ct_noink"] = apply_pair(d["ct"], d["ct_noink"], p, ref)
            else:
                d["ct"] = apply(d["ct"], p, ref)
            out = os.path.join(dst, c["file"])
            np.savez_compressed(out, **d)
            h = hashlib.sha256()
            with open(out, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            c["source_sha256"], c["sha256"], c["domainrand"] = c["sha256"], h.hexdigest(), p
            progress(f"ink3daug: {c['file']} done")
    man["domainrand"] = {"config": cfg, "seed": int(seed), "source_shard": os.path.abspath(src),
                         "reference": (ref or {}).get("source"),
                         "note": "grey values randomized at fixed voxels; labels unchanged (kit.ink3daug)"}
    with open(os.path.join(dst, "manifest.json"), "w") as f:
        json.dump(man, f, indent=1)
    return man


def summary(cfg):
    """One line per family, for a log."""
    fam = {"psf": ("psf_xy", "psf_z"), "res": ("res",), "noise": ("white", "corr", "corr_sigma"), "ring": ("ring",),
           "gain": ("gain",), "hist": ("hist",), "window": ("win_lo", "win_hi"), "gamma": ("gamma",),
           "quant": ("levels",)}
    return [f"{f}: p {cfg['p_' + f]:.2f} " + " ".join(f"{k} {cfg[k]}" for k in ks) for f, ks in fam.items()]


def _main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m kit.ink3daug", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show", help="print the ranges (BASE, or BASE with a JSON override)")
    s.add_argument("--base", action="store_true", help="BASE alone (the default; kept for scripts that pass it)")
    s.add_argument("--config", help="JSON override")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("draw", help="print draws")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("-n", type=int, default=3)
    s.add_argument("--config")
    s = sub.add_parser("shard", help="shard-time option: randomize a shard's ct and twin into a new shard folder")
    s.add_argument("src")
    s.add_argument("dst")
    s.add_argument("--config")
    s.add_argument("--ref", help="reference .npz (label-free CT quantiles you built) for histogram mapping")
    s.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    np = _np()
    cfg = config(a.config, BASE if getattr(a, "base", False) else None)
    if a.cmd == "show":
        print(json.dumps(cfg, indent=1) if a.json else "\n".join(summary(cfg)))
    elif a.cmd == "shard":
        augment_shard(a.src, a.dst, cfg, load_reference(a.ref) if a.ref else None, a.seed)
    else:
        rng = np.random.default_rng(a.seed)
        for _ in range(a.n):
            print(json.dumps(draw(rng, cfg, 1)))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
