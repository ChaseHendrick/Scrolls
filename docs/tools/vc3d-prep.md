# vc3d-prep: check seeds, stray prediction and frames, and trim surfaces over empty CT

`kit.vc3d_prep` does from Python what a person does by eye around a VC3D trace: is a seed on the surface prediction and on papyrus, where does the prediction lie over empty CT, which frame does a mesh sit on a sheet in, and which parts of a surface lie outside the scan.

| Field | Value |
| --- | --- |
| Id | `vc3d-prep` |
| Status | Current |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `from kit import vc3d_prep` |
| Code | `kit/vc3d_prep.py` |
| Tests | `tests/test_vc3d_prep.py`; `sample_nearest` also in `tests/test_snap_support.py` and `tests/test_sampling_memory.py` |
| Needs | Python 3.10 or newer and numpy; numcodecs for blosc or zstd zarr chunks. No VC3D |
| Runs on | Any CPU. The quick start (64-voxel made-up volumes) takes about 1 s (4-core Intel Xeon 2.3 GHz cloud container, 2026-12-25). Not measured on real volumes for this page |
| Network | None for local volumes. A `Volume` opened from an `https://` or `s3://` address is read chunk by chunk |
| Writes | Only `trim_over_zero` writes: a trimmed copy in its `out` folder, with a `trim_over_zero.json` that lists its files. It replaces only such a copy, with nothing added since; any other folder that is not empty is refused. The surface itself is never changed |
| Go-ahead | Not needed |
| Released | Public `main` since October 2026, with [snap](snap.md), which reads predictions through `sample_nearest`; this page since 25 December 2026 |
| Checked | 2026-12-25 against commit `ebd8502` |

## What it does

The [VC3D tutorial](https://scrollprize.org/tutorial_VC3D) has a person look at things before and after tracing a surface: that a seed is on the prediction, that a surface sits on papyrus, and what hangs over empty space. A script cannot look, so this module measures the same things. Terms used here:

- **Surface prediction**: a model's map, 0 to 255 per voxel, of where papyrus surfaces are. villa's tracer `vc_grow_seg_from_seed` counts a voxel at or above 128 as on the surface (villa `e0bbb8b`; Sourced fact).
- **Seed**: the point a trace grows from, `(x, y, z)` in level-0 voxels.
- **Phantom prediction**: prediction voxels at or above 128 where the CT reads 0, outside the scan or its mask. A cell (one level-0 prediction chunk) that holds some is `edge` (CT in the cell), `halo` (CT one cell away, as patchwise inference can leave) or `beyond` (no CT within a cell, which a halo cannot explain). This is not [phantom](phantom.md), which makes synthetic test volumes.
- **Frame**: the scan, scale and affine a mesh's coordinates belong to. A mesh in the wrong frame renders beside its sheet with no error.

`seed_check` answers the first question, with `ct_check` for papyrus or air and `seed_horizon` for a report on the prediction around the seed. `phantom_scan` counts phantom prediction. `surface_points`, `frame_score` and `rank_frames` score a mesh in candidate frames with [vc3d-seat](vc3d-seat.md)'s seating score. `trim_over_zero` writes a copy of a surface with the vertices over CT zero made invalid. `sample_nearest` reads nearest voxels at scattered points in bounded memory.

It does not trace, render or merge, and it reads no ink. A seated frame or a clean phantom count is geometry, not a reading.

## When to use it

- Before tracing from a hand-picked or computed seed: `seed_check`, with the CT.
- After running a surface prediction, or before seeding in one you downloaded: `phantom_scan` against its CT.
- With a mesh whose scan or scale you are unsure of: `frame_score` in each candidate frame, then `rank_frames`.
- Before an ink render: `trim_over_zero`, so that parts over CT zero do not pass as blank papyrus.

Do not use it:

- To score a stack you already rendered: use [vc3d-seat](vc3d-seat.md).
- To check a cross-scan matrix: use [vc3d-landmarks](vc3d-landmarks.md).
- To decide the layer order: use [vc3d-orient](vc3d-orient.md).
- To check a zarr store for missing chunks: use [vc3d-audit](vc3d-audit.md).

## Quick start

Run it from the root of this repository. It uses made-up data only and leaves nothing behind. The prediction has sheets at z = 20, 32 and 44; the CT holds only the middle one, and is empty from x = 24 on.

```bash
python3 - <<'EOF'
import sys, tempfile
sys.path.insert(0, "tests")
import vc3d_fakes as fakes                        # the tests' small file writers
from kit import vc3d_prep as P, vc3d_region

# CT: a sheet of 180 at z 30 to 34 over air (40), and 0 (outside the scan) where x is 24 or more
half = lambda z, y, x: 0 if x >= 24 else 180 if 30 <= z <= 34 else 40
with tempfile.TemporaryDirectory() as d:
    size, chunk = [64, 64, 64], (16, 16, 16)
    pred = vc3d_region.Volume(str(fakes.write_group(f"{d}/pred.zarr", size, fakes.sheet, chunk=chunk)))
    ct = vc3d_region.Volume(str(fakes.write_group(f"{d}/ct.zarr", size, half, chunk=chunk)))
    seed = P.seed_check(pred, [12, 24, 28], ct=ct)
    print("seed:", seed["ok"], seed["value"], seed["nearest_on"], seed["ct"]["verdict"])
    print("moved:", P.seed_check(pred, seed["nearest_on"], ct=ct)["ok"])
    scan = P.phantom_scan(pred, ct)
    print("phantoms:", scan["phantom_fraction"], scan["phantom_cells"])
    surf = fakes.write_tifxyz(f"{d}/s.tifxyz", fakes.plane(32))         # 9 x 9 vertices on the sheet at z = 32
    pts, normals, _ = P.surface_points(surf)
    rows = [P.frame_score(pred, 0, pts, normals, scale=s, half=8) for s in (1, 0.5, 2)]
    print("frames:", [(r["scale_segmentation"], r["verdict"]) for r in rows], P.rank_frames(rows)[1])
    trim = P.trim_over_zero(surf, ct, f"{d}/trimmed")
    print("trim:", trim["trimmed_vertices"], "of", trim["valid_vertices"])
EOF
```

It printed (2026-12-25):

```
seed: False 20.0 [12, 24, 31] air
moved: True
phantoms: 0.625 {'edge': 8, 'halo': 8, 'beyond': 8}
frames: [(1, 'seated'), (0.5, 'not seated'), (2, 'outside the volume')] {'best': 0, 'clear': True, 'why': 'best 1 against runner-up -1'}
trim: 45 of 81
```

The seed is off the prediction and in air, and the nearest prediction voxel passes both checks. The mesh seats only at scale 1. It worked when the wrong frames are refused as shown. For real data, open the zarrs with `vc3d_region.Volume("PATH_OR_URL")`.

## Checks and controls

- **Seeds.** A seed off the prediction, or in air, must give `ok` False. A box with under 15 gray levels of contrast (`MIN_CONTRAST`) is `unclear`, which leaves `ok` alone: look at the CT there.
- **Frames.** Score wrong frames beside the right one. `rank_frames` calls the best one clear only when it is positive and at least 1.5 times the runner-up. A mesh between sheets seats nowhere, and a frame with under half its points on nonzero CT is not scored.
- **Phantoms.** A CT that is nonzero everywhere must give none.
- **Horizon triage.** The classes follow the description of villa PR #2047 (Community report), whose author set the two minima on one scroll at one pyramid level. They are not calibrated here, and the triage never changes `ok`. It counts any nonzero prediction as foreground, so a prediction with a nonzero background reads HEALTHY everywhere.

Validation scope: made-up volumes only. No threshold here was tested on a real scroll for this page.

Claim label: Interpretation, for the verdicts and thresholds; the 128 threshold is a Sourced fact (villa's tracer).

## Python API

`pred` and `ct` are `kit.vc3d_region.Volume` objects. Points are `(x, y, z)` in level-0 voxels; volume boxes are `(z, y, x)`.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `PrepError()` | A `ValueError` subclass | | Raised for the inputs the module refuses |
| `seed_horizon(pred, xyz)` | dict: `class`, `edge`, `distance_to_face`, `nonzero_at_seed`, `inner`, `outer`, `shells`, `radius`, `thresholds` | Read errors of the volume | Report-only triage of villa PR #2047: nonzero-prediction density in shells over the 65-voxel cube (level 0). Foreground is any nonzero value |
| `seed_check(pred, xyz, threshold=SURFACE_THRESHOLD, radius=8, ct=None, ct_radius=12, horizon=False)` | dict: `seed`, `value`, `threshold`, `radius`, `on_prediction`, `box_max`, `box_fraction_on`, `nearest_on`, `nearest_distance`, `ok`, and `ct`, `horizon` when asked | `PrepError` for a seed outside the prediction | `ok` is true only on the prediction and not on air |
| `ct_check(ct, xyz, radius=12)` | dict: `value`, `p10`, `p90`, `radius`, `zero_fraction`, `verdict` (`papyrus`, `air`, `unclear`), `why` | Read errors of the volume | papyrus, air or unclear for one point of a CT volume (level 0) |
| `trim_over_zero(surface, ct, out, level=0, scale_segmentation=1.0, dilate=0, tile=256)` | dict: `surface`, `out`, `level`, `dilate`, `valid_vertices`, `trimmed_vertices`, `kept_vertices`, `trimmed_fraction` | `PrepError` (`out` is the surface, holds it, is a file, or holds files this function did not write; TIFFs of different sizes); `vc3d_io.IOFormatError` | Replaces only its own earlier copy in `out`, copies the surface there, writes -1 at vertices over CT 0 (and `dilate` cells round them), updates `meta.json`'s `bbox` |
| `phantom_scan(pred, ct, level=0, box=None, threshold=SURFACE_THRESHOLD, max_chunks=4096, list_limit=200)` | The phantom report under Outputs | `PrepError` (no CT level on the prediction's grid; empty box; over `max_chunks`) | Never writes. Cells are one level-0 prediction chunk, at any level |
| `surface_points(surface, window=48, points=3000, seed=0)` | `(points (N, 3), normals (N, 3), [row, col])` | `PrepError` when no vertex has four valid neighbors | Vertices from a `window`-cell square round the grid's valid center; unit normals N = dP/dcol x dP/drow; a random subset of at most `points` (fixed by `seed`) |
| `sample_nearest(vol, level, xyz)` | numpy array of values | Read errors of the volume | Nearest-voxel values at `(x, y, z)` points of a level, read chunk by chunk in parallel; outside the array reads 0 |
| `frame_score(ct, level, pts, normals, scale=1.0, affine=None, half=30, gap=None)` | The candidate row under Outputs | `ValueError` from a singular affine | Points times `scale`, then through `affine` (normals by its inverse transpose); samples `2 * half + 1` layers along the normals and scores seating |
| `rank_frames(rows, margin=1.5, key='relative_score')` | `(order, {"best", "clear", "why"})` | `IndexError` on an empty list | Clear when the best is positive and at least `margin` times the runner-up (or the runner-up is not positive) |

Constants: `SURFACE_THRESHOLD` 128, `MIN_CONTRAST` 15, `MIN_ON_CT` 0.5, `HORIZON` 32, `HORIZON_SHELLS`, `HORIZON_EDGE` 24, `HORIZON_INNER_MIN` 0.15, `HORIZON_OUTER_MIN` 0.40, `HORIZON_VOID` 0.02, `NEAREST_GROUP` 64.

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| Surface prediction | OME-Zarr or a bare zarr array, 0 to 255 | Values at or above `threshold` count as surface |
| CT volume | OME-Zarr | In the prediction's or the surface's voxel frame. 0 means outside the scan or its mask; missing chunks read as the fill value. `frame_score` uses the top byte of uint16 data. `phantom_scan` needs a CT level with the prediction level's shape |
| Surface | tifxyz folder: `x.tif`, `y.tif`, `z.tif`, optional `meta.json` | Level-0 voxels; -1 marks an invalid vertex |
| `box` | `[[z0, z1], [y0, y1], [x0, x1]]` | Voxels of the level scanned, half-open |
| `affine` | 3 x 4 or 4 x 4 | Rows x, y, z; applied after `scale` |

## Outputs

It prints nothing. `seed_check` returns:

| Field | Type | Meaning |
| --- | --- | --- |
| `seed`, `value`, `threshold`, `radius` | list, float, number, int | The seed, the prediction's trilinear value there, and the settings |
| `on_prediction`, `ok` | bool | At or above the threshold; and also not on air when a CT was given |
| `nearest_on`, `nearest_distance` | list or None, float | The nearest voxel at or above the threshold within `radius` |
| `box_max`, `box_fraction_on` | float | The largest value in the box, and the share at or above the threshold |
| `ct` | object | With a CT: `value`, `p10`, `p90`, `radius`, `zero_fraction`, `verdict` (`papyrus`, `air`, `unclear`) and `why` |
| `horizon` | object | With `horizon=True`: `class` (SEED_VOID, SPARSE_REGION, TRAPPED or HEALTHY), `edge`, `distance_to_face`, `inner`, `outer`, `shells` and the thresholds |

`phantom_scan` returns:

| Field | Type | Meaning |
| --- | --- | --- |
| `level`, `ct_level`, `box_zyx`, `threshold`, `chunks_read` | int, int, list, number, int | What was scanned |
| `cell_zyx`, `cell_level0_zyx` | list | Cell size at that level and at level 0 |
| `prediction_voxels`, `cells_with_prediction` | int | Voxels at or above the threshold, and cells that hold some |
| `phantom_voxels`, `phantom_fraction` | int, float | Of those, over CT 0 |
| `phantom_cells`, `phantom_voxels_by_kind` | object | Per kind: `edge`, `halo`, `beyond` |
| `halo_share_of_prediction_cells` | float | Halo cells over cells with prediction |
| `edge_cells`, `halo_cells`, `beyond_cells` | list | Up to `list_limit` cell boxes per kind |
| `warning` | str | When any cell is `beyond` |

`frame_score` returns one row:

| Field | Type | Meaning |
| --- | --- | --- |
| `scale_segmentation`, `affine`, `points` | float, list or None, int | The candidate, and the points mapped |
| `inside_fraction`, `ct_nonzero_fraction` | float | Share of points inside the volume, and share of those on nonzero CT |
| `score`, `contrast`, `coverage`, `gap`, `sheet_contrast`, `surface_mean` | number or None | The seating fields of [vc3d-seat](vc3d-seat.md#outputs) |
| `spread`, `relative_score` | float | 90th minus 10th percentile of the values sampled; contrast over spread times coverage, the number to rank by (-1 when not scored) |
| `verdict` | str | `seated`, `unclear`, `not seated`, `outside the volume` or `mostly off the CT` |
| `raw_score` | float | Only for `mostly off the CT`: the score before it was set to -1 |

`trim_over_zero` writes `out/x.tif`, `out/y.tif` and `out/z.tif` with -1 at trimmed vertices, copies the surface's other files, sets `bbox` in `meta.json`, lists what it wrote in `out/trim_over_zero.json`, and returns `surface`, `out`, `level`, `dilate`, `valid_vertices`, `trimmed_vertices`, `kept_vertices` and `trimmed_fraction`.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `seed [...] is outside the prediction volume (shape z, y, x [...])` | The seed lies outside level 0 | Check the seed's frame and its x, y, z order |
| `nearest_on` is None | Nothing at or above the threshold within `radius` | Pick another seed, or raise `radius` |
| `ct.verdict` is `unclear` | Too little contrast around the seed | Look at the CT there, or raise `ct_radius` |
| `no CT level has the prediction's level L shape [...] (CT levels: [...]); the two volumes are not on one voxel grid` | The two volumes do not share a grid at that level | Give the CT the prediction was made from |
| `box [...] holds no voxels of level L (shape [...])` | The box lies outside the level | Give a box inside its shape |
| `N chunks at level L: over max_chunks M; use a coarser level or a box` | The scan is larger than `max_chunks` | Scan a coarser level or a box, or raise `max_chunks` |
| `warning`: cells hold prediction more than one level-0 chunk from any CT | Not a blend halo | Check that the prediction and the CT share a frame |
| `PATH: x, y and z tifs differ in size` | The three TIFFs are not one grid | Rewrite the surface |
| `PATH: no valid vertex with valid neighbors` | No vertex has four valid neighbors | Check the surface |
| `trim writes a copy: give an out folder other than the surface` | `out` is the surface | Give another folder |
| `trim replaces its out folder, and OUT holds the surface: give an out folder other than the one holding it` | `out` is a parent folder of the surface | Give a folder that does not contain it |
| `OUT holds files that trim did not write there, and trim replaces its out folder: give a new or empty folder` | `out` holds something other than this function's own copy, or a file was added to that copy; copies made before 25 December 2026 carry no `trim_over_zero.json` and count as somebody else's | Give a new or empty folder |
| `OUT is a file: give a new or empty folder` | `out` names a file | Give a folder |
| `why` is `no candidate seats on a sheet`, or ends `under 1.5x, so unclear` | No frame seats, or two score alike | Rule out the losing frames only; add windows or candidates |

## How it works

1. **`seed_check`** reads a box of `2 * radius + 1` voxels around the seed and the trilinear value at it. `ct_check` reads 0 as air, calls a box with under `MIN_CONTRAST` between its 10th and 90th percentiles unclear, and otherwise compares the value with their midpoint.
2. **`seed_horizon`** takes the share of nonzero prediction in shells of a 65-voxel cube around the seed: inner is the first shell, outer the mean of the other three. The rules are written from the description of [villa PR #2047](https://github.com/ScrollPrize/villa/pull/2047); no villa code is copied.
3. **`phantom_scan`** reads the prediction and the CT chunk by chunk, counts per cell, and sorts each phantom cell by where the nearest CT is.
4. **`frame_score`** maps the points by scale and affine (the normals by the inverse transpose), samples the CT by nearest voxel at `-half` to `+half` along each normal, and scores that stack with `vc3d_seat.seating`. `rank_frames` orders by `relative_score`, which compares scans of different brightness.
5. **`trim_over_zero`** reads the CT at each valid vertex by nearest voxel, drops those over 0 or outside the volume and `dilate` grid cells around them, and writes the copy.
6. **`sample_nearest`** reads `NEAREST_GROUP` chunks at a time, so a whole mesh does not hold every chunk it touches.

## Cost and time

The quick start took about 1 s on a 4-core Intel Xeon 2.3 GHz cloud container (2026-12-25), mostly start-up. Not measured on real volumes for this page. Reads dominate: `phantom_scan` reads every chunk of the level or box it is given, up to `max_chunks` (4,096), and a frame's stack holds points times layers values. No GPU.

## For agents

- **Command:** `python3 -c "import json; from kit import vc3d_prep as p, vc3d_region as r; print(json.dumps(p.seed_check(r.Volume('PRED'), [X, Y, Z], ct=r.Volume('CT'))))"`. Every report is a JSON-ready dict.
- **Parse:** `ok`, `nearest_on` and `ct.verdict`; `phantom_cells.beyond` and `warning`; each frame's `verdict` and `rank_frames`' `clear`; `trimmed_fraction`.
- **Rerun:** Safe. Only `trim_over_zero` writes. It replaces its own earlier copy in `out`, when nothing was added to it, and refuses any other folder that is not empty.
- **Success:** `ok` True with `ct.verdict` `papyrus`; no `beyond` cells; `clear` True with the best frame `seated`.
- **Not a pass:** `ct.verdict` `unclear`; a HEALTHY horizon on a prediction with a nonzero background; a best frame that is not clear; a trim of a surface in the wrong frame.
- **Go-ahead:** Nothing.
- **Never:** Treat a seated frame or a trimmed surface as evidence of ink, or seed a trace in a halo or beyond cell.

## Tests

`python3 -m unittest tests.test_vc3d_prep -v`: 14 tests on made-up 64-voxel volumes: seeds on, off and outside the prediction, papyrus, air and no contrast, the horizon classes, phantom cells at two levels and the refusals, frames that seat and that do not, normals, trimming and what trimming refuses to replace. Not covered: real CT, remote volumes, or the horizon thresholds.

## History

- 2026-12-25: this page and `tests/test_vc3d_prep.py`; `frame_score` works on public `main`, where it raised `ImportError` because `kit/vc3d_seat.py` was missing (on top of `ebd8502`).
- 2026-12-22: `sample_nearest` reads its chunks in groups, so memory stays bounded on a whole mesh (`90df4bb`).

## Related

- [vc3d-seat](vc3d-seat.md): the seating score `frame_score` uses.
- [vc3d-orient](vc3d-orient.md): which way to stack the layers once the frame is known.
- [vc3d-landmarks](vc3d-landmarks.md): whether a cross-scan matrix agrees with its landmarks and the CT.
- [vc3d-audit](vc3d-audit.md): missing chunks, which read as empty CT.
- [snap](snap.md): reads predictions through `sample_nearest`.
