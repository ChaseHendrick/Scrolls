"""Resample a surface volume to isotropic 9.6 um for Hecate, and Hecate maps back to the render grid.

Hecate (https://huggingface.co/scrollprize/hecate, `hecate_9.6um.pth` with its `hecate.py`) reads a uint8 stack
that is isotropic at 9.6 um in x, y and z, and does not resample (its model card, read 2026-12-24). A render is on
its scan's grid, so it has to be resampled first, and Hecate's map, on the 9.6 um grid, resampled back before it
can be scored against labels or set beside other maps.

  kit hecateprep prep SRC OUT --native-um UM (--z-center ZC | --depth D --order noflip|team [--layers N])
                      [--native-um-z UM] [--target-um 9.6] [--nz 16] [--crop Y0 X0 H W] [--level 0] [--force]
                      [--linear float64|opencv] [--json]
  kit hecateprep back MAP OUT (--valid-from SURFACE [--crop Y0 X0 H W] | --mask FILE | --all-valid)
                      [--shape H W] [--depth D --order noflip|team --layers N] [--level 0]
                      [--linear float64|opencv] [--json]

`prep` is a port of `ink/scripts/hecate_prep.py` by Erwin Nieuwlaar, from
https://github.com/Nieuwlaar/pherc343-first-letters at commit e8370f1f88a211166056df62ea6fcfffe4a1063e (MIT License,
reproduced below). What it computes:

  z planes    nz planes (default 16) at layer positions z_center + (i - (nz - 1) / 2) * step, i = 0 .. nz - 1,
              step = target_um / native_um_z, each a linear blend of the two neighboring layers in float32:
              layer[lo] * (1 - f) + layer[min(lo + 1, D - 1)] * f, lo = floor(pos), f = pos - lo.
              A window that leaves 0 .. D - 1 is an error.
  in plane    every plane resized by s = native_um / target_um to round(H * s) x round(W * s) (at least 1),
              with cv2.INTER_AREA when s < 0.95 (shrinking by more than 5 %) and cv2.INTER_LINEAR otherwise,
              on the float32 plane.
  output      uint8 by clipping to 0 .. 255, then truncation (not rounding). A zarr v2 group with array "0" of
              shape (nz, h', w'), chunks (nz, 256, 256), and the ported script's "hecate_prep" attributes.

--native-um is the render's pixel size and --native-um-z (default --native-um) the spacing of its layers. The pixel
size equals the scan's voxel size only for a `--scale 1` render of a flattened mesh; check the mesh with
`kit tifxyz stretch`. One --native-um cannot describe a render whose pixel size differs along x and y.

hecate.py takes planes z0 .. z0 + 15 with z0 = depth // 2 - 8 and, with --reverse, planes depth - z0 - 16 ..
depth - z0 - 1 in reverse order; it refuses fewer than 16 planes. So with 16 prepared planes both runs see the same
window in opposite order, and with an odd number above 16 their windows sit one plane apart; keep --nz 16.

`back` (not part of the ported script) resizes a Hecate map to the render grid with bilinear interpolation on the
float32 map v / 255 (v / 65535 for 16-bit) and writes uint16: 1 + round(p * 65534) inside a validity mask, 0
outside. `kit auc` leaves out pixels that are exactly 0 (no prediction), so a bare v / 255 map would drop every
pixel where Hecate said p = 0. The mask is CT above 0 in every layer of the surface volume (`--valid-from`), a
mask image (`--mask`, valid where above 0), or every pixel (`--all-valid`). round is numpy's rint (half to even).

Depth and sides (also printed by both actions):

  * Layer k of an N-layer render sits k - (N - 1) / 2 layers from its center. Depth d is + away from the scroll
    axis. `--order noflip`: the layer index increases away from the axis, z_center = (N - 1) / 2 + d.
    `--order team`: it increases toward the axis (renders made with --flip-normals), z_center = (N - 1) / 2 - d.
  * The scripts beside the ported one name hecate.py --reverse the reading side and forward the blind side of
    their no-flip renders. For team order the two swap (Interpretation). The blind side is the control.

OpenCV's resize is reimplemented in numpy (kit carries no cv2). `Resize` follows cv::resize and cv::hal::resize in
OpenCV's modules/imgproc/src/resize.cpp for one-channel float32 images: same size is a copy; INTER_LINEAR with both
scales exactly 2 becomes INTER_AREA; INTER_AREA with both scales integer is the box mean; other INTER_AREA shrinks
use computeResizeAreaTab (fractional edge weights divided by the cell width, fractions under 1e-3 dropped);
INTER_LINEAR puts pixel centers at (i + 0.5) * scale - 0.5 and clamps at the edges. OpenCV can be
built with Intel IPP, which replaces its float32 INTER_LINEAR, so there are two arithmetics here (`--linear`):

  float64 (default)  the same pixel centers and clamped edges in float64, rounded once to float32: meant to be close
                     to a build with IPP. A source 1 px high or wide takes the `opencv` arithmetic.
  opencv             the float32 steps of OpenCV's own source code, without IPP.

This copy was tested on made-up arrays and not compared with cv2 or the ported script. Truncation turns a last-bit
difference into a gray level, so expect bilinear results one gray level off cv2's on some pixels, and any result on
a build that fuses multiply-adds (ARM). On constant regions area resampling can lose a gray level (100 comes out as
99), since float32 weights need not sum to 1.

Differences from the ported script: numpy instead of cv2; a zarr source is read in bands and only the needed layers
are read; a layer folder is the numbered files 00.tif, 01.tif, ... without a gap; a crop outside the volume is
refused; the output is always zarr v2 with zlib chunks, has a second attribute "kit_hecateprep", and appears under
its name only when complete; an existing store is replaced only with --force; OUT may not overlap the source.

An ink map is model output, not a reading; nothing here looks at what a map shows.

The code ported from hecate_prep.py is under the MIT License reproduced here; the rest of this file is under this
repository's Apache License 2.0:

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

import array
import json
import math
import os
import re
import secrets
import shutil
import struct
import sys
import zlib
from pathlib import Path

from . import s3retry, vc3d_io
from .verify import VerifyError, missing

SOURCE = "hecate_prep.py by Erwin Nieuwlaar, commit e8370f1f, MIT License"
SOURCE_COMMIT = "e8370f1f88a211166056df62ea6fcfffe4a1063e"
TARGET_UM = 9.6
NZ = 16
SHRINK_BELOW = 0.95          # the ported rule: INTER_AREA when s < 0.95, else INTER_LINEAR
CHUNK = 256                  # output chunks (nz, 256, 256), as the ported script writes
INTER_LINEAR, INTER_AREA = 1, 3   # OpenCV's codes, recorded in the attrs
DBL_EPSILON = sys.float_info.epsilon
SIMD_LANES = 4               # float32 lanes of OpenCV's baseline SSE build (the 2 x 2 fast area path)
LINEAR_MODES = ("float64", "opencv")   # INTER_LINEAR arithmetic
MASK_BAND_ROWS = 128
BACK_BAND_ROWS = 1024
ORDERS = ("noflip", "team")
ORDER_HELP = {
    "noflip": "the layer index increases away from the scroll axis (vc_render_tifxyz without --flip-normals)",
    "team": "the layer index increases toward the scroll axis (the Vesuvius Challenge team's order, --flip-normals)",
}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}   # color type: samples per pixel (gray, RGB, gray + alpha, RGB + alpha)
UM_RANGE = (0.05, 1000.0)    # pixel, layer and target sizes accepted, in um
SCALE_RANGE = (1 / 16, 16)   # in-plane scale accepted between the two grids
MAX_PX = 2 ** 30             # pixels of one plane or map
MAX_SIDE = 2 ** 20           # its height or width
MAX_LAYERS = 10000
MAX_PLANES = 256
MAX_VOXELS = 2 ** 36         # a surface volume read whole for --valid-from
MAX_CHUNK = 2 ** 32          # bytes of one zarr chunk
# A store's codecs, checked before any data is read. Nothing else is decoded: not pickle, not a plug-in.
CODECS = ("blosc", "zstd", "gzip", "zlib", "lz4")
V3_CODECS = CODECS + tuple("numcodecs." + c for c in CODECS) + ("bytes", "crc32c")
ZARR_FILES = (".zarray", ".zgroup", ".zattrs", ".zmetadata", "zarr.json")
CHUNK_KEY = re.compile(r"(?:c|(?:c[./])?[0-9]+(?:[./][0-9]+)*)", re.A)
FLOAT_SLACK = 1e-3           # a float map within -0.001 to 1.001 still reads as probabilities

NOTE = (
    "Depth d counts layers from the center of an N-layer render, + away from the scroll axis: the window center is "
    "(N-1)/2 + d with --order noflip and (N-1)/2 - d with --order team. hecate.py --reverse flips the full depth, "
    "then takes the central 16 planes; with exactly 16 prepared planes forward and --reverse see the same window in "
    "opposite order. The reading side is --reverse for a noflip render and forward for a team render "
    "(Interpretation: check it on a labeled segment); the other run is the blind side, the control. "
    "An ink map is model output, not a reading."
)


class HecatePrepError(VerifyError):
    pass


def _numpy():
    try:
        import numpy
    except ImportError as exc:
        raise missing("numpy") from exc
    return numpy


def _local(path):
    """Refuse a URL, which Path would turn into a local folder name."""
    try:
        s3retry.refuse_remote(path, "kit hecateprep")
    except ValueError as exc:
        raise HecatePrepError(str(exc)) from None


def _size_um(name, value):
    if value is None or not UM_RANGE[0] <= value <= UM_RANGE[1]:            # False for NaN too
        raise HecatePrepError(f"{name} must be from {UM_RANGE[0]:g} to {UM_RANGE[1]:g} um, not {value}")


def _check_px(what, h, w):
    """Refuse a plane too large to be a real one, before anything of its size is made."""
    if max(h, w) > MAX_SIDE or h * w > MAX_PX:
        raise HecatePrepError(f"{what} would be {h} x {w} px, over the limit of {MAX_PX} px and {MAX_SIDE} px a side; "
                              f"work on a --crop")


def _layer_files(path):
    """The numbered layers of a folder in numeric order: names of the digits 0 to 9 only."""
    files = [f for f in Path(path).iterdir() if f.suffix.lower() in (".tif", ".tiff") and
             f.stem.isascii() and f.stem.isdigit()]
    return sorted(files, key=lambda f: int(f.stem))


def _read_tiff_page(np, path):
    """The TIFF's one image with tifffile, its size checked before it is decoded."""
    import tifffile
    with tifffile.TiffFile(str(path)) as t:
        shape = t.series[0].shape
        if math.prod(shape) > MAX_PX:
            raise HecatePrepError(f"{path}: an image of shape {shape} is too large")
        return _drop_unit_axes(np.asarray(t.series[0].asarray()))


def _node(folder):
    """The zarr metadata of a folder: (format, "array" or "group", metadata), or None when it has none."""
    v3, v2 = folder / "zarr.json", [folder / n for n in (".zarray", ".zgroup") if (folder / n).is_file()]
    if v3.is_file() and v2:
        raise HecatePrepError(f"{folder} has both zarr v2 and v3 metadata; remove one")
    if not v3.is_file() and not v2:
        return None
    try:
        meta = json.loads((v3 if v3.is_file() else v2[0]).read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("the metadata is not an object")
        if v3.is_file():
            kind = meta.get("node_type")
            if kind not in ("array", "group"):
                raise ValueError(f"node_type {kind!r}")
            return 3, kind, meta
    except (OSError, ValueError, RecursionError) as exc:
        raise HecatePrepError(f"cannot read the zarr metadata of {folder}: {exc}") from exc
    return 2, "array" if v2[0].name == ".zarray" else "group", meta


def _codec_names(codecs):
    """The names in a zarr v3 codec list, those inside a shard included."""
    if not isinstance(codecs, list):
        raise ValueError("codecs is not a list")
    for c in codecs:
        name = c if isinstance(c, str) else c.get("name") if isinstance(c, dict) else None
        if name == "sharding_indexed" and isinstance(c, dict):
            conf = c.get("configuration")
            if not isinstance(conf, dict):
                raise ValueError("a shard without a configuration")
            yield from _codec_names(conf.get("codecs"))
            yield from _codec_names(conf.get("index_codecs", []))
        else:
            yield str(name)


def _zarr_array(root, level):
    """(folder, shape) of the uint8 array to read, from its metadata alone: `root` when it is an array, else its
    array `level`. The codecs are checked here, against a fixed list, before zarr or kit's reader opens it."""
    folder, node = root, _node(root)
    if node[1] == "group":
        parts = level.split("/")
        if "\\" in level or "\0" in level or any(part in ("", ".", "..") for part in parts):
            raise HecatePrepError(f"--level {level!r} is not the name of an array inside the store")
        folder = root.joinpath(*parts)
        node = _node(folder) if folder.is_dir() else None
        if node is None:
            raise HecatePrepError(f"{root}: zarr group has no array {level!r}; it has "
                                  f"{sorted(p.name for p in root.iterdir() if p.is_dir())}")
        if node[1] == "group":
            raise HecatePrepError(f"{root}: {level!r} is a zarr group, not an array")
    fmt, _, meta = node
    try:
        shape = meta["shape"]
        if fmt == 2:
            chunks, dtype = meta["chunks"], meta["dtype"]
            dtype = "uint8" if dtype in ("|u1", "<u1", ">u1") else dtype
            comp = meta.get("compressor")
            names = [] if comp is None else [str(comp.get("id")) if isinstance(comp, dict) else str(comp)]
            names += [str(f.get("id")) if isinstance(f, dict) else str(f) for f in meta.get("filters") or []]
            allowed = CODECS
        else:
            chunks, dtype = meta["chunk_grid"]["configuration"]["chunk_shape"], meta["data_type"]
            names = [*_codec_names(meta["codecs"]), *_codec_names(meta.get("storage_transformers") or [])]
            allowed = V3_CODECS
        for name, sizes, least in (("shape", shape, 0), ("chunks", chunks, 1)):
            if not isinstance(sizes, list) or any(type(n) is not int or n < least for n in sizes):
                raise ValueError(f"{name} {sizes!r}")
        if len(shape) != len(chunks):
            raise ValueError(f"shape {shape} with chunks {chunks}")
        if math.prod(chunks) > MAX_CHUNK:
            raise ValueError(f"chunks {chunks} are too large")
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise HecatePrepError(f"cannot use the zarr metadata of {folder}: {type(exc).__name__}: {exc}") from exc
    if len(shape) != 3:
        raise HecatePrepError(f"{folder}: expected (layers, height, width), got shape {tuple(shape)}")
    if dtype != "uint8":
        raise HecatePrepError(f"{folder}: expected uint8 layers, got {dtype}")
    for name in names:
        if name not in allowed:
            raise HecatePrepError(f"{folder}: codec {name!r} is not read here; only {', '.join(CODECS)} are")
    return folder, tuple(shape)


def _not_zarr(root):
    """The first thing in a zarr store that a store does not hold (a note, a picture, a link), or None."""
    stack = [Path(root)]
    while stack:
        folder = stack.pop()
        node = _node(folder)
        if node is None:
            return folder
        for f in folder.iterdir():
            if f.is_symlink():
                return f
            if f.is_file() and f.name in ZARR_FILES:
                continue
            if node[1] == "group":
                if not f.is_dir():
                    return f
                stack.append(f)
            else:                                       # an array: chunk files, and folders of them
                inner = [f]
                while inner:
                    g = inner.pop()
                    if g.is_symlink() or not CHUNK_KEY.fullmatch(g.relative_to(folder).as_posix()):
                        return g
                    if g.is_dir():
                        inner += g.iterdir()
    return None


def _refuse_overlap(out, *inputs):
    """OUT must not be an input, hold one, or lie inside one: replacing it would destroy what was read. Links are
    followed; what a source links to inside itself is in Source.parts()."""
    o = Path(out).resolve()
    for given in inputs:
        if not given:
            continue
        i = Path(given).resolve()
        if o == i or o in i.parents or i in o.parents or (o.exists() and i.exists() and os.path.samefile(o, i)):
            raise HecatePrepError(f"OUT {out} overlaps the input {given}; write somewhere else")


# ---------------------------------------------------------------- conventions

def _check_layers(layers, actual, path):
    """--layers is the render's layer count; the convention counts from its center, so it must be the source's."""
    if layers is None:
        return
    if int(layers) != layers or int(layers) != actual:
        raise HecatePrepError(f"--layers {layers} but {path} has {actual} layers; the depth convention counts "
                              f"from the center of the whole render, so give the render itself")


def z_center_for(depth, order, layers):
    """Hecate's window center, in native layer units, for depth d on an N-layer render of the given order."""
    if order not in ORDERS:
        raise HecatePrepError(f"order must be one of {', '.join(ORDERS)}, not {order!r}")
    if layers is None or not 1 <= layers <= MAX_LAYERS or int(layers) != layers:
        raise HecatePrepError(f"the render's layer count must be a whole number from 1 to {MAX_LAYERS}, not {layers!r}")
    if not math.isfinite(depth):
        raise HecatePrepError(f"--depth must be a finite number, not {depth}")
    half = (int(layers) - 1) / 2.0
    return half + float(depth) if order == "noflip" else half - float(depth)


def convention(depth=None, order=None, layers=None):
    """Which hecate.py run is which side for a render of this order, and z_center when depth is known."""
    out = {"note": NOTE}
    if order is not None:
        if order not in ORDERS:
            raise HecatePrepError(f"order must be one of {', '.join(ORDERS)}, not {order!r}")
        reading, blind = ("--reverse", "forward") if order == "noflip" else ("forward", "--reverse")
        out.update(order=order, order_means=ORDER_HELP[order],
                   reading_side=f"hecate.py {reading}", blind_side=f"hecate.py {blind}")
    if depth is not None:
        if order is None:
            raise HecatePrepError("--depth needs --order (noflip or team): the sign of d flips between them")
        z_center = z_center_for(depth, order, layers)
        out.update(depth=float(depth), layers=int(layers), z_center=z_center)
    return out


# ---------------------------------------------------------------- OpenCV resize, float32, one channel

def _area_taps(np, n_in, n_out, scale):
    """computeResizeAreaTab: per output index, its (source index, weight) entries in OpenCV's order."""
    rows = []
    for d in range(n_out):
        fsx1 = d * scale
        fsx2 = fsx1 + scale
        cell = min(scale, n_in - fsx1)
        sx1, sx2 = math.ceil(fsx1), math.floor(fsx2)
        sx2 = min(sx2, n_in - 1)
        sx1 = min(sx1, sx2)
        taps = []
        if sx1 - fsx1 > 1e-3:
            taps.append((sx1 - 1, (sx1 - fsx1) / cell))
        for sx in range(sx1, sx2):
            taps.append((sx, 1.0 / cell))
        if fsx2 - sx2 > 1e-3:
            taps.append((sx2, min(min(fsx2 - sx2, 1.0), cell) / cell))
        rows.append(taps or [(max(0, min(sx1, n_in - 1)), 0.0)])   # no entry: OpenCV leaves that output 0
    k = max(len(t) for t in rows)
    idx = np.zeros((n_out, k), np.int64)
    wts = np.zeros((n_out, k), np.float32)
    for d, taps in enumerate(rows):
        for j, (s, a) in enumerate(taps):
            idx[d, j], wts[d, j] = s, np.float32(a)
        idx[d, len(taps):] = taps[-1][0]          # zero weight: adds exactly 0.0
    return idx, wts


def _linear_taps(np, n_in, n_out, scale, inv_scale, area_mode, is_x):
    """Two taps per output index, as hal::resize builds xofs/alpha (is_x) or yofs/beta."""
    idx = np.zeros((n_out, 2), np.int64)
    wts = np.zeros((n_out, 2), np.float32)
    one, zero = np.float32(1.0), np.float32(0.0)
    for d in range(n_out):
        if not area_mode:
            f = np.float32((d + 0.5) * scale - 0.5)
            s = math.floor(f)
            f = np.float32(f - np.float32(s))
        else:
            s = math.floor(d * scale)
            f = np.float32((d + 1) - (s + 1) * inv_scale)
            f = zero if f <= 0 else np.float32(f - np.float32(math.floor(f)))
        if is_x:
            if s < 0:
                f, s = zero, 0
            if s >= n_in - 1:
                f, s = zero, n_in - 1
            idx[d] = (s, min(s + 1, n_in - 1))
        else:                                       # rows are clipped by the invoker; the weights stay
            idx[d] = (min(max(s, 0), n_in - 1), min(max(s + 1, 0), n_in - 1))
        wts[d] = (one - f, f)
    return idx, wts


def _float64_taps(np, n_in, n_out):
    """Bilinear taps with cv2's pixel centers, (i + 0.5) * n_in / n_out - 0.5, clamped to the edge pixels,
    computed in float64 (the `float64` linear arithmetic)."""
    x = np.clip((np.arange(n_out) + 0.5) * (n_in / n_out) - 0.5, 0, n_in - 1)
    x0 = np.floor(x).astype(np.int64)
    f = x - x0
    return np.stack([x0, np.minimum(x0 + 1, n_in - 1)], 1), np.stack([1 - f, f], 1)


class Resize:
    """cv2.resize(plane, (w_out, h_out), interpolation=...) of a one-channel float32 plane, applied band by band:
    `rows_for(o0, o1)` names the source rows output rows o0..o1 need, and `apply(rows, i0, o0, o1)` computes
    them from those rows (rows[0] is source row i0).

    INTER_AREA follows OpenCV's source code. INTER_LINEAR has two arithmetics: `linear="float64"` (default) puts the
    same pixel centers and clamped edges in float64 and rounds once to float32 (a source 1 px high or wide takes
    the other arithmetic); `linear="opencv"` follows the float32 coordinates of OpenCV's own source code."""

    def __init__(self, h_in, w_in, h_out, w_out, interpolation, linear="float64"):
        np = self.np = _numpy()
        if min(h_in, w_in, h_out, w_out) < 1:
            raise HecatePrepError(f"cannot resize {h_in} x {w_in} to {h_out} x {w_out}")
        if linear not in LINEAR_MODES:
            raise HecatePrepError(f"linear arithmetic must be one of {', '.join(LINEAR_MODES)}, not {linear!r}")
        self.shape_in, self.shape_out = (h_in, w_in), (h_out, w_out)
        self.interpolation, self.linear = interpolation, linear
        if (h_out, w_out) == (h_in, w_in):
            self.mode = "copy"
            return
        inv_x, inv_y = w_out / w_in, h_out / h_in
        scale_x, scale_y = 1.0 / inv_x, 1.0 / inv_y
        ix, iy = int(round(scale_x)), int(round(scale_y))
        fast = abs(scale_x - ix) < DBL_EPSILON and abs(scale_y - iy) < DBL_EPSILON
        interp = interpolation
        if interp not in (INTER_LINEAR, INTER_AREA):
            raise HecatePrepError(f"interpolation {interpolation} is not INTER_LINEAR (1) or INTER_AREA (3)")
        # before OpenCV's 2 x 2 switch, which is part of the opencv arithmetic
        if interp == INTER_LINEAR and linear == "float64" and min(h_in, w_in) > 1:
            self.mode = "linear-float64"
            self.x = _float64_taps(np, w_in, w_out)
            self.y = _float64_taps(np, h_in, h_out)
            return
        if interp == INTER_LINEAR and fast and ix == 2 and iy == 2:
            interp = INTER_AREA                     # OpenCV: a 2 x 2 linear shrink is the area mean
        if interp == INTER_AREA and scale_x >= 1 and scale_y >= 1:
            if fast:
                self.mode, self.kx, self.ky = "area-fast", ix, iy
            else:
                self.mode = "area"
                self.x = _area_taps(np, w_in, w_out, scale_x)
                self.y = _area_taps(np, h_in, h_out, scale_y)
            return
        area_mode = interp == INTER_AREA            # OpenCV emulates area upscaling with linear taps
        self.mode = "area-upscale" if area_mode else "linear"
        self.x = _linear_taps(np, w_in, w_out, scale_x, inv_x, area_mode, True)
        self.y = _linear_taps(np, h_in, h_out, scale_y, inv_y, area_mode, False)

    def rows_for(self, o0, o1):
        if self.mode == "copy":
            return o0, o1
        if self.mode == "area-fast":
            return o0 * self.ky, o1 * self.ky
        yi = self.y[0][o0:o1]
        return int(yi.min()), int(yi.max()) + 1

    def apply(self, rows, i0, o0, o1):
        np = self.np
        rows = np.asarray(rows, dtype=np.float32)
        if rows.shape[1] != self.shape_in[1]:
            raise HecatePrepError(f"rows are {rows.shape[1]} wide, the resize expects {self.shape_in[1]}")
        if self.mode == "copy":
            return rows[o0 - i0:o1 - i0].copy()
        if self.mode == "area-fast":
            kx, ky, w_out = self.kx, self.ky, self.shape_out[1]
            box = rows[o0 * ky - i0:o1 * ky - i0].reshape(o1 - o0, ky, w_out, kx)
            vals = [box[:, sy, :, sx] for sy in range(ky) for sx in range(kx)]
            if kx == 2 and ky == 2:
                out = (vals[0] + vals[1]) + (vals[2] + vals[3])
                n_vec = (w_out // SIMD_LANES) * SIMD_LANES
                tail = ((vals[0][:, n_vec:] + vals[1][:, n_vec:]) + vals[2][:, n_vec:]) + vals[3][:, n_vec:]
                out[:, n_vec:] = tail
                return out * np.float32(0.25)
            area = kx * ky
            acc, k = None, 0
            while k <= area - 4:
                group = ((vals[k] + vals[k + 1]) + vals[k + 2]) + vals[k + 3]
                acc = group if acc is None else acc + group
                k += 4
            while k < area:
                acc = vals[k] if acc is None else acc + vals[k]
                k += 1
            return acc * (np.float32(1.0) / np.float32(area))
        if self.mode == "linear-float64":
            xi, xw = self.x
            r64 = rows.astype(np.float64)
            horizontal = r64[:, xi[:, 0]] * xw[:, 0] + r64[:, xi[:, 1]] * xw[:, 1]
            yi, yw = self.y[0][o0:o1] - i0, self.y[1][o0:o1]
            out = horizontal[yi[:, 0]] * yw[:, 0:1] + horizontal[yi[:, 1]] * yw[:, 1:2]
            return out.astype(np.float32)
        xi, xw = self.x
        horizontal = rows[:, xi[:, 0]] * xw[:, 0]
        for k in range(1, xi.shape[1]):
            horizontal = horizontal + rows[:, xi[:, k]] * xw[:, k]
        yi, yw = self.y[0][o0:o1] - i0, self.y[1][o0:o1]
        out = horizontal[yi[:, 0]] * yw[:, 0:1]
        for k in range(1, yi.shape[1]):
            out = out + horizontal[yi[:, k]] * yw[:, k:k + 1]
        return out


def resize(plane, shape, interpolation=INTER_LINEAR, linear="float64"):
    """The whole plane at once: cv2.resize(plane.astype(float32), (shape[1], shape[0]), interpolation)."""
    np = _numpy()
    plane = np.asarray(plane, dtype=np.float32)
    if plane.ndim != 2:
        raise HecatePrepError(f"expected a 2D plane, got shape {plane.shape}")
    r = Resize(plane.shape[0], plane.shape[1], int(shape[0]), int(shape[1]), interpolation, linear)
    return r.apply(plane, 0, 0, int(shape[0]))


# ---------------------------------------------------------------- sources

class Source:
    """A (layers, height, width) uint8 surface volume: a zarr group (array `level`), a bare zarr array, or a
    folder of numbered layer TIFFs. `window` (y0, y1, x0, x1) limits every read; rows are window rows."""

    def __init__(self, path, level="0"):
        _local(path)
        self.np = _numpy()
        self.path = Path(path)
        self._cache = {}
        if not self.path.exists():
            raise HecatePrepError(f"{path}: not found")
        if vc3d_io.is_zarr(self.path):
            self._open_zarr(str(level))
        elif self.path.is_dir() and _layer_files(self.path):
            self._open_tiffs()
        else:
            raise HecatePrepError(f"{path}: neither a zarr store nor a folder of numbered layer TIFFs (00.tif, ...)")
        if min(self.shape) < 1:
            raise HecatePrepError(f"{path}: the volume is empty, shape {self.shape}")
        if self.shape[0] > MAX_LAYERS:
            raise HecatePrepError(f"{path}: {self.shape[0]} layers, over the limit of {MAX_LAYERS}; this is a surface "
                                  f"volume's reader")
        self.window = (0, self.shape[1], 0, self.shape[2])

    def parts(self):
        """The folder or files the layers are read from, and every link among them: a level, a layer or a chunk may
        be a link into another store."""
        if self.kind == "tiff":
            return list(self._files)
        out = [self._folder]
        for root, dirs, files in os.walk(self._folder):
            out += [p for p in (os.path.join(root, n) for n in dirs + files) if os.path.islink(p)]
        return out

    def _open_zarr(self, level):
        self.kind = "zarr"
        folder, self.shape = _zarr_array(self.path, level)
        self._folder = folder
        try:
            import zarr
        except ImportError:
            zarr = None
        self._zarr = self._kit_array = None
        try:                                    # zarr and kit's reader raise several types for a malformed store
            if zarr is not None:
                self._zarr = zarr.open(str(folder), mode="r")
                got = tuple(int(n) for n in self._zarr.shape), str(self._zarr.dtype)
            else:
                self._kit_array = vc3d_io.ZArray(folder)
                got = tuple(self._kit_array.shape), {"u8": "uint8"}.get(self._kit_array.kind)
        except Exception as exc:
            raise HecatePrepError(f"cannot open {folder} as zarr: {type(exc).__name__}: {exc}") from exc
        if got != (self.shape, "uint8"):
            raise HecatePrepError(f"{folder}: opened as {got}, but its metadata says {self.shape}")

    def _open_tiffs(self):
        self.kind = "tiff"
        self._files = _layer_files(self.path)
        for a, b in zip(self._files, self._files[1:]):      # a gap would shift every layer after it
            if int(b.stem) != int(a.stem) + 1:
                raise HecatePrepError(f"{self.path}: {a.name} is followed by {b.name}; the layer numbers must be "
                                      f"consecutive, one file each")
        first = self._read_tiff(self._files[0])
        self.shape = (len(self._files),) + tuple(first.shape)

    def _read_tiff(self, f):
        np = self.np
        try:
            try:
                a = _read_tiff_page(np, f)
            except ImportError:                         # no tifffile
                info = vc3d_io.tiff_info(f)
                _check_px(f"{f}", info["height"], info["width"])
                r = vc3d_io.read_tiff(f)
                if r.kind != "u8":
                    raise HecatePrepError(f"{f}: expected uint8 layers, got {r.kind}")
                a = np.frombuffer(bytes(r.data), np.uint8).reshape(r.h, r.w)
        except HecatePrepError:
            raise
        except Exception as exc:  # tifffile and kit's reader raise several types
            raise HecatePrepError(f"cannot read {f}: {exc}") from exc
        if a.ndim != 2 or a.dtype != np.uint8:
            raise HecatePrepError(f"{f}: expected a 2D uint8 layer, got {a.dtype} {a.shape}")
        if hasattr(self, "shape") and a.shape != tuple(self.shape[1:]):
            raise HecatePrepError(f"{f}: layer shape {a.shape} differs from the first layer's {self.shape[1:]}")
        return a

    def set_window(self, crop):
        """crop (y0, x0, h, w), or None for the whole layer."""
        _, H, W = self.shape
        if crop is None:
            self.window = (0, H, 0, W)
            return self.window
        y0, x0, h, w = (int(v) for v in crop)
        if h < 1 or w < 1 or y0 < 0 or x0 < 0 or y0 + h > H or x0 + w > W:
            raise HecatePrepError(f"crop y0 {y0} x0 {x0} h {h} w {w} leaves the {H} x {W} layer")
        self.window = (y0, y0 + h, x0, x0 + w)
        self._cache.clear()
        return self.window

    def read(self, l0, l1, r0, r1):
        """Layers l0..l1-1, window rows r0..r1-1, as a uint8 array (l1 - l0, r1 - r0, window width)."""
        np = self.np
        y0, _, x0, x1 = self.window
        if self.kind == "zarr":
            try:
                if self._zarr is not None:
                    return np.asarray(self._zarr[l0:l1, y0 + r0:y0 + r1, x0:x1], dtype=np.uint8)
                data, shape = self._kit_array.read([(l0, l1), (y0 + r0, y0 + r1), (x0, x1)])
                return np.frombuffer(bytes(data), np.uint8).reshape(shape)
            except Exception as exc:  # a damaged chunk or a missing codec: zarr and kit's reader raise several types
                raise HecatePrepError(f"cannot read {self.path}: {exc}") from exc
        out = []
        for layer in range(l0, l1):          # each needed layer read once, its window kept
            if layer not in self._cache:
                wy0, wy1, wx0, wx1 = self.window
                self._cache[layer] = np.ascontiguousarray(self._read_tiff(self._files[layer])[wy0:wy1, wx0:wx1])
            out.append(self._cache[layer][r0:r1])
        return np.stack(out)

    def valid_mask(self):
        """The valid pixels: above 0 in every layer, over the window."""
        np = self.np
        D = self.shape[0]
        y0, y1, x0, x1 = self.window
        _check_px("the validity mask", y1 - y0, x1 - x0)
        if D * (y1 - y0) * (x1 - x0) > MAX_VOXELS:
            raise HecatePrepError(f"{self.path}: {D} layers of {y1 - y0} x {x1 - x0} px are too many to read; work on "
                                  f"a --crop")
        valid = np.ones((y1 - y0, x1 - x0), bool)
        if self.kind == "tiff":
            for f in self._files:
                valid &= self._read_tiff(f)[y0:y1, x0:x1] > 0
            return valid
        for r0 in range(0, y1 - y0, MASK_BAND_ROWS):
            r1 = min(r0 + MASK_BAND_ROWS, y1 - y0)
            valid[r0:r1] = (self.read(0, D, r0, r1) > 0).all(0)
        return valid


# ---------------------------------------------------------------- output

def _sibling(path, tag):
    """A hidden name beside `path`, on the same disk, so that a rename moves it into place."""
    return path.parent / f".{path.name}.{tag}-{secrets.token_hex(4)}"


class _ZarrV2Writer:
    """A zarr v2 group with one uint8 array "0", written chunk row by chunk row (zlib level 1).

    It is written into a hidden sibling folder and renamed to OUT by `commit`; `abort` removes it. A run that
    fails half way therefore leaves no store whose missing chunks would read as zeros, and an existing OUT
    replaced with --force survives until the new one is complete."""

    def __init__(self, out, shape, chunks, attrs, force=False):
        self.out = Path(out)
        if self.out.exists() or self.out.is_symlink():
            empty = self.out.is_dir() and not any(self.out.iterdir())
            if not empty:
                if not force:
                    raise HecatePrepError(f"{out} exists; pass --force to replace it")
                if not vc3d_io.is_zarr(self.out):
                    raise HecatePrepError(f"{out} exists and is not a zarr store; not replacing it")
                self._only_zarr()
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.root = _sibling(self.out, "partial")
        self.root.mkdir()               # plain mkdir: the store gets the user's usual permissions
        self.shape, self.chunks = tuple(shape), tuple(chunks)
        try:
            self._write_metadata(attrs)
        except BaseException:
            self.abort()
            raise

    def _only_zarr(self):
        """Refuse to remove a folder that holds more than a zarr store. A link is only unlinked: nothing to check."""
        if not self.out.is_symlink() and self.out.is_dir() and any(self.out.iterdir()):
            other = _not_zarr(self.out)
            if other is not None:
                raise HecatePrepError(f"{self.out} holds {other}, which is not part of a zarr store; not replacing it")

    def _write_metadata(self, attrs):
        (self.root / "0").mkdir()
        (self.root / ".zgroup").write_text(json.dumps({"zarr_format": 2}, indent=4))
        (self.root / ".zattrs").write_text(json.dumps(attrs, indent=4, sort_keys=True))
        meta = {"chunks": list(self.chunks), "compressor": {"id": "zlib", "level": 1}, "dimension_separator": ".",
                "dtype": "|u1", "fill_value": 0, "filters": None, "order": "C", "shape": list(self.shape),
                "zarr_format": 2}
        (self.root / "0" / ".zarray").write_text(json.dumps(meta, indent=4, sort_keys=True))

    def write_rows(self, np, r0, band):
        """band: (nz, rows, width) uint8 starting at output row r0, a multiple of the chunk height."""
        cz, ch, cw = self.chunks
        if r0 % ch:
            raise HecatePrepError(f"row {r0} is not on a chunk boundary")
        for cr in range(0, band.shape[1], ch):
            for c0 in range(0, band.shape[2], cw):
                part = band[:, cr:cr + ch, c0:c0 + cw]
                block = np.zeros((cz, ch, cw), np.uint8)
                block[:part.shape[0], :part.shape[1], :part.shape[2]] = part
                key = f"0.{(r0 + cr) // ch}.{c0 // cw}"
                (self.root / "0" / key).write_bytes(zlib.compress(block.tobytes(), 1))

    def commit(self):
        self._only_zarr()                                   # again: something may have been added meanwhile
        old = None
        if self.out.exists() or self.out.is_symlink():      # an empty folder or a zarr store, checked in __init__
            old = _sibling(self.out, "old")
            self.out.rename(old)
        try:
            self.root.rename(self.out)
        except BaseException:
            if old is not None:
                old.rename(self.out)
            raise
        if old is not None:
            if old.is_symlink():
                old.unlink()                                # the link goes, what it pointed at stays
            else:
                shutil.rmtree(old, ignore_errors=True)

    def abort(self):
        shutil.rmtree(self.root, ignore_errors=True)


def _png16_bytes(np, a):
    """16-bit gray PNG of a uint16 array (filter type 0)."""
    h, w = a.shape
    rows = np.ascontiguousarray(a.astype(">u2")).view(np.uint8).reshape(h, 2 * w)
    raw = np.concatenate([np.zeros((h, 1), np.uint8), rows], axis=1).tobytes()

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)
    return PNG_SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def _check_map_path(path):
    """Refuse an output name before the work is done, not after."""
    _local(path)
    path = Path(path)
    if path.suffix.lower() not in (".tif", ".tiff", ".png"):
        raise HecatePrepError(f"{path}: write .tif, .tiff or .png")
    if path.is_dir():
        raise HecatePrepError(f"{path} is a folder; give a file name")


def _write_map(np, path, a):
    """Write the map beside OUT and rename it, so that a run that fails keeps an older OUT whole."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = _sibling(path, "partial")
    try:
        if path.suffix.lower() == ".png":
            part.write_bytes(_png16_bytes(np, a))
        else:
            try:
                import tifffile
            except ImportError:
                tifffile = None
            if tifffile is not None:
                tifffile.imwrite(str(part), a, compression="zlib")
            else:
                h, w = a.shape
                data = array.array("H", np.ascontiguousarray(a, dtype="=u2").tobytes())
                vc3d_io.write_tiff(part, vc3d_io.Raster(h, w, "u16", data))
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


# ---------------------------------------------------------------- prep

def prep(src, out, native_um, native_um_z=None, target_um=TARGET_UM, z_center=None, nz=NZ, crop=None,
         level="0", depth=None, order=None, layers=None, force=False, linear="float64"):
    """Write OUT, a zarr v2 group whose array "0" is the (nz, h', w') uint8 Hecate input. Returns a summary."""
    np = _numpy()
    _size_um("--native-um", native_um)
    _size_um("--target-um", target_um)
    if native_um_z is not None:
        _size_um("--native-um-z", native_um_z)
    if not 1 <= nz <= MAX_PLANES:
        raise HecatePrepError(f"--nz must be from 1 to {MAX_PLANES}, not {nz}")
    if not SCALE_RANGE[0] <= native_um / target_um <= SCALE_RANGE[1]:
        raise HecatePrepError(f"--native-um {native_um:g} and --target-um {target_um:g} are more than "
                              f"{SCALE_RANGE[1]} times apart")
    _local(out)
    source = Source(src, level)
    _refuse_overlap(out, src, *source.parts())
    D = source.shape[0]
    conv = None
    if depth is not None or order is not None:
        if z_center is not None:
            raise HecatePrepError("give --z-center or --depth with --order, not both")
        if depth is None or order is None:
            raise HecatePrepError("--depth and --order go together")
        _check_layers(layers, D, src)
        conv = convention(depth, order, D)
        z_center = conv["z_center"]
    elif layers is not None:
        raise HecatePrepError("--layers only goes with --depth and --order")
    if z_center is None:
        raise HecatePrepError("give --z-center, or --depth with --order")
    if not math.isfinite(z_center):
        raise HecatePrepError(f"--z-center must be a finite number, not {z_center}")
    y0, y1, x0, x1 = source.set_window(crop)
    H, W = y1 - y0, x1 - x0

    nz_um = float(native_um_z) if native_um_z is not None else float(native_um)
    step = target_um / nz_um                                   # native layers per target plane
    first, last = (float(z_center) + (i - (nz - 1) / 2.) * step for i in (0, nz - 1))
    if not (first >= 0 and last <= D - 1):
        where = "" if conv is None else (f" (depth {float(depth):g} on this {D}-layer {order} render centers it on "
                                         f"layer {z_center:.2f}; {nz} planes span {(nz - 1) * step:.2f} layers)")
        raise HecatePrepError(f"z window {first:.2f}..{last:.2f} lies outside 0..{D - 1}{where}")
    pos = float(z_center) + (np.arange(nz) - (nz - 1) / 2.) * step
    lo = np.floor(pos).astype(int)
    frac = (pos - lo).astype(np.float32)
    hi = np.minimum(lo + 1, D - 1)
    keep = (1 - frac)                                          # float32, as in the ported script
    s = native_um / target_um                                  # < 1: shrink
    nh, nw = max(1, int(round(H * s))), max(1, int(round(W * s)))
    _check_px("each output plane", nh, nw)
    interp = INTER_AREA if s < SHRINK_BELOW else INTER_LINEAR
    rs = Resize(H, W, nh, nw, interp, linear)

    attrs = {
        "hecate_prep": dict(src=str(src), native_um=float(native_um), native_um_z=nz_um, target_um=float(target_um),
                            z_center=float(z_center), nz=int(nz), z_positions=[float(p) for p in pos],
                            crop=None if crop is None else [int(v) for v in crop], xy_scale=s, interp=int(interp),
                            shape=[int(nz), nh, nw]),
        "kit_hecateprep": dict(tool="kit hecateprep prep", port_of=SOURCE,
                               commit=SOURCE_COMMIT, source_kind=source.kind, level=str(level),
                               source_shape=list(source.shape), resize=rs.mode, linear=linear, convention=conv),
    }
    writer = _ZarrV2Writer(out, (nz, nh, nw), (nz, CHUNK, CHUNK), attrs, force)
    l0, l1 = int(lo.min()), int(hi.max()) + 1
    try:
        for o0 in range(0, nh, CHUNK):
            o1 = min(o0 + CHUNK, nh)
            i0, i1 = rs.rows_for(o0, o1)
            block = source.read(l0, l1, i0, i1)
            band = np.empty((nz, o1 - o0, nw), np.uint8)
            for i in range(nz):
                plane = (block[lo[i] - l0].astype(np.float32) * keep[i] +
                         block[hi[i] - l0].astype(np.float32) * frac[i])
                band[i] = np.clip(rs.apply(plane, i0, o0, o1), 0, 255).astype(np.uint8)
            writer.write_rows(np, o0, band)
        writer.commit()
    except BaseException:
        writer.abort()
        raise
    return {"out": str(out), "shape": [int(nz), nh, nw], "source": str(src), "source_shape": list(source.shape),
            "source_kind": source.kind, "crop": attrs["hecate_prep"]["crop"], "native_um": float(native_um),
            "native_um_z": nz_um, "target_um": float(target_um), "xy_scale": s, "interp": int(interp),
            "resize": rs.mode, "linear": linear, "z_step_layers": step, "z_center": float(z_center),
            "z_positions": [float(p) for p in pos], "layers_read": [l0, l1 - 1],
            "convention": conv if conv is not None else convention()}


def format_prep(r):
    lines = [f"written {r['out']} {tuple(r['shape'])} xy {r['native_um']:.4f} um -> scale {r['xy_scale']:.6f} "
             f"({'INTER_AREA' if r['interp'] == INTER_AREA else 'INTER_LINEAR'} semantics, path {r['resize']}) "
             f"z {r['native_um_z']:.4f} um -> step {r['z_step_layers']:.6f} layers "
             f"(= {r['z_step_layers'] * r['native_um_z']:.4f} um) "
             f"z {min(r['z_positions']):.2f}..{max(r['z_positions']):.2f} (center {r['z_center']:.2f})"]
    conv = r["convention"]
    if "order" in conv:
        lines.append(f"order {conv['order']}: the reading side is {conv['reading_side']}, "
                     f"the blind side {conv['blind_side']}")
    lines.append(conv["note"])
    return "\n".join(lines)


# ---------------------------------------------------------------- back

def _drop_unit_axes(a):
    """A page or sample axis of length 1 dropped; an image 1 px high or wide stays 2D (squeeze would not keep it)."""
    while a.ndim > 2 and a.shape[0] == 1:
        a = a[0]
    if a.ndim == 3 and a.shape[-1] == 1:
        a = a[..., 0]
    return a


def _unfilter(np, rows, bpp):
    """Undo PNG's row filters. rows: (h, 1 + stride) uint8, the filter type first. Rows filtered None, Sub (what
    hecate.py writes) or Up are done by numpy; Average and Paeth byte by byte in Python."""
    h, stride = rows.shape[0], rows.shape[1] - 1
    out = np.empty((h, stride), np.uint8)
    prev = np.zeros(stride, np.uint8)
    for r in range(h):
        kind, line = int(rows[r, 0]), rows[r, 1:]
        if kind == 0:
            out[r] = line
        elif kind == 1:
            out[r] = np.cumsum(line.reshape(-1, bpp), axis=0, dtype=np.uint8).reshape(-1)
        elif kind == 2:
            out[r] = line + prev
        elif kind in (3, 4):
            cur, up = bytearray(line.tobytes()), prev.tobytes()
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = up[i]
                if kind == 3:
                    guess = (a + b) // 2
                else:
                    c = up[i - bpp] if i >= bpp else 0
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    guess = a if pa <= pb and pa <= pc else b if pb <= pc else c
                cur[i] = (cur[i] + guess) & 255
            out[r] = np.frombuffer(bytes(cur), np.uint8)
        else:
            raise HecatePrepError(f"PNG row {r} has the unknown filter type {kind}")
        prev = out[r]
    return out


def _png_gray(np, blob):
    """The gray values of an 8 or 16-bit, non-interlaced PNG as a 2D uint8 or uint16 array. A color image passes
    only when its channels agree, and an alpha channel only when it is opaque everywhere."""
    pos, header, idat, ended = len(PNG_SIGNATURE), None, [], False
    while not ended:
        if pos + 12 > len(blob):
            raise HecatePrepError("the PNG is cut short")
        n, tag = struct.unpack(">I4s", blob[pos:pos + 8])
        if pos + 12 + n > len(blob):
            raise HecatePrepError("the PNG is cut short")
        body = blob[pos + 8:pos + 8 + n]
        if zlib.crc32(tag + body) != struct.unpack(">I", blob[pos + 8 + n:pos + 12 + n])[0]:
            raise HecatePrepError("the PNG is damaged: a chunk's checksum does not match")
        if header is None:
            if tag != b"IHDR" or n != 13:
                raise HecatePrepError("the PNG does not start with its header")
            header = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat.append(body)
        ended = tag == b"IEND"
        pos += 12 + n
    w, h, depth, color, _, _, interlace = header
    if w < 1 or h < 1 or depth not in (8, 16) or color not in PNG_CHANNELS or interlace:
        raise HecatePrepError(f"cannot use a {w} x {h} PNG of bit depth {depth}, color type {color}, interlace "
                              f"{interlace}; save it as 8 or 16-bit gray without interlacing")
    _check_px("the PNG", h, w)
    channels, size = PNG_CHANNELS[color], depth // 8
    stride = w * channels * size
    want = h * (stride + 1)
    unpack = zlib.decompressobj()
    try:                                                    # never unpack more than the header promises
        raw = unpack.decompress(b"".join(idat), want)
        extra = unpack.decompress(unpack.unconsumed_tail, 1) if len(raw) == want else b""
    except zlib.error as exc:
        raise HecatePrepError(f"the PNG's pixel data is damaged: {exc}") from exc
    if len(raw) != want or extra:
        raise HecatePrepError(f"the PNG's pixel data does not fill its {w} x {h} px")
    out = _unfilter(np, np.frombuffer(raw, np.uint8).reshape(h, stride + 1), channels * size)
    a = out.reshape(h, w, channels) if size == 1 else out.reshape(-1).view(">u2").reshape(h, w, channels)
    if color in (4, 6) and (a[..., -1] != (1 << depth) - 1).any():
        raise HecatePrepError("the PNG has transparent pixels; save it as plain gray")
    if color in (2, 6) and ((a[..., 0] != a[..., 1]).any() or (a[..., 0] != a[..., 2]).any()):
        raise HecatePrepError("the PNG is a color picture, its channels differ; a map or mask is gray")
    return a[..., 0].astype(np.uint8 if size == 1 else np.uint16)


def _load_2d(np, path, what="map"):
    """A map or mask image, PNG or TIFF, as a 2D array."""
    _local(path)
    try:
        with open(path, "rb") as fh:
            is_png = fh.read(8) == PNG_SIGNATURE
    except OSError as exc:
        raise HecatePrepError(f"cannot read {path}: {exc}") from exc
    if is_png:
        try:
            return _png_gray(np, Path(path).read_bytes())
        except HecatePrepError as exc:
            raise HecatePrepError(f"{path}: {exc}") from exc
    try:
        a = _read_tiff_page(np, path)
    except ImportError as exc:
        raise missing("tifffile") from exc
    except HecatePrepError:
        raise
    except Exception as exc:  # tifffile raises several types
        raise HecatePrepError(f"cannot read {path}: {exc}") from exc
    if a.ndim != 2 or min(a.shape) < 1:
        raise HecatePrepError(f"{path}: expected a 2D {what}, got shape {a.shape}")
    _check_px(f"{path}", *a.shape)
    return a


def _decode_hecate(np, a, path):
    if a.dtype == np.uint8:
        return a.astype(np.float32) / 255.
    if a.dtype == np.uint16:
        return a.astype(np.float32) / 65535.
    if a.dtype.kind == "f":
        if not np.isfinite(a).all():
            raise HecatePrepError(f"{path}: the float map holds NaN or infinite values; Hecate writes none")
        if a.min() < -FLOAT_SLACK or a.max() > 1 + FLOAT_SLACK:
            raise HecatePrepError(f"{path}: the float map runs from {a.min():g} to {a.max():g}; probabilities run "
                                  f"from 0 to 1")
        return a.astype(np.float32)
    raise HecatePrepError(f"{path}: a Hecate map is uint8, uint16 or float, not {a.dtype}")


def _check_grid(map_shape, shape, map_path):
    """The map's grid must be one scale s of the render grid, max(1, round(n * s)) per axis as prep makes it,
    give or take a pixel. A map of a crop set on the whole surface (a forgotten --crop) usually fails this."""
    (h, w), (H, W) = map_shape, shape
    lo = max(0.0 if h == 1 else (h - 1) / H, 0.0 if w == 1 else (w - 1) / W)
    hi = min((h + 1) / H, (w + 1) / W)
    if hi < SCALE_RANGE[0] or lo > SCALE_RANGE[1]:
        raise HecatePrepError(f"{map_path}: the {h} x {w} map and the {H} x {W} render grid are more than "
                              f"{SCALE_RANGE[1]} times apart")
    if lo > hi:
        raise HecatePrepError(f"{map_path}: the {h} x {w} map is not one scale of the {H} x {W} render grid "
                              f"(scales {h / H:.4f} and {w / W:.4f}); a map of a crop needs the crop "
                              f"(--valid-from with --crop, or a mask and --shape of the crop)")


def back(map_path, out, shape=None, valid_from=None, mask=None, all_valid=False, crop=None, level="0",
         depth=None, order=None, layers=None, linear="float64"):
    """Resize a Hecate map to the render grid (cv2.INTER_LINEAR semantics) and write uint16
    1 + round(p * 65534) inside the validity mask, 0 outside."""
    np = _numpy()
    if sum(bool(x) for x in (valid_from, mask, all_valid)) != 1:
        raise HecatePrepError("give exactly one of --valid-from SURFACE, --mask FILE or --all-valid")
    if crop is not None and not valid_from:
        raise HecatePrepError("--crop goes with --valid-from (the surface window the map covers)")
    _check_map_path(out)
    _refuse_overlap(out, map_path, valid_from, mask)
    if shape is not None:
        shape = (int(shape[0]), int(shape[1]))
        if min(shape) < 1:
            raise HecatePrepError(f"--shape {shape[0]} {shape[1]}: the render grid needs at least one pixel")
        _check_px("the render grid", *shape)
    p = _decode_hecate(np, _load_2d(np, map_path), map_path)
    valid, surface_layers = None, None
    if valid_from:
        source = Source(valid_from, level)
        _refuse_overlap(out, *source.parts())
        source.set_window(crop)
        surface_layers = source.shape[0]
        _check_layers(layers, surface_layers, valid_from)
        valid = source.valid_mask()
    elif mask:
        valid = _load_2d(np, mask, "mask") > 0
    if shape is not None:
        if valid is not None and valid.shape != shape:
            raise HecatePrepError(f"--shape {shape} differs from the validity mask's {valid.shape}")
    elif valid is not None:
        shape = valid.shape
    else:
        raise HecatePrepError("--all-valid needs --shape H W (the render grid)")
    H, W = shape
    _check_grid(p.shape, shape, map_path)
    if (depth is not None or order is not None) and layers is None:
        layers = surface_layers
    if depth is not None and layers is None:
        raise HecatePrepError("--depth needs --layers N (or --valid-from, whose layer count is used)")
    conv = convention(depth, order, layers) if (depth is not None or order is not None) else convention()

    rs = Resize(p.shape[0], p.shape[1], H, W, INTER_LINEAR, linear)
    result = np.zeros((H, W), np.uint16)
    zero_valid = 0
    for o0 in range(0, H, BACK_BAND_ROWS):
        o1 = min(o0 + BACK_BAND_ROWS, H)
        i0, i1 = rs.rows_for(o0, o1)
        band = np.clip(rs.apply(p[i0:i1], i0, o0, o1), 0, 1)
        scaled = (1 + np.rint(band.astype(np.float64) * 65534)).astype(np.uint16)
        v = np.ones(band.shape, bool) if valid is None else valid[o0:o1]
        result[o0:o1] = np.where(v, scaled, 0)
        zero_valid += int((v & (band == 0)).sum())
    _write_map(np, out, result)
    n_valid = H * W if valid is None else int(valid.sum())
    return {"out": str(out), "map": str(map_path), "map_shape": [int(p.shape[0]), int(p.shape[1])],
            "shape": [H, W], "resize": rs.mode, "linear": linear, "valid_from": str(valid_from) if valid_from else None,
            "mask": str(mask) if mask else None, "all_valid": bool(all_valid), "crop": crop,
            "valid_px": n_valid, "px": H * W, "valid_px_p0": zero_valid,
            "encoding": "uint16: 1 + round(p * 65534) on valid pixels, 0 elsewhere", "convention": conv}


def format_back(r):
    lines = [f"{r['out']}: {r['shape'][0]} x {r['shape'][1]} uint16 from the {r['map_shape'][0]} x "
             f"{r['map_shape'][1]} map (bilinear, cv2.INTER_LINEAR semantics, path {r['resize']}); "
             f"{r['valid_px']} of {r['px']} px valid, {r['valid_px_p0']} of them p = 0 (kept as 1); "
             f"{r['encoding']}"]
    conv = r["convention"]
    if "z_center" in conv:
        lines.append(f"depth {conv['depth']:g} on a {conv['layers']}-layer {conv['order']} render: "
                     f"z_center {conv['z_center']:.2f}")
    if "order" in conv:
        lines.append(f"order {conv['order']}: the reading side is {conv['reading_side']}, "
                     f"the blind side {conv['blind_side']}")
    lines.append(conv["note"])
    return "\n".join(lines)


# ---------------------------------------------------------------- command line

def _depth_args(p, layers_help):
    p.add_argument("--depth", type=float, default=None,
                   help="depth d in layers from the render's center (+ away from the scroll axis); needs --order")
    p.add_argument("--order", choices=ORDERS, default=None,
                   help="noflip: " + ORDER_HELP["noflip"] + "; team: " + ORDER_HELP["team"])
    p.add_argument("--layers", type=int, default=None, help=layers_help)
    p.add_argument("--linear", choices=LINEAR_MODES, default="float64",
                   help="INTER_LINEAR arithmetic: float64 (default) or opencv (the float32 steps of OpenCV's own "
                        "source code)")


def build_parser(p):
    p.description = ("Resample a surface volume to isotropic 9.6 um for Hecate (prep, a port of Erwin "
                     "Nieuwlaar's hecate_prep.py), and a Hecate map back to the render grid (back).")
    sub = p.add_subparsers(dest="action", required=True)
    q = sub.add_parser("prep", help="surface volume -> (nz, h', w') uint8 zarr isotropic at --target-um",
                       description=NOTE)
    q.add_argument("src", help="surface volume: zarr group (array --level), bare zarr array, or folder of 00.tif, ...")
    q.add_argument("out", help="output zarr v2 group (array \"0\")")
    q.add_argument("--native-um", type=float, required=True, help="in-plane (x, y) pixel size of the render in um")
    q.add_argument("--native-um-z", type=float, default=None,
                   help="spacing of the layers in um (default --native-um); set it for an anisotropic stack")
    q.add_argument("--target-um", type=float, default=TARGET_UM, help="output voxel size in um (default 9.6)")
    q.add_argument("--z-center", type=float, default=None, help="window center in native layer units")
    _depth_args(q, "layer count of the render, for --depth; must equal the source's (the default)")
    q.add_argument("--nz", type=int, default=NZ, help="planes (default 16: hecate.py's window, forward = reverse)")
    q.add_argument("--crop", type=int, nargs=4, metavar=("Y0", "X0", "H", "W"), default=None,
                   help="window in native pixels")
    q.add_argument("--level", default="0", help="array of a zarr group (default 0)")
    q.add_argument("--force", action="store_true", help="replace an existing output zarr store")
    q.add_argument("--json", action="store_true", help="print the summary as JSON")
    b = sub.add_parser("back", help="Hecate map (9.6 um grid) -> uint16 map on the render grid for kit auc",
                       description=NOTE)
    b.add_argument("map", help="Hecate output map: 8 or 16-bit gray PNG, or TIFF")
    b.add_argument("out", help="output map, .tif/.tiff or .png (uint16)")
    b.add_argument("--shape", type=int, nargs=2, metavar=("H", "W"), default=None,
                   help="render grid (default: the validity mask's)")
    g = b.add_mutually_exclusive_group(required=True)
    g.add_argument("--valid-from", metavar="SURFACE", default=None,
                   help="surface volume; valid where above 0 in every layer")
    g.add_argument("--mask", metavar="FILE", default=None, help="mask image on the render grid, valid where above 0")
    g.add_argument("--all-valid", action="store_true", help="every pixel valid (needs --shape)")
    b.add_argument("--crop", type=int, nargs=4, metavar=("Y0", "X0", "H", "W"), default=None,
                   help="the surface window the map covers (the crop given to prep)")
    b.add_argument("--level", default="0", help="array of a zarr group (default 0)")
    _depth_args(b, "layer count of the render (default: --valid-from's, which it must then equal)")
    b.add_argument("--json", action="store_true", help="print the summary as JSON")
    return p


def cmd_hecateprep(args):
    try:
        if args.action == "prep":
            result = prep(args.src, args.out, args.native_um, args.native_um_z, args.target_um, args.z_center,
                          args.nz, args.crop, args.level, args.depth, args.order, args.layers, args.force,
                          args.linear)
            text = format_prep(result)
        else:
            result = back(args.map, args.out, args.shape, args.valid_from, args.mask, args.all_valid, args.crop,
                          args.level, args.depth, args.order, args.layers, args.linear)
            text = format_back(result)
    except MemoryError as exc:
        print(f"error: not enough memory; work on a --crop ({exc})", file=sys.stderr)
        return 2
    except (VerifyError, OSError, ValueError, ArithmeticError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else text)
    return 0
