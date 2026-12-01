#!/usr/bin/env python3
"""cohortwin: windows and planes of the cross-scroll bar, from mesh boxes and the registry only.

Rule: a note of the source repository, section 4 (a Draft; nothing is frozen).
It reads no geometry and no scroll data: its input is a JSON file of mesh names, `meta.json` boxes and catalog
fields collected once at the freeze, and the test-site registry. Its output, `windows.json`, is what a freezing
commit carries. Run before the rule pin it works only on made-up boxes (the tests).

  python -m kit.cohortwin deny --out deny.json [--registry a note of the source repository]
  python -m kit.cohortwin plan SPEC.json --deny deny.json --deny-sha256 HEX --out windows.json

`deny` writes, at a part's freezing commit, the deny keys and the cohort scrolls' registry entries as used, with
the registry's git blob id; `plan` and `kit.cohortbar score` read only that pinned file, never the live registry,
so later registry edits by this protocol or by other lanes cannot change a frozen plan (review 4, F1).

SPEC.json: {"scrolls": {NAME: {"class": "AUTO", "frame": scan id, "meshes": [...], "matrices": {volume id: 4x4
into the scoring frame}, "hand": name of the trace of Part C (optional)}}}. A mesh: {"name", "bbox": [[x0, y0, z0],
[x1, y1, z1]], "derived_from": the catalog's volume id, "reference_surface": a name or path (optional), "box_frame":
the scan whose coordinates the bbox is in (optional; amendment A1 of 13 Nov 2026: a box read from a mesh's copy in
the scoring frame names that frame, and is used as published whatever the mesh was derived from)}.

The PHerc0139 slab arm is retired (Chase, 12 Nov 2026, choice (a): PHerc0139 w041 to w059 are never
read). The cohort is PHerc0800 and PHerc0814 against the organizers' meshes only; class HAND and PHerc0139
are refused here and in `kit.cohortbar score`.

Standard library only.
"""

import argparse
import hashlib
import itertools
import json
import os
import re
import unicodedata
import sys
from pathlib import Path

VERSION = 2                 # 2: the PHerc0139 slab and class HAND retired (12 Nov 2026)
WINDOW, BAND = 1427, 128
MARGIN_AUTO = 150
SHRINK = 64                 # slices taken off each z end of a box that had to be transformed
FLOOR_STRIPS, FLOOR_UNITS = 6, 3
ZONE_PAD, CEIL_STEP = 30, 256
LINES = ("surface", "tracing")
STAMP = re.compile(r"(auto_grown|auto_trace)_(\d{14,17})")
AUTO = re.compile(r"auto_grown|auto_trace")
REGISTRY = Path(__file__).resolve().parent / "data" / "train-reserved.json"

# The 19 PHerc0139 w041 to w059 bucket ids of the retired slab arm (registry entry report-0139-w041-w059). Since
# 12 Nov 2026 (Chase, choice (a)) none is ever read: the guard refuses each by name, under every class and role.
NEVER_READ_IDS = (
    "20260108000000-w041_2026010816", "20260206000000-w042_2026020613", "20260112000000-w043_2026011217",
    "20260115000000-w044_2026011522", "20260126000000-w045_2026012619", "20260325000000-w046_20260325",
    "20260206000001-w047_2026020613", "20260219000001-w048_2026021912", "20260318000000-w049_20260318",
    "20260302000001-w050_2026030220", "20260306000001-w051_2026030600", "20260227000000-w052_2026022705",
    "20260220000000-w053_2026022021", "20260206000002-w054_2026020617", "20251226000000-w055_2025122611",
    "20260115000001-w056_2026011514", "20260127000000-w057_2026012713", "20260210000000-w058_2026021020",
    "20250223000000-w059_2025022312")
DENY_ENTRIES = ("ink-0139-holdout", "ink-0139-holdout-geometry")
# w030, w035, w039 and w040 in any spelling, inside a name key (letters and digits only), so that dashed,
# underscored, compact, prefixed and uppercase forms all match
DENY_TOKEN = re.compile(r"w0?(30|35|39|40)(?![0-9])|w0?(30|35|39|40)(20[0-9]{6,12})")
COHORT = ("pherc0800", "pherc0814")
class Refused(ValueError):
    """A name or path this test may never open."""


def name_key(s):
    from .testsites import name_key as nk
    return nk(s)


def _canon(s):
    from .trainsmart import canonical_scroll
    return canonical_scroll(s)


def deny_keys(registry=REGISTRY):
    """Name keys of every segment the two PHerc0139 holdout entries list, from a registry file. Used only to write
    deny.json (`write_deny`); plan and score read the pinned deny.json (`load_deny`)."""
    entries = json.loads(Path(registry).read_text())["entries"]
    out = set()
    for e in entries:
        if e.get("id") in DENY_ENTRIES:
            out |= {name_key(x) for x in e.get("segments") or []}
    if not out:
        raise Refused(f"the registry {registry} has no {DENY_ENTRIES} entries to refuse")
    return out


def git_blob_id(data):
    """The git blob id of a file's bytes, so deny.json names the registry revision it was taken from."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def deny_doc(registry=REGISTRY):
    """deny.json: the deny keys, and the registry entries of the two cohort scrolls as used, with the blob id."""
    data = Path(registry).read_bytes()
    entries = json.loads(data)["entries"]
    keep = [e for e in entries if any(re.match(c + r"(?![0-9])", _canon(e.get("scroll") or "")) for c in COHORT)]
    return {"version": VERSION, "registry": str(registry), "registry_blob": git_blob_id(data),
            "deny_entries": list(DENY_ENTRIES), "deny_keys": sorted(deny_keys(registry)), "entries": keep}


def load_deny(path, sha256):
    """(deny keys, registry entries) from a pinned deny.json. Refuses a missing file, a missing pin or a sha256
    that differs; there is no fallback to the live registry."""
    if not path or not sha256:
        raise Refused("give the frozen deny.json and its sha256 (--deny, --deny-sha256); the live registry is never read")
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise Refused(f"refused: deny.json {path} cannot be read ({e.strerror})")
    got = hashlib.sha256(data).hexdigest()
    if got != str(sha256).strip().lower():
        raise Refused(f"refused: deny.json {path} has sha256 {got}, not the pinned {sha256}")
    doc = json.loads(data)
    keys = set(doc.get("deny_keys") or [])
    if not keys or doc.get("deny_entries") != list(DENY_ENTRIES):
        raise Refused(f"refused: deny.json {path} has no deny keys from {DENY_ENTRIES}")
    return keys, list(doc.get("entries") or [])


def banned(text, deny):
    """Why a name or one path component is banned, or None. Fails closed on '%' (an encoded name) and on any
    character that is not ASCII after NFKC (a lookalike)."""
    t = unicodedata.normalize("NFKC", str(text))
    if "%" in t or not t.isascii():
        return f"{text!r} has an encoded or non-ASCII character"
    k = name_key(text)
    if not k:
        return None
    if k in deny:
        return f"{text!r} is a PHerc0139 holdout name"
    if DENY_TOKEN.search(k):
        return f"{text!r} names PHerc0139 w030, w035, w039 or w040"
    return None


SCAN_CATALOG = Path(__file__).resolve().parent / "data" / "scan-scrolls.json"
SCAN_ID = re.compile(r"(\d{14})(?!\d)")


def scan_scrolls(path=None):
    """{14-digit scan id: canonical scroll} from a note of the source repository. The guard fails closed: a catalog that
    cannot be read, or that names no scan, raises Refused rather than letting a scan id through unrecognized."""
    key = str(path or SCAN_CATALOG)
    if key in _SCANS:
        return _SCANS[key]
    try:
        scans = json.loads(Path(path or SCAN_CATALOG).read_text(encoding="utf-8")).get("scans") or {}
    except (OSError, ValueError, AttributeError) as e:
        raise Refused(f"refused: the scan catalog {path or SCAN_CATALOG} cannot be read ({e}); the guard fails closed")
    if not scans:
        raise Refused(f"refused: the scan catalog {path or SCAN_CATALOG} names no scan; the guard fails closed")
    _SCANS[key] = {str(k): _canon(v) for k, v in scans.items()}
    return _SCANS[key]


_SCANS = {}


def _scroll_hit(text, scrolls):
    """Whether a name or path component names one of these scrolls: canonical (a .volpkg suffix allowed), or
    starting with a scan id the catalog puts on one of them, whatever follows it (-L2, .zarr, _9um: the same frame
    as the bare id)."""
    k = _canon(text)
    if any(re.match(c + r"(?![0-9])", k) for c in scrolls):
        return True
    m = SCAN_ID.match(unicodedata.normalize("NFKC", str(text)).strip())
    return bool(m) and scan_scrolls().get(m.group(1)) in scrolls


def never_read_keys():
    """Name keys of the 19 PHerc0139 w041 to w059 ids, refused by name since 12 Nov 2026."""
    return {name_key(x) for x in NEVER_READ_IDS}


# PHerc0139 as a name, tested on one path component at a time, lower case, so that no match spans two folders:
# "herc" (not "pherc": Herc0139, P.Herc.0139) with any separators before the number, the number not followed by
# a digit, or zero-padded whatever follows (pherc01390 is not PHerc1390), or glued to a voxel size (PHerc1392um);
# the short forms p139, ph0139, scroll0139, herculaneum-139 as a token; the dataset key 0139 at the start of a
# component or after n- or l- (new_canon and label folders). Review 6 and review 7 of the cross-scroll Draft.
_PHERC0139_TEXT = re.compile(
    r"herc[^a-z0-9]*0*139(?![0-9])|herc[^a-z0-9]*0+139|herc[^a-z0-9]*0*139(?=[0-9]+(\.[0-9]+)?um)"
    r"|(?<![a-z0-9])(p|ph|scroll|herculaneum)[^a-z0-9]*0*139(?![0-9])"
    r"|^0139(?![a-z0-9])|(?<![a-z0-9])[nl][^a-z0-9]0139(?![0-9])")


def names_0139(text):
    """Whether a name, a path component or any component of a path names PHerc0139: the patterns of
    _PHERC0139_TEXT, or a 14-digit scan id the catalog puts on PHerc0139 anywhere in it (vol_20250728140407).
    A 0139 inside a longer name with no such prefix (surf_0139, job-0139, 0.139) is not read as the scroll.
    A pattern list, not a proof: a spelling it does not know passes."""
    low = unicodedata.normalize("NFKC", str(text)).lower()
    if any(sid in low for sid, sc in scan_scrolls().items() if sc == "pherc0139"):
        return True
    return any(_scroll_hit(c, ("pherc0139",)) or bool(_PHERC0139_TEXT.search(c))
               for c in re.split(r"[/\\]+", low) if c)


def _never_read_fragments():
    """What marks a w041 to w059 id inside a name key (letters and digits only): each full id; its scan-style
    prefix with its winding (20260126000000-w045); its winding with the date of its stamp (w045_20260126...);
    and any winding number with its whole stamp of ten digits (the organizers' alias w029202601261946 carries
    the stamp of w045). So a shortened, re-prefixed or renumbered id still counts."""
    plain, stamps = set(), set()
    for x in NEVER_READ_IDS:
        m = re.fullmatch(r"(\d{14})-(w0\d\d)_(\d{8,10})", x)
        plain.update((name_key(x), m.group(1) + m.group(2), m.group(2) + m.group(3)[:8]))
        if len(m.group(3)) == 10:
            stamps.add(m.group(3))
    return plain, re.compile(r"w\d{3}(" + "|".join(sorted(stamps)) + ")")


def has_never_read_id(text):
    """Whether a name or path carries one of the 19 w041 to w059 ids: whole, inside a longer name (<id>.tifxyz,
    <id>_flat, auto_grown_<id>), by its prefix and winding, by its winding and stamp date (w045_2026012619,
    260126-w045_20260126), or by its ten-digit stamp under another winding number (w029202601261946)."""
    k = name_key(text)
    plain, stamped = _never_read_fragments()
    return bool(k) and (any(x in k for x in plain) or bool(stamped.search(k)))


SEGMENT_DIRS = ("segments", "paths", "segmentszarr")


def guard(name, path=None, role="reference", cls="AUTO", allow=None, deny=None, must_exist=False, need_path=False):
    """Refuse (raise Refused) a reference or candidate this test may not open; return the real path to open.
    Every role: a banned name, or a banned component anywhere in its path as written or as resolved (symlinks,
    '..' refused outright). Candidates: any path inside a cohort scroll's segments folder. Every role and class:
    PHerc0139 (a path component naming it or a scan id the catalog puts on it, or one of the 19 w041 to w059 ids
    as name), since the slab arm is retired (12 Nov 2026); any class but AUTO. Since review 6 the PHerc0139 test
    is a search over the name and every component (`names_0139`), and the 19 ids count inside a longer name too
    (`has_never_read_id`). Not caught, by design: a short winding name (w045) with no scroll in it, which another
    scroll may also use (kit.cohortbar.never_read_guard refuses it where no other scroll is named). must_exist: resolve the path
    strictly and require x.tif, y.tif and z.tif to resolve directly inside it (the scorer). need_path: refuse a
    reference with no path."""
    if deny is None:
        raise Refused("the guard needs the deny keys of the frozen deny.json")
    if need_path and not path:
        raise Refused(f"refused {role} {name!r}: no path")
    text = [str(c) for c in (Path(str(path)).parts if path else ())]
    if ".." in text:
        raise Refused(f"refused {role} {name!r}: its path has a '..' component")
    real, rparts = None, []
    if path and (must_exist or os.path.lexists(str(path))):
        try:
            real = os.path.realpath(str(path), strict=True)
        except OSError as e:
            raise Refused(f"refused {role} {name!r}: its path does not resolve ({e.strerror})")
        rparts = list(Path(real).parts)
    for x in [name] + text + rparts:
        why = banned(x, deny)
        if why:
            raise Refused(f"refused {role} {name!r}: {why}")
    if role == "candidate":
        for comps in (text, rparts):
            for i, a in enumerate(comps):
                if _scroll_hit(a, COHORT) and any(name_key(b) in SEGMENT_DIRS for b in comps[i + 1:]):
                    raise Refused(f"refused candidate {name!r}: its path is inside {a}'s segments (Draft section 8, "
                                  f"item 5)")
    if cls != "AUTO":
        raise Refused(f"refused {role} {name!r}: class {cls}; class HAND is retired with the PHerc0139 slab (Chase, 12 "
                      f"Nov 2026, choice (a)), and the cohort is scored against organizer automatic meshes only")
    if any(names_0139(x) or has_never_read_id(x) for x in [name] + text + rparts):
        raise Refused(f"refused {role} {name!r}: PHerc0139 is never read by this test (Chase, 12 Nov 2026, choice (a): "
                      f"w041 to w059 are never read)")
    if allow is not None and role == "reference" and name_key(name) not in {name_key(x) for x in allow}:
        raise Refused(f"refused reference {name!r}: not on the spec's allow list")
    if must_exist:
        for c in "xyz":
            try:
                rp = os.path.realpath(os.path.join(real, f"{c}.tif"), strict=True)
            except OSError:
                raise Refused(f"refused {role} {name!r}: {c}.tif is missing")
            if os.path.dirname(rp) != real or not os.path.isfile(rp):
                raise Refused(f"refused {role} {name!r}: {c}.tif resolves outside its folder")
    return real or (str(path) if path else None)


def frame_key(f):
    """A scan frame without its level suffix or voxel size: 20250804134230-L2 and 20250804134230-9.362um agree."""
    m = re.match(r"\s*(\d{14})", str(f or ""))
    return m.group(1) if m else str(f or "").strip().lower()


def units(meshes):
    """{mesh name: unit}. Two meshes are one unit when one names the other as its reference surface, or when
    their names differ only by a suffix after the time stamp (_copy, _abf). The unit is the first name, sorted."""
    names = sorted(m["name"] for m in meshes)
    parent = {n: n for n in names}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)
    base = {}
    for n in names:
        m = STAMP.search(n)
        if m:
            base.setdefault(m.group(0), []).append(n)
    for group in base.values():
        for other in group[1:]:
            join(group[0], other)
    for m in meshes:
        ref = str(m.get("reference_surface") or "")
        hit = STAMP.search(ref)
        if not hit:
            continue
        for n in names:
            if n != m["name"] and hit.group(0) in n:
                join(m["name"], n)
    return {n: find(n) for n in names}


def _apply(matrix, p):
    return [sum(matrix[r][c] * v for c, v in enumerate(list(p) + [1.0])) for r in range(3)]


def mesh_box(mesh, frame, matrices=None):
    """(z low, z high, source) of a mesh's box in the scoring frame, or (None, None, why it is out).
    The box's own frame decides: box_frame when the spec gives it (amendment A1, 13 Nov 2026: a box read from the
    mesh's copy in the scoring frame is in that frame), else the catalog's derived_from. Equal to the scoring
    frame, the box is used as it is; otherwise its eight corners go through the catalog's matrix and the hull loses
    SHRINK slices at each z end. The stratum is decided by derived_from alone."""
    box = mesh.get("bbox")
    if not box or len(box) != 2 or len(box[0]) != 3 or len(box[1]) != 3:
        return None, None, "no box"
    lo, hi = box
    src = mesh.get("box_frame") if mesh.get("box_frame") is not None else mesh.get("derived_from")
    if frame_key(src) == frame_key(frame):
        z0, z1 = sorted((float(lo[2]), float(hi[2])))
        return z0, z1, "as published"
    mat = (matrices or {}).get(frame_key(src)) or (matrices or {}).get(str(src))
    if not mat:
        return None, None, "no transform from its scan"
    zs = [_apply(mat, (x, y, z))[2] for x, y, z in itertools.product(*zip(lo, hi))]
    z0, z1 = min(zs) + SHRINK, max(zs) - SHRINK
    if z1 <= z0:
        return None, None, "transformed box too short"
    return z0, z1, "transformed"


def exclusions(entries, scroll, frame, margin, claims=()):
    """Merged z intervals of every reserved or spent registry region of the scroll on the surface or tracing
    line in the scoring frame (whole cross-section whatever its x and y), each widened by margin; and the
    entries used. A region with no z covers everything."""
    canon = _canon
    spans, used = [], []
    for e in entries:
        if e.get("id") in claims or e.get("state") not in ("reserved", "spent"):
            continue
        if canon(e.get("scroll")) != canon(scroll):
            continue
        lines = e.get("lines") or ["*"]
        if "*" not in lines and not any(x in lines for x in LINES):
            continue
        reg = e.get("region")
        if not reg or frame_key(reg.get("frame")) != frame_key(frame):
            continue
        z = reg.get("z") or [float("-inf"), float("inf")]
        spans.append((float(z[0]) - margin, float(z[1]) + margin))
        used.append({"id": e["id"], "state": e["state"], "z": reg.get("z")})
    return merge(spans), used


def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def meets(a, b, spans):
    """Whether the half-open interval [a, b) meets any of the spans."""
    return any(a < y and x < b for x, y in spans)


def strips(boxes, z0, X, lo, hi):
    """(mesh, plane) pairs for the lattice starting at z0: the band lies inside the mesh's box and off X."""
    out = []
    k0 = int((lo - z0) // WINDOW) - 1
    k = k0
    while z0 + WINDOW * k + WINDOW // 2 - BAND < hi:
        plane = z0 + WINDOW // 2 + WINDOW * k
        a, b = plane - BAND, plane + BAND
        if not meets(a, b, X):
            out += [(name, plane) for name, (m0, m1) in sorted(boxes.items()) if m0 <= a and b <= m1]
        k += 1
    return out


def lattice(boxes, unit_of, X):
    """z0 in [Zmin, Zmin + WINDOW) with the most strips; ties go to the most units, then the smallest z0."""
    if not boxes:
        return None
    lo = min(v[0] for v in boxes.values())
    hi = max(v[1] for v in boxes.values())
    zmin = int(lo // 1)
    best = None
    for z0 in range(zmin, zmin + WINDOW):
        s = strips(boxes, z0, X, lo, hi)
        key = (len(s), len({unit_of[n] for n, _ in s}), -z0)
        if best is None or key > best[0]:
            best = (key, z0, s)
    return best[1], best[2]


def opening(boxes, unit_of, X, z0):
    lo = min(v[0] for v in boxes.values())
    hi = max(v[1] for v in boxes.values())
    s = strips(boxes, z0, X, lo, hi)
    planes = sorted({p for _, p in s})
    return {"z0": z0, "planes": planes,
            "windows": [[p - WINDOW // 2, p - WINDOW // 2 + WINDOW] for p in planes],
            "strips": [{"mesh": n, "plane": p, "unit": unit_of[n]} for n, p in s],
            "units": sorted({unit_of[n] for n, _ in s})}


def ceiling_zone(box, pad=ZONE_PAD):
    """Part C's zone and planes: the trace's box widened by pad; planes every CEIL_STEP slices, bands end to
    end, through the box's own z range."""
    (x0, y0, z0), (x1, y1, z1) = box
    planes = []
    p = z0 + BAND
    while p + BAND <= z1:
        planes.append(p)
        p += CEIL_STEP
    return {"box": [[x0 - pad, y0 - pad, z0 - pad], [x1 + pad, y1 + pad, z1 + pad]], "planes": planes}


def plan_scroll(name, spec, entries, claims=(), deny=None):
    """One scroll's part of windows.json. deny: the keys of the frozen deny.json (`load_deny`)."""
    if not isinstance(spec.get("frame"), str) or not spec["frame"].strip():
        raise Refused(f"refused scroll {name!r}: its spec gives no frame")
    frame, cls = spec["frame"], spec.get("class", "AUTO")
    out = {"class": cls, "frame": frame}
    if deny is None:
        raise Refused("plan needs the deny keys of the frozen deny.json")
    if cls != "AUTO":
        raise Refused(f"refused scroll {name!r} as class {cls}: class HAND is retired with the PHerc0139 slab (Chase, "
                      f"12 Nov 2026, choice (a))")
    key = re.sub(r"volpkg$", "", _canon(name))
    if key not in COHORT or names_0139(name):                # the key is one cohort scroll, exactly (review 6)
        raise Refused(f"refused scroll {name!r}: the cohort is {', '.join(COHORT)} (PHerc0139 is never read)")
    scans = scan_scrolls()
    if scans.get(frame_key(frame)) != key:                   # the frame is ours to pick: the catalog must put it here
        raise Refused(f"refused scroll {name!r}: its frame {frame!r} is not a scan the catalog puts on it")
    for m in spec["meshes"]:                                 # a mesh made on, or pointing at, another scroll: any
        for k in ("derived_from", "reference_surface", "box_frame"):  # a scan id inside the value, anywhere; a scan
            v = m.get(k)                                     # the catalog does not know is left to the stratum
            if v is None:
                continue
            if not isinstance(v, str):
                raise Refused(f"refused scroll {name!r}: mesh {m.get('name')!r} has a {k} that is not a string")
            on = {scans.get(x) for x in SCAN_ID.findall(v)} - {None, key}
            if on or names_0139(v) or has_never_read_id(v):
                raise Refused(f"refused scroll {name!r}: mesh {m.get('name')!r} has a {k} on another scroll "
                              f"({', '.join(sorted(on)) or 'PHerc0139'})")
    for m in spec["meshes"]:                                 # every name, before any filter and before any box
        guard(m["name"], None, "reference", cls, spec.get("allow"), deny)
    if spec.get("hand") is not None and spec["hand"] not in [m["name"] for m in spec["meshes"]]:
        guard(spec["hand"], None, "reference", cls, None, deny)
    X, used = exclusions(entries, name, frame, MARGIN_AUTO, claims)
    hand = spec.get("hand")
    meshes = [m for m in spec["meshes"] if AUTO.search(m["name"]) and m["name"] != hand]
    unit_of = units(meshes)
    boxes, rows, dropped = {}, [], []
    for m in sorted(meshes, key=lambda x: x["name"]):
        z0, z1, src = mesh_box(m, frame, spec.get("matrices"))
        if z0 is None:
            dropped.append({"name": m["name"], "why": src})
            continue
        boxes[m["name"]] = (z0, z1)
        rows.append({"name": m["name"], "unit": unit_of[m["name"]], "z": [z0, z1], "box_source": src,
                     "stratum": "same-scan" if frame_key(m.get("derived_from")) == frame_key(frame)
                     else "transformed"})
    out.update(exclusions=X, exclusion_entries=used, margin=MARGIN_AUTO, meshes=rows, dropped=dropped)
    lat = lattice(boxes, unit_of, X)
    if lat is None:
        out.update(read=False, why="no eligible mesh with a box")
        return out
    z0, _ = lat
    first, second = opening(boxes, unit_of, X, z0), opening(boxes, unit_of, X, z0 + WINDOW // 2)
    out.update(first_opening=first, second_opening=second,
               floor={"strips": len(first["strips"]), "units": len(first["units"]),
                      "met": bool(len(first["strips"]) >= FLOOR_STRIPS and len(first["units"]) >= FLOOR_UNITS)})
    out["read"] = out["floor"]["met"]
    if hand:
        h = next((m for m in spec["meshes"] if m["name"] == hand), None)
        z0h, z1h, src = mesh_box(h, frame, spec.get("matrices")) if h else (None, None, "not listed")
        if z0h is None:
            out["ceiling"] = {"found": False, "why": src}
        else:
            (x0, y0, _), (x1, y1, _) = h["bbox"] if src == "as published" else _hull(h, spec)
            zone = ceiling_zone([[x0, y0, z0h], [x1, y1, z1h]])
            out["ceiling"] = dict(zone, found=True, hand=hand, box_source=src,
                                  inside_exclusions=bool(meets(z0h, z1h, X)))
    return out


def _hull(mesh, spec):
    src = mesh.get("box_frame") if mesh.get("box_frame") is not None else mesh.get("derived_from")
    mat = spec["matrices"].get(frame_key(src)) or spec["matrices"][str(src)]
    pts = [_apply(mat, p) for p in itertools.product(*zip(*mesh["bbox"]))]
    return [[min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]]


def plan(spec, entries, claims=(), deny=None):
    return {"version": VERSION, "rule": "a note of the source repository section 4",
            "constants": {"window": WINDOW, "band": BAND, "margin_auto": MARGIN_AUTO, "shrink": SHRINK,
                          "floor_strips": FLOOR_STRIPS, "floor_units": FLOOR_UNITS},
            "scrolls": {n: plan_scroll(n, s, entries, claims, deny) for n, s in sorted(spec["scrolls"].items())}}


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.cohortwin", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("deny", help="deny.json from the registry, written at a part's freezing commit")
    q.add_argument("--registry", default=str(REGISTRY), help="the test-site registry (default the repository's)")
    q.add_argument("--out", required=True, help="write deny.json here (refuses an existing file)")
    q = sub.add_parser("plan", help="windows.json from a file of mesh boxes and the pinned deny.json")
    q.add_argument("spec", help="JSON of mesh names, boxes and catalog fields (see the module text)")
    q.add_argument("--deny", required=True, help="the part's frozen deny.json (from `deny`)")
    q.add_argument("--deny-sha256", required=True, help="its sha256, as pinned in the part's code-sha256 block")
    q.add_argument("--claims", action="append", default=[], help="a registry entry this freeze claims (repeatable)")
    q.add_argument("--out", help="write windows.json here (refuses an existing file); default: print")
    a = p.parse_args(argv)
    if a.out and Path(a.out).exists():
        print(f"refused: {a.out} exists", file=sys.stderr)
        return 2
    try:
        if a.cmd == "deny":
            text = json.dumps(deny_doc(a.registry), indent=1) + "\n"
        else:
            deny, entries = load_deny(a.deny, a.deny_sha256)
            spec = json.loads(Path(a.spec).read_text())
            text = json.dumps(plan(spec, entries, a.claims, deny), indent=1) + "\n"
    except Refused as e:
        print(e, file=sys.stderr)
        return 3
    if a.out:
        Path(a.out).write_text(text)
        print("wrote", a.out, "sha256", hashlib.sha256(text.encode()).hexdigest())
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
