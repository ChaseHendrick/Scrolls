# scrollperf

Fast paths for 3D CT segmentation inference and for moving CT data, built for the [Vesuvius Challenge](https://scrollprize.org/) open data and usable on any chunked 3D volume. Three parts, each usable alone:

| Part | What it does | Baselines it is measured against |
| --- | --- | --- |
| `scrollperf.kernels`, `scrollperf.infer` | Fused Triton kernels for the memory-bound steps of sliding-window 3D inference: patch gather with CT normalization, instance norm with residual add and LeakyReLU, Gaussian-weighted blend, and finalize to uint8. `fuse_resenc(net)` swaps them into nnU-Net v2 ResEnc and plain U-Nets. | nnU-Net v2's own sliding-window predictor; PyTorch eager; `torch.compile` |
| `scrollperf.stream` | A streaming reader for chunked Zarr v2/v3 and OME-Zarr over HTTPS: exact shard plans so N machines each read 1/N with no coordination, bounded in-flight requests, retries, missing chunks as fill, an order-independent checksum, and a benchmark that merges per-worker records. | zarr-python 3 defaults; tensorstore defaults when installed |
| `scrollperf.loader` | A sharded data loader whose global order is a pure function of (seed, epoch, position), computed by a keyed Feistel permutation in O(1) per lookup, split exactly across nodes, GPUs and workers, resumable at any step, with deterministic per-sample augmentation. | `torch.utils.data.DataLoader` with `DistributedSampler` |

Every benchmark that was judged against a bar had its baselines, hardware, bar and a control that can fail written down before it ran. Three whole-volume reads were not judged against a bar and are reports only: the two of PHercMANB (the first used more workers than its plan named, and 556 of its chunks failed) and the one of PHerc0343 (its workers did not start together). Every number below names its hardware, and every comparison its baseline. Where a baseline wins, the table says so.

## Results

### Kernels: NVIDIA T4 (Kaggle), torch 2.11.0+cu130, Triton 3.6.0, float16

Each kernel alone, median time over at least 10 timed runs (CUDA events). Effective bandwidth counts the minimum bytes each step must move; the T4's peak is 320 GB/s.

| Step and shape | PyTorch eager | torch.compile | scrollperf (Triton) | vs eager | vs compile | Triton GB/s |
| --- | --- | --- | --- | --- | --- | --- |
| Instance norm + LeakyReLU, (2, 32, 192, 192, 192) | 35.80 ms | 11.18 ms | 11.49 ms | 3.12 x | 0.97 x | 237 |
| Instance norm + residual + LeakyReLU, (2, 32, 192, 192, 192) | 39.07 ms | 13.99 ms | 14.74 ms | 2.65 x | 0.95 x | 246 |
| Instance norm + LeakyReLU, (2, 64, 96, 96, 96) | 7.68 ms | 4.28 ms | 2.92 ms | 2.63 x | 1.47 x | 233 |
| Instance norm + LeakyReLU, (2, 256, 24, 24, 24) | 0.50 ms | 0.23 ms | 0.26 ms | 1.94 x | 0.87 x | 164 |
| Instance norm + LeakyReLU, (2, 320, 6, 6, 6) | 0.20 ms | 0.13 ms | 0.08 ms | 2.61 x | 1.63 x | 11 |
| Gather 2 patches of 192^3 + CT normalization | 2.48 ms | not run | 0.40 ms | 6.18 x | not run | 106 |
| Gaussian blend of 2 patches, 2 classes, into 384^3 | 4.46 ms | not run | 2.20 ms | 2.03 x | not run | 206 |
| Finalize 384^3, 2 classes, to uint8 | 22.75 ms | 3.10 ms | 3.15 ms | 7.23 x | 0.99 x | 252 |

Whole sliding-window inference of the m7 surface model (nnU-Net ResEnc L, 102 million parameters) on a 384^3 block of PHerc0343 CT: 27 patches of 192^3, step 0.5, batch 2, float16 autocast; median of 5 timed runs after a warmup run.

| Pipeline | Seconds per block | Speed vs nnU-Net predictor | Speed vs torch.compile |
| --- | --- | --- | --- |
| nnU-Net v2 predictor (mirroring off) | 14.93 | 1.000 x | 0.831 x |
| Plain PyTorch, same batching | 15.13 | 0.987 x | 0.820 x |
| Plain PyTorch, network under torch.compile | 12.41 | 1.203 x | 1.000 x |
| scrollperf fused kernels | 13.59 | 1.098 x | 0.913 x |
| scrollperf fused kernels, network under torch.compile | 12.88 | 1.159 x | 0.964 x |

Per step (synchronized timing): the network (cuDNN convolutions plus the fused norms) takes 13.59 s of 13.63 s with the fused kernels; gather, blend and finalize take 116 ms in plain PyTorch and 41 ms fused.
Correctness: fused vs plain PyTorch, labels agree on 99.985% of voxels and the uint8 probability differs by at most 6 (torch.compile vs plain PyTorch: 6; nnU-Net's predictor vs plain PyTorch: 59, from its float16 accumulators). A sabotaged run (instance norm epsilon 1.0) fails the same check. Timing noise (A/A): 0.5%.

Preregistered verdict (attempt 2 of 2, the first VOID on a correctness tolerance set too tight; both disclosed): **FAIL**. The bars were 1.10 x over nnU-Net's predictor (measured 1.098 x, a miss), 1.05 x over plain PyTorch (1.113 x, met) and 1.3 x for the fused instance norm over eager (3.12 x, met). torch.compile beats the fused kernels end to end on this GPU (fused is 0.913 x of its speed; fused plus compile 0.964 x). The fused kernels' gain is in memory traffic: they are 1.9 to 7.2 times faster than eager PyTorch, and about even with torch.compile per kernel (0.87 to 1.63 x).

### Streaming: public Vesuvius Challenge OME-Zarr CT over HTTPS from AWS S3 (us-east-1), HF Jobs `cpu-upgrade` workers (8 vCPU, 32 GB)

One worker, the same 2,048 chunks (4.29 GB, uint8 128^3, uncompressed) of PHerc0343, every reader's checksum identical:

| Reader | GB/s |
| --- | --- |
| tensorstore, defaults | 1.153 |
| scrollperf, 8 processes x 16 requests | 0.921 |
| scrollperf, 1 process x 64 requests | 0.249 |
| zarr-python 3, one slice of the box | 0.209 |
| zarr-python 3, chunk by chunk | 0.028 |

tensorstore is faster than scrollperf per worker (1.25 x); scrollperf with 8 processes is 33 x zarr-python's chunk-by-chunk read, and 8.9 x with one process (preregistered bar: 2 x; PASS).

Whole volumes, every chunk slot planned and present chunks fetched and checksummed (zero errors except where the row says otherwise):

| Volume (level 0) | Workers | Chunk slots | Present chunks | Bytes fetched | Wall | Aggregate GB/s |
| --- | --- | --- | --- | --- | --- | --- |
| PHercMAN5, 2.399 um, synchronized start, presence listed first | 16 | 4,654,712 | 717,823 | 1.505 TB | 116 s | 12.94 |
| PHerc0343, 8.64 um, starts spread over 5 minutes, no listing | 16 | 651,984 | 177,051 | 0.371 TB | 337 s | 1.10 (starts not synchronized) |
| PHercMANB, 2.399 um, 32 workers at 2,048 requests in flight, presence listed first | 32 | 24,810,808 | 7,448,147 | 15.620 TB | 764 s | 20.43 |
| PHercMANB, same volume, first run: 64 workers at 8,192 requests in flight | 64 | 24,810,808 | 7,447,591 fetched, 556 failed | 15.619 TB | 730 s | 21.40 (556 chunks, 0.007%, failed after 11 tries on S3 503 SlowDown) |

Scaling (preregistered bar: 16 workers at least 0.8 x 16 x one worker alone): one worker alone read the same 1/16 of PHercMAN5 at 0.948 GB/s, so the bar was 12.14 GB/s; 16 synchronized workers reached 12.94 GB/s, 0.85 of linear (PASS, attempt 2). The rerun of PHercMANB at the request rate that gave MAN5 zero retries read all 15.62 TB with zero errored chunks (922,696 retries absorbed); its zarr-python cross-check ran in 22 of 32 workers and matched in all 22, and could not run in 10 because zarr-python's own reads, which it does not retry, met the same 503s. Attempt 1 of the scaling test, without the presence listing, was VOID: 85% of its 4.65 million requests asked for chunks that do not exist, S3 answered 503 SlowDown to 1.15 million of them, and 5,857 chunks failed after 6 tries.

### Sharded loader: HF Jobs `l4x4` (4 x NVIDIA L4), torch 2.5.1, one process per GPU, 4 workers each

128^3 patches on a 64-voxel grid, in shuffled order, with flips and rotations, cut from a 1 GiB block of PHerc0343 CT held as a memory-mapped file, global batch 32, 300 steps, pinned memory, copied to each GPU:

| Loader | Samples/s | GB/s | Per GPU |
| --- | --- | --- | --- |
| scrollperf ShardedTorchLoader | 1772 | 3.72 | 0.96 GB/s |
| torch DataLoader + DistributedSampler | 1625 | 3.41 | 0.87 GB/s |

scrollperf is 1.09 x the standard loader (preregistered bar: at least 1.0 x; PASS). Every order control passed on the 4-GPU run: each step's global batch is exactly the union of the ranks' batches, the same seed gives the same order digest, another seed a different one, and a resume mid-epoch reproduces the rest. A run with a deliberate duplicate fails two of them, as it must.

The JSON records behind the tables are in [`results/`](results/); each merged streaming record also carries its retry total, requests in flight, per-worker settings and a sample of error messages by kind.

## Install

From a clone of this repository:

```bash
cd scrollperf                                # the commands below run in this folder
pip install -e ".[gpu,stream]"               # torch and triton for the kernels; requests, aiohttp, fsspec for streaming
pip install -e ".[nnunet]"                   # only to compare against nnU-Net v2's predictor
```

Python 3.10 or newer. The kernels need a CUDA GPU (tested on NVIDIA T4, sm75); their tests also run on CPU through Triton's interpreter (`TRITON_INTERPRET=1`, set automatically by the tests when no GPU is present).

## Use

Kernels in an nnU-Net v2 model:

```python
import torch
from scrollperf import infer
net = ...                                    # a dynamic_network_architectures ResidualEncoderUNet, eval mode, on cuda
net = infer.fuse_resenc(net)                 # instance norm (+ residual) + LeakyReLU now run in one fused kernel
vol = torch.from_numpy(block).cuda()         # (D, H, W) uint8 CT
norm = dict(lo=0.0, hi=212.0, mean=87.544, std=47.744)   # CTNormalization values from the model's plans.json
prob, label, timing = infer.predict_volume(net, vol, (192, 192, 192), norm, step=0.5, batch=2, impl="triton")
```

Streaming a public volume, one shard of eight:

```bash
python bench/stream_bench.py run \
  https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0343/volumes/20250521140437-8.640um-1.2m-116keV-masked.zarr/0 \
  --shard 3/8 --workers 64 --out shard3.json
python bench/stream_bench.py merge shard*.json --out all.json
```

Sharded loading:

```python
from scrollperf.loader import PatchDataset, ShardedTorchLoader
ds = PatchDataset([volume], patch_size=(128, 128, 128), stride=(64, 64, 64), augment=True)
dl = ShardedTorchLoader(ds, global_batch=32, seed=0, epochs=10, num_workers=4)   # rank and world from torch.distributed or RANK/WORLD_SIZE
for batch, indices in dl:                    # indices: the global sample ids, for checking order
    ...
state = dl.state_dict()                      # resume later at exactly this step, with any worker count
```

## How the kernels work

- **Gather + CT normalization.** nnU-Net normalizes the whole volume to float32 (4 bytes a voxel) and then slices patches from it. The fused kernel reads the uint8 volume (1 byte a voxel), clips, centres and scales, and writes the patch batch in the network's input dtype, in one pass. The input volume on the GPU is 4 times smaller.
- **Instance norm + residual + LeakyReLU.** Eager PyTorch runs the norm (two passes), the residual add and the activation as separate kernels. Large planes take two kernels: a split reduction writes per-chunk partial sums (shifted by the plane's first value, so E[x^2] minus E[x]^2 does not cancel), and an apply kernel combines the partials, normalizes, adds the residual and applies the activation. Planes up to 8,192 voxels (the deep stages) take one kernel and one pass. Statistics are float32 whatever the input dtype.
- **Blend.** nnU-Net adds each patch into float16 accumulators with two slice operations per patch. The fused kernel adds a whole batch of patches, all channels and the weight sum, into float32 accumulators in one launch with atomic adds; `deterministic=True` gives bit-identical sums run to run.
- **Finalize.** One pass computes the weighted mean, the softmax, a uint8 probability and the uint8 argmax.
- Convolutions stay with cuDNN.

## Tests

```bash
cd scrollperf && python -m pytest -q tests
```

The kernel tests compare each kernel with its PyTorch reference, including a fused copy of the full ResEnc L architecture against the unfused one, and a control that shows the comparison catches a wrong epsilon. The stream tests serve a local Zarr store over HTTP, with deleted chunks, a retried 503 and a truncated chunk that must fail the checksum control. The loader tests check the permutation is a bijection with pinned values, exact sharding, resume, worker elasticity and a two-process gloo run.

## Data and model credits

- CT: Vesuvius Challenge open data, PHerc0343 scan 20250521140437 (CC BY-NC 4.0, [scrollprize.org/data](https://scrollprize.org/data)). Only raw CT bytes were read for these benchmarks; no images, predictions or labels are published here.
- Model: [`scrollprize/surface_m7_nnunet`](https://huggingface.co/scrollprize/surface_m7_nnunet) (Apache-2.0), the nnU-Net component of the 1st-place solution of the Kaggle Vesuvius Challenge Surface Detection competition. Its outputs were used only to compare implementations with each other.
- nnU-Net v2 ([MIC-DKFZ/nnUNet](https://github.com/MIC-DKFZ/nnUNet), Apache-2.0): the Gaussian importance map and window steps follow its rules, reimplemented here.

## License

Apache-2.0 (see LICENSE).
