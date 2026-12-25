# buildstate: resumable state for long builds that can be killed

Records each finished unit of a long build (tiles, rows, shards) with hashed outputs and stops cleanly before a deadline, so a build whose machine goes away continues where it stopped.

| Field | Value |
| --- | --- |
| Id | `buildstate` |
| Status | Current |
| Kind | kit command |
| Area | Compute and cost |
| Run | `python -m kit buildstate status`, `python -m kit buildstate run`; `from kit.buildstate import Build` |
| Code | `kit/buildstate.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_buildstate.py` |
| Needs | Python 3.10 or newer; standard library only |
| Runs on | Inside your build, on Linux; not tried on macOS or Windows |
| Network | None |
| Writes | The state folder, which must be new, empty or this build's own: `build.json`, `units/KEY.json`, the units' outputs and a merged file |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

A build that writes its result once, at the end, loses all its work when a time limit or a lost machine stops it. Many builds are made of independent units: one file per tile, one row per region. `Build` records each unit as it finishes, so the next run does only the rest.

A unit's outputs are written under a temporary name, renamed into place and hashed. Its **marker**, `units/KEY.json`, names each output with its size and sha256, and carries a sha256 of its own content. A unit counts as done only when the marker is whole and every output still matches. A half-written output or a damaged marker makes the unit run again.

`pending()` stops giving out units shortly before a deadline. The build then exits with code 75, and running the same command again continues it. `merge()` joins the outputs in key order and refuses an incomplete build.

It does not start the build again by itself, and it does not make one long unit resumable.

## When to use it

- A build over a few minutes, made of independent units, on a machine that has a time limit or can be taken away.
- A build whose state folder sits on storage that outlives the machine.

Do not use it:

- For a training loop, whose state changes at every step: save checkpoints instead.
- For two runs of the same build at the same time: units are not shared out between them. Give each its own keys and its own folder.
- To start a job again when it is killed: use [drivers](drivers.md) on your own machine, or your cloud's retry setting.

## Quick start

Save this as `build.py`; the `sleep` stands for your work:

```python
import json, sys, time
from kit.buildstate import Build

TILES = [f"tile{i:02d}" for i in range(12)]
b = Build("STATE", build_id="tiles-1", config={"tiles": TILES}, reserve_s=1)
for key in b.pending(TILES):
    with b.output(key, f"rows/{key}.json") as tmp:
        time.sleep(0.4)                                   # your work
        with open(tmp, "w") as f:
            f.write(json.dumps({"tile": key}) + "\n")
    b.done(key)
if not b.complete(TILES):
    sys.exit(b.EXIT_RESUME)
print("wrote", b.merge(TILES, "all.jsonl"))
```

Then run the same command until it exits 0:

```bash
python -m kit buildstate run --state STATE --budget-s 6 -- python build.py
python -m kit buildstate status STATE
```

On 25 December 2026, on a loaded cloud container, the first run stopped with exit 75 and `status` said `STATE: build tiles-1; 6 of 6 units check`. After the second it was 11, and the third exited 0 with `STATE/all.jsonl` of 12 rows. How many units a run gets through depends on the machine, so your counts can differ. `status` counts the units recorded so far; it does not know how many the build has in all.

## Checks and controls

The tests damage the state on purpose: a cut-off output, a marker with one changed letter, a marker with a changed time, a process killed in the middle of a unit, a half file from a killed run with the same process id. Each time the unit must run again; after a killed process the merged file must be whole. Other tests give the build a folder with somebody else's files, whose bytes must not change.

The hashes catch damage. They do not check that your code wrote the right thing, and they cannot tell that the code itself changed between two runs: put a version of it in `config`.

Claim label: None (build machinery; it makes no claim about scrolls).

## Commands and options

### `python -m kit buildstate status`

```
usage: python -m kit buildstate status [-h] [--json] dir
```

| Option | Default | Meaning |
| --- | --- | --- |
| `dir` | required | the build's state folder |
| `--json` | off | print the status as JSON |

### `python -m kit buildstate run`

```
usage: python -m kit buildstate run [-h] --state STATE --budget-s BUDGET_S ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--state STATE` | required | the build's state folder, named in the message; the command itself opens it |
| `--budget-s BUDGET_S` | required | seconds the build may run; leave a margin under the machine's limit (1500 for 30 minutes) |
| `command` | none | `--`, then the build command; it reads `KIT_BUILD_DEADLINE` through `Build` |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_BUILD_DEADLINE` | none | the epoch second the build must stop by; set by `run` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `Build(root, build_id, config=None, deadline=None, budget_s=None, reserve_s=RESERVE_S, clock=time.time, environ=None)` | the build's state | `BuildError` for a folder that is not this build's, or a time that is not a number | The deadline is `deadline`, else `KIT_BUILD_DEADLINE`; `budget_s` from now counts when it ends earlier |
| `Build.pending(keys)` | yields the keys not done | `BuildError` for a bad key | Stops at the reserve and sets `stopped_early` |
| `Build.output(key, rel)` | a context manager giving a temporary path | `BuildError` | Renames and hashes on exit; refuses another unit's name |
| `Build.done(key, **info)` | None | `OSError` | Writes the marker; `info` is stored in it |
| `Build.is_done(key)`, `Build.complete(keys)` | bool | `BuildError` for a bad key | Checks the marker and every output |
| `Build.outputs(key)`, `Build.path(rel)` | paths, a path | `BuildError` | |
| `Build.merge(keys, rel)` | the merged file's path | `BuildError` | Replaces an earlier merge of that name, never the output of any unit; an error when there is nothing to join |
| `Build.time_left()`, `Build.near_deadline()` | seconds or None, bool | nothing | |
| `status(root)` | dict: `identity`, `units`, `ok`, `bad` | nothing | |
| `run_budgeted(state, budget_s, command, run=subprocess.call, clock=time.time)` | the command's exit code | `BuildError` for a budget that is not a number | |
| `config_sha256(config)`, `safe_key(key)` | strings | `BuildError` (the second) | |
| `BuildError` | exception | | |
| `add_arguments(p)`, `run(args)`, `main(argv=None)` | None, exit code, exit code | | The command line |

## Inputs

Unit keys (plain names without a slash), the build's id and config (anything JSON can hold), and the state folder.

## Outputs

`build.json` holds `build_id`, `config_sha256` and `created`. `units/KEY.json`, one per finished unit:

| Field | Type | Meaning |
| --- | --- | --- |
| `key` | string | the unit |
| `build_id`, `config_sha256` | string | the build it belongs to |
| `outputs` | list | `path` (relative to the folder), `bytes` and `sha256` of each output |
| `at` | string | when it finished, UTC |
| `marker_sha256` | string | sha256 of the marker's other fields |

| Exit code | Meaning |
| --- | --- |
| `0` | `status`: every recorded unit checks; `run`: the command finished |
| `1` | `status`: a marker or an output does not check |
| `2` | `status`: no build in the folder, or no unit recorded yet; `run`: no command, or a budget that is not a number; a wrong argument |
| `75` | `run`: the command stopped before its deadline; run it again |
| `127` | `run`: the command could not be started |
| other | `run`: the command's own exit code; 128 + N for signal N |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `STATE holds files but no build this tool can read: give an empty folder` | The folder has files, and no `build.json` of this tool | Choose a new folder; nothing was changed |
| `STATE holds build 'ID' with another config or id; a resumed build keeps its id and config: give this build its own state folder` | The folder belongs to another build, or your config changed | Use a new folder, or the same id and config |
| `unit key 'K': give a plain name (no '/', not '.' or '..')` | A key with a path in it | Use plain names |
| `output 'P' is outside the state folder STATE` | An output path that leaves the folder | Keep outputs inside it |
| `output 'P' is a name the state itself uses: choose another` | `build.json` or something under `units/` | Choose another name |
| `output 'P' belongs to unit 'K' already: give each unit its own` | Two units write the same file, in this run or an earlier one | Put the key in the name |
| `unit K: nothing was written to TMP` | Your code made no file | Write to the path that `output()` gives |
| `N units not done (first 'K'): nothing merged` | `merge()` on an incomplete build | Run the build again first |
| `no unit, or none with an output: nothing merged` | `merge()` got no keys, or its units recorded no output | Check the list of keys |
| `merge into 'P' would replace a unit's output: choose another name` | The merged file has the name of a unit's output, whether or not that unit is merged | Choose another name |
| `kit buildstate: stopping before the deadline (N s left); run the same command again to continue` | The reserve was reached | Run it again |
| `no unit was started: give it more time than the N s it keeps in reserve` | The budget is too small, so running it again would never finish | Raise `--budget-s`, or lower `reserve_s` |
| `kit buildstate: give the command after --` | `run` without a command | Add `-- CMD` |
| `kit buildstate: cannot start 'PROGRAM': MESSAGE` | The program is missing | Fix the command |
| `kit buildstate: STATE has no finished unit yet; nothing was checked` | `status` before the first unit is done | This is not a pass; look again later |
| `deadline 'V': not a number of seconds`, and the same for `budget_s`, `reserve_s` and `KIT_BUILD_DEADLINE` | The value is text, NaN or infinite | Give a finite number, or leave it out for no deadline |
| `kit buildstate: STATE holds no build` | `status` on an empty or wrong folder | Check the path; this is not a pass |

## How it works

1. `Build` takes an empty folder by writing `build.json`, or checks the id and the config's hash against the one there. A damaged `build.json` is written again only when a whole marker of this same build is beside it.
2. `pending(keys)` checks each marker's own hash, the build's identity, and size and sha256 of each output. It stops when `reserve_s` seconds or less are left (`RESERVE_S`, 60). A unit must fit into the reserve, or it can still be killed; it then runs again next time.
3. `output()` writes to `.NAME.tmp-PID-RANDOM`, a name no earlier run can have left, flushes it to disk, renames it and records its hash. A name that another unit's whole marker lists is refused, also after a restart. `done()` writes the marker the same way.
4. `merge()` refuses unless every unit is done, and refuses a name that any unit's marker lists, then joins the outputs into a temporary file and renames it.

A killed run can leave such a temporary file behind; it is never read.

## Cost and time

Every run hashes all finished outputs again, twice when it ends with `complete()` and once more in `merge()`. For small outputs this does not matter; for a very large build it does. Not measured.

## For agents

- **Command:** `python -m kit buildstate run --state STATE --budget-s 1500 -- CMD`; `python -m kit buildstate status STATE --json`.
- **Parse:** exit 75 means stopped early; `status --json` gives `units`, `ok` and `bad`.
- **Rerun:** safe; it skips finished units and redoes damaged ones.
- **Success:** exit 0 of a build that calls `complete()` before `merge()`.
- **Not a pass:** `status` with all recorded units good, which says nothing about units not started; exit 75 again and again with `no unit was started`.
- **Go-ahead:** Nothing.
- **Never:** edit a marker by hand; use one state folder for two builds.

## Tests

`python -m unittest tests.test_buildstate`: resuming, a killed process, damaged outputs and markers, folders of others, names in use, merge refusals, the deadline, `status` and `run`. A state folder on a network mount is not covered.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [drivers](drivers.md): background jobs that restart when they are killed.
- [mountsafe](mountsafe.md): waits for a storage mount.
- [zio](zio.md): packs large outputs, checked bit for bit.
