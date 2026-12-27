# guardsplit: a test region with a safety margin that costs little training data

Prints a good test region for a volume with a safety margin, and an estimate of the least training data that any test region of that size must cost.

| Field | Value |
| --- | --- |
| Id | `guardsplit` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Planning and prizes |
| Run | `python -m kit.guardsplit plan`, `python -m kit.guardsplit selftest` |
| Code | `kit/guardsplit.py` |
| Tests | `tests/test_guardsplit.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Any CPU, 1 to 2 s for 200 x 200 x 200 blocks (measured 2026-12-26, 4-core cloud container) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-27 |
| Checked | 2026-12-26 against commit `6972f9b` |

## What it does

A fair test needs a margin around the test region, so that no training patch looks into it. Everything within the margin is lost for training. The tool answers two questions for a volume cut into equal blocks: which box is a good test region, and about how much data must any split lose, whatever its shape?

The first answer is a search over boxes that start in a corner. The second is a formula (see How it works). It held for every subset of small grids in the self-test and the unit tests. For larger volumes no proof is given here, so read it as an estimate, not as a guarantee. Between the two there is a gap, printed as `gap_blocks`: if the estimate holds, the best split lies somewhere in it.

It counts blocks only. It does not know which blocks hold papyrus, and it does not say how wide the margin must be.

## When to use it

- When you set aside part of a volume to test a model and want to lose little training data.
- To see how much a cleverer split could gain at most, if the estimate holds.

Do not use it:

- to choose the margin: that depends on the patch size and on what the patches share;
- on a volume that is mostly empty, without thinking: the corner it proposes may hold no papyrus.

## Quick start

```bash
python -m kit.guardsplit plan --dims 20 20 40 --guard 1 --tmin 800
```

The volume has 20 x 20 x 40 blocks, the margin is one block and the test region needs at least 800 blocks. It printed (shortened):

```
"best_box": [5, 20, 8], "test_blocks": 800, "lost_best": 1080, "train_best": 14920,
"lost_z_slab": 1200, "lost_at_least": 854, "train_at_most": 15146, "gap_blocks": 226
```

A box of 5 x 20 x 8 blocks in a corner loses 1,080 blocks. The estimate says that no split loses fewer than 854.

## Checks and controls

`selftest` goes through every subset of three small grids (up to 18 blocks) and compares: the estimate is never above the true least loss (G1), and no box beats the true least loss (G2). It prints `G1: PASS  G2: PASS`. A unit test plants an estimate that is too high and sees it refused.

Claim label: None (it counts blocks and measures nothing on a scroll).

## Commands and options

### `python -m kit.guardsplit plan`

```
usage: python -m kit.guardsplit plan [-h] --dims DIMS DIMS DIMS --guard GUARD --tmin TMIN
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--dims DIMS DIMS DIMS` | required | blocks along the three axes |
| `--guard GUARD` | required | the margin in blocks, 0 or more, in every direction, diagonals included |
| `--tmin TMIN` | required | least number of test blocks |

### `python -m kit.guardsplit selftest`

```
usage: python -m kit.guardsplit selftest [-h] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | print every compared number as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `plan(dims, g, tmin)` | dict | `ValueError` | what `plan` prints |
| `best_box(dims, g, tmin)` | (blocks lost, sides, blocks in the box) | `ValueError` | the best box that starts in a corner |
| `lower_bound(dims, g, t)` | float | | the estimate, for t test blocks |
| `neighbourhood_size_box(dims, lo, hi, g)` | int | | blocks in a box and its margin |
| `exhaustive_min(dims, g)` | dict | `ValueError` | true least loss per test size; at most 20 blocks |
| `selftest(grids=GRIDS)` | dict | | the checks G1 and G2 |
| `main(argv=None)` | exit code | | the command line |

## Inputs

Whole numbers on the command line only.

## Outputs

`plan` prints one JSON object. All counts are blocks.

| Field | Type | Meaning |
| --- | --- | --- |
| `dims`, `guard`, `tmin` | list, int, int | what you asked for |
| `blocks` | int | blocks in the volume |
| `best_box` | list | sides of the best box found, in a corner of the volume |
| `test_blocks` | int | blocks in that box |
| `lost_best`, `train_best` | int | blocks lost (test region and margin) and left for training with that box |
| `lost_z_slab`, `train_z_slab` | int | the same for a full slab across the third axis |
| `lost_at_least`, `train_at_most` | int | the estimate for every split with at least `tmin` test blocks |
| `gap_blocks` | int | `lost_best` minus `lost_at_least` |

| Exit code | Meaning |
| --- | --- |
| `0` | the plan was printed, or both self-test checks passed |
| `2` | a value out of range or a wrong argument |
| `3` | a self-test check failed |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `guardsplit: --dims needs three block counts of at least 1, not [0, 4, 4]` | a side below 1 | Give the volume in blocks |
| `guardsplit: --guard must be 0 or more, not -1` | a negative margin | Use 0 or more |
| `guardsplit: --tmin must be between 1 and the 64 blocks of the volume, not 65` | more test blocks than the volume has | Lower `--tmin` |
| `all subsets of 27 blocks are too many; at most 20 blocks` | `exhaustive_min` on a grid that is too large | Use a smaller grid |

## How it works

For every pair of side lengths the search takes the shortest third side that reaches `--tmin`, puts the box in a corner and counts the box with its margin.

The estimate is t + g m blocks, for t test blocks and a margin of g. Here m is the least number of 0 or more with

  min(F₁, m + t/(L₁ - g + 1)) x min(F₂, m + t/(L₂ - g + 1)) x min(F₃, m + t/(L₃ - g + 1)) ≥ t²

where L₁, L₂, L₃ are the lengths of the three axes and F₁, F₂, F₃ the sizes of the faces across them; an axis with Lᵢ < g counts as Fᵢ. The tool finds m by halving an interval 80 times and rounds the result up.

Closest known results: the inequality of Loomis and Whitney, [An inequality related to the isoperimetric inequality](https://doi.org/10.1090/S0002-9904-1949-09320-5), 1949, which bounds a set of blocks by its three shadows; and Wang, [Discrete isoperimetric inequalities on the strong products of paths](https://arxiv.org/abs/2502.12199), 2025, which settles cases with two paths. We know of no exact answer for three.

## Cost and time

1.4 s for 200 x 200 x 200 blocks and 1.1 s for `selftest` (measured 2026-12-26, 4-core cloud container).

## For agents

- **Command:** `python -m kit.guardsplit plan --dims A B C --guard G --tmin T`
- **Parse:** the JSON fields `best_box`, `lost_best` and `lost_at_least`.
- **Rerun:** safe; it writes nothing.
- **Success:** exit 0.
- **Not a pass:** `gap_blocks` above 0 does not mean that a better split exists, and `lost_at_least` is not proved for large volumes.
- **Go-ahead:** Nothing.
- **Never:** call a split fair because its margin fits this plan.

## Tests

`python3 -m unittest tests.test_guardsplit` covers the block counts, the estimate against every subset of small grids, a planted estimate that is too high, larger test regions and impossible input.

## History

- 2026-12-27: first public release, prepared from commit `6972f9b`.

## Related

- [samplebound](samplebound.md): how many independent samples a comparison needs.
