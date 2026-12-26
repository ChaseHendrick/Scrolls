# simfarm: ScrollSim datasets at scale

Plans thousands of seeded ScrollSim scenes from one JSON spec, renders them in parallel on one machine or as sharded batch jobs (Hugging Face Jobs, SLURM arrays), and writes a sharded dataset with exact truth, a manifest, a dataset card and a loader.

| Field | Value |
| --- | --- |
| Id | `simfarm` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | `python -m kit simfarm plan`, `python -m kit simfarm estimate`, `python -m kit simfarm run`, `python -m kit simfarm status`, `python -m kit simfarm verify`, `python -m kit simfarm index`, `python -m kit simfarm jobs`, `python -m kit simfarm merge`, `python -m kit simfarm preview`, `python -m kit simfarm hist`, `python -m kit simfarm stats`, `python -m kit simfarm ablate` (also `python -m kit.simfarm ...`); library `from kit import simfarm` |
| Code | `kit/simfarm.py`; `kit/simfarm_viz.py` (preview, stats, hist); `scripts/simfarm/` (the quantization benchmark) |
| Tests | `tests/test_simfarm.py`, `tests/test_simfarm_scale.py`, `tests/test_simfarm_groups.py`, `tests/test_simfarm_specs.py`, `tests/test_simfarm_split.py`, `tests/test_simfarm_viz.py`, `tests/test_simfarm_merge.py`, `tests/test_simfarm_quant.py`, `tests/test_simfarm_ablate.py` |
| Needs | Python 3.10 or newer, numpy, scipy (ndimage); zarr 3 for the default zarr shards and the scrolls kind (it writes zarr format 2); all in `pip install -e ".[maps]"`. No scroll data |
| Runs on | CPU, one process per item. 64^3 patches with contact and u, v, w truth: about 1.6 to 1.7 core-seconds each with no scan model, 8.7 with `--scan lab` and 12.6 with `--scan synchrotron` at `group` 2 (measured 2026-11-25, 4-core cloud container; Cost and time) |
| Network | None. `jobs` prints `hf jobs run` lines and runs nothing; the Jobs it describes clone this repository and pip packages |
| Writes | `plan OUT`: `OUT/manifest.json`. `run OUT`: per item `OUT/shards/ID.zarr` (or `.npz`) and its record `OUT/shards/ID.json`, or for the scrolls kind `OUT/scrolls/ID/` (a whole `scrollsim2 make` folder). `index OUT`: `OUT/dataset.jsonl`, `OUT/README.md`. Temp files under `KIT_SIMFARM_TMP` or the system temp folder, removed after each shard |
| Go-ahead | Not needed on a local CPU. Running the printed `hf jobs run` lines rents compute on your Hugging Face account (hard rule 11) |
| Released | 2026-12-04, with ScrollSim 4 |
| Checked | 2026-12-05 against commit `56cea24` plus this module and the scale work (20 tests pass; 1e4 and 1e5 item runs on Hugging Face Jobs; the quick start and benchmark below were measured 2026-11-25 and 2026-12-02) |

## What it does

[scrollsim2](scrollsim2.md) renders one synthetic scroll, block by block, with exact winding labels. Training a sheet or winding model, or testing a tracer across many conditions, needs thousands of different scenes, not one. simfarm turns ScrollSim into a dataset generator:

- **A spec, not a script.** One JSON file names the kind of item, how many, the scrollsim2 parameters held fixed (`set`) and those to vary (`vary`: uniform, log-uniform, integer, normal or a list of choices, over any scrollsim2 key, including `scan` and the sheet physics). `plan` writes every item's parameters and seed to `manifest.json` before anything renders, and refuses a bad parameter then, not hours into a batch job.
- **Seeded and order free.** Item i's parameters, its scroll seed and its patch positions come from its own random stream (a hash of the spec's seed and i). So 1 shard or 100, in any order, on any machine, gives the same dataset bit for bit (tested), and a second run only renders what is missing.
- **Patches without whole volumes.** The `patches` kind builds one scroll's geometry per item and renders only the boxes it keeps, with scrollsim2's own block renderer, so each patch equals the same crop of a full `scrollsim2 make`, bit for bit (tested), at a small share of its cost. Boxes no sheet reaches are skipped before rendering, a coarse grid of exact labels redraws boxes with too little sheet before any render, and `group` renders G x G x G adjacent patches at once so they share the margin every render needs for its filters (the halo, wide under the scan presets).
- **Built for batch systems.** `run --shard I/N` (or `auto`, read from SLURM, `KIT_SHARD`, or an indexed Kubernetes Job) takes every Nth item. A job deadline (`KIT_JOB_DEADLINE`) stops new items before the timeout; a shard counts as done only once its record is written after its data, so a killed job leaves nothing half done. `jobs` prints one `hf jobs run` line per shard, mounting storage you name (such as your own Hugging Face bucket) for the output.
- **Ready to train on.** `index` writes `dataset.jsonl` (one line per patch: shard, origin, sheet share, pressed share, windings) and a dataset card that says the data is synthetic; `Patches(OUT)` is an indexable sequence of dicts of numpy arrays that a PyTorch DataLoader takes as is.

Kinds: `patches` (CT boxes with labels and optional contact, u, v, w, ink truth and the noink twin's CT), `scrolls` (one whole `scrollsim2 make` per item: OME-Zarr pyramid, labels, optional surfaces) and `hardcases` (one shard of [ScrollSim Hard Cases](hardcases.md) 2D tiles per item).

What it is not: a calibrated stand-in for real CT. It runs ScrollSim, whose realism is still in progress (scrollsim2's "Realism: in progress"). A model trained on its data needs its own test on real labels; a score on its data says nothing about a real scroll, and an ink map on it is never a reading.

## When to use it

- To make a training or test set of many synthetic scenes with exact truth, varied over geometry, scan model and sheet physics.
- To sweep a tracer or detector over many parameter settings with one record of every setting.
- To spread a big render over many CPUs or batch jobs and resume it after a stop.

Do not use it:

- for one large scroll: run [scrollsim2](scrollsim2.md) `make` with many workers;
- for single 2D hard-case shards: [hardcases](hardcases.md) `tiles` is enough;
- as evidence about real CT: score on published labels with [auc](auc.md) and the real-data tools.

## Quick start

```bash
cat > spec.json <<'J'
{"name": "demo", "kind": "patches", "items": 4, "seed": 5,
 "set": {"shape": [128, 384, 384]},
 "vary": {"pitch": {"uniform": [11, 17]}, "contact_share": {"uniform": [0.2, 0.7]},
          "scan": {"choice": ["", "synchrotron", "lab"]}},
 "patch": {"size": 48, "per_item": 3, "truth": ["contact", "uvw"]}}
J
python -m kit simfarm plan spec.json demo
python -m kit simfarm run demo --workers 4
python -m kit simfarm verify demo
python -m kit simfarm index demo
python -c "from kit.simfarm import Patches; ds = Patches('demo'); print(len(ds), ds[0]['ct'].shape)"
```

It printed (25 Nov 2026, 4-core cloud container): `"complete": true` from `run` after 53 s, `"ok": true` from `verify`, `"rows": 12` and the arrays `contact, ct, labels, u, v, w` from `index`, then `12 (48, 48, 48)`. Success: `run` exits 0 with `complete` true, and `verify` prints `"ok": true`.

## Checks and controls

- **Patch equals a full make.** A test renders a `patches` item with the `lab` scan model, group 2 and contact and u, v, w truth, then makes the same scroll whole with `scrollsim2 make` and checks every patch's CT, labels, contact and w against the same crop, voxel for voxel. A patch that differed by one gray level fails it.
- **Shards and order do not matter.** A test renders a dataset as one shard on 2 workers and as 2 shards (the second first) on 1 worker, and requires every array of every shard to be equal.
- **Draws are per item.** Drawing items forwards and backwards gives the same parameters; 50 items get 50 different seeds; another spec seed changes them.
- **Stops leave nothing half done.** A past deadline renders nothing (exit 75); `--max-items` stops after that many; a shard folder with no record is rendered again; `verify` fails when a record and its shard disagree.
- **The noink twin differs only by ink.** With the ink writer on and `noink_twin`, the shard holds ink truth and a CT that differs from the twin's.

Validation scope: software correctness and throughput only. simfarm adds no physics; the realism of what it renders is scrollsim2's, which is not yet calibrated against real CT. The throughput numbers are one 4-core cloud container and the HF Jobs prices that `hf jobs hardware` listed on 25 Nov 2026; no HF Job was run for this page.

Claim label: Model output (synthetic data) for every array it writes; Sourced fact for the HF Jobs flavor list and prices (`hf jobs hardware`, 25 Nov 2026).

## Commands and options

### `python -m kit simfarm plan`

```
usage: python -m kit simfarm plan [-h] spec [spec ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `spec` | required | one or more spec JSON files (Inputs), then OUT, the dataset folder (created). One spec into a folder without groups plans a single dataset as before; several specs, a file holding a `specs` list, or a folder that already has groups plan one group per spec (Groups) |

### `python -m kit simfarm ablate`

```
usage: python -m kit simfarm ablate [-h] --off OFF spec out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `spec` | required | a spec JSON file (Inputs) without `off` |
| `out` | required | the dataset folder (created): a grouped dataset of `full` and one `off-STAGE` group per stage |
| `--off OFF` | required | comma-separated stages from `STAGES` (Ablations), for example `noise,blur,crush` |

Plans only; `run OUT` renders every variant and `index OUT` writes the card. Prints `tool`, `out`, `groups`, `planned` and `variants` (each `group`, `off` and `note`).

### `python -m kit simfarm estimate`

```
usage: python -m kit simfarm estimate [-h] [--workers WORKERS] [--hours HOURS]
                                      spec [spec ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `spec` | required | one or more spec JSON files (or a `specs` file); with several, one estimate per group and the total |
| `--workers WORKERS` | `none`: the CPU count, at most 16 | cores to divide the time by; default the CPU count, at most 16 |
| `--hours HOURS` | none | also print how many jobs of WORKERS cores finish in HOURS |

With numba installed, patches render through [simjit](simjit.md)'s compiled kernels (the same bytes, about 1.5 times faster per item in the [record](../evidence/2026-12-05-simjit/README.md)); the estimate times that path and reports `jit` true. `KIT_SIM_JIT=0` times the numpy path.

### `python -m kit simfarm run`

```
usage: python -m kit simfarm run [-h] [--shard SHARD] [--workers WORKERS]
                                 [--max-items MAX_ITEMS]
                                 out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | a planned dataset folder |
| `--shard SHARD` | `auto` | `I/N` (0-based) or `auto`: the batch system's array index, else 0/1 |
| `--workers WORKERS` | `none`: the CPU count, at most 16 | items at once (one process each); for the scrolls kind, block workers of the one make; default the CPU count, at most 16 |
| `--max-items MAX_ITEMS` | none | stop after this many items (exit 75) |

### `python -m kit simfarm status`

```
usage: python -m kit simfarm status [-h] [--workers WORKERS] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the dataset folder |
| `--workers WORKERS` | `1` | cores for `wall_seconds_left_at_workers` |

### `python -m kit simfarm verify`

```
usage: python -m kit simfarm verify [-h] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the dataset folder |

### `python -m kit simfarm index`

```
usage: python -m kit simfarm index [-h] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the dataset folder |

### `python -m kit simfarm merge`

```
usage: python -m kit simfarm merge [-h] [--link] src [src ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `src` | required | one or more finished datasets, then OUT, a new folder |
| `--link` | off | hard-link the shard files instead of copying them (same file system only) |

### `python -m kit simfarm preview`

```
usage: python -m kit simfarm preview [-h] [--n N] [--size SIZE] spec [spec ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `spec` | required | one or more spec files (as `plan` takes them), then OUT, the folder for `preview.png` and `preview.json` |
| `--n N` | `4` | items per group |
| `--size SIZE` | `64` | the preview patch's edge, voxels (a scrolls spec previews as patches of this size) |

### `python -m kit simfarm hist`

```
usage: python -m kit simfarm hist [-h] [--group GROUP] [--split SPLIT] [--ref REF] [--path PATH] [--rows ROWS]
                                  [--seed SEED] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | a finished dataset |
| `--group GROUP` | `none`: every group | one group |
| `--split SPLIT` | `none`: every split | one split |
| `--ref REF` | none | a zarr volume (a group's level `0`, or an array) whose gray-value histogram is overlaid and compared |
| `--path PATH` | `none`: `OUT/hist.json` | where the JSON goes; the PNG goes beside it |
| `--rows ROWS` | `2000` | rows read for the gray-value and turn histograms (a seeded sample) |
| `--seed SEED` | `0` | the sample's seed |

### `python -m kit simfarm stats`

```
usage: python -m kit simfarm stats [-h] [--group GROUP] [--split SPLIT] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | a finished dataset |
| `--group GROUP` | `none`: every group | one group |
| `--split SPLIT` | `none`: every split | one split |

Per group and split, n, mean and the 5th, 50th and 95th percentiles of sheet share, windings, pressed share (per patch) and voxel size (per item), from the records; no array is read.

### `python -m kit simfarm jobs`

```
usage: python -m kit simfarm jobs [-h] --jobs JOBS [--flavor FLAVOR]
                                  [--timeout TIMEOUT] [--workers WORKERS]
                                  [--image IMAGE] [--repo REPO] [--ref REF]
                                  [--volume VOLUME] [--mount MOUNT]
                                  out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the dataset folder, inside the mounted storage when `--volume` is set |
| `--jobs JOBS` | required | number of Jobs, one shard each |
| `--flavor FLAVOR` | `cpu-upgrade` | HF Jobs hardware; `cpu-upgrade` is 8 vCPU, 32 GB at 0.03 USD an hour (`hf jobs hardware`, 25 Nov 2026) |
| `--timeout TIMEOUT` | `30m` | each Job's timeout; the deadline counts from the Job's start |
| `--workers WORKERS` | none | workers per Job; default the flavor's vCPU count |
| `--image IMAGE` | `python:3.12` | the Docker image; it needs git and pip |
| `--repo REPO` | `https://github.com/ChaseHendrick/Scrolls` | the repository the Job clones |
| `--ref REF` | `main` | the branch or tag it clones |
| `--volume VOLUME` | none | storage `hf jobs run -v` can mount (such as your own Hugging Face bucket), mounted read-write for the output |
| `--mount MOUNT` | `/out` | where it is mounted |

### `python scripts/simfarm/quant_bench.py`

```
usage: quant_bench.py [-h] --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out OUT` | required | where the benchmark's JSON record goes |

Renders the same 16 synthetic patches in five layouts (Storage quantization) and records bytes per patch and read rate.

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_SIMFARM_TMP` | the system temp folder | where each shard is written before it is copied into OUT; use a local disk when OUT is a network mount |
| `KIT_JOB_DEADLINE` | none | epoch second the job's timeout ends; `run` starts no item that the slowest so far would not finish by then, less `KIT_JOB_SPARE_S` |
| `KIT_JOB_SPARE_S` | 180 | seconds kept spare before the deadline |
| `SLURM_ARRAY_TASK_ID`, `SLURM_ARRAY_TASK_COUNT`, `KIT_SHARD`, `KIT_SHARDS`, `JOB_COMPLETION_INDEX` | none | read by `--shard auto` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `load_spec(spec)` | the checked spec dict, defaults filled | `FarmError` | SPEC is a dict or a path to a JSON file; it draws item 0 to refuse a bad scrollsim2 parameter early |
| `spec_sha(s)` | str | | SHA-256 of a spec, leaving out fields added after the first public release (`LATER_FIELDS`) while they hold their default, so a dataset planned by earlier code still resumes, indexes and loads. Resume it with the scrollsim2 code it was planned with (`scrollsim2_code_sha256` in the manifest): `run` does not check |
| `get_item(man, i)` | dict | `FarmError` when I lies outside the plan | Item I from a listed manifest, or drawn from the spec for a streamed plan; the same dict either way |
| `pack_size(man)` | int | | Items per shard file (`pack`, 1 by default) |
| `n_units(man)` | int | | Shard files in the dataset: one per item, or one per `pack` items |
| `unit_id(man, u)` | str | | The file name stem of unit U (the item id with `pack` 1, else `pNNNNNN`) |
| `unit_items(man, u)` | list of dict | | The items unit U holds, in order |
| `shard_units(man, i, n)` | range | | The units of shard I of N: every Nth unit from I |
| `is_unit_done(out, man, u)` | bool | | True once unit U's data and its record are both written |
| `render_item(s, it, progress=None)` | (arrays, record) | `FarmError` | A patches or hardcases item's arrays and record, not yet written |
| `do_unit(out, man, u, workers=1, environ=None, progress=None)` | record | `FarmError` | Renders unit U: one item, or a pack rendered item by item from each item's own seed, rows concatenated in item order |
| `draw(spec, i)` | dict, item i's scrollsim2 parameters (the OVER of `scrollsim2.params`) | `FarmError` | `set`, then `vary` from the item's own stream (keys in sorted order), then `seed` from `item_seed` unless fixed |
| `item_seed(spec_seed, i)` | int, 0 to 2^31 - 1 | nothing | SHA-256 of the spec seed and the index |
| `item_id(i)` | str, `i000123` | nothing | the shard name |
| `plan(spec, out)` | dict: `out`, `items`, `kind`, `planned` (`new` or `already`) | `FarmError` | refuses another spec or other scrollsim2 code in the same OUT |
| `merge(srcs, out, link=False)` | dict: `groups`, `linked`, `scrollsim2_code_sha256` | `FarmError` on a non-empty OUT, a source that is not a dataset, a repeated or bad group name, mixed scrollsim2 code, or an unfinished group | copies (or links) each group's folder into OUT/groups/NAME and writes groups.json |
| `plan_any(specs, out)` | dict | `FarmError` | what the `plan` command runs: `plan` for one spec into a folder without groups, else `plan_groups` |
| `ablation_specs(spec, off, root=None)` | list of (group name, spec) | `FarmError` on no stage, an unknown or repeated stage, a hardcases spec, a spec that already has `off`, or `ink` with `noink_twin` | `full` and one `off-STAGE` spec per stage in OFF (a list or comma-separated string) |
| `ablate(spec, out, off, root=None)` | dict as `plan_groups`, plus `variants` | as `ablation_specs` and `plan_groups` | plans the ablation as a grouped dataset in OUT; `STAGES` maps each stage to the scrollsim2 parameters it sets, `STAGE_NOTES` describes it |
| `plan_groups(specs, out)` | dict: `out`, `groups` (each with `planned`), `planned` | `FarmError` on a changed spec under a known name, or a folder holding a single-spec dataset | one group per spec in `OUT/groups/NAME/`, listed in `OUT/groups.json` |
| `resolve_extends(spec, root='.')` | dict | `FarmError` on a cycle or an unreadable base | the spec with its `extends` chain applied |
| `expand_specs(specs)` | list of (name, spec) | `FarmError` on a bad or repeated name, or a `specs` file with other fields | a file's group is its stem, a dict's its `name`; a `specs` list expands to its entries, a `grid` to one spec per combination, `extends` resolved |
| `is_grouped(out)`, `load_groups(out)`, `group_names(out)`, `group_dir(out, name)` | bool, dict, list, Path | `FarmError` for a missing or other-schema groups.json | the groups of a grouped dataset |
| `estimate_many(specs, workers=1, hours=None)` | dict: `groups` (each an `estimate`) and totals | `FarmError` | the `estimate` command with several specs |
| `load_manifest(out)` | the manifest dict | `FarmError` | refuses another schema |
| `code_sha256()` | str | nothing | SHA-256 of `kit/simfarm.py` |
| `parse_shard(text, environ=None)` | (i, n) | `FarmError` | `I/N` or `auto` (SLURM, `KIT_SHARD`/`KIT_SHARDS`, `JOB_COMPLETION_INDEX`/`KIT_SHARDS`; else 0/1) |
| `shard_items(man, i, n)` | list of manifest items | nothing | every Nth item from I |
| `is_done(out, man, it)` | bool | nothing | record and data on disk; scrolls: `truth.json` complete |
| `render_patches(spec, it, progress=None)` | (arrays dict, rows list, info dict) | `FarmError`, `scrollsim2.SimError` | no file written |
| `do_item(out, man, it, workers=1, environ=None, progress=None)` | the item's record | as above | writes one shard, or one scroll |
| `run(out, shard='auto', workers=1, max_items=None, environ=None, progress=print)` | the run summary (Outputs) | `FarmError` | failed items are listed, not raised |
| `status(out, workers=1)` | dict (Outputs) | `FarmError` | read-only |
| `verify(out)` | dict: `checked`, `bad`, `ok` | `FarmError` | read-only |
| `open_shard(out, iid, fmt)` | dict of zarr arrays (read on slicing) or numpy arrays | zarr or numpy errors | |
| `Patches(out, arrays=None, group=None, split=None, raw=False)` | a sequence; `ds[i]` is a dict of numpy arrays plus `item`, `row`, `origin` (and `group` in a grouped dataset, whose item ids read GROUP/ID; `split` when the spec has one) | `FarmError` for the scrolls kind, an unknown group or split, or `group` or `split` on a dataset without them | shards open lazily, once per process; works as a PyTorch Dataset; `ds.sampler(weights, num_samples, seed)` gives a MixSampler; quantized arrays come back dequantized unless `raw` |
| `preview(specs, out, n=4, size=64, progress=None)` (in `kit.simfarm_viz`) | dict: `groups` (items, seconds), `png` | `FarmError` as `plan` | renders N small items per spec and writes `preview.png` (a CT slice per item with its labels outlined, and the group's gray-value histogram) and `preview.json`; plans nothing |
| `stats(out, group=None, split=None)` (in `kit.simfarm_viz`) | dict: `rows` (group, split, field, n, mean, p5, p50, p95) | `FarmError` for an unknown group | from the records only |
| `stats_table(st)` (in `kit.simfarm_viz`) | Markdown lines | | the card's Stats table |
| `stats_png(out, path, group=None, split=None)` (in `kit.simfarm_viz`) | the PNG path, or None without Pillow | | the card's `stats.png` |
| `gray_panel(out, path, rows=200, seed=0)` (in `kit.simfarm_viz`) | (PNG path or None without Pillow, table lines) | | the card's gray-value panel: `hist`'s CT gray-value histogram of a seeded sample of ROWS rows per group and split as `gray.png`, and a table of rows sampled, mean and 1st, 50th and 99th percentiles; (None, []) when no row holds a CT |
| `hist(out, group=None, split=None, ref=None, path=None, rows=2000, seed=0)` (in `kit.simfarm_viz`) | dict: per group and split `gray`, `sheet_share`, `windings`, `pressed_share`, `turn` histograms and `vs_ref`; `ref`; `png` | `FarmError` for an unknown group or a bad reference | writes JSON and a PNG |
| `collect(out, group=None, split=None)` (in `kit.simfarm_viz`) | dict {(group, split): {field: values}} | `FarmError` for an unknown group | the values behind stats and hist |
| `summarize(vals)` (in `kit.simfarm_viz`) | dict: n, mean, p5, p50, p95 | | |
| `hist_counts(vals, bins, lo=None, hi=None)` (in `kit.simfarm_viz`) | dict: edges, counts, n | | finite values only |
| `ref_gray(path, blocks=8, size=64, seed=0)` (in `kit.simfarm_viz`) | (uint8 array, note) | `FarmError` for a group without arrays or a volume that is not 3D | seeded SIZE^3 blocks of a zarr volume; other dtypes scaled by the sample's 0.1 to 99.9 percentiles, and the note says so |
| `gray_distance(a, b)` (in `kit.simfarm_viz`) | dict: `wasserstein_gray_levels`, `ks` | | 1D Wasserstein distance and Kolmogorov-Smirnov statistic of two uint8 samples |
| `draw_panel(series, title, w=360, h=200)` (in `kit.simfarm_viz`) | PIL image | | normalized step outlines, one color per series |
| `grid_image(panels, cols, title=None)` (in `kit.simfarm_viz`) | PIL image | | panels in a grid |
| `MixSampler(ds, weights=None, num_samples=None, seed=0)` | an iterable of row indices with `len` and `set_epoch` | `FarmError` on unknown groups, negative or all-zero weights, a weighted group without rows, or weights on a dataset without groups | draws a group by weight, then a row of it uniformly, with replacement; a DataLoader takes it as `sampler=` |
| `quantize(arrays, q)` | (stored arrays, info) | `FarmError` for a setting that does not fit the array | the spec's `quant` without `zarr`; info says how to read each array back |
| `dequantize(name, a, info)` | array | | reads one stored array back to its rendered dtype; unchanged without an info entry |
| `zarr_v3()` | bool | | True when zarr 3 or later is installed |
| `split_of(spec, i)` | str or None | | item I's split: a hashed uniform draw of the spec's seed and I, cut at the shares in name order |
| `index(out)` | dict: `rows`, `arrays` | `FarmError` | writes `dataset.jsonl` and `README.md` |
| `estimate(spec, workers=1, hours=None, progress=print)` | dict (Outputs) | `FarmError` | renders item 0 (at most 4 patches) in a temp folder |
| `jobs(out, n, flavor='cpu-upgrade', timeout='30m', workers=None, image='python:3.12', repo=..., ref='main', volume=None, mount='/out')` | list of str | `FarmError` for a bad timeout | prints nothing, runs nothing |
| `build_parser(ap)`, `cmd(a)`, `main(argv=None)` | parser; exit code | nothing | the command line |
| `FarmError` | | | a `ValueError`; every refusal |

## Inputs

The spec, a JSON object. Every field is optional; unknown fields are refused.

| Field | Default | Meaning |
| --- | --- | --- |
| `name` | `scrollsim-dataset` | the dataset's name, used in the card |
| `kind` | `patches` | `patches`, `scrolls` or `hardcases` |
| `items` | 1 | number of items (scrolls built; shards written) |
| `seed` | 0 | the spec's seed; every item's draws and seed come from it and the item's index |
| `preset` | `""` | a scrollsim2 preset (`smoke`, `pilot`) applied before `set` |
| `set` | `{}` | scrollsim2 parameters held fixed (any key of `python -m kit.scrollsim2`'s `--set`, including `scan`) |
| `vary` | `{}` | scrollsim2 parameters drawn per item: `{"uniform": [lo, hi]}`, `{"loguniform": [lo, hi]}` (lo above 0), `{"int": [lo, hi]}` (both included), `{"normal": [mean, sd]}` or `[mean, sd, lo, hi]` (clipped), `{"choice": [a, b, ...]}` |
| `format` | `zarr` | shard format: `zarr` (format 2, one chunk per row) or `npz` |
| `pack` | 1 | items per shard file: 1 writes one file and record per item (as before); K writes one file `shards/pNNNNNN.*` and one record per K items, rows in item order (not for the scrolls kind) |
| `plan` | `list` | `list`: `manifest.json` holds every item's parameters; `streamed`: it holds the spec only (a few KB at any item count), items are drawn from the spec when rendered, and `plan` checks 64 of them |
| `off` | `[]` | ablation: stages from `STAGES` switched off in every item, applied after `set` and `vary`, so seeds and draws stay matched (Ablations); `ablate` writes it; not for the hardcases kind |
| `split` | `{}` | `{"train": 0.8, "val": 0.1, "test": 0.1}`: each item, a whole scroll, falls in one split (names: a letter, then letters, digits, `_` or `-`; shares add up to 1), fixed by the seed; empty: no split |
| `quant` | `{}` | storage quantization per array and the zarr layout (Storage quantization); empty: arrays stored as rendered |
| `license` | `cc-by-4.0` | the card's license; must name NC when a texture library (cut from CC BY-NC open-data CT) is used |
| `patch.size` | `[64, 64, 64]` | patch size, one number or z, y, x, voxels (8 or more) |
| `patch.per_item` | 16 | patches per item |
| `patch.truth` | `[]` | extra truth: `contact`, `uvw` |
| `patch.min_sheet` | 0.05 | share of labeled voxels a render must reach; below it the box is drawn again |
| `patch.max_tries` | 4 | renders per kept box at most; the fullest is kept and flagged `below_min_sheet` |
| `patch.group` | 1 | G: each render is G x G x G adjacent patches |
| `patch.noink_twin` | false | also store `ct_noink`, the noink twin's CT (needs the ink writer on) |
| `scroll.block`, `chunk`, `levels`, `surfaces`, `truth` | 128, 64, 2, false, `[]` | `scrollsim2 make`'s options for the scrolls kind |
| `hardcases.per_item`, `size`, `side`, `kinds` | 200, 256, 0.3, `[]` | `hardcases tiles` options; tiles are numbered from item index times per_item |

The scrollsim2 parameters and their units are on the [scrollsim2 page](scrollsim2.md#inputs).

## Outputs

`run` prints one JSON line:

| Field | Type | Meaning |
| --- | --- | --- |
| `shard` | str | `I/N` |
| `items_in_shard` | int | items this shard owns |
| `rendered` | int | items finished in this run |
| `failed` | list | `{id, error}` for each item that raised |
| `left` | int | items of the shard still not done |
| `stopped` | str or null | `deadline` or `max_items` |
| `complete` | bool | the shard is done |
| `seconds` | float | wall time |

`status`: `items`, `done`, `left`, `rows` (patches or tiles written), `core_seconds` (sum of item times), `seconds_per_item`, `core_seconds_left`, `wall_seconds_left_at_workers`. `estimate`: `seconds_per_item_one_core`, `core_seconds`, `wall_seconds_at_workers`, `peak_rss_mb` (one item's process), and for patches `seconds_init`, `seconds_per_patch`, `patches`; with `--hours`, `jobs_for_hours`.

Each shard holds its arrays with rows along the first axis: `ct` (uint8), `labels` (uint16, winding plus 1, 0 air), `contact` (uint8: 0 air, 1 apart, 2 pressed), `u`, `v`, `w` (float32 voxels, NaN off the sheet), `ink` (uint8) and `ct_noink` (uint8) as asked; hardcases shards hold the [hardcases](hardcases.md#outputs) arrays. The record `shards/ID.json` has the item's parameters (`over`), one row per patch (`row`, `origin` z, y, x in the item's scroll, `size`, `sheet_share`, `windings`, `pressed_share`, `seconds`, `below_min_sheet`), and `seconds_init`, `seconds`, `renders`, `probes`, `halo`, `turns`, `shape`, `voxel_um`. `manifest.json` has the spec, its SHA-256, both code SHA-256s and, for a listed plan, every item's parameters. A packed record (`shards/pNNNNNN.json`) lists its `items`, their rows (each with `item`, `item_index` and `item_row` besides the fields above) and `per_item` (each item's parameters and timings). With `--truth` kinds beyond contact and uvw (such as `turn` and `kolle` once scrollsim2 has them), patches carry every truth array scrollsim2's `truth_block` returns.

| Exit code | Meaning |
| --- | --- |
| `0` | done: `run` finished its shard, `verify` found nothing wrong |
| `1` | `run` had failed items (listed), or `verify` found a bad shard |
| `2` | refused (`kit.simfarm: ...`) |
| `75` | `run` stopped early (deadline or `--max-items`) with items left: run it again |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `off lists stages from: STAGES` | `off` is not a list of known stages | use names from `STAGES` |
| `off switches scrollsim2 stages; the hardcases kind draws its own layouts` | `off` or `ablate` on a hardcases spec | ablate a patches or scrolls spec |
| `ablate needs at least one stage: --off noise,blur,...` | an empty `--off` | name one or more stages |
| `unknown stage STAGE; stages: ...` | a stage not in `STAGES` | check the list |
| `a stage is named twice in --off` | a repeated stage | name each once |
| `the spec already switches stages off (off); ablate starts from a full spec` | the spec has `off` | remove `off` from the spec |
| `the ink stage cannot be switched off with noink_twin on (the twin needs ink)` | `--off ink` with `noink_twin` | turn `noink_twin` off in the spec |
| `quant is {array: setting, ..., "zarr": {...}}`, `quant zarr takes shard, codec, level and bitshuffle`, `quant zarr needs format zarr`, `quant zarr codec is zstd, lz4 or zlib` | a malformed `quant` or zarr layout | fix the setting |
| `quant X: {"int16": STEP} or {"int32": STEP} with STEP above 0`, `quant X: one of {int16: STEP}, {int32: STEP}, float16, float32, smallest, bitpack` | a bad setting for one array | use one of the listed settings |
| `quant X: int16 with a step is for float arrays; X is uint16`, `quant X: float16 is for float arrays; X is ...`, `quant X: smallest is for integer arrays; X is ...`, `quant X: smallest stores unsigned values; X has negative ones`, `quant X: bitpack is for 0/1 arrays` | a setting that does not fit the array's values | pick the setting for that array's kind |
| `OUT exists and is not empty; merge into a new folder` | a merge into a used folder | pick a new folder |
| `SRC: no manifest.json or groups.json; not a simfarm dataset` | a merge source that is not a dataset | point at a dataset folder |
| `group names [...] appear in more than one source; rename a source folder or group first`, `group names [...]: letters, digits and _ . = , + - only` | two sources share a group name, or a folder name is not a safe group name | rename one |
| `the sources were made with different scrollsim2 code; their items would not match a rebuild` | sources from different ScrollSim versions | rebuild one with the same code |
| `groups [...] are not finished; run them first` | a source with items left | `run` it to the end |
| `merge takes one or more datasets, then OUT` | `merge` with one argument | give the sources and the folder |
| `OUT has no groups; drop --group` | `hist` or `stats` with a group on a dataset without groups | drop `--group` |
| `REF: a zarr group with no arrays`, `REF: a 3D volume is needed, this array has N dimensions` | a reference that is not a volume | point at the level-0 array of a volume |
| `preview takes one or more spec files, then OUT` | `preview` with one argument | give the spec(s) and the folder |
| `split is {name: share, ...}, such as {"train": 0.8, "val": 0.1, "test": 0.1}`, `split name 'X': a letter, then letters, digits, _ or -`, `split X: a share of 0 or more`, `split shares add up to 1` | a malformed split | fix the split |
| `OUT has no split; drop split=`, `no split [...] in OUT; splits: [...]` | `Patches(split=...)` on a dataset without that split | use a planned split name |
| `the sampler needs rows and num_samples of 1 or more`, `weights name groups; this dataset has none`, `weights name groups [...] not in this dataset; groups: [...]`, `weights are 0 or more`, `groups [...] have weight but no rows`, `at least one weight above 0` | a sampler that cannot draw | fix the weights or render the group first |
| `extends cycle through PATH`, `extends FILE: ...`, `extends FILE: a base is one spec, without specs or grid` | a base that extends itself, cannot be read, or is not one spec | fix the chain |
| ``a grid makes one group per combination: plan it with `simfarm plan SPEC OUT` (groups)``, ``a specs file lists several specs: plan it with `simfarm plan SPECS OUT` (groups)`` | a grid or specs file given where one spec is needed | plan it as groups |
| `grid is {key: [value, ...], ...} with at least one key and one value each` | an empty or malformed grid | list each key's values |
| `OUT: no groups.json (...)`, `OUT: groups.json schema N, this code reads M` | a missing or other-version groups file | plan the groups again, or use the matching code |
| `OUT holds a single-spec dataset; plan the groups into a new folder` | several specs into a folder planned with one | plan the groups into a new folder |
| `group name 'X': letters, digits and _ . = , + - only, starting with a letter or digit` | a group name that is not a safe folder name | rename the file or set `name` |
| `two specs share the group name 'X'; give them different file names or `name`s` | two specs map to one group | rename one |
| `group 'X' in OUT holds another spec; give the new spec another name` | a changed spec under a known group name | give it a new name (a new group) or plan into a new folder |
| ``a specs file holds `specs`, a non-empty list (and optionally `name`), nothing else`` | a `specs` file with other fields | move the other fields into the specs it lists |
| `no group [...] in OUT; groups: [...]`, `OUT has no groups; drop group=` | `Patches(group=...)` with an unknown group, or on a dataset without groups | use a listed name, or drop `group` |
| `plan takes one or more spec files, then OUT` | `plan` with one argument | give the spec(s) and the folder |
| `pack is a whole number of 1 or more` | a bad `pack` | set 1 or more |
| `plan is one of list, streamed` | a bad `plan` | `list` (every item in the manifest) or `streamed` (the spec only) |
| `the scrolls kind writes one folder per item; pack must be 1` | `pack` above 1 with the scrolls kind | leave `pack` at 1 |
| `item I is outside 0 to N` | an item index beyond the plan | ask for 0 to items minus 1 |
| `ID: arrays [...] differ from the pack's [...]; items that vary the ink writer or the twin cannot share a pack` | a pack mixes items with and without ink or the twin | keep the ink writer and twin fixed in `set`, or use `pack` 1 |
| `unknown spec field(s)...; known:...` | a typo or a field from another version | use the fields under Inputs |
| `kind is one of...` | an unknown kind | `patches`, `scrolls` or `hardcases` |
| `format is one of...` | an unknown format | `zarr` or `npz` |
| `items is a whole number of 1 or more` | items missing its number | give an integer |
| `seed is a whole number of 0 or more` | a negative or non-integer seed | give an integer of 0 or more |
| `patch size is one size or three sizes (z, y, x) of 8 voxels or more` | a bad size | one number or three, each 8 or more |
| `patch per_item, max_tries and group are 1 or more` | a zero | raise it |
| `patch min_sheet lies in 0 to 1` | out of range | a share, such as 0.05 |
| `the scrolls kind writes OME-Zarr only` | `format` npz with scrolls | drop `format` |
| `vary applies to scrollsim2 parameters; the hardcases kind draws its own layouts` | `vary` with hardcases | use `hardcases.kinds` |
| `a texture library is cut from real CT; open-data scans are CC BY-NC 4.0, so set license to cc-by-nc-4.0` | `library` set without an NC license | set `license` to `cc-by-nc-4.0` |
| `vary...: one of {...: ...}` | an unknown distribution | one of uniform, loguniform, int, normal, choice |
| `vary...: choice takes a list of values` | an empty or non-list choice | give a list |
| `vary...:...takes [low, high] (normal: [mean, sd] or [mean, sd, low, high])` | wrong numbers | as the message says |
| `vary...:...takes [low, high] with low <= high` | reversed bounds | swap them |
| `vary...: loguniform needs low above 0` | low of 0 or less | raise it |
| `vary...: normal needs sd 0 or more` | negative sd | fix it |
| `item N: ...` | scrollsim2 refused item N's drawn parameters (an unknown key, or pitch not above thick) | narrow the `vary` ranges |
| `...holds another spec; plan into a new folder` | OUT was planned with another spec | use a new OUT |
| `...was planned with other scrollsim2 code; its items would not match` | the code changed since `plan` | finish the dataset with the old code, or plan a new OUT |
| `...: no manifest (...); run plan first` | `run` before `plan` | run `plan` |
| `...: manifest schema..., this code reads...` | a manifest from another simfarm version | use that version |
| `no box of...voxels reaches the sheet in...draws; shrink the patch or raise the scroll's shape` | the patch is large against the roll | smaller patches, or a larger `shape` |
| `...: patch size...times group...exceeds the scroll shape...` | the box does not fit | smaller `size` or `group` |
| `noink_twin needs the ink writer on (ink_um or ink_depth_um above 0)` | twin without ink | turn the ink writer on |
| `...: copy did not land` | a write to a network mount lost a file | run again; the shard is redone |
| `--shard is I/N (0-based I) or auto`, `--shard I/N needs 0 <= I < N` | a bad shard | `0/4` is the first of four |
| `--timeout is a number with s, m, h or d` | a bad `jobs --timeout` | such as `30m` |
| `Patches reads the patches and hardcases kinds; open a scroll with zarr` | `Patches` on a scrolls dataset | open `scrolls/ID/ct.zarr` with zarr |
| `kit.simfarm: ...` | any refusal above, printed with exit 2 | read the rest of the line |
| a `failed` entry in `run`'s output, exit 1 | an item raised (its error is listed) | fix the cause and run again; finished items are kept |

## How it works

`plan` checks the spec, draws every item's parameters with `numpy.random.default_rng([seed, i, 11])` over the `vary` keys in sorted order, adds a seed from a SHA-256 of the spec seed and the index, checks each item against `scrollsim2.params`, and writes the manifest. `run` takes the shard's items that are not done and runs up to `--workers` of them at once, each in its own spawned process (a scrolls item runs alone with `--workers` block workers inside `scrollsim2 make`). A patches item builds `scrollsim2.Scroll2` from its parameters, then for each render draws an origin from `default_rng([seed, i, 23])`, skips it when `block_is_air` says no sheet can reach the box with its halo, and redraws it when the exact labels on a grid of every max(2, span/8) voxels hold less than `min_sheet` (up to 64 cheap draws). It then calls `scan_block` (CT, labels, ink) and `truth_block` (contact, u, v, w), the functions `make` writes its volumes with, so a patch is the same crop of a full make. With `group` G the box is G patches per axis and is cut into G^3 rows. The shard is written in a temp folder, copied into OUT with a size check of every file, and its record is written last; `is_done` needs both.

## Cost and time

Measured 25 Nov 2026 in a 4-core cloud container, `run --workers 4`: 4 items of a 256 x 768 x 768 scroll each (pitch 11 to 17, contact share 0.2 to 0.7, seed 77), 8 patches of 64^3 per item with contact and u, v, w truth, 32 patches per arm. Core seconds are the sum of item times from `status`, including about 4 s per item to build the geometry and textures.

| Scan model | Halo (voxels) | `group` 1: core s per patch | `group` 2: core s per patch | Patches per hour on 4 cores, `group` 2 |
| --- | --- | --- | --- | --- |
| none | 6 | 1.74 | 1.59 | 8,056 |
| `lab` | 18 | 13.82 | 8.69 | 1,602 |
| `synchrotron` | 31 | 27.01 | 12.63 | 1,079 |

Grouping pays most where the halo is wide: 1.6 times faster under `lab` and 2.1 times under `synchrotron`. Most of the scan models' cost is `supersample` 2 (eight density samples per voxel); `--set supersample=1` trades partial volume for speed. Before the coarse-label probe, the quick start's 12 patches took 20 renders and 120 s; with it, 12 renders and 53 s.

For comparison, the same scroll rendered whole by `scrollsim2 estimate --set 'shape=[256,768,768]' --sample 2` (no truth extras): 58 sheet blocks of 72, 286 core seconds with no scan model and 5,413 with `synchrotron`. So when a training set needs a few patches per scene, the patches kind costs about 13 core seconds per scene of 8 patches instead of 286 (22 times less), and about 101 instead of 5,413 (54 times less) under `synchrotron`. Interpretation: whole volumes remain the right tool when the whole scroll is wanted.

Faster renderer (2 Dec 2026): the patches kind renders with [kit.scrollfast](scrollfast.md)'s FastScroll2, which equals scrollsim2's output bit for bit and takes the noink twin's CT from the scroll's own geometry pass (no second scroll, no second geometry pass) and renders the density on its own, smaller halo. On 128^3 patches with contact truth, ink and the noink twin (4 items, synchrotron and lab, measured 2 Dec 2026 on a 4-core container; the renderer's own public record is [scrollfast's](../evidence/2026-12-02-scrollfast-bench/README.md)): 185 core seconds per patch before, 81 after (2.3 times; lab 2.8, synchrotron 2.0), shards equal bit for bit; 59 with `group` 2, which left 10 of 32 patches under `min_sheet`. At the `cpu-upgrade` rate below that is about 0.39, 0.17 and 0.12 USD per 1,000 such patches (estimate, counting 8 vCPU as 4 container cores).

Hugging Face Jobs (`hf jobs hardware`, 25 Nov 2026): `cpu-upgrade` is 8 vCPU and 32 GB for 0.03 USD an hour, `cpu-xl` 16 vCPU for 1.00 USD, `cpu-performance` 32 vCPU for 1.90 USD, so `cpu-upgrade` is the cheapest per core by far. Untested idea: if an 8 vCPU Job runs at least as fast as this 4-core container, a million plain 64^3 patches is about 125 Job-hours, under 4 USD; no Job has been timed yet. Each item's process peaked at about 420 MB here (256 x 768 x 768); a `pilot`-size scroll needs about 5.3 GB per process, so fit `--workers` to memory.

## Groups

One dataset can hold several specs: `python -m kit simfarm plan crushed.json round.json tiles.json OUT` (or one file `{"specs": ["crushed.json", {...}, ...]}`, with paths relative to it) plans one named group per spec. A file's group is named after its stem, a dict after its `name`, a `specs` entry without a name STEM-K.

- Each group is a normal dataset in `OUT/groups/NAME/` with its own manifest, seed stream and shards, so a group's items equal its spec planned alone, bit for bit (tested), whatever else the dataset holds. `OUT/groups.json` lists the groups with each spec's SHA-256.
- Planning the same set again is a no-op. Planning with a new spec appends its group and leaves the others untouched; a changed spec under a known name is refused, as is a grouped plan into a folder that holds a single-spec dataset.
- `run`, `status`, `verify`, `index` and `jobs` take the grouped OUT as they take any other: `run` works through the groups in order with the same `--shard` of each, and `--max-items` and the job deadline count across groups. `estimate` with several specs reports each group and the total.
- `index` writes `dataset.jsonl` over every group (each row with `group`, an item id `GROUP/ID` that is unique across groups, and its shard path from OUT) and a card with one line per group. `Patches(OUT)` reads every group; `Patches(OUT, group="crushed")` (or a list of names) reads only those.

### Base specs and grids

- **`extends`**: `{"extends": "base.json", "items": 5000, "set": {"warp": 2.0}}` takes `base.json` (a path relative to the file that names it; a base may itself extend another) and applies only what differs: `set`, `vary`, `patch`, `scroll` and `hardcases` merge key by key, every other field replaces. It is resolved at plan time, so the manifest stores the whole resolved spec and its SHA-256 (tested equal to writing the merged spec out by hand); a cycle is refused.
- **`grid`**: `{"grid": {"pitch": [12, 16], "preset": ["", "crushed"]}}` makes one group per combination of the listed scrollsim2 parameters (or `preset`), named `NAME-pitch=12,preset=none` and so on. A gridded key is set and leaves `vary`. Every combination keeps the spec's `seed`, so its items have the same scroll seeds and draws as the other combinations' and differ only in the gridded values (tested), which makes a sweep a matched comparison. A grid is planned as groups (`plan SPEC OUT`); `extends` and `grid` work inside a `specs` list too.

### Splits and mixing

- **`split`**: `{"split": {"train": 0.8, "val": 0.1, "test": 0.1}}` puts each item, a whole scroll, in one split, so patches of one scroll never straddle train and test. The split is a hashed draw of the spec's seed and the item index, independent of the item's parameters and patches: adding a split changes no data (tested), and the shares hold on average, not exactly (within 1.5 points over 20,000 items, tested). `dataset.jsonl` rows carry `split`, the card counts planned items per split, and `Patches(OUT, split="val")` (or a list) keeps those rows only.
- **Mixing**: `ds.sampler({"crushed": 3, "round": 1}, num_samples=N, seed=0)` draws a group by weight, then a row of that group uniformly, so proportions change without replanning; `DataLoader(ds, sampler=...)` takes it. Groups left out of the weights get none; each pass is fixed by the seed and `set_epoch`.

### Look before and after a run

- **`preview SPEC... OUT --n 4`** renders a few small items per spec (a scrolls spec previews as small patches) and writes `preview.png`: one row per group, a CT slice per item with its exact labels outlined, and the group's gray-value histogram. It plans nothing, so a spec can be checked by eye in seconds before a big run.
- **Card stats.** `index` adds a Stats section to the dataset card: per group and split, n, mean and the 5th, 50th and 95th percentiles of sheet share, windings, pressed share (per patch) and voxel size (per item), read from the records, plus `stats.png`. `stats OUT` prints the same as JSON. Below it, Gray values: the CT gray-value histogram `hist` draws, from a seeded sample of 200 rows per group and split (`gray.png`), with each series' mean and 1st, 50th and 99th percentiles in a table (the image key for hard-case tiles).
- **`hist OUT`** writes histograms of CT gray values (a seeded sample of rows), sheet share, windings, pressed share and the turn coordinate (where the dataset holds `turn`) per group and split, as `hist.json` and `hist.png`. With `--ref VOLUME.zarr` the volume's gray-value histogram is overlaid and each group and split is compared to it by the 1D Wasserstein distance (in gray levels) and the Kolmogorov-Smirnov statistic. This compares gray-value distributions only; it is not a realism test: no simulated set passes the realism judge ([simcritic](simcritic.md)) yet. The tests use synthetic stand-in volumes: one drawn from the dataset's own gray values (the control, distance near 0) and one shifted by 30 levels.

### Ablations

`python -m kit simfarm ablate SPEC OUT --off noise,blur` plans matched variants of one spec: the group `full` (the spec as given) and one group `off-STAGE` per stage, each with that one stage switched off. Every variant has the same items, item seeds and `vary` draws, because the stage's values are set after the draws (spec `off`); so a variant differs from `full` only in what its stage controls, and with a stage that leaves the geometry alone (noise, blur, rings and the like) the patch boxes, labels and truth are the same bit for bit and only the CT changes (`tests/test_simfarm_ablate.py`). A stage that changes the geometry (crush, folds, warp) moves the sheets, so the boxes and labels differ too. The manifest of each group records `off`, the grouped card has a Switched off column, and each group's card names its stage. The stages are kit.scrollsim2's own parameter groups:

| Stage | Switches off | Sets |
| --- | --- | --- |
| `crush` | no crush: round windings (squash 1), no flat core, no folds | `squash` 1.0, `flat` 0.0, `flat_core` 0.0, `buckle` 0.0, `overturn` 0.0 |
| `folds` | no buckling or overturned folds | `buckle` 0.0, `overturn` 0.0 |
| `warp` | no smooth displacement of the roll | `warp` 0.0 |
| `contact` | no pressed interfaces (windings lie apart) | `contact_share` 0.0 |
| `delam` | no ply separation | `delam` 0.0 |
| `holes` | no missing sheet | `holes` 0.0 |
| `ends` | no sheet ends (tears) | `ends` 0.0 |
| `ripple` | no short-scale radial ripple | `wave_amp` 0.0 |
| `joins` | no kolleseis (sheet joins) and no glue | `kolle_every` 0.0, `kolle_glue` 0.0 |
| `glue` | no glue band in the joins | `kolle_glue` 0.0 |
| `debris` | no gap debris, strands or dust | `debris` 0.0, `strands` 0.0, `dust` 0.0 |
| `cracks` | no cracks | `cracks` 0.0 |
| `bubbles` | no carbonization bubbles | `bubbles` 0.0 |
| `ply_var` | no density variation between plies | `ply_var` 0.0 |
| `texture` | no fiber texture and no texture library | `fiber` 0.0, `library` "" |
| `ink` | no ink (no ink truth either) | `ink_um` 0.0, `ink_depth_um` 0.0 |
| `phase` | no phase contrast | `phase_mm` 0.0 |
| `blur` | no point spread (blur, psf_z, psf_xy 0) | `blur` 0.0, `psf_z` 0.0, `psf_xy` 0.0 |
| `edge` | no phase-edge gain | `edge` 0.0 |
| `noise` | no noise (white and banded) | `noise` 0.0, `nps` [] |
| `cupping` | no beam-hardening cupping | `cupping` 0.0 |
| `rings` | no ring artifacts | `rings` 0.0 |
| `slabs` | no acquisition slab gain steps | `slab_gain` 0.0 |
| `bias` | no slow brightness drift | `bias` 0.0 |
| `quantization` | plain rounding instead of the scanner-style quantization | `quant` 0 |

```bash
python -m kit simfarm ablate spec.json /data/abl --off noise,blur,crush
python -m kit simfarm run /data/abl --workers 4
python -m kit simfarm index /data/abl
```

Use it to measure how much a model trained or scored on the data depends on one part of the simulator; it says nothing about real scans.

### Merging datasets

`merge OUT1 OUT2 ... OUT` joins finished datasets into one grouped dataset: every group keeps its name, a dataset without groups becomes a group named after its folder, and rows are copied unchanged (tested equal to the source's). It refuses a group name that appears twice, sources made with different scrollsim2 code (their items would not match a rebuild), unfinished groups and a non-empty OUT. `--link` hard-links the shard files instead of copying them. Run `index` on the result for its card.

### Storage quantization

The spec's `quant` stores arrays smaller without changing what they mean, and the loader reads them back:

- Float arrays (`u`, `v`, `w`, `turn`, `wind`): `{"int16": STEP}` or `{"int32": STEP}` stores round(x / STEP), NaN kept as the type's smallest value; +inf and -inf are stored as NaN and counted (`inf_as_nan`). The worst-case error is half a step (plus float32 rounding of the value read back) for values within the type's range, which is plus or minus 32,767 steps for int16 (for example 32.8 turns at a step of 0.001 turns, or 327 voxels at 0.01 voxels); values beyond it are clipped and counted, and the card says how many. `"float16"` has a relative error of at most 2^-11 for magnitudes from about 6.1e-5 to 65504; smaller nonzero values lose more (`below_normal`) and larger ones become inf (`overflow`), both counted. Pick int32, or a larger step, for `u` (arc length runs to thousands of voxels) and for `turn` and `wind` on full-size scrolls (they count turns from the inner end and pass 100 on large ones).
- Integer arrays: `"smallest"` stores the smallest unsigned type that holds the array (exact), and `"bitpack"` stores a 0/1 array such as `ink` 8 voxels a byte along the last axis (exact).
- `"zarr": {"shard": true, "codec": "zstd", "level": 3, "bitshuffle": true}` writes each shard as zarr v3 with one shard per array and that codec; without zarr v3 it is written as before, and the record and card say so.
- `Patches` returns every array in its rendered dtype; `Patches(..., raw=True)` gives the stored values. The card's Storage section states each setting and its worst-case error, and `estimate` reports `bytes_per_item` as the spec stores it and unquantized.

Benchmark (`python scripts/simfarm/quant_bench.py`, 5 Dec 2026, 4-core cloud container, other work running beside it; [record](../evidence/2026-12-05-simfarm-quant/bench.json)): 16 patches of 64^3 with CT, labels, contact, u, v, w, turn, wind, kolle and ink, settings as in the record (`u` int32 and `v`, `w` int16 at 0.01 voxels; `turn`, `wind` int16 at 0.001 turns; integer arrays smallest; ink bit-packed).

| Layout | Bytes per patch | Size against the current format | Patches read per second |
| --- | --- | --- | --- |
| zarr v2, as rendered (current) | 2,199,249 | 1.0 | 98.9 |
| npz, as rendered | 2,037,552 | 0.926 | 144320.1 |
| zarr v2, quantized | 1,149,462 | 0.523 | 81.5 |
| zarr v3 sharded, zstd and bitshuffle, as rendered | 1,812,160 | 0.824 | 46.7 |
| zarr v3 sharded, zstd and bitshuffle, quantized | 704,026 | 0.32 | 50.8 |

Reading: quantization halves a patch, and with zarr v3, zstd and bitshuffle it takes a third of the current size; reading a row from the sharded layout is about half as fast here, because each read decodes inside the shard. The npz read rate is not comparable: an npz shard is loaded whole into memory once, then rows are slices of it. ZFP for the float fields was not benchmarked (its package could not be installed in this container), so it is not included.

## Scale

Two spec fields take a dataset from thousands of items toward a million without changing a single row of data (1e5 items rendered on Hugging Face Jobs; a million extrapolated from that run, and indexing and loading tested on a million fabricated rows):

- **Packed shards** (`pack` K). One file and one record per item means a million files and records at a million items, past what many file systems and Hugging Face repositories hold comfortably. With `pack` K each shard file holds K items' rows in item order. Every item still renders from its own seed and stream, so a packed row equals the same row of an unpacked item bit for bit, and any shard count gives the same files (both tested). `run --shard I/N` takes every Nth pack; a killed job redoes only packs without a record.
- **Streamed plans** (`plan` `streamed`). `manifest.json` stores the spec, not the items, and `get_item(man, i)` draws item i on demand, the same dict a listed plan holds (tested). `plan` checks 64 items' parameters up front; every item is checked again when it renders.
- **Bookkeeping at a million rows.** `status`, `verify`, `index` and `Patches` read the records from one listing of `shards/`; `index` writes `dataset.jsonl` as it goes; `Patches` keeps its index in numpy arrays (about 20 bytes a row). The test builds a fabricated 1,000,000-row dataset (20 packs of 50,000) and checks length, random rows, `index` and `status` (about 30 s on 4 cores, no render).

Measured locally (4 Dec 2026, 4-core cloud container, 2 workers, with the test suite running beside it, so an upper bound): 100 items of 2 patches of 64^3 with contact truth, a 96 x 320 x 320 scroll each, `pack` 25, npz: 865 core seconds, 8.65 core seconds an item, 447 KB an item on disk. Measured on Hugging Face Jobs (4 and 5 Dec 2026, `cpu-upgrade`, 8 vCPU, `--workers` 8, the same item spec at seed 1204, code fetched at commit `58c5010`, shards written to the Job's local disk and not kept):

| Run | Jobs | Items rendered and verified | Core s an item | Items per Job hour | Bytes an item |
| --- | --- | --- | --- | --- | --- |
| 1e4 | 40 of 250 items | 9,850 of 10,000 | 14.5 | 1,640 | 446 KB |
| 1e5 | 500 of 200 items | 98,200 of 100,000 | 14.3 | 1,864 | 447 KB |

In the 1e4 run the job deadline guard stopped six packs in four Jobs before they started (each Job held ten packs for eight workers, so a second wave did not fit); a rerun renders them. In the 1e5 run each Job held one wave of eight packs; 491 Jobs finished and 9, started together, ran on slow hosts (one measured 39 core seconds an item) and hit their 17-minute cap. Core seconds count each of the 8 vCPU as a core; items per Job hour include each Job's start-up, so they imply a little more time an item (about 15 to 18 s) than the core seconds alone. Per-Job numbers: [summary](../evidence/2026-12-05-simfarm-scale/summary.json). These two runs were one-off measurements, not tests.

Extrapolation, not a run ([summary](../evidence/2026-12-05-simfarm-scale/summary.json)): at the 1e5 run's throughput, a million such items take about 540 `cpu-upgrade` Job hours (price them at Hugging Face's current rate) and about 450 GB of npz shards; at 120 Jobs at once, about 4.5 hours.

## For agents

- **Command:** `python -m kit simfarm plan SPEC.json OUT` then `python -m kit simfarm run OUT --workers N`; preflight with `python -m kit simfarm estimate SPEC.json --workers N --hours H`.
- **Parse:** `run`'s JSON line: `complete`, `left`, `failed`, `stopped`. Progress lines `PROGRESS n/N items` go to stderr.
- **Rerun:** always safe: `run` renders only what is not done; `plan` of the same spec is a no-op. `verify`, `status` and `index` are read-only except that `index` rewrites `dataset.jsonl` and `README.md`.
- **Success:** exit 0, `complete` true, and `verify` `ok` true. Exit 75: stopped early, run again. Exit 1: read `failed`.
- **Not a pass:** a model trained or a method scored on simfarm data says nothing about real CT until it passes a test on real labels.
- **Go-ahead:** nothing for local CPU runs; launching the `jobs` lines rents compute (hard rule 11) and uploading a dataset to Hugging Face is a public post (hard rule 8).
- **Never:** call the data real CT, mix it unlabeled into real training or test data, or describe an ink map on it as a reading.

Stage registry: no stage option. The registry's stages read a real scroll; simfarm makes synthetic inputs for them.

## Tests

`python -m unittest tests.test_simfarm_ablate -v` (6 tests, about 20 s): every stage names scrollsim2 parameters and leaves valid parameters (also on the folded preset), the refusals, `off` at its default keeps an older manifest's hash, matched draws, a run of `full`, `off-noise` and `off-crush` where noise off keeps labels, contact and u, v, w identical and changes only the (smoother) CT while crush off changes the labels, the cards, and the command line.

`python -m unittest tests.test_simfarm tests.test_simfarm_scale -v` (17 tests in about 2.5 minutes on 4 cores, plus 3 scale tests in about 50 s; the rendering tests skip without numpy, scipy and zarr). Covered: spec refusals, a bad parameter refused at plan, the NC license rule for texture libraries, per-item and order-free draws, shard parsing from SLURM and kit variables, `jobs` lines, a patch equal to the same crop of a full make (lab scan model, group 2, contact and w), two shards equal to one, deadline and `--max-items` stops and the redo of a shard without a record, `verify` catching a damaged record, npz shards with the loader, `index` and the card, the noink twin, the hardcases and scrolls kinds, and the command line including `estimate`; packed equal to unpacked bit for bit across shard counts, streamed plans equal to listed ones, and the index and loader at a million fabricated rows. Not covered by the unit tests: a run on Hugging Face Jobs, writes through a mounted volume, rendering more than a few items (the Scale runs above were one-off measurements, not tests).

## History

- 2026-12-26: on `d9ff198`: sheets have no break where turns join (scrollsim2 `seam_fix` 1); each patch item's record names `seam_fix`. A `simfarm` set planned before this change must be finished with the older code or planned again: `run` does not refuse it, and would mix the two layouts.
- 2026-12-05: the dataset card gains a Gray values section, the panel `hist` draws (`b25b611`).
- 2026-12-05: `estimate` reports `jit` and times the numba path when kit.simjit's kernels are on (`0e17e96`).
- 2026-12-05: `ablate` and the spec field `off`: matched variants with one scrollsim2 stage switched off each, recorded in the manifest and described on the card (`18a6233`).
- 2026-12-05: storage quantization (`quant`: int16 or int32 steps, float16, smallest integers, bit-packing, zarr v3 sharding with zstd and bitshuffle), `Patches(raw=True)`, bytes per item in `estimate`, and the benchmark (`fba45d6`).
- 2026-12-05: `merge` joins finished datasets into one grouped dataset (`542ef49`).
- 2026-12-05: `preview` contact sheets, card stats (`stats`, `stats.png`) and `hist` with a reference volume, in `kit/simfarm_viz.py` (`a90526a`).
- 2026-12-05: splits per item (`split`), `Patches(split=...)`, `MixSampler` for weighted group mixing (`28c3b90`).
- 2026-12-05: groups: several specs in one dataset (`plan SPEC... OUT`, `specs` files), each a named group with its own seed stream; `Patches(OUT, group=...)`; per-group estimate; `extends` base specs and `grid` sweeps (`e2ee198`).
- 2026-12-02: patches render with kit.scrollfast (twin from one geometry pass, density halo), bit for bit the same shards, 2.3 times cheaper with a twin (released in [PR 426](https://github.com/ChaseHendrick/Scrolls/pull/426)).
- 2026-12-04: scale: packed shards (`pack`), streamed plans (`plan`), records read from one listing, a numpy loader index; patches carry every truth array scrollsim2 returns. ([PR 429](https://github.com/ChaseHendrick/Scrolls/pull/429))
- 2026-12-04: released publicly with ScrollSim 4 ([PR 426](https://github.com/ChaseHendrick/Scrolls/pull/426)).
- 2026-11-25: first version: plan, estimate, run, status, verify, index and jobs; the patches, scrolls and hardcases kinds; coarse-label probes and grouped renders (released in [PR 426](https://github.com/ChaseHendrick/Scrolls/pull/426)).

## Related

- [scrollsim2](scrollsim2.md): the scroll it renders
- [hardcases](hardcases.md): the 2D hard-case tiles of its hardcases kind
- [Hugging Face Jobs](https://huggingface.co/docs/huggingface_hub/guides/jobs): where the `jobs` lines run
