"""Truth-free gate for snapped surface labels: flag a placed vertex "exact" only when its own evidence is clean.

A snapped label vertex sits on the recto face the snap found on a fine scan. Most misses against an independent
scan come from profiles where the snap's evidence was weak: a band split in two, a pressed pair of sheets, a
registration near its floor, or a vertex that jumps away from its neighbors. Those same profiles make the truth
scan's face rule abstain too. This module reads only what the placement read (the placement scan's profile at the
vertex, its registration and the placed offsets of its neighbors) and flags the vertex exact when all five checks hold:

1. agree: the half-level face (kit.snaptruth.sheet_faces) and the steepest-edge face (gradient_faces) of the band
   the vertex sits on lie within `face_agree` voxels of each other;
2. alone: every face of every other band on the profile is at least `second_min` voxels from the placed face;
3. registered: the registration's peak is at least `peak_min` and not at its search edge, or the shift was borrowed
   from at least `borrow_min` anchors;
4. smooth: the placed offset is within `resid_max` voxels of the mean of its 4-neighbors' placed offsets (at least
   two of them placed);
5. single: the band is at most `width_ratio_max` times its segment's median band width (a merged-band guard).

The thresholds were fixed before any truth was read (28 Oct 2026) and are not tuned on a truth scan. It never
moves a vertex; it labels one. A flag is geometry bookkeeping, not a reading, and "exact" here means "passed these checks",
not "measured within one voxel": whether flagged vertices are closer to the papyrus is a claim only a preregistered
test against an independent scan can support.
"""

import math

from . import snaptruth as T

VERSION = 1
GATE = {
    "face_agree": 0.5,       # voxels between the half-level and steepest-edge faces
    "second_min": 3.0,       # voxels from the placed face to the next band's recto face
    "peak_min": 0.9,         # registration peak (mean NCC)
    "borrow_min": 4,         # anchors behind a borrowed shift
    "resid_max": 1.0,        # voxels from the 4-neighbor mean of the placed offsets
    "resid_min_neighbors": 2,
    "width_ratio_max": 1.6,  # band width over its segment's median
    "faces": {"sigma": 1.0},
    "grad": {"sigma": 1.0, "grad_sigma": 1.0},
}
CHECKS = ("agree", "alone", "registered", "smooth", "single")


def _np():
    import numpy as np
    return np


def profile_features(t, prof, recto_sign, x, opts=None):
    """Features of one placement-scan profile at the placed offset x (t units, the profile's own frame): face_half,
    face_grad (recto faces of the band nearest x), agree (their distance), second (distance from the placed face x
    to the nearest face of any other band, inf when there is none), width (that band's thickness), ok (both faces
    found)."""
    np = _np()
    o = dict(GATE)
    o.update(opts or {})
    out = {"face_half": float("nan"), "face_grad": float("nan"), "agree": float("nan"), "second": float("nan"),
           "width": float("nan"), "ok": False}
    if x is None or not math.isfinite(x) or not np.isfinite(prof).all():
        return out
    half = T.sheet_faces(t, prof, recto_sign, x, o["faces"])
    grad = T.gradient_faces(t, prof, recto_sign, x, dict(o["faces"], **o["grad"]))
    if math.isfinite(half["recto"]):
        out["face_half"] = float(half["recto"])
    if math.isfinite(half["thick"]):
        out["width"] = float(half["thick"])
    if grad["ok"] and math.isfinite(grad["recto"]):
        out["face_grad"] = float(grad["recto"])
    if math.isfinite(out["face_half"]) and math.isfinite(out["face_grad"]):
        out["agree"] = abs(out["face_half"] - out["face_grad"])
        out["ok"] = True
    bl, _, _ = T.bands(t, prof, o["faces"])
    rect = [(lo if recto_sign > 0 else hi) for lo, hi in bl]
    own = [k for k in range(len(bl)) if math.isfinite(rect[k])]
    if own:
        k0 = min(own, key=lambda k: abs(rect[k] - x))
        other = [f for k, b in enumerate(bl) if k != k0 for f in b if math.isfinite(f)]
        out["second"] = float(min(abs(f - x) for f in other)) if other else float("inf")
    return out


def neighbor_residual(D, r, c, min_n=GATE["resid_min_neighbors"]):
    """|D[r, c] minus the mean of its finite 4-neighbors|, nan with fewer than min_n of them or no D[r, c]."""
    np = _np()
    H, W = D.shape
    if not np.isfinite(D[r, c]):
        return float("nan")
    vals = [D[rr, cc] for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
            if 0 <= rr < H and 0 <= cc < W and np.isfinite(D[rr, cc])]
    if len(vals) < min_n:
        return float("nan")
    return float(abs(D[r, c] - float(np.mean(vals))))


def flag(feat, opts=None):
    """(exact, failed): exact is True when every check in CHECKS holds; failed lists the checks that did not. feat
    holds agree, second, width, width_median, peak, edge, shift_kind ("local", "borrowed" or "matrix"), anchors and
    resid; a missing or nan value fails its check."""
    o = dict(GATE)
    o.update(opts or {})

    def fin(k):
        v = feat.get(k)
        return v is not None and isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))

    failed = []
    if not (fin("agree") and feat["agree"] <= o["face_agree"]):
        failed.append("agree")
    if not (fin("second") and feat["second"] >= o["second_min"]):
        failed.append("alone")
    kind = feat.get("shift_kind")
    if kind == "local":
        ok_reg = fin("peak") and feat["peak"] >= o["peak_min"] and not feat.get("edge", False)
    elif kind == "borrowed":
        ok_reg = fin("anchors") and feat["anchors"] >= o["borrow_min"]
    else:
        ok_reg = False
    if not ok_reg:
        failed.append("registered")
    if not (fin("resid") and feat["resid"] <= o["resid_max"]):
        failed.append("smooth")
    if not (fin("width") and fin("width_median") and feat["width_median"] > 0
            and feat["width"] <= o["width_ratio_max"] * feat["width_median"]):
        failed.append("single")
    return not failed, failed
