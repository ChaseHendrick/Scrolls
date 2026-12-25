"""Set a tifxyz mesh's meta.json scale to its measured per-axis grid step (no vertex moves).

A tifxyz folder (x.tif, y.tif, z.tif and meta.json) declares its grid step in meta.json's `scale`: scale[0] is grid
steps per voxel along columns, scale[1] along rows, so 0.05 means one vertex every 20 voxels. A renderer sizes its
canvas from it (columns / scale[0] by rows / scale[1]), so a mesh whose real vertex spacing differs from the declared
one renders squeezed or stretched on that axis.

This module measures the median 3D length of the grid edges between valid neighboring vertices, per axis (a vertex
is invalid when a coordinate is negative, as villa's -1, or not finite; with `winding_column_ranges` in meta.json no
column edge crosses from one winding to the next), and writes scale = [1 / column step, 1 / row step]. The value the
mesh was built at is kept under `scale_nominal` (set once, never overwritten) and the change is recorded under
`scale_rescaled` {declared, measured_step_voxels, by}. Code that needs the construction step (a regrid to a fixed
step, a frame check) reads `nominal_scale(meta)`.

    python3 -m kit tifxyzrescale MESH_OR_ROOT [--dry-run] [--json] [--nominal-view OUT]

MESH_OR_ROOT is one tifxyz folder or a folder searched for them. Rewrites are atomic and idempotent: a second run
finds every mesh unchanged. Standard library plus numpy and tifffile. Geometry only: no CT, ink or label is read.
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path

VERSION = 1
BY = f"kit.tifxyzrescale v{VERSION}"
COORDS = ("x", "y", "z")


class RescaleError(Exception):
    pass


def _np():
    import numpy
    return numpy


def nominal_scale(meta):
    """The scale a mesh was built at: `scale_nominal`, else `scale_rescaled.declared`, else `scale` (or None)."""
    meta = meta or {}
    if "scale_nominal" in meta:
        v = meta["scale_nominal"]
    elif isinstance(meta.get("scale_rescaled"), dict):
        v = meta["scale_rescaled"].get("declared")
    else:
        v = meta.get("scale")
    return list(v) if v else None


def checked_scale(scale):
    """SCALE as it is when it is None or two positive finite numbers; RescaleError for anything else."""
    if scale is None:
        return None
    if len(scale) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
                                  for v in scale):
        raise RescaleError(f"meta.json scale {scale!r} is not two positive numbers")
    return scale


def valid_of(x, y, z):
    np = _np()
    v = np.ones(np.shape(x), bool)
    for a in (x, y, z):
        a = np.asarray(a)
        v &= np.isfinite(a) & (a > -0.5)
    return v


def _column_pair_mask(width, meta):
    """(W - 1,) bool: column edge j to j + 1 lies inside one winding's column range (all edges without ranges)."""
    np = _np()
    ranges = (meta or {}).get("winding_column_ranges")
    if not ranges:
        return np.ones(max(0, width - 1), bool)
    m = np.zeros(max(0, width - 1), bool)
    for a, b in ranges:
        a, b = max(0, int(a)), min(width, int(b))
        if b - a >= 2:
            m[a:b - 1] = True
    return m


def median_steps(x, y, z, meta=None):
    """Per axis {"pairs": n, "step_vox": median edge length or None}: {"cols": ..., "rows": ...}. Columns are the
    edges (i, j) to (i, j + 1), rows (i, j) to (i + 1, j); both ends valid."""
    np = _np()
    x, y, z = (np.asarray(a, dtype=np.float64) for a in (x, y, z))
    if x.ndim != 2 or x.shape != y.shape or x.shape != z.shape:
        raise RescaleError(f"x, y, z must be 2D grids of one shape, not {x.shape}, {y.shape}, {z.shape}")
    ok = valid_of(x, y, z)
    P = np.stack([x, y, z], -1)
    out = {}
    lc = np.linalg.norm(P[:, 1:] - P[:, :-1], axis=-1)
    mc = ok[:, 1:] & ok[:, :-1] & _column_pair_mask(x.shape[1], meta)[None, :]
    lr = np.linalg.norm(P[1:] - P[:-1], axis=-1)
    mr = ok[1:] & ok[:-1]
    for name, ln, m in (("cols", lc, mc), ("rows", lr, mr)):
        e = ln[m]
        e = e[e > 0]
        out[name] = {"pairs": int(e.size), "step_vox": float(np.median(e)) if e.size else None}
    return out


def rescaled_meta(meta, x, y, z, by=BY):
    """(new meta dict, record). The new meta has scale = [1 / column step, 1 / row step], `scale_nominal` kept from
    the first rescale and `scale_rescaled`. An axis with no measurable edge keeps its nominal value (record status
    'partial'); with neither axis measurable the meta is returned unchanged (status 'unmeasured')."""
    meta = dict(meta or {})
    nominal = checked_scale(nominal_scale(meta))
    st = median_steps(x, y, z, meta)
    steps = [st["cols"]["step_vox"], st["rows"]["step_vox"]]
    rec = {"nominal": nominal, "old_scale": meta.get("scale"), "pairs": [st["cols"]["pairs"], st["rows"]["pairs"]],
           "measured_step_voxels": [None if s is None else round(s, 4) for s in steps]}
    if all(s is None for s in steps):
        rec.update(status="unmeasured", new_scale=meta.get("scale"))
        return meta, rec
    new = []
    for k, s in enumerate(steps):
        if s is not None:
            new.append(1.0 / s)
        elif nominal and len(nominal) > k and nominal[k]:
            new.append(float(nominal[k]))
        else:
            raise RescaleError(f"axis {k} has no measurable edge and no declared scale to keep")
    if nominal:
        meta["scale_nominal"] = nominal
        rec["deviation"] = [None if s is None or not nominal[k] else round(s * float(nominal[k]) - 1.0, 4)
                            for k, s in enumerate(steps)]
    meta["scale_rescaled"] = {"declared": nominal, "measured_step_voxels": rec["measured_step_voxels"], "by": by}
    meta["scale"] = new
    rec.update(status="partial" if None in steps else "rescaled", new_scale=new)
    return meta, rec


def _write_json_atomic(path, obj):
    path = Path(path)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=1) + "\n")
    os.replace(tmp, path)


def read_grid(folder):
    import tifffile
    folder = Path(folder)
    meta = _read_meta(folder)
    x, y, z = (tifffile.imread(str(folder / f"{c}.tif")) for c in COORDS)
    return x, y, z, meta


def rescale_folder(folder, dry_run=False, by=BY):
    """Rescale one tifxyz folder in place (atomic). Returns its record; status 'unchanged' when meta.json already
    holds what this would write (nothing is written then), 'would-rescale' (or 'would-rescale-partial') on a dry
    run."""
    folder = Path(folder)
    x, y, z, meta = read_grid(folder)
    new, rec = rescaled_meta(meta, x, y, z, by)
    rec = {"mesh": str(folder), **rec}
    if rec["status"] == "unmeasured":
        return rec
    recorded = "scale_rescaled" not in meta or (
        new.get("scale_nominal") == meta.get("scale_nominal")
        and new["scale_rescaled"].get("declared") == (meta.get("scale_rescaled") or {}).get("declared"))
    same = _close(new.get("scale"), meta.get("scale")) and recorded   # a correct scale needs no record added
    if same:
        rec["status"] = "unchanged"
        return rec
    if dry_run:
        rec["status"] = "would-rescale" + ("-partial" if rec["status"] == "partial" else "")
        return rec
    _write_json_atomic(folder / "meta.json", new)
    return rec


def _close(a, b, rel=1e-9):
    if not a or not b or len(a) != len(b):
        return False
    return all(math.isclose(float(p), float(q), rel_tol=rel, abs_tol=0.0) for p, q in zip(a, b))


def find_meshes(root):
    """ROOT itself when it is a tifxyz folder, else every tifxyz folder under it (sorted)."""
    root = Path(root)

    def is_mesh(d):
        return (d / "meta.json").is_file() and all((d / f"{c}.tif").is_file() for c in COORDS)

    if is_mesh(root):
        return [root]
    return sorted(p.parent for p in root.rglob("meta.json") if is_mesh(p.parent))


def run(path, dry_run=False, by=BY):
    meshes = find_meshes(path)
    rows = []
    for m in meshes:
        try:
            rows.append(rescale_folder(m, dry_run, by))
        except (RescaleError, OSError, ValueError, TypeError) as exc:
            rows.append({"mesh": str(m), "status": "error", "error": str(exc)})
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"schema": "tifxyzrescale/1", "root": str(path), "dry_run": bool(dry_run), "by": by, "counts": counts,
            "meshes": rows}


def _read_meta(folder):
    meta = json.loads((Path(folder) / "meta.json").read_text())
    if not isinstance(meta, dict):
        raise RescaleError(f"{folder}: meta.json is not a JSON object")
    return meta


def nominal_view(path, out):
    """Copy every tifxyz folder under PATH to the same relative place under OUT with meta.json's scale set back to
    its nominal value (nominal_scale), for code that reads `scale` as the step the grid was built at. PATH is left
    as it is. OUT must not be PATH or lie inside it, and must not exist yet or be an empty folder: everything is
    checked before the first file is written. Returns the record."""
    import shutil
    path, out = Path(path), Path(out)
    if out.resolve() == path.resolve() or path.resolve() in out.resolve().parents:
        raise RescaleError(f"the nominal view {out} must lie outside {path}")
    if os.path.lexists(out) and (not out.is_dir() or any(out.iterdir())):
        raise RescaleError(f"the nominal view {out} exists and is not an empty folder; give a new one")
    meshes = find_meshes(path)
    metas = [_read_meta(m) for m in meshes]
    nominal = []
    for m, meta in zip(meshes, metas):
        try:
            nominal.append(checked_scale(nominal_scale(meta)))
        except (RescaleError, TypeError) as exc:
            raise RescaleError(f"{m}: {exc}") from exc
    rows = []
    for m, meta, nom in zip(meshes, metas, nominal):
        rel = m.relative_to(path) if m != path else Path(".")
        dest = out / rel
        dest.mkdir(parents=True, exist_ok=True)
        for f in m.iterdir():
            if f.is_file() and f.name != "meta.json":
                shutil.copy2(f, dest / f.name)
        view = dict(meta)
        if nom:
            view["scale"] = nom
        view["nominal_view_of"] = str(m)
        _write_json_atomic(dest / "meta.json", view)
        rows.append({"mesh": str(m), "view": str(dest), "scale": view.get("scale"), "measured_scale": meta.get("scale")})
    return {"schema": "tifxyzrescale-nominal-view/1", "root": str(path), "out": str(out), "meshes": rows}


def build_parser(p=None):
    p = p or argparse.ArgumentParser(prog="kit tifxyzrescale", description=__doc__.split("\n\n")[0])
    p.add_argument("path", metavar="MESH_OR_ROOT", help="a tifxyz folder, or a folder searched for them")
    p.add_argument("--dry-run", action="store_true", help="measure and report; write nothing")
    p.add_argument("--json", action="store_true", help="print the record as JSON")
    p.add_argument("--nominal-view", metavar="OUT", help="write a copy under OUT whose meta.json scale is the nominal "
                   "(built) one; MESH_OR_ROOT is unchanged. OUT must lie outside MESH_OR_ROOT and be new or empty")
    return p


def main(argv=None, args=None):
    a = args or build_parser().parse_args(argv)
    if sys.stdout.isatty() and not a.json:
        try:
            from . import termstyle
            termstyle.script()
        except Exception:  # noqa: BLE001 - plain output when the style cannot load
            pass
    if not Path(a.path).exists():
        print(f"tifxyzrescale: {a.path} does not exist", file=sys.stderr)
        return 2
    if getattr(a, "nominal_view", None):
        try:
            rec = nominal_view(a.path, a.nominal_view)
        except (RescaleError, OSError, ValueError, TypeError) as exc:
            print(f"tifxyzrescale: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(rec, indent=1) if a.json else f"{len(rec['meshes'])} meshes: nominal view in {a.nominal_view}")
        return 0 if rec["meshes"] else 2
    try:
        rec = run(a.path, a.dry_run)
    except ImportError as exc:
        print(f"tifxyzrescale needs numpy and tifffile (pip install numpy tifffile): {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rec, indent=1))
    else:
        for r in rec["meshes"]:
            if r["status"] == "error":
                print(f"{r['mesh']}: error: {r['error']}")
                continue
            st = r.get("measured_step_voxels") or [None, None]
            print(f"{r['mesh']}: {r['status']}  step cols {st[0]} rows {st[1]} voxels  "
                  f"scale {r.get('old_scale')} -> {r.get('new_scale')}")
        print(f"{len(rec['meshes'])} meshes: " + ", ".join(f"{k} {v}" for k, v in sorted(rec["counts"].items()))
              + (" (dry run, nothing written)" if a.dry_run else ""))
    if not rec["meshes"]:
        return 2
    return 1 if rec["counts"].get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
