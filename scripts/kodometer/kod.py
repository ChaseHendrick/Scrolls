"""Kollesis odometer kill test (24 Nov 2026; readout rules fixed before the run, first used on a PHerc1447
development trace, result in docs/tools/kodometer.md).

Idea (Community report: Diego-dcv's "kollesis chirp", Discord show-and-tell, 25 Jul 2026; Janko 2016 on kollema
averages): a roll is glued from sheets, and each join (kollesis) is a full-height band where two sheets overlap, so
sheet thickness along the roll should repeat at the sheet width. This script asks only whether that periodicity
is visible in the CT along one long trace. It reads CT and a mesh, never ink, labels or predictions.

  python scripts/kodometer/kod.py profile --coils DIR --out BAND.npz [--threads 16]
        CT thickness (FWHM along the normal) at every vertex of every coil (one winding ring) in DIR
  python scripts/kodometer/kod.py readout --bands A.npz B.npz --out RESULT.json
        the frozen readout, once
  python scripts/kodometer/kod.py fixture --out DIR [--joins]
        synthetic bands for the rehearsal (known answer)

The profile step needs numpy, scipy and tifffile; the readout needs numpy only.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import glob
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import warnings

import numpy as np

warnings.filterwarnings("ignore", message="All-NaN slice")
warnings.filterwarnings("ignore", message="Mean of empty slice")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

VOLUME = ("https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc1447/volumes/"
          "20250521151220-8.640um-1.2m-116keV-masked.zarr/0")
SHAPE = (24297, 8343, 8343)          # level 0 z, y, x, uint8, uncompressed 128^3 chunks
CHUNK = 128
VOXEL_CM = 8.64e-4

# [prereg section 3] the thickness measure
T_HALF = 10.0          # samples along the normal from -T_HALF to +T_HALF voxels (about half the winding pitch)
T_STEP = 0.5
SNAP = 4.0             # the sheet peak is the CT maximum within +-SNAP voxels of the mesh
ROW_MARGIN = 12        # rows used: z at least this far inside the loaded two-chunk slab

# [prereg section 4] the readout
MIN_ROWS = 0.5         # a column's thickness is the median over rows when at least half its rows are valid
MIN_COIL_GEOM = 0.2    # a coil enters the chain when at least this share of its columns has a mesh position
ANGLE_BINS = 64        # angle-locked component: median over +-ANGLE_WIN coils in 64 angle bins
ANGLE_WIN = 10
DS_CM = 0.1            # uniform resampling step along the roll
HP_CM = 50.0           # high-pass: subtract a centered running median of this width
BAND = (8.0, 25.0)     # primary period band, cm
SUBBAND = (12.0, 25.0) # the theory note's band, reported beside it
PMIN, PMAX = 6.0, 40.0 # periods shown in the spectrum
OVERSAMPLE = 4
BLOCK = 8              # null: coils permuted within consecutive blocks of 8
N_NULL = 999
ALPHA_A = 0.01
ALPHA_B = 0.05
PERIOD_TOL = 0.10
N_INJ = 40
N_INJ_NULL = 99
INJ_GAIN = 0.25        # literature thickness gain at a join 1.0 to 1.5 times (published kollesis measurements; see docs/tools/kodometer.md)
INJ_GAIN_LOW = 0.10    # descriptive only: power at a weaker join
INJ_WIDTH_CM = 1.25    # overlap width 1.0 to 1.5 cm (Janko 2016)
INJ_W = (8.0, 20.0)    # injected sheet width range, cm
INJ_JITTER = 0.03      # neighboring sheets differ by a few percent
POWER_MIN = 0.8
SEED = 20261124


def say(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- profile (CT thickness along each coil)

def read_coils(d):
    import tifffile
    coils = []
    for c in sorted(glob.glob(os.path.join(d, "coil-id*"))):
        X = np.stack([tifffile.imread(os.path.join(c, f"{a}.tif")) for a in "xyz"], -1).astype(np.float64)
        coils.append((os.path.basename(c), X))
    if not coils:
        raise SystemExit(f"no coil-id* folders in {d}")
    return coils


def grid_normals_circular(X):
    """Normals of a coil grid (rows = z, columns = angle, closed in angle)."""
    valid = (X > -0.5).all(-1) & np.isfinite(X).all(-1)
    dr = np.zeros_like(X)
    dr[1:-1] = X[2:] - X[:-2]
    dc = np.roll(X, -1, axis=1) - np.roll(X, 1, axis=1)
    n = np.cross(dc, dr)
    norm = np.linalg.norm(n, axis=-1)
    ok = np.zeros_like(valid)
    ok[1:-1] = (valid[1:-1] & valid[2:] & valid[:-2] & np.roll(valid, 1, 1)[1:-1] & np.roll(valid, -1, 1)[1:-1]
                & (norm[1:-1] > 1e-9))
    out = np.zeros_like(X)
    out[ok] = n[ok] / norm[ok][:, None]
    return out, ok, valid


def fwhm(prof, t):
    """Full width at half maximum of the sheet peak in each row of prof (n, m) sampled at t (m,), voxels.
    The peak is the maximum within |t| <= SNAP; the half level is midway between the peak and the mean of the
    minima on each side; NaN when either side never falls below the half level inside the window."""
    n, m = prof.shape
    inner = np.abs(t) <= SNAP + 1e-9
    idx_in = np.nonzero(inner)[0]
    pk = idx_in[np.argmax(prof[:, inner], axis=1)]
    rows = np.arange(n)
    peak = prof[rows, pk]
    j = np.arange(m)[None, :]
    left_mask = j < pk[:, None]
    right_mask = j > pk[:, None]
    big = np.float64(1e30)
    lmin = np.where(left_mask, prof, big).min(1)
    rmin = np.where(right_mask, prof, big).min(1)
    ok = left_mask.any(1) & right_mask.any(1)
    base = 0.5 * (lmin + rmin)
    half = base + 0.5 * (peak - base)
    below = prof < half[:, None]
    # nearest index left of the peak below half, and right of it
    li = np.where(left_mask & below, j, -1).max(1)
    ri = np.where(right_mask & below, j, m).min(1)
    ok &= (li >= 0) & (ri < m) & (peak > base)
    out = np.full(n, np.nan)
    if ok.any():
        r = rows[ok]
        a, b = li[ok], ri[ok]
        h = half[ok]
        # linear crossing between a and a+1, and between b-1 and b
        pa, pa1 = prof[r, a], prof[r, a + 1]
        pb1, pb = prof[r, b - 1], prof[r, b]
        xl = t[a] + (h - pa) / np.where(pa1 - pa == 0, 1, pa1 - pa) * T_STEP
        xr = t[b - 1] + (pb1 - h) / np.where(pb1 - pb == 0, 1, pb1 - pb) * T_STEP
        out[ok] = xr - xl
    return out


def fetch_chunk(zc, yc, xc, cache=None):
    url = f"{VOLUME}/{zc}/{yc}/{xc}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                b = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None          # fill value 0
            if attempt == 4:
                raise
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)
    a = np.frombuffer(b, np.uint8)
    full = CHUNK ** 3
    if a.size != full:
        raise SystemExit(f"chunk {zc}/{yc}/{xc}: {a.size} bytes, expected {full}")
    return a.reshape(CHUNK, CHUNK, CHUNK)


def load_slab(z0, pts_yx, threads):
    """Level 0 CT for z0..z0+2*CHUNK over the chunks the sample points touch (with a one-voxel margin)."""
    y0 = int(max(0, np.floor(pts_yx[:, 0].min()) - 2)) // CHUNK * CHUNK
    x0 = int(max(0, np.floor(pts_yx[:, 1].min()) - 2)) // CHUNK * CHUNK
    y1 = min(SHAPE[1], (int(np.ceil(pts_yx[:, 0].max())) + 2) // CHUNK * CHUNK + CHUNK)
    x1 = min(SHAPE[2], (int(np.ceil(pts_yx[:, 1].max())) + 2) // CHUNK * CHUNK + CHUNK)
    need = set()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            yy = np.clip(np.floor(pts_yx[:, 0]) + dy, 0, SHAPE[1] - 1).astype(int) // CHUNK
            xx = np.clip(np.floor(pts_yx[:, 1]) + dx, 0, SHAPE[2] - 1).astype(int) // CHUNK
            need |= set(zip(yy.tolist(), xx.tolist()))
    vol = np.zeros((2 * CHUNK, y1 - y0, x1 - x0), np.uint8)
    jobs = [(z0 // CHUNK + k, yc, xc) for k in (0, 1) for (yc, xc) in sorted(need)]
    say(f"slab z {z0}..{z0 + 2 * CHUNK}: {len(jobs)} chunks ({len(jobs) * 2} MB)")
    t0 = time.time()
    done = 0
    with cf.ThreadPoolExecutor(threads) as ex:
        futs = {ex.submit(fetch_chunk, *j): j for j in jobs}
        for f in cf.as_completed(futs):
            zc, yc, xc = futs.pop(f)          # drop the finished future so its chunk is freed
            a = f.result()
            done += 1
            if a is not None:
                vol[(zc * CHUNK - z0):(zc * CHUNK - z0) + CHUNK,
                    yc * CHUNK - y0:yc * CHUNK - y0 + CHUNK, xc * CHUNK - x0:xc * CHUNK - x0 + CHUNK] = a
            if done % 200 == 0:
                say(f"PROGRESS {done}/{len(jobs)} chunks, {time.time() - t0:.0f} s")
    return vol, (z0, y0, x0), len(jobs), time.time() - t0


def sample_profiles(vol, off, P, N, t):
    from scipy.ndimage import map_coordinates
    pts = P[:, None, :] + t[None, :, None] * N[:, None, :]          # (n, m, xyz)
    zyx = np.stack([pts[..., 2] - off[0], pts[..., 1] - off[1], pts[..., 0] - off[2]], 0).reshape(3, -1)
    v = map_coordinates(vol, zyx, order=1, mode="constant", cval=0.0, prefilter=False, output=np.float64)
    return v.reshape(pts.shape[:2])


def coil_digest(d):
    """SHA-256 over the coil tifs' own SHA-256 lines, as a run's inputs record stores it."""
    root = os.path.dirname(os.path.abspath(d).rstrip("/"))
    rows = []
    for f in sorted(glob.glob(os.path.join(d, "coil-id*", "*.tif"))):
        rows.append(f"{hashlib.sha256(open(f, 'rb').read()).hexdigest()}  {os.path.relpath(f, root)}\n")
    return hashlib.sha256("".join(rows).encode()).hexdigest()


def cmd_profile(a):
    if a.expect_digest:
        got = coil_digest(a.coils)
        if got != a.expect_digest:
            raise SystemExit(f"coil digest {got} is not the pinned {a.expect_digest}")
    coils = read_coils(a.coils)
    zs = np.concatenate([X[..., 2][(X > -0.5).all(-1)] for _, X in coils])
    z0 = int(np.ceil(zs.min() / CHUNK) * CHUNK)
    if z0 + 2 * CHUNK > zs.max() + 1:
        raise SystemExit("the coil band does not hold two whole chunk layers")
    t = np.arange(-T_HALF, T_HALF + 1e-9, T_STEP)
    recs = []
    allpts = []
    for name, X in coils:
        N, ok, valid = grid_normals_circular(X)
        rowz = np.nanmedian(np.where(valid, X[..., 2], np.nan), axis=1) if valid.any() else np.full(X.shape[0], np.nan)
        userow = (rowz >= z0 + ROW_MARGIN) & (rowz <= z0 + 2 * CHUNK - 1 - ROW_MARGIN)
        use = ok & userow[:, None]
        recs.append((name, X, N, ok, valid, use))
        if use.any():
            for sgn in (-1.0, 0.0, 1.0):          # the sample segment's ends and middle (T_HALF < CHUNK)
                allpts.append((X[use] + sgn * (T_HALF + 2) * N[use])[:, [1, 0]])
    vol, off, nchunks, secs = load_slab(z0, np.concatenate(allpts), a.threads)
    K = len(coils)
    R, C = coils[0][1].shape[:2]
    T = np.full((K, R, C), np.nan, np.float32)
    M = np.full((K, R, C), np.nan, np.float32)        # secondary, descriptive: CT mass within +-5 voxels of the peak
    XY = np.full((K, C, 2), np.nan)
    for k, (name, X, N, ok, valid, use) in enumerate(recs):
        if valid.any():
            XY[k] = np.nanmedian(np.where(valid[..., None], X[..., :2], np.nan), axis=0)
        if not use.any():
            continue
        prof = sample_profiles(vol, off, X[use], N[use], t)
        T[k][use] = fwhm(prof, t)
        inner = np.abs(t) <= SNAP + 1e-9
        pk = np.nonzero(inner)[0][np.argmax(prof[:, inner], 1)]
        jj = np.arange(len(t))[None, :]
        win = np.abs(jj - pk[:, None]) * T_STEP <= 5.0
        M[k][use] = (prof * win).sum(1) * T_STEP
        if k % 20 == 0:
            say(f"PROGRESS coil {k + 1}/{K}")
    fin = np.isfinite(T)
    if np.isinf(T).any() or (fin.sum() == 0):
        raise SystemExit("non-finite or empty thickness table")
    meta = dict(coils=[r[0] for r in recs], z0=z0, rows_used=int(sum(r[5].any(1).sum() for r in recs)),
                chunks=nchunks, fetch_seconds=round(secs, 1), volume=VOLUME, t_half=T_HALF, t_step=T_STEP,
                snap=SNAP, valid_share=float(fin.mean()), median_fwhm_vox=float(np.nanmedian(T)))
    np.savez_compressed(a.out, T=T, M=M, XY=XY, meta=json.dumps(meta))
    say(json.dumps(meta))


# ---------------------------------------------------------------- readout

def column_thickness(T):
    nrow = np.isfinite(T).sum(1)
    with np.errstate(all="ignore"):
        Tc = np.nanmedian(np.where(np.isfinite(T), T, np.nan), axis=1)
    rows_possible = np.isfinite(T).any(2).sum(1)           # rows with any value in this coil
    need = np.maximum(1, np.ceil(MIN_ROWS * np.maximum(rows_possible, 1)))[:, None]
    Tc[nrow < need] = np.nan
    return Tc                                              # (K, C)


def fill_circular(xy, cen):
    """A closed ring's positions over missing columns, interpolated in polar coordinates about cen (radius and
    unwrapped angle linear in column index, circular), so a gap follows the ring instead of its chord."""
    C = xy.shape[0]
    ok = np.isfinite(xy).all(1)
    if ok.sum() < 2:
        return None
    idx = np.nonzero(ok)[0]
    d = xy[idx] - cen
    r = np.hypot(d[:, 0], d[:, 1])
    phi = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
    turn = 2 * np.pi * np.sign(phi[-1] - phi[0]) if len(idx) > 1 and phi[-1] != phi[0] else 2 * np.pi
    ext = np.concatenate([idx - C, idx, idx + C])
    R = np.interp(np.arange(C), ext, np.tile(r, 3))
    PH = np.interp(np.arange(C), ext, np.concatenate([phi - turn, phi, phi + turn]))
    out = np.stack([cen[0] + R * np.cos(PH), cen[1] + R * np.sin(PH)], 1)
    out[ok] = xy[ok]
    return out


def chain(XY):
    """The longest run of consecutive coils with a mesh position on at least MIN_COIL_GEOM of columns, and the
    direction along which the spiral advances (geometry only)."""
    K, C, _ = XY.shape
    good = np.isfinite(XY).all(2).mean(1) >= MIN_COIL_GEOM
    best, cur, start = (0, 0), 0, 0
    for k in range(K):
        if good[k]:
            if cur == 0:
                start = k
            cur += 1
            if cur > best[1] - best[0]:
                best = (start, start + cur)
        else:
            cur = 0
    k0, k1 = best
    cen = np.nanmean(XY[k0:k1].reshape(-1, 2), 0)
    rings = [fill_circular(XY[k], cen) for k in range(k0, k1)]
    rad = [np.linalg.norm(r - cen, axis=1) for r in rings]
    fwd = np.median([abs(rad[i][-1] - rad[i + 1][0]) for i in range(len(rings) - 1)])
    rev = np.median([abs(rad[i][0] - rad[i + 1][-1]) for i in range(len(rings) - 1)])
    direction = 1 if fwd <= rev else -1
    return k0, k1, rings, direction, dict(seam_fwd=float(fwd), seam_rev=float(rev))


def arc_positions(rings, direction, order, link_cm):
    """s (cm) of every column of every coil in `order` (indices into rings), the spiral read in `direction`;
    consecutive coils joined by a step of link_cm. Returns list of (coil index, column indices, s)."""
    out = []
    s0 = 0.0
    for i in order:
        r = rings[i] if direction == 1 else rings[i][::-1]
        cols = np.arange(r.shape[0]) if direction == 1 else np.arange(r.shape[0])[::-1]
        step = np.linalg.norm(np.diff(r, axis=0), axis=1) * VOXEL_CM
        s = s0 + np.concatenate([[0.0], np.cumsum(step)])
        out.append((i, cols, s))
        s0 = s[-1] + link_cm
    return out


def angle_bins(Tc):
    """Per coil, the median thickness in each of ANGLE_BINS angle bins (K, ANGLE_BINS)."""
    K, C = Tc.shape
    b = np.arange(C) * ANGLE_BINS // C
    with np.errstate(all="ignore"):
        return np.stack([np.nanmedian(Tc[:, b == q], axis=1) for q in range(ANGLE_BINS)], 1), b


def angle_removed(Tc, order, Tb=None):
    """T minus its angle-locked part: per coil, the median over the +-ANGLE_WIN coils next to it in `order` of
    each angle bin."""
    if Tb is None:
        Tb, b = angle_bins(Tc)
    else:
        Tb, b = Tb
    K = len(order)
    pad = np.full((K + 2 * ANGLE_WIN, Tb.shape[1]), np.nan)
    pad[ANGLE_WIN:ANGLE_WIN + K] = Tb[order]
    win = np.lib.stride_tricks.sliding_window_view(pad, 2 * ANGLE_WIN + 1, axis=0)   # (K, nb, 2W+1)
    with np.errstate(all="ignore"):
        A = np.nanmedian(win, axis=2)                                               # (K, nb) in `order`
    out = np.full_like(Tc, np.nan)
    out[order] = Tc[order] - A[:, b]
    return out


def resample(segments, R):
    smax = segments[-1][2][-1]
    n = int(np.ceil(smax / DS_CM)) + 1
    acc = np.zeros(n)
    cnt = np.zeros(n)
    for k, cols, s in segments:
        v = R[k, cols]
        ok = np.isfinite(v)
        i = np.floor(s[ok] / DS_CM).astype(int)
        np.add.at(acc, i, v[ok])
        np.add.at(cnt, i, 1)
    x = np.full(n, np.nan)
    m = cnt > 0
    x[m] = acc[m] / cnt[m]
    return x


def highpass(x):
    w = int(round(HP_CM / DS_CM)) | 1
    h = w // 2
    n = len(x)
    # running median on a coarse grid (every 1 cm), interpolated: exact enough for a 50 cm trend
    step = int(round(1.0 / DS_CM))
    centers = np.arange(0, n, step)
    pad = np.concatenate([np.full(h, np.nan), x, np.full(h, np.nan)])
    idx = centers[:, None] + np.arange(w)[None, :]
    seg = pad[idx]
    with np.errstate(all="ignore"):
        med = np.nanmedian(seg, axis=1)
    med[np.isfinite(seg).sum(1) < 0.1 * w] = np.nan
    ok = np.isfinite(med)
    if ok.sum() < 2:
        return np.full(n, np.nan)
    trend = np.interp(np.arange(n), centers[ok], med[ok])
    y = x - trend
    mad = np.nanmedian(np.abs(y - np.nanmedian(y))) * 1.4826
    return y / mad if mad > 0 else y


def spectrum(y):
    """Periodogram of the gappy uniform series y (NaN = gap) by zero filling, normalised by the variance and the
    number of valid samples, on an OVERSAMPLE-padded FFT grid; returns periods (cm) and power within PMIN..PMAX."""
    ok = np.isfinite(y)
    v = np.where(ok, y - np.nanmean(y), 0.0)
    n = len(v)
    nf = int(2 ** np.ceil(np.log2(n * OVERSAMPLE)))
    F = np.fft.rfft(v, nf)
    f = np.fft.rfftfreq(nf, DS_CM)
    nv = ok.sum()
    var = (v[ok] ** 2).mean()
    P = (np.abs(F) ** 2) / (nv * var)
    with np.errstate(divide="ignore"):
        per = np.where(f > 0, 1.0 / f, np.inf)
    keep = (per >= PMIN) & (per <= PMAX)
    return per[keep], P[keep]


def band_stat(per, P, band):
    m = (per >= band[0]) & (per <= band[1])
    i = np.argmax(P[m])
    return float(P[m][i]), float(per[m][i])


class Band:
    def __init__(self, T, XY):
        self.Tc = column_thickness(T)
        self.k0, self.k1, self.rings, self.direction, self.seam = chain(XY)
        idx = np.arange(self.k0, self.k1)
        self.Tc = self.Tc[idx]
        rings = self.rings
        links = []
        for i in range(len(rings) - 1):
            a = rings[i][-1] if self.direction == 1 else rings[i][0]
            b = rings[i + 1][0] if self.direction == 1 else rings[i + 1][-1]
            links.append(np.linalg.norm(a - b) * VOXEL_CM)
        self.link_cm = float(np.median(links)) if links else 0.0
        self.K = len(rings)
        self.Tb = angle_bins(self.Tc)

    def series(self, order, Tc=None):
        Tc = self.Tc if Tc is None else Tc
        segs = arc_positions(self.rings, self.direction, order, self.link_cm)
        R = angle_removed(Tc, order, self.Tb if Tc is None else None)
        return highpass(resample(segs, R)), segs

    def stat(self, order, Tc=None, band=BAND):
        y, _ = self.series(order, Tc)
        per, P = spectrum(y)
        return band_stat(per, P, band) + (per, P)

    def null_orders(self, rng, n):
        base = np.arange(self.K)
        for _ in range(n):
            o = base.copy()
            for b0 in range(0, self.K, BLOCK):
                blk = o[b0:b0 + BLOCK]
                o[b0:b0 + BLOCK] = rng.permutation(blk)
            yield o

    def test(self, rng, n_null, Tc=None):
        order = np.arange(self.K)
        y, _ = self.series(order, Tc)
        per, P = spectrum(y)
        obs, obs_per = band_stat(per, P, BAND)
        sub, sub_per = band_stat(per, P, SUBBAND)
        nulls, nsub = [], []
        for o in self.null_orders(rng, n_null):
            yp, _ = self.series(o, Tc)
            pp, PP = spectrum(yp)
            nulls.append(band_stat(pp, PP, BAND)[0])
            nsub.append(band_stat(pp, PP, SUBBAND)[0])
        nulls, nsub = np.array(nulls), np.array(nsub)
        return dict(stat=obs, period_cm=obs_per, p=pvalue(obs, nulls),
                    sub_stat=sub, sub_period_cm=sub_per, sub_p=pvalue(sub, nsub),
                    null_p50=float(np.median(nulls)), null_p99=float(np.quantile(nulls, 0.99)),
                    valid_share=float(np.isfinite(y).mean()), length_cm=float(len(y) * DS_CM),
                    spectrum=dict(period_cm=[round(float(v), 3) for v in per[::max(1, len(per) // 400)]],
                                  power=[round(float(v), 4) for v in P[::max(1, len(per) // 400)]]))

    def inject(self, rng, gain=INJ_GAIN):
        """A copy of the column thickness with synthetic joins at true roll positions s (this chain's s)."""
        W = rng.uniform(*INJ_W)
        segs = arc_positions(self.rings, self.direction, np.arange(self.K), self.link_cm)
        smax = segs[-1][2][-1]
        joins, s = [], rng.uniform(0, W)
        while s < smax:
            joins.append(s)
            s += W * (1 + INJ_JITTER * rng.standard_normal())
        joins = np.array(joins)
        Tc = self.Tc.copy()
        amp = gain * np.nanmedian(self.Tc)
        for k, cols, ss in segs:
            i = np.searchsorted(joins, ss, side="right") - 1
            d = ss - np.where(i >= 0, joins[np.clip(i, 0, None)], -1e9)
            hit = (i >= 0) & (d >= 0) & (d < INJ_WIDTH_CM)
            Tc[k, cols[hit]] += amp
        return Tc, W


def pvalue(obs, nulls):
    """[prereg section 4] (1 + #(null >= observed)) / (1 + n); ties count against the observed value.
    Refuses a non-finite statistic (rule 21) instead of writing a false p."""
    nulls = np.asarray(nulls, np.float64)
    if not np.isfinite(obs) or nulls.size == 0 or not np.isfinite(nulls).all():
        raise SystemExit("non-finite periodogram statistic (all-NaN or constant series?)")
    return float((1 + (nulls >= obs).sum()) / (1 + nulls.size))


def is_hit(p, period_cm, W):
    """[prereg section 4 step 6] an injection counts as found when p <= ALPHA_A and the period is within
    PERIOD_TOL of the injected width."""
    return bool(p <= ALPHA_A and abs(period_cm - W) <= PERIOD_TOL * W)


def circumference_range(b):
    """Descriptive: smallest and largest ring length (cm) on the chain, so a peak near one turn shows as such."""
    segs = arc_positions(b.rings, b.direction, np.arange(b.K), b.link_cm)
    c = [float(ss[-1] - ss[0]) for _, _, ss in segs if len(ss) > 1]
    return [round(min(c), 2), round(max(c), 2)] if c else None


def verdict(A, B):
    """[prereg section 5] SURVIVES if c1 and c2, else DIES if c3, else UNDERPOWERED."""
    c1 = A["p"] <= ALPHA_A
    c2 = B["p"] <= ALPHA_B and abs(B["period_cm"] - A["period_cm"]) <= PERIOD_TOL * A["period_cm"]
    c3 = A["power"] >= POWER_MIN and B["power"] >= POWER_MIN
    v = "SURVIVES" if (c1 and c2) else ("DIES" if c3 else "UNDERPOWERED")
    return v, dict(c1_bandA=bool(c1), c2_bandB_replicates=bool(c2), c3_power=bool(c3))


def power_by_width(inj, edges=(8, 11, 14, 17, 20)):
    """Descriptive: hit share of injections in each sheet-width bin (cm)."""
    out = {}
    for lo, hi in zip(edges[:-1], edges[1:]):
        xs = [x for x in inj if lo <= x["W"] < hi]
        out[f"{lo}-{hi}"] = dict(n=len(xs), power=(sum(x["hit"] for x in xs) / len(xs)) if xs else None)
    return out


_W = {}


def _worker_init(paths):
    for name, path in paths.items():
        z = np.load(path)
        _W[name] = Band(z["T"].astype(np.float64), z["XY"])


def _injection(args):
    name, seed, n_null, gain = args
    b = _W[name]
    rng = np.random.default_rng(seed)
    Tc, W = b.inject(rng, gain)
    ri = b.test(rng, n_null, Tc)
    return dict(W=round(W, 3), p=ri["p"], period_cm=round(ri["period_cm"], 3), hit=is_hit(ri["p"], ri["period_cm"], W))


def _main_test(args):
    name, seed, n_null = args
    return _W[name].test(np.random.default_rng(seed), n_null)


def readout(bands, out, n_null=N_NULL, n_inj=N_INJ, n_inj_null=N_INJ_NULL, procs=None):
    import multiprocessing as mp
    t0 = time.time()
    ss = np.random.SeedSequence(SEED)
    seeds = ss.generate_state(2 + 4 * n_inj)
    res = {"kind": "kodometer-readout/1", "rule": "kollesis odometer readout of 24 Nov 2026",
           "label": "Model output on spent development geometry (the coils passed in); not held out",
           "seed": SEED, "n_null": n_null, "n_inj": n_inj, "n_inj_null": n_inj_null, "bands": {}}
    for name, path in bands.items():
        z = np.load(path)
        T = z["T"]
        if np.isinf(T).any():
            raise SystemExit("non-finite thickness")
    procs = procs or os.cpu_count() or 1
    names = list(bands)
    with mp.get_context("fork").Pool(procs, _worker_init, (bands,)) as pool:
        mains = pool.map(_main_test, [(nm, int(seeds[i]), n_null) for i, nm in enumerate(names)])
        jobs = [(nm, int(seeds[2 + i * n_inj + j]), n_inj_null, INJ_GAIN)
                for i, nm in enumerate(names) for j in range(n_inj)]
        jobs += [(nm, int(seeds[2 + (2 + i) * n_inj + j]), n_inj_null, INJ_GAIN_LOW)
                 for i, nm in enumerate(names) for j in range(n_inj)]
        allinj = pool.map(_injection, jobs, chunksize=1)
        injs, injs_low = allinj[:len(names) * n_inj], allinj[len(names) * n_inj:]
    _worker_init(bands)
    for i, name in enumerate(names):
        b = _W[name]
        z = np.load(bands[name])
        r = mains[i]
        inj = injs[i * n_inj:(i + 1) * n_inj]
        low = injs_low[i * n_inj:(i + 1) * n_inj]
        r.update(coils=[int(b.k0), int(b.k1)], direction=b.direction, circumference_cm=circumference_range(b), seam=b.seam, link_cm=b.link_cm,
                 sha256=hashlib.sha256(Path(bands[name]).read_bytes()).hexdigest(),
                 median_fwhm_vox=float(np.nanmedian(b.Tc)), meta=json.loads(str(z["meta"])) if "meta" in z else {},
                 power=sum(x["hit"] for x in inj) / max(1, n_inj), injections=inj,
                 power_low_descriptive=sum(x["hit"] for x in low) / max(1, n_inj), injections_low=low,
                 power_by_width=power_by_width(inj), power_low_by_width=power_by_width(low))
        res["bands"][name] = r
        say(f"{name}: p {r['p']:.4f} period {r['period_cm']:.2f} cm power {r['power']:.2f}")
    v, cond = verdict(res["bands"]["A"], res["bands"]["B"])
    res["conditions"] = cond
    res["verdict"] = v
    res["seconds"] = round(time.time() - t0, 1)
    Path(out).write_text(json.dumps(res, indent=1))
    say(f"verdict {v}")
    return res


def cmd_readout(a):
    if len(a.bands) != 2:
        raise SystemExit("two bands: A then B")
    readout({"A": a.bands[0], "B": a.bands[1]}, a.out, a.n_null, a.n_inj, a.n_inj_null, a.procs)


# ---------------------------------------------------------------- fixture

def make_band(rng, K=60, C=512, R=6, joins=False, W=15.0, seed_angle=True):
    """Synthetic coils on an Archimedean spiral (pitch 22 voxels) with thickness noise, an angle-locked artifact,
    and optional joins every W cm of roll."""
    th = np.arange(C) * 2 * np.pi / C
    XY = np.zeros((K, C, 2))
    for k in range(K):
        r = 300 + 22 * (k + th / (2 * np.pi))
        XY[k, :, 0] = 4000 + r * np.cos(th)
        XY[k, :, 1] = 4000 + r * np.sin(th)
    T = 8 + rng.normal(0, 1.0, (K, R, C))
    if seed_angle:
        T += 0.6 * np.cos(2 * th)[None, None, :]
    if joins:
        b = Band(np.where(np.isfinite(T), T, np.nan), XY)
        segs = arc_positions(b.rings, b.direction, np.arange(b.K), b.link_cm)
        for k, cols, ss in segs:
            hit = (ss % W) < INJ_WIDTH_CM
            T[k][:, cols[hit]] += 2.0
    gap = rng.random((K, C)) < 0.15
    T[:, :, :][np.broadcast_to(gap[:, None, :], T.shape)] = np.nan
    return T.astype(np.float32), XY


def cmd_fixture(a):
    rng = np.random.default_rng(7)
    os.makedirs(a.out, exist_ok=True)
    for name in ("A", "B"):
        T, XY = make_band(rng, joins=a.joins)
        np.savez_compressed(os.path.join(a.out, f"{name}.npz"), T=T, XY=XY, meta=json.dumps({"fixture": True}))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    q = sp.add_parser("profile")
    q.add_argument("--coils", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--threads", type=int, default=16)
    q.add_argument("--expect-digest", default=None, help="the band's digest from a run's inputs record")
    q = sp.add_parser("readout")
    q.add_argument("--bands", nargs="+", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--n-null", type=int, default=N_NULL)
    q.add_argument("--n-inj", type=int, default=N_INJ)
    q.add_argument("--n-inj-null", type=int, default=N_INJ_NULL)
    q.add_argument("--procs", type=int, default=None)
    q = sp.add_parser("fixture")
    q.add_argument("--out", required=True)
    q.add_argument("--joins", action="store_true")
    a = p.parse_args()
    {"profile": cmd_profile, "readout": cmd_readout, "fixture": cmd_fixture}[a.cmd](a)


if __name__ == "__main__":
    main()
