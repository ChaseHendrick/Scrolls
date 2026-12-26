# meshqa: check a traced mesh or a surface prediction before trusting it

`python -m kit meshqa` runs four checks on tifxyz meshes and surface predictions: VC3D loader validity and stale bbox, a winding audit for sheet switches, junk prediction cubes, and on-prediction support against chance.

| Field | Value |
| --- | --- |
| Id | `meshqa` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit meshqa validity`, `python -m kit meshqa windaudit`, `python -m kit meshqa predcubes`, `python -m kit meshqa support`, `from kit import meshqa` |
| Code | `kit/meshqa.py`, `kit/_surfio.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_meshqa.py` |
| Needs | Python 3.10 or newer, numpy (every action; imported only when an action runs, so `--help` works without it). tifffile is optional: without it TIFFs are read by `kit/vc3d_io.py`'s standard-library reader (single-sample pages only), and `predcubes` cannot read a `.tif` cube. numcodecs for blosc, zstd or lz4 zarr chunks (the open-data volumes). No villa or VC3D build is needed |
| Runs on | Any CPU. On small synthetic inputs each action took 0.4 to 4 s of CPU (measured 2026-10-16, 4-core Xeon cloud container shared with other jobs; Cost and time has each) |
| Network | None for local inputs. With an `s3://` or `http(s)://` zarr (`predcubes LOCATION`, `support PREDICTION`), anonymous GET requests to that host through `kit/vc3d_audit.py`; `s3://BUCKET/KEY` is read as `https://BUCKET.s3.amazonaws.com/KEY` |
| Writes | Nothing by default (prints only). `validity --fix OUT`: a corrected copy of each tifxyz under OUT, built in a temporary folder `.NAME.*.meshqa-partial` beside OUT and renamed into place. `windaudit --png OUT.png`, `predcubes --csv FILE` and `--out FILE`: those files. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed: it reads local or public data and writes local files |
| Released | Public `main` since 2026-12-25. The same checks were already inside the public [AutoPipeline](autopipeline.md) releases since 2026-10-14 |
| License | `validity` is a port of [tifxyz-repair](https://github.com/Nieuwlaar/tifxyz-repair) (MIT, Copyright (c) 2026 tifxyz-repair contributors); `windaudit` and `predcubes` are ports of [ScrollFiesta](https://github.com/Hob3rMallow/scrollfiesta_public) (MIT, Copyright (c) 2026 Ben Kyles). Both notices are in the module's docstring and in [NOTICE](../../NOTICE). The rest is under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A traced surface is a tifxyz folder: three float grids `x.tif`, `y.tif` and `z.tif` giving each grid vertex's position in level-0 voxels of the scan it was traced on, a `meta.json`, and optionally a `mask.tif`. Before a surface is rendered or its ink map is read, it should be a surface VC3D (Volume Cartographer 3D, villa's segmentation app) will load as written, and it should stay on one papyrus sheet. `meshqa` gathers the checks for that. Three are ports of published tools and one is written from a villa pull request; the module docstring lists every deviation:

- **`validity`** (ported from tifxyz-repair, commit `4d6c98d`) says which vertices VC3D's loader keeps (`z <= 0`, `x == -1` and `mask.tif` below 255 are dropped, judged on the float32 values VC3D reads), whether `meta.json`'s stored bbox is stale (villa issue #1272: VC3D trusts a stored bbox, so a stale one silently drops the patch from bbox-filtered inputs), and the other sidecar checks. It also counts the vertices that the trim rule of `kit/vc3d_prep.py` (`trim_over_zero`) judges differently. `--fix OUT` writes a corrected copy; the source is never touched.
- **`windaudit`** (ported from ScrollFiesta's `wind_audit.c`, commit `bce8a65`) computes a winding coordinate `w = r / pitch - s theta / (2 pi)` about the umbilicus (the scroll's center line) at every vertex and flags mesh edges across which `w` jumps by about one turn: a radial short circuit between neighboring wraps, the signature of a sheet switch. It also prints a component table (faces, radius span, turns, topology) and split contacts.
- **`predcubes`** (ported from ScrollFiesta's `pred_reject.c`) rejects surface-prediction cubes that are a solid slab or hold no meshable component.
- **`support`** (written here from the description of villa PR #1906; volume-cartographer is GPL-3.0, so nothing is copied) gives the share of a trace's vertices that sit on its surface prediction, beside the same share for random points nearby (the chance rate) and, with `--shift`, for the trace moved along its normal.

A fifth action, `certify`, reports the cells that no check faults and the largest clean square. It has its own page: [certify](certify.md).

Every flagged edge or cube is a place to inspect, never a reading and never evidence about ink. `meshqa` does not repair a sheet switch, move a surface or render anything.

The thresholds are not calibrated here. `predcubes`'s are ScrollFiesta's, and `support`'s 0.4 and 0.1 defaults are PR #1906's starting points, from 65 eye-labeled patches with only 5 good ones (Community report).

## When to use it

- Before rendering or flattening any tifxyz, your own or a published one: `validity`, and `--fix` for a stale bbox.
- After a trace that spans a turn or more, with the scroll's umbilicus: `windaudit` for sheet switches.
- Before tracing on a surface prediction: `predcubes` over the region, to find blocks that are solid or empty.
- To ask whether a trace follows its prediction better than chance: `support --shift` with a shift of about half the sheet spacing.

Do not use it:

- To decide that a trace is on the right sheet from `windaudit` alone when the umbilicus is only estimated or the grid is coarse: a wrong axis or pitch also moves `dw`, so a good surface can fail and a fitted pitch can hide a wrong axis.
- On a spiral fit pushed through a learned deformation (villa's spiral fitting): its winding number is not `r / pitch` minus the angle, so `windaudit` measures the mismatch.
- To score ink: use [auc](auc.md) on a labeled segment, with its reverse-depth control.
- To check UV (flattened) coordinates for overlaps: use [uvgate](uvgate.md).
- To check transverse self-intersections: use VC3D's `vc_tifxyz_selfcross`.
- To compare neighboring segments with each other: use [stackcheck](stackcheck.md).

## Quick start

From the repository root, on synthetic spirals made with the test fixtures (a clean two-turn sheet, and the same sheet with rows 5 to 14 switched to the next wrap from column 300):

```bash
python -c "from tests.test_meshqa import spiral; spiral('/tmp/mq/clean'); spiral('/tmp/mq/switch', switch=(5, 15, 300))"
python -m kit meshqa validity /tmp/mq/clean
python -m kit meshqa windaudit /tmp/mq/clean --centre 500 400 --fail-on-local; echo "exit $?"
python -m kit meshqa windaudit /tmp/mq/switch --centre 500 400 --fail-on-local; echo "exit $?"
```

On a real mesh:

```bash
python -m kit meshqa validity MESH --json
python -m kit meshqa windaudit MESH --umbilicus UMBILICUS --fail-on-local --json
```

- `MESH`: a tifxyz folder (`x.tif`, `y.tif`, `z.tif`, `meta.json`).
- `UMBILICUS`: villa's umbilicus for the same scan and binning, as text lines `z, y, x` or JSON (`--umbilicus-scale` for another binning). `python -m kit centerline get SCROLL` writes one ([centerline](centerline.md)).

What the synthetic run printed (2026-12-25), shortened:

```
[   info] /tmp/mq/clean
  ...
  local gate: pass (0 full-turn fusions, 0 multi-turn skips, 0 broad fusions; 32035 of 32035 edges judged)
exit 0
    FULL-TURN fusions (|dw| in [0.7,1.3], the reliable count): 1030   grid rows [4, 15] cols [299, 552]
      #1 v edge grid [4, 300]->[5, 300] at (x 698, y 520, z 122)  r 221.7->241.7  dw=+1.00 len=20.6
  local gate: FAIL (1030 full-turn fusions, 0 multi-turn skips, 0 broad fusions; 32035 of 32035 edges judged)
exit 4
```

It worked when `validity` shows `info` (no warning or error) and the clean spiral passes the gate while the planted switch fails it at the switched block's edge. On a real mesh, read Checks and controls before trusting a pass.

## Checks and controls

Each action has a known-bad control in `tests/test_meshqa.py` that it must catch:

| Action | Known-bad control | Known-good control |
| --- | --- | --- |
| `validity` | A stale bbox, `z <= 0`, a masked block and a `y == -1` sentinel each give their finding | A patch with a fresh bbox gives no warning |
| `windaudit` | A planted sheet switch fails the gate with every flagged edge exactly one turn; a planted two- or three-wrap skip fails it on multi-turn skips | A clean spiral passes |
| `predcubes` | A solid 40-voxel slab is rejected | Two thin sheets are kept |
| `support` | A surface cut across windings warns; `--shift` moves the trace along its normal, and the moved copy must score lower by more than `--margin` (`shifted.caught`) | A surface that follows its sheet passes |

When the ports were made, in October 2026, they were also compared by hand with their sources: `windaudit` with the compiled `wind_audit.c` on 9 fixtures, and `predcubes` with the compiled `pred_reject.c` on 60 random volumes, with the same results. Those comparisons need the C sources and are not part of this repository's tests.

What to keep in mind on real data:

- **`windaudit` is only as good as its axis and pitch.** With an axis a few voxels off, `--pitch auto` can fit a wrong pitch and still not refuse, so a pass with an automatic pitch does not prove the axis right: compare `pitch.value` with the expected wrap spacing. A `--pitch` about 1.4 times or more above the real spacing would hide a switch. Where a component spans at least one turn, the audit compares your pitch with the one the grid winds at, and a pitch that is plainly too large gives NOT CHECKED. On a crushed or wavy sheet, or with an axis off the core, that comparison can find nothing, and a pitch that is too large then still passes. On a surface of under one turn it cannot be made at all. So the pitch you give must be right. When no edge lies outside the core radius the gate judged nothing: it says NOT CHECKED and does not pass. `--pitch auto` needs a component that spans at least one turn.
- **`support` thresholds are not validated.** PR #1906 reported good patches at 44.8 to 62.7 % and swirl patches at 25.9 to 34.8 % over a background near 20 % (Community report), from 5 good patches. A `--shift` that lands on a sheet, or inside one, cannot fail; the tool says so in `reasons`.
- **Validation scope.** The tests are synthetic. No accuracy on real scrolls is claimed.

Claim label: Model output, for every flag, share and verdict these actions give; every threshold quoted from ScrollFiesta or PR #1906 is a Community report.

## Commands and options

Errors from any action print `kit meshqa ACTION: MESSAGE` on stderr and exit 2 (a bad input or option) or 1 (a file the system cannot read or write).

### `python -m kit meshqa validity`

```
usage: python -m kit meshqa validity [-h] [--json] [-v] [--fix OUT]
                                     [--strip-bbox] [--bake-invalid]
                                     [--overwrite]
                                     paths [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | One or more tifxyz folders, or folders searched (sorted walk, not into a found tifxyz) for every folder holding `x.tif`, `y.tif` and `z.tif` |
| `--json` | off | Print one JSON list, a record per patch, instead of text |
| `--verbose` | off | `-v`: also print info findings (valid fraction, missing bbox) in the text |
| `--fix OUT` | none | Write a corrected copy: OUT itself for one patch given by its own path, `OUT/NAME` for each of several patches given by their paths, `OUT/RELATIVE/PATH` for patches found under a folder. Only `meta.json`'s bbox changes (recomputed as VC3D would, written with indent 4 and a trailing newline); an absent bbox is not added. The source is never modified |
| `--strip-bbox` | off | With `--fix`: remove the bbox field instead of recomputing it (VC3D then computes it on load) |
| `--bake-invalid` | off | With `--fix`: also write -1 into x, y and z of every vertex VC3D drops (z <= 0, masked), so readers with other validity rules agree |
| `--overwrite` | off | With `--fix`: replace an existing OUT that is empty, or a tifxyz folder that holds nothing but `x.tif`, `y.tif`, `z.tif`, `mask.tif` and `meta.json` (never a link). A folder with any other file, such as layers or notes, is refused. The old OUT is deleted only once the new copy is in place |

### `python -m kit meshqa windaudit`

```
usage: python -m kit meshqa windaudit [-h] (--umbilicus FILE | --centre X Y)
                                      [--umbilicus-scale UMBILICUS_SCALE]
                                      [--pitch PITCH] [--pitch-table CSV]
                                      [--handedness {auto,1,-1}]
                                      [--merge-tol MERGE_TOL]
                                      [--split-wtol SPLIT_WTOL]
                                      [--split-gap SPLIT_GAP]
                                      [--no-split-audit]
                                      [--core-pitches CORE_PITCHES]
                                      [--min-faces MIN_FACES]
                                      [--local-span-tol LOCAL_SPAN_TOL]
                                      [--fail-on-local] [--top TOP]
                                      [--list LIST] [--png OUT.png]
                                      [--overwrite] [--json]
                                      surface
```

| Option | Default | Meaning |
| --- | --- | --- |
| `surface` | required | The tifxyz folder to audit |
| `--umbilicus FILE` | none | villa's umbilicus: control points as text lines `z, y, x` or JSON, evaluated as `kit.vc3d_orient.centre_at` does (linear between points, constant past the ends). One of `--umbilicus` and `--centre` is required. A path that is not a file is parsed as umbilicus text |
| `--centre X Y` | none | A fixed axis position in level-0 voxels instead of an umbilicus (the source's `--umb-x` and `--umb-y`) |
| `--umbilicus-scale UMBILICUS_SCALE` | `1.0` | Multiply every umbilicus coordinate, for an umbilicus annotated in another binning |
| `--pitch PITCH` | `auto` | Voxels between wraps, or `auto`: the pitch and handedness that make the winding phase most concentrated, searched from 2 to 400 voxels (`PITCH_RANGE`). Auto needs a component spanning at least 1 turn (`AUTO_PITCH_MIN_TURNS`) and a concentration of at least 0.4 (`MIN_CONCENTRATION`) |
| `--pitch-table CSV` | none | A measured pitch table, lines `r,pitch[,count]` (`#` comments and leading header lines skipped; 1 to 4,096 knots; pitch at least 0.25). Turns are the integral of `dr / pitch(r)`, constant past the ends. With `--pitch auto` the scalar pitch (used only for the core radius) is the table's pitch at the median radius |
| `--handedness HANDEDNESS` | `auto` | `auto`, `1` or `-1`: the sign `s` in `w = r / pitch - s theta / (2 pi)`. Auto takes the fitted sign, or with a given pitch the sign of higher concentration when the grid spans at least half a turn (`AUTO_HAND_MIN_TURNS`), else 1 as in the source |
| `--merge-tol MERGE_TOL` | `0.4` | An edge whose `abs(dw)` is above this many turns is a merger (`MERGE_TOL`) |
| `--split-wtol SPLIT_WTOL` | `0.25` | Largest `abs(dw)` of a split contact: two vertices of different components on the same turn (`SPLIT_WTOL`) |
| `--split-gap SPLIT_GAP` | `14.0` | Largest distance in voxels between the two vertices of a split contact, and the spatial hash's cell (`SPLIT_GAP`) |
| `--no-split-audit` | off | Skip the split-contact search |
| `--core-pitches CORE_PITCHES` | `3.0` | Core radius in pitches (`CORE_PITCHES`): an edge with an end inside it is counted as core, kept out of the histogram and the full-turn count, where the source calls the count unreliable |
| `--min-faces MIN_FACES` | `64` | Smallest component, in faces, that the broad-fusion test considers (`MIN_FACES`) |
| `--local-span-tol LOCAL_SPAN_TOL` | `0.0` | Broad-fusion gate in turns: a wholly outer component whose unwrapped phase span exceeds it fails the gate. 0 turns the test off |
| `--fail-on-local` | off | Exit 4 when the local gate fails (any full-turn fusion, any multi-turn skip, or a broad fusion when `--local-span-tol` is on) or judged nothing (NOT CHECKED: no edge outside the core, or a pitch that does not fit the grid). Without it the exit code is 0 whatever the gate says |
| `--top TOP` | `25` | Components in `component_table`, and component pairs in `splits.top` (`TOP`) |
| `--list LIST` | `200` | Flagged edges kept in `mergers.listed`, full-turn first, then outer, then by `abs(dw)`; the text shows the first 8 full-turn ones from this list |
| `--png OUT.png` | none | Write a grid-sized 8-bit PNG: 0 off the mesh, 60 mesh, 140 an end of a core merger, 200 of an outer merger, 255 of a full-turn edge |
| `--overwrite` | off | Replace an existing `--png` file. Without it an existing file is refused. An input file is always refused |
| `--json` | off | Print the report as JSON instead of text |

### `python -m kit meshqa predcubes`

```
usage: python -m kit meshqa predcubes [-h] [--level LEVEL]
                                      [--box Z0 Z1 Y0 Y1 X0 X1] [--cube CUBE]
                                      [--threshold THRESHOLD]
                                      [--max-cubes MAX_CUBES] [--csv FILE]
                                      [--out FILE] [--overwrite] [--json]
                                      location
```

| Option | Default | Meaning |
| --- | --- | --- |
| `location` | required | The surface prediction: a zarr folder or URL (`s3://` or `https://`, read with `kit.vc3d_region.Volume`), or one cube as `.npy` or `.tif` (z, y, x) |
| `--level LEVEL` | `0` | Pyramid level of a zarr to read; ignored for `.npy` and `.tif` |
| `--box Z0 Z1 Y0 Y1 X0 X1` | none | Region in voxels of that level, ends excluded; default the whole array. Every cube of the absolute grid that meets the box is scored whole |
| `--cube CUBE` | `128` | Cube edge in voxels on the absolute grid (`CUBE`, the source's); at least 3. Cubes cut by the array's edge are scored as they are and marked `partial` |
| `--threshold THRESHOLD` | none | Foreground is value at or above T, compared in the volume's own type; default any nonzero voxel, as the source. 128 is the tracer's surface test |
| `--max-cubes MAX_CUBES` | `512` | Refuse when more cubes meet the box than this |
| `--csv FILE` | none | Write per-cube statistics (columns under Outputs); cubes that errored are left out |
| `--out FILE` | none | Write the ids of rejected cubes, one per line |
| `--overwrite` | off | Replace an existing `--csv` or `--out` file. Without it an existing file is refused. An input file is always refused |
| `--json` | off | Print the report as JSON instead of one line per cube |

### `python -m kit meshqa support`

```
usage: python -m kit meshqa support [-h] [--level LEVEL]
                                    [--threshold THRESHOLD] [--within WITHIN]
                                    [--stride STRIDE]
                                    [--background BACKGROUND]
                                    [--dilate DILATE] [--seed SEED]
                                    [--shift SHIFT] [--min-share MIN_SHARE]
                                    [--margin MARGIN]
                                    [--cache-chunks CACHE_CHUNKS] [--strict]
                                    [--json]
                                    surface prediction
```

| Option | Default | Meaning |
| --- | --- | --- |
| `surface` | required | The tifxyz folder. Its validity here is finite, `x != -1` and `z > 0`; `mask.tif` is not read |
| `prediction` | required | The surface-prediction zarr (folder, `s3://` or `https://`) of the same scan as the mesh |
| `--level LEVEL` | `0` | Prediction level to sample; vertex coordinates stay level 0 and are mapped to the level by its scale |
| `--threshold THRESHOLD` | `128` | A sample is on the prediction at value at or above T (`SUPPORT_THRESHOLD`, the tracer's own test); PR #1906 counts any nonzero, which is `--threshold 1` |
| `--within WITHIN` | `0` | A vertex is on when any nearest-voxel sample at integer offsets up to D voxels along its normal reads at least T; with D above 0 only vertices with a grid normal (all four neighbors valid) are sampled |
| `--stride STRIDE` | `1` | Sample every Nth row and column of the grid |
| `--background BACKGROUND` | `2000` | Random background points in the vertices' bounding box dilated by `--dilate` and clipped to the volume (`SUPPORT_BG_POINTS`); 0 turns the background off, and then it adds no warning |
| `--dilate DILATE` | `64` | Background box margin in voxels (`SUPPORT_BG_DILATE`) |
| `--seed SEED` | `42` | Seed of the random generator for the background points, their directions and the vertex sample when more than 200,000 vertices (`SUPPORT_MAX_POINTS`) are valid (`SUPPORT_SEED`) |
| `--shift SHIFT` | `0.0` | Also score the surface moved this many voxels along its normal, against the unmoved share on the same vertices: a control that should score lower. Use about half the sheet spacing, and more than `--within` plus half the sheet thickness |
| `--min-share MIN_SHARE` | `0.4` | Warn when the support is under this share (`SUPPORT_MIN_SHARE`); within 0 and 1 |
| `--margin MARGIN` | `0.1` | Warn when the support is not more than this above the background, and count the shift control caught only when the unmoved share beats the moved one by more than this (`SUPPORT_MARGIN`); within 0 and 1 |
| `--cache-chunks CACHE_CHUNKS` | `2048` | Decoded prediction chunks kept in memory |
| `--strict` | off | Exit 3 when the verdict is `warn` |
| `--json` | off | Print the report as JSON instead of text |

## Python API

```python
from kit import meshqa
findings = meshqa.validate_patch(meshqa.load_patch("MESH"))
rep = meshqa.wind_audit("MESH", umbilicus="umbilicus.json", pitch="auto")
```

`kit/meshqa.py` (numpy is imported inside each function; `MeshQAError` subclasses `ValueError`):

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `MeshQAError()` | An exception | Nothing | Every refusal of `meshqa`; the command prints it and exits 2 |
| `PitchFitError(message, reason)` | An exception, a `MeshQAError` | Nothing | `--pitch auto` fitted no pitch; `reason` is `"span"` (under a turn of unwrapped angle), `"concentration"` (a turn or more that follows no one spiral) or `"range"` (the best pitch lies at an end of the search range). Pickles and copies with its reason |
| `is_tifxyz_dir(path)` | bool | Nothing | True when `x.tif`, `y.tif` and `z.tif` are files in it |
| `find_patches(root)` | Sorted list of `Path` | Nothing | root itself when it is a tifxyz, else every tifxyz under it; tifxyz folders do not nest |
| `read_tiff_page(path)` | `(array, planar_separate)` | `MeshQAError` for a TIFF with no pages or cut short; tifffile or reader errors | The first page only, as libtiff's `TIFFOpen` reads. A file cut short is refused |
| `vc3d_float(np, arr)` | float32 array | Nothing | The values VC3D's `to_float` reads (`static_cast<float>`) |
| `mask_pass(np, m)` | bool array | Nothing | VC3D's per-pixel mask test: value at least 255 by type, never for int8 or bool, else the first byte |
| `Patch(path, x, y, z, meta=None, meta_error=None, mask=None, mask_planar=False, read_errors=None, dtypes=None)` | A patch | Nothing | `.valid` is VC3D's loader validity; `.mask_valid()` gives `(mask validity or None, how VC3D uses the mask)`; `.points()` stacks x, y, z |
| `load_patch(path, load_mask=True)` | `Patch` | `MeshQAError` without numpy | Read failures are kept in `read_errors` with an empty grid, never raised |
| `compute_bbox(patch)` | `([min x, min y, min z], [max x, max y, max z])` or None | Nothing | Over valid, finite vertices |
| `parse_meta_bbox(meta)` | `(low, high)` or None | Nothing | None when absent or malformed |
| `check_files(patch)` | List of findings | Nothing | `tif-read`, `meta-parse` |
| `check_grid_consistency(patch)` | List of findings | Nothing | `grid-shape`, `grid-empty`, `grid-dtype`, `mask-shape` |
| `check_vertices(patch)` | List of findings | Nothing | `no-valid-vertices`, `nan-vertices`, `partial-sentinel`, `valid-fraction` |
| `check_meta_fields(patch)` | List of findings | Nothing | `meta-format`, `meta-scale`, `meta-voxelsize` |
| `check_bbox(patch)` | List of findings | Nothing | `bbox-malformed`, `bbox-missing`, `bbox-stale` (tolerance `BBOX_TOLERANCE` 1e-3 voxels) |
| `validate_patch(patch)` | List of findings | Nothing | All five checks in order (`ALL_CHECKS`) |
| `worst_severity(findings)` | `"error"`, `"warning"`, `"info"` or `"ok"` | Nothing | `"ok"` only for an empty list |
| `trim_rule_valid(patch)` | bool array | Nothing | `(X, Y, Z != -1) & X > 0`, the rule of `kit/vc3d_prep.py` `trim_over_zero` |
| `compare_trim_rule(patch)` | The `trim_rule` dict under Outputs, or None | Nothing | None when the grids are unreadable or differ in shape |
| `repair_plan(patch, strip=False)` | `(new meta or None, change text or None)` | Nothing | Only the bbox changes; an absent bbox is not added |
| `fix_copy(src, out, strip=False, bake=False, overwrite=False)` | `{"source", "out", "change", "baked_vertices"}` | `MeshQAError` for an unsafe or existing OUT or unreadable grids; `OSError` | Built in a temporary folder and renamed into place. If the swap fails, the old copy is put back; if that fails too, it is kept and the error names its path |
| `fix_targets(out, pairs)` | List of target paths | `MeshQAError` for colliding targets or one that is, lies in or contains a source | `pairs` is `[(root, patch)]` |
| `run_validity(args)` | Exit code | `MeshQAError` | The `validity` action |
| `ScalarPitch(pitch)` | A pitch gauge | Nothing | `turns_at(r) = r / pitch` |
| `PitchTable(rows, path=None)` | A pitch gauge | `MeshQAError` for 0 or over 4,096 knots, a bad knot or duplicate radii | `PitchTable.load(path)` reads the CSV; `pitch_at`, `turns_at`, `dturns` |
| `Axis(points=None, centre=None, label='')` | The scroll axis | `MeshQAError` unless exactly one of points and center | `centre(np, z)` gives `(x, y)` arrays |
| `union_min(np, n, eu, ev)` | int64 array of roots | Nothing | Connected components; each node's root is its component's smallest node |
| `estimate_pitch(np, rad, thu, comp, ncomp, prange=PITCH_RANGE, samples=PITCH_SAMPLES)` | `{"pitch", "handedness", "concentration", "other_handedness", "span_turns", "samples", "range"}` | `PitchFitError` | Uses at most 8,000 vertices (`PITCH_SAMPLES`), seed 0 |
| `wind_audit(surface, umbilicus=None, umbilicus_scale=1.0, centre=None, pitch='auto', pitch_table=None, handedness='auto', merge_tol=MERGE_TOL, split_wtol=SPLIT_WTOL, split_gap=SPLIT_GAP, split_audit=True, core_pitches=CORE_PITCHES, min_faces=MIN_FACES, local_span_tol=0.0, top=TOP, list_limit=200, png=None, overwrite=False)` | The windaudit report under Outputs | `MeshQAError` (including `PitchFitError`); `OSError` writing the PNG | What the command runs |
| `format_wind(rep, top=TOP)` | str | Nothing | The text the command prints |
| `run_windaudit(args)` | Exit code (0 or 4) | `MeshQAError` | The `windaudit` action |
| `erode6(np, src)` | `(eroded mask, survivors)` | Nothing | Six-neighbor erosion; out of bounds is background |
| `largest_cc6(np, fg, idx=None)` | int | Nothing | Largest 6-connected foreground component |
| `axis_rect_scan(np, fg, idx, axis)` | `(fraction of slices, longest run)` | Nothing | Slices whose largest 4-connected component is a filled rectangle |
| `pred_reject(vol, threshold=None)` | The per-cube statistics under Outputs | `MeshQAError` for an array that is not a non-empty 3D array | The source's `PredReject_is_garbage` |
| `cube_boxes(shape, box, cube=CUBE)` | List of `[[z0, z1], [y0, y1], [x0, x1]]` | Nothing | Cubes of the absolute grid meeting the box, cut by the array's edge |
| `cube_id(b)` | str such as `z00000_y00000_x00128` | Nothing | |
| `pred_cubes(location, level=0, box=None, cube=CUBE, threshold=None, max_cubes=512)` | The predcubes report under Outputs | `MeshQAError` for a bad cube size, an unopenable location, an empty box or too many cubes; `OSError` | A cube that fails to read gets an `error` field instead of statistics |
| `format_cube(c)` | str | Nothing | One text line |
| `run_predcubes(args)` | Exit code (0 or 1) | `MeshQAError`, `OSError` | The `predcubes` action |
| `surface_support(X, Y, Z, vol, level=0, threshold=SUPPORT_THRESHOLD, within=0, stride=1, background=SUPPORT_BG_POINTS, dilate=SUPPORT_BG_DILATE, seed=SUPPORT_SEED, shift=0.0, min_share=SUPPORT_MIN_SHARE, margin=SUPPORT_MARGIN, max_points=SUPPORT_MAX_POINTS)` | The support report under Outputs (without the two paths) | `MeshQAError` for bad numbers, no valid vertex or no normal; `kit.vc3d_region.RegionError` for an unreadable chunk | `vol` is a `kit.vc3d_region.Volume` |
| `run_support(args)` | Exit code (0 or 3) | `MeshQAError`, `OSError` | The `support` action |
| `build_parser(p)` | The parser | Nothing | Adds the five actions to `p` (certify's from `kit/certify.py`) |
| `cmd_meshqa(args)` | Exit code | Nothing for `MeshQAError`, `CertifyError` and `OSError`, which it prints | What `python -m kit meshqa` runs |

`kit/_surfio.py`, the file rules that `meshqa`, `certify`, `flatcheck`, `windstack`, `traceqa`, `predaudit` and `cubescore` share:

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `OutputError()` | An exception | Nothing | An output path that must not be written; a `ValueError` |
| `same_file(a, b)` | bool | Nothing | One file by any name: links are resolved and hard links count |
| `check_outputs(outputs, inputs, overwrite=False)` | None | `OutputError` | Called before any work. Refuses an output that is a file of an input (for a tifxyz its five files, for a zarr anything in it), is given twice, is a folder or a link, has no folder to go in, or exists while `overwrite` is false. URLs are skipped |
| `blocks_cut(path, offsets, counts)` | bool | `OSError` | True when a TIFF strip or tile ends past the end of the file |

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| tifxyz surface | A folder with `x.tif`, `y.tif`, `z.tif` (2D grids, one value per vertex), `meta.json`, optional `mask.tif` | Coordinates are (x, y, z) in level-0 voxels of the volume the mesh was traced on. Any sample type is read and converted to float32 as VC3D does (a non-float32 grid is a `grid-dtype` warning). Invalid vertices are -1, or have `z <= 0`. `mask.tif`: page 0, channel 0; at grid size or an integer multiple of it (block decimation: one failing pixel kills its vertex), any other size is ignored as VC3D ignores it |
| `meta.json` | JSON object | `format` should be `"tifxyz"`, `scale` two positive numbers, `bbox` `[[min x, min y, min z], [max x, max y, max z]]` |
| Umbilicus | villa's text (`z, y, x` per line) or JSON | Same scan and binning as the mesh, or `--umbilicus-scale` |
| Pitch table | CSV `r,pitch[,count]` | Radius and pitch in voxels |
| Surface prediction | OME-Zarr or bare zarr array (z, y, x), local or remote, sharded zarr v3 supported; or `.npy`/`.tif` for `predcubes` | uint8 with 128 or more on the sheet in villa's predictions. `.npy` files are memory-mapped, not loaded |

Size limits: `predcubes` refuses more than `--max-cubes` cubes (512). `validity` and `windaudit` read a whole surface into memory; memory was not measured.

## Outputs

### `validity`

Text: one line `[STATUS] PATH` per patch, its warning and error findings (info too with `-v`), the trim-rule comparison, and with `--fix` the copy written. With `--json`, a list with one record per patch:

| Field | Type | Meaning |
| --- | --- | --- |
| `path` | str | The patch folder |
| `status` | str | Worst severity: `error`, `warning`, `info` (a clean patch: its valid-fraction finding) or `ok` (no finding at all) |
| `findings[].check` | str | `tif-read`, `meta-parse`, `grid-shape`, `grid-empty`, `grid-dtype`, `mask-shape`, `no-valid-vertices`, `nan-vertices`, `partial-sentinel`, `valid-fraction`, `meta-format`, `meta-scale`, `meta-voxelsize`, `bbox-malformed`, `bbox-missing`, `bbox-stale`, or `internal` (an unexpected exception for that patch) |
| `findings[].severity`, `.message` | str | The severity and the text |
| `findings[]` extra fields | varied | `file`; `shapes`; `dtype`; `count`; `valid`, `total`; `scale`; `key`, `value`; for `bbox-stale`: `max_drift` (voxels), `per_axis_drift` (6 numbers), `stored`, `recomputed`, `frac_outside` (share of valid vertices outside the stored box) |
| `trim_rule` | object or null | `rule`, `vertices`, `vc3d_valid`, `trim_valid`, `disagree`, `vc3d_only` (`total`, `y_sentinel`, `x_not_positive`), `trim_only` (`total`, `z_not_positive`, `masked`), `mask` (how VC3D uses `mask.tif`: `absent`, `applied at grid size`, `decimated ...`, `ignored ...`) |
| `fix` | object | Only with `--fix`: `source`, `out`, `change` (null when the bbox was already right), `baked_vertices`; or `error` |

| Exit code | Meaning |
| --- | --- |
| `0` | Every patch read with no error finding (warnings allowed) |
| `1` | A patch has an error finding, or a `--fix` copy failed; also an `OSError` |
| `2` | A path does not exist or holds no tifxyz (the others are still checked), a fix-only flag without `--fix`, a refused `--fix` target, or a usage error |

The exit code judges the source patches, not the copies: a `--fix` run that repairs a stale bbox still exits 1.

### `windaudit`

Text: the axis, pitch and handedness, the merger counts and `abs(dw)` histogram of outer edges, up to 8 full-turn edges, broad fusions (when on), the component table, split contacts and the local gate. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `surface`, `axis`, `gauge` | str | Inputs as used |
| `pitch` | object | `source` (`auto (grid)`, `given`, `table at the median radius`), `value` (voxels), and with auto `auto`: `pitch`, `handedness`, `concentration` (0 to 1), `other_handedness`, `span_turns`, `samples`, `range` |
| `handedness` | object | `value` (1 or -1), `source` |
| `merge_tol`, `split_wtol`, `split_gap`, `core_radius` | float | Settings; `core_radius` in voxels |
| `grid` | [int, int] | Rows and columns |
| `valid_vertices`, `non_finite_dropped`, `mesh_vertices`, `valid_without_quad` | int | Loader-valid vertices, those dropped for non-finite values, vertices on a quad of four valid ones, and valid vertices on no quad |
| `faces`, `components`, `row_runs`, `unique_edges` | int | Triangles (two per quad), connected components, row runs unwrapped, edges audited |
| `mergers.outer`, `.core`, `.outer_edges`, `.outer_fraction` | int, int, int, float | Mergers outside and inside the core, outer edges, and their ratio |
| `mergers.histogram` | object | Outer-edge counts by `abs(dw)`: `<0.40 (ok)`, `0.40-0.70`, `0.70-1.30 (~1 turn)`, `1.30-2.30 (~2)`, `>2.30` |
| `mergers.mean_len`, `.mean_dr`, `.outer_mean_len` | float | Mean length and radial step of outer mergers, and mean length of all outer edges, in voxels |
| `mergers.full_turn`, `.full_turn_rows`, `.full_turn_cols` | int, [int, int], [int, int] | Full-turn fusions (outer, `abs(dw)` 0.70 to 1.30) and the grid rows and columns their ends span |
| `mergers.listed[]` | list | Up to `--list` edges: `kind` (`h`, `v`, `d`), `a`, `b` (grid row and column), `xyz` (midpoint), `r` (radii), `dw`, `length`, `outer`, `full_turn` |
| `mergers.boundary_edges` | int | Edges on one face only |
| `broad_fusion` | object | `enabled`, `tol`, `components`, `faces`, `max_span` (turns) |
| `component_table[]` | list | Per component, largest first: `rank`, `faces`, `face_pct`, `r_min`, `r_max`, `r_span`, `turns`, `phase_span`, `z_min`, `z_max`, `rows`, `cols`, `vertices`, `edges`, `boundary_loops`, `boundary_irregular_vertices`, `euler_chi`, `genus`, `full_turn_fusions`, `broad_fusion` |
| `splits` | object | `enabled`, `pairs`, `component_pairs`, `top[]` (`a`, `b`, `pairs`, `min_gap`, `mean_gap`, `representative` with `grid`, `xyz`, `r`, `dw`). A proximity count, not a missing-seam count |
| `gate` | object | `verdict` (`pass`, `FAIL` or `NOT CHECKED`), `checked` (bool: at least one edge was judged, with a pitch that fits), `edges_judged`, `pitch_of_grid` (the pitch the grid winds at when yours does not fit it, else null), `local_failed` (true unless the verdict is `pass`), `full_turn_fusions`, `multi_turn_skips` (outer edges with `abs(dw)` above 1.30; also `mergers.multi_turn`), `broad_fusions` |
| `png` | str or null | The PNG written |
| `note` | str | The reminder that a flagged edge is a place to inspect |

| Exit code | Meaning |
| --- | --- |
| `0` | Audited; the gate may still have failed or judged nothing (read `gate.verdict`) unless `--fail-on-local` was given |
| `1` | An `OSError` |
| `2` | A refusal: no pitch fitted, a bad axis, unreadable grids, a bad option, an output that may not be written |
| `4` | With `--fail-on-local`: the local gate failed, or nothing could be judged |

### `predcubes`

Text: one line per cube (`cube_id`, foreground count, largest component, fill, interior fraction and count, thickness, rectangle axis, fraction and run, reason, `[partial]`), then a summary on stderr: `scan: N cubes -> R REJECT (S slab, E empty), K keep, X err`. With `--json`: `location`, `shape` (z, y, x), `box`, `cube`, `threshold` (`nonzero` or the number), `counts` (`cubes`, `reject`, `reject_slab`, `reject_empty`, `keep`, `error`), `note`, and `cubes[]`:

| Field | Type | Meaning |
| --- | --- | --- |
| `cube_id` | str | `zZZZZZ_yYYYYY_xXXXXX`, the cube's corner in voxels of the level |
| `box` | list | `[[z0, z1], [y0, y1], [x0, x1]]` |
| `partial` | bool | Cut by the array's edge |
| `n_vox`, `fg_count`, `largest_cc` | int | Voxels, foreground voxels, largest 6-connected component |
| `fill_frac` | float | Foreground share |
| `interior_count`, `interior_frac` | int, float | Foreground left after 2 erosions, and its share of the foreground |
| `max_thickness` | int | Erosion passes survived plus one (at most 16 passes) |
| `rect_axis`, `rect_frac`, `max_rect_run` | int, float, int | The axis with the longest run of rectangle slices, its share of slices and the run |
| `verdict`, `empty` | int | 1 reject, 0 keep; 1 when rejected as empty |
| `reason` | str | `reject: solid slab`, `reject: empty (no meshable component)`, `keep: thin (low erosion interior)`, `keep: not a persistent rectangle` |
| `error` | str | Instead of the statistics, when the cube could not be read |

`--csv` columns: `cube_id`, `verdict`, `fill_frac`, `interior_frac`, `interior_count`, `max_thickness`, `rect_axis`, `rect_frac`, `max_rect_run`, `reason`, `largest_cc`, `empty`, `partial` (fractions to 4 decimals). `--out`: rejected cube ids, one per line.

| Exit code | Meaning |
| --- | --- |
| `0` | Every cube scored |
| `1` | A cube could not be read (`counts.error` above 0), or an `OSError` such as a missing `.npy` |
| `2` | A refusal: bad cube size, a box outside the array, too many cubes, an unreadable input, an output that may not be written |

### `support`

Text: `support SHARE (ON/POINTS, N outside the volume), background SHARE over N points[, moved S vx: SHARE (unmoved SHARE on the same vertices)]: VERDICT`, then one line per reason. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `points_sampled` | int | Vertices sampled |
| `threshold`, `within`, `level` | number | Settings |
| `surface` | object | `points` (sampled inside the volume), `outside`, `on`, `share` (rounded to 4 decimals; `on / points` is exact) |
| `background` | object | `points`, `share` (null when not measured), `box_xyz` (the dilated box, x, y, z), `seed`, then `outside` and `on`, or `unavailable` (why it was not measured) |
| `shifted` | object | Only with `--shift`: `points`, `outside`, `on`, `share`, `shift`, `unshifted_share`, `unshifted_points`, `caught` (the unmoved share beats the moved one by more than `--margin`) |
| `margin_above_background` | float | Support minus background, when both exist |
| `min_share`, `margin` | float | Settings |
| `verdict` | str | `pass` or `warn` |
| `reasons` | list of str | Why it warned |
| `chunks_read`, `chunks_absent` | int | Prediction chunks decoded, and absent ones read as the fill value |
| `surface_path`, `prediction` | str | The inputs |

| Exit code | Meaning |
| --- | --- |
| `0` | Measured (a `warn` too, without `--strict`) |
| `1` | An `OSError` |
| `2` | A refusal: bad option, an unreadable grid, unopenable prediction, missing level, no valid vertex, an unreadable chunk |
| `3` | With `--strict`: the verdict is `warn` |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument, such as `windaudit` without `--umbilicus` or `--centre` | Check the command against Commands and options |
| `kit meshqa needs numpy (pip install numpy, or run it in villa's environment)` | numpy is not installed | Install numpy |
| `error: path does not exist: PATH`, exit code 2 | A `validity` path is wrong | Fix the path; the other paths are still checked |
| `error: no tifxyz patches under PATH`, exit code 2 | No folder under PATH holds `x.tif`, `y.tif` and `z.tif` | Point at a tifxyz folder or its parent |
| `PATH: TIFF has no pages` | An empty or broken TIFF | Re-export the grid; `validity` reports it as `tif-read` |
| `x.tif unreadable: MeshQAError: expected a 2-D grid, got shape (...)` | A coordinate TIFF that is not one 2D page | Write one 2D float32 grid per file |
| `--strip-bbox, --bake-invalid and --overwrite act only with --fix OUT` | A fix-only flag without `--fix` | Add `--fix OUT` or drop the flag |
| `--fix writes a separate copy: OUT must be neither SRC, inside it, nor around it` | OUT is the source, inside it or contains it | Choose an OUT apart from the patch |
| `PATH: cannot fix a patch whose grids do not read (...)` | A grid is unreadable or the shapes differ | Fix the grids first; the record's `fix.error` holds this |
| `OUT exists; pass --overwrite to replace it` | OUT is already there | Add `--overwrite`, or choose another OUT |
| `OUT: --overwrite replaces only an empty folder or a tifxyz folder (not a link)` | OUT is a link, a file or a folder that is not a tifxyz | Choose another OUT |
| `OUT: --overwrite would delete other files in it (NAMES); move them, or choose another OUT` | OUT is a tifxyz folder with other files in it, such as layers or notes | Move them, or choose another OUT |
| `OUT: the new copy was not put in place (REASON); the old one is kept in PATH` | The swap failed and the old copy could not be put back | Move PATH back to OUT yourself |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link; `mask.tif` and `meta.json` of a surface count too. `--overwrite` does not change this | Give another path |
| `FILE: given for two outputs` | Two outputs name one file | Give each its own path |
| `FILE: is a folder, not a file to write` | The output path is a folder | Give a file name |
| `FILE: is a link; give the file itself` | The output path is a symbolic link | Give the real path |
| `FILE: its folder does not exist` | The folder of the output is missing | Make it first |
| `--fix: PATCH_A and PATCH_B would both be written to TARGET` | Two patches map to the same target name | Give the parent folder instead, so targets keep their relative paths |
| `--fix: TARGET is, lies inside or contains a source patch; choose an OUT apart from the patches` | OUT overlaps the sources | Choose an OUT outside every source |
| `umbilicus: umbilicus line 1: expected z, y, x` | The `--umbilicus` file is missing (its path is then parsed as text) or not villa's format | Check the path and format |
| `give an umbilicus or a fixed center` | `wind_audit` called with both or neither | Pass exactly one |
| `pitch table needs 1 to 4096 knots` | An empty or oversized pitch table | Give 1 to 4,096 rows |
| `pitch table: bad knot r=R pitch=P (finite, pitch >= 0.25)` | A non-finite value or a pitch under 0.25 voxels | Fix the row |
| `pitch table: duplicate radii` | Two rows share a radius | Merge them |
| `CSV: cannot parse pitch table line '...'` | A row that is not `r,pitch` after the first data row | Fix the row |
| `--pitch is a number of voxels or auto, not '...'` | `--pitch` is neither a number nor `auto` | Give voxels or `auto` |
| `--pitch must be positive and finite` | `--pitch` is 0, negative, infinite or not a number | Give a positive pitch |
| `--merge-tol must be positive and finite` (also `--split-wtol`, `--split-gap`, `--umbilicus-scale`) | A value of 0 or less, or not finite | Use a positive value |
| `--core-pitches must be finite and not negative` (also `--local-span-tol`) | A negative or non-finite `--core-pitches` or `--local-span-tol` | Use 0 or more |
| `local gate: NOT CHECKED (no edge lies outside the core radius of R voxels; check --pitch, --core-pitches and the axis)` | The core radius, `--core-pitches` times the pitch, covers the whole surface | Check the pitch and the axis, or lower `--core-pitches` |
| `local gate: NOT CHECKED (the pitch of P voxels does not fit this grid, which winds at about Q; check --pitch and the units)` | `--pitch` or `--pitch-table` is over 1.3 times the spacing of the wraps in the grid | Give the right pitch, in level-0 voxels |
| `handedness is auto, 1 or -1` | `wind_audit` called with another value | Use one of those |
| `PATH: {'x.tif': ...}` | A grid could not be read (`windaudit`) | Check the folder |
| `PATH: x, y and z grids differ in shape` | Grids of different sizes | Re-export the tifxyz |
| `PATH: a HxW grid has no quads` | A grid with one row or column | Nothing to audit |
| `PATH: no quad of four valid vertices` | No valid quad anywhere | Check validity first |
| `AXIS: the axis is not finite at z Z; check the umbilicus or --centre` | A NaN in the umbilicus or `--centre`; refused because NaN radii would pass the gate | Fix the axis |
| `--pitch auto needs a component spanning at least 1 turn of unwrapped angle about the axis; this grid spans S. Give --pitch (voxels between wraps)` | The patch covers under a turn about the axis (`PitchFitError` reason `span`) | Give `--pitch`, or accept that the audit cannot fit a pitch here |
| `--pitch auto: the best pitch (P voxels) leaves a winding concentration of C (under 0.4); the grid does not follow one spiral about this center. Check the umbilicus, or give --pitch` | A turn or more that follows no one spiral (reason `concentration`): a crushed sheet, an axis off the core, a deformed fit | Check the axis; a given pitch will then flag the mismatch, not switches |
| `--pitch auto: the best pitch (P voxels) lies at the edge of the search range (2 to 400), so none was found. Check the umbilicus (x and y swapped?), or give --pitch` | The search found no pitch inside its range (reason `range`) | Check the axis, or give `--pitch` |
| `--cube must be at least 3 voxels` | `--cube` under 3 | Use 128, the source's size |
| `LOCATION: cannot open as zarr (...)` | `predcubes` or `support` cannot open the zarr | Check the path or URL |
| `LOCATION: cannot read as .npy (REASON)`, `LOCATION: cannot read as TIFF (REASON)`, where REASON may be `a page lies past the end of the file: cut file?` | The cube file is cut, empty or of another kind | Write it again |
| `N of M sampled vertices lie outside the prediction volume, more than half: the share speaks for the rest only` | `support`: the surface and the prediction hardly overlap | Check that both are of one scan |
| `LOCATION level L: expected a 3-D array, got shape (...)` (or `LOCATION: expected a 3-D array, got shape (...)`) | The prediction is not a 3D volume | Give the volume, not a slice |
| `reading a .tif cube needs tifffile` | tifffile is missing | Install tifffile, or save the cube as `.npy` |
| `the box [...] does not meet the array (shape z, y, x [...])` | `--box` outside the array | Check the box against the level's shape |
| `N cubes of C voxels meet the box; narrow --box or raise --max-cubes (now M)` | Too many cubes | Narrow the box, or raise `--max-cubes` knowing the time |
| `a prediction cube is a non-empty 3-D array, got shape (...)` | `pred_reject` given an array that is not 3D | Pass a 3D array |
| `--margin must be within [0, 1], got V` (also `--min-share`) | A share outside 0 to 1 | Use a share |
| `--stride must be 1 or more, got V` (also `--background`, `--within`, `--dilate` with 0) | A count or distance out of range | Use a valid number |
| `background and within must be 0 or more, stride 1 or more, and dilate a finite number of voxels, 0 or more` | `surface_support` called with bad numbers | Fix the arguments |
| `threshold and shift must be finite` | A NaN or infinite threshold or shift | Use finite numbers |
| `level L is not in the prediction (N levels)` | `--level` beyond the pyramid | Use a level the zarr has |
| `the surface has no valid vertices` | Every vertex is invalid for `support` | Check the mesh |
| `no valid vertex has a grid normal (all four neighbors valid)` | With `--within` or `--shift`, no vertex has four valid neighbors | Use a denser mesh, or `--within 0` without `--shift` |
| `x.tif unreadable: MeshQAError: a strip or tile runs past the end of the file (cut file?)` | A TIFF was not copied whole | Copy it again |
| `kit meshqa ACTION: [Errno 2] No such file or directory: ...`, exit code 1 | A missing `.npy` or `.tif` cube | Fix the path |

## How it works

**validity.** Each grid is read from its first TIFF page and converted to float32. A vertex is valid when `x != -1`, not `z <= 0` (a NaN z stays valid, as in VC3D), and, when `mask.tif` is usable, every mask pixel of its block passes VC3D's per-type test (value at least 255, `MASK_RETAIN_THRESHOLD`). The bbox is recomputed over valid finite vertices and compared with the stored one at a tolerance of 1e-3 voxels (`BBOX_TOLERANCE`, villa #1272's). Deviations from tifxyz-repair (first page only, float32 judgment, mask by type, `--bake-invalid`, the trim-rule comparison) are listed in the module docstring.

**windaudit.** The mesh is the one `vc_tifxyz2obj` writes: a quad of four valid vertices gives two triangles, so the edges are the grid's horizontal and vertical neighbors plus one diagonal per quad. For each vertex, `r` and `theta` are taken about the axis at its z. Theta is unwrapped along rows and then across rows by breadth-first search over row runs. Across an edge u to v, `dw = turns(r_u, r_v) - s * wrap(theta_v - theta_u) / (2 pi)`, with turns `dr / pitch` or the integral of `dr / pitch(r)`. An edge is a merger when `abs(dw)` is over `--merge-tol`; outer edges (both ends at radius at least `--core-pitches` times the pitch) with `abs(dw)` from 0.70 to 1.30 (`FULL_TURN`) are full-turn fusions, the source's reliable count. The gate fails on any full-turn fusion, on any multi-turn skip (an outer edge with `abs(dw)` above 1.30; the source does not gate on these), or on a broad fusion when `--local-span-tol` is on. With no outer edge at all it is NOT CHECKED. So it is when a given pitch is over 1.3 times the one that the search below finds on a grid of at least one turn, and either has a concentration under 0.4 (`MIN_CONCENTRATION`) or that one fits clearly better (0.8 or more). Topology per component is `V - E + F = 2 - 2g - b`. Split contacts use the source's spatial hash with its 96-entry chain scan (`SPLIT_SCAN`). `--pitch auto` scans pitches from 2 to 400 voxels in 0.3 % steps and both handednesses for the most concentrated `exp(2 pi i (r / p - s theta_u / 2 pi))` on up to 8,000 vertices, then refines within 0.4 %; radial scatter biases the pitch upward by about `12 (sd / p)^2 / U^2` for a radial sd over U unwrapped turns (derived and checked on synthetic spirals only). Not ported: the source's axial-section local-shortcut audit and seam repair.

**predcubes.** Per cube: foreground is nonzero (or at least `--threshold`). Under 500 voxels in the largest 6-connected component (`MIN_CC_SIZE`) is empty. Otherwise the cube is a solid slab when at least 0.50 of the foreground (`GARBAGE_INTERIOR_FRAC`) and at least 2,000 voxels (`GARBAGE_INTERIOR_MIN`) survive 2 six-neighbor erosions (`GARBAGE_ERODE_R`), and on some axis at least 0.20 of slices (`GARBAGE_RECT_FRAC`) with a run of 12 (`GARBAGE_RECT_RUN`) have a largest 4-connected component covering at least 0.10 of the slice (`GARBAGE_RECT_AREA_FRAC`) and filling at least 0.75 of its bounding box (`GARBAGE_RECT_FILL`). Thresholds keep their float32 values. They were calibrated by ScrollFiesta on 3 June 2026 on 128-voxel PHerc0139 cubes, 4 garbage cubes against one dense tangle (Community report), and are not recalibrated here.

**support.** Vertices (every `--stride`, at most 200,000 drawn with `--seed`) are looked up at the nearest voxel of the prediction level, searching up to `--within` voxels along the grid normal (central differences). The background is `--background` uniform points in the vertices' bounding box dilated by `--dilate` and clipped to the volume, each searching along a random direction. Warnings: more than half of the sampled vertices outside the volume; support under `--min-share`; support not more than `--margin` above the background (#1906's `noBetterThanChance`); with `--shift`, a moved copy not caught while the support passes `--min-share`. Verdicts use exact fractions; displayed shares are rounded.

## Cost and time

Measured 2026-10-16 in a 4-core Xeon cloud container (lscpu: 2.80 GHz) shared with other jobs, so wall time ran 2 to 9 times CPU time; CPU time (user plus system) is the steadier number. Synthetic inputs only:

| Run | Input | CPU time | Wall time |
| --- | --- | --- | --- |
| `validity`, two patches | 20 x 30 grids | 0.45 s | 2.0 s |
| `windaudit`, auto pitch | 20 x 553 grid, 11,060 vertices, 32,035 edges | 4.1 s | 11.7 to 16.2 s |
| `predcubes` | 64 x 64 x 192 `.npy`, 3 cubes of 64 | 0.5 s | 2.0 s |
| `support --shift 12` | 64 x 64 grid on a 96^3 zarr | 0.5 s | 1.7 s |

On 2026-12-25 the test file took 38 s of wall time. Times and memory on full published windings were not measured. Everything runs on CPU.

## For agents

- **Command:** `python -m kit meshqa validity MESH --json`; `python -m kit meshqa windaudit MESH --umbilicus UMBILICUS --fail-on-local --json`; `python -m kit meshqa support MESH PRED.zarr --shift HALF_SPACING --strict --json`; `python -m kit meshqa predcubes PRED.zarr --box Z0 Z1 Y0 Y1 X0 X1 --json --csv FILE`.
- **Parse:** validity: each record's `status` and its `error` findings; windaudit: `gate.verdict`, `gate.edges_judged`, `mergers.full_turn`, `pitch.value` and `pitch.auto.concentration`; support: `verdict`, `reasons`, `surface.share`, `background.share`, `shifted.caught`; predcubes: `counts` and each cube's `verdict` and `reason`.
- **Rerun:** Every action refuses an output path that is one of its inputs, before any work. `--png`, `--csv`, `--out` and `validity --fix` refuse an existing output unless `--overwrite` is given, so a rerun needs a new path or that flag. `--fix --overwrite` refuses a folder that holds other files. The copy holds everything that the source folder holds, so a source with other files, such as layers, can be fixed to a new OUT only. If the command is killed during the swap, the old surface is in `.NAME.*.meshqa-partial/old` beside OUT; move it back.
- **Success:** validity exit 0; windaudit exit 0 with `--fail-on-local` (4 means the gate failed or judged nothing); support exit 0 with `--strict` (3 means warn); predcubes exit 0 with `counts.error` 0.
- **Not a pass:** a windaudit pass with `pitch.source` `auto (grid)` whose pitch is far from the expected wrap spacing (a wrong axis can fit a wrong pitch); a gate that reads NOT CHECKED; a `PitchFitError`, which leaves the surface unaudited; a support pass without `--shift`, or with `shifted.caught` false.
- **Go-ahead:** Nothing for the checks. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** call a flagged edge a proven sheet switch, a support share a reading, or any result evidence of ink or letters; run `validity --fix` with OUT inside a source.

## Tests

```bash
python -m unittest tests.test_meshqa -v
```

68 tests, synthetic fixtures only: VC3D's loader rules (z, sentinels, NaN, mask at grid size and decimated, other mask sizes, first page and channel, sample types, float32 judgment), the trim-rule comparison, stale bbox and every `--fix` path (copy, bake, strip, overwrite, no partial copy, restore on a failed swap, several patches, unsafe targets), the standard-library reader without tifffile; the winding audit on clean, switched and two- and three-wrap skipped spirals, handedness, a wrong pitch, pitch tables, umbilicus against fixed center, a non-finite axis, split contacts, core edges, unwrapping, holes, OBJ vertex order, both auto-pitch refusals and the CLI with PNG; ScrollFiesta's eight cube cases, float32 ties, thresholds, labeling against scipy, zarr and `.npy` round trips; `support` pass, warn, background and shift rules. They do not run on real meshes, remote zarrs or the compiled C sources.

## History

- 2026-12-25: first version on public `main` (added after `c98cf21`), from the copy in AutoPipeline 0.1.12. New here: outputs never replace an input, or an existing file without `--overwrite`; a gate that judged no edge does not pass; cut TIFFs are refused with or without tifffile; `support` warns when most of the surface lies outside the prediction. Its `crop` action is not included; `certify` has [its own page](certify.md).

## Related

- [autopipeline](autopipeline.md): the release whose acceptance stage runs `validity` and `windaudit`.
- [certify](certify.md): the `certify` action, the largest clean square of a trace.
- [planted](planted.md): makes surfaces with a planted switch, skip or merger to try `windaudit` on.
- [stackcheck](stackcheck.md): compares neighboring segments; `meshqa` looks at one surface.
- [tifxyz](tifxyz.md): area, holes, folds and stretch of one tifxyz.
- [uvgate](uvgate.md): overlap checks in UV.
- [vc3d-io](vc3d-io.md): the TIFF reader used when tifffile is missing.
