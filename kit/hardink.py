#!/usr/bin/env python3
"""hardink: 3D ink training crops of ScrollSim Hard Cases (crushed, touching and folded sheets) with exact truth.

kit.hardcases ("ScrollSim Hard Cases") builds exact 3D sheet layouts as functions of position: folds that keep one
sheet id round the fold (hairpin, tight_u, tight_bend), accordions, crushed mush, pressed contact patches,
delamination, cracks and the scroll's ragged edge. It has no ink. This module gives each layout a page: an in-sheet
coordinate (arc length along the sheet, exact round a fold, else the along-stack coordinate) plus z, and paints
kit.scrollsim2's ink on each sheet's recto face with scrollsim2's own page model (Scroll2._ink and ink_cover,
called on an InkPage, not copied: columns of lines of glyphs from the same atlas) and its layer model (a deposit of ink_um on the face and
an absorbed layer ink_depth_um inside it, density 1 + ink_rho, fibre texture partly replaced by a grain; the exact
partial volume scrollsim2.ink_share). The ink parameters are drawn by kit.ink3dsynth.ink_draws, the same draws as
ink3dsynth's scrolls. The CT comes from kit.hardcases.render, with the ink painted before the scan blur; the noink
twin is the same render without the ink (same seed, same geometry, same noise), so the two differ only near ink.

Each crop is written in kit.ink3dsynth's format, so anything that reads ink3dsynth shards reads it unchanged:

- `ct` (uint8, z y x), `ct_noink` (uint8, on a share of crops), `labels` (uint16 sheet id plus 1, 0 in gaps and air);
- `ink` (uint16): at each voxel the ink reaches, the label of the sheet whose recto face it lies on, taken from the
  layout (not from the nearest sheet voxel), so where two sheets touch the ink stays on its own sheet;
- `w4` (int8): signed offset from the sheet's centre surface in quarter voxels, recto side positive, -128 off sheets;
- manifest.json with `scroll_rows[].crops[]` rows as ink3dsynth writes them, plus the hard-case fields (kind,
  contact share, fold share, crushed share, ink voxels in contact zones).

The recto side is one face of each sheet throughout the layout (its sign is drawn per crop), so a folded sheet's
ink stays on one physical face round the fold. Spirals are left out: their along-sheet coordinate jumps at the
branch cut.

Everything here is synthetic. An ink score on these crops is model output on synthetic data, never a reading; the
ink layer is uncalibrated (docs/tools/scrollsim2.md).

    python -m kit.hardink crop hairpin 3 OUT.npz [--crop 128]        one crop of one kind and seed
    python -m kit.hardink shard OUT --first 0 --crops 9 [--crop 256] [--workers 2] [--twin-share 1] [--kinds ...]
    python -m kit.hardink check OUT                                  as kit.ink3dsynth check
"""
import argparse
import json
import math
import os
import sys
import time

from . import hardcases as hc
from . import ink3dsynth as i3
from . import scrollsim2 as s2

VERSION = 1
KINDS = ("plain", "hairpin", "tight_u", "tight_bend", "accordion", "mush", "delamination", "crack", "edge")
# Mostly folds, crushing and contacts; plain stacks only with their contact and crushed-patch extras.
RECIPE = {"plain": 0.06, "hairpin": 0.14, "tight_u": 0.14, "tight_bend": 0.12, "accordion": 0.12, "mush": 0.12,
          "delamination": 0.08, "crack": 0.10, "edge": 0.12}
EXTRAS = {"contact": 0.6, "crushed_patch": 0.35, "inclusions": 0.25, "debris": 0.25}
FOLDS = ("hairpin", "tight_u", "tight_bend", "accordion")
PAGE_Z = 4096.0        # the page height the layout of lines is laid out on; each crop sees a random part of it
S_BASE = 1.0e6         # added to every in-sheet coordinate so the page coordinate stays positive
SHEET_STEP = 0.381966  # each sheet's page starts this share of a column period on from the last one's
SLAB = 32              # z slab of the raster (memory)
MIN_SHEET = 0.08       # least sheet share of a crop


class HardInkError(ValueError):
    pass


def _np():
    import numpy as np
    return np

INK_KEYS = tuple(k for k in s2.EXTRA if k.startswith("ink_"))   # the ink writer's parameters


class InkPage:
    """scrollsim2's ink model and page on a page of height Z, through Scroll2's own methods (_ink builds the atlas,
    layout numbers, thicknesses in voxels and grain; ink_cover gives the coverage at sheet coordinates s and z).
    kit/scrollsim2.py's code is used here unchanged rather than moved."""
    _ink = s2.Scroll2._ink
    ink_cover = s2.Scroll2.ink_cover

    def __init__(self, p, Z=PAGE_Z, s_end=1e18):
        self.p2, self.Z, self.s_end, self._inkc = p, float(Z), float(s_end), None

    def model(self):
        return self._ink()


def sample_ink(seed):
    """(P, page): the scrollsim2 ink parameters of crop SEED (ink3dsynth.ink_draws at the Hard Cases voxel size,
    checked by scrollsim2.params) and the page placement: recto sign, z and s shifts."""
    np = _np()
    rng = np.random.default_rng([int(seed), 4201])
    over = dict(i3.ink_draws(rng), seed=int(seed), voxel_um=hc.VOXEL_UM)
    p = s2.params(over)
    period = float(p["ink_col"]) + float(p["ink_gap"])
    page = {"recto": 1 if rng.random() < 0.5 else -1, "z_shift": float(rng.uniform(0, PAGE_Z / 2)),
            "s_shift": float(rng.uniform(0, 4 * period)), "period": period}
    return p, page


def paint(lay, r, pg, page, twin=False):
    """Ink of layout LAY on its raster R (hardcases.raster with extra=True): a dict with `ink` (uint16 label of the
    sheet whose recto face each inked voxel lies on), `deposit` and `depth` (coverage times partial volume, for
    hardcases.render), `grain`, and `w` (float32 signed offset from the voxel's own sheet centre, recto positive, NaN
    off sheets). The ink sits on sheet j where the voxel's slab [face - depth, face + deposit] of sheet j reaches it,
    the sheet is there (sheet_gone), and the page's coverage is 0.5 or more; of two sheets the nearer face wins."""
    np = _np()
    c = pg.model()
    f, gm, k, grad = r["f"], r["gmag"], r["k"], r["grad"]
    shape = f.shape
    lv, th = lay.levels, lay.thick
    n = len(lv)
    z, y, x = (np.broadcast_to(v, shape) for v in r["zyx"])
    s = np.broadcast_to(r["s"], shape)
    nrm = np.abs(grad) / gm
    a = nrm[2]                                   # the voxel's extent along the normal: x edge, and y plus z edges
    b = nrm[1] + nrm[0]
    ext = 0.5 * (a + b)
    side = float(page["recto"])
    T, D = c["th"], c["dep"]
    opening = r["opening"]
    deposit = np.zeros(shape)
    depth = np.zeros(shape)
    grain = np.zeros(shape)
    ink = np.zeros(shape, np.uint16)
    best = np.full(shape, np.inf)
    for dk in (-1, 0, 1):
        jj = k + dk
        ok = (jj >= 0) & (jj < n)
        j = np.clip(jj, 0, n - 1)
        w = side * (f - lv[j]) / gm
        face = th[j] / 2
        touch = ok & (w - ext < face + T) & (w + ext > face - D) & ~opening
        if not touch.any():
            continue
        touch &= ~hc.sheet_gone(lay, r["m"], j, z, y, x)
        t = np.flatnonzero(touch)
        if not len(t):
            continue
        jt = j.ravel()[t]
        st = s.ravel()[t] + S_BASE + page["s_shift"] + jt * SHEET_STEP * page["period"]
        zt = z.ravel()[t] + page["z_shift"]
        cov = pg.ink_cover(st, zt)
        wt, at, bt, ft = w.ravel()[t], a.ravel()[t], b.ravel()[t], face.ravel()[t]
        if c["paint"] and not twin:
            if T > 0:
                deposit.ravel()[t] += cov * s2.ink_share(np, wt, ft, ft + T, at, bt)
            if D > 0:
                dsh = cov * s2.ink_share(np, wt, ft - D, ft, at, bt)
                depth.ravel()[t] += dsh
                if c["grain"] is not None:
                    g = c["grain"]
                    grain.ravel()[t] = g[np.mod(np.rint(zt).astype(np.int64), g.shape[0]),
                                         np.mod(np.rint(st).astype(np.int64), g.shape[1])]
        dist = np.abs(wt - ft)
        hit = (cov >= 0.5) & (dist < best.ravel()[t])
        th_ = t[hit]
        ink.ravel()[th_] = (jt[hit] + 1).astype(np.uint16)
        best.ravel()[th_] = dist[hit]
    sheet = r["sheet"] > 0
    w_own = np.where(sheet, side * (f - lv[k]) / gm, np.nan).astype(np.float32)
    return {"ink": ink, "deposit": np.minimum(deposit, 1.0), "depth": np.minimum(depth, 1.0), "grain": grain,
            "w": w_own}


def _layout(seed, crop, kinds=None):
    """(kind, layout seed, Layout) of crop SEED: a kind from RECIPE (or KINDS), retried on a refused layout."""
    np = _np()
    recipe = {k: v for k, v in RECIPE.items() if kinds is None or k in kinds}
    if not recipe:
        raise HardInkError(f"no kind left from {kinds!r}; one of {', '.join(KINDS)}")
    for attempt in range(20):
        rng = np.random.default_rng([int(seed), attempt, 4202])
        names = sorted(recipe)
        pr = np.array([recipe[k] for k in names], float)
        kind = names[int(rng.choice(len(names), p=pr / pr.sum()))]
        ls = int(rng.integers(1 << 31))
        try:
            lay = hc.Layout(kind, ls, size=(crop,) * 3, extras=EXTRAS)
        except hc.SimError:
            continue
        return kind, ls, lay
    raise HardInkError(f"crop {seed}: no valid layout after 20 tries")


def make_crop(seed, crop=128, twin=True, kinds=None, kind=None):
    """The arrays and facts of one hard-case crop: (arrs, info). arrs has ct, labels, ink, w4 and with TWIN ct_noink;
    info has the kind, layout record, ink parameters and the per-voxel masks the manifest row counts."""
    np = _np()
    if kind is not None:
        if kind not in KINDS:
            raise HardInkError(f"kind {kind!r} is not one of {', '.join(KINDS)}")
        ls = int(seed)
        lay = hc.Layout(kind, ls, size=(crop,) * 3, extras=EXTRAS)
    else:
        kind, ls, lay = _layout(seed, crop, kinds)
    p, page = sample_ink(seed)
    pg = InkPage(p)
    c = pg.model()
    keys = ("sheet", "q", "air", "crack", "opening", "crushed", "zone")
    parts = {k: [] for k in keys + ("ink", "deposit", "depth", "grain", "w")}
    for z0 in range(0, crop, SLAB):
        dz = min(SLAB, crop - z0)
        r = hc.raster(lay, "vol", (z0, 0, 0), (dz, crop, crop), extra=True)
        pi = paint(lay, r, pg, page)
        for k_ in keys:
            parts[k_].append(r[k_])
        for k_ in ("ink", "deposit", "depth", "grain", "w"):
            parts[k_].append(pi[k_])
        del r, pi
    R = {k_: np.concatenate(v) for k_, v in parts.items()}
    labels = R["sheet"].astype(np.uint16)
    ink = R["ink"]
    present = np.unique(labels)
    ink[~np.isin(ink, present)] = 0                    # ink of a sheet with no voxel in the crop (its edge)
    if c["paint"] and (R["deposit"].any() or R["depth"].any()):
        ink_r = {"deposit": R["deposit"], "depth": R["depth"], "grain": R["grain"], "rho": c["rho"], "tex": c["tex"]}
    else:
        ink_r = None
    ct = hc.render(R, ls, crushed=lay.crushed, inclusions=lay.inclusions, debris=lay.debris, ink=ink_r)
    w = R["w"]
    arrs = {"ct": ct, "labels": labels, "ink": ink,
            "w4": np.where(np.isfinite(w), np.clip(np.rint(w * 4), -127, 127), -128).astype(np.int8)}
    if twin:
        arrs["ct_noink"] = hc.render(R, ls, crushed=lay.crushed, inclusions=lay.inclusions, debris=lay.debris)
    info = {"kind": kind, "kind_name": hc.kind_name(lay), "layout_seed": ls, "layout": lay.describe(),
            "ink_params": {k_: p[k_] for k_ in INK_KEYS}, "page": page, "zone": R["zone"],
            "crushed": R["crushed"], "touched": (R["deposit"] > 0) | (R["depth"] > 0), "air": R["air"]}
    return arrs, info


def crop_row(arrs, info):
    """The manifest row of one crop (no file fields): ink3dsynth's crop fields plus the hard-case counts."""
    np = _np()
    lab, ink = arrs["labels"], arrs["ink"]
    sheet = lab > 0
    ns = max(int(sheet.sum()), 1)
    zone = info["zone"]
    contact = (zone & hc.ZONES["contact"]) > 0
    fold = (zone & hc.ZONES["fold"]) > 0
    rows = i3.winding_rows(lab, ink)
    inked = ink > 0
    kind = info["kind"]
    return {"box_zyx": [0, 0, 0], "crop": int(lab.shape[0]),
            "sheet_share": round(float(sheet.mean()), 5), "ink_share": round(float(inked.mean()), 6),
            "contact_share": round(float((contact & sheet).sum() / ns), 4),
            "has_end": bool(kind == "edge" or (kind == "crack" and bool(info["air"].any()))),
            "windings": rows, "inked_windings": sum(1 for r in rows if r["ink_vox"] > 0),
            "twin": "ct_noink" in arrs, "w4": "w4" in arrs,
            "paired_auc": (i3.paired_auc(arrs["ct"], arrs["ct_noink"], ink, lab) if "ct_noink" in arrs else None),
            "hard": {"kind": kind, "kind_name": info["kind_name"],
                     "fold_share": round(float((fold & sheet).sum() / ns), 4),
                     "fold_present": bool(kind in FOLDS and (fold & sheet).any()),
                     "crushed_share": round(float(((info["crushed"] > 0) & sheet).sum() / ns), 4),
                     "ink_in_contact": int((inked & contact).sum()),
                     "ink_in_fold": int((inked & fold).sum()),
                     "ink_off_own_sheet": int((inked & sheet & (lab != ink)).sum())}}


def _crop_job(args):
    seed, out, crop, twin, kinds = args
    t = time.time()
    arrs, info = make_crop(seed, crop, twin, kinds)
    np = _np()
    name = f"h{seed:06d}.npz"
    tmp = os.path.join(out, name + ".partial")
    with open(tmp, "wb") as f:
        np.savez_compressed(f, **arrs)
    os.replace(tmp, os.path.join(out, name))
    row = {"file": name, "seed": int(seed), "index": 0, **crop_row(arrs, info),
           "sha256": i3._sha(os.path.join(out, name)), "seconds": round(time.time() - t, 2)}
    return {"seed": int(seed), "params": {"kind": info["kind"], "layout": info["layout"], "page": info["page"],
                                          "ink": info["ink_params"]},
            "crops": [row], "seconds": row["seconds"]}


def shard(out, first, crops, crop=i3.CROP, twin_share=1.0, workers=1, kinds=None, progress=print):
    """CROPS hard-case crops of seeds FIRST on, one layout each, into OUT with an ink3dsynth-format manifest."""
    np = _np()
    if crop > i3.CROP:
        raise HardInkError(f"the prize's crops are at most {i3.CROP}^3")
    if kinds is not None:
        bad = [k for k in kinds if k not in KINDS]
        if bad:
            raise HardInkError(f"unknown kinds {bad}; one of {', '.join(KINDS)}")
    os.makedirs(out, exist_ok=True)
    s2.single_thread_blas()
    rng = np.random.default_rng([int(first), 4203])
    jobs = [(first + i, out, crop, bool(rng.random() < twin_share), kinds) for i in range(crops)]
    t0 = time.time()
    man = {"tool": "hardink", "version": VERSION, "ink3dsynth_version": i3.VERSION,
           "code_sha256": i3._sha(__file__), "hardcases_code_sha256": i3._sha(hc.__file__),
           "scrollsim2_code_sha256": s2.code_sha256(), "first": first, "scrolls": crops, "crops_per_scroll": 1,
           "crop": crop, "twin_share": twin_share, "w_share": 1.0, "kinds": list(kinds or sorted(RECIPE)),
           "recipe": RECIPE, "extras": EXTRAS, "complete": False, "texture_scans": [],
           "reserved_scans_used": "none: no real data used",
           "targets": {"ct": f"uint8 CT, {hc.VOXEL_UM} um voxels (ScrollSim Hard Cases physics render)",
                       "labels": "uint16 sheet id + 1 per sheet voxel, 0 gap and air; a folded sheet keeps one id",
                       "ink": "uint16 label of the sheet whose recto face each ink voxel lies on, 0 none",
                       "ct_noink": "uint8 noink twin (where twin is true)",
                       "w4": "int8 signed offset from the sheet centre surface in quarter voxels, recto (ink side) "
                             "positive, -128 off the sheet"},
           "license": "Apache-2.0 (synthetic; no scroll data)",
           "note": "Synthetic crops: an ink score on them is model output on synthetic data, never a reading."}
    done = []
    if workers <= 1:
        it = map(_crop_job, jobs)
        pool = None
    else:
        import multiprocessing as mp
        pool = mp.get_context("fork").Pool(workers)
        it = pool.imap_unordered(_crop_job, jobs)
    for k, r in enumerate(it, 1):
        done.append(r)
        done.sort(key=lambda x: x["seed"])
        man.update(seconds=round(time.time() - t0, 1), n_crops=len(done), scroll_rows=done,
                   complete=len(done) == len(jobs))
        i3._write_manifest(out, man)
        progress(f"PROGRESS {k}/{len(jobs)} seed {r['seed']} {r['params']['kind']}: {r['seconds']} s")
    if pool is not None:
        pool.close()
        pool.join()
    man.setdefault("scroll_rows", [])
    man.setdefault("n_crops", 0)
    i3._write_manifest(out, man)
    return man


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.hardink", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crop", help="one crop of one kind and seed")
    c.add_argument("kind", choices=KINDS)
    c.add_argument("seed", type=int)
    c.add_argument("out")
    c.add_argument("--crop", type=int, default=128)
    s = sub.add_parser("shard", help="hard-case crops into a folder, ink3dsynth format")
    s.add_argument("out")
    s.add_argument("--first", type=int, required=True)
    s.add_argument("--crops", type=int, required=True)
    s.add_argument("--crop", type=int, default=i3.CROP)
    s.add_argument("--twin-share", type=float, default=1.0)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--kinds", help="comma-separated kinds (default: all of " + ",".join(KINDS) + ")")
    k = sub.add_parser("check", help="check a shard folder against its manifest (kit.ink3dsynth check)")
    k.add_argument("out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "crop":
            arrs, info = make_crop(a.seed, a.crop, True, kind=a.kind)
            np = _np()
            np.savez_compressed(a.out, **arrs)
            row = crop_row(arrs, info)
            print(json.dumps({k_: row[k_] for k_ in ("sheet_share", "ink_share", "contact_share", "inked_windings",
                                                    "paired_auc", "hard")}))
        elif a.cmd == "shard":
            kinds = [x for x in a.kinds.split(",") if x] if a.kinds else None
            man = shard(a.out, a.first, a.crops, a.crop, a.twin_share, a.workers, kinds)
            print(json.dumps({k_: man.get(k_) for k_ in ("n_crops", "seconds", "first", "complete")}))
            return 0 if man.get("complete") else 75
        elif a.cmd == "check":
            r = i3.check(a.out)
            print(json.dumps(r))
            return 0 if r["ok"] else 1
    except (HardInkError, hc.SimError, s2.SimError, i3.SynthError) as e:
        raise SystemExit(f"hardink: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
