# flatcheck: how far a flattening is from an isometry, per triangle, with a map

`python -m kit.flatcheck` scores a flattened tifxyz or a textured OBJ triangle by triangle (area, angle and stretch distortion, fold-overs) and can draw a per-pixel map on the render's canvas.

| Field | Value |
| --- | --- |
| Id | `flatcheck` |
| Status | Current |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.flatcheck`, `from kit import flatcheck` |
| Code | `kit.flatcheck`, uses `kit.vc3d_io` and `kit.finite` |
| Tests | `tests/test_flatcheck.py` |
| Needs | Python 3.10 or newer, numpy; tifffile only for a TIFF kit's own reader cannot decode |
| Runs on | Any CPU; the synthetic tests take under 1 s. Real meshes: run time not measured |
| Network | None |
| Writes | Prints the record; `--json`, `--map` and `--png` write files. An existing file at one of these paths is overwritten, except a file of the input, which is refused |
| License | Apache-2.0 |
| Checked | 2026-12-24 |

## What it does

A flattening maps a surface in the scan to the plane of its render. Papyrus barely stretches, so a good flattening of a well traced sheet is close to an isometry; where it is not, letters in the render are stretched, squeezed or slanted. kit.flatcheck measures that per triangle for a tifxyz (the grid is its own parameterization) or an OBJ with `vt` texture coordinates, after dividing out one global scale.

It reports area, conformal and stretch distortion weighted by 3D area, Sander's L2 and Linf stretch, the symmetric Dirichlet energy, flipped and degenerate triangles, and with `--map` or `--png` a per-pixel map on vc_render_tifxyz's canvas. `validity()` applies two limits to a mesh: a stretch p95 of at most 25 percent and an area ratio from 0.8 to 1.25. This package holds no calibration of these limits. A distortion map is geometry, not a reading and not evidence of ink.

## When to use it

Use it on any flattening before reading a render. It does not check whether the surface follows one sheet, and it does not see a surface that folds or crosses itself in 3D.

## Quick start

```bash
python -m kit.flatcheck FLAT.tifxyz --json flat.json --png flat.png
```

FLAT a flattened tifxyz or an OBJ with vt lines. It prints the JSON record; `stretch.p95` near 0 means near isometric.

## Checks and controls

The tests require an isometric cylinder to score near zero, an elliptic one to score clearly above zero, sheared and stretched planes to score as the closed forms say, and flipped triangles to be counted, so the score can fail. All tests use made-up shapes. Claim label: Model output.

## Commands and options

### `python -m kit.flatcheck`

```text
usage: python -m kit.flatcheck [-h] [--every EVERY] [--json JSON_OUT] [--map MAP_OUT]
                               [--png PNG_OUT] [--metric {area,conformal,stretch}]
                               [--render-scale RENDER_SCALE] [--limit LIMIT]
                               [--max-triangles MAX_TRIANGLES]
                               mesh

Flattening distortion score: how far a flattening is from an isometry, per triangle, with a map
(`kit.flatcheck`).

positional arguments:
  mesh                  tifxyz folder (the grid as its own flattening) or OBJ with vt

options:
  -h, --help            show this help message and exit
  --every EVERY         tifxyz only: use every Nth row and column
  --json JSON_OUT       write the record here as well as to stdout
  --map MAP_OUT         float32 TIFF of --metric per pixel (NaN where no triangle)
  --png PNG_OUT         color PNG of the same map on a fixed scale
  --metric {area,conformal,stretch}
                        the field --map and --png draw (default area)
  --render-scale RENDER_SCALE
                        tifxyz: vc_render_tifxyz --scale of the canvas (1 = the render's size);
                        OBJ: pixels per voxel of 3D length
  --limit LIMIT         PNG saturation, natural log (0.2231 = 25 %)
  --max-triangles MAX_TRIANGLES
                        refuse a mesh with more triangles (default 12000000)
```

| Option | Default | Meaning |
| --- | --- | --- |
| `MESH` | required | tifxyz folder (the grid as its own flattening) or OBJ with vt |
| `--every` | 1 | tifxyz only: use every Nth row and column |
| `--json` | none | write the record here as well as to stdout |
| `--map` | none | float32 TIFF of --metric per pixel (NaN where no triangle) |
| `--png` | none | color PNG of the same map on a fixed scale |
| `--metric` | area | one of area, conformal, stretch |
| `--render-scale` | 1.0 | tifxyz: vc_render_tifxyz --scale of the canvas (1 = the render's size); OBJ: pixels per voxel of 3D length |
| `--limit` | 0.22314355131420976 | PNG saturation, natural log (0.2231 = 25 %) |
| `--max-triangles` | 12000000 | refuse a mesh with more triangles (use --every) |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `flatcheck(path, every=1, map_path=None, png_path=None, metric="area", render_scale=1.0, limit=log(1.25), max_triangles=12000000)` | the record | `FlatError`; `ValueError` or `OSError` from a broken file | |
| `validity(path, stretch_limit=log(1.25), area_limits=(0.8, 1.25), name=None)` | (reasons, row) | as `flatcheck` | empty reasons: pass. It does not look at `flipped`. The area ratio needs UVs in voxels |
| `canvas_shape(mesh, render_scale=1.0)`, `grid_of_pixel(mesh, R, C, render_scale=1.0)` | the render canvas, for a mesh from `load_tifxyz` | nothing | |

## Inputs

A tifxyz folder (level-0 voxels, -1 for no node, `meta.json` scale) or an OBJ whose faces carry texture indices.

## Outputs

The record (`kind`, `triangles`, `global_scale`, `area`, `conformal`, `stretch`, `sander`, `share_over`, `flipped`, `degenerate_3d`, `degenerate_uv`, and with a map `map`).

| Exit code | Meaning |
| --- | --- |
| 0 | measured |
| 2 | refused: bad arguments, unreadable input or an output that cannot be written; a message on stderr |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `flatcheck:` and the reason | unreadable input, an OBJ without texture indices, or too many triangles | fix the input or use `--every` |
| `flatcheck: ... an output may not replace a file of the input` or `given for two outputs` | `--json`, `--map` or `--png` names a file of the input, or two of them name one file | give each output a path of its own |
| `flatcheck: a ... map is over 400000000 pixels` or `one triangle is ... pixels across` | the map would not fit in memory | lower `--render-scale` |

## How it works

Per triangle, the 2 x 2 Jacobian of the map from the triangle's own 3D frame to its flattened image, its singular values in closed form, with the global scale g = sqrt(sum |A_2D| / sum A_3D) divided out. Sander, Snyder, Gortler and Hoppe 2001, https://doi.org/10.1145/383259.383307.

## Cost and time

Run time and memory are not measured on real meshes. The limit of 12,000,000 triangles was chosen from an estimate of about 5 GB of work arrays; an OBJ needs more, since its lines are read into Python lists first. A small compressed TIFF within the limits can still need several GB, so read a mesh you do not trust only in a process with a memory limit.

## For agents

- Exit codes are the contract; read the JSON record on stdout or in the `--json` file.
- Never call a result a reading: every number here is a model output about geometry.
- Nothing is random: the same input and options give the same record.

## Tests

`python -m unittest tests.test_flatcheck`: analytic cases, folds, inputs, maps, refusals and the CLI.

## History

- 1.0.0: first version of this package.

## Related

[onsheet](onsheet.md).
