"""villa code that villa #2440 removed, kept here so a script that needs it also runs on a villa past it.

villa #2440 (ScrollPrize/villa, merged 4 Nov 2026 as baf5e60) deletes `vesuvius.image_proc` and `vesuvius.tifxyz`
and drops zarr, numcodecs and tifffile from vesuvius's dependencies. A script that calls the removed code can import
villa's own first and fall back to this module:

    try:
        from vesuvius.image_proc.intensity.normalization import normalize_robust
    except ImportError:  # villa past baf5e60 (#2440)
        from kit.villacompat import normalize_robust

What is here, copied from villa and cut to the parts named:

- `normalize_robust`: vesuvius.image_proc.intensity.normalization.normalize_robust, statement for statement. That file is
  the same blob (3ad31df4fc) at villa e0bbb8b40, e2254ebe0 and f7756c7, the commit before #2440.
- `Tifxyz`, `read_tifxyz`, `write_tifxyz`: part of vesuvius.tifxyz (villa e2254ebe0): the x, y, z and mask TIFFs and
  meta.json, normals at the stored and the full resolution, and Catmull-Rom sampling at the full resolution. villa runs
  that kernel in numba with fastmath; here it is numpy, in the same order of operations, so a value can differ in the
  last float32 bit. Label discovery, extra channels, mmap caches, orientation helpers and the other interpolators are
  left out. Two things differ on purpose. read_tifxyz refuses a TIFF whose data runs past the end of the file, which
  villa's may read as wrong points. write_tifxyz with overwrite=True replaces only an empty folder or a complete
  surface with no other file beside it, where villa's deletes whatever the folder holds.

Only numpy and tifffile, imported when used; no villa import. villa's replacement, `vc_reader.tifxyz`, is a
C++ package that was not on PyPI in November 2026, so this module does not use it.

The code copied from villa is under its license:

MIT License

Copyright (c) 2024 Vesuvius Challenge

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
from __future__ import annotations

import json
import math
import os
import shutil
import uuid as _uuid
from pathlib import Path

DEFAULT_TARGET_DTYPE = "float32"
EPS = 1e-8
INVALID = -1.0


def _np():
    import numpy as np
    return np


# --------------------------------------------------------------------------- vesuvius.image_proc.intensity

def _prepare_image(image, target_dtype):
    np = _np()
    arr = np.asarray(image)
    if target_dtype is not None:
        return arr.astype(target_dtype, copy=True)
    return arr.copy()


def _prepare_mask(mask, image_shape):
    np = _np()
    mask_arr = np.asarray(mask)
    if mask_arr.ndim > len(image_shape):
        raise ValueError(f"Mask with shape {mask_arr.shape} has higher dimensionality than image shape {image_shape}")
    if mask_arr.ndim < len(image_shape):
        mask_arr = mask_arr.reshape((1,) * (len(image_shape) - mask_arr.ndim) + mask_arr.shape)
    try:
        broadcast = np.broadcast_to(mask_arr, image_shape, subok=True)
    except ValueError as exc:
        raise ValueError(f"Mask with shape {mask_arr.shape} cannot broadcast to image shape {image_shape}") from exc
    return broadcast.astype(bool, copy=False)


def _select_valid_region(image, mask, use_mask):
    np = _np()
    if use_mask and mask is not None:
        mask_bool = _prepare_mask(mask, image.shape)
        if np.any(mask_bool):
            return image[mask_bool], mask_bool
    return image.reshape(-1), None


def normalize_robust(image, *, mask=None, use_mask=False, percentile_lower=1.0, percentile_upper=99.0,
                     clip_values=True, target_dtype=DEFAULT_TARGET_DTYPE):
    """villa's robust normalization: clip to the 1st and 99th percentiles, subtract the median, divide by 1.4826
    times the median absolute deviation (falling back to the std or half the percentile span when that is ~0)."""
    np = _np()
    arr = _prepare_image(image, target_dtype)
    valid, mask_bool = _select_valid_region(arr, mask, use_mask)
    if valid.size == 0:
        return arr
    std_preclip = float(np.std(valid))
    min_preclip = float(np.min(valid))
    max_preclip = float(np.max(valid))
    lower_val = upper_val = None
    if clip_values and valid.size > 0:
        lower_val = float(np.percentile(valid, percentile_lower))
        upper_val = float(np.percentile(valid, percentile_upper))
        np.clip(arr, lower_val, upper_val, out=arr)
        valid, mask_bool = _select_valid_region(arr, mask, use_mask)
        if valid.size == 0:
            return arr
    median = float(np.median(valid))
    mad = float(np.median(np.abs(valid - median)))
    scaled_mad = 1.4826 * mad
    if not np.isfinite(scaled_mad) or scaled_mad < 1e-6:
        if lower_val is not None and upper_val is not None:
            percentile_span = upper_val - lower_val
        else:
            percentile_span = max_preclip - min_preclip
        fallback_values = []
        if np.isfinite(std_preclip):
            fallback_values.append(abs(std_preclip))
        if percentile_span is not None and np.isfinite(percentile_span):
            fallback_values.append(abs(percentile_span) / 2.0)
        scaled_mad = next((c for c in fallback_values if c >= 1e-6), None)
        if scaled_mad is None or not np.isfinite(scaled_mad):
            scaled_mad = 1.0
    if mask_bool is not None:
        arr_masked = arr[mask_bool]
        arr_masked -= median
        arr_masked /= scaled_mad
        arr[mask_bool] = arr_masked
    else:
        arr -= median
        arr /= scaled_mad
    np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
    return arr


# --------------------------------------------------------------------------- vesuvius.tifxyz

def full_resolution_extent(stored, scale):
    """Stored grid extent to the full-resolution canvas extent, as vc_render_tifxyz sizes it (villa
    vesuvius.tifxyz_canvas): float32 scale, reciprocal in double, rounded half away from zero, at least 1."""
    np = _np()
    stored = int(stored)
    scale32 = float(np.float32(scale))
    if not math.isfinite(scale32) or scale32 <= 0.0:
        return max(1, stored)
    return max(1, int(math.floor(float(stored) * (1.0 / scale32) + 0.5)))


def _cr_weights(t):
    t2, t3 = t * t, t * t * t
    return (-0.5 * t3 + t2 - 0.5 * t, 1.5 * t3 - 2.5 * t2 + 1.0, -1.5 * t3 + 2.0 * t2 + 0.5 * t, 0.5 * t3 - 0.5 * t2)


def catmull_rom(data, query_y, query_x, mask, invalid_value=INVALID, block=1 << 18):
    """villa's _interpolate_catmull_rom: data sampled at stored-grid positions (query_y, query_x), invalid_value
    where the point is off the grid or any of the 16 cells of its 4 x 4 kernel (edge-clamped) is invalid."""
    np = _np()
    h, w = data.shape
    shape = np.shape(query_y)
    qy = np.asarray(query_y).ravel().astype(np.float64)
    qx = np.asarray(query_x).ravel().astype(np.float64)
    out = np.full(qy.size, invalid_value, np.float64)
    off = np.arange(-1, 3)
    for s in range(0, qy.size, block):
        y, x = qy[s:s + block], qx[s:s + block]
        inside = np.nonzero((y >= 0) & (y < h) & (x >= 0) & (x < w))[0]
        y, x = y[inside], x[inside]
        iy, ix = y.astype(np.int64), x.astype(np.int64)
        rows = np.clip(iy[:, None] + off, 0, h - 1)[:, :, None]
        cols = np.clip(ix[:, None] + off, 0, w - 1)[:, None, :]
        ok = np.asarray(mask)[rows, cols].all((1, 2))
        vals = data[rows, cols]
        wy, wx = _cr_weights(y - iy), _cr_weights(x - ix)
        val = np.zeros(y.size, np.float64)
        for j in range(4):
            for i in range(4):
                val += wy[j] * wx[i] * vals[:, j, i]
        out[s + inside[ok]] = val[ok]
    return out.astype(np.float32).reshape(shape)


def _normals(x, y, z, valid):
    """villa's central-difference normals: ty x tx per interior point, NaN where it or a 4-neighbor is invalid."""
    np = _np()
    h, w = x.shape
    nx = np.full((h, w), np.nan, dtype=np.float32)
    ny = np.full((h, w), np.nan, dtype=np.float32)
    nz = np.full((h, w), np.nan, dtype=np.float32)
    if h < 3 or w < 3:
        return nx, ny, nz
    interior_valid = (valid[1:-1, 1:-1] & valid[1:-1, :-2] & valid[1:-1, 2:] & valid[:-2, 1:-1] & valid[2:, 1:-1])
    tx_x = x[1:-1, 2:] - x[1:-1, :-2]
    tx_y = y[1:-1, 2:] - y[1:-1, :-2]
    tx_z = z[1:-1, 2:] - z[1:-1, :-2]
    ty_x = x[2:, 1:-1] - x[:-2, 1:-1]
    ty_y = y[2:, 1:-1] - y[:-2, 1:-1]
    ty_z = z[2:, 1:-1] - z[:-2, 1:-1]
    n_x = ty_y * tx_z - ty_z * tx_y
    n_y = ty_z * tx_x - ty_x * tx_z
    n_z = ty_x * tx_y - ty_y * tx_x
    norm = np.sqrt(n_x ** 2 + n_y ** 2 + n_z ** 2)
    norm = np.where(norm > 1e-10, norm, np.nan)
    n_x, n_y, n_z = n_x / norm, n_y / norm, n_z / norm
    nx[1:-1, 1:-1] = np.where(interior_valid, n_x, np.nan).astype(np.float32)
    ny[1:-1, 1:-1] = np.where(interior_valid, n_y, np.nan).astype(np.float32)
    nz[1:-1, 1:-1] = np.where(interior_valid, n_z, np.nan).astype(np.float32)
    return nx, ny, nz


def _key_to_slice(key, size):
    if isinstance(key, int):
        if key < 0:
            key = size + key
        return slice(key, key + 1, 1)
    if isinstance(key, slice):
        return slice(*key.indices(size))
    raise TypeError(f"Invalid index type: {type(key)}")


class Tifxyz:
    """A tifxyz surface: x, y, z grids at the stored resolution (-1 where a vertex is missing), its scale (rows,
    columns: stored cells per full-resolution pixel) and uuid. A subset of villa's vesuvius.tifxyz.Tifxyz, with
    the same field names."""

    def __init__(self, _x, _y, _z, uuid="", _scale=(1.0, 1.0), bbox=None, area=None, extra=None, _mask=None,
                 path=None):
        np = _np()
        if _x.shape != _y.shape or _x.shape != _z.shape:
            raise ValueError(f"Coordinate array shapes must match: x={_x.shape}, y={_y.shape}, z={_z.shape}")
        self._x = _x if _x.dtype == np.float32 else _x.astype(np.float32)
        self._y = _y if _y.dtype == np.float32 else _y.astype(np.float32)
        self._z = _z if _z.dtype == np.float32 else _z.astype(np.float32)
        self.path = Path(path) if path is not None else None
        self.uuid = uuid or (self.path.name if self.path else "")
        self._scale = tuple(_scale)
        self.bbox, self.area, self.extra, self._mask = bbox, area, dict(extra or {}), _mask
        self.resolution = "stored"
        self._normals_cache = None

    @property
    def _valid_mask(self):
        np = _np()
        if self._mask is not None:
            return self._mask
        return (self._z > 0) & np.isfinite(self._z)

    @property
    def full_resolution_shape(self):
        h, w = self._x.shape
        sy, sx = self._scale
        if sy == 0 or sx == 0:
            return (h, w)
        return (full_resolution_extent(h, sy), full_resolution_extent(w, sx))

    @property
    def shape(self):
        return tuple(self._x.shape) if self.resolution == "stored" else self.full_resolution_shape

    def use_stored_resolution(self):
        self.resolution = "stored"
        return self

    def use_full_resolution(self):
        self.resolution = "full"
        return self

    def __getitem__(self, key):
        """(x, y, z, valid) at KEY: the stored grid as is, or Catmull-Rom samples at the full resolution."""
        np = _np()
        if self.resolution == "stored":
            return self._x[key], self._y[key], self._z[key], self._valid_mask[key]
        row_key, col_key = key if isinstance(key, tuple) else (key, slice(None))
        h, w = self.shape
        rs, cs = _key_to_slice(row_key, h), _key_to_slice(col_key, w)
        col_grid, row_grid = np.meshgrid(np.arange(cs.start, cs.stop, cs.step or 1),
                                         np.arange(rs.start, rs.stop, rs.step or 1))
        gy = row_grid.astype(np.float32) * self._scale[0]
        gx = col_grid.astype(np.float32) * self._scale[1]
        gy, gx = np.asarray(gy, dtype=np.float32), np.asarray(gx, dtype=np.float32)
        mask = self._valid_mask
        xi = catmull_rom(self._x, gy, gx, mask)
        yi = catmull_rom(self._y, gy, gx, mask)
        zi = catmull_rom(self._z, gy, gx, mask)
        return xi, yi, zi, zi != INVALID

    def compute_normals(self):
        """(nx, ny, nz) over the whole stored grid; NaN at invalid and border points."""
        if self._normals_cache is None:
            self._normals_cache = _normals(self._x, self._y, self._z, self._valid_mask)
        return self._normals_cache

    def get_normals(self, row_start, row_end, col_start, col_end):
        """Normals of a tile at the current resolution (full: from the Catmull-Rom samples, one pixel of margin)."""
        if self.resolution == "stored":
            nx, ny, nz = self.compute_normals()
            return (nx[row_start:row_end, col_start:col_end], ny[row_start:row_end, col_start:col_end],
                    nz[row_start:row_end, col_start:col_end])
        height, width = row_end - row_start, col_end - col_start
        h_full, w_full = self.shape
        r0, c0 = max(0, row_start - 1), max(0, col_start - 1)
        r1, c1 = min(h_full, row_end + 1), min(w_full, col_end + 1)
        x, y, z, valid = self[r0:r1, c0:c1]
        nx, ny, nz = _normals(x, y, z, valid)
        tr, tc = row_start - r0, col_start - c0
        return (nx[tr:tr + height, tc:tc + width], ny[tr:tr + height, tc:tc + width],
                nz[tr:tr + height, tc:tc + width])


def _bbox_from_arrays(x, y, z, valid):
    np = _np()
    if not np.any(valid):
        return None
    return (float(x[valid].min()), float(y[valid].min()), float(z[valid].min()),
            float(x[valid].max()), float(y[valid].max()), float(z[valid].max()))


def _whole_tiff(path):
    """The first image of a TIFF. A tile or strip that runs past the end of the file raises ValueError: tifffile can
    fill it with other numbers instead of failing."""
    import tifffile
    with tifffile.TiffFile(str(path)) as tif:
        size = Path(path).stat().st_size
        if not len(tif.pages):
            raise ValueError(f"{path} is cut short: it holds no image")
        for page in tif.pages:
            if any(n and at + n > size for at, n in zip(page.dataoffsets, page.databytecounts)):
                raise ValueError(f"{path} is cut short: its data runs past the end of the file")
        return tif.asarray()


def read_tifxyz(path, *, load_mask=True):
    """A tifxyz directory (x.tif, y.tif, z.tif, meta.json, optional mask.tif) as villa's reader returns it:
    mask.tif's nonzero cells when it matches the grid, else z > 0 and finite; missing vertices set to -1."""
    np = _np()
    path = Path(path)
    if not path.is_dir():
        raise FileNotFoundError(f"tifxyz directory not found: {path}")
    missing = [f for f in ("x.tif", "y.tif", "z.tif", "meta.json") if not (path / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing required files in {path}: {missing}")
    meta = json.loads((path / "meta.json").read_text())
    raw = meta.get("scale", [20.0, 20.0])
    scale = (float(raw[1]), float(raw[0])) if isinstance(raw, list) and len(raw) >= 2 else (20.0, 20.0)
    bbox = None
    if meta.get("bbox") is not None and len(meta["bbox"]) == 2:
        lo, hi = meta["bbox"]
        bbox = tuple(float(v) for v in (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]))
    x, y, z = (np.array(_whole_tiff(path / f"{c}.tif"), dtype=np.float32) for c in "xyz")
    if x.shape != y.shape or x.shape != z.shape:
        raise ValueError(f"Coordinate array shapes must match: x={x.shape}, y={y.shape}, z={z.shape}")
    mask = None
    if load_mask and (path / "mask.tif").exists():
        m = _whole_tiff(path / "mask.tif")
        mask = m if m.dtype == np.bool_ else (m > 0 if m.dtype == np.uint8 else m != 0)
        if mask.shape != x.shape:
            mask = None
    if mask is None:
        mask = (z > 0) & np.isfinite(z)
    x[~mask] = INVALID
    y[~mask] = INVALID
    z[~mask] = INVALID
    if bbox is not None and any(v == INVALID for v in bbox):
        bbox = _bbox_from_arrays(x, y, z, mask)
    extra = {k: v for k, v in meta.items() if k not in ("uuid", "scale", "bbox", "area")}
    return Tifxyz(_x=x, _y=y, _z=z, uuid=meta.get("uuid", path.name), _scale=scale, bbox=bbox,
                  area=meta.get("area"), extra=extra, _mask=mask, path=path)


def _write_tiff(path, data, compression, tile_size):
    np = _np()
    import tifffile
    h, w = data.shape[:2]
    if tile_size is not None and h >= 16 and w >= 16:
        th = max(16, (min(tile_size, h) // 16) * 16)
        tw = max(16, (min(tile_size, w) // 16) * 16)
        tifffile.imwrite(str(path), data, tile=(th, tw), compression=compression, photometric="minisblack")
    else:
        tifffile.imwrite(str(path), data, compression=compression, photometric="minisblack",
                         rowsperstrip=h if tile_size is None else None)


TIFXYZ_FILES = ("x.tif", "y.tif", "z.tif", "mask.tif", "meta.json")      # all that write_tifxyz writes


def _is_surface(path):
    """True when the folder holds x, y and z and a meta.json that says tifxyz."""
    try:
        meta = json.loads((path / "meta.json").read_text())
    except (OSError, ValueError):
        return False
    return isinstance(meta, dict) and meta.get("format") == "tifxyz" and all((path / f"{c}.tif").is_file() for c in "xyz")


def write_tifxyz(path, surface, *, compression="lzw", tile_size=1024, write_mask=True, overwrite=False):
    """villa's write_tifxyz: x, y, z as float32 TIFFs (1024 px tiles, LZW: needs imagecodecs), meta.json with the
    bbox of the valid points, mask.tif as 0 and 255. An existing folder is replaced only with overwrite=True, and only
    when it is empty or a complete tifxyz surface with no other file beside it. The new surface is written to a folder
    beside PATH and renamed when it is complete, so a write that fails leaves nothing at PATH that was not there."""
    np = _np()
    given = Path(path)      # resolved through links, but not at its own end: a link there is refused below
    path = given.resolve() if given.name in ("", "..") else given.parent.resolve() / given.name
    replace = os.path.lexists(path)
    if replace and not overwrite:
        raise FileExistsError(f"Directory already exists: {given}. Use overwrite=True to overwrite.")
    if replace and (path.is_symlink() or not path.is_dir()):
        raise FileExistsError(f"{given} is not a plain folder; write elsewhere")
    if replace and os.path.samefile(path, os.curdir):
        raise FileExistsError(f"{given} is the folder you are in; write elsewhere")
    inside = [p for p in path.iterdir()] if replace else []
    other = sorted(p.name for p in inside if p.name not in TIFXYZ_FILES or p.is_dir())
    if other:
        raise FileExistsError(f"{given} also holds {', '.join(other[:5])}, which write_tifxyz does not write; move that, "
                              "or write elsewhere")
    if inside and not _is_surface(path):
        raise FileExistsError(f"{given} holds files but is not a complete tifxyz surface; move them, or write elsewhere")
    path.parent.mkdir(parents=True, exist_ok=True)
    out, old = (path.parent / f".tifxyz_{what}_{_uuid.uuid4().hex}" for what in ("tmp", "old"))
    out.mkdir()
    try:
        valid = surface._valid_mask
        for c, a in (("x", surface._x), ("y", surface._y), ("z", surface._z)):
            _write_tiff(out / f"{c}.tif", a.astype(np.float32), compression, tile_size)
        if not surface.uuid:
            surface.uuid = str(_uuid.uuid4())
        b = _bbox_from_arrays(surface._x, surface._y, surface._z, valid) or (0.0,) * 6
        meta = {"uuid": surface.uuid, "scale": [surface._scale[1], surface._scale[0]], "type": "seg",
                "format": "tifxyz", "bbox": [[b[0], b[1], b[2]], [b[3], b[4], b[5]]]}
        if surface.area is not None:
            meta["area"] = surface.area
        meta.update(surface.extra)
        (out / "meta.json").write_text(json.dumps(meta, indent=2))
        if write_mask:
            _write_tiff(out / "mask.tif", valid.astype(np.uint8) * 255, compression, tile_size)
        if not replace:
            os.rename(out, path)
        else:
            out.chmod(path.stat().st_mode & 0o7777)
            os.rename(path, old)
            try:
                os.rename(out, path)
            except BaseException:
                os.rename(old, path)
                raise
            for name in TIFXYZ_FILES:
                (old / name).unlink(missing_ok=True)
            old.rmdir()                                 # fails, deleting nothing more, if anything else is in it
    except BaseException:
        if out.exists():
            shutil.rmtree(out)                          # the folder made above, with nobody else's file in it
        raise
    return given
