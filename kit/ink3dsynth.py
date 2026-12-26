#!/usr/bin/env python3
"""ink3dsynth: synthetic 3D ink training crops, cut from ScrollSim (kit.scrollsim2), sized for the 3D Ink Detection Prize.

The prize (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026) wants ink found directly in a CT
crop of at most 256^3 voxels with no segmentation, localised to one sheet. ScrollSim renders a whole synthetic scroll
with exact per-voxel ink truth, so any box of it is a training crop with exact 3D targets. This module samples many
scrolls (crushing, contacts, physics, ink strength and texture, letter size, scan model), cuts prize-sized crops from
each, and writes them with every target a one-sheet model needs:

- `ct` (uint8, z y x): the scan of the crop.
- `ct_noink` (uint8, on a share of crops): the same box of the noink twin (same seed, same geometry, ink left out
  of the CT), the paired hard negative: a model that fires on it fires on something other than ink.
- `labels` (uint16): exact winding id plus 1 of every sheet voxel, 0 in the gaps.
- `ink` (uint16): for every voxel the ink reaches, the winding id plus 1 of the sheet that ink sits on (the nearest
  sheet voxel), 0 elsewhere. One sheet's target is `ink == w`; ink on the other windings is the neighbour-sheet hard
  negative for one-sheet localisation.
- `ink_reach` (uint8, version 2 on): 1 on every voxel the ink layer could reach, inked or not (the same scroll
  rendered with the page fully inked). Score ink inside this mask. A zone built from `labels > 0 | ink > 0` admits gap
  voxels only where ink is (the deposit sits partly in the gap on the recto face), so sheet geometry alone predicts
  ink there: a map scored in that zone can beat chance without seeing any ink.
  `leakcheck` is the standing control.

Each crop's manifest row lists, per winding in the crop, its sheet and ink voxel counts and a seed voxel (the
winding's voxel nearest the crop centre), the share of the crop in pressed contact, whether a sheet end lies inside,
the scroll's parameters and the file's sha256.

Everything here is synthetic. It is a training-data generator: nothing shows yet that training on these crops
improves ink detection on real CT. An ink score on them is model output on synthetic data, never a reading, and the
ink layer is uncalibrated: no real ink reader has been shown to see it (docs/tools/scrollsim2.md). The only real data
it can read is an optional texture library and noise spectrum you cut label-free from CT yourself.

    python -m kit.ink3dsynth config 7                       # the sampled scroll parameters of seed 7
    python -m kit.ink3dsynth shard OUT --first 0 --scrolls 4 --crops 2 --workers 4
    python -m kit.ink3dsynth check OUT                      # every file against the manifest
    python -m kit.ink3dsynth leakcheck OUT                  # the standing control: geometry scores ink at chance
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time

from . import scrollsim2 as s2

VERSION = 4                    # 4 (24 Dec 2026): the sheets have no break where turns join (scrollsim2 seam_fix 1), and the
                               # manifest names seam_fix; a version 1 to 3 shard was made with 0
                               # 3 (21 Dec 2026): the text block sits in the middle of the page (center_page)
                               # 2 (Dec 2026): ink_reach, the ink-eligible mask, on every crop
CROP = 256                     # the prize's largest crop edge, voxels
MIN_SHEET = 0.12               # least share of sheet voxels a crop holds (coarse check before rendering)
COARSE = 16                    # grid step of the coarse pre-render check, voxels
END_MARGIN = 64.0              # a sheet end lies in the crop when the crop's arc length reaches this near an end
INK_SCALE = (0.1, 1.0)         # log-uniform range of the per-scroll ink strength (see ink_draws): a plain decade
# The 13 scrolls whose volumes' top z third the 3D Ink Detection Prize reserves (https://scrollprize.org/prizes, read
# 1 Dec 2026). A texture source on any of them is refused whole, which is stricter than the prize; check a crop's own
# box against the reserved regions with `python -m kit.ink3dreserve check`.
PRIZE_SCROLLS = frozenset({125, 191, 211, 257, 268, 358, 800, 813, 826, 1203, 1218, 1447, 1545})
REAL_SHARE = 0.5               # share of scrolls that take the real texture library and noise spectrum, when given


class SynthError(ValueError):
    pass


def _np():
    import numpy as np
    return np


def _u(rng, a, b):
    return float(rng.uniform(a, b))


def _logu(rng, a, b):
    return float(math.exp(rng.uniform(math.log(a), math.log(b))))


def box_y(X, squash, margin, warp):
    """The smallest box height (y) that holds a roll of box width X crushed to SQUASH along y (alpha 0), as
    scrollsim2.Scroll2 checks it, plus 2 voxels."""
    rmax = 0.5 * X - margin - 2.5 * warp
    return int(math.ceil(2 * (rmax * squash + margin + 2.5 * warp))) + 2


def prize_scroll(name):
    """True when NAME (PHerc0268, pherc_268, 0268B, ...) is one of the 13 prize scrolls, by its number."""
    import re
    m = re.search(r"(\d+)", str(name or ""))
    return bool(m) and int(m.group(1)) in PRIZE_SCROLLS


def _scroll_key(name):
    """A scroll name reduced for comparison: PHerc0343 -> 343, pherc0172b -> 172b, Scroll 5 -> scroll5."""
    import re
    t = re.sub(r"[^a-z0-9]", "", str(name or "").lower()).replace("pherc", "")
    return re.sub(r"^0+(?=\d)", "", t)


def check_real(real):
    """Refuse a real texture option whose source is unnamed or on a prize scroll; return the manifest record of the
    source. REAL must carry `library`, `nps` and `source` with `scroll`, `volume` and the level-0 `box` (z, y, x
    pairs) the library and spectrum were cut from. A prize scroll named by the source's scroll or found in its volume
    path, or a volume path naming another scroll than the one declared, is refused."""
    if real is None:
        return None
    for k in ("library", "nps", "source"):
        if k not in real:
            raise SynthError(f"the real texture option needs {k}")
    src = real["source"]
    if not isinstance(src, dict) or not all(src.get(k) for k in ("scroll", "volume", "box")):
        raise SynthError("the real texture source must name scroll, volume and box")
    import re
    named = [m.group(0) for m in re.finditer(r"(?i)pherc[\s._-]*\d+[a-z]?", str(src["volume"]))]
    for name in [src["scroll"]] + named:
        if prize_scroll(name):
            raise SynthError(f"texture source {name} is one of the 13 prize-reserved scrolls: refused")
    if any(_scroll_key(n) != _scroll_key(src["scroll"]) for n in named):
        raise SynthError(f"texture source declares {src['scroll']} but its volume path names {named[0]}: refused")
    return {"scroll": src["scroll"], "volume": src["volume"], "box": src["box"],
            "registry_id": src.get("registry_id"), "library": str(real["library"]),
            "library_sha256": _sha(real["library"]) if os.path.exists(str(real["library"])) else None}


def ink_draws(rng):
    """The ink_* parameters of one synthetic scroll, drawn from RNG in a fixed order (sample_scroll draws them after
    the sheet physics; kit.hardink draws them for ScrollSim Hard Cases crops)."""
    # ink: weak by design (a few micrometers of carbon, near papyrus attenuation)
    letter = _logu(rng, 48.0, 360.0)                  # letter height, voxels (real Greek letters 2 to 3 mm: 250 to 375)
    rho = _logu(rng, 0.05, 0.8) * (-0.4 if rng.random() < 0.15 else 1.0)
    # one strength k for the whole ink cue, log-uniform over INK_SCALE: weak and strong scrolls alike (not fitted)
    k = _logu(rng, INK_SCALE[0], INK_SCALE[1])
    return {
        "ink_um": max(_u(rng, 1.0, 8.0) * k, 0.05), "ink_depth_um": _u(rng, 0.0, 14.0) * k, "ink_rho": rho * k,
        "ink_tex": _u(rng, 0.0, 0.7) * k,
        "ink_letter": letter, "ink_advance": _u(rng, 0.7, 1.0), "ink_line": letter * _u(rng, 1.25, 1.8),
        "ink_col": letter * _u(rng, 10.0, 30.0), "ink_gap": letter * _u(rng, 0.6, 2.0),
        "ink_margin": letter * _u(rng, 0.3, 1.0), "ink_space": _u(rng, 0.08, 0.35),
        "ink_stroke": _u(rng, 0.08, 0.2), "ink_glyphs": "strokes",
    }


def center_page(over):
    """The ink_margin that puts OVER's text block in the middle of the page height: the same whole lines, with the
    blank left over split evenly above and below. The writer fills a page from its top margin, so until version 3 the
    whole remainder lay at high z and height in a crop hinted at ink."""
    Z, L, line, m = float(over["shape"][0]), float(over["ink_letter"]), float(over["ink_line"]), float(over["ink_margin"])
    room = Z - 2 * m
    if room < L:                                       # no line fits: a blank page stays as drawn
        return m
    block = ((room - L) // line) * line + L
    return 0.5 * (Z - block) - 1e-6                    # a hair under, so rounding never drops the last line


def sample_scroll(seed, real=None, center=True):
    """The scrollsim2 parameters (an OVER dict) of synthetic scroll SEED. REAL, when given, is a dict with
    `library` (a texture library .npz path) and `nps` (a measured noise spectrum as `--set nps`); a share REAL_SHARE
    of seeds take them. Every draw comes from SEED alone, so the same seed gives the same scroll on any machine.
    CENTER (version 3) sets the margin with center_page; False gives the version 1 and 2 page, to rebuild an older
    shard."""
    np = _np()
    rng = np.random.default_rng([int(seed), 3101])
    squash = _u(rng, 0.3, 0.85)                       # crushing: 1 round, 0.3 flat
    warp = _u(rng, 2.0, 8.0)
    margin = 10.0
    X = int(rng.choice([896, 1024, 1152, 1280]))
    over = {
        "seed": int(seed), "alpha": 0.0, "warp": warp, "margin": margin, "squash": squash,
        "shape": [int(rng.choice([512, 640, 768])), box_y(X, squash, margin, warp), X],
        "pitch": _u(rng, 10.0, 17.0), "pitch_sd": _u(rng, 0.06, 0.2),
        "thick": _u(rng, 5.0, 9.0), "thick_sd": _u(rng, 0.08, 0.22),
        "contact_share": _u(rng, 0.15, 0.75), "touch": _u(rng, 0.6, 0.95), "delam": _u(rng, 0.5, 2.5),
        "holes": _u(rng, 0.0, 0.05), "fiber": _u(rng, 0.15, 0.35),
        # sheet physics
        "wave_amp": _u(rng, 0.0, 1.5), "debris": _u(rng, 0.0, 0.03), "strands": _u(rng, 0.0, 0.01),
        "dust": _u(rng, 0.0, 0.05), "cracks": _u(rng, 0.0, 1.0), "bubbles": _u(rng, 0.0, 0.02),
        "ply_var": _u(rng, 0.0, 0.12),
        "kolle_every": float(rng.choice([0.0, 0.0, 6000.0, 9000.0])),
    }
    over.update(ink_draws(rng))
    # scan model: a preset, then jitter; supersample 1 (a 256^3 crop at 2 costs 8 times as much)
    scan = "synchrotron" if rng.random() < 0.7 else "lab"
    pre = s2.SCANS[scan]
    gain = _u(rng, 0.6, 1.6)
    over.update({
        "scan": scan, "supersample": 1, "voxel_um": _u(rng, 7.9, 9.4),
        "psf_z": pre["psf_z"] * _u(rng, 0.7, 1.4), "psf_xy": pre["psf_xy"] * _u(rng, 0.7, 1.4),
        "nps": [round(x * gain, 4) for x in pre["nps"]], "rings": pre["rings"] * _u(rng, 0.0, 1.5),
        "bias": _u(rng, 0.0, 0.12),
    })
    if real:
        check_real(real)
    if real and rng.random() < REAL_SHARE:
        g = _u(rng, 0.3, 0.7)
        over.update({"library": str(real["library"]), "lib_gain": _u(rng, 0.5, 1.0),
                     "nps": [round(x * g, 4) for x in real["nps"]]})
    if center:
        over["ink_margin"] = center_page(over)
    s2.params(over)                                    # scrollsim2's own refusals
    return over


def coarse_view(sc, z0, y0, x0, crop, step=COARSE, kinds=("contact", "uvw")):
    """Exact truth at a coarse grid (STEP) of the box: labels, contact, u. Cheap (a few thousand points)."""
    np = _np()
    g = [np.arange(o + step / 2, o + crop, step) for o in (z0, y0, x0)]
    zz, yy, xx = np.meshgrid(*g, indexing="ij")
    pts = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1).astype(np.float64)
    return sc.truth_points(pts, kinds)


def hard_features(sc, box, crop, step=COARSE):
    """How hard box BOX is, from exact truth on a coarse grid (STEP) of its sheet voxels: `contact`, the share in a
    pressed contact zone; `crush`, the median local squeeze of the sheet spacing by the crush (1 round, 1/squash
    across the minor axis: sqrt(s^2 cos^2 phi + sin^2 phi) / s at rolled angle phi from the crush axis); `bend`, the
    largest turn of one winding's tangent inside the box, radians (a crushed scroll's tips turn fast, the nearest it
    comes to a fold, and so do the centre's windings); `end`, whether a sheet end lies inside. The crush displacement field is left out, so
    crush and bend are proxies for choosing boxes, not truth."""
    np = _np()
    z0, y0, x0 = box
    g = [np.arange(o + step / 2, o + crop, step) for o in (z0, y0, x0)]
    zz, yy, xx = np.meshgrid(*g, indexing="ij")
    pts = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1).astype(np.float64)
    tv = sc.truth_points(pts, ("contact", "uvw"))
    _, lab, th, _, _ = sc.voxels(pts)
    sheet = tv["labels"] > 0
    out = {"contact": 0.0, "crush": 1.0, "bend": 0.0, "end": False}
    if not sheet.any():
        return out
    s = float(sc.p["squash"])
    ph = th[sheet] - sc.alpha
    out["contact"] = round(float((tv["contact"][sheet] == 2).mean()), 4)
    out["crush"] = round(float(np.median(np.sqrt((s * np.cos(ph)) ** 2 + np.sin(ph) ** 2) / s)), 4)
    psi = np.arctan2(s * np.cos(ph), -np.sin(ph))
    wid, ths = tv["labels"][sheet], th[sheet]
    bend = 0.0
    for w in np.unique(wid):
        on = wid == w
        if on.sum() < 2:
            continue
        q = np.unwrap(psi[on][np.argsort(ths[on])])      # the winding's tangent angle along its own theta
        bend = max(bend, float(q.max() - q.min()))
    out["bend"] = round(bend, 4)
    u = tv["u"][sheet]
    out["end"] = bool(np.nanmin(u) <= END_MARGIN or np.nanmax(u) >= float(sc.s_end) - END_MARGIN)
    return out


def hard_score(feat, weights):
    """Score of hard_features FEAT under WEIGHTS (contact, crush, bend, end): each feature mapped to 0 to 1 (contact
    share over 0.5, crush above 1 (a sheet spacing halved scores 1), bend over pi (a tip turning back on itself, or
    the centre, scores 1), end 0 or 1), weighted and summed."""
    parts = {"contact": min(feat["contact"] / 0.5, 1.0), "crush": min(max(feat["crush"] - 1.0, 0.0), 1.0),
             "bend": min(feat["bend"] / math.pi, 1.0), "end": 1.0 if feat["end"] else 0.0}
    return round(sum(float(weights.get(k, 0.0)) * v for k, v in parts.items()), 4)


HARD = {"contact": 1.0, "crush": 1.0, "bend": 1.0, "end": 1.0}   # default weights of the opt-in hard box choice
HARD_POOL = 6                                                   # candidate boxes per crop the hard choice ranks


def parse_hard(text):
    """Hard box weights from TEXT: 'default' or 'contact=1,crush=0.5,...' (unnamed features weigh 0)."""
    if text in (None, "", "default"):
        return dict(HARD)
    out = {k: 0.0 for k in HARD}
    for item in str(text).split(","):
        k, _, v = item.partition("=")
        if k.strip() not in HARD:
            raise SynthError(f"hard: unknown feature {k!r} (known: {', '.join(HARD)})")
        out[k.strip()] = float(v)
    return out


def pick_boxes(sc, n, crop, rng, min_sheet=MIN_SHEET, tries=400, hard=None, pool=HARD_POOL):
    """N box corners (z0, y0, x0) of edge CROP inside the volume whose coarse sheet share is at least MIN_SHEET.
    HARD (off by default: weights as HARD) draws up to POOL times N such boxes and keeps the N of highest
    hard_score, so a shard leans toward contacts, crushing, tight bends and sheet ends."""
    np = _np()
    Z, Y, X = sc.p2["shape"]
    if min(Z, Y, X) < crop:
        raise SynthError(f"the volume {Z, Y, X} is smaller than the crop {crop}")
    want = n if hard is None else n * int(pool)
    out = []
    for _ in range(tries):
        if len(out) >= want:
            break
        z0, y0, x0 = (int(rng.integers(0, s - crop + 1)) for s in (Z, Y, X))
        lab = coarse_view(sc, z0, y0, x0, crop, kinds=())["labels"]
        if (lab > 0).mean() >= min_sheet:
            out.append((z0, y0, x0))
    if hard is None:
        return out
    scored = [(-hard_score(hard_features(sc, b, crop), hard), i, b) for i, b in enumerate(out)]
    return [b for _, _, b in sorted(scored)[:n]]


def ink_by_sheet(labels, ink):
    """uint16: at each ink voxel the label (winding id + 1) of the nearest sheet voxel, 0 off the ink."""
    np = _np()
    from scipy import ndimage as nd
    ink = np.asarray(ink).astype(bool)
    out = np.zeros(labels.shape, np.uint16)
    if not ink.any() or not (labels > 0).any():
        return out
    idx = nd.distance_transform_edt(labels == 0, return_distances=False, return_indices=True)
    near = labels[tuple(idx)]
    out[ink] = near[ink]
    return out


def winding_rows(labels, inkw, step=4):
    """Per winding in the crop: sheet and ink voxel counts and a seed voxel (z, y, x, the winding's voxel nearest the
    crop centre, on a STEP grid)."""
    np = _np()
    ids, sheet = np.unique(labels[labels > 0], return_counts=True)
    iid, icount = np.unique(inkw[inkw > 0], return_counts=True)
    ink = dict(zip(iid.tolist(), icount.tolist()))
    sub = labels[::step, ::step, ::step]
    c = (np.array(labels.shape) - 1) / 2.0
    rows = []
    for w, n in zip(ids.tolist(), sheet.tolist()):
        pz, py, px = np.nonzero(sub == w)
        if len(pz):
            pts = np.stack([pz, py, px], 1) * step
            k = int(np.argmin(((pts - c) ** 2).sum(1)))
            seed = [int(v) for v in pts[k]]
        else:
            seed = [int(v) for v in np.argwhere(labels == w)[0]]
        rows.append({"label": int(w), "sheet_vox": int(n), "ink_vox": int(ink.get(w, 0)), "seed_zyx": seed})
    return rows


def reach_scroll(scroll):
    """SCROLL (prepared) with its page fully inked: the same geometry, whose ink truth is every voxel the ink layer
    can reach (kit.scrollsim2 Scroll2._ink_apply's `touch`, since coverage 1 marks each of them). Only its ink truth
    is used; its CT is never written."""
    np = _np()
    scroll.ink_cover = lambda s, z: np.ones(np.shape(s))   # instance attribute: shadows the method for this object
    return scroll


def reach_block(reach, box, crop):
    """The ink-eligible mask (bool) of one box, from a reach_scroll: the truth pass alone, no scan model."""
    z0, y0, x0 = box
    return reach.density_block(z0, z0 + crop, y0, y0 + crop, x0, x0 + crop)[3]


def render_crop(sc, twin, box, crop, with_w=False, reach=None):
    """The arrays of one crop: ct, labels, ink (by sheet), with a TWIN scroll ct_noink, and WITH_W `w4`: the signed
    offset from the winding's centre surface in quarter voxels (int8, recto side positive, -128 off the sheet), the
    exact target for which face of a sheet is the recto (it costs about one more render of the crop). REACH (a
    reach_scroll of the same seed) adds `ink_reach`, the ink-eligible mask; every ink voxel must lie inside it."""
    np = _np()
    z0, y0, x0 = box
    ct, labels, air, ink = sc.scan_block(z0, z0 + crop, y0, y0 + crop, x0, x0 + crop, with_ink=True)
    out = {"ct": ct, "labels": labels, "ink": ink_by_sheet(labels, ink)}
    if reach is not None:
        rk = np.asarray(reach_block(reach, box, crop), bool)
        if (np.asarray(ink) > 0)[~rk].any():
            raise SynthError("ink outside the reach mask: the reach scroll does not match the scroll")
        out["ink_reach"] = rk.astype(np.uint8)
    if twin is not None:
        ct2, labels2, _ = twin.scan_block(z0, z0 + crop, y0, y0 + crop, x0, x0 + crop, air=air)
        if not np.array_equal(labels, labels2):
            raise SynthError("the noink twin's labels differ from the scroll's")
        out["ct_noink"] = ct2
    if with_w:
        w = sc.truth_block(z0, z0 + crop, y0, y0 + crop, x0, x0 + crop, kinds=("uvw",), air=air)["w"]
        out["w4"] = np.where(np.isfinite(w), np.clip(np.rint(w * 4), -127, 127), -128).astype(np.int8)
    return out


def rank_auc(pos, neg):
    """Rank AUC of POS over NEG, ties counted half."""
    np = _np()
    from scipy.stats import rankdata
    pos, neg = np.asarray(pos, np.float64), np.asarray(neg, np.float64)
    if not len(pos) or not len(neg):
        return None
    r = rankdata(np.r_[pos, neg])
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def paired_auc(ct, ct_noink, ink, labels, n=50000, seed=0):
    """How strong the ink cue is in a crop with its twin: the grey-value AUC of ink voxels over the non-ink voxels
    within 2 voxels of a sheet, in CT minus the same in the twin, on the same voxels (None without ink)."""
    np = _np()
    from scipy import ndimage as nd
    ink = np.asarray(ink) > 0
    if not ink.any():
        return None
    near = nd.binary_dilation(labels > 0, iterations=2) & ~ink
    rng = np.random.default_rng(seed)
    pi, ni = np.flatnonzero(ink), np.flatnonzero(near)
    pi = rng.choice(pi, min(len(pi), n), replace=False)
    ni = rng.choice(ni, min(len(ni), n), replace=False)
    a1 = rank_auc(ct.ravel()[pi], ct.ravel()[ni])
    a0 = rank_auc(ct_noink.ravel()[pi], ct_noink.ravel()[ni])
    return None if a1 is None or a0 is None else round(a1 - a0, 4)


def crop_meta(sc, box, crop, arrs):
    """The manifest row of one crop (no file fields)."""
    np = _np()
    cv = coarse_view(sc, *box, crop)
    sheet = cv["labels"] > 0
    u = cv["u"][sheet] if sheet.any() else np.zeros(0)
    s_end = float(sc.s_end)
    has_end = bool(len(u) and (np.nanmin(u) <= END_MARGIN or np.nanmax(u) >= s_end - END_MARGIN))
    rows = winding_rows(arrs["labels"], arrs["ink"])
    ink = arrs["ink"] > 0
    return {"box_zyx": [int(v) for v in box], "crop": int(crop),
            "sheet_share": round(float((arrs["labels"] > 0).mean()), 5),
            "ink_share": round(float(ink.mean()), 6),
            "contact_share": round(float((cv["contact"] == 2).sum() / max(int(sheet.sum()), 1)), 4),
            "has_end": has_end, "windings": rows,
            "inked_windings": sum(1 for r in rows if r["ink_vox"] > 0),
            "twin": "ct_noink" in arrs, "w4": "w4" in arrs,
            "paired_auc": (paired_auc(arrs["ct"], arrs["ct_noink"], arrs["ink"], arrs["labels"])
                           if "ct_noink" in arrs else None)}


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _scroll_job(args):
    """Render every crop of one scroll seed into OUT; returns its manifest rows."""
    seed, out, crops, crop, twin_share, real, w_share = args[:7]
    hard = args[7] if len(args) > 7 else None
    opts = args[8] if len(args) > 8 else {}
    np = _np()
    t0 = time.time()
    over = sample_scroll(seed, real)
    sc = s2.Scroll2(s2.params(over))
    sc.prepare()
    reach = None
    if opts.get("reach"):                              # version 2: the ink-eligible mask on every crop
        reach = s2.Scroll2(s2.params(over))
        reach.prepare()
        reach = reach_scroll(reach)
    rng = np.random.default_rng([int(seed), 3102])
    want_twin = [rng.random() < twin_share for _ in range(crops)]
    want_w = [rng.random() < w_share for _ in range(crops)]
    twin = None
    if any(want_twin):
        twin = s2.Scroll2(s2.params(s2.noink(over)))
        twin.prepare()
    rows = []
    for i, box in enumerate(pick_boxes(sc, crops, crop, rng) if hard is None else
                            pick_boxes(sc, crops, crop, rng, hard=hard)):
        t = time.time()
        arrs = render_crop(sc, twin if want_twin[i] else None, box, crop, with_w=want_w[i], reach=reach)
        name = f"s{seed:06d}-c{i:02d}.npz"
        tmp = os.path.join(out, name + ".partial")
        with open(tmp, "wb") as f:
            np.savez_compressed(f, **arrs)
        os.replace(tmp, os.path.join(out, name))
        row = {"file": name, "seed": int(seed), "index": i, **crop_meta(sc, box, crop, arrs),
               "sha256": _sha(os.path.join(out, name)), "seconds": round(time.time() - t, 2)}
        if hard is not None:
            feat = hard_features(sc, box, crop)
            row["hard"] = dict(feat, score=hard_score(feat, hard))
        rows.append(row)
    return {"seed": int(seed), "params": over, "crops": rows, "seconds": round(time.time() - t0, 2),
            "s_end": round(float(sc.s_end), 1), "turns": int(getattr(sc, "n_end", 0))}


def _write_manifest(out, man):
    with open(os.path.join(out, "manifest.json.partial"), "w") as f:
        json.dump(man, f, indent=1)
    os.replace(os.path.join(out, "manifest.json.partial"), os.path.join(out, "manifest.json"))


def shard(out, first, scrolls, crops=4, crop=CROP, twin_share=0.5, workers=1, real=None, progress=print,
          w_share=0.0, stop_s=None, hard=None, reach=True):
    """Render SCROLLS scroll seeds from FIRST, CROPS crops each, into OUT, and write OUT/manifest.json after every
    finished scroll (`complete` false until all are done). STOP_S: stop taking finished scrolls after this many
    seconds and end the workers, so a Job's own stop leaves its manifest inside its timeout. HARD (off by default;
    weights as HARD) picks each scroll's boxes by hard_score (pick_boxes) and adds each crop's hard features. REACH
    (default on, version 2): every crop gets `ink_reach`, the ink-eligible mask to score ink inside (one more truth
    pass per crop)."""
    if crop > CROP:
        raise SynthError(f"the prize's crops are at most {CROP}^3")
    os.makedirs(out, exist_ok=True)
    s2.single_thread_blas()
    texture = check_real(real)                         # refuses a prize-scroll or unnamed source before any render
    opts = {"reach": True} if reach else None
    tail = ((hard,) if hard is not None or opts else ()) + ((opts,) if opts else ())
    jobs = [(first + k, out, crops, crop, twin_share, real, w_share) + tail for k in range(scrolls)]
    t0 = time.time()
    done = []
    man = {"tool": "ink3dsynth", "version": VERSION, "scrollsim2_code_sha256": s2.code_sha256(),
           "seam_fix": int(s2.DEFAULTS["seam_fix"]), "code_sha256": _sha(__file__), "first": first, "scrolls": scrolls, "crops_per_scroll": crops,
           "crop": crop, "twin_share": twin_share, "w_share": w_share, "real": real, "reach": bool(reach),
           "complete": False,
           "texture_scans": [texture] if texture else [],
           "reserved_scans_used": ("none: checked by ink3dsynth.check_real (no texture source on any of the 13 "
                                   "prize scrolls)" if texture else "none: no real data used"),
           "targets": {"ct": "uint8 CT, native voxel size (params.voxel_um, 7.9 to 9.4 um)",
                       "labels": "uint16 winding id + 1 per sheet voxel, 0 gap",
                       "ink": "uint16 label of the sheet each ink voxel sits on, 0 none",
                       "ink_reach": "uint8 1 where the ink layer could reach (inked or not): score ink inside it "
                                    "(where reach is true)",
                       "ct_noink": "uint8 noink twin (where twin is true)",
                       "w4": "int8 signed offset from the winding centre surface in quarter voxels, recto (ink side) "
                             "positive, -128 off the sheet; its sign is the recto face and its gradient the sheet "
                             "normal (where w4 is true)"},
           "license": "Apache-2.0 (synthetic; no scroll data, except an optional label-free texture library)",
           "note": "Synthetic crops: an ink score on them is model output on synthetic data, never a reading."}
    if hard is not None:
        man["hard"] = {"weights": hard, "pool": HARD_POOL}
    pool = None
    stopped = False
    if workers <= 1:
        it = map(_scroll_job, jobs)
    else:
        import multiprocessing as mp
        pool = mp.get_context("fork").Pool(workers)
        it = pool.imap_unordered(_scroll_job, jobs)

    def results():
        """Finished scrolls as they come; with STOP_S, polled every 5 s so the stop holds even when nothing finishes
        (a stop checked only when a scroll finished could run past a batch job's timeout)."""
        nonlocal stopped
        k = 0
        while k < len(jobs):
            if stop_s is not None and time.time() - t0 > stop_s:
                stopped = True
                return
            if pool is None:
                yield next(it)
            else:
                try:
                    yield it.next(timeout=5)
                except mp.TimeoutError:
                    continue
            k += 1

    for k, r in enumerate(results(), 1):
        done.append(r)
        done.sort(key=lambda x: x["seed"])
        man.update(seconds=round(time.time() - t0, 1), n_crops=sum(len(x["crops"]) for x in done),
                   scroll_rows=done, complete=len(done) == len(jobs))
        _write_manifest(out, man)
        progress(f"PROGRESS {k}/{len(jobs)} seed {r['seed']}: {len(r['crops'])} crops in {r['seconds']} s")
    if pool is not None:
        (pool.terminate if stopped else pool.close)()
        pool.join()
    for f in os.listdir(out):                          # a stopped worker's unfinished file
        if f.endswith(".npz.partial"):
            os.remove(os.path.join(out, f))
    man["stopped_early"] = stopped
    man.setdefault("scroll_rows", [])
    man.setdefault("n_crops", 0)
    _write_manifest(out, man)
    return man


LEAK_BAND = (0.45, 0.55)       # leakcheck: a label-free geometry map's mean AUC must lie in this band
LEAK_SE = 2.5                  # ... widened to 0.5 +- LEAK_SE standard errors of the crop mean when that is wider


def _layers(mask, steps=8):
    """How many 6-neighbour erosions each voxel of MASK survives, up to STEPS (0 off the mask): depth inside it."""
    np = _np()
    m = np.asarray(mask, bool)
    depth = np.zeros(m.shape, np.int16)
    cur = m.copy()
    for _ in range(steps):
        depth += cur
        nxt = cur.copy()
        for ax in range(3):
            for sh in (1, -1):
                r = np.roll(cur, sh, ax)
                idx = [slice(None)] * 3
                idx[ax] = slice(0, 1) if sh == 1 else slice(-1, None)
                r[tuple(idx)] = False                  # no wrap-around at the crop edge
                nxt &= r
        cur = nxt
        if not cur.any():
            break
    return depth


def geometry_maps(labels):
    """Label-free maps of one crop that know the sheets but not the ink: outside the sheet (1 in the gaps), nearness
    to a sheet face (inside: minus depth; outside: depth into the gap), and z, y, x position."""
    np = _np()
    sheet = np.asarray(labels) > 0
    near = np.where(sheet, -_layers(sheet), _layers(~sheet)).astype(np.float64)
    zz, yy, xx = np.meshgrid(*(np.arange(n, dtype=np.float64) for n in sheet.shape), indexing="ij")
    return {"outside_sheet": (~sheet).astype(np.float64), "near_face": -near, "z": zz, "y": yy, "x": xx}


def zone_of(labels, ink, reach=None):
    """The scored voxels of a crop: REACH (the ink-eligible mask) when given; else the old zone labels > 0 | ink > 0,
    which leaks (see the module notes)."""
    np = _np()
    if reach is not None:
        return np.asarray(reach) > 0
    return (np.asarray(labels) > 0) | (np.asarray(ink) > 0)


def leak_rows(crops):
    """Per crop and geometry map, the rank AUC of inked against uninked voxels in the old zone and in ink_reach.
    CROPS: dicts with labels, ink and optionally reach. A crop without both classes in a zone gives no entry there."""
    np = _np()
    rows = []
    for c in crops:
        maps = geometry_maps(c["labels"])
        row = {}
        for zname, reach in (("old", None), ("reach", c.get("reach"))):
            if zname == "reach" and reach is None:
                continue
            zone = zone_of(c["labels"], c["ink"], reach)
            iv = np.asarray(c["ink"])[zone] > 0
            if not iv.any() or iv.all():
                continue
            row[zname] = {k: rank_auc(m[zone][iv], m[zone][~iv]) for k, m in maps.items()}
        rows.append(row)
    return rows


def leak_report(crops, band=LEAK_BAND, k_se=LEAK_SE):
    """The standing control: every geometry map's mean AUC inside ink_reach must lie in BAND, or within K_SE standard
    errors of 0.5 when that is wider (a position map's AUC swings with where each crop's letters fall), so a model
    that knows the sheets but not the ink cannot beat chance. The sheet maps vary little from crop to crop, so a
    sheet-geometry leak still fails. ok false on any map outside its allowance, or when a crop has no ink_reach (an
    old shard: rerender it with version 2)."""
    np = _np()
    rows = leak_rows(crops)
    out = {"band": list(band), "k_se": k_se, "crops": len(crops), "zones": {}}
    for zname in ("old", "reach"):
        got = [r[zname] for r in rows if zname in r]
        if got:
            vals = {k: np.array([g[k] for g in got], float) for k in got[0]}
            se = {k: float(v.std() / math.sqrt(len(v))) for k, v in vals.items()}
            out["zones"][zname] = {"scored": len(got),
                                   "mean_auc": {k: round(float(v.mean()), 4) for k, v in vals.items()},
                                   "se": {k: round(v, 4) for k, v in se.items()},
                                   "allow": {k: round(max(0.5 - band[0], band[1] - 0.5, k_se * se[k]), 4)
                                             for k in vals}}
    missing = sum(c.get("reach") is None for c in crops)
    rz = out["zones"].get("reach", {})
    bad = [k for k, v in rz.get("mean_auc", {}).items() if abs(v - 0.5) > rz["allow"][k]]
    out.update(missing_reach=missing, outside_band=bad,
               ok=bool(missing == 0 and "reach" in out["zones"] and not bad))
    return out


def load_shard(out):
    """The crops of a shard folder as dicts with seed, labels, ink and reach (None without ink_reach)."""
    np = _np()
    with open(os.path.join(out, "manifest.json")) as f:
        man = json.load(f)
    crops = []
    for r in man["scroll_rows"]:
        for c in r["crops"]:
            z = np.load(os.path.join(out, c["file"]))
            crops.append({"seed": r["seed"], "labels": z["labels"], "ink": z["ink"],
                          "reach": z["ink_reach"] if "ink_reach" in z.files else None})
    return crops


def check(out):
    """Every crop file named in OUT/manifest.json exists with its sha256 and holds consistent arrays."""
    np = _np()
    with open(os.path.join(out, "manifest.json")) as f:
        man = json.load(f)
    bad = []
    n = 0
    for r in man["scroll_rows"]:
        for c in r["crops"]:
            p = os.path.join(out, c["file"])
            if not os.path.exists(p) or _sha(p) != c["sha256"]:
                bad.append(c["file"])
                continue
            z = np.load(p)
            ct, lab, ink = z["ct"], z["labels"], z["ink"]
            ok = ct.shape == lab.shape == ink.shape == (c["crop"],) * 3 and ct.dtype == np.uint8
            ok = ok and set(np.unique(ink).tolist()) - {0} <= set(np.unique(lab).tolist())   # ink on crop sheets
            ok = ok and (("ct_noink" in z.files) == c["twin"]) and (("w4" in z.files) == c.get("w4", False))
            if ok and man.get("reach"):
                ok = "ink_reach" in z.files and z["ink_reach"].shape == ink.shape and not (
                    (ink > 0) & (z["ink_reach"] == 0)).any()
            if not ok:
                bad.append(c["file"])
            n += 1
    return {"ok": not bad, "checked": n, "bad": bad}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.ink3dsynth", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("config", help="print the sampled parameters of one scroll seed")
    c.add_argument("seed", type=int)
    s = sub.add_parser("shard", help="render crops of a run of scroll seeds into a folder")
    s.add_argument("out")
    s.add_argument("--first", type=int, required=True)
    s.add_argument("--scrolls", type=int, required=True)
    s.add_argument("--crops", type=int, default=4)
    s.add_argument("--crop", type=int, default=CROP)
    s.add_argument("--twin-share", type=float, default=0.5)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--w-share", type=float, default=0.0, help="share of crops that get the recto-side target w4")
    s.add_argument("--stop-s", type=float, help="stop after this many seconds, keeping finished scrolls")
    s.add_argument("--hard", nargs="?", const="default", help="pick boxes toward hard cases: 'default' or weights "
                   "such as contact=1,crush=1,bend=1,end=1 (off by default)")
    s.add_argument("--real", help="JSON file with library (path), nps (list) and source (scroll, volume, box): the real texture option; a source on a prize scroll is refused")
    k = sub.add_parser("check", help="check a shard folder against its manifest")
    k.add_argument("out")
    lk = sub.add_parser("leakcheck", help="the standing control: label-free sheet-geometry maps must score ink at "
                        "chance inside ink_reach (exit 1 otherwise, or on a shard without ink_reach)")
    lk.add_argument("out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "config":
            print(json.dumps(sample_scroll(a.seed), indent=1))
        elif a.cmd == "shard":
            real = None
            if a.real:
                with open(a.real) as f:
                    real = json.load(f)
            man = shard(a.out, a.first, a.scrolls, a.crops, a.crop, a.twin_share, a.workers, real,
                        w_share=a.w_share, stop_s=a.stop_s,
                        hard=None if a.hard is None else parse_hard(a.hard))
            print(json.dumps({k: man.get(k) for k in ("n_crops", "seconds", "first", "scrolls", "complete")}))
            return 0 if man.get("complete") else 75
        elif a.cmd == "check":
            r = check(a.out)
            print(json.dumps(r))
            return 0 if r["ok"] else 1
        elif a.cmd == "leakcheck":
            r = leak_report(load_shard(a.out))
            print(json.dumps(r, indent=1))
            return 0 if r["ok"] else 1
    except (SynthError, s2.SimError) as e:
        raise SystemExit(f"ink3dsynth: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
