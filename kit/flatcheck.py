"""Flattening distortion score: how far a flattening is from an isometry, per triangle, with a map (`kit flatcheck`).

A flattening maps a surface in the scan to the plane of its render. Papyrus barely stretches, so a good flattening
of a well traced sheet is close to an isometry, and where it is not, letters in the render are stretched, squeezed
or slanted. This measures that, triangle by triangle, for two kinds of input:

  tifxyz folder  x/y/z.tif (level-0 voxels, -1 for no node) and meta.json `scale`. The grid is its own
                 parameterization: node (row r, column c) sits at (c / scale[0], r / scale[1]) voxels in the plane,
                 which is where a --scale 1 render of it puts that node. Each quad of four valid nodes is split
                 as villa's vc_tifxyz2obj splits it: (c10, c00, c01) and
                 (c10, c01, c11). A raw trace measures the tracer's own spacing; a flattened tifxyz (vc_flatten,
                 flatboi through VC3D, lasagna, obj2tifxyz) measures the flattening as resampled onto its grid.
  OBJ file       `v` lines are 3D, `vt` lines the flattening, and each face corner's texture index picks its UV, so
                 per-corner UVs and UV seams are measured as written. Polygons are split into fans. Faces without
                 texture indices are refused.

Per triangle, J is the 2 x 2 Jacobian of the map from the 3D triangle (in its own orthonormal frame, so the 3D axis
order and handedness do not matter) to its flattened image, and s1 >= s2 are its singular values (closed form). The
global scale g = sqrt(sum |A_2D| / sum A_3D) (flattened length per 3D length; 1 for a tifxyz whose declared scale is
right) is divided out, so a flattening that is an isometry up to one uniform scale scores zero:

  area       log(s1 s2 / g^2) = log(|A_2D| / A_3D) - log(g^2): above 0 is stretched in the render, below 0 squeezed
  conformal  log(s1 / s2): angle distortion, 0 for a conformal map whatever its scale; a shear k gives 2 asinh(k / 2)
  stretch    max(|log(s1 / g)|, |log(s2 / g)|): the worst length change in any direction (isometric distortion)

Summaries are weighted by 3D area (each quantile is a share of the surface, not of the triangles): p1, p5, median,
p95 and p99 of `area`; median, p95, p99, mean and max of `conformal` and `stretch`; the share of the surface beyond
5 % and 25 %; Sander et al.'s L2 and Linf stretch, normalized so 1 is the optimum (Sander, Snyder,
Gortler and Hoppe 2001, https://doi.org/10.1145/383259.383307); and the mean symmetric Dirichlet energy (4 at an
isometry).

Fold-overs: the flattened orientation is the sign of the summed signed UV area (a mirrored flattening, such as one
whose u was flipped, folds nothing). A triangle whose signed UV area has the other sign is flipped and counted;
one whose UV area is below 1e-9 of what its 3D area would give is degenerate in UV and counted apart. Both assume a
consistently oriented mesh, which is what vc_tifxyz2obj and flatboi write. A tifxyz grid cannot fold in its own
plane, so it always counts 0 here; a trace that folds in 3D needs a 3D check. Triangles with no 3D area
(below 1e-9 of the median) are left out and counted.

Map (`--map OUT.tif`, `--png OUT.png`): one metric per pixel, float32 TIFF with NaN where no triangle is.
For a tifxyz it is the canvas of vc_render_tifxyz at `--render-scale` (canvas_shape and grid_of_pixel below, copied
from the public AutoPipeline release: the formula of villa's render canvas), so at 1 it is the
same size as the render and each pixel shows the triangle that render pixel samples. For an OBJ it is the UV plane rasterized at
`--render-scale` pixels per voxel of 3D length (pixel = g / render_scale UV units, rows down v, columns along u,
origin at the UV minimum); that is the flattening's own frame, not registered to any render, and pixels that lie
inside two triangles (an overlap in UV) are counted. The PNG is a fixed color scale: `area` from blue (squeezed)
through white to red (stretched), the others from white to red, saturating at --limit (default log 1.25); gray is no
triangle, black a flipped triangle or an overlap.

  python3 -m kit flatcheck MESH [--every N] [--json OUT.json] [--map OUT.tif] [--png OUT.png]
      [--metric area|conformal|stretch] [--render-scale 1.0] [--limit 0.2231]

Needs numpy only (tifffile is tried for a TIFF kit.vc3d_io cannot read). Deterministic. A distortion map is
geometry, not a reading and not evidence of ink.
"""
import argparse
import json
import math
import struct
import sys
from pathlib import Path

DEGENERATE = 1e-9                   # relative area below which a triangle, or its UV image, counts as degenerate
SHARES = (0.05, 0.25)               # share of the surface beyond 5 % and 25 % (on the log scale, log(1 + t))
METRICS = ("area", "conformal", "stretch")
DEFAULT_LIMIT = math.log(1.25)      # the PNG saturates at 25 %
MAX_TRIANGLES = 12_000_000          # about 5 GB of float64 work arrays; use --every on a bigger grid
RASTER_CHUNK = 4_000_000            # candidate pixels per rasterizing step of an OBJ map
MAX_PIXELS = 400_000_000            # pixels of one map
MAX_TRIANGLE_SIDE = 8_000           # pixels along one OBJ triangle's box; its whole square is worked on at once
VERSION = 1


class FlatError(ValueError):
    pass


def _np():
    try:
        import numpy
    except ImportError as exc:      # pragma: no cover - numpy is in every environment that runs this
        raise FlatError("kit flatcheck needs numpy") from exc
    return numpy


# ---------------------------------------------------------------- inputs

def _cut(path):
    """True when a strip or tile of the TIFF ends past the end of the file. kit.vc3d_io.read_tiff fills what is
    missing with zeros, which would be measured as part of the surface."""
    from . import _surfio, vc3d_io
    try:
        _, tags = vc3d_io.tiff_tags(Path(path).read_bytes())
        offsets, counts = (tags[324], tags[325]) if 322 in tags else (tags[273], tags[279])
    except (ValueError, KeyError, IndexError, struct.error):
        return False                        # not a TIFF, or a damaged header: the reader says so
    return _surfio.blocks_cut(path, offsets, counts)


def _read_grid(path):
    """One float grid of a tifxyz: kit's own TIFF reader (uncompressed, LZW, deflate, packbits, float predictor),
    then tifffile for anything else; -1 marks no node, as in villa."""
    np = _np()
    from . import _surfio, vc3d_io
    if not Path(path).is_file():
        raise FlatError(f"{path}: missing (not a tifxyz folder)")
    try:
        if _cut(path):
            raise FlatError(f"{path}: {_surfio.CUT}")
        r = vc3d_io.read_tiff(path)
        return np.asarray(r.floats(), np.float64).reshape(r.h, r.w)
    except vc3d_io.IOFormatError as first:
        try:
            import tifffile
            arr = np.asarray(tifffile.imread(str(path)), np.float64)
        except Exception as exc:                       # no tifffile, or no codec for this file either
            raise FlatError(f"{path}: cannot read ({first}; {exc})") from exc
        if arr.ndim != 2:
            raise FlatError(f"{path}: not a 2-D grid")
        return arr


def load_tifxyz(folder, every=1, max_triangles=MAX_TRIANGLES):
    """A tifxyz folder as triangles with the grid as their flattening. Returns a dict with p (T, 3, 3) corners in
    voxels, q (T, 3, 2) the grid positions (column / scale[0], row / scale[1]) of the same corners, and, for the
    map, cell (T, 2) the (row, column) of each triangle's quad in the sampled grid, half (T,) 0 for (c10, c00, c01)
    and 1 for (c10, c01, c11), the full grid shape, scale and `every`."""
    np = _np()
    d = Path(folder)
    every = int(every)
    if every < 1:
        raise FlatError(f"--every is a positive whole number, not {every}")
    if (d / "meta.json").exists() and not (d / "meta.json").is_file():
        raise FlatError(f"{d}: meta.json is not a regular file")
    try:
        meta = json.loads((d / "meta.json").read_text())
        sx, sy = (float(v) for v in meta["scale"][:2])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FlatError(f"{d}: meta.json with a two-number scale is needed ({exc})") from exc
    if not (math.isfinite(sx) and math.isfinite(sy) and sx > 0 and sy > 0):
        raise FlatError(f"{d}: meta.json scale {meta['scale']} is not positive and finite")
    xs, ys, zs = (_read_grid(d / f"{a}.tif") for a in "xyz")
    if not xs.shape == ys.shape == zs.shape:
        raise FlatError(f"{d}: x, y and z tifs must be 2-D grids of one size")
    valid = (xs > -0.5) & (ys > -0.5) & (zs > -0.5) & np.isfinite(xs) & np.isfinite(ys) & np.isfinite(zs)
    H, W = xs.shape
    X = np.stack([xs, ys, zs], -1)[::every, ::every]
    ok = valid[::every, ::every]
    h, w = ok.shape
    if h < 2 or w < 2:
        raise FlatError(f"{d}: a {H} x {W} grid sampled every {every} has no quad")
    quad = ok[:-1, :-1] & ok[:-1, 1:] & ok[1:, :-1] & ok[1:, 1:]
    r, c = np.nonzero(quad)
    if 2 * r.size > max_triangles:
        raise FlatError(f"{d}: {2 * r.size} triangles is over {max_triangles}; sample the grid with --every")
    if not r.size:
        raise FlatError(f"{d}: no quad of four valid nodes")
    su, sv = every / sx, every / sy                       # plane step in voxels per sampled node
    c00, c01, c10, c11 = (r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)

    def corners(*nodes):
        P = np.stack([X[n] for n in nodes], 1)
        Q = np.stack([np.stack([n[1] * su, n[0] * sv], -1) for n in nodes], 1).astype(np.float64)
        return P, Q

    P0, Q0 = corners(c10, c00, c01)
    P1, Q1 = corners(c10, c01, c11)
    n = r.size
    return {"kind": "tifxyz", "path": str(d), "p": np.concatenate([P0, P1]), "q": np.concatenate([Q0, Q1]),
            "cell": np.concatenate([np.stack([r, c], 1)] * 2), "half": np.repeat(np.array([0, 1], np.int8), n),
            "shape": [H, W], "scale": [sx, sy], "every": every, "valid_nodes": int(valid.sum())}


def _obj_index(token, count, what, line_no):
    k = int(token)
    if k == 0:
        raise FlatError(f"line {line_no}: OBJ {what} index 0")
    k = k - 1 if k > 0 else count + k
    if k < 0:
        raise FlatError(f"line {line_no}: OBJ {what} index {token} is before the first one")
    return k


def load_obj(path, max_triangles=MAX_TRIANGLES):
    """An OBJ as triangles with their per-corner UVs. Returns a dict with p (T, 3, 3) from `v`, q (T, 3, 2) from
    `vt` by each corner's texture index, and face (T,) the OBJ face each triangle came from (polygons are fans)."""
    np = _np()
    p = Path(path)
    V, VT, FV, FT, face = [], [], [], [], []
    nface = 0
    try:
        handle = p.open(encoding="utf-8", errors="strict")
    except OSError as exc:
        raise FlatError(f"{p}: {exc}") from exc
    with handle:
        for line_no, line in enumerate(handle, 1):
            if line.startswith("v "):
                parts = line.split()
                if len(parts) < 4:
                    raise FlatError(f"{p}:{line_no}: a vertex needs three coordinates")
                V.append((float(parts[1]), float(parts[2]), float(parts[3])))
            elif line.startswith("vt "):
                parts = line.split()
                if len(parts) < 3:
                    raise FlatError(f"{p}:{line_no}: a texture coordinate needs two values")
                VT.append((float(parts[1]), float(parts[2])))
            elif line.startswith("f "):
                tokens = line.split("#", 1)[0].split()[1:]
                if len(tokens) < 3:
                    raise FlatError(f"{p}:{line_no}: a face needs three corners")
                cv, ct = [], []
                for tok in tokens:
                    bits = tok.split("/")
                    if len(bits) < 2 or not bits[1]:
                        raise FlatError(f"{p}:{line_no}: face corner {tok!r} has no texture index (no flattening)")
                    cv.append(_obj_index(bits[0], len(V), "vertex", line_no))
                    ct.append(_obj_index(bits[1], len(VT), "texture", line_no))
                for k in range(1, len(tokens) - 1):
                    FV.append((cv[0], cv[k], cv[k + 1]))
                    FT.append((ct[0], ct[k], ct[k + 1]))
                    face.append(nface)
                nface += 1
                if len(FV) > max_triangles:
                    raise FlatError(f"{p}: over {max_triangles} triangles")
    if not FV:
        raise FlatError(f"{p}: no faces")
    V, VT = np.asarray(V, np.float64).reshape(-1, 3), np.asarray(VT, np.float64).reshape(-1, 2)
    FV, FT = np.asarray(FV, np.int64), np.asarray(FT, np.int64)
    if FV.max() >= len(V) or FT.max() >= len(VT):
        raise FlatError(f"{p}: a face refers to a vertex or texture coordinate that is not in the file")
    if not (np.isfinite(V).all() and np.isfinite(VT).all()):
        raise FlatError(f"{p}: non-finite coordinates")
    return {"kind": "obj", "path": str(p), "p": V[FV], "q": VT[FT], "face": np.asarray(face, np.int64),
            "faces": nface, "vertices": len(V), "texture_coordinates": len(VT)}


def load(path, every=1, max_triangles=MAX_TRIANGLES):
    p = Path(path)
    if p.is_dir():
        return load_tifxyz(p, every, max_triangles)
    if p.exists() and not p.is_file():              # a pipe would be waited on for ever
        raise FlatError(f"{p}: not a regular file")
    if p.suffix.lower() == ".obj":
        if every != 1:
            raise FlatError("--every applies to a tifxyz grid, not an OBJ")
        return load_obj(p, max_triangles)
    raise FlatError(f"{p}: not a tifxyz folder or an .obj file")


# ---------------------------------------------------------------- per triangle

def jacobians(p, q):
    """Per triangle: (3D area, signed UV area, s1, s2) of the map from the 3D triangle p (T, 3, 3) to its image q
    (T, 3, 2). The 3D triangle is put in its own frame (x along edge 0-1, y toward corner 2), where its corner
    matrix [[a, b], [0, h]] has a positive determinant; J = (UV edges) times that matrix's inverse. A triangle with
    no 3D area gives NaN."""
    np = _np()
    p = np.asarray(p, np.float64)
    q = np.asarray(q, np.float64)
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    d1, d2 = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        a = np.linalg.norm(e1, axis=1)
        twice3 = np.linalg.norm(np.cross(e1, e2), axis=1)
        b = np.einsum("ij,ij->i", e1, e2) / a
        h = twice3 / a
        j11, j21 = d1[:, 0] / a, d1[:, 1] / a
        j12, j22 = (d2[:, 0] - d1[:, 0] * b / a) / h, (d2[:, 1] - d1[:, 1] * b / a) / h
        E, F = (j11 + j22) / 2, (j11 - j22) / 2
        G, Hh = (j21 + j12) / 2, (j21 - j12) / 2
        qn, rn = np.hypot(E, Hh), np.hypot(F, G)
    twice2 = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    return twice3 / 2, twice2 / 2, qn + rn, np.abs(qn - rn)


def per_triangle(area3, area2, s1, s2):
    """Normalize by the global scale and classify. Returns (record, fields) where fields holds per-triangle arrays:
    measured, flipped, degenerate_uv (bool), weight (3D area, 0 where not measured) and area, conformal, stretch,
    sander_l2sq, linf, sdir (NaN where not measured)."""
    np = _np()
    fin = np.isfinite(area3) & np.isfinite(area2) & np.isfinite(s1) & np.isfinite(s2)
    pos = fin & (area3 > 0)
    if not pos.any():
        raise FlatError("no triangle has 3D area")
    ok3 = pos & (area3 > DEGENERATE * float(np.median(area3[pos])))
    sum3 = float(area3[ok3].sum())
    signed = float(area2[ok3].sum())
    orientation = 1 if signed >= 0 else -1
    g2 = float(np.abs(area2[ok3]).sum()) / sum3
    if not g2 > 0:
        raise FlatError("the flattening has no area")
    g = math.sqrt(g2)
    with np.errstate(divide="ignore", invalid="ignore"):
        rel = np.where(ok3, orientation * area2 / (area3 * g2), np.nan)     # det of J / g^2, flipped below 0
    degenerate_uv = ok3 & (np.abs(rel) <= DEGENERATE)
    flipped = ok3 & (rel < -DEGENERATE)
    measured = ok3 & ~degenerate_uv
    nan = np.full(area3.shape, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        n1, n2 = s1 / g, s2 / g
        area = np.where(measured, np.log(np.abs(rel)), nan)
        conformal = np.where(measured, np.log(s1 / s2), nan)
        stretch = np.where(measured, np.maximum(np.abs(np.log(n1)), np.abs(np.log(n2))), nan)
        l2sq = np.where(measured, (1 / n1 ** 2 + 1 / n2 ** 2) / 2, nan)
        linf = np.where(measured, 1 / n2, nan)
        sdir = np.where(measured, n1 ** 2 + n2 ** 2 + 1 / n1 ** 2 + 1 / n2 ** 2, nan)
    weight = np.where(measured, area3, 0.0)
    rec = {"triangles": int(area3.size), "measured": int(measured.sum()),
           "degenerate_3d": int((~ok3).sum()), "degenerate_uv": int(degenerate_uv.sum()),
           "flipped": int(flipped.sum()),
           "flipped_area_share": _r(float(area3[flipped].sum()) / sum3),
           "uv_orientation": "as stored" if orientation > 0 else "mirrored",
           "area_3d": _r(sum3, 6), "area_uv": _r(float(np.abs(area2[ok3]).sum()), 6), "global_scale": _r(g, 6)}
    return rec, {"measured": measured, "flipped": flipped, "degenerate_uv": degenerate_uv, "weight": weight,
                 "area": area, "conformal": conformal, "stretch": stretch, "sander_l2sq": l2sq, "linf": linf,
                 "sdir": sdir}


def _r(x, nd=6):
    return None if x is None or not math.isfinite(x) else round(float(x), nd)


def wquantile(values, weights, qs):
    """Weighted quantiles (the smallest value whose cumulative weight reaches q of the total), deterministic."""
    np = _np()
    order = np.argsort(values, kind="stable")
    v, cw = values[order], np.cumsum(weights[order])
    total = cw[-1]
    return [float(v[min(int(np.searchsorted(cw, q * total, side="left")), v.size - 1)]) for q in qs]


def summarise(fields):
    """Area-weighted summaries of the per-triangle fields."""
    np = _np()
    m, w = fields["measured"], fields["weight"]
    if not m.any():
        raise FlatError("no triangle could be measured")
    wm = w[m]
    tot = float(wm.sum())

    def mean(a):
        return _r(float((a[m] * wm).sum() / tot))

    out = {}
    a = fields["area"][m]
    p1, p5, p50, p95, p99 = wquantile(a, wm, (0.01, 0.05, 0.5, 0.95, 0.99))
    ab95, ab99 = wquantile(np.abs(a), wm, (0.95, 0.99))
    out["area"] = {"p1": _r(p1), "p5": _r(p5), "median": _r(p50), "p95": _r(p95), "p99": _r(p99),
                   "abs_p95": _r(ab95), "abs_p99": _r(ab99), "mean": mean(fields["area"])}
    for key in ("conformal", "stretch"):
        a = fields[key][m]
        q50, q95, q99 = wquantile(a, wm, (0.5, 0.95, 0.99))
        out[key] = {"median": _r(q50), "p95": _r(q95), "p99": _r(q99), "mean": mean(fields[key]),
                    "max": _r(float(a.max()))}
    out["share_over"] = {}
    for t in SHARES:
        lim = math.log1p(t)
        pct = f"{round(t * 100)}pct"
        for key, a in (("area", np.abs(fields["area"][m])), ("conformal", fields["conformal"][m]),
                       ("stretch", fields["stretch"][m])):
            out["share_over"][f"{key}_{pct}"] = _r(float(wm[a > lim].sum()) / tot)
    out["sander"] = {"l2": _r(math.sqrt(float((fields["sander_l2sq"][m] * wm).sum()) / tot)),
                     "linf": _r(float(fields["linf"][m].max()))}
    out["symmetric_dirichlet_mean"] = mean(fields["sdir"])
    return out


def measure(mesh):
    """The flatcheck record and per-triangle fields of a loaded mesh (load_tifxyz, load_obj)."""
    area3, area2, s1, s2 = jacobians(mesh["p"], mesh["q"])
    rec, fields = per_triangle(area3, area2, s1, s2)
    head = {"input": mesh["path"], "kind": mesh["kind"], "version": VERSION}
    if mesh["kind"] == "tifxyz":
        head.update(grid=mesh["shape"], scale=mesh["scale"], every=mesh["every"], valid_nodes=mesh["valid_nodes"],
                    flattening="the grid itself: node (r, c) at (c / scale[0], r / scale[1]) voxels")
    else:
        head.update(faces=mesh["faces"], vertices=mesh["vertices"], texture_coordinates=mesh["texture_coordinates"],
                    flattening="the OBJ's vt, by each face corner's texture index")
    rec = {**head, **rec, **summarise(fields), "weighting": "3D area",
           "units": "area, conformal and stretch are natural logs: 0.0488 is 5 %, 0.2231 is 25 %; global_scale is "
                    "flattened length per 3D length",
           "note": "Measures the flattening only, not whether the surface follows one sheet. Geometry, not a reading."}
    return rec, fields


# ---------------------------------------------------------------- the render canvas

def canvas_shape(mesh, render_scale=1.0):
    """(H, W) of vc_render_tifxyz's canvas for this surface."""
    rows, cols = mesh["shape"]
    sx, sy = mesh["scale"]
    w = max(1, int(math.floor(cols * render_scale / sx + 0.5)))
    h = max(1, int(math.floor(rows * render_scale / sy + 0.5)))
    return h, w


def grid_of_pixel(mesh, R, C, render_scale=1.0):
    """Fractional grid (row, col) that canvas pixel rows R and columns C sample (any broadcastable arrays)."""
    np = _np()
    rows, cols = mesh["shape"]
    sx, sy = mesh["scale"]
    h, w = canvas_shape(mesh, render_scale)
    gx = cols / 2.0 + (np.asarray(C, dtype=np.float64) - (w - 1) / 2.0) * sx / render_scale
    gy = rows / 2.0 + (np.asarray(R, dtype=np.float64) - (h - 1) / 2.0) * sy / render_scale
    return gy, gx


# ---------------------------------------------------------------- maps

def tifxyz_map(mesh, values, render_scale=1.0, band=512):
    """Per-pixel `values` (one per triangle of load_tifxyz) on vc_render_tifxyz's canvas at render_scale: the pixel
    takes the triangle of the grid cell its sample point falls in. NaN where no triangle is."""
    np = _np()
    H, W = mesh["shape"]
    every = mesh["every"]
    geo = {"shape": [H, W], "scale": mesh["scale"]}
    h, w = canvas_shape(geo, render_scale)
    if h * w > MAX_PIXELS:
        raise FlatError(f"a {h} x {w} map is over {MAX_PIXELS} pixels; lower --render-scale")
    hc, wc = (H - 1) // every, (W - 1) // every          # quads of the grid sampled every `every` nodes
    lut = np.full((2, max(hc, 1), max(wc, 1)), np.nan, np.float32)
    cell, half = mesh["cell"], mesh["half"]
    lut[half, cell[:, 0], cell[:, 1]] = values
    out = np.empty((h, w), np.float32)
    C = np.arange(w)[None, :]
    for r0 in range(0, h, band):
        R = np.arange(r0, min(h, r0 + band))[:, None]
        gy, gx = grid_of_pixel(geo, R, C, render_scale)
        gy, gx = np.broadcast_to(gy / every, (R.size, w)), np.broadcast_to(gx / every, (R.size, w))
        i, j = np.floor(gy).astype(np.int64), np.floor(gx).astype(np.int64)
        inside = (i >= 0) & (i < hc) & (j >= 0) & (j < wc)
        tri = ((gy - i) + (gx - j) > 1).astype(np.int64)
        band_out = np.full(gy.shape, np.nan, np.float32)
        band_out[inside] = lut[tri[inside], i[inside], j[inside]]
        out[r0:r0 + R.size] = band_out
    return out, {"frame": "vc_render_tifxyz canvas", "render_scale": render_scale, "shape": [h, w]}


def uv_owner(mesh, global_scale, render_scale=1.0, max_pixels=MAX_PIXELS):
    """Rasterize the UV triangles at `render_scale` pixels per voxel of 3D length. Returns (owner, overlap, record):
    owner (h, w) the triangle each pixel center lies in (-1 for none; where several cover it, the last in file
    order), overlap True where a pixel center lies strictly inside two or more triangles."""
    np = _np()
    q = mesh["q"]
    px = global_scale / render_scale
    lo = q.reshape(-1, 2).min(0)
    hi = q.reshape(-1, 2).max(0)
    w = max(1, int(math.ceil((hi[0] - lo[0]) / px - 1e-9)))      # pixel centers at (j + 0.5) px from the minimum
    h = max(1, int(math.ceil((hi[1] - lo[1]) / px - 1e-9)))
    if h * w > max_pixels:
        raise FlatError(f"a {h} x {w} UV map is over {max_pixels} pixels; lower --render-scale")
    X = (q[:, :, 0] - lo[0]) / px - 0.5          # pixel (row i, column j) has its center at (j, i) here
    Y = (q[:, :, 1] - lo[1]) / px - 0.5
    j0 = np.clip(np.ceil(X.min(1)), 0, w - 1).astype(np.int64)
    j1 = np.clip(np.floor(X.max(1)), -1, w - 1).astype(np.int64)
    i0 = np.clip(np.ceil(Y.min(1)), 0, h - 1).astype(np.int64)
    i1 = np.clip(np.floor(Y.max(1)), -1, h - 1).astype(np.int64)
    side = np.maximum(np.maximum(j1 - j0 + 1, i1 - i0 + 1), 0)
    if int(side.max()) > MAX_TRIANGLE_SIDE:
        raise FlatError(f"one triangle is {int(side.max())} pixels across (at most {MAX_TRIANGLE_SIDE}); lower "
                        "--render-scale")
    owner = np.full(h * w, -1, np.int32)
    inside = np.zeros(h * w, np.int32)
    order = np.argsort(side, kind="stable")
    sides = side[order]
    start, n = 0, order.size
    while start < n:
        s = max(int(sides[start]), 1)
        stop = min(n, start + max(1, RASTER_CHUNK // (s * s)))
        while stop - start > 1 and (stop - start) * max(int(sides[stop - 1]), 1) ** 2 > RASTER_CHUNK:
            stop = start + max(1, (stop - start) // 2)
        t, k = order[start:stop], int(sides[stop - 1])
        start = stop
        if k == 0:
            continue                              # no pixel center in these triangles' boxes
        oy, ox = np.divmod(np.arange(k * k), k)
        I = i0[t, None] + oy[None, :]
        J = j0[t, None] + ox[None, :]
        keep = (I <= i1[t, None]) & (J <= j1[t, None])
        x0, y0, x1, y1, x2, y2 = (A[t, c, None] for c in range(3) for A in (X, Y))
        e0 = (x1 - x0) * (I - y0) - (y1 - y0) * (J - x0)
        e1 = (x2 - x1) * (I - y1) - (y2 - y1) * (J - x1)
        e2 = (x0 - x2) * (I - y2) - (y0 - y2) * (J - x2)
        tol = np.abs((x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)) * 1e-9
        hit = keep & (((e0 >= -tol) & (e1 >= -tol) & (e2 >= -tol)) | ((e0 <= tol) & (e1 <= tol) & (e2 <= tol)))
        strict = keep & (((e0 > tol) & (e1 > tol) & (e2 > tol)) | ((e0 < -tol) & (e1 < -tol) & (e2 < -tol)))
        flat = I * w + J
        tt = np.broadcast_to(t.astype(np.int32)[:, None], flat.shape)
        np.maximum.at(owner, flat[hit], tt[hit])
        np.add.at(inside, flat[strict], 1)
    overlap = inside >= 2
    return owner.reshape(h, w), overlap.reshape(h, w), {
        "frame": "UV plane (rows down v, columns along u, origin at the UV minimum)", "render_scale": render_scale,
        "pixel_uv_units": _r(px, 9), "origin_uv": [_r(float(lo[0]), 6), _r(float(lo[1]), 6)], "shape": [h, w],
        "overlap_pixels": int(overlap.sum())}


def from_owner(owner, values):
    """Per-pixel values of the triangle each pixel belongs to (NaN for none)."""
    np = _np()
    out = np.full(owner.shape, np.nan, np.float32)
    has = owner >= 0
    out[has] = np.asarray(values, np.float32)[owner[has]]
    return out


def colour(img, metric, limit=DEFAULT_LIMIT, black=None):
    """RGB uint8 of a map on a fixed scale (see the module docstring)."""
    np = _np()
    v = np.asarray(img, np.float64)
    nod = ~np.isfinite(v)
    t = np.clip(np.where(nod, 0.0, v) / limit, -1.0, 1.0)
    if metric != "area":
        t = np.clip(t, 0.0, 1.0)
    fade = (255 * (1 - np.abs(t))).round().astype(np.uint8)
    full = np.full(v.shape, 255, np.uint8)
    red = np.stack([full, fade, fade], -1)
    blue = np.stack([fade, fade, full], -1)
    rgb = np.where((t < 0)[..., None], blue, red)
    rgb[nod] = (200, 200, 200)
    if black is not None:
        rgb[np.asarray(black, bool)] = (0, 0, 0)
    return rgb


def write_map(img, path):
    from . import vc3d_io
    vc3d_io.write_tiff(path, vc3d_io.raster_from_numpy(img))


def write_png(rgb, path):
    from . import vc3d_io
    h, w = rgb.shape[:2]
    Path(path).write_bytes(vc3d_io.png_bytes(h, w, rgb.tobytes(), channels=3))


def check_outputs(path, outputs, overwrite=False):
    """Refuse an output path that is one of the input's own files (by any name or link; mask.tif included), that is
    given twice, or that exists, unless overwrite is set (kit/_surfio.py)."""
    from . import _surfio
    try:
        _surfio.check_outputs(outputs, [path], overwrite)
    except _surfio.OutputError as exc:
        raise FlatError(str(exc)) from None


def flatcheck(path, every=1, map_path=None, png_path=None, metric="area", render_scale=1.0, limit=DEFAULT_LIMIT,
              max_triangles=MAX_TRIANGLES, overwrite=False):
    """Measure one mesh and write its map and PNG if asked. Returns the record."""
    np = _np()
    if metric not in METRICS:
        raise FlatError(f"--metric is one of {', '.join(METRICS)}")
    if not (render_scale > 0 and math.isfinite(render_scale)):
        raise FlatError("--render-scale must be positive and finite")
    if not (limit > 0 and math.isfinite(limit)):
        raise FlatError("--limit must be positive and finite")
    check_outputs(path, (map_path, png_path), overwrite)
    mesh = load(path, every, max_triangles)
    rec, fields = measure(mesh)
    if map_path or png_path:
        vals = fields[metric]
        if mesh["kind"] == "tifxyz":
            img, mrec = tifxyz_map(mesh, vals, render_scale)
            black = None
        else:
            owner, overlap, mrec = uv_owner(mesh, rec["global_scale"], render_scale)
            img = from_owner(owner, vals)
            black = overlap | ((owner >= 0) & fields["flipped"][np.maximum(owner, 0)])
        mrec.update(metric=metric, limit=_r(limit),
                    finite_pixels=int(np.isfinite(img).sum()))
        if map_path:
            write_map(img, map_path)
            mrec["map"] = str(map_path)
        if png_path:
            write_png(colour(img, metric, limit, black), png_path)
            mrec["png"] = str(png_path)
        rec["map"] = mrec
    return rec


VALID_STRETCH = math.log1p(0.25)    # the validity test: area weighted stretch p95 at most this (the 25% limit)
VALID_AREA = (0.8, 1.25)            # and the area ratio (3D area over grid area, 1 / global_scale^2) inside this


def validity(path, stretch_limit=VALID_STRETCH, area_limits=VALID_AREA, name=None):
    """The validity test on one flattened tifxyz (or OBJ): (reasons, row), reasons empty when it passes. It fails
    when flatcheck's area weighted 95th percentile stretch is over stretch_limit, the area ratio 1 / global_scale^2
    is outside area_limits, or either number is not finite (kit.finite). It does not read the count of flipped
    triangles: look at `flipped` in the record too. A file that cannot be measured raises, as flatcheck does."""
    from . import finite
    fc = flatcheck(path)
    g = fc["global_scale"]
    row = {"stretch_p95_log": fc["stretch"]["p95"], "global_scale": g}
    try:
        finite.require([fc["stretch"]["p95"], g], name=f"flatcheck {name or Path(path).name}")
    except Exception as e:  # noqa: BLE001 - non-finite output fails, never a pass
        return [f"non-finite flatcheck output ({e})"], row
    row["area_ratio"] = round(1.0 / (g * g), 6)
    reasons = []
    if row["stretch_p95_log"] > stretch_limit:
        reasons.append(f"flatcheck stretch p95 {row['stretch_p95_log']} over {stretch_limit:.4f}")
    if not area_limits[0] <= row["area_ratio"] <= area_limits[1]:
        reasons.append(f"flatcheck area ratio {row['area_ratio']} outside {list(area_limits)}")
    return reasons, row


# ---------------------------------------------------------------- command line

def build_parser(p=None):
    p = p or argparse.ArgumentParser(prog="python -m kit flatcheck", description=__doc__.split("\n\n")[0])
    p.add_argument("mesh", help="tifxyz folder (the grid as its own flattening) or OBJ with vt")
    p.add_argument("--every", type=int, default=1, help="tifxyz only: use every Nth row and column")
    p.add_argument("--json", dest="json_out", help="write the record here as well as to stdout")
    p.add_argument("--map", dest="map_out", help="float32 TIFF of --metric per pixel (NaN where no triangle)")
    p.add_argument("--png", dest="png_out", help="color PNG of the same map on a fixed scale")
    p.add_argument("--metric", choices=METRICS, default="area",
                   help="the field --map and --png draw (default area)")
    p.add_argument("--render-scale", type=float, default=1.0,
                   help="tifxyz: vc_render_tifxyz --scale of the canvas (1 = the render's size); OBJ: pixels per "
                        "voxel of 3D length")
    p.add_argument("--limit", type=float, default=DEFAULT_LIMIT, help="PNG saturation, natural log (0.2231 = 25 %%)")
    p.add_argument("--max-triangles", type=int, default=MAX_TRIANGLES,
                   help=f"refuse a mesh with more triangles (default {MAX_TRIANGLES})")
    p.add_argument("--overwrite", action="store_true", help="replace existing --json, --map and --png files")
    return p


def cmd_flatcheck(a):
    try:
        check_outputs(a.mesh, (a.json_out, a.map_out, a.png_out), a.overwrite)
        rec = flatcheck(a.mesh, a.every, a.map_out, a.png_out, a.metric, a.render_scale, a.limit, a.max_triangles,
                        a.overwrite)
        text = json.dumps(rec, indent=2)
        if a.json_out:
            Path(a.json_out).write_text(text + "\n")
    except Exception as exc:  # noqa: BLE001 - every refusal is one line and exit 2, never a traceback
        print(f"flatcheck: {exc if isinstance(exc, FlatError) else f'{type(exc).__name__}: {exc}'}", file=sys.stderr)
        return 2
    print(text)
    return 0


def main(argv=None):
    return cmd_flatcheck(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
