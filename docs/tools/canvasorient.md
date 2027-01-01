# canvasorient: turn a render canvas upright before ink detection, and the map back

`python -m kit canvasorient` measures, from a mesh alone, the in-plane turn that puts a traced surface's render into the published layout (the scroll's axis down the rows), turns the rendered layers by it before ink detection, and takes the ink map back to the original canvas.

| Field | Value |
| --- | --- |
| Id | `canvasorient` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Ink maps and models |
| Run | `python -m kit canvasorient measure`, `python -m kit canvasorient apply`, `python -m kit canvasorient back`, `python -m kit canvasorient check`, `from kit import canvasorient` |
| Code | `kit/canvasorient.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_canvasorient.py` |
| Needs | Python 3.10 or newer and numpy; tifffile to write TIFF maps and to read the tifxyz fast; zarr for zarr surface volumes (run here with zarr 3.4.2). No villa, no VC3D, no GPU |
| Runs on | Any CPU. Times under Cost and time |
| Network | None |
| Writes | `measure`: nothing (it prints JSON). `apply`: `OUT/layers.zarr` (deleted and rewritten if it exists), `OUT/valid.tif`, `OUT/transform.json`. `back`: the output map (an existing file is overwritten). `check`: with `--out`, that JSON file |
| Go-ahead | Not needed |
| Released | Public `main` since 1 January 2027. The same code, with five comments worded differently, is in the AutoPipeline release `autopipeline-v0.1.12` (`submissions/progress-2026-11/autopipeline/kit/canvasorient.py`) |
| Checked | 2027-01-01 against commit `5e8af8e` |

## What it does

An ink model reads a surface volume: a stack of layers rendered at depths around a traced surface. Published segments are rendered in one layout, with the scroll's axis (+z) down the rows. A surface you trace yourself comes out at whatever angle its grid has, and `vc_render_tifxyz` turns a render by right angles only. The released `ink_9um` models were trained with right-angle turns and mirrors only, so a render turned by, say, 40 degrees is not what they saw (sources in the [log](../logs/2026-10-14-upright-before-ink.md)).

- `measure` reads the tifxyz mesh and gives the angle, whether the columns are mirrored, and whether the turn may be used at all (`applicable`). It looks at no ink map and no label.
- `apply` turns every layer of the render onto a larger canvas that holds the whole source.
- `back` takes the map made on the turned canvas back to the original canvas, so it lines up with your mesh and any labels.
- `check` tests the tool itself on planted turns, and can fail.

**What is shown about the gain, and what is not.** The numbers are model output on one trace of one scroll (PHerc0841), on pixels scored before.

| Model | As rendered | Upright | Sham (45 degrees past upright) | Upright minus sham |
| --- | ---: | ---: | ---: | --- |
| `ink_9um`, seed 42 | 0.618 | 0.874 | 0.661 (0.874 less 0.213) | +0.213 [0.078, 0.360] |
| Reader v2 | 0.851 | 0.911 | 0.872 | +0.039 [-0.005, 0.091], unclear |

Values are pixel AUC with 95 % intervals. For `ink_9um` the turn helped. For Reader v2 it is unclear, and its depth-reversed control rose from 0.476 to 0.709. No test on a second scroll has been published. So the turn is off by default in AutoPipeline (`ink.orient`), and you should compare your own model's map with and without it. A map made this way is still model output, not a reading.

## When to use it

- Before ink detection on a render of your own trace, when `measure` says `applicable`.
- To see whether a mesh is already in the published layout: `check --mesh M --require-standard`.

Do not use it:

- On a published segment: it is already upright.
- To find which side of the sheet is the written one, or the order of the layers: see [vc3d-orient](vc3d-orient.md).
- On a trace whose axis direction bends across the canvas: `measure` then reports a low consistency and says not to turn it.

## Quick start

```bash
python -m kit canvasorient check                      # the self-test first: exit 0
python -m kit canvasorient measure SURFACE.tifxyz --umbilicus UMBILICUS.json > measure.json
python -m kit canvasorient apply RENDER.zarr ANGLE OUT    # add --mirror when measure says "mirror": true
# run your ink model on OUT/layers.zarr; it writes MAP_TURNED.tif
python -m kit canvasorient back MAP_TURNED.tif OUT/transform.json MAP.tif
```

`SURFACE.tifxyz` is the mesh that was rendered, `UMBILICUS.json` the scroll's center line in the same voxels (without it, a circle fitted to the surface stands in, an estimate), `RENDER.zarr` the local surface volume, and `ANGLE` the `angle_deg` from `measure.json`. Turn only when `applicable` is true. Make the depth-reversed control map on the turned layers as well.

On a made-up cylinder piece with the axis planted at -40 degrees and a smooth made-up render (`synthetic_sheet`, 1 January 2027), it printed, in part:

```
measure: "phi_deg": -40.0239, "consistency": 0.9986, "mirror": false, "angle_deg": -40.0239, "applicable": true
apply:   "source_shape": [164, 188], "turned_shape": [247, 250], "sampler": "bilinear", "valid_px": 31186
back:    "shape": [164, 188], "dtype": "float32", "valid_px": 30832, "invalid_px": 0
```

One layer turned and taken back differed from the source by at most 0.96 gray levels (mean 0.22) away from the outer 2 pixels.

## Checks and controls

- **Self-check** (`check`; exit 1 when any part fails): planted turns of made-up cylinder sheets at six angles, each plain and mirrored, must come back within 0.5 degrees with the mirror flagged; a canvas turned 45 degrees too far, or with the sign flipped, must read at least 20 degrees off; a sheet lying across the axis must be refused; right angles must be exact copies; a smooth stack turned and taken back must stay within 2 gray levels.
- **It can fail.** The tests flip the sign of the angle, ignore the mirror, swap rows and columns, transpose the matrix or shift the center by half a pixel, and the self-check fails each time.
- **Published meshes.** On ten of them (PHerc0841 w00 and ag896, eight PHerc0139 windings) it read between -2.3 and 1.4 degrees, and planted turns came back within 1 degree (13 October 2026, [log](../logs/2026-10-14-upright-before-ink.md)).
- **Whether the turn helps an ink model** is not something this tool can check. The table above is the evidence there is.

Claim label: Model output, for the angles and the AUC values.

## Commands and options

### `python -m kit canvasorient measure`

```
usage: python -m kit canvasorient measure [-h] [--umbilicus UMBILICUS]
                                          [--render-scale RENDER_SCALE]
                                          [--min-consistency MIN_CONSISTENCY]
                                          [--min-vertical MIN_VERTICAL]
                                          surface
```

| Option | Default | Meaning |
| --- | --- | --- |
| `surface` | required | The tifxyz folder that was rendered: `meta.json` with `"scale": [sx, sy]` and `x.tif`, `y.tif`, `z.tif`, each a 2D grid of one shape, at least 3 x 3 |
| `--umbilicus UMBILICUS` | none | Umbilicus file (villa's text `z, y, x` lines, or JSON `[[z, y, x], ...]`, `[{"x", "y", "z"}, ...]` or `{"points"\|"control_points": [...]}`) in the mesh's voxel frame, for the normal vote that decides the mirror. Without it, kit fits a circle to the surface as the center (an estimate). A path that is not a file is parsed as umbilicus text and fails with a traceback (Failure modes) |
| `--render-scale RENDER_SCALE` | `1.0` | The render's scale against the grid, as `vc_render_tifxyz` uses it: the canvas is round(rows x r / sy) by round(cols x r / sx). It changes the reported `canvas` and `vertical`, not the angle |
| `--min-consistency MIN_CONSISTENCY` | `0.9` | Below this consistency (`MIN_CONSISTENCY`) the canvas is not applicable: +z points different ways across it |
| `--min-vertical MIN_VERTICAL` | `0.5` | Below this vertical (`MIN_VERTICAL`, voxels of z per canvas pixel, median over vertices) the canvas is not applicable: a sheet lying across the axis has no up |

There is no `--json`: `measure` always prints its JSON record.

### `python -m kit canvasorient apply`

```
usage: python -m kit canvasorient apply [-h] [--mirror] [--order {0,1}]
                                        render angle out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `render` | required | The rendered surface volume: a local zarr (an OME group whose level `0` is read, or a bare 3D array) or a `.npy` of shape (layers, H, W). The whole stack is loaded into memory. URLs are refused |
| `angle` | required | psi in degrees, `measure`'s `angle_deg`; wrapped into (-180, 180] |
| `out` | required | Output folder (created): `layers.zarr`, `valid.tif`, `transform.json` |
| `--mirror` | off | Mirror the columns before the turn; pass it when `measure` says `"mirror": true` |
| `--order ORDER` | `1` | Sampler: `0` nearest, `1` bilinear. Turns by a multiple of 90 degrees are exact copies whatever the order |

### `python -m kit canvasorient back`

```
usage: python -m kit canvasorient back [-h] map transform out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `map` | required | The map on the turned canvas, of exactly the transform's `turned_shape`: a `.npy` (squeezed to 2D), or a TIFF or gray PNG read with kit verify's reader |
| `transform` | required | The `transform.json` that `apply` wrote. Its `angle_deg`, `mirror`, `order`, `source_shape` and `turned_shape` are read, and the matrix is rebuilt from them |
| `out` | required | Output map of the original canvas's shape and the map's dtype: `.npy` if the name ends so, otherwise a zlib-compressed TIFF |

### `python -m kit canvasorient check`

```
usage: python -m kit canvasorient check [-h] [--mesh MESH]
                                        [--umbilicus UMBILICUS]
                                        [--require-standard] [--out OUT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--mesh MESH` | none (an empty list); repeatable | A real tifxyz to measure and to plant turns on; give it once per mesh. Planting is skipped (and recorded) for a grid whose two scales differ |
| `--umbilicus UMBILICUS` | none | Umbilicus file for every `--mesh`'s normal vote (the synthetic sheets use their own known axis) |
| `--require-standard` | off | Each `--mesh` must also read as the published layout (within 3 degrees, no mirror); for published segments |
| `--out OUT` | none | Also write the record to this JSON file |

## Python API

```python
from kit import canvasorient as co
m = co.measure("SURFACE.tifxyz", umbilicus="UMBILICUS.json")
if m["applicable"]:
    t = co.apply("RENDER.zarr", m["angle_deg"], "OUT", mirror=m["mirror"], measured=m)
    rec = co.back("MAP_TURNED.tif", "OUT/transform.json", "MAP.tif")
```

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `OrientError` | The module's error class (a `ValueError`) | Nothing | The command prints it as `error: MESSAGE` and exits 2 |
| `wrap(deg)` | float in (-180, 180] | Nothing | Standard library |
| `from_complex_angle(deg)` | float, `wrap(-deg)` | Nothing | Converts the angle of a complex-number fit (z = col + i row) to this module's convention |
| `read_tifxyz(path)` | `{"path", "xyz": (rows, cols, 3) float64 with NaN at holes, "valid": bool grid, "scale": [sx, sy]}` | `OrientError` for a missing or bad `meta.json` scale, an unreadable TIFF, or grids of different shapes or under 3 x 3 | Holes are VC3D's -1, NaN and negative points |
| `canvas_shape(grid_shape, scale, render_scale=1.0)` | `(H, W)` ints, each at least 1 | Nothing | `vc_render_tifxyz`'s canvas formula |
| `gradients(z, valid=None)` | `(gr, gc)` float arrays | `OrientError` without numpy | Central differences; NaN where a neighbor is missing |
| `measure_field(gr, gc, use=None, min_consistency=MIN_CONSISTENCY, min_vertical=MIN_VERTICAL)` | `{"vertices", "phi_deg", "consistency", "vertical", "spread_deg", "why"}` | `OrientError` without numpy | `phi_deg`, `consistency` and `vertical` are `None`, and `spread_deg` is absent, under 16 vertices (`MIN_VERTICES`); `why` lists what keeps it from applying |
| `measure_grid(xyz, valid, scale, render_scale=1.0, min_consistency=MIN_CONSISTENCY, min_vertical=MIN_VERTICAL)` | `measure_field`'s record plus `plane_phi_deg`, `plane_minus_phi_deg`, `grid`, `scale`, `render_scale`, `canvas` | `OrientError` without numpy | Gradients scaled to canvas pixels (`sy / r` per row, `sx / r` per column) |
| `measure_image(img, valid=None, min_consistency=MIN_CONSISTENCY, min_vertical=MIN_VERTICAL)` | `measure_field`'s record | `OrientError` without numpy | The direction in which any 2D field's values grow; the self-check uses it on turned z images |
| `normal_vote(path, umbilicus=None, centre_xy=None)` | `{"vote", "confidence", "outward_share", "centre", "layout", "rows"}`, or `{"vote": None, "confidence": "ambiguous", "error"}` | Nothing: the vote's own errors become `error` (cut to 300 characters) | Wraps `kit.vc3d_orient.orientation` |
| `decide(rec, vote, min_consistency=MIN_CONSISTENCY, min_vertical=MIN_VERTICAL)` | `rec` with `normal`, `mirror`, `angle_deg`, `applicable`, `why`, `thresholds`, `convention` | Nothing | `mirror` is true for an inward vote; `angle_deg` is phi, or -phi when mirrored; an ambiguous vote leaves both `None` |
| `measure(surface, render_scale=1.0, umbilicus=None, centre_xy=None, min_consistency=MIN_CONSISTENCY, min_vertical=MIN_VERTICAL)` | The `measure` record under Outputs | `OrientError` (bad tifxyz); `kit.vc3d_orient.OrientError` for an unparsable umbilicus | `umbilicus` is a file path or a list of control points; `centre_xy` an (x, y) axis |
| `plan_turn(source_shape, angle_deg, mirror=False, order=1)` | The transform record (`kind`, `version`, `angle_deg`, `mirror`, `order`, `source_shape`, `turned_shape`, `source_centre`, `turned_centre`, `matrix`, `inverse`, `convention`) | `OrientError` for an order not in (0, 1) or an empty canvas | Standard library. The turned canvas is the bounding box of the whole source canvas |
| `check_transform(t)` | The transform `plan_turn` gives for `t`'s angle, mirror, order and source | `OrientError` for a missing field or a `turned_shape` that does not follow | Guards `back` against a hand-edited transform |
| `positions(t, inverse=False)` | `(rows, cols)` float arrays: where each output pixel reads | `OrientError` without numpy | Turned canvas reads the source; with `inverse`, the source reads the turned canvas |
| `turn_stack(stack, t)` | `(array, valid mask, sampler name)` | `OrientError` for a stack that is not (layers, `source_shape`) | Sampler name is `exact copy`, `nearest` or `bilinear`; outside reads 0 (integers) or NaN (floats) |
| `turn_plane(plane, t, inverse=False, mask=None)` | `(array, valid mask, sampler name)` | `OrientError` for a plane of the wrong shape or a mask of another shape | `mask` False (or NaN) marks pixels without data; bilinear weights renormalize over the rest |
| `turned_valid(t, halo=True)` | bool array of `turned_shape` | `OrientError` without numpy | Pixels that read the source canvas; `halo=False` leaves out the 1 px halo (`HALO_PX`) |
| `back_map(plane, t)` | `(array of source_shape in the map's dtype, valid mask)` | `OrientError` for a map that is not `turned_shape` | Reads only turned pixels that show the source, so values in the empty corners never come back |
| `turn_grid(xyz, valid, t)` | `(xyz, valid)` of the turned grid | `OrientError` for the wrong shape | A grid turned as an image, holes grown by their neighbors; for square grid scales only (the mesh check) |
| `fit_angle(src, dst)` | `{"angle_deg", "mirror"}` | `OrientError` without numpy | Least-squares similarity on (row, col) points in this module's convention |
| `read_stack(path)` | (layers, H, W) numpy array | `OrientError` for an unreadable, remote or wrongly shaped zarr; `FileNotFoundError` for a missing `.npy` | Level `0` of a group, a bare array, or a `.npy` |
| `write_stack(dest, data, attrs=None)` | `dest` as a `Path` | `OrientError` without zarr | Deletes `dest` first; zarr format 2 OME group, array `0`, chunks (layers, 128, 128) |
| `read_map(path)` | 2D numpy array | `OrientError` for an unreadable or non-2D map | `.npy` squeezed, else kit verify's TIFF or PNG reader |
| `write_map(path, arr)` | `path` as a `Path` | `OrientError` without tifffile (for a TIFF) | `.npy` or a zlib TIFF; makes parent folders |
| `apply(render, angle_deg, out, mirror=False, order=1, measured=None)` | The transform record as written to `transform.json` (with `matrix` and `inverse`) | As `read_stack` and `apply_array` | `measured` (a `measure` record) is stored in `transform.json` |
| `apply_array(src, angle_deg, out, mirror=False, order=1, measured=None, source=None)` | As `apply` | `OrientError` for a stack that is not 3D | For a stack already in memory |
| `load_transform(path)` | The checked transform with the file's other fields | `OrientError` as `check_transform`; `FileNotFoundError` or `json.JSONDecodeError` for a missing or broken file | |
| `back(map_path, transform, out)` | `{"map", "out", "shape", "dtype", "valid_px", "invalid_px", "angle_deg", "mirror", "order"}` | As `read_map`, `load_transform`, `back_map`, `write_map` | `transform` is a path or a transform dict |
| `synthetic_sheet(alpha_deg, rows=41, cols=47, step=4.0, radius=300.0, axis=(500.0, 500.0), mirror=False, noise=0.3, seed=0)` | `(xyz, valid, scale)` | `OrientError` without numpy | A cylinder piece with +z along canvas direction `alpha_deg`; scale `1 / step` |
| `flat_sheet(rows=31, cols=31, step=4.0, noise=0.3, seed=0)` | `(xyz, valid, scale)` | `OrientError` without numpy | A sheet lying across the axis: no up |
| `write_tifxyz(path, xyz, scale)` | `path` as a `Path` | As `write_map` | float32 TIFFs, holes as -1, and `meta.json` |
| `canvas_z(xyz, valid, scale, render_scale=1.0)` | float array of the canvas shape | `OrientError` without numpy | z on the render canvas, bilinear in the grid, NaN at holes |
| `check_synthetic(tmp)` | list of records, each with `passes` | As `measure` | Writes its sheets under `tmp` |
| `check_round_trip(seed=0)` | dict with `passes` | `OrientError` without numpy | Positions, right angles, smooth round trip, fit conventions |
| `check_mesh(path, umbilicus=None, planted=(-63.75, 30.0, 90.0, 150.0))` | The mesh record under Outputs | As `measure` | |
| `self_check(meshes=(), umbilicus=None, require_standard=False)` | `{"synthetic", "round_trip", "meshes", "require_standard", "tolerances_deg", "convention", "passes"}` | As `measure` | What `check` runs |
| `build_parser(p)` | Nothing; adds the four actions to `p` | Nothing | Called by `kit/cli.py` |
| `cmd_canvasorient(args)` | Exit code: 0, 1 (a failed check) or 2 (`OrientError`) | Anything other than `OrientError` propagates (exit 1 with a traceback) | Prints the record as indented JSON |

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| tifxyz surface (`measure`, `check --mesh`) | A folder with `x.tif`, `y.tif`, `z.tif` (2D float grids of one shape, at least 3 x 3) and `meta.json` with `"scale": [sx, sy]` (two positive numbers) | Coordinates in voxels of the scan the render used. Holes: -1, NaN or any negative coordinate. TIFFs are read with tifffile, else kit's standard-library reader (no compression, LZW, deflate or PackBits; one sample per pixel). Use the exact tifxyz that was rendered (after flattening, the flattened one): the angle is of that grid's canvas |
| Umbilicus (optional) | villa's text lines `z, y, x`, or JSON `[[z, y, x], ...]`, `[{"x", "y", "z"}, ...]`, or an object with `points` or `control_points` | Same voxel frame as the mesh; read linear in z and constant past its ends, as villa's Umbilicus does |
| Render (`apply`) | Local zarr, level `0` of an OME group or a bare 3D array, or a `.npy`; shape (layers, H, W); any numeric dtype | H x W is the render's canvas. It need not equal `measure`'s `canvas` (a scaled or cropped render): the angle is the same, and the transform is built on the render's own shape |
| Map (`back`) | `.npy`, TIFF, or gray 8 or 16-bit PNG; 2D after squeezing; shape equal to `turned_shape` | Integer maps come back rounded and clipped to their dtype; float maps stay float |
| `transform.json` (`back`) | JSON written by `apply` | Needs `angle_deg`, `mirror`, `order`, `source_shape`, `turned_shape` |

Coordinates: canvas positions are (row, col) with rows going down. An angle t turns +row toward +col. phi = 0 is the published layout; phi = 90 means +z runs along +columns. Turned pixel b shows source pixel `c_s + M (b - c_t)` with M = R(psi), or F R(psi) with F = diag(1, -1) when mirrored; `c_s` and `c_t` are the canvases' centers ((H - 1) / 2, (W - 1) / 2). A direction phi on the source shows at phi - psi on the turned canvas (-phi - psi with the mirror), so psi = phi makes it upright. A turn by psi = 90 k equals numpy's `rot90(src, -k)` (after `fliplr` when mirrored).

## Outputs

Every action prints one JSON object (indented, on stdout).

`measure`:

| Field | Type | Meaning |
| --- | --- | --- |
| `surface` | str | The tifxyz path as given |
| `vertices` | int | Vertices with a gradient (valid neighbors on both sides) |
| `phi_deg` | float or null | Direction of +z on the canvas, degrees in (-180, 180]; null under 16 vertices |
| `consistency` | float or null | Length of the summed gradient over the sum of lengths, 0 to 1 |
| `vertical` | float or null | Median gradient length, voxels of z per canvas pixel (about 1 for a sheet containing the axis) |
| `spread_deg.p5`, `.p95` | float; absent under 16 vertices | 5th and 95th percentiles of each vertex's direction minus phi, degrees |
| `spread_deg.share_within_10` | float; absent under 16 vertices | Share of vertices within 10 degrees of phi |
| `plane_phi_deg` | float | The angle of a least-squares plane z ~ a row + b col, reported beside phi |
| `plane_minus_phi_deg` | float | Their difference, degrees |
| `grid`, `scale`, `render_scale`, `canvas` | list, list, float, list | Grid rows and columns, grid scale [sx, sy], the render scale, and the render canvas [H, W] |
| `normal` | object | The vote: `vote` (`outward`, `inward` or null), `confidence` (`clear` at 80 % of the voting area or more, `weak` at 65 % or more, else `ambiguous`), `outward_share`, `centre` (`umbilicus`, or `fitted circle (an estimate)`, with `, and an unreliable one` when the fit is poor), `layout`, `rows`; or `vote` null, `confidence` `ambiguous` and `error` |
| `mirror` | bool or null | True when the normal points inward: mirror the columns before the turn; null when the vote is ambiguous |
| `angle_deg` | float or null | psi, the turn for `apply`: phi, or -phi when mirrored |
| `applicable` | bool | True only with at least 16 vertices, consistency and vertical at their thresholds, and a vote that is not ambiguous (a `weak` vote counts) |
| `why` | list of str | Every reason it is not applicable; empty when it is |
| `thresholds` | object | `min_vertices` (16), `min_consistency`, `min_vertical` used |
| `convention` | str | The convention in words (`CONVENTION`) |

`apply` prints the transform record without `matrix` and `inverse`, and writes:

| File | What it holds |
| --- | --- |
| `OUT/layers.zarr` | The turned stack: a zarr format 2 OME group (`multiscales` 0.4, name `kit-canvasorient`, axes z, y, x), array `0` of shape (layers, `turned_shape`), the source dtype, chunks (layers, 128, 128). Group attribute `kit_canvasorient` holds `angle_deg`, `mirror`, `order`, `source_shape`, `turned_shape`, `source_sha256` |
| `OUT/valid.tif` | uint8, zlib TIFF of `turned_shape`: 255 where a turned pixel reads the source canvas (with its 1 px halo), 0 in the empty corners. Outside pixels hold 0 (integer renders) or NaN (float renders) |
| `OUT/transform.json` | The transform record below, with `matrix` and `inverse` |

| Field | Type | Meaning |
| --- | --- | --- |
| `kind`, `version` | str, int | `kit canvasorient transform`, `1` (`VERSION`) |
| `angle_deg`, `mirror`, `order` | float, bool, int | The turn as applied (angle wrapped, 6 decimals) |
| `source_shape`, `turned_shape` | [int, int] | The render's canvas and the turned canvas, pixels |
| `source_centre`, `turned_centre` | [float, float] | ((H - 1) / 2, (W - 1) / 2) of each |
| `matrix`, `inverse` | 2 x 2 lists | M (turned offset to source offset) and its inverse; only in the file |
| `convention` | str | As in `measure` |
| `source` | str | The render path as given |
| `sampler` | str | `exact copy`, `nearest` or `bilinear` |
| `layers` | int | Layers turned |
| `source_sha256`, `turned_sha256` | str | SHA-256 over each array's dtype, shape and bytes (not over the files) |
| `valid_px` | int | Pixels marked 255 in `valid.tif` |
| `zarr`, `valid` | str | Paths of the two files |
| `measured` | object | Only from the Python API with `measured` |

`back`: `map`, `out` (paths), `shape` (the source canvas), `dtype`, `valid_px` and `invalid_px` (pixels that did or did not get a value back; `invalid_px` is 0 for a transform from `apply`), and the transform's `angle_deg`, `mirror`, `order`.

`check`: `synthetic` (13 records: 12 planted sheets with `planted_deg`, `planted_mirror`, `phi_deg`, `mirror`, `angle_deg`, `applicable`, `upright_after_deg`, `wrong_plus_45_after_deg`, `sign_flipped_after_deg` where tested, `passes`; then the across-the-axis sheet with `vertical`, `applicable`, `why`, `passes`), `round_trip` (`positions_max_error_px`, `right_angles_exact`, `smooth_round_trip_max_levels`, `smooth_round_trip_mean_levels`, `back_fills_the_source_canvas`, `fit_angle_deg`, `complex_fit_angle_deg`, `passes`), `meshes` (per `--mesh`: `mesh`, `grid`, `phi_deg`, `consistency`, `vertical`, `plane_phi_deg`, `normal`, `mirror`, `applicable`, `why`, `standard_within_deg` (3.0), `standard`, `planted` (each `planted_deg`, `expected_deg`, `phi_deg`, `upright_after_deg`, `wrong_plus_45_after_deg`, `passes`), `planted_skipped` when the grid scale is not square, `passes`), `require_standard`, `tolerances_deg` (`synthetic` 0.5, `mesh_planted` 1.0, `published` 3.0, `wrong_at_least` 20.0), `convention`, `passes`.

| Exit code | Meaning |
| --- | --- |
| `0` | Done. For `check`, every part passed (and, with `--require-standard`, every mesh read standard). For `measure`, read `applicable`: exit 0 does not mean the canvas may be turned |
| `1` | `check` found a failing part (`"passes": false`); or an error the command does not catch, with a Python traceback (a missing `.npy` or `transform.json`, an unparsable umbilicus) |
| `2` | `error: MESSAGE` on stderr (an `OrientError`, see Failure modes), or a usage error from the argument parser |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument, such as `--order 3` | Check the command against Commands and options |
| `error: PATH: meta.json gives no grid scale (...)` | No `meta.json` in the folder, or it has no `scale` | Point at the tifxyz folder itself; VC3D writes `meta.json` beside the TIFFs |
| `error: PATH: meta.json scale [...] is not two positive numbers` | `scale` has fewer than two entries, or a zero, negative or infinite one | Fix `meta.json` |
| `error: PATH: x, y and z must be 2D grids of one shape, at least 3 x 3` | The three TIFFs differ in shape, or the grid is tiny | Use a complete tifxyz |
| `error: cannot read PATH/x.tif: ... (tifffile: ...)` | A TIFF is missing, or neither tifffile nor kit's reader can decode it | Check the files; install tifffile and imagecodecs |
| `PATH: truncated TIFF (...)`, `PATH: expected one sample per pixel, found N`, `PATH: compression NAME not supported`, `PATH: predictor N not supported for KIND` (inside a `cannot read` message) | kit's standard-library TIFF reader, used when tifffile fails, cannot read this TIFF | Install tifffile and imagecodecs |
| `numpy is required for kit canvasorient (it is in villa's environment)` | numpy is not installed | `python -m pip install numpy tifffile zarr`, or run in villa's environment |
| `error: zarr is required to write a surface volume` | `apply` without zarr | Install zarr |
| `error: tifffile is required to write a TIFF map (or name a .npy)` | Writing a TIFF without tifffile | Install tifffile, or name the output `.npy` |
| `error: tifffile is required (it is in villa's environment)` | Reading a TIFF map in `back` without tifffile | Install tifffile, or pass a `.npy` map |
| `error: cannot open PATH as zarr: ...` | The render path is not a zarr store | Fix the path; a `.npy` must end in `.npy` |
| `error: PATH: zarr group has no level '0'; levels: [...]` | An OME group without level `0` | Pass the array path inside the group, or a group with level `0` |
| `error: PATH: expected (layers, height, width), got shape (...)` | The zarr array is not 3D | Pass a surface volume |
| `error: kit layers reads local zarr only: over the network a chunk that answers 404 reads as fill_value with no error, and S3 sometimes answers 404 for chunks that exist (kit/s3retry.py). Fetch it first: python -m kit fetch PREFIX DEST` | `apply` was given a URL | Fetch the render first with `python -m kit fetch` |
| `error: PATH: expected (layers, height, width), got [...]` | A `.npy` render that is not 3D | Pass the stack, not one layer |
| `error: a stack of [...], not layers by the transform's source canvas [...]` | Python API: a stack that does not match the transform | Plan the turn on the stack's own shape |
| `error: a map of [...], not the turned canvas [...]` | `back` was given a map that is not `turned_shape`, such as a map of the original render | Run the model on `OUT/layers.zarr` and pass that map |
| `error: the transform has no FIELD` | `transform.json` lacks `angle_deg`, `mirror`, `order`, `source_shape` or `turned_shape` | Use the file `apply` wrote |
| `error: the transform's turned canvas [...] is not [...], what its angle and source canvas give` | `transform.json` was edited, or belongs to another turn | Use the file `apply` wrote for this render |
| `error: order is one of (0, 1) (nearest, bilinear)` | A transform or API call with another order | Use 0 or 1 |
| `error: source canvas [...] is empty` | A render or transform with a zero-sized canvas | Check the render |
| `error: a plane of [...], not the [...] this sampler was made for` | Python API: an internal sampler given a plane of another shape | Report it; the commands never do this |
| `error: a mask of [...] for a plane of [...]` | Python API: `turn_plane` with a mask of another shape | Pass a mask of the plane's shape |
| `error: cannot read PATH: ...` | `back`'s map is missing or unreadable | Fix the path; install imagecodecs for compressed TIFFs |
| `error: PATH: expected a 2D map, got shape (...)` | `back`'s map is a stack or color image | Pass one 2D map |
| `FileNotFoundError: ...` and a traceback, exit code 1 | A missing `.npy` render or map, or a missing `transform.json` | Fix the path |
| `kit.vc3d_orient.OrientError: umbilicus line 1: expected z, y, x` and a traceback, exit code 1 | `--umbilicus` names a file that does not exist (the path is then parsed as umbilicus text), or a text file that is not `z, y, x` lines | Fix the path or the file |
| `umbilicus has no points`, `umbilicus JSON needs an array, or a 'points' or 'control_points' array`, `umbilicus entry N lacks x, y or z`, `umbilicus entry N is neither [z, y, x] nor an object with x, y, z` (tracebacks, exit code 1) | A JSON umbilicus in a form kit does not read | Use one of the forms under Inputs |
| `"normal": {"vote": null, "confidence": "ambiguous", "error": "OrientError: ...: x, y and z grids differ in size"}` in `measure`'s output, `applicable` false | The normal vote could not run: the grids differ in size (also `grid_box ... holds no vertex of the ...`, `...: no vertex with valid neighbours to take a normal from`, or `no umbilicus or centre_xy given, and no centre to estimate from the surface: ...`) | Give `--umbilicus`; check the mesh for holes |
| `"applicable": false` with `why` naming `vertices with a gradient, under 16` | Too few valid vertices with neighbors | Use a larger trace |
| `"applicable": false` with `why` naming `vertical ... under 0.5` | z hardly changes along the sheet: it lies across the axis | Do not turn it; there is no up to find |
| `"applicable": false` with `why` naming `consistency ... under 0.9` | +z points different ways across the canvas | Do not turn it as one piece; ink it as rendered |
| `"applicable": false` with `why` naming `the grid normal's sign is ambiguous` | The vote is split (under 65 % either way) or failed | Give the scroll's umbilicus; a fitted circle on a small, nearly flat piece is weak |
| `check` prints `"passes": false`, exit code 1 | A self-check part failed: the module or numpy behaves differently here, or a `--mesh` is not applicable, misses its planted turns, or is not standard under `--require-standard` | Read which record has `"passes": false`; do not use the turn until it passes |
| `PATH: truncated TIFF (strip or tile N ends at byte B, the file has S)` | The file was not copied or written whole | Copy or render it again |

## How it works

1. **Read the mesh** (`read_tifxyz`): x, y and z grids, holes as NaN, the grid scale from `meta.json`.
2. **Gradients** (`measure_grid`): central differences of z along grid rows and columns, NaN where a neighbor is missing, scaled to canvas pixels by the render canvas formula (one canvas pixel down is `sy / r` grid rows, one to the right `sx / r` grid columns).
3. **phi, consistency, vertical** (`measure_field`): phi is the direction `atan2(sum gc, sum gr)` of the summed gradient vectors, so each vertex counts by its gradient's length; consistency is the summed vector's length over the sum of lengths; vertical is the median length. A least-squares plane z ~ a row + b col gives `plane_phi_deg` beside it. Thresholds: `MIN_VERTICES` 16, `MIN_CONSISTENCY` 0.9, `MIN_VERTICAL` 0.5.
4. **Normal vote** (`normal_vote`): `kit.vc3d_orient.orientation` votes, by area, whether the grid normal N = dP/dcol x dP/drow points away from the center line (the umbilicus, or a fitted circle). A proper turn keeps N's sign, so an inward normal means the columns are mirrored against the published layout.
5. **Decide** (`decide`): mirror = inward vote; psi = phi, or -phi after the mirror; applicable only when nothing in `why`.
6. **Plan the turn** (`plan_turn`): M = R(psi) (or F R(psi)), exact at multiples of 90 degrees; the turned canvas is the bounding box of the whole source canvas, so every source pixel has a place on it.
7. **Turn** (`apply`, `turn_stack`): one sampler for both directions, bilinear (`order` 1) or nearest (`order` 0); positions that land on whole pixels are copied exactly. Turned pixels within `HALO_PX` (1 pixel) outside the source read its edge; farther out they read 0 or NaN and are marked invalid in `valid.tif`. Integer results are rounded and clipped to the dtype.
8. **Back** (`back_map`): each source pixel reads the turned map at `c_t + M^-1 (a - c_s)` with the same sampler, using only turned pixels marked valid (bilinear weights renormalized over them). So nothing a model writes into the empty corners reaches the source canvas, and the halo makes sure every source pixel has a valid neighbor (the nearest is within 0.71 pixel).

The sign is easy to get wrong. A least-squares similarity fit on (row, col) points returns psi (`fit_angle`), while a fit on complex numbers z = col + i row returns -psi; `from_complex_angle` converts it, and the self-check pins both.

## Cost and time

Measured 16 October 2026 in a shared 4-core Intel Xeon (2.80 GHz) cloud container on made-up data: `measure` on a 41 x 47 grid 1.4 s; `check` 3.6 s; `apply` on a 28 x 2,048 x 2,048 uint8 render turned 37 degrees 48.7 s with 1.04 GB of memory; `back` of its 2,868 x 2,868 map 12.7 s with 0.93 GB.

## For agents

- **Command:** `check`, then `measure SURFACE --umbilicus U`, then `apply RENDER ANGLE OUT [--mirror]`, the ink model on `OUT/layers.zarr`, and `back MAP OUT/transform.json OUT_MAP`.
- **Parse:** the JSON on stdout: `applicable`, `angle_deg`, `mirror`, `why`; for `check`, `passes`.
- **Rerun:** safe; outputs are overwritten.
- **Success:** exit 0, `applicable` true before a turn, and `invalid_px` 0 after `back`.
- **Not a pass:** exit 0 from `measure` with `applicable` false; a better map without its depth-reversed control on the same turned layers.
- **Go-ahead:** Nothing.
- **Never:** call the map a reading or say letters were found.

## Tests

`python -m unittest tests.test_canvasorient` runs 31 tests in about 3 seconds (one skips, because it needs a record that is not in this repository): planted and mirrored sheets, refusals, exact right angles, the round trip, the commands, and the five sabotages above. Not covered: an ink model, a real render.

## History

- 2027-01-01: on public `main`, with this page (on top of `5e8af8e`). The code is that of `autopipeline-v0.1.12`, with five comments worded differently; one test no longer needs a module that is not in this repository.

## Related

- [vc3d-orient](vc3d-orient.md): which way a surface's normal points, used here to find a mirrored canvas.
- [auc](auc.md): score the map, with its reversed control, against published labels.
- [Log of 14 October 2026](../logs/2026-10-14-upright-before-ink.md): the tests behind the table.
- [autopipeline](autopipeline.md): runs the same turn when a plan sets `ink.orient`.
