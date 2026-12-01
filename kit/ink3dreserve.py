"""ink3dreserve: does a training crop touch the 3D Ink Detection Prize's reserved regions?

Sourced fact (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026): the reserved evaluation regions
are "the highest 1/3 of that listed volume's z-voxel range" for each 8 to 9 um volume listed under the 2027 Grand
Prize, plus any other scan, at any resolution, of the same physical region. No data from them may be used for
training in any form, and no model trained on them may be a teacher, an initialisation or a component.

This module turns that rule into data (`kit/data/ink3d-reserved.json`, built from the open-data `metadata.json`) and
checks crop boxes against it. It fails closed:

- The volume is found from the 14-digit ids in what you pass (a volume id, a long id, a scan id or a store URL), never
  from a scroll name you type. A scroll name, if given, must agree with the open-data index or the crop is refused.
- A volume, URL or path with no id that the open-data index knows is UNKNOWN, never OK: a copy of a reserved volume
  under another name cannot pass.
- Every scan of a reserved scroll other than the listed volume is reserved whole (no published transform maps it on
  1 Dec 2026), and so is any open-data sample whose id starts with a reserved scroll's id.
- The OME-Zarr level is read from the store path (`.../2`, `s2`, `-L2`, `_level2`); if you also pass `--level` or a
  voxel size, they must agree with it.
- A margin below the reserved third (default 3.0 mm: one 2.5 mm prize crop plus 0.5 mm) is reported as MARGIN. The
  prize rule itself has no margin; `--margin-mm 0` checks the bare rule.

CLI (python -m kit.ink3dreserve ...):

  show [--json]                                        the reserved regions, one row per scroll
  check --volume V --box Z0-Z1,Y0-Y1,X0-X1 [--scroll S] [--level L] [--voxel-um UM] [--margin-mm MM] [--json]
  check-manifest MANIFEST.json [--margin-mm MM] [--json]
  build --metadata metadata.json [--out PATH] [--etag E] [--last-modified D] [--read YYYY-MM-DD]

Exit codes: 0 every crop OK; 1 a crop REFUSED or within the MARGIN; 2 a crop UNKNOWN or the input unreadable.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "ink3d-reserved.json"
SCHEMA = "ink3d-reserved/1"
PRIZE_URL = "https://scrollprize.org/prizes#3d-ink-detection-prize"
METADATA_URL = "https://vesuvius-challenge-open-data.s3.amazonaws.com/metadata.json"
MARGIN_MM = 3.0     # one 2.5 mm prize crop plus 0.5 mm; advice, not part of the prize rule

# The 13 volumes the prize page lists under the 2027 Grand Prize (read 1 Dec 2026): volume ids, not scan ids.
LISTED = {
    "PHerc0125": "20250821151825",
    "PHerc0191": "20250821151635",
    "PHerc0211": "20250821151803",
    "PHerc0257": "20250821151750",
    "PHerc0268": "20251110183117",
    "PHerc0358": "20250821151737",
    "PHerc0800": "20250521135224",
    "PHerc0813": "20250821151723",
    "PHerc0826": "20250821151701",
    "PHerc1203": "20250820131727",
    "PHerc1218": "20250521120456",
    "PHerc1447": "20250521151220",
    "PHerc1545": "20250821151648",
}

OK, MARGIN, REFUSED, UNKNOWN = "OK", "MARGIN", "REFUSED", "UNKNOWN"
_RANK = {OK: 0, MARGIN: 1, REFUSED: 1, UNKNOWN: 2}
_STAMP = re.compile(r"(?<!\d)(\d{14})(?!\d)")


class ReserveError(ValueError):
    pass


def norm_scroll(name):
    """A scroll name to the open-data form: 'pherc1447', 'PHerc_1447', 'PHerc. 1447', 'P.Herc. 1447', '1447' all
    give 'PHerc1447'; a suffix keeps its case ('PHerc 306b' gives 'PHerc0306B'). None for an empty name."""
    s = str(name or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(?i)(?:p\.?\s*herc\.?)?[\s._-]*0*(\d{1,4})[\s._-]*([A-Za-z][A-Za-z0-9]*)?", s)
    if not m:
        return s
    suffix = m.group(2) or ""
    if len(suffix) == 1:
        suffix = suffix.upper()
    return "PHerc" + m.group(1).zfill(4) + suffix


def margin_vox(voxel_um, margin_mm=MARGIN_MM):
    """The margin in level-0 voxels of a volume: ceil(margin_mm / voxel size), exact (no float residue)."""
    um = Fraction(str(voxel_um or 0))
    if um <= 0:
        raise ReserveError(f"bad voxel size {voxel_um!r}")
    mm = Fraction(str(margin_mm))
    if mm < 0:
        raise ReserveError("the margin must be 0 or more")
    return int(math.ceil(mm * 1000 / um))


def reserved_z0(z_len):
    """First reserved z of a listed volume with z_len slices: the highest third is [floor(2 z_len / 3), z_len)."""
    z_len = int(z_len)
    if z_len <= 0:
        raise ReserveError(f"bad z length {z_len}")
    return (2 * z_len) // 3


# ------------------------------------------------------------------ build from metadata.json

def build(metadata, listed=None, source=None, read=None):
    """The reserved-region list and the open-data id index from a parsed metadata.json."""
    listed = dict(listed or LISTED)
    samples = metadata.get("samples") if isinstance(metadata, dict) else None
    if not isinstance(samples, dict):
        raise ReserveError("metadata has no samples table")
    index = {}

    def put(stamp, sample, kind, extra=None):
        if not _STAMP.fullmatch(str(stamp)):
            return
        row = {"sample": sample, "kind": kind}
        row.update(extra or {})
        old = index.get(stamp)
        if old and old["sample"] != sample:
            raise ReserveError(f"id {stamp} belongs to both {old['sample']} and {sample}")
        if not old or (old["kind"] != "volume" and kind == "volume"):
            index[stamp] = row

    for sid, S in samples.items():
        for vid, e in (S.get("volumes") or {}).items():
            p = e.get("properties") or {}
            put(vid, sid, "volume", {"voxel_um": p.get("pixel_size_um"), "shape_zyx": p.get("shape"),
                                     "scan": e.get("scan_id")})
        for scid in (S.get("scans") or {}):
            put(scid, sid, "scan")
        for gid in (S.get("segments") or {}):
            put(gid, sid, "segment")

    rows = []
    for scroll, vid in sorted(listed.items()):
        S = samples.get(scroll)
        if not S:
            raise ReserveError(f"{scroll}: not in metadata")
        vols = S.get("volumes") or {}
        if vid not in vols:
            raise ReserveError(f"{scroll}: listed volume {vid} not in metadata")
        e = vols[vid]
        p = e.get("properties") or {}
        shape = p.get("shape")
        if not (isinstance(shape, list) and len(shape) == 3 and all(isinstance(n, int) and n > 0 for n in shape)):
            raise ReserveError(f"{scroll}/{vid}: no usable shape {shape!r}")
        um = p.get("pixel_size_um")
        margin_vox(um)          # refuses a missing voxel size now, not at check time
        z0 = reserved_z0(shape[0])
        family = sorted(k for k in samples if k != scroll and k.startswith(scroll))
        others = []
        for fam in [scroll] + family:
            for ovid, oe in sorted((samples[fam].get("volumes") or {}).items()):
                if ovid == vid:
                    continue
                op = oe.get("properties") or {}
                others.append({"volume": ovid, "sample": fam, "long_id": oe.get("long_id"),
                               "voxel_um": op.get("pixel_size_um"), "shape_zyx": op.get("shape")})
        rows.append({
            "scroll": scroll, "volume": vid, "long_id": e.get("long_id"), "scan": e.get("scan_id"),
            "voxel_um": um, "shape_zyx": shape,
            "z_direction_is_top_to_bottom": p.get("z_direction_is_top_to_bottom"),
            "reserved_z": [z0, shape[0]],
            "reserved_mm": round((shape[0] - z0) * float(um) / 1000.0, 2),
            "other_volumes": others,
            "family": family,
        })
    return {
        "schema": SCHEMA,
        "about": ("Reserved evaluation regions of the 3D Ink Detection Prize, one row per 2027 Grand Prize scroll, "
                  "and an index of every 14-digit id in the open-data metadata (volumes, scans, segments) to its "
                  "sample. reserved_z is half-open, level-0 voxels of the listed volume, over its whole y and x "
                  "extent. other_volumes (any other volume of the scroll or of a sample whose id starts with it) "
                  "are reserved whole. Built by `python -m kit.ink3dreserve build`; do not edit by hand."),
        "prize": {"url": PRIZE_URL, "read": read,
                  "rule": ("the highest 1/3 of each listed 8-9 um volume's z-voxel range, plus any other scan of the "
                           "same physical region; no use in training in any form, and no model trained on it as a "
                           "teacher, initialisation or component")},
        "source": dict(source or {"url": METADATA_URL}),
        "scrolls": rows,
        "index": dict(sorted(index.items())),
    }


# ------------------------------------------------------------------ load and check

_CACHE = {}


def load(path=None):
    path = Path(path or DATA)
    key = str(path.resolve())
    if key not in _CACHE:
        doc = json.loads(path.read_text())
        if doc.get("schema") != SCHEMA:
            raise ReserveError(f"{path}: schema {doc.get('schema')!r}, want {SCHEMA}")
        if sorted(r["scroll"] for r in doc["scrolls"]) != sorted(LISTED):
            raise ReserveError(f"{path}: scrolls differ from the 13 listed volumes")
        if not isinstance(doc.get("index"), dict) or not doc["index"]:
            raise ReserveError(f"{path}: no open-data id index")
        _CACHE[key] = doc
    return _CACHE[key]


def level_of(volume):
    """The OME-Zarr level a store path names, or None: a last part '2' or 's2', or a name ending '-L2', '_L2',
    '_level2', 'level2' or '.l2' (before an optional .zarr)."""
    parts = [p for p in re.split(r"[/\\]+", str(volume or "").strip()) if p]
    found = set()
    if len(parts) > 1 and re.fullmatch(r"(?i)s?\d", parts[-1]):
        found.add(int(re.sub(r"(?i)^s", "", parts[-1])))
    for p in parts:
        m = re.search(r"(?i)(?:[-_.]l|[-_.]?level[-_]?)(\d)(?:\.zarr)?$", p)
        if m:
            found.add(int(m.group(1)))
    if len(found) > 1:
        raise ReserveError(f"{volume!r} names more than one level: {sorted(found)}")
    return found.pop() if found else None


def parse_box(text):
    """'Z0-Z1,Y0-Y1,X0-X1' (half-open, integers) -> ((z0, z1), (y0, y1), (x0, x1))."""
    parts = str(text).split(",")
    if len(parts) != 3:
        raise ReserveError(f"box {text!r}: want Z0-Z1,Y0-Y1,X0-X1")
    out = []
    for p in parts:
        m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", p)
        if not m:
            raise ReserveError(f"box {text!r}: bad range {p.strip()!r}")
        a, b = int(m.group(1)), int(m.group(2))
        if b <= a:
            raise ReserveError(f"box {text!r}: empty range {p.strip()!r}")
        out.append((a, b))
    return tuple(out)


def _reserved_rows(doc):
    by_volume = {}
    for r in doc["scrolls"]:
        by_volume[r["volume"]] = (r, None)
        for o in r.get("other_volumes") or []:
            by_volume[o["volume"]] = (r, o)
    return by_volume


def _family_row(doc, sample):
    for r in doc["scrolls"]:
        if sample == r["scroll"] or sample in (r.get("family") or []):
            return r
    return None


def check(volume, box, scroll=None, level=None, voxel_um=None, margin_mm=MARGIN_MM, doc=None):
    """One crop's verdict: a dict with verdict OK, MARGIN, REFUSED or UNKNOWN and a reason.

    volume: what the crop is cut from (volume id, long id, scan id or store URL); box: ((z0, z1), (y0, y1), (x0, x1))
    half-open at OME level `level` (from the store path when it names one); scroll: optional, checked against the
    index; voxel_um: optional, the crop's voxel size, checked against the volume's at that level."""
    doc = doc or load()
    text = str(volume or "").strip()
    base = {"volume": text, "scroll": scroll, "box": [list(b) for b in box]}

    def out(verdict, reason, **kw):
        return dict(base, verdict=verdict, reason=reason, **kw)

    try:
        lvl_path = level_of(text)
    except ReserveError as exc:
        return out(UNKNOWN, str(exc))
    if level is not None and lvl_path is not None and int(level) != lvl_path:
        return out(REFUSED, f"--level {level} but the store path names level {lvl_path}")
    lvl = int(level) if level is not None else (lvl_path or 0)
    if lvl < 0:
        return out(UNKNOWN, f"bad level {lvl}")
    base["level"] = lvl

    stamps = list(dict.fromkeys(_STAMP.findall(text)))
    index = doc["index"]
    known = [(s, index[s]) for s in stamps if s in index]
    if not known:
        return out(UNKNOWN, (f"no id in {text!r} is in the open-data index (read {doc['source'].get('read')}); a crop "
                             "is placed only by the volume it is cut from. Pass the volume id, its long id or its "
                             "open-data URL, or rebuild the list if the scan is new"))
    samples = sorted({e["sample"] for _, e in known})
    if len(samples) > 1:
        return out(REFUSED, f"{text!r} names ids of more than one sample: {samples}")
    sample = samples[0]
    base["sample"] = sample
    want = norm_scroll(scroll) if scroll else None
    if want and want != sample and not sample.startswith(want):
        return out(REFUSED, f"{text!r} is a {sample} id, not {want}: the open-data index decides, not the label")

    vols = [(s, e) for s, e in known if e["kind"] == "volume"]
    family = _family_row(doc, sample)
    if family is not None and not vols:
        return out(REFUSED, (f"{sample} is reserved for the 3D Ink Detection Prize and {text!r} names no volume of "
                             "it (a scan or segment id): refused until you name the volume the crop is cut from"))
    if family is None:
        if not vols:
            return out(UNKNOWN, f"{text!r} names {sample} ids but no volume; pass the volume the crop is cut from")
        return out(OK, f"{sample} is not one of the 13 reserved scrolls")
    if len({s for s, _ in vols}) > 1:
        return out(REFUSED, f"{text!r} names more than one volume of {sample}")
    vid, ventry = vols[0]
    row, other = _reserved_rows(doc).get(vid, (family, {"volume": vid}))
    base["volume"] = vid
    if other is not None or vid != row["volume"]:
        return out(REFUSED, (f"{sample} volume {vid} ({ventry.get('voxel_um')} um) is reserved whole: it is another "
                             f"scan of reserved scroll {row['scroll']}, and no published transform maps it to the "
                             f"listed volume {row['volume']}"))
    if voxel_um is not None:
        want_um = float(row["voxel_um"]) * 2 ** lvl
        if abs(float(voxel_um) - want_um) > 1e-3 * want_um:
            return out(REFUSED, (f"voxel size {voxel_um} um does not match level {lvl} of {row['volume']} "
                                 f"({want_um:g} um): say which level the box is in"))
    z0, z1 = box[0]
    f = 2 ** lvl
    zl0, zl1 = z0 * f, z1 * f
    rz0 = row["reserved_z"][0]
    mv = margin_vox(row["voxel_um"], margin_mm)
    info = dict(z_level0=[zl0, zl1], reserved_z=row["reserved_z"], margin_vox=mv, train_below_z=rz0 - mv)
    if zl1 > rz0:
        return out(REFUSED, (f"z {zl0}-{zl1} (level 0) of {row['scroll']} {row['volume']} reaches the reserved "
                             f"highest third, which starts at z {rz0}"), **info)
    if zl1 > rz0 - mv:
        return out(MARGIN, (f"z {zl0}-{zl1} (level 0) ends {rz0 - zl1} voxels below the reserved third of "
                            f"{row['scroll']} (from z {rz0}), inside the {margin_mm:g} mm margin ({mv} voxels)"), **info)
    return out(OK, (f"z {zl0}-{zl1} (level 0) ends {rz0 - zl1} voxels below the reserved third of {row['scroll']} "
                    f"(from z {rz0}), outside the {margin_mm:g} mm margin"), **info)


def check_manifest(manifest, margin_mm=MARGIN_MM, doc=None):
    """Every crop of a manifest {'crops': [{'volume', 'z': [a, b], 'y': [..], 'x': [..], 'scroll'?, 'level'?,
    'voxel_um'?}]} (or a bare list). Returns the list of verdicts, in order."""
    crops = manifest.get("crops") if isinstance(manifest, dict) else manifest
    if not isinstance(crops, list) or not crops:
        raise ReserveError("manifest has no crops")
    res = []
    for i, c in enumerate(crops):
        try:
            box = tuple((int(c[k][0]), int(c[k][1])) for k in ("z", "y", "x"))
            if any(b <= a or a < 0 for a, b in box):
                raise ValueError(f"empty or negative range in {box}")
            v = check(c.get("volume"), box, scroll=c.get("scroll"), level=c.get("level"),
                      voxel_um=c.get("voxel_um"), margin_mm=margin_mm, doc=doc)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            v = {"verdict": UNKNOWN, "reason": f"unreadable crop: {exc}"}
        v["index"] = i
        res.append(v)
    return res


def exit_code(verdicts):
    return max((_RANK[v["verdict"]] for v in verdicts), default=2)


# ------------------------------------------------------------------ CLI

def _print_table(doc):
    print(f"3D Ink Detection Prize reserved regions (prize page read {doc['prize'].get('read')}; open-data "
          f"metadata Last-Modified {doc['source'].get('last_modified')})")
    for r in doc["scrolls"]:
        z0, z = r["reserved_z"]
        others = ", ".join(f"{o['volume']} ({o['voxel_um']} um)" for o in r["other_volumes"]) or "none"
        print(f"  {r['scroll']}  volume {r['volume']}  {r['voxel_um']} um  z {z}  reserved z {z0}-{z} "
              f"({r['reserved_mm']} mm)  other volumes reserved whole: {others}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.ink3dreserve", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("show", help="the reserved regions")
    p.add_argument("--json", action="store_true", help="print the whole list")
    p.add_argument("--data", help="a list other than the bundled one")
    p = sub.add_parser("check", help="one crop box")
    p.add_argument("--volume", required=True, help="volume id, long id or store URL the crop is cut from")
    p.add_argument("--box", required=True, help="Z0-Z1,Y0-Y1,X0-X1, half-open voxels at the store's level")
    p.add_argument("--scroll", help="the scroll you think it is; refused when the index disagrees")
    p.add_argument("--level", type=int, help="OME-Zarr level of the box (default: from the store path, else 0)")
    p.add_argument("--voxel-um", type=float, help="the crop's voxel size; refused when it does not match the level")
    p.add_argument("--margin-mm", type=float, default=MARGIN_MM, help="margin below the reserved third (0: bare rule)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--data")
    p = sub.add_parser("check-manifest", help="every crop of a JSON manifest")
    p.add_argument("manifest")
    p.add_argument("--margin-mm", type=float, default=MARGIN_MM)
    p.add_argument("--json", action="store_true")
    p.add_argument("--data")
    p = sub.add_parser("build", help="rebuild the list from open-data metadata.json")
    p.add_argument("--metadata", required=True, help="a local copy of metadata.json (gunzipped)")
    p.add_argument("--out", default=str(DATA))
    p.add_argument("--etag")
    p.add_argument("--last-modified")
    p.add_argument("--read", help="date the prize page and metadata were read (YYYY-MM-DD)")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "build":
            meta = json.loads(Path(a.metadata).read_text())
            doc = build(meta, source={"url": METADATA_URL, "etag": a.etag, "last_modified": a.last_modified,
                                      "read": a.read}, read=a.read)
            Path(a.out).write_text(json.dumps(doc, indent=1) + "\n")
            print(f"wrote {a.out}: {len(doc['scrolls'])} reserved scrolls, {len(doc['index'])} open-data ids")
            return 0
        doc = load(a.data)
        if a.cmd == "show":
            if a.json:
                print(json.dumps(doc, indent=1))
            else:
                _print_table(doc)
            return 0
        if a.cmd == "check":
            v = check(a.volume, parse_box(a.box), scroll=a.scroll, level=a.level, voxel_um=a.voxel_um,
                      margin_mm=a.margin_mm, doc=doc)
            print(json.dumps(v, indent=1) if a.json else f"{v['verdict']}: {v['reason']}")
            return exit_code([v])
        if a.cmd == "check-manifest":
            res = check_manifest(json.loads(Path(a.manifest).read_text()), margin_mm=a.margin_mm, doc=doc)
            if a.json:
                print(json.dumps({"verdicts": res}, indent=1))
            else:
                for v in res:
                    if v["verdict"] != OK:
                        print(f"{v['verdict']} crop {v['index']}: {v['reason']}")
                n = {k: sum(v["verdict"] == k for v in res) for k in (OK, MARGIN, REFUSED, UNKNOWN)}
                print(", ".join(f"{c} {k}" for k, c in n.items()))
            return exit_code(res)
    except (ReserveError, OSError, ValueError) as exc:
        print(f"UNKNOWN: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
