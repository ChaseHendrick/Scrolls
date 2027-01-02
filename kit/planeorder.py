"""Plane order in an ink map's metadata: which layer order of a surface volume a map was made in, and how that order
was chosen.

A surface volume is a stack of layers sampled along the surface normal. An ink model reads a window of those layers
in an order; villa puts its two orders in the prediction file names of its folder mode, `_forward_` (the layers as
stored) and `_reverse_` (the last layer first). A file name does not say how the order was chosen, and a map under
another name says neither. This module defines one block, `plane_order`, kept in two places beside the map:

  SEGDIR/ink-detections.json   each record of this list of ink maps (kit.villafmt writes it) may carry `plane_order`
  SEGDIR/preds/NAME.tif.json   a sidecar beside a villa prediction file, {"plane_order": {...}}

The block (spec: docs/standards/plane-order.md):

  {"order": "forward" | "reversed",              the layer order chosen for the map to read, against the stored stack
   "chosen_by": "labels" | "without-labels" | "both" | "assumed",
   "labels": {"auc_forward": F, "auc_reversed": R, "source": "...", "pixels": N},          for labels or both
   "without_labels": {"method": "...", "forward": A, "reversed": B, "higher_is_ink": true,
                  "source": "..."},                                                       for without-labels or both
   "model": "...", "layers": [START, END], "decided_utc": "YYYY-MM-DDTHH:MM:SSZ"}

Rules `check` applies (errors refuse; warnings are shown):
  - order and chosen_by take the values above; model is named; layers is [start, end) with start < end.
  - labels: both AUCs in [0, 1]; the order is the one with the higher AUC. Within MARGIN (0.02) the choice is a
    warning, "undecided", since one label set cannot tell the orders apart there.
  - without_labels: a named method and two finite scores; the order is the one its scores prefer.
  - both: the two must agree; when they disagree the record is refused.
  - assumed: allowed, with a warning that nothing checked the order.
  - a villa-named prediction file whose name says the other direction gets a warning: that file is the control.
  - every record and every preds/*.tif needs a block; one without is reported as missing.

    python -m kit.planeorder check SEGDIR [--json]
    python -m kit.planeorder set SEGDIR MAP --order forward --chosen-by labels --auc-forward 0.71 --auc-reversed 0.52
        --labels-source PATH --model NAME --layers 10 27 [--check-method M --check-forward A --check-reversed B]
    python -m kit.planeorder template

Model output metadata, not a reading. Standard library only, apart from kit.villafmt for its file helpers.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

ORDERS = ("forward", "reversed")
CHOSEN = ("labels", "without-labels", "both", "assumed")
MARGIN = 0.02
VILLA_DIR = {"forward": "forward", "reverse": "reversed"}
SIDECAR = ".json"
SPEC = "docs/standards/plane-order.md"


class PlaneOrderError(ValueError):
    pass


def _finite(v):
    try:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except OverflowError:                # an integer too large for a float
        return False


def _say(text, file=None):
    """Print text; what the output's encoding cannot hold is written as an escape."""
    file = file or sys.stdout
    enc = getattr(file, "encoding", None) or "utf-8"
    print(text.encode(enc, "backslashreplace").decode(enc), file=file)


def _prefer(fwd, rev, higher=True):
    if fwd == rev:
        return None
    return "forward" if (fwd > rev) == bool(higher) else "reversed"


def validate(block, file_name=None):
    """(errors, warnings) for one plane_order block; file_name, when given, is the map's file name."""
    errors, warnings = [], []
    if not isinstance(block, dict):
        return ["plane_order is not a JSON object"], []
    order, chosen = block.get("order"), block.get("chosen_by")
    if order not in ORDERS:
        errors.append(f"order must be one of {', '.join(ORDERS)}; got {order!r}")
    if chosen not in CHOSEN:
        errors.append(f"chosen_by must be one of {', '.join(CHOSEN)}; got {chosen!r}")
    if not isinstance(block.get("model"), str) or not block["model"].strip():
        errors.append("model: name the model that made the map")
    lay = block.get("layers")
    if not (isinstance(lay, list) and len(lay) == 2 and all(isinstance(x, int) and not isinstance(x, bool)
                                                            for x in lay) and lay[0] < lay[1]):
        errors.append("layers: [start, end) of the layer window the model read, start < end")
    picks = {}
    if chosen in ("labels", "both"):
        lab = block.get("labels")
        if not isinstance(lab, dict):
            errors.append("labels: a block with auc_forward, auc_reversed and source")
        else:
            f, r = lab.get("auc_forward"), lab.get("auc_reversed")
            if not (_finite(f) and _finite(r) and 0 <= f <= 1 and 0 <= r <= 1):
                errors.append("labels: auc_forward and auc_reversed must be finite numbers in [0, 1]")
            else:
                picks["labels"] = _prefer(f, r)
                if abs(f - r) < MARGIN:
                    warnings.append(f"labels: the two AUCs differ by {abs(f - r):.3f}, under {MARGIN}: undecided")
            if not isinstance(lab.get("source"), str) or not lab["source"].strip():
                errors.append("labels: source names the label set")
    if chosen in ("without-labels", "both"):
        lf = block.get("without_labels")
        if not isinstance(lf, dict):
            errors.append("without_labels: a block with method, forward, reversed and higher_is_ink")
        else:
            f, r = lf.get("forward"), lf.get("reversed")
            if not isinstance(lf.get("method"), str) or not lf["method"].strip():
                errors.append("without_labels: method names the check")
            if not (_finite(f) and _finite(r)):
                errors.append("without_labels: forward and reversed must be finite numbers")
            else:
                picks["without_labels"] = _prefer(f, r, lf.get("higher_is_ink", True))
    if chosen == "assumed":
        warnings.append("assumed: nothing checked this order; a reader should test both")
    if order in ORDERS:
        for k, p in picks.items():
            if p is None:
                warnings.append(f"{k}: its two scores are equal, so it prefers neither order")
            elif p != order:
                errors.append(f"{k} prefers {p}, but order says {order}")
    if chosen == "both" and len({p for p in picks.values() if p}) > 1:
        errors.append("both: the labels and the check without labels disagree, so the order is not settled")
    if file_name and order in ORDERS:
        from . import villafmt as V
        named = VILLA_DIR.get(V.pred_direction(file_name))
        if named and named != order:
            warnings.append(f"{file_name} is villa-named {named} but the chosen order is {order}: this file is the "
                            "control, not the map to read")
    return errors, warnings


def template():
    return {"order": "forward", "chosen_by": "both",
            "labels": {"auc_forward": 0.0, "auc_reversed": 0.0, "source": "LABEL SET", "pixels": 0},
            "without_labels": {"method": "METHOD", "forward": 0.0, "reversed": 0.0, "higher_is_ink": True,
                           "source": "WHERE IT WAS COMPUTED"},
            "model": "MODEL", "layers": [0, 1], "decided_utc": "YYYY-MM-DDTHH:MM:SSZ"}


def _records(segdir):
    path = Path(segdir) / "ink-detections.json"
    if not path.is_file():
        return path, None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise PlaneOrderError(f"{path} is not a JSON array")
    return path, data


def check(segdir):
    """Report for every ink-detections.json record and every preds/*.tif (or its left-over sidecar) of SEGDIR."""
    segdir = Path(segdir)
    rep = {"segment": str(segdir), "items": [], "errors": 0, "warnings": 0, "missing": 0}
    path, records = _records(segdir)
    for i, r in enumerate(records or []):
        item = {"where": f"ink-detections.json[{i}]", "file": (r or {}).get("local_file") if isinstance(r, dict)
                else None}
        block = r.get("plane_order") if isinstance(r, dict) else None
        if block is None:
            item.update(status="missing", errors=[], warnings=["no plane_order: the map's layer order is unrecorded"])
        else:
            e, w = validate(block, Path(item["file"]).name if isinstance(item["file"], str) else None)
            item.update(status="error" if e else "ok", errors=e, warnings=w)
        rep["items"].append(item)
    preds = segdir / "preds"
    names = {p.name for p in preds.glob("*.tif")} | {p.name[:-len(SIDECAR)] for p in preds.glob("*.tif" + SIDECAR)}
    for name in sorted(names):
        side = preds / (name + SIDECAR)
        item = {"where": str(side.relative_to(segdir)), "file": name}
        if not side.is_file():
            item.update(status="missing", errors=[], warnings=["no sidecar: the map's layer order is unrecorded"])
            rep["items"].append(item)
            continue
        try:
            block = json.loads(side.read_text(encoding="utf-8")).get("plane_order")
        except (ValueError, AttributeError, RecursionError):
            block = "unreadable"
        if block is None:
            item.update(status="missing", errors=[], warnings=["sidecar has no plane_order"])
        else:
            e, w = validate(block, item["file"])
            item.update(status="error" if e else "ok", errors=e, warnings=w)
        rep["items"].append(item)
    for it in rep["items"]:
        rep["errors"] += len(it["errors"])
        rep["warnings"] += len(it["warnings"])
        rep["missing"] += it["status"] == "missing"
    rep["ok"] = rep["errors"] == 0 and bool(rep["items"]) and rep["missing"] == 0
    return rep


def build(order, chosen_by, model, layers, auc_forward=None, auc_reversed=None, labels_source=None, pixels=None,
          check_method=None, check_forward=None, check_reversed=None, check_higher_is_ink=True, check_source=None,
          now=None):
    block = {"order": order, "chosen_by": chosen_by, "model": model, "layers": list(layers),
             "decided_utc": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if chosen_by in ("labels", "both"):
        block["labels"] = {"auc_forward": auc_forward, "auc_reversed": auc_reversed, "source": labels_source}
        if pixels is not None:
            block["labels"]["pixels"] = pixels
    if chosen_by in ("without-labels", "both"):
        block["without_labels"] = {"method": check_method, "forward": check_forward, "reversed": check_reversed,
                                   "higher_is_ink": check_higher_is_ink}
        if check_source:
            block["without_labels"]["source"] = check_source
    return block


def set_block(segdir, map_path, block, sidecar=None):
    """Write block into the ink-detections.json record whose local_file is map_path (refused when there is none, or
    when the block fails validate), and, for a villa-named prediction or with sidecar=True, into MAP.json."""
    from . import villafmt as V
    segdir = Path(segdir)
    e, w = validate(block, Path(map_path).name)
    if e:
        raise PlaneOrderError("; ".join(e))
    path, records = _records(segdir)
    target = (segdir / map_path).resolve() if not Path(map_path).is_absolute() else Path(map_path).resolve()
    hit = False
    for r in records or []:
        if isinstance(r, dict) and isinstance(r.get("local_file"), str):
            f = Path(r["local_file"])
            if (f if f.is_absolute() else segdir / f).resolve() == target:
                r["plane_order"] = block
                hit = True
    side = None
    if sidecar or (sidecar is None and target.parent.name == "preds"):       # every refusal comes before any write
        if not target.is_file():
            raise PlaneOrderError(f"{map_path} is not a file, so it gets no sidecar")
        if not target.is_relative_to(segdir.resolve()):
            raise PlaneOrderError(f"{map_path} lies outside {segdir}, so it gets no sidecar")
        side = Path(str(target) + SIDECAR)
        old = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
        if not isinstance(old, dict):
            raise PlaneOrderError(f"{side} is not a JSON object; fix or move it first")
        old["plane_order"] = block
    if hit:
        V._atomic_write(path, json.dumps(records, indent=2) + "\n")
    if side is not None:
        V._atomic_write(side, json.dumps(old, indent=2) + "\n")
        hit = True
    if not hit:
        raise PlaneOrderError(f"{map_path} is in no ink-detections.json record of {segdir} and is not a preds/ file: "
                              "register it first (python -m kit.villafmt inkmap add), or pass --sidecar")
    return {"written": True, "warnings": w, "block": block}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.planeorder", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check every plane_order block of a segment folder")
    c.add_argument("segdir")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("set", help="write a plane_order block for one map")
    s.add_argument("segdir")
    s.add_argument("map", help="the map's path, as its ink-detections.json record names it, or a preds/ file")
    s.add_argument("--order", required=True, choices=ORDERS)
    s.add_argument("--chosen-by", required=True, choices=CHOSEN)
    s.add_argument("--model", required=True)
    s.add_argument("--layers", type=int, nargs=2, required=True, metavar=("START", "END"))
    s.add_argument("--auc-forward", type=float)
    s.add_argument("--auc-reversed", type=float)
    s.add_argument("--labels-source")
    s.add_argument("--pixels", type=int)
    s.add_argument("--check-method")
    s.add_argument("--check-forward", type=float)
    s.add_argument("--check-reversed", type=float)
    s.add_argument("--check-lower-is-ink", action="store_true")
    s.add_argument("--check-source")
    s.add_argument("--sidecar", action="store_true", help="also write MAP.json beside the map")
    sub.add_parser("template", help="print an example block")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        print(json.dumps(template(), indent=1))
        return 0
    try:
        if a.cmd == "check":
            rep = check(a.segdir)
            if a.json:
                print(json.dumps(rep, indent=1))
            else:
                for it in rep["items"]:
                    _say(f"{it['status'].upper():8} {it['where']}  {it['file']}")
                    for m in it["errors"]:
                        _say(f"  error    {m}")
                    for m in it["warnings"]:
                        _say(f"  warning  {m}")
                print(f"plane order: {'OK' if rep['ok'] else 'PROBLEM'} ({rep['errors']} error(s), {rep['missing']} "
                      f"map(s) unrecorded, {rep['warnings']} warning(s); spec {SPEC})")
            return 0 if rep["ok"] else 1
        if a.chosen_by in ("assumed", "without-labels") and not (a.auc_forward is None and a.auc_reversed is None):
            raise PlaneOrderError("AUCs were given: use --chosen-by labels or both")
        if a.chosen_by in ("assumed", "labels") and not (a.check_forward is None and a.check_reversed is None):
            raise PlaneOrderError("--check scores were given: use --chosen-by without-labels or both")
        block = build(a.order, a.chosen_by, a.model, a.layers, a.auc_forward, a.auc_reversed, a.labels_source,
                      a.pixels, a.check_method, a.check_forward, a.check_reversed, not a.check_lower_is_ink,
                      a.check_source)
        out = set_block(a.segdir, a.map, block, sidecar=True if a.sidecar else None)
        print(json.dumps(out, indent=1))
        return 0
    except (PlaneOrderError, ValueError, OSError, RecursionError) as exc:
        _say(f"kit planeorder: {exc}", sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
