# villacompat: two pieces of villa's Python that villa removed

`kit.villacompat` keeps villa's `normalize_robust` and the basic part of `vesuvius.tifxyz` (read, write, normals, sampling), which villa deleted on 4 November 2026, for scripts that still import them.

| Field | Value |
| --- | --- |
| Id | `villacompat` |
| Status | Current |
| Kind | kit module |
| Area | Pipeline and agents |
| Run | `from kit import villacompat` |
| Code | `kit/villacompat.py` |
| Tests | `tests/test_villacompat.py` |
| Needs | Python 3.10 or newer, numpy and tifffile; imagecodecs to write LZW files, the default. No villa |
| Runs on | Any CPU |
| Network | None |
| Writes | Nothing, except `write_tifxyz`: the folder you name. With `overwrite=True` it replaces an empty folder, or a complete surface with no other file beside it, and nothing else. While it runs, folders named `.tifxyz_tmp_*` and, when it replaces one, `.tifxyz_old_*` lie beside it |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026) |
| License | Copied from villa, MIT, Copyright (c) 2024 Vesuvius Challenge: the notice is in the module's docstring and in [NOTICE](../../NOTICE). Our changes are under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

villa pull request [2440](https://github.com/ScrollPrize/villa/pull/2440), merged on 4 November 2026 as `baf5e60`, deletes `vesuvius.image_proc` and `vesuvius.tifxyz`. A script written before that fails with an import error on a newer villa. villa's replacement for the second, `vc_reader.tifxyz`, is a C++ package.

This module holds a copy of the parts that scripts use most:

- `normalize_robust`, which prepares CT for a model: clip to the 1st and 99th percentiles, subtract the median, divide by the scaled median deviation.
- `Tifxyz`, `read_tifxyz` and `write_tifxyz`: a traced surface as three TIFFs of coordinates with a mask, its normals, and its points at full resolution.

You change the script's import yourself; nothing happens by itself. The tools in this repository do not use this module. Left out are label channels, other channels, memory-mapped files, orientation helpers and the other ways to interpolate.

## When to use it

- A script of yours imports `vesuvius.image_proc.intensity.normalization` or the basics of `vesuvius.tifxyz` and must run on a villa after `baf5e60`, or with no villa at all.

Do not use it:

- To find which of your scripts broke: [villaports](villaports.md).
- For the parts left out: pin villa at `f7756c7`, the commit before the removal, or move to `vc_reader`.

## Quick start

In your script, keep villa's import first:

```python
try:
    from vesuvius.image_proc.intensity.normalization import normalize_robust
except ImportError:  # villa after baf5e60
    from kit.villacompat import normalize_robust
```

To see it work with no villa installed:

```bash
python3 -c "
import numpy as np
from kit.villacompat import normalize_robust
print(normalize_robust(np.arange(11)).round(2))"
```

It printed (2026-12-25): `[-1.1 -0.9 -0.67 -0.45 -0.22 0. 0.22 0.45 0.67 0.9 1.1 ]`.

## Checks and controls

- **Against villa's own code.** On 25 December 2026 the tests ran beside villa's files of `e2254ebe0` (with numba's decorators replaced by plain Python): `normalize_robust` gave identical arrays on three inputs, sampled points agreed within 0.001 voxel, and normals within 0.00002. Each side read the surface the other wrote.
- **Without villa.** The tests hold numbers that villa's code gave, so a change to the kernel, the mask rule or the normals fails them.

villa runs the sampling with numba's fast math, which was not part of that comparison: the last digit of a float32 can differ.

Claim label: Sourced fact for villa's commits; the agreement is our own measurement.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `normalize_robust(image, *, mask=None, use_mask=False, percentile_lower=1.0, percentile_upper=99.0, clip_values=True, target_dtype=DEFAULT_TARGET_DTYPE)` | A new float32 array; the input is not changed | `ValueError` for a mask that does not fit | With `use_mask=True` only the masked voxels set the numbers and only they are scaled |
| `full_resolution_extent(stored, scale)` | int, at least 1 | Nothing | Size of a stored axis at full resolution, rounded as `vc_render_tifxyz` does |
| `catmull_rom(data, query_y, query_x, mask, invalid_value=INVALID, block=1 << 18)` | float32 array shaped like the queries | Nothing | -1 (`INVALID`) off the grid, or where one of the 4 x 4 cells around the point is missing |
| `Tifxyz(_x, _y, _z, uuid="", _scale=(1.0, 1.0), bbox=None, area=None, extra=None, _mask=None, path=None)` | A surface | `ValueError` for grids of different shapes | `_scale` is (rows, columns). Methods below |
| `Tifxyz.use_stored_resolution()`, `Tifxyz.use_full_resolution()` | The surface | Nothing | Sets what `shape` and indexing mean |
| `surface[rows, columns]` | `(x, y, z, valid)` | `TypeError` at full resolution for an index that is not an int or a slice | |
| `Tifxyz.compute_normals()`, `Tifxyz.get_normals(row_start, row_end, col_start, col_end)` | `(nx, ny, nz)` | Nothing | The whole stored grid, or a tile at the current resolution. NaN where the point or a neighbor is missing |
| `read_tifxyz(path, *, load_mask=True)` | `Tifxyz` | `FileNotFoundError`, `ValueError` | Missing points become -1. Unlike villa's, it refuses a TIFF that was cut short |
| `write_tifxyz(path, surface, *, compression="lzw", tile_size=1024, write_mask=True, overwrite=False)` | The path | `FileExistsError`, `OSError` | Writes `TIFXYZ_FILES` |

## Inputs

numpy arrays, or a tifxyz folder: `x.tif`, `y.tif`, `z.tif` (float32, one value per point), `meta.json` with `scale` as [columns, rows], and `mask.tif` if there is one.

## Outputs

Arrays, and for `write_tifxyz` the folder's five files: `x.tif`, `y.tif`, `z.tif`, `mask.tif` (0 or 255) and `meta.json`.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `Mask with shape ... has higher dimensionality than image shape ...`, `Mask with shape ... cannot broadcast to image shape ...` | The mask does not fit the image | Pass a mask of the image's shape or its last axes |
| `Coordinate array shapes must match: x=..., y=..., z=...` | The three grids differ in size | Fix the surface |
| `Invalid index type: ...` | An index that is not an int or a slice | Index with slices |
| `tifxyz directory not found: PATH`, `Missing required files in PATH: [...]` | Not a complete surface folder | Fix the path |
| `Directory already exists: PATH. Use overwrite=True to overwrite.` | The folder exists | Name another, or pass `overwrite=True` |
| `PATH also holds NAMES, which write_tifxyz does not write; move that, or write elsewhere` | Overwriting would delete other files, such as channels VC3D wrote. Nothing was changed | Write to a new folder |
| `PATH holds files but is not a complete tifxyz surface; move them, or write elsewhere` | With `overwrite=True`, the folder holds some of the five names, but not x, y, z and a `meta.json` whose `format` is `tifxyz`. Nothing was changed | Write to a new folder |
| `PATH is the folder you are in; write elsewhere` | The current folder cannot be swapped | Name another |
| `FILE is cut short: its data runs past the end of the file`, `FILE is cut short: it holds no image` | A download or copy that did not finish. villa's reader can give wrong points for such a file and call them valid | Get the file again |
| `PATH is not a plain folder; write elsewhere` | A file or a link has that name | Name another |
| An error about a missing codec | LZW needs imagecodecs | Install it, or pass `compression=None` |

## How it works

`normalize_robust` is villa's code, statement for statement. A full-resolution pixel is mapped to the stored grid by the scale, and x, y and z are each sampled there with a Catmull-Rom kernel over 4 x 4 cells. A normal is the cross product of the central differences down and across.

`write_tifxyz` finds the folder you name the way the system does, through links and `..`; a link as the last name is refused. It writes to a folder beside that one and renames it when it is complete, so a write that fails leaves nothing behind. With `overwrite=True` it swaps the two by renaming and then deletes the old five files; if a step fails, the old surface is still in place. villa's own version deletes the whole old folder, whatever it holds.

## Cost and time

The tests take under a second. A full segment: Not measured. Nothing is rented.

## For agents

- **Command:** none; it is a library. Check it with `python3 -m unittest tests.test_villacompat`.
- **Parse:** Not applicable.
- **Rerun:** Safe. `write_tifxyz` refuses an existing folder unless told to replace it.
- **Success:** The tests print `OK`; the two that compare with villa are skipped when villa's old modules are not installed.
- **Not a pass:** Skipped comparisons after you changed the kernel.
- **Go-ahead:** Nothing.
- **Never:** Import it before villa's own copy in a run that must match villa bit for bit.

## Tests

`python3 -m unittest tests.test_villacompat -v`: 16 tests, under a second: `normalize_robust` plain, masked and on a constant image; sampling and normals against villa's numbers; write, read and replace; folders that hold other files or an incomplete surface; writes that fail half way; files that were cut; and two direct comparisons that run only with villa's old modules. Not covered: a large surface.

## History

- 2026-12-25: first public version, on public `main` (on top of `c945984`).

## Related

- [villaports](villaports.md): finds the scripts that villa 2440 broke, and names the replacement of each call.
- [tifxyz](tifxyz.md): checks a surface folder, with no villa.
