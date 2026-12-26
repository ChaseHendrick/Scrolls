# zerogpu-spend: spend one daily ZeroGPU window on a gradio Space's batched GPU blocks

One command that spends a day's ZeroGPU minutes on a gradio Space serving batched GPU blocks: it sizes each `/blocks` call to the quota left, stops at a floor before Hugging Face starts billing, sleeps once to the daily reset when needed, resumes from the ledger and can upload the run folder.

| Field | Value |
| --- | --- |
| Id | `zerogpu-spend` |
| Status | Current |
| Kind | script |
| Area | Compute and cost |
| Run | `python3 scripts/zerogpu/spend.py --space USER/SPACE (--blocks BLOCKS.json \| --grid Z0 Z1 N Y0 X0) --out RUN_DIR [--dry-run] [--upload REPO]` |
| Code | `scripts/zerogpu/spend.py` |
| Tests | `tests/test_zerogpu_spend.py` |
| Needs | Python 3.10 or newer. Standard library only, except a live run: `huggingface_hub` and `gradio_client` for the Space calls, the quota read and the upload (written against huggingface_hub 2.4.0 and gradio_client 2.7.2; the quota read falls back to the Hub's REST endpoint when huggingface_hub predates 2.0). A Hugging Face token that can read the ZeroGPU quota (the Billing: read billing usage permission) and reach the Space |
| Runs on | Any machine with Python and access to huggingface.co; the GPU work runs on the Space's ZeroGPU, not locally. Local wall time is one `/blocks` call's wait per batch, minutes at most. The window it spends is 2,400 s a day on our PRO account. The per-block cost defaults come from our private run of 26 Nov 2026: about 22 quota s per block |
| Network | huggingface.co only: the Space's `/blocks` endpoint through gradio_client, the ZeroGPU quota (huggingface_hub's `get_zero_gpu_quota`, else the Hub's REST endpoint), one Space runtime wake call, and with `--upload` the dataset upload. `--dry-run` uses none |
| Writes | `RUN_DIR/blocks/` (one file per block the Space returned, from the response zip), `RUN_DIR/ledger.jsonl` (one row per block, one `batch_error` row per failed batch, one `lost` row per batch with lost blocks), `RUN_DIR/summary.json`; with `--upload`, the same folder under `jobs/zerogpu-spend/RUN_NAME` in that dataset repo. The script itself reads and writes no scan data |
| Go-ahead | Not needed to run it, but the daily window belongs to the account whose token it uses, so tell everyone who shares that quota; past the daily quota Hugging Face bills, which the floor is there to prevent |
| Released | Public with this pull request (branch `claude/zerogpu-spend-public-1130`, 30 Nov 2026), not on `main` yet |
| Checked | 2026-11-30 against commit `65a88a6` |

## What it does

A ZeroGPU account gets a window of free GPU seconds a day, and whatever is unused when the quota resets is lost. A Space that serves batched GPU inference can eat that window, but by hand it is a loop of checking the quota, deciding how many blocks fit, calling, recording and repeating. This script is that loop in one command, against one gradio Space.

The Space must expose a `/blocks` endpoint with the shape ours has: the call takes one JSON string holding a list of block specs (dicts with `z0`, `y0`, `x0`, `n` and optional `min_ct`) and returns `(zip path, meta json)`, the zip holding one file per block and the meta's `blocks` list carrying one entry per block with its coordinates, a `status`, and when done its own fields plus optional `file` (that block's file inside the zip), `skipped` and `nonfinite`; when not done, `error`. A Space with another contract needs another driver.

The block list comes from a JSON file or a simple z grid; every block given is spent. This is a public adaptation of a private original, and the differences are all in what it cannot know: the private one screens blocks by CT occupancy first (which needs the scan) and plans each z slab itself; this one takes the list as given. Its Space and its upload target are arguments, not constants, and where the private one refuses an upload to a dataset repo that is not private (ours must stay private), this one checks nothing about the repo named by `--upload`, so the caller picks what may go where. The quota reader is the private one's mechanism inlined: `huggingface_hub`'s `get_zero_gpu_quota` when the library has it, else the Hub's REST endpoint, and `None`, never a guess, when neither can tell.

What it costs: the daily window is free minutes, and past it Hugging Face bills, so the run stops at a floor of quota seconds left (default 150) and rereads the quota before and after every batch. `--dry-run` prints the plan from the block list alone and exits before any network call. Whatever the Space computes is its own model output, never a reading of anything.

## When to use it

- The day's ZeroGPU minutes would otherwise expire with nothing queued to use them, and one Space can absorb them as batched blocks.
- A long block list needs several windows: the run resumes, skipping every block the ledger already covers.
- You want a record: one ledger row per block, quota before each batch, and a summary of what was spent.

Do not use it:

- On a Space whose batching endpoint has another shape: call it with `gradio_client` yourself.
- To plan which blocks are worth spending: this public one has no scan access and no occupancy screen, so plan elsewhere and pass the list with `--blocks`.
- To spend minutes on many small unrelated jobs: a queue is the better shape; this tool spends one list of blocks on one Space.
- To spend past the quota: past the daily window Hugging Face bills, which is what the floor prevents.

## Quick start

```bash
python3 scripts/zerogpu/spend.py --space YOURNAME/YOURSPACE --grid 0 256 128 0 0 --out run/first --dry-run
python3 scripts/zerogpu/spend.py --space YOURNAME/YOURSPACE --grid 0 256 128 0 0 --out run/first
```

USER and SPACE name the gradio Space; the grid covers z 0 to 256 in 128-slice blocks at corner (0, 0). The first command prints (measured 30 Nov 2026, before any network call):

```text
dry run: YOURNAME/YOURSPACE, 2 blocks, floor 150 s, batch cap 16
  z0 0 to 128, n 128 in the first block, spent in list order
  estimate: 44 quota s at the assumed 22 s per block (--rate-s; the run learns its own), about 0.0 windows of 2400 s above the floor
dry run exits here: no Space call, no quota read, nothing uploaded
```

It worked when the second command ends with exit 0, `run/first/ledger.jsonl` holds one row per block, `run/first/blocks/` holds the files the Space returned and `run/first/summary.json` says how much quota was spent. A list big enough to fill windows is the normal use; two blocks is just the shortest check.

## Checks and controls

The tests are the controls, each written so it fails when the behavior it pins is broken (rule 4):

| Control | What must happen | Pinned by |
| --- | --- | --- |
| The floor stops before billing | a quota under the floor produces zero Space calls | `test_stops_at_the_floor_without_calling` |
| The dry run touches nothing | exit 0, no run folder, and a token call would raise | `test_prints_the_plan_and_exits_before_any_network_call` |
| The resume filter | a block already in the ledger is never sent again | `test_skips_blocks_the_ledger_already_covers` |
| Lost results | a block that the answer leaves out, or calls done without a whole file of its own, goes out once more, is never written as done, and keeps the run from ending as complete. The good blocks of that answer are not sent again | `test_lost_blocks_go_again_and_are_never_called_done` |
| The batch sizing math | each limiting factor binds alone, and every degenerate case (zero rate, zero estimate, negative quota, nothing admits) sizes 0 | `TestSizeBatch`, 12 tests |
| The stops | the quota refusal text, three failed calls in a row and an unreadable quota each stop the run | `TestSpendWindow` |

The cost numbers it starts from are labeled: about 22 quota s per block and a 16 s ask per 736 voxel block are our own measurements on our own Space (the private run's ledger, 26 Nov 2026). They are honest starting guesses, `--rate-s` and `--est-s`, and the run replaces the rate with what it measures after the first batch.

Claim label: Sourced fact, for the daily window, the quota endpoint and what past the daily quota costs (Hugging Face's [ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu) page, and the `get_zero_gpu_quota` API in huggingface_hub 2.4.0, read 30 Nov 2026); the per-block cost defaults and the 1.5 admit factor are our own observed behavior, so Untested idea on any other account or Space.

## Commands and options

### `scripts/zerogpu/spend.py`

```text
usage: spend.py [-h] --space USER/SPACE (--blocks BLOCKS.json |
                --grid Z0 Z1 N Y0 X0) --out RUN_DIR [--floor-s FLOOR_S]
                [--max-batch MAX_BATCH] [--max-blocks MAX_BLOCKS]
                [--est-s EST_S] [--rate-s RATE_S] [--dry-run] [--upload REPO]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--space USER/SPACE` | required | the gradio Space to spend the window on; it must expose a `/blocks` endpoint that takes a JSON list of block specs and returns (zip path, meta json) |
| `--blocks BLOCKS.json` | one of `--blocks` or `--grid` | a JSON file holding a list of block dicts (z0, y0, x0, n and optional min_ct), spent in file order |
| `--grid Z0 Z1 N Y0 X0` | one of `--blocks` or `--grid` | a simple grid: n-sized blocks at corner (Y0, X0), one every N slices in z from Z0 inclusive to Z1 exclusive, all kept; no CT screen |
| `--out RUN_DIR` | required | run folder: `blocks/`, `ledger.jsonl` and `summary.json` |
| `--floor-s FLOOR_S` | `150` | stop when the ZeroGPU quota left falls under this many seconds |
| `--max-batch MAX_BATCH` | `16` | blocks per `/blocks` call; the Space caps a call too |
| `--max-blocks MAX_BLOCKS` | none | spend at most this many blocks, in list order |
| `--est-s EST_S` | `16` | GPU seconds one block is assumed to ask, for the admit check (16 is what a 736 voxel block of ours asks) |
| `--rate-s RATE_S` | `22` | quota seconds one block is assumed to cost until the run measures its own (22 is what our blocks measured on 26 Nov 2026) |
| `--dry-run` | off | print the plan and exit before any network call |
| `--upload REPO` | none | upload the run folder to this existing dataset repo after the run; without it nothing leaves the machine |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `HF_TOKEN` | the token file at `~/.cache/huggingface/token` | the Hugging Face token for the Space client, the quota read and the upload |

## Inputs

- **The Space**: a gradio Space id `USER/SPACE`, with a `/blocks` endpoint as described under What it does. The script wakes the Space (one `restart_space` call when it is not already running) before spending.
- **The block list**: either a JSON file of block dicts (`z0`, `y0`, `x0`, `n` integers, optional numeric `min_ct`, default 0.02 when absent), or a z grid `Z0 Z1 N Y0 X0` (blocks of side `N` at corner `(Y0, X0)`, stepping by `N` from `Z0` inclusive to `Z1` exclusive; the last block may run past `Z1`). Coordinates are the Space's own convention; the script never interprets them.
- **The token**: `HF_TOKEN` or the stored token file, with permission to read the ZeroGPU quota (Billing: read billing usage), else the run stops before calling.

## Outputs

`ledger.jsonl`, one JSON row per block (plus one `batch_error` row per failed batch, with `n_blocks`, `blocks` and `quota_before`):

| Field | Type | Meaning |
| --- | --- | --- |
| `z0`, `y0`, `x0`, `n` | int | the block, as given |
| `batch` | int | blocks in this batch's `/blocks` call |
| `wall_s` | float | the whole batch call's wall seconds |
| `quota_before` | float | quota seconds left when the batch started |
| the block's own meta fields | any | whatever the Space returned for this block (ours: `ct_frac`, `fetch_s`, `tiles`, `gpu_s`, and `file` when it has one). `file` is the name in `blocks/`: folders in the Space's name are dropped, and a name an earlier block already took gets the block's place in front |
| `skipped` | any | present when the Space skipped the block as air |
| `error` | string | present when the block's status was not done |

A `lost` row holds `lost` (the blocks that came back without a result), `again` (how many of them this run sends once more), `batch`, `wall_s` and `quota_before`. These blocks have no row of their own, so a rerun sends them again.

`summary.json`: `planned`, `todo` (blocks left undone at the start of this run), `done`, `air`, `error`, `lost` (blocks without a result after two tries), `batches`, `quota_spent_s`, `quota_left_s`, `rate_s` (the learned per-block quota cost), `stopped` (null when the list completed, else the reason). `blocks/` holds one file per block the Space returned. The last line printed is one paragraph summarizing the run for a log or handoff.

| Exit code | Meaning |
| --- | --- |
| `0` | the run finished: the list is spent, or it stopped at the floor, at a quota refusal, after three failed calls in a row, because a file cannot be saved, or with lost blocks, with the reason in `summary.json` |
| `1` | it stopped before spending anything: the quota cannot be read, or the reset time is unknown with the quota already under the floor |
| `2` | bad arguments (argparse) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `no Hugging Face token: set HF_TOKEN or store one in ~/.cache/huggingface/token` | neither `HF_TOKEN` nor the stored token file exists | set `HF_TOKEN` or run `huggingface-cli login` |
| `empty z range...to...` | the grid's `Z1` is not past `Z0` | give a nonempty z range |
| `block side...is at least 1` | the grid's `N` is under 1 | give `N` at least 1 |
| `...: a JSON list of block dicts` | the `--blocks` file holds one object, not a list | wrap the blocks in `[ ]` |
| `cannot read...` | the `--blocks` path does not exist | check the path |
| `...is not valid JSON:...` | the file has a JSON syntax error | fix the JSON |
| `...: block...needs int z0, y0, x0 and n` | a block in the file misses an integer coordinate or side | fix that entry |
| `...: block...: min_ct is a number` | a block's `min_ct` is not numeric | give a number or drop the key |
| `--space is USER/SPACE, a gradio Space id such as YOURNAME/YOURSPACE` | the Space id has no namespace | spell it `USER/SPACE` |
| `--max-blocks is at least 1` | a zero or negative cap | give 1 or more |
| `--floor-s is not negative` | a negative floor | give 0 or more |
| `--max-batch is at least 1` | a zero or negative batch cap | give 1 or more |
| `--est-s is positive` | a zero or negative estimate | give a positive number |
| `--rate-s is positive` | a zero or negative rate | give a positive number |
| `--grid needs 0 <= Z0 < Z1 (Z0 inclusive, Z1 exclusive)` | a reversed or empty z range | give `Z0` under `Z1`, both at least 0 |
| `--grid needs N at least 1` | the block side is under 1 | give 1 or more |
| `--grid needs Y0 and X0 at least 0` | a negative corner | give 0 or more |
| `stop: the ZeroGPU quota cannot be read (the token needs Billing: read billing usage)` | the token cannot read the quota, and past the free minutes Hugging Face bills, so nothing is called | add the Billing: read billing usage permission, or wait and rerun |
| `...the reset time is unknown; stopping instead of waiting` | the quota is under the floor and the reset time did not come back | wait for the reset yourself and rerun |
| `stopped: floor 150 s reached...` in `summary.json` | the run ended at the floor | this is the tool stopping before billing; rerun after the reset to spend the next window |
| `stopped: ...blocks have no result after 2 tries...` in `summary.json` | the Space left blocks out of its answer, called them done and did not send their files, sent a damaged file, or gave two blocks one file name in one answer | look at the Space's log; a rerun sends them again |
| a `batch_error` row with `the answer's blocks are no list` | the Space's meta JSON has another form than the one under Inputs | mend the Space's answer, then rerun |
| `stopped: a file cannot be saved...` in `summary.json` | the disk is full or the folder cannot be written | make room, then rerun |
| `...blocks are done in...but...does not hold their files...` | the files were moved, or an older version of this script wrote blocks as done without their files or let two blocks share one file | if you did not move them, delete their rows from `ledger.jsonl` and rerun |
| a traceback from `upload_folder` naming a repo that does not exist | `--upload` names a dataset repo that is not there | create it first, or drop `--upload` |
| a `gradio_client` error naming an unknown endpoint | the Space has no `/blocks` endpoint of this shape | use a Space that serves it, or write another driver |

## How it works

1. Read the block list (file or grid), apply `--max-blocks`, and in a dry run stop here, printing the plan from the list alone.
2. Wake the Space if it is not running, then read the quota (`read_quota`: `huggingface_hub`'s `get_zero_gpu_quota` when the library has it, else the Hub's `/api/spaces/zero-gpu/quota`; `None` on any failure, never a guess). Under the floor, sleep once to the reset time plus `RESET_PAD_S` 90 s (`wait_for_reset`, one sleep, never a poll; stop when the reset time is unknown), then reread.
3. Size each batch with `size_batch`: the count is the smallest of what fits above the floor at the learned rate, what ZeroGPU will admit (it starts a call only while about `ADMIT` 1.5 times the ask is left, the ask being one `ATTACH_S` 20 s attach plus each block's `--est-s`), the blocks left and `--max-batch`; 0 when not even one block fits.
4. Call `/blocks` with the JSON specs (`min_ct` defaulting to `DEFAULT_MIN_CT` 0.02). On failure, or when the answer holds no list of blocks, write one `batch_error` row, put the blocks back to do, and continue; stop at the first message matching `QUOTA_TEXT` (a quota refusal) or after `MAX_CALL_FAILS` 3 calls in a row.
5. Unzip each block's file into `blocks/`, write one ledger row per block (the row carries the block's own meta fields; a block without a result goes back to the end of the list, up to `MAX_TRIES` 2 calls), reread the quota, and learn the rate: `rate_s` becomes the measured quota seconds per run block (per block sent when none ran; such a call, or a failed one, can only raise it), never under `--est-s` and never above `RATE_CAP_S` 120 s.
6. Write `summary.json`, optionally `upload_folder` the run folder to the `--upload` dataset repo under `jobs/zerogpu-spend/RUN_NAME`, and print the handoff paragraph.

## Cost and time

The window it spends is 2,400 s a day on our PRO account (measured on ours; check your own quota read). The per-block cost defaults are our private run's measurements of 26 Nov 2026, about 22 quota s per block with a 16 s ask per 736 voxel block; on another Space they are honest guesses until the run learns its own rate after the first batch. Past the daily quota Hugging Face bills, which is why the floor (default 150 s) stops every batch decision. Local wall time is one `/blocks` call per batch, plus one zip read and a few quota reads; no local GPU is used. A full public run of this exact script has not been measured; the dry run is instant and free.

## For agents

- **Command:** `python3 scripts/zerogpu/spend.py --space USER/SPACE --grid Z0 Z1 N Y0 X0 --out RUN_DIR --dry-run` first, then the same without `--dry-run`.
- **Parse:** `RUN_DIR/summary.json`: `done`, `air`, `error`, `lost`, `batches`, `quota_spent_s`, `quota_left_s`, `rate_s`, `stopped` (null when the list completed); `RUN_DIR/ledger.jsonl` for the per-block rows.
- **Rerun:** Safe; a rerun skips every block the ledger covers, errored blocks included, and overwrites `summary.json`.
- **Success:** exit 0 with `summary.json` written and `done + air + error` equal to the blocks that were left to do.
- **Not a pass:** a `stopped` reason read as an error (the floor and a quota refusal are the tool doing its job); blocks in `blocks/` with no ledger row; a rate learned from one small batch taken as the Space's true cost.
- **Go-ahead:** nothing to run it, but the window belongs to the account whose token it uses, so tell everyone who shares it before spending a whole day's minutes.
- **Never:** spend past the quota (Hugging Face bills past the daily window); point `--upload` at a repo you may not write to; call what the Space computed a reading of anything.

## Tests

`python -m unittest tests.test_zerogpu_spend -v` (64 tests, CPU only, no network): the batch sizing math (each limiting factor alone, the one-attach admit arithmetic, fractional flooring and every zero case), `wait_for_reset` (the sleep math with a fake clock, the past-reset 0, the unknown-reset stop), the grid generator, the resume filter over a prewritten ledger, the batched call loop with a fake Space serving real zips (ledger row format, file extraction, `min_ct` defaults, a failed batch retried, lost blocks, an unreadable answer, a full disk, the quota refusal stop, three-fails stop, floor stop, unreadable quota stop, the learned rate and its cap and floor), the upload path with a stand-in Hub, the dry run's no-folder no-token exit, and the command line validation. They do not call a real Space, read a real quota or touch scan data.

## History

- 2026-12-26: a block that the Space's answer left out was dropped without a word, and a block called done whose file was not in the zip was written as done, so no rerun computed it. The run still ended as complete. Both are now sent again and counted. Two blocks with one file name no longer overwrite each other, and answers without results now count toward the rate, so later batches respect the floor (on top of `6972f9b`).
- 2026-11-30: first public version on top of `65a88a6`, adapted from the private window spender of 26 Nov 2026 (the private one keeps its CT occupancy screen, its own Space and its private-bucket refusal; this one takes `--space`, `--blocks` or `--grid`, and an optional `--upload`).

## Related

- [compute](compute.md): the same Area, machine time tabulated from provenance records.
- Hugging Face's ZeroGPU page: https://huggingface.co/docs/hub/spaces-zerogpu, the window and the quota behavior this script reads.
