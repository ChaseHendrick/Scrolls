# inkrender: make Reader V3 ink maps much faster on one GPU without changing a pixel

Two drop-ins for villa's flat ink inference: `gpunorm_infer.py` moves villa's per-tile robust normalization to the GPU, and `rv3blend.py` keeps the model and the volume on the GPU and blends whole maps there; both matched villa's command in every pixel on a parity check fixed before the run.

| Field | Value |
| --- | --- |
| Id | `inkrender` |
| Status | Experimental |
| Kind | script folder |
| Area | Ink maps and models |
| Run | `python scripts/inkrender/gpunorm_infer.py INPUT CHECKPOINT OUTPUT [villa flags]`, `python scripts/inkrender/gpunorm_infer.py --jobs JOBS.json`, `python scripts/inkrender/rv3blend.py INPUT CHECKPOINT OUTPUT [flags]`, `python scripts/inkrender/rv3blend.py --jobs JOBS.json --checkpoint-path CKPT`, `python scripts/inkrender/rv3blend_check.py parity\|blend\|harness\|fetch-villa ...` |
| Code | `scripts/inkrender/rv3blend.py` (the engine), `scripts/inkrender/rv3gpunorm.py` (robust normalization of uint8 tiles on the GPU), `scripts/inkrender/gpunorm_infer.py` (villa's command with that normalization), `scripts/inkrender/rv3blend_check.py` (the parity check), `scripts/inkrender/safe_infer.py` and `scripts/inkrender/multi_infer.py` (villa's command with a weights-only checkpoint loader, one map or a job list) |
| Tests | `tests/test_rv3blend.py` (17 tests: window grid, blend weights and normalization against villa's formulas on synthetic volumes, the CPU engine against a stand-in villa, refusals) |
| Needs | Python 3.10 or newer, numpy, PyTorch, zarr and tifffile; villa's `vesuvius` package for `gpunorm_infer.py`, `safe_infer.py`, `multi_infer.py` and the parity check (checked on villa `6723ad15`; `rv3blend.py` and its parity check without GPU normalization also on `9ee16ebe`); a Reader V3 checkpoint (`domenicor046/reader-v3`, MIT) or any checkpoint trained on its recipe with `tifxyz_robust` preprocessing |
| Runs on | A CUDA GPU (checked on one NVIDIA RTX PRO 6000 Blackwell, torch 2.14.1+cu132). Without CUDA `rv3blend.py` runs eager on the CPU, for tests and CPU checks; `gpunorm_infer.py` is off on a CPU unless `INK_GPU_NORM=1` |
| Network | None of its own; villa reads whatever INPUT names. `rv3blend_check.py fetch-villa` reads villa's source at a commit from `raw.githubusercontent.com` |
| Writes | villa's OUTPUT map(s) (`_reverse` for a two-direction run), each through a `.partial` file; `rv3blend_check.py`: its `--out` JSON and `--work` folder |
| Go-ahead | Not needed to run |
| Released | Public `main` (this page), 30 Nov 2026 |
| License | This code: Apache 2.0 ([LICENSE](../../LICENSE)). It follows villa's model and map contract (villa: MIT) and the design of praveenperera's inkrs; it copies no villa file and ships no checkpoint. Reader V3: MIT (domenicor046) |
| Checked | 2026-11-30 against commit `ca9a55e`; `gpunorm_infer.py` again on 2027-01-01; `rv3blend.py` against villa `9ee16ebe` with ink_9um on 2027-01-02 |

## What it does

villa's flat ink inference (`vesuvius.ink_detection.inference.infer`) makes a map tile by tile: a CPU loader cuts each window from the surface volume, normalizes it with a per-tile robust rule in numpy, and the model runs on the GPU. For Reader V3 the CPU work, not the network, sets the pace, and every map pays again for a new process, a model load and a compile.

- `gpunorm_infer.py` keeps villa's command line, loader, model, blending and written map, and moves only the robust normalization of a uint8 volume's tiles to the GPU (`rv3gpunorm.robust_normalize_u8`, the same numbers from a 256-bin histogram per tile). A volume of any other dtype keeps villa's CPU path throughout, which is slower than before for whole numbers stored in another dtype. Copies from before 1 January 2027 can give a wrong map without an error when a batch holds more than one tile and villa's `--loader-threads` is above 1, or the volume is not uint8; see [History](#history). `INK_GPU_NORM=0` gives villa's own path for an A/B.
- `rv3blend.py` takes the design of inkrs to villa's own model and map contract: one process loads and compiles the checkpoint once, reads a volume once and sends it to the GPU once, and cuts, normalizes, runs and blends every window, both depth directions and many volumes there. Only the finished map comes back. `--jobs` runs many maps from one model.
- `rv3blend_check.py parity` runs the engine and villa's command (through `gpunorm_infer.py`) on the same inputs and checkpoint and fails unless the maps match.

## Results (our measured runs; the maps are model output, not readings)

Parity check, 13 Nov 2026, one RTX PRO 6000, villa `6723ad15`, Reader V3 (sha256 `ea405417...`), on the public PHerc0841 boxes w00 (28 x 3121 x 1380) and ag896 (28 x 2537 x 1890) and an 8192 x 8192 timing volume, no labels read, rule fixed in code before the run:

- With GPU normalization: 0 pixels differ between the engine and villa's command on every map, forward and reverse (0 of 4,306,980 on w00, 0 of 4,794,930 on ag896, 0 of 67,108,864 on the timing volume); the engine's tiles equal villa's (224, 234 and 3,528).
- With villa's own CPU normalization: 0 pixels differ on both boxes, forward and reverse.
- Control: each forward map against its own reverse map fails the bar (2.3 %, 3.6 % and 2.4 % of pixels identical), so the comparison can tell different maps apart.
- A second model and today's villa, 2 January 2027, same GPU type: `scrollprize/ink_9um` (seed 42, step 75,000, sha256 `e635558a...`) on the public PHerc0841 box w00, against villa's own command at `9ee16ebe` (31 December 2026), rule fixed before the run. 0 of 4,306,980 pixels differ, forward and reverse, and both ran the same 1,008 tiles a direction. Control: villa's map against itself moved by one pixel fails the bar (25.1 % of pixels identical); this control was chosen after the made-up-volume run below and before this one. This holds for that box: on a made-up volume of the same size, tried before, 261 forward and 220 reverse pixels differed, each by 1 grey level, which also meets the bar.
- Seconds per map, Reader V3: villa's command with GPU normalization 18.1 s (w00), 18.6 s (ag896) and 29.2 s (timing volume), each a new process with its own load and compile; the engine warm 0.38 s, 0.40 s and 6.0 s (47.9, 46.2 and 4.87 times faster; first runs 2.0 s, 1.5 s and 7.0 s after one 7.3 s load).
- Round 5 (22 Oct 2026, one B300): GPU normalization alone made villa's command on Reader V3's real checkpoint 2.70 times faster than villa's eager path, with maps within 1 grey level.

## Limits

- Checked on one GPU type, with Reader V3 on two boxes of one scroll and with one ink_9um checkpoint on one of them; other GPUs and models were not measured, and the speed was measured for Reader V3 only. Run `rv3blend_check.py parity` on your own GPU before using the engine for maps you keep.
- Not here: villa's multi-GPU DataParallel (one device per engine), region-of-interest options, non-uint8 volumes (use `gpunorm_infer.py`), and Apple MPS.
- The speed-up is largest for many small maps (the per-process cost dominates); for one large map it is about 5 times.

## When to use it

- Making Reader V3 maps, or maps from any model trained on its recipe with `tifxyz_robust` preprocessing, through villa's flat inference on a CUDA GPU: call `gpunorm_infer.py` in place of `safe_infer.py` or `multi_infer.py`. The maps match villa's.
- Many maps from one model (several depths, both directions, many volumes) once `rv3blend_check.py parity` has passed on your GPU: `rv3blend.py`, or `rv3blend.Engine` from Python, keeps the model and the volume on the device.
- Checking a GPU A/B of the same map: run `gpunorm_infer.py` once with `INK_GPU_NORM=0` and once with it unset, then compare the two maps.
- Loading a downloaded checkpoint without running pickle code: `safe_infer.py` (one map) or `multi_infer.py` (a job list) run villa's command with a weights-only loader.

Do not use it:

- For a recipe that pins villa's own command or `safe_infer.py` by hash: keep it there, and switch only in the recipe's next version.
- To score a map against labels: use [auc](auc.md); nothing here scores ink.
- For non-uint8 volumes, several GPUs in one engine, or Apple MPS with `rv3blend.py`: use villa's command, or `gpunorm_infer.py` for volumes of another dtype (they keep villa's CPU path).

## Quick start

The unit tests run the engine on a CPU against a stand-in villa, with no GPU, no villa install and no network (torch, numpy, zarr and tifffile installed):

```bash
python -m unittest tests.test_rv3blend
```

What it printed on 30 Nov 2026 (Apple M5 Pro, torch 2.14.1):

```text
.................
----------------------------------------------------------------------
Ran 17 tests in 0.282s

OK
```

It worked if it ends `OK` with no `skipped=`; without torch every test is skipped. On a CUDA GPU with villa installed, the parity check and then a map:

```bash
python scripts/inkrender/rv3blend_check.py parity --checkpoint CKPT --input BOX.zarr --work WORK --out RESULT.json
python scripts/inkrender/rv3blend.py BOX.zarr CKPT MAP.tif --direction both
```

CKPT is a Reader V3 checkpoint, BOX.zarr a uint8 surface volume zarr, WORK a scratch folder, RESULT.json the parity record and MAP.tif the map (`MAP_reverse.tif` is the reverse-depth map). The parity check worked if its last line is `PARITY_DONE {"pass": true, ...}` and it exits 0.

## Checks and controls

The bar of `rv3blend_check.py parity` was fixed in code on 13 Nov 2026, before any run: for every map, forward and reverse alike, at least `BAR_IDENTICAL = 0.999` of pixels identical and no pixel more than `BAR_MAX_DIFF = 1` grey level from villa's command (through `gpunorm_infer.py`), with the same coverage (pixels some tile landed on) and the same tiles. A looser scoring bar (`LOOSE_R = 0.9994` Pearson r, 99.9th percentile and largest difference at most 4 grey levels) is reported as `loose_pass` but does not decide.

- Same logits: the probabilities of every batch are computed once and given to both blends (villa's `ChunkAccumulator` on the CPU and `rv3blend.DeviceBlend`), which isolates the blend.
- End to end: `rv3blend.Engine.run` against villa's command run as its own process on the same input, checkpoint, batch size and compile setting.
- Control: each forward map compared with its own reverse map must fail the bar, so the comparison can tell different maps apart. In the 13 Nov run it did (2.3 %, 3.6 % and 2.4 % of pixels identical; Results above).
- Pass: `PARITY_DONE {"pass": true}` and exit 0; 0 pixels differed on every map in the recorded run. Fail: `pass` false and exit 1.
- `harness` runs the same comparisons on a CPU with a stand-in `vesuvius` package built from villa's real files (`fetch-villa`) and a tiny random network; `test_bar_can_fail` in the tests shows the bar fails on a changed map.

Scope: one GPU type, two models (Reader V3 on two boxes of one scroll, ink_9um on one of them); the parity and speed numbers are our measured runs, not checked on other GPUs or models.

Claim label: Model output (the maps).

## Commands and options

Only `rv3blend.py` and `rv3blend_check.py` use argparse.

### gpunorm_infer.py

```text
gpunorm_infer.py INPUT CHECKPOINT OUTPUT [villa's flags]     as safe_infer.py
gpunorm_infer.py --jobs JOBS.json                            as multi_infer.py
```

| Option | Default | Meaning |
| --- | --- | --- |
| `INPUT CHECKPOINT OUTPUT [villa's flags]` | (required) | Passed to villa's `vesuvius.ink_detection.inference.main` unchanged |
| `--jobs JOBS.json` | none | A job list as `multi_infer.py` reads it; exit 1 if any job failed |

### rv3blend.py

```text
rv3blend.py INPUT CHECKPOINT OUTPUT [flags]                  villa's flat inference flags, the same maps
rv3blend.py --jobs JOBS.json --checkpoint-path CKPT [flags]   many maps, one model load
```

Not a full drop-in for villa's command: no `--num-workers` or `--prefetch-factor` (there is no loader), one volume per INPUT (no folder of volumes; use `--jobs`), and `--batch-size` defaults to 16 (villa's to 1). Maps over 2^30 pixels, or larger than the free CUDA memory, are refused (`check_size`). With `--jobs` each map is released once written, and a failed write stops the run.

| Option | Default | Meaning |
| --- | --- | --- |
| `INPUT CHECKPOINT OUTPUT` | (required without `--jobs`) | A uint8 surface volume zarr, a checkpoint villa reads (weights-only load), the map; a two-direction run adds `OUTPUT_reverse` |
| `--jobs JOBS.json` | none | A JSON list of `{input, output}` with optional `direction`, `layer_start`, `layer_end`, `mask_path`, `resolution`; the next job's volume is read while the current one computes |
| `--checkpoint-path` | none | The checkpoint for `--jobs` |
| `--mask-path` | none | villa's mask TIFF: blocks without mask pixels are not scheduled and weights are multiplied by it |
| `--resolution` | `0` | The zarr group's level |
| `--overlap` | `0.5` | villa's overlap; stride is round(P x (1 - overlap)) |
| `--stride` | none | An explicit stride, 1 to P |
| `--blend-mode` | `auto` | `auto` (Hann with overlap, constant without), `hann`, `gaussian`, `constant` |
| `--layer-start`, `--layer-end` | none | villa's source layer window, centre-cropped to the model's depth |
| `--direction` | `forward` | `forward`, `reverse` or `both` |
| `--batch-size` | `16` | Tiles per model call (villa's own default is 1) |
| `--batching` | `villa` | `villa`: villa's loader batches minus skipped tiles; `packed`: every batch full of kept tiles |
| `--amp-dtype` | `auto` | villa's: `auto` (the checkpoint's), `default`, `fp16`, `bf16`; CUDA only |
| `--tta-mirror` | off | villa's mirror test-time augmentation |
| `--tta-batch-size` | none | villa's mirror variants per forward |
| `--gpus` | none | One CUDA device id (one device per engine) |
| `--compile-mode` | `reduce-overhead` | villa's `torch.compile` mode |
| `--no-compile` | compile on | Eager model |
| `--json` | off | Print only the JSON record |

### rv3blend_check.py

```text
rv3blend_check.py parity --checkpoint CKPT --input BOX.zarr [--input ...] --work DIR --out RESULT.json [options]
rv3blend_check.py blend --out RESULT.json [--device cpu] [--repeat 3] [--threads N] [--machine TEXT]
rv3blend_check.py fetch-villa DIR [--commit 6723ad15]
rv3blend_check.py harness --villa-src DIR --work DIR --out RESULT.json [--batch-size 4] [--repeat 3] [--threads N] [--machine TEXT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--checkpoint` | (required, parity) | The checkpoint for both paths |
| `--input` | (required, parity; repeatable) | A surface volume zarr |
| `--work` | (required, parity and harness) | Folder for round 5's maps and logs, the timing volume, the harness's files |
| `--out` | (required) | The JSON record |
| `--batch-size` | `16` (parity), `4` (harness) | Tiles per model call in both paths |
| `--no-compile` | compile on | Both paths eager |
| `--villa-workers` | `4` | Round 5 command's `--num-workers` |
| `--repeat` | `2` (parity), `3` (blend, harness) | Engine runs per input (the first compiles); blend timing repeats (the best is kept) |
| `--timing-size` | none | Add round 5's timing volume: the first input tiled to N x N with all layers |
| `--gpunorm` | round 5's own | `INK_GPU_NORM` for the round 5 command, `0` or `1` |
| `--pythonpath` | none | Prepended to `PYTHONPATH` for the round 5 command |
| `--skip-same-logits` | off | Only the end-to-end comparison |
| `--device` | `cpu` | blend: the device of `DeviceBlend` |
| `dir` | (required, fetch-villa) | fetch-villa: the folder that receives villa's source files and `fetch.json` |
| `--commit` | `6723ad15` | fetch-villa: the villa commit |
| `--villa-src` | (required, harness) | fetch-villa's folder |
| `--machine` | empty | blend and harness: a note on the machine for the record |
| `--threads` | torch's own | blend and harness: torch threads for `DeviceBlend` on a CPU (villa's numpy blend uses one; on a shared CPU, several threads can stall) |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `INK_GPU_NORM` | unset (on with CUDA, off without) | `gpunorm_infer.py`: `0` keeps villa's CPU normalization, `1` forces the GPU path even without CUDA (tests); anything else exits |
| `INK_GPUNORM_OUT` | unset | `gpunorm_infer.py`: also write the GPUNORM record to this file as JSON |

## Inputs

- A surface volume as villa reads it: a zarr group or array of uint8, shape (layers, height, width), at the level `--resolution` names. `rv3blend.py` takes uint8 only; `gpunorm_infer.py` takes whatever villa takes and normalizes on the GPU only the tiles of a uint8 volume.
- A checkpoint villa's flat inference reads, loaded weights-only: Reader V3 (`domenicor046/reader-v3` on Hugging Face, MIT) or one trained on its recipe. Its preprocessing must be `tifxyz_robust` (or `divide_255` for `rv3blend.py`).
- Optional: villa's mask TIFF (`--mask-path`), height and width of the volume; a smaller or larger mask is cropped or padded.
- `--jobs JOBS.json`: for `rv3blend.py`, a JSON list of `{input, output}` with optional `direction`, `layer_start`, `layer_end`, `mask_path`, `resolution`; for `gpunorm_infer.py` and `multi_infer.py`, a list of `{"argv": [...], "moves": [[from, to], ...]}`, where argv is villa's argument list and moves put finished maps in place.
- Size limits: a map over `MAX_MAP_PIXELS = 1 << 30` pixels (32768 x 32768), or larger than the free CUDA memory, is refused by `rv3blend.py`.

## Outputs

`rv3blend.py` writes each map as a uint8 TIFF (villa's map, `OUTPUT_reverse` for the reverse direction), through a `.partial` file. It prints one `RV3BLEND {...}` line per job and a last `RV3BLEND_DONE {...}` line; with `--json` it prints only the summary:

| Field | Type | Meaning |
| --- | --- | --- |
| `load_s` | float | Seconds to load and set up the checkpoint |
| `total_s` | float | Seconds for the whole run |
| `maps` | int | Maps written |
| `jobs` | list | Per job: `input`, `outputs`, the engine's statistics and `done_s` (seconds from submit to the last write) |
| `patch`, `stride` | int | Tile size and stride in pixels |
| `blend_mode`, `batching`, `device` | str | The settings used |
| `batch_size` | int | Tiles per model call |

`gpunorm_infer.py` prints villa's own output and, last, `GPUNORM {"on": true, "tiles": N, "normalized": N, "models": M, "cuda": true}`:

| Field | Type | Meaning |
| --- | --- | --- |
| `on` | bool | Whether the swap was installed |
| `tiles` | int | Tiles the wrapped model(s) saw |
| `normalized` | int | Tiles normalized on the GPU |
| `models` | int | Models wrapped in this process |
| `cuda` | bool | Whether CUDA was available |

`rv3blend_check.py` writes its `--out` JSON and prints `PARITY`, `BLEND`, `BLENDTIME` or `TRANSCRIPTIONS` lines, then `PARITY_DONE`, `BLEND_DONE` or `HARNESS_DONE` with `pass` (the bar above) and, for parity, `loose_pass`. Per map it records `pixels`, `identical` (fraction), `differ`, `max_diff`, `p999_diff`, `pearson_r`, `coverage_same` and `pass`. `fetch-villa` writes villa's files and `fetch.json` into DIR.

| Exit code | Meaning |
| --- | --- |
| `0` | Success: the maps were written, villa's command returned 0, or the check passed |
| `1` | A check failed its bar; `gpunorm_infer.py --jobs` or `multi_infer.py`: at least one job failed; an error message from Failure modes; villa's own nonzero code otherwise |
| `2` | `rv3blend.py` or `rv3blend_check.py`: wrong arguments (argparse) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `INK_GPU_NORM='x': give 0 or 1, or leave it unset` | `INK_GPU_NORM` has another value | Set `0`, `1` or unset it |
| `usage: gpunorm_infer.py --jobs JOBS.json` | `--jobs` without exactly one file | Pass one job file |
| `rv3blend takes uint8 volumes (got DTYPE); use gpunorm_infer.py for others` | A volume of another dtype | Use `gpunorm_infer.py` |
| `map of H x W is over 1073741824 pixels; run it in pieces` | `check_size`: a map over 2^30 pixels | Cut the volume into pieces |
| `map of Z x H x W needs about N GiB on the device, M GiB free; run it in pieces` | `check_size`: more than the free CUDA memory | Cut the volume into pieces, or use a GPU with more memory |
| `window W: step must be +1 or -1` | A layer window that is not a plain range | Fix the window; `villa_windows` gives villa's |
| `window W needs layers A..B; the volume has 0..N` | A window outside the volume | Fix `--layer-start` and `--layer-end` |
| `window of N layers for a model of depth D` | A window longer than the model's depth | Shorten the window |
| `Flat input array must be rank 3, got SHAPE` | The input is not a (layers, height, width) volume | Pass the volume's level array or group |
| `No arrays found in Zarr group for occupancy scan` | An empty zarr group | Pass the volume's group or level array |
| `Occupancy array must be rank 2 or 3, got SHAPE` | The array is not a volume or a mask | Pass the volume's level array |
| `mask (h, w) for a volume of (H, W)` | A mask array of another size | Pass a mask of the volume's height and width, or villa's mask TIFF path (cropped or padded) |
| `Unsupported flat preprocessing NAME` | A checkpoint whose preprocessing villa's flat inference does not have here | Use a `tifxyz_robust` or `divide_255` checkpoint |
| `batching must be 'villa' or 'packed', got NAME` | Another `--batching` value | Use `villa` or `packed` |
| `patch_size must be positive, got N` | villa's own check, transcribed | Check the checkpoint's patch size |
| `Unsupported flat blend mode NAME` | villa's own check, transcribed | Use `auto`, `hann`, `gaussian` or `constant` |
| `--overlap must be in [0, 1), got X` | villa's own check, transcribed | Fix `--overlap` |
| `--stride must be in [1, P], got N` | villa's own check, transcribed | Fix `--stride` |
| `Flat model logits must have shape [B,C,H,W], got SHAPE` | The model's output is not villa's flat logits | Use a villa flat checkpoint |
| `probabilities (B, P, P) DTYPE for N blocks` | `DeviceBlend` got the wrong batch | Pass float32 [B, P, P] with one block per tile |
| `Engine.from_checkpoint needs villa's vesuvius package (vesuvius.ink_detection.inference)` | villa not installed | Install villa's `vesuvius` package |
| `from_checkpoint takes the device from villa (--gpus or its accelerator); use gpus=` | A `device` argument was passed | Give `gpus=` instead |
| `rv3blend runs one device per engine; give one --gpus id` | Several GPUs given | Give one `--gpus` id; run one engine per GPU |
| `give INPUT CHECKPOINT OUTPUT, or --jobs JOBS.json with a checkpoint` | Wrong arguments to `rv3blend.py` | Check the command |
| `--jobs needs the checkpoint: --checkpoint-path CKPT` | `--jobs` without `--checkpoint-path` | Add `--checkpoint-path` |
| `--batch-size must be positive` | `--batch-size` 0 or less | Give a positive batch size |
| `round 5 command failed (N); see LOG` | `rv3blend_check.py parity`: villa's command (`gpunorm_infer.py`) failed | Read the log beside its map |
| `needs villa's flat inference module: install vesuvius, or use the harness subcommand` | `parity` or `blend` without villa | Install villa, or use `harness` with `fetch-villa`'s files |
| `robust_normalize_u8 takes uint8 tiles, got DTYPE` | Float tiles passed to the GPU normalizer | Pass uint8, or let `make_gpu_norm` pass floats through |
| GPUNORM line with `normalized` below `tiles` | The volume is not uint8, the preprocessing is not `tifxyz_robust`, or a villa version stopped calling the patched names | The map is still villa's; it is only slower. Check villa's version. With a copy of the script from before 1 January 2027 the map may be wrong: make it again ([History](#history)) |
| `a uint8 volume gave a tile that is not whole numbers from 0 to 255: villa's reader has changed; run with INK_GPU_NORM=0` | A later villa changes values while reading | Run with `INK_GPU_NORM=0` (villa's own path) |

## How it works

1. Normalization. For a uint8 tile every statistic villa's `normalize_robust` needs (1st and 99th percentiles, median, median absolute deviation, scale 1.4826) is an order statistic of at most 258 distinct values, so a 256-bin histogram per tile gives each exactly. `rv3gpunorm.robust_normalize_u8` does this on the GPU, in float32 and float64 where numpy does.
2. `gpunorm_infer.py` patches villa's inference module by name: `FlatBlockDataset` becomes `RawFlatBlockDataset`, whose reads of a uint8 volume pass the tile on as uint8 where villa would normalize it, and `prepare_model_for_inference` wraps the model with `make_gpu_norm`, outside any compiled model. Loader workers unpickle the class by module name, so the swap holds in them. Raw uint8 tiles and normalized float tiles must never share a batch, because `torch.stack` makes the whole batch float32 and the wrapper then takes the raw grey values for normalized ones. So the path is chosen once per volume, and the switch is kept per loader thread. Checked on villa `6723ad15`; the dataset was also checked under the threaded loader of villa `9ee16ebe` (31 December 2026), with the robust rule transcribed from `6723ad15`, because villa has since moved that rule into a compiled package we did not build.
3. `rv3blend.py` loads the checkpoint once through villa (`Engine.from_checkpoint`), reads a volume once and moves it to the device. It cuts villa's windows (`villa_windows`, centre-cropped to the model's depth), tiles each with villa's positions (stride round(P x (1 - overlap)), `DEFAULT_OVERLAP = 0.5`), skips villa's empty blocks, normalizes, runs the model in batches of `--batch-size` (default 16), and blends on the device with villa's weights (`DeviceBlend`: floored Hann, Gaussian or constant). Only the finished uint8 map is copied back and written as a tiled TIFF on a writer thread, while the next job's volume is read.
4. The design follows praveenperera's inkrs (one process, everything on the device); the model and map contract are villa's flat inference.

## Cost and time

Measured on 13 Nov 2026 on one NVIDIA RTX PRO 6000 Blackwell (torch 2.14.1+cu132), from the parity run's record: villa's command with GPU normalization 18.1 s, 18.6 s and 29.2 s per map (w00, ag896, 8192 x 8192 timing volume); the engine warm 0.38 s, 0.40 s and 6.0 s, first runs 2.0 s, 1.5 s and 7.0 s after one 7.3 s load. The whole parity check took 438 s. The unit tests take under 1 s on a CPU. Memory was not measured beyond the size guard. Run it on a CUDA GPU; other GPUs were not measured.

## For agents

- **Command:** `python scripts/inkrender/rv3blend.py INPUT CHECKPOINT OUTPUT --direction both --json` (or `--jobs JOBS.json --checkpoint-path CKPT --json`); `python scripts/inkrender/gpunorm_infer.py INPUT CHECKPOINT OUTPUT FLAGS` with `INK_GPUNORM_OUT=FILE` for a JSON record; `python scripts/inkrender/rv3blend_check.py parity --checkpoint CKPT --input BOX.zarr --work DIR --out RESULT.json` before relying on the engine.
- **Parse:** `rv3blend.py --json`: `maps`, `jobs[].outputs`, `total_s`. `gpunorm_infer.py`: the last `GPUNORM {...}` line (`on`, `tiles`, `normalized`). The check: `pass` and `loose_pass` in RESULT.json and the `PARITY_DONE` line.
- **Rerun:** safe; every script overwrites its OUTPUT maps and `--out` JSON. Maps are written through `.partial` files, so a stopped run leaves no half map under the final name.
- **Success:** exit 0; for `gpunorm_infer.py`, `normalized` equal to `tiles` with `on` true; for the check, `pass` true.
- **Not a pass:** a speed number without a passing parity check on the same GPU and model; a GPUNORM line with `on` false (villa's path ran); `loose_pass` alone.
- **Go-ahead:** Nothing to run it locally; renting a GPU follows your own compute rules.
- **Never:** call a map from these scripts a reading of text (it is model output); swap `safe_infer.py` inside a pinned recipe without a new version; use `rv3blend.py` on another GPU type or model before its parity check passes there.

## Tests

`python -m unittest tests.test_gpunorm_infer` runs 11 tests on a CPU in under a minute, against a stand-in for villa's inference module: the map is villa's with no loader threads and with 1, 4 and 8, a read that ends in one thread does not change a read still running in another, a uint16 or float32 volume with some whole-number tiles keeps villa's path, and the swap holds in spawned loader workers. The cases for threads and for such volumes fail on the script as it was before 1 January 2027. They skip without numpy and torch.

`python -m unittest tests.test_rv3blend` runs 17 tests on a CPU in under a second. They cover the window grid, the blend weights and the normalization against villa's formulas on synthetic volumes, the CPU engine against a stand-in villa in both directions, short windows, masks, `divide_255` and packed batching, the writer thread, the size guard, refusals of other volumes, the command writing villa's maps, and that the parity bar can fail. They skip without torch (and the zarr ones without zarr and tifffile). They do not run villa's real network or a GPU; `rv3blend_check.py parity` does that.

## History

- 2027-01-02: Results gain a parity check with a second model, `scrollprize/ink_9um`, against villa `9ee16ebe`. No code changed.
- 2027-01-01: On top of `5e8af8e`, mended `gpunorm_infer.py`, which could feed the model raw grey values in place of normalized ones and write a wrong map without an error. Two cases were hit, both only with the GPU normalization on (the default with CUDA):
  - a uint8 volume with villa's `--loader-threads` above 1 and more than one tile in a batch. villa's defaults are 0 threads and `--batch-size` 1 (times the number of GPUs), so only people who raised both, or who raised the threads on several GPUs, were hit. In a check on random data with 4 tiles in a batch, with villa's loader of 31 December 2026, 0 of 13 batches were wrong with 0 or 1 threads, 4 of 13 with 4 threads and 3 of 13 with 8; how many, and which ones, change from run to run. The mended script gave 0 of 13 each time.
  - a volume that is not uint8 and where some tiles, but not all, hold only whole numbers from 0 to 255, with more than one tile in a batch. This did not need threads.

  To tell whether an old map was hit, look at the `GPUNORM` line of its run: if `normalized` equals `tiles`, this fault did not touch the map. If it is lower and the preprocessing was `tifxyz_robust` (Reader V3's), the map may be wrong: make it again. The old script also lies in the releases `scrolls-kit-2026.12.02`, `autopipeline-v0.1.12` and `scrollsim-v3.2`; take this file from `main` instead.
- 2026-11-30: Released on public `main` from the private workbench, on top of `ca9a55e`: `rv3blend.py`, `rv3gpunorm.py`, `gpunorm_infer.py`, `rv3blend_check.py`, `safe_infer.py`, `multi_infer.py` and their tests.

## Related

- [auc](auc.md): score a map against published labels; nothing here scores ink.
- [TOOL-DOCS.md](../TOOL-DOCS.md): the standard this page follows.
