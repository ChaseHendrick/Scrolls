# volcodec: lossless compression of 128^3 CT chunks (VolCodec)

`python -m kit volcodec` encodes and decodes 128^3 uint8 CT chunks with VolCodec's lossless mode (volcodec_ng), checks the format against its pinned streams, and benchmarks it against zlib and lzma on your own chunks; every voxel decodes exactly.

| Field | Value |
| --- | --- |
| Id | `volcodec` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Data and downloads |
| Run | `python -m kit volcodec selftest`, `python -m kit volcodec encode`, `python -m kit volcodec decode`, `python -m kit volcodec bench`, `python -m kit.volcodec`, `from kit import volcodec` |
| Code | `kit/volcodec.py`, `kit/volcodec_ng/volcodec_ng_lossless.h`, `kit/volcodec_ng/volcodec_ng_lib.h`, `kit/volcodec_ng/volcodec_ng_lib.c`, `kit/volcodec_ng/LICENSE` (MIT), `kit/volcodec_ng/README.md`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_volcodec.py` |
| Needs | Python 3.10 or newer, standard library only; a C compiler on `PATH` (`cc`, or `CC`) the first time, or `VOLCODEC_LIB` naming a built library. Checked with gcc 13 on Linux x86-64 |
| Runs on | Any CPU. One chunk encodes at about 80 MB/s and decodes at about 217 MB/s on one core (measured 2026-12-05, Intel Xeon at 2.10 GHz, AVX2 kernels); the first call compiles the library in about 2 s |
| Network | None |
| Writes | The compiled library once, `~/.cache/scrolls-volcodec/libvolcodec_ng-DIGEST.so` (or under `$XDG_CACHE_HOME`); `encode` and `decode` write the file you name. Nothing else |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it, in the Scrolls kit release entry |
| Checked | 2026-12-05 against commit `fbf3687` |

## What it does

VolCodec is Chase Hendrick's codec for scroll CT. Its lossless mode, volcodec_ng mode 6, codes one 128^3 uint8 chunk (2,097,152 voxels, z-major, the layout of an uncompressed zarr chunk) at a time: each voxel is predicted from 40 already decoded neighbours with weights fitted per chunk, and the prediction error is rANS coded with tables chosen by local activity. A constant chunk takes 13 bytes; a chunk that would not shrink is stored raw (mode 2). Decoding is integer only, so every machine decodes the same voxels, and the encoder writes the same bytes on every build.

The C sources were written for villa (villa PR [#2232](https://github.com/ScrollPrize/villa/pull/2232), closed unmerged on 23 Oct 2026). Here they stand alone: `kit volcodec` compiles them once with your C compiler and calls them through ctypes, so you can compress chunks, check the format and measure it on your data. It does not read or write zarr stores by itself and does not plug into VC3D.

The sources keep their MIT license (`kit/volcodec_ng/LICENSE`, Copyright Chase Hendrick); the rest of Scrolls is Apache-2.0 (see `NOTICE`).

## When to use it

- Storing or moving CT chunks you will need back bit for bit (training data, archives, transfers).
- Checking how much a lossless codec would save on your own scan before you convert a store.

Do not use it:

- For lossy compression: this is the lossless mode only.
- For chunks other than 128^3 uint8: the codec refuses them. Re-chunk first.

## Quick start

```bash
python3 -m kit volcodec selftest
python3 -m kit volcodec bench CHUNK.u8 [CHUNK.u8 ...]
```

CHUNK.u8 is one raw 128^3 uint8 chunk, 2,097,152 bytes, such as an object of an uncompressed level 0 zarr v2 volume on the Vesuvius Challenge open-data bucket.

What `selftest` printed (2026-12-05):

```
pin chunk 0: 13 bytes, mode 3, exact
pin chunk 1: 2097164 bytes, mode 2, exact
pin chunk 2: 40411 bytes, mode 6, exact
pin chunk 3: 1098221 bytes, mode 6, exact
pin chunk 4: 406067 bytes, mode 6, exact
streams fnv1a cda62457224282e0 (pinned cda62457224282e0), kernels avx2: PASS
```

It worked when the last line says PASS.

## Checks and controls

Two checks can fail. The format pin: `selftest` encodes five integer-only chunks (constant, noise, ramp, noisy blocks, a thin layer in air) and compares the FNV-1a 64 hash of the five streams with `cda62457224282e0`, the value the codec source writes and villa branch `volcodec-ng-lossless` pins in its C++ test; the binding did not produce it. `tests/test_volcodec.py` flips one voxel of one pin chunk and requires the hash to change. Every round trip is compared byte for byte, in `selftest`, in `bench` (for all three codecs) and in the tests; a truncated stream and a stream of an unsupported mode must be refused.

Measured 2026-12-05 with `bench` (one core, Intel Xeon at 2.10 GHz, AVX2), on public Vesuvius Challenge open-data chunks of the shared codec benchmark crops that are on no prize list (the crops' chunk sha256 checked before use):

| Chunks | Codec | Ratio | Bits per voxel | Encode MB/s | Decode MB/s |
| --- | --- | --- | --- | --- | --- |
| PHerc1667, 1.13 um, 16 chunks | volcodec_ng | 7.00 | 1.14 | 83 | 217 |
| | zlib level 9 | 1.64 | 4.89 | 22 | 160 |
| | lzma preset 6 | 2.19 | 3.66 | 1.4 | 50 |
| PHerc0009B, 8.64 um, 8 chunks | volcodec_ng | 2.47 | 3.25 | 79 | 217 |
| | zlib level 9 | 1.18 | 6.79 | 29 | 150 |
| | lzma preset 6 | 1.39 | 5.76 | 2.4 | 33 |

All round trips were exact. Not measured here: zstd, blosc, volcomp's lossless mode and other codecs; arm64 and NEON kernels; multithreaded throughput.

Claim label: Sourced fact for the pinned hash (the codec source's value); Model output does not apply. The ratios are our measurement on the chunks named, not a claim about other scans.

## Commands and options

### `python -m kit volcodec selftest`

```
usage: python -m kit volcodec selftest [-h] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | Print `{ok, fnv1a, expected, kernels, chunks: [{chunk, bytes, mode, exact}]}` |

### `python -m kit volcodec encode`

```
usage: python -m kit volcodec encode [-h] chunk out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `chunk` | required | A raw 128^3 uint8 chunk file |
| `out` | required | Where to write the stream |

### `python -m kit volcodec decode`

```
usage: python -m kit volcodec decode [-h] stream out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `stream` | required | A volcodec_ng stream |
| `out` | required | Where to write the 2,097,152 voxel bytes |

### `python -m kit volcodec bench`

```
usage: python -m kit volcodec bench [-h] [--repeat REPEAT] [--json] chunks [chunks ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `chunks` | required | One or more raw chunk files |
| `--repeat REPEAT` | `1` | Time each codec this many times per chunk and use the mean |
| `--json` | off | Print `{chunks, raw_bytes, kernels, codecs: [...]}` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `encode(chunk)` | `bytes`, the stream | `CodecError` | `chunk`: 2,097,152 bytes or a uint8 array |
| `decode(stream)` | `bytes`, 2,097,152 voxels | `CodecError` | |
| `chunk_mode(stream)` | 2, 3, 5, 6 or -1 | `CodecError` (no library) | -1: not a volcodec_ng stream |
| `kernels()` | `"avx2"`, `"neon"` or `"c"` | `CodecError` | |
| `library_path()` | `Path` of the built library | `CodecError` | Compiles on first use |
| `selftest()` | record with `ok` | `CodecError` | |
| `bench(paths, repeat=1)` | record | `CodecError`, `OSError` | |
| `pin_chunk(kind)`, `fnv1a(h, data)` | `bytes`, `int` | | The pin chunks and hash |
| `add_arguments(parser)`, `run(args)`, `main(argv=None)` | exit code | | Command line wiring |

## Inputs

A chunk: 2,097,152 bytes of uint8 voxels, z-major (index = (z * 128 + y) * 128 + x), the bytes of one uncompressed 128^3 zarr chunk. A stream: bytes that start with `VCNG`, revision 2.

## Outputs

`encode` writes the stream (13 bytes to 2,097,164 bytes); `decode` writes the chunk. `bench` record per codec:

| Field | Type | Meaning |
| --- | --- | --- |
| `codec` | string | `volcodec_ng`, `zlib-9` or `lzma-6` |
| `ratio` | float | Raw bytes over coded bytes, all chunks together |
| `bits_per_voxel` | float | 8 over the ratio |
| `enc_MBps`, `dec_MBps` | float | Megabytes (10^6) of raw voxels per second, one thread |
| `exact` | bool | Every chunk decoded to its original bytes |
| `bytes` | int | Coded bytes, all chunks |

| Exit code | Meaning |
| --- | --- |
| `0` | Done; for `selftest` and `bench`, every check passed |
| `1` | A round trip or the pinned hash did not match |
| `2` | Bad arguments, an unreadable file, no compiler, or a codec error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `kit volcodec: no C compiler (cc) on PATH: install one (Xcode command line tools, gcc or clang) or set VOLCODEC_LIB to a built library` | No compiler | Install one, or build by hand (`kit/volcodec_ng/README.md`) and set `VOLCODEC_LIB` |
| `kit volcodec: compiling volcodec_ng failed: ...` | The compiler refused the sources | Read the compiler output; try `CC=clang` |
| `kit volcodec: a chunk is 2097152 bytes (128^3 uint8, z-major), not N` | Wrong size | Give one whole 128^3 uint8 chunk |
| `kit volcodec: a chunk is uint8, not DTYPE` | An array of another type | Convert to uint8 first, if that is lossless for your data |
| `kit volcodec: decode failed: corrupt stream` | Truncated or damaged stream | Re-copy it |
| `kit volcodec: decode failed: chunk mode not supported` or `unsupported stream version` | A stream from the lossy modes or a newer format | Decode it with the codec that wrote it |
| `kit volcodec: the library writes format revision N, not 2` | `VOLCODEC_LIB` names another build | Unset it to compile from these sources |
| `kit volcodec: encode failed: ...` | The codec refused the chunk | Report it with the chunk |
| `kit volcodec: --repeat must be 1 or more` | `--repeat 0` | Use 1 or more |
| `selftest` prints FAIL | The sources or the compiler changed the format | Do not use the build; report it |

## How it works

1. `library_path` hashes the three source files (`SOURCES`) and looks for `libvolcodec_ng-DIGEST.so` in the cache; if missing it runs `CC -O2 -shared -fPIC -o LIB volcodec_ng_lib.c -lm` and renames the result into place, so an edited source gets a new library.
2. `_load` opens it with ctypes, declares the six C functions and refuses any format revision but 2 (`FORMAT_REVISION`).
3. `encode` calls `volcodec_ng_lib_encode` into a buffer of `volcodec_ng_lib_encode_bound()` bytes; `decode` calls `volcodec_ng_lib_decode` into 2,097,152 bytes. Status codes map to the messages in `STATUS`.
4. `selftest` builds the five pin chunks with the same xorshift32 generator as the codec source's test (seed `0x9E3779B9 + kind`), encodes them, checks each round trip and mode (`PIN_MODES`), and hashes the five streams with FNV-1a 64 against `PIN_FNV`.

The codec itself is described in `kit/volcodec_ng/README.md` and the header's comments.

## Cost and time

`selftest`: about 4 s, mostly building the pin chunks in Python. The unit tests: about 11 s. `bench` on 24 chunks: about 1 minute, mostly lzma. All measured 2026-12-05 on a 4-core cloud container. Rents nothing.

## For agents

- **Command:** `python3 -m kit volcodec selftest --json`, then `python3 -m kit volcodec bench CHUNK.u8 ... --json`.
- **Parse:** `ok` from `selftest`; per codec `ratio`, `bits_per_voxel`, speeds and `exact` from `bench`.
- **Rerun:** Safe; the library is reused from the cache, outputs are overwritten.
- **Success:** Exit 0, `ok: true`, every `exact: true`.
- **Not a pass:** A ratio on one scan read as a ratio for others; a speed from one thread read as a multithreaded speed.
- **Go-ahead:** Nothing.
- **Never:** Benchmark on reserved or held-out data; edit the C sources without rerunning `selftest` (the pin must still hold).

## Tests

`python3 -m unittest tests.test_volcodec -v`: the pinned hash and modes, a one-voxel change breaking the hash, a deterministic exact round trip in mode 6, refusals (wrong size, truncated stream, unsupported mode, not a stream), the command line, and the error without a compiler. The codec tests skip on a machine with no C compiler. Not tested here: arm64 builds.

## History

- 2026-12-05: first version in Scrolls. The C sources are Chase Hendrick's from villa branch `volcodec-ng-lossless` at `e1770003b` (villa #2232, closed 23 Oct 2026), unchanged except the README; the Python binding and command line are new.

## Related

- [voltransform](voltransform.md): volume transforms and codec entries on the open-data bucket.
- [`kit/volcodec_ng/README.md`](../../kit/volcodec_ng/README.md): the codec's format and portability.
