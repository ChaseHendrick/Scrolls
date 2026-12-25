"""Score surface predictions on labeled cubes: Dice as scanned and with two axes swapped, sheet merges and fragments,
two controls that no model is behind, and cluster-bootstrap intervals (`python3 -m kit cubescore`).

  kit cubescore score MANIFEST [--preset gate_eval] [--out OUT.json] [--overwrite] [--reference-threshold 0.2]
                      [--threshold 0.5] [--inclusive] [--match-volume-of SCORE.json] [--match-at-least T]
                      [--ties keep|rank] [--crop 0] [--dice-dilate 0] [--connectivity 26] [--min-sheet-vox 500]
                      [--merge-cover 0.3] [--fragment-cover 0.05] [--dilate 2]
                      [--ct-frac auto|reference|pred|label|F] [--cluster cube|superblock|field]
                      [--unmatched-masks] [--draws 10000] [--seed 0] [--numpy-only] [--json]
  kit cubescore compare A.json B.json [--a zyx] [--b zyx] [--metric dice] [--cluster cube|superblock|field]
                        [--draws 10000] [--seed 0] [--out OUT.json] [--overwrite] [--json]

Every number it writes is a measurement of model output against labels. `--preset gate_eval` uses the settings of
ShribyrLabs' gate_eval.py: crop 16, `dice_tol` against the label dilated once, each view's volume set by a reference
model's probabilities >= 0.2 on the crop (the manifest's "reference"), each prediction thresholded at
numpy.quantile(crop, 1 - volume) with foreground >=, the CT control per view at that view's volume, and 26-connected
merges of sheets of at least 500 voxels at cover 0.3.

Needs numpy. scipy (ndimage.label) is used when present and a pure-numpy union-find (kit.meshqa.union_min) when
not; both give the same component numbering (raster order of each component's first voxel). tifffile reads TIFF
cubes; zarr cubes go through kit.vc3d_io (zarr v2 and unsharded v3) and then the zarr package.

Definitions (exact; the merge, fragment and volume rules are ShribyrLabs' code, ported, see the credit at the end)
------------------------------------------------------------------------------------------------------------------

frames        Label, CT and every metric live in the cube's scan frame, axes (z, y, x). A view key names, in order,
              which scan axis became each axis of the array the model saw. Only two views are scored: "zyx" as
              scanned, and "yzx", z and y swapped (model input ct.transpose(1, 0, 2), gate_eval's swap). Any
              other key is refused, and "swapped" always means "yzx": a source asking for it on a cube without it
              is refused, never averaged over other views.
              A prediction is given in its view's frame and must have the label's shape permuted the same way, or
              the cube is refused; it is mapped back with the inverse permutation before anything else. Every metric
              below is unchanged by a permutation applied to both prediction and label (the crop, the 6-neighbor
              dilation and 26-connectivity are symmetric), so scoring in the scan frame equals gate_eval's scoring in
              the view frame.
crop          --crop c (default 0) removes c voxels from every face, after the prediction is mapped to the scan frame
              and after the label is dilated (gate_eval's [16:-16]). Every fraction, quantile, component, sheet size
              and metric is then taken inside the crop.
foreground    bool arrays, and entries marked "mask": true, are masks: nonzero is foreground. Other arrays are scaled
              by their dtype alone: uint8 by 255 and uint16 by 65535 (villa's stored maps), anything else used as
              stored; a manifest entry's "scale" overrides this. The scale never depends on a cube's own values, so a
              uint8 map holding only 0 and 1 means probabilities 0 and 1/255 unless marked as a mask. Foreground is
              value > threshold (default 0.5), or value >= threshold with --inclusive. An array of another type with
              values outside 0 to 1 and no "scale" is refused. NaN and infinite values are refused in every array.
unmatched     With a reference, every prediction is volume-matched, so a mask (already binary, such as the output of
masks         a tool that cuts merged sheets) is refused. --unmatched-masks scores each entry marked "mask": true
              as given instead: no threshold, no matched volume, its own foreground on the crop (record "matched":
              false). The reference still sets the volume of every probability map and of the CT control, and is still
              recorded per view, so a mask and the probability map it came from compare cube by cube. The
              flag changes nothing for a probability map; without it a mask beside a reference is refused.
probabilities A reference and every volume-matched prediction must be a probability map after scaling: values in
              [0, 1] (logits and unscaled maps are refused) and not only 0 and 1 (a thresholded map is refused).
reference     A cube's manifest "reference" maps each view to a reference model's probabilities in that view.
              Its share at value >= --reference-threshold (0.2), on the crop, is that view's target volume f: every
              probability prediction of the cube is volume-matched to f, and so is the CT control of that view. The
              record keeps the share and the reference array's sha256 per view; compare refuses arms matched to
              different reference arrays. It replaces --match-volume-of and needs no label.
matched       Each cube view is binarized to the volume f on the crop. --ties keep (default) is gate_eval's rule:
volume        foreground = value >= numpy.quantile(value, 1 - f) (numpy's linear method), every tie kept; on a float
              probability map this takes round(f N) voxels give or take one. A prediction whose ties make it keep
              more than 1 % (plus one voxel) over round(f N) is refused rather than scored (a uint8 map with many
              equal values can otherwise light the whole cube). --ties rank takes exactly round(f N) voxels, highest
              value first, the voxels tied at the last value chosen by numpy.random.default_rng(0) over their
              scan-frame raster order. The record keeps the requested and achieved fraction, the level and
              excess_voxels (and for rank tied_at_level and tie_broken); views where ties moved over 1 % of the
              foreground, such as the CT control on a uint8 CT, are listed in tie_warnings. --match-volume-of REF
              instead takes f from a kit cubescore file of this version with the same crop, not itself
              volume-matched, holding every cube with the same label sha256 and the same set of views;
              --match-at-least T also requires that REF thresholded every view at value >= T.
ignore        Optional label value (manifest "ignore_value", for example 2 in nnU-Net style labels) for voxels
              without a label: they are left out of Dice for both maps and belong to no sheet. Predicted pieces
              still connect through them.
sheets        Labeled sheets are the connected components (--connectivity, default 26) of label > 0, minus the
              ignore value, inside the crop; with manifest "label_instances": true each distinct positive label value
              is a sheet. Only sheets of at least --min-sheet-vox voxels (500) inside the crop count for merges and
              fragments.
pieces        Predicted pieces are the connected components of the binary prediction inside the crop (same
              connectivity); an entry marked "instances": true is an instance map whose distinct positive values are
              the pieces.
cover(s, p)   |sheet s & piece p| / |sheet s|.
merges        Sum over pieces p of k_p (k_p - 1) / 2, where k_p is the number of counted sheets with
              cover(s, p) >= 0.3 (--merge-cover). This is ShribyrLabs' merge_pairs: two separate sheets score 0,
              two sheets joined by a bridge 1, three fused sheets 3. A sheet pair that two different pieces each
              cover by 0.3 or more counts twice; `merge_pairs_distinct` counts every such pair once.
              Null, and left out of the mean, when the prediction is empty or fewer than two sheets count: there is
              nothing to join (gate_eval gives 0 there, which reads like a perfect score).
fragments     Sum over counted sheets s of max(m_s - 1, 0), where m_s is the number of pieces with
              cover(s, p) >= 0.05 (--fragment-cover): extra pieces of at least 5 % of a sheet (ShribyrLabs'
              fragments). `fragments_per_sheet` divides by the number of counted sheets.
              Null when the prediction is empty or no sheet counts.
dice          2 |P & L| / (|P| + |L|) over voxels that are not ignored; undefined (null) when both are empty and
              then left out of the means (gate_eval's max(..., 1) scores that case 0). An empty prediction of a cube
              that holds label scores 0 and is listed in empty_predictions; `score` refuses a cube whose label is empty
              inside the crop and a view whose prediction is empty in every cube.
dice_tol      With --dice-dilate k: 2 |P & D| / (|P| + |D|), D the label foreground dilated k times with the
              6-neighbor cross (outside the cube is background, scipy's binary_dilation default) on the whole cube
              and then cropped. k = 1 with --crop 16 is gate_eval's Dice. Absent when k is 0.

Controls (scored like a prediction, in the scan frame; neither depends on the model)

ct_threshold  One per view: the CT's top fraction f of the crop, selected as a matched volume (--ties, never
              refused), where f is that view's reference volume (--ct-frac reference; auto, the default, uses it when
              the manifest names references), that view's own prediction fraction (pred; auto without references),
              the label's (label) or a fixed F. Bright voxels are papyrus. With a reference, the yzx control is
              gate_eval's ct_echo. A view whose model is at or below its own view's control has learned nothing past
              brightness there. A CT with one value everywhere is refused.
dilated_label The label's foreground dilated --dilate times (default 2) with the 6-neighbor cross (every voxel
              within taxicab distance k), then cropped. It shows what thickness alone costs in merges. Its Dice is not
              a chance level; its merges are a floor.

`dice_tol` and the exact `dice` are different numbers: never read one against the other.

Aggregates
----------

Every metric is a ratio of per-cube sums (dice and dice_tol: Dice over cubes where it is defined; merges and
fragments: per cube; fragments_per_sheet: total fragments over total counted sheets). The point estimate uses every
cube. The interval is a cluster bootstrap: --draws resamples of the clusters with replacement from
numpy.random.default_rng(--seed), the 2.5 and 97.5 percentiles of the resampled ratio. --cluster cube (default)
makes each cube its own cluster; superblock groups cubes whose manifest "chunk" (a chunk key "cz.cy.cx" on a grid
you choose) has the same key // 2 and the same "stratum", for cubes cut close together; field uses
each cube's manifest "cluster" value. Sources: a view key; "swapped", which is "yzx" only (a cube without it is
refused); "control:dilated_label"; and "control:ct_threshold:VIEW" (VIEW a key or swapped).

`compare` pairs two score files cube by cube and reports the difference A minus B with its interval from the same
resampled clusters, plus the share of draws where the difference is at most 0. Only cubes where the metric
is defined on both sides are compared, and their number is given. It refuses unless both files are of
this version with equal METRIC_SETTINGS; hold the same cubes; and, per cube, the same label sha256, the same CT
sha256 when both have one, the same set of views and the same cluster. With a control source, the setting that
defines it (--dilate, --ct-frac) must also agree. A bare "control:ct_threshold" takes the other side's view, so
swapped is paired with the swapped control. A file can be compared with itself, for example a model against its
control (--a swapped --b control:ct_threshold), but not one source of it with the same source.

Manifest (paths relative to the manifest's folder; an array spec is a path, or {"path": P, "array": NAME} for a
zarr group, plus optional "scale", "mask" and "instances"; "chunk", "stratum" and "cluster" are optional):

  {"label_instances": false, "ignore_value": null,
   "cubes": [{"id": "cube_001", "label": "labels/cube_001.tif", "ct": "images/cube_001_0000.tif",
              "chunk": "0.0.0", "stratum": "scroll_a",
              "predictions": {"zyx": "pred/zyx/cube_001.npy", "yzx": "pred/yzx/cube_001.npy"}}]}

label_sha256 and ct_sha256 are sha256 over "<dtype.str>|<shape list>|" followed by the array's C-order bytes, as
loaded (so a TIFF and an .npy of the same array agree).

Credit: the merge and fragment rules and their thresholds are Chris Scheirer's (ShribyrLabs), from
https://github.com/ShribyrLabs/vesuvius-reports, 04-sheet-merge-cutting/scripts/winding_split.py (`_cover`,
`merge_pairs`, `fragments`) at commit 3f0a5d650cd616ad684ced8784f45b1aa7307080; the crop, dilated-label Dice, volume
matching, CT echo and views are from 03-m7-orientation-bias/scripts/gate_eval.py at commit
75a7cf4cfb3d0dd8253ce7dc5045f6175e9548c6, reimplemented here with instance labels, an ignore value, a distinct-pair
count and a rank tie-break added. Their license:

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

import hashlib
import json
import math
import sys
from itertools import combinations
from pathlib import Path

from . import _surfio

SCAN = "zyx"
SWAPPED = "yzx"                      # z and y swapped: the model saw ct.transpose(1, 0, 2); gate_eval's "zy" view
CONNECTIVITY = (6, 18, 26)
VIEWS = (SCAN, SWAPPED)              # the only two views scored: as scanned and z/y swapped
TIES = ("keep", "rank")
TIE_SEED = 0                         # fixes which tied voxels a matched volume takes (rank)
CLUSTERS = ("cube", "superblock", "field")
SUPERBLOCK = 2                       # chunk key // 2: a 2 x 2 x 2 superblock
TIE_WARN_SHARE = 0.01
MISS_REL = 0.01                      # a matched prediction may overshoot its volume by 1 % (plus one voxel), no more
PROB_EPS = 1e-6                      # a float probability map must lie in [0 - eps, 1 + eps]
CT_FRACS = ("auto", "reference", "pred", "label")
DEFAULTS = {"threshold": 0.5, "inclusive": False, "ties": "keep", "crop": 0, "dice_dilate": 0, "connectivity": 26,
            "min_sheet_vox": 500, "merge_cover": 0.3, "fragment_cover": 0.05, "dilate": 2, "ct_frac": "auto",
            "reference_threshold": 0.2, "cluster": "cube", "draws": 10000, "seed": 0,
            "unmatched_masks": False}
# The settings of ShribyrLabs' gate_eval.py (--preset gate_eval). Every cube must then name its reference.
GATE_EVAL = {"crop": 16, "dice_dilate": 1, "dilate": 2, "connectivity": 26, "min_sheet_vox": 500, "merge_cover": 0.3,
             "reference_threshold": 0.2, "ties": "keep", "ct_frac": "auto"}
PRESETS = {"gate_eval": GATE_EVAL}
# Settings that change what a metric means; two score files are comparable only when these agree.
METRIC_SETTINGS = ("connectivity", "min_sheet_vox", "merge_cover", "fragment_cover", "label_instances",
                   "ignore_value", "crop", "dice_dilate", "ties", "reference_threshold")
# The setting that defines each control; compared whenever a comparison uses that control.
CONTROL_SETTINGS = {"ct_threshold": "ct_frac", "dilated_label": "dilate"}
METRICS = ("dice", "dice_tol", "merges", "merge_pairs_distinct", "fragments", "fragments_per_sheet")
CONTROLS = ("ct_threshold", "dilated_label")
VERSION = 1


class CubeScoreError(ValueError):
    """An input or a setting that cannot be scored."""


class Instances:
    """Marks a prediction array as an instance map (distinct positive values are the pieces)."""

    def __init__(self, array):
        self.array = array


def _finite(np, a, what):
    """Refuse an array that holds NaN or an infinite value: every comparison with NaN is false, without an error."""
    a = np.asarray(a)
    if a.dtype.kind not in "biuf":
        raise CubeScoreError(f"the {what} holds {a.dtype}, not numbers")
    if a.dtype.kind == "f" and not np.isfinite(a).all():
        raise CubeScoreError(f"the {what} holds {int((~np.isfinite(a)).sum())} NaN or infinite values")
    return a


def _np():
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - the core kit is standard library only
        raise CubeScoreError("kit cubescore needs numpy") from exc
    return np


def _ndimage():
    try:
        from scipy import ndimage
    except ImportError:
        return None
    return ndimage


# ---------------------------------------------------------------- frames, crop and binarization

def orientation_perm(key):
    """Axis permutation of an orientation key: the model saw ct.transpose(perm)."""
    if not isinstance(key, str) or len(key) != 3 or sorted(key) != sorted(SCAN):
        raise CubeScoreError(f"orientation {key!r} is not a permutation of the letters z, y and x")
    return tuple(SCAN.index(c) for c in key)


def to_scan_frame(np, array, key, scan_shape):
    """Map an array in orientation `key`'s frame back to the scan frame, refusing a shape that does not fit."""
    perm = orientation_perm(key)
    a = np.asarray(array)
    want = tuple(int(scan_shape[i]) for i in perm)
    if a.ndim != 3 or tuple(a.shape) != want:
        raise CubeScoreError(f"prediction {key!r} has shape {tuple(a.shape)}; the label's shape {tuple(scan_shape)} "
                             f"in that orientation is {want}")
    return np.transpose(a, tuple(int(i) for i in np.argsort(perm)))


def from_scan_frame(np, array, key):
    """An array in the scan frame, as the model saw it in orientation `key`."""
    return np.transpose(np.asarray(array), orientation_perm(key))


def crop_border(array, c):
    """The array without `c` voxels on every face (gate_eval's [c:-c] on each axis); c = 0 returns it unchanged."""
    np = _np()
    a = np.asarray(array)
    c = int(c)
    if c < 0:
        raise CubeScoreError(f"the crop must be at least 0, not {c}")
    if c == 0:
        return a
    if a.ndim != 3 or min(a.shape) <= 2 * c:
        raise CubeScoreError(f"a crop of {c} voxels leaves nothing of a cube of shape {tuple(a.shape)}")
    return a[c:-c, c:-c, c:-c]


def array_sha256(array):
    """sha256 over '<dtype.str>|<shape list>|' and the C-order bytes: the identity of an array, not of its file."""
    np = _np()
    a = np.ascontiguousarray(np.asarray(array))
    h = hashlib.sha256(f"{a.dtype.str}|{list(a.shape)}|".encode())
    h.update(a.reshape(-1).view(np.uint8))
    return h.hexdigest()


def _scaled(np, a, scale=None):
    """(values, scale): the dtype alone sets the scale unless `scale` is given; never the cube's own values."""
    if scale is not None:
        s = float(scale)
        if not (s > 0 and math.isfinite(s)):
            raise CubeScoreError(f"a prediction scale must be positive, not {scale!r}")
        return a.astype(np.float64) / s, s
    if a.dtype == np.uint8:
        return a.astype(np.float32) / 255.0, 255.0
    if a.dtype == np.uint16:
        return a.astype(np.float32) / 65535.0, 65535.0
    return a, 1.0


def _matched(np, v, frac, ties=DEFAULTS["ties"], refuse_miss=False):
    """(map, record): the top fraction `frac` of `v` (see "matched volume" in the docstring).

    With `refuse_miss`, a "keep" selection that overshoots round(frac N) by more than MISS_REL of it plus one voxel
    (ties at the level) is refused instead of scored."""
    if ties not in TIES:
        raise CubeScoreError(f"--ties is one of {TIES}, not {ties!r}")
    v = np.asarray(v)
    if v.dtype.kind not in "iuf":
        v = v.astype(np.float32)
    if v.dtype.kind == "f" and v.size and not np.isfinite(v).all():
        raise CubeScoreError("a map with NaN or infinite values cannot be volume-matched")
    frac = float(frac)
    if not 0 <= frac <= 1:
        raise CubeScoreError(f"a volume fraction must lie in [0, 1], not {frac}")
    n = int(v.size)
    k = min(max(int(frac * n + 0.5), 0), n)
    info = {"frac": round(frac, 10), "ties": ties}
    if ties == "keep":
        if frac <= 0:
            m, level = np.zeros(v.shape, bool), None
        elif frac >= 1:
            m, level = np.ones(v.shape, bool), None
        else:
            level = float(np.quantile(v, 1.0 - frac))
            m = np.asarray(v >= level)
        info["level"] = level
    else:
        flat = v.reshape(-1)
        out = np.zeros(n, bool)
        level, tied, broken = None, 0, 0
        if k > 0:
            t = np.partition(flat, n - k)[n - k]
            above = flat > t
            out |= above
            idx = np.flatnonzero(flat == t)
            need = k - int(above.sum())
            tied = int(idx.size)
            if need < tied:
                idx = idx[np.sort(np.random.default_rng(TIE_SEED).choice(tied, need, replace=False))]
                broken = need
            out[idx] = True
            level = float(t)
        m = out.reshape(v.shape)
        info.update(level=level, tied_at_level=tied, tie_broken=broken)
    got = int(m.sum())
    info["frac_achieved"] = round(got / n, 10) if n else 0.0
    info["excess_voxels"] = got - k
    if refuse_miss and got - k > MISS_REL * k + 1:
        raise CubeScoreError(f"volume matching kept {got} voxels for a target of {k} ({got - k} tied at level "
                             f"{info.get('level')}): the map has too many equal values for numpy.quantile's rule; "
                             "pass a float probability map, or --ties rank")
    return m, info


def _check_probabilities(np, v, what="prediction"):
    """Refuse a map that is not a probability map: values outside [0, 1] (logits, unscaled) or only 0 and 1."""
    if v.size == 0:
        return
    lo, hi = float(np.min(v)), float(np.max(v))
    if lo < -PROB_EPS or hi > 1 + PROB_EPS:
        raise CubeScoreError(f"the {what} holds values in [{lo:g}, {hi:g}], not probabilities in [0, 1]; give its "
                             "\"scale\" in the manifest or store probabilities")
    if bool(((v == 0) | (v == 1)).all()):
        raise CubeScoreError(f"the {what} holds only 0 and 1: a binary map, not probabilities; volume matching and "
                             "the reference threshold need the model's probabilities (mark a true mask \"mask\": true)")


def binarize_info(pred, threshold=DEFAULTS["threshold"], frac=None, scale=None, inclusive=False,
                  ties=DEFAULTS["ties"], mask=False, require_prob=False, refuse_miss=False, what="prediction"):
    """(foreground, record): value > threshold (>= with `inclusive`), or the matched top `frac` of the array.

    With `require_prob` (every volume-matched map and every reference), the scaled values must be probabilities."""
    np = _np()
    a = _finite(np, pred, what)
    if mask and scale is not None:
        raise CubeScoreError("a prediction is either a mask or has a scale, not both")
    if mask or (a.dtype == bool and scale is None):
        if frac is not None or require_prob:
            raise CubeScoreError(f"the {what} is binary; a matched volume or a reference needs a probability map")
        return np.asarray(a != 0), {"binary": True}
    v, s = _scaled(np, a, scale)
    if require_prob or frac is not None:
        _check_probabilities(np, v, what)
    if frac is None:
        if scale is None and v.size and (float(np.min(v)) < -PROB_EPS or float(np.max(v)) > 1 + PROB_EPS):
            # the threshold is on 0 to 1: a 0 to 255 map stored as float or int32 would be nearly all foreground
            raise CubeScoreError(f"the {what} is a {a.dtype} map with values in [{float(np.min(v)):g}, "
                                 f"{float(np.max(v)):g}]; the threshold is on 0 to 1, so give its \"scale\"")
        fg = v >= threshold if inclusive else v > threshold
        return np.asarray(fg), {"threshold": threshold, "inclusive": bool(inclusive), "scale": s}
    m, info = _matched(np, v, frac, ties, refuse_miss)
    info["scale"] = s
    return m, info


def binarize(pred, threshold=DEFAULTS["threshold"], frac=None, scale=None, inclusive=False, ties=DEFAULTS["ties"],
             mask=False):
    """Foreground of a prediction: value > threshold (>= with `inclusive`), or its matched top `frac`."""
    return binarize_info(pred, threshold, frac, scale, inclusive, ties, mask)[0]


# ---------------------------------------------------------------- connected components

def _offsets(connectivity):
    """Forward half of the neighborhood: each undirected neighbor pair appears once."""
    out = []
    for dz in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                d = (dz, dy, dx)
                n = abs(dz) + abs(dy) + abs(dx)
                if n == 0 or (connectivity == 6 and n > 1) or (connectivity == 18 and n > 2):
                    continue
                if next(c for c in d if c != 0) > 0:
                    out.append(d)
    return out


def _structure(np, connectivity):
    s = np.zeros((3, 3, 3), bool)
    s[1, 1, 1] = True
    for d in _offsets(connectivity):
        s[tuple(1 + c for c in d)] = True
        s[tuple(1 - c for c in d)] = True
    return s


def _pairs(np, mask, d):
    """Flat indices (p, p + d) of every in-bounds pair of foreground voxels one offset d apart."""
    src, starts = [], []
    for n, c in zip(mask.shape, d):
        src.append(slice(0, n - c) if c > 0 else slice(-c, n))
        starts.append(0 if c >= 0 else -c)
    dst = tuple(slice(c, n) if c > 0 else slice(0, n + c) for n, c in zip(mask.shape, d))
    both = mask[tuple(src)] & mask[dst]
    z, y, x = np.nonzero(both)
    Z, Y, X = mask.shape
    p = ((z + starts[0]) * Y + (y + starts[1])) * X + (x + starts[2])
    return p, p + (d[0] * Y + d[1]) * X + d[2]


def label_components(mask, connectivity=26, use_scipy=None):
    """(labels, n): connected components numbered 1..n in raster order of their first voxel, 0 background.

    use_scipy None uses scipy when it is installed; False forces the pure-numpy union-find; True requires scipy.
    """
    np = _np()
    m = np.asarray(mask, bool)
    if m.ndim != 3:
        raise CubeScoreError(f"expected a 3D mask, got shape {m.shape}")
    if connectivity not in CONNECTIVITY:
        raise CubeScoreError(f"connectivity must be one of {CONNECTIVITY}, not {connectivity}")
    nd = _ndimage() if use_scipy is not False else None
    if use_scipy is True and nd is None:
        raise CubeScoreError("scipy is not installed")
    if nd is not None:
        lab, n = nd.label(m, structure=_structure(np, connectivity))
        return lab.astype(np.int32), int(n)
    return _components_numpy(np, m, connectivity)


def _components_numpy(np, m, connectivity):
    """Pure-numpy components: runs of foreground along x are the nodes of a union-find (kit.meshqa.union_min).

    Two runs on neighboring rows touch exactly when one run's first voxel touches the other run (for each row
    offset the allowed x steps are {0} or {-1, 0, 1}), so only pairs with a run start at either end are joined. That
    keeps connectivity and cuts the edges to a few per run, which makes a 224^3 cube take seconds."""
    from .meshqa import union_min
    Z, Y, X = m.shape
    lab = np.zeros(m.shape, np.int32)
    if not m.any():
        return lab, 0
    start = m.copy()
    start[:, :, 1:] &= ~m[:, :, :-1]
    run = np.cumsum(start.ravel(), dtype=np.int64).reshape(m.shape) - 1    # run index of every foreground voxel
    n_runs = int(run[-1, -1, -1]) + 1
    eu, ev = [], []
    for d in _offsets(connectivity):
        if d[0] == 0 and d[1] == 0:
            continue                             # x neighbors lie in one run
        src = tuple(slice(0, n - c) if c > 0 else slice(-c, n) for n, c in zip(m.shape, d))
        dst = tuple(slice(c, n) if c > 0 else slice(0, n + c) for n, c in zip(m.shape, d))
        both = m[src] & m[dst] & (start[src] | start[dst])
        eu.append(run[src][both])
        ev.append(run[dst][both])
    root = union_min(np, n_runs, np.concatenate(eu), np.concatenate(ev))
    _, comp = np.unique(root, return_inverse=True)
    lab[m] = (comp.astype(np.int32) + 1)[run[m]]
    return lab, int(comp.max()) + 1


def relabel(instances):
    """(ids, n): an instance map's distinct positive values renumbered 1..n in increasing order, 0 elsewhere."""
    np = _np()
    a = np.asarray(instances)
    if a.ndim != 3:
        raise CubeScoreError(f"expected a 3D instance map, got shape {a.shape}")
    if a.dtype.kind not in "iub":
        raise CubeScoreError(f"an instance map must hold integers, not {a.dtype}")
    a = a.astype(np.int64)
    pos = a > 0
    out = np.zeros(a.shape, np.int32)
    if not pos.any():
        return out, 0
    vals, inv = np.unique(a[pos], return_inverse=True)
    out[pos] = inv.astype(np.int32) + 1
    return out, int(vals.size)


def dilate(mask, k):
    """Binary dilation by k steps of the 6-neighbor cross (taxicab radius k); outside the cube is background.

    This is scipy.ndimage.binary_dilation(mask, iterations=k) with its default structure, as gate_eval calls it."""
    np = _np()
    m = np.asarray(mask, bool).copy()
    for _ in range(int(k)):
        n = m.copy()
        n[1:] |= m[:-1]
        n[:-1] |= m[1:]
        n[:, 1:] |= m[:, :-1]
        n[:, :-1] |= m[:, 1:]
        n[:, :, 1:] |= m[:, :, :-1]
        n[:, :, :-1] |= m[:, :, 1:]
        m = n
    return m


# ---------------------------------------------------------------- one cube

def label_sheets(label, connectivity=26, instances=False, ignore_value=None, use_scipy=None):
    """(sheet ids, n, labeled foreground): the labeled sheets of a label cube (see `sheets` in the docstring)."""
    np = _np()
    lab = np.asarray(label)
    if lab.ndim != 3:
        raise CubeScoreError(f"expected a 3D label cube, got shape {lab.shape}")
    fg = lab > 0
    if ignore_value is not None:
        fg &= lab != ignore_value
    if instances:
        ids, n = relabel(np.where(fg, lab, 0).astype(np.int64))
    else:
        ids, n = label_components(fg, connectivity, use_scipy)
    return ids, n, fg


def piece_table(pieces, n_pieces, sheets, n_sheets):
    """(sheet id, piece id, overlap voxels) for every pair that overlaps, and each sheet's size."""
    np = _np()
    on = sheets > 0
    s = sheets[on].astype(np.int64)
    p = pieces[on].astype(np.int64)
    u, cnt = np.unique(s * (n_pieces + 1) + p, return_counts=True)
    sizes = np.bincount(sheets.ravel().astype(np.int64), minlength=n_sheets + 1)
    return u // (n_pieces + 1), u % (n_pieces + 1), cnt, sizes


def merges_and_fragments(pieces, n_pieces, sheets, n_sheets, min_sheet_vox=DEFAULTS["min_sheet_vox"],
                         merge_cover=DEFAULTS["merge_cover"], fragment_cover=DEFAULTS["fragment_cover"]):
    """The merge and fragment counts of the docstring for one cube; None where there is nothing to count."""
    np = _np()
    si, pi, cnt, sizes = piece_table(pieces, n_pieces, sheets, n_sheets)
    counted = sizes >= min_sheet_vox
    counted[0] = False
    n_counted = int(counted.sum())
    joins = n_pieces > 0 and n_counted >= 2      # with no piece, or no two sheets, 0 would read like a perfect score
    splits = n_pieces > 0 and n_counted >= 1
    ok = (pi > 0) & counted[si] & (cnt >= merge_cover * sizes[si])
    owner = np.bincount(pi[ok], minlength=n_pieces + 1)
    merges = int((owner * (owner - 1) // 2).sum())
    pairs = set()
    for p in np.flatnonzero(owner >= 2):
        pairs.update(combinations(sorted(int(s) for s in si[ok & (pi == p)]), 2))
    ok5 = (pi > 0) & counted[si] & (cnt >= fragment_cover * sizes[si])
    pieces_per_sheet = np.bincount(si[ok5], minlength=n_sheets + 1)
    fragments = int(np.clip(pieces_per_sheet[1:] - 1, 0, None).sum())
    return {"merges": merges if joins else None, "merge_pairs_distinct": len(pairs) if joins else None,
            "fragments": fragments if splits else None, "n_sheets": n_counted,
            "fragments_per_sheet": round(fragments / n_counted, 6) if splits else None}


def dice(pred_fg, label_fg, valid=None):
    """2 |P & L| / (|P| + |L|) inside `valid`; None when both are empty."""
    np = _np()
    p = np.asarray(pred_fg, bool)
    l = np.asarray(label_fg, bool)
    if valid is not None:
        p = p & valid
        l = l & valid
    den = int(p.sum()) + int(l.sum())
    return round(2.0 * int((p & l).sum()) / den, 6) if den else None


def score_map(pred, sheets, n_sheets, label_fg, valid=None, connectivity=26, min_sheet_vox=500, merge_cover=0.3,
              fragment_cover=0.05, use_scipy=None, tol_fg=None):
    """Every metric for one prediction in the scan frame: a bool map, or `Instances` of an instance map.

    tol_fg, when given, is the dilated label of dice_tol, already cropped like everything else."""
    np = _np()
    if isinstance(pred, Instances):
        pieces, n_pieces = relabel(pred.array)
        fg = pieces > 0
    else:
        fg = np.asarray(pred, bool)
        pieces, n_pieces = label_components(fg, connectivity, use_scipy)
    if fg.shape != sheets.shape:
        raise CubeScoreError(f"prediction shape {fg.shape} differs from the label's {sheets.shape}")
    rec = {"dice": dice(fg, label_fg, valid)}
    if tol_fg is not None:
        rec["dice_tol"] = dice(fg, tol_fg, valid)
    rec.update(merges_and_fragments(pieces, n_pieces, sheets, n_sheets, min_sheet_vox, merge_cover, fragment_cover))
    rec.update(n_pieces=n_pieces, fg_voxels=int(fg.sum()), n_voxels=int(fg.size), fg_frac=round(float(fg.mean()), 8))
    return rec


def ct_threshold(ct, frac, ties=DEFAULTS["ties"]):
    """(map, record): the CT's top fraction `frac`, selected as a matched volume; frac <= 0 gives an empty map."""
    np = _np()
    v = np.asarray(ct)
    if v.ndim != 3:
        raise CubeScoreError(f"expected a 3D CT cube, got shape {v.shape}")
    if v.size and v.min() == v.max():
        raise CubeScoreError(f"the CT holds one value ({v.flat[0]}) everywhere: no control can be made from it")
    return _matched(np, v, max(0.0, min(1.0, float(frac))), ties)


def check_views(keys, cube_id=None, what="predictions"):
    """Refuse any view other than as scanned (zyx) and swapped (yzx, the (1, 0, 2) permutation)."""
    for k in keys:
        orientation_perm(k)
        if k not in VIEWS:
            raise CubeScoreError(f"cube {cube_id}: {what} view {k!r} is not scored; the views are {VIEWS[0]!r} (as "
                                 f"scanned) and {VIEWS[1]!r} (swapped, ct.transpose(1, 0, 2)) only")


def reference_fraction(ref, key, scan_shape, crop=0, threshold=DEFAULTS["reference_threshold"], scale=None,
                       cube_id=None):
    """(fraction, record): the share of the cropped reference (probabilities in view `key`) at value >= T."""
    np = _np()
    raw = crop_border(to_scan_frame(np, ref, key, scan_shape), crop)
    fg, how = binarize_info(raw, threshold, None, scale, True, require_prob=True,
                            what=f"reference of cube {cube_id} view {key}")
    n = int(fg.size)
    got = int(fg.sum())
    return (got / n if n else 0.0), {"threshold": float(threshold), "inclusive": True, "scale": how.get("scale"),
                                     "fg_voxels": got, "n_voxels": n, "frac": round(got / n, 10) if n else 0.0,
                                     "sha256": array_sha256(ref)}


def score_cube(label, predictions, ct=None, cube_id=None, threshold=DEFAULTS["threshold"], fracs=None, scales=None,
               connectivity=DEFAULTS["connectivity"], min_sheet_vox=DEFAULTS["min_sheet_vox"],
               merge_cover=DEFAULTS["merge_cover"], fragment_cover=DEFAULTS["fragment_cover"],
               dilate_k=DEFAULTS["dilate"], ct_frac=DEFAULTS["ct_frac"], label_instances=False, ignore_value=None,
               use_scipy=None, crop=DEFAULTS["crop"], dice_dilate=DEFAULTS["dice_dilate"],
               inclusive=DEFAULTS["inclusive"], ties=DEFAULTS["ties"], masks=(), references=None,
               reference_threshold=DEFAULTS["reference_threshold"], reference_scales=None,
               unmatched_masks=DEFAULTS["unmatched_masks"]):
    """Score one cube: `predictions` maps view keys ("zyx", "yzx") to arrays in their own frame (an `Instances`
    wrapper for an instance map); `fracs` optionally maps keys to matched volume fractions, `scales` to scales, and
    `masks` names the keys whose arrays are masks. `references` maps the same keys to the reference model's
    probabilities in that view: its share at >= `reference_threshold` on the crop sets that view's matched
    volume, and the CT control's. With `unmatched_masks` the keys in `masks` are scored as given (no matched volume)
    even when a reference or fractions are given. Returns a JSON-ready record."""
    np = _np()
    lab = np.asarray(label)
    if lab.ndim != 3:
        raise CubeScoreError(f"cube {cube_id}: expected a 3D label, got shape {lab.shape}")
    if not lab.size:
        raise CubeScoreError(f"cube {cube_id}: the label is empty, shape {lab.shape}")
    _finite(np, lab, f"label of cube {cube_id}")
    if not predictions:
        raise CubeScoreError(f"cube {cube_id}: no predictions")
    check_views(predictions, cube_id)
    if ct is not None and tuple(np.shape(ct)) != tuple(lab.shape):
        raise CubeScoreError(f"cube {cube_id}: CT shape {tuple(np.shape(ct))} differs from the label's {lab.shape}")
    if ct is not None:
        _finite(np, ct, f"CT of cube {cube_id}")
    if ties not in TIES:
        raise CubeScoreError(f"--ties is one of {TIES}, not {ties!r}")
    if int(dice_dilate) < 0 or int(dilate_k or 0) < 0:
        raise CubeScoreError("dilation radii must be at least 0")
    if ct_frac == "auto":
        ct_frac = "reference" if references else "pred"
    elif ct_frac == "reference":
        if not references:
            raise CubeScoreError(f"cube {cube_id}: --ct-frac reference needs the cube's reference maps")
    elif not (ct_frac in ("pred", "label") or isinstance(ct_frac, (int, float))):
        raise CubeScoreError(f"--ct-frac is one of {CT_FRACS} or a fraction, not {ct_frac!r}")
    c = int(crop)
    lab_c = crop_border(lab, c)
    fracs, scales, masks = dict(fracs or {}), scales or {}, set(masks or ())
    ref_rec = {}
    if references:
        check_views(references, cube_id, "reference")
        if sorted(references) != sorted(predictions):
            raise CubeScoreError(f"cube {cube_id}: the reference holds views {sorted(references)}, the predictions "
                                 f"{sorted(predictions)}")
        if fracs:
            raise CubeScoreError(f"cube {cube_id}: give a reference or matched fractions, not both")
        for key, ref in references.items():
            f, r = reference_fraction(ref, key, lab.shape, c, reference_threshold, (reference_scales or {}).get(key),
                                      cube_id)
            fracs[key] = f
            ref_rec[key] = r
    fg_full = lab > 0
    if ignore_value is not None:
        fg_full &= lab != ignore_value
    sheets, n_sheets, label_fg = label_sheets(lab_c, connectivity, label_instances, ignore_value, use_scipy)
    valid = None if ignore_value is None else lab_c != ignore_value
    # gate_eval: the label is dilated on the whole cube, then cropped like every other array
    tol = crop_border(dilate(fg_full, dice_dilate), c) if int(dice_dilate) > 0 else None
    kw = dict(connectivity=connectivity, min_sheet_vox=min_sheet_vox, merge_cover=merge_cover,
              fragment_cover=fragment_cover, use_scipy=use_scipy, tol_fg=tol)
    rec = {"cube": cube_id, "shape": [int(s) for s in lab.shape], "crop": c,
           "scored_shape": [int(s) for s in lab_c.shape], "label_sha256": array_sha256(lab),
           "label_sheets": n_sheets, "label_fg_frac": round(float(label_fg.mean()), 8),
           "orientations": {}, "controls": {}}
    if ref_rec:
        rec["reference"] = ref_rec
    if ct is not None:
        rec["ct_sha256"] = array_sha256(ct)
    for key in sorted(predictions, key=lambda k: (k != SCAN, k)):
        pred = predictions[key]
        if isinstance(pred, Instances):
            m = Instances(crop_border(to_scan_frame(np, pred.array, key, lab.shape), c))
            how = {"instances": True}
        else:
            # the crop comes before binarizing: thresholds and quantiles see only the scored voxels
            raw = crop_border(to_scan_frame(np, pred, key, lab.shape), c)
            as_given = key in masks and unmatched_masks
            frac = None if as_given else fracs.get(key)
            if key in masks and frac is not None:
                raise CubeScoreError(f"cube {cube_id} {key}: a mask cannot be volume-matched to the reference; "
                                     "score it as given with --unmatched-masks, or give the probability map")
            m, how = binarize_info(raw, threshold, frac, scales.get(key), inclusive, ties, key in masks,
                                   refuse_miss=frac is not None,
                                   what=f"prediction of cube {cube_id} view {key}")
            if as_given:
                how["matched"] = False
        r = score_map(m, sheets, n_sheets, label_fg, valid, **kw)
        r.update(how)
        rec["orientations"][key] = r
    if ct is not None:
        ct_c = crop_border(np.asarray(ct), c)
        rec["controls"]["ct_threshold"] = {}
        done = {}
        for key, o in rec["orientations"].items():
            # one control per view, at that view's own volume
            if ct_frac == "reference":
                f, source = fracs[key], "reference"
            elif ct_frac == "pred":
                f, source = o["fg_voxels"] / o["n_voxels"], "pred"
            elif ct_frac == "label":
                f, source = float(label_fg.sum()) / label_fg.size, "label"
            else:
                f, source = float(ct_frac), "fixed"
            if f not in done:
                ctm, info = ct_threshold(ct_c, f, ties)
                r = score_map(ctm, sheets, n_sheets, label_fg, valid, **kw)
                r.update(info)
                done[f] = r
            r = dict(done[f])
            r.update(frac_source=source, view=key)
            rec["controls"]["ct_threshold"][key] = r
    if dilate_k and dilate_k > 0:
        r = score_map(crop_border(dilate(fg_full, dilate_k), c), sheets, n_sheets, label_fg, valid, **kw)
        r.update(k=int(dilate_k))
        rec["controls"]["dilated_label"] = r
    return rec


# ---------------------------------------------------------------- sources and clusters

def _view(text):
    if text == "swapped":
        return SWAPPED
    check_views([text], what="source")
    return text


def parse_source(source):
    """(kind, control name, view): kind "view" or "control"; view None for the dilated label or a bare CT control."""
    if not isinstance(source, str):
        raise CubeScoreError(f"a source is a text, not {source!r}")
    if source.startswith("control:"):
        name, _, view = source[len("control:"):].partition(":")
        if name not in CONTROLS:
            raise CubeScoreError(f"unknown control {name!r}; one of {CONTROLS}")
        if name == "dilated_label":
            if view:
                raise CubeScoreError("control:dilated_label has no view")
            return "control", name, None
        return "control", name, _view(view) if view else None
    return "view", None, _view(source)


def _source_row(rec, source):
    """The record a source draws on for one cube, or None."""
    kind, name, view = parse_source(source)
    if kind == "view":
        return rec["orientations"].get(view)
    ctl = rec["controls"].get(name)
    if name == "ct_threshold":
        if view is None:
            raise CubeScoreError("control:ct_threshold needs a view: control:ct_threshold:zyx, :yzx or :swapped")
        return (ctl or {}).get(view)
    return ctl


def _num_den(r, metric):
    if metric not in METRICS:
        raise CubeScoreError(f"unknown metric {metric!r}; one of {METRICS}")
    if metric == "fragments_per_sheet":
        return (0.0, 0.0) if r["fragments"] is None else (float(r["fragments"]), float(r["n_sheets"]))
    if metric not in r:
        raise CubeScoreError(f"no {metric!r} in the score file: score it with --dice-dilate K")
    v = r[metric]
    return (0.0, 0.0) if v is None else (float(v), 1.0)


def per_cube(records, source, metric):
    """(numerators, denominators) per cube: the metric is sum(num) / sum(den) over any set of cubes."""
    np = _np()
    num, den = [], []
    for rec in records:
        r = _source_row(rec, source)
        if r is None:
            hint = " (swapped means z and y swapped, 'yzx', only)" if "swapped" in source else ""
            raise CubeScoreError(f"cube {rec.get('cube')} has no {source!r}{hint}")
        a, b = _num_den(r, metric)
        num.append(a)
        den.append(b)
    return np.array(num, np.float64), np.array(den, np.float64)


def superblock(chunk, stratum=None, factor=SUPERBLOCK):
    """The superblock of a chunk key "cz.cy.cx" (each part // factor), prefixed by its stratum when given."""
    if isinstance(chunk, str):
        parts = chunk.split(".")
    elif isinstance(chunk, (list, tuple)):
        parts = list(chunk)
    else:
        raise CubeScoreError(f"a chunk key is 'cz.cy.cx', not {chunk!r}")
    try:
        ints = [int(p) for p in parts]
    except (TypeError, ValueError) as exc:
        raise CubeScoreError(f"a chunk key is 'cz.cy.cx' with whole numbers, not {chunk!r}") from exc
    if len(ints) != 3 or min(ints) < 0 or any(str(i) != str(p).strip() for i, p in zip(ints, parts)
                                               if isinstance(p, str)):
        raise CubeScoreError(f"a chunk key is 'cz.cy.cx' with three whole numbers, not {chunk!r}")
    key = ".".join(str(i // factor) for i in ints)
    return f"{stratum}:{key}" if stratum else key


def cluster_labels(records, mode=DEFAULTS["cluster"]):
    """The bootstrap cluster of every record: its cube, its superblock, or its manifest "cluster" value."""
    if mode not in CLUSTERS:
        raise CubeScoreError(f"--cluster is one of {CLUSTERS}, not {mode!r}")
    out = []
    for r in records:
        if mode == "cube":
            out.append(str(r["cube"]))
        elif mode == "field":
            if r.get("cluster") is None:
                raise CubeScoreError(f"cube {r.get('cube')} has no manifest 'cluster'")
            out.append(json.dumps(r["cluster"], sort_keys=True))
        else:
            if r.get("chunk") is None:
                raise CubeScoreError(f"cube {r.get('cube')} has no manifest 'chunk' (cz.cy.cx) for --cluster "
                                     "superblock")
            out.append(superblock(r["chunk"], r.get("stratum")))
    return out


def _groups(np, labels):
    """Cluster index of every record, numbered in order of first appearance."""
    index = {}
    return np.array([index.setdefault(lab, len(index)) for lab in labels], np.int64)


def _weights(np, groups, draws, seed):
    """Bootstrap weight of every record in every draw: how often its cluster was drawn. With one cube per cluster
    this is the plain cube bootstrap, draw for draw."""
    if draws < 100:
        raise CubeScoreError("use at least 100 bootstrap draws")
    if seed < 0:
        raise CubeScoreError("the seed must be at least 0")
    g = np.asarray(groups, np.int64)
    k = int(g.max()) + 1 if g.size else 0
    if k < 2:
        raise CubeScoreError("a cluster bootstrap needs at least 2 clusters")
    rng = np.random.default_rng(seed)
    counts = np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(draws)])
    return counts[:, g].astype(np.float64)


def _ratio(np, w, num, den):
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(w @ den > 0, (w @ num) / (w @ den), np.nan)


def _interval(np, stats):
    ok = stats[~np.isnan(stats)]
    if ok.size == 0:
        return None, 0
    lo, hi = np.percentile(ok, [2.5, 97.5])
    return [round(float(lo), 6), round(float(hi), 6)], int(ok.size)


def sources_of(records):
    """View keys every cube has, "swapped" when every cube has yzx, and the controls every cube has."""
    keys = set(records[0]["orientations"]) if records else set()
    for r in records[1:]:
        keys &= set(r["orientations"])
    order = lambda k: (k != SCAN, k)  # noqa: E731
    out = sorted(keys, key=order)
    if records and all(SWAPPED in r["orientations"] for r in records):
        out.append("swapped")
    if records and all("ct_threshold" in r["controls"] for r in records):
        ct = set(records[0]["controls"]["ct_threshold"])
        for r in records[1:]:
            ct &= set(r["controls"]["ct_threshold"])
        out.extend(f"control:ct_threshold:{k}" for k in sorted(ct, key=order))
    if records and all("dilated_label" in r["controls"] for r in records):
        out.append("control:dilated_label")
    return out


def _metrics_of(records):
    """Every metric, without dice_tol when the cubes were scored without --dice-dilate."""
    first = next(iter(records[0]["orientations"].values()), {}) if records else {}
    return tuple(m for m in METRICS if m != "dice_tol" or "dice_tol" in first)


def aggregate(records, draws=DEFAULTS["draws"], seed=DEFAULTS["seed"], metrics=None, cluster=DEFAULTS["cluster"]):
    """Point estimate and cluster-bootstrap 95 % interval of every metric for every source."""
    np = _np()
    groups = _groups(np, cluster_labels(records, cluster))
    w = _weights(np, groups, draws, seed)
    out = {}
    for source in sources_of(records):
        out[source] = {}
        for metric in metrics or _metrics_of(records):
            num, den = per_cube(records, source, metric)
            point = float(num.sum() / den.sum()) if den.sum() > 0 else None
            ci, used = _interval(np, _ratio(np, w, num, den))
            out[source][metric] = {"point": None if point is None else round(point, 6), "ci95": ci,
                                   "n_cubes": int((den > 0).sum()), "draws_used": used}
    return {"draws": draws, "seed": seed, "cluster": cluster, "n_clusters": int(groups.max()) + 1,
            "n_cubes": len(records), "sources": out}


def pair_sources(source_a, source_b):
    """Give a bare control:ct_threshold the other side's view, so a view is always paired with its own control."""
    bare = "control:ct_threshold"
    if source_a == bare and source_b == bare:
        raise CubeScoreError("name the view of at least one control:ct_threshold (for example :swapped)")
    out = []
    for this, other in ((source_a, source_b), (source_b, source_a)):
        if this == bare:
            view = parse_source(other)[2]
            if view is None:
                raise CubeScoreError(f"control:ct_threshold has no view to take from {other!r}; name one")
            this = f"{bare}:{view}"
        parse_source(this)
        out.append(this)
    return out[0], out[1]


def paired(records_a, records_b, metric="dice", source_a=SCAN, source_b=SCAN, draws=DEFAULTS["draws"],
           seed=DEFAULTS["seed"], cluster=DEFAULTS["cluster"]):
    """Difference A minus B of one metric on the same cubes, with its cluster-bootstrap interval."""
    np = _np()
    source_a, source_b = pair_sources(source_a, source_b)
    ids_a = [r["cube"] for r in records_a]
    ids_b = [r["cube"] for r in records_b]
    if len(set(ids_a)) != len(ids_a) or len(set(ids_b)) != len(ids_b):
        raise CubeScoreError("cube ids repeat inside a score file")
    if set(ids_a) != set(ids_b):
        only_a, only_b = sorted(set(ids_a) - set(ids_b)), sorted(set(ids_b) - set(ids_a))
        raise CubeScoreError(f"the two arms were scored on different cubes (only in A: {only_a[:5]}, "
                             f"only in B: {only_b[:5]})")
    by_b = {r["cube"]: r for r in records_b}
    records_b = [by_b[i] for i in ids_a]
    n_ct = n_ref = 0
    for ra, rb in zip(records_a, records_b):
        cid = ra["cube"]
        va, vb = sorted(ra["orientations"]), sorted(rb["orientations"])
        if va != vb:
            raise CubeScoreError(f"cube {cid}: arm A was scored in views {va}, arm B in {vb}; score both arms in "
                                 "the same views")
        la, lb = ra.get("label_sha256"), rb.get("label_sha256")
        if la is None or lb is None:
            raise CubeScoreError(f"cube {cid}: a record has no label_sha256; score it again with this version")
        if la != lb:
            raise CubeScoreError(f"cube {cid}: the two arms were scored against different label arrays")
        ca, cb = ra.get("ct_sha256"), rb.get("ct_sha256")
        if ca is not None and cb is not None:
            if ca != cb:
                raise CubeScoreError(f"cube {cid}: the two arms were scored with different CT arrays")
            n_ct += 1
        fa, fb = ra.get("reference"), rb.get("reference")
        if (fa is None) != (fb is None):
            raise CubeScoreError(f"cube {cid}: one arm was volume-matched to a reference and the other was not")
        if fa is not None:
            if {k: v["sha256"] for k, v in fa.items()} != {k: v["sha256"] for k, v in fb.items()}:
                raise CubeScoreError(f"cube {cid}: the two arms were matched to different reference arrays")
            n_ref += 1
    labels_a, labels_b = cluster_labels(records_a, cluster), cluster_labels(records_b, cluster)
    for ra, a, b in zip(records_a, labels_a, labels_b):
        if a != b:
            raise CubeScoreError(f"cube {ra['cube']}: cluster {a} in arm A but {b} in arm B")
    groups = _groups(np, labels_a)
    na, da = per_cube(records_a, source_a, metric)
    nb, db = per_cube(records_b, source_b, metric)
    both = (da > 0) & (db > 0)               # a cube where one side is undefined has no difference
    if not both.any():
        raise CubeScoreError(f"{metric} is undefined in every cube for {source_a} or {source_b}: nothing to compare")
    for records, source in ((records_a, source_a), (records_b, source_b)):
        if not any(_source_row(r, source)["fg_voxels"] for r in records):
            raise CubeScoreError(f"{source} is empty in every cube: nothing to compare")
    na, da, nb, db = (np.where(both, v, 0.0) for v in (na, da, nb, db))
    w = _weights(np, groups, draws, seed)
    diff = _ratio(np, w, na, da) - _ratio(np, w, nb, db)
    pa = float(na.sum() / da.sum()) if da.sum() > 0 else None
    pb = float(nb.sum() / db.sum()) if db.sum() > 0 else None
    ci, used = _interval(np, diff)
    ok = diff[~np.isnan(diff)]
    return {"metric": metric, "a": {"source": source_a, "point": None if pa is None else round(pa, 6)},
            "b": {"source": source_b, "point": None if pb is None else round(pb, 6)},
            "difference": None if pa is None or pb is None else round(pa - pb, 6), "ci95": ci,
            "share_draws_diff_at_most_0": round(float((ok <= 0).mean()), 6) if ok.size else None,
            "n_cubes": len(ids_a), "n_cubes_compared": int(both.sum()),
            "cluster": cluster, "n_clusters": int(groups.max()) + 1, "draws": draws,
            "draws_used": used, "seed": seed,
            "checked": {"views": "same per cube", "label_sha256": len(ids_a), "ct_sha256": n_ct,
                       "reference_sha256": n_ref}}


def tie_warnings(records, share=TIE_WARN_SHARE):
    """(cube, source, share) of every matched view or CT control where ties moved over `share` of its foreground:
    voxels the rank tie-break chose, or voxels "keep" took beyond the target (a uint8 CT has many equal values)."""
    out = []
    for r in records:
        rows = [(k, o) for k, o in r["orientations"].items()]
        rows += [(f"control:ct_threshold:{k}", o) for k, o in r["controls"].get("ct_threshold", {}).items()]
        for source, o in rows:
            moved = max(o.get("tie_broken") or 0, abs(o.get("excess_voxels") or 0))
            fg = o.get("fg_voxels") or 0
            if fg and moved / fg > share:
                out.append({"cube": r["cube"], "source": source, "tie_share": round(moved / fg, 6)})
    return out


# ---------------------------------------------------------------- files

def _spec(entry):
    if isinstance(entry, str):
        return {"path": entry}
    if isinstance(entry, dict) and isinstance(entry.get("path"), str):
        return entry
    raise CubeScoreError(f"an array spec is a path or {{'path': ..., 'array': ...}}, not {entry!r}")


def _read(np, p, spec):
    suffix = p.suffix.lower()
    if suffix == ".npy":
        return np.load(str(p), allow_pickle=False)
    if suffix in (".tif", ".tiff"):
        try:
            import tifffile
        except ImportError as exc:
            raise CubeScoreError(f"{p}: reading TIFF needs tifffile") from exc
        from .meshqa import _read_tiff_cube
        return _read_tiff_cube(tifffile, str(p))
    from . import vc3d_io
    if not vc3d_io.is_zarr(p):
        raise CubeScoreError(f"{p}: not a .npy, TIFF or zarr array")
    try:
        z = vc3d_io.open_zarr(p, spec.get("array"))
        if not any(f.is_file() and not f.name.startswith(".") and f.name != "zarr.json" for f in z.path.rglob("*")):
            raise CubeScoreError(f"{p}: the zarr array holds no chunk")
        data, shape = z.read([(0, s) for s in z.shape])
        return (np.frombuffer(bytes(data), np.uint8) if isinstance(data, (bytes, bytearray))
                else np.asarray(data)).reshape(shape)
    except vc3d_io.IOFormatError as first:
        try:
            import zarr
        except ImportError as exc:
            raise CubeScoreError(f"{p}: {first}") from exc
        node = zarr.open(str(p), mode="r")
        if spec.get("array") is not None:
            node = node[spec["array"]]
        if not hasattr(node, "ndim"):
            raise CubeScoreError(f"{p}: is a zarr group; name its array with \"array\"") from first
        if not getattr(node, "nchunks_initialized", 1):
            raise CubeScoreError(f"{p}: the zarr array holds no chunk") from first
        return np.asarray(node[...])


def load_array(entry, base=None):
    """A 3D array from .npy, TIFF (tifffile) or zarr (kit.vc3d_io, else the zarr package). A cut file raises, and so
    does a zarr with no stored chunk; a zarr that lacks some chunks reads as its fill value there."""
    np = _np()
    spec = _spec(entry)
    p = Path(spec["path"])
    if base is not None and not p.is_absolute():
        p = Path(base) / p
    if not p.exists():
        raise CubeScoreError(f"{p} does not exist")
    try:
        a = _read(np, p, spec)
    except (CubeScoreError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001 - numpy, tifffile and the codecs raise many types on a cut file
        raise CubeScoreError(f"{p}: cannot read ({type(exc).__name__}: {exc})") from exc
    a = np.squeeze(np.asarray(a)) if np.asarray(a).ndim > 3 else np.asarray(a)
    if a.ndim != 3:
        raise CubeScoreError(f"{p}: expected a 3D cube, got shape {a.shape}")
    return a


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _load_score(path, what="score file"):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise CubeScoreError(f"cannot read the {what} {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("tool") != "kit cubescore" or data.get("version") != VERSION:
        raise CubeScoreError(f"{path} is not a kit cubescore score file of version {VERSION}; score it again")
    return data


def load_reference(path, crop=DEFAULTS["crop"], at_least=None):
    """({cube: {"label_sha256", "views": {key: (fg voxels, voxels)}}}, record) of a reference score file, refusing
    one scored with another crop, one that was itself volume-matched, or (with `at_least`) one not at value >= T."""
    data = _load_score(path, "reference")
    s = data.get("settings", {})
    if s.get("crop", 0) != int(crop):
        raise CubeScoreError(f"the reference {path} was scored with --crop {s.get('crop', 0)}, not {int(crop)}")
    if s.get("match_volume_of"):
        raise CubeScoreError(f"the reference {path} is itself volume-matched; match to a thresholded reference "
                             "(gate_eval: a reference model at >= 0.2)")
    out = {}
    for r in data.get("cubes", []):
        views = {}
        for k, o in r["orientations"].items():
            if at_least is not None and (o.get("threshold") != at_least or o.get("inclusive") is not True):
                raise CubeScoreError(f"the reference {path}, cube {r['cube']} {k}, is not value >= {at_least} "
                                     f"(threshold {o.get('threshold')}, inclusive {o.get('inclusive')})")
            views[k] = (int(o["fg_voxels"]), int(o["n_voxels"]))
        out[r["cube"]] = {"label_sha256": r.get("label_sha256"), "views": views}
    return out, {"file": str(path), "sha256": _sha256(path), "crop": int(crop), "at_least": at_least,
                 "threshold": s.get("threshold"), "inclusive": s.get("inclusive")}


def load_manifest(path):
    """(manifest dict, its Path), checked for its shape."""
    p = Path(path)
    try:
        man = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CubeScoreError(f"cannot read manifest {path}: {exc}") from exc
    cubes = man.get("cubes") if isinstance(man, dict) else None
    if not isinstance(cubes, list) or not cubes:
        raise CubeScoreError("the manifest lists no cubes")
    if any(not isinstance(c, dict) for c in cubes):
        raise CubeScoreError("every cube of the manifest is an object with id, label and predictions")
    return man, p


def manifest_files(path):
    """The paths of every array a manifest names, and the manifest itself."""
    man, p = load_manifest(path)
    out = [p]
    for c in man["cubes"]:
        specs = [c.get("label"), c.get("ct")]
        for part in ("predictions", "reference"):
            if isinstance(c.get(part), dict):
                specs += c[part].values()
        out += [p.parent / _spec(s)["path"] for s in specs if s]
    return out


def _check_label(label, cid, instances, ignore, crop):
    """Refuse a label with nothing to score, or with values whose meaning the manifest does not say."""
    np = _np()
    lab = np.asarray(label)
    _finite(np, lab, f"label of cube {cid}")
    inner = crop_border(lab, crop)
    fg = inner > 0
    if ignore is not None:
        fg &= inner != ignore
    if not fg.any():
        raise CubeScoreError(f"cube {cid}: the label holds no labeled voxel inside the crop: nothing to score")
    if not instances:
        values = np.unique(lab[(lab > 0) & (lab != ignore if ignore is not None else True)])
        if values.size > 1:
            raise CubeScoreError(f"cube {cid}: the label holds {values.size} different positive values (such as "
                                 f"{values[:3].tolist()}); set \"ignore_value\" if one of them means no label, or "
                                 "\"label_instances\": true if each is a sheet")


def score_manifest(manifest, threshold=DEFAULTS["threshold"], match_volume_of=None,
                   connectivity=DEFAULTS["connectivity"], min_sheet_vox=DEFAULTS["min_sheet_vox"],
                   merge_cover=DEFAULTS["merge_cover"], fragment_cover=DEFAULTS["fragment_cover"],
                   dilate_k=DEFAULTS["dilate"], ct_frac=DEFAULTS["ct_frac"], draws=DEFAULTS["draws"],
                   seed=DEFAULTS["seed"], use_scipy=None, crop=DEFAULTS["crop"], dice_dilate=DEFAULTS["dice_dilate"],
                   inclusive=DEFAULTS["inclusive"], ties=DEFAULTS["ties"], match_at_least=None,
                   cluster=DEFAULTS["cluster"], reference_threshold=DEFAULTS["reference_threshold"], preset=None,
                   unmatched_masks=DEFAULTS["unmatched_masks"]):
    """Score every cube of a manifest. A cube's "reference" ({view: array spec}, a reference model's probabilities)
    sets each view's matched volume (its share >= reference_threshold on the crop) and the CT control's. A `preset` is
    only checked here: its settings must be the ones passed (`apply_preset` sets them for the command line)."""
    if preset is not None and preset not in PRESETS:
        raise CubeScoreError(f"unknown preset {preset!r}; one of {sorted(PRESETS)}")
    if preset is not None:
        given = {"crop": crop, "dice_dilate": dice_dilate, "dilate": dilate_k, "connectivity": connectivity,
                 "min_sheet_vox": min_sheet_vox, "merge_cover": merge_cover, "ties": ties, "ct_frac": ct_frac,
                 "reference_threshold": reference_threshold}
        clash = {k: v for k, v in given.items() if v != PRESETS[preset][k]}
        if clash:
            raise CubeScoreError(f"preset {preset} means other settings than {clash}: {PRESETS[preset]}")
    for name, v, low in (("the threshold", threshold, 0), ("the merge cover", merge_cover, None),
                         ("the fragment cover", fragment_cover, None)):
        if not (0 <= v <= 1) or (low is None and v == 0):
            raise CubeScoreError(f"{name} is a share from 0 to 1" + (", above 0" if low is None else "") + f", not {v}")
    if int(min_sheet_vox) < 1:
        raise CubeScoreError(f"the smallest counted sheet needs at least 1 voxel, not {min_sheet_vox}")
    man, mpath = load_manifest(manifest)
    cubes = man["cubes"]
    ids = [c.get("id") for c in cubes]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise CubeScoreError("every cube needs a distinct string id")
    if ties not in TIES:
        raise CubeScoreError(f"--ties is one of {TIES}, not {ties!r}")
    if cluster not in CLUSTERS:
        raise CubeScoreError(f"--cluster is one of {CLUSTERS}, not {cluster!r}")
    if match_at_least is not None and not match_volume_of:
        raise CubeScoreError("--match-at-least checks the reference of --match-volume-of; give that too")
    instances, ignore = bool(man.get("label_instances", False)), man.get("ignore_value")
    if ignore is not None and (isinstance(ignore, bool) or not isinstance(ignore, (int, float))):
        raise CubeScoreError(f"the ignore_value is a number or null, not {ignore!r}")
    has_ref = [bool(c.get("reference")) for c in cubes]
    if any(has_ref) and not all(has_ref):
        raise CubeScoreError("some cubes name a reference and some do not; every cube needs one, or none")
    if all(has_ref) and match_volume_of:
        raise CubeScoreError("the manifest names reference maps; do not also give --match-volume-of")
    if preset is not None and not all(has_ref):
        raise CubeScoreError(f"--preset {preset} needs every cube's \"reference\" (a reference model's "
                             "probabilities per view)")
    if not 0 <= float(reference_threshold) <= 1:
        raise CubeScoreError(f"the reference threshold is a probability, not {reference_threshold}")
    if ct_frac == "auto":
        ct_frac = "reference" if all(has_ref) else "pred"
    views = [tuple(sorted(c["predictions"])) if isinstance(c.get("predictions"), dict) else () for c in cubes]
    if len(set(views)) > 1:
        raise CubeScoreError(f"the cubes hold different views {sorted(set(views))}; a view that some cubes lack would "
                             "drop out of the totals")
    if len({bool(c.get("ct")) for c in cubes}) > 1:
        raise CubeScoreError("some cubes name a CT and some do not; the CT control needs all of them, or none")
    ref, ref_meta = load_reference(match_volume_of, crop, match_at_least) if match_volume_of else (None, None)
    base = mpath.parent
    records = []
    for c in cubes:
        cid = c["id"]
        preds = c.get("predictions")
        if not isinstance(preds, dict) or not preds:
            raise CubeScoreError(f"cube {cid}: no predictions")
        if not c.get("label"):
            raise CubeScoreError(f"cube {cid}: no label")
        if ref is not None:
            if cid not in ref:
                raise CubeScoreError(f"cube {cid}: not in the reference {match_volume_of}")
            if sorted(ref[cid]["views"]) != sorted(preds):
                raise CubeScoreError(f"cube {cid}: the reference holds views {sorted(ref[cid]['views'])}, the "
                                     f"manifest {sorted(preds)}")
        arrays, scales, fracs, masks = {}, {}, {}, set()
        for key, entry in preds.items():
            orientation_perm(key)
            spec = _spec(entry)
            if spec.get("mask") and (spec.get("instances") or spec.get("scale") is not None):
                raise CubeScoreError(f"cube {cid} {key}: a mask has neither a scale nor instances")
            a = load_array(spec, base)
            arrays[key] = Instances(a) if spec.get("instances") else a
            if spec.get("scale") is not None:
                scales[key] = spec["scale"]
            if spec.get("mask"):
                masks.add(key)
            if ref is not None:
                fg, n = ref[cid]["views"][key]
                fracs[key] = fg / n if n else 0.0
        refs, ref_scales = None, {}
        if c.get("reference"):
            if not isinstance(c["reference"], dict):
                raise CubeScoreError(f"cube {cid}: \"reference\" maps views to array specs")
            refs = {}
            for key, entry in c["reference"].items():
                spec = _spec(entry)
                if spec.get("mask") or spec.get("instances"):
                    raise CubeScoreError(f"cube {cid} reference {key}: a reference is a probability map")
                refs[key] = load_array(spec, base)
                if spec.get("scale") is not None:
                    ref_scales[key] = spec["scale"]
        ct = load_array(c["ct"], base) if c.get("ct") else None
        label = load_array(c["label"], base)
        _check_label(label, cid, instances, ignore, crop)
        rec = score_cube(label, arrays, ct, cid, threshold, fracs, scales, connectivity,
                         min_sheet_vox, merge_cover, fragment_cover, dilate_k, ct_frac, instances, ignore, use_scipy,
                         crop, dice_dilate, inclusive, ties, masks, refs, reference_threshold, ref_scales,
                         unmatched_masks)
        if ref is not None:
            if ref[cid]["label_sha256"] != rec["label_sha256"]:
                raise CubeScoreError(f"cube {cid}: the reference was scored against a different label array")
            for key, (_, n) in ref[cid]["views"].items():
                if rec["orientations"][key]["n_voxels"] != n:
                    raise CubeScoreError(f"cube {cid} {key}: the reference scored {n} voxels, this run "
                                         f"{rec['orientations'][key]['n_voxels']}")
        for k in ("chunk", "stratum", "cluster"):
            if c.get(k) is not None:
                rec[k] = c[k]
        records.append(rec)
    empty = [{"cube": r["cube"], "view": k} for r in records for k, o in r["orientations"].items()
             if not o["fg_voxels"]]
    for key in records[0]["orientations"]:
        if sum(e["view"] == key for e in empty) == len(records):
            raise CubeScoreError(f"the {key} prediction is empty in every cube: nothing was scored (check the "
                                 "threshold and the scale; an array of 0 and 1 stored as uint8 needs \"mask\": true)")
    settings = {"threshold": threshold, "inclusive": bool(inclusive), "ties": ties, "tie_seed": TIE_SEED,
                "match_volume_of": ref_meta, "crop": int(crop), "dice_dilate": int(dice_dilate),
                "connectivity": connectivity, "min_sheet_vox": min_sheet_vox, "merge_cover": merge_cover,
                "fragment_cover": fragment_cover, "dilate": dilate_k, "ct_frac": ct_frac, "cluster": cluster,
                "reference": "manifest" if all(has_ref) else None,
                "reference_threshold": float(reference_threshold) if all(has_ref) else None, "preset": preset,
                "unmatched_masks": bool(unmatched_masks),
                "draws": draws, "seed": seed,
                "label_instances": instances, "ignore_value": ignore,
                "components": "numpy" if use_scipy is False or _ndimage() is None else "scipy"}
    return {"tool": "kit cubescore", "version": VERSION, "manifest": str(mpath), "manifest_sha256": _sha256(mpath),
            "settings": settings, "cubes": records,
            "aggregate": aggregate(records, draws, seed, cluster=cluster) if len(records) >= 2 else None,
            "tie_warnings": tie_warnings(records), "empty_predictions": empty,
            "note": "model output measured against labels"}


def _view_of(source):
    kind, name, view = parse_source(source)
    return name, view


def compare_files(a, b, metric="dice", source_a=SCAN, source_b=SCAN, draws=DEFAULTS["draws"], seed=DEFAULTS["seed"],
                  cluster=DEFAULTS["cluster"]):
    da, db = _load_score(a), _load_score(b)
    sa, sb = da.get("settings", {}), db.get("settings", {})
    source_a, source_b = pair_sources(source_a, source_b)
    if da == db and _view_of(source_a) == _view_of(source_b):
        raise CubeScoreError(f"both sides are {source_a} of the same scores: nothing to compare")
    differ = {k: (sa.get(k), sb.get(k)) for k in METRIC_SETTINGS if sa.get(k) != sb.get(k)}
    used = {parse_source(s)[1] for s in (source_a, source_b)} - {None}
    for name in sorted(used):
        k = CONTROL_SETTINGS[name]
        if sa.get(k) != sb.get(k):
            differ[k] = (sa.get(k), sb.get(k))
    if differ:
        raise CubeScoreError(f"the two score files define the metrics differently: {differ}")
    out = paired(da["cubes"], db["cubes"], metric, source_a, source_b, draws, seed, cluster)
    out.update(file_a=str(a), file_b=str(b), settings={k: sa.get(k) for k in METRIC_SETTINGS},
               control_settings={CONTROL_SETTINGS[n]: sa.get(CONTROL_SETTINGS[n]) for n in sorted(used)})
    return out


# ---------------------------------------------------------------- CLI

def _fmt(v):
    return "-" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v)


def format_score(result):
    agg = result.get("aggregate")
    s = result["settings"]
    rows = [f"{len(result['cubes'])} cubes; connectivity {s['connectivity']}; crop {s.get('crop', 0)}; "
            f"dice dilation {s.get('dice_dilate', 0)}"]
    if not agg:
        r = result["cubes"][0]
        items = list(r["orientations"].items())
        items += [(f"control:ct_threshold:{k}", o) for k, o in r["controls"].get("ct_threshold", {}).items()]
        if "dilated_label" in r["controls"]:
            items.append(("control:dilated_label", r["controls"]["dilated_label"]))
        for k, o in items:
            tol = f"  dice_tol {_fmt(o['dice_tol'])}" if "dice_tol" in o else ""
            rows.append(f"  {k:28s} dice {_fmt(o['dice'])}{tol}  merges {_fmt(o['merges'])}  "
                        f"fragments {_fmt(o['fragments'])}")
    else:
        for source, m in agg["sources"].items():
            parts = []
            for metric in ("dice", "dice_tol", "merges", "fragments_per_sheet"):
                if metric not in m:
                    continue
                v = m[metric]
                ci = v["ci95"]
                parts.append(f"{metric} {_fmt(v['point'])}" + (f" [{ci[0]:.4f}, {ci[1]:.4f}]" if ci else ""))
            rows.append(f"  {source:28s} " + "  ".join(parts))
        rows.append(f"cluster bootstrap by {agg['cluster']} ({agg['n_clusters']} clusters): {agg['draws']} draws, "
                    f"seed {agg['seed']}")
    if result.get("empty_predictions"):
        rows.append(f"warning: the prediction is empty in {len(result['empty_predictions'])} cube views "
                    "(empty_predictions in the JSON)")
    if result.get("tie_warnings"):
        rows.append(f"warning: {len(result['tie_warnings'])} cube views chose over {TIE_WARN_SHARE:.0%} of their "
                    "voxels by the tie-break (tie_warnings in the JSON)")
    return "\n".join(rows)


def format_compare(r):
    ci = r["ci95"]
    return (f"{r['metric']}: A {r['a']['source']} {_fmt(r['a']['point'])}  B {r['b']['source']} "
            f"{_fmt(r['b']['point'])}  A - B {_fmt(r['difference'])}"
            + (f" [{ci[0]:.4f}, {ci[1]:.4f}]" if ci else "")
            + f"  ({r['n_cubes_compared']} of {r['n_cubes']} cubes compared, in {r['n_clusters']} clusters by "
              f"{r['cluster']}, share of draws A - B <= 0: "
              f"{_fmt(r['share_draws_diff_at_most_0'])})")


def _ct_frac(text):
    if text in CT_FRACS:
        return text
    try:
        v = float(text)
    except ValueError as exc:
        raise ValueError("--ct-frac is auto, reference, pred, label or a fraction") from exc
    if not 0 <= v <= 1:
        raise ValueError("--ct-frac must lie in [0, 1]")
    return v


def _nonneg(text):
    v = int(text)
    if v < 0:
        raise ValueError("must be at least 0")
    return v


def build_parser(p):
    p.description = ("Score surface predictions on labeled cubes: Dice (exact, and against the label "
                     "dilated as ShribyrLabs' gate_eval does) as scanned and with axes swapped, sheet merges and "
                     "fragments (ShribyrLabs' definitions), a per-view CT-threshold control and a dilated-label "
                     "control, an inner border crop, cluster-bootstrap intervals, and paired comparisons of two arms. "
                     "It measures model output against labels.")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("score", help="score every cube a manifest lists")
    s.add_argument("manifest", help="JSON manifest of cubes: label, ct, predictions by orientation (see the module)")
    s.add_argument("--out", default=None, help="write the full result as JSON here")
    s.add_argument("--overwrite", action="store_true", help="let --out replace an existing file")
    s.add_argument("--threshold", type=float, default=DEFAULTS["threshold"],
                   help="foreground is value > threshold after scaling (default 0.5)")
    s.add_argument("--inclusive", action="store_true",
                   help="foreground is value >= threshold (gate_eval's reference >= 0.2)")
    s.add_argument("--match-volume-of", default=None, metavar="SCORE.json",
                   help="binarize each cube view to the foreground count this reference score file measured there")
    s.add_argument("--match-at-least", type=float, default=None, metavar="T",
                   help="refuse a reference that did not threshold every view at value >= T")
    s.add_argument("--ties", choices=TIES, default=DEFAULTS["ties"],
                   help="matched volumes: keep is gate_eval's inclusive quantile (default); rank takes "
                        "exactly round(f N) voxels with a fixed tie-break")
    s.add_argument("--crop", type=_nonneg, default=DEFAULTS["crop"],
                   help="score inside a border of this many voxels (gate_eval: 16; default 0)")
    s.add_argument("--dice-dilate", type=_nonneg, default=DEFAULTS["dice_dilate"],
                   help="add dice_tol against the label dilated this many times (gate_eval: 1; default 0, off)")
    s.add_argument("--connectivity", type=int, choices=CONNECTIVITY, default=DEFAULTS["connectivity"])
    s.add_argument("--min-sheet-vox", type=int, default=DEFAULTS["min_sheet_vox"])
    s.add_argument("--merge-cover", type=float, default=DEFAULTS["merge_cover"])
    s.add_argument("--fragment-cover", type=float, default=DEFAULTS["fragment_cover"])
    s.add_argument("--dilate", type=_nonneg, default=DEFAULTS["dilate"],
                   help="dilated-label control radius (0: off)")
    s.add_argument("--ct-frac", type=_ct_frac, default=DEFAULTS["ct_frac"],
                   help="CT-threshold control volume per view: reference (that view's reference >= T share), pred "
                        "(that view's prediction), label, or F; auto (default) is reference when the manifest names "
                        "one")
    s.add_argument("--reference-threshold", type=float, default=DEFAULTS["reference_threshold"], metavar="T",
                   help="a cube's reference sets each view's volume as its share at value >= T on the crop "
                        "(default 0.2)")
    s.add_argument("--unmatched-masks", action="store_true",
                   help="score entries marked \"mask\": true as given, without volume matching, beside a reference")
    s.add_argument("--preset", choices=sorted(PRESETS), default=None,
                   help="gate_eval: ShribyrLabs' gate_eval settings (crop 16, dice_tol against the label dilated "
                        "once, reference >= 0.2, 26-connected merges of sheets >= 500 at cover 0.3); refuses a "
                        "conflicting option")
    s.add_argument("--cluster", choices=CLUSTERS, default=DEFAULTS["cluster"],
                   help="bootstrap clusters: cube (default), superblock (manifest chunk // 2), field (manifest "
                        "cluster)")
    s.add_argument("--draws", type=int, default=DEFAULTS["draws"], help="bootstrap draws")
    s.add_argument("--seed", type=int, default=DEFAULTS["seed"], help="bootstrap seed")
    s.add_argument("--numpy-only", action="store_true", help="label components with numpy even if scipy is present")
    s.add_argument("--json", action="store_true", help="print the full JSON result")
    c = sub.add_parser("compare", help="paired difference of one metric between two score files, by cube")
    c.add_argument("a", help="score JSON of arm A")
    c.add_argument("b", help="score JSON of arm B (may be the same file)")
    c.add_argument("--metric", choices=METRICS, default="dice")
    c.add_argument("--a", dest="source_a", default=SCAN,
                   help="a view key, swapped (yzx), control:dilated_label or control:ct_threshold[:VIEW] "
                        "(default zyx)")
    c.add_argument("--b", dest="source_b", default=SCAN,
                   help="the same for arm B; a bare control:ct_threshold takes the other side's view")
    c.add_argument("--cluster", choices=CLUSTERS, default=DEFAULTS["cluster"])
    c.add_argument("--draws", type=int, default=DEFAULTS["draws"])
    c.add_argument("--seed", type=int, default=DEFAULTS["seed"])
    c.add_argument("--out", default=None, help="write the result as JSON here")
    c.add_argument("--overwrite", action="store_true", help="let --out replace an existing file")
    c.add_argument("--json", action="store_true", help="print the JSON result")


def apply_preset(args):
    """Set a preset's values on parsed arguments, refusing any option the user set to something else."""
    if getattr(args, "preset", None) is None:
        return
    values = PRESETS[args.preset]
    clash = {}
    for k, v in values.items():
        cur = getattr(args, k)
        if cur != DEFAULTS[k] and cur != v:
            clash[k] = cur
        setattr(args, k, v)
    if clash:
        raise CubeScoreError(f"--preset {args.preset} sets {sorted(clash)}; drop those options ({clash})")


def cmd_cubescore(args):
    try:
        inputs = manifest_files(args.manifest) + [args.match_volume_of] if args.action == "score" else [args.a, args.b]
        _surfio.check_outputs([args.out], inputs, args.overwrite)
        if args.action == "score":
            apply_preset(args)
            result = score_manifest(args.manifest, args.threshold, args.match_volume_of, args.connectivity,
                                    args.min_sheet_vox, args.merge_cover, args.fragment_cover, args.dilate,
                                    args.ct_frac, args.draws, args.seed, False if args.numpy_only else None,
                                    args.crop, args.dice_dilate, args.inclusive, args.ties, args.match_at_least,
                                    args.cluster, args.reference_threshold, args.preset, args.unmatched_masks)
            text = format_score(result)
        else:
            result = compare_files(args.a, args.b, args.metric, args.source_a, args.source_b, args.draws, args.seed,
                                   args.cluster)
            text = format_compare(result)
        if args.out:
            Path(args.out).write_text(json.dumps(result, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"error: {exc if isinstance(exc, (OSError, ValueError)) else repr(exc)}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=1) if args.json else text)
    return 0
