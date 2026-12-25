"""Join two winding meshes across the spiral seam into one tifxyz (measured offsets, transition strip, bridge).

`kit seamjoin build A B --out-dir DIR` joins mesh A (the winding that ends at the seam: its last valid column in
every row faces the seam) and mesh B (the next winding: its first valid column faces the seam) into one tifxyz
grid. `kit seamjoin measure A B` only measures the grid offsets across the gap and prints the placement a build
would use. Both read tifxyz folders (x/y/z.tif float32 in level-0 voxels, -1 for no node, meta.json with
`scale`) and never edit them. A joined mesh is geometry; an ink map rendered on it later is model output, never a
reading.

Port and generalization of Erwin Nieuwlaar's `mesh/build_concat.py` from
https://github.com/Nieuwlaar/pherc343-first-letters at commit e8370f1f88a211166056df62ea6fcfffe4a1063e, the mesh
step of the author's First Letters submission for PHerc. 343, which joined two windings of a spiral fit, w047 (A) and
w048 (B), at theta 360|0 (Community report, that repository's README and mesh/README.md). The award is a Sourced fact
(docs/prizes.md; the organizers' post
https://scrollprize.substack.com/p/50k-first-letters-prize-awarded-for, 2026-10-08). The source script hard-codes both
crops, both placements, the offsets K = 30 and DELTA = 250, the 128 x 336 grid, the strip-width table and the
ids of the letter boxes that lie on w048; here each is a parameter or is measured. The author's own measurements on
those meshes: the true row offset drifts 26.8 to 30.7 and the column offset 246.9 to 251.5 along the seam (Community
report, build_concat.py header).

How the join works (the source's steps, generalized):
  0. Offsets. The two meshes are rigid grids: B row = A row + K and B column = A column - DELTA, both integers.
     With --offset K DELTA they are given. Otherwise they are measured: an initial K from the nearest B edge node
     (3D) to each A edge node (median of the row differences), then per row the tangent least squares (below)
     and K = round half up(median of the per-row row offsets), repeated until K stops changing (at most 6
     rounds). The rows that pair change with K, so near a half row the rounding can cycle (on a synthetic sheet
     K = 5 measured 5.5002 and K = 6 measured 5.4998); then the K of the cycle whose own median is closest to
     it is taken (the smaller on a tie), whatever the start, and the record says converged false with the
     cycle. DELTA = round half up(median of the per-row column offsets) at the final K. --measure-rows R0 R1
     (A source rows, end exclusive) restricts the medians to some rows, as the author took K and DELTA from the text
     rows.
     Per row (step 1 of the source): L = last valid A node, F = first valid B node of the paired rows; median row and
     column tangents of each grid one-sided into its own part (7 rows x 4 columns); solve
     [t_row t_col] s = P_B(F) - P_A(L) by least squares on the A side and the reverse on the B side;
     row offset = mean of (r_B - (r_A + s_A[0])) and ((r_B + s_B[0]) - r_A), column offset = mean of
     ((L + s_A[1]) - F) and (L - (F + s_B[1])).
  1. Placement. B is copied bit for bit at (row, column) shift --place-b, by default the smallest shift that
     keeps every part inside the grid and is a multiple of --phase-nodes. B keeps the tile phase of its own
     render (node (i, j) at render px (i, j) x px per node) for a model with tiles of T render px only when
     --phase-nodes x px per node is a multiple of T. The source's 16 nodes = 320 px at 20 px per node, which is 5 of
     villa's 64 px tiles and 9 of Hecate's 32 px tiles at 0.9x (ink/scripts/pad_render.py there); at 20 px per
     node 16 is the smallest such count for 64 px tiles (8 nodes = 160 px = 2.5 tiles is not). Off-phase
     --place-b values are refused; A's shift is not phase-aligned. A is placed rigidly relative
     to B: A shift = B shift + (K, -DELTA). The grid is --grid R C, or the extent of both parts rounded up to a
     multiple of --phase-nodes (the source's 128 x 336 is exactly that for its crops at phase 16).
  2. Residual drift. The per-row offsets at the chosen K are measured again, median filtered (--median, 3 rows)
     then Gaussian smoothed (--sigma, 1.5 rows) along the seam, interpolated to every output row and tapered
     to 0 by 1 - smoothstep over --taper-rows (8) above and below the measured rows: delta(R) rows and eps(R)
     columns.
  3. Transition strip on the A side. The seam line Cs(R) is the last valid placed A column per row, median (5)
     and Gaussian (sigma 4) smoothed and never left of the last valid node. The strip width per row is
     --strip-nodes (constant, default 100) or --strip-table (a piecewise-linear table of [output row, width]
     pairs), capped so that the strip starts right of every exclusion box (+ --margin 0.5 node) in the box rows
     +- --exclude-row-pad (2), and at least 1; rows that carry a drift need at least --min-strip (3) nodes.
     t = smoothstep((C - (Cs - W)) / W); node (R, C) = the A surface at A grid position
     (r - t delta, c + t eps), bilinear between four valid A nodes; at the ragged sheet edge the cell may
     extrapolate by up to --extrapolate-max (1) node, but only to replace an existing A node; where no cell is
     available the original node is kept; t = 0 gives the original node bit for bit. B owns every column from
     its first valid node in a row.
  4. Bridge. Per row, linear 3D interpolation between the last A node and the first B node, when they are at
     most --rand-max (12) columns and --d-max (120) voxels apart.
  5. Checks (any failure aborts before anything is written): every original A and B node is bit-identical to
     its source, no valid A node left of B's first node is lost, every valid B node is present, and no strip or
     bridge node lies inside an exclusion box (+ margin).
  Outputs: DIR/NAME.tifxyz (x/y/z.tif float32, -1 holes; meta.json with scale, bbox, area_vx2, a source note
  and a "concat" record), DIR/NAME_node_source.npz (source: 0 none, 1 A, 2 B, 3 bridge, 4 A resampled in the
  strip; valid), DIR/build.json (offsets, placement, parameters, per-row seam records, sha256 of the outputs).

Exclusion boxes (--exclude): the source's letter-box JSON ({"letters": [{"id": .., "box": [x0, y0, x1, y1]}, ..]}), a
list of such objects, or a list of [x0, y0, x1, y1] with x0 <= x1 and y0 <= y1 (others are refused, since the
box check would pass on an empty region), in render px of the OUTPUT grid (column x = node column x px per node,
row y likewise; px per node = 1 / meta.json scale, 20 in the source, or --px, which changes only this frame: meta.json
scale and area_vx2 always follow the meshes' scale). Boxes that lie on B are skipped with --exclude-skip-ids (the
source's boxes 1 to 5). Only ids and coordinates are read; labels are ignored and nothing about the boxes' content is
written. Use `measure` first to learn the placement the boxes must be given in: nothing checks that the boxes
were drawn for the placement a build uses.

Reproduction (checked on 2026-10-08 with numpy 2.5.3; the three grids and the two measurements again on this copy on
2026-12-25 with numpy 2.5.5): `build` with --part-a 3 120 96 266 --part-b 32 123 11 176 --offset 30 250 --place-b -32
160 --grid 128 336, --strip-table pherc343, the published letter boxes and --exclude-skip-ids 1-5 on the two published
meshes writes x.tif, y.tif and z.tif byte-identical (sha256) to the published
outputs/concat_w047-w048_R5B2_*.tifxyz, and the same node source map, bbox, area, node counts and per-row
seam records as the source script; also under the system Python with no tifffile, and with the placement and grid left
to --phase-nodes 16. Measured from scratch on the same crops (`measure`), K = 29 and DELTA = 250 (medians over all 90
seam rows 29.27 and 249.80, row offset 26.7 to 30.7 along the seam). With --measure-rows 34 67 (A rows 34 to 66,
chosen here as the rows whose per-row row offset is 30.0 to 30.7, close to the author's text-row range 30.1 to 30.7)
the measurement gives K = 30, DELTA = 250 and, at --phase-nodes 16, exactly the source's placements and grid, and
`build` with those options instead of --offset, --place-b and --grid writes the same bytes. Those rows were picked by
their offsets, so this K = 30 is a consistency check, not an independent measurement.

Deviations from build_concat.py, all deliberate:
- Crops, placements, offsets, grid, strip widths, exclusion ids, px per node and every threshold are
  parameters; the offsets can be measured (step 0 above, which the source does not do: it asserts the
  hard-coded K and DELTA against the placements). Defaults are the source's constants.
- scipy.ndimage median_filter (mode nearest, odd size) and gaussian_filter1d (mode nearest, truncate 4.0) are
  re-implemented in numpy: the same kernel exp(-x^2 / (2 sigma^2)) / sum of radius int(4 sigma + 0.5), edge
  padding and scipy's symmetric summation order (outermost pair first), which matches scipy 1.18.1 bit for bit
  on the cases in tests/test_seamjoin.py, on the same machine. Bits across machines are not promised: the
  kernel uses np.exp, which numpy dispatches per CPU (on the AVX-512 machine of the check it differed from
  libm's exp in 10 of 149 kernel entries), and the per-row offsets go through the platform's LAPACK (lstsq), as
  in the source.
- If the measured seam rows are not contiguous (the source asserts they are), the per-row offsets are filled
  by linear interpolation over the missing rows before smoothing. Rows whose tangents cannot be formed (no
  valid neighbors; the source fails there) or whose least-squares system is rank deficient (the source keeps
  numpy's minimum-norm solution there) are skipped and listed. Asserts are errors with a message.
- Exclusion box rows and columns use separate px per node for rows and columns (1 / scale[1], 1 / scale[0]); the
  source's single PX = 20 is the same thing for its meshes. area_vx2 = full quads x (1 / scale[1]) x (1 / scale[0])
  voxels^2 (x 400 in the source); only when neither mesh has a scale does --px stand in for both.
- Rigid copies are vectorized (same values bit for bit); only strip nodes go through the per-node bilinear.
- x/y/z.tif are written by a standard-library writer that reproduces tifffile.imwrite's byte layout for a 2-D
  float32 array (tifffile 2026.9.20: shaped ImageDescription with its 16-byte reserve, resolution 1/1,
  Software "tifffile.py", data aligned to 16 bytes), so the files are byte-identical to the source's whether or not
  tifffile is installed; tifffile, when present, is only used to read. Inputs must be float32.
- meta.json keeps the source's keys (uuid, name, type, format, scale, bbox, area_vx2, source, concat) but the note
  in `source` and the concat record are generic (parts as A and B, offsets, counts, strip and bridge parameters,
  tool and provenance); meta.json is therefore not byte-identical to the source's. build.json keeps its keys and adds the
  offsets, placement, parameters, measurement and check records.
- Existing outputs (NAME.tifxyz files, NAME_node_source.npz, DIR/build.json) are not overwritten without
  --force; build.json is one per folder, so two names in one folder need --force and keep only the last.

The source's license, reproduced as it requires:

    MIT License

    Copyright (c) 2026 Erwin Nieuwlaar

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
"""

import hashlib
import json
import math
import os
import struct
import sys
import time
from pathlib import Path

SOURCE_URL = "https://github.com/Nieuwlaar/pherc343-first-letters"  # cross-scroll: ok source repository URL
SOURCE_COMMIT = "e8370f1f88a211166056df62ea6fcfffe4a1063e"
SOURCE_FILE = "mesh/build_concat.py"

# node source codes (the source's)
NONE, FROM_A, FROM_B, BRIDGE, A_RESAMPLED = 0, 1, 2, 3, 4

# the source's constants, as defaults
DEFAULTS = {
    "strip_nodes": 100.0,     # the widest strip there (rows without letters)
    "taper_rows": 8,          # TAPER_ROWS
    "sigma": 1.5,             # SMOOTH_SIGMA_ROWS
    "median": 3,              # SMOOTH_MEDIAN_ROWS
    "seam_sigma": 4.0,        # the seam line: smooth(L7, 4.0, med=5)
    "seam_median": 5,
    "extrapolate_max": 1.0,   # EXTRAPOLATE_MAX
    "margin": 0.5,            # LETTER_MARGIN_NODES
    "exclude_row_pad": 2,     # "in rows R +- 2"
    "min_strip": 3.0,         # assert (Wd[active] >= 3)
    "rand_max": 12,           # RAND_MAX
    "d_max": 120.0,           # D_MAX
    "phase_nodes": 1,         # the source's placements are multiples of 16; 1 means no constraint
}
MAX_K_ROUNDS = 6
STEP_WARN_RATIO = 1.15       # a warning (this port's, not the source's) when the median seam step is over this
OFFSET_WARN_NODES = 1.0      # times the node spacing, or the measured offsets are this far from the ones used
# The source's strip table for the PHerc. 343 w047/w048 join (output rows), for reference and the reproduction.
PHERC343_STRIP_TABLE = [[0, 100.0], [28, 100.0], [42, 8.0], [76, 8.0], [80, 15.0], [100, 15.0], [106, 100.0],
                   [128, 100.0]]


class SeamJoinError(ValueError):
    pass


def _numpy():
    try:
        import numpy
    except ImportError as exc:
        raise SeamJoinError("kit seamjoin needs numpy (pip install numpy; tifffile is optional)") from exc
    return numpy


def _sha(path, buf=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def stats(x):
    """stats() of the source: n, median, p10, p90, min, max, rounded to 0.01."""
    np = _numpy()
    x = np.asarray([v for v in x if v is not None], float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return dict(n=0)
    return dict(n=int(x.size), med=round(float(np.median(x)), 2), p10=round(float(np.percentile(x, 10)), 2),
                p90=round(float(np.percentile(x, 90)), 2), min=round(float(x.min()), 2), max=round(float(x.max()), 2))


def _round(x):
    """Round half up, toward +infinity (np.round would round half to even). floor(x + 0.5) is not used: it
    gives 1 for 0.49999999999999994, because x + 0.5 rounds to 1.0."""
    x = float(x)
    if not math.isfinite(x):
        raise SeamJoinError(f"cannot round {x}")
    f = math.floor(x)
    return int(f) + (1 if x - f >= 0.5 else 0)


# ---------------------------------------------------------------- TIFF

def _read_f32(path):
    np = _numpy()
    try:
        import tifffile
    except ImportError:
        tifffile = None
    from . import vc3d_io
    try:
        r = None if tifffile is not None else vc3d_io.read_tiff(path)
        a = tifffile.imread(str(path)) if r is None else None
    except OSError:
        raise
    except Exception as exc:  # noqa: BLE001 - each reader has its own errors for a damaged file
        raise SeamJoinError(f"{path}: cannot read it as a TIFF ({exc})") from exc
    if r is not None:
        if r.kind != "f32":
            raise SeamJoinError(f"{path}: {r.kind} samples; tifxyz grids must be float32")
        a = np.frombuffer(r.data.tobytes(), dtype=np.float32).reshape(r.h, r.w).copy()
    if a.dtype != np.float32 or a.ndim != 2:
        raise SeamJoinError(f"{path}: expected a 2-D float32 grid, found {a.dtype} {a.shape}")
    return np.ascontiguousarray(a)


def write_tiff_f32(path, a):
    """Write a 2-D float32 array as tifffile.imwrite (2026.9.20) does, byte for byte: little-endian classic
    TIFF, 15 tags, shaped ImageDescription with tifffile's 16-byte reserve, resolution 1/1, Software
    "tifffile.py", one uncompressed strip aligned to 16 bytes."""
    np = _numpy()
    a = np.ascontiguousarray(a, dtype="<f4")
    if a.ndim != 2:
        raise SeamJoinError("write_tiff_f32 takes a 2-D array")
    h, w = a.shape
    data = a.tobytes()
    if len(data) > 2 ** 32 - 4096:
        raise SeamJoinError("grid too large for a classic TIFF")
    desc = json.dumps({"shape": [int(h), int(w)]}).encode("ascii")
    soft = b"tifffile.py\x00"
    desc_off = 8 + 2 + 15 * 12 + 4
    desc_value = desc + b"\x00" * 16
    xres_off = desc_off + len(desc_value) + (len(desc_value) % 2)
    yres_off = xres_off + 8
    soft_off = yres_off + 8
    end = soft_off + len(soft)
    data_off = (end + 15) // 16 * 16
    short, long_, ascii_, rational = 3, 4, 2, 5
    tags = [(256, long_, 1, w), (257, long_, 1, h), (258, short, 1, 32), (259, short, 1, 1), (262, short, 1, 1),
            (270, ascii_, len(desc) + 1, desc_off), (273, long_, 1, data_off), (277, short, 1, 1),
            (278, long_, 1, h), (279, long_, 1, len(data)), (282, rational, 1, xres_off),
            (283, rational, 1, yres_off), (296, short, 1, 1), (305, ascii_, len(soft), soft_off),
            (339, short, 1, 3)]
    out = bytearray(b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", len(tags)))
    for code, typ, count, value in tags:
        out += struct.pack("<HHI", code, typ, count)
        out += struct.pack("<HH", value, 0) if typ == short else struct.pack("<I", value)
    out += struct.pack("<I", 0)
    out += desc_value
    out += b"\x00" * (xres_off - len(out))
    out += struct.pack("<II", 1, 1) + struct.pack("<II", 1, 1) + soft
    out += b"\x00" * (data_off - len(out))
    Path(path).write_bytes(bytes(out) + data)


# ---------------------------------------------------------------- meshes

class Mesh:
    """x/y/z float32 grids (bit-exact) with validity as in VC3D (x/y/z != -1, z > 0, finite)."""

    def __init__(self, X, Y, Z, name="mesh", scale=None, sha256=None, path=None):
        np = _numpy()
        X, Y, Z = (np.ascontiguousarray(v) for v in (X, Y, Z))
        for v in (X, Y, Z):
            if v.dtype != np.float32 or v.ndim != 2:
                raise SeamJoinError(f"{name}: x/y/z must be 2-D float32 grids")
        if not (X.shape == Y.shape == Z.shape):
            raise SeamJoinError(f"{name}: x/y/z shapes differ")
        self.X, self.Y, self.Z = X, Y, Z
        self.ok = ((X != -1) & (Y != -1) & (Z != -1) & (Z > 0) & np.isfinite(X) & np.isfinite(Y)
                   & np.isfinite(Z))
        self.P = np.stack([X, Y, Z], -1).astype(np.float64)
        self.shape = X.shape
        self.name, self.scale, self.sha256, self.path = name, scale, sha256 or {}, path


def read_mesh(folder):
    folder = Path(folder)
    if not all((folder / f"{a}.tif").is_file() for a in "xyz"):
        raise SeamJoinError(f"{folder}: not a tifxyz folder (x.tif, y.tif, z.tif)")
    X, Y, Z = (_read_f32(folder / f"{a}.tif") for a in "xyz")
    scale = None
    if (folder / "meta.json").is_file():
        try:
            scale = json.loads((folder / "meta.json").read_text()).get("scale")
        except (ValueError, AttributeError) as exc:
            raise SeamJoinError(f"{folder}/meta.json: {exc}") from exc
    name = folder.name[:-len(".tifxyz")] if folder.name.endswith(".tifxyz") else folder.name
    sums = {f: _sha(folder / f) for f in ("x.tif", "y.tif", "z.tif")}
    return Mesh(X, Y, Z, name=name, scale=scale, sha256=sums, path=str(folder))


def _part(part, shape, label):
    if part is None:
        return (0, int(shape[0]), 0, int(shape[1]))
    r0, r1, c0, c1 = (int(v) for v in part)
    if not (0 <= r0 < r1 <= shape[0] and 0 <= c0 < c1 <= shape[1]):
        raise SeamJoinError(f"part {label} rows {r0}:{r1} columns {c0}:{c1} is outside its "
                            f"{shape[0]} x {shape[1]} grid")
    return (r0, r1, c0, c1)


def _crop(np, ok, part):
    r0, r1, c0, c1 = part
    okc = np.zeros_like(ok)
    okc[r0:r1, c0:c1] = ok[r0:r1, c0:c1]
    return okc


# ---------------------------------------------------------------- the numerics of the source

def tangents(np, P, ok, r, c, sgn):
    """Median row and column tangent around (r, c), one-sided into the part (sgn +1: toward lower columns, the
    A edge). As in the source; returns None where either list is empty."""
    ur, uc = [], []
    for i in range(-3, 4):
        for j in range(0, 4):
            jj, rr = c - sgn * j, r + i
            if 0 <= rr < P.shape[0] - 1 and 1 <= jj < P.shape[1] - 1:
                if ok[rr, jj] and ok[rr + 1, jj]:
                    ur.append(P[rr + 1, jj] - P[rr, jj])
                j2 = jj - sgn
                if ok[rr, jj] and ok[rr, j2]:
                    uc.append(sgn * (P[rr, jj] - P[rr, j2]))
    if not ur or not uc:
        return None
    return np.median(ur, 0), np.median(uc, 0)


def bilinear(np, P, ok, rho, kap, ext_max=0.0):
    """Bilinear in cell (floor rho, floor kap); with ext_max > 0 also in a neighboring cell with 4 valid corners,
    as long as the extrapolation (distance outside [0, 1] in u and v, in nodes) is <= ext_max. Returns
    (point, extrapolation) or (None, None). As in the source."""
    i0, j0 = int(np.floor(rho)), int(np.floor(kap))
    best = None
    for i in (i0, i0 - 1, i0 + 1):
        for j in (j0, j0 - 1, j0 + 1):
            if i < 0 or j < 0 or i + 1 >= P.shape[0] or j + 1 >= P.shape[1]:
                continue
            if not (ok[i, j] and ok[i + 1, j] and ok[i, j + 1] and ok[i + 1, j + 1]):
                continue
            u, v = rho - i, kap - j
            e = max(0.0, -u, u - 1) + max(0.0, -v, v - 1)
            if e > ext_max + 1e-9:
                continue
            if best is None or e < best[1]:
                q = (P[i, j] * (1 - u) * (1 - v) + P[i + 1, j] * u * (1 - v) + P[i, j + 1] * (1 - u) * v
                     + P[i + 1, j + 1] * u * v)
                best = (q, e)
    return best if best is not None else (None, None)


def smoothstep(x):
    np = _numpy()
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def median_filter1d(y, size):
    """scipy.ndimage.median_filter(y, size, mode='nearest') for 1-D y and odd size (exact: a selection)."""
    np = _numpy()
    y = np.asarray(y, dtype=np.float64)
    size = int(size)
    if size <= 1:
        return y.copy()
    if size % 2 == 0:
        raise SeamJoinError("median filter size must be odd")
    h = size // 2
    win = np.lib.stride_tricks.sliding_window_view(np.pad(y, h, mode="edge"), size)
    return np.sort(win, axis=1)[:, h].astype(np.float64)


def gaussian_kernel(sigma, truncate=4.0):
    """scipy's _gaussian_kernel1d(sigma, 0, radius) with radius int(truncate * sigma + 0.5)."""
    np = _numpy()
    sigma = float(sigma)
    radius = int(truncate * sigma + 0.5)
    x = np.arange(-radius, radius + 1)
    phi = np.exp(-0.5 / (sigma * sigma) * x ** 2)
    return phi / phi.sum(), radius


def gaussian_filter1d(y, sigma, truncate=4.0):
    """scipy.ndimage.gaussian_filter1d(y, sigma, mode='nearest') for 1-D float64 y, bit for bit: scipy reverses
    the kernel, detects its symmetry and sums w[0] y[i] + sum over j = r..1 of (y[i-j] + y[i+j]) w[j]."""
    np = _numpy()
    y = np.asarray(y, dtype=np.float64)
    if sigma <= 0:
        return y.copy()
    w, r = gaussian_kernel(sigma, truncate)
    w = w[::-1]
    n = y.size
    yp = np.pad(y, r, mode="edge")
    out = yp[r:r + n] * w[r]
    for j in range(r, 0, -1):
        out = out + (yp[r - j:r - j + n] + yp[r + j:r + j + n]) * w[r - j]
    return out


def smooth(y, sigma, med):
    """smooth() of the source: gaussian_filter1d(median_filter(y, size=med, mode='nearest'), sigma, mode='nearest')."""
    return gaussian_filter1d(median_filter1d(y, med), sigma)


# ---------------------------------------------------------------- offsets

def edge_offsets(A, B, okcA, okcB, pa, pb, K):
    """Step 1 of the source: per A row r with B row r + K inside both parts, the row and column offsets measured at the
    edge nodes by tangent least squares. Tangents use the full validity of each mesh (as there), the edge nodes
    the cropped one. Returns (rows, skipped A rows)."""
    np = _numpy()
    rows, skipped = [], []
    for ra in range(pa[0], pa[1]):
        rb = ra + K
        if not (pb[0] <= rb < pb[1]):
            continue
        va = np.nonzero(okcA[ra])[0]
        vb = np.nonzero(okcB[rb])[0]
        if len(va) == 0 or len(vb) == 0:
            continue
        L, F = int(va.max()), int(vb.min())
        ta = tangents(np, A.P, A.ok, ra, L, +1)
        tb = tangents(np, B.P, B.ok, rb, F, -1)
        if ta is None or tb is None:
            skipped.append(ra)
            continue
        ur, uc = ta
        s7, _, rank7, _ = np.linalg.lstsq(np.stack([ur, uc], 1), B.P[rb, F] - A.P[ra, L], rcond=None)
        ur8, uc8 = tb
        s8, _, rank8, _ = np.linalg.lstsq(np.stack([ur8, uc8], 1), A.P[ra, L] - B.P[rb, F], rcond=None)
        if rank7 < 2 or rank8 < 2:
            skipped.append(ra)
            continue
        Kc = 0.5 * ((rb - (ra + s7[0])) + ((rb + s8[0]) - ra))
        Dc = 0.5 * (((L + s7[1]) - F) + (L - (F + s8[1])))
        rows.append(dict(r_a=ra, r_b=rb, L=L, F=F, Kc=float(Kc), Dc=float(Dc)))
    return rows, skipped


def _edges(np, okc, part, last):
    rows, cols = [], []
    for r in range(part[0], part[1]):
        v = np.nonzero(okc[r])[0]
        if len(v):
            rows.append(r)
            cols.append(int(v.max() if last else v.min()))
    return np.array(rows, int), np.array(cols, int)


def initial_row_offset(A, B, okcA, okcB, pa, pb):
    """Median over A edge nodes of (row of the nearest B edge node in 3D) - (A row)."""
    np = _numpy()
    ra, la = _edges(np, okcA, pa, True)
    rb, fb = _edges(np, okcB, pb, False)
    if not len(ra) or not len(rb):
        raise SeamJoinError("a part has no valid nodes")
    PA, PB = A.P[ra, la], B.P[rb, fb]
    nearest = []
    for i0 in range(0, len(ra), 256):
        d = ((PA[i0:i0 + 256, None, :] - PB[None, :, :]) ** 2).sum(-1)
        nearest.append(np.argmin(d, 1))
    j = np.concatenate(nearest)
    return _round(np.median(rb[j] - ra))


def _select(rows, measure_rows):
    if measure_rows is None:
        return rows
    m0, m1 = measure_rows
    return [m for m in rows if m0 <= m["r_a"] < m1]


def measure_offsets(A, B, part_a=None, part_b=None, measure_rows=None, k_init=None):
    """Integer grid offsets K (B row = A row + K) and DELTA (B column = A column - DELTA) across the gap."""
    np = _numpy()
    pa, pb = _part(part_a, A.shape, "A"), _part(part_b, B.shape, "B")
    okcA, okcB = _crop(np, A.ok, pa), _crop(np, B.ok, pb)
    K = initial_row_offset(A, B, okcA, okcB, pa, pb) if k_init is None else int(k_init)
    k0, history = K, [K]
    cache = {}

    def at(K):
        if K not in cache:
            rows, skipped = edge_offsets(A, B, okcA, okcB, pa, pb, K)
            sel = _select(rows, measure_rows)
            if not sel:
                raise SeamJoinError(f"no seam rows to measure at row offset {K} (parts or --measure-rows share no "
                                    "rows)")
            cache[K] = (rows, skipped, sel, float(np.median([m["Kc"] for m in sel])))
        return cache[K]

    converged, cycle = False, None
    for _ in range(MAX_K_ROUNDS):
        Knew = _round(at(K)[3])
        if Knew == K:
            converged = True
            break
        if Knew in history:      # a cycle: no K in it is its own rounded median; take the closest, whatever the start
            cycle = sorted(history[history.index(Knew):])
            K = min(cycle, key=lambda k: (abs(at(k)[3] - k), k))
            break
        K = Knew
        history.append(K)
    rows, skipped, sel, Kmed = at(K)
    Dmed = float(np.median([m["Dc"] for m in sel]))
    return dict(K=K, DELTA=_round(Dmed), K_median=round(Kmed, 4), DELTA_median=round(Dmed, 4), K_initial=k0,
                K_rounds=history, converged=converged, K_cycle=cycle, rows_used=len(sel), rows_measured=len(rows),
                rows_skipped=skipped,
                measure_rows=list(measure_rows) if measure_rows else None,
                row_offset=stats([m["Kc"] for m in sel]), col_offset=stats([m["Dc"] for m in sel]),
                per_row=rows)


def layout(pa, pb, K, DELTA, place_b=None, phase_nodes=1, grid=None):
    """B shift, A shift and grid size. Default B shift: the smallest multiple of phase_nodes that keeps both
    parts at non-negative rows and columns; default grid: the extent rounded up to a multiple of phase_nodes."""
    P = max(1, int(phase_nodes))
    if place_b is None:
        rmin = min(pa[0] + K, pb[0])
        cmin = min(pa[2] - DELTA, pb[2])
        rowB, colB = -(rmin // P) * P, -(cmin // P) * P
    else:
        rowB, colB = int(place_b[0]), int(place_b[1])
        if P > 1 and (rowB % P or colB % P):
            raise SeamJoinError(f"--place-b {rowB} {colB} is not a multiple of --phase-nodes {P}")
    rowA, colA = rowB + K, colB - DELTA
    if grid is None:
        nr = max(pa[1] + rowA, pb[1] + rowB)
        nc = max(pa[3] + colA, pb[3] + colB)
        NR, NC = -(-nr // P) * P, -(-nc // P) * P
    else:
        NR, NC = int(grid[0]), int(grid[1])
    for label, p, r, c in (("A", pa, rowA, colA), ("B", pb, rowB, colB)):
        if p[0] + r < 0 or p[1] + r > NR or p[2] + c < 0 or p[3] + c > NC:
            raise SeamJoinError(f"part {label} placed at row {r:+d}, column {c:+d} covers rows {p[0] + r}:{p[1] + r} "
                                f"and columns {p[2] + c}:{p[3] + c}, outside the {NR} x {NC} grid")
    return dict(row_a=rowA, col_a=colA, row_b=rowB, col_b=colB, grid=[NR, NC], phase_nodes=P)


# ---------------------------------------------------------------- exclusion boxes, strip table

def load_boxes(spec):
    """Boxes [x0, y0, x1, y1] in output render px with optional ids, from a path or inline JSON."""
    if spec is None:
        return []
    data = spec if isinstance(spec, (list, dict)) else _json_arg(spec, "--exclude")
    if isinstance(data, dict):
        data = data.get("letters", data.get("boxes"))
    if not isinstance(data, list):
        raise SeamJoinError("--exclude: expected {'letters': [...]}, a list of {'id', 'box'} or a list of boxes")
    boxes = []
    for e in data:
        box, bid = (e.get("box"), e.get("id")) if isinstance(e, dict) else (e, None)
        try:
            x0, y0, x1, y1 = (float(v) for v in box)
        except (TypeError, ValueError) as exc:
            raise SeamJoinError(f"--exclude: bad box {box!r}") from exc
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 < x0 or y1 < y0:
            # a reversed box gives an empty check region, so the strip could enter it and still pass the check
            raise SeamJoinError(f"--exclude: box {bid!r} {box!r} must be finite [x0, y0, x1, y1] with x0 <= x1, "
                                "y0 <= y1")
        boxes.append({"id": bid, "box": [x0, y0, x1, y1]})
    return boxes


def parse_ids(text):
    """'1-5,7' -> {1, 2, 3, 4, 5, 7} (non-negative ids)."""
    ids = set()
    for part in (text or "").replace(" ", "").split(","):
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                ids.update(range(int(a), int(b) + 1))
            else:
                ids.add(int(part))
        except ValueError as exc:
            raise SeamJoinError(f"--exclude-skip-ids: cannot read {part!r} (use e.g. 1-5,7)") from exc
    return ids


def _json_arg(spec, label):
    text = str(spec)
    try:
        return json.loads(text) if text.lstrip()[:1] in "[{" else json.loads(Path(text).read_text())
    except ValueError as exc:
        raise SeamJoinError(f"{label}: {exc}") from exc


def load_strip_table(spec):
    """[[output row, width], ...] from inline JSON, a file, a list, or "pherc343" (PHERC343_STRIP_TABLE)."""
    if spec is None:
        return None
    if spec == "pherc343":
        spec = PHERC343_STRIP_TABLE
    data = spec if isinstance(spec, list) else _json_arg(spec, "--strip-table")
    try:
        table = [(float(r), float(w)) for r, w in data]
    except (TypeError, ValueError) as exc:
        raise SeamJoinError("--strip-table: expected [[row, width], ...]") from exc
    if not table or any(b[0] < a[0] for a, b in zip(table, table[1:])):
        raise SeamJoinError("--strip-table: rows must be given in increasing order")
    if any(w <= 0 for _, w in table):
        raise SeamJoinError("--strip-table: widths must be positive")
    return table


def _inv(v):
    """1 / v, snapped to an integer when it is one to 1e-9 (1 / 0.05 = 20)."""
    p = 1.0 / v
    return float(round(p)) if abs(p - round(p)) < 1e-9 else p


def _scale(mesh):
    s = mesh.scale
    if s is None:
        return None
    try:
        s = [float(v) for v in s][:2]
    except (TypeError, ValueError):
        s = []
    if len(s) != 2 or not all(math.isfinite(v) and v > 0 for v in s):
        raise SeamJoinError(f"{mesh.name}: meta.json scale {mesh.scale!r} is not two positive numbers")
    return s


def _px(A, B, px):
    """(px per node along rows, along columns, the meshes' scale [sx, sy] or None). sx is along columns. --px
    sets only the render px frame of the exclusion boxes; the scale is the meshes' either way."""
    sa, sb = _scale(A), _scale(B)
    if sa is not None and sb is not None and sa != sb:
        raise SeamJoinError(f"meshes have different scales {sa} and {sb}")
    s = sa if sa is not None else sb
    if px is not None:
        if not (math.isfinite(float(px)) and float(px) > 0):
            raise SeamJoinError("--px must be positive")
        return float(px), float(px), s
    if s is None:
        raise SeamJoinError("no meta.json scale in either mesh; give --px (render px per node, 20 at scale 0.05)")
    return _inv(s[1]), _inv(s[0]), s


# ---------------------------------------------------------------- the join

def join_warnings(K, DELTA, per_row, seam_rows, steps, spacing):
    """Signs that A and B do not meet as the join assumes (a list of sentences, empty when there are none). The
    integrity checks cannot see these. per_row: the edge offsets at K; seam_rows: the rows that hold both parts;
    steps: stats of their voxels per grid step; spacing: voxels per node along a row."""
    np = _numpy()
    out = []
    dk = float(np.median([m["Kc"] for m in per_row])) - K
    dd = float(np.median([m["Dc"] for m in per_row])) - DELTA
    if abs(dk) > OFFSET_WARN_NODES or abs(dd) > OFFSET_WARN_NODES:
        out.append(f"the measured offsets lie {dk:+.2f} rows and {dd:+.2f} columns from the K and DELTA used")
    med = steps.get("med")
    if med is not None and med > STEP_WARN_RATIO * spacing:
        out.append(f"the median step across the seam is {med:g} voxels, {med / spacing:.2f} times the node spacing "
                   f"({spacing:g})")
    left = [r["R"] for r in seam_rows if not r["bridged"]]
    if left:
        out.append(f"{len(left)} of {len(seam_rows)} seam rows are not bridged (the gap is over --rand-max or "
                   f"--d-max), the first at output row {left[0]}")
    if not seam_rows:
        out.append("no output row holds nodes of both meshes")
    return out


def join(A, B, part_a=None, part_b=None, offset=None, measure_rows=None, place_b=None, phase_nodes=1, grid=None,
         strip_nodes=DEFAULTS["strip_nodes"], strip_table=None, exclude=None, skip_ids=(), px=None,
         sigma=DEFAULTS["sigma"], median=DEFAULTS["median"], seam_sigma=DEFAULTS["seam_sigma"],
         seam_median=DEFAULTS["seam_median"], taper_rows=DEFAULTS["taper_rows"],
         extrapolate_max=DEFAULTS["extrapolate_max"], margin=DEFAULTS["margin"],
         exclude_row_pad=DEFAULTS["exclude_row_pad"], min_strip=DEFAULTS["min_strip"],
         rand_max=DEFAULTS["rand_max"], d_max=DEFAULTS["d_max"]):
    """Join meshes A and B. Returns a dict with the grid (`xyz`, NR x NC x 3 float32), `source`, `valid` and the
    records. Raises SeamJoinError when a check fails."""
    np = _numpy()
    for flag, v in (("--sigma", sigma), ("--seam-sigma", seam_sigma), ("--taper-rows", taper_rows),
                    ("--extrapolate-max", extrapolate_max), ("--margin", margin), ("--min-strip", min_strip),
                    ("--strip-nodes", strip_nodes)):
        if not math.isfinite(v):
            raise SeamJoinError(f"{flag} must be a finite number, not {v}")
    if math.isnan(d_max):               # infinity means no limit
        raise SeamJoinError("--d-max must be a number, not nan")
    if taper_rows <= 0:
        raise SeamJoinError("--taper-rows must be positive")
    pa, pb = _part(part_a, A.shape, "A"), _part(part_b, B.shape, "B")
    px_r, px_c, scale = _px(A, B, px)
    okcA, okcB = _crop(np, A.ok, pa), _crop(np, B.ok, pb)
    skip_ids = set(skip_ids or ())
    boxes = [b for b in load_boxes(exclude) if b["id"] not in skip_ids]
    table = load_strip_table(strip_table)

    # ---------------------------------------------------------- 0. offsets
    if offset is None:
        measured = measure_offsets(A, B, pa, pb, measure_rows)
        K, DELTA = measured["K"], measured["DELTA"]
        measured = {k: v for k, v in measured.items() if k != "per_row"}
        offset_source = "measured"
    else:
        K, DELTA = int(offset[0]), int(offset[1])
        measured, offset_source = None, "given"
    lay = layout(pa, pb, K, DELTA, place_b, phase_nodes, grid)
    A47, S47, A48, S48 = lay["row_a"], lay["col_a"], lay["row_b"], lay["col_b"]
    NR, NC = lay["grid"]

    # ---------------------------------------------------------- 1. per-row offsets at the edge nodes
    meas, skipped = edge_offsets(A, B, okcA, okcB, pa, pb, K)
    if not meas:
        raise SeamJoinError(f"the parts share no seam rows at row offset {K}")
    for m in meas:
        m["R"] = m["r_a"] + A47
    Rm = np.array([m["R"] for m in meas])
    Kc = np.array([m["Kc"] for m in meas])
    Dc = np.array([m["Dc"] for m in meas])
    gaps = int((np.diff(Rm) != 1).sum())
    if gaps:   # not in the source, which asserts contiguous rows
        full = np.arange(Rm.min(), Rm.max() + 1)
        Kc, Dc, Rm = np.interp(full, Rm, Kc), np.interp(full, Rm, Dc), full
    Rall = np.arange(NR)
    Kc_r = np.interp(Rall, Rm, smooth(Kc, sigma, median))
    Dc_r = np.interp(Rall, Rm, smooth(Dc, sigma, median))
    g = np.ones(NR)
    g[Rall > Rm.max()] = 1 - smoothstep((Rall[Rall > Rm.max()] - Rm.max()) / taper_rows)
    g[Rall < Rm.min()] = 1 - smoothstep((Rm.min() - Rall[Rall < Rm.min()]) / taper_rows)
    delta = (Kc_r - K) * g                # rows
    eps = (Dc_r - DELTA) * g              # columns

    # ---------------------------------------------------------- 2. rigid placement (validity only), seam line
    V7 = np.zeros((NR, NC), bool)
    V8 = np.zeros((NR, NC), bool)
    V7[pa[0] + A47:pa[1] + A47, pa[2] + S47:pa[3] + S47] = okcA[pa[0]:pa[1], pa[2]:pa[3]]
    V8[pb[0] + A48:pb[1] + A48, pb[2] + S48:pb[3] + S48] = okcB[pb[0]:pb[1], pb[2]:pb[3]]
    L7 = np.array([np.nonzero(V7[R])[0].max() if V7[R].any() else -1 for R in range(NR)], float)
    F8 = np.array([np.nonzero(V8[R])[0].min() if V8[R].any() else NC for R in range(NR)])
    has7 = L7 >= 0
    if not has7.any():
        raise SeamJoinError("part A has no valid nodes")
    Cs = np.interp(Rall, Rall[has7], smooth(L7[has7], seam_sigma, seam_median))   # smooth seam line per row
    Cs = np.where(has7, np.maximum(Cs, L7), Cs)                                    # t = 1 at the last A node
    if table is None:
        Wd = np.full(NR, float(strip_nodes))
    else:
        xs, ys = zip(*table)
        Wd = np.array([float(np.interp(R, xs, ys)) for R in Rall])
    limit = np.full(NR, -1.0)
    limit_ids = {}
    for e in boxes:
        x0, y0, x1, y1 = e["box"]
        for R in range(int(np.floor(y0 / px_r - exclude_row_pad)), int(np.ceil(y1 / px_r + exclude_row_pad)) + 1):
            if 0 <= R < NR:
                limit[R] = max(limit[R], np.ceil(x1 / px_c + margin))
                limit_ids.setdefault(R, []).append(e["id"])
    Wd = np.where(limit >= 0, np.minimum(Wd, Cs - limit), Wd)
    Wd = np.maximum(Wd, 1.0)
    active = (np.abs(delta) > 1e-3) | (np.abs(eps) > 1e-3)
    narrow = np.nonzero(active & (Wd < min_strip))[0]
    if len(narrow):
        detail = [(int(R), round(float(Wd[R]), 2), limit_ids.get(int(R), [])) for R in narrow[:20]]
        raise SeamJoinError(f"transition strip narrower than {min_strip} nodes in {len(narrow)} rows that carry a "
                            f"drift (row, width, exclusion box ids): {detail}; an exclusion box on B needs "
                            "--exclude-skip-ids, or the strip needs room")

    # ---------------------------------------------------------- 3. grid
    Cg = np.full((NR, NC, 3), -1.0, np.float32)
    source = np.zeros((NR, NC), np.uint8)
    srow = np.full((NR, NC), -1, np.int32)
    scol = np.full((NR, NC), -1, np.int32)
    shift_px = np.zeros((NR, NC, 2), np.float32)
    RR, CC = np.nonzero(V8)                                   # B first (it wins), bit for bit
    rB, cB = RR - A48, CC - S48
    Cg[RR, CC, 0], Cg[RR, CC, 1], Cg[RR, CC, 2] = B.X[rB, cB], B.Y[rB, cB], B.Z[rB, cB]
    source[RR, CC], srow[RR, CC], scol[RR, CC] = FROM_B, rB, cB
    count = dict(strip=0, extrapolated=0, kept_original=0)
    for R in range(NR):                                       # A: unchanged outside the strip, resampled inside
        r0 = R - A47
        if not (pa[0] <= r0 < pa[1]):
            continue
        c_lo, c_hi = pa[2] + S47, pa[3] + S47
        Cr = np.arange(max(c_lo, 0), min(c_hi, NC, int(F8[R])))   # B owns everything from its first valid node
        if not len(Cr):
            continue
        t = smoothstep((Cr - (Cs[R] - Wd[R])) / Wd[R])
        c = Cr - S47
        rigid = okcA[r0, c]
        dr, dc = -t * delta[R], t * eps[R]
        keep = (t == 0.0) | ((np.abs(dr) < 1e-9) & (np.abs(dc) < 1e-9))
        k = keep & rigid
        Cg[R, Cr[k], 0], Cg[R, Cr[k], 1], Cg[R, Cr[k], 2] = A.X[r0, c[k]], A.Y[r0, c[k]], A.Z[r0, c[k]]
        source[R, Cr[k]], srow[R, Cr[k]], scol[R, Cr[k]] = FROM_A, r0, c[k]
        for i in np.nonzero(~keep)[0]:
            C, cc, rig = int(Cr[i]), int(c[i]), bool(rigid[i])
            rho, kap = r0 + dr[i], cc + dc[i]
            q, e = (None, None)
            if pa[0] - 1 <= rho <= pa[1] and pa[2] - 1 <= kap <= pa[3]:
                q, e = bilinear(np, A.P, okcA, rho, kap, ext_max=extrapolate_max)
            if q is not None and e > 0 and not rig:
                q = None                                      # extrapolate only to keep an existing A node
            if q is None:
                if rig:                                       # ragged edge: keep the original node
                    Cg[R, C] = (A.X[r0, cc], A.Y[r0, cc], A.Z[r0, cc])
                    source[R, C], srow[R, C], scol[R, C] = FROM_A, r0, cc
                    count["kept_original"] += 1
                continue
            Cg[R, C] = q.astype(np.float32)
            source[R, C] = A_RESAMPLED
            shift_px[R, C] = (dr[i] * px_r, dc[i] * px_c)
            count["strip"] += 1
            if e > 0:
                count["extrapolated"] += 1
    ok = (Cg[..., 0] != -1) & (Cg[..., 1] != -1) & (Cg[..., 2] > 0)
    seam_rows = []                                            # bridge per row
    for R in range(NR):
        v7 = np.nonzero(ok[R] & ((source[R] == FROM_A) | (source[R] == A_RESAMPLED)))[0]
        v8 = np.nonzero(ok[R] & (source[R] == FROM_B))[0]
        if len(v7) == 0 or len(v8) == 0:
            continue
        cL, cR = int(v7.max()), int(v8.min())
        if not cL < cR:
            raise SeamJoinError(f"row {R}: the last A node (column {cL}) is not left of the first B node ({cR})")
        pL, pR = Cg[R, cL].astype(np.float64), Cg[R, cR].astype(np.float64)
        D = float(np.linalg.norm(pR - pL))
        rec = dict(R=R, C_L=cL, C_R=cR, steps=cR - cL, d3_vox=round(D, 2), vox_per_step=round(D / (cR - cL), 2),
                   bridged=False)
        if D <= d_max and cR - cL <= rand_max:
            n = cR - cL - 1
            for j in range(1, n + 1):
                Cg[R, cL + j] = (pL + (pR - pL) * (j / (n + 1))).astype(np.float32)
                source[R, cL + j] = BRIDGE
            rec["bridged"] = True
        seam_rows.append(rec)
    ok = (Cg[..., 0] != -1) & (Cg[..., 1] != -1) & (Cg[..., 2] > 0)

    # ---------------------------------------------------------- 4. checks
    cols = np.arange(NC)[None, :].repeat(NR, 0)
    lost = V7 & (cols < F8[:, None]) & ~((source == FROM_A) | (source == A_RESAMPLED))
    if lost.any():
        raise SeamJoinError(f"{int(lost.sum())} valid A nodes lost")
    for code, mesh, label in ((FROM_A, A, "A"), (FROM_B, B, "B")):
        RR, CC = np.nonzero(source == code)
        sr, sc = srow[RR, CC], scol[RR, CC]
        org = np.stack([mesh.X[sr, sc], mesh.Y[sr, sc], mesh.Z[sr, sc]], -1)
        if not (Cg[RR, CC].view(np.uint32) == org.view(np.uint32)).all():
            raise SeamJoinError(f"{label}: original nodes are not bit-identical")
    if not (source[V8] == FROM_B).all():
        raise SeamJoinError("a valid B node is missing")
    m = margin
    for e in boxes:                                           # the strip and the bridge stay out of the boxes
        x0, y0, x1, y1 = e["box"]
        r0, r1 = int(np.floor(y0 / px_r - m)), int(np.ceil(y1 / px_r + m))
        c0, c1 = int(np.floor(x0 / px_c - m)), int(np.ceil(x1 / px_c + m))
        sub = source[max(r0, 0):r1 + 1, max(c0, 0):c1 + 1]
        if ((sub == BRIDGE) | (sub == A_RESAMPLED)).any():
            raise SeamJoinError(f"strip or bridge inside exclusion box {e['id']}")
    n48 = int(V8.sum())
    n47 = int((source == FROM_A).sum())
    n47s = int((source == A_RESAMPLED).sum())
    nbr = int((source == BRIDGE).sum())
    bridged = [x for x in seam_rows if x["bridged"]]
    sp = stats([x["vox_per_step"] for x in seam_rows])
    warnings = join_warnings(K, DELTA, meas, seam_rows, sp, _inv(scale[0]) if scale is not None else px_c)
    shifted = shift_px[source == A_RESAMPLED]
    maxshift = np.abs(shifted).max(0) if len(shifted) else np.zeros(2, np.float32)
    return dict(
        xyz=Cg, source=source, valid=ok, K=K, DELTA=DELTA, offset_source=offset_source, measured=measured,
        layout=lay, parts={"A": list(pa), "B": list(pb)}, px=[px_r, px_c], scale=scale,
        seam={"rows": [int(Rm.min()), int(Rm.max())], "row_gaps_filled": gaps, "rows_skipped": skipped,
              "row_offset": stats([mm["Kc"] for mm in meas]), "col_offset": stats([mm["Dc"] for mm in meas]),
              "per_row": meas},
        strip={"width_nodes": [list(t) for t in table] if table is not None else float(strip_nodes),
               "width_used": [round(float(w), 3) for w in Wd],
               "max_shift_px_row_col": [float(v) for v in maxshift]},
        nodes={"a_original": n47, "a_resampled_in_transition_strip": n47s, "b_original": n48, "bridge": nbr},
        warnings=warnings, strip_count=count, seam_rows=seam_rows, bridged_rows=len(bridged), seam_vox_per_step=sp,
        exclusion={"boxes_used": len(boxes), "ids_used": [b["id"] for b in boxes], "skip_ids": sorted(skip_ids)},
        checks={"original_nodes_bit_identical": True, "no_valid_a_node_lost": True, "all_valid_b_nodes_present": True,
                "no_strip_or_bridge_in_exclusion_boxes": True},
        params=dict(sigma=sigma, median=median, seam_sigma=seam_sigma, seam_median=seam_median, taper_rows=taper_rows,
                    extrapolate_max=extrapolate_max, margin=margin, exclude_row_pad=exclude_row_pad,
                    min_strip=min_strip, rand_max=rand_max, d_max=d_max),
    )


# ---------------------------------------------------------------- writing

def _source_note(A, B, res):
    lay, pa, pb = res["layout"], res["parts"]["A"], res["parts"]["B"]
    sp = res["seam_vox_per_step"]
    ms = [int(round(v)) for v in res["strip"]["max_shift_px_row_col"]]
    ext = float(res["params"]["extrapolate_max"])
    ext_text = ("no extrapolation at the ragged edge" if ext <= 0 else "up to one node of extrapolation at the "
                "ragged edge" if ext == 1 else f"up to {ext:g} nodes of extrapolation at the ragged edge")
    return " ".join([
        f"Concatenation of the nodes of two tifxyz meshes, A {A.name} and B {B.name}, joined across the seam by",
        f"kit seamjoin (a port of {SOURCE_FILE} from {SOURCE_URL} at {SOURCE_COMMIT[:7]}).",
        f"B node rows {pb[0]}-{pb[1] - 1} x columns {pb[2]}-{pb[3] - 1} are copied bit for bit at row",
        f"{lay['row_b']:+d}, column {lay['col_b']:+d}. A node rows {pa[0]}-{pa[1] - 1} x columns",
        f"{pa[2]}-{pa[3] - 1} are placed at row {lay['row_a']:+d}, column {lay['col_a']:+d} (B row = A row +",
        f"{res['K']}, B column = A column - {res['DELTA']}, {res['offset_source']}).",
        "The remaining offset, measured per row at the edge nodes and smoothed along the seam, is spread over a",
        "transition strip on the A side, where A nodes are resampled on the A surface itself (bilinear between",
        f"four original A nodes; {ext_text}; the original node is kept",
        f"where no cell is available) at grid positions shifted smoothly by at most {ms} px (row, column); all",
        f"other A nodes and all B nodes are unchanged. Bridge: {res['nodes']['bridge']} nodes in",
        f"{res['bridged_rows']} rows are linear 3D interpolations between the last A node and the first B node of",
        f"a row; the seam has a median {sp.get('med')} voxels per grid step. The mesh is geometry; an ink map",
        "rendered on it is model output."])


def _same_file(p, q):
    """Whether two paths name one file or folder, through links too; a path that does not exist yet counts."""
    p, q = Path(p), Path(q)
    try:
        if p.exists() and q.exists() and p.samefile(q):
            return True
    except OSError:
        pass
    return p.resolve() == q.resolve()


def _outputs(out_dir, name):
    seg = Path(out_dir) / f"{name}.tifxyz"
    return [seg / f for f in ("x.tif", "y.tif", "z.tif", "meta.json")] + [
        Path(out_dir) / f"{name}_node_source.npz", Path(out_dir) / "build.json"]


def refuse_input_overwrite(out_dir, name, meshes, files=()):
    """SeamJoinError when an output of a build would replace one of its inputs: a mesh folder (or one of its files)
    or another file it reads. --force does not lift this."""
    outputs = _outputs(out_dir, name)
    inputs = [Path(m) / f for m in meshes if m for f in ("x.tif", "y.tif", "z.tif", "meta.json")]
    inputs += [Path(f) for f in files]
    for o in outputs:
        for i in inputs:
            if _same_file(o, i):
                raise SeamJoinError(f"the output {o} is the input {i}; give another --out-dir or --name")


def refuse_links(out_dir, name):
    """SeamJoinError when NAME.tifxyz or an output file is a link: writing would change a file somewhere else.
    --force does not lift this."""
    for p in [Path(out_dir) / f"{name}.tifxyz"] + _outputs(out_dir, name):
        if p.is_symlink():
            raise SeamJoinError(f"{p} is a link; remove it, or give another --out-dir or --name")


def write_outputs(A, B, res, out_dir, name, force=False, started=None):
    np = _numpy()
    out_dir = Path(out_dir)
    refuse_input_overwrite(out_dir, name, (A.path, B.path))
    seg = out_dir / f"{name}.tifxyz"
    refuse_links(out_dir, name)
    existing = [p for p in _outputs(out_dir, name) if os.path.lexists(p)]
    if existing and not force:
        raise SeamJoinError(f"{existing[0]} exists; pass --force to overwrite")
    odd = next((p for p in existing if not p.is_file()), None)
    if odd is not None:                 # before the first unlink, or the old mesh is gone and no new one is written
        raise SeamJoinError(f"{odd} exists and is not a file")
    for p in existing:                  # a new file each time: a hard link elsewhere keeps the old one
        p.unlink()
    seg.mkdir(parents=True, exist_ok=True)
    Cg, ok, source = res["xyz"], res["valid"], res["source"]
    for i, f in enumerate(("x.tif", "y.tif", "z.tif")):
        write_tiff_f32(seg / f, np.ascontiguousarray(Cg[..., i]))
    V = Cg[ok].astype(np.float64)
    quads = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    px_r, px_c = res["px"]
    lay, pa, pb = res["layout"], res["parts"]["A"], res["parts"]["B"]
    sp = res["seam_vox_per_step"]
    if res["scale"] is not None:      # voxels per node come from the meshes, never from --px
        scale = res["scale"]
        vx_r, vx_c = _inv(scale[1]), _inv(scale[0])
    else:                             # no scale in either mesh: --px stands in for voxels per node
        scale = [1.0 / px_c, 1.0 / px_r]
        vx_r, vx_c = px_r, px_c
    bbox = ([[float(V[:, 0].min()), float(V[:, 1].min()), float(V[:, 2].min())],
             [float(V[:, 0].max()), float(V[:, 1].max()), float(V[:, 2].max())]] if len(V) else None)
    meta = {
        "uuid": name, "name": name, "type": "seg", "format": "tifxyz", "scale": scale, "bbox": bbox,
        "area_vx2": float(quads.sum() * vx_r * vx_c),
        "source": _source_note(A, B, res),
        "concat": {
            "tool": "kit seamjoin", "port_of": f"{SOURCE_URL} {SOURCE_FILE} (version 3.2) at {SOURCE_COMMIT}",
            "parts": [
                {"role": "A", "mesh": A.name, "source_rows": [pa[0], pa[1] - 1], "source_cols": [pa[2], pa[3] - 1],
                 "dest_row_offset": lay["row_a"], "dest_col_offset": lay["col_a"], "sha256": dict(A.sha256)},
                {"role": "B", "mesh": B.name, "source_rows": [pb[0], pb[1] - 1], "source_cols": [pb[2], pb[3] - 1],
                 "dest_row_offset": lay["row_b"], "dest_col_offset": lay["col_b"], "sha256": dict(B.sha256)}],
            "row_offset_b_minus_a": res["K"], "col_offset_b_minus_a": res["DELTA"],
            "offset_rule": "B row = A row + row_offset; B column = A column - col_offset",
            "offset_source": res["offset_source"], "phase_nodes": lay["phase_nodes"],
            "nodes": res["nodes"],
            "transition_strip": {"side": "A", "width_nodes": res["strip"]["width_nodes"], "profile": "smoothstep",
                                 "max_shift_px_row_col": [round(v, 1) for v in res["strip"]["max_shift_px_row_col"]],
                                 "rule": ("node (R, C) = A surface at A grid position (R - A row shift - t*d(R), C - A "
                                          "column shift + t*e(R)), t = smoothstep across the strip, d/e = measured "
                                          "residual row/column offset of the seam row, median "
                                          f"{res['params']['median']} then Gaussian sigma "
                                          f"{res['params']['sigma']} rows along the seam, tapered over "
                                          f"{res['params']['taper_rows']} rows")},
            "bridge_rows": res["bridged_rows"],
            "seam_voxels_per_grid_step": {k: sp.get(k) for k in ("med", "p10", "p90")},
            "bridge_rule": (f"per row: linear 3D interpolation between the last A node and the first B node, when at "
                            f"most {res['params']['rand_max']} columns and {res['params']['d_max']} voxels apart")},
    }
    (seg / "meta.json").write_text(json.dumps(meta, indent=2))
    np.savez_compressed(out_dir / f"{name}_node_source.npz", source=source, valid=ok)
    shas = {f.name: _sha(f) for f in sorted(seg.iterdir()) if f.is_file()}
    build = dict(name=name, nodes_hw=[int(v) for v in ok.shape], valid_nodes=int(ok.sum()), nodes=res["nodes"],
                 strip_count=res["strip_count"], seam_rows=res["seam_rows"], output_sha256=shas,
                 seconds=round(time.time() - started, 1) if started else None,
                 tool="kit seamjoin", port_of=meta["concat"]["port_of"],
                 inputs={"A": {"path": A.path, "sha256": A.sha256}, "B": {"path": B.path, "sha256": B.sha256}},
                 offsets={"row_offset_b_minus_a": res["K"], "col_offset_b_minus_a": res["DELTA"],
                          "source": res["offset_source"], "measured": res["measured"]},
                 layout=lay, parts=res["parts"], px_per_node_row_col=res["px"], seam=res["seam"],
                 strip=res["strip"], exclusion=res["exclusion"], checks=res["checks"],
                 warnings=res["warnings"], params=res["params"],
                 node_source_codes={"0": "none", "1": "A original", "2": "B original", "3": "bridge",
                                    "4": "A resampled (transition strip)"})
    (out_dir / "build.json").write_text(json.dumps(build, indent=1))
    return seg, build


def build(mesh_a, mesh_b, out_dir, name=None, force=False, **kw):
    t0 = time.time()
    A, B = read_mesh(mesh_a), read_mesh(mesh_b)
    name = name or f"seamjoin_{A.name}-{B.name}"
    files = [v for v in (kw.get("exclude"), kw.get("strip_table"))
             if isinstance(v, (str, Path)) and str(v).lstrip()[:1] not in ("[", "{") and str(v) != "pherc343"]
    refuse_input_overwrite(out_dir, name, (mesh_a, mesh_b), files)      # before the work, and again before writing
    refuse_links(out_dir, name)
    res = join(A, B, **kw)
    seg, record = write_outputs(A, B, res, out_dir, name, force=force, started=t0)
    return seg, record, res


# ---------------------------------------------------------------- CLI

def _common(p):
    p.add_argument("mesh_a", metavar="A", help="tifxyz folder of the winding that ends at the seam")
    p.add_argument("mesh_b", metavar="B", help="tifxyz folder of the next winding")
    p.add_argument("--part-a", nargs=4, type=int, metavar=("R0", "R1", "C0", "C1"),
                   help="crop of A in source nodes, ends exclusive (default the whole grid)")
    p.add_argument("--part-b", nargs=4, type=int, metavar=("R0", "R1", "C0", "C1"), help="crop of B, likewise")
    p.add_argument("--offset", nargs=2, type=int, metavar=("K", "DELTA"),
                   help="give the grid offsets (B row = A row + K, B column = A column - DELTA) instead of measuring")
    p.add_argument("--measure-rows", nargs=2, type=int, metavar=("R0", "R1"),
                   help="measure K and DELTA as medians over these A source rows only (end exclusive)")
    p.add_argument("--place-b", nargs=2, type=int, metavar=("ROW", "COL"),
                   help="shift of B in the output grid (default: smallest multiple of --phase-nodes that fits)")
    p.add_argument("--phase-nodes", type=int, default=DEFAULTS["phase_nodes"],
                   help="B's shift (and the default grid) is a multiple of this many nodes; it keeps B's tile phase "
                        "when it times px per node is a multiple of the model's tile (16 x 20 px = 320 px = 5 "
                        "villa 64 px tiles)")
    p.add_argument("--grid", nargs=2, type=int, metavar=("R", "C"), help="output grid size in nodes")
    p.add_argument("--json", action="store_true", help="print the JSON record")


def build_parser(p):
    p.description = ("Join two winding meshes across the spiral seam into one tifxyz: measured or given grid offsets, "
                     "B copied bit for bit (optionally at its tile phase), A placed rigidly, the residual drift spread "
                     "over a smoothstep transition strip on A that avoids exclusion boxes, and a linear 3D bridge. "
                     "A port of Nieuwlaar's build_concat.py.")
    sub = p.add_subparsers(dest="action", required=True)
    m = sub.add_parser("measure", help="measure the grid offsets across the gap and print the placement")
    _common(m)
    b = sub.add_parser("build", help="write the joined tifxyz, node source map and build.json")
    _common(b)
    b.add_argument("--out-dir", required=True, help="output folder: NAME.tifxyz, NAME_node_source.npz, build.json")
    b.add_argument("--name", help="output name (default seamjoin_<A>-<B>)")
    s = b.add_mutually_exclusive_group()
    s.add_argument("--strip-nodes", type=float, default=DEFAULTS["strip_nodes"],
                   help="constant transition strip width in nodes (default 100)")
    s.add_argument("--strip-table", help="strip width per output row: JSON [[row, width], ...] inline or a file "
                                         "(piecewise linear); 'pherc343' is the source's table for its own join")
    b.add_argument("--exclude", help="exclusion boxes JSON in output render px ({'letters': [...]}, a list of "
                                     "{'id', 'box'} or of [x0, y0, x1, y1]); the strip never enters them")
    b.add_argument("--exclude-skip-ids", default="", help="box ids to ignore, e.g. 1-5 (boxes that lie on B)")
    b.add_argument("--px", type=float, help="render px per node of the frame the exclusion boxes are given in "
                                            "(default 1 / meta.json scale); meta.json scale and area_vx2 still "
                                            "follow the meshes' scale")
    b.add_argument("--sigma", type=float, default=DEFAULTS["sigma"],
                   help="Gaussian sigma of the drift along the seam (rows)")
    b.add_argument("--median", type=int, default=DEFAULTS["median"], help="median filter of the drift (rows, odd)")
    b.add_argument("--seam-sigma", type=float, default=DEFAULTS["seam_sigma"], help="Gaussian sigma of the seam line")
    b.add_argument("--seam-median", type=int, default=DEFAULTS["seam_median"], help="median filter of the seam line")
    b.add_argument("--taper-rows", type=float, default=DEFAULTS["taper_rows"],
                   help="rows over which the drift tapers to 0 beyond the seam rows")
    b.add_argument("--extrapolate-max", type=float, default=DEFAULTS["extrapolate_max"],
                   help="nodes of bilinear extrapolation allowed at the ragged edge")
    b.add_argument("--margin", type=float, default=DEFAULTS["margin"], help="exclusion margin in nodes")
    b.add_argument("--exclude-row-pad", type=int, default=DEFAULTS["exclude_row_pad"],
                   help="rows above and below each box where the strip start is capped")
    b.add_argument("--min-strip", type=float, default=DEFAULTS["min_strip"],
                   help="smallest strip width allowed in rows that carry a drift")
    b.add_argument("--rand-max", type=int, default=DEFAULTS["rand_max"],
                   help="bridge rows at most this many columns wide")
    b.add_argument("--d-max", type=float, default=DEFAULTS["d_max"], help="bridge rows at most this many voxels wide")
    b.add_argument("--force", action="store_true", help="overwrite an existing output (never an input)")
    return p


def _measure(args):
    A, B = read_mesh(args.mesh_a), read_mesh(args.mesh_b)
    pa, pb = _part(args.part_a, A.shape, "A"), _part(args.part_b, B.shape, "B")
    if args.offset:
        np = _numpy()
        K, DELTA = args.offset
        rows, skipped = edge_offsets(A, B, _crop(np, A.ok, pa), _crop(np, B.ok, pb), pa, pb, K)
        sel = _select(rows, args.measure_rows)
        out = dict(K=K, DELTA=DELTA, source="given", rows_used=len(sel), rows_skipped=skipped,
                   row_offset=stats([m["Kc"] for m in sel]), col_offset=stats([m["Dc"] for m in sel]), per_row=rows)
    else:
        out = measure_offsets(A, B, pa, pb, args.measure_rows)
        out["source"] = "measured"
    out["layout"] = layout(pa, pb, out["K"], out["DELTA"], args.place_b, args.phase_nodes, args.grid)
    out["parts"] = {"A": list(pa), "B": list(pb)}
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        lay = out["layout"]
        print(f"A {A.name} {A.shape[0]} x {A.shape[1]}, part {pa}; B {B.name} {B.shape[0]} x {B.shape[1]}, part {pb}")
        print(f"offsets ({out['source']}): B row = A row + {out['K']}, B column = A column - {out['DELTA']} "
              f"over {out['rows_used']} rows")
        print(f"  per-row row offset {out['row_offset']}")
        print(f"  per-row column offset {out['col_offset']}")
        if out.get("rows_skipped"):
            print(f"  skipped A rows (no tangents, or rank deficient): {out['rows_skipped']}")
        if out.get("converged") is False:
            print(f"  not converged: K rounds {out['K_rounds']}, cycle {out['K_cycle']}; K = {out['K']} is the "
                  "value closest to its own median (a half-row ambiguity: consider --offset)")
        print(f"placement: B at row {lay['row_b']:+d}, column {lay['col_b']:+d}; A at row {lay['row_a']:+d}, column "
              f"{lay['col_a']:+d}; grid {lay['grid'][0]} x {lay['grid'][1]} nodes (phase {lay['phase_nodes']})")
    return 0


def _build(args):
    seg, record, res = build(
        args.mesh_a, args.mesh_b, args.out_dir, name=args.name, force=args.force,
        part_a=args.part_a, part_b=args.part_b, offset=args.offset, measure_rows=args.measure_rows,
        place_b=args.place_b, phase_nodes=args.phase_nodes, grid=args.grid, strip_nodes=args.strip_nodes,
        strip_table=args.strip_table, exclude=args.exclude, skip_ids=parse_ids(args.exclude_skip_ids), px=args.px,
        sigma=args.sigma, median=args.median, seam_sigma=args.seam_sigma, seam_median=args.seam_median,
        taper_rows=args.taper_rows, extrapolate_max=args.extrapolate_max, margin=args.margin,
        exclude_row_pad=args.exclude_row_pad, min_strip=args.min_strip, rand_max=args.rand_max, d_max=args.d_max)
    for w in res["warnings"]:
        print(f"kit seamjoin: warning: {w}", file=sys.stderr)
    if args.json:
        print(json.dumps(record, indent=1))
        return 0
    lay, sc = res["layout"], res["seam"]
    print(f"offsets ({res['offset_source']}): B row = A row + {res['K']}, B column = A column - {res['DELTA']}")
    if res["measured"] and res["measured"].get("converged") is False:
        print(f"  not converged: K rounds {res['measured']['K_rounds']}, cycle {res['measured']['K_cycle']}")
    print(f"seam rows {sc['rows'][0]}-{sc['rows'][1]}: row offset {sc['row_offset']}; column offset {sc['col_offset']}")
    print(f"placement: B at row {lay['row_b']:+d}, column {lay['col_b']:+d}; A at row {lay['row_a']:+d}, column "
          f"{lay['col_a']:+d}; grid {lay['grid'][0]} x {lay['grid'][1]}")
    n = res["nodes"]
    print(f"strip: {n['a_resampled_in_transition_strip']} resampled A nodes ({res['strip_count']}); A original "
          f"{n['a_original']}; B {n['b_original']}; bridge {n['bridge']} nodes in {res['bridged_rows']} rows; seam "
          f"voxels per step {res['seam_vox_per_step']}")
    print(f"integrity checks passed (they do not test the offsets); wrote {seg}")
    for f, h in record["output_sha256"].items():
        print(f"  {h}  {f}")
    return 0


def cmd_seamjoin(args):
    try:
        return _measure(args) if args.action == "measure" else _build(args)
    except (SeamJoinError, OSError) as exc:
        print(f"kit seamjoin: {exc}", file=sys.stderr)
        return 1
