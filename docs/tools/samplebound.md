# samplebound: how many independent samples an AUC comparison needs

Prints, for an AUC gap and an error you accept, a number of samples below which no test can work and a number that is enough.

| Field | Value |
| --- | --- |
| Id | `samplebound` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Scoring and controls |
| Run | `python -m kit.samplebound need`, `python -m kit.samplebound table`, `python -m kit.samplebound selftest` |
| Code | `kit/samplebound.py` |
| Tests | `tests/test_samplebound.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Any CPU, about 1 s (measured 2026-12-26, 4-core cloud container) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-27 |
| Checked | 2026-12-26 against commit `6972f9b` |

## What it does

You want to know whether a fixed method scores one kind of sample higher than another, for example patches with ink against patches without. The AUC is the share of pairs in which the first kind scores higher, a tie counting one half; 1/2 means no difference. The tool answers a planning question: with so many samples per kind, could any test tell a gap of a given size from no gap?

It prints three counts per kind. Below `k_lower` and below the sharper `k_exact`, no test can promise the error you ask for. From `k_enough` on, a plain test does: call a difference when the measured AUC is above 1/2 plus half the gap. The reasons and the proofs are on the page [Enough samples](../theorems/enough-samples.md).

It reads no scan and no scores. It does arithmetic on the numbers you type.

## When to use it

- Before you collect labels or plan a test, to see whether the test could succeed at all.
- To check a claim that rests on a handful of regions.

Do not use it:

- with a count of neighboring patches from one scan: they are not independent, so count separate regions;
- to choose the best of many methods on the same samples: the counts are for one method, fixed beforehand;
- to score a result you already have; use [auc](auc.md).

## Quick start

```bash
python -m kit.samplebound need --delta-auc 0.1 --err 0.05 --groups 300
```

It printed (note cut):

```
{
 "delta_auc": 0.1,
 "err_sum": 0.05,
 "k_lower": 114,
 "k_exact": 190,
 "k_enough": 738,
 "note": "...",
 "groups": 300,
 "verdict": "NOT GUARANTEED",
 "error_floor": 0.01356693944136175
}
```

300 samples per kind are above the lower limits and below the count that is always enough, so a test may or may not work.

## Checks and controls

`selftest` checks that the best possible test of two coins never beats the lower limit (L1) and that the three counts come in order (L2). It prints `L1: PASS  L2: PASS`. The unit tests also compare the exact error with a full sum over all outcomes.

Claim label: None (it computes limits from formulas and measures nothing on a scroll).

## Commands and options

### `python -m kit.samplebound need`

```
usage: python -m kit.samplebound need [-h] --delta-auc DELTA_AUC [--err ERR] [--groups GROUPS]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--delta-auc DELTA_AUC` | required | the AUC gap above 1/2, above 0 and at most 0.5 |
| `--err ERR` | 0.05 | the chance of a false alarm plus the chance of a miss |
| `--groups GROUPS` | none | independent samples per kind that you have; adds a verdict |

### `python -m kit.samplebound table`

```
usage: python -m kit.samplebound table [-h] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | print JSON instead of a table |

### `python -m kit.samplebound selftest`

```
usage: python -m kit.samplebound selftest [-h] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | print every compared number as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `need(d, err, groups=None)` | dict | `ValueError` | what `need` prints |
| `k_lower(d, err)` | int | `ValueError` | below this count no test can work |
| `k_exact(d, err)` | int | `ValueError` | the sharper lower limit |
| `k_enough(d, err)` | int | `ValueError` | a count that is enough |
| `lecam_lower(d, k)` | float | `ValueError` | least error sum with k samples, by formula |
| `exact_min_error(d, k)` | float | `ValueError` | least error sum of any test of the two coins |
| `rho2(d)` | float | `ValueError` | squared affinity of a coin with chance 1/2 + d and a fair coin |
| `two_point_auc(d)` | (AUC, accuracy) | `ValueError` | of the two coins used as the hard case |
| `table()` | list of dicts | | the counts for common gaps |
| `selftest()` | dict | | the checks L1 and L2 |
| `main(argv=None)` | exit code | | the command line |

## Inputs

Numbers on the command line only.

## Outputs

`need` prints one JSON object:

| Field | Type | Meaning |
| --- | --- | --- |
| `delta_auc`, `err_sum` | float | what you asked for |
| `k_lower`, `k_exact`, `k_enough` | int | samples per kind: no test below, sharper limit, enough |
| `groups` | int | with `--groups`: the samples per kind you have |
| `verdict` | str | with `--groups`: `ENOUGH` from `k_enough` on, `TOO FEW` below `k_exact`, else `NOT GUARANTEED` |
| `error_floor` | float | with `--groups`: least error sum any test can promise with that many samples |
| `note` | str | what the counts assume |

| Exit code | Meaning |
| --- | --- |
| `0` | the counts were printed, or both self-test checks passed |
| `2` | a value out of range or a wrong argument |
| `3` | a self-test check failed |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `samplebound: the AUC gap must be above 0 and at most 0.5, not 0.7` | `--delta-auc` is the gap above 1/2, not the AUC | For an AUC of 0.7 use 0.2 |
| `samplebound: the error sum must be between 0 and 1, not 1.5` | `--err` is out of range | Use a value such as 0.05 |
| `samplebound: the number of samples per side must be at least 1, not 0` | `--groups` is below 1 | Give the number you have |

## How it works

`k_lower` is Le Cam's two-point method on coins with chances 1/2 - D and 1/2 + D against two fair coins. `k_exact` computes the error of the best test of that coin problem from the binomial law and searches for the smallest count that reaches the error. `k_enough` is Hoeffding's inequality for the AUC, 2 ln(2 / ERR) / D², rounded up. Sources are on the page [Enough samples](../theorems/enough-samples.md).

## Cost and time

About 1 s for `table`, the slowest command (measured 2026-12-26, 4-core cloud container).

## For agents

- **Command:** `python -m kit.samplebound need --delta-auc D --err E --groups G`
- **Parse:** the JSON fields `k_exact`, `k_enough` and `verdict`.
- **Rerun:** safe; it writes nothing.
- **Success:** exit 0. The counts are limits, not a test result.
- **Not a pass:** `NOT GUARANTEED`, and `ENOUGH` for a count of neighboring patches.
- **Go-ahead:** Nothing.
- **Never:** call `ENOUGH` evidence that a method works.

## Tests

`python3 -m unittest tests.test_samplebound` covers the AUC of the two coins, the exact error against a full sum, the order of the counts, the verdicts, wrong input and the note on every output. No test covers the claim that `k_enough` is enough; that is proved in Lean.

## History

- 2026-12-27: first public release, prepared from commit `6972f9b`.

## Related

- [Enough samples](../theorems/enough-samples.md): the rule, its assumptions and its sources.
- [auc](auc.md): the AUC of an ink map against labels.
