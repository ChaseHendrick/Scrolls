# scrollperf: fused inference kernels, a streaming Zarr reader and a repeatable loader for 3D CT

A standalone package with fused Triton kernels for sliding-window 3D nnU-Net inference, a streaming OME-Zarr reader with a throughput benchmark, and a sharded loader whose sample order is exactly repeatable, each measured against named baselines.

| Field | Value |
| --- | --- |
| Id | `scrollperf` |
| Status | Experimental |
| Kind | package |
| Area | Pipeline and agents |
| Run | `python bench/kernel_bench.py`, `python bench/stream_bench.py run`, `list`, `merge`, `python bench/loader_bench.py` (from `scrollperf/`); `from scrollperf import kernels, infer, stream, loader` |
| Code | `scrollperf/` |
| Tests | `scrollperf/tests/test_kernels.py`, `scrollperf/tests/test_loader.py`, `scrollperf/tests/test_stream.py` |
| Needs | Python 3.10 or newer and numpy (`pyproject.toml`). Extras: `gpu` (torch 2.3 or newer, Triton 3.0 or newer, a CUDA GPU for real runs), `stream` (requests, aiohttp, fsspec), `nnunet` (nnunetv2, dynamic_network_architectures). `kernel_bench.py` also needs huggingface_hub; the stream baselines need zarr-python 3 and, optionally, tensorstore; numcodecs only for compressed arrays. Benchmarked with torch 2.11.0+cu130 and Triton 3.6.0 (kernels), torch 2.5.1 (loader) |
| Runs on | Kernels: a CUDA GPU (measured on an NVIDIA T4). Streaming: any CPU with network (measured on HF Jobs `cpu-upgrade`). Loader: CPU workers feeding GPUs (measured on HF Jobs `l4x4`). Tests: CPU, 91 tests in 139.36 s (measured 2026-12-20, 4-core container, Triton 3.9.0 interpreter) |
| Network | `kernel_bench.py`: `huggingface.co` (the model `scrollprize/surface_m7_nnunet`) and `vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com` (one CT block). `stream_bench.py run`: the URL given; `list`: that URL's S3 endpoint (ListObjectsV2). `loader_bench.py` and the tests: none (local processes, a localhost HTTP server in the tests) |
| Writes | `kernel_bench.py`: `--out` (default `kernel_bench.json`) and the model snapshot in `--model-dir` (default `m7`). `stream_bench.py`: the `--out` files. `loader_bench.py`: appends to `--out`; a temporary folder `scrollperf_bench_*` it deletes |
| Go-ahead | Not needed for local use. Benchmark runs rent HF Jobs or use Kaggle, which needs the user's own account and their yes to spend (the go-ahead rule, hard rule 8) |
| Released | Public from the merge of branch scrollperf, December 2026 |
| License | [Apache-2.0](../../scrollperf/LICENSE) |
| Checked | 2026-12-20 against commit `6cf5899`; on 2027-01-01 the tests passed on a CPU with torch 2.16.0 and numpy 2.5.5 (82 pass, 1 skipped because Triton was not installed), without the kernels' GPU code |

## What it does

Patch-based 3D inference and training on CT spend much of their time moving memory, not computing. scrollperf has three parts, each usable alone. `scrollperf.kernels` and `scrollperf.infer` fuse the memory-bound steps of nnU-Net style sliding-window inference into Triton kernels: patch gather with CT normalization, instance norm with residual add and LeakyReLU, Gaussian blend, and finalize to uint8. `fuse_resenc(net)` swaps them into an nnU-Net v2 ResEnc (residual encoder) U-Net; convolutions stay with cuDNN.

`scrollperf.stream` reads chunked Zarr v2, Zarr v3 and OME-Zarr over HTTPS or from disk. A shard plan gives each of N machines an exact 1/N of the chunks with no coordination; absent chunks read as fill; an order-independent checksum lets shards be merged and checked. `stream_bench.py list` lists the chunks that exist in a public S3 bucket, and `--present-file` then skips requests for absent ones.

`scrollperf.loader` serves patches in a global order that is a pure function of (seed, epoch, position), from a keyed Feistel permutation (a reversible shuffle computed per index). It splits exactly across ranks and workers and resumes at any step.

Status is Experimental because the kernel benchmark's preregistered verdict was FAIL (below). The segmentation outputs are model output used only to compare implementations with each other; they are not a reading of any scroll.

## When to use it

- Speed up sliding-window inference of an nnU-Net v2 ResEnc model on a GPU without torch.compile, or cut GPU memory for the input volume (uint8 instead of float32).
- Read a whole OME-Zarr volume, or a box of it, across many machines with an exact split and a checksum.
- Train with a loader whose order must be identical across runs, worker counts and resumes.

Do not use it:

- When torch.compile works on your GPU: on a T4 it beat the fused kernels end to end; use `torch.compile` on the network.
- For the fastest single-machine read: tensorstore was faster per worker; use tensorstore.
- For sharded Zarr v3 or transposed arrays: not supported; use zarr-python or tensorstore.
- To run villa's ink pipeline: this package only speeds up parts of it.

## Quick start

```bash
cd scrollperf
pip install -e ".[gpu,stream]"
python -m pytest -q tests
python bench/loader_bench.py --gpus 2 --workers 1 --steps 10 --shape 128 128 128 --patch 32
```

Excerpt of the output (4-core container smoke, CPU only, synthetic volume, 2026-12-20):

```
91 passed, 7 warnings in 139.36s (0:02:19)
PROGRESS 48/48
{"all_controls_pass": true, ... "controls": {"main_matches_control": {... "pass": true}, "other_seed_differs": {... "pass": true},
 "resume_tail_exact": {... "pass": true}, "same_seed_identical": {... "pass": true}, "union_exact": {... "pass": true}},
 "devices": ["cpu", "cpu"], ... "speedup_samples_per_s": 1.4079427173014594, ...}
```

It worked when pytest reports no failures and the loader record has `"all_controls_pass": true` with exit code 0. The smoke's speed figure is not a benchmark: the CPU container has no GPU and the volume is 128^3.

## Checks and controls

Every benchmark that was judged against a bar had its baselines, hardware, bar and a control that can fail written down before it ran. Three whole-volume reads were not judged against a bar and are reports only: the two of PHercMANB (the first used more workers than its plan named, and 556 of its chunks failed) and the one of PHerc0343 (its workers did not start together). Each script writes its controls into the JSON and exits 1 when one fails.

**Kernels.** NVIDIA T4 (Kaggle), torch 2.11.0+cu130, Triton 3.6.0, float16. Each kernel is compared with its PyTorch reference. End to end, the fused pipeline must match plain PyTorch (uint8 probability within max(2, torch.compile's own difference), labels on at least 99.9% of voxels) and both must agree with nnU-Net's labels on at least 99.5%. A sabotaged run (instance norm epsilon 1.0) must fail that check, and did. Measured: labels agree on 99.985% of voxels, the probability differs by at most 6 (torch.compile vs plain PyTorch: 6; nnU-Net's predictor vs plain PyTorch: 59, from its float16 accumulators); timing noise (A/A) 0.5%.

Each kernel alone, median of at least 10 timed runs (T4 peak 320 GB/s):

| Step and shape | Eager | torch.compile | scrollperf | vs eager | vs compile | GB/s |
| --- | --- | --- | --- | --- | --- | --- |
| Instance norm + LeakyReLU, (2, 32, 192, 192, 192) | 35.80 ms | 11.18 ms | 11.49 ms | 3.12 x | 0.97 x | 237 |
| Instance norm + residual + LeakyReLU, (2, 32, 192, 192, 192) | 39.07 ms | 13.99 ms | 14.74 ms | 2.65 x | 0.95 x | 246 |
| Instance norm + LeakyReLU, (2, 64, 96, 96, 96) | 7.68 ms | 4.28 ms | 2.92 ms | 2.63 x | 1.47 x | 233 |
| Instance norm + LeakyReLU, (2, 256, 24, 24, 24) | 0.50 ms | 0.23 ms | 0.26 ms | 1.94 x | 0.87 x | 164 |
| Instance norm + LeakyReLU, (2, 320, 6, 6, 6) | 0.20 ms | 0.13 ms | 0.08 ms | 2.61 x | 1.63 x | 11 |
| Gather 2 patches of 192^3 + CT normalization | 2.48 ms | not run | 0.40 ms | 6.18 x | not run | 106 |
| Gaussian blend of 2 patches, 2 classes, into 384^3 | 4.46 ms | not run | 2.20 ms | 2.03 x | not run | 206 |
| Finalize 384^3, 2 classes, to uint8 | 22.75 ms | 3.10 ms | 3.15 ms | 7.23 x | 0.99 x | 252 |

Whole inference of the m7 surface model (nnU-Net ResEnc L, 102 million parameters) on a 384^3 block of PHerc0343 CT, 27 patches of 192^3, step 0.5, batch 2, float16 autocast, median of 5 timed runs after a warmup run:

| Pipeline | Seconds per block | vs nnU-Net predictor | vs torch.compile |
| --- | --- | --- | --- |
| nnU-Net v2 predictor (mirroring off) | 14.93 | 1.000 x | 0.831 x |
| Plain PyTorch, same batching | 15.13 | 0.987 x | 0.820 x |
| Plain PyTorch, network under torch.compile | 12.41 | 1.203 x | 1.000 x |
| scrollperf fused kernels | 13.59 | 1.098 x | 0.913 x |
| scrollperf fused kernels, network under torch.compile | 12.88 | 1.159 x | 0.964 x |

Verdict: **FAIL** (attempt 2 of 2; attempt 1 was VOID on a correctness tolerance set too tight; both disclosed). The bar of 1.10 x over nnU-Net's predictor was missed (1.098 x); 1.05 x over plain PyTorch was met (1.113 x), and 1.3 x for the fused instance norm over eager was met (3.12 x). torch.compile beats the fused kernels end to end on this GPU (0.913 x; fused plus compile 0.964 x). The gain is in memory traffic: 1.9 to 7.2 times eager per kernel, about even with torch.compile (0.87 to 1.63 x). With synchronized timing, the network takes 13.59 s of 13.63 s with the fused kernels; gather, blend and finalize take 116 ms in plain PyTorch and 41 ms fused.

**Streaming.** Public OME-Zarr CT over HTTPS from AWS S3 (us-east-1), HF Jobs `cpu-upgrade` workers (8 vCPU, 32 GB). Controls: the checksum must equal zarr-python's (and tensorstore's) on the same chunks, present chunks times chunk bytes must equal bytes fetched, and no chunk may error; a truncated chunk in the tests must fail. One worker, the same 2,048 chunks (4.29 GB, uint8 128^3, uncompressed) of PHerc0343, every checksum identical:

| Reader | GB/s |
| --- | --- |
| tensorstore, defaults | 1.153 |
| scrollperf, 8 processes x 16 requests | 0.921 |
| scrollperf, 1 process x 64 requests | 0.249 |
| zarr-python 3, one slice of the box | 0.209 |
| zarr-python 3, chunk by chunk | 0.028 |

tensorstore is faster than scrollperf per worker (1.25 x); scrollperf is 33 x zarr-python's chunk-by-chunk read (bar 2 x; PASS). Whole volumes (level 0), every chunk slot planned, present chunks fetched and checksummed, zero errors except where the row says otherwise:

| Volume | Workers | Chunk slots | Present chunks | Bytes fetched | Wall | Aggregate GB/s |
| --- | --- | --- | --- | --- | --- | --- |
| PHercMAN5, 2.399 um, synchronized start, presence listing run beforehand | 16 | 4,654,712 | 717,823 | 1.505 TB | 116 s | 12.94 |
| PHercMANB, 2.399 um, 32 workers at 2,048 requests in flight, presence listing run beforehand | 32 | 24,810,808 | 7,448,147 | 15.620 TB | 764 s | 20.43 |
| PHercMANB, first run: 64 workers at 8,192 requests in flight | 64 | 24,810,808 | 7,447,591 fetched, 556 failed | 15.619 TB | 730 s | 21.40 (556 chunks, 0.007%, failed after 11 tries on S3 503 SlowDown) |
| PHerc0343, 8.64 um, starts spread over 5 minutes, no listing | 16 | 651,984 | 177,051 | 0.371 TB | 337 s | 1.10 (starts not synchronized) |

Scaling bar: 16 workers at least 0.8 x 16 x one worker alone. One worker read the same 1/16 of PHercMAN5 at 0.948 GB/s, so the bar was 12.14 GB/s; 16 synchronized workers reached 12.94 GB/s, 0.85 of linear (PASS, attempt 2). Attempt 1, without the presence listing, was VOID: 85% of its 4.65 million requests asked for chunks that do not exist, S3 answered 503 SlowDown to 1.15 million of them, and 5,857 chunks failed after 6 tries.

**Loader.** HF Jobs `l4x4` (4 x NVIDIA L4), torch 2.5.1, one process per GPU, 4 workers each; 128^3 patches on a 64-voxel grid, shuffled, flipped and rotated, from a 1 GiB memory-mapped block of PHerc0343 CT, global batch 32, 300 steps, pinned memory, copied to each GPU:

| Loader | Samples/s | GB/s | Per GPU |
| --- | --- | --- | --- |
| scrollperf ShardedTorchLoader | 1772 | 3.72 | 0.96 GB/s |
| torch DataLoader + DistributedSampler | 1625 | 3.41 | 0.87 GB/s |

scrollperf is 1.09 x the standard loader (bar at least 1.0 x; PASS). Every order control (Outputs) passed on the 4-GPU run; a run with a deliberate duplicate fails two of them, as it must.

Scope: one GPU model (T4) for the kernels, one model and one 384^3 block; one cloud region and the worker setups named for streaming; one 4-GPU flavor for the loader. Not measured: other GPUs for the kernels, compressed arrays at scale, mirroring (test-time augmentation). Data: Vesuvius Challenge open data (CC BY-NC 4.0, [scrollprize.org/data](https://scrollprize.org/data)); only raw CT bytes were read, and no images, predictions or labels are published. Model: [`scrollprize/surface_m7_nnunet`](https://huggingface.co/scrollprize/surface_m7_nnunet) (Apache-2.0).

Claim label: Model output (timings, throughputs and agreement figures of this code on the hardware, data and baselines named; the segmentation model's outputs were compared only with each other).

## Commands and options

Run each script from `scrollperf/`. All print `PROGRESS` lines to stderr and JSON to stdout.

### `python bench/kernel_bench.py`

```
usage: kernel_bench.py [-h] [--out OUT] [--block BLOCK] [--reps REPS] [--micro-only] [--no-compile]
                       [--model-dir MODEL_DIR]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out` | `kernel_bench.json` | Where the JSON record is written |
| `--block` | `384` | Side of the CT block for whole inference, voxels |
| `--reps` | `5` | Timed runs per pipeline after one warmup |
| `--micro-only` | off | Time each kernel alone; skip the model and the CT download |
| `--no-compile` | off | Skip the torch.compile baselines |
| `--model-dir` | `m7` | Folder for the downloaded model snapshot |

### `python bench/stream_bench.py run`

```
usage: stream_bench.py run [-h] [--level LEVEL] [--box BOX] [--shard SHARD] [--split {contiguous,strided}]
                           [--order ORDER] [--limit LIMIT] [--sample SAMPLE] [--seed SEED] [--workers WORKERS]
                           [--pool-size POOL_SIZE] [--backend {threads,async}] [--retries RETRIES] [--timeout TIMEOUT]
                           [--backoff-max BACKOFF_MAX] [--present-file PRESENT_FILE] [--warmup-s WARMUP_S]
                           [--warmup-frac WARMUP_FRAC] [--baselines BASELINES] [--control-chunks CONTROL_CHUNKS]
                           [--max-slice-gb MAX_SLICE_GB] [--out OUT] [--quiet]
                           url
```

| Option | Default | Meaning |
| --- | --- | --- |
| `url` | required | Array URL or path (holding `.zarray` or `zarr.json`), or an OME-Zarr group |
| `--level` | none | Multiscale level when `url` is a group (none means 0) |
| `--box` | none | Voxel box `z0:z1,y0:y1,x0:x1`; an empty side means the edge |
| `--shard` | `0/1` | `I/N`: read part I of N |
| `--split` | `contiguous` | `contiguous` blocks or `strided` (every N-th chunk) |
| `--order` | none | Axis order, slowest varying leftmost (none means `zyx`, C order) |
| `--limit` | none | Keep this many chunks from the start of the plan |
| `--sample` | none | Seeded random subset of this many chunks |
| `--seed` | `0` | Seed for `--sample`; seed + 1 picks the control subset |
| `--workers` | `32` | Requests in flight |
| `--pool-size` | none | HTTP connection pool size (none means `--workers`) |
| `--backend` | `threads` | `threads` (requests) or `async` (aiohttp) |
| `--retries` | `5` | Retries per chunk on 5xx, 408, 429, timeouts and connection errors |
| `--timeout` | `60.0` | Per-request timeout, seconds |
| `--backoff-max` | `8.0` | Longest wait between retries, seconds |
| `--present-file` | none | JSON from `list`: absent chunks are answered as fill with no request |
| `--warmup-s` | `2.0` | Warmup excluded from the steady rate, seconds (the smaller of this and `--warmup-frac`) |
| `--warmup-frac` | `0.05` | Warmup as a fraction of the wall time |
| `--baselines` | `zarr,zarr-slice,tensorstore` | Comma list of `zarr`, `zarr-slice`, `tensorstore`, or `none` |
| `--control-chunks` | `256` | Baselines read at most this many chunks (seeded subset) |
| `--max-slice-gb` | `1.0` | Largest bounding box the `zarr-slice` baseline reads, GB |
| `--out` | none | Also write the JSON record here |
| `--quiet` | off | No `PROGRESS` lines |

### `python bench/stream_bench.py list`

```
usage: stream_bench.py list [-h] [--level LEVEL] [--workers WORKERS] --out OUT url
```

| Option | Default | Meaning |
| --- | --- | --- |
| `url` | required | A Zarr v2 array, or OME-Zarr group, in a public S3 bucket (virtual-hosted URL) |
| `--level` | none | Multiscale level path when `url` is a group (none means 0) |
| `--workers` | `32` | Parallel listings, one per axis-0 chunk index |
| `--out` | required | JSON file for `run --present-file` |

### `python bench/stream_bench.py merge`

```
usage: stream_bench.py merge [-h] [--out OUT] records [records ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `records` | required | JSON records written by `run` for each shard |
| `--out` | none | Also write the aggregate here |

### `python bench/loader_bench.py`

```
usage: loader_bench.py [-h] [--source {synthetic,memmap,zarr}] [--path PATH] [--shape SHAPE SHAPE SHAPE]
                       [--dtype DTYPE] [--patch PATCH [PATCH ...]] [--stride STRIDE [STRIDE ...]] [--batch BATCH]
                       [--gpus GPUS] [--workers WORKERS] [--steps STEPS] [--warmup WARMUP] [--prefetch PREFETCH]
                       [--no-pin-memory] [--augment] [--seed SEED] [--control-steps CONTROL_STEPS]
                       [--resume-at RESUME_AT] [--no-baseline] [--no-torch] [--mp-context MP_CONTEXT]
                       [--inject-fault {none,dup,seed}] [--out OUT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--source` | `synthetic` | `synthetic`, `memmap` (raw file) or `zarr` |
| `--path` | none | Raw file or Zarr array; a synthetic one is written if omitted |
| `--shape` | `128 256 256` | Volume shape z y x (also the raw file's shape) |
| `--dtype` | `uint8` | Voxel dtype |
| `--patch` | `64` | Patch size, one or three values |
| `--stride` | none | Grid stride, one or three values (none means half the patch) |
| `--batch` | `8` | Batch per rank; global batch is batch x gpus |
| `--gpus` | `2` | Ranks: GPUs, or simulated ranks without CUDA |
| `--workers` | `2` | Loader workers per rank |
| `--steps` | `40` | Measured steps per rank |
| `--warmup` | `2` | Steps excluded from timing |
| `--prefetch` | `2` | Prefetch factor |
| `--no-pin-memory` | on | Pinning is on by default; this turns it off |
| `--augment` | off | Flips and rotations per sample |
| `--seed` | `0` | Order seed |
| `--control-steps` | `8` | Steps per control run (at least 2) |
| `--resume-at` | none | Resume control step k (none means control_steps // 2) |
| `--no-baseline` | on | The baseline runs by default; this skips DataLoader + DistributedSampler |
| `--no-torch` | off | numpy thread loader and plain processes |
| `--mp-context` | `fork` | DataLoader worker start method, same for both loaders (`spawn` where fork is missing) |
| `--inject-fault` | `none` | Break one control on purpose: `dup` repeats rank 0's batch on rank 1, `seed` reuses the seed |
| `--out` | none | Append the JSON record to this file |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `RANK` | unset | This process's rank for `detect_rank_world` when torch.distributed is not initialized; `loader_bench.py` sets it per rank |
| `WORLD_SIZE` | unset | Number of ranks, read with `RANK` |
| `LOCAL_RANK` | `RANK` | Local rank returned by `detect_rank_world` |
| `SSL_CERT_FILE` | unset | CA bundle for the `async` backend's TLS (behind a proxy) |
| `TRITON_INTERPRET` | unset | `1` runs Triton kernels on CPU; the kernel tests set it when no GPU is present |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `kernels.gather_ctnorm(vol, origins, patch, lo, hi, mean, std, out_dtype=torch.float16, out=None)` | (N, 1, *patch) tensor | `ValueError` | Clip, centre and scale in one pass; `vol` (D, H, W) any dtype |
| `kernels.instnorm_act(x, weight=None, bias=None, eps=1e-5, residual=None, negative_slope=0.01, out=None)` | tensor like `x` | `ValueError` | float32 statistics; slope 0.0 is ReLU, 1.0 no activation |
| `kernels.blend(pred, origins, gauss, acc, wsum=None, deterministic=False)` | `(acc, wsum)` | `ValueError` | float32 atomic adds; `deterministic=True` gives the same bits each run |
| `kernels.finalize(acc, wsum, fg=1)` | `(prob, label)` uint8 | none | Softmax of acc / wsum; prob rounded to 0 to 255 |
| `kernels.gather_ctnorm_ref`, `instnorm_act_ref`, `blend_ref`, `finalize_ref` | as above | none | Plain PyTorch references that define the expected result |
| `kernels.gaussian_weights(tile_size, sigma_scale=1/8, value_scaling_factor=10.0, device="cpu", dtype=torch.float32)` | patch-shaped tensor | none | nnU-Net v2's importance map |
| `kernels.sliding_window_steps(image_size, tile_size, tile_step_size=0.5)` | list of starts per axis | `ValueError` | nnU-Net v2's window rule |
| `infer.fuse_resenc(net)` | the same network | none | Replaces norms and activations in place in `BasicBlockD` and `ConvDropoutNormReLU` |
| `infer.FusedInstanceNormAct(norm, negative_slope)` | module | none | Registered as a custom op so torch.compile can trace it |
| `infer.count_fused(net)` | int | none | Number of fused modules |
| `infer.patch_origins(vol_shape, patch, step=0.5)` | (N, 3) int32 tensor | `ValueError` | z, y, x patch starts |
| `infer.predict_volume(net, vol, patch, norm, step=0.5, batch=2, impl="triton", num_classes=2, fg=1, amp_dtype=torch.float16, deterministic=False, sync_timing=False)` | `(prob, label, timing)` | `ValueError` | `impl="torch"` is the plain PyTorch path; `timing["finite"]` must be true |
| `stream.ZarrArrayInfo.from_url(url, level=None, timeout=30.0)` | `ZarrArrayInfo` | `FileNotFoundError`, `ValueError`, `NotImplementedError` | Array metadata, chunk keys, decode |
| `stream.plan_chunks(info, box=None, shard=(0, 1), order=None, limit=None, sample=None, seed=0, split="contiguous")` | list of chunk indices | `ValueError` | Shards are disjoint and their union is the plan |
| `stream.parse_shard(shard)`, `stream.parse_box(box, ndim=None)` | `(i, n)`; list of pairs or None | `ValueError` | Accept `"i/n"` and `"z0:z1,y0:y1,x0:x1"` |
| `stream.ChunkFetcher(info, workers=32, pool_size=None, backend="threads", retries=5, backoff=0.25, backoff_max=8.0, timeout=60.0, decode=True, known_present=None)` | fetcher; `iter_chunks(indices)` yields `ChunkResult` | `ValueError`, `ImportError` | At most about 2 x workers chunks in memory |
| `stream.ChunkResult` | dataclass | none | `index`, `status` (present, missing, error), `data`, `nbytes`, `latency_s`, `attempts`, `error` |
| `stream.Checksum`, `stream.chunk_crc(arr)` | checksum; int | none | Sum mod 2**64 of per-chunk terms; checksums of disjoint sets add |
| `stream.read_chunks(source, indices, consumer=None, **fetcher_kw)` | iterator or None | as `ChunkFetcher` | Calls `consumer` per result when given |
| `stream.read_region(source, box=None, **fetcher_kw)` | numpy array | `IOError` | Absent chunks read as fill; any errored chunk raises |
| `stream.list_present(info, workers=32, timeout=60.0, retries=8)` | set of indices, or None | `RuntimeError` | None unless Zarr v2 in a public S3 bucket |
| `stream.s3_location(url)` | `(endpoint, bucket, prefix)` or None | none | Virtual-hosted S3 URLs only |
| `stream.bench(source, indices=None, *, plan=None, workers=32, ...)` | dict (record) | as `ChunkFetcher` | The record `run` writes under `runs.ours` |
| `stream.merge(records)` | dict | `ValueError` | Aggregate of shard records |
| `stream.host_info()`, `BENCH_SCHEMA`, `MERGE_SCHEMA` | dict; str | none | Host and library versions; schema names |
| `loader.FeistelPermutation(n, seed, epoch=0, rounds=8)` | permutation; `index_at`, `position_of`, `take` | `ValueError`, `IndexError` | Bijection of [0, n) with O(1) lookups |
| `loader.GlobalOrder(n, global_batch, seed=0, policy="drop_last", rounds=8)` | order; `rank_indices`, `global_batch_indices`, `describe` | `ValueError`, `IndexError` | The epoch layout and its split over ranks |
| `loader.PatchDataset(volumes, patch_size, stride=None, origins=None, augment=False, dtype=None)` | dataset; `get_batch`, `sample`, `origins` | `ValueError`, `IndexError` | numpy arrays, memmaps or zarr arrays |
| `loader.ShardedLoader(dataset, global_batch, *, seed=0, epochs=1, policy="drop_last", rank=None, world=None, num_threads=2, prefetch=2, max_batches=None)` | iterator of `(batch, indices)` | `ValueError` | numpy only; `state_dict`, `load_state_dict` |
| `loader.ShardedTorchLoader(dataset, global_batch, *, seed=0, epochs=1, ..., num_workers=2, pin_memory=True, prefetch_factor=2, max_batches=None, multiprocessing_context=None)` | iterator of tensors | `ValueError` | torch DataLoader; worker count may change on resume |
| `loader.TorchShardedIterable` | IterableDataset class | none | Used by `ShardedTorchLoader`; imports torch on use |
| `loader.detect_rank_world()` | `(rank, world, local_rank)` | none | torch.distributed, else `RANK`/`WORLD_SIZE`, else (0, 1, 0) |
| `loader.order_digest(index_batches)` | sha256 hex | none | Digest of the order, for comparing runs |
| `loader.mix64(x)`, `POLICIES`, `ORDER_VERSION` | int; tuple; int | none | SplitMix64 finalizer; `("drop_last", "pad")`; `1` |

## Inputs

- **CT volume (kernels):** a (D, H, W) tensor on the GPU, axes z, y, x, usually uint8. `norm` holds `lo`, `hi`, `mean`, `std` from the model's `plans.json` CTNormalization (for m7: 0.0, 212.0, 87.544, 47.744). The volume must be at least one patch on each axis.
- **Model:** an nnU-Net v2 `ResidualEncoderUNet` (dynamic_network_architectures) in eval mode; `kernel_bench.py` downloads `scrollprize/surface_m7_nnunet` fold 0 and reads a 384^3 block at level-0 origin (8960, 4224, 4224) of PHerc0343 scan 20250521140437.
- **Zarr URL (stream):** HTTPS, `file://` or a local path to a Zarr v2 or v3 array or an OME-Zarr group; regular chunk grid; uncompressed, or compressed with numcodecs installed.
- **Presence file:** the JSON that `list` writes, with a `present` list of chunk indices.
- **Loader volumes:** anything with a 3D `shape` and numpy slicing; explicit origins are (N, 4) of (volume_id, z, y, x).

## Outputs

`kernel_bench.py` writes and prints one record; `stream_bench.py run` and `merge` print one record and write it with `--out`; `list` writes the presence file and prints its header; `loader_bench.py` prints one line of JSON and appends it to `--out`.

| Field | Type | Meaning |
| --- | --- | --- |
| `micro.NAME.speedup_vs_eager`, `speedup_vs_compile` | float | Kernel speed ratio (kernel_bench) |
| `e2e.runs.NAME.median_s` | float | Seconds per block per pipeline: `nnunet`, `torch`, `torch_aa`, `torch_compile`, `triton`, `triton_compile` |
| `e2e.checks` | object | `max_prob_diff` (uint8 steps) and `label_agreement` (fraction) per comparison, with `ok` |
| `all_checks_pass`, `controls`, `metrics` | bool; object | Overall result, the preregistered control keys and the speedups |
| `summary.ours.voxel_gbps`, `gbps_steady` | float | Stream throughput, GB/s (1e9 bytes), whole run and after warmup |
| `runs.ours.checksum`, `chunks_present`, `chunks_missing`, `chunks_errored`, `bytes_fetched` | str; int | Stream checksum (hex) and counts |
| `controls.pass` | bool | All stream controls (checksums, bytes accounting, no errors, counts) |
| `n_chunks`, `n_present`, `list_s`, `present` | int; float; list | Presence listing (the file holds `present`) |
| `gbps_aggregate`, `shards_complete`, `checksum`, `controls_pass` | float; bool; str; bool | Merged total bytes over the span of all shards, and its checks |
| `ours.samples_per_s`, `ours.gb_per_s`, `baseline.*`, `speedup_samples_per_s` | float | Loader throughput and its ratio to the baseline |
| `controls.union_exact`, `same_seed_identical`, `other_seed_differs`, `resume_tail_exact`, `main_matches_control`, `all_controls_pass` | object; bool | Loader order controls |

| Exit code | Meaning |
| --- | --- |
| `0` | The run finished and every check or control in its record passed |
| `1` | A check or control failed (stderr `CONTROL FAILED` for `run`), a merge is incomplete or has errors, or the script stopped with a message such as `needs a CUDA GPU` |
| `2` | A usage error (argparse), or a `loader_bench.py` rank process failed |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `weights missing for...` | The checkpoint does not fit the ResEnc architecture built from `plans.json` | Check `--model-dir` holds `scrollprize/surface_m7_nnunet`; delete it to download again |
| `needs a CUDA GPU` | `kernel_bench.py` found no CUDA device | Run it on a GPU (Kaggle or HF Jobs); on CPU only the tests run |
| `...: non-finite sums` | The blended sums hold NaN or Inf, or a voxel got no weight | Check the model and the norm values; rerun with `--no-compile` |
| `rank process failed with exit codes...` | A rank of `loader_bench.py` crashed | Read its traceback above; lower `--workers` or use `--no-torch` |
| `--resume-at must be in [0, control_steps)` | The resume step is past the control run | Choose a smaller `--resume-at` or larger `--control-steps` |
| `volume too small for one global batch` | Fewer patches than batch x gpus | Use a larger `--shape`, smaller `--patch` or `--stride`, or fewer `--gpus` |
| `listing applies only to zarr v2 arrays in a public S3 bucket` | `list` needs a virtual-hosted S3 URL and Zarr v2 keys | Skip `list` and run without `--present-file` |
| `unknown baseline...` | A name in `--baselines` is not recognized | Use `zarr`, `zarr-slice`, `tensorstore` or `none` |
| `origins must be an (N, 3) array of z, y, x patch starts` | Bad origins shape | Pass an (N, 3) integer array |
| `vol must be (D, H, W)` | The volume is not 3D | Drop batch and channel axes |
| `x must be (N, C, *spatial)` | Input has fewer than 3 axes | Pass (N, C, ...) |
| `acc and wsum must be float32` | Accumulators of another dtype | Allocate them as float32 |
| `acc must have one channel per prediction channel` | `acc.shape[0]` differs from C | Allocate `acc` with C channels |
| `image size...is smaller than the tile...` | Volume smaller than the patch on an axis | Use a bigger block or a smaller patch |
| `a patch on axis...falls outside the volume...` | An origin plus the patch leaves the volume | Compute origins with `patch_origins` |
| `residual shape...differs from x...` | Residual and input shapes differ | Pass a residual of the same shape |
| `seed must be a nonnegative integer` | Negative seed | Use a seed of 0 or more |
| `need one or three values` | A patch or stride of two values | Give one value or three |
| `n must be at least 1` | Empty dataset | Check the volumes and patch size |
| `n must be at most 2**64` | Index space too large | Split the dataset |
| `use at least 4 rounds` | `rounds` below 4 | Keep the default 8 |
| `position out of range` | A position outside [0, n) | Check the positions passed to `take` |
| `policy must be one of...` | Unknown policy | Use `drop_last` or `pad` |
| `global_batch must be at least 1` | Zero or negative batch | Use a positive global batch |
| `empty epoch` | No full step in an epoch | Use `pad` or a smaller global batch |
| `need 0 <= rank < world` | Rank outside the world | Check `RANK` and `WORLD_SIZE` |
| `global_batch...is not divisible by world...` | Batch does not split evenly over ranks | Make the global batch a multiple of the world size |
| `step...outside [0,...)` | Step past the epoch | Use a step below `steps_per_epoch` |
| `need at least one volume` | Empty volume list | Pass at least one volume |
| `sample index out of range` | Index outside the dataset | Check the indices |
| `patch at...has shape..., expected...` | A patch was cut short at a volume edge (explicit origins) | Keep origins at least one patch inside the volume |
| `volumes must be 3D` | A volume with another rank | Pass 3D volumes |
| `origins must have shape (N, 4)` | Explicit origins not (volume_id, z, y, x) | Pass an (N, 4) array |
| `state...=...does not match this loader (...)` | Restored state has another n, batch, policy or order version | Rebuild the loader with the saved settings |
| `no .zarray, zarr.json or .zattrs found under...` | The URL is not a Zarr array or group | Check the URL, level path and network |
| `bad shard...: need 0 <= i < n` | Shard not `I/N` with 0 <= I < N | Fix `--shard` |
| `box has...axes, array has...` | Box rank differs from the array | Give one range per axis |
| `no records to merge` | `merge` got nothing | Pass the shard records |
| `this array is compressed or filtered; install numcodecs to read it` | Compressed array without numcodecs | `pip install numcodecs` |
| `shape and chunks have different lengths` | Broken metadata | Check the array's metadata |
| `...is a group without OME-Zarr multiscales metadata` | A group that is not OME-Zarr | Point at an array inside it |
| `expected zarr_format 2 in .zarray` | Unknown format in `.zarray` | Check the store |
| `chunk grid...is not supported, only regular` | Zarr v3 irregular grid | Use zarr-python or tensorstore |
| `chunk is...bytes, expected...` | A payload of the wrong size (truncated or corrupt) | Recorded as an errored chunk; rerun, then check the store |
| `order...must be a permutation of...` | `--order` names wrong axes | Use a permutation such as `zyx` |
| `split must be 'contiguous' or 'strided'` | Unknown split | Use one of the two |
| `backend must be 'threads' or 'async'` | Unknown backend | Use one of the two |
| `chunk key encoding...is not supported` | Zarr v3 key encoding other than default or v2 | Use zarr-python or tensorstore |
| `decode failed:...:...` | The codec could not decode a chunk | Recorded as an errored chunk; check numcodecs and the store |
| `backend='async' needs aiohttp` | aiohttp missing | `pip install aiohttp` or use `threads` |
| `S3 listing of...failed after...tries` | S3 kept refusing or timing out | Rerun later or with fewer `--workers` |
| `the transpose codec is not supported` | Zarr v3 transpose codec | Use zarr-python or tensorstore |
| `ChunkedEncodingError:...` | A connection dropped mid-chunk; retried | Only a problem once retries run out; raise `--retries` |
| `sharded zarr v3 arrays are not supported` | Zarr v3 sharding codec | Use zarr-python or tensorstore |
| `gave up after N tries: HTTP 404 NoSuchBucket, not taken as absent` in a chunk's `error` | S3 kept answering a false 404, or a 404 for a chunk the listing holds (`for a listed chunk`) | Run again, or raise `--retries`; the chunk was not read as empty |
| `HTTP 403 AccessDenied` in a chunk's `error` | The store refuses the read, or refuses to say that the chunk is absent | Check the URL and access; a bucket that lists its keys answers 404 for an absent one |
| `S3 listing HTTP...` | S3 answered a non-retryable status (403: bucket not public) | Check the URL is a public bucket |
| `array-to-array codec...is not supported` | Zarr v3 filter codec | Use zarr-python or tensorstore |
| `short read:...of...bytes` | Fewer bytes than Content-Length arrived; retried | Only a problem once retries run out; raise `--retries` |
| `codec...is not supported` | Unknown Zarr v3 codec | Use zarr-python or tensorstore |

## How it works

1. **Gather and normalize.** One kernel reads uint8 patches at their origins, clips to [lo, hi], subtracts the mean and divides by the std, writing the network's input dtype (`BLOCK = 1024`). The volume on the GPU stays uint8, 4 times smaller than nnU-Net's float32 copy.
2. **Instance norm, residual, LeakyReLU.** Planes up to `SMALL_PLANE = 8192` voxels take one single-pass kernel. Larger planes take a split reduction (`BLOCK = 2048`, about `_TARGET_PROGRAMS = 2048` programs) that writes partial sums shifted by the plane's leading value, so E[x^2] minus E[x]^2 does not cancel, and an apply kernel that combines them, normalizes, adds the residual and applies the slope. Statistics are float32.
3. **Blend.** A whole batch of patches, all channels and the weight sum, is added into float32 accumulators in one launch with atomic adds. The Gaussian follows nnU-Net v2 (`sigma_scale = 1/8`, `value_scaling_factor = 10`) and so does the window step rule ([MIC-DKFZ/nnUNet](https://github.com/MIC-DKFZ/nnUNet), Apache-2.0, reimplemented).
4. **Finalize.** One pass computes the weighted mean, softmax, uint8 probability (p x 255 + 0.5) and uint8 argmax.
5. **Streaming.** `plan_chunks` numbers the chunks in the box, optionally samples and limits them, then splits the list contiguously or strided. A thread pool (or aiohttp) keeps `workers` requests in flight; a 404 means absent only when its body names `NoSuchKey` or no S3 error code; a 404 with another code (S3 sometimes sends `NoSuchBucket` for a chunk that exists, see [s3retry](s3retry.md)) or for a chunk in the presence listing is retried like 408, 429 and 5xx (`RETRY_STATUS`) and is an error if it stays; a 403 is an error at once. Retries are spaced with backoff 0.25 s doubling to `backoff_max` 8 s, times a jitter of 0.5 to 1.5. Each chunk adds a 64-bit term from crc32 of its index and of its in-bounds voxels, summed mod 2**64, so shards add up to one whole-volume checksum. `list_present` runs one ListObjectsV2 listing (1,000 keys a call, 8 retries) per axis-0 chunk index.
6. **Loader.** The order of epoch e is a balanced Feistel network of 8 rounds (SplitMix64 round function) on the smallest even bit width covering n, with cycle walking onto [0, n). Rank r of W takes slots r, r + W, ... of each global batch; worker w of K builds steps w, w + K, ... so order does not depend on worker count. Augmentation (flips, rot90 in square planes) comes from a hash of (seed, epoch, index). State is (seed, epoch, step); `ORDER_VERSION = 1`.

## Cost and time

Measured, from the benchmark results above: 13.59 s per 384^3 block with the fused kernels on a T4 (12.41 s with torch.compile on the network); 12.94 GB/s for 16 `cpu-upgrade` workers reading 1.505 TB of PHercMAN5 in 116 s; 1772 samples/s on one `l4x4`. Memory: Not measured, beyond the input volume on the GPU taking 1 byte a voxel instead of 4. GPU runs go to Hugging Face or Kaggle, never a laptop. The USD cost of the benchmark runs: Not recorded here. The CPU tests take 139.36 s on a 4-core container (2026-12-20).

## For agents

- **Command:** `python bench/stream_bench.py run URL --shard I/N --out shardI.json`, then `python bench/stream_bench.py merge shard*.json --out all.json`; `python bench/loader_bench.py --out loader.jsonl`; `python bench/kernel_bench.py --out kernel_bench.json` on a GPU. All print JSON on stdout.
- **Parse:** `controls.pass` and `summary.ours.voxel_gbps` (run); `gbps_aggregate`, `shards_complete`, `controls_pass` (merge); `all_controls_pass`, `speedup_samples_per_s` (loader); `all_checks_pass`, `metrics` (kernels).
- **Rerun:** Safe. `--out` is overwritten, except `loader_bench.py`, which appends a line. Network rates vary run to run.
- **Success:** Exit 0 with the pass fields above true.
- **Not a pass:** A speed figure from a run whose controls failed; a ratio within the A/A noise; a merge with `shards_complete` false; a CPU smoke's speed; a kernel speedup quoted without saying torch.compile is faster end to end on a T4.
- **Go-ahead:** Renting HF Jobs or using a Kaggle account for the benchmarks.
- **Never:** Call the segmentation outputs a reading of a scroll; publish CT images, predictions or labels from these runs; flood a bucket with requests for absent chunks when `list` applies.

## Tests

```bash
cd scrollperf && python -m pytest -q tests
```

The suite runs on CPU, the kernel tests through Triton's interpreter; its first 91 tests took 139.36 s (2026-12-20, 4-core container). They compare each kernel with its PyTorch reference, a fused copy of the full ResEnc L architecture with the unfused one, and a wrong epsilon that the comparison must catch. Stream tests serve a local Zarr store over HTTP with deleted chunks, a retried server error, S3's false missing answers, a refused read, a listed chunk that is answered as missing, and a truncated chunk that must fail the checksum control, plus Zarr v3, merge arithmetic and `--present-file` skipping. Loader tests check the permutation is a bijection with pinned values, exact sharding, resume, worker and GPU count changes, and a two-process gloo run. Not covered: GPU timing, `list_present` against real S3, the `kernel_bench.py` end to end path and the nnU-Net comparison.

## History

- 2027-01-01: text corrected (after `e528344`): three whole-volume reads were not judged against a bar, and the two PHercMAN5 runs do not give the same number of present chunks. No measured number changed.
- 2026-12-22: a false S3 404, a 403 and a 404 for a listed chunk are no longer read as an empty chunk. In the first release (`693e6ec`), one such answer gave fill values with no error. The two PHercMANB runs show no sign of it: 7,447,591 present chunks and 556 failed ones in the first, 7,448,147 present in the second. The two PHercMAN5 runs cannot settle it: 716,830 chunks were present and 5,857 failed in the first (VOID) run, and 717,823 were present in the second, which has 993 more present and 4,864 more missing chunks. The failed chunks can explain that whole gap (an inference), but the merged records hold no counts per shard, so a false 404 in the first run is not ruled out. The PHerc0343 full run was made once, so it has no such check.
- 2026-12-20: initial version on branch `scrollperf`, based on `6cf5899`; the kernel, streaming and loader benchmarks with their preregistered verdicts.

## Related

- [`scrollperf/README.md`](../../scrollperf/README.md): install, usage and the kernel design in short.
- [volcodec](volcodec.md): a lossless codec for the same kind of CT chunks.
- [Vesuvius Challenge data](https://scrollprize.org/data): the open data the benchmarks read.
