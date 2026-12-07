"""fiberdensity: horizontal (recto) fibers per vertical cm on one sheet, from AFV V2 fiber traces.

Model output: AFV V2 is a 9 um fiber model, so the count is how many distinct horizontal fibers the traces hold, not
a count of real plant fibers. The protocols, controls, bars and the three runs are in docs/evidence/2026-12-07-recto-fiber-density/README.md.

    python3 -m kit fiberdensity selftest
    python3 -m kit fiberdensity box --scan PHerc0814 --box 12544 12800 3328 3584 2304 2560
    python3 -m kit fiberdensity scan --scan PHerc0139 [--boxes 10] [--json OUT]
    python3 -m kit fiberdensity run --out DIR          # the four level-0 scans, verdicts by the prereg's bars

Estimator: at a sample point p of a horizontal fiber with unit tangent t, the sheet normal is n = unit(t x z) and the
in-sheet vertical u = n x t. Another horizontal fiber is a neighbour when one of its points q has |(q-p).t| <= 1.5
voxels and |(q-p).n| <= tau; its offset is the (q-p).u of smallest magnitude. The gap estimator takes the nearest
offset above 1.5 voxels (smaller ones are duplicates: one fiber traced twice); the transect estimator counts distinct
fibers within +-0.25 mm. Densities are fibers per cm.
"""
import argparse
import json
import random
import sys

SCANS = ("PHerc0009B", "PHerc0139", "PHerc0814", "PHerc0841")   # traced on the level-0 grid
BOX = 256
MARGIN = 16          # voxels kept clear of the box faces for sample points
END = 3              # voxels kept clear of a fiber's ends; also the tangent half-window
MAX_TZ = 0.5         # |t_z| at a sample: horizontal fibers only
ALONG = 1.5          # |(q-p).t| for a neighbour, voxels
DUP = 1.5            # offsets at or under this are the same fiber traced twice, voxels
GAP_MAX_MM = 0.6
TRANSECT_MM = 0.25
SAMPLES = 2000
TAUS = (2.0, 3.0, 4.0, 6.0)
TAU = 3.0
SHUFFLE_MM = 1.0
BOOT = 2000
BOOT_SEED = 20261207


def _np():
    import numpy as np
    return np


# ---------------------------------------------------------------------------------------------------------------
# Geometry

def clip_runs(points, lo, hi):
    """The runs of consecutive points of one polyline (N, 3 xyz) inside the box [lo, hi)."""
    np = _np()
    inside = ((points >= lo) & (points < hi)).all(1)
    runs, start = [], None
    for k, ok in enumerate(inside):
        if ok and start is None:
            start = k
        elif not ok and start is not None:
            runs.append(points[start:k])
            start = None
    if start is not None:
        runs.append(points[start:])
    return [r for r in runs if len(r) >= 2]


def resample(points, step=1.0):
    """A polyline resampled at `step` voxels along its length."""
    np = _np()
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] < step:
        return points[:1].copy()
    t = np.arange(0.0, s[-1] + 1e-9, step)
    return np.stack([np.interp(t, s, points[:, k]) for k in range(3)], axis=1)


def prepare(polylines, lo, hi):
    """Resampled runs inside the box: (points (M, 3), fiber index (M,), tangent (M, 3), sample-eligible (M,))."""
    np = _np()
    pts, ids, tans, ok = [], [], [], []
    inner_lo, inner_hi = lo + MARGIN, hi - MARGIN
    for i, poly in enumerate(polylines):
        for run in clip_runs(np.asarray(poly, dtype=float), lo, hi):
            r = resample(run)
            n = len(r)
            if n < 2 * END + 1:
                tan = np.zeros_like(r)
                good = np.zeros(n, bool)
            else:
                tan = np.zeros_like(r)
                d = r[2 * END:] - r[:-2 * END]
                tan[END:n - END] = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
                good = np.zeros(n, bool)
                good[END:n - END] = True
            good &= ((r >= inner_lo) & (r < inner_hi)).all(1)
            good &= np.abs(tan[:, 2]) <= MAX_TZ
            pts.append(r)
            ids.append(np.full(n, i))
            tans.append(tan)
            ok.append(good)
    if not pts:
        z = np.zeros((0, 3))
        return z, np.zeros(0, int), z, np.zeros(0, bool)
    return np.concatenate(pts), np.concatenate(ids), np.concatenate(tans), np.concatenate(ok)


def offsets_at(k, pts, ids, tans, tree, tau, reach):
    """{fiber: offset along u} for the neighbours of sample k (fiber ids other than its own)."""
    np = _np()
    p, t = pts[k], tans[k]
    n = np.cross(t, [0.0, 0.0, 1.0])
    nn = np.linalg.norm(n)
    if nn < 1e-6:
        return None
    n /= nn
    u = np.cross(n, t)
    if u[2] < 0:
        u = -u
    idx = np.asarray(tree.query_ball_point(p, reach), dtype=int)
    if idx.size == 0:
        return {}
    idx = idx[ids[idx] != ids[k]]
    d = pts[idx] - p
    keep = (np.abs(d @ t) <= ALONG) & (np.abs(d @ n) <= tau)
    idx, d = idx[keep], d[keep]
    off = d @ u
    best = {}
    for j, o in zip(ids[idx].tolist(), off.tolist()):
        if j not in best or abs(o) < abs(best[j]):
            best[j] = o
    return best


def measure(polylines, lo, hi, voxel_um, tau=TAU, samples=SAMPLES, seed=0, windows_mm=()):
    """Gap and transect statistics for one box. Densities in fibers per cm; None where there is nothing to measure."""
    np = _np()
    from scipy.spatial import cKDTree
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    pts, ids, tans, ok = prepare(polylines, lo, hi)
    gap_max = GAP_MAX_MM * 1000.0 / voxel_um
    half = TRANSECT_MM * 1000.0 / voxel_um
    out = {"tau": tau, "points": int(len(pts)), "eligible": int(ok.sum())}
    cand = np.flatnonzero(ok)
    if cand.size == 0:
        out.update(samples=0, with_gap=0, gap_mm=None, gap_density=None, transect_density=None, cv=None,
                   duplicate_fraction=None)
        return out
    rng = np.random.default_rng(seed)
    pick = rng.choice(cand, size=min(samples, cand.size), replace=False)
    tree = cKDTree(pts)
    wins = [w * 1000.0 / voxel_um for w in windows_mm]
    reach = float(np.hypot(max([gap_max, half] + wins), np.hypot(ALONG, tau))) + 1.0
    wcounts = {w: [] for w in windows_mm}
    gaps, counts, dups, near_any, ratios = [], [], 0, 0, []
    for k in pick:
        off = offsets_at(int(k), pts, ids, tans, tree, tau, reach)
        if off is None:
            continue
        vals = np.array(list(off.values()), float)
        if vals.size and np.abs(vals).min() <= gap_max:
            near_any += 1
            if np.abs(vals).min() <= DUP:
                dups += 1
        up = vals[(vals > DUP) & (vals <= gap_max)]
        if up.size:
            gaps.append(up.min())
        down = -vals[(vals < -DUP) & (vals >= -gap_max)]
        if up.size and down.size:
            # spacing ratio (v3): min/max of the gaps above and below; independent of local density
            a, b = up.min(), down.min()
            ratios.append(min(a, b) / max(a, b))
        # transect: self at 0, fibers within +-half, merged when within DUP of one already counted
        within = np.sort(vals[np.abs(vals) <= half])
        kept = [0.0]
        for o in within:
            if all(abs(o - c) > DUP for c in kept):
                kept.append(o)
        counts.append(len(kept))
        for w_mm, w in zip(windows_mm, wins):
            # only samples whose whole window lies inside the box along z: a cut window undercounts
            if not (lo[2] + w <= pts[k][2] <= hi[2] - w):
                continue
            within = np.sort(vals[np.abs(vals) <= w])
            kept = [0.0]
            for o in within:
                if all(abs(o - c) > DUP for c in kept):
                    kept.append(o)
            wcounts[w_mm].append(len(kept))
    gaps = np.array(gaps)
    out["samples"] = int(len(pick))
    out["with_gap"] = int(gaps.size)
    if gaps.size:
        g_mm = float(np.median(gaps)) * voxel_um / 1000.0
        out["gap_mm"] = g_mm
        out["gap_density"] = 10.0 / g_mm
        out["cv"] = float(gaps.std() / gaps.mean())
    else:
        out.update(gap_mm=None, gap_density=None, cv=None)
    out["transect_density"] = float(np.median(counts)) * (10.0 / (2 * TRANSECT_MM)) if counts else None
    out["duplicate_fraction"] = dups / near_any if near_any else None
    out["ratio_n"] = len(ratios)
    out["ratio_mean"] = float(np.mean(ratios)) if ratios else None
    if windows_mm:
        # v2: the mean count of distinct traced fibers within +-w, per cm (not quantized like a median)
        out["transect_mean"] = {str(w): (float(np.mean(wcounts[w])) * 10.0 / (2 * w) if wcounts[w] else None)
                                for w in windows_mm}
        out["transect_samples"] = {str(w): len(wcounts[w]) for w in windows_mm}
    return out


def z_shuffle(polylines, lo, hi, voxel_um, seed):
    """Each fiber moved by its own random z shift (uniform within +-1 mm), wrapped inside the box's z range and split
    where the wrap cuts it: the C2 control."""
    np = _np()
    rng = np.random.default_rng(seed)
    z0, span = float(lo[2]), float(hi[2] - lo[2])
    s_max = SHUFFLE_MM * 1000.0 / voxel_um
    out = []
    for poly in polylines:
        p = np.array(poly, float)
        p[:, 2] = z0 + np.mod(p[:, 2] - z0 + rng.uniform(-s_max, s_max), span)
        cut = np.flatnonzero(np.abs(np.diff(p[:, 2])) > span / 2) + 1
        out += [q for q in np.split(p, cut) if len(q) >= 2]
    return out


def fragment_median(polylines, lo, hi):
    """Median length in voxels of the horizontal fiber pieces inside the box (C3)."""
    np = _np()
    lens = []
    for poly in polylines:
        for run in clip_runs(np.asarray(poly, float), np.asarray(lo, float), np.asarray(hi, float)):
            lens.append(float(np.linalg.norm(np.diff(run, axis=0), axis=1).sum()))
    return float(np.median(lens)) if lens else None


# ---------------------------------------------------------------------------------------------------------------
# Data

def fetch_box(scan, box_zyx):
    """H-fiber polylines (xyz, level-0 voxels) meeting the box, and the scan's voxel size in um from the fibers."""
    np = _np()
    from . import fiberstream
    fibers, stats, _ = fiberstream.stream(list(box_zyx), scan=scan, family="H")
    ratios = []
    for f in fibers:
        lv, lmm = f.row[4], f.length_mm
        if lv and lmm:
            ratios.append(1000.0 * lmm / lv)
    voxel_um = float(np.median(ratios)) if ratios else None
    return [f.points for f in fibers], voxel_um, stats


def draw_boxes(scan, n=10, tag="recto-fiber-density-1207", exclude=()):
    """The prereg's boxes: from the upper half of the L0 shard files by bytes, `n` drawn with a scan-seeded Random;
    each a BOX^3 box centred on the shard's box_zyx centre."""
    from . import fiberstream
    src = fiberstream.Source(repo=fiberstream.SCANS[scan]["repo"])
    idx = fiberstream.open_index(src)
    files = sorted((f for f in idx["files"] if f.get("level", 0) == 0), key=lambda f: (-f["bytes"], f["path"]))
    upper = files[:max(1, len(files) // 2)]
    upper = [f for f in upper if f["path"] not in set(exclude)]   # v3: shards used by earlier runs are left out
    rng = random.Random(f"{tag}:{scan}")
    chosen = rng.sample(upper, min(n, len(upper)))
    boxes = []
    for f in chosen:
        z0, z1, y0, y1, x0, x1 = f["box_zyx"]
        cz, cy, cx = (z0 + z1) // 2, (y0 + y1) // 2, (x0 + x1) // 2
        h = BOX // 2
        boxes.append({"shard": f["path"], "box_zyx": [cz - h, cz + h, cy - h, cy + h, cx - h, cx + h]})
    return boxes


def lohi(box_zyx):
    z0, z1, y0, y1, x0, x1 = box_zyx
    return [x0, y0, z0], [x1, y1, z1]


def box_record(scan, box_zyx, seed):
    polys, voxel_um, stats = fetch_box(scan, box_zyx)
    lo, hi = lohi(box_zyx)
    rec = {"box_zyx": list(box_zyx), "h_fibers": len(polys), "voxel_um": voxel_um,
           "bytes": stats.get("bytes"), "fragment_median_vox": fragment_median(polys, lo, hi), "tau": {}}
    if not polys or not voxel_um:
        return rec
    for tau in TAUS:
        rec["tau"][str(tau)] = measure(polys, lo, hi, voxel_um, tau=tau, seed=seed)
    shuffled = z_shuffle(polys, lo, hi, voxel_um, seed=seed + 1)
    rec["shuffled"] = measure(shuffled, lo, hi, voxel_um, tau=TAU, seed=seed)
    return rec


# ---------------------------------------------------------------------------------------------------------------
# Protocol v2 (docs/evidence/2026-12-07-recto-fiber-density/README.md#run-2-v2): longer mean transects, coverage, fresh boxes

V2_TAUS = (2.0, 3.0, 4.0)
V2_WINDOWS = (1.0, 1.5)
V2_SEED_TAG = "recto-fiber-density-v2-1207"
V2_Z = 512           # v2 boxes are 256 x 256 in x and y and 512 tall, so a +-1.5 mm window fits


def tall(box_zyx, z=V2_Z):
    z0, z1, y0, y1, x0, x1 = box_zyx
    c = (z0 + z1) // 2
    return [c - z // 2, c + z // 2, y0, y1, x0, x1]


def box_record_v2(scan, box_zyx, seed):
    polys, voxel_um, stats = fetch_box(scan, box_zyx)
    lo, hi = lohi(box_zyx)
    rec = {"box_zyx": list(box_zyx), "h_fibers": len(polys), "voxel_um": voxel_um,
           "bytes": stats.get("bytes"), "fragment_median_vox": fragment_median(polys, lo, hi), "tau": {}}
    if not polys or not voxel_um:
        return rec
    for tau in V2_TAUS:
        rec["tau"][str(tau)] = measure(polys, lo, hi, voxel_um, tau=tau, seed=seed, windows_mm=V2_WINDOWS)
    shuffled = z_shuffle(polys, lo, hi, voxel_um, seed=seed + 1)
    rec["shuffled"] = measure(shuffled, lo, hi, voxel_um, tau=TAU, seed=seed)
    return rec


def scan_summary_v2(scan, records):
    """v2 scan values: local spacing where traced (gap), traced density along the sheet (mean transect +-1 mm),
    coverage = traced / local, and bars 1 to 5 of the v2 preregistration."""
    t = str(TAU)
    used = [r for r in records if r.get("tau", {}).get(t, {}).get("with_gap", 0) >= 200]
    def per(key, tau=t, win=None):
        vals = []
        for r in used:
            m = r["tau"][tau]
            vals.append(m.get("transect_mean", {}).get(str(win)) if win else m.get(key))
        return vals
    gap, tr1, tr15 = per("gap_density"), per(None, win=1.0), per(None, win=1.5)
    s = {"scan": scan, "protocol": "v2", "boxes": len(records), "boxes_used": len(used),
         "voxel_um": _median([r.get("voxel_um") for r in records]),
         "samples_with_gap": sum(r["tau"][t]["with_gap"] for r in used),
         "gap_density": _median(gap), "gap_ci": _boot(gap),
         "traced_density": _median(tr1), "traced_ci": _boot(tr1), "traced_density_1p5": _median(tr15),
         "gap_tau": {k: _median(per("gap_density", tau=k)) for k in map(str, V2_TAUS)},
         "traced_tau": {k: _median(per(None, tau=k, win=1.0)) for k in map(str, V2_TAUS)},
         "duplicate_fraction": _median(per("duplicate_fraction")),
         "cv_real": _median(per("cv")), "cv_shuffled": _median([r.get("shuffled", {}).get("cv") for r in used])}
    g, tr = s["gap_density"], s["traced_density"]
    s["spacing_mm"] = 10.0 / g if g else None
    s["coverage"] = tr / g if g and tr else None
    within = lambda a, b, lo_, hi_: bool(a and b and lo_ <= b / a <= hi_)
    bars = {"1_boxes": len(used) >= 6,
            "2_window": within(tr, s["traced_density_1p5"], 0.80, 1.25),
            "3_tau": within(s["gap_tau"].get("2.0"), s["gap_tau"].get("4.0"), 0.77, 1.30)
                     and within(s["traced_tau"].get("2.0"), s["traced_tau"].get("4.0"), 0.77, 1.30),
            "4_duplicates": s["duplicate_fraction"] is not None and s["duplicate_fraction"] <= 0.20,
            "5_c2": s["cv_real"] is not None and s["cv_shuffled"] is not None
                    and s["cv_real"] <= s["cv_shuffled"] - 0.15,
            "6_consistent": bool(g and tr and tr <= 1.30 * g)}
    s["bars"] = bars
    s["c2_holds"] = bars["5_c2"]
    s["verdict"] = "reportable" if all(bars.values()) else "not reportable: " + ", ".join(k for k, v in bars.items()
                                                                                          if not v)
    return s



# ---------------------------------------------------------------------------------------------------------------
# v3 (designed after runs 1 and 2): gap density is the answer; spacing-ratio control; replication against v2

V3_SEED_TAG = "recto-fiber-density-v3-1207"
V3_RATIO_MIN = 0.05   # from synthetic only: random placement ~0.00 (+-0.02), a 40 %-traced jittered lattice 0.09 to 0.12
V3_REPLICATE = (0.85, 1.15)
# v2's scan gap densities (docs/evidence/2026-12-07-recto-fiber-density/run2-v2/record.json), frozen as the replication targets
V2_GAP = {"PHerc0009B": 35.43372837578756, "PHerc0139": 33.086696546234876,
          "PHerc0814": 32.259238136397954, "PHerc0841": 30.911167845766258}


def used_shards(paths):
    """Shard paths named in earlier per-scan JSON records (SCAN.json files), to leave out of a fresh draw."""
    out = set()
    for p in paths:
        try:
            out |= {b.get("shard") for b in json.loads(open(p).read()).get("boxes", [])}
        except (OSError, ValueError):
            continue
    return out - {None}


def ratio_excess(rec, tau=None):
    """Box's spacing ratio, real minus z-shuffled, at tau 3: about 0 for random placement, positive for a regular
    layer."""
    m = rec.get("tau", {}).get(str(tau or TAU), {})
    a, b = m.get("ratio_mean"), rec.get("shuffled", {}).get("ratio_mean")
    return a - b if a is not None and b is not None else None


def scan_summary_v3(scan, records):
    """v3 scan values and bars 1 to 5 of the v3 preregistration; traced density is reported, not barred."""
    t = str(TAU)
    used = [r for r in records if r.get("tau", {}).get(t, {}).get("with_gap", 0) >= 200]
    per = lambda key, tau=t: [r["tau"][tau].get(key) for r in used]
    trc = lambda tau: [r["tau"][tau].get("transect_mean", {}).get("1.0") for r in used]
    gap = per("gap_density")
    exc = [ratio_excess(r) for r in used]
    s = {"scan": scan, "protocol": "v3", "boxes": len(records), "boxes_used": len(used),
         "voxel_um": _median([r.get("voxel_um") for r in records]),
         "samples_with_gap": sum(r["tau"][t]["with_gap"] for r in used),
         "gap_density": _median(gap), "gap_ci": _boot(gap),
         "gap_tau": {k: _median(per("gap_density", tau=k)) for k in map(str, V2_TAUS)},
         "traced_tau": {k: _median(trc(k)) for k in map(str, V2_TAUS)},
         "duplicate_fraction": _median(per("duplicate_fraction")),
         "ratio_real": _median(per("ratio_mean")),
         "ratio_shuffled": _median([r.get("shuffled", {}).get("ratio_mean") for r in used]),
         "ratio_excess": _median(exc), "ratio_excess_positive_boxes": sum(1 for e in exc if e is not None and e > 0),
         "cv_real": _median(per("cv")), "cv_shuffled": _median([r.get("shuffled", {}).get("cv") for r in used]),
         "v2_gap_density": V2_GAP.get(scan)}
    g = s["gap_density"]
    s["spacing_mm"] = 10.0 / g if g else None
    tr = s["traced_tau"].get(t)
    s["coverage"] = tr / g if g and tr else None
    within = lambda a, b, lo_, hi_: bool(a and b and lo_ <= b / a <= hi_)
    bars = {"1_boxes": len(used) >= 6,
            "2_tau": within(s["gap_tau"].get("2.0"), s["gap_tau"].get("4.0"), 0.77, 1.30),
            "3_duplicates": s["duplicate_fraction"] is not None and s["duplicate_fraction"] <= 0.20,
            "4_c2_ratio": s["ratio_excess"] is not None and s["ratio_excess"] >= V3_RATIO_MIN,
            "5_replicates_v2": within(s["v2_gap_density"], g, *V3_REPLICATE)}
    s["bars"] = bars
    s["c2_holds"] = bars["4_c2_ratio"]
    s["v2_c2_rule_cv"] = bool(s["cv_real"] is not None and s["cv_shuffled"] is not None
                              and s["cv_real"] <= s["cv_shuffled"] - 0.15)   # reported, not a bar
    s["verdict"] = "reportable" if all(bars.values()) else "not reportable: " + ", ".join(k for k, v in bars.items()
                                                                                          if not v)
    return s


def multisheet(spacing_vox, seed=0, sheets=5, gap=40.0, **kw):
    """`sheets` synthetic sheets `gap` voxels apart along x (each with its own second sheet and duplicates), so a
    box holds many independent gaps as real boxes do."""
    polys, lo, hi = [], None, None
    for k in range(sheets):
        q, lo, hi = synthetic(spacing_vox, seed=seed * 100 + k, **kw)
        polys += [p + [(k - sheets // 2) * gap, 0.0, 0.0] for p in q]
    return polys, lo, hi


def ratio_selftest(voxel_um=9.0, seeds=8, samples=1500):
    """C1 for the v3 control: random placement stays under V3_RATIO_MIN and a 40 %-traced lattice with 25 % jitter
    at 150 um clears it (means over seeds)."""
    def excess(**kw):
        vals = []
        for sd in range(seeds):
            P, lo, hi = multisheet(150.0 / voxel_um, seed=sd, **kw)
            a = measure(P, lo, hi, voxel_um, seed=sd, samples=samples)["ratio_mean"]
            b = measure(z_shuffle(P, lo, hi, voxel_um, sd + 1), lo, hi, voxel_um, seed=sd, samples=samples)["ratio_mean"]
            vals.append(a - b)
        return sum(vals) / len(vals)
    rnd, lat = excess(poisson=True), excess(jitter=0.25, keep=0.4)
    return {"random_excess": rnd, "lattice_excess": lat, "bar": V3_RATIO_MIN,
            "pass": rnd < V3_RATIO_MIN <= lat}

# ---------------------------------------------------------------------------------------------------------------
# Readout

def _median(vals):
    np = _np()
    vals = [v for v in vals if v is not None]
    return float(np.median(vals)) if vals else None


def _boot(vals):
    np = _np()
    vals = np.array([v for v in vals if v is not None], float)
    if vals.size < 2:
        return None
    rng = np.random.default_rng(BOOT_SEED)
    meds = np.median(rng.choice(vals, size=(BOOT, vals.size), replace=True), axis=1)
    return [float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))]


def scan_summary(scan, records):
    """Scan values, intervals and the prereg's bars 1 to 5."""
    t = str(TAU)
    used = [r for r in records if r.get("tau", {}).get(t, {}).get("with_gap", 0) >= 200]
    gap = [r["tau"][t]["gap_density"] for r in used]
    tra = [r["tau"][t]["transect_density"] for r in used]
    s = {"scan": scan, "boxes": len(records), "boxes_used": len(used),
         "voxel_um": _median([r.get("voxel_um") for r in records]),
         "samples_with_gap": sum(r["tau"][t]["with_gap"] for r in used),
         "gap_density": _median(gap), "gap_ci": _boot(gap),
         "transect_density": _median(tra), "transect_ci": _boot(tra),
         "tau_sweep": {k: _median([r["tau"][k]["gap_density"] for r in used]) for k in map(str, TAUS)},
         "duplicate_fraction": _median([r["tau"][t]["duplicate_fraction"] for r in used]),
         "cv_real": _median([r["tau"][t]["cv"] for r in used]),
         "cv_shuffled": _median([r.get("shuffled", {}).get("cv") for r in used])}
    s["spacing_mm"] = 10.0 / s["gap_density"] if s["gap_density"] else None
    bars = {}
    bars["1_boxes"] = len(used) >= 6
    g, tr = s["gap_density"], s["transect_density"]
    bars["2_estimators"] = bool(g and tr and 0.77 <= tr / g <= 1.30)
    a, b = s["tau_sweep"].get("2.0"), s["tau_sweep"].get("4.0")
    bars["3_tau"] = bool(a and b and 0.77 <= b / a <= 1.30)
    bars["4_duplicates"] = s["duplicate_fraction"] is not None and s["duplicate_fraction"] <= 0.20
    c2 = s["cv_real"] is not None and s["cv_shuffled"] is not None and s["cv_real"] <= s["cv_shuffled"] - 0.15
    bars["5_c2"] = c2
    s["bars"] = bars
    s["c2_holds"] = c2
    s["verdict"] = "reportable" if all(bars.values()) else "not reportable: " + ", ".join(k for k, v in bars.items()
                                                                                          if not v)
    return s


def spearman(x, y):
    np = _np()
    from scipy.stats import spearmanr
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pairs) < 4:
        return None
    r = spearmanr([p[0] for p in pairs], [p[1] for p in pairs]).correlation
    return float(r) if np.isfinite(r) else None


# ---------------------------------------------------------------------------------------------------------------
# Selftest (C1)

def synthetic(spacing_vox, seed=0, dup_frac=0.10, second_sheet=20.0, radius=400.0, jitter=0.05, keep=1.0,
              poisson=False):
    """Horizontal fibers on a cylinder of `radius` through a BOX^3 box at `spacing_vox`, a second sheet
    `second_sheet` voxels further out, 10 % of fibers traced twice 0.7 voxels apart, and every fiber in pieces.
    `jitter` is the z noise as a fraction of the spacing, `keep` the fraction of fibers traced (coverage), and
    `poisson` places fibers at uniform random z with the same mean spacing instead of on a lattice."""
    np = _np()
    rng = np.random.default_rng(seed)
    lo, hi = np.zeros(3), np.full(3, float(BOX))
    cx, cy = BOX / 2 - radius, BOX / 2
    polys = []
    for r in (radius, radius + second_sheet):
        zs = (np.sort(rng.uniform(0, BOX, int(BOX / spacing_vox))) if poisson
              else np.arange(rng.uniform(0, spacing_vox), BOX, spacing_vox))
        for z in zs:
            if rng.random() >= keep:
                continue
            zz = z + (0.0 if poisson else rng.normal(0, jitter * spacing_vox))
            ang = np.linspace(-0.4, 0.4, 2000)
            arc = np.stack([cx + r * np.cos(ang), cy + r * np.sin(ang), np.full_like(ang, zz)], 1)
            arc = arc[((arc >= lo) & (arc < hi)).all(1)]
            copies = [arc] + ([arc + [0, 0, 0.7]] if rng.random() < dup_frac else [])
            for a in copies:
                cuts = np.sort(rng.choice(np.arange(20, max(21, len(a) - 20)), size=max(0, len(a) // 400),
                                          replace=False)) if len(a) > 60 else []
                polys += [p for p in np.split(a, cuts) if len(p) >= 2]
    return polys, lo, hi


def selftest(voxel_um=9.0):
    """C1: the gap estimator recovers 40 and 100 um spacings within 5 % at tau 3 and ignores a second sheet."""
    results = []
    for um in (40.0, 100.0):
        sp = um / voxel_um
        polys, lo, hi = synthetic(sp, seed=int(um))
        m = measure(polys, lo, hi, voxel_um, tau=TAU, seed=1)
        want = 10.0 / (um / 1000.0)
        got = m["gap_density"]
        ok = got is not None and abs(got - want) / want <= 0.05
        results.append({"spacing_um": um, "want_per_cm": want, "got_per_cm": got,
                        "transect_per_cm": m["transect_density"], "duplicate_fraction": m["duplicate_fraction"],
                        "pass": ok})
    return {"pass": all(r["pass"] for r in results), "cases": results}


# ---------------------------------------------------------------------------------------------------------------
# CLI

def add_arguments(p):
    sub = p.add_subparsers(dest="fd_cmd", required=True)
    sub.add_parser("selftest", help="C1: planted spacings must be recovered within 5 percent")
    b = sub.add_parser("box", help="one box: gap and transect densities at each tau, and the z-shuffle control")
    b.add_argument("--scan", required=True)
    b.add_argument("--box", nargs=6, type=int, required=True, metavar=("Z0", "Z1", "Y0", "Y1", "X0", "X1"))
    b.add_argument("--seed", type=int, default=0)
    s = sub.add_parser("scan", help="the prereg's protocol on one scan")
    s.add_argument("--scan", required=True)
    s.add_argument("--boxes", type=int, default=10)
    s.add_argument("--json")
    r = sub.add_parser("run", help="the prereg's protocol on the four level-0 scans, with C1 first")
    r.add_argument("--out", required=True)
    r.add_argument("--boxes", type=int, default=10)
    r.add_argument("--protocol", choices=("v1", "v2", "v3"), default="v1",
                   help="v1: the first preregistration; v2: mean transects of +-1 and +-1.5 mm, coverage, fresh boxes; "
                        "v3: spacing-ratio control, replication against v2, boxes unused by v1 and v2")
    r.add_argument("--exclude-from", nargs="*", default=(),
                   help="earlier output folders whose SCAN.json shards are left out of the draw (v3)")


def _scan(scan, n, protocol="v1", exclude=()):
    records = []
    tag = {"v2": V2_SEED_TAG, "v3": V3_SEED_TAG}.get(protocol, "recto-fiber-density-1207")
    for k, b in enumerate(draw_boxes(scan, n, tag=tag, exclude=exclude)):
        if protocol in ("v2", "v3"):
            b["box_zyx"] = tall(b["box_zyx"])
        rec = (box_record_v2 if protocol in ("v2", "v3") else box_record)(scan, b["box_zyx"], seed=k)
        rec["shard"] = b["shard"]
        records.append(rec)
        t = rec.get("tau", {}).get(str(TAU), {})
        print(f"{scan} box {k + 1}/{n} {b['box_zyx']}: H {rec['h_fibers']}, with gap {t.get('with_gap')}, "
              f"gap {t.get('gap_density')}, transect {t.get('transect_density')}", file=sys.stderr, flush=True)
    summ = {"v2": scan_summary_v2, "v3": scan_summary_v3}.get(protocol, scan_summary)
    return {"summary": summ(scan, records), "boxes": records}


def run(args):
    if args.fd_cmd == "selftest":
        res = selftest()
        print(json.dumps(res, indent=2))
        return 0 if res["pass"] else 1
    if args.fd_cmd == "box":
        print(json.dumps(box_record(args.scan, args.box, args.seed), indent=2))
        return 0
    if args.fd_cmd == "scan":
        res = _scan(args.scan, args.boxes)
        text = json.dumps(res, indent=2)
        if args.json:
            open(args.json, "w").write(text + "\n")
        print(json.dumps(res["summary"], indent=2))
        return 0
    if args.fd_cmd == "run":
        from pathlib import Path
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        proto = getattr(args, "protocol", "v1")
        c1 = selftest()
        if proto == "v3":
            c1["ratio"] = ratio_selftest()
            c1["pass"] = c1["pass"] and c1["ratio"]["pass"]
        excl = used_shards([str(Path(d) / f"{sc}.json") for d in getattr(args, "exclude_from", ()) for sc in SCANS])
        (out / "c1-selftest.json").write_text(json.dumps(c1, indent=2) + "\n")
        if not c1["pass"]:
            print("C1 failed: the run stops (the protocol's C1)", file=sys.stderr)
            return 1
        summaries, dens, frag = [], [], []
        for scan in SCANS:
            res = _scan(scan, args.boxes, proto, exclude=excl)
            (out / f"{scan}.json").write_text(json.dumps(res, indent=2) + "\n")
            summaries.append(res["summary"])
            for r in res["boxes"]:
                dens.append(r.get("tau", {}).get(str(TAU), {}).get("gap_density"))
                frag.append(r.get("fragment_median_vox"))
        c2_fail = sum(1 for s in summaries if not s["c2_holds"])
        record = {"prereg": "docs/evidence/2026-12-07-recto-fiber-density/README.md#run-" + {"v1": "1", "v2": "2", "v3": "3"}[proto] + "-" + proto, "protocol": proto, "excluded_shards": len(excl), "label": "Model output (AFV V2), "
                  "development, not held out", "c1": c1["pass"], "c2_failing_scans": c2_fail,
                  "c3_spearman_density_vs_fragment": spearman(dens, frag),
                  "void": (not c1["pass"]) or c2_fail >= 2, "scans": summaries}
        (out / "record.json").write_text(json.dumps(record, indent=2) + "\n")
        print(json.dumps(record, indent=2))
        return 0
    return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="kit fiberdensity", description=__doc__.splitlines()[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
