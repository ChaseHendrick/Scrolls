"""On-sheet rule version 2, the margin bar: `python -m kit.onsheetv2 check SURFACE --volume PRED`.

Why it exists. kit.onsheet (rule version 1) passes a winding when it is seated at least 0.70 and both half-spacing
controls are at most 0.40. That control cap can turn away a good winding: the controls run high where neighbouring
sheets are close, even when the winding itself is seated. Version 2 keeps the seated bar and replaces the cap with a
margin: seated at least SEAT_MIN and seated minus the larger control at least MARGIN_MIN.

The bar is fitted. MARGIN_MIN 0.20 was set on the same 8 published windings, and all 8 pass it, so that pass says
nothing about how well the bar works. Those shares were measured on another vertex sample than the
default seed now draws. The bar is not confirmed on any other windings.

This module reuses kit.onsheet's measurement byte for byte and changes only the verdict, so the version 1 verdict is
reported beside the version 2 one.

Model output: a seated winding lies where the surface prediction marks papyrus; not a reading and not evidence of ink.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from kit import onsheet, vc3d_io

VERSION = 2
SEAT_MIN = onsheet.SEAT_MIN      # 0.70, unchanged
MARGIN_MIN = 0.20                # fitted to 8 published windings, not confirmed on others
RULE = dict(onsheet.RULE, version=VERSION, margin_min=MARGIN_MIN, control_max=None,
            measured_by=f"kit.onsheet rule version {onsheet.VERSION}")


def verdict(rec, seat_min=SEAT_MIN, margin_min=MARGIN_MIN, min_inside=onsheet.MIN_INSIDE):
    """PASS, FAIL or VOID with the reason, for one winding record of kit.onsheet.check."""
    if rec.get("inside_share") is None or rec["inside_share"] < min_inside:
        return "VOID", f"under {min_inside:.0%} of the sampled vertices are inside the volume"
    if rec.get("spacing_l0") is None:
        return "VOID", "no sheet spacing could be measured along the normals"
    if rec.get("seated") is None or rec.get("displaced_plus") is None or rec.get("displaced_minus") is None:
        return "VOID", "no seated share or control was measured"
    if not all(math.isfinite(rec[k]) for k in ("inside_share", "seated", "displaced_plus", "displaced_minus")):
        return "VOID", "a share is not a finite number"
    ctl = max(rec["displaced_plus"], rec["displaced_minus"])
    margin = rec["seated"] - ctl
    if rec["seated"] >= seat_min and margin >= margin_min - 1e-9:
        return "PASS", f"seated {rec['seated']:.2f} >= {seat_min}, margin {margin:.2f} >= {margin_min}"
    return "FAIL", (f"seated {rec['seated']:.2f} (bar {seat_min}), margin {margin:.2f} over control {ctl:.2f} "
                    f"(bar {margin_min})")


def _check_numbers(r):
    """Refuse a winding record whose shares or spacing no measurement could give; None means not measured."""
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    for k in ("inside_share", "seated", "displaced_plus", "displaced_minus"):
        if r.get(k) is not None and not (number(r[k]) and 0 <= r[k] <= 1):
            raise onsheet.OnSheetError(f"winding {r.get('winding')}: {k} {r[k]!r} is not a share from 0 to 1")
    if r.get("spacing_l0") is not None and not (number(r["spacing_l0"]) and r["spacing_l0"] > 0):
        raise onsheet.OnSheetError(f"winding {r.get('winding')}: spacing_l0 {r['spacing_l0']!r} is not a finite length")


def rejudge(rec):
    """A kit.onsheet record (version 1) judged again under version 2; the measurement is not repeated."""
    if not isinstance(rec, dict) or not isinstance(rec.get("windings"), list):
        raise onsheet.OnSheetError("not a kit.onsheet record (no windings)")
    old = rec.get("rule") or {}
    if old.get("version", onsheet.VERSION) != onsheet.VERSION:
        raise onsheet.OnSheetError(f"the record is already judged under rule version {old['version']}")
    rows = []
    for r in rec["windings"]:
        r2 = dict(r)
        _check_numbers(r2)
        r2["verdict_v1"], r2["why_v1"] = r.get("verdict"), r.get("why")
        if r.get("verdict") == "VOID" and r.get("seated") is None:
            r2["verdict"], r2["why"] = r["verdict"], r["why"]
        else:
            r2["verdict"], r2["why"] = verdict(r2)
        rows.append(r2)
    rule = {**old, **RULE, **{k: old[k] for k in ("per_winding", "seed") if k in old}}
    out = dict(rec, rule=rule, windings=rows, passing=[r["winding"] for r in rows if r["verdict"] == "PASS"])
    out["counts"] = {v: sum(r["verdict"] == v for r in rows) for v in ("PASS", "FAIL", "VOID")}
    out["counts_v1"] = {v: sum(r["verdict_v1"] == v for r in rows) for v in ("PASS", "FAIL", "VOID")}
    return out


def check(surface, volume, level=1, per_winding=onsheet.PER_WINDING, only=None, say=None, cache=96, workers=8):
    rec = rejudge(onsheet.check(surface, volume, level, per_winding, only, cache=cache, workers=workers))
    if say:
        for r in rec["windings"]:
            say(f"winding {r['winding']}: {r['verdict']} (v1 {r['verdict_v1']}) seated {r['seated']} "
                f"controls {r['displaced_plus']} {r['displaced_minus']}")
    return rec


def _summary(rec):
    c, c1 = rec["counts"], rec["counts_v1"]
    return (f"{c['PASS']} PASS, {c['FAIL']} FAIL, {c['VOID']} VOID of {len(rec['windings'])} windings "
            f"(rule v1: {c1['PASS']} PASS); spacing {rec.get('spacing_l0')} level-0 voxels")


def _build_parser():
    ap = argparse.ArgumentParser(prog="python -m kit.onsheetv2", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="measure with kit.onsheet and judge every winding under rule version 2")
    c.add_argument("surface", help="a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns)")
    c.add_argument("--volume", required=True, help="the surface prediction zarr (URL or folder) without the level")
    c.add_argument("--level", type=int, default=1, help="the level read (default 1)")
    c.add_argument("--per-winding", type=int, default=onsheet.PER_WINDING,
                   help=f"vertices sampled per winding (default {onsheet.PER_WINDING})")
    c.add_argument("--windings", help="comma-separated winding ids (default all)")
    r = sub.add_parser("rejudge", help="judge a saved kit.onsheet record again under rule version 2 (no reads)")
    r.add_argument("record", help="a kit.onsheet --out JSON")
    for p in (c, r):
        p.add_argument("--out", help="write the record here as JSON")
        p.add_argument("--json", action="store_true", help="print the record as JSON")
    return ap


def main(argv=None):
    a = _build_parser().parse_args(argv)
    try:
        if a.cmd == "rejudge":
            onsheet.check_out(a.out, [a.record])
            rec = rejudge(json.loads(Path(a.record).read_text()))
        else:
            onsheet.check_out(a.out, vc3d_io.tifxyz_files(a.surface), a.volume)
            only = onsheet.windings_arg(a.windings)
            rec = check(a.surface, a.volume, a.level, a.per_winding, only,
                        say=None if a.json else (lambda m: print(m, flush=True)))
        if a.out:
            onsheet.write_record(rec, a.out)
    except Exception as e:  # noqa: BLE001 - a traceback would exit 1, which here means "no winding passed"
        print(f"refused: {e if isinstance(e, onsheet.OnSheetError) else f'{type(e).__name__}: {e}'}", file=sys.stderr)
        return 2
    print(json.dumps(rec, indent=1) if a.json else _summary(rec))
    return 0 if rec["passing"] else 1


if __name__ == "__main__":
    sys.exit(main())
