# villawatch: which open villa pull requests conflict with your branches

`python -m kit villawatch` test-merges villa's open pull requests into each branch of your own villa clone, without touching your branches or files, and lists the ones that conflict and in which files.

| Field | Value |
| --- | --- |
| Id | `villawatch` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Pipeline and agents |
| Run | `python -m kit villawatch`, `from kit import villawatch` |
| Code | `kit/villawatch.py` |
| Tests | `tests/test_villawatch.py` |
| Needs | Python 3.10 or newer, standard library only; git 2.38 or newer; a villa clone that holds your branches |
| Runs on | Linux or macOS, any CPU. One branch against one pull request 2 s, against 40 of them 9 to 18 s, the longer time on a busy machine (measured 2026-12-25, 4-core cloud container, a clone without file contents) |
| Network | `github.com`, over anonymous git: villa's list of pull requests, their commits, and villa main. `api.github.com` only with `--source api` |
| Writes | In your clone: refs under `refs/villawatch/` (deleted when a pull request closes), the objects fetched for them, and small loose objects that the test merges make, which git's own cleanup removes later. Refs under `refs/villawatch/pr/` belong to this tool: do not keep your own there. A shallow clone is refused before anything is fetched. In the work folder (default `work/villawatch`): `report.json`, `report.md`, `state.json` and the marker `.kit-villawatch`. The folder must be new, empty or one it made before |
| Go-ahead | Not needed: it only reads villa, and never comments on or changes a pull request |
| Released | Public `main` from the change that adds this page (25 December 2026) |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

When you have work on a branch of villa and somebody's open pull request changes the same lines, whichever is merged second has to be redone. This command tells you early.

It lists villa's open pull requests, fetches the new and updated ones into a corner of your clone (`refs/villawatch/`), and asks git to merge each into each of your branches with `git merge-tree`, which writes only loose objects. Nothing is checked out, and your branches, files and remotes stay as they are.

It blames a pull request only for its own conflicts. A file does not count when your branch, or the pull request, already conflicts with villa main in it: that one must be rebased first, and the report counts such pairs. With `--vs-main` it also tells you which of your branches no longer merge into villa main.

It remembers what it reported, so a scheduled run exits 3 only for a conflict you have not seen. A conflict counts as new again when either side moves.

It does not judge a pull request or solve a conflict. A clean merge can still break the build.

## When to use it

- You keep branches for villa, and want to know when other people's work runs into yours.
- Before you open or update a pull request: `--strict --vs-main`.
- In a daily scheduled job.

Do not use it:

- For patch files instead of branches: [patchdrift](patchdrift.md).
- For deadlines of your own open pull requests: [villapr](villapr.md).

## Quick start

```bash
python3 -m kit villawatch --villa CLONE --pr 3134 --vs-main
```

`CLONE` is your villa clone. With a branch `mine` that changes, as a trial, a line of `lasagna/fit_data.py` that pull request 3134 also changes, it printed (2026-12-25, shortened):

```
Villa main `54e1f07ad8`; 1 open PRs (ls-remote); 1 checked against 1 branches (1 pairs: 0 with no shared file, 1 test merges, ...).

| PR | Title | Branch | Files | New |
| --- | --- | --- | --- | --- |
| #3134 `326d972eb` |  | `mine` | `lasagna/fit_data.py` | yes |

## Your branches against villa main
Every branch merges cleanly into villa main `54e1f07ad8`.
```

Leave `--pr` out to check all of them, 40 new ones per run. It worked when it names villa main and counts your branches.

## Checks and controls

The answer is git's own. The tests build small repositories where the right answer is known: a pull request that changes your line must be flagged, one that changes other files or other lines must not, a conflict that your branch or a stale pull request has with villa main must not be blamed on the other, and a known conflict must turn new again when either side moves. Conflicts that come through a renamed file, a renamed folder, a folder where the other side has a file, or two histories that merged each other must be found too. No branch to test, a pull request that is not open, nothing checked, or a run that ran out of time is never a pass.

Claim label: None; it reports what git says about two commits.

## Commands and options

### `python -m kit villawatch`

```
usage: python -m kit villawatch [-h] [--villa CLONE] [--branch PATTERN]
                                [--pr N] [--max-new MAX_NEW] [--work WORK]
                                [--timeout TIMEOUT] [--strict] [--vs-main]
                                [--source {git,api}] [--url URL] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--villa CLONE` | none | Your villa clone. Without it `VILLA_DIR`, then `~/villa`. A clone you name is the only one tried |
| `--branch PATTERN` | none | Local branches to test, as a glob pattern such as `fix-*`; repeatable. Without it, all but `main` and `master` |
| `--pr N` | none | Check only these open pull requests; repeatable. What counts as new does not change |
| `--max-new MAX_NEW` | `40` | How many new or updated pull requests to fetch per run, newest first; 0 for all |
| `--work WORK` | `work/villawatch` | The report folder. A folder that holds other files is refused |
| `--timeout TIMEOUT` | `240.0` | Time budget in seconds. Pairs past it are counted as unfinished |
| `--strict` | off | Exit 3 on any conflict or error, not only a new one |
| `--vs-main` | off | Also merge each of your branches into villa main |
| `--source {git,api}` | `git` | Where the list of open pull requests comes from. `api` also gives titles, and falls back to git |
| `--url URL` | `https://github.com/ScrollPrize/villa.git` | The repository to watch |
| `--json` | off | Print the report as JSON, or `{"error": MESSAGE}` when there is none |

| Variable | Meaning |
| --- | --- |
| `VILLA_DIR` | Your villa clone, when `--villa` is not given |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `run_watch(villa, work=WORK, url=VILLA_URL, patterns=None, only=None, max_new=MAX_NEW, budget=BUDGET_S, lister=list_open_prs, now=None, source="git", vs_main=False)` | `(exit code, report)` | `Unreachable`; `ValueError` with no branch to test; `FileExistsError`; `subprocess.CalledProcessError`, `subprocess.TimeoutExpired` | What the command runs |
| `list_open_prs(url, source="git", api=prs_from_api, ls_remote=prs_from_ls_remote)` | `(source, {number: head, title, updated, draft})` | `ValueError`, `Unreachable` | |
| `prs_from_ls_remote(url, timeout=60)`, `prs_from_api(fetch_json=_fetch_json, timeout=20)` | The same dict from git, or from GitHub's API | `Unreachable`; `OSError` | |
| `our_branches(villa, patterns=None)` | `{branch: commit}` | `subprocess.CalledProcessError` | |
| `check_pairs(villa, prs, branches, main_ref, deadline=None)` | `(rows, counts)` | `subprocess.CalledProcessError` | One row per conflict or error |
| `changes(villa, base, tip)` | `(files, folders)`: every path added, changed or deleted between two commits, and every folder that is gone | `subprocess.CalledProcessError` | |
| `may_conflict(a, b)` | `False` when two results of `changes` from the only latest commit both share cannot conflict | Nothing | Only such pairs go without a test merge |
| `merge_bases(villa, a, b)` | The latest commits both come from: one, several or none | Nothing | |
| `refuse_symbolic_refs(villa, refs)` | `None` | `ValueError` when a ref the fetch would write points at another | |
| `check_main(villa, branches, main_ref)` | Rows for branches that conflict with villa main | `subprocess.TimeoutExpired` | |
| `test_merge(villa, ours, theirs)` | `("clean", [])`, `("conflict", files)` or `("error", message)` | `subprocess.TimeoutExpired` | |
| `villa_dir(given=None, env=None)` | The clone, or `None` | Nothing | |
| `own_folder(work)` | The work folder, made if missing | `FileExistsError` when it holds other files | |
| `fetch(villa, url, refspecs, timeout)`, `local_ref(villa, ref)`, `git(repo, *args, timeout=60, check=True, env=None)`, `anon_env(env=None)`, `clean_env(env=None)`, `git_supports_merge_tree()` | git helpers | `Unreachable`, `subprocess.CalledProcessError` | |
| `load_state(work)`, `row_key(row)`, `main_key(row)`, `markdown(report)` | The earlier state, a row's identity, the text of `report.md` | Nothing | |
| `Unreachable` | An exception class | Not applicable | villa, or a new enough git, is not available |
| `add_arguments(p)`, `run(args)`, `main(argv=None)` | The command's parser options, its exit code | Nothing of their own | |

## Inputs

A villa clone, full or without file contents (`git clone --filter=blob:none`) but not shallow, with your work committed on local branches. Changes you have not committed are not seen.

## Outputs

The text of `report.md`, or with `--json` the content of `report.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `villa_main`, `checked_at`, `url`, `source` | str | villa's main commit, the time, and where the list came from |
| `conflicts` | list | `pr`, `pr_head`, `branch`, `branch_head`, `files`, `title`, `new` |
| `errors` | list | The same with `message`: no shared commit, or a failed test merge |
| `main_conflicts` | list | With `--vs-main`: `branch`, `branch_head`, `files`, `new`; `status` is `main`, or `main-error` with a `message` |
| `open_prs`, `checked_prs`, `fetched`, `waiting`, `missing` | int, lists | How many are open, and the numbers checked, fetched now, not checked in this run, and asked for but not open |
| `counts` | object | `pairs`; `skipped_disjoint` (cannot conflict), `merged` (test merges), `main_only` and `pr_vs_main` (the branch, or the pull request, conflicts with villa main there), `no_base` and `unfinished` |
| `branches`, `patterns`, `villa_clone`, `vs_main`, `seconds`, `tool` | mixed | How the run was made |

| Exit code | Meaning |
| --- | --- |
| `0` | Nothing new. Known conflicts, and pull requests that wait for the next run, are still listed |
| `1` | An error, such as no branch to test, a shallow clone or a work folder that holds other files |
| `2` | A usage error |
| `3` | A new conflict or error; with `--strict`, any conflict or error; a pull request you named is not open; or nothing could be compared |
| `75` | No clone, no network, git is older than 2.38, or the time ran out before every pair was tested. When a new conflict was found in that time, the code is 3 |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit villawatch: no villa clone at PATH; name yours with --villa` | The folder has no `.git` | Fix the path |
| `kit villawatch: villa not reachable here: ...`, then `git ls-remote URL: ...` or `git fetch: ...` | No network, a wrong `--url`, or a time limit | Read the rest of the line, and try again |
| `git 2.38 or newer is needed for git merge-tree --write-tree` | An older git | Update git |
| `kit villawatch failed: ValueError: no local branch of CLONE matches PATTERN`, `... besides main; name one with --branch` | Your work is on another branch, or only on a remote | Make a local branch of it |
| `kit villawatch failed: FileExistsError: FOLDER holds files kit villawatch did not write; name a new or empty folder with --work` | `--work` is a folder in use; nothing in it was touched | Name another |
| `source must be one of git, api, not 'NAME'` | A wrong `source` from Python | Use one of the two |
| `kit villawatch failed: ValueError: CLONE is a shallow clone, and a fetch into it can bring in villa's whole history; run git fetch --unshallow --filter=blob:none in it first` | The clone was made with `--depth`. Nothing was fetched | Run that command in the clone: it fetches the history without old file contents (about 10 MB on 25 December 2026) |
| `kit villawatch failed: ValueError: REF in CLONE points at TARGET, so a fetch would write there; remove it with git symbolic-ref -d REF` | A ref under `refs/villawatch/` is a pointer to another ref, such as a branch. Nothing was fetched | Run that command in the clone |
| `Nothing was compared.` | No pair shares a commit with villa main | See the errors below that line |
| `shares no commit with villa main` | The branch or pull request does not come from villa main | Leave the branch out with `--branch` |
| `No pull request was checked.` | None is open, or none of those you named | Check `--pr` and `--url` |
| `N new or updated PRs wait for the next run` | More than `--max-new` | Run again, or `--max-new 0` |
| `Not finished: N pairs were not tested. Raise --timeout.` | `--timeout` is too short for all pairs | Raise it |
| Refs under `refs/villawatch/` you no longer want | They stay until their pull request closes | In the clone: `git for-each-ref --format='delete %(refname)' refs/villawatch \| git update-ref --stdin` |

## How it works

1. `git ls-remote` lists villa's `refs/pull/*`. GitHub keeps a trial merge (`merge`) for an open pull request that fits its base, so one that has it counts as open. The list is approximate: one that conflicts with villa main can be missing.
2. New heads and villa main are fetched into `refs/villawatch/`, without credentials.
3. For each pair, what each side changed since the latest commit they share is compared. When there are several such commits, because each side merged the other's history, the pair is always merged. Otherwise it cannot conflict when they changed no file in common, neither has a file where the other has a folder, and neither changed anything in a folder the other moved away. Every pair that could conflict is merged by `git merge-tree --write-tree`.
4. Each branch and pull request with a conflict is also merged into villa main. A file that conflicts there is dropped from the pair's list.

## Cost and time

2 s for one pull request, 9 s for the 40 newest of 241 against one branch, and 18 s on a busy machine (2026-12-25, 4-core cloud container). Later runs fetch only what moved. Nothing is rented.

## For agents

- **Command:** `python -m kit villawatch --villa CLONE --strict --vs-main --json`
- **Parse:** `conflicts`, `main_conflicts`, `errors`, and `waiting`.
- **Rerun:** Safe. It rewrites its report; a conflict it already reported is no longer new.
- **Success:** Exit code 0 with `--strict`, and `waiting` empty.
- **Not a pass:** Exit code 0 without `--strict`; a run that left pull requests waiting; exit code 75.
- **Go-ahead:** Nothing. Commenting on somebody's pull request needs the user's yes.
- **Never:** Rebase or push the user's branches because of a report without asking.

## Tests

`python3 -m unittest tests.test_villawatch -v`: 27 tests, 12 to 60 s, on small local repositories. They cover the cases under Checks and controls, closed pull requests, a shallow clone, uncommitted work left alone, used folders, a run from inside a git hook, unusual names, both sources, anonymous git calls and the exit codes. No test reaches villa.

## History

- 2026-12-25: first public version, on public `main` (on top of `c945984`).

## Related

- [patchdrift](patchdrift.md): the same question for patch files.
- [villapr](villapr.md) and [villaports](villaports.md): the other tools for work on villa.
