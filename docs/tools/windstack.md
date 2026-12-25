# windstack: check that windings lie one sheet apart in the order of their names

`python -m kit windstack audit` takes a set of traced windings, inner to outer, and checks from mesh geometry alone that each lies about one sheet spacing outside the one before it. It names the pairs that do not.

| Field | Value |
| --- | --- |
| Id | `windstack` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit windstack audit`, `from kit import windstack` |
| Code | `kit/windstack.py` |
| Tests | `tests/test_windstack.py` |
| Needs | Python 3.10 or newer, numpy. tifffile is optional: without it TIFFs are read with `kit/vc3d_io.py` |
| Runs on | Any CPU. A real stack was not timed |
| Network | None |
| Writes | Nothing by default (prints one JSON line). `--out OUT`: the full record. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

Traced windings often carry numbers in their names (`turn0`, `turn1` and so on), and people use those names to count windings: each is taken to be one sheet further out than the last. Two traces of one sheet, swapped names or a missing winding break that count.

`windstack audit` checks it. For each winding, a tifxyz folder, it takes the median distance of its vertices from the scroll's axis in each height band and 10 degree angle bin. It then compares each winding with the next one, in the order you give, and puts the pair in one class: ORDERED, CONTACT, NO_OVERLAP, WIDE, COINCIDENT or OUT_OF_ORDER. The stack passes when no pair is WIDE, COINCIDENT or OUT_OF_ORDER and at least one pair could be compared. Give `--pitch`, the sheet spacing in voxels, whenever you know it. Without it the tool takes the stack's own median step as the spacing, and needs at least 3 pairs in order to do so.

It is a small, quick check with a yes or no answer. [stackcheck](stackcheck.md) does the same job in more detail, vertex by vertex, and is the tool to use when you want to see where a stack is wrong.

It reads mesh geometry only: no CT, ink, labels or predictions. It does not say which winding of a failing pair is wrong, and it does not rename anything. Its classes are Model output about the meshes, not a statement about the papyrus.

## When to use it

- Before you use a set of numbered windings to count windings or to score a winding method.
- To list the windings to leave out of such a count (`excluded`).

Do not use it:

- To find where in a segment the fault lies: use [stackcheck](stackcheck.md).
- To check one surface by itself: use [meshqa](meshqa.md) or [windrules](windrules.md).
- To check relative winding counts between points: use [windconsistency](windconsistency.md).

## Quick start

```bash
python -m kit windstack audit --meshes MESHES --axis AXIS.json --names turn0,turn1,turn2,turn3 --out AUDIT.json
echo "exit $?"
```

- `MESHES`: a folder with one tifxyz folder per winding (`MESHES/turn0/x.tif`, `y.tif`, `z.tif`).
- `AXIS.json`: a JSON list of `[z, y, x]` points of the scroll's center line, in the meshes' voxels. This is not villa's `umbilicus.json`.
- `AUDIT.json`: where the full record goes.

On four made-up rings of radius 100, 118, 136 and 137 voxels it printed (2026-12-25):

```
{"ok": false, "reason": "1 of 3 pairs fail", "pitch_vox": 18.0, "counts": {"ORDERED": 2, "CONTACT": 0, "NO_OVERLAP": 0, "WIDE": 0, "COINCIDENT": 1, "OUT_OF_ORDER": 0}, "excluded": ["turn2", "turn3"]}
exit 1
```

With `--names turn0,turn1,turn2 --pitch 18` the same meshes give `"ok": true` and exit 0. Without `--pitch 18` those three do not pass, because two steps are too few to measure the spacing. It worked when the line parses as JSON; `ok` and the exit code say whether the stack passed.

## Checks and controls

The tests build stacks with a known answer, and the check must get each right: an even stack passes; a ring one voxel outside its neighbor is COINCIDENT; swapped names are OUT_OF_ORDER; a skipped winding is WIDE; sheets pressed together in a quarter of the bins are CONTACT and pass; partial windings are judged where they overlap; a stack in which no pair overlaps does not pass; and rings of 100, 118 and 154 voxels, where one winding is missing, do not pass with or without `--pitch`.

**What it cannot see:** without `--pitch`, a stack of four or more windings with every second one missing passes, because its steps are all alike. Steps that differ by more than 1.6 times do not pass without `--pitch`. A `--pitch` that is too large can pass too: 30 for a true 18 passes a stack with every second winding missing. So give the spacing that you measured on the scan.

The thresholds were set on made-up stacks like these. How often they are right on real stacks is not measured.

Claim label: Model output (the classes describe mesh geometry under a fixed rule).

## Commands and options

### `python -m kit windstack audit`

```
usage: python -m kit windstack audit [-h] --meshes MESHES --axis AXIS
                                     --names NAMES [--bands BANDS]
                                     [--pitch PITCH] [--out OUT] [--overwrite]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--meshes MESHES` | required | Folder that holds one tifxyz folder per winding |
| `--axis AXIS` | required | JSON list of `[z, y, x]` axis points |
| `--names NAMES` | required | Comma-separated winding names, inner first; a name with no folder is refused |
| `--bands BANDS` | none | Height bands as `z0:z1,z0:z1`; without it, one band from the lowest to the highest axis point, or over the meshes' own heights when the axis has one height only |
| `--pitch PITCH` | none | Sheet spacing in voxels; without it, the stack's own median step, which needs 3 pairs in order and even steps |
| `--out OUT` | none | Write the full record here as JSON |
| `--overwrite` | off | Replace an existing `--out` file. Without it an existing file is refused. An input file is always refused |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `StackError()` | An exception | Nothing | Every refusal; the command prints it and exits 2 |
| `radial_bins(xyz, axis_zyx, bands, angle_bin_deg=RULE['angle_bin_deg'], min_vertices=RULE['min_vertices'])` | dict of `(band index, angle bin)` to median radius | Nothing | `xyz` is an (N, 3) array of x, y, z. Vertices that are not finite, or have x or z at 0 or below, are dropped |
| `pair_stats(inner, outer, pitch, rule=None)` | dict: `shared_bins`, `class` and, with enough overlap, the steps and shares under Outputs | Nothing | The class of one pair from their radial bins; `rule` overrides keys of `RULE` |
| `audit(bins_by_name, names, pitch=None, rule=None)` | The record under Outputs | `StackError` for a bad pitch | Names without bins are dropped |
| `read_tifxyz(folder)` | (N, 3) floats of x, y, z | `StackError`, `OSError` | `mask.tif` is not read |
| `parse_bands(text)` | List of `(z0, z1)` | `StackError` | |
| `load_axis(path)` | List of `[z, y, x]` | `StackError`, `OSError` | |
| `build_parser(ap)` | The parser | Nothing | Adds the `audit` action |
| `cmd_windstack(a)` | Exit code | Nothing for `StackError` and `OSError`, which it prints | What `python -m kit windstack` runs |
| `main(argv=None)` | Exit code | `SystemExit` on a usage error | |

## Inputs

- **Meshes:** tifxyz folders with `x.tif`, `y.tif` and `z.tif`, in voxels, all in one scan's frame. Vertices at -1 are holes.
- **Axis:** a JSON list of one or more `[z, y, x]` points in the same voxels. Between points the center is interpolated in z; beyond the ends it stays at the end point.
- **Names:** inner to outer. The tool takes your order and does not sort.

## Outputs

One JSON line:

| Field | Type | Meaning |
| --- | --- | --- |
| `ok` | bool | True when no pair fails, at least one pair was compared, and the spacing was given, or measured on 3 pairs or more with even steps |
| `reason` | str or null | Why `ok` is false |
| `pitch_vox` | float or null | The sheet spacing used, in voxels |
| `counts` | object | Pairs in each class |
| `excluded` | list of str | The windings of failing pairs |

`--out` writes these fields and:

| Field | Type | Meaning |
| --- | --- | --- |
| `rule` | object | The thresholds |
| `pitch_given` | bool | Whether `--pitch` was given |
| `windings` | list of str | The names, in order |
| `bins` | object | Bins covered by each winding |
| `pairs` | list | One object per pair: `inner`, `outer`, `shared_bins`, `class` and, with enough overlap, `median_step_vox`, `median_step_pitch`, `outside_share` and `coincide_share` |
| `bands` | list | The height bands |

| Exit code | Meaning |
| --- | --- |
| `0` | The stack passes |
| `1` | A pair fails, no pair could be compared, or the spacing could not be measured: too few pairs in order, or uneven steps (`reason` says which) |
| `2` | Bad input or a usage error; the reason is on stderr |

## Failure modes

Bad input gives one line on stderr and exit code 2.

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` | A missing or wrong argument | Check the command against Commands and options |
| `kit windstack: ...` | Bad input; the reason follows | See the rows below |
| `no folder under MESHES for: NAME, NAME` | A name has no tifxyz folder | Fix the name or the path |
| `--names needs at least two different winding names` | One name, or a name given twice | Give two or more |
| `--pitch must be a positive number of voxels` | `--pitch` is 0, negative or not finite | Give the spacing, or leave it out |
| `--bands is z0:z1,z0:z1 with z0 <= z1` | `--bands` has another form | Write pairs of heights |
| `PATH: not a JSON list of [z, y, x] points (...)`, `PATH: not a JSON list of [z, y, x] points` | The axis file has another layout, such as villa's `umbilicus.json` | Write a list of `[z, y, x]` |
| `FOLDER/x.tif: cannot read (ERROR: REASON)` | The TIFF is empty, cut short or of a kind that cannot be read | Copy or export it again |
| `FOLDER: no valid vertex` | Every vertex of that winding is -1 or NaN | Check the mesh |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link; `mask.tif` and `meta.json` of a surface count too. `--overwrite` does not change this | Give another path |
| `FILE: given for two outputs` | Two outputs name one file | Give each its own path |
| `FILE: is a folder, not a file to write` | The output path is a folder | Give a file name |
| `FILE: is a link; give the file itself` | The output path is a symbolic link | Give the real path |
| `FILE: its folder does not exist` | The folder of the output is missing | Make it first |
| `FOLDER: x, y and z tifs differ in shape` | The three grids do not fit together | Export the tifxyz again |
| `[Errno 2] No such file or directory: ...` | The axis file or a grid is missing | Check the path |
| `"reason": "only N pairs lie in order, too few to measure the sheet spacing (3 needed): give --pitch"` | A short stack without `--pitch` | Give `--pitch` |
| `"reason": "the steps run from A to B voxels, too uneven to take the sheet spacing from them: give --pitch"` | The largest step is over 1.6 times the smallest: a winding may be missing | Give `--pitch`; WIDE pairs then show the gap |
| `"ok": false` with `"pitch_vox": null` | No pair shares enough bins with the next winding outside | Check the order of the names, or give `--pitch` |
| Every pair is NO_OVERLAP | The bands hold too few vertices, or the meshes and the axis are in different frames | Check the frame and `--bands` |

## How it works

1. The vertices of each mesh are split into height bands. A band with fewer than 50 vertices (`min_vertices`) is left out.
2. The axis is interpolated at each vertex's z. Angles are binned every 10 degrees (`angle_bin_deg`), and each bin keeps the median radius.
3. The spacing is `--pitch`, or the median step of the pairs whose next winding lies outside. Without `--pitch` the stack passes only if at least 3 pairs (`min_steps`) are ORDERED or CONTACT and the largest step is at most 1.6 times the smallest (`max_pitch`).
4. A pair with fewer than 12 shared bins (`min_bins`) is NO_OVERLAP: it is not judged and does not fail.
5. If fewer than 0.8 of the shared bins (`min_outside`) put the next winding outside, or the median step is under 0.5 spacings (`min_pitch`), the pair is COINCIDENT when at least 0.2 of the bins (`max_coincide`) lie within 5 voxels of each other (`coincide_vox`), else OUT_OF_ORDER.
6. Otherwise a median step over 1.6 spacings (`max_pitch`) is WIDE: a winding may be missing. The rest are CONTACT when at least 0.2 of the bins touch, else ORDERED.

`coincide_vox` is in voxels, so it means a different distance at each scan resolution. Pass another `rule` from Python if 5 voxels is too much for your spacing.

## Cost and time

It runs on CPU only. Three audits of up to four made-up meshes of 14,400 vertices took under 1 s together (2026-12-25). A real stack was not timed.

## For agents

- **Command:** `python -m kit windstack audit --meshes MESHES --axis AXIS.json --names N1,N2,N3 --pitch PITCH --out AUDIT.json`.
- **Parse:** `ok`, `reason`, `counts` and `excluded` from stdout; `class` and `median_step_pitch` of each pair from the `--out` file.
- **Rerun:** `--out` refuses an input file, and an existing file unless `--overwrite` is given.
- **Success:** exit 0 and `ok` true. Exit 1 is a valid answer, not a crash.
- **Not a pass:** `ok` true with many NO_OVERLAP pairs, which were not judged; `ok` true with `pitch_given` false, when the stack could lack every second winding.
- **Go-ahead:** Nothing for the check. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** call the classes a reading of the scroll.

## Tests

```bash
python -m unittest tests.test_windstack -v
```

15 tests on made-up rings: the classes above, noise within a spacing, a missing winding, uneven steps, a stack with nothing to judge, an axis of one point, cut and empty grids, output paths, and the command on tifxyz folders with its refusals. They do not use real meshes, several bands or a tilted axis.

## History

- 2026-12-25: first version on public `main` (added after `c98cf21`).

## Related

- [stackcheck](stackcheck.md): the detailed check of consecutive segments.
- [meshqa](meshqa.md): checks of one surface.
- [windrules](windrules.md): winding rules for one trace.
- [windconsistency](windconsistency.md): relative winding counts between points.
