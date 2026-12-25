# vc3d-seat: score whether a surface sits on a papyrus sheet

`kit.vc3d_seat` scores a stack of layers rendered along a surface for whether the surface sits on a papyrus sheet: a seated, unclear or not seated verdict, a ranking of candidate frames, and the exploratory S_local score.

| Field | Value |
| --- | --- |
| Id | `vc3d-seat` |
| Status | Current |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `from kit import vc3d_seat` |
| Code | `kit/vc3d_seat.py` |
| Tests | `tests/test_vc3d_seat.py`; `tests/test_vc3d_prep.py` runs it through `frame_score` |
| Needs | Python 3.10 or newer, standard library only. A stack to score: VC3D's `vc_render_tifxyz` from villa, or any sampler of the CT along the surface's normals |
| Runs on | Any CPU. A 61 x 192 x 192 uint8 stack: `seating` 0.03 s, `s_local` 0.05 s (measured 2026-12-25, 4-core Intel Xeon 2.3 GHz cloud container, made-up stack) |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026); copies shipped earlier inside the AutoPipeline release branches |
| License | `sheet_contrast`, `probe_gap` and the seating score are ported from [axiosdevs/herculaneum-scroll-tools](https://github.com/axiosdevs/herculaneum-scroll-tools) (MIT; its files were no longer reachable on 25 December 2026, so the port cannot be compared with the original there): the notice is in the module's docstring and in [NOTICE](../../NOTICE). The rest is under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-25 against commit `ebd8502` |

## What it does

A scroll's surface is traced as a mesh (a tifxyz grid of 3D points) in the voxel coordinates of one scan at one binning: its frame. A tracer can leave its sheet and run between windings (the turns of the rolled papyrus), and a mesh rendered against another scan or binning cuts across them. Either way the render still looks like plausible papyrus. This module gives a number that can catch it, from a stack of layers rendered along the surface.

The stack has an odd number of layers, one voxel apart along the surface's normal, with the surface on the middle one. On a seated surface the middle layer is papyrus, and the layers about a gap away on both sides fall in the dark space between windings. `seating` finds that gap from the stack's own mean depth profile and measures the contrast (the middle minus the mean of the two layers a gap away) over the pixels whose middle value is papyrus, the coverage (the share of such pixels) and the score (contrast times coverage, or -1 when under a quarter of the window is papyrus). `verdict` turns that into `seated`, `unclear` or `not seated`. `best_frame` ranks renders of one window in several candidate frames.

S_local is a second, exploratory score, defined by alexxxmur in [vesuvius-pherc0846a-2p4um](https://github.com/alexxxmur/vesuvius-pherc0846a-2p4um) (Community report, read 7 October 2026): the median over random columns about 0.3 mm square of (max minus median) / median of each column's depth profile. A surface on a sheet gives a peak, one between sheets a flat profile. It has no pass mark. This is our own code from that definition: column placement, the rule for valid pixels and the smoothing at the ends differ from the original script, so do not compare values with its table.

The seating score is a port of `ink/seat_mesh.py` (`sheet_contrast`, `probe_gap`, `seating_score`) at commit `63a09d4`. The original samples the volume through its own reader and searches scales; this module is handed the rendered stack. The verdict thresholds are ours, not the original's. A seated window says the surface is on a sheet there. It does not say the trace follows one sheet everywhere, and it says nothing about ink or text.

## When to use it

- Before rendering a surface volume for ink detection: score stacks at several windows across the surface, in the frame you will render in.
- To choose a frame: render the same window in each candidate and rank them with `best_frame`.
- From a tool that samples the CT along a mesh's normals itself, as `frame_score` of [vc3d-prep](vc3d-prep.md) does.

Do not use it:

- To rank frames of different scans by raw score, since scans differ in brightness: use `frame_score` and `rank_frames` of [vc3d-prep](vc3d-prep.md), which divide by each scan's spread.
- To move a mesh onto its sheet: use [snap](snap.md) or [labelsnap](labelsnap.md).
- To compare S_local between scans or resolutions, or as a gate.
- To judge ink: use [auc](auc.md) with its reverse control.

## Quick start

Run it from the root of this repository. It uses made-up data only and leaves nothing behind.

```bash
python3 - <<'EOF'
from kit import vc3d_seat

def stack(profile, h=64, w=64):
    """(shape, data): every pixel of layer k is profile[k]; uint8 bytes, layer after layer."""
    return (len(profile), h, w), b"".join(bytes([v]) * (h * w) for v in profile)

# 61 layers, the surface at layer 30. Seated: a sheet 3 layers thick there, the next windings 16 layers away on
# both sides. Between: the same sheets moved by 8 layers, so the surface lies in the gap.
seated = [200 if abs(k - 30) <= 1 else 150 if abs(abs(k - 30) - 16) <= 1 else 20 for k in range(61)]
between = [200 if abs(k - 22) <= 1 else 150 if abs(k - 38) <= 1 else 20 for k in range(61)]

rows = []
for name, prof in (("seated", seated), ("between", between)):
    res = vc3d_seat.seating(*stack(prof))
    rows.append({"frame": name, "score": res["score"]})
    print(name, res["gap"], res["coverage"], res["contrast"], res["score"], vc3d_seat.verdict(res))
print(vc3d_seat.best_frame(rows))
s = vc3d_seat.s_local([stack(seated, 128, 128)], voxel_um=9.362)
print({k: s[k] for k in ("s_local", "columns", "column_px", "half_layers", "smooth_layers")})
EOF
```

It printed (2026-12-25), per stack the gap, coverage, contrast, score and verdict:

```
seated 6 1.0 180.0 180.0 seated
between 8 0.0 None -1.0 not seated
([{'frame': 'seated', 'score': 180.0}, {'frame': 'between', 'score': -1.0}], 181.0)
{'s_local': 9.0, 'columns': 40, 'column_px': 32, 'half_layers': 14, 'smooth_layers': 1}
```

It worked when the surface on the sheet is `seated` and the one between sheets is `not seated` with score -1. For a real surface, render `2N + 1` layers one voxel apart with VC3D's `vc_render_tifxyz` (`--num-slices`, `--slice-step 1`), reaching past the neighboring windings, and pass the layers in order as uint8. That path was not run for this page.

## Checks and controls

- **Off the sheet it must fail.** In the quick start and the tests, a middle layer in the gap scores -1 and `not seated`, and a weak contrast is `unclear`.
- **The frame search is the control on real data.** Render the same window in other frames too: the right one must win by a clear margin, or the ranking decides nothing.
- **Thresholds.** `SEATED_CONTRAST` (10.0) and `UNSEATED_CONTRAST` (3.0), in 8-bit gray levels, are an interpretation. They were not calibrated for this page on any scroll.
- **`sheet_contrast` alone can mislead.** It compares against fixed layers 25 out, which can land on the next winding in a coarse scan. It is reported and never used for the verdict.

Validation scope: made-up stacks only, with the expected numbers worked out by hand in the tests. The port was not compared with the original's output here, and no real CT was scored for this page.

Claim label: Interpretation, for the thresholds and for reading a score as "on a sheet"; the scores themselves are measurements of the stack given.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `seating(shape, data, gap=None, material=MATERIAL)` | dict: `layers`, `valid_pixels`, `profile`, `gap`, `coverage`, `sheet_contrast`, `contrast`, `score`, `surface_mean` (Outputs) | Nothing of its own | `shape` is `(layers, height, width)`; `data` is the stack (Inputs). `gap` overrides the probed gap, capped at the middle layer's index; `material` is the center value above which a pixel counts as papyrus (`MATERIAL = 40`) |
| `verdict(result)` | `'seated'`, `'unclear'` or `'not seated'` | Nothing | `not seated` when `score` is below 0 (or missing) or `contrast` is None; `seated` when `contrast` is at least `SEATED_CONTRAST` (10.0); `not seated` when at most `UNSEATED_CONTRAST` (3.0); `unclear` between. Coverage enters only through the -1 floor |
| `best_frame(rows)` | `(ranked, margin)`: rows sorted by `score`, best first, and the best minus the runner-up (None with fewer than two rows) | `KeyError` for a row without `score` | Rows are dicts such as `{"scale_segmentation": 2.0, "score": ...}`; an empty list gives `([], None)` |
| `valid_mask(shape, data)` | bytes, one 0 or 1 per pixel | Nothing of its own | 1 where the pixel is nonzero in every layer (VC3D leaves pixels off the surface at 0) |
| `valid_pixels(shape, data)` | list of int | Nothing of its own | Indices (row times width plus column) of the pixels `valid_mask` keeps |
| `profile(shape, data, pixels)` | list of float, one per layer, or `[None] * layers` when `pixels` is empty | Nothing of its own | Mean of each layer over `pixels`: a list of indices, or a 0/1 mask as from `valid_mask` |
| `sheet_contrast(prof, span=SPAN, pixels=None)` | float, or None when `pixels` is under `MIN_PIXELS` (1,000) | Nothing of its own | The middle layer's mean minus the mean of the layers `span` out (`SPAN = 25`, clipped to the ends); the original's metric |
| `probe_gap(prof, step_layers=2, fallback=25)` | int, layers | Nothing of its own | Half the distance to the neighboring winding: the first local minimum of the two-sided mean profile walking out from the middle in steps of `step_layers`, after a 3-point moving average zero padded at both ends; `min(fallback, middle)` when fewer than 3 steps fit; the lowest point when there is no minimum. On a flat profile it gives 6 (the third step) |
| `s_local(stacks, voxel_um, seed=0, columns=S_LOCAL_COLUMNS)` | dict (Outputs) | `ValueError` from `s_local_params` | S_local over a list of `(shape, data)` stacks of one surface: `columns` (40) shared evenly between the stacks, each drawn from `random.Random(f"{seed}:{k}")` for stack k, so a seed repeats exactly |
| `s_local_columns(shape, data, voxel_um, count, rng, min_valid=0.5, mask=None)` | list of float, at most `count` | `ValueError` from `s_local_params` | (max minus median) / median of the smoothed depth profile of random square columns; a column counts when at least `min_valid` of its sampled pixels are on the surface and its median is above 0; gives up after `50 * count` tries. `rng` is a `random.Random`; `mask` reuses a `valid_mask` |
| `s_local_summary(values, voxel_um, layers=None, seed=None)` | dict (Outputs) | `ValueError` from `s_local_params` | The median of `values` (4 decimals, None when empty) with the settings, quartiles and a text naming where S_local comes from; a `note` when `layers // 2` is short of the half window |
| `s_local_params(voxel_um)` | dict: `column_px`, `half_layers`, `smooth_layers` | `ValueError` `S_local needs the voxel size in um` for 0, None or a negative size | `round(300 / voxel_um)`, `round(131 / voxel_um)` and `round(10 / voxel_um)` made odd, each at least 1: 32, 14 and 1 at 9.362 um; 125, 55 and 5 at 2.399 um |

Constants: `MATERIAL` 40, `MIN_COVERAGE` 0.25, `MIN_PIXELS` 1000, `SPAN` 25, `SEATED_CONTRAST` 10.0, `UNSEATED_CONTRAST` 3.0, `S_LOCAL_COLUMNS` 40, `S_LOCAL_COLUMN_UM` 300.0, `S_LOCAL_HALF_UM` 131.0, `S_LOCAL_SMOOTH_UM` 10.0 and `S_LOCAL_REFERENCE`.

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| `shape` | `(layers, height, width)` | Odd `layers`, the surface at layer `layers // 2`, layers one voxel apart along the normal |
| `data` | uint8 values, layer after layer, each layer row by row | `bytes` or `bytearray` is the fast path. A numpy array of any shape is flattened (C order), and any other flat sequence of integers works, in slower pure Python |
| Values | 8-bit CT brightness | `MATERIAL` and the thresholds are in uint8 units, so scale a 16-bit stack to 8 bits first. A pixel that is 0 in any layer is left out (VC3D writes 0 off the surface; masked air is 0 too) |
| `voxel_um` | float | S_local only: the voxel size of the rendered level, in um |

## Outputs

It prints nothing and writes no file. `seating` returns:

| Field | Type | Meaning |
| --- | --- | --- |
| `layers`, `valid_pixels` | int | Layers in the stack, and pixels nonzero in every layer |
| `profile` | list of float | Mean of each layer over the valid pixels; empty when there are none |
| `gap` | int or None | Layers from the middle to the dark gap, probed or given |
| `coverage` | float | Share of valid pixels whose middle value is above `material` |
| `contrast` | float or None | Middle mean minus the mean of the layers `gap` above and below, over the pixels counted in `coverage`; None below the coverage floor |
| `score` | float | `contrast * coverage`, or -1.0 when coverage is under `MIN_COVERAGE` or nothing is valid |
| `sheet_contrast` | float or None | The original's metric; None under 1,000 valid pixels |
| `surface_mean` | float | Mean middle value over the counted pixels (all valid pixels below the coverage floor); absent when nothing is valid |

`s_local` and `s_local_summary` return:

| Field | Type | Meaning |
| --- | --- | --- |
| `s_local` | float or None | Median over the columns; None when no column qualified |
| `columns`, `quartiles` | int, [float, float] | Columns scored, and their lower and upper quartile |
| `column_um`, `half_um`, `smooth_um`, `voxel_um` | float | The settings in um |
| `column_px`, `half_layers`, `smooth_layers` | int | The same in pixels and layers |
| `seed` | int or None | The seed given |
| `reference` | str | Where the score comes from, and that it has no pass mark |
| `note` | str | Only when the stack is thinner than the window |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `ValueError: S_local needs the voxel size in um` | An S_local call with no positive voxel size | Pass the voxel size of the rendered level in um |
| `KeyError: 'score'` from `best_frame` | A row without a `score` | Put each render's score in its row |
| `score` -1.0 and `valid_pixels` 0 | Every pixel is 0 in some layer: off the volume, over missing chunks, or the wrong frame | Check the frame, the level and the volume's chunks ([vc3d-audit](vc3d-audit.md)) |
| `score` -1.0 with valid pixels | Under a quarter of the window's middle layer is papyrus | Not seated here; try other frames and windows |
| `verdict` is `unclear` | Contrast between 3 and 10 | Look at more windows and frames, and at the render |
| `note` says `the stack reaches N layers either side, short of +-131.0 um (M layers): the score used what there was` | The stack is thinner than the S_local window | Render more layers |
| `s_local` None, or fewer `columns` than asked | Too few columns had half their pixels on the surface | Use a larger window or more windows |

## How it works

1. A pixel counts when it is nonzero in every layer. The profile is the mean of each layer over those pixels.
2. `probe_gap` walks out from the middle in steps of 2 layers, averages the profile on both sides, smooths it with a 3-point moving average zero padded at the ends, and takes the first local minimum.
3. Coverage is the share of valid pixels whose middle value is above `MATERIAL`. Under `MIN_COVERAGE` the score is -1.
4. Over those pixels, contrast is the middle mean minus the mean of the layers `gap` above and below, and score is contrast times coverage.
5. `verdict`: `seated` from `SEATED_CONTRAST` up, `not seated` at most `UNSEATED_CONTRAST` or with score -1, `unclear` between.
6. S_local draws random squares until enough lie at least half on the surface, averages each per layer (a regular subsample of at most 32 x 32 pixels), smooths over about 10 um, keeps the central +-131 um, and takes (max minus median) / median; the median over the columns is the result.

## Cost and time

Measured 2026-12-25 on a 4-core Intel Xeon 2.3 GHz cloud container, one made-up 61 x 192 x 192 uint8 stack: `seating` 0.026 s, `s_local` with 40 columns 0.045 s. Memory was not measured. No GPU is needed; the render before it takes far longer than the score.

## For agents

- **Command:** `python3 -c "from kit import vc3d_seat as s; r = s.seating(SHAPE, DATA); print(r['score'], s.verdict(r))"` with your own `SHAPE` and `DATA`. There is no command line or JSON output of its own.
- **Parse:** `score`, `contrast`, `coverage` and `gap` of the dict, and `verdict(result)`; for frames, `best_frame(rows)` and its margin.
- **Rerun:** Safe and deterministic; S_local repeats with the same `seed`.
- **Success:** `verdict` is `seated` in the frame you will render in, at every window you checked, with a clear margin over other frames.
- **Not a pass:** One seated window; a seated frame with no other frame scored; `sheet_contrast` alone; an S_local value compared with another scan's.
- **Go-ahead:** Nothing.
- **Never:** Call a seating score a reading or evidence of ink, or call the thresholds calibrated.

## Tests

`python3 -m unittest tests.test_vc3d_seat -v`: 16 tests on made-up stacks (seated, between windings, weak contrast, the material threshold, a given gap, off-surface pixels, short and flat profiles, the verdict thresholds, frame ranking, bytes against arrays and numpy arrays, and S_local with its short-stack note and missing voxel size). Not covered: real CT, a VC3D render, or the original's output.

## History

- 2026-12-25: on public `main` (on top of `ebd8502`). `frame_score` of [vc3d-prep](vc3d-prep.md) imports this module and raised `ImportError` without it.

## Related

- [vc3d-prep](vc3d-prep.md): `frame_score` samples the CT along a mesh's normals and scores the stack with `seating`.
- [vc3d-orient](vc3d-orient.md): which way the surface's normal points, so the layers are stacked in the right order.
- [framecheck](framecheck.md): another check that a render is in its mesh's frame, on its two middle layers.
- [snap](snap.md): moves a mesh onto a nearby sheet.
- [auc](auc.md): scores an ink map against labels, which seating does not do.
