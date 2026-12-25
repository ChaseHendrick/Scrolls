# volcodec-compat: a volcomp encoder with a quality target per chunk

Writes lossy volcomp chunks that volcomp's own decoder reads, choosing each chunk's step to meet a largest error, PSNR or size; at equal quality its files are at most a few percent smaller than volcomp's, and it encodes slower.

| Field | Value |
| --- | --- |
| Id | `volcodec-compat` |
| Status | Experimental |
| Kind | script folder |
| Area | Data and downloads |
| Run | `cc -std=gnu2x -O2 -Iscripts/volcodec-compat -I"$VOLCOMP_DIR" scripts/volcodec-compat/vcc.c -lm -o vcc`, then `./vcc`; in C `#include "volcodec_compat.h"` |
| Code | `scripts/volcodec-compat/` |
| Tests | `tests/test_volcodec_compat.py` |
| Needs | A C compiler with `-std=gnu2x` (tested with gcc 13.3) and villa's `volcomp.h` 1.3.x, which is not in this repository (tested with 1.3.0, sha256 `a54e5736c7aca9285c3ea92358ca5ac24531cdb521a61c43b0da817a39f57241`); Python, numpy and scipy only for the tests |
| Runs on | x86-64 Linux; other systems are untested. One thread; a made-up volume of 256^3 voxels encoded in about 0.3 s at `q` 4 and in 1.0 and 11.9 s with two targets on a shared 4-core Intel Xeon (measured 2026-12-25, see [Cost and time](#cost-and-time)) |
| Network | None |
| Writes | The output file you name, through `OUT.PID.part` beside it; never over an existing file, except an earlier output of the same kind with `--overwrite` |
| Go-ahead | Not needed. Putting re-encoded scans in a shared bucket needs its owner's yes |
| License | MIT, with volcomp's notice: [`scripts/volcodec-compat/LICENSE`](../../scripts/volcodec-compat/LICENSE) |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

volcomp is Forrest McDonald's lossy codec for uint8 CT in chunks of 128^3 voxels; villa's `vc_reader` library reads it. It has one setting, the step `q`. This tool writes the same format with another encoder. It searches for each block's cheapest levels at a given error (a trellis search), fits the entropy tables for size, and can choose `q` for every chunk by itself so that the chunk meets a target: no voxel off by more than N, a PSNR, or a number of bytes. An error or PSNR target is checked by decoding with `volcomp_decode`; for a size only the stream's length is compared, and nothing is decoded.

**It missed its goal.** The goal, set before the measurement, was 20 % fewer bits than volcomp at equal quality. On the three recorded CT crops, from two scans, it saves 1.4 to 2.5 % at equal PSNR. By SSIM, a measure of structure, it is between 1.2 % smaller and 0.6 % larger. volcomp's format leaves an encoder little room. What remains useful is the target per chunk.

At the same `q` it is not the same trade: it can write more bytes than volcomp and be more exact, or fewer and be less exact. Compare the two at equal quality, not at equal `q`.

It also has a decoder, `vcc_decode`, with AVX-512 and 4-lane (NEON) kernels. The gain is small (see [Cost and time](#cost-and-time)).

Decoded data is an approximation of the scan. Nothing here shows that ink survives it.

**The format has no checksum.** A stream damaged after it was written can decode without an error, exit code 0, to wrong voxels: with one bit flipped at random, 102 of 250 trials did so (2026-12-25, one made-up chunk coded at `q` 4, 7,808 bytes); the other 148 were refused. That holds for every decoder of the format, not only `vcc`. Keep a sha256 of each file beside it and compare it before you decode.

## When to use it

- You write volcomp chunks and want a promise per chunk, such as no voxel off by more than 12 gray levels.
- You want a fixed size per chunk.

Do not use it:

- To save much space: it does not.
- When encoding time matters: volcomp's own encoder is faster at a fixed `q`, and a target takes several times longer still (see [Cost and time](#cost-and-time)).
- For lossless storage: use [volcodec](volcodec.md), or volcomp with `q` 0.
- For CT you will look for ink in, before you have compared ink maps from the original and the decoded data yourself.

## Quick start

```bash
export VOLCOMP_DIR=/path/to/villa/vc_reader/third_party/volcomp
cc -std=gnu2x -O2 -Iscripts/volcodec-compat -I"$VOLCOMP_DIR" scripts/volcodec-compat/vcc.c -lm -o vcc
./vcc encode --target maxerr:12 --shape 256,256,256 CROP.u8 CROP.vcs
./vcc decode CROP.vcs CROP.decoded.u8
./vcc bench CROP.vcs
sha256sum CROP.vcs > CROP.vcs.sha256        # the format has no checksum of its own
```

`CROP.u8` is a raw uint8 volume, z slowest, each side a multiple of 128. With `--q 4` in place of the target, a made-up noisy volume of 256^3 voxels gave, on 25 December 2026 on the machine of [Cost and time](#cost-and-time):

```
8 chunks (0 all-zero), 530451 bytes, 0.2529 bits/voxel, ratio 31.6, encode 0.31 s (avx512 kernels)
PSNR 29.73 dB, max error 44 (decoded with volcomp_decode)
```

It worked when the exit code is 0; with a target, the last line also says that it was met in every chunk.

## Checks and controls

- With the search off (`--rdo 0 --tables 0 --kernel volcomp`) the bytes must be `volcomp_encode`'s. That shows that every difference comes from the search.
- Every stream in the tests decodes with the unmodified `volcomp_decode`.
- `vcc_decode` must give `volcomp_decode`'s voxels when the kernels match: AVX-512 against volcomp's AVX2, 4-lane against volcomp's plain C. volcomp's own AVX2 and C decoders disagree by 1 on a few voxels, so `vcc_decode` with other kernels, or built with other flags, can too. `vcc bench` counts such voxels and gives no time when there are any.
- Sizes: `tests/test_volcodec_compat.py` computes the numbers below from [the recorded rows](../evidence/2026-10-18-volcodec-compat/rows.json).

| Scan and voxel size | Crops | Bits at equal PSNR | Bits at equal SSIM | Goal of -20 % |
| --- | --- | --- | --- | --- |
| PHerc1667, 1.13 um | 2 | -1.4 % | -1.2 % | missed |
| PHerc0009B, 8.64 um | 1 | -2.5 % | +0.6 % | missed |

The crops come from the Vesuvius Challenge open data (CC BY-NC 4.0): PHerc1667, volume `20260323082859-1.129um-0.2m-59keV-masked.zarr`, and PHerc0009B, volume `20250521125136-8.640um-1.2m-116keV-masked.zarr`. This repository holds their sizes and errors only, no voxels.

These are BD-rates: the mean difference in bits over the range of quality both encoders cover, from six values of `q` (1 to 32), volcomp 1.3.0 run on the same crops, on 18 October 2026. The rows named `volcodec-compat-fast` are the same encoder with `--window 1`, its faster setting; no number on this page uses them. The run had eight crops of five scans; five of the crops are left out of this repository; the goal was missed on those too, but their rows are not published, so that cannot be checked here. The largest error of a voxel is often higher than volcomp's from `q` 8 up: 199 against 183 at `q` 32 on PHerc0009B.

Not checked: ink, arm64 hardware, scans beyond that run.

Claim label: Null (the goal of 20 % smaller files was missed). The sizes are measurements on three crops, not a result for other scans.

## Commands and options

### `vcc`

```
usage: vcc encode|decode|chunk-encode|chunk-decode|info|bench|version ...
  vcc encode [--q Q | --target psnr:DB|maxerr:N|bytes:N] [--json] [--overwrite] --shape Z,Y,X IN.u8 OUT.vcs
  vcc decode [--kernel auto|volcomp|avx512|vec4|c] IN.vcs OUT.u8
```

`vcc chunk-encode [OPTIONS] IN128.u8 OUT.volc` writes one 128^3 chunk as one volcomp stream, the bytes a zarr chunk holds; `vcc chunk-decode [--kernel K] IN.volc OUT128.u8` reads one. `vcc info IN.vcs` lists the chunks and their `q`. `vcc bench [--kernel K] [--reps R] [--json] IN.vcs` compares and times the two decoders. `vcc version` prints the versions and kernels.

| Option | Default | Meaning |
| --- | --- | --- |
| `--shape Z,Y,X` | required for `encode` | Each side a multiple of 128 |
| `--q Q` | `4` | Step, 1 to 255; with a target, where the search starts (the same range) |
| `--target psnr:DB`, `maxerr:N` or `bytes:N` | none | Per chunk: the largest `q` found with that PSNR or largest error, or the smallest found with at most N bytes |
| `--q-min Q`, `--q-max Q` | `1`, `255` | The range the target search covers |
| `--lam L` | `2.0` | Weight of bits against squared error, in units of q^2 per bit, 0 to 1,000,000; negative means the default |
| `--window W` | `4` | Trellis predecessors kept per coefficient; 1 is faster |
| `--iters I` | `1` | Passes of the search |
| `--promote P` | `0.4` | Coefficients below the threshold may be raised to level 1 from P steps up; 0.8 turns it off |
| `--dc-range R`, `--no-dc-trellis` | `4`, on | Levels tried on each side of each block's mean, 0 or more (above 8 counts as 8), or no such search |
| `--tables 0\|1` | `1` | 0: volcomp's entropy tables; 1: fitted for size |
| `--rdo 0\|1` | `1` | 0: volcomp's own quantizer |
| `--kernel K` | `auto` | `auto`, `volcomp`, `avx512`, `vec4` (also `neon`) or `c`. The bytes written can depend on it |
| `--no-measure` | off | Skip decoding for the summary's error |
| `--reps R` | `5` | `bench` only: timed passes of each decoder |
| `--json` | off | `encode` and `bench`: one JSON line |
| `--overwrite` | off | `encode` and `chunk-encode`: replace an earlier output of the same kind |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `VOLCOMP_DIR` | unset | For the tests and the commands above: the folder with `volcomp.h` |
| `CC` | `cc` | The tests' C compiler |
| `VCC_QUICK` | unset | `0` runs `test_compat.c` in full |

## Python API

Not applicable: the tool is C. `vcc_options_default(&opts)`, `vcc_encode(src, &opts, dst, VOLCOMP_ENCODE_BOUND, &n, &info)` and `vcc_decode(enc, n, dst, cap, VCC_KERNEL_AUTO)` are described in `volcodec_compat.h`.

## Inputs

- `encode`: raw uint8, z slowest, exactly Z x Y x X bytes. The whole volume and its output are held in memory.
- `chunk-encode`: 2,097,152 bytes, one 128^3 chunk.
- `decode`, `info`, `bench`: a `.vcs` file of this tool. `chunk-decode`: one volcomp chunk. None of them carries a checksum, so bring your own (see [What it does](#what-it-does)).

## Outputs

- `.volc`: a plain volcomp chunk. Put it where a zarr array with the volcomp codec keeps its chunks; volcomp's decoder takes `q` from the chunk itself.
- `.vcs`: this tool's own container of such chunks. Only `vcc` reads it. A chunk that is all zero is recorded as empty.
- `encode --json`: `shape`, `chunks`, `zero_chunks`, `bytes`, `bpv` (bits per voxel), `enc_s` (seconds, null when no chunk was coded), `kernel`, `targets_met` (chunks; all of them without a target), `mse`, `max_err`, `psnr` (null when nothing differs), and `q` per chunk, 0 for an empty one.
- `bench --json`: `chunks`, `differ` (voxels), `max_diff`, `reps`, and per decoder `kernels`, `median_s`, `min_s` and `max_s`, or null when the decoders differ.

| Exit code | Meaning |
| --- | --- |
| `0` | Done; `bench`: the decoders agree. Not a sign that a decoded file was undamaged |
| `1` | A chunk could not be coded or decoded, also because `--q`, `--lam`, `--promote`, `--dc-range` or a target is a number out of its range; `bench`: the decoders differ |
| `2` | A wrong command line, or a file that cannot be read or may not be written |
| `3` | Written, but at least one chunk misses its target |

## Failure modes

Damage is not always caught. The messages below show some of it; a damaged stream can also decode to wrong voxels with exit code 0 and no message. Only a checksum you kept, such as a sha256 beside the file, tells you.

| What you see | Why | What to do |
| --- | --- | --- |
| Nothing: exit 0, but wrong voxels | A damaged stream that still parses; the format has no checksum | Compare the file with its sha256 before you decode; make it again if they differ |
| `volcomp.h: No such file or directory` | `VOLCOMP_DIR` is not set or wrong | Point it at villa's `vc_reader/third_party/volcomp` |
| `vcc: input size does not match --shape` | The input is cut off, or the shape is wrong | Check both |
| `vcc: not a .vcs file (version 1)`, `vcc: bad .vcs header`, `vcc: bad .vcs index: the file is cut off or damaged` | Another file, one that is cut off, or damage to the header or the index of chunks (not to the chunks themselves) | Make it again |
| `vcc: chunk N: REASON`, from `chunk-encode` and `chunk-decode` `vcc: REASON`, exit 1 | volcomp's reason: `corrupt stream` for damage it noticed, `invalid argument` for an option out of its range | Make the file again, or correct the option |
| `vcc: the output exists: give a new name or --overwrite` | The output is there already | Choose |
| `vcc: the output exists: another program made it meanwhile; not replaced` | A file got the output's name while `vcc` worked | Give a new name |
| `vcc: the output exists: give a new name` | `decode` never replaces a file, since raw data has no mark to know it by | Give a new name |
| `vcc: the output exists and is not a file of this kind: not replaced`, `vcc: the output is the input`, `vcc: the output exists and is not a regular file` | `--overwrite` would destroy something else | Give a new name |
| `vcc: no stored chunk to decode: nothing was compared or timed` | `bench` on a volume of zeros | Use one with data |
| `target met in M of N chunks`, exit 3 | The target is out of reach between `--q-min` and `--q-max` | Loosen it |

## How it works

1. Each 16^3 block goes through volcomp's transform. For every coefficient a dynamic program chooses zero, the nearest level or one below, minimizing squared error + lambda * bits, with lambda = 2 q^2 and the bits taken from the chunk's own entropy tables.
2. The block means get a small search of their own, and the entropy tables are rounded for the smallest size.
3. A target is met by a search over `q`; for an error or a PSNR every trial is decoded with `volcomp_decode` and measured, for a size only its length is compared.
4. The stream is put together with volcomp's own functions, so its syntax is volcomp's.

## Cost and time

Measured 2026-12-25 on a shared 4-core cloud machine (Intel Xeon, 2.6 GHz, AVX-512) under other load (load average about 5), gcc 13.3 `-O2`, one thread. Input: a made-up noisy volume of 256^3 voxels, `q` 4.

| Step | Seconds | Checked |
| --- | --- | --- |
| Encode, this encoder | 0.27 to 0.34 (four runs) | decoded with `volcomp_decode` |
| Encode, volcomp's quantizer, tables and kernels | 0.13 (three runs) | as above |
| Decode, `volcomp_decode` (AVX2) | median 0.057 and 0.058, range 0.038 to 0.068 (two sessions of 21 passes) | the reference |
| Decode, `vcc_decode` (AVX-512) | median 0.043 and 0.047, range 0.035 to 0.057 | the same voxels |

With an error target every chunk is encoded and decoded several times: one run each took 1.0 s for `maxerr:50`, which was met, and 11.9 s for `maxerr:12`, which this noisy volume cannot meet.

So encoding at a fixed `q` took a little over twice as long, and decoding about a fifth less by the medians, with ranges that overlap. The speeds in the recorded rows are another measurement: 18 October 2026, the three CT crops of 256^3 voxels, a shared 4-core Intel Xeon with AVX-512 at a load average of 30 to 39, one thread, gcc 13.3 `-O3` (not `-O2` as above), best of 3 runs. There the encoder mostly ran at 0.2 to 0.8 times volcomp's speed, and its streams decoded neither clearly faster nor slower.

Memory: the volume, its output and about 40 MB of work space.

## For agents

- **Command:** `./vcc encode --target maxerr:N --shape Z,Y,X --json IN.u8 OUT.vcs`; `./vcc bench --json OUT.vcs`.
- **Parse:** `bytes`, `max_err`, `psnr`, `targets_met` against `chunks`; for `bench`, `differ`.
- **Rerun:** Needs a new output name, or `--overwrite` for `encode` and `chunk-encode`.
- **Success:** Exit 0.
- **Not a pass:** Exit 0 from a decoder on a file whose sha256 you did not compare; exit 3 (written, target missed); fewer bytes at the same `q`, which is not a saving at equal quality.
- **Go-ahead:** Nothing to run it; replacing shared data needs a yes.
- **Never:** Delete the original scan because a compressed copy exists; call the copy safe for ink.

## Tests

`VOLCOMP_DIR=... python3 -m unittest tests.test_volcodec_compat -v`: twelve tests. Eleven compile the code and skip without a compiler and `volcomp.h`: `test_compat.c` against volcomp with and without AVX2, a round trip, the targets, refused overwrites, cut-off and damaged files, flipped bits that go unnoticed, wrong arguments, option values out of range, `bench`. The twelfth computes the table above and fails if the recorded rows no longer give the numbers in the table, or if the goal were met. Not covered: arm64, macOS, ink.

## History

- 2026-12-25: first public version (built on public `main` at `284f5ad2`), with `bench`, the overwrite rules and the check for cut-off files new.

## Related

- [volcodec](volcodec.md): the lossless codec for the same chunks, a format of its own.
- [vc3d-io](vc3d-io.md): reads volcomp chunks in Python through villa's library.
