"""ScrollSim projection-domain CT: forward-project a simulated slice, add the detector physics, reconstruct.

`python -m kit.scrollproj` (one of ScrollSim's optional physics models, 5 Dec 2026). Optional and off by default: nothing in kit.scrollsim2 calls it, so default renders are unchanged.

Why. kit.scrollsim2 makes CT texture in image space (partial volume, a PSF, a phase filter, coloured noise). Real
synchrotron CT texture is made in the projections: photon noise, propagation fringes, the scintillator's blur and
flat-field errors are added per projection and then pass through the phase retrieval, the ramp filter and the
back-projection, which shape their spectrum and give rings their arcs. This module models that chain slice by slice
for a parallel beam (a synchrotron such as ESRF BM18), the geometry of the open-data scans.

The chain, per projection angle (lengths in native detector pixels, `voxel_um`):
  1. line integrals of the attenuation `mu` (1/px) through the object, pixel-driven with linear splatting
  2. exit wave: amplitude exp(-P/2), phase -(db_object/2) P (a single material, delta/beta = db_object)
  3. Fresnel propagation over `prop_mm` (1D, the object is taken z-invariant across the pooled rows)
  4. on a detector patch of `nz` rows: photon counts I0 * I with Poisson noise (Gaussian approximation), blurred by
     the scintillator (Gaussian, `det_sigma`), divided by a flat field averaged over `n_flats` frames whose own noise
     and an uncorrected per-pixel gain error (`gain_sd`) are static on the detector (rings); optional zingers and
     per-projection beam fluctuation
  5. phase retrieval: Paganin (delta/beta `db_recon`, 2D on the detector patch) or none (`db_recon` 0), then the
     unsharp mask nabu records (`unsharp_coeff`, `unsharp_sigma`: (1 + c) img - c G(img)), both on the intensity
     before -ln, as nabu's source does
  6. the mean of the `pool_z` central rows (the OME pyramid's z pooling, done on the projections; FBP is linear)
  7. filtered back-projection (spatial Ram-Lak) onto the region of interest
The rotation axis sits at (cx, cy) native pixels from the slice's centre, so rings are arcs about a far centre, as in
a window cut from a whole-scroll slice. Gray values: `air` + (`bright` - `air`) * recon / mu(density 1), the same
mapping kit.scrollsim2 uses; `pool` and `quantize` make the OME level the real windows come from.

Scan presets come from the scan's own record (`from_frame`, a dict of the scan's catalogue and reconstruction fields):
voxel size, energy, propagation distance and the Paganin and unsharp parameters. `PRESETS["pherc0343p"]` is volume
20260304131111 (2.215 um, 111 keV, 0.4 m, Paganin delta/beta 1000, unsharp 4 / 1.2; read 5 Dec 2026).

Assumptions (Interpretation, stated so they can be checked): carbonized papyrus attenuation at density 1 `mu_mm`
0.0097 per mm (about 0.16 cm2/g for cellulose near 100 keV times 0.6 g/cm3); its delta/beta `db_object` 1300 from the
electron density of that material at 111 keV; photon count `photons` and `det_sigma` are fitted to measured noise
spectra of windows of one public fragment scan, never to a realism critic. Model output only; no labels are read.
"""
import argparse
import json
import math
import sys

VERSION = 1
WAVE_UM_KEV = 1.239842e-3      # photon wavelength in um times its energy in keV

DEFAULTS = {
    "voxel_um": 2.215,         # native detector pixel (effective), um
    "energy_kev": 111.0,       # mean photon energy, keV
    "prop_mm": 400.0,          # sample to detector distance, mm; 0 is pure absorption
    "db_object": 1300.0,       # delta / beta of the object material
    "db_recon": 1000.0,        # delta / beta the Paganin retrieval assumed; 0 is no retrieval
    "unsharp_coeff": 4.0,      # unsharp mask after retrieval (nabu): (1 + c) img - c G(img, sigma); 0 off
    "unsharp_sigma": 1.2,      # its Gaussian sigma, px
    "mu_mm": 0.0097,           # attenuation of density 1, per mm
    "photons": 2.0e4,          # photons per detector pixel per projection behind the sample (flat level)
    "n_flats": 20,             # flat frames averaged into the flat field
    "det_sigma": 1.0,          # scintillator and optics blur (Gaussian sigma), px
    "gain_sd": 0.0,            # uncorrected static gain error per detector pixel (relative sd): extra rings
    "zinger_rate": 0.0,        # share of detector pixels per projection hit by a zinger
    "zinger_amp": 0.5,         # a zinger's extra counts, as a share of the flat level
    "beam_sd": 0.0,            # per-projection beam intensity fluctuation the flat does not follow (relative sd)
    "angles": 0,               # projections over 180 degrees; 0 is Nyquist for the object's diagonal
    "nz": 64,                  # detector rows simulated per slice (noise support of the 2D retrieval filters)
    "pool_z": 4,               # rows averaged into one output slice (OME level 2: 4)
    "pad": 256,                # detector padding each side of the object's shadow, px
    "air": 60.0,               # gray of density 0
    "bright": 150.0,           # gray of density 1
    "batch": 16,               # angles per vectorized pass
}
PRESETS = {
    # PHerc0343P volume 20260304131111-2.215um-0.4m-111keV-masked.zarr: its catalog entry and nabu phase record
    # (read 5 Dec 2026): Paganin delta/beta 1000, unsharp coeff 4, sigma 1.2
    "pherc0343p": {"voxel_um": 2.215, "energy_kev": 111.0, "prop_mm": 400.0, "db_recon": 1000.0,
                   "unsharp_coeff": 4.0, "unsharp_sigma": 1.2},
    # the same scan without retrieval (a raw propagation-contrast reconstruction), for checks
    "pherc0343p-raw": {"voxel_um": 2.215, "energy_kev": 111.0, "prop_mm": 400.0, "db_recon": 0.0,
                       "unsharp_coeff": 0.0},
    # pure absorption, no phase, no unsharp: the plain parallel-beam control
    "absorption": {"prop_mm": 0.0, "db_recon": 0.0, "unsharp_coeff": 0.0},
}


class ProjError(ValueError):
    pass


def _np():
    import numpy as np
    return np


def params(over=None, preset=None):
    """DEFAULTS, then PRESETS[preset], then OVER; unknown keys and impossible values raise ProjError."""
    p = dict(DEFAULTS)
    if preset:
        if preset not in PRESETS:
            raise ProjError(f"unknown preset {preset!r}; one of {sorted(PRESETS)}")
        p.update(PRESETS[preset])
    for k, v in (over or {}).items():
        if k not in DEFAULTS:
            raise ProjError(f"unknown parameter {k!r}")
        if isinstance(DEFAULTS[k], int) and not float(v).is_integer():
            raise ProjError(f"{k} must be a whole number, not {v}")
        p[k] = type(DEFAULTS[k])(v)
    for k in ("voxel_um", "energy_kev", "mu_mm", "photons", "n_flats", "pool_z", "nz", "batch"):
        if not p[k] > 0:
            raise ProjError(f"{k} must be above 0")
    for k in ("prop_mm", "db_object", "db_recon", "unsharp_coeff", "det_sigma", "gain_sd", "zinger_rate",
              "beam_sd", "angles", "pad"):
        if p[k] < 0:
            raise ProjError(f"{k} must be 0 or more")
    if p["pool_z"] > p["nz"]:
        raise ProjError("pool_z must not exceed nz")
    if p["bright"] == p["air"]:
        raise ProjError("bright must differ from air")
    return p


def from_frame(rec, over=None):
    """Parameters from a scan's record: a JSON dict of scan fields (catalogue voxel_um,
    energy_keV, detector_distance_mm; volume phase method, delta_beta, unsharp_coeff, unsharp_sigma). A record with
    no phase entry gets db_recon 0 (no retrieval); one with two different phase entries raises ProjError."""
    cat = rec.get("catalogue") or {}
    out = {}
    for src, dst in (("voxel_um", "voxel_um"), ("energy_keV", "energy_kev"), ("detector_distance_mm", "prop_mm")):
        if cat.get(src) is not None:
            out[dst] = float(cat[src])
    ph = [x for x in ((rec.get("volume") or {}).get("phase") or []) if x]
    sigs = {(x.get("method"), x.get("delta_beta"), x.get("unsharp_coeff"), x.get("unsharp_sigma")) for x in ph}
    if len(sigs) > 1:
        raise ProjError(f"the record has {len(sigs)} different phase entries; pick one by hand")
    if not ph:
        out["db_recon"] = 0.0
    else:
        x = ph[0]
        if str(x.get("method", "")).lower() == "paganin":
            out["db_recon"] = float(x.get("delta_beta") or 0.0)
        else:
            out["db_recon"] = 0.0
        out["unsharp_coeff"] = float(x.get("unsharp_coeff") or 0.0)
        out["unsharp_sigma"] = float(x.get("unsharp_sigma") or DEFAULTS["unsharp_sigma"])
    out.update(over or {})
    return params(out)


def fresnel_number(p):
    """lambda z / px^2: the propagation's strength in pixel units (0 for no propagation)."""
    lam_um = WAVE_UM_KEV / float(p["energy_kev"])
    return lam_um * float(p["prop_mm"]) * 1000.0 / float(p["voxel_um"]) ** 2


def mu_px(p):
    """Attenuation of density 1 per native pixel."""
    return float(p["mu_mm"]) * float(p["voxel_um"]) / 1000.0


def paganin_length(p):
    """The Paganin filter's length scale, px: sqrt(pi F delta/beta) (0 without retrieval)."""
    return math.sqrt(math.pi * fresnel_number(p) * float(p["db_recon"]))


def n_angles(p, n):
    """Projections over 180 degrees for an N x N object: `angles`, or pi/2 times its diagonal (Nyquist)."""
    return int(p["angles"]) if int(p["angles"]) > 0 else int(math.ceil(math.pi / 2 * n * math.sqrt(2)))


def _ramlak(np, n):
    """Transfer function of the spatial Ram-Lak kernel (Kak and Slaney) on a length-N zero-padded row."""
    j = np.minimum(np.arange(n), n - np.arange(n)).astype(float)     # circular distance from 0
    k = np.where(j % 2 == 1, -1.0 / (math.pi ** 2 * np.maximum(j, 1) ** 2), 0.0)
    k[0] = 0.25
    return np.real(np.fft.fft(k))


def _fft_len(n):
    m = 1
    while m < n:
        m *= 2
    return m


def project(mu, theta, cx=0.0, cy=0.0, start=None, width=None):
    """Line integrals of the N x N image MU (per pixel) at angles THETA (radians), pixel-driven with linear
    splatting, on detector pixels at absolute positions START[k] + j (j < WIDTH) along the axis that passes through
    the rotation centre, which lies at (-cx, -cy) from the image centre. Returns (len(theta), WIDTH)."""
    np = _np()
    n = mu.shape[0]
    c = (n - 1) / 2.0
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64)
    xs, ys, w = (xx - c).ravel(), (yy - c).ravel(), mu.ravel().astype(np.float64)
    keep = w != 0
    xs, ys, w = xs[keep], ys[keep], w[keep]
    theta = np.asarray(theta, np.float64)
    out = np.zeros((len(theta), width))
    for k, th in enumerate(theta):
        t = (xs + cx) * math.cos(th) + (ys + cy) * math.sin(th) - start[k]
        i0 = np.floor(t).astype(np.int64)
        f = t - i0
        ok = (i0 >= 0) & (i0 + 1 < width)
        out[k] = (np.bincount(i0[ok], w[ok] * (1 - f[ok]), width)
                  + np.bincount(i0[ok] + 1, w[ok] * f[ok], width))
    return out


def detector_rows(P, p, flat_abs, starts, rng, abs0, Q=None):
    """Steps 2 to 6 for a batch of projections P (B, W): the retrieved, pooled detector rows (B, W). Q: the
    projections of mu times delta/beta when the materials differ (default db_object times P)."""
    np = _np()
    B, W = P.shape
    nz = int(p["nz"])
    F = fresnel_number(p)
    ft = np.fft.fftfreq(W)
    fz = np.fft.fftfreq(nz)
    amp = np.exp(-P / 2.0)
    if F > 0 and p["db_object"] > 0:
        psi = amp * np.exp(-0.5j * (float(p["db_object"]) * P if Q is None else Q))
        psi = np.fft.ifft(np.fft.fft(psi, axis=1) * np.exp(-1j * math.pi * F * ft ** 2)[None], axis=1)
        inten = np.abs(psi) ** 2
    else:
        inten = amp ** 2
    I0 = float(p["photons"])
    counts = I0 * inten[:, None, :] * np.ones((1, nz, 1))
    counts = counts + np.sqrt(np.maximum(counts, 0)) * rng.standard_normal((B, nz, W))
    if p["zinger_rate"] > 0:
        hit = rng.random((B, nz, W)) < float(p["zinger_rate"])
        counts = counts + hit * float(p["zinger_amp"]) * I0
    fr = np.fft.rfftfreq(W)
    f2 = fz[:, None] ** 2 + fr[None, :] ** 2                    # the half spectrum rfft2 keeps
    if p["det_sigma"] > 0:
        G = np.exp(-2 * math.pi ** 2 * float(p["det_sigma"]) ** 2 * f2)
        counts = np.fft.irfft2(np.fft.rfft2(counts, axes=(1, 2)) * G[None], s=(nz, W), axes=(1, 2))
    if p["beam_sd"] > 0:
        counts = counts * (1 + float(p["beam_sd"]) * rng.standard_normal(B))[:, None, None]
    idx = (np.asarray(starts, np.int64) - abs0)[:, None] + np.arange(W)[None]
    flat = flat_abs[:, idx].transpose(1, 0, 2)                  # (B, nz, W), static on the detector
    norm = counts / flat
    X = np.fft.rfft2(norm, axes=(1, 2))
    if p["db_recon"] > 0 and F > 0:
        X = X / (1.0 + math.pi * F * float(p["db_recon"]) * f2)[None]
    c = float(p["unsharp_coeff"])
    if c > 0:                                      # nabu: on the retrieved intensity, before the log
        X = X * ((1 + c) - c * np.exp(-2 * math.pi ** 2 * float(p["unsharp_sigma"]) ** 2 * f2))[None]
    ret = -np.log(np.maximum(np.fft.irfft2(X, s=(nz, W), axes=(1, 2)), 1e-6))
    X = np.fft.rfft2(ret, axes=(1, 2))
    a = (nz - int(p["pool_z"])) // 2                             # the mean of the pooled rows, straight from
    r = np.arange(a, a + int(p["pool_z"]))                       # the spectrum: one weighted sum over fz
    wz = np.exp(2j * math.pi * np.outer(np.arange(nz), r) / nz).mean(1) / nz
    return np.fft.irfft(np.einsum("bzf,z->bf", X, wz), n=W, axis=1)


def simulate(mu, p, cx=0.0, cy=0.0, roi=None, seed=0, progress=None, db=None):
    """Reconstruct the N x N slice MU (attenuation per pixel; zero outside the object) through the whole chain.
    The rotation axis is at (-cx, -cy) px from the slice centre. ROI: the central ROI x ROI pixels reconstructed
    (default N). DB: an optional N x N map of each pixel's delta/beta (two materials, such as ink on papyrus);
    default db_object everywhere. Returns the reconstruction (attenuation per pixel), float32."""
    np = _np()
    mu = np.asarray(mu, np.float64)
    n = mu.shape[0]
    if mu.shape != (n, n):
        raise ProjError("mu must be square")
    roi = n if roi is None else int(roi)
    rng = np.random.default_rng(int(seed))
    na = n_angles(p, n)
    theta = np.arange(na) * math.pi / na
    half = int(math.ceil(n * math.sqrt(2) / 2)) + 2
    pad = int(p["pad"])
    W = _fft_len(2 * (half + pad))
    tc = cx * np.cos(theta) + cy * np.sin(theta)
    starts = np.floor(tc).astype(np.int64) - W // 2
    nz = int(p["nz"])
    abs0 = int(starts.min()) - 8
    span = int(starts.max()) + W + 8 - abs0
    flat = float(p["photons"]) + math.sqrt(float(p["photons"]) / float(p["n_flats"])) * rng.standard_normal((nz, span))
    if p["det_sigma"] > 0:
        fz, fs = np.fft.fftfreq(nz), np.fft.fftfreq(span)
        G = np.exp(-2 * math.pi ** 2 * float(p["det_sigma"]) ** 2 * (fz[:, None] ** 2 + fs[None] ** 2))
        flat = np.real(np.fft.ifft2(np.fft.fft2(flat) * G))
    if p["gain_sd"] > 0:                                  # the recorded frames see a gain the flat missed
        flat = flat / (1 + float(p["gain_sd"]) * rng.standard_normal(span))[None]
    L = 2 * W
    H = _ramlak(np, L)
    c = (n - 1) / 2.0
    r0 = (n - roi) // 2
    yy, xx = np.mgrid[r0:r0 + roi, r0:r0 + roi].astype(np.float64)
    xs, ys = (xx - c).ravel() + cx, (yy - c).ravel() + cy
    rec = np.zeros(roi * roi)
    B = int(p["batch"])
    for b0 in range(0, na, B):
        th, st = theta[b0:b0 + B], starts[b0:b0 + B]
        P = project(mu, th, cx, cy, st.astype(np.float64), W)
        Q = None if db is None else project(mu * db, th, cx, cy, st.astype(np.float64), W)
        rows = detector_rows(P, p, flat, st, rng, abs0, Q)
        q = np.real(np.fft.ifft(np.fft.fft(rows, L, axis=1) * H[None], axis=1))[:, :W]
        for k in range(len(th)):
            t = xs * math.cos(th[k]) + ys * math.sin(th[k]) - st[k]
            i0 = np.clip(np.floor(t).astype(np.int64), 0, W - 2)
            f = t - i0
            rec += q[k, i0] * (1 - f) + q[k, i0 + 1] * f
        if progress and (b0 // B) % 20 == 0:
            progress(f"PROGRESS {min(b0 + B, na)}/{na}")
    return (rec * math.pi / na).reshape(roi, roi).astype(np.float32)


def to_gray(rec, p):
    """Reconstruction (attenuation per pixel) to gray: air + (bright - air) * rec / mu_px (float)."""
    return float(p["air"]) + (float(p["bright"]) - float(p["air"])) * rec / mu_px(p)


def quantize(g):
    np = _np()
    return np.clip(np.rint(g), 0, 255).astype(np.uint8)


def pool(img, f):
    """Mean of F x F blocks (an OME pyramid level step of F), cropping any remainder."""
    np = _np()
    a = np.asarray(img, np.float64)
    h, w = a.shape[0] // f * f, a.shape[1] // f * f
    return a[:h, :w].reshape(h // f, f, w // f, f).mean((1, 3))


def scroll_slice(scroll, z, y0, x0, n, factor=4, pool_z=4, chunk=1 << 16):
    """Density (kit.scrollsim2 units, a ply about 1) of an N x N native grid with FACTOR native pixels per scroll
    voxel, starting at scroll voxel (y0, x0), averaged over POOL_Z native rows centred on voxel z (the rows the
    pooled output slice holds). Uses the scroll's point sampler, so edges are sharp at native resolution."""
    np = _np()
    g = (np.arange(n) + 0.5) / factor
    yy, xx = np.meshgrid(y0 + g, x0 + g, indexing="ij")
    acc = np.zeros(n * n)
    for k in range(pool_z):
        zz = z + (k + 0.5) / pool_z - 0.5
        c = np.stack([xx.ravel(), yy.ravel(), np.full(n * n, float(zz))], 1)
        for a in range(0, len(c), chunk):              # bounded memory, as kit.scrollsim2.density_block does
            acc[a:a + chunk] += scroll.voxels(c[a:a + chunk], width=1.0 / factor)[0]
    return (acc / pool_z).reshape(n, n)


def taper(n, edge):
    """A separable cosine window of N with EDGE pixels ramping from 0 to 1 at each side."""
    np = _np()
    w = np.ones(n)
    edge = min(int(edge), n // 2)
    if edge > 0:
        r = 0.5 - 0.5 * np.cos(np.pi * (np.arange(edge) + 0.5) / edge)
        w[:edge], w[n - edge:] = r, r[::-1]
    return np.outer(w, w)


def render(dens, p, roi, cx=0.0, cy=0.0, seed=0, edge=64, progress=None, db=None):
    """A density slice (N x N native, scrollsim2 units) through the chain: gray (float) on the central ROI. DB: an
    optional delta/beta map (see simulate)."""
    m = dens * taper(dens.shape[0], edge) * mu_px(p)
    return to_gray(simulate(m, p, cx, cy, roi=roi, seed=seed, progress=progress, db=db), p)


def report(p):
    """The derived numbers a run should record."""
    return {"version": VERSION, "fresnel_number": round(fresnel_number(p), 5),
            "paganin_length_px": round(paganin_length(p), 3), "mu_px": mu_px(p),
            "noise_rel_per_projection": round(1 / math.sqrt(float(p["photons"])), 6),
            "flat_rel": round(1 / math.sqrt(float(p["photons"]) * float(p["n_flats"])), 6)}


def _parse_set(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise ProjError(f"--set wants KEY=VALUE, not {it!r}")
        k, v = it.split("=", 1)
        out[k] = float(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.scrollproj", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("params", help="print the parameters and derived numbers")
    a.add_argument("--preset", default="pherc0343p")
    a.add_argument("--frame", help="a JSON scan record to take the scan from")
    a.add_argument("--set", action="append", default=[])
    b = sub.add_parser("phantom", help="reconstruct a disk phantom and print its centre and noise")
    b.add_argument("--preset", default="pherc0343p")
    b.add_argument("--set", action="append", default=[])
    b.add_argument("--n", type=int, default=128)
    b.add_argument("--out", help="write the reconstruction (.npy)")
    s = sub.add_parser("slice", help="render one native slice of a kit.scrollsim2 scroll")
    s.add_argument("--preset", default="pherc0343p")
    s.add_argument("--set", action="append", default=[])
    s.add_argument("--sim-preset", default="smoke", help="kit.scrollsim2 preset")
    s.add_argument("--z", type=int, required=True)
    s.add_argument("--y0", type=float, required=True)
    s.add_argument("--x0", type=float, required=True)
    s.add_argument("--n", type=int, default=256, help="native pixels of the object slice")
    s.add_argument("--roi", type=int, default=128)
    s.add_argument("--axis", type=float, nargs=2, default=(0.0, 0.0), metavar=("CX", "CY"))
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", required=True, help="output .npy (gray, float32, native)")
    args = ap.parse_args(argv)
    try:
        over = _parse_set(args.set)
        if args.cmd == "params":
            if args.frame:
                with open(args.frame) as fh:
                    p = from_frame(json.load(fh), over)
            else:
                p = params(over, args.preset)
            print(json.dumps({"params": p, "derived": report(p)}, indent=1))
            return 0
        p = params(over, args.preset)
        np = _np()
        if args.cmd == "phantom":
            n = args.n
            yy, xx = np.mgrid[0:n, 0:n] - (n - 1) / 2.0
            dens = (np.hypot(yy, xx) < n * 0.3).astype(float)
            g = render(dens, p, n, edge=0)
            c = g[n // 2 - n // 10:n // 2 + n // 10, n // 2 - n // 10:n // 2 + n // 10]
            print(json.dumps({"centre_mean": round(float(c.mean()), 3), "centre_sd": round(float(c.std()), 3),
                              "expect": p["bright"], **report(p)}))
            if args.out:
                np.save(args.out, g.astype(np.float32))
            return 0
        from kit import scrollsim2 as s2
        sc = s2.Scroll2(s2.params(preset=args.sim_preset))
        dens = scroll_slice(sc, args.z, args.y0, args.x0, args.n, pool_z=int(p["pool_z"]))
        g = render(dens, p, args.roi, args.axis[0], args.axis[1], args.seed, progress=print)
        np.save(args.out, g.astype(np.float32))
        print(json.dumps({"out": args.out, "shape": list(g.shape), **report(p)}))
        return 0
    except ProjError as exc:
        print(f"scrollproj: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
