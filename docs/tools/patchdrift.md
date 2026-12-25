# patchdrift: do your villa patches still apply to villa's main branch

`python -m kit patchdrift` checks every patch file you give it against villa's latest main commit and says for each whether it applies, is already in villa, or fails, and at which hunk.

| Field | Value |
| --- | --- |
| Id | `patchdrift` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Pipeline and agents |
| Run | `python -m kit patchdrift`, `from kit import patchdrift` |
| Code | `kit/patchdrift.py` |
| Tests | `tests/test_patchdrift.py` |
| Needs | Python 3.10 or newer, standard library only, and git |
| Runs on | Linux or macOS, any CPU. Three small patches on two files of villa: 4 s with the first clone (measured 2026-12-25, 4-core cloud container) |
| Network | `github.com`, over anonymous git: villa's main commit, and the files your patches touch |
| Writes | The work folder (default `work/patchdrift`): `report.json`, `report.md`, a small villa clone in `villa/`, the marker `.kit-patchdrift`, and a `lock` while it runs. The folder must be new, empty or one it made before. During a check, a `patchdrift-*` folder in the system temp folder holds git indexes; it is removed at the end |
| Go-ahead | Not needed: it only reads |
| Released | Public `main` from the change that adds this page (25 December 2026) |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

villa, the Vesuvius Challenge team's code, changes every day. A patch you keep for it can stop applying without a sign, or become useless because villa took the change. This command finds out in seconds, before a build does.

It asks villa for its latest main commit, keeps a small clone that holds only the files your patches touch, and tries each patch there with `git apply --check`. For a patch that does not apply, it tests each hunk alone, tests whether villa already has the change, and, when you name the commit the patch was made on, tries a three-way merge.

It never changes your patches or your own villa clone. It does not build villa or run a test: a patch that applies can still be wrong. It looks at villa's main branch only.

## When to use it

- You keep patches for villa, and want to know after villa moves which ones need work.
- Before opening a pull request from an old patch file.

Do not use it:

- For a branch in a clone instead of a patch file: [villawatch](villawatch.md) with `--vs-main`.
- To see whether other people's open pull requests conflict with your work: [villawatch](villawatch.md).
- For a numbered series where each patch builds on the one before, kept in one folder: the later ones are reported as failing. Put each in its own folder with a `manifest.json` that names the one before it in `applies_after`.

## Quick start

```bash
python3 -m kit patchdrift PATCHES
```

`PATCHES` is a patch file or a folder of them. With one made-up patch that fits villa's README and one that does not, it printed (2026-12-25):

```
Needs attention against villa main 54e1f07ad809 (2026-12-25): stale fails (1 of 1 hunks fail: patch failed: README.md:1).
Report: work/patchdrift/report.md
```

It worked when it names villa's commit. Exit code 0 means every patch applies, 3 means at least one needs attention.

## Checks and controls

The answer is git's own, so the control is a patch that must fail. The tests build a small repository that moves on after nine patches were made, one for each case, and check that each gets its own status: applies, applies with an offset, already in villa, half in villa, clean only by a three-way merge, conflicting, and blocked by a patch before it. No network, or no patch found, is never a pass: they exit 75 and 1.

Claim label: None; it reports what git says about a patch and a commit.

## Commands and options

### `python -m kit patchdrift`

```
usage: python -m kit patchdrift [-h] [--work WORK] [--url URL] [--force]
                                [--timeout TIMEOUT] [--json]
                                PATH [PATH ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `PATH` | required | One or more patch files, or folders searched, with their subfolders, for `.patch` and `.diff` files |
| `--work WORK` | `work/patchdrift` | The folder for the report and the villa clone. A folder that holds other files is refused |
| `--url URL` | `https://github.com/ScrollPrize/villa.git` | The repository whose `main` branch to check against, such as your fork |
| `--force` | off | Check again even when villa and the patches are unchanged |
| `--timeout TIMEOUT` | `240.0` | Seconds for the whole run |
| `--json` | off | Print the report as JSON, or `{"error": MESSAGE}` when there is none |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `run_check(paths, work=WORK, url=VILLA_URL, force=False, budget=BUDGET_S)` | `(exit code, report or None, message)` | `ValueError`, `OSError`, `subprocess.CalledProcessError`; no network gives exit code 75 instead | What the command runs |
| `discover(paths)` | One dict per patch: name, path, sha256, base commit, `after` and the manifest's other fields | `ValueError` | |
| `split_patch(text)` | One dict per file of a unified diff, with its header, hunks and paths | Nothing | |
| `own_folder(work)` | The work folder as a Path, made if missing | `FileExistsError` when it holds other files | |
| `check_all(url, commit, specs, cache, deadline)` | The report dict | `Unreachable`, `ValueError`, `subprocess.CalledProcessError` | Checks every patch at one commit |
| `check_patch(cache, commit, spec, by_name, results, deadline, scratch)` | One patch's row of the report | `Unreachable`, `subprocess.CalledProcessError` | |
| `ensure_clone(cache, url, commit, paths, deadline)` | The clone's path | `ValueError` for a folder it did not make; `Unreachable` | Replaces only a clone that carries its own marker |
| `fetch_commit(cache, commit, deadline)` | `True` | `MissingCommit`, `Unreachable` | |
| `remote_main(url, deadline)` | The main commit's hash | `Unreachable` | |
| `patches_digest(specs)` | A hash of the patches and their manifests | Nothing | Decides whether an earlier report still holds |
| `summarize(patches)`, `summary_line(report)`, `markdown(report)` | The summary dict, the one-line message, the text of `report.md` | Nothing | |
| `Deadline(seconds)`, `Lock(path)`, `Index(cache, commit, deadline, scratch)` | Helpers: the time budget, the lock file, a throwaway git index | `Unreachable` when the time is up | |
| `Unreachable`, `MissingCommit` | Exception classes | Not applicable | villa, or a commit on it, could not be read |
| `add_arguments(p)`, `run(args)`, `main(argv=None)` | The command's parser options, its exit code | Nothing of their own | |

## Inputs

- **Patches**: unified diffs, as `git diff` or `git format-patch` write them, with paths from villa's root. A patch is named after its folder, or `FOLDER/FILE` when the folder holds several; two patches with one name are refused. A patch file that was cut off between two files looks complete, and is checked for the files it still has.
- **`manifest.json`** beside a patch, optional:

| Field | Meaning |
| --- | --- |
| `villa_base` | The 40-digit villa commit the patch was made on; it makes a three-way merge possible |
| `applies_after` | The name, or list of names, of patches that go first |
| `patch_sha256` | The patch file's sha256; a mismatch needs attention |
| `tracks_main`, `tracks_main_reason` | `false` and why, for a patch kept on an older villa on purpose; it is checked and never needs attention |

## Outputs

One line, and `report.md` with a table. `report.json`, which `--json` prints:

| Field | Type | Meaning |
| --- | --- | --- |
| `villa` | object | `url`, `branch`, `commit`, `commit_date`, `subject` |
| `checked_utc` | str | When villa was read |
| `summary` | object | `total`, `counts` by status, `attention` and `pinned_elsewhere` (names) |
| `patches` | list | Per patch: `name`, `path`, `status`, `detail`, `offsets`, `errors`, `hunks` (`file`, `hunk`, `header`, `status`), `threeway`, and the manifest's fields |
| `patches_digest`, `schema_version`, `tool`, `tool_version` | str, int | For reuse of the report |

| Status | Meaning |
| --- | --- |
| `applies`, `applies-offset` | It applies; with an offset, some hunks were found a few lines away |
| `upstream`, `partly-upstream` | villa already has all of it, or some hunks |
| `applies-3way` | Only a three-way merge from its base commit is clean: rebase it |
| `fails` | It does not apply; `hunks` says which part |
| `blocked` | A patch it must follow does not apply |
| `error` | The file is not a readable patch |

| Exit code | Meaning |
| --- | --- |
| `0` | Every patch that follows main applies |
| `1` | An error, such as no patch found or a work folder that holds other files |
| `2` | A usage error |
| `3` | At least one patch needs attention |
| `75` | villa could not be reached, the time ran out, or another check is running. An earlier report of the same patches is printed, and does not count as a pass |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit patchdrift failed: FOLDER holds files kit patchdrift did not write; name a new or empty folder with --work` | `--work` is a folder in use; nothing in it was touched | Name another folder |
| `kit patchdrift failed: FOLDER exists and is not a kit patchdrift cache; leaving it alone` | `villa` in the work folder is not its own clone | Move it, or use another `--work` |
| `kit patchdrift failed: no .patch or .diff file under PATH`, `no file or folder PATH` | Nothing to check | Fix the path |
| `kit patchdrift failed: two patches would be named NAME: A and B; rename one, or check them in two runs` | Two folders with one name | Rename one |
| `kit patchdrift failed: FILE is not JSON: ...`, `FILE is not a JSON object` | A broken `manifest.json` | Fix it |
| `villa check skipped: git ls-remote failed: ...`, `git clone failed: ...`, `git fetch COMMIT failed: ...`, `git COMMAND timed out.` | No network, or a slow one | Try again |
| `villa check skipped: time budget used up.` | `--timeout` is too short | Raise it |
| `villa check skipped: villa has no main branch in ls-remote output.` | `--url` names a repository with no `main` | Fix the URL |
| `another patch drift check is running.` | Another run holds the lock; one older than 15 minutes is ignored | Wait |
| Status `error`, `no file sections found` | The file is not a unified diff, such as a saved web page | Save the patch again |
| Status `error`, `applies_after names NAME, which is not among the patches given`, `circular applies_after at NAME` | The manifest names a patch that is missing, or a loop | Give both patches, or fix the manifest |

## How it works

1. `git ls-remote` gives villa's main commit. When it and the patches are those of the last report, that report is printed again.
2. A shallow clone without file contents is made in the work folder, and only the files the patches touch are fetched.
3. Each patch is tried on a throwaway index at that commit, after the patches it must follow: `git apply --check`, then in reverse, then hunk by hunk, then `git apply --3way` from the base commit.

git runs without your hooks, credential helpers, tokens or prompts.

## Cost and time

4 s for three small patches with the first clone, which took 1.4 MB, and 2 s for a later run (2026-12-25, 4-core cloud container). Patches that touch large files take longer. Nothing is rented.

## For agents

- **Command:** `python -m kit patchdrift PATCHES --work WORK --json`
- **Parse:** `summary.attention`, and `status` and `detail` of each of `patches`.
- **Rerun:** Safe; it rewrites its own report.
- **Success:** Exit code 0 and an empty `summary.attention`.
- **Not a pass:** Exit code 75, even with a report printed; `applies` taken as a test that the patch still works.
- **Go-ahead:** Nothing. Opening or updating a pull request is another matter.
- **Never:** Edit a patch only to make it apply without building villa with it.

## Tests

`python3 -m unittest tests.test_patchdrift -v`: 18 tests, 5 to 20 s, on a small local git repository in villa's place. They cover each status, the manifest, reuse of the report, no network, the time budget, two runs at once, names, the exit codes, and folders that hold somebody else's files. They check that only reading git commands run. No test reaches villa.

## History

- 2026-12-25: first public version, on public `main` (on top of `c945984`).

## Related

- [villawatch](villawatch.md): the same question for branches, and for other people's open pull requests.
- [villapr](villapr.md) and [villaports](villaports.md): the other tools for work on villa.
