"""Audit a surface prediction against its own scan, without labels, on sampled blocks (`python3 -m kit.predaudit`).

For a scan that has a surface prediction but no labeled segment to score it against, this asks, block by block and
from the scan alone, whether the prediction looks like something a tracer can grow on:

  C1 contrast    the AUC of CT on predicted voxels against the other voxels inside the scroll, with a swap control: the
                 next block's prediction laid on this block's CT must score lower by the margin. The swapped prediction
                 is first moved out of phase with this block's sheets (along the CT's sheet normal, by half its pitch
                 plus a seeded random shift, at swap_phases phases a fraction 1 / swap_phases of the pitch apart), and
                 the control is the mean AUC over the phases: on evenly spaced sheets an unmoved swap can land on the
                 sheets by chance and score as high as the real prediction. The unmoved AUC is reported beside it, and
                 swap_mode "next" uses it as the control
  C2 seating     the same AUC against the mean of two shams: the prediction moved half the block's CT sheet pitch
                 each way along the block's CT sheet normal (the dominant axis of the CT gradient's structure
                 tensor; the pitch is the first autocorrelation peak of the CT along that normal). A band on the
                 papyrus beats the shams; a band in the gaps, or one unrelated to the sheets, does not
  C3 continuity  the share of predicted voxels in face-connected components (kit.meshqa's labeling) of at least
                 (block / 4)^2 voxels, a quarter-block square of sheet: sheets, not crumbs (the share in components
                 spanning `span_extent` of the block along two axes is reported; it depends on the sheets' tilt)
  C4 garbage     kit.meshqa.pred_reject (ScrollFiesta's solid-slab and empty-cube test) on each block; a block filled
                 with prediction counts as rejected
  C5 coverage    blocks whose CT shows sheets (C2 found a normal and a pitch) but whose prediction is (nearly) empty

Blocks are drawn from the CT only (seeded, aligned to a 128 voxel grid, inside the scroll on a coarse level and again at
the audited level) before any prediction is read. A block with too little or too much prediction is VOID for C1 to C4
(and counts against C5 when its CT has sheets); a block whose CT gives no normal or pitch is VOID for C2. A check with
fewer than `valid_min` blocks to judge is VOID, never PASS.

  python3 -m kit.predaudit run SCAN PREDICTION [--level 0] [--n 12] [--seed 0] [--max-tries 200]
      [--threshold 128] [--block 256] [--pitch-max 64] [--swap dephased|next] [--out FILE] [--overwrite] [--workers 8]

SCAN and PREDICTION are zarr locations (local or https, v2 or v3, read through kit.vc3d_region); --level indexes both
pyramids, which must have the same shape there. Exit code 0 is PASS, 1 FAIL, 2 an error, 3 VOID (cannot tell).

This measures geometry and brightness of model output and of the scan. It does not compare the prediction with a known
surface, so a PASS says only that the prediction behaves like sheets on these blocks. It reads no ink.
"""

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

from . import _surfio, mapscale

RULE = {
    "version": 1,
    "threshold": 128,            # predicted where value >= this (uint8 = round(255 p): p >= 0.5)
    "block": 256,                # voxels per side at the audited level
    "align": 128,                # block corners on this grid
    "inside_min": 0.90,          # share of CT > 0 in a block, on the coarse level and again at the audited level
    "pred_frac_min": 0.002,      # predicted share of the block's inside core: below it the block is VOID (C5 miss)
    "pred_frac_max": 0.60,       # above it VOID (a filled block cannot be judged)
    "margin": 32,                # voxels left out at the block edge
    "contrast_min": 0.55,        # C1: AUC bar
    "swap_margin": 0.05,         # C1: AUC above the swap control
    "swap_mode": "dephased",     # C1: "dephased" or "next" (the next block's mask unmoved)
    "swap_phases": 4,            # C1, dephased: phases averaged, 1 / swap_phases of the pitch apart
    "seat_margin": 0.02,         # C2: AUC above the mean of the two half-pitch shams
    "ct_bin": 2,                 # C2: the CT is mean-pooled by this factor for the normal and the pitch
    "sigma": 1.0,                # C2: Gaussian before the CT gradient, voxels of the pooled CT
    "coherence_min": 0.20,       # C2: (l1 - l2) / (l1 + l2) of the structure tensor, else VOID
    "pitch_range": [6, 64],      # C2: voxels; a peak outside it, or none, is VOID
    "pitch_rise": 0.05,          # C2: the peak must rise this far above the minimum before it
    "span_extent": 0.90,         # C3 (reported): a component spans an axis at this share of the block
    "large_min": 0.50,           # C3: share of predicted voxels in components of at least (block / 4)^2 voxels
    "blocks": 12,                # blocks drawn
    "valid_min": 8,              # fewer valid blocks for a check: that check is VOID
    "pass_min_share": 0.75,      # a check passes when at least this share of its valid blocks pass
    "garbage_max": 1,            # C4: at most this many blocks rejected
    "coverage_miss_max": 2,      # C5: at most this many blocks with sheets and no prediction
    "report_thresholds": [64, 192],
}


PASS, FAIL, VOID = "PASS", "FAIL", "VOID"
EXIT = {PASS: 0, FAIL: 1, VOID: 3}


class AuditError(ValueError):
    """An input or a setting the audit cannot judge."""


def _np():
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - numpy is required for every check
        raise AuditError("kit predaudit needs numpy") from exc
    return np


def core_slices(shape, margin):
    if min(shape) <= 2 * margin + 8:
        raise AuditError(f"block {tuple(shape)} is too small for a {margin} voxel margin")
    return tuple(slice(margin, n - margin) for n in shape)


def moved(a, vec):
    """`a` with its content moved by the integer vector `vec` (z, y, x); vacated voxels are 0 (False)."""
    np = _np()
    out = np.zeros_like(a)
    src, dst = [], []
    for d, n in zip(vec, a.shape):
        d = int(d)
        if abs(d) >= n:
            return out
        src.append(slice(max(0, -d), n - max(0, d)))
        dst.append(slice(max(0, d), n - max(0, -d)))
    out[tuple(dst)] = a[tuple(src)]
    return out


def auc_u8(fg, bg):
    """Probability that a uint8 value from fg exceeds one from bg (ties count half), from histograms; None when either
    side is empty."""
    np = _np()
    hf = np.bincount(fg.ravel(), minlength=256).astype(np.float64)
    hb = np.bincount(bg.ravel(), minlength=256).astype(np.float64)
    if not hf.sum() or not hb.sum():
        return None
    below = np.cumsum(hb) - hb
    return round(float((hf * (below + 0.5 * hb)).sum() / (hf.sum() * hb.sum())), 4)


def auc_on(ct, mask, inside):
    """auc_u8 of CT on `mask` against the rest, both inside the scroll."""
    return auc_u8(ct[mask & inside], ct[~mask & inside])


def pooled(ct, b):
    """The block mean-pooled by `b` along every axis (float32; a remainder at the far edge is dropped)."""
    np = _np()
    a = np.asarray(ct, dtype=np.float32)
    if b <= 1:
        return a
    n = [s // b for s in a.shape]
    a = a[:n[0] * b, :n[1] * b, :n[2] * b]
    return a.reshape(n[0], b, n[1], b, n[2], b).mean(axis=(1, 3, 5), dtype=np.float32)


def block_normal(ct, sigma=RULE["sigma"], margin=RULE["margin"]):
    """(unit normal (z, y, x), coherence, eigenvalues) of the block's sheets: the dominant eigenvector of the mean
    structure tensor of the Gaussian-smoothed CT gradient over the inside core. Coherence (l1 - l2) / (l1 + l2) is
    near 1 for parallel sheets and near 0 for no preferred direction."""
    np = _np()
    from .snap import gaussian_filter
    sm = gaussian_filter(np.asarray(ct, dtype=np.float32), sigma)
    g = np.gradient(sm)
    core = core_slices(ct.shape, margin)
    inside = np.asarray(ct)[core] > 0
    if not inside.any():
        return None, 0.0, [0.0, 0.0, 0.0]
    gs = [x[core][inside].astype(np.float64) for x in g]
    T = np.array([[float((gs[i] * gs[j]).mean()) for j in range(3)] for i in range(3)])
    w, v = np.linalg.eigh(T)
    order = np.argsort(w)[::-1]
    w, v = w[order], v[:, order]
    n = v[:, 0]
    k = int(np.argmax(np.abs(n)))
    n = n if n[k] >= 0 else -n               # a fixed sign: the largest component positive
    coh = float((w[0] - w[1]) / (w[0] + w[1])) if (w[0] + w[1]) > 0 else 0.0
    return [float(x) for x in n], round(coh, 4), [float(x) for x in w]


def sheet_pitch(ct, normal, kmax=RULE["pitch_range"][1], rise=RULE["pitch_rise"]):
    """(pitch in voxels or None, curve) from the CT's autocorrelation along `normal`: Pearson r between the inside
    core and the block moved by round(k * normal), k = 1..kmax (distances are the moved vectors' lengths, each vector
    once). The pitch is the distance of the first local maximum after the first local minimum that rises at least
    `rise` above that minimum; a curve still rising at kmax gives none."""
    np = _np()
    ct = np.asarray(ct, dtype=np.float32)
    m = kmax + 1
    core = core_slices(ct.shape, m)
    a = ct[core]
    ina = a > 0
    seen, curve = set(), []
    for k in range(1, kmax + 1):
        vec = tuple(int(x) for x in np.rint(np.asarray(normal) * k))
        if vec in seen or not any(vec):
            continue
        seen.add(vec)
        sl = tuple(slice(s.start + d, s.stop + d) for s, d in zip(core, vec))
        b = ct[sl]
        both = ina & (b > 0)
        if both.sum() < 1000:
            continue
        x, y = a[both].astype(np.float64), b[both].astype(np.float64)
        sx, sy = x.std(), y.std()
        r = float(((x - x.mean()) * (y - y.mean())).mean() / (sx * sy)) if sx > 0 and sy > 0 else 0.0
        curve.append((round(float(np.linalg.norm(vec)), 3), round(r, 4)))
    curve.sort()
    if len(curve) < 3:
        return None, curve
    rs = [r for _, r in curve]
    first_min = next((i for i in range(1, len(rs) - 1) if rs[i] <= rs[i - 1] and rs[i] <= rs[i + 1]), None)
    if first_min is None:
        return None, curve
    for j in range(first_min + 1, len(rs)):
        last = j == len(rs) - 1
        if rs[j] - rs[first_min] >= rise and (last or rs[j] >= rs[j + 1]) and rs[j] >= rs[j - 1]:
            return (None if last else curve[j][0]), curve
    return None, curve


def continuity(mask, extent=RULE["span_extent"]):
    """Face-connected components of `mask` (kit.meshqa._label): the share of predicted voxels in components of at
    least (side / 4)^2 voxels (side: the block's smallest side) and their number, the share in components that span
    at least `extent` of the block along two or more axes and their number, and the largest component's share."""
    np = _np()
    from . import meshqa
    fg = np.ascontiguousarray(np.asarray(mask, dtype=bool))
    idx = np.flatnonzero(fg)
    big = (min(fg.shape) / 4.0) ** 2
    out = {"voxels": int(idx.size), "components": 0, "large_min_voxels": int(big), "large": 0, "large_share": 0.0,
           "spanning": 0, "span_share": 0.0, "largest_share": 0.0}
    if idx.size == 0:
        return out
    roots = meshqa._label(np, fg, idx, (0, 1, 2))
    uniq, inv = np.unique(roots, return_inverse=True)
    size = np.bincount(inv)
    coords = np.unravel_index(idx, fg.shape)
    spans = np.zeros(uniq.size, dtype=np.int64)
    for ax, c in enumerate(coords):
        lo = np.full(uniq.size, np.iinfo(np.int64).max)
        hi = np.full(uniq.size, -1)
        np.minimum.at(lo, inv, c)
        np.maximum.at(hi, inv, c)
        spans += ((hi - lo + 1) >= extent * fg.shape[ax]).astype(np.int64)
    span = spans >= 2
    large = size >= big
    out.update(components=int(uniq.size), large=int(large.sum()),
               large_share=round(float(size[large].sum() / idx.size), 4), spanning=int(span.sum()),
               span_share=round(float(size[span].sum() / idx.size), 4),
               largest_share=round(float(size.max() / idx.size), 4))
    return out


def garbage(mask):
    """kit.meshqa.pred_reject on the block, the fields kept."""
    np = _np()
    from . import meshqa
    st = meshqa.pred_reject(np.asarray(mask, dtype=np.uint8))
    return {k: (round(float(st[k]), 4) if isinstance(st[k], float) else st[k])
            for k in ("verdict", "empty", "reason", "fill_frac", "largest_cc", "max_thickness", "interior_frac")}


def audit_block(ct, pred, rule=RULE):
    """Every per-block number of C1 to C5 except the swap control (which needs another block)."""
    np = _np()
    ct = np.asarray(ct)
    if ct.dtype != np.uint8:
        raise AuditError(f"CT is {ct.dtype}; the audit reads uint8 scans")
    pred = np.asarray(pred)
    try:   # the threshold is on uint8 = round(255 p); a float or uint16 prediction would void or fill every block
        scale = mapscale.scale_of(pred, "auto", "prediction")
    except mapscale.MapScaleError as exc:
        raise AuditError(f"{exc}; the audit reads uint8 predictions") from exc
    if scale != "u8":
        raise AuditError(f"the prediction is {pred.dtype}; the audit reads uint8 predictions")
    if pred.shape != ct.shape:
        raise AuditError(f"prediction {pred.shape} and CT {ct.shape} differ in shape")
    if np.array_equal(pred, ct):
        raise AuditError("the prediction holds the scan's own values; give the surface prediction, not the scan")
    margin = rule["margin"]
    core = core_slices(ct.shape, margin)
    inside = ct[core] > 0
    mask = pred >= rule["threshold"]
    frac = float(mask[core][inside].mean()) if inside.any() else 0.0
    rec = {"inside_fraction": round(float(inside.mean()), 4), "pred_fraction": round(frac, 4),
           "pred_value_mean_inside": round(float(pred[core][inside].mean()), 2) if inside.any() else None,
           "report_thresholds": {}}
    for t in rule["report_thresholds"]:
        m = pred >= t
        rec["report_thresholds"][str(t)] = {
            "pred_fraction": round(float(m[core][inside].mean()), 4) if inside.any() else 0.0,
            "auc": auc_on(ct[core], m[core], inside)}
    b = int(rule["ct_bin"])
    ctb = pooled(ct, b)
    normal, coh, eig = block_normal(ctb, rule["sigma"], max(2, margin // b))
    rec["normal_zyx"], rec["coherence"] = normal, coh
    pitch = None
    if normal is not None and coh >= rule["coherence_min"]:
        pitch, curve = sheet_pitch(ctb, normal, rule["pitch_range"][1] // b, rule["pitch_rise"])
        rec["pitch_curve_pooled"] = curve
        pitch = None if pitch is None else round(pitch * b, 3)
        if pitch is not None and not rule["pitch_range"][0] <= pitch <= rule["pitch_range"][1]:
            pitch = None
    rec["pitch"] = pitch
    rec["sheets_in_ct"] = pitch is not None
    rec["void"] = not rule["pred_frac_min"] <= frac <= rule["pred_frac_max"]
    if rec["void"]:
        rec["why_void"] = f"predicted share {round(frac, 4)} outside {rule['pred_frac_min']} to {rule['pred_frac_max']}"
        return rec, mask
    rec["contrast"] = {"auc": auc_on(ct[core], mask[core], inside), "pass": False}
    if pitch is not None:
        h = max(1, int(round(pitch / 2.0)))
        vec = [int(x) for x in np.rint(np.asarray(normal) * h)]
        m2 = max(margin, max(abs(v) for v in vec) + 1)
        c2 = core_slices(ct.shape, m2)
        ins2 = ct[c2] > 0
        real = auc_on(ct[c2], mask[c2], ins2)
        plus = auc_on(ct[c2], moved(mask, vec)[c2], ins2)
        minus = auc_on(ct[c2], moved(mask, [-v for v in vec])[c2], ins2)
        seat = {"half_pitch": h, "vector_zyx": vec, "auc": real, "auc_plus": plus, "auc_minus": minus}
        if None not in (real, plus, minus):
            seat["delta"] = round(real - (plus + minus) / 2.0, 4)
            seat["pass"] = seat["delta"] >= rule["seat_margin"]
        else:
            seat["delta"], seat["pass"] = None, False
        rec["seat"] = seat
    rec["continuity"] = continuity(mask, rule["span_extent"])
    rec["continuity"]["pass"] = rec["continuity"]["large_share"] >= rule["large_min"]
    rec["garbage"] = garbage(mask)
    return rec, mask


def swap_phase_vectors(normal, pitch, phases, rng):
    """Integer (z, y, x) moves for the dephased swap: phases offsets along `normal`, the first at half the pitch plus
    a random shift of up to 1 / phases of it, the rest 1 / phases of the pitch apart, each wrapped into
    [-pitch / 2, pitch / 2) so a move stays under half the pitch."""
    np = _np()
    r = rng.random() / phases
    out = []
    for k in range(phases):
        f = (0.5 + r + k / phases) % 1.0
        f = f - 1.0 if f >= 0.5 else f
        out.append([int(x) for x in np.rint(np.asarray(normal, dtype=float) * f * pitch)])
    return out


def swap_control(blocks, cts, masks, rule=RULE, seed=0):
    """C1's control: block i's CT under the prediction of the next valid block (i + 1, cyclic). With swap_mode
    "dephased" that prediction is moved out of phase with block i's own sheets (swap_phase_vectors along block i's
    CT normal and pitch) and the control is the mean AUC over the phases; a block whose CT gives no
    pitch keeps the unmoved swap and says so. The unmoved AUC is reported either way (`auc_unmoved`)."""
    np = _np()
    mode = rule.get("swap_mode", RULE["swap_mode"])
    if mode not in ("next", "dephased"):
        raise AuditError(f"swap_mode {mode!r} is not next or dephased")
    valid = [i for i, b in enumerate(blocks) if not b["void"]]
    for k, i in enumerate(valid):
        j = valid[(k + 1) % len(valid)] if len(valid) > 1 else None
        b = blocks[i]
        if j is None:
            b["contrast"]["swap"] = None
            continue
        core = core_slices(cts[i].shape, rule["margin"])
        inside = cts[i][core] > 0
        plain = auc_on(cts[i][core], masks[j][core], inside)
        rec = {"from_block": j, "mode": mode, "auc_unmoved": plain}
        swap = plain
        if mode == "dephased":
            pitch, normal = b.get("pitch"), b.get("normal_zyx")
            if pitch is None or normal is None:
                rec["dephased"] = False
                rec["why_unmoved"] = "this block's CT gives no sheet pitch, so the swap is not moved"
            else:
                rng = random.Random(f"{seed}:{i}:{j}")
                vecs = swap_phase_vectors(normal, pitch, int(rule.get("swap_phases", RULE["swap_phases"])), rng)
                aucs = [auc_on(cts[i][core], moved(masks[j], v)[core], inside) for v in vecs]
                rec["dephased"] = True
                rec["phase_vectors_zyx"] = vecs
                rec["phase_aucs"] = aucs
                good = [a for a in aucs if a is not None]
                swap = round(float(sum(good) / len(good)), 4) if good else None
        rec["auc"] = swap
        auc = b["contrast"]["auc"]
        b["contrast"]["swap"] = rec
        ok = (auc is not None and swap is not None and auc >= rule["contrast_min"]
              and auc - swap >= rule["swap_margin"])
        rec["margin"] = round(auc - swap, 4) if None not in (auc, swap) else None
        b["contrast"]["pass"] = bool(ok)
    return blocks


def _tally(name, outcomes, rule):
    """outcomes: per valid block True/False. PASS when at least pass_min_share of them pass, VOID under valid_min."""
    n, k = len(outcomes), sum(1 for o in outcomes if o)
    rec = {"check": name, "valid": n, "passed": k}
    need = max(1, rule["valid_min"])         # no blocks is never a pass, whatever the rule says
    if n < need:
        rec["verdict"] = VOID
        rec["why"] = f"{n} valid blocks, fewer than {need}"
    else:
        rec["verdict"] = PASS if k >= rule["pass_min_share"] * n else FAIL
        rec["why"] = f"{k} of {n} valid blocks pass (bar {rule['pass_min_share']} of them)"
    return rec


def judge(blocks, rule=RULE):
    """Per-check verdicts and the overall one: PASS only when every check passes, VOID when any is VOID and none
    fails, FAIL otherwise."""
    valid = [b for b in blocks if not b["void"]]
    c1 = _tally("C1 contrast", [b["contrast"].get("pass", False) for b in valid], rule)
    c2 = _tally("C2 seating", [b["seat"]["pass"] for b in valid if "seat" in b], rule)
    c3 = _tally("C3 continuity", [b["continuity"]["pass"] for b in valid], rule)
    filled = sum(1 for b in blocks if b["void"] and b["pred_fraction"] > rule["pred_frac_max"])
    seen = len(valid) + filled               # a filled block is VOID elsewhere, but it is garbage here
    rejected = filled + sum(1 for b in valid if b["garbage"]["verdict"])
    c4 = {"check": "C4 garbage", "valid": seen, "rejected": rejected, "filled": filled,
          "verdict": VOID if seen < max(1, rule["valid_min"]) else
          (PASS if rejected <= rule["garbage_max"] else FAIL),
          "why": f"{rejected} of {seen} blocks with a prediction rejected (at most {rule['garbage_max']}); "
                 f"{filled} of them filled"}
    with_sheets = [b for b in blocks if b["sheets_in_ct"]]
    misses = sum(1 for b in with_sheets if b["pred_fraction"] < rule["pred_frac_min"])
    c5 = {"check": "C5 coverage", "blocks_with_sheets": len(with_sheets), "misses": misses,
          "verdict": VOID if len(with_sheets) < max(1, rule["valid_min"]) else
          (PASS if misses <= rule["coverage_miss_max"] else FAIL),
          "why": f"{misses} of {len(with_sheets)} blocks with sheets in the CT have (nearly) no prediction "
                 f"(at most {rule['coverage_miss_max']})"}
    checks = [c1, c2, c3, c4, c5]
    verdicts = [c["verdict"] for c in checks]
    overall = FAIL if FAIL in verdicts else (VOID if VOID in verdicts else PASS)
    return {"checks": checks, "overall": overall}


# ---------------------------------------------------------------- drawing blocks and the run

def draw_corner(rng, shape, block, align):
    return [rng.randrange(0, (s - block) // align + 1) * align for s in shape]


def _count(name, value, low, high=None):
    if isinstance(value, bool) or int(value) != value or value < low or (high is not None and value > high):
        raise AuditError(f"{name} must be a whole number from {low}" + (f" to {high}" if high else " up")
                         + f", not {value}")
    return int(value)


def run(scan, prediction, level=0, n=RULE["blocks"], seed=0, max_tries=200, threshold=None, rule=None,
        workers=8, log=None):
    """The audit: draw blocks from the scan alone, then read the prediction there and judge. A JSON-ready record."""
    np = _np()
    from .vc3d_region import Volume
    rule = dict(RULE, **(rule or {}))
    if threshold is not None:
        rule["threshold"] = threshold
    rule["threshold"] = _count("the threshold", rule["threshold"], 1, 255)
    rule["blocks"] = n = _count("the number of blocks", n, 1)
    level = _count("the level", level, 0)
    max_tries = _count("max_tries", max_tries, 1)
    B, A = _count("the block size", rule["block"], 1), _count("the alignment", rule["align"], 1)
    lo, hi = rule["pitch_range"]
    if not 0 < lo < hi:
        raise AuditError(f"the largest pitch must be above {lo} voxels, not {hi}")
    # refuse a block too small for the pitch search now, not after the reads
    core_slices([B] * 3, rule["margin"])
    core_slices([B // int(rule["ct_bin"])] * 3, hi // int(rule["ct_bin"]) + 1)
    say = log or (lambda *_: None)
    if str(scan) == str(prediction) or ("://" not in f"{scan}{prediction}" and _surfio.same_file(scan, prediction)):
        raise AuditError("the scan and the prediction are the same location; the audit needs a surface prediction")
    t0 = time.time()
    sv, pv = Volume(scan, workers=workers), Volume(prediction, workers=workers)
    if level >= len(sv.levels) or level >= len(pv.levels):
        raise AuditError(f"level {level} is not in both pyramids ({len(sv.levels)} and {len(pv.levels)} levels)")
    shape = sv.shape(level)
    if len(shape) != 3:
        raise AuditError(f"scan level {level} has shape {shape}; the audit reads 3D arrays (z, y, x)")
    if pv.shape(level) != shape:
        raise AuditError(f"scan level {level} is {shape} and the prediction's is {pv.shape(level)}")
    if min(shape) < B:
        raise AuditError(f"scan level {level} is {shape}, smaller than a block of {B} voxels a side")
    coarse = min(level + 3, len(sv.levels) - 1)
    f = [a / b for a, b in zip(shape, sv.shape(coarse))]
    rng = random.Random(seed)
    draws, cts, corners = [], [], []
    while len(corners) < n and len(draws) < max_tries:
        c = draw_corner(rng, shape, B, A)
        d = {"corner_zyx": c}
        draws.append(d)
        if c in corners:
            d["result"] = "repeat"
            continue
        cbox = [[int(a // s), min(m, max(int(a // s) + 1, math.ceil((a + B) / s)))]
                for a, s, m in zip(c, f, sv.shape(coarse))]
        d["coarse_inside"] = round(float((sv.read(coarse, cbox) > 0).mean()), 4)
        if d["coarse_inside"] < rule["inside_min"]:
            d["result"] = "outside (coarse)"
            continue
        ct = sv.read(level, [[a, a + B] for a in c])
        d["inside"] = round(float((ct > 0).mean()), 4)
        if d["inside"] < rule["inside_min"]:
            d["result"] = "outside"
            continue
        d["result"] = "accepted"
        corners.append(c)
        cts.append(ct)
        say(f"block {len(corners)}/{n} at {c} (draw {len(draws)})")
    blocks, masks = [], []
    for c, ct in zip(corners, cts):
        pred = pv.read(level, [[a, a + B] for a in c])
        rec, mask = audit_block(ct, pred, rule)
        rec = {"corner_zyx": c, **rec}
        blocks.append(rec)
        masks.append(mask)
        say(f"audited {c}: share {rec['pred_fraction']}, void {rec['void']}")
    swap_control(blocks, cts, masks, rule, seed=seed)
    return {"tool": "kit.predaudit", "rule": rule, "seed": seed, "level": level, "scan": str(scan),
            "prediction": str(prediction), "shape_zyx": shape, "coarse_level": coarse, "draws": draws,
            "blocks": blocks, "verdict": judge(blocks, rule), "seconds": round(time.time() - t0, 1),
            "reads": {"scan_chunks": sv.chunks_read, "scan_missing": sv.missing,
                      "prediction_chunks": pv.chunks_read, "prediction_missing": pv.missing,
                      "prediction_range_reads": pv.range_reads},
            "note": "geometry and brightness of model output against its scan; no labels, no ink"}


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m kit.predaudit",
                                description="Audit a surface prediction against its own scan, without labels, on "
                                            "sampled blocks. Exit code 0 PASS, 1 FAIL, 2 error, 3 VOID.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="draw blocks from the scan, audit the prediction there, judge")
    r.add_argument("scan", help="the scan's zarr (local or https), uint8")
    r.add_argument("prediction", help="the surface prediction's zarr, uint8, the same shape at the level")
    r.add_argument("--level", type=int, default=0, help="pyramid level of both zarrs")
    r.add_argument("--n", type=int, default=RULE["blocks"], help="blocks to draw")
    r.add_argument("--seed", type=int, default=0, help="seed of the draw and of the swap phases")
    r.add_argument("--max-tries", type=int, default=200, help="most corners drawn")
    r.add_argument("--threshold", type=int, default=RULE["threshold"], help="predicted where value >= this (1 to 255)")
    r.add_argument("--block", type=int, default=RULE["block"], help="voxels per block side at the level")
    r.add_argument("--pitch-max", type=int, default=RULE["pitch_range"][1],
                   help="largest sheet pitch looked for, voxels (the block must exceed 2 x this + 20)")
    r.add_argument("--swap", choices=("dephased", "next"), default=RULE["swap_mode"],
                   help="C1 swap control: the next block's prediction moved out of phase, or as it is")
    r.add_argument("--workers", type=int, default=8, help="reader threads per zarr")
    r.add_argument("--out", help="write the full record here as JSON and print only the verdict")
    r.add_argument("--overwrite", action="store_true", help="let --out replace an existing file")
    a = p.parse_args(argv)
    rule = dict(RULE, block=a.block, pitch_range=[RULE["pitch_range"][0], a.pitch_max], swap_mode=a.swap)
    try:
        _surfio.check_outputs([a.out], [a.scan, a.prediction], a.overwrite)
        rec = run(a.scan, a.prediction, a.level, a.n, a.seed, a.max_tries, a.threshold, rule=rule, workers=a.workers,
                  log=lambda m: print(m, file=sys.stderr, flush=True))
        text = json.dumps(rec, indent=1, allow_nan=False)
        if a.out:
            Path(a.out).write_text(text + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - every failure is reported, none passes silently
        print(f"kit predaudit: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rec["verdict"], indent=1) if a.out else text)
    return EXIT[rec["verdict"]["overall"]]


if __name__ == "__main__":
    sys.exit(main())
