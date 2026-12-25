# mountsafe: wait out storage mounts that refuse reads

Makes a job wait until its storage mounts can be read before it starts, and gives programs retried reads and a copy of their inputs to local disk, a copy whose size is checked.

| Field | Value |
| --- | --- |
| Id | `mountsafe` |
| Status | Current |
| Kind | kit module |
| Area | Compute and cost |
| Run | `python -m kit.mountsafe wait`, `python -m kit.mountsafe stage`; `from kit import mountsafe` |
| Code | `kit/mountsafe.py` |
| Tests | `tests/test_mountsafe.py` |
| Needs | Python 3.10 or newer, standard library only; bash 4 or later in the job for `wrap` |
| Runs on | Inside a cloud job, or any machine with a network mount |
| Network | None itself; it reads the mounts you name |
| Writes | `stage`: the copy at DST, each file first under a temporary name that ends in `.kitpart`, which a killed run can leave behind. `wait` and `wrap`: nothing |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

A rented machine can start before its storage mount is ready. A plain `os.stat` of the mount then raises `BlockingIOError`, errno 11, "Resource temporarily unavailable", and the job ends before its first step, although the same read would work a little later. This can happen on Hugging Face Jobs with bucket mounts.

**The wait.** `wrap(command, mounts)` puts a short bash function in front of a job's command. It stats and lists each mount. On a passing fault (temporarily unavailable, busy, timed out, stale file handle, transport endpoint not connected, interrupted) it tries again, with pauses from 1 s to 30 s, for up to 600 s in all. Any other error, such as a missing path, it reports and goes on, so it does not stop a job that would have run. Then it runs the command unchanged. If a mount still refuses at the end, the job ends with exit 75 and one line that names the mount and the error.

**In programs.** `retry` calls a function again on a transient `OSError`. `ready` waits until paths can be read. `stage` copies a file or a folder to local disk, each file tried again, so later reads never touch the mount.

It does not help with a mount that hangs: nothing here interrupts a read that never returns.

## When to use it

- A cloud job that reads a mounted bucket or dataset: wrap its command, or run `wait` first.
- A program that reads the same inputs many times over a mount: `stage` them once.

Do not use it:

- To download a Hugging Face bucket folder without a mount: use [hfpull](hfpull.md).
- As a general retry for web requests: use [hubcall](hubcall.md) or [s3retry](s3retry.md).
- To keep a folder in step with another one: `stage` never deletes, and it refuses files that differ.

## Quick start

```bash
python -m kit.mountsafe wait MOUNT --timeout 600
python -m kit.mountsafe stage MOUNT/inputs LOCAL
```

`MOUNT` is the mounted folder and `LOCAL` a folder on the machine's own disk. On a made-up folder with one file, 25 December 2026:

```
$ python -m kit.mountsafe stage in local2
kit mountsafe: staged 1 files, 0.0 MB, into local2
$ python -m kit.mountsafe stage in local2
kit mountsafe: staged 0 files, 0.0 MB, into local2
$ python -m kit.mountsafe stage in local
kit mountsafe: [Errno 17] already there and not the same as in/a.txt; nothing copied: 'local/a.txt'
```

The second run found the file already there. In the third, `local/a.txt` was a different file, so nothing was copied and the exit code was 1.

To wrap a job's command from Python:

```python
from kit import mountsafe
command = mountsafe.wrap(["python3", "run.py"], ["/data", "/out"])     # a list for the job's command
```

## Checks and controls

The tests run the wait in bash against a mount whose `stat` keeps failing (exit 75, and the command never runs), one that starts to work after 1.5 s (the command then runs), a missing path and a plain file (reported, not waited on) and a wait of 0. They check that the command's words and exit code pass through. `stage` is tested with copies that fail twice, a copy that comes up short, a source that is rewritten during the copy, a source without files, and a destination where somebody else's files are already there or appear during the copy: their bytes must not change.

The failing mounts in the tests are made up. How long a real mount refuses reads is not measured, so 600 s is a guess.

Claim label: Untested idea, for 600 s being long enough. The rest makes no claim.

## Commands and options

### `python -m kit.mountsafe wait`

```
usage: python -m kit.mountsafe wait [-h] [--timeout TIMEOUT] paths [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | the paths that must stat and list |
| `--timeout TIMEOUT` | `600` | seconds to keep retrying |

### `python -m kit.mountsafe stage`

```
usage: python -m kit.mountsafe stage [-h] [--tries TRIES] [--overwrite]
                                     src dst
```

| Option | Default | Meaning |
| --- | --- | --- |
| `src` | required | a file or folder, usually on a mount |
| `dst` | required | the name of the copy, on local disk: a folder's contents go into DST, a file is copied to the name DST |
| `--tries TRIES` | `8` | calls per file before giving up |
| `--overwrite` | off | replace files at DST that differ from SRC's; other files in DST stay |

### Environment variables

Read by the bash wait inside a wrapped job, not by the two commands above.

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_MOUNT_WAIT_S` | `600` | seconds to wait in all; 0 turns the wait off |
| `KIT_MOUNTS` | none | more paths to wait for, separated by colons |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `wrap(command, mounts=())` | list | nothing | `bash -c SCRIPT kitmount MOUNT ... -- COMMAND`; a wrapped command is not wrapped twice |
| `unwrap(command)` | list | nothing | The command `wrap` was given |
| `mounts_of(volumes)` | list | nothing | The mount paths of `SRC:DST` or `SRC:DST:ro` values |
| `wrap_volumes(command, volumes)` | list | nothing | `wrap(command, mounts_of(volumes))`; unchanged when there is no volume |
| `transient(exc)` | bool | nothing | True for an `OSError` with an errno in `TRANSIENT` |
| `retry(fn, *args, tries=8, first_s=1.0, max_s=30.0, sleep=time.sleep, say=None, **kw)` | what `fn` returns | the last error | Tries again only after a transient `OSError` |
| `ready(paths, timeout_s=WAIT_S, sleep=time.sleep, clock=time.monotonic, say=None)` | bool | `OSError` for a missing path | False when a path still refuses at the timeout |
| `stage(src, dst, tries=8, sleep=time.sleep, say=None, overwrite=False)` | (files, bytes) copied | `FileExistsError`, `OSError` | Checks every name before the first copy; `FileNotFoundError` for a folder without files |
| `main(argv=None)` | exit code | nothing | The command line |

## Inputs

- `wait` and `wrap`: the paths of the mounts.
- `stage`: a file or a folder. A linked file is copied as the file it points to; a linked folder is refused.

## Outputs

While it waits, it prints `kit mountsafe: MOUNT not readable yet (ERROR); retry in N s` on stderr. `stage` prints `kit mountsafe: staged N files, M MB, into DST`.

| Exit code | Meaning |
| --- | --- |
| `0` | every path can be read (`wait`), or the copy is complete (`stage`) |
| `1` | an error that is not transient: a missing path, a SRC folder without any file, or a different file already at DST |
| `2` | a wrong argument |
| `75` | a mount still refused reads at the timeout, or `stage` ran out of tries |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit mountsafe: MOUNT still refuses reads after N s: ERROR` | The mount did not work in time | Start the job again, or raise `--timeout` or `KIT_MOUNT_WAIT_S` |
| `kit mountsafe: [Errno 11] Resource temporarily unavailable` | `stage` ran out of tries | Raise `--tries`, or run `wait` first |
| `kit mountsafe: [Errno 2] No such file or directory` | The path does not exist, which is an error and not a wait | Fix the path |
| `already there and not the same as FILE; nothing copied` | DST holds a different file, or a folder, at a name `stage` would write | Choose an empty DST. `--overwrite` replaces a file, never a folder |
| `appeared while the copy ran; not replaced` | Another program made a file at that name meanwhile | Look at it; files copied before it stay |
| `N: give a number of seconds` | `--timeout` is negative or not a number | Fix it |
| `a linked folder would be left out; stage it by its own path` | SRC holds a symbolic link to a folder | Stage the folder it points to |
| `holds no file; nothing was staged` | SRC is a folder without any file, which can also mean that the mount is not there | Check the path and the mount |
| `changed while it was copied` | SRC had another size or modification time after the copy, on every try | Wait until nothing writes to it, then run it again |
| `copied N of M bytes` | A copy came up short on every try | Check the mount and the free space |
| `MOUNT: ERROR; not a passing fault, so not waiting on it` | In a wrapped job, a mount failed in another way | The job went on; read the error if the job then fails |

## How it works

1. The bash function takes the paths you give and those in `KIT_MOUNTS`. It does not look for mounts itself, since a mount the job does not use must not hold it.
2. For each path it runs `stat PATH/.` and `ls -f PATH`. On a passing fault, recognized by the text of the error, it sleeps 1, 2, 4 up to 30 s and tries again until `KIT_MOUNT_WAIT_S` seconds have passed.
3. It then runs the command with `exec`, so exit code and signals are the command's own.
4. `stage` lists SRC, compares every file with what is at DST by size and whole-second modification time, and stops if a different file is there. Only then it copies, each file to a temporary name whose size is checked. SRC's size and modification time are read before and after; if they differ, the file is copied again. A rewrite that leaves both the same is not seen. The copy then gets its real name in one step (a hard link) that fails when the name is in use, so a killed run leaves no empty or half file under a real name. Only where the disk has no hard links does it make an empty file first and rename over it. The contents are not hashed.

## Cost and time

A job whose mounts work at once spends two short commands per mount. Not measured beyond the tests. A job that is held pays for its machine while it waits, up to 600 s.

## For agents

- **Command:** `python -m kit.mountsafe wait PATH ...`; `python -m kit.mountsafe stage SRC DST`.
- **Parse:** the exit code; the last line of `stage`.
- **Rerun:** safe; `stage` keeps files it already copied.
- **Success:** exit 0.
- **Not a pass:** exit 75: the mount never worked. Report it instead of looping on it.
- **Go-ahead:** Nothing.
- **Never:** pass `--overwrite` for a folder you did not fill yourself.

## Tests

`python -m unittest tests.test_mountsafe`: the wait in bash, `retry`, `ready` and `stage` with failing calls, existing files at the destination, and the command line. No real network mount is used.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [hfpull](hfpull.md): download a Hugging Face bucket folder without a mount.
- [backoff](backoff.md): the gaps for a wait on anything else.
- [drivers](drivers.md): background jobs that restart when they are killed.
