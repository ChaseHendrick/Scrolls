"""Community surface tables for the Segment Atlas: ATLAS-15k's recto surface patches, measured like published meshes.

  python -m kit atlascomm build OUT [--measure SCROLL ...] [--limit N] [--shards I ...] [--revision REV]
  python -m kit atlascomm refresh OUT [--revision REV]   # move a built table to a new revision: new columns only

ATLAS-15k (Qual, 27 Nov 2026, https://huggingface.co/datasets/Qualzz20/ATLAS-15k; CC BY-NC 4.0 until 6 Dec 2026, MIT
since; a 3DINK_PRIZE_ALLOWED column since 7 Dec 2026) holds 14,678 recto
surface patches on 28 open-data scrolls: per patch an id, the scan, voxel size, bounding box, area, and x, y, z node
grids 2 voxels apart (-1 where empty). `build` reads its parquet shards one at a time and writes OUT/atlas-15k.csv
and OUT/atlas-15k.jsonl, one row per patch: the dataset's own metadata for every patch and, for the scrolls named by
--measure, the Segment Atlas numbers of kit.atlas.measure (area, isometry, holes, folds, stretched nodes, extents) on
the patch grid. Rows of other scrolls carry the metadata only, with `measured` false. Each shard is deleted once
read, so the disk holds one shard (about 480 MB) at a time.

It needs pyarrow and huggingface_hub (imported only by `build`). The table links the dataset and the public scans;
it copies no node grid.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

DATASET = "Qualzz20/ATLAS-15k"
REVISION = "fabd0c5496d5584a5f4c5783ee60d471198e182f"   # 7 Dec 2026: same patches as ac4b982a, plus 3DINK_PRIZE_ALLOWED
FIRST_REVISION = "ac4b982a1dc105a861e090ecb60cbff4578b5187"   # the revision first read, 27 Nov 2026
LICENSE_UPSTREAM = "mit"        # since 6 Dec 2026 (CC BY-NC 4.0 before); the scans stay CC BY-NC 4.0
SHARDS = 18
STEP_VX = 2.0                                          # the card: neighbouring nodes are 2 voxels apart
META = ("id", "scroll", "scan", "voxel_um", "size_vx", "centre_xyz", "box_min_xyz", "box_max_xyz", "area_cm2")
MEASURED = ("grid_h", "grid_w", "nodes_filled", "filled_share", "area_cm2_measured", "edge_p5", "edge_p50",
            "edge_p95", "within_10pct", "within_25pct", "median_abs_log", "angle_p5", "angle_p50", "angle_p95",
            "holes_nodes", "holes_mm2", "folds_nodes", "folds_mm2", "stretched_nodes", "stretched_mm2", "clean",
            "extent_x_mm", "extent_y_mm", "extent_z_mm")
COLUMNS = ("id", "scroll", "volume", "scan", "voxel_um", "size_x", "size_y", "centre_x", "centre_y", "centre_z",
           "box_min_x", "box_min_y", "box_min_z", "box_max_x", "box_max_y", "box_max_z", "area_cm2", "measured") \
    + MEASURED + ("error", "prize_3dink_allowed")
UPSTREAM_FLAG = "3DINK_PRIZE_ALLOWED"     # the upstream column copied as prize_3dink_allowed
DOCS = {
    "id": ("string", "", "the patch id in ATLAS-15k"),
    "scroll": ("string", "", "scroll id as ATLAS-15k spells it"),
    "volume": ("string", "", "the volume name in the patch's scan URL"),
    "scan": ("string", "", "the scan the patch was traced in (a zarr URL on the open-data bucket)"),
    "voxel_um": ("number", "um", "voxel size of that scan"),
    "size_x": ("integer", "nodes", "grid width"), "size_y": ("integer", "nodes", "grid height"),
    "centre_x": ("integer", "voxels", "patch centre, x"), "centre_y": ("integer", "voxels", "patch centre, y"),
    "centre_z": ("integer", "voxels", "patch centre, z"),
    "box_min_x": ("integer", "voxels", "bounding box, lowest x"), "box_min_y": ("integer", "voxels", "lowest y"),
    "box_min_z": ("integer", "voxels", "lowest z"), "box_max_x": ("integer", "voxels", "bounding box, highest x"),
    "box_max_y": ("integer", "voxels", "highest y"), "box_max_z": ("integer", "voxels", "highest z"),
    "area_cm2": ("number", "cm2", "the area ATLAS-15k gives"),
    "measured": ("boolean", "", "true when this atlas measured the patch grid (the scrolls listed in the section)"),
    "area_cm2_measured": ("number", "cm2", "area_cm2 as this atlas measures published meshes"),
    "error": ("string", "", "why a patch of a measured scroll was not measured; empty when it was"),
    "prize_3dink_allowed": ("boolean", "", "ATLAS-15k's own 3DINK_PRIZE_ALLOWED value for the patch, copied as "
                                           "published; not a ruling of this dataset or of the Vesuvius Challenge"),
}


class AtlasCommError(Exception):
    pass


def volume_of(scan):
    """The volume name in a scan URL (.../volumes/NAME.zarr/0), or the URL when it has none."""
    if "/volumes/" in scan:
        return scan.split("/volumes/")[1].split(".zarr")[0]
    return scan


def segment(x, y, z, voxel_um, source=""):
    """A kit.tifxyz Segment from one patch's x, y, z grids (rows of lists, -1 where no node)."""
    import numpy as np
    from . import tifxyz
    xyz = np.stack([np.asarray(x, np.float32), np.asarray(y, np.float32), np.asarray(z, np.float32)], -1)
    if xyz.ndim != 3:
        raise AtlasCommError(f"{source}: x, y and z must be 2D grids of one shape")
    valid = np.isfinite(xyz).all(-1) & (xyz > -0.5).all(-1)
    return tifxyz.Segment(xyz, valid, {"scale": [1 / STEP_VX, 1 / STEP_VX]}, source, voxel_um)


def row_of(rec, measure=False):
    """One table row from one dataset record: its metadata, and the atlas numbers when measure is true."""
    out = {k: None for k in COLUMNS}
    out.update(prize_3dink_allowed=rec.get(UPSTREAM_FLAG))
    out.update(id=rec["id"], scroll=rec["scroll"], scan=rec["scan"], volume=volume_of(rec["scan"]),
               voxel_um=round(float(rec["voxel_um"]), 4), area_cm2=round(float(rec["area_cm2"]), 4), measured=False)
    out["size_x"], out["size_y"] = rec["size_vx"]
    for k, v in (("centre", rec["centre_xyz"]), ("box_min", rec["box_min_xyz"]), ("box_max", rec["box_max_xyz"])):
        out[f"{k}_x"], out[f"{k}_y"], out[f"{k}_z"] = v
    if measure:
        from . import atlas
        try:
            nums, _ = atlas.measure(segment(rec["x"], rec["y"], rec["z"], float(rec["voxel_um"]), rec["id"]))
            nums["area_cm2_measured"] = nums.pop("area_cm2")
            out.update({k: nums.get(k) for k in MEASURED})
            out["measured"] = True
        except Exception as exc:   # one bad patch must not stop the table
            out["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return out


def docs():
    """(type, unit, meaning) for every column: DOCS, and the Segment Atlas's own for the measured numbers."""
    from . import atlas
    return {c: DOCS.get(c) or atlas.COLUMN_DOCS[c] for c in COLUMNS}


def write(out_dir, rows):
    import csv
    from . import atlasqa
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "atlas-15k.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(out / "atlas-15k.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r[k]) for k in COLUMNS})
    d = docs()
    atlasqa.write_parquet(out / "atlas-15k.parquet", COLUMNS, {c: d[c][0] for c in COLUMNS}, rows)


def upstream_flags(revision=REVISION):
    """{patch id: 3DINK_PRIZE_ALLOWED} read column by column from the dataset's parquet shards (no node grid)."""
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem
    fs = HfFileSystem()
    out = {}
    for i in range(SHARDS):
        path = f"datasets/{DATASET}@{revision}/data/train-{i:05d}-of-{SHARDS:05d}.parquet"
        with fs.open(path, "rb") as f:
            t = pq.read_table(f, columns=["id", UPSTREAM_FLAG])
        out.update(zip(t.column("id").to_pylist(), t.column(UPSTREAM_FLAG).to_pylist()))
        print(f"PROGRESS shard {i + 1}/{SHARDS}: {len(out)} ids", flush=True)
    return out


def refresh(out_dir, revision=REVISION, flags=None):
    """Move a built table (OUT/atlas-15k.jsonl) to a new revision without measuring again: add the upstream flag
    column, rewrite CSV, JSON lines and Parquet, and the per-scroll file. Refuses when the patch ids differ."""
    out = Path(out_dir)
    rows = [json.loads(line) for line in open(out / "atlas-15k.jsonl", encoding="utf-8") if line.strip()]
    flags = upstream_flags(revision) if flags is None else flags
    ours, theirs = {r["id"] for r in rows}, set(flags)
    if ours != theirs:
        raise AtlasCommError(f"revision {revision[:12]} has other patches: {len(theirs - ours)} new, "
                             f"{len(ours - theirs)} gone; rebuild with `build` instead")
    rows = [{**{k: None for k in COLUMNS}, **r, "prize_3dink_allowed": flags[r["id"]]} for r in rows]
    write(out, rows)
    _scrolls_file(out, rows, revision)
    return rows


def _scrolls_file(out, rows, revision):
    Path(out, "atlas-15k-scrolls.json").write_text(json.dumps(
        {"dataset": DATASET, "revision": revision, "license": "MIT (patches, since 6 Dec 2026); scans CC BY-NC 4.0",
         "scrolls": summary(rows)}, indent=1) + "\n")


def summary(rows):
    by = {}
    for r in rows:
        s = by.setdefault(r["scroll"], {"scroll": r["scroll"], "patches": 0, "area_cm2": 0.0, "measured": 0,
                                        "clean": 0})
        s["patches"] += 1
        s["area_cm2"] = round(s["area_cm2"] + (r["area_cm2"] or 0), 2)
        s["measured"] += bool(r["measured"])
        s["clean"] += bool(r.get("clean"))
        s.setdefault("prize_3dink_allowed", 0)
        s["prize_3dink_allowed"] += r.get("prize_3dink_allowed") in (True, "True", "true")
    return [by[k] for k in sorted(by)]


def build(out_dir, measure=(), limit=None, shards=None, revision=REVISION, workdir=None):
    import pyarrow.parquet as pq
    from huggingface_hub import hf_hub_download
    measure = set(measure)
    rows, t0 = [], time.time()
    for i in (shards if shards is not None else range(SHARDS)):
        tmp = tempfile.mkdtemp(prefix="atlas-15k-", dir=workdir)
        try:
            path = hf_hub_download(DATASET, f"data/train-{i:05d}-of-{SHARDS:05d}.parquet", repo_type="dataset",
                                   revision=revision, cache_dir=tmp)
            pf = pq.ParquetFile(path)
            for batch in pf.iter_batches(batch_size=64):
                for rec in batch.to_pylist():
                    rows.append(row_of(rec, rec["scroll"] in measure))
                    if limit and len(rows) >= limit:
                        break
                if limit and len(rows) >= limit:
                    break
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print(f"PROGRESS shard {i + 1}/{SHARDS}: {len(rows)} rows, {time.time() - t0:.0f} s", flush=True)
        if limit and len(rows) >= limit:
            break
    write(out_dir, rows)
    _scrolls_file(out_dir, rows, revision)
    return rows


FOLDER = "atlas-15k"          # where the table sits inside the Segment Atlas dataset
def _table(out_dir):
    """The table file the config points at: Parquet when it was written (pyarrow installed), else the CSV."""
    pq = Path(out_dir) / FOLDER / "atlas-15k.parquet"
    return f"{FOLDER}/atlas-15k.parquet" if pq.is_file() else f"{FOLDER}/atlas-15k.csv"


def config(out_dir):
    return f"- config_name: atlas-15k\n  data_files:\n  - split: train\n    path: {_table(out_dir)}\n"


def schema_of(out_dir):
    """The `schema` entry of the atlas-15k config for provenance.json, or None when OUT has no table."""
    from . import atlasqa
    if not (Path(out_dir) / FOLDER / "atlas-15k.csv").is_file():
        return None
    import csv
    with open(Path(out_dir) / FOLDER / "atlas-15k.csv", newline="") as f:
        n = sum(1 for _ in csv.reader(f)) - 1
    entry = atlasqa.schema_entry(_table(out_dir), COLUMNS, docs(), [None] * n)
    return entry


def source_entry(revision=REVISION):
    return {"name": "ATLAS-15k community surface patches (Qual)", "url": f"https://huggingface.co/datasets/{DATASET}",
            "license": LICENSE_UPSTREAM, "revision": revision,
            "ref": "patch metadata and, on measured scrolls, the patch grids; no grid is copied"}


def card_section(rows):
    """The Segment Atlas card section for the ATLAS-15k table, its numbers computed from the rows."""
    import statistics as st
    m = [r for r in rows if r.get("measured") in (True, "True")]
    num = (lambda r, k: float(r[k]) if r.get(k) not in (None, "") else None)
    ratio = sorted(num(r, "area_cm2_measured") / num(r, "area_cm2") for r in m
                   if num(r, "area_cm2") and num(r, "area_cm2_measured") is not None)
    within = [num(r, "within_10pct") for r in m if num(r, "within_10pct") is not None]
    fold = [num(r, "folds_nodes") / num(r, "nodes_filled") for r in m if num(r, "nodes_filled")]
    scrolls = {r["scroll"] for r in rows}
    mscrolls = {r["scroll"] for r in m}
    pct = (lambda a, q: a[min(len(a) - 1, int(q * len(a)))])
    stats = ""
    if ratio:
        stats = (f"Measured area agrees with the dataset's own: median ratio {st.median(ratio):.3f} (5th to 95th "
                 f"percentile {pct(ratio, 0.05):.3f} to {pct(ratio, 0.95):.3f}). Median share of edges within 10 % "
                 f"of the 2 voxel step: {st.median(within):.3f}. The fold and stretch flags were set for meshes "
                 f"with steps of about 20 voxels; at a 2 voxel step voxel noise raises them (median fold share "
                 f"{100 * st.median(fold):.1f} %), so compare them between patches, not with published meshes.\n\n")
    allowed = sum(1 for r in rows if str(r.get("prize_3dink_allowed")) in ("True", "true"))
    d = docs()
    table = "\n".join(f"| `{c}` | {d[c][0]} | {d[c][1]} | {d[c][2]} |" for c in COLUMNS)
    return (f"""## Community surfaces: ATLAS-15k (config `atlas-15k`)

ATLAS-15k is Qual's dataset of recto surface patches traced in the level 0 scans of open-data scrolls
([{DATASET}](https://huggingface.co/datasets/{DATASET}), first published 27 Nov 2026; MIT since 6 Dec 2026, CC BY-NC
4.0 before). `{FOLDER}/atlas-15k.parquet` (and `.csv`, `.jsonl`) has one row per patch,
{len(rows):,} patches on {len(scrolls)} scrolls: the dataset's own metadata (scan, voxel size, grid size, centre, bounding box, area) for every
patch, the numbers this atlas gives published segments (area, isometry, holes, folds, stretched nodes, extents) for
{len(m):,} patches on {len(mscrolls)} scrolls so far, and the upstream `3DINK_PRIZE_ALLOWED` value as
`prize_3dink_allowed` ({allowed:,} patches true). Other rows carry the metadata only, with `measured` false. Node grids
are not copied: read them from the dataset.

""" + stats + f"""| Column | Type | Unit | Meaning |
| --- | --- | --- | --- |
{table}

Built with `python -m kit atlascomm build`, moved to dataset revision {REVISION[:12]} with `python -m kit atlascomm
refresh` (the same patches as {FIRST_REVISION[:12]}, plus the flag column). `prize_3dink_allowed` is copied as
ATLAS-15k publishes it; it is not a ruling of this dataset. Credit: Qual for the patches; the Vesuvius Challenge for
the scans (CC BY-NC 4.0), which is why this table stays CC BY-NC 4.0 like the rest of the atlas.
`{FOLDER}/atlas-15k-scrolls.json` gives patches, area, measured, clean and flag counts per scroll.
""")


def add_to_card(text, out_dir):
    """The atlas card with the ATLAS-15k config and section added when OUT/atlas-15k/atlas-15k.csv exists, else the
    card unchanged. The config goes at the end of the YAML configs; the section before the card's changelog when it
    has one, else at the end."""
    import csv
    path = Path(out_dir) / FOLDER / "atlas-15k.csv"
    if not path.is_file() or "config_name: atlas-15k" in text:
        return text
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    head, sep, body = text.partition("\n---\n")
    if not sep or "configs:" not in head:
        raise AtlasCommError("the atlas card has no YAML configs block to extend")
    head = head.rstrip("\n") + "\n" + config(out_dir).rstrip("\n")
    section = card_section(rows)
    i = body.find("\n## Changelog")
    body = (body[:i + 1] + section + "\n" + body[i + 1:]) if i >= 0 else body.rstrip("\n") + "\n\n" + section
    return head + sep + body


def build_parser(p):
    sub = p.add_subparsers(dest="atlascomm_cmd", required=True)
    b = sub.add_parser("build", help="read ATLAS-15k shard by shard and write the patch table")
    b.add_argument("out", help="output folder")
    b.add_argument("--measure", action="append", default=[], metavar="SCROLL",
                   help="measure the patch grids of this scroll (repeatable); others get metadata only")
    b.add_argument("--limit", type=int, help="stop after N rows (a test)")
    b.add_argument("--shards", type=int, nargs="+", help="only these shard numbers (0 to 17)")
    b.add_argument("--revision", default=REVISION, help="dataset revision (default: the one read on 27 Nov 2026)")
    b.add_argument("--workdir", help="where each shard is downloaded while it is read")
    r = sub.add_parser("refresh", help="move a built table to a new revision, adding new upstream columns only")
    r.add_argument("out", help="the folder with atlas-15k.jsonl")
    r.add_argument("--revision", default=REVISION)
    return p


def cmd_atlascomm(args):
    try:
        if args.atlascomm_cmd == "refresh":
            rows = refresh(args.out, args.revision)
            print(f"{len(rows)} rows moved to {args.revision[:12]} -> {args.out}")
            return 0
        rows = build(args.out, args.measure, args.limit, args.shards, args.revision, args.workdir)
    except (AtlasCommError, OSError) as exc:
        print(f"atlascomm: {exc}", file=sys.stderr)
        return 2
    m = sum(r["measured"] for r in rows)
    print(f"{len(rows)} rows ({m} measured) -> {args.out}")
    return 0


def main(argv=None):
    p = build_parser(argparse.ArgumentParser(prog="python -m kit atlascomm", description=__doc__.splitlines()[0]))
    return cmd_atlascomm(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
