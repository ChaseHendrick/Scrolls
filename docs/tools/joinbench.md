# joinbench: made-up rolls with known sheet numbers, to test ways of numbering surface patches

Makes a rolled scroll whose sheet numbers are known, cuts its surface into overlapping patches, adds wrong joins and patches that cross onto the next sheet, and scores anybody's way of giving each patch its sheet number.

| Field | Value |
| --- | --- |
| Id | `joinbench` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Scoring and controls |
| Run | `python -m kit.joinbench make`, `python -m kit.joinbench tree`, `python -m kit.joinbench score`, `from kit import joinbench` |
| Code | `kit/joinbench.py` |
| Tests | `tests/test_joinbench.py` |
| Needs | Python 3.10 or newer, numpy, scipy |
| Runs on | Any CPU, about a second per command at the default shares (measured 2027-01-02, 4-core cloud container) |
| Network | None |
| Writes | `make`: `patches.npz`, `joins.json` and `key.json` in the folder of `--out`; `tree`: the file of `--out`; `score`: nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2027-01-02 |
| Checked | 2027-01-02 against commit `05d8ccb` |

## What it does

The surface of a rolled scroll is often put together from thousands of small patches. Two patches that overlap are joined, and each patch then needs a sheet number: how many turns of the roll lie below it. Some joins are wrong, because they tie a patch to the next sheet. Some patches are wrong themselves, because they start on one sheet and run on over the next. On a real scroll nobody knows the right numbers, so it is hard to say how well a way of numbering works.

`joinbench` makes a roll where they are known. `make` winds one sheet 30 times round a core, with waves, uneven spacing and places where the sheets are pressed together. It cuts the sheet into overlapping patches, loses some, joins the rest and plants the faults. `score` compares a number for each patch with the truth. `tree` is a textbook baseline, so that you can see one complete round.

A way of numbering reads `patches.npz` and `joins.json`. It must not read `key.json`, which holds the answers.

It tests the step from patches to numbers only. There is no scan, no surface prediction and no ink in it, and a good score is not a result about a scroll.

## When to use it

- To compare ways of numbering patches on the same rolls with the same faults.
- To find the amount of wrong joins or crossing patches at which your way breaks.

Do not use it:

- to check the joins of a real surface: [loopcert](loopcert.md) says which of them the loops can vouch for;
- to test a tool that repairs or warns about one mesh: use [defectbench](defectbench.md).

## Quick start

From a clone of this repository:

```bash
python -m pip install numpy scipy
python -m kit.joinbench make --seed 2028 --wrong 0.05 --crossing 0.02 --out BENCH
python -m kit.joinbench tree BENCH --out BENCH/tree.json
python -m kit.joinbench score BENCH BENCH/tree.json
```

- `BENCH`: a new folder.

It printed:

```
2179 patches, 7748 joins; 387 joins planted wrong, 44 patches cross and put 155 more joins off
numbers of 2179 patches written
largest piece: 2179 of 2179 patches, 0.9362 wrong, 1.0000 of the found surface (the true numbers: 1.0000)
all patches: 0.9362 wrong, 1 pieces
```

It worked when each command ends with exit code 0. To test your own way, write a number for each patch to a file like `tree.json` and score that. The baseline takes the joins with the largest overlap first and never looks at the others, so one wrong join among those it takes shifts everything behind it.

Try more than one seed. One roll is one draw, and rolls differ.

## Checks and controls

All checks run in `tests/test_joinbench.py`, on rolls of the seeds 2027, 7 and 8:

- **The baseline is right without faults and wrong with them.** With no wrong join and no crossing patch the tree numbers every patch right. With 5 percent wrong joins, or with 2 percent crossing patches alone, over 30 percent of its numbers are wrong.
- **The true numbers score 0 wrong**, with and without faults, and so do the true numbers plus any one whole number.
- **Numbers from shuffled joins score badly.** With the second patches of all joins shuffled, over 80 percent of the tree's numbers are wrong.
- **The faults are what the key says.** Each planted join is off by one sheet, every other join between patches that do not cross is right, and the points of the patches that do not cross lie on the sheet of their number, up to the noise.
- **The same seed gives the same files**, byte for byte, when `make` runs twice on one computer. Another version of numpy or scipy may give other bytes.

**What the two files for the solver give away.** Patch ids and the order of the joins are shuffled. The files hold no seed and no share of faults. Each point has noise. Angles are stored in 32 bits, because the last digits of a 64 bit angle would show the turn it was taken from. The weight of a wrong join is the overlap of the two places, as for a right join, and its two patches are chosen to lie to each other as those of right joins do. The tests check that the id says nothing about the number, and that neither the place in the list nor the weight tells a wrong join.

**The points give most planted joins away.** Where the two patches of a planted join overlap, they lie one sheet spacing apart, and the noise is only half a voxel. On seeds 2028 to 2030 that distance alone told planted joins from the others with an AUC of 0.99 (measured once on 2027-01-02). On a real surface this is harder. So say with every score whether the way read the points or only `joins.json`.

Without that distance, weak hints remain. Joins that a crossing patch puts off have smaller overlaps than others (AUC 0.72 to 0.78 on the same three rolls). A classifier that learned from 20 other rolls how far apart the two patches of a wrong join lie along the sheet and in height told wrong joins from right ones with an AUC of 0.60 to 0.62 on three rolls (0.5 is chance; measured once on 2027-01-02, not part of the tests). Part of it is meant: wrong joins are more common where sheets are pressed.

**Limits:**

- The geometry is made up. Real papyrus is torn, folded and crushed.
- Patches lie exactly on their sheets, up to a noise of half a voxel, so the points are cleaner than those of a real surface, and they give most planted joins away (see above).
- Each crossing patch crosses once, along a straight line.
- The amounts of faults are chosen, not measured on any scroll. A share at which a way breaks here says nothing about where it breaks on a scroll.
- The sheet is given one length per turn for all heights, though the waves make it differ a little.
- Anyone who knows the seed, or tries seeds until the patches fit, can make the key. The bench helps honest tests; it does not stop a cheat.

Claim label: None. A score is a property of the numbers supplied and of a made-up roll.

## Commands and options

### `python -m kit.joinbench make`

```
usage: python -m kit.joinbench make [-h] --seed SEED [--wrong WRONG]
                                    [--crossing CROSSING] --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--seed SEED` | required | Whole number of 0 or more that fixes everything that is drawn |
| `--wrong WRONG` | `0.05` | Share of planted wrong joins, 0 to 0.2. It counts against the right and the planted joins together |
| `--crossing CROSSING` | `0.02` | Share of the patches that cross onto the next sheet, 0 to 0.2 |
| `--out OUT` | required | A new or empty folder |

### `python -m kit.joinbench tree`

```
usage: python -m kit.joinbench tree [-h] --out OUT FOLDER
```

| Option | Default | Meaning |
| --- | --- | --- |
| `FOLDER` | required | A folder from `make`; `key.json` is not read |
| `--out OUT` | required | The numbers, a JSON file |

### `python -m kit.joinbench score`

```
usage: python -m kit.joinbench score [-h] [--json] FOLDER NUMBERS.json
```

| Option | Default | Meaning |
| --- | --- | --- |
| `FOLDER` | required | A folder from `make` |
| `NUMBERS.json` | required | One whole number for each patch (see Inputs) |
| `--json` | off | Print the score as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `build(seed, wrong=0.05, crossing=0.02, **kw)` | `(patches, joins, key)`, the contents of the three files | `ValueError` on a bad seed or share, or when there is no room for the faults | `kw` goes to `Roll`, for example `turns=12` |
| `tree(n, joins)` | Array of n whole numbers | Nothing | The baseline |
| `read_numbers(text, n)` | Array of n whole numbers | `ValueError` | The checks of a `NUMBERS.json` |
| `score(numbers, joins, key)` | The fields under Outputs | Nothing | `numbers` has one whole number a patch |
| `Roll(seed, turns=30, core=130.0, pitch=13.0, height=640)` | The made-up roll; `radius(k, a, z)`, `tight(a, z)` and `xyz(t, z)` give its shape | Nothing | Lengths in voxels |
| `main(argv=None)` | Exit code | Nothing | The command line |

## Inputs

`NUMBERS.json` is one UTF-8 JSON object with a whole number for every patch, such as `{"0": 12, "1": 7}`. `7.0` counts as 7. A missing, doubled or unknown patch and a number that is not whole are refused.

Which number each patch should get, up to one whole number added to all:

- The roll's axis is the line x = 0, y = 0. The sheet winds outward as the angle grows. The number of a place is the count of whole turns from the inner end, and it goes up by one where the sheet passes angle 0, the half line y = 0, x > 0.
- A patch has the number of its middle.
- **A patch that crosses has no single right number.** The rule is the sheet its larger part lies on, which is the sheet of its middle.

## Outputs

`make` writes three files. Lengths are in voxels.

| File | Holds |
| --- | --- |
| `patches.npz` | `points`: N x 3 float32, the places x, y, z on all patches, each standing for 25 x 25 voxels of surface; `patch`: N int32, the id of the patch each point belongs to, 0 to n - 1; `angle`: n float32, the angle of each patch's middle as a share of a turn, 0 to 1. The size of a patch is its number of points: 100, or fewer at the edges of the sheet |
| `joins.json` | `edges`: a list of joins, each with the patches `a` and `b`, `k` (the number of b minus the number of a that the join claims) and `weight` (overlap in thousands of square voxels). `k` is 0, or 1 or -1 where the join goes over angle 0 |
| `key.json` | The answers: `numbers`; `planted_joins` and `joins_off_by_crossing` (places in `edges`, counted from 0); `crossing_patches`; `parts`, where each patch lies on the unrolled sheet as `[patch, from, to, low, high]`, two rows for one that crosses; `seed`, `wrong` and `crossing`; `label`, a warning |

A join of a crossing patch is made on the sheet where the two patches touch. It is right there, but it can disagree with the number of the patch. `joins_off_by_crossing` lists these.

`joins.json` is also a graph that [loopcert](loopcert.md) reads: `python -m kit.loopcert BENCH/joins.json`. The `k` across angle 0 already takes the turn round the core into account, and the file says so (`monodromy_removed`). Any planted join or crossing patch that closes a loop makes it `LOOPS-FAIL`.

`score` prints two lines, or with `--json` one object:

| Field | Type | Meaning |
| --- | --- | --- |
| `patches` | int | Patches in the bench |
| `pieces` | int | Groups of patches that hang together by the joins the numbers agree with |
| `patches_in_largest` | int | Patches in the largest piece |
| `wrong_in_largest` | float | Share of the largest piece with a wrong number, after the whole number that fits best is added |
| `wrong_in_all` | float | The same over all patches, with one whole number for all |
| `surface_in_largest` | float | Share of the found surface that the largest piece covers. Places that several patches cover count once |
| `surface_of_true_numbers` | float | What the true numbers reach for the field above. Crossing patches can cut a roll in two: 0.64 for seed 2027 at the default shares |

Read `wrong_in_largest` and `surface_in_largest` together. A way that breaks all joins has single patches as pieces: none is wrong and nothing is covered.

| Exit code | Meaning |
| --- | --- |
| `0` | The files were written, or the score was printed, however bad it is |
| `2` | A bad argument or a file that cannot be used |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `the seed is a whole number of 0 or more, not X` | A negative seed | Use 0 or more |
| `the share NAME is from 0 to 0.2, not X` | `--wrong` or `--crossing` is out of range | Use a smaller share |
| `no room for N crossing patches among M` | From Python, with a small roll | Use a smaller share or more turns |
| `no room for N wrong joins among M patches` | From Python, with a small roll | Use a smaller share or more turns |
| `FOLDER is in use: give a new or empty folder` | `make` never writes into a used folder | Choose another one |
| `the numbers are not a JSON object like {"0": 4, "1": 7}` | A list or another kind of file | Write an object |
| `N patches have no number, the first is I` | Not every patch has a number | Number them all; a patch in doubt counts as wrong if its number is |
| `patch I has two numbers` | The same id twice in the file | Keep one |
| `there is no patch 'I'` | An id outside 0 to n - 1, or one written like `"01"` | Use the ids of `patches.npz` |
| `patch I: a sheet number is a whole number, not X` | A decimal, text, a boolean, null, or a number over a billion | Give a whole number |
| `joinbench: ...` with another text | A file is missing, cut off or not in the format of Outputs | Fix what the line names, or run `make` again |

## How it works

1. **The roll.** 30 turns round a core of radius 130, height 640. The usual distance of two sheets is 13 and varies from turn to turn (10 percent, standard deviation). Smooth waves of 10 voxels move all sheets together. In pressed sectors the spacing goes down to 0.45 of the usual one.
2. **The patches.** Squares of 250 voxels on a jittered grid, so that each place is covered about four times. 10 percent are lost, and 40 percent where the spacing is under 0.7 of the usual one.
3. **Crossing patches.** They come in groups of up to six along one line of contact, in pressed places first. Within a group all cross there to the same side, over 32 voxels.
4. **Right joins.** Two patches are joined when they overlap by at least a tenth of a patch on one sheet.
5. **Wrong joins.** A patch is tied to one on the next sheet at the same place, in or out, as if both were one sheet. Up to half of them come in bursts of 3 to 10 in a row in pressed places; the rest are spread at random. Crossing patches get none.
6. **Noise.** Each coordinate of each point moves by 0.5 voxels (standard deviation).
7. **The baseline.** A maximum spanning tree: of all ways to connect the patches without a loop, the one with the largest overlaps (found as the minimum tree of 1 / overlap). The numbers are added up along it.
8. **The score.** Joins that the numbers agree with connect patches to pieces. The surface is counted in squares of 25 voxels on the unrolled sheet.

That a set of numbers that fits all joins exists exactly when every loop adds up is known mathematics: see the [loop rule](../theorems/loop-rule.md).

## Cost and time

Measured 2027-01-02 on a 4-core cloud container, Python 3.13: `make` took 0.9 s at the default shares and 3.8 s at 0.2 and 0.2. The three files take about 2.5 MB. Memory was not measured.

## For agents

- **Command:** `python -m kit.joinbench make --seed 2028 --out BENCH`, then your way, then `python -m kit.joinbench score BENCH NUMBERS.json --json`.
- **Parse:** `wrong_in_largest`, `surface_in_largest` beside `surface_of_true_numbers`, and `wrong_in_all`.
- **Rerun:** `make` refuses a used folder; `tree` overwrites its output; `score` only reads.
- **Success:** Exit code 0. It says that the score was computed, not that it is good.
- **Not a pass:** A low `wrong_in_largest` with a small `surface_in_largest`; one seed; a score from a way that read `key.json` or knew the seed; a score that does not say whether the points were read; a way tuned on the same seeds it is scored on.
- **Go-ahead:** Nothing.
- **Never:** Give `key.json` to the way under test; report a score as a result about a scroll.

## Tests

```bash
python -m unittest tests.test_joinbench -v
```

12 tests in about 4 seconds: those under Checks and controls, the rule for crossing patches, the score on a hand-made case, bad input, broken files, and loopcert on the joins. They are skipped where numpy or scipy is missing. No real surface is among them.

## History

- 2027-01-02: first public release, prepared from commit `05d8ccb`.

## Related

- [loopcert](loopcert.md): which joins the loops can vouch for, without a key.
- [defectbench](defectbench.md): made-up meshes with faults, for repair and warning tools.
- [Rules for scroll work, checked by computer](../theorems/README.md): the mathematics of sheet numbers and loops.
