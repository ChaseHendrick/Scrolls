# volcodec_ng (lossless): the C sources behind `kit volcodec`

Lossless `uint8` volumetric codec for micro-CT: one 128^3 chunk per stream, meant to sit inside zarr v3
`sharding_indexed` like volcomp. Every voxel decodes exactly as it was stored. A chunk starts with the magic `VCNG`.

How it codes a chunk (mode 6): each voxel is predicted from 40 of 82 causal neighbours (in the same row, the three
rows above and the two previous slices), with weights fitted per chunk by least squares and stored in the stream as
integers; the prediction runs in 16-bit fixed point, as vc-delta3d's LPC does. The prediction error is coded with
static rANS tables, one per activity class of already decoded neighbours, in 32 interleaved states, and rows are
rebuilt on a wavefront so the decoder works on many voxels at once. Constant chunks take 13 bytes; a chunk that would
not shrink is stored raw. The decoder is integer only, so every platform and build decodes the same voxels, and the
encoder writes the same bytes on every build. The decoder also reads mode 5, the earlier lossless mode of this format.

Files (MIT, see `LICENSE`; the rest of Scrolls is Apache-2.0):

- `volcodec_ng_lossless.h`: the single header (all functions `static`), generated from Chase Hendrick's volcodec-ng
  source; it keeps only the lossless chunk modes (2 raw, 3 constant, 5 and 6 lossless; the encoder writes 6).
  Chunks of any other `VCNG` mode are refused with "chunk mode not supported", and a mode 6 stream of another
  version with "unsupported stream version".
- `volcodec_ng_lib.{h,c}`: compiles the header once and exports a plain C surface (`volcodec_ng_lib_encode`,
  `volcodec_ng_lib_decode`, `volcodec_ng_lib_is_chunk`, `volcodec_ng_lib_chunk_mode`, `volcodec_ng_lib_kernels`,
  `volcodec_ng_lib_format_revision`).

Build by hand: `cc -O2 -shared -fPIC -o libvolcodec_ng.so volcodec_ng_lib.c -lm`. `kit volcodec` does this for you
on first use.

## Portability

No arch flags: on x86-64 the header compiles AVX2 kernels with a target attribute and selects them at runtime; on
arm64 (little-endian, GCC or Clang) it uses NEON kernels; other targets use the plain C kernels. All of them give the
same bytes. `volcodec_ng_lib_kernels()` reports `"avx2"`, `"neon"` or `"c"`.

## Format pin

`python3 -m kit volcodec selftest` encodes five integer-only chunks and checks the FNV-1a 64 hash of the five
streams against `cda62457224282e0`, the value the codec source writes. A format change fails it. Mode 6 streams
carry their own version byte, so a later change to mode 6 is refused by older builds instead of misread.
