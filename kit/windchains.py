"""villa relative-winding point collections as windconsistency chains (`python -m kit.windchains check FILE`).

villa's spiral fitter reads relative windings as VC3D point collections (`vc_pointcollections_json_version` 1): each
collection holds points with a position `p` and a winding `wind_a` relative to the other points of the same
collection. `python -m kit windlabel-box` writes this format, and so does VC3D for windings placed by hand. This
module turns such a file into the chains `kit.windconsistency.wind_check` reads (steps a to b with an integer wrap
count k) and runs the check, so a label file can be audited before a fit reads it.

Within one collection each point is a step from the previous one (points ordered by `wind_a`, then by id), so a
collection on its own is consistent unless a `wind_a` difference is not an integer. With `--join R`, points from any
collection whose positions fall in the same R-voxel cell are one point, so two collections that cross the same place
must agree on the winding difference there: that is where contradictions between collections show. Rounding to cells
can split two close points into neighboring cells, so a join can miss a contradiction. It can also put points on two
different sheets into one cell and report a contradiction that is not there: keep R well below the distance between
windings (Interpretation). Standard library only.

  python -m kit.windchains check relative_windings.json [--join 2] [--json]

A point without a position of three finite numbers or without a number as `wind_a` is a break of its own, whatever
the rest of the file says. Exit 0 pass, 1 inconsistent or a point that cannot be used, 2 unreadable (which includes
a `wind_a` that is not finite or over 1e9 in size). Not a reading and not a fit result.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

from .windconsistency import RULE, wind_check

FORMAT_KEY = "vc_pointcollections_json_version"
WIND_LIMIT = 1e9        # no scroll has this many windings, and differences of larger floats are not exact


class WindChainsError(ValueError):
    pass


def _cell(p, join):
    if join > 0:
        return "c" + ",".join(str(math.floor(v / join)) for v in p)
    return None


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _position(p):
    """[x, y, z] as floats, or None when P is not three finite numbers."""
    if not isinstance(p, (list, tuple)) or len(p) != 3 or not all(_number(v) for v in p):
        return None
    try:
        p = [float(v) for v in p]
    except OverflowError:
        return None
    return p if all(math.isfinite(v) for v in p) else None


def chains(doc, join=0.0):
    """(chains, counts) from a point-collections document. A step's k is the wind_a difference, kept as an int only
    when it is a whole number (anything else is passed through as a float so wind_check counts it as a break). A
    point without a usable position or wind_a is left out of its chain and counted in `unusable_points`."""
    if not isinstance(doc, dict) or FORMAT_KEY not in doc or not isinstance(doc.get("collections"), dict):
        raise WindChainsError(f"not a point-collections document (no {FORMAT_KEY} and collections)")
    if not _number(join) or not math.isfinite(join) or join < 0:
        raise WindChainsError(f"--join must be a finite number, 0 or more, not {join}")
    out, pts, bad, joined, cells = [], 0, 0, 0, {}
    for cid, col in doc["collections"].items():
        points = ((col.get("points") or {}) if isinstance(col, dict) else {} if col is None else None)
        if not isinstance(points, dict) or not all(isinstance(q, dict) for q in points.values()):
            raise WindChainsError(f"collection {cid}: points must be an object of point objects")
        rows = []
        for pid, q in points.items():
            pts += 1
            p, w = _position(q.get("p")), q.get("wind_a")
            if p is None or not _number(w):
                bad += 1
                continue
            if not abs(w) <= WIND_LIMIT:
                raise WindChainsError(f"collection {cid} point {pid}: wind_a {str(w)[:24]} is not a winding number")
            rows.append((float(w), str(pid), p))
        rows.sort(key=lambda r: (r[0], r[1]))
        ids = []
        for w, pid, p in rows:
            try:
                name = _cell(p, join)
            except OverflowError as exc:
                raise WindChainsError(f"--join {join} is too small for these positions") from exc
            if name is None:
                name = f"p{len(str(cid))}:{cid}:{pid}"          # the length keeps ("a:b", "c") and ("a", "b:c") apart
            else:
                if name in cells and cells[name] != cid:
                    joined += 1
                cells.setdefault(name, cid)
            ids.append((name, w))
        chain = []
        for (a, wa), (b, wb) in zip(ids, ids[1:]):
            d = wb - wa
            chain.append({"a": a, "b": b, "k": int(round(d)) if abs(d - round(d)) < 1e-9 else d})
        if chain:
            out.append(chain)
    return out, {"collections": len(doc["collections"]), "points": pts, "unusable_points": bad, "chains": len(out),
                 "steps": sum(len(c) for c in out), "join_voxels": join or 0, "joined_points": joined}


def check(doc, join=0.0):
    """windconsistency's verdict on a point-collections document, with the counts behind it. Every unusable point
    is one more break."""
    cs, counts = chains(doc, join)
    res = wind_check(cs)
    bad = counts["unusable_points"]
    return {**res, "pass": res["pass"] and not bad, "breaks": res["breaks"] + bad, **counts}


def _no_repeats(pairs):
    """A JSON object as a dict. Python keeps only the last of two equal names, so the first collection or point
    would go unchecked: refuse the file."""
    d = dict(pairs)
    if len(d) != len(pairs):
        seen = set()
        twice = next(k for k, _ in pairs if k in seen or seen.add(k))
        raise WindChainsError(f"the name {twice!r} occurs twice in one JSON object, so part of the file would go "
                              "unchecked")
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.windchains", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="windconsistency on a villa relative-winding point-collections file")
    c.add_argument("path", metavar="FILE.json")
    c.add_argument("--join", type=float, default=0.0, metavar="R",
                   help="treat points in the same R-voxel cell as one point (default 0: no joining)")
    c.add_argument("--json", action="store_true", help="print the verdict as one JSON line (the default output too)")
    a = ap.parse_args(argv)
    try:
        with open(a.path, encoding="utf-8") as fh:
            doc = json.load(fh, object_pairs_hook=_no_repeats)
        res = check(doc, a.join)
    except (OSError, ValueError) as exc:
        print(f"windchains: {exc}", file=sys.stderr)
        return 2
    except RecursionError:
        print(f"windchains: {a.path}: nested too deeply to be a point-collections file", file=sys.stderr)
        return 2
    res["rule"] = RULE
    print(json.dumps(res))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
