# windrules: rules every correct trace or winding count obeys, checked without labels

`python -m kit windrules` checks a traced surface, or a winding counter's labeled points, against rules a rolled papyrus obeys: windings nest, one turn is one spacing, no self-crossing, neighboring rows agree, no flat chords. It reads no labels and no CT.

| Field | Value |
| --- | --- |
| Id | `windrules` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit windrules rules`, `python -m kit windrules trace`, `python -m kit windrules points`, `python -m kit windrules power`, `from kit import windrules` |
| Code | `kit/windrules.py` |
| Tests | `tests/test_windrules.py` |
| Needs | Python 3.10 or newer, numpy. tifffile is optional: without it `trace` reads TIFFs with `kit/vc3d_io.py`. `power` uses `kit/planted.py` |
| Runs on | Any CPU. `power --n 10` (80 surfaces) took 48 s of CPU time (measured 2026-12-25 in a shared cloud container) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A rolled papyrus obeys rules that need no labels. Its windings nest in order around the scroll's axis, one turn further along a sheet is one sheet spacing further out (or in), a slice through a sheet never crosses itself, and two rows of one traced sheet lie on the same winding. A trace or a winding count that breaks a rule is wrong somewhere, or the umbilicus (the scroll's center line) it was checked with is.

`trace` checks a tifxyz trace (a folder of x, y and z grids). About the umbilicus every vertex has a radius and an angle, unwrapped along each run of valid vertices in a row. The spacing is measured from the trace itself, as the median one-turn step of each row.

- **NEST**: one turn further along a run, the trace is at least half a spacing further out. An inward slip onto a turn already traced fails.
- **SKIP**: one turn is at most one and a half spacings. A jump over a winding fails.
- **CROSS**: a row's curve, one slice through the sheet, never crosses itself.
- **AGREE**: vertical neighbors differ in radius by less than half a spacing. A band of rows on another winding fails along its edges. Real sheets tilt, so when the rows of a trace are far apart use `--agree-mode tilt`: each row-to-row step is measured against the closest neighboring step, so smooth tilt passes and a band edge still fails. Its blind spot is two adjacent rows that each jump the same way.
- **SAG**: no straight span of a run sags toward the umbilicus, the shape left when a hole is bridged by a flat chord.

`points` checks a winding counter's labeled points in angle bins that start at the counter's seam.

- **ORDER**: an outer sheet never has a smaller label.
- **STEP**: neighboring sheets within 1.5 spacings differ by exactly 1.
- **SPLIT**: one sheet in one cell has one label.

Status is Experimental because the rules are shown to work on synthetic spirals only (see Checks and controls). Passing does not make a trace right: a trace can obey every rule and sit on the wrong sheet everywhere, and a counter can be off by a constant. The rules are a necessary condition, never a score.

## When to use it

- To look for winding faults in a tracer's output of at least one turn, when no labels exist.
- To check the labels of a winding counter against their own order.
- To measure how often the rules catch a planted fault: `power`.

Do not use it:

- To accept or reject a real trace by itself.
- For relative winding steps between named points: use [windconsistency](windconsistency.md).
- To find the mesh edges where a sheet switch happens: use [meshqa](meshqa.md) `windaudit`.
- For a 3D self-intersection test of a mesh: use villa's `vc_tifxyz_selfcross`.
- On a trace whose rows (or columns) are not at about constant z: CROSS can then fail without a fault.
- On a trace shorter than one turn: NEST and SKIP then report UNCHECKED.

## Quick start

```bash
python -m kit windrules power --n 10
python -m kit windrules trace TIFXYZ --umbilicus UMB.json --json
python -m kit windrules points LABELS.npz --umbilicus X,Y --json
```

- `TIFXYZ`: a trace folder. `UMB.json`: the scroll's umbilicus (villa's control points as JSON) in the trace's voxels. `LABELS.npz`: x, y, z and w arrays. `X,Y`: a fixed axis.

`power --n 10` printed (2026-12-25, synthetic spirals, pitch 20 voxels):

```
family     expected    NEST   SKIP  CROSS  AGREE    SAG   any4    any
clean      CORRECT     0.00   0.00   0.00   0.00   0.00   0.00   0.00
hole       CORRECT     0.00   0.00   0.00   0.00   0.00   0.00   0.00
switch+1   INCORRECT   0.00   1.00   0.00   1.00   1.00   1.00   1.00
switch-1   INCORRECT   1.00   0.00   1.00   1.00   1.00   1.00   1.00
lens+1     INCORRECT   1.00   1.00   1.00   1.00   0.10   1.00   1.00
skip+2     INCORRECT   0.00   1.00   0.00   1.00   1.00   1.00   1.00
merger+1   INCORRECT   0.00   1.00   0.00   0.00   1.00   1.00   1.00
bridge     INCORRECT   0.40   0.40   0.20   0.40   1.00   0.40   1.00
wrongly flagged (clean, hole): 0.00; n 10 per family, noise 0.5 voxels; Model output on synthetic spirals
```

It worked when clean and hole show 0 and every other family shows 1 under `any`. `any4` is the four winding rules without SAG.

## Checks and controls

`power` is the control. It plants the defects of [planted](planted.md) into spiral surfaces with known windings. Every switch, lens, skip and merger must be flagged, and the clean and hole twins must not be. The table above is one run of it (Model output on synthetic spirals, seed 0, 10 surfaces per family). The four winding rules alone flagged 4 of 10 bridged holes, because a short chord stays within half a spacing of the sheet; with SAG all 10 were flagged.

`power --n 10 --tilt` adds spirals whose rows step outward by 0.4 to 0.7 spacings each. With `--agree-mode level` AGREE wrongly flagged all 10 clean tilted spirals; with `--agree-mode tilt` it flagged none, and still flagged every tilted spiral with a switch (2026-12-25, seed 0). Where rows step by about one spacing or more, AGREE cannot judge them and counts them as `too_steep`.

**Real traces.** The tool is not validated on real traces. The rules take each row of the grid as one slice at about constant z, and the tool does not check this. Where a row is not such a slice, CROSS can fail without any fault in the trace, so look at the z range of your rows first. Noise matters too: with `--noise 2` (voxels, on vertices 5 voxels apart) CROSS flagged every clean synthetic spiral. Read a FAIL on a real trace as a place to look, not as a proven defect, and a PASS only as the absence of the faults these rules can see.

Claim label: Model output (a property of the input geometry; never a reading and never a correctness score).

## Commands and options

### `python -m kit windrules rules`

```
usage: python -m kit windrules rules [-h] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | Print one JSON object instead of text lines |

### `python -m kit windrules trace`

```
usage: python -m kit windrules trace [-h] --umbilicus UMBILICUS
                                     [--along {cols,rows}] [--pitch PITCH]
                                     [--max-list MAX_LIST]
                                     [--agree-mode {level,tilt}]
                                     [--agree-tilt AGREE_TILT] [--json]
                                     tifxyz
```

| Option | Default | Meaning |
| --- | --- | --- |
| `tifxyz` | required | The trace: a tifxyz folder (x.tif, y.tif, z.tif) in voxels; a vertex with a coordinate at or below -1 is invalid |
| `--umbilicus UMBILICUS` | required | X,Y, villa's umbilicus JSON, or a text file of z y x rows |
| `--along ALONG` | `cols` | Which grid direction runs along the sheet around the scroll |
| `--pitch PITCH` | none | The sheet spacing in voxels; without it, measured from the trace |
| `--max-list MAX_LIST` | `50` | At most this many violations are listed (all are counted) |
| `--agree-mode AGREE_MODE` | `level` | AGREE on plain radius steps (level) or net of sheet tilt (tilt); use tilt on real traces whose rows are far apart |
| `--agree-tilt AGREE_TILT` | `1.0` | Tilt mode: the largest row-to-row step, in spacings, taken as tilt |
| `--json` | off | Print one JSON object instead of text lines |

### `python -m kit windrules points`

```
usage: python -m kit windrules points [-h] --umbilicus UMBILICUS
                                      [--pitch PITCH] [--bins BINS]
                                      [--zband ZBAND] [--seam SEAM]
                                      [--max-list MAX_LIST] [--json]
                                      points
```

| Option | Default | Meaning |
| --- | --- | --- |
| `points` | required | .npz (x, y, z, w), .npy (N, 4), .json or .csv |
| `--umbilicus UMBILICUS` | required | The scroll axis: X,Y (fixed), villa's umbilicus JSON (control_points x, y, z) or a text file of z y x rows, in the trace's voxels |
| `--pitch PITCH` | none | The sheet spacing in voxels; default measured from the input itself |
| `--bins BINS` | `72` | Angle bins; 72 are 5 degrees each |
| `--zband ZBAND` | none | Height of the z bands in voxels; without it, one band |
| `--seam SEAM` | `0.0` | The counter's seam angle in radians |
| `--max-list MAX_LIST` | `50` | At most this many violations are listed (all are counted) |
| `--json` | off | Print one JSON object instead of text lines |

### `python -m kit windrules power`

```
usage: python -m kit windrules power [-h] [--n N] [--seed SEED]
                                     [--noise NOISE]
                                     [--agree-mode {level,tilt}] [--tilt]
                                     [--tilt-range TILT_RANGE]
                                     [--agree-tilt AGREE_TILT] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--n N` | `20` | Planted surfaces per family |
| `--seed SEED` | `0` | Seed for sites and noise |
| `--noise NOISE` | `0.5` | Gaussian vertex noise in voxels added to every planted surface (default 0.5) |
| `--agree-mode AGREE_MODE` | `level` | The AGREE mode the surfaces are checked with |
| `--tilt-range TILT_RANGE` | `0.4,0.7` | LO,HI: row-to-row tilt of the tilted families, in spacings |
| `--agree-tilt AGREE_TILT` | `1.0` | Tilt mode: the largest row-to-row step, in spacings, taken as tilt |
| `--tilt` | off | Add the tilted families: tilt (clean, every row 0.4 to 0.7 spacings further out than the last) and tiltswitch+1, tiltswitch-1 (a switch on such a surface) |
| `--json` | off | Print one JSON object instead of text lines |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `RuleError()` | An exception | Nothing | Every refusal; the command prints it and exits 2 |
| `Axis(zs, xs, ys)` | An axis; `at(z)` gives `(x, y)` | `RuleError` from `Axis.load(spec)` | The umbilicus, linear between control points and constant outside them. `Axis.load` reads `X,Y`, villa's JSON or text rows of z, y, x |
| `check_trace(xyz, axis, along='cols', pitch=None, max_list=50, const=CONST)` | The `trace` record under Outputs | `RuleError` | `xyz` is an (H, W, 3) grid of x, y, z in voxels, NaN where invalid |
| `check_points(x, y, z, w, axis, pitch=None, bins=72, zband=None, seam=0.0, max_list=50, const=CONST)` | The `points` record under Outputs | `RuleError` | `w` is the winding label of each point |
| `load_points(path)` | `(x, y, z, w)` arrays | `RuleError`, `OSError`; `KeyError` for a missing key | From `.npz`, `.npy`, `.json` or `.csv` |
| `load_trace(path)` | (H, W, 3) floats, NaN where invalid | `RuleError`, `OSError` | Reads `x.tif`, `y.tif` and `z.tif`; not `mask.tif` or `meta.json` |
| `power(n=20, seed=0, noise=0.5, shape=(16, 1100), max_list=0, const=CONST, tilt=False, tilt_range=(0.4, 0.7))` | A dict: `table` (per family, the share each rule flags), `wrong_flag`, and `tilt_wrong_flag` with `tilt` | `RuleError` | The planted-defect control |
| `build_parser(p)` | The parser | Nothing | Adds the four actions to `p` |
| `cmd_windrules(a)` | Exit code | Nothing for `RuleError` and `OSError`, which it prints | What `python -m kit windrules` runs |
| `main(argv=None)` | Exit code | `SystemExit` on a usage error | |

`CONST` holds the thresholds and `RULES` one sentence per rule.

## Inputs

- `trace`: a tifxyz folder in voxels (x, y, z). A vertex with any coordinate at or below -1 is invalid. Each row must be a slice along the sheet at about constant z (`--along cols`), or each column with `--along rows`. The tool does not check the heights. It does refuse a trace that goes around the umbilicus in the other grid direction.
- `--umbilicus`: the axis in the same voxels as the input: `X,Y`, villa's JSON (`control_points` with x, y, z), or a text file with one `z y x` row per line. A wrong umbilicus makes every radius and angle wrong.
- `points`: x, y, z and a label w per point, as `.npz` (keys x, y, z, w), `.npy` (N rows of x, y, z, w), `.json` (a list of objects) or `.csv` (header `x,y,z,w`). Labels are winding numbers that step by one at the seam angle (`--seam`).

## Outputs

Text: `verdict V, spacing P`, one line per rule (`NAME VERDICT violations of checked`) and up to 10 violations. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `verdict` | string | FAIL if any rule fails; PASS if every rule passes; PASS_PARTIAL if some are UNCHECKED; UNCHECKED if all are |
| `rules` | object | Per rule: verdict (PASS, FAIL, UNCHECKED under 20 checks), violations, checked, share |
| `pitch` | float | The spacing used, in voxels |
| `violations` | list | Up to --max-list: rule, row, col (trace) or cell, r, labels (points), and the measured value |
| `violations_total` | int | All violations found |
| `directions` | object | trace: runs going outward and inward |
| `constants` | object | The thresholds: nest 0.5, skip 1.5, agree 0.5, sheet_gap 0.4, step_max 1.5, min_pairs 20; SAG: sag_z 6, sag_ratio 1.5, sag_far 6, sag_flat 2, sag_band 3, sag_scales 8 to 64 columns |
| `sag_noise`, `sag_scales` | float, object | trace: the vertex noise SAG measured (voxels) and, per scale, the largest inward and outward z and the best candidate's margin over its threshold |

| Exit code | Meaning |
| --- | --- |
| `0` | No rule failed (`trace`, `points`), or the table was printed (`rules`, `power`). Some rules may still be UNCHECKED (`PASS_PARTIAL`) |
| `2` | Bad input or a usage error; the reason is on stderr |
| `3` | At least one rule failed |
| `4` | Nothing was judged: every rule is UNCHECKED |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `kit windrules: ...`, exit code 2 | Bad input; the reason follows | See the rows below |
| `kit windrules: [Errno 2] No such file or directory: ...` | A file or folder is missing | Check the path |
| `PATH/x.tif: cannot read (ERROR: REASON)` | The TIFF is empty, cut short or of a kind that cannot be read | Copy or export it again |
| `the trace has no valid vertex` | Every vertex is -1 or NaN | Check the mesh |
| `PATH: x, y and z tifs must be 2-D grids of one size` | The three grids differ, or hold more than one plane | Export the tifxyz again |
| `a trace is an (H, W, 3) grid of x, y, z` | `check_trace` was given another shape | Pass an (H, W, 3) array |
| `umbilicus 'U': not X,Y and no such file` | `--umbilicus` is neither `X,Y` nor a file | Give `X,Y` or the umbilicus file |
| `umbilicus U: expected JSON control points or z y x rows` | The file has another layout | Use villa's JSON or rows of z, y, x |
| `the umbilicus needs at least one point, each with x, y and z`, `the umbilicus has a point that is not finite` | An axis with no point, or with NaN | Fix the umbilicus |
| `--pitch must be a positive number of voxels` | `--pitch` is 0, negative or not finite | Give the spacing, or leave it out |
| `--agree-tilt must be a positive number of spacings` | The same for `--agree-tilt` | Use the default |
| `--bins must be a whole number, 1 or more`, `--zband must be a positive number of voxels`, `--seam must be a finite angle in radians` | A `points` option that would judge nothing | Use the default |
| `the trace goes around the umbilicus in the other grid direction (B turns, against A with --along cols): give --along rows` (or the reverse) | No run covers a turn, and the other direction spans over 0.1 turn and over twice as much | Give the `--along` it names |
| `a segment spans more than 64 hash cells: the grid has a jump; check the input` | A row has a jump much longer than its usual step | Look at the trace near the jump; split it or mark the jump invalid |
| `cannot read PATH: give .npz, .npy, .json or .csv` | The points file has another extension | Convert it |
| `PATH: cannot read the points (ERROR: REASON)`, where REASON may be `expected N rows of x, y, z, w, got shape (...)` | The file is cut or empty, a key or column is missing, or a value is not a number | Write the file again |
| `PATH: x, y, z and w must be four lists of one length`, `x, y, z and w differ in length` | The four arrays do not fit together | Fix the file |
| `a spacing of P voxels does not fit these points: no two neighboring sheets lie within 1.5 spacings of each other, so no step can be checked. Check --pitch and the units` | `--pitch` is far too small | Give the spacing in the voxels of the points |
| `need at least two labeled points` | Fewer than two finite points | Check the file |
| `cannot estimate the spacing: give --pitch` | No cell holds two points | Give `--pitch`, or fewer `--bins` |
| `agree_mode is level or tilt, not ...` | A `const` passed from Python names another mode | Use `level` or `tilt` |
| `--tilt-range is LO,HI in spacings, such as 0.4,0.7` | `--tilt-range` is not two numbers | Give two numbers |
| `--n must be 1 or more, --seed 0 or more and --noise a finite number of voxels, 0 or more` | A bad number for `power` | Fix it |
| `--tilt-range needs 0 <= LO <= HI` | LO is negative or above HI | Give 0 <= LO <= HI |
| NEST and SKIP UNCHECKED | The trace covers less than one turn about the umbilicus | Nothing: these rules need a full turn |
| AGREE UNCHECKED with a large `too_steep` | The rows are too far apart for the tilt | Resample the trace with rows closer together |

## How it works

1. Radius and angle of every vertex about the axis at its z.
2. Per row, per contiguous run: unwrap the angle, take the run's direction, and for each vertex find the point exactly one turn further (linear interpolation between the two vertices that bracket angle + 2 pi on the cumulative maximum of the unwrapped angle). s dr is the radius change times the run's direction sign.
3. Spacing: per row, the median of the positive s dr (rows with fewer than 20 pairs use the trace's median), or --pitch.
4. NEST: s dr < 0.5 spacing. SKIP: s dr > 1.5 spacing. AGREE: |r(row + 1) - r(row)| > 0.5 spacing at the same column.
5. CROSS: every row's segments go into a uniform grid hash (cell = the 99th percentile segment length); candidate pairs in one row are tested for proper intersection; neighboring segments are excluded.
6. SAG: per run and scale w (8, 12, 16, 20, 24, 32, 40, 48, 64 columns), D = mean radius over the center half of the window minus the line through the two flank means, in unwrapped angle; D averaged over 3 consecutive rows and divided by its noise (vertex noise from the median absolute second difference of the radius) gives z. A band is flagged when its inward z exceeds 6, exceeds 1.5 times the largest outward z at that scale more than 6 w/4 columns away, and each of its rows is straight over the window's span (line-fit residual variance at most 2 times the vertex noise). Violations list the band's first row, the column, the scale, D and z.
7. Points: z bands and angle bins from the seam; radially sorted points split into sheets at gaps over 0.4 spacings (spacing: the median of the gaps above half the 99th percentile gap); each sheet's majority label; ORDER, STEP and SPLIT on adjacent sheets.

## Cost and time

`power --n 10` took 48 s of CPU time and the test file 66 s (2026-12-25, a shared cloud container). Time and memory on real traces were not measured here. It runs on CPU only.

## For agents

- **Command:** `python -m kit windrules trace TIFXYZ --umbilicus UMB.json --agree-mode tilt --json`.
- **Parse:** `verdict`, then `rules.NAME.verdict`; `violations` gives the grid row and column of each break.
- **Rerun:** Safe; it writes nothing.
- **Success:** exit 0 with verdict `PASS` (every rule was checked). `PASS_PARTIAL` means that a rule was UNCHECKED.
- **Not a pass:** a verdict on a trace whose rows are not at about constant z; a PASS with a wrong umbilicus; a PASS on a trace shorter than one turn; verdict `UNCHECKED` (exit 4).
- **Go-ahead:** Nothing for the checks. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** call a PASS a correct trace, or accept or reject a real trace on these rules alone.

## Tests

```bash
python -m unittest tests.test_windrules -v
```

37 tests on synthetic spirals and points: clean and holed spirals pass; planted switches, lenses, bridges and too little of a turn give the expected verdicts; tilt mode, its cap and its choice of neighbor; a wavy sheet; direction and `--along` symmetry; rows and columns swapped; a given pitch; a small `power`; ORDER, STEP, SPLIT and a wrong seam; the axis loaders; bad numbers, cut and odd files; the exit codes. They do not run on a real trace.

## History

- 2026-12-25: first version on public `main` (added after `c98cf21`).

## Related

- [planted](planted.md): the defects that `power` plants.
- [windconsistency](windconsistency.md): relative winding steps around loops.
- [meshqa](meshqa.md): `windaudit` flags the mesh edges that jump about one winding.
- [stackcheck](stackcheck.md): the order and spacing of consecutive segments.
