# certify: the cells of a trace that no check faults, and its largest clean square

`python -m kit meshqa certify` marks every cell of a traced surface that fails a check (hole, fold, crossing, rival trace, steep against the prediction), reports the largest square with no failing cell, and can score the raw scan for fiber texture along the sheet.

| Field | Value |
| --- | --- |
| Id | `certify` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit meshqa certify`, `from kit import certify` |
| Code | `kit/certify.py` |
| Tests | `tests/test_certify.py` |
| Needs | Python 3.10 or newer, numpy. tifffile is optional: without it TIFFs are read by `kit/vc3d_io.py`. numcodecs for blosc, zstd or lz4 zarr chunks (the open-data volumes) |
| Runs on | Any CPU. 0.8 to 5.7 s of CPU time on small made-up surfaces (measured 2026-10-16); see Cost and time |
| Network | None for local inputs. With an `s3://` or `http(s)://` zarr for `--prediction` or `--ct`, anonymous GET requests to that host |
| Writes | Nothing by default (prints only). `--fail-map OUT.tif`: that file. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25. The same checks were already inside the public [AutoPipeline](autopipeline.md) releases since 2026-10-14 |
| License | The fold test and the fiber score are ports of MIT-licensed code, Copyright (c) 2026 Giovanni Pellerano ([source](https://github.com/evilaliv3/vesuvius-challenge-pipeline)): the notice is in the module's docstring and in [NOTICE](../../NOTICE). The rest is under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A trace can be good in one part and wrong in another. `certify` says which part no check faults, so that a render or a reading can be limited to it. It works on a tifxyz folder (three grids of x, y and z), where a cell is one grid vertex. A cell fails for any of these reasons:

- **Hole:** VC3D's loader would drop the vertex.
- **Fold:** the same surface lies about one winding spacing away along the cell's normal, with the opposite side up: the trace turned back over itself onto the next winding. A winding that simply runs past one full turn also overlaps itself, with the same side up; that is reported and does not fail, unless you ask with `--fold-rule any`.
- **Crossing:** a surface you give with `--compare` passes through the sheet there. A parallel neighbor is not a crossing.
- **Rival:** a competing trace you give with `--rival` crosses the sheet there, and agrees at least as well with the `--compare` surfaces.
- **Steep:** the sheet runs more than 25 degrees against the surface prediction you give with `--prediction`, over a large enough patch.

It then reports the largest square of cells with no failure, in cells and, with `--voxel-um`, in mm. With `--ct` it also gives a fiber score: how much of the raw scan's texture along the sheet has the period of papyrus fibers.

The method follows Giovanni Pellerano's article "An Automatic Patch Based Unwrapping Pipeline Applied to PHerc. 0826" and its published code. The deviations are listed in the module docstring.

A certificate means that these checks passed and nothing more. The article itself shows that they can certify a surface that runs through air. It is not a reading and says nothing about ink. Status is Experimental because no threshold here has been validated on real traces with known faults.

## When to use it

- To choose the part of a trace to render or to compare with another trace.
- To see where a trace crosses its published neighbors.
- To compare traces of one region by their largest clean square.

Do not use it:

- As proof that a trace is on the right sheet: a clean trace of the wrong sheet passes. Use [meshqa](meshqa.md) `windaudit` and `support` too.
- To check the flattening: use [flatcheck](flatcheck.md) and [uvgate](uvgate.md).
- To check a stack of neighboring segments: use [stackcheck](stackcheck.md).

## Quick start

On two made-up planes from the test file, the second standing across the first:

```bash
python - <<'EOF'
from tests.test_certify import plane, write_patch
for name, P in (("flat", plane(60, 60)), ("across", plane(60, 40, origin=(100, 140, 60), u=(1, 0, 0), v=(0, 0, 1)))):
    write_patch("/tmp/ce/" + name, P[..., 0], P[..., 1], P[..., 2])
EOF
python -m kit meshqa certify /tmp/ce/flat --pitch 14 --voxel-um 9
python -m kit meshqa certify /tmp/ce/flat --pitch 14 --voxel-um 9 --compare /tmp/ce/across
```

What it printed (2026-12-25), the last lines of each:

```
  certified square: 60 cells, 1.08 mm
  crossing with across: 180 cells
  certified square: 38 cells, 0.684 mm
```

It worked when the plane alone is certified whole and the crossing plane cuts the square down. On a real mesh:

```bash
python -m kit meshqa certify MESH --pitch PITCH --voxel-um VOXEL_UM --compare NEIGHBOR --json
```

- `MESH`: a tifxyz folder. `PITCH`: voxels between windings at the mesh. `VOXEL_UM`: the level-0 voxel size in um. `NEIGHBOR`: one or more published surfaces next to the mesh.

## Checks and controls

Each check has a made-up case in `tests/test_certify.py` that must fail it and one that must not: a hairpin fold and a small fold under the area limit, a winding past one turn, a transverse sheet and a parallel one, a rival with more and with less agreement, a sheet steep against its prediction, and stripes against noise for the fiber score.

Limits you should know:

- **It does not test whether the surface crosses itself;** give the surface itself to `--compare`, or use `vc_tifxyz_selfcross`. Without `--compare`, no crossing is tested at all.
- **A surface that jumps between sheets can still be certified.** Use [meshqa](meshqa.md) `windaudit` for that.
- **What was not tested is said:** `fold: NOT TESTED` when the surface is under 3 pitches across, `steep: NOT TESTED` when the prediction is flat or empty around every point, and `NAME does not come near this surface` for a compared or rival trace.
- **Fold cells fail only together:** when the folded area of the whole surface is under 16,384 square voxels, no cell fails for a fold. The counts are still in the output.
- **The fiber score is a texture check, not a test that the surface lies on its sheet.** A surface moved off its sheet but parallel to it still cuts along fibers. No bar is assumed; `--fibre-bar` sets your own.
- **The thresholds are the article's or ours,** and are not recalibrated for tifxyz grids. The tests are synthetic, and no accuracy on real scrolls is claimed.

Claim label: Model output, for every cell, square and score; the article's thresholds are a Community report.

## Commands and options

### `python -m kit meshqa certify`

```
usage: python -m kit meshqa certify [-h] --pitch PITCH [--voxel-um VOXEL_UM]
                                    [--compare TIFXYZ [TIFXYZ ...]]
                                    [--rival TIFXYZ [TIFXYZ ...]]
                                    [--prediction LOC] [--a2-stride A2_STRIDE]
                                    [--ct LOC] [--fibre-step-mm FIBRE_STEP_MM]
                                    [--fibre-on {certified,valid}]
                                    [--fibre-bar FIBRE_BAR]
                                    [--fold-rule {hairpin,any}]
                                    [--square-mm SQUARE_MM]
                                    [--fail-map OUT.tif] [--overwrite]
                                    [--json]
                                    surface
```

| Option | Default | Meaning |
| --- | --- | --- |
| `surface` | required | The tifxyz folder to certify; a cell is a grid vertex, holes are VC3D's loader validity |
| `--pitch PITCH` | required | Voxels between windings at the surface, used by the fold test and rival regions |
| `--voxel-um VOXEL_UM` | none | Level-0 voxel size in um: needed for squares in mm, `reaches`, and the fiber score |
| `--compare TIFXYZ ...` | none (an empty list) | Surfaces any crossing with which fails a cell; they also adjudicate rival crossings. A parallel surface one pitch away, or a coincident trace of the same sheet, is not a crossing |
| `--rival TIFXYZ ...` | none (an empty list) | Competing traces: at a crossing the surface loses the cells when it agrees less than the rival with the `--compare` surfaces (both lose on a tie, and every crossing cell is lost with no `--compare`) |
| `--prediction LOC` | none | Surface prediction, zarr (local or URL) or `.npy` (z, y, x): turns on the steep test |
| `--a2-stride A2_STRIDE` | `1` | Grid stride of the steep test; the cluster size of 101 counts points at this stride |
| `--ct LOC` | none | Raw scan, zarr (local or URL) or `.npy` (z, y, x): turns on the fiber score (needs `--voxel-um`) |
| `--fibre-step-mm FIBRE_STEP_MM` | `0.03745` | Resampling step of the fiber windows in mm (`FIBRE_STEP_MM`), where white noise scores the source's 0.0293 |
| `--fibre-on FIBRE_ON` | `certified` | Draw fiber windows inside the certified cells, or `valid` for all valid cells |
| `--fibre-bar FIBRE_BAR` | none | Report `passes` against this fiber score; no bar is assumed |
| `--fold-rule FOLD_RULE` | `hairpin` | `hairpin`: only a surface turned back over itself fails for a fold, and a winding past one full turn is reported; `any`: both fail, the source's rule |
| `--square-mm SQUARE_MM` | `20.0` | Report whether the certified square reaches this side in mm (`SQUARE_MM`, a 4 cm2 window) |
| `--fail-map OUT.tif` | none | Write a uint8 grid of failure bits: 1 hole, 2 fold, 4 crossing, 8 rival, 16 steep |
| `--overwrite` | off | Replace an existing `--fail-map` file. Without it an existing file is refused. An input file is always refused |
| `--json` | off | Print the report as JSON instead of text |

## Python API

```python
from kit import certify
report, fail = certify.certify(certify.load_sheet("MESH"), 14.0, compare=[certify.load_sheet("NEIGHBOR")], voxel_um=9.362)
```

`CertifyError` subclasses `ValueError`.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `CertifyError()` | An exception | Nothing | Every refusal of `certify` |
| `Sheet(P, valid, name='surface')` | A sheet | `CertifyError` from `grid_steps` | Points `P` (H, W, 3) in voxels as (x, y, z), validity, unit normals `N`, `nvalid`, median steps `step_i`, `step_j`, `step` (the smaller) |
| `load_sheet(path)` | `Sheet` | `CertifyError` for unreadable or mismatched grids | Validity from `meshqa.load_patch` |
| `grid_steps(P, valid)` | `(step along rows, step along columns)` in voxels | `CertifyError` with no two valid neighbors on an axis | Medians of neighbor distances |
| `normals(P, valid)` | `(N, normal valid)` | Nothing | Central differences, one-sided at an edge or a hole |
| `pair_blocks(A, B, r, block=None)` | Yields `(ia, ib)` index arrays | `CertifyError` when the extent overflows the hash or over `MAX_PAIRS` candidate pairs | Every pair within `r` once, in blocks of `PAIR_BLOCK` candidates, so memory stays bounded; spatial hash, no scipy |
| `pairs_within(A, B, r, block=None)` | `(ia, ib)` index arrays | As `pair_blocks` | The same, all at once |
| `comes_near(sheet, other, r)` | bool | Nothing | False when no vertex of `other` lies within `r` voxels of the sheet |
| `label4(mask)` | `(labels, sizes)` | Nothing | 4-connected components |
| `dilate4(mask, k)` | bool array | Nothing | Taxicab dilation by k cells |
| `largest_square(ok)` | `(side in cells, top row, left column)` | Nothing | Rows and columns are None when there is no square |
| `fold_cells(sheet, pitch)` | `(hairpin, wrap)` bool grids | `CertifyError` as `pair_blocks` | Cells in pitch conflict with the same surface, split by normal orientation |
| `crossing_cells(sheet, other)` | bool grid | `CertifyError` as `pair_blocks` | Cells `other` passes through at more than 20 degrees |
| `on_reference(sheet, refs, mask)` | `(rows, cols, hit)` | Nothing | Cells within 4 voxels (`ADJ_NEAR`) of a reference along its normal |
| `agreement(sheet, region, refs)` | float, share of the region on a reference | Nothing | 0.0 for an empty region |
| `rival_cells(sheet, rival, refs, pitch)` | `(cells lost, record)` | Nothing | Record fields under Outputs (`rivals`) |
| `ArrayVolume(arr)` | A volume with `read(level, box)` | `CertifyError` for a level other than 0 | Out-of-range reads are zero-filled |
| `open_volume(location, voxel_um=None)` | `ArrayVolume` for `.npy`, else `kit.vc3d_region.Volume` | `CertifyError` for a cut `.npy` or an array that is not 3D; `OSError`, `ValueError` | |
| `prediction_normal(box)` | Unit vector (x, y, z) or None | `CertifyError` for a box with NaN or infinite values | Leading eigenvector of the gradient structure tensor; None for a flat box |
| `steep_cells(sheet, vol, stride=1, half=A2_HALF, t_deg=A2_T, s_min=A2_S, dilate=A2_DILATE)` | `(failing cells, record)` | Reader errors | Record fields under Outputs (`steep`) |
| `fibre_bands(step_mm, n=FIBRE_N, hw=FIBRE_HW, periods=FIBRE_PERIODS_MM)` | `(band mask, non-DC mask, white-noise share)` | Nothing | |
| `window_score(win, band, nondc)` | float, or NaN for a flat window | Nothing | Hann window, mean removed |
| `sample_nearest(vol, idx)` | Values at integer (x, y, z) points | Reader errors | A `Volume` is read only in the chunks the points touch; outside reads 0 |
| `fibre_score(sheet, vol, voxel_um, piece=None, fine_step=None, n=FIBRE_N, nw=FIBRE_NW, seed=FIBRE_SEED, maxdraw=FIBRE_MAXDRAW)` | The `fibre` record under Outputs | Reader errors | Windows with a 0 or non-finite sample are skipped, as the source does |
| `certify(sheet, pitch, compare=(), rivals=(), prediction=None, ct=None, voxel_um=None, a2_stride=1, fibre_step=None, fibre_on='certified', fibre_bar=None, square_mm=SQUARE_MM, fold_rule='hairpin')` | `(report, fail grid)` | `CertifyError` for a bad number or fold rule, or a fiber score without `voxel_um` | `compare` and `rivals` are `Sheet`s; `fibre_step` is in voxels |
| `format_report(rep)` | str | Nothing | The text the command prints |
| `add_parser(act)` | The `certify` subparser | Nothing | |
| `run_certify(args)` | Exit code 0 | `CertifyError`, `MeshQAError`, `OSError` | The `certify` action |

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| Surface, `--compare`, `--rival` | tifxyz folders (`x.tif`, `y.tif`, `z.tif`, optional `mask.tif`) | All in level-0 voxels of one scan, as (x, y, z). Validity is VC3D's loader rule ([meshqa](meshqa.md)) |
| `--prediction` | Surface prediction of the same scan: a zarr (local or URL) or `.npy`, (z, y, x) | Read at level 0 |
| `--ct` | The raw scan: a zarr (local or URL) or `.npy`, (z, y, x) | 0 means masked: a fiber window that touches a 0 is skipped |

The neighbor search refuses a surface whose extent overflows its hash, and more than 1,000,000,000 candidate pairs (`MAX_PAIRS`). A surface is read whole into memory; memory was not measured.

## Outputs

Text: grid, steps and pitch; failing cells by cause; the fold line (with hairpin and wrap counts); one line per crossing and rival; the steep line; the hole-free and certified squares; the fiber score with its white-noise share and bar; and the reminder that a certificate is not a reading. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `surface`, `grid`, `step_i_vox`, `step_j_vox`, `pitch_vox`, `valid_cells` | | Name, rows and columns, median steps in voxels, pitch, valid cells |
| `fold` | object | `tested` (false when the surface is under 3 pitches across), `rule`, `cells` and `area_vox2` (cells counted under the rule), `min_area_vox2` (16,384), `folds` (area at least the threshold, so those cells fail), `hairpin_cells`, `hairpin_area_vox2`, `wrap_cells`, `wrap_area_vox2` |
| `crossings[]` | list | `compare` (name), `cells`, `near` (false: it does not come near this surface, so nothing was tested) |
| `rivals[]` | list | `rival`, `crossing_cells`, `near`, `lost`, and with a crossing `agree_self`, `agree_rival`, `why` |
| `steep` | object or null | With `--prediction`: `stride`, `t_deg` (25), `s_min` (101), `measurable` (points tested; 0 means that the steep test did not run), `flagged`, `flagged_share`, `largest_cluster`, `clusters_cut`, `cells_cut` |
| `counts` | object | Failing cells by cause: `hole`, `fold`, `crossing`, `rival`, `steep` (a cell can count under several) |
| `certified_cells` | int | Cells no check fails |
| `hole_free_square`, `certified_square` | object | `cells` (side), `row`, `col` (top-left), `mm` (side times the smaller step times the voxel size; null without `--voxel-um`); the certified one also `reaches_mm` and `reaches` with `--voxel-um` |
| `fibre` | object or null | With `--ct`: `fine_step_vox`, `window_points` (128), `step_mm`, `periods_mm`, `white_noise_share`, `windows`, `windows_tried`, `score` (median, or null), `why`, `on`, and with `--fibre-bar` `bar` and `passes` |
| `fail_map` | str | With `--fail-map`: the file written |

| Exit code | Meaning |
| --- | --- |
| `0` | Certified. It is not a verdict: read `certified_square` and `counts`; a small square is not an error |
| `1` | The system cannot read or write a file, such as a missing `.npy` |
| `2` | A refusal: an unreadable surface or volume, a bad number, an output that may not be written, a fiber score without `--voxel-um`, or a usage error |

## Failure modes

Every message is printed after `kit meshqa certify:` on stderr.

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...`, exit code 2 | A missing or wrong argument, such as no `--pitch` | Check the command against Commands and options |
| `kit meshqa certify needs numpy` | numpy is not installed | Install numpy |
| `PATH: {'x.tif': ...}` | A grid could not be read | Check the folder |
| `PATH: x, y and z grids are empty or differ in shape` | The grids do not fit together | Export the tifxyz again |
| `the grid has no two valid neighbors along a row or a column` | No step can be measured | Check the mesh |
| `surface extent too large for the neighbor hash` | Coordinates span too far | Check for wild coordinates |
| `--pitch must be a positive number of voxels` | `--pitch` is 0, negative or not finite | Give the winding spacing |
| `--pitch P is larger than the whole surface (N voxels across); check the units` | `--pitch` is in the wrong units | Give voxels |
| `N neighbor pairs to test within R voxels, over the limit of 1000000000: check --pitch, or thin the grid` | The pitch is too large for so dense a grid | Check `--pitch`, or use every second row and column |
| `--square-mm must be a positive number` | `--square-mm` is 0, negative or not finite | Give a side in mm |
| `--voxel-um must be a positive number` | The same for `--voxel-um` | Give the voxel size in um |
| `--a2-stride must be 1 or more` | `--a2-stride` below 1 | Use 1 or more |
| `--fibre-step-mm must be a positive number` | `--fibre-step-mm` is 0, negative or not finite | Use the default |
| `--fold-rule must be one of hairpin, any` | `certify()` called with another rule | Use one of those |
| `the fiber score needs --voxel-um` | `--ct` without `--voxel-um` | Add `--voxel-um` |
| `an array volume has level 0 only` | `ArrayVolume.read` at another level | Read level 0 |
| `LOCATION: cannot read as .npy (REASON)` | The `.npy` file is empty or cut | Write it again |
| `LOCATION: expected a 3-D array (z, y, x), got shape (...)` | `--prediction` or `--ct` is a slice, not a volume | Give the volume |
| `the surface prediction holds NaN or infinite values near the surface; fill them first` | A float prediction with holes | Write 0 there |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link; `mask.tif` and `meta.json` of a surface count too. `--overwrite` does not change this | Give another path |
| `FILE: given for two outputs` | Two outputs name one file | Give each its own path |
| `FILE: is a folder, not a file to write` | The output path is a folder | Give a file name |
| `FILE: is a link; give the file itself` | The output path is a symbolic link | Give the real path |
| `FILE: its folder does not exist` | The folder of the output is missing | Make it first |
| `LOCATION: cannot open the volume (...)` | The zarr of `--prediction` or `--ct` does not exist or cannot be read | Check the path or URL |
| `[Errno 2] No such file or directory: ...`, exit code 1 | A missing `.npy` | Fix the path |
| `use: python -m kit meshqa certify ...` | `kit/certify.py` was run as a script | Use the command |

## How it works

Constants from `kit/certify.py`: fold pairs lie 0.5 to 1.5 pitches apart along the normal (`FOLD_ALONG`), within one grid step laterally, with normals within 20 degrees (`FOLD_COS`), more than 3 pitches apart on the surface (`FOLD_GEO_PITCHES`); they are searched for only when the surface is more than 3 pitches across, and fail only when their area reaches 16,384 square voxels (`FOLD_MIN_AREA`), and under `hairpin` only pairs with opposite normals count. A crossing has the other surface's vertices on both sides of the cell's tangent plane (beyond 0.1 voxel, `CROSS_TAU`) within 1.5 grid steps (`CROSS_REACH`) at more than 20 degrees. Rival agreement is the share of vertices within 3 pitches of the crossing (`ADJ_RADIUS_PITCHES`) lying within 4 voxels of a `--compare` surface (`ADJ_NEAR`). Steep: more than 25 degrees (`A2_T`) between the sheet normal and the structure tensor's leading eigenvector of a 9-voxel box (`A2_HALF` 4), clusters of more than 101 points (`A2_S`), widened by 2 cells (`A2_DILATE`). The largest all-clear square is found by dynamic programming. Fiber: up to 64 windows (`FIBRE_NW`) of 128 by 128 points (`FIBRE_N`) at `--fibre-step-mm`, drawn with seed 20260929 (`FIBRE_SEED`) from up to 20,000 draws (`FIBRE_MAXDRAW`) that lie wholly inside the piece, resampled bilinearly from the grid and read at the nearest voxel; score is the median share of non-DC power at periods 0.15 to 0.6 mm (`FIBRE_PERIODS_MM`) within 2 bins of each axis (`FIBRE_HW`). Source: Pellerano, [vesuvius-challenge-pipeline](https://github.com/evilaliv3/vesuvius-challenge-pipeline), read 12 Oct 2026; the deviations (tifxyz cells, the hairpin rule, our own crossing test, per-region rival adjudication, the structure-tensor normal, resampled windows, no assumed bar) are in the module docstring.

## Cost and time

Measured 2026-10-16 in a 4-core Xeon cloud container shared with other jobs, on made-up inputs only:

| Run | Input | CPU time | Wall time |
| --- | --- | --- | --- |
| `--compare` | 40 x 40 grid | 0.8 s | 2.0 s |
| `--prediction` | 40 x 40 grid, 240^3 `.npy` | 1.1 s | 4.2 s |
| `--ct` (64 fiber windows) | 110 x 110 grid, 16 x 260 x 260 `.npy` | 5.7 s | 22.6 s |

Time and memory on full published windings were not measured. The fold test slows with the number of cells within 1.5 pitches of each other: 14,400 cells took 53 s at a pitch of 70 voxels, 35 grid steps (2026-12-25), and 30,000 cells at a pitch of 100 had not finished after several minutes. For a grid much finer than the pitch, use every second or fourth row and column. It runs on CPU only.

## For agents

- **Command:** `python -m kit meshqa certify MESH --pitch PITCH --voxel-um VOXEL_UM --compare NEIGHBOR --json`.
- **Parse:** `certified_square` (`cells`, `row`, `col`, `mm`), `counts`, `crossings`, `fibre.score`.
- **Rerun:** `--fail-map` refuses an input file, and an existing file unless `--overwrite` is given.
- **Success:** exit 0, then judge `certified_square`.
- **Not a pass:** exit 0 alone; a certified square without `--compare` (crossings untested); any line that says NOT TESTED, or `near`, `tested` or `measurable` at false or 0; a fiber score read as proof of being on a sheet.
- **Go-ahead:** Nothing for the checks. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** call a certificate a reading, or evidence of ink or letters.

## Tests

```bash
python -m unittest tests.test_certify -v
```

28 tests on made-up surfaces and volumes: the neighbor search and the largest square against brute force, holes, hairpin and wrap folds, crossings, rivals, steep clusters, the fiber score on stripes against noise and on a masked scan, the white-noise share, sampling by chunks, the command, and refusals. They do not run on real meshes or remote volumes.

## History

- 2026-12-25: first version on public `main` (added after `c98cf21`), from the copy in AutoPipeline 0.1.12, with the source's MIT notice added and bad numbers and unreadable volumes refused in one line. Outputs never replace an input, or an existing file without `--overwrite`, and memory stays bounded at any pitch.

## Related

- [meshqa](meshqa.md): VC3D validity, sheet switches, junk cubes and support; `certify` is one of its actions.
- [stackcheck](stackcheck.md): neighboring segments against each other.
- [flatcheck](flatcheck.md): distortion of the flattening.
- [autopipeline](autopipeline.md): the release this came from.
