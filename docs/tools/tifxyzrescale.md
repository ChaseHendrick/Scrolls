# tifxyzrescale: set a tifxyz mesh's declared scale to its measured grid step

Rewrites each tifxyz meta.json so `scale` is the mesh's measured median neighbor spacing per axis, keeping the built value as `scale_nominal`, so renders sized from it come out neither squeezed nor stretched. No vertex moves.

| Field | Value |
| --- | --- |
| Id | `tifxyzrescale` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit tifxyzrescale`, `from kit import tifxyzrescale` |
| Code | `kit/tifxyzrescale.py` |
| Tests | `tests/test_tifxyzrescale.py` |
| Needs | Python 3.10 or later, numpy and tifffile. Nothing beyond the tifxyz folders |
| Runs on | CPU, one core: 0.16 s for three synthetic windings of 93 x 52 to 93 x 499 vertices including the reads (measured 2026-11-25, 4-core Xeon 2.1 GHz cloud container) |
| Network | None |
| Writes | Each mesh's `meta.json`, in place and atomically (a temporary file then a rename), only when it changes; nothing with `--dry-run`. With `--nominal-view OUT`: copies under OUT, and nothing in the source |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A tifxyz mesh is a grid of 3D points (x.tif, y.tif, z.tif) with a meta.json. Its `scale` says how many grid steps make one voxel: scale[0] along columns, scale[1] along rows, so 0.05 means one vertex every 20 voxels. A renderer sizes its canvas as columns / scale[0] by rows / scale[1]. When the real spacing differs from the declared one, the render is squeezed or stretched on that axis. This happens when a tracer or an export script always writes the same scale, such as 0.05, whatever spacing the grid ended up with.

This tool measures the median 3D length of the grid edges between valid neighbors on each axis and writes scale = [1 / column step, 1 / row step]. The value the mesh was built at stays under `scale_nominal` (set once, never overwritten) and the change is recorded under `scale_rescaled` {declared, measured_step_voxels, by}.

It changes only meta.json. It reads no CT, ink or label. A mesh is model output; its rescaled meta is a measurement of that output, not a reading.

## When to use it

- A tifxyz mesh from a tool that declares a fixed scale is about to be rendered, flattened or scored with a step read from meta.json.
- `python -m kit tifxyz stretch` ([tifxyz](tifxyz.md)) shows that the grid's real step differs from the declared one.

Do not use it:

- On files that another record names by checksum: meta.json changes, so the checksum no longer matches. Copy the mesh and rescale the copy.
- To fix a mesh whose spacing varies inside it (a drifting or uneven grid): one scale per axis cannot fix that; grid it again or flatten it.
- For code that needs the step the grid was built at (a regrid to a fixed step, a frame check): read `scale_nominal` there, or `kit.tifxyzrescale.nominal_scale(meta)`.

## Quick start

```bash
python3 -m kit tifxyzrescale ROOT --dry-run
python3 -m kit tifxyzrescale ROOT --json > rescale.json
```

ROOT is one tifxyz folder or a folder searched for them (every folder holding meta.json, x.tif, y.tif and z.tif). A dry run on three made-up meshes printed (paths shortened):

```
.../meshes/a: would-rescale  step cols 17.77 rows 22.49 voxels  scale [0.05, 0.05] -> [0.05627460661614752, 0.04446422562120735]
.../meshes/b: would-rescale  step cols 23.6201 rows 20.29 voxels  scale [0.05, 0.05] -> [0.04233679249183445, 0.049285341491404996]
.../meshes/c: unchanged  step cols 20.0 rows 20.0 voxels  scale [0.05, 0.05] -> [0.05, 0.05]
3 meshes: unchanged 1, would-rescale 2 (dry run, nothing written)
```

It worked when the exit code is 0, no row says `error`, and a second run reports every mesh `unchanged`.

## Checks and controls

The tests plant grids with known steps (17.8 voxels along columns, 22.5 along rows) and require the exact per-axis scale back, invalid vertices (-1, negative, NaN) left out, column edges between windings left out, the declared value kept, byte-identical x, y and z, a second run unchanged and a dry run that writes nothing. A grid already at its declared step is the negative control: it must come out `unchanged` with no record added.

The tool is file mechanics on a measured median. It makes no claim about surface or ink quality on any scroll, and the tests use made-up grids only.

Claim label: Model output (the meshes it reads); the measured steps are measurements of that output.

## Commands and options

### `python -m kit tifxyzrescale`

```
usage: python -m kit tifxyzrescale [-h] [--dry-run] [--json]
                                   [--nominal-view OUT]
                                   MESH_OR_ROOT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `MESH_OR_ROOT` | required | a tifxyz folder, or a folder searched for them |
| `--dry-run` | off | measure and report; write nothing |
| `--json` | off | print the record as JSON |
| `--nominal-view OUT` | none | write a copy under OUT whose meta.json `scale` is the nominal one, leaving MESH_OR_ROOT unchanged. OUT must lie outside MESH_OR_ROOT and be a new or empty folder |

Use `--nominal-view` for a program that reads `scale[0]` as the step the grid was built at, for example to regrid it to a fixed step: it gets a copy that declares the built step, and the rescaled folder stays as it is.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `RescaleError()` | an exception | | A grid that is not three 2D arrays of one shape, an unmeasurable axis with no declared value, a meta.json that is not an object, a scale that is not two positive numbers, or a nominal view that is inside its source or not empty |
| `nominal_scale(meta)` | list or None | | The scale a mesh was built at: `scale_nominal`, else `scale_rescaled.declared`, else `scale` |
| `checked_scale(scale)` | the scale, or None | `RescaleError` | Two positive finite numbers, or None; anything else is refused |
| `valid_of(x, y, z)` | bool array | | Finite and not negative on all three coordinates |
| `median_steps(x, y, z, meta=None)` | `{"cols": {"pairs", "step_vox"}, "rows": {...}}` | `RescaleError` | Median edge length per axis; with `winding_column_ranges` in meta no column edge crosses windings |
| `rescaled_meta(meta, x, y, z, by=BY)` | (new meta, record) | `RescaleError` | Pure: writes nothing. Status `rescaled`, `partial` (one axis kept nominal) or `unmeasured` (meta unchanged) |
| `read_grid(folder)` | (x, y, z, meta) | `RescaleError`, `OSError`, `ValueError` | |
| `rescale_folder(folder, dry_run=False, by=BY)` | record | `RescaleError`, `OSError` | Status adds `unchanged`, `would-rescale` and `would-rescale-partial` |
| `find_meshes(root)` | list of folders | | ROOT itself when it is a tifxyz folder, else every one under it, sorted |
| `run(path, dry_run=False, by=BY)` | the batch record | | One bad mesh is recorded as `error`; the rest still run |
| `nominal_view(path, out)` | the view record | `RescaleError`, `OSError`, `ValueError` | Copies every tifxyz folder under PATH to OUT, which must be new or empty, with `scale` set to `nominal_scale(meta)`; PATH unchanged |
| `build_parser(p=None)`, `main(argv=None, args=None)` | parser; exit code | | |

## Inputs

A tifxyz folder: x.tif, y.tif and z.tif, 2D float arrays of one shape, level-0 voxel coordinates, -1 (any negative or non-finite value) where a vertex is invalid; and meta.json, a JSON object. `scale` and `winding_column_ranges` are read when present; every other key is kept as it is.

## Outputs

The rewritten meta.json keeps every key and sets:

| Field | Type | Meaning |
| --- | --- | --- |
| `scale` | [float, float] | 1 / measured column step, 1 / measured row step (grid steps per voxel) |
| `scale_nominal` | [float, float] | The value the grid was built at; written once, only when one was declared |
| `scale_rescaled.declared` | [float, float] or null | The same nominal value |
| `scale_rescaled.measured_step_voxels` | [float, float] | Median edge length along columns and rows, voxels, rounded to 4 decimals |
| `scale_rescaled.by` | string | `kit.tifxyzrescale v1`, or the `by` a caller passed |

The `--json` record (`tifxyzrescale/1`) has `root`, `dry_run`, `by`, `counts` (per status) and `meshes`, one row each with `mesh`, `status`, `nominal`, `old_scale`, `new_scale`, `pairs` [columns, rows], `measured_step_voxels` and `deviation` (measured step times nominal scale minus 1, per axis).

| Exit code | Meaning |
| --- | --- |
| `0` | Every mesh found was measured or left alone (`unmeasured` counts) |
| `1` | At least one mesh could not be read or measured (`error` rows), or the nominal view could not be written |
| `2` | The path does not exist or holds no tifxyz folder, numpy or tifffile is missing, or a usage error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `tifxyzrescale: PATH does not exist` | Wrong path | Give the folder that holds the meshes |
| `x, y, z must be 2D grids of one shape, not (9, 13), (9, 12), (9, 13)` (any shapes) | A broken export | Re-export the mesh |
| `axis 1 has no measurable edge and no declared scale to keep` (axis 0 is columns, 1 is rows) | One axis has no valid neighbor pair and meta.json declares no scale | Leave that mesh out or add the declared scale |
| `MESH: meta.json is not a JSON object` | meta.json holds a list or a plain value | Repair meta.json |
| `the nominal view OUT must lie outside MESH_OR_ROOT` | OUT of `--nominal-view` is the source folder or lies inside it | Give a folder elsewhere |
| `tifxyzrescale needs numpy and tifffile (pip install numpy tifffile): No module named 'tifffile'` | One of the two packages is missing | Install both, then rerun |
| `meta.json scale [0.05] is not two positive numbers` (with `--nominal-view`, `MESH: ` stands before it) | The declared scale (or the kept `scale_nominal`) is not a pair of positive numbers | Correct or remove `scale` in meta.json |
| `the nominal view OUT exists and is not an empty folder; give a new one` | OUT holds files, is a file or is a link to nothing; nothing was written | Give a new folder |
| status `unmeasured` | No valid neighbor pair at all (an empty mesh) | Nothing; meta.json is left as it is |

## How it works

1. A vertex is valid when x, y and z are all finite and above -0.5.
2. Column edges join (i, j) and (i, j + 1), row edges (i, j) and (i + 1, j), both ends valid, zero lengths dropped; with `winding_column_ranges` only column edges inside one range count.
3. The step on each axis is the median edge length; scale is its inverse. An axis with no edge keeps its nominal value (`partial`).
4. meta.json is rewritten through a temporary file and `os.replace`, only when the measured scale differs from the one in the file by more than a relative 1e-9, or when a `scale_rescaled` record already there does not agree with `scale_nominal`. A mesh whose declared scale is already right gets no record.

The per-axis convention (scale[0] columns, scale[1] rows) is the one [tifxyz](tifxyz.md) reads.

## Cost and time

CPU only, a fraction of a second a winding (see Runs on). Memory is a few copies of one mesh.

## For agents

- **Command:** `python3 -m kit tifxyzrescale ROOT --dry-run --json`, then without `--dry-run`.
- **Parse:** `counts`, and per row `status`, `measured_step_voxels` and `deviation`.
- **Rerun:** safe; a rerun reports `unchanged` and writes nothing.
- **Success:** exit 0 and no `error` in `counts`.
- **Not a pass:** `unmeasured` or `partial` rows: the scale on that axis is still the declared one. A rescaled mesh whose spacing drifts inside the grid still renders unevenly.
- **Go-ahead:** Nothing.
- **Never:** move vertices with it, or call a rescaled render a reading.

## Tests

`python3 -m unittest tests.test_tifxyzrescale` (15 tests: the planted grids, invalid vertices, winding ranges, a second run, the dry run, broken meta.json files, the nominal view and the kit command). They do not run on real meshes.

## History

- 2026-12-25: first public release, prepared from commit `c98cf21`. The tool was written on 2026-11-25.

## Related

- [tifxyz](tifxyz.md): `stretch` and `check` show a grid's real step, holes and folds.
- [mesh2tifxyz](mesh2tifxyz.md): makes a tifxyz grid from a triangle mesh and declares the step it used.
- [snap](snap.md): moves vertices; this tool never does.
