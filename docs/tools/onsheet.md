# onsheet: the on-sheet share of every winding of a spiral fit, with a displaced control

`python -m kit.onsheet` measures, per winding of an export of villa's spiral fit, the share of vertices on a surface prediction's sheets and the same share half a sheet off; `python -m kit.onsheetv2` judges it by the margin rule.

**The version 2 bar is fitted, not confirmed.** The margin bar (seated minus the larger control at least 0.20) was set on the same 8 published windings it passes. That all 8 pass is therefore no evidence that the bar works. Those shares were measured on another vertex sample than the default seed now draws. The bar is not confirmed on any other windings.

| Field | Value |
| --- | --- |
| Id | `onsheet` |
| Status | Current |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.onsheet`, `python -m kit.onsheetv2`, `from kit import onsheet, onsheetv2` |
| Code | `kit.onsheet`, `kit.onsheetv2`, uses `kit.vc3d_io` |
| Tests | `tests/test_onsheet.py`, `tests/test_onsheetv2.py` |
| Needs | Python 3.10 or newer, numpy, tifffile; numcodecs for blosc, zstd and lz4 chunks, imagecodecs for LZW TIFFs |
| Runs on | Any CPU; the synthetic tests take about 10 s. Real fits: run time not measured |
| Network | None for a local prediction folder; an https:// prediction is read without credentials, chunk by chunk, from its host. Plain http:// is refused, and so is a redirect to it |
| Writes | Nothing by default; `--out` writes the record. An existing file there is overwritten, except a file of the input, which is refused |
| License | Apache-2.0 |
| Checked | 2026-12-24 |

## What it does

A blank render cannot tell "no ink" from "off the papyrus". This check measures, for every winding of the combined export of villa's spiral fit (`meta.json` winding_column_ranges and component_winding_ids), whether the winding's vertices lie on the sheets a surface prediction marks. Up to 600 vertices per winding are drawn with a fixed seed; a vertex is seated when a prediction voxel lies in a small cube about it: 2 level-0 voxels each way, read at `--level` and never less than 1 voxel there. At level 1 that is a cube of 3 voxels a side, and at level 2 and above the cube is wider than 2 level-0 voxels. The control moves the same vertices half a sheet spacing along their normals both ways. One spacing is measured per run, over all the windings read.

Rule version 1 (kit.onsheet): PASS when seated at least 0.70 and both controls at most 0.40. Rule version 2 (kit.onsheetv2): PASS when seated at least 0.70 and seated minus the larger control at least 0.20; it reuses version 1's measurement byte for byte and reports both verdicts. Version 2 exists because the version 1 cap can turn away a good winding where neighbouring sheets are close. The 0.20 was set on the same 8 published windings it passes: it is fitted to them and is not confirmed on any others. The 0.70 is a bar reported in the community, not calibrated here, and the 0.40 is not calibrated either.

With a centre line (`--center X,Y` or `--umbilicus FILE`) each winding also gets a per-sector and per-slant report; no verdict reads it. Every share is a model output about geometry, not a reading and not evidence of ink.

## When to use it

Use it on a spiral fit's export before rendering, to see which windings lie on the predicted sheets. It needs an export with winding columns, and it is only as good as the prediction: a winding on a wrongly predicted sheet still counts as seated, and a winding on the wrong sheet does too.

## Quick start

```bash
python -m kit.onsheet check EXPORT --volume PRED --out onsheet.json
python -m kit.onsheetv2 rejudge onsheet.json
```

EXPORT is a villa combined tifxyz export with winding columns; PRED a surface prediction zarr (a folder or an https:// URL) without its level. The first command prints one line per winding and a summary such as `3 PASS, 2 FAIL, 1 VOID of 6 windings; spacing 33.3 level-0 voxels` (made-up numbers). The second prints a summary only. Exit 0 means at least one winding passed.

## Checks and controls

The half-spacing displaced control can fail a winding that sits between sheets or on a solid block; the tests plant a winding between sheets and the numbers of a solid block, and require FAIL. All tests use made-up data; neither rule was tested on real meshes in this package. Claim label: Model output.

## Commands and options

### `python -m kit.onsheet check`

```text
usage: python -m kit.onsheet check [-h] --volume VOLUME [--level LEVEL]
                                   [--per-winding PER_WINDING] [--windings WINDINGS] [--out OUT]
                                   [--json] [--cache CACHE] [--workers WORKERS] [--center CENTER]
                                   [--umbilicus UMBILICUS] [--umbilicus-order {xyz,zyx}]
                                   [--umbilicus-scale UMBILICUS_SCALE] [--sectors SECTORS]
                                   surface

positional arguments:
  surface               a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns)

options:
  -h, --help            show this help message and exit
  --volume VOLUME       the surface prediction zarr (URL or folder) without the level
  --level LEVEL         the level read (default 1)
  --per-winding PER_WINDING
                        vertices sampled per winding (default 600)
  --windings WINDINGS   comma-separated winding ids (default all)
  --out OUT             write the record here as JSON
  --json                print the record as JSON
  --cache CACHE         decoded chunks kept (speed and memory; one decoded chunk each)
  --workers WORKERS     parallel chunk reads (speed only)
  --center CENTER       X,Y of a straight centre line (level-0 voxels): adds the per-sector report
  --umbilicus UMBILICUS
                        centre-line points file (x y z per line): adds the per-sector report
  --umbilicus-order {xyz,zyx}
                        column order of the centre-line file (default xyz)
  --umbilicus-scale UMBILICUS_SCALE
                        scale applied to the centre-line points (default 1.0)
  --sectors SECTORS     angular sectors of the report, 1 to 360 (default 8)
```

| Option | Default | Meaning |
| --- | --- | --- |
| `SURFACE` | required | a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns) |
| `--volume` | required | the surface prediction zarr (URL or folder) without the level |
| `--level` | 1 | the level read (default 1) |
| `--per-winding` | 600 | vertices sampled per winding |
| `--windings` | none | comma-separated winding ids (default all) |
| `--out` | none | write the record here as JSON |
| `--json` | off | print the record as JSON |
| `--cache` | 96 | decoded chunks kept (speed and memory; one decoded chunk each) |
| `--workers` | 8 | parallel chunk reads (speed only) |
| `--center` | none | X,Y of a straight centre line (level-0 voxels): adds the per-sector report |
| `--umbilicus` | none | centre-line points file (x y z per line): adds the per-sector report |
| `--umbilicus-order` | xyz | column order of the centre-line file: xyz or zyx |
| `--umbilicus-scale` | 1.0 | scale applied to the centre-line points |
| `--sectors` | 8 | angular sectors of the report, 1 to 360 (default 8) |

### `python -m kit.onsheetv2 check`

```text
usage: python -m kit.onsheetv2 check [-h] --volume VOLUME [--level LEVEL]
                                     [--per-winding PER_WINDING] [--windings WINDINGS] [--out OUT]
                                     [--json]
                                     surface

positional arguments:
  surface               a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns)

options:
  -h, --help            show this help message and exit
  --volume VOLUME       the surface prediction zarr (URL or folder) without the level
  --level LEVEL         the level read (default 1)
  --per-winding PER_WINDING
                        vertices sampled per winding (default 600)
  --windings WINDINGS   comma-separated winding ids (default all)
  --out OUT             write the record here as JSON
  --json                print the record as JSON
```

| Option | Default | Meaning |
| --- | --- | --- |
| `SURFACE` | required | a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns) |
| `--volume` | required | the surface prediction zarr (URL or folder) without the level |
| `--level` | 1 | the level read (default 1) |
| `--per-winding` | 600 | vertices sampled per winding |
| `--windings` | none | comma-separated winding ids (default all) |
| `--out` | none | write the record here as JSON |
| `--json` | off | print the record as JSON |

### `python -m kit.onsheetv2 rejudge`

```text
usage: python -m kit.onsheetv2 rejudge [-h] [--out OUT] [--json] record

positional arguments:
  record      a kit.onsheet --out JSON

options:
  -h, --help  show this help message and exit
  --out OUT   write the record here as JSON
  --json      print the record as JSON
```

| Option | Default | Meaning |
| --- | --- | --- |
| `RECORD` | required | a kit.onsheet --out JSON |
| `--out` | none | write the record here as JSON |
| `--json` | off | print the record as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `onsheet.check(surface, volume, level=1, per_winding=600, only=None, ...)` | the record | `OnSheetError`; `ValueError` or `OSError` from a broken file or a failed read | `center` adds the sector report |
| `onsheet.Volume(base, level, cache=96, workers=8)` | a chunked uint8 zarr v2 reader | `OnSheetError` | URL or folder |
| `onsheet.seated(vol, pts)`, `onsheet.sheet_spacing(vol, pts, normals)`, `onsheet.grid_normals(x, y, z)`, `onsheet.verdict(rec)` | helpers | nothing | |
| `onsheet.Center(xy=None, points=None)` | a centre line | `OnSheetError` | `Center.from_file(path)` |
| `onsheetv2.verdict(rec)`, `onsheetv2.rejudge(rec)`, `onsheetv2.check(...)` | rule version 2 | as `onsheet.check` | measurement unchanged; no `center` option |

## Inputs

A tifxyz export with `winding_column_ranges` and `component_winding_ids` in `meta.json` (lists or JSON text); a 3-D uint8 zarr v2 surface prediction on the same level-0 grid ('/' chunk keys, C order, no filters, fill value 0, and either no compressor or one of blosc, zstd, gzip, zlib and lz4); optionally a centre-line file of x y z rows.

kit.onsheet reads the mesh's TIFFs through tifffile, without the limit on the number of samples that kit.flatcheck has, so read a mesh you do not trust only in a process with a memory limit.

## Outputs

The record: `surface`, `volume`, `level`, `rule`, `spacing_l0`, `chunks_read`, `windings` (per winding `winding`, `vertices`, `inside_share`, `seated`, `displaced_plus`, `displaced_minus`, `verdict`, `why`, and with a centre `sectors`), `passing`, `counts`; version 2 adds `verdict_v1`, `why_v1` and `counts_v1`.

| Exit code | Meaning |
| --- | --- |
| 0 | at least one winding passed |
| 1 | none passed |
| 2 | refused: bad arguments, unreadable input or a failed read; a message on stderr, no record |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `refused: meta.json has no winding_column_ranges and component_winding_ids of one length` | not a combined export of a spiral fit | give an export with winding columns |
| `refused: no valid vertex with a normal in any winding` | empty or broken grid | check the export |
| `refused: only uint8 zarr v2 arrays with '/' chunk keys are read` | another store layout | convert the prediction |
| `refused: only chunks with no compressor or one of blosc, zstd, gzip, zlib, lz4 are read` | another codec; some codecs can run code from the store, so only these are allowed | convert the prediction |
| `refused: a zstd chunk does not decompress into ... bytes` (or another codec) | the chunk is damaged, or holds more or less than the chunk size; no more than that size is written | fetch or make the prediction again |
| `refused: winding ... is not a share from 0 to 1` | `rejudge` was given a record with impossible numbers | measure again |
| `refused: --out ... an output may not replace a file of the input` | `--out` names a mesh file, the centre-line file, the record given to `rejudge`, or a path in the prediction's folder, by its own name or a link | write the record somewhere else |
| `refused: ... missing, or not a regular file` | x.tif, y.tif, z.tif or meta.json is not there, or is a pipe or a folder | check the export |
| `refused: no winding 999 in meta.json` | `--windings` names a winding the export lacks | check the ids |
| `refused: the record is already judged under rule version 2` | `rejudge` was given its own output | give it a kit.onsheet record |
| every winding VOID with no spacing | the prediction is empty there, or its chunks could not be found | check the URL or folder |

A missing chunk reads as 0, as zarr defines it. Over https a 403 counts as missing too, since S3 buckets often answer 403 for an object that is not there. So a prediction whose chunks cannot be read at all looks empty, and every winding is VOID. If only some chunks are missing there is no warning, and the shares and the controls are both too low there.

## How it works

Constants: PER_WINDING 600, TOL_L0 2, SEAT_MIN 0.70, CONTROL_MAX 0.40, MIN_INSIDE 0.5, SPACING_SAMPLE 400, SPACING_REACH_L0 120, SEED 0, SECTORS 8, MAX_SECTORS 360; version 2 MARGIN_MIN 0.20. SEAT_MIN is a bar reported in the community, not calibrated here. MARGIN_MIN was set on the same 8 published windings it passes and is not confirmed on any others.

## Cost and time

Not measured on real fits. `--workers` changes only the speed. `--cache` changes the speed and the memory: each entry is one decoded chunk, about 7 MB for chunks of 192 voxels a side. The store sets the chunk size, and up to 1 GiB a chunk is accepted, so a store you do not trust can fill the memory even at `--cache 1`: read such a store only in a process with a memory limit.

## For agents

- Exit codes are the contract; read the JSON record (`--json` or `--out`), never the printed lines.
- Never call a result a reading: every share here is model output about geometry and a prediction.
- The seed is fixed: the same inputs and options give the same shares and verdicts.
- A run with `--windings` draws other vertices and measures its own spacing, so a winding's shares can differ a little from the full run's. Compare records made with the same options.

## Tests

`python -m unittest tests.test_onsheet tests.test_onsheetv2`: synthetic windings on a synthetic three-sheet prediction, the control, the sector report, the version 2 margin rule, refusals and made-up https answers. No network is used.

## History

- 1.0.0: first version of this package.

## Related

[flatcheck](flatcheck.md).
