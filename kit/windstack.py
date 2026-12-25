"""Stack audit of a set of windings: do the meshes, in the order of their names, lie one sheet apart about an axis?

A set of traced windings (turn0, turn1, ...) is often taken as a count: each name one sheet further out than the last.
Two traces of one sheet, swapped names or a missing winding break that count. This module checks it from mesh geometry
only (no CT, ink, label or prediction):

- per mesh, per z band and angle bin about the axis, the median distance of its vertices from the axis;
- for each consecutive pair in name order, over the bins both cover: the median radial step, the share of bins
  where the next winding lies outside, and the share where the two lie within `coincide_vox` of each other;
- NO_OVERLAP when the pair shares fewer than `min_bins` bins (a partial winding, not a failure: no step across
  that pair is judged);
- when fewer than `min_outside` of the shared bins put the next winding outside, or the median step is below
  `min_pitch` pitches: COINCIDENT if at least `max_coincide` of the bins lie within `coincide_vox` (one sheet traced
  twice, or a crossing), else OUT_OF_ORDER;
- otherwise by the median step in pitches: WIDE above `max_pitch` (a winding may be
  missing between them, so a step across them would count two), else ORDERED, or CONTACT when at least
  `max_coincide` of the bins touch (sheets pressed together in places but in order).

The stack passes when no pair is COINCIDENT, OUT_OF_ORDER or WIDE and at least one pair was judged. Without a given
pitch the spacing is the stack's own median step, so at least `min_steps` pairs must lie in order to measure it, and the
largest step may be at most `max_pitch` times the smallest. Even then a stack in which every step skips a winding looks
evenly spaced: only the true pitch can show that, and a given pitch that is too large hides it too. The thresholds were
set on synthetic stacks. The windings of failing pairs are listed under `excluded`.

    python -m kit windstack audit --meshes DIR --axis AXIS.json --names turn0,turn1,... [--bands z0:z1,...] [--out A.json]

AXIS.json is a list of [z, y, x] points (voxels of the meshes' frame). Meshes are villa tifxyz folders DIR/NAME with
x.tif, y.tif and z.tif. Model output, not a reading.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import _surfio

RULE = {"angle_bin_deg": 10.0, "min_vertices": 50, "min_bins": 12, "min_outside": 0.8, "min_pitch": 0.5,
        "max_pitch": 1.6, "coincide_vox": 5.0, "max_coincide": 0.2, "min_steps": 3}
CLASSES = ("ORDERED", "CONTACT", "NO_OVERLAP", "WIDE", "COINCIDENT", "OUT_OF_ORDER")
FAILING = ("WIDE", "COINCIDENT", "OUT_OF_ORDER")


class StackError(ValueError):
    pass


def _np():
    import numpy as np
    return np


def radial_bins(xyz, axis_zyx, bands, angle_bin_deg=RULE["angle_bin_deg"], min_vertices=RULE["min_vertices"]):
    """{(band index, angle bin): median radius} of one mesh's vertices (an (N, 3) array of x, y, z), the axis
    interpolated linearly in z from its points. Bands with fewer than min_vertices vertices are left out."""
    np = _np()
    xyz = np.asarray(xyz, float).reshape(-1, 3)
    ok = _valid(xyz)
    x, y, z = xyz[ok, 0], xyz[ok, 1], xyz[ok, 2]
    ax = np.asarray(axis_zyx, float)
    ax = ax[np.argsort(ax[:, 0])]
    out = {}
    for bi, (z0, z1) in enumerate(bands):
        m = (z >= z0) & (z <= z1)
        if int(m.sum()) < min_vertices:
            continue
        cy = np.interp(z[m], ax[:, 0], ax[:, 1])
        cx = np.interp(z[m], ax[:, 0], ax[:, 2])
        dy, dx = y[m] - cy, x[m] - cx
        r = np.hypot(dy, dx)
        th = np.floor((np.degrees(np.arctan2(dy, dx)) % 360.0) / angle_bin_deg).astype(int)
        for b in np.unique(th):
            out[(bi, int(b))] = float(np.median(r[th == b]))
    return out


def pair_stats(inner, outer, pitch, rule=None):
    """The class of one consecutive pair (inner then outer by name) from their radial bins."""
    np = _np()
    R = dict(RULE, **(rule or {}))
    keys = sorted(set(inner) & set(outer))
    rec = {"shared_bins": len(keys)}
    if len(keys) < R["min_bins"]:
        rec["class"] = "NO_OVERLAP"
        return rec
    d = np.array([outer[k] - inner[k] for k in keys])
    rec.update(median_step_vox=round(float(np.median(d)), 2), outside_share=round(float((d > 0).mean()), 4),
               coincide_share=round(float((np.abs(d) < R["coincide_vox"]).mean()), 4))
    rec["median_step_pitch"] = round(rec["median_step_vox"] / pitch, 3) if pitch else None
    outside = rec["outside_share"] >= R["min_outside"]
    step = rec["median_step_vox"] / pitch if pitch else None
    if not outside or step is None or step < R["min_pitch"]:
        rec["class"] = "COINCIDENT" if rec["coincide_share"] >= R["max_coincide"] else "OUT_OF_ORDER"
    elif step > R["max_pitch"]:
        rec["class"] = "WIDE"
    else:
        rec["class"] = "CONTACT" if rec["coincide_share"] >= R["max_coincide"] else "ORDERED"
    return rec


def audit(bins_by_name, names, pitch=None, rule=None):
    """The stack audit over windings in name order. pitch defaults to the median of the pairs' median steps where
    their outside share passes (the stack's own spacing); the stack then passes only if at least `min_steps` pairs lie
    in order and the steps are even. Returns a JSON-able record; `reason` says why `ok` is false."""
    np = _np()
    R = dict(RULE, **(rule or {}))
    names = [n for n in names if n in bins_by_name]
    given = pitch is not None
    if given and not (pitch > 0 and math.isfinite(pitch)):
        raise StackError("--pitch must be a positive number of voxels")
    if not given:
        steps = []
        for a, b in zip(names, names[1:]):
            keys = sorted(set(bins_by_name[a]) & set(bins_by_name[b]))
            if len(keys) >= R["min_bins"]:
                d = np.array([bins_by_name[b][k] - bins_by_name[a][k] for k in keys])
                if (d > 0).mean() >= R["min_outside"]:
                    steps.append(float(np.median(d)))
        pitch = float(np.median(steps)) if steps else None
    pairs = []
    for a, b in zip(names, names[1:]):
        pairs.append({"inner": a, "outer": b, **pair_stats(bins_by_name[a], bins_by_name[b], pitch, R)})
    bad = [p for p in pairs if p["class"] in FAILING]
    excluded = sorted({n for p in bad for n in (p["inner"], p["outer"])})
    counts = {c: sum(p["class"] == c for p in pairs) for c in CLASSES}
    in_order = counts["ORDERED"] + counts["CONTACT"]
    reason = None
    if bad:
        reason = f"{len(bad)} of {len(pairs)} pairs fail"
    elif pitch is None or not any(p["class"] != "NO_OVERLAP" for p in pairs):
        reason = "no pair could be compared"
    elif not given and in_order < R["min_steps"]:
        reason = (f"only {in_order} {'pair lies' if in_order == 1 else 'pairs lie'} in order, too few to measure the sheet spacing "
                  f"({R['min_steps']} needed): give --pitch")
    elif not given and max(steps) > R["max_pitch"] * min(steps):
        reason = (f"the steps run from {min(steps):.1f} to {max(steps):.1f} voxels, too uneven to take the sheet spacing "
                  "from them: give --pitch")
    return {"rule": R, "pitch_vox": None if pitch is None else round(pitch, 3), "pitch_given": given, "windings": names,
            "bins": {n: len(bins_by_name[n]) for n in names}, "pairs": pairs, "counts": counts,
            "ok": reason is None, "reason": reason, "excluded": excluded}


def read_tifxyz(folder):
    """An (N, 3) array of x, y, z from a villa tifxyz folder. The first page of each TIFF is read, as VC3D does; a file
    cut short is refused."""
    np = _np()
    from .meshqa import read_tiff_page
    grids = []
    for c in "xyz":
        f = Path(folder) / f"{c}.tif"
        try:
            grids.append(np.asarray(read_tiff_page(f)[0], float))
        except OSError:
            raise
        except Exception as exc:  # noqa: BLE001 - tifffile and its codecs raise several types
            raise StackError(f"{f}: cannot read ({type(exc).__name__}: {exc})") from exc
    if not grids[0].shape == grids[1].shape == grids[2].shape:
        raise StackError(f"{folder}: x, y and z tifs differ in shape")
    return np.stack([g.ravel() for g in grids], axis=1)


def _valid(xyz):
    np = _np()
    return np.all(np.isfinite(xyz), axis=1) & (xyz[:, 0] > 0) & (xyz[:, 2] > 0)


def parse_bands(text):
    try:
        bands = [tuple(float(v) for v in part.split(":")) for part in str(text).split(",") if part.strip()]
    except ValueError:
        bands = []
    if not bands or any(len(b) != 2 or not b[0] <= b[1] for b in bands):
        raise StackError("--bands is z0:z1,z0:z1 with z0 <= z1")
    return bands


def build_parser(ap):
    sub = ap.add_subparsers(dest="windstack_cmd", required=True)
    s = sub.add_parser("audit", help="radial order of a winding stack about an axis")
    s.add_argument("--meshes", required=True, help="folder holding one tifxyz folder per winding")
    s.add_argument("--axis", required=True, help="JSON list of [z, y, x] axis points")
    s.add_argument("--names", required=True, help="comma-separated winding names in order")
    s.add_argument("--bands", help="z0:z1,... (default: the axis points' z span as one band, "
                                      "or the meshes' for an axis of one height)")
    s.add_argument("--pitch", type=float, help="sheet pitch in voxels (default: the stack's own)")
    s.add_argument("--out", help="write the full record here as JSON")
    s.add_argument("--overwrite", action="store_true", help="replace an existing --out file")
    return ap


def load_axis(path):
    """The axis points of a JSON list of [z, y, x]."""
    try:
        axis = [[float(v) for v in p] for p in json.loads(Path(path).read_text())]
    except (ValueError, TypeError) as exc:
        raise StackError(f"{path}: not a JSON list of [z, y, x] points ({exc})") from exc
    if not axis or any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in axis):
        raise StackError(f"{path}: not a JSON list of [z, y, x] points")
    return axis


def cmd_windstack(a):
    try:
        return _run(a)
    except (StackError, OSError) as exc:
        print(f"kit windstack: {exc}", file=sys.stderr)
        return 2


def _run(a):
    np = _np()
    names = [n.strip() for n in a.names.split(",") if n.strip()]
    missing = [n for n in names if not (Path(a.meshes) / n).is_dir()]
    if missing:
        raise StackError(f"no folder under {a.meshes} for: {', '.join(missing)}")
    if len(names) < 2 or len(set(names)) < len(names):
        raise StackError("--names needs at least two different winding names")
    if a.pitch is not None and not (a.pitch > 0 and math.isfinite(a.pitch)):
        raise StackError("--pitch must be a positive number of voxels")
    try:
        _surfio.check_outputs([a.out], [a.axis, *(Path(a.meshes) / n for n in names)], a.overwrite)
    except _surfio.OutputError as exc:
        raise StackError(str(exc)) from None
    axis = load_axis(a.axis)
    bands = parse_bands(a.bands) if a.bands else None
    points = {n: read_tifxyz(Path(a.meshes) / n) for n in names}
    for n, p in points.items():
        if not _valid(p).any():
            raise StackError(f"{Path(a.meshes) / n}: no valid vertex")
    if bands is None:
        zs = [p[0] for p in axis]
        if min(zs) == max(zs):                   # an axis of one height would judge that height alone
            zs = [float(f(p[_valid(p), 2])) for p in points.values() for f in (np.min, np.max)]
        bands = [(min(zs), max(zs))]
    bins = {n: radial_bins(p, axis, bands) for n, p in points.items()}
    rec = audit(bins, names, a.pitch)
    rec["bands"] = [list(b) for b in bands]
    if a.out:
        Path(a.out).write_text(json.dumps(rec, indent=1))
    print(json.dumps({"ok": rec["ok"], "reason": rec["reason"], "pitch_vox": rec["pitch_vox"],
                      "counts": rec["counts"], "excluded": rec["excluded"]}))
    return 0 if rec["ok"] else 1


def main(argv=None):
    return cmd_windstack(build_parser(argparse.ArgumentParser(prog="kit windstack")).parse_args(argv))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
