"""Letter-scale score: correlation of an ink map with the labels after a 48 um high-pass.

Ported from Chris Scheirer's `hp_score.py` and `score_crop.py` (ShribyrLabs/vesuvius-reports,
report 02; MIT License, reproduced at the end of this docstring). His point: pixel AUC and plain correlation cannot tell letters from ink
blobs, because a blob over a line of text scores well on both, and blurring a map raises
them. Removing a 48 um Gaussian blur from map and key first, then correlating what is left
(edges and strokes at letter scale), separates them: on his scale noise reads 0.01, blobs
0.04, a read where a person made out four letters 0.076, the best 9 um reads 0.11 to 0.14.
Run-to-run noise for one recipe was 0.005.

His key is the team's 2.4 um prediction; here it is the segment's human labels (ink 1,
non-ink 0) inside the supervision mask, so our numbers are on a different scale from his
and compare only with each other, on the same pixels. The null is his: the key rolled by
150, 300 and -300 px (at 9.362 um) along the rows; the largest |r| among them says how much
a misaligned key still scores. A blur raises this score too (his 2026-09-25 caveat), so
compare maps at the same blur.

Needs numpy and scipy.

    MIT License

    Copyright (c) 2026 Chris Scheirer / Shribyr Labs

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
"""

from .auc import _load, labels_on_map, DEFAULT_LEVEL
from .verify import VerifyError, _numpy

HIGH_PASS_UM = 48.0
NULL_SHIFTS_PX_AT_9362 = (150, 300, -300)


def _gaussian():
    try:
        from scipy.ndimage import gaussian_filter
    except ImportError as exc:
        raise VerifyError("scipy is required for kit hpscore") from exc
    return gaussian_filter


def high_pass(np, gf, img, m, sigma):
    """img minus its Gaussian mean over the pixels in m (normalised convolution)."""
    w = gf(m.astype(np.float64), sigma)
    return img - gf(img * m, sigma) / np.maximum(w, 1e-3)


def _r(np, a, b):
    if a.size < 3 or float(a.std()) == 0.0 or float(b.std()) == 0.0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _window(np, valid, sigma):
    """Rows y0:y1 and columns x0:x1 of the supervision mask's bounding box grown by the widest filter radius.

    Only mask pixels are scored, and each reads the map and the key no further than the radius of the 2 sigma core
    filter (scipy's default truncate of 4 sd), so every filter run on this window gives the scored pixels the same
    values as on the whole map. An empty mask gives the whole map."""
    H, W = valid.shape
    rows, cols = np.flatnonzero(valid.any(1)), np.flatnonzero(valid.any(0))
    if not rows.size:
        return 0, H, 0, W
    pad = max(int(4.0 * (2 * sigma) + 0.5), 0) + 1      # scipy's radius for sd 2 sigma, and a spare pixel
    return (max(0, int(rows[0]) - pad), min(H, int(rows[-1]) + 1 + pad),
            max(0, int(cols[0]) - pad), min(W, int(cols[-1]) + 1 + pad))


def _label_fields(np, gf, ink, supervised, sigma):
    """Prepare label-only filters for one call, on the window the labels need, without caching map coverage."""
    valid = supervised.astype(bool)
    if valid.ndim != 2 or ink.shape != valid.shape:
        raise VerifyError(f"ink {ink.shape} and supervision {valid.shape} must be one 2D shape")
    box = _window(np, valid, sigma)
    y0, y1, x0, x1 = box
    shape, valid, ink = valid.shape, valid[y0:y1, x0:x1], ink[y0:y1, x0:x1]
    key = np.where(valid, ink.astype(np.float64), 0.0)
    kh = high_pass(np, gf, key, valid, sigma)
    core = valid & (gf(valid.astype(np.float64), 2 * sigma) > 0.999)
    return key, kh, core, box, shape


def _score_prepared(np, gf, prediction, label_fields, voxel_um, sigma, inner):
    key, kh, core, (y0, y1, x0, x1), shape = label_fields
    if prediction.shape != shape:
        raise VerifyError(f"map {prediction.shape} and labels {shape} differ in shape")
    H, W = shape
    pred = prediction[y0:y1, x0:x1].astype(np.float64)
    covered = pred > 0
    m = core & covered
    if inner:
        if 2 * inner >= min(shape):
            raise VerifyError(f"inner {inner} leaves nothing of a {shape} map")
        ys, xs = np.arange(y0, y1), np.arange(x0, x1)
        m &= ((ys >= inner) & (ys < H - inner))[:, None] & ((xs >= inner) & (xs < W - inner))[None, :]
    ph = high_pass(np, gf, pred, covered, sigma)
    r = _r(np, ph[m], kh[m])
    nulls = []
    for s in NULL_SHIFTS_PX_AT_9362:
        s = int(round(s * 9.362 / voxel_um))
        # np.roll(a, s, 0) on the whole map puts row (y - s) mod H at row y; a source row outside the window holds
        # no labeled pixel
        src = (np.arange(y0, y1) - s) % H - y0
        inside = (src >= 0) & (src < y1 - y0)
        src = np.where(inside, src, 0)
        both = m & m[src] & inside[:, None]
        v = _r(np, ph[both], kh[src][both])
        if v is not None:
            nulls.append(abs(v))
    rnd = lambda v: None if v is None else round(v, 4)
    return {"hp_r": rnd(r), "raw_r": rnd(_r(np, pred[m], key[m])), "null_max_abs": rnd(max(nulls) if nulls else None),
            "px": int(m.sum()), "sigma_px": round(sigma, 3), "inner": inner}


def score_array(prediction, ink, supervised, voxel_um, inner=0):
    np = _numpy()
    gf = _gaussian()
    sigma = HIGH_PASS_UM / voxel_um
    fields = _label_fields(np, gf, ink, supervised, sigma)
    return _score_prepared(np, gf, prediction, fields, voxel_um, sigma, inner)


def score_files(prediction, labels, mask, voxel_um, control=None, level=DEFAULT_LEVEL, crop=None,
                surface_shape=None, inner=0):
    np = _numpy()
    pred = np.squeeze(_load(prediction))
    if pred.ndim != 2:
        raise VerifyError(f"{prediction}: expected a 2D map, got shape {pred.shape}")
    if surface_shape is None:
        if crop is not None:
            raise VerifyError("a cropped map needs the full surface shape (surface_shape)")
        surface_shape = pred.shape
    ink, supervised = labels_on_map(labels, mask, level, surface_shape, crop, pred.shape)
    gf = _gaussian()
    sigma = HIGH_PASS_UM / voxel_um
    fields = _label_fields(np, gf, ink, supervised, sigma)
    result = {"forward": _score_prepared(np, gf, pred, fields, voxel_um, sigma, inner),
              "voxel_um": voxel_um, "crop": crop}
    if control is not None:
        ctrl = np.squeeze(_load(control))
        if ctrl.shape != pred.shape:
            raise VerifyError(f"control shape {ctrl.shape} differs from the map's {pred.shape}")
        result["control"] = _score_prepared(np, gf, ctrl, fields, voxel_um, sigma, inner)
    return result


def format_result(result):
    def line(label, r):
        if r["hp_r"] is None:
            return f"{label}: no score ({r['px']} px with a full {2 * r['sigma_px']:.0f} px labelled neighbourhood)"
        return (f"{label}: letter-scale r {r['hp_r']:+.4f} (raw r {r['raw_r']:+.4f}, rolled-key null |r| <= "
                f"{r['null_max_abs']:.4f}) on {r['px']} px")

    rows = [line("map    ", result["forward"])]
    if "control" in result:
        rows.append(line("control", result["control"]))
    return "\n".join(rows)
