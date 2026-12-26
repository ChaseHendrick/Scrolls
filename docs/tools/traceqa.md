# traceqa: check a growing trace at every step

`python -m kit traceqa` checks each snapshot of a growing surface trace for jumps, folds, places where it passes through itself, a shift onto another wrap and lost surface, and names the last good one to go back to.

| Field | Value |
| --- | --- |
| Id | `traceqa` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit traceqa check`, `python -m kit traceqa scan`, `python -m kit traceqa watch`, `from kit import traceqa` |
| Code | `kit/traceqa.py` |
| Tests | `tests/test_traceqa.py` |
| Needs | Python 3.10 or newer, numpy. tifffile is optional |
| Runs on | Any CPU |
| Network | None |
| Writes | `check` and `scan`: nothing. `watch`: `DIR/rollback.json` when a snapshot is bad, the `--events` file, and with `--quarantine` it moves bad snapshots to `DIR/_rejected/`. Existing files are refused without `--overwrite` |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-26 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

A tracer grows a surface step by step, and many tools can save the surface as they go. If one step goes wrong, everything grown after it is wrong too. This tool looks at each saved step, compares it with the last good one, and says OK, BAD or NOTHING (nothing new to judge).

It looks at the vertices that the step added or moved:

| Fault | What it means |
| --- | --- |
| `jump` | A grid edge is more than 3 times as long as usual |
| `fold` | More than 10 % of the new vertices are turned by more than 120 degrees from their neighbors, or from the vertex 2 or 3 steps away in their row or column; or a connected line of such vertices runs over more than half of the surface's rows or columns |
| `cross` | The surface passes through itself: a grid edge cuts a triangle far away in the grid, or a new vertex lies on top of such a part. Neighboring wraps that touch are no fault |
| `winding` | Two neighbors differ in distance from the scroll's center by more than half a sheet spacing. Needs `--pitch` and a center line |
| `lost` | More than half of the good snapshot's vertices are gone |

`check` judges one step, `scan` a folder of saved steps, and `watch` follows a folder while the tracer runs. When a step is bad, `watch` writes the last good snapshot to `rollback.json`. Give each step its own file name: a good snapshot that was written over or removed is never named, so `watch` falls back to an earlier good one that is still unchanged, or to none. A file written again with the same content counts as written over. It does not stop or restart the tracer: your script does that.

In a step that passes, none of these was found above its limit. It can still lie on the wrong sheet from the start.

## When to use it

- During a long trace, to stop soon after the first bad step.
- After a trace, to find the step at which it went wrong.
- Inside a tracer of your own, through `Guard`.

Do not use it:

- To check one finished surface in full: use [meshqa](meshqa.md) and [certify](certify.md).
- To check several windings with each other: use [windstack](windstack.md) or [stackcheck](stackcheck.md).

## Quick start

This makes three snapshots of a flat surface, the last with one vertex pulled away, and checks them:

```bash
D=$(mktemp -d); python - "$D" <<'PY'
import sys, numpy as np
u, v = np.meshgrid(np.arange(20), np.arange(30), indexing="ij")
g = np.stack([10 + u * 10.0, np.full(u.shape, 100.0), 10 + v * 10.0], -1)   # z, y, x
a = g.copy(); a[10:] = np.nan
b = g.copy(); b[15:] = np.nan
c = g.copy(); c[17, 10] += [0, 60, 0]
for name, grid in (("s001", a), ("s002", b), ("s003", c)):
    np.save(f"{sys.argv[1]}/{name}.npy", grid)
PY
python -m kit traceqa scan "$D"; echo "exit $?"
```

It prints:

```
s001.npy: OK (300 new vertices)
s002.npy: OK (150 new vertices)
s003.npy: BAD: jump 4
exit 1
```

So go back to `s002.npy`. For a running tracer:

```bash
python -m kit traceqa watch SNAPSHOTS --every 30 --stop-file STOP --pitch 40 --umbilicus 2000,1900
```

`SNAPSHOTS` is the folder the tracer writes to, `40` the sheet spacing in voxels and `2000,1900` the y and x of the scroll's center. Make the file `STOP`, or press Ctrl-C, to end it.

## Checks and controls

The tests grow a piece of a made-up spiral and plant each fault in turn: one vertex thrown out, a strip one wrap further out, a strip folded back at once or after some clean new columns, a wrap that passes through the next one, a vertex on top of another part, and vanished rows. Each is named, and the clean step passes. A snapshot of holes only, one that adds nothing, and new vertices without a neighbor get NOTHING, which is never a pass. Clean spirals whose wraps lie 5 to 15 voxels apart on a grid of 20 pass, and so do four small wrinkles. The searches for contacts and for crossings are each compared with a plain search over all pairs.

Two published traces of PHerc0841 (scan at 9.366 um) were cut into 376 made-up growth steps on 26 December 2026. The limits of the first version called 75 % of these steps folded; the present ones call 2.1 %. The longest connected line of folds ran over 25 % of a piece; the limit is 50 %. No edge of either trace passes through another part. The new limits were chosen on these two traces, so this is no independent test.

**What it cannot see:**

- A slow drift onto another wrap, spread over many edges.
- A whole surface that moved onto another wrap in one step. No edge crosses wraps then, so it passes even with `--pitch` and a center line.
- A new piece on another wrap that no grid edge joins to the rest, such as a strip behind one empty column. It passes even with `--pitch` and a center line.
- Lost surface, right after `rollback_to` was null: no good snapshot is left then, so the next step is judged like a first one, by itself.
- Folds and crossings in a snapshot one row or column wide: it has no surface (`fold_judged` is 0).
- A fold spread over 8 or more grid steps, or one hidden behind 3 or more empty columns.
- Folds on a very rough surface: with a random scatter of 0.4 usual edges in each direction, a made-up grid with holes was called folded though it was not. At 0.3 it was not.
- Rough wraps that touch: where the scatter is as large as the gap between two wraps, they do pass through each other, and it says so.
- A sheet so tightly curved, or a grid so coarse, that the surface turns by more than 120 degrees within 3 grid steps: it is called a fold.
- A fold over less than half of the rows or columns in a large step: the share stays under 10 %. Lower `--fold-max` for large steps.
- A small wrinkle on a surface under about 20 rows or columns: it can run over half of them, and is then called a fold.
- The difference between an edge that ends exactly on another part and one that cuts it: both are `cross`.
- One to three new rows or columns that repeat the last good one and add no surface. The fourth is called `cross`.
- A crossing at an edge or a quad longer than the `jump` limit. That edge is named as `jump` instead.
- A new wrap laid on the wrong side of its neighbor without cutting it. `winding` can see that.
- When the grid grows to the left or up, every vertex gets a new place in it. The whole surface is then judged as new, which is slower but not wrong. `lost` can then be raised or missed.
- A center line that stops short of the surface: beyond its ends the center stays at the last point.

The other limits were set on made-up surfaces.

Claim label: Model output (the verdict describes a trace under a fixed rule).

## Commands and options

### `python -m kit traceqa check`

```
usage: python -m kit traceqa check [-h] [--pitch PITCH]
                                   [--umbilicus UMBILICUS |
                                   --umbilicus-file UMBILICUS_FILE]
                                   [--jump JUMP] [--fold-max FOLD_MAX]
                                   [--cross CROSS] [--wind WIND]
                                   [--lost-max LOST_MAX] [--json]
                                   good new
```

| Option | Default | Meaning |
| --- | --- | --- |
| `good` | required | the last good snapshot (tifxyz folder or .npy) |
| `new` | required | the new snapshot |
| `--pitch PITCH` | none | sheet pitch in voxels, for the winding check (needs a center line) |
| `--umbilicus UMBILICUS` | none | Y,X of a straight center line |
| `--umbilicus-file UMBILICUS_FILE` | none | JSON list of [z, y, x] center points |
| `--jump JUMP` | `3.0` | longest edge, in median edges |
| `--fold-max FOLD_MAX` | `0.1` | largest share of folded vertices; 1 turns the fold check off |
| `--cross CROSS` | `0.5` | count new vertices this close to another part of the surface, in median edges; it is no fault (0: this count and the search for crossings are off) |
| `--wind WIND` | `0.5` | largest change of radius along an edge, in pitches |
| `--lost-max LOST_MAX` | `0.5` | largest share of the good snapshot's vertices that may vanish |
| `--json` | off | print the whole result as JSON |

### `python -m kit traceqa scan`

```
usage: python -m kit traceqa scan [-h] [--pitch PITCH]
                                  [--umbilicus UMBILICUS |
                                  --umbilicus-file UMBILICUS_FILE]
                                  [--jump JUMP] [--fold-max FOLD_MAX]
                                  [--cross CROSS] [--wind WIND]
                                  [--lost-max LOST_MAX] [--json]
                                  folder
```

| Option | Default | Meaning |
| --- | --- | --- |
| `folder` | required | folder of snapshots |
| `--pitch PITCH` | none | sheet pitch in voxels, for the winding check (needs a center line) |
| `--umbilicus UMBILICUS` | none | Y,X of a straight center line |
| `--umbilicus-file UMBILICUS_FILE` | none | JSON list of [z, y, x] center points |
| `--jump JUMP` | `3.0` | longest edge, in median edges |
| `--fold-max FOLD_MAX` | `0.1` | largest share of folded vertices; 1 turns the fold check off |
| `--cross CROSS` | `0.5` | count new vertices this close to another part of the surface, in median edges; it is no fault (0: this count and the search for crossings are off) |
| `--wind WIND` | `0.5` | largest change of radius along an edge, in pitches |
| `--lost-max LOST_MAX` | `0.5` | largest share of the good snapshot's vertices that may vanish |
| `--json` | off | print one object per snapshot as JSON |

### `python -m kit traceqa watch`

```
usage: python -m kit traceqa watch [-h] [--every EVERY] [--max-min MAX_MIN]
                                   [--stop-file STOP_FILE] [--quarantine]
                                   [--events EVENTS] [--overwrite]
                                   [--pitch PITCH] [--umbilicus UMBILICUS |
                                   --umbilicus-file UMBILICUS_FILE]
                                   [--jump JUMP] [--fold-max FOLD_MAX]
                                   [--cross CROSS] [--wind WIND]
                                   [--lost-max LOST_MAX]
                                   folder
```

| Option | Default | Meaning |
| --- | --- | --- |
| `folder` | required | folder a tracer writes snapshots into |
| `--every EVERY` | `30.0` | seconds between looks at the folder |
| `--max-min MAX_MIN` | none | stop after this many minutes |
| `--stop-file STOP_FILE` | none | stop when this file exists |
| `--quarantine` | off | move a bad snapshot to FOLDER/_rejected/ |
| `--events EVENTS` | none | write one JSON line per snapshot to this new file, or - for stdout |
| `--overwrite` | off | let this run replace an existing FOLDER/rollback.json and --events file |
| `--pitch PITCH` | none | sheet pitch in voxels, for the winding check (needs a center line) |
| `--umbilicus UMBILICUS` | none | Y,X of a straight center line |
| `--umbilicus-file UMBILICUS_FILE` | none | JSON list of [z, y, x] center points |
| `--jump JUMP` | `3.0` | longest edge, in median edges |
| `--fold-max FOLD_MAX` | `0.1` | largest share of folded vertices; 1 turns the fold check off |
| `--cross CROSS` | `0.5` | count new vertices this close to another part of the surface, in median edges; it is no fault (0: this count and the search for crossings are off) |
| `--wind WIND` | `0.5` | largest change of radius along an edge, in pitches |
| `--lost-max LOST_MAX` | `0.5` | largest share of the good snapshot's vertices that may vanish |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `TraceError()` | An exception | Nothing | A `ValueError`: a snapshot, a center line or a setting that cannot be used |
| `as_grid(grid, name='the grid')` | (H, W, 3) float64 array | `TraceError` | NaN where there is no vertex. An infinite value is refused |
| `load(path)` | The grid of a file or folder | `TraceError`, `OSError` | tifxyz is read as VC3D reads it, with `mask.tif` |
| `snapshots(folder)` | List of paths in name order | `TraceError` | s2 comes before s10. Names that start with `_` or `.` are left out |
| `median_edge(g)` | float | Nothing | NaN when no two vertices are neighbors |
| `normals(g)` | (H, W, 3) array | Nothing | Unit normals, NaN where none can be formed |
| `radius(g, umb)` | (H, W) array | Nothing | Distance from the center line, in the y, x plane |
| `center_line(umb)` | Array | `TraceError` | Checks (y, x) or a list of [z, y, x] |
| `umbilicus_from_file(path)` | Array | `TraceError`, `OSError` | Reads the list from a JSON file |
| `check_step(good, new, pitch=None, umbilicus=None, cfg=None)` | The result under Outputs | `TraceError` | `good` None judges a first snapshot by itself. `cfg` overrides keys of `DEFAULTS` |
| `summary(r)` | str | Nothing | One line |
| `Guard(pitch=None, umbilicus=None, cfg=None, log=None)` | An object with `offer(grid)` | `TraceError` | For a tracer's own loop. `offer` returns the grid to go on from: the new one if it passes, else a copy of the last good one, or None when none was good yet. `last` holds the result |
| `scan(folder, pitch=None, umbilicus=None, cfg=None)` | List of results | `TraceError`, `OSError` | What `scan` runs |
| `overall(verdicts)` | `OK`, `BAD` or `NOTHING` | Nothing | BAD when any step is bad |
| `quarantine(path, folder)` | The new path | `TraceError`, `OSError` | Moves one snapshot to `_rejected/`; never onto an existing name, never a link |
| `watch(folder, pitch=None, umbilicus=None, cfg=None, every=30.0, max_min=None, stop_file=None, move_bad=False, log=None, say=print, sleep=time.sleep, now=time.time)` | dict with `verdict`, `good`, `judged`, `bad`, `unreadable` | `TraceError`, `OSError` | What `watch` runs. It replaces `rollback.json` without asking; the command checks first |
| `add_arguments(p)` | None | Nothing | Adds the three actions to a parser |
| `run(a)` | Exit code | Nothing for bad input, which it prints | What `python -m kit traceqa` runs |
| `main(argv=None)` | Exit code | `SystemExit` on a usage error | `python -m kit.traceqa` |

## Inputs

- **Snapshots:** tifxyz folders (`x.tif`, `y.tif`, `z.tif` and an optional `mask.tif`), or .npy grids of shape (H, W, 3) in z, y, x order with NaN for holes. All in one scan's voxels. Names must sort in the order in which the steps were made; numbers in names count by value.
- **Center line:** `--umbilicus Y,X` for a straight one, or `--umbilicus-file` with a JSON list of `[z, y, x]` points. This is not villa's `umbilicus.json`.
- **Pitch:** the distance between two sheets, in voxels.

## Outputs

One line per snapshot, or with `--json` the full result:

| Field | Type | Meaning |
| --- | --- | --- |
| `verdict`, `ok` | str, bool | `OK`, `BAD` or `NOTHING`; `ok` is true for `OK` only |
| `faults` | list | The names of the checks that failed |
| `why` | str or null | Why nothing was judged |
| `vertices`, `new`, `new_alone` | int | Vertices in the snapshot, added or moved, and those without a neighbor to compare with |
| `edge` | float or null | The usual edge length, in voxels |
| `edges_judged`, `fold_judged`, `winding_judged` | int, int, bool | How much was compared |
| `n_jump`, `n_fold`, `n_cross`, `n_winding`, `n_lost` | int | How many of each. The search for crossings stops soon after 10,000 |
| `n_near` | int | New vertices within `--cross` usual edges of another part of the surface. Counted only: a tight scroll has many |
| `jump`, `winding` | list | Up to 50 edges as `[row, column, row, column, size]`: the length in usual edges, or the change of radius in voxels |
| `cross` | list | Up to 50 places as `[row, column, row, column]`: the start of the edge and the corner of the quad it cuts, or two vertices that lie on each other |
| `fold`, `lost` | float | The shares that were compared with the limits |
| `fold_line` | float | Share of the rows or columns that the longest connected line of folds runs over (0 when it is 5 vertices or shorter) |

`scan --json` adds `snapshot` and `against`, the good one it was compared with. `watch` writes:

- `DIR/rollback.json` at each bad snapshot: `bad`, `rollback_to` (null when no good one is left unchanged), `at`, `moved_to` and `problems`, the full result.
- With `--events FILE`, one JSON line per snapshot: `t`, `snapshot`, `against`, `verdict`, `summary`, `rollback_to` and, with `--quarantine`, `moved_to` or `not_moved`. With `--events -` these lines go to stdout and the text to stderr.

| Exit code | Meaning |
| --- | --- |
| `0` | At least one snapshot passed and none was bad |
| `1` | At least one snapshot is bad |
| `2` | Bad input or a usage error; the reason is on stderr |
| `3` | Nothing was judged, or `watch` ended with a snapshot that it could never read |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `...: want an (H, W, 3) grid of numbers, got shape...of...` | The .npy holds something else | Save the grid as (H, W, 3) in z, y, x order |
| `...:...vertices hold an infinite value` | A vertex is at infinity | Write NaN for holes |
| `...: a snapshot is a tifxyz folder or a .npy grid` | The path is not what the command needs | `check` takes snapshots, `scan` and `watch` a folder of them |
| `...: not a folder` | The path is not what the command needs | `check` takes snapshots, `scan` and `watch` a folder of them |
| `a center line is Y,X or a list of [z, y, x] points, all finite` | The center line has another layout, such as villa's `umbilicus.json`, or two points at one height | Write a list of `[z, y, x]` |
| `the center line has two points at one z` | The center line has another layout, such as villa's `umbilicus.json`, or two points at one height | Write a list of `[z, y, x]` |
| `unknown settings...; one of...` | Only from Python: a wrong key in `cfg` | Use the keys of `DEFAULTS` |
| `the winding check needs both a pitch and a center line; give both or neither` | Only one of the two was given, so the winding check could not run | Give both or neither |
| `the pitch must be a positive number of voxels, not...` | `--pitch` is 0, negative or not finite | Give the spacing in voxels |
| `the surface is too large for its step: a vertex lies far from all others, or the step is nearly 0` | A stray vertex very far away, or nearly all vertices on one point | Look at the snapshot; `--cross 0` skips that check |
| `cannot look for a crossing:...` | The same: the surface spreads too far for its step | The same |
| `...: is a link; not moved` | `--quarantine` moves only real files and folders of `DIR`, and only into a real `_rejected` folder | Move it yourself, or make `_rejected` a folder |
| `...: is not directly in...; not moved` | `--quarantine` moves only real files and folders of `DIR`, and only into a real `_rejected` folder | Move it yourself, or make `_rejected` a folder |
| `...: is a link or a file, not a folder; nothing is moved there` | `--quarantine` moves only real files and folders of `DIR`, and only into a real `_rejected` folder | Move it yourself, or make `_rejected` a folder |
| `--every must be above 0 and --max-min at least 0` | A wait of 0 or less | Give seconds above 0 |
| `...: the stop file is already there; remove it first` | The stop file of an earlier run is still there | Remove it |
| `kit traceqa needs numpy: python -m pip install numpy` | numpy is not installed | `python -m pip install numpy` |
| `...: x, y and z tifs differ in shape` | The three grids do not fit together | Export the tifxyz again |
| `...: does not exist` | The path is wrong | Check it |
| `...: cannot read (...:...)` | The .npy is empty, cut short or holds Python objects | Save it again |
| `a center line is Y,X or a list of [z, y, x] points` | The center line has another layout, such as villa's `umbilicus.json`, or two points at one height | Write a list of `[z, y, x]` |
| `...: not a JSON list of [z, y, x] points (...)` | The center line file has another layout | Write a list of `[z, y, x]` |
| `the good snapshot has no vertex; there is nothing to compare with` | The first argument of `check` is empty | Give a snapshot that passed |
| `--umbilicus is Y,X, not...` | Not two numbers | Write `Y,X` |
| `it changed while it was read` | The tracer was still writing; shown by `watch`, which tries again | Nothing |
| `x.tif: cannot read (ERROR: REASON)` after the folder's name | A grid of the tifxyz is missing, empty or cut short | `watch` tries again; else export it again |
| `KEY must be a number from 0 up, not V`, `KEY must be a share from 0 to 1, not V` | A threshold is out of range | Give one in the range |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link. `--overwrite` does not change this | Give another path |
| `FILE: given for two outputs` | `--events` names `DIR/rollback.json` | Give another path |
| `FILE: is a folder, not a file to write`, `FILE: is a link; give the file itself`, `FILE: its folder does not exist` | The output path cannot be written | Give a file name in a folder that exists |
| `traceqa: DIR holds no snapshot (a .npy grid or a tifxyz folder)` | The folder has none, or their names start with `_` or `.` | Check the folder |

## How it works

1. The usual edge is the median length of the grid edges of the good snapshot. The limits for `jump` and `--cross` are measured in it, and those for `fold` and `lost` are shares, so they hold at any voxel size.
2. Vertices that are new, or moved by more than a millionth of that edge, are judged, and only edges at such a vertex. The first snapshot is judged as a whole.
3. A normal is formed at each vertex from its neighbors. A new vertex folds when its normal is turned by more than 120 degrees from the sum of its old neighbors' normals (of its new ones where it has no old one), or from the normal 2 or 3 grid steps away in its row or column. The second test is needed because beside a crease most direct neighbors lie on the same side of it. Folded vertices that touch in the grid form a line; one longer than 5 vertices that runs over more than half of the surface's rows or columns is a fault by itself.
4. For crossings, each grid edge is tested against the two triangles of every quad near it in space and more than 3 grid steps away in the grid, when the edge or the quad is new. A quad with one vertex missing has one triangle. New vertices within a hundredth of an edge of another part count as crossings too. Vertices closer than `--cross` are counted in `n_near`.
5. For `winding`, the distance from the center line is compared along each edge.

## Cost and time

One step on a made-up grid of 1,000 x 1,000 vertices took 3.0 to 3.5 s with 100,000 new vertices and 14 to 19 s with all of them new, with about 1.1 GB of memory; a rough grid with all vertices new took 37 s (three runs each of the smooth grid, one of the rough one, on a cloud container with 4 CPU cores (Linux), 2026-12-26).

## For agents

- **Command:** `python -m kit traceqa watch DIR --events EVENTS.jsonl --stop-file STOP`, or `scan DIR --json` after the run.
- **Parse:** `verdict`, `faults` and `rollback_to`.
- **Rerun:** `check` and `scan` are safe to repeat. `watch` refuses an existing `rollback.json` or events file unless `--overwrite` is given, and then removes the old `rollback.json` at the start.
- **Success:** exit 0.
- **Not a pass:** exit 3, or `winding_judged` false when you meant to check windings.
- **Go-ahead:** none for the checks. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** use `--quarantine` on a folder whose snapshots another program still needs under their names.

## Tests

```bash
python -m unittest tests.test_traceqa -v
```

39 tests on a made-up piece of a spiral, no network: each fault, steps with nothing to judge, bad input, both file kinds, the watcher with late, rewritten and unreadable snapshots, and quarantine with taken names and links.

## History

- 2026-12-26: wraps that lie close together are no longer called `cross`. The first version called any new vertex within half a grid step of another part a crossing, so good traces of tight scrolls came out BAD and `Guard` stopped growing them. `cross` now means that the surface passes through itself, which also finds crossings between vertices. `fold` counts turns beyond 120 degrees instead of 90, and its limit is 0.1 instead of 0.02, because small wrinkles of published traces were over the old one; a fold that runs across the surface is still named at any share. Judge a trace again if the first version called it BAD for `cross` or `fold` (on top of `6972f9b`).
- 2026-12-26: first version on public `main` (added after `284f5ad2`).

## Related

- [meshqa](meshqa.md): checks of one finished surface.
- [certify](certify.md): the clean part of a finished trace.
- [windrules](windrules.md): winding rules for one trace.
- [predaudit](predaudit.md): checks the prediction that a tracer grows on.
