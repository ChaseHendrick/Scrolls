# compilecache: carry torch.compile caches between short-lived machines

Wraps a command so that torch.compile's caches are restored from a store before it runs and saved after a run that compiled something new, so a fresh GPU machine does not compile the same model again.

| Field | Value |
| --- | --- |
| Id | `compilecache` |
| Status | Experimental |
| Kind | kit entry point, script folder |
| Area | Compute and cost |
| Run | `python -m kit.compilecache run`, `python -m kit.compilecache status`, `python -m kit.compilecache key`, `python -m kit.compilecache prune`, `python scripts/compilecache/ccbench.py`, `from kit import compilecache` |
| Code | `kit/compilecache.py`, `scripts/compilecache/` |
| Tests | `tests/test_compilecache.py` |
| Needs | Python 3.10 or newer, standard library only for `kit/compilecache.py`; the wrapped command's own torch, with Inductor's FX graph cache (tested with 2.16.0+cpu); `scripts/compilecache/ccbench.py` needs torch. Linux; macOS was not tried |
| Runs on | Wherever the wrapped command runs. Only CPU was checked for this page |
| Network | None itself; a store on a storage mount is read and written through the mount |
| Writes | A fresh local folder under `$TMPDIR` (`compilecache-*`, removed after the run unless `--keep-local` or `--local`). In the store: `KEY/shard-HASH.tar` and `KEY/key.json`. `--report PATH`: a JSON report. `prune` removes shards and its own leftover temporary files |
| Go-ahead | Not needed: it launches nothing |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `2e09039d` plus the two mends made after it that day |

## What it does

A job that calls `torch.compile` compiles its model on every fresh machine: Inductor, the compiler behind it, traces the model's graph, then writes and compiles kernels (C++ on a CPU, mostly Triton on a GPU). Only then does the first step run. Inductor and Triton keep caches on disk that would let the next job skip this, but each rented machine starts with an empty disk.

`python -m kit.compilecache run --store DIR -- COMMAND` carries those files along. It makes a fresh local folder, points `TORCHINDUCTOR_CACHE_DIR` and `TRITON_CACHE_DIR` at it, unpacks the store's files into it, runs COMMAND and passes its exit code through. After a run that exited 0 and compiled something new, it saves just the new files as one **shard**, a tar named by the hash of its contents. The **key** is the store's subfolder for one setup: torch, Triton, CUDA and Python versions, the GPU model, and a text of your own (`--key-extra`).

It never stops the command for a cache problem. A missing or damaged store is a cold start, and a failed save is a note. The one exception is a run named heldout, sealed or frozen, which is refused unless `--allow-frozen` is given, because a frozen test fixes its code and environment.

**Trust.** The cache holds compiled code and Python pickles, and a job that loads them runs them. Use only a store that you alone, or people you trust, can write to. The hash in a shard's name catches damage, not a hostile file.

PyTorch has its own way to do this inside a program: `torch.compiler.save_cache_artifacts()` and `load_cache_artifacts()` ([PyTorch recipe](https://docs.pytorch.org/tutorials/recipes/torch_compile_caching_tutorial.html)). This tool needs no change to the program, and lets several jobs add to one store.

## When to use it

- A GPU job that calls `torch.compile` and starts often on fresh machines.
- Several jobs on one machine: wrap each command. Each gets its own local folder and writes its own shard.

Do not use it:

- For a frozen test, unless its plan names the cache.
- For code that never compiles: nothing is saved.
- With a store other people can write to.
- When you can change the program and only one job runs at a time: PyTorch's own functions above may be simpler.

## Quick start

Two runs of the bench's one case on a CPU, then the store's listing:

```bash
for ARM in cold warm; do
  python -m kit.compilecache run --store STORE --key-extra "quick start" --report OUT/$ARM.json -- \
    python scripts/compilecache/ccbench.py case --size tiny --out OUT/$ARM.pt --json OUT/$ARM-case.json
done
python -m kit.compilecache status --store STORE
```

`STORE` is the store folder and `OUT` an existing scratch folder. On 25 December 2026 (cloud container, 4 CPU cores, torch 2.16.0+cpu) it printed on stderr, with the key shortened to KEY here:

```text
compilecache: KEY: cold start (no readable shard)
compilecache: KEY: saved shard-ab60f016f141b6982762f3aea9208e1f.tar (37 files, 1.4 MB) in 0.0 s
compilecache: KEY: restored 1 shard(s), 37 files, 1.3 MB in 0.0 s
compilecache: KEY: nothing new to save
```

The whole key was `torch2.16.0-cpu-tritonnone-cudanone-py3.13-cpu-x86-64-avx512-x-quick-start-87ddbb56`. The first compile took 23.0 s and the second 1.4 s (`compile_s` in the two case files). It worked when the second run says `restored` and `nothing new to save`, and its `compile_s` is far below the first's.

## Checks and controls

The claim is that the cache shortens the compile and changes no number. `scripts/compilecache/ccbench.py suite` tests both on your machine: three fresh processes of the same seeded small model, `nocache`, `cold` and `warm`. It compares both outputs and every gradient (19 tensors) between each pair with `torch.equal`, and records Inductor's own cache counters.

- **Result, 25 December 2026** (cloud container, 4 CPU cores, torch 2.16.0+cpu, size `tiny`): all tensors equal in all three comparisons; compile 25.7 s without a cache, 26.1 s cold, 2.2 s warm; the warm run had cache hits and no miss.
- **The comparison can fail:** the test changes one gradient by the smallest possible step and checks that exactly that tensor is reported.
- **Not shown here:** a GPU. The equality and the saving on a GPU, and for your model, are for you to check with `suite --device cuda` first. Under the `max-autotune` modes a fresh compile may choose other kernels than an earlier one, so for them only warm against cold counts for the exit code, and the comparisons with no cache are only recorded.

Claim label: None for scrolls. The timings are measurements of one small made-up model on one machine.

## Commands and options

### `python -m kit.compilecache run`

```text
usage: python -m kit.compilecache run [-h] --store STORE
                                      [--key-extra KEY_EXTRA] [--allow-frozen]
                                      [--run RUN] [--key KEY]
                                      [--python PYTHON] [--read-only]
                                      [--local LOCAL] [--keep-local]
                                      [--report REPORT]
                                      ... (-- and the command)
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--store STORE` | required | the store folder, normally on a storage mount; created on the first save |
| `--key-extra KEY_EXTRA` | none | text added to the key, such as the commit of your model code |
| `--allow-frozen` | off | use the cache on a run named heldout, sealed or frozen |
| `--run RUN` | none (then `KIT_RUN`) | the run name checked for those three words |
| `--key KEY` | none | the key folder's name, skipping the probe (letters, digits, `.`, `_`, `-`; at most 200) |
| `--python PYTHON` | none | the Python to probe for the key; by default COMMAND's first word when it is a Python, else the one running the tool |
| `--read-only` | off | restore only; never write to the store |
| `--local LOCAL` | none | use this local cache folder and keep it afterwards; it must be new, empty or made by an earlier run, which leaves the empty file `.compilecache` in it |
| `--keep-local` | off | leave the fresh local folder in place after the run |
| `--report REPORT` | none | write the JSON report here; it replaces an earlier report but no other file |
| `command` | none | `--` then the command to run |

### `python -m kit.compilecache status`

```text
usage: python -m kit.compilecache status [-h] --store STORE [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--store STORE` | required | the store folder |
| `--json` | off | print the rows as JSON |

### `python -m kit.compilecache key`

```text
usage: python -m kit.compilecache key [-h] [--python PYTHON]
                                      [--key-extra KEY_EXTRA] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--python PYTHON` | none | the Python to probe (default: this one) |
| `--key-extra KEY_EXTRA` | none | text added to the key, as `run` takes it |
| `--json` | off | print the key and the facts as JSON |

### `python -m kit.compilecache prune`

```text
usage: python -m kit.compilecache prune [-h] --store STORE [--cap-mb CAP_MB]
                                        [--dry-run]
```

Removes the oldest shards over all keys until the store is under the cap; the newest one always stays. It touches only files with this tool's own names. Try `--dry-run` first.

| Option | Default | Meaning |
| --- | --- | --- |
| `--store STORE` | required | the store folder |
| `--cap-mb CAP_MB` | `2048` | the size to keep, in MB (2^20 bytes) |
| `--dry-run` | off | list what would be removed; remove nothing |

### `python scripts/compilecache/ccbench.py suite`

```text
usage: ccbench.py suite [-h] [--device DEVICE] [--modes MODES]
                        [--size {gpu,small,tiny}] --work WORK --out OUT
                        [--store STORE] [--python PYTHON] [--run RUN]
                        [--budget-s BUDGET_S] [--smoke]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--device DEVICE` | `cpu` | the torch device, `cpu` or `cuda` |
| `--modes MODES` | `default` | comma-separated torch.compile modes, such as `default,max-autotune-no-cudagraphs` |
| `--size {gpu,small,tiny}` | `tiny` | the model's size |
| `--work WORK` | required | the working folder; its MODE subfolders must be missing or empty |
| `--out OUT` | required | the result JSON, which must not exist; rewritten after every arm |
| `--store STORE` | none | the store's parent, one subfolder per mode (default `WORK/MODE/store`) |
| `--python PYTHON` | none | the Python with torch (default: the one running the bench) |
| `--run RUN` | `compilecache-bench` | the run name passed to the wrapper |
| `--budget-s BUDGET_S` | `0` | start no new arm after this many seconds (0: no limit) |
| `--smoke` | off | check that torch and the wrapper are there, write that and exit |

### `python scripts/compilecache/ccbench.py case`

```text
usage: ccbench.py case [-h] [--device DEVICE] [--mode MODE]
                       [--size {gpu,small,tiny}] --out OUT --json JSON
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--device DEVICE` | `cpu` | the torch device |
| `--mode MODE` | `default` | the torch.compile mode |
| `--size {gpu,small,tiny}` | `tiny` | the model's size |
| `--out OUT` | required | the `.pt` file of the first compiled step's tensors (replaced if it exists) |
| `--json JSON` | required | the case's JSON record (replaced if it exists) |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_RUN` | unset | the run name when `--run` is not given |
| `TMPDIR` | the system's temporary folder | where the local cache folder and the shard are made |
| `TORCHINDUCTOR_CACHE_DIR`, `TRITON_CACHE_DIR` | set by `run` | set for COMMAND to the local folder; your own values are replaced |
| `TORCHINDUCTOR_FX_GRAPH_CACHE`, `TORCHINDUCTOR_AUTOGRAD_CACHE` | set to 1 when unset | the cache switches; your own value, such as 0, is kept |
| `TORCHINDUCTOR_FORCE_DISABLE_CACHES` | unset | the bench removes it, with the four above, before each arm |
| `CUBLAS_WORKSPACE_CONFIG` | `:4096:8` | set by the bench when unset, for deterministic CUDA matrix products |
| `PYTHONPATH` | inherited | the bench puts the repository first |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `cache(store, run=None, key=None, key_extra=None, allow_frozen=False, python=None, read_only=False, local_root=None, keep_local=False, say=_say)` | a context manager yielding the restore record | `CompileCacheRefused`; `ValueError` for a key with unsafe characters | For use inside a program: enter it before importing torch. Saves only when the block raised nothing; the variables come back on exit |
| `run_cached(command, store, run=None, key=None, key_extra=None, allow_frozen=False, python=None, read_only=False, local=None, keep_local=False, say=_say)` | (exit code, report) | nothing | The whole of `run` |
| `restore(key_dir, local_dir, say=_say)` | dict | `OSError` when `local_dir` cannot be made | Every good shard, oldest first |
| `save(key_dir, local_dir, restored=None, compact_at=COMPACT_AT, key_info=None, say=_say)` | dict | nothing for store errors | The files new since `restored` |
| `prune(store, cap_mb=DEFAULT_CAP_MB, keep=(), now=None, dry_run=False, say=_say)` | removed paths | `ValueError` for a cap that is not a number | |
| `status(store)` | list of dicts | nothing | |
| `probe(python=None, timeout=60)`, `key_from_facts(facts, extra=None)`, `resolve_python(command=None, python=None)` | facts, key or None, a Python | nothing | How the key is made |
| `check_key(key)`, `check_local(local_dir)` | the key, the path | `ValueError` | The second makes the folder and marks it |
| `check_run(run, allow_frozen=False)`, `frozen_run(run)` | the run name or None, bool | `CompileCacheRefused` (the first) | |
| `env_for(local_dir, environ=None)`, `scan(local_dir)`, `content_digest(root, rels)`, `list_shards(key_dir)` | helpers | `OSError` (`content_digest`) | |
| `run_command(command, env)` | exit code | nothing | 128 + N for signal N, 127 when it cannot start; passes TERM, INT and HUP on |
| `CompileCacheRefused` | exception | | A frozen-looking run without `allow_frozen` |
| `cmd_run(a)`, `cmd_key(a)`, `cmd_status(a)`, `cmd_prune(a)`, `add_arguments(p)`, `main(argv=None)` | exit codes, None, exit code | | The command line |

## Inputs

- **COMMAND:** any program. When it starts with something other than Python (`bash`, `uv`), pass `--python`, or the key describes the wrong torch.
- **The store:** a folder. Layout: `STORE/KEY/shard-HASH.tar` and `STORE/KEY/key.json`. Other names are ignored.

## Outputs

Messages go to stderr, each starting `compilecache: `; stdout belongs to COMMAND. The record holds the whole command line, so pass secrets through the environment, not as arguments. The `--report` JSON:

| Field | Type | Meaning |
| --- | --- | --- |
| `run`, `key`, `key_extra`, `store`, `command`, `facts` | | what was asked for and what the probe found; `key` is null when there was none |
| `restore` | object | `hit` (a shard was read), `shards`, `read`, `corrupt` (skipped shards), `files`, `bytes`, `restore_s` |
| `env` | object | the four cache variables COMMAND saw |
| `cache_error` | string | present when COMMAND ran without the cache |
| `refused` | string | present when COMMAND did not run |
| `exit`, `command_s`, `wall_s` | int, s, s | COMMAND's exit code and time; the whole time |
| `save` | object | `saved`, `reason` when not saved, `shard`, `existed`, `renamed`, `new_files`, `files`, `bytes`, `compacted`, `removed`, `save_s` |

The bench's result holds, per mode, one object per arm (with `compile_s` and `counters`) and `warm_vs_cold`, `cold_vs_nocache` and `warm_vs_nocache`, each with `equal` and `per_tensor`.

| Exit code | Meaning |
| --- | --- |
| `0` | `run`: COMMAND exited 0; `status`, `prune`: done; `key`: a key was read; `suite`: every comparison that counts was made and equal |
| `1` | `key`: no torch, or the probe failed; `suite`: a comparison was unequal, or `--smoke` found something missing |
| `3` | `suite`: a comparison could not be made, because a run failed or the time was up |
| `2` | `run`: refused, or no command; `suite`: a refusal; any command: a wrong argument. COMMAND's own exit 2 looks the same: read `refused` in the report |
| `127` | `run`: COMMAND could not be started |
| other | `run`: COMMAND's own exit code; 128 + N for signal N |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `compilecache: give the command after --` | No command | Put `--` and the command last |
| `compilecache: refused: run 'NAME' is named heldout, sealed or frozen: a frozen run fixes its code and environment, so the compile cache stays off; pass --allow-frozen (allow_frozen=True) if its plan allows it` | The run's name holds one of the three words | Run it without the wrapper, or pass `--allow-frozen` when the plan names the cache |
| `not a valid key: 'KEY' (letters, digits, '.', '_' and '-' only, at most 200)` in a `cache not used` line | `--key` is not one safe folder name | Fix it, or leave it out |
| `DIR: holds files and is no cache of this tool (such as NAME); give --local a new or empty folder` in a `cache not used` line | `--local` names a folder that no earlier run made | Nothing there was changed; COMMAND ran without the cache |
| `DIR: not a folder of its own; give --local a new name` in a `cache not used` line | `--local` is a file or a link | Choose another name |
| `compilecache: no key (torch not found or the probe failed): running without the compile cache` | The probed Python has no torch | Pass `--python` |
| `compilecache: cache not used (TYPE: MESSAGE): running cold without it` | The local folder or the restore failed | COMMAND still ran; read the message |
| `compilecache: KEY: cold start (no readable shard)` | A first run, or a store that cannot be read | Normal once; then check the store's path |
| `compilecache: skipped shard NAME: TYPE: MESSAGE`, with `not a shard name`, `contents do not match the shard's name` or `unexpected member 'PATH'` | A cut-off copy or a file that is not from this tool | Nothing; it is ignored |
| `compilecache: KEY: not saved (TYPE: MESSAGE)` | The store cannot be written | COMMAND's result stands; fix the store |
| `compilecache: KEY: not saved (the new shard could not be confirmed in the store)` | After the write the new shard is missing, cut short or cannot be read back; the shards that were there are kept | Check the mount; the next run saves again |
| `compilecache: KEY: not saved (the command exited N)` | Only a run that exits 0 is saved | Expected |
| `compilecache: cannot start 'PROGRAM': MESSAGE` | COMMAND's program is missing | Fix the command |
| `compilecache: report not written to PATH (MESSAGE)`, with `a file that is not a report of this tool is there` | `--report` names another file, or its folder cannot be written | Choose another name; nothing was replaced |
| `ccbench: DIR: already there and not empty; give a new --work folder` | The bench found files where it would work | Give a new `--work`; nothing was changed |
| `ccbench: FILE: already exists; nothing was run` | `--out` is in use | Give a new name |
| `ccbench: MODE: NAME is not equal` | The cache changed a number, or the model is not deterministic | Do not use the cache for this setup; look at `per_tensor` in the result |
| `ccbench: MODE: NAME was not made` | One of the three runs failed, or `--budget-s` was reached | Read the runs' output above it |
| `cap N MB: give a number of 0 or more`, `N: give a number of 0 or more` | `--cap-mb` is negative or not a number | Fix it; nothing was removed |
| `ccbench: not a torch.compile mode: 'MODE'` | A mode with other characters than letters and dashes | Fix `--modes` |

## How it works

1. A small probe runs in COMMAND's Python without importing torch: package versions, CUDA's version from `torch/version.py` read as text, the GPU from `nvidia-smi`, or the CPU's vector instructions from `/proc/cpuinfo`. The key is made from these.
2. Each shard is unpacked into a staging folder. Only regular files under `inductor/` and `triton/` are accepted, and the hash of the contents must match the shard's name; then the files are moved in.
3. COMMAND runs with the cache variables set.
4. After exit 0, the files that are new or changed in size since the restore are packed in `$TMPDIR`, copied to a temporary name in the key folder and renamed. Lock files, temporary files and bytecode are left out. Where a mount cannot rename, the file is copied straight over; a reader that meets it half written skips it.
5. A job that restored 32 shards or more (`COMPACT_AT`), and still has every restored file, writes one shard with everything, reads it back from the store and checks it against its name, and then removes the shards it read. Shards written by others meanwhile stay. If COMMAND deleted a restored file, the job saves only its new files and removes no shard.

Inductor's folders and switches are described in PyTorch's [caching configuration recipe](https://docs.pytorch.org/tutorials/recipes/torch_compile_caching_configuration_tutorial.html).

## Cost and time

CPU only, 25 December 2026, as above: restoring and saving a 1.4 MB shard on a local disk took under 0.1 s, and the three processes of the suite about 90 s. On a GPU and on a storage mount: not measured here.

## For agents

- **Command:** `python -m kit.compilecache run --store STORE --key-extra "MODEL_COMMIT" --report REPORT.json -- python TRAIN.py ARGS`.
- **Parse:** in the report `restore.hit`, `save.saved`, `save.reason` (`no new entries` means everything came from the cache), `exit`, `cache_error`, `refused`.
- **Rerun:** safe; a rerun adds at most one shard.
- **Success:** the exit code is COMMAND's; the cache worked when a second run shows `restore.hit` true and `no new entries`.
- **Not a pass:** a run with `cache_error`; bit-for-bit equality on a GPU or torch version you did not check; exit 3 of the bench, which could not make every comparison.
- **Go-ahead:** Nothing for the tool; renting a machine needs its own yes.
- **Never:** use a store that strangers can write to; wrap a frozen test without its plan naming the cache.

## Tests

`python -m unittest tests.test_compilecache`: keys, refusals, damaged and foreign shards, several jobs saving at once, compaction, `prune` pointed at somebody else's files, `--local` and `--report` names in use, and exit codes. With torch installed it also runs the bench on a CPU (about 90 s). GPUs and storage mounts are not covered.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [mountsafe](mountsafe.md): waits for a storage mount before the command starts.
- [accelbench](accelbench.md): speed and exactness of accelerators and compile modes.
- [freeze](freeze.md): freezing a run by the hashes of its files.
