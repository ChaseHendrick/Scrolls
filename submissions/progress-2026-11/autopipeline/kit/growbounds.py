"""Growth bounds: refuse a growth seed outside the scan volume, and fail a grown surface that lies wholly outside it.

Why it exists. villa's surface growth (`vc_grow_seg_from_seed` and the tools around it), given a seed point outside
the volume, saved a surface lying wholly outside the volume and still reported success (fixed upstream in villa PR
#2572; Community report, read from its description only). kit's wrappers that hand a seed to a growth run check it
here first, and the ones that read a grown surface back check that at least one valid vertex lies inside.

Axis order. Volume shapes are zarr order (z, y, x), always. A point is given in the order its wrapper uses:
"xyz" (villa's `--seed x y z`, tifxyz vertices, kit's trace tool) or "zyx" (array indices). A point counts as
inside when every coordinate is finite and 0 <= value < size on its axis: 0 and size - 1 are inside, size is not.
No clamp and no skip: an outside seed is refused with its value, the bounds and the axis order named.

When a wrapper cannot know the volume's shape it records `unchecked(why)` in its output instead of inventing one.

  check_point(point, shape_zyx, order)     {"checked": True, "ok", "seed", "order", "shape_zyx", "outside": [...]}
  require_inside(point, shape_zyx, order)  the same record, or SeedBoundsError with a message naming everything
  unchecked(why)                           the record of a check that could not run
  volume_shape(location)                   (level 0's shape z, y, x, None) or (None, why), from the zarr header
  vertices_inside(xs, ys, zs, shape_zyx)   counts of valid tifxyz vertices inside and outside; all_outside
  surface_inside(path, shape_zyx)          vertices_inside of a tifxyz folder's x.tif, y.tif and z.tif
"""

import math

ORDERS = ("xyz", "zyx")
ZYX = ("z", "y", "x")


class SeedBoundsError(ValueError):
    pass


def shape_zyx(shape):
    """The last three sizes of a shape as ints (z, y, x); SeedBoundsError when they are not three positive ints."""
    try:
        s = [int(v) for v in list(shape)[-3:]]
    except (TypeError, ValueError) as exc:
        raise SeedBoundsError(f"volume shape {shape!r} is not a list of sizes") from exc
    if len(s) != 3 or any(v < 1 for v in s):
        raise SeedBoundsError(f"volume shape {shape!r} needs three positive sizes (z, y, x)")
    return s


def _axes(order):
    if order not in ORDERS:
        raise SeedBoundsError(f"axis order {order!r} is not one of {', '.join(ORDERS)}")
    return tuple(order)


def _inside(v, size):
    return isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v < size


def check_point(point, shape, order="xyz"):
    """The bounds record of one point given in `order` against a volume of `shape` (z, y, x)."""
    axes = _axes(order)
    s = shape_zyx(shape)
    try:
        p = [float(v) for v in point]
    except (TypeError, ValueError) as exc:
        raise SeedBoundsError(f"seed {point!r} is not three numbers") from exc
    if len(p) != 3:
        raise SeedBoundsError(f"seed {point!r} is not three numbers ({', '.join(axes)})")
    size = dict(zip(ZYX, s))
    outside = [{"axis": a, "value": v, "bound": [0, size[a]]} for a, v in zip(axes, p) if not _inside(v, size[a])]
    rec = {"checked": True, "ok": not outside, "seed": p, "order": order, "shape_zyx": s, "outside": outside}
    if outside:
        other = "zyx" if order == "xyz" else "xyz"     # the same numbers read in the other axis order
        if all(_inside(v, size[a]) for a, v in zip(other, p)):
            rec["inside_if_reversed"] = True
    return rec


def message(rec, what="seed"):
    """One line naming the point, the axis order, each axis outside with its bounds, and the volume's shape."""
    order = ", ".join(rec["order"])
    seed = "[" + ", ".join(f"{v:g}" for v in rec["seed"]) + "]"
    bad = "; ".join(f"{o['axis']} {o['value']:g} is not in [0, {o['bound'][1]})" for o in rec["outside"])
    sz, sy, sx = rec["shape_zyx"]
    text = (f"{what} {seed} ({order}) lies outside the volume: {bad}; volume shape z, y, x {rec['shape_zyx']}, so "
            f"x must lie in [0, {sx}), y in [0, {sy}) and z in [0, {sz}). A growth run from it saves a surface "
            "outside the volume")
    if rec.get("inside_if_reversed"):
        text += f"; read as {', '.join(reversed(rec['order']))} it would lie inside: check the axis order"
    return text


def require_inside(point, shape, order="xyz", what="seed"):
    rec = check_point(point, shape, order)
    if not rec["ok"]:
        raise SeedBoundsError(message(rec, what))
    return rec


def unchecked(why, seed=None, order="xyz"):
    """The record of a bounds check that could not run, so the output says so instead of passing silently."""
    rec = {"checked": False, "ok": None, "why": str(why), "order": order}
    if seed is not None:
        rec["seed"] = [float(v) for v in seed]
    return rec


def volume_shape(location, timeout=15.0):
    """(shape z, y, x of level 0, None), or (None, why) when the header cannot be read. Reads zarr headers only."""
    from . import vc3d_audit
    try:
        text = str(location)
        kw = {"rate": 0, "timeout": timeout, "retries": 1} if "://" in text else {}
        lv, _ = vc3d_audit.levels(vc3d_audit.open_store(text, **kw))
        meta = lv[0]["meta"]
        if meta is None:
            return None, f"{location}: level 0 has no header"
        return shape_zyx(meta["shape"]), None
    except Exception as exc:     # any failure to read a header leaves the check unrun, and recorded as such
        return None, f"could not read the volume's shape from {location}: {exc}"[:400]


def _valid(x, y, z):
    return (x == x and y == y and z == z and math.isfinite(x) and math.isfinite(y) and math.isfinite(z)
            and not (x == -1 and y == -1 and z == -1) and bool(x or y or z))


def vertices_inside(xs, ys, zs, shape):
    """Counts of a tifxyz grid's valid vertices (x, y, z in volume voxels; -1, NaN or all zero is invalid) inside
    and outside a volume of `shape` (z, y, x). all_outside: at least one valid vertex and none inside."""
    sz, sy, sx = shape_zyx(shape)
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        x, y, z = (np.asarray(v, dtype=np.float64).ravel() for v in (xs, ys, zs))
        with np.errstate(invalid="ignore"):
            ok = (np.isfinite(x) & np.isfinite(y) & np.isfinite(z) & ~((x == -1) & (y == -1) & (z == -1))
                  & ((x != 0) | (y != 0) | (z != 0)))
            ins = ok & (x >= 0) & (x < sx) & (y >= 0) & (y < sy) & (z >= 0) & (z < sz)
        valid, inside = int(ok.sum()), int(ins.sum())
        return {"valid": valid, "inside": inside, "outside": valid - inside, "shape_zyx": [sz, sy, sx],
                "all_outside": valid > 0 and inside == 0}
    valid = inside = 0
    for x, y, z in zip(xs, ys, zs):
        if not _valid(x, y, z):
            continue
        valid += 1
        if 0 <= x < sx and 0 <= y < sy and 0 <= z < sz:
            inside += 1
    return {"valid": valid, "inside": inside, "outside": valid - inside, "shape_zyx": [sz, sy, sx],
            "all_outside": valid > 0 and inside == 0}


def surface_inside(path, shape):
    """vertices_inside of the tifxyz folder `path`."""
    from pathlib import Path

    from . import vc3d_io
    p = Path(path)
    x, y, z = (vc3d_io.read_tiff(p / f"{a}.tif").data for a in "xyz")
    rec = vertices_inside(x, y, z, shape)
    rec["path"] = str(p)
    return rec


def surface_message(rec):
    return (f"the grown surface {rec.get('path')} lies wholly outside the volume: none of its {rec['valid']} valid "
            f"vertices (x, y, z) is inside shape z, y, x {rec['shape_zyx']}; a growth run from a seed outside the "
            "volume does this (villa PR #2572), so it is a failure, not a surface")
