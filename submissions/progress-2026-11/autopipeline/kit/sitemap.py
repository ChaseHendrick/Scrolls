"""One reserve map per scroll: `kit testsites where SCROLL` (Chase, 18 Nov 2026, "One reserve map per scroll").

  python -m kit testsites where SCROLL [--frame FRAME] [--registry PATH] [--json]

Prints, for one scroll and in one frame, every place a new test must stay away from: the never windows of the scroll
(kit.testsites never lists), every reserved entry, every pooled entry and every spent entry a live freeze still holds
(kit.testsites._live_hold), each with its lines and its z extent (and y and x when known). The frame is the scan the
most boxes of the scroll use, unless --frame names one; the header states its scan, level and voxel size (from
a note of the source repository). A box in another level of the same scan ("SCAN-Ln") is
converted by 2**n and widened outward by 2**n voxels, so it never shrinks; a box in another scan is printed in its own
frame and flagged OTHER FRAME, never converted.

Extents come, in order, from the entry itself (region, extent, extents), then from a note of the source repository: boxes
of named segments taken from committed records, each with its source (for example the tracecheck0841 seed cubes,
a note of the source repository). An entry is filled from that file only when every segment it names has a
box there; otherwise it is UNKNOWN, listing the names with no box. Anything whose extent is not known is UNKNOWN, never
clear: a name-only entry, an open-ended store set, a never window no record places.

It reports only. It writes nothing, releases nothing and changes no check: kit testsites check and kit launchgate
decide as before. Exit 0 when every row has a known extent; 4 when any row is UNKNOWN, PARTIAL (only part of its box
is known) or in OTHER FRAME, so automation never reads such a map as clear; 2 on bad input. A row with more than
three boxes prints the box that holds them all; --json keeps every box.
"""
import json
import re
from collections import Counter
from pathlib import Path

from . import testsites as T
from . import trainsmart as ts

ROOT = Path(__file__).resolve().parents[1]
FILLS = ROOT / "kit" / "data" / "segment-extents.json"
CATALOG = ROOT / "docs" / "autopipeline" / "batch" / "scan-catalog-2026-10-16.json"
EXIT_OK, EXIT_ARGS, EXIT_LOOK = 0, 2, 4
_LEVEL = re.compile(r"^(?P<scan>\d{14})(?:-l(?P<level>\d+))?$", re.I)


class MapError(Exception):
    pass


def parse_frame(frame):
    """(scan, level) of a frame name: "20260411134726-L2" is scan 20260411134726 at level 2; a bare scan is level 0.
    None when the name is no 14-digit scan."""
    m = _LEVEL.match(str(frame or "").strip())
    return (m.group("scan"), int(m.group("level") or 0)) if m else None


def scan_info(frame, catalog=None):
    """{"scan", "level", "voxel_um", "volume", "sample"} of a frame from the scan catalog (a volume id or a scan id);
    voxel_um is the level-0 size times 2**level, or None when the catalog does not list the scan."""
    sl = parse_frame(frame)
    if sl is None:
        return {"scan": str(frame), "level": None, "voxel_um": None, "volume": None, "sample": None}
    scan, level = sl
    if catalog is None:
        try:
            catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            catalog = {}
    for v in catalog.get("volumes") or []:
        if scan in (str(v.get("volume")), str(v.get("scan_id"))):
            um = v.get("voxel_um")
            return {"scan": scan, "level": level, "voxel_um": um * 2 ** level if um else None,
                    "volume": v.get("long_id") or v.get("volume"), "sample": v.get("sample")}
    return {"scan": scan, "level": level, "voxel_um": None, "volume": None, "sample": None}


def to_frame(box, frame, inner=False):
    """box ({"frame", axes}) in frame, or None when it is another scan. Another level of the same scan is scaled by
    2**(its level minus frame's level) and widened outward by that factor, so the converted box always holds the
    original whatever the offset between the levels. inner (a permitted exception, such as Paris 4's development
    band) shrinks it inward by that factor instead, so the converted box never holds more than the original; None
    when nothing is left."""
    a, b = parse_frame(box.get("frame")), parse_frame(frame)
    if ts.norm(box.get("frame", "")) == ts.norm(frame):
        return dict(box)
    if a is None or b is None or a[0] != b[0]:
        return None
    shift = a[1] - b[1]
    out = {"frame": frame}
    for ax in T.AXES:
        if ax in box:
            lo, hi = box[ax]
            if shift >= 0:
                f = 2 ** shift
                out[ax] = [lo * f + f, hi * f - f] if inner else [lo * f - f, hi * f + f]
            else:
                f = 2 ** -shift
                out[ax] = [-(-lo // f) + 1, hi // f - 1] if inner else [lo // f - 1, -(-hi // f) + 1]
            if out[ax][0] >= out[ax][1]:
                return None
    return out


def load_fills(path=None):
    """The committed segment boxes: [{"scroll", "segments", "frame", "z", "y"?, "x"?, "source", "how"}] (path:
    default FILLS). A missing, unreadable or malformed file raises MapError (exit 2)."""
    path = FILLS if path is None else path
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:            # a required input: a missing file is bad input (exit 2), never empty fills
        raise MapError(f"{path}: cannot read the committed segment extents ({exc})") from None
    except ValueError as exc:
        raise MapError(f"{path}: not JSON ({exc})") from None
    rows = doc.get("extents") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise MapError(f"{path}: no extents list")
    for r in rows:
        if not isinstance(r, dict):
            raise MapError(f"{path}: a row is not an object: {json.dumps(r)[:160]}")
        for k in ("scroll", "segments", "frame", "z", "source", "how"):
            if not r.get(k):
                raise MapError(f"{path}: a row has no {k}: {json.dumps(r)[:160]}")
        for ax in T.AXES:
            if ax in r and not _good_axis(r[ax]):
                raise MapError(f"{path}: a row's {ax} is not a half-open integer range [lo, hi) with lo < hi: "
                               f"{json.dumps(r)[:160]}")
    return rows


def _good_axis(v):
    """True for [lo, hi], two integers (not booleans) with lo < hi."""
    return (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
            and v[0] < v[1])


def _fill_for(seg, scroll, fills):
    k = T._alnum(seg)
    return [f for f in fills if T.canonical_scroll(f["scroll"]) == scroll and k in {T._alnum(x) for x in f["segments"]}]


def entry_boxes(e, fills):
    """(boxes, source, missing) of a held entry: its own region and extents, else the fills of every segment it
    names (missing lists the names with no fill; then boxes is empty: the entry is UNKNOWN)."""
    own = ([e["region"]] if e.get("region") else []) + list(T.boxes_of(e))
    if own:
        src = e.get("extent_source") if T.boxes_of(e) and not e.get("region") else "the entry's region"
        if T.boxes_of(e) and e.get("region"):
            src = f"the entry's region and {e.get('extent_source')}"
        return own, src + (" (partial)" if e.get("extent_partial") else ""), []
    segs = [s for s in e.get("segments") or [] if s != "*"]
    if not segs or "*" in (e.get("segments") or []):
        return [], None, ["*"] if "*" in (e.get("segments") or []) else []
    scroll = T.canonical_scroll(e.get("scroll", ""))
    found, missing, srcs = [], [], []
    for s in segs:
        hit = _fill_for(s, scroll, fills)
        if not hit:
            missing.append(s)
            continue
        for f in hit:
            box = {"frame": f["frame"], **{ax: f[ax] for ax in T.AXES if ax in f}}
            if box not in found:
                found.append(box)
            if f["source"] not in srcs:
                srcs.append(f["source"])
    if missing:
        return [], None, missing
    return found, "a note of the source repository: " + "; ".join(srcs), []


_SURFACE_0139 = re.compile(r"^\d{14}w\d{3}\d+$")      # a 14-digit surface name, letters and digits only


def _surfaces_0139(seg, scroll, fills, entries):
    """(fills, missing) of the PHerc0139 surfaces of the registry that the guard reads as window seg
    (kit.testsites.windows_0139, which reads a misnamed mesh as every window it may be): the fills of those that
    have a box, and the names of those that have none. While one is missing, the window's box may not hold all of it
    (review of PR #4953, 18 Nov 2026)."""
    if scroll != "pherc0139":
        return [], []
    seen, out, got = set(), [], []
    for e in entries:
        if T.canonical_scroll(e.get("scroll", "")) != scroll:
            continue
        for name in list(e.get("segments") or []) + list(e.get("aliases") or {}):
            k = T._alnum(name)
            if k in seen or not _SURFACE_0139.match(k):
                continue
            seen.add(k)
            if seg in T.windows_0139(name, entries):
                f = _fill_for(name, scroll, fills)
                if f:
                    got += [x for x in f if x not in got]
                else:
                    out.append(name)
    return got, out


def _window_boxes(seg, scroll, fills, entries):
    """(boxes, source, partial, missing) of one never window: its fills, else the boxes of the registry entries
    that name it alone (AutoPipeline's w058 and w060 carry a partial extent). partial when only part of it is
    known: a partial extent, or a registry surface the guard reads as this window that has no box (missing)."""
    hit = _fill_for(seg, scroll, fills)
    more, missing = _surfaces_0139(seg, scroll, fills, entries)
    hit += [f for f in more if f not in hit]
    if hit:
        return ([{"frame": f["frame"], **{a: f[a] for a in T.AXES if a in f}} for f in hit],
                "; ".join(f["source"] for f in hit), bool(missing), missing)
    k = T._alnum(seg)
    own = [e for e in entries if T.canonical_scroll(e.get("scroll", "")) == scroll and T.boxes_of(e)
           and [T._alnum(x) for x in e.get("segments") or []] == [k]]
    if own:
        return ([b for e in own for b in T.boxes_of(e)],
                "; ".join(f"{e['id']}: {e.get('extent_source')}" for e in own),
                any(e.get("extent_partial") for e in own), [])
    return [], None, False, [seg]


def _never_rows(scroll, fills, entries=()):
    """The never windows of a scroll as rows (kit.testsites never lists, as the plain check reads them)."""
    rows = []
    if scroll == "pherc0139":
        band = T.NEVER_BAND_0139
        rows.append({"kind": "never", "id": "NEVER_BAND_0139", "lines": ["*"], "boxes": [dict(band)],
                     "source": T.NEVER_0139_DECISION, "what": "the 28 Oct 2026 never-read band"})
        for n in sorted(T.NEVER_0139):
            seg = f"w{n:03d}"
            lines = ["*"]          # every line: w041 and w044 ink pass only through a scoped release row
            boxes, src, part, miss = _window_boxes(seg, scroll, fills, entries)
            rows.append({"kind": "never", "id": f"NEVER_0139 {seg}", "lines": lines, "boxes": boxes, "source": src,
                         "partial": part, "missing": miss, "what": T.NEVER_0139_DECISION})
    elif scroll == "pherc1447":
        for n in sorted(T.NEVER_1447_WINDOWS):
            seg = f"w{n:03d}"
            boxes, src, part, miss = _window_boxes(seg, scroll, fills, entries)
            rows.append({"kind": "never", "id": f"NEVER 1447 {seg}", "lines": list(T.NEVER_1447_LINES),
                         "boxes": boxes, "source": src, "partial": part, "missing": miss,
                         "what": "the sealed held-out w058 and w060 ink labels"})
    elif scroll == "phercparis4":
        band = T.PARIS4_DEV_BAND
        rows.append({"kind": "never", "id": "NEVER Paris 4 outside its band", "lines": ["*"], "boxes": [],
                     "source": T.NEVER_PARIS4_DECISION, "missing": [],
                     "what": f"everything except z {band['z'][0]} to {band['z'][1] - 1} in {band['frame']}",
                     "whole_except": dict(band)})
    elif scroll in T.NEVER_SCROLLS:
        rows.append({"kind": "never", "id": f"NEVER_SCROLLS[{scroll}]", "lines": ["*"], "boxes": [], "whole": True,
                     "source": T.NEVER_DECISION, "missing": [], "what": T.NEVER_SCROLLS[scroll]})
    return rows


def where(scroll, entries=None, freezes=None, fills=None, frame=None, catalog=None):
    """The reserve map of one scroll: {"scroll", "frame", "scan", "rows", "unknown", "other_frame"}. Each row has kind
    (never, reserved, pooled, held), id, lines, boxes in the map's frame (or in their own, with other_frame), the
    extent's source, and UNKNOWN (with the names that have no box) when no box is known."""
    entries = ts.load_reserved() if entries is None else entries
    freezes = T._load_freezes() if freezes is None else freezes
    fills = load_fills() if fills is None else fills
    want = T.canonical_scroll(scroll)
    if want not in T.known_scrolls(entries):
        raise MapError(f"{scroll!r} matches no known scroll")
    rows = _never_rows(want, fills, entries)
    for e in entries:
        if T.canonical_scroll(e.get("scroll", "")) != want:
            continue
        hold = T._live_hold(e, freezes) if e.get("state") == "spent" else None
        if e.get("state") == "reserved":
            kind = "pooled" if e.get("pooled") and not e.get("draft") else "reserved"
        elif hold:
            kind = "held"
        else:
            continue
        boxes, src, missing = entry_boxes(e, fills)
        row = {"kind": kind, "id": e["id"], "lines": list(e.get("lines") or ["*"]), "boxes": boxes, "source": src,
               "missing": missing, "what": (hold or e.get("why") or "")[:160],
               "partial": bool(boxes) and bool(e.get("extent_partial"))}     # a region does not make it whole
        if T._whole(e):
            row.update(whole=True, missing=[])
        rows.append(row)
    if frame is None:
        counts = Counter(b["frame"] for r in rows for b in r["boxes"] + ([r["whole_except"]] if r.get("whole_except")
                                                                          else []) if b.get("frame"))
        frame = counts.most_common(1)[0][0] if counts else None
    for r in rows:
        conv, other = [], []
        for b in r["boxes"]:
            c = to_frame(b, frame) if frame else None
            (conv if c is not None else other).append(c if c is not None else b)
        r["boxes"], r["other_frame"] = conv, other
        if r.get("whole_except"):
            # the never complement of a permitted band: placed only when the band can be stated in this frame, and
            # then shrunk inward, never widened (review of PR #4917); otherwise the band is OTHER FRAME (exit 4)
            band = r["whole_except"]
            inner = to_frame(band, frame, inner=True) if frame else None
            if inner is not None:
                r["whole_except"] = inner
            else:
                r["other_frame"] = r["other_frame"] + [dict(band)]
        r["unknown"] = not (conv or other or r.get("whole") or r.get("whole_except"))
    return {"scroll": want, "frame": frame, "scan": scan_info(frame, catalog) if frame else None, "rows": rows,
            "unknown": [r["id"] for r in rows if r["unknown"]],
            "partial": [r["id"] for r in rows if r.get("partial") and not r["unknown"]],
            "other_frame": [r["id"] for r in rows if r["other_frame"]]}


def _axes(b):
    return ", ".join(f"{ax} {b[ax][0]} to {b[ax][1] - 1}" for ax in T.AXES if ax in b) or "every z, y and x"


def union(boxes):
    """The smallest box holding every box (all in one frame); an axis one of them leaves out is left out."""
    out = {"frame": boxes[0].get("frame")}
    for ax in T.AXES:
        if all(ax in b for b in boxes):
            out[ax] = [min(b[ax][0] for b in boxes), max(b[ax][1] for b in boxes)]
    return out


def _say_boxes(head, boxes, tag, src):
    if len(boxes) <= 3:
        return [f"{head}: {tag}{_axes(b)}  [{src}]" for b in boxes]
    return [f"{head}: {tag}{len(boxes)} boxes, together inside {_axes(union(boxes))}  [{src}]"]


def render(m):
    """The map as plain lines (kit.termstyle styles them on a terminal)."""
    s = m["scan"] or {}
    out = [f"reserve map of {m['scroll']}: frame {m['frame'] or 'none (no box is known)'}"
           + (f", scan {s.get('scan')} level {s.get('level')}, "
              + (f"{s['voxel_um']:.3f} um voxels" if s.get("voxel_um") else "voxel size not in the scan catalog")
              + (f" ({s['volume']})" if s.get("volume") else "") if m["frame"] else ""),
           "z, y and x are inclusive voxel ranges in that frame; a converted level is widened outward"]
    for r in m["rows"]:
        head = f"{r['kind'].upper():8} {r['id']}  lines {','.join(r['lines'])}"
        if r.get("whole"):
            out.append(f"{head}: the whole scroll ({r['source']})")
            continue
        if r.get("whole_except"):
            if r["other_frame"]:
                b = r["other_frame"][-1]
                out.append(f"{head}: the whole scroll except a band in OTHER FRAME {b.get('frame')} (not converted): "
                           f"{_axes(b)}; treat the whole scroll as never here ({r['source']})")
            else:
                out.append(f"{head}: everything except {_axes(r['whole_except'])} ({r['source']})")
            continue
        if r["unknown"]:
            gap = f"; no box for {', '.join(r['missing'][:6])}" + (" ..." if len(r["missing"]) > 6 else "") \
                if r.get("missing") else ""
            out.append(f"{head}: UNKNOWN extent{gap}: treat as overlapping everything until placed")
            continue
        tag = ""
        if r.get("partial"):
            tag = "PARTIAL extent (only part is known" + (
                f"; no box for {', '.join(r['missing'][:4])}" if r.get("missing") else "") + "), "
        out += _say_boxes(head, r["boxes"], tag, r["source"])
        for fr in sorted({b.get("frame") for b in r["other_frame"]}):
            bs = [b for b in r["other_frame"] if b.get("frame") == fr]
            out += _say_boxes(head, bs, f"{tag}OTHER FRAME {fr} (not converted): ", r["source"])
    out.append(f"{len(m['rows'])} rows; {len(m['unknown'])} UNKNOWN, {len(m['partial'])} PARTIAL, "
               f"{len(m['other_frame'])} in another frame"
               + ("" if m["unknown"] or m["other_frame"] or m["partial"] else "; every row placed"))
    return out


def run_where(args):
    try:
        entries = ts.load_reserved(args.registry)
        m = where(args.scroll, entries, frame=getattr(args, "frame", None))
    except (MapError, T.SitesError, ts.TrainSmartError, OSError, ValueError) as exc:
        print(f"kit testsites where: {exc}")
        return EXIT_ARGS
    if args.json:
        print(json.dumps(m, indent=1))
    else:
        for line in render(m):
            print(line)
    return EXIT_LOOK if m["unknown"] or m["other_frame"] or m["partial"] else EXIT_OK


def seed_cube_extents(path):
    """Per segment, the box of the cubes a seeds file says its mesh crosses ({"cube_vox", "seeds": [{"segment",
    "cube_xyz"}]}, one seed per crossed cube, axis order x, y, z): cube index times cube_vox to (index plus 1) times
    cube_vox. The cubes hold the whole mesh, so the box does."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    size, out = int(doc["cube_vox"]), {}
    for s in doc["seeds"]:
        cx, cy, cz = s["cube_xyz"]
        b = out.setdefault(s["segment"], {"x": [cx, cx], "y": [cy, cy], "z": [cz, cz]})
        for ax, v in (("x", cx), ("y", cy), ("z", cz)):
            b[ax] = [min(b[ax][0], v), max(b[ax][1], v)]
    return {seg: {ax: [lo * size, (hi + 1) * size] for ax, (lo, hi) in b.items()} for seg, b in out.items()}
