#!/usr/bin/env python3
"""simink3d: the ScrollSim 3D ink benchmark. A fixed set of synthetic scroll crops with exact voxel-level ink and
sheet truth, a scorer with controls that can fail, and published baseline scores.

Every crop comes from kit.scrollsim2 with its ink writer on: Greek-capital-like strokes on the recto face of the
sheet, a thin deposit plus a zone inside the face, with exact 3D ink truth and exact winding labels. The crops use
the prize's crop format: 256 x 256 x 256 voxels at 9 um (two larger 256 x 512 x 512 volumes too). Nothing in a crop
comes from a real scan: the geometry, textures, scan settings and glyphs are procedural, set in SPEC below, and
`check_spec` refuses any texture library, scan preset or parameter outside its list, by reading the values, not names.

  python -m kit.simink3d make OUT [--split test|train] [--count N] [--only ID ...] [--workers N]
  python -m kit.simink3d verify OUT                 hashes and counts against the published manifest
  python -m kit.simink3d baseline OUT NAME PRED     write a baseline's maps (sheet, ct, contrast, zcontrast)
  python -m kit.simink3d score OUT PRED --method NAME [--author A] [--url U] [--notes T] [--out RESULT.json]
  python -m kit.simink3d controls OUT               the scorer's own checks: oracle 1, sheet everywhere 0.5,
                                                    wrong sheet near 0; exit 1 when one fails
  python -m kit.simink3d board [--results DIR] [--readme FILE]   rewrite a results table (local use)

A prediction is one array per crop, PRED/<crop id>.npy (or .npz with key "ink"), the crop's shape, any real dtype,
higher meaning more likely ink. Scores are on synthetic data: they rank methods on this simulator, not on a real
scroll, and say nothing about whether a real map shows letters. numpy and scipy only.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

BENCH = "scrollsim-ink3d-v1"
ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "docs" / "benchmarks" / "scrollsim-ink3d"
EDGE = 256                       # the prize's crop edge, voxels
NEAR_SAME = 4                    # same-sheet negatives: within this many voxels of ink (recto localization)
NEAR_OTHER = 16                  # other-sheet negatives: within this many voxels of ink (one sheet away)
SHIFT = 4                        # radial shift of the depth control, voxels (about half a sheet)
MARK_MIN = 50                    # smallest ink mark (connected component, voxels) the letter score counts
MARK_FPR = 0.05                  # the letter score's threshold: this share of non-ink sheet voxels above it
CLASSES = {0: "not sheet", 1: "ink", 2: "same sheet near ink", 3: "other sheet near ink", 4: "sheet elsewhere"}
SLAB = 32                        # z slab of the class map's distance transforms (bounded memory)

# The scan model: procedural, no preset. Noise is filtered back-projection's ramp from kit.scrollsim2.ramp_nps(3.0,
# 0.5), written out so a crop never depends on that fit's solver; blur and the rest are scrollsim2's defaults.
SCAN = {"supersample": 1, "voxel_um": 9.0, "scan": "", "library": "", "phase_mm": 0.0,
        "nps": [0.0, 0.492, 2.948, 0.0, 0.0, 0.258, 0.01],
        "seam_fix": 0}           # the layout the published crops, manifest and baselines were made with
# The ink: thickness and depth set by assumption (a few micrometers deposit, a thicker zone inside the face), the
# glyphs procedural strokes (no font, so every machine draws the same letters), letters 64 voxels tall so a crop
# holds whole letters. ink_rho by tier: how much the ink changes the density.
INK = {"ink_um": 4.0, "ink_depth_um": 8.0, "ink_tex": 0.5, "ink_letter": 64.0, "ink_line": 96.0,
       "ink_margin": 40.0, "ink_col": 640.0, "ink_gap": 96.0, "ink_glyphs": "strokes", "ink_off": 0}
TIERS = {"easy": 0.25, "medium": 0.12, "hard": 0.05}
SPEC = {
    "test": [  # id, seed, tier, scroll shape, crop size (z, y, x)
        ("t01", 1001, "easy", [256, 640, 640], [256, 256, 256]),
        ("t02", 1002, "easy", [256, 640, 640], [256, 256, 256]),
        ("t03", 1003, "easy", [256, 640, 640], [256, 256, 256]),
        ("t04", 1004, "medium", [256, 640, 640], [256, 256, 256]),
        ("t05", 1005, "medium", [256, 640, 640], [256, 256, 256]),
        ("t06", 1006, "medium", [256, 640, 640], [256, 256, 256]),
        ("t07", 1007, "hard", [256, 640, 640], [256, 256, 256]),
        ("t08", 1008, "hard", [256, 640, 640], [256, 256, 256]),
        ("t09", 1009, "hard", [256, 640, 640], [256, 256, 256]),
        ("L01", 1101, "medium", [256, 768, 768], [256, 512, 512]),
        ("L02", 1102, "hard", [256, 768, 768], [256, 512, 512]),
    ],
}
TRAIN_SEED0 = 50000              # train crops: seeds 50000 and up, tiers in turn; never a test seed
ALLOWED = set(SCAN) | set(INK) | {"seed", "shape", "ink_rho"}


class BenchError(ValueError):
    pass


def _np():
    import numpy
    return numpy


def _ndi():
    from scipy import ndimage
    return ndimage


# ---------------------------------------------------------------- spec

def crops(split="test", count=None):
    """The crop list of SPLIT: dicts with id, seed, tier, shape and size."""
    if split == "test":
        rows = SPEC["test"]
    elif split == "train":
        n = int(count or 12)
        tiers = list(TIERS)
        rows = [(f"r{k + 1:04d}", TRAIN_SEED0 + k, tiers[k % 3], [256, 640, 640], [256, 256, 256]) for k in range(n)]
    else:
        raise BenchError(f"unknown split {split}: test or train")
    return [{"id": i, "seed": s, "tier": t, "shape": list(sh), "size": list(sz)} for i, s, t, sh, sz in rows]


def params(crop):
    """The kit.scrollsim2 parameters of one crop's scroll, checked."""
    p = dict(SCAN, **INK, seed=int(crop["seed"]), shape=list(crop["shape"]), ink_rho=TIERS[crop["tier"]])
    check_spec(p)
    return p


def check_spec(p):
    """Refuse anything that could carry real-scan content: a texture library, a scan preset, phase settings taken
    from a preset, or any key outside the benchmark's list. Checked on the values themselves."""
    extra = set(p) - ALLOWED
    if extra:
        raise BenchError(f"parameters outside the benchmark's list: {sorted(extra)}")
    if p.get("library"):
        raise BenchError("a texture library is refused: the benchmark is procedural only")
    if p.get("scan"):
        raise BenchError("a scan preset is refused: the benchmark sets its own scan model")
    if float(p.get("phase_mm", 0)) != 0:
        raise BenchError("phase contrast settings are refused")
    if p.get("ink_glyphs") != "strokes":
        raise BenchError("glyphs must be procedural strokes, so every machine draws the same letters")
    return p


def sha256_array(a):
    np = _np()
    a = np.ascontiguousarray(a)
    h = hashlib.sha256()
    h.update(f"{a.dtype.str}{a.shape}".encode())
    h.update(a.tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------- generation

def place(sc, size):
    """The crop box (y0, x0) of SIZE (z, y, x) holding the most inked surface vertices, on a 32-voxel grid; z is the
    scroll's full height."""
    np = _np()
    surf = sc.surface(4.0)
    ink = sc.ink_surface(surf)
    P = surf["P"][ink > 0]
    if not len(P):
        raise BenchError("no ink on this scroll's surface")
    _, Y, X = sc.Z, sc.Y, sc.X
    best = None
    for y0 in range(0, Y - size[1] + 1, 32):
        for x0 in range(0, X - size[2] + 1, 32):
            m = int(((P[:, 0] >= x0) & (P[:, 0] < x0 + size[2]) & (P[:, 1] >= y0) & (P[:, 1] < y0 + size[1])).sum())
            if best is None or m > best[0]:
                best = (m, y0, x0)
    return best[1], best[2]


def class_map(ink, labels):
    """Per voxel: 0 not sheet, 1 ink, 2 same sheet as the nearest ink within NEAR_SAME voxels, 3 another sheet within
    NEAR_OTHER voxels of ink, 4 sheet elsewhere. An ink voxel's sheet is its nearest labeled voxel's; computed in z
    slabs with a halo so memory stays bounded and the result equals the whole-box one."""
    np = _np()
    nd = _ndi()
    ink = ink.astype(bool)
    Z = ink.shape[0]
    out = np.zeros(ink.shape, np.uint8)
    sheet = (labels > 0) | ink
    out[sheet] = 4
    h = NEAR_OTHER + 2
    for z0 in range(0, Z, SLAB):
        z1 = min(Z, z0 + SLAB)
        a, b = max(0, z0 - h), min(Z, z1 + h)
        ik, lb = ink[a:b], labels[a:b]
        if not ik.any() or not (lb > 0).any():
            continue
        # each ink voxel's sheet: the label of its nearest labeled voxel
        _, (iz, iy, ix) = nd.distance_transform_edt(lb == 0, return_indices=True)
        ink_lab = np.where(ik, lb[iz, iy, ix], 0)
        del iz, iy, ix
        # each voxel's distance to the nearest ink voxel, and that voxel's sheet
        dist, (jz, jy, jx) = nd.distance_transform_edt(~ik, return_indices=True)
        near_lab = ink_lab[jz, jy, jx]
        del jz, jy, jx
        c = slice(z0 - a, z1 - a)
        lab_c, ik_c, d_c, nl_c = lb[c], ik[c], dist[c], near_lab[c]
        o = out[z0:z1]
        on = (lab_c > 0) & ~ik_c
        o[on & (lab_c == nl_c) & (d_c <= NEAR_SAME)] = 2
        o[on & (lab_c != nl_c) & (d_c <= NEAR_OTHER)] = 3
        o[ik_c] = 1
    return out


def render_crop(crop, progress=None):
    """One crop: CT (uint8), ink truth (uint8), winding labels (uint16), class map (uint8), and its record."""
    np = _np()
    from kit import scrollsim2 as s2
    p = params(crop)
    sc = s2.Scroll2(p)
    size = crop["size"]
    y0, x0 = place(sc, size)
    ct = np.zeros(size, np.uint8)
    ink = np.zeros(size, np.uint8)
    lab = np.zeros(size, np.uint16)
    for by in range(0, size[1], EDGE):          # 256^3 blocks; scan_block's halo makes the seams exact
        for bx in range(0, size[2], EDGE):
            ey, ex = min(by + EDGE, size[1]), min(bx + EDGE, size[2])
            c, l, _, k = sc.scan_block(0, size[0], y0 + by, y0 + ey, x0 + bx, x0 + ex, with_ink=True)
            ct[:, by:ey, bx:ex] = c
            lab[:, by:ey, bx:ex] = l
            ink[:, by:ey, bx:ex] = k
            if progress:
                progress(f"{crop['id']}: block y {by} x {bx} done")
    cls = class_map(ink, lab)
    zs = np.arange(size[0], dtype=np.float64)
    cx, cy = sc._center_at(sc.cl, zs)
    rec = {"id": crop["id"], "seed": crop["seed"], "tier": crop["tier"], "shape": size, "scroll_shape": crop["shape"],
           "box": {"z0": 0, "y0": int(y0), "x0": int(x0)},
           "axis_xy": [[round(float(x) - x0, 3), round(float(y) - y0, 3)] for x, y in zip(cx, cy)],
           "params": p, "counts": {CLASSES[k]: int((cls == k).sum()) for k in CLASSES},
           "ct_mean": round(float(ct.mean()), 4),
           "sha256": {"ct": sha256_array(ct), "ink": sha256_array(ink), "labels": sha256_array(lab),
                      "classes": sha256_array(cls)}}
    return ct, ink, lab, cls, rec


def _make_one(args):
    crop, out = args
    t = time.time()
    ct, ink, lab, cls, rec = render_crop(crop)
    np = _np()
    d = Path(out) / crop["id"]
    (d / "truth").mkdir(parents=True, exist_ok=True)
    for name, a in (("ct.npy", ct), ("truth/ink.npy", ink), ("truth/labels.npy", lab), ("truth/classes.npy", cls)):
        tmp = d / (name + ".partial.npy")
        np.save(tmp, a)
        os.replace(tmp, d / name)
    rec["seconds"] = round(time.time() - t, 1)
    (d / "crop.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def make(out, split="test", count=None, only=None, workers=1, progress=print):
    """Render SPLIT's crops into OUT (OUT/<id>/ct.npy, truth/ink.npy, truth/labels.npy, truth/classes.npy,
    crop.json) and write OUT/manifest.json. Crops already complete in OUT are kept."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    todo = [c for c in crops(split, count) if not only or c["id"] in only]
    if only and len(todo) != len(set(only)):
        raise BenchError(f"unknown crop id in {sorted(only)}")
    run = [c for c in todo if not (out / c["id"] / "crop.json").exists()]
    if workers > 1 and len(run) > 1:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(min(workers, len(run))) as pool:
            for rec in pool.imap_unordered(_make_one, [(c, str(out)) for c in run]):
                if progress:
                    progress(f"PROGRESS {rec['id']} done in {rec['seconds']} s")
    else:
        for c in run:
            rec = _make_one((c, str(out)))
            if progress:
                progress(f"PROGRESS {rec['id']} done in {rec['seconds']} s")
    recs = [json.loads((out / c["id"] / "crop.json").read_text()) for c in todo]
    man = {"benchmark": BENCH, "split": split, "code_sha256": code_sha256(),
           "crops": {r["id"]: {k: r[k] for k in ("seed", "tier", "shape", "box", "counts", "ct_mean", "sha256")}
                     for r in recs}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return man


def published_manifest():
    path = BENCH_DIR / "manifest.json"
    return json.loads(path.read_text()) if path.exists() else None


def verify(out, reference=None):
    """Each crop in OUT against the published manifest: exact (every hash equal), close (truth counts within 0.1 %
    and CT mean within 0.05 gray levels, as platform rounding can give) or different."""
    ref = reference or published_manifest()
    if ref is None:
        raise BenchError("no published manifest to verify against")
    res = {}
    for cid, r in ref["crops"].items():
        f = Path(out) / cid / "crop.json"
        if not f.exists():
            res[cid] = "missing"
            continue
        m = json.loads(f.read_text())
        if m["sha256"] == r["sha256"]:
            res[cid] = "exact"
            continue
        ok = all(abs(m["counts"][k] - v) <= max(1, 0.001 * v) for k, v in r["counts"].items())
        res[cid] = "close" if ok and abs(m["ct_mean"] - r["ct_mean"]) <= 0.05 else "different"
    return {"benchmark": BENCH, "crops": res, "ok": all(v in ("exact", "close") for v in res.values())}


# ---------------------------------------------------------------- scoring

def auc(pos, neg):
    """Probability a positive scores above a negative, ties counted half (Mann-Whitney U over average ranks)."""
    np = _np()
    from scipy.stats import rankdata
    pos, neg = np.asarray(pos, np.float64).ravel(), np.asarray(neg, np.float64).ravel()
    if not len(pos) or not len(neg):
        return None
    r = rankdata(np.concatenate([pos, neg]))
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def load_pred(pred_dir, cid, shape):
    np = _np()
    d = Path(pred_dir)
    if (d / f"{cid}.npy").exists():
        a = np.load(d / f"{cid}.npy", mmap_mode="r")
    elif (d / f"{cid}.npz").exists():
        z = np.load(d / f"{cid}.npz")
        if "ink" not in z:
            raise BenchError(f"{cid}.npz has no array 'ink'")
        a = z["ink"]
    else:
        raise BenchError(f"no prediction for {cid} in {d} ({cid}.npy or {cid}.npz)")
    if tuple(a.shape) != tuple(shape):
        raise BenchError(f"{cid}: prediction shape {tuple(a.shape)}, crop shape {tuple(shape)}")
    if a.dtype.kind not in "biuf":
        raise BenchError(f"{cid}: prediction dtype {a.dtype} is not numeric")
    a = np.asarray(a, np.float32)
    if not np.isfinite(a).all():
        raise BenchError(f"{cid}: prediction has NaN or Inf; refused before scoring")
    return a


def radial_shift(pred, axis_xy, s):
    """PRED sampled S voxels outward (S > 0) or inward along the direction from the scroll's axis at each z: the
    map moved across the sheets, about half a sheet at the default S."""
    np = _np()
    nd = _ndi()
    Z, Y, X = pred.shape
    out = np.empty_like(pred)
    yy, xx = np.mgrid[0:Y, 0:X].astype(np.float32)
    for z in range(Z):
        ax, ay = axis_xy[z]
        dx, dy = xx - ax, yy - ay
        r = np.hypot(dx, dy) + 1e-6
        out[z] = nd.map_coordinates(pred[z], [yy - s * dy / r, xx - s * dx / r], order=1, mode="nearest")
    return out


def score_crop(pred, cls, ink, axis_xy):
    """The crop's scores: at_sheet_auc (ink against every non-ink sheet voxel), same_sheet_auc (against the same
    sheet within NEAR_SAME voxels of ink: recto localization), other_sheet_auc (against other sheets within NEAR_OTHER
    voxels: one sheet away), marks_found (share of ink marks of MARK_MIN voxels or more with half their voxels above
    the MARK_FPR threshold) and the depth control: at_sheet_auc of the map shifted SHIFT voxels in and out."""
    np = _np()
    nd = _ndi()
    p1 = pred[cls == 1]
    res = {"at_sheet_auc": auc(p1, pred[cls >= 2]), "same_sheet_auc": auc(p1, pred[cls == 2]),
           "other_sheet_auc": auc(p1, pred[cls == 3])}
    bg = pred[cls >= 2]
    t = float(np.quantile(bg, 1 - MARK_FPR)) if len(bg) else 0.0
    comp, n = nd.label(ink.astype(bool), structure=np.ones((3, 3, 3), bool))
    sizes = np.bincount(comp.ravel(), minlength=n + 1)
    above = np.bincount(comp.ravel(), weights=(pred > t).ravel(), minlength=n + 1)
    big = np.flatnonzero(sizes >= MARK_MIN)
    big = big[big > 0]
    res["marks"] = int(len(big))
    res["marks_found"] = float((above[big] / sizes[big] >= 0.5).mean()) if len(big) else None
    sh = [auc(q[cls == 1], q[cls >= 2]) for q in (radial_shift(pred, axis_xy, SHIFT),
                                                     radial_shift(pred, axis_xy, -SHIFT))]
    res["shifted_at_sheet_auc"] = float(np.mean(sh))
    res["depth_drop"] = res["at_sheet_auc"] - res["shifted_at_sheet_auc"]
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in res.items()}


METRICS = ("at_sheet_auc", "same_sheet_auc", "other_sheet_auc", "marks_found", "depth_drop")


def score(out, pred_dir, method, author="", url="", notes="", progress=print):
    """Score PRED_DIR's maps on every test crop in OUT. The result names the scorer's code hash and each crop's truth
    hash, so a result says which code and which truth it was scored on."""
    np = _np()
    out = Path(out)
    man = json.loads((out / "manifest.json").read_text())
    if man.get("split") != "test":
        raise BenchError("score runs on the test split")
    per = {}
    for cid in man["crops"]:
        rec = json.loads((out / cid / "crop.json").read_text())
        cls = np.load(out / cid / "truth" / "classes.npy")
        ink = np.load(out / cid / "truth" / "ink.npy")
        pred = load_pred(pred_dir, cid, cls.shape)
        per[cid] = dict(score_crop(pred, cls, ink, rec["axis_xy"]), tier=rec["tier"],
                        truth_sha256=rec["sha256"]["classes"])
        if progress:
            progress(f"PROGRESS {cid} at_sheet_auc {per[cid]['at_sheet_auc']}")
    std = [c for c in per if c.startswith("t")]

    def mean(key, ids):
        v = [per[c][key] for c in ids if per[c][key] is not None]
        return round(float(np.mean(v)), 4) if v else None
    summary = {k: mean(k, std) for k in METRICS}
    summary["by_tier"] = {t: mean("at_sheet_auc", [c for c in std if per[c]["tier"] == t]) for t in TIERS}
    summary["large_at_sheet_auc"] = mean("at_sheet_auc", [c for c in per if c.startswith("L")])
    exact = verify(out)["crops"] if published_manifest() else {}
    return {"benchmark": BENCH, "method": method, "author": author, "url": url, "notes": notes,
            "scored": time.strftime("%Y-%m-%d"), "scorer_sha256": code_sha256(),
            "truth": "exact" if exact and all(v == "exact" for v in exact.values()) else
                     ("close" if exact and all(v in ("exact", "close") for v in exact.values()) else "unverified"),
            "summary": summary, "crops": per}


def control_maps(cls, ink):
    """Maps whose scores are known: oracle (the truth), sheet (1 on every sheet voxel), wrong_sheet (1 only on other
    sheets near ink)."""
    np = _np()
    return {"oracle": ink.astype(np.float32), "sheet": (cls >= 1).astype(np.float32),
            "wrong_sheet": (cls == 3).astype(np.float32)}


def controls(out, ids=None):
    """The scorer's checks on OUT's crops, each able to fail: the oracle scores 1 on every AUC; sheet-everywhere
    scores 0.5 (within 0.01) at the sheet; the wrong-sheet map scores under 0.2 one sheet away."""
    np = _np()
    out = Path(out)
    man = json.loads((out / "manifest.json").read_text())
    rows, ok = {}, True
    for cid in ids or list(man["crops"])[:3]:
        cls = np.load(out / cid / "truth" / "classes.npy")
        ink = np.load(out / cid / "truth" / "ink.npy")
        m = control_maps(cls, ink)
        o = {k: auc(m["oracle"][cls == 1], m["oracle"][cls == j]) for k, j in (("at", 4), ("same", 2), ("other", 3))}
        s = auc(m["sheet"][cls == 1], m["sheet"][cls >= 2])
        w = auc(m["wrong_sheet"][cls == 1], m["wrong_sheet"][cls == 3])
        checks = {"oracle_is_1": all(v == 1.0 for v in o.values()), "sheet_is_half": abs(s - 0.5) <= 0.01,
                  "wrong_sheet_below_0.2": w < 0.2}
        rows[cid] = {"oracle": o, "sheet_at_sheet_auc": s, "wrong_sheet_other_auc": w, "checks": checks}
        ok &= all(checks.values())
    return {"benchmark": BENCH, "ok": bool(ok), "crops": rows}


# ---------------------------------------------------------------- baselines

def baseline(out, name, pred_dir):
    """A baseline's maps for OUT's crops, none using any truth: sheet (1 where the lightly blurred CT is above its
    median: sheet everywhere, no ink knowledge), ct (the CT gray value itself), contrast (the CT's absolute
    difference from a 3-voxel Gaussian blur of itself) or zcontrast (the CT blurred at 1 voxel minus its own 8-voxel
    blur along z, the scroll axis: sheets change slowly along z, letters do not)."""
    np = _np()
    nd = _ndi()
    out, pred_dir = Path(out), Path(pred_dir)
    pred_dir.mkdir(parents=True, exist_ok=True)
    man = json.loads((out / "manifest.json").read_text())
    for cid in man["crops"]:
        ct = np.load(out / cid / "ct.npy").astype(np.float32)
        if name == "sheet":
            m = (nd.gaussian_filter(ct, 1.0) > np.quantile(ct, 0.5)).astype(np.uint8)
        elif name == "ct":
            m = ct.astype(np.uint8)
        elif name == "contrast":
            m = np.abs(ct - nd.gaussian_filter(ct, 3.0)).astype(np.float16)
        elif name == "zcontrast":
            g = nd.gaussian_filter(ct, 1.0)
            m = (g - nd.gaussian_filter1d(g, 8.0, axis=0)).astype(np.float16)
        else:
            raise BenchError(f"unknown baseline {name}: {', '.join(BASELINES)}")
        np.save(pred_dir / f"{cid}.npy", m)
    return {"baseline": name, "maps": len(man["crops"]), "dir": str(pred_dir)}


# ---------------------------------------------------------------- results table

BASELINES = ("sheet", "ct", "contrast", "zcontrast")
BOARD_BEGIN = "<!-- board:begin (python -m kit.simink3d board) -->"
BOARD_END = "<!-- board:end -->"


def board_rows(results_dir=None):
    d = Path(results_dir or BENCH_DIR / "results")
    rows = []
    for f in sorted(d.glob("*.json")):
        r = json.loads(f.read_text())
        if r.get("benchmark") != BENCH:
            raise BenchError(f"{f.name}: benchmark {r.get('benchmark')}, not {BENCH}")
        rows.append((f.name, r))
    rows.sort(key=lambda x: -(x[1]["summary"]["at_sheet_auc"] or 0))
    return rows


def board_table(rows):
    def f(v):
        return "" if v is None else f"{v:.3f}"
    lines = ["| Rank | Method | At sheet AUC | Same sheet AUC | One sheet away AUC | Marks found | Depth drop | Easy, medium, hard | Truth | Result |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for k, (name, r) in enumerate(rows, 1):
        s = r["summary"]
        m = f"[{r['method']}]({r['url']})" if r.get("url") else r["method"]
        tiers = ", ".join(f(s["by_tier"][t]) for t in TIERS)
        lines.append(f"| {k} | {m} | {f(s['at_sheet_auc'])} | {f(s['same_sheet_auc'])} | {f(s['other_sheet_auc'])} | "
                     f"{f(s['marks_found'])} | {f(s['depth_drop'])} | {tiers} | {r['truth']} | [json](results/{name}) |")
    return "\n".join(lines)


def board(results_dir=None, readme=None):
    readme = Path(readme or BENCH_DIR / "README.md")
    text = readme.read_text()
    if BOARD_BEGIN not in text or BOARD_END not in text:
        raise BenchError(f"{readme} has no board markers")
    a, rest = text.split(BOARD_BEGIN, 1)
    _, b = rest.split(BOARD_END, 1)
    rows = board_rows(results_dir)
    readme.write_text(a + BOARD_BEGIN + "\n" + board_table(rows) + "\n" + BOARD_END + b)
    return {"readme": str(readme), "entries": len(rows)}


def code_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.simink3d", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("make")
    a.add_argument("out")
    a.add_argument("--split", default="test", choices=("test", "train"))
    a.add_argument("--count", type=int)
    a.add_argument("--only", nargs="*")
    a.add_argument("--workers", type=int, default=1)
    a = sub.add_parser("verify")
    a.add_argument("out")
    a = sub.add_parser("baseline")
    a.add_argument("out")
    a.add_argument("name", choices=BASELINES)
    a.add_argument("pred")
    a = sub.add_parser("score")
    a.add_argument("out")
    a.add_argument("pred")
    a.add_argument("--method", required=True)
    a.add_argument("--author", default="")
    a.add_argument("--url", default="")
    a.add_argument("--notes", default="")
    a.add_argument("--out", dest="result")
    a = sub.add_parser("controls")
    a.add_argument("out")
    a = sub.add_parser("board")
    a.add_argument("--results")
    a.add_argument("--readme")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "make":
            doc = make(args.out, args.split, args.count, args.only, args.workers,
                       progress=lambda m: print(m, file=sys.stderr, flush=True))
            doc = {"benchmark": BENCH, "split": doc["split"], "crops": list(doc["crops"])}
        elif args.cmd == "verify":
            doc = verify(args.out)
        elif args.cmd == "baseline":
            doc = baseline(args.out, args.name, args.pred)
        elif args.cmd == "score":
            doc = score(args.out, args.pred, args.method, args.author, args.url, args.notes,
                        progress=lambda m: print(m, file=sys.stderr, flush=True))
            if args.result:
                Path(args.result).write_text(json.dumps(doc, indent=1) + "\n")
                doc = {"result": args.result, "summary": doc["summary"]}
        elif args.cmd == "controls":
            doc = controls(args.out)
        else:
            doc = board(args.results, args.readme)
    except BenchError as e:
        print(f"simink3d: {e}", file=sys.stderr)
        return 2
    print(json.dumps(doc))
    return 0 if doc.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
