# backoff: adaptive polling gaps instead of fixed sleeps

Gives every wait one policy: look again soon when something changed, less often while nothing does, sooner near a known finish time, and later after errors, with a little random spread.

| Field | Value |
| --- | --- |
| Id | `backoff` |
| Status | Current |
| Kind | kit command |
| Area | Compute and cost |
| Run | `python -m kit backoff plan`; `from kit import backoff` |
| Code | `kit/backoff.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_backoff.py` |
| Needs | Python 3.10 or newer; standard library only |
| Runs on | Anywhere; it is arithmetic and returns at once |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

A program that waits for something outside itself (a cloud job, a file in a bucket, a server) often sleeps a fixed time between looks. Short sleeps read the server over and over while nothing changes, and can run into its rate limit. Long ones add minutes before the next step starts.

`backoff.Poller` gives the number of seconds to wait instead. The gap returns to the base when something changed. It grows 1.5 times per unchanged look, up to a maximum. With a known time left, it is at most a quarter of that time, so the end is seen soon. After errors it doubles per error in a row, and it is at least a server's `Retry-After`, unless your own deadline comes first. Each gap is spread by 10 % at random, so many waiting programs do not read in step.

It never sleeps and never reads anything itself: you pass the gap to your own `time.sleep`.

## When to use it

- Any loop that waits on outside state: a job, a queue slot, a remote file, an API.
- Choosing settings for a wait: `python -m kit backoff plan` shows the gaps.

Do not use it:

- When the service can call you back or stream events: use that instead of polling.
- For Hugging Face Hub calls that should be retried on a rate limit: [hubcall](hubcall.md) does that, with one cool-down for all programs on the machine.
- For S3 answers that say a file is missing when it is not: use [s3retry](s3retry.md).

## Quick start

```bash
python -m kit backoff plan --eta 600
```

It printed, on 25 December 2026:

```
backoff gaps (s): 45, 67.5, 101.2, 96.6, 72.4, 54.3
```

The gaps grow while nothing changes, then shrink as the 600 s run down. In a program (`look` is your own function; it returns the state and the seconds left, or None when that is not known):

```python
import time
from kit import backoff

p, last, state = backoff.Poller(base_s=30, max_s=300), None, None
while state != "done":
    try:
        state, eta = look()
    except OSError:
        time.sleep(p.next(error=True))
        continue
    if state != "done":
        time.sleep(p.next(changed=state != last, eta_s=eta))
    last = state
```

## Checks and controls

The tests check each rule against exact numbers: growth and reset, the cap near a known end and the floor, doubling after errors with `Retry-After` as a number and as a date, thousands of errors in a row, the caller's deadline, the bounds of the random spread, and settings that must be refused.

Claim label: None (a scheduling helper; it makes no claim about scrolls).

## Commands and options

### `python -m kit backoff plan`

```
usage: python -m kit backoff plan [-h] [--base BASE] [--max MAX] [--eta ETA]
                                  [--unchanged UNCHANGED] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--base` | `30.0` | gap after a change, seconds |
| `--max` | `300.0` | largest gap while nothing changes, seconds |
| `--eta` | none | seconds left, when known |
| `--unchanged` | `6` | looks in a row to show |
| `--json` | off | print `{"gaps_s": [...]}` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `Poller(base_s=30.0, max_s=300.0, growth=1.5, min_s=5.0, eta_share=0.25, err_max_s=900.0, jitter=0.1, seed=None)` | a poller | `ValueError` for inconsistent settings | Holds the current gap and the error count |
| `Poller.next(changed=False, eta_s=None, error=False, retry_after=None, left_s=None)` | float, seconds | `ValueError` for a `retry_after` that is neither seconds nor a date | The wait before the next look. `left_s` is the time to your own deadline: the gap never passes it, but is at least 1 s. An `eta_s` or `left_s` that is not finite counts as not given |
| `retry_after_s(value, now=None)` | float, seconds | `ValueError` when it is neither a number nor a date | Reads a `Retry-After` header: seconds or an HTTP date (0 when that is past) |
| `Poller.reset()` | None | nothing | Back to the base gap |
| `plan(base_s=30.0, max_s=300.0, eta_s=None, unchanged=6, growth=1.5, eta_share=0.25)` | list of floats | `ValueError` | The gaps without the random spread, the time left counting down |
| `add_arguments(p)`, `run(args, say=print)`, `main(argv=None)` | None, exit code, exit code | nothing | The command line |

## Inputs

What your program saw at each look: whether anything changed, the seconds left if known, whether the look failed, and the server's `Retry-After` if it sent one, as seconds or as the date in the header.

## Outputs

`plan` prints the gaps in seconds; `Poller.next` returns one gap.

| Exit code | Meaning |
| --- | --- |
| `0` | the gaps were printed |
| `2` | inconsistent settings, or a wrong argument |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `backoff: need 0 < min_s <= base_s <= max_s, growth >= 1, 0 < eta_share <= 1, 0 <= jitter < 1` | Inconsistent settings, or one that is not a finite number; on the command line `min_s` is 5, so `--base` under 5 is refused | Fix the numbers |
| `backoff: unchanged N: give 1 or more looks` | `--unchanged` is 0 or less | Give 1 or more |
| `Retry-After 'VALUE': neither seconds nor a date` | The header holds something else | Call `next(error=True)` without it |

## How it works

1. After an error: gap = `base_s` x 2^(errors in a row - 1), at most `err_max_s`, at least `Retry-After`.
2. Otherwise a change sets the gap to `base_s`, and no change multiplies it by `growth`, up to `max_s`.
3. With a time left: gap = min(gap, max(`min_s`, `eta_share` x time left)).
4. The random spread multiplies the gap by a factor between 1 - `jitter` and 1 + `jitter`, so it can pass `max_s` by 10 %. The result is at least `min_s`, and at most `left_s` when you give it.

Poller never gives up. Count the errors yourself (`p.errors`) and stop when there are too many.

## Cost and time

It returns at once. What it saves depends on your wait: not measured.

## For agents

- **Command:** `from kit import backoff; p = backoff.Poller(base_s=30, max_s=300)`, then `time.sleep(p.next(changed=..., eta_s=...))`.
- **Parse:** `python -m kit backoff plan --json` gives `gaps_s`.
- **Rerun:** safe; it writes nothing.
- **Success:** exit 0.
- **Not a pass:** nothing to pass; it only schedules.
- **Go-ahead:** Nothing.
- **Never:** use it to hold a loop open forever: stop at your own deadline or error count.

## Tests

`python -m unittest tests.test_backoff`: the rules above and the command line. No server is contacted.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [hubcall](hubcall.md): retries for Hugging Face Hub calls.
- [s3retry](s3retry.md): tells S3's false 404s from missing files.
- [mountsafe](mountsafe.md): waits for a storage mount.
