# flatcheck: how far a flattening stretches or slants the sheet, per triangle, with a map

`python -m kit flatcheck` scores a flattened tifxyz or a textured OBJ triangle by triangle (area, angle and stretch distortion, fold-overs) and can draw a per-pixel map on the render's canvas.

| Field | Value |
| --- | --- |
| Id | `flatcheck` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit flatcheck`, `python -m kit.flatcheck`, `from kit import flatcheck` |
| Code | `kit/flatcheck.py` |
| Tests | `tests/test_flatcheck.py` |
| Needs | Python 3.10 or newer and numpy (`--help` runs without it). tifffile only for a TIFF that `kit/vc3d_io.py` cannot read |
| Runs on | Any CPU. The 25 synthetic tests take under 1 s; run time on real meshes was not measured |
| Network | None |
| Writes | Nothing by default (prints the record). `--json`, `--map` and `--png` write those files. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25; first published on the branch `release/sheet-checks-1.0.0` |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A flattening maps a surface in the scan to the plane of its render. Papyrus barely stretches, so a good flattening of a well traced sheet is close to an isometry (a map that keeps every length). Where it is not, letters in the render are stretched, squeezed or slanted. `flatcheck` measures that for each triangle, after dividing out one global scale.

It reads two kinds of input. A tifxyz folder is its own flattening: each grid node has a place in the plane set by its row, its column and the `scale` in `meta.json`. An OBJ file carries its flattening as `vt` texture coordinates.

It reports area, angle (conformal) and stretch distortion weighted by 3D area, Sander's L2 and Linf stretch, the symmetric Dirichlet energy, and flipped and degenerate triangles. With `--map` or `--png` it draws one of the three distortions per pixel.

What is new beside `python -m kit tifxyz stretch` and `isometry` ([tifxyz](tifxyz.md)), which give the overall stretch of a tifxyz: angle distortion per triangle, OBJ files, fold-overs in the flattening, and a map that lines up with the render.

`flatcheck` measures the flattening only. It does not check whether the surface follows one sheet, and it does not see a surface that folds or crosses itself in 3D. A distortion map is geometry, not a reading and not evidence of ink.

## When to use it

- Before reading a render: to see where its letters are stretched or slanted, and by how much.
- To compare two flattenings of one mesh.

Do not use it:

- To find holes, folds or stretched cells of a trace in 3D: use [tifxyz](tifxyz.md) `check`.
- To find sheet switches: use [meshqa](meshqa.md) `windaudit`.
- To prove that a flattened sheet does not overlap itself: use [uvgate](uvgate.md).

## Quick start

On two made-up surfaces from the test file, a round cylinder that unrolls exactly and an elliptic one whose grid is spaced wrongly:

```bash
python -c "from tests.test_flatcheck import write_tifxyz, cylinder; write_tifxyz('/tmp/fc/good', cylinder(10, 12), 0.05); write_tifxyz('/tmp/fc/bad', cylinder(10, 12, a_over_b=1.4), 0.05)"
python -m kit flatcheck /tmp/fc/good --png /tmp/fc/good.png
python -m kit flatcheck /tmp/fc/bad --png /tmp/fc/bad.png
```

What it printed (2026-12-25), shortened to the `stretch` block of each:

```
    "p95": 0.000211,
    "p95": 0.207546,
```

It worked when the first is near 0 and the second is not: 0.2075 is a length change of 23 %. On your own mesh, give a tifxyz folder or an OBJ in place of `/tmp/fc/good`.

## Checks and controls

The tests hold the score to cases with a known answer: an isometric cylinder scores near zero, an elliptic one scores clearly above zero, sheared and stretched planes score as the closed forms say, a flipped triangle is counted, and a mirrored flattening counts none. So the score can fail.

`validity()` (Python only) applies two limits: a stretch p95 of at most 25 % and an area ratio from 0.8 to 1.25. These limits are choices, not calibrated on real flattenings, and the function does not look at the count of flipped triangles.

All tests use made-up shapes. Nothing here says how large the distortion of published flattenings is.

Claim label: Model output, for every number of a real mesh.

## Commands and options

### `python -m kit flatcheck`

```
usage: python -m kit flatcheck [-h] [--every EVERY] [--json JSON_OUT]
                               [--map MAP_OUT] [--png PNG_OUT]
                               [--metric {area,conformal,stretch}]
                               [--render-scale RENDER_SCALE] [--limit LIMIT]
                               [--max-triangles MAX_TRIANGLES] [--overwrite]
                               mesh
```

| Option | Default | Meaning |
| --- | --- | --- |
| `mesh` | required | A tifxyz folder (the grid as its own flattening) or an `.obj` file whose faces carry texture indices |
| `--every EVERY` | `1` | tifxyz only: use every Nth row and column |
| `--json JSON_OUT` | none | Write the record here as well as to stdout |
| `--map MAP_OUT` | none | Write a float32 TIFF of `--metric` per pixel (NaN where no triangle is) |
| `--png PNG_OUT` | none | Write a color PNG of the same map on a fixed scale |
| `--metric METRIC` | `area` | The field that `--map` and `--png` draw: `area`, `conformal` or `stretch` |
| `--render-scale RENDER_SCALE` | `1.0` | tifxyz: the `--scale` of `vc_render_tifxyz` whose canvas the map uses (1 is the render's own size). OBJ: pixels per voxel of 3D length |
| `--limit LIMIT` | `0.22314355131420976` | Where the PNG's color saturates, as a natural log (this is log 1.25, 25 %) |
| `--max-triangles MAX_TRIANGLES` | `12000000` | Refuse a mesh with more triangles; use `--every` on a larger grid |
| `--overwrite` | off | Replace an existing `--json`, `--map` or `--png` file. Without it an existing file is refused. An input file is always refused |

`python -m kit.flatcheck` takes the same options.

## Python API

```python
from kit import flatcheck
record = flatcheck.flatcheck("FLAT.tifxyz", png_path="flat.png")
reasons, row = flatcheck.validity("FLAT.tifxyz")
```

`FlatError` subclasses `ValueError`.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `FlatError()` | An exception | Nothing | Every refusal of `flatcheck` |
| `load_tifxyz(folder, every=1, max_triangles=MAX_TRIANGLES)` | A mesh (dict) | `FlatError` | Corners `p` in voxels, flattened corners `q`, the grid cell and half of each triangle, `shape`, `scale`, `every`, `valid_nodes` |
| `load_obj(path, max_triangles=MAX_TRIANGLES)` | A mesh (dict) | `FlatError`; `ValueError` for text that is not a number or not UTF-8 | Polygons are split into fans; UVs are read per face corner |
| `load(path, every=1, max_triangles=MAX_TRIANGLES)` | A mesh (dict) | As the two above | A folder is read as tifxyz, an `.obj` file as OBJ |
| `jacobians(p, q)` | `(3D area, signed UV area, s1, s2)` per triangle | Nothing | `s1 >= s2` are the singular values; NaN for a triangle with no 3D area |
| `per_triangle(area3, area2, s1, s2)` | `(record, fields)` | `FlatError` | Divides out the global scale and marks flipped and degenerate triangles |
| `wquantile(values, weights, qs)` | List of floats | Nothing | Weighted quantiles |
| `summarise(fields)` | dict | `FlatError` | The area-weighted summaries under Outputs |
| `measure(mesh)` | `(record, fields)` | `FlatError` | The whole measurement of a loaded mesh |
| `canvas_shape(mesh, render_scale=1.0)` | `(height, width)` | Nothing | The canvas of `vc_render_tifxyz` for a tifxyz mesh |
| `grid_of_pixel(mesh, R, C, render_scale=1.0)` | `(grid row, grid column)` | Nothing | The fractional grid place that a canvas pixel samples |
| `tifxyz_map(mesh, values, render_scale=1.0, band=512)` | `(float32 image, map record)` | `FlatError` | One value per triangle, on the render's canvas |
| `uv_owner(mesh, global_scale, render_scale=1.0, max_pixels=MAX_PIXELS)` | `(owner, overlap, map record)` | `FlatError` | Which triangle each pixel of the UV plane lies in, and where two overlap |
| `from_owner(owner, values)` | float32 image | Nothing | The value of each pixel's triangle, NaN for none |
| `colour(img, metric, limit=DEFAULT_LIMIT, black=None)` | RGB uint8 image | Nothing | The PNG's fixed color scale |
| `write_map(img, path)` | None | `OSError` | Float32 TIFF |
| `write_png(rgb, path)` | None | `OSError` | RGB PNG |
| `check_outputs(path, outputs, overwrite=False)` | None | `FlatError` | Refuses an output that is an input file, is given twice, or exists while `overwrite` is false |
| `flatcheck(path, every=1, map_path=None, png_path=None, metric='area', render_scale=1.0, limit=DEFAULT_LIMIT, max_triangles=MAX_TRIANGLES, overwrite=False)` | The record under Outputs | `FlatError`; `ValueError` or `OSError` from a broken file | What the command runs |
| `validity(path, stretch_limit=VALID_STRETCH, area_limits=VALID_AREA, name=None)` | `(reasons, row)` | As `flatcheck` | `reasons` is empty when both limits hold. `row` has `stretch_p95_log`, `global_scale` and `area_ratio`. The area ratio needs UVs in voxels |
| `build_parser(p=None)` | The parser | Nothing | |
| `cmd_flatcheck(a)` | Exit code | Nothing: it prints every error | What `python -m kit flatcheck` runs |
| `main(argv=None)` | Exit code | `SystemExit` on a usage error | `python -m kit.flatcheck` |

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| tifxyz folder | `x.tif`, `y.tif`, `z.tif` (2D grids of one size, level-0 voxels) and `meta.json` with a two-number `scale` | A node counts only when x, y and z are all finite and above -0.5. `mask.tif` is not read |
| OBJ file | `v` lines in 3D, `vt` lines in the plane, faces with texture indices (`f 1/1 2/2 3/3`) | Any UV units; one global scale is divided out. Negative indices are read |

`flatcheck` refuses more than 12,000,000 triangles (`MAX_TRIANGLES`), a map over 400,000,000 pixels (`MAX_PIXELS`), and, for an OBJ map, a triangle over 8,000 pixels across (`MAX_TRIANGLE_SIDE`).

## Outputs

The record on stdout, and in the `--json` file. `area`, `conformal` and `stretch` are natural logs: 0.0488 is 5 %, 0.2231 is 25 %.

| Field | Type | Meaning |
| --- | --- | --- |
| `input`, `kind`, `version` | str, str, int | The path, `tifxyz` or `obj`, and the record's version (1) |
| `grid`, `scale`, `every`, `valid_nodes` | lists, int, int | tifxyz only |
| `faces`, `vertices`, `texture_coordinates` | int | OBJ only |
| `flattening` | str | Which flattening was measured |
| `triangles`, `measured` | int | All triangles, and those with an area in 3D and in the plane |
| `degenerate_3d`, `degenerate_uv` | int | Triangles with almost no 3D area, and with almost no flattened area |
| `flipped`, `flipped_area_share` | int, float | Triangles whose flattened side is turned over, and their share of the 3D area. Always 0 for a tifxyz |
| `uv_orientation` | str | `as stored` or `mirrored` |
| `area_3d`, `area_uv`, `global_scale` | float | Areas in square voxels and square UV units, and flattened length per 3D length |
| `area` | object | log of the area change: `p1`, `p5`, `median`, `p95`, `p99`, `abs_p95`, `abs_p99`, `mean`. Above 0 is stretched in the render, below 0 squeezed |
| `conformal` | object | log of the ratio of the two stretches, the angle distortion: `median`, `p95`, `p99`, `mean`, `max` |
| `stretch` | object | The worst length change in any direction, as an absolute log: the same five fields |
| `share_over` | object | Share of the surface beyond 5 % and 25 %, for each of the three |
| `sander` | object | `l2` and `linf` stretch; 1 is the best possible |
| `symmetric_dirichlet_mean` | float | 4 for an isometry |
| `weighting`, `units`, `note` | str | Reminders |
| `map` | object | With `--map` or `--png`: `frame`, `render_scale`, `shape`, `metric`, `limit`, `finite_pixels`, the files written, and for an OBJ `pixel_uv_units`, `origin_uv` and `overlap_pixels` |

The PNG runs from blue (squeezed) through white to red (stretched) for `area`, and from white to red for the other two. Gray is no triangle. Black, for an OBJ, is a flipped triangle or an overlap.

| Exit code | Meaning |
| --- | --- |
| `0` | Measured. It is not a verdict: read the numbers |
| `2` | Refused: bad options, an unreadable input or an output that cannot be written; one line on stderr starting with `flatcheck:` |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit flatcheck needs numpy` | numpy is not installed | Install numpy |
| `PATH: not a tifxyz folder or an .obj file` | A missing path or another file type | Check the path |
| `PATH: not a regular file` | A pipe or a device | Give a file |
| `PATH/x.tif: missing (not a tifxyz folder)` | A grid is missing | Give a folder with `x.tif`, `y.tif` and `z.tif` |
| `PATH/x.tif: a strip or tile runs past the end of the file (cut file?)` | The TIFF was not copied whole | Copy it again |
| `PATH/x.tif: cannot read (REASON; REASON)` | Neither kit's reader nor tifffile reads the TIFF | Write plain float32 TIFFs, or install tifffile with imagecodecs |
| `PATH/x.tif: not a 2-D grid` | A TIFF that only tifffile can read holds more than one plane. (kit's own reader takes the first page, as VC3D does, and says nothing.) | Write one 2D grid per file |
| `PATH: meta.json is not a regular file` | A pipe or a folder has that name | Write a real `meta.json` |
| `PATH: meta.json with a two-number scale is needed (...)` | `meta.json` is missing, broken or has no `scale` | Add `scale` |
| `PATH: meta.json scale [...] is not positive and finite` | A zero, negative or non-finite scale | Fix `scale` |
| `PATH: x, y and z tifs must be 2-D grids of one size` | The grids differ in size | Export the tifxyz again |
| `PATH: a H x W grid sampled every N has no quad` | The grid is one node wide, or `--every` is too large | Use a smaller `--every` |
| `PATH: no quad of four valid nodes` | No cell has four valid corners | Check the mesh |
| `PATH: N triangles is over M; sample the grid with --every` | The grid is too large | Use `--every`, or raise `--max-triangles` if you have the memory |
| `PATH: over M triangles` | The OBJ is too large | Raise `--max-triangles` if you have the memory |
| `--every is a positive whole number, not N` | `--every` below 1 | Use 1 or more |
| `--every applies to a tifxyz grid, not an OBJ` | `--every` with an OBJ | Leave it out |
| `PATH:LINE: a vertex needs three coordinates` | A short `v` line | Fix the OBJ |
| `PATH:LINE: a texture coordinate needs two values` | A short `vt` line | Fix the OBJ |
| `PATH:LINE: a face needs three corners` | A short `f` line | Fix the OBJ |
| `PATH:LINE: face corner '...' has no texture index (no flattening)` | The OBJ was written without UVs | Export it with texture coordinates |
| `line N: OBJ vertex index 0`, `line N: OBJ vertex index -K is before the first one` (also `texture`) | A bad index | Fix the OBJ |
| `PATH: no faces` | The OBJ has no `f` lines | Export the faces |
| `PATH: a face refers to a vertex or texture coordinate that is not in the file` | An index past the end | Export the OBJ again |
| `PATH: non-finite coordinates` | NaN or infinity in the OBJ | Export the OBJ again |
| `PATH: [Errno ...]` | The system cannot open the OBJ | Check the path and its permissions |
| `no triangle has 3D area`, `the flattening has no area`, `no triangle could be measured` | Every triangle is degenerate | Check the mesh |
| `a H x W map is over 400000000 pixels; lower --render-scale`, `a H x W UV map is over 400000000 pixels; lower --render-scale` | The map would not fit in memory | Lower `--render-scale` |
| `one triangle is N pixels across (at most 8000); lower --render-scale` | One very large triangle in an OBJ map | Lower `--render-scale` |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link; `mask.tif` and `meta.json` of a surface count too. `--overwrite` does not change this | Give another path |
| `FILE: given for two outputs` | Two outputs name one file | Give each its own path |
| `FILE: is a folder, not a file to write` | The output path is a folder | Give a file name |
| `FILE: is a link; give the file itself` | The output path is a symbolic link | Give the real path |
| `FILE: its folder does not exist` | The folder of the output is missing | Make it first |
| `--metric is one of area, conformal, stretch` | `flatcheck()` called with another metric | Use one of those |
| `--render-scale must be positive and finite`, `--limit must be positive and finite` | A zero, negative or non-finite number | Use a positive number |
| `flatcheck: ValueError: ...`, `flatcheck: FileNotFoundError: ...` or another error name | Text that is not a number, or an output folder that does not exist | Fix the file or the path |

## How it works

1. A tifxyz quad of four valid nodes gives two triangles, split as villa's `vc_tifxyz2obj` splits it. Node (row r, column c) sits at `(c / scale[0], r / scale[1])` in the plane.
2. For each triangle, J is the 2 x 2 matrix that takes the 3D triangle, in its own flat frame, to its flattened image. Its singular values `s1 >= s2` are the largest and smallest stretch.
3. The global scale `g = sqrt(sum of flattened areas / sum of 3D areas)` is divided out.
4. `area` is `log(s1 s2 / g^2)`, `conformal` is `log(s1 / s2)`, and `stretch` is the larger of `|log(s1 / g)|` and `|log(s2 / g)|`.
5. Every summary is weighted by 3D area, so a quantile is a share of the surface, not of the triangles.
6. A triangle is flipped when its signed flattened area has the opposite sign to the whole. One whose area is below 1e-9 (`DEGENERATE`) of what is expected is counted as degenerate.

The L2 and Linf stretch follow Sander, Snyder, Gortler and Hoppe 2001 ([doi](https://doi.org/10.1145/383259.383307)). `canvas_shape` and `grid_of_pixel` are copied from the public [AutoPipeline](autopipeline.md) release.

## Cost and time

Run time and memory were not measured on real meshes. The limit of 12,000,000 triangles comes from an estimate of about 5 GB of work arrays; an OBJ needs more, since its lines are first read into Python lists. It runs on CPU only.

A small compressed TIFF can unpack to several GB, so read a mesh you do not trust only in a process with a memory limit.

## For agents

- **Command:** `python -m kit flatcheck FLAT.tifxyz --json flat.json --png flat.png`.
- **Parse:** `stretch.p95`, `conformal.p95`, `global_scale`, `flipped`, `share_over`.
- **Rerun:** The same input and options give the same record. An input file is never written, and an existing output needs `--overwrite`.
- **Success:** exit 0 and `measured` close to `triangles`.
- **Not a pass:** exit 0 alone, which only says that it was measured; empty `reasons` from `validity()` while `flipped` is above 0; a low score on a surface whose trace was never checked for sheet switches.
- **Go-ahead:** Nothing.
- **Never:** call a distortion map a reading, or a low score proof that the trace is right.

## Tests

```bash
python -m unittest tests.test_flatcheck -v
```

25 tests on made-up shapes: the cylinder and plane cases, folds and mirrored flattenings, invalid nodes, a grid against its own OBJ, grids read without tifffile's codecs, OBJ polygons and negative indices, the render canvas and the OBJ map, the color scale, every kind of refusal including cut grid files, and the command. They do not compare the map with a real `vc_render_tifxyz` render.

## History

- 2026-12-25: on public `main` (added after `c98cf21`), as `python -m kit flatcheck`. A grid file that was cut short is refused.
- 2026-12-24: first public version, on the branch `release/sheet-checks-1.0.0` (`878ded1`).

## Related

- [tifxyz](tifxyz.md): area, isometry, holes and folds of a tifxyz.
- [meshqa](meshqa.md): sheet switches and VC3D load faults.
- [uvgate](uvgate.md): overlap of a flattened sheet.
- [vc3d-io](vc3d-io.md): the TIFF reader used here.
