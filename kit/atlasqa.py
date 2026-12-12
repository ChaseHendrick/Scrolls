"""Segment Atlas v2 helpers: QA flags and quality tiers, dates, first-seen history, typed Parquet tables and the
catalog of the bucket's published representations (predicted surfaces, fibers, umbilici).

Everything here works on rows kit.atlas already measured, or on bucket listings: nothing reads a volume, a mesh grid
or a prediction's data. kit.atlas calls it from `write` and `build`; the functions are pure where they can be, so the
tests can plant one fault per flag.
"""
import datetime
import re

from . import find as _find

LICENSE = "cc-by-nc-4.0"
SOURCE = "vesuvius-challenge-open-data"

# flag: (rule in words, test on a measured row). Order is the order flags are written in `qa_flags`.
QA_FLAGS = {
    "error": ("the mesh could not be measured (`error` is not empty)", lambda r: bool(r.get("error"))),
    "no_voxel_size": ("no voxel size is known, so `area_cm2` and the extents are empty",
                      lambda r: not r.get("error") and not r.get("voxel_um")),
    "voxel_guess": ("the voxel size is the scroll's only volume's, not read from the mesh's own name or volume",
                    lambda r: r.get("voxel_um_from") == "the scroll's only volume"),
    "holes": ("`holes_nodes` > 0", lambda r: (r.get("holes_nodes") or 0) > 0),
    "folds": ("`folds_nodes` > 0", lambda r: (r.get("folds_nodes") or 0) > 0),
    "stretched": ("`stretched_nodes` > 0", lambda r: (r.get("stretched_nodes") or 0) > 0),
    "sparse": ("`filled_share` < 0.5: most of the grid has no node", lambda r: _lt(r.get("filled_share"), 0.5)),
    "anisotropic": ("`within_10pct` < 0.9: over a tenth of the edges are off the promised step by more than 10 %",
                    lambda r: _lt(r.get("within_10pct"), 0.9)),
    "area_mismatch": ("`meta_area_ratio` outside 0.95 to 1.05: the area disagrees with the one VC3D wrote",
                      lambda r: r.get("meta_area_ratio") is not None
                      and not 0.95 <= float(r["meta_area_ratio"]) <= 1.05),
    "tiny": ("`area_cm2` < 1", lambda r: _lt(r.get("area_cm2"), 1.0)),
}
# flags that still allow tier B when the flagged area is small
MINOR = {"holes", "folds", "stretched", "voxel_guess"}
DEFECT_SHARE_B = 0.01          # tier B: holes, folds and stretched nodes cover under 1 % of the area
QUALITY = {
    "A": "measured, with an area, and no QA flag",
    "B": "only `holes`, `folds`, `stretched` or `voxel_guess`, and holes, folds and stretched nodes cover under 1 % of "
         "the area",
    "C": "measured with an area, but with any other flag or more flagged area",
    "U": "ungraded: not measured, or no voxel size so no area",
}


def _lt(v, bound):
    try:
        return v is not None and v != "" and float(v) < bound
    except (TypeError, ValueError):
        return False


def flags_of(row):
    """The QA flags of one mesh row, in QA_FLAGS order."""
    return [f for f, (_, test) in QA_FLAGS.items() if test(row)]


def quality_of(row, flags=None):
    """The quality tier (A, B, C or U) of one mesh row."""
    flags = flags_of(row) if flags is None else flags
    if "error" in flags or row.get("area_cm2") in (None, ""):
        return "U"
    if not flags:
        return "A"
    defect = sum(float(row.get(k) or 0) for k in ("holes_mm2", "folds_mm2", "stretched_mm2"))
    area_mm2 = float(row["area_cm2"]) * 100.0
    if set(flags) <= MINOR and area_mm2 > 0 and defect / area_mm2 < DEFECT_SHARE_B:
        return "B"
    return "C"


_STAMP = re.compile(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})")


def segment_date(segment):
    """YYYY-MM-DD from a segment name that starts with a 14-digit timestamp, else None."""
    m = _STAMP.match(segment or "")
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def derive(rows, built, first_seen=None):
    """Add the derived columns to mesh rows in place: segment_date, first_seen, qa_flags, quality, license, source.
    first_seen keeps a row's own value, else takes first_seen[id] (a history backfill), else the build date."""
    day = str(built)[:10]
    first_seen = first_seen or {}
    for r in rows:
        r["segment_date"] = segment_date(r.get("segment"))
        r["first_seen"] = r.get("first_seen") or first_seen.get(r["id"]) or day
        fl = flags_of(r)
        r["qa_flags"] = ";".join(fl)
        r["quality"] = quality_of(r, fl)
        r["license"] = LICENSE
        r["source"] = SOURCE
    return rows


def first_seen_from_history(snapshots):
    """{id: earliest date} from (date, ids) pairs, such as one per daily revision of the published atlas."""
    out = {}
    for day, ids in snapshots:
        for i in ids:
            if i not in out or str(day) < out[i]:
                out[i] = str(day)[:10]
    return out


def new_since(rows, day, key="first_seen"):
    """Rows whose key is on or after day (YYYY-MM-DD)."""
    return [r for r in rows if r.get(key) and str(r[key]) >= str(day)]


# ---------------------------------------------------------------- typed tables

ARROW = {"string": "string", "integer": "int64", "number": "float64", "boolean": "bool_", "date": "string",
         "datetime": "string", "list": "string"}


def _cast(v, typ):
    if v is None or v == "":
        return None
    if isinstance(v, (list, tuple)):
        v = ";".join(str(x) for x in v)
    if typ == "integer":
        return int(float(v))
    if typ == "number":
        return float(v)
    if typ == "boolean":
        return v if isinstance(v, bool) else str(v).strip().lower() == "true"
    return str(v)


def write_parquet(path, columns, types, rows):
    """A Parquet file with one typed column per name (types: name to string, integer, number, boolean, date,
    datetime or list; lists are joined by ';' as in the CSV). Returns False when pyarrow is not installed."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        return False
    arrays = {}
    for c in columns:
        t = types.get(c, "string")
        arrays[c] = pa.array([_cast(r.get(c), t) for r in rows], type=getattr(pa, ARROW[t])())
    pq.write_table(pa.table(arrays), path, compression="zstd")
    return True


def schema_entry(path, columns, docs, rows):
    """A `schema` entry of provenance.json (scroll dataset card standard 0.2) from (type, unit, meaning) docs."""
    cols = []
    for c in columns:
        typ, unit, doc = docs[c]
        item = {"name": c, "type": typ, "doc": re.sub(r"`", "", doc)}
        if unit:
            item["unit"] = unit
        cols.append(item)
    return {"path": path, "rows": len(rows), "columns": cols}


# ---------------------------------------------------------------- representations catalog

REP_COLUMNS = ("scroll", "category", "kind", "name", "volume", "model", "level", "format", "url")
REP_DOCS = {
    "scroll": ("string", "", "scroll id as the bucket spells it"),
    "category": ("string", "", "folder under `SCROLL/representations/`, such as `predictions` or `umbilicus`"),
    "kind": ("string", "", "for predictions, the folder under it (such as `surfaces`, `fibers`, `lasagna`); else empty"),
    "name": ("string", "", "the published file or folder name"),
    "volume": ("string", "", "the first 14-digit timestamp in the name: the scan volume it was made from, when the "
                             "name follows that pattern"),
    "model": ("string", "", "the second 14-digit timestamp in the name: the model or run, when there is one"),
    "level": ("string", "", "the resolution level in the name (such as `L0`, `L2`), when there is one"),
    "format": ("string", "", "the name's suffix: `zarr`, `json`, `normal-grids` and so on"),
    "url": ("string", "", "the file or folder on the open-data bucket"),
}
_TS = re.compile(r"(?<!\d)(\d{14})(?!\d)")
_LEVEL = re.compile(r"-(L\d)-")


def rep_row(scroll, category, kind, name, url):
    stamps = _TS.findall(name)
    lv = _LEVEL.search(name)
    base = name.rstrip("/")
    fmt = base.rsplit(".", 1)[-1] if "." in base else ""
    return {"scroll": scroll, "category": category, "kind": kind, "name": base,
            "volume": stamps[0] if stamps else None, "model": stamps[1] if len(stamps) > 1 else None,
            "level": lv.group(1) if lv else None, "format": fmt, "url": url}


def survey_representations(scrolls, list_keys, get=_find.http_get):
    """Every item under SCROLL/representations/ (two folder levels for predictions, one for the rest), from bucket
    listings only: [{REP_COLUMNS}] sorted. Nothing inside an item is read."""
    rows = []
    for s in scrolls:
        cats, _ = list_keys(f"{s}/representations/", get)
        for cat_prefix in cats:
            category = cat_prefix.rstrip("/").rsplit("/", 1)[-1]
            sub, keys = list_keys(cat_prefix, get)
            if category == "predictions":
                for kind_prefix in sub:
                    kind = kind_prefix.rstrip("/").rsplit("/", 1)[-1]
                    items, files = list_keys(kind_prefix, get)
                    for p in items + [k["key"] for k in files]:
                        rows.append(rep_row(s, category, kind, p[len(kind_prefix):],
                                            f"{_find.BUCKET}/{p.rstrip('/')}"))
            else:
                for p in sub + [k["key"] for k in keys]:
                    rows.append(rep_row(s, category, "", p[len(cat_prefix):], f"{_find.BUCKET}/{p.rstrip('/')}"))
    return sorted(rows, key=lambda r: (r["scroll"], r["category"], r["kind"], r["name"]))
