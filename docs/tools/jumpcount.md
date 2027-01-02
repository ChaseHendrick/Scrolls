# jumpcount: how often did a traced sheet slide onto its neighbor?

Counts sheet jumps in traced sheet pieces against a reference that you trust, and keeps them apart from holes and from places where the reference itself is wrong. One file, numpy and scipy only. Tested on made-up data only.

| Field | Value |
| --- | --- |
| Id | `jumpcount` |
| Status | Experimental |
| Kind | script |
| Area | Surfaces and tracing |
| Run | `python3 scripts/jumpcount/jumpcount.py count`, `python3 scripts/jumpcount/jumpcount.py example` |
| Code | `scripts/jumpcount/jumpcount.py` |
| Tests | `tests/test_jumpcount.py` |
| Needs | Python 3.10 or newer, numpy and scipy. Traced pieces and a reference as arrays in one `.npz` file |
| Runs on | Any CPU, one core: the example 1 to 2 s, a cube of 256 voxels with 10 reference sheets about 3 s (measured 2027-01-02, busy cloud container) |
| Network | None |
| Writes | `example --out FILE` writes that file. Otherwise nothing: it prints only |
| Go-ahead | Not needed |
| Released | Public `main` since 2027-01-02 |
| Checked | 2027-01-02 against commit `814a9bf` |

## What it does

A rolled scroll in a CT scan is a stack of thin sheets, often only a few voxels apart. Programs that trace the sheets sometimes slip: a traced surface follows one sheet, then goes on along the next one. This is called a sheet jump, or a sheet switch. Text read across a jump belongs to two different places of the scroll.

For every vertex of the reference, `jumpcount` asks where the traced sheet that belongs there went. It keeps four answers apart:

| Class | Meaning |
| --- | --- |
| right | the traced sheet is here |
| jump | it lies on the next sheet instead, or a loose piece on the next sheet has the shape of the gap here |
| doubt | it lies between two sheets: it is on its way over, or the reference is wrong here |
| hole | no traced piece that belongs to this sheet is near: mostly, nothing was traced |

One counted jump is one connected group of "jump" vertices on one reference sheet.

**What a count is worth.** On made-up crops it found 0.84 of the jumps between inner sheets, and invented 0.03 a crop in the worst of the three sets that had a bar. Traded pieces, doubled surface and a wrong reference gave more false ones (see [Checks and controls](#checks-and-controls)). So it misses about one jump in six, and now and then it counts one jump twice. A slide that takes more than half of a traced piece can count as none at all. It was never checked against a real scroll whose jumps are known. Never quote a count without saying this; the program prints it every time.

## When to use it

- To compare two ways of tracing the same place, when you have a reference for that place and the breaks between traced pieces are about equally wide in both.

Do not use it:

- **without a trusted reference.** It cannot tell which of two surfaces is right. Where the reference sits on the wrong sheet it may report a jump that is not there;
- to say that a traced surface is free of jumps. A count of 0 means that none was seen;
- to say how much of a surface lies on the wrong sheet. It counts places, not area;
- to compare two tracings whose breaks differ in width. The one with wider breaks shows fewer jumps because more are missed.

## Quick start

```bash
python3 scripts/jumpcount/jumpcount.py example --out roll.npz
```

It printed:

```text
Made-up roll: one piece of sheet 4 was slid onto sheet 5, and sheet 2 got a hole.
1 jump counted on 8 reference sheets
  sheet 4, 142 vertices about row 17, column 18, voxel [68.0, 70.5, 72.0]
Scored 6272 vertices: right 0.965, jump 0.023, doubt 0.000, hole 0.013
Tested on made-up crops only: it found 0.84 of the jumps between inner sheets and invented 0.03 a crop in the worst of the three sets that had a bar. Traded pieces, doubled surface or a wrong reference give more, one jump can show as two places, and a slide that takes more than half of a piece can count as none, so read the count as rough.
Note: The test used cubes of 256 voxels: its number of false jumps is for one such cube.
As planted: the jump was counted and the hole was not.
```

It worked when the last line says "As planted" and the exit code is 0. The example makes a small spiral roll, cuts one piece out of a sheet and lays it on the next sheet, punches a hole in another sheet, shuffles all pieces, and counts. `roll.npz` is then a file in the right format to look at:

```bash
python3 scripts/jumpcount/jumpcount.py count roll.npz --json
```

Sheets, rows and columns are counted from 0. "voxel" is the middle vertex of the place, in the axis order of your arrays.

## Checks and controls

The rule, the measures and the bars were written down before the test crops were made, and the test was run once. It used 30 made-up crops of 256 voxels a side: spiral sheets 10 to 18 voxels apart, in half of the crops pressed together to 6 to 8 in one wedge, with 10 reference sheets each. The traced sheets wobbled by about half a voxel, every sheet had one straight break, and 6 voxels were lost on each side of every sharp jump. They came as loose pieces in shuffled order. 140 jumps were planted, 1, 3 or 10 in a crop.

The generator of these crops is not published, so you cannot repeat this test from this repository, only the example and the unit tests.

An inner jump goes from one reference sheet to another. An edge jump leaves the block of reference sheets. A sharp jump is a clean step. A sloped jump slides over within 10 to 40 voxels. A jump counts as found when a counted place overlaps it on its sheet and lies, in the median, within 10 voxels of its rim; one place can find only one jump. A patch counts as marked when at least half of it is in doubt.

| Measure | Result | Bar set before |
| --- | --- | --- |
| Inner jumps found | 0.84 (94 of 112) | 0.75 |
| of these, sharp | 0.74 (45 of 61) | 0.55 |
| of these, sloped | 0.96 (49 of 51) | 0.80 |
| Edge jumps found, sharp / sloped | 0 of 14 / 14 of 14 | none |
| False jumps a crop, sheets without a planted jump or hole | 0 | 0.1 |
| Crops with no false jump at all, the same sheets / the same moved by 1 voxel | 30 of 30 / 30 of 30 | 28 of 30 |
| False jumps a crop, sheets with holes (5 or 15 percent) | 0.03 (1 in 30 crops) | 0.1 |
| False jumps a crop, beside real jumps | 0 | 0.1 |
| Error of the hole share, few / many holes | 0.3 / 0.5 percentage points | 2 |
| Patches of wrong reference marked as doubt, off by half / a whole spacing | 0.95 / 1.00 | 0.80 |

These had no bar. They show where the count goes wrong:

| Case | Result |
| --- | --- |
| Two pieces that trade places, sharp | 0.013 found (1 of 75) |
| Two pieces that trade places, sloped | 0.97 found (63 of 65) |
| Counted places beside trades that match no planted jump | 62 on 30 crops, counted as false. All lie on the other sheet of the trade, within 10 voxels of it |
| Patches of the reference on the wrong place, traced sheets right | 51 false jumps on 30 crops (in 10 of them), 33 of them one vertex small |
| Only 2 voxels lost on each side of a sharp jump | 0.87 of inner jumps found |
| 10 voxels lost on each side of a sharp jump | 0.44 of inner jumps found, no sharp one |

**What the test does not show:**

- **Anything about real surfaces.** All crops were made up, by the same generator on which the rule had been tuned. Faults of another kind were not tried.
- **That a count can only be too low.** The 140 planted jumps gave 123 counted places: 108 matched a jump, and 15 more lay beside one. In 4 of the 30 crops more places were counted than jumps were planted.
- **Long slides.** A piece belongs to the reference sheet on which most of it lies. When more than half of it has slid, that is the next sheet, and the part that is still right reads as a hole. Such a slide can give 0 jumps, often without a note.
- **Traded pieces.** When two loose pieces have traded places exactly, both gaps are filled and nothing is left to see.
- **Wide breaks.** An empty band of more than about 16 to 20 voxels between a slid piece and its gap hides the jump.
- **Smooth swaps.** In one made-up crop two sheets traded places smoothly. Up to a quarter of the sheet nearly all of it was flagged. From 0.4 of the sheet on, only 0.04 to 0.13 of the sheet was flagged.
- **Jumps over more than one sheet.** A loose piece two sheets away reads as a hole, and so does a sharp jump out of the block of reference sheets. A piece that slopes over two sheets can count as one jump round a hole.
- **Mirrored points, and a reference with a sheet left out.** Traced points that are mirrored along one axis can come through with a count and no warning that names the fault. Where a reference sheet is missing, a jump onto it reads as a hole. A note says so only when the gap is much wider than the others and at least four sheets are given.
- **Small pieces.** Pieces of fewer than about 300 points (17 by 17 voxels) are ignored or may be: the exact limit, near 260, depends on how much of the piece lies inside the cube.
- **Copies.** A second copy of the next sheet that happens to fill a hole looks just like a jump. In the test almost none of the surface was there twice. In earlier trials with a tenth of it doubled there were 0.17 false jumps a crop where sheets had holes, and up to 0.42 beside real jumps.
- **A shift of everything.** When all traced sheets, or the whole reference, are off by one sheet, nothing shows.

Claim label: Model output (geometry on made-up data)

## Commands and options

### count

`jumpcount.py count FILE [--side SIDE] [--json]`

| Option | Default | Meaning |
| --- | --- | --- |
| `FILE` | required | `.npz` with `points`, `mask`, `V`, `N` and optionally `side` |
| `--side` | the file's, else 256 | Side of the cube in voxels |
| `--json` | off | Print JSON |

### example

`jumpcount.py example [--out FILE] [--json]`

| Option | Default | Meaning |
| --- | --- | --- |
| `--out` | none | Also write the made-up input to this file; `.npz` is added when it is missing |
| `--json` | off | Print JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `count(points, mask, V, N, side=256)` | The report as a dictionary | `Refused`, with the check's name in `code` | Checks the input first |
| `follow(points, mask, V, N, side=256)` | Classes and offsets, each (R, rows, columns) | Nothing of its own | The tested code, without checks |
| `events(flag)` | List of (sheet, places) | Nothing of its own | Places are vertex indices times 4 |
| `example(side=128, seed=1)` | Input arrays and what was planted | Nothing of its own | Made-up data |

## Inputs

One `.npz` file with these arrays:

| Array | Shape | What it holds |
| --- | --- | --- |
| `points` | (K, A, B, 3) | K traced pieces, each a grid of points **about 1 voxel apart** |
| `mask` | (K, A, B) | True where a piece has a point; what lies outside the mask is never looked at |
| `V` | (R, ROWS, COLS, 3) | The reference: R sheets **in the order in which they lie**, none left out, a vertex **about every 4 voxels** |
| `N` | (R, ROWS, COLS, 3) | The unit normal of the reference at each vertex; it may point to either side |
| `side` | one whole number | Side of the cube in voxels; 256 when missing. Give it for any other size, or the margin at the far faces is wrong |

- **Units:** voxels of the scan, not micrometers.
- **Origin:** the first voxel of the cube is 0. Subtract the corner of your cube from scan coordinates.
- **Axis order:** z, y, x in the example. Any order works when `points`, `V` and `N` share it. A wrong order of the traced points is mostly refused, not always: where a roll looks much the same both ways, a count can come through. Check the order yourself.
- **Precision:** do not round points to whole voxels, or they may be refused as too sparse.
- **Pieces:** hand over each connected traced piece by itself, cut where the tracing breaks. Their order does not matter, and no winding numbers are needed.

Vertices within 8 voxels of a face of the cube are not scored.

## Outputs

| Field | Type | Meaning |
| --- | --- | --- |
| `jumps` | int or null | Counted places; null when refused |
| `places` | list | `sheet`, `vertices`, `row`, `column` and `at` (voxel) of each |
| `share` | object | Share of scored vertices that are right, jump, doubt and hole |
| `scored_vertices`, `scored_share` | int, float | How much of the reference was scored |
| `reference_sheets`, `sheets_not_seen` | int, list | Sheets given, and those on which nothing was scored or met |
| `sheet_spacing`, `side` | float, int | In voxels |
| `notes` | list | Where the input leaves what was tested |
| `test`, `worth` | object, str | The two numbers that go with every count |
| `refused`, `why` | str | Only when refused |

| Exit code | Meaning |
| --- | --- |
| `0` | Counted; for `example`, also as planted |
| `1` | `example` did not find what it had planted |
| `2` | Input refused, or a wrong argument; no count |

## Failure modes

A refusal is one line that starts with `jumpcount: refused, no count:` and then says why.

| What you see | Why | What to do |
| --- | --- | --- |
| `jumpcount: refused, no count:` and one of the texts below | The input fails a check | Mend the input; do not lower the limit |
| `cannot read`, `has no array named`, `must be`, `must hold`, `cannot write` | The file is damaged or cannot be written, or an array is missing, has the wrong shape or does not hold plain numbers | Write the format under Inputs |
| `mask selects no point`, `NaN or infinite`, `is finite` | Nothing to count, or broken numbers | Take bad points out of the mask; cut the reference to a full grid |
| `a jump needs at least two to go between` | One reference sheet | Give its neighbors too |
| `does not lie between sheets`, `the same sheet twice` | The reference is not in order, or holds a sheet twice (closer than 3 voxels) | Sort it; drop the copy |
| `do not have length 1`, `do not stand on the surface` | The normals are not unit normals, or have another axis order than `V` | Compute them from `V` |
| `of the reference lies in the cube` | Less than a quarter of the reference can be scored, most often because of scan coordinates | Subtract the corner of the cube |
| `voxels apart; the rule was tested at 4`, `more than 1.4 voxels apart` | The reference or the traced points have another spacing | Resample |
| `found sheets were met at only` | Less than half of the reference was met: too little was traced, or axis order, origin or scale differ | Check the input before you count |
| `lie between reference sheets` | More than a tenth of the scored reference is in doubt: a wrong reference, or axis order, origin or scale differ | Check the input, then the reference |
| `NOT as planted: do not use this copy.` | The copy or its packages behave differently | Run the tests |

The limits are choices, not results of the test. They do not catch every wrong input. Within them it still counts but adds a note, for example when a reference sheet was not met at all, when one seems to be missing between two others, when there are more holes than in the test, or when part of the reference may be wrong.

## How it works

Each piece gets a home: the reference sheet on which more of its points lie than on any other, if at least half of them lie on some sheet (within 0.35 of the local spacing). From each reference vertex the pieces at home there are looked up along the normal, 1 voxel to the side at most, out to one and a half spacings. What is missing is a hole, unless a loose piece on the next sheet fits the gap: at least 0.7 of it lies over missing surface, at least half of it doubles what was found on that sheet, and at least 0.7 of its rim is found, after an empty band of at most 4 vertices.

## Cost and time

Nothing to pay. About 3 s for a cube of 256 voxels with 10 reference sheets, on one core. Memory was not measured.

## For agents

- **Command:** `python3 scripts/jumpcount/jumpcount.py count FILE --json`.
- **Parse:** `jumps`, then `share`, `sheets_not_seen` and `notes`.
- **Rerun:** Safe; `example --out` overwrites its file.
- **Success:** Exit code 0 and `jumps` a number.
- **Not a pass:** `jumps` 0 is no proof of a clean surface. A count with notes lies outside what was tested.
- **Go-ahead:** Nothing.
- **Never:** Quote a count without 0.84 found and 0.03 invented on made-up crops; change the tested part of the file without a new test.

## Tests

```bash
python -m unittest tests.test_jumpcount -v
```

Twelve made-up cases, nine of them with an exact count, each limit of the rule changed in turn, wrong inputs for each refusal, and each check of the arrays taken out in turn. Others try the long slide, a missing reference sheet, swapped axes and damaged files. One test pins the text of the tested part, since 0.84 and 0.03 belong to exactly that code. No real surface is among them.

## History

- 2027-01-02: first public release, prepared from commit `814a9bf`.

## Related

- [stackcheck](stackcheck.md): checks the order and spacing of consecutive traced surfaces from their shape alone, without a reference.
- [planted](planted.md): made-up surfaces with sheet switches and other defects, with the answer for every vertex.
- [defectbench](defectbench.md): a made-up bench for tools that look for such defects.
