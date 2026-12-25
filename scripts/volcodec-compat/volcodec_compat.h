/* volcodec_compat.h: a volcomp-compatible encoder for uint8 scroll CT.
 *
 * It writes volcomp streams (format version 1, chunk mode 0, the lossy 16^3 DCT codec).
 * volcomp_decode and volcomp_decode_block read its output unchanged (test_compat.c checks both);
 * other volcomp readers, such as VC3D's VcDataset, volcomp-zarr and the WASM build, should decode
 * it too, but were not tested. What it adds over volcomp_encode, all on the
 * encoder side:
 *
 *   - rate-distortion optimized quantization (RDOQ): a trellis over each block's run, level and
 *     end-of-block tokens that minimizes J = D + lambda R, with D the squared error of the
 *     coefficient that volcomp's decoder will reconstruct (its dequantizer offsets included) and
 *     R the bits under this chunk's own tANS tables, refreshed over `iters` passes. It drops
 *     isolated small coefficients, trims block tails, lowers levels by one where that pays, and
 *     may raise a sub-threshold coefficient to level 1 where the step law left it far too coarse;
 *     lambda = lam * q^2;
 *   - a DC trellis per substream (DC levels are DPCM coded within a substream; volcomp's DC
 *     step is q/8, finer than any viewer can see, so moving a DC level a few steps buys bits);
 *   - tANS frequency tables normalized to minimize the coded size (volcomp rounds proportionally);
 *   - q chosen per chunk against a target: PSNR or maximum absolute error, checked by decoding
 *     the stream with volcomp_decode itself, or bytes, where only the stream's length is compared;
 *   - optionally, a check of whether volcomp_decode_smooth would bring the chunk closer to the
 *     source (a hint for the writer; it is not part of the stream);
 *   - forward-transform kernels: AVX-512 (picked at run time on x86-64), NEON (aarch64, written as
 *     4-lane GCC/Clang vector code), and volcomp's own AVX2 and C kernels.
 *
 * With rdo = 0 and tables = 0 and the volcomp kernels the output is byte for byte volcomp_encode's
 * (test_compat.c checks it), so every gain can be traced to one of the steps above.
 *
 * vcc_decode is volcomp's decoder with AVX-512 and 4-lane (NEON) inverse transforms that mirror
 * volcomp's AVX2 and C kernels operation for operation, so it returns volcomp_decode's voxels.
 *
 * Use: #include "volcodec_compat.h" with villa's volcomp.h (1.3.x, vc_reader/third_party/volcomp)
 * on the include path; C23 or gnu2x, like volcomp. Everything is static. This header reuses
 * volcomp's own static tokenizer, tANS coder, table writer and transforms, so the stream syntax is
 * volcomp's by construction; vcc_encode allocates its scratch with VOLCOMP_MALLOC (about 40 MB).
 *
 * MIT License, Copyright (c) 2026 Chase Hendrick (see LICENSE beside this file). The stream assembly in
 * vcc__write_stream and the quantizer and DC rules in vcc__extract follow volcomp 1.3.0's
 * vf_encode_lossy and vf_analyse_block: volcomp, Copyright (c) 2026 SuperOpt (Forrest McDonald),
 * https://github.com/SuperOptimizer/volume-compressor, MIT License. */
#ifndef VOLCODEC_COMPAT_H
#define VOLCODEC_COMPAT_H

#include <float.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "volcomp.h"

/* the volcomp internals this file builds on (volcomp 1.3.x, format version 1) */
_Static_assert(VOLCOMP_FORMAT_VERSION == 1u, "volcodec_compat.h needs volcomp format version 1");
_Static_assert(VF_NMODELS == 10u && VF_NTOK == 32u && VF_PROB_BITS == 10u && VF_NSUB == 32u &&
                   VF_BLOCKS_PER_SUB == 16u && VF_DC_CTX == 9u && VF_TOK_EOB == 31u,
               "volcodec_compat.h was written against volcomp 1.3.x internals");

#define VCC_VERSION_STRING "0.1.0"

#ifndef VCC_REALLOC
#define VCC_REALLOC(p, n) realloc(p, n)
#endif

/* AVX-512 kernels on x86-64; VOLCOMP_NO_AVX2 (volcomp's plain-C build) or VCC_NO_AVX512 leaves them out */
#if defined(__x86_64__) && !defined(_MSC_VER) && !defined(VCC_NO_AVX512) && !defined(VOLCOMP_NO_AVX2)
#define VCC_HAVE_AVX512 1
#define VCC_TARGET_AVX512 __attribute__((target("avx512f")))
#else
#define VCC_HAVE_AVX512 0
#define VCC_TARGET_AVX512
#endif
#if defined(__aarch64__) || defined(_M_ARM64)
#define VCC_HAVE_NEON 1
#else
#define VCC_HAVE_NEON 0
#endif

typedef enum vcc_target {
  VCC_TARGET_NONE = 0,   /* encode at q                                                   */
  VCC_TARGET_PSNR = 1,   /* largest q whose decoded chunk has PSNR >= value (dB, peak 255)  */
  VCC_TARGET_MAXERR = 2, /* largest q whose decoded chunk has max |error| <= value          */
  VCC_TARGET_BYTES = 3,  /* smallest q whose stream has at most value bytes                 */
} vcc_target;

typedef enum vcc_kernel {
  VCC_KERNEL_AUTO = 0,      /* AVX-512 if the CPU has it, NEON on aarch64, else volcomp's own */
  VCC_KERNEL_VOLCOMP = 1,   /* volcomp's dispatch: its AVX2+FMA kernels or its C kernels     */
  VCC_KERNEL_AVX512 = 2,    /* x86-64 with AVX-512F only                                      */
  VCC_KERNEL_VEC4 = 3,      /* 4-lane vector code: NEON on aarch64, SSE2 on x86-64            */
  VCC_KERNEL_C = 4,         /* volcomp's plain C kernels                                      */
} vcc_kernel;

typedef struct vcc_options {
  float q;             /* quantizer step, [1,255] (1/256 precision); with a target, where the search starts */
  float lam;           /* RDO lambda in units of q^2 per bit, at most VCC_LAM_MAX; < 0 picks VCC_LAM_DEFAULT */
  int rdo;             /* 0: volcomp's dead-zone quantizer; 1: trellis RDOQ                                 */
  int window;          /* trellis predecessors kept per coefficient (default 4; 1 is the fast setting)     */
  int iters;           /* RDO passes (default 1): the first takes its rates from volcomp's own levels, each
                          further pass from the pass before it                                           */
  float promote;       /* sub-threshold coefficients with |c|/step >= promote may be raised to level 1
                          (volcomp's own threshold is 0.8, so 0.8 or more turns this off; default 0.4)   */
  int dc_trellis;      /* 1: DC trellis per substream (default); needs rdo = 1                             */
  int dc_range;        /* DC levels tried on each side of the rounded one, 0 or more (default 4; above 8: 8) */
  int tables;          /* 0: volcomp's proportional table rounding; 1: size-optimized (default)            */
  int target;          /* vcc_target                                                                       */
  double target_value; /* dB, voxels or bytes                                                              */
  float q_min, q_max;  /* search range for a target (default 1 and 255)                                    */
  int kernel;          /* vcc_kernel for the forward transform (vcc_decode takes its own)                  */
  int check_smooth;    /* also decode with volcomp_decode_smooth and report which is closer to the source  */
  int lam_mode;        /* 0: lambda = lam q^2; 1: lambda = lam * (estimated MSE of volcomp's quantizer at q)  */
} vcc_options;

typedef struct vcc_info {
  float q;               /* the q the stream carries                                           */
  size_t bytes;          /* stream length                                                      */
  int measured;          /* 1 when mse and max_err come from volcomp_decode of the stream      */
  double mse;            /* mean squared error of the decoded chunk                            */
  double mse_est;        /* the encoder's own estimate (transform domain, + 1/12 for rounding)  */
  int max_err;           /* max |decoded - source|                                             */
  int target_met;        /* 1 if a target was asked for and the stream meets it                */
  int trials;            /* encodes a target search ran                                        */
  uint32_t nnz_plain;    /* AC levels volcomp's quantizer would code at this q                 */
  uint32_t nnz;          /* AC levels in the stream                                            */
  double mse_smooth;     /* with check_smooth: MSE of volcomp_decode_smooth (strength 2, gated) */
  int smooth_better;     /* with check_smooth: 1 if that reconstruction is closer              */
  const char *kernel;    /* forward-transform kernels used                                     */
} vcc_info;

#define VCC_LAM_DEFAULT 2.0f
#define VCC_LAM_MAX 1e6f /* far past any use; keeps lambda times bits finite in a float */
#define VCC_WINDOW_DEFAULT 4
#define VCC_PROMOTE_DEFAULT 0.4f

static inline void vcc_options_default(vcc_options *o);
/* Encode one 128^3 uint8 chunk (z-major) as a volcomp lossy stream. dst_cap >= VOLCOMP_ENCODE_BOUND
 * always suffices. info may be NULL. Returns VOLCOMP_OK or a volcomp_status error: VOLCOMP_ERR_ARG for an
 * option that is NaN, infinite or outside its range. */
static inline volcomp_status vcc_encode(const uint8_t *restrict src_zyx, const vcc_options *o, void *restrict dst,
                                        size_t dst_cap, size_t *out_n, vcc_info *info);
/* Decode one chunk, like volcomp_decode, with this file's inverse-transform kernels for the lossy
 * mode (every other chunk mode goes to volcomp_decode). The output is byte for byte volcomp_decode's
 * when the kernels match volcomp's: AVX-512 mirrors volcomp's AVX2+FMA kernels and the 4-lane
 * (NEON) kernels mirror its C kernels, operation for operation. test_compat.c checks both on
 * x86-64; on aarch64 it depends on the compiler fusing the same multiply-adds in both and is not
 * tested (docs/tools/volcodec-compat.md, Checks and controls). */
static inline volcomp_status vcc_decode(const void *restrict enc, size_t enc_n, uint8_t *restrict dst_zyx,
                                        size_t dst_cap, int kernel);
/* Name of the forward-transform kernels a vcc_kernel request resolves to on this machine. */
static inline const char *vcc_kernel_name(int kernel);

/* ======================================================================== */
/*                          implementation                                  */
/* ======================================================================== */

static inline void vcc_options_default(vcc_options *o) {
  memset(o, 0, sizeof *o);
  o->q = 4.0f;
  o->lam = -1.0f;
  o->rdo = 1;
  o->window = VCC_WINDOW_DEFAULT;
  o->iters = 1;
  o->promote = VCC_PROMOTE_DEFAULT;
  o->dc_trellis = 1;
  o->dc_range = 4;
  o->tables = 1;
  o->target = VCC_TARGET_NONE;
  o->q_min = VOLCOMP_Q_MIN;
  o->q_max = VOLCOMP_Q_MAX;
  o->kernel = VCC_KERNEL_AUTO;
}

/* ---- kernels ---- */
#define VCC_K_C 0
#define VCC_K_AVX2 1
#define VCC_K_AVX512 2
#define VCC_K_VEC4 3

static inline bool vcc__cpu_avx512(void) {
#if VCC_HAVE_AVX512
  __builtin_cpu_init();
  return __builtin_cpu_supports("avx512f");
#else
  return false;
#endif
}
/* resolve a vcc_kernel request to the kernel set that will run */
static inline int vcc__resolve_kernel(int req) {
  switch (req) {
  case VCC_KERNEL_AVX512:
    if (vcc__cpu_avx512()) return VCC_K_AVX512;
    return vf_use_avx2() ? VCC_K_AVX2 : VCC_K_C;
  case VCC_KERNEL_VEC4: return VCC_K_VEC4;
  case VCC_KERNEL_C: return VCC_K_C;
  case VCC_KERNEL_VOLCOMP: return vf_use_avx2() ? VCC_K_AVX2 : VCC_K_C;
  default:
    if (vcc__cpu_avx512()) return VCC_K_AVX512;
    if (VCC_HAVE_NEON) return VCC_K_VEC4;
    return vf_use_avx2() ? VCC_K_AVX2 : VCC_K_C;
  }
}
static inline const char *vcc__kname(int k) {
  switch (k) {
  case VCC_K_AVX512: return "avx512";
  case VCC_K_VEC4: return VCC_HAVE_NEON ? "neon" : "vec4";
  case VCC_K_AVX2: return "avx2";
  default: return "c";
  }
}
static inline const char *vcc_kernel_name(int kernel) { return vcc__kname(vcc__resolve_kernel(kernel)); }

/* The unnormalized 16-point DCT-II volcomp's kernels compute is out[k] = sum_n in[n] cos(pi (2n+1) k / 32)
 * (its orthonormal scale is folded into the quantizer). The vector kernels below run the x pass as
 * this 16x16 product and the y and z passes through volcomp's own Lee network (VF_DCT16_FWD_BODY). */
static void vcc__dct_matrix(float m[256]) {
  for (int n = 0; n < 16; n++)
    for (int k = 0; k < 16; k++) m[n * 16 + k] = (float)cos(3.14159265358979323846 * (2 * n + 1) * k / 32.0);
}

typedef float vcc_f4 __attribute__((vector_size(16)));
typedef uint8_t vcc_u8x4 __attribute__((vector_size(4)));
typedef uint8_t vcc_u8x16 __attribute__((vector_size(16)));

/* 4-lane kernels: NEON on aarch64 (always present there), SSE2 on x86-64 (used by the tests to run
 * the same code). */
static bool vcc__gather_v4(const uint8_t *src, uint32_t bz, uint32_t by, uint32_t bx, float *restrict blk) {
  vcc_u8x16 v0, diff = {0};
  memcpy(&v0, src + vf_row_off(bz, by, bx, 0, 0), 16);
  v0 = (vcc_u8x16){0} + v0[0];
  for (uint32_t z = 0; z < 16; z++)
    for (uint32_t y = 0; y < 16; y++) {
      const uint8_t *row = src + vf_row_off(bz, by, bx, z, y);
      vcc_u8x16 r;
      memcpy(&r, row, 16);
      diff |= r ^ v0;
      float *o = blk + z * 256 + y * 16;
      for (int q4 = 0; q4 < 4; q4++) {
        vcc_u8x4 p;
        memcpy(&p, row + 4 * q4, 4);
        vcc_f4 f = __builtin_convertvector(p, vcc_f4) - 128.0f;
        memcpy(o + 4 * q4, &f, 16);
      }
    }
  uint64_t d[2];
  memcpy(d, &diff, 16);
  return (d[0] | d[1]) == 0;
}
static inline void vcc__tr4(vcc_f4 *a, vcc_f4 *b, vcc_f4 *c, vcc_f4 *d) { /* 4x4 transpose */
  vcc_f4 p = __builtin_shufflevector(*a, *b, 0, 4, 1, 5), q = __builtin_shufflevector(*a, *b, 2, 6, 3, 7);
  vcc_f4 r = __builtin_shufflevector(*c, *d, 0, 4, 1, 5), t = __builtin_shufflevector(*c, *d, 2, 6, 3, 7);
  *a = __builtin_shufflevector(p, r, 0, 1, 4, 5);
  *b = __builtin_shufflevector(p, r, 2, 3, 6, 7);
  *c = __builtin_shufflevector(q, t, 0, 1, 4, 5);
  *d = __builtin_shufflevector(q, t, 2, 3, 6, 7);
}
/* rows y0..y0+3 of a plane (16 floats each) <-> in[x] with the four rows as lanes */
static inline void vcc__rows_in4(const float *pl, int y0, vcc_f4 in[16]) {
  for (int q4 = 0; q4 < 4; q4++) {
    vcc_f4 r0, r1, r2, r3;
    memcpy(&r0, pl + (y0 + 0) * 16 + 4 * q4, 16);
    memcpy(&r1, pl + (y0 + 1) * 16 + 4 * q4, 16);
    memcpy(&r2, pl + (y0 + 2) * 16 + 4 * q4, 16);
    memcpy(&r3, pl + (y0 + 3) * 16 + 4 * q4, 16);
    vcc__tr4(&r0, &r1, &r2, &r3);
    in[4 * q4] = r0, in[4 * q4 + 1] = r1, in[4 * q4 + 2] = r2, in[4 * q4 + 3] = r3;
  }
}
static inline void vcc__rows_out4(float *pl, int y0, const vcc_f4 out[16]) {
  for (int q4 = 0; q4 < 4; q4++) {
    vcc_f4 r0 = out[4 * q4], r1 = out[4 * q4 + 1], r2 = out[4 * q4 + 2], r3 = out[4 * q4 + 3];
    vcc__tr4(&r0, &r1, &r2, &r3);
    memcpy(pl + (y0 + 0) * 16 + 4 * q4, &r0, 16);
    memcpy(pl + (y0 + 1) * 16 + 4 * q4, &r1, 16);
    memcpy(pl + (y0 + 2) * 16 + 4 * q4, &r2, 16);
    memcpy(pl + (y0 + 3) * 16 + 4 * q4, &r3, 16);
  }
}
/* forward transform, volcomp's Lee network on four lanes for every axis (x through 4x4 transposes) */
static void vcc__fwd_v4(float *restrict blk, const float *restrict M) {
  VF_FASTMATH_BEGIN /* volcomp's own setting for its kernels (clang only) */
  (void)M;
  for (int z = 0; z < 16; z++) {
    float *pl = blk + z * 256;
    for (int y0 = 0; y0 < 16; y0 += 4) { /* x lines */
      vcc_f4 in[16], out[16];
      vcc__rows_in4(pl, y0, in);
      { VF_DCT16_FWD_BODY(vcc_f4) }
      vcc__rows_out4(pl, y0, out);
    }
    for (int q4 = 0; q4 < 4; q4++) { /* y lines, four x lanes at a time */
      float *p = pl + q4 * 4;
      vcc_f4 in[16], out[16];
      for (int t = 0; t < 16; t++) memcpy(&in[t], p + t * 16, 16);
      { VF_DCT16_FWD_BODY(vcc_f4) }
      for (int t = 0; t < 16; t++) memcpy(p + t * 16, &out[t], 16);
    }
  }
  for (int y = 0; y < 16; y++) /* z lines */
    for (int q4 = 0; q4 < 4; q4++) {
      float *p = blk + y * 16 + q4 * 4;
      vcc_f4 in[16], out[16];
      for (int t = 0; t < 16; t++) memcpy(&in[t], p + t * 256, 16);
      { VF_DCT16_FWD_BODY(vcc_f4) }
      for (int t = 0; t < 16; t++) memcpy(p + t * 256, &out[t], 16);
    }
}

#if VCC_HAVE_AVX512
#include <immintrin.h>
typedef float vcc_f16 __attribute__((vector_size(64)));
VCC_TARGET_AVX512 static bool vcc__gather_v16(const uint8_t *src, uint32_t bz, uint32_t by, uint32_t bx,
                                              float *restrict blk) {
  const __m128i v0 = _mm_set1_epi8((char)src[vf_row_off(bz, by, bx, 0, 0)]);
  __m128i diff = _mm_setzero_si128();
  const __m512 bias = _mm512_set1_ps(128.0f);
  for (uint32_t z = 0; z < 16; z++)
    for (uint32_t y = 0; y < 16; y++) {
      __m128i r = _mm_loadu_si128((const __m128i *)(const void *)(src + vf_row_off(bz, by, bx, z, y)));
      diff = _mm_or_si128(diff, _mm_xor_si128(r, v0));
      _mm512_storeu_ps(blk + z * 256 + y * 16, _mm512_sub_ps(_mm512_cvtepi32_ps(_mm512_cvtepu8_epi32(r)), bias));
    }
  return _mm_testz_si128(diff, diff);
}
VCC_TARGET_AVX512 static void vcc__fwd_v16(float *restrict blk, const float *restrict M) {
  VF_FASTMATH_BEGIN /* volcomp's own setting for its kernels (clang only) */
  vcc_f16 m[16];
  memcpy(m, M, sizeof m);
  for (int r = 0; r < 256; r++) { /* x lines: one row is one register; 16 broadcast FMAs */
    float *row = blk + r * 16;
    vcc_f16 a = m[0] * row[0];
    for (int n = 1; n < 16; n++) a += m[n] * row[n];
    memcpy(row, &a, 64);
  }
  for (int z = 0; z < 16; z++) { /* y lines: all 16 x lanes at once */
    float *p = blk + z * 256;
    vcc_f16 in[16], out[16];
    for (int t = 0; t < 16; t++) memcpy(&in[t], p + t * 16, 64);
    { VF_DCT16_FWD_BODY(vcc_f16) }
    for (int t = 0; t < 16; t++) memcpy(p + t * 16, &out[t], 64);
  }
  for (int y = 0; y < 16; y++) { /* z lines */
    float *p = blk + y * 16;
    vcc_f16 in[16], out[16];
    for (int t = 0; t < 16; t++) memcpy(&in[t], p + t * 256, 64);
    { VF_DCT16_FWD_BODY(vcc_f16) }
    for (int t = 0; t < 16; t++) memcpy(p + t * 256, &out[t], 64);
  }
}
/* RDO candidates of one block: natural indices with |c| rstep + 0.2 >= thr (thr = promote + 0.2),
 * packed as (scan position << 12 | natural index); also the summed weighted squared value of the
 * rest (they decode as zero). DC (index 0) is left out. */
VCC_TARGET_AVX512 static uint32_t vcc__cands_v16(const float *restrict c, const float *restrict rstep,
                                                 const float *restrict g, float thr, uint32_t *restrict out,
                                                 double *floor_d) {
  const __m512 dz = _mm512_set1_ps(VF_DZ_Q), t = _mm512_set1_ps(thr);
  __m512 acc = _mm512_setzero_ps();
  uint32_t n = 0;
  for (uint32_t i = 0; i < VF_BLKV; i += 16) {
    __m512 a = _mm512_mul_ps(_mm512_abs_ps(_mm512_loadu_ps(c + i)), _mm512_loadu_ps(rstep + i));
    __mmask16 m = _mm512_cmp_ps_mask(_mm512_add_ps(a, dz), t, _CMP_GE_OQ);
    if (i == 0) m &= (__mmask16)~1u;
    __mmask16 rest = (__mmask16)~m;
    if (i == 0) rest &= (__mmask16)~1u;
    acc = _mm512_mask3_fmadd_ps(_mm512_mul_ps(a, a), _mm512_loadu_ps(g + i), acc, rest);
    uint32_t mm = m;
    while (mm) {
      uint32_t nat = i + (uint32_t)__builtin_ctz(mm);
      out[n++] = (uint32_t)VF_ISCAN16[nat] << 12 | nat;
      mm &= mm - 1u;
    }
  }
  *floor_d += (double)_mm512_reduce_add_ps(acc);
  return n;
}
#endif

static uint32_t vcc__cands_c(const float *restrict c, const float *restrict rstep, const float *restrict g,
                             float thr, uint32_t *restrict out, double *floor_d) {
  uint32_t n = 0;
  float acc = 0.0f;
  for (uint32_t i = 1; i < VF_BLKV; i++) {
    float a = fabsf(c[i]) * rstep[i];
    if (a + VF_DZ_Q >= thr)
      out[n++] = (uint32_t)VF_ISCAN16[i] << 12 | i;
    else
      acc += g[i] * a * a;
  }
  *floor_d += (double)acc;
  return n;
}

/* ---- rate model: bits per token from the previous pass's counts ---- */
#define VCC_LVL_TAB 64u
typedef struct vcc__cost {
  float tok[VF_NMODELS][VF_NTOK];
  float run[3][VF_BLKV];             /* run token + its bypass bits, by run context, index = run */
  float lvl[6][VCC_LVL_TAB];         /* level token + bypass + sign, by level context - 3, index = |level| */
  float eob[3];
  float lrun[3][VF_BLKV];            /* lam * run, filled by vcc__cost_scale */
} vcc__cost;

static inline uint32_t vcc__hyb_tok(uint32_t u, uint32_t *extra) {
  if (u < 4u) {
    *extra = 0;
    return u;
  }
  uint32_t k = vf_highbit(u);
  *extra = k;
  return 2u + k;
}
static inline float vcc__lvl_bits(const vcc__cost *cs, uint32_t lc, uint32_t mag) {
  if (mag < VCC_LVL_TAB) return cs->lvl[lc - 3u][mag];
  uint32_t ex, t = vcc__hyb_tok(mag - 1u, &ex);
  return cs->tok[lc][t] + (float)ex + 1.0f;
}
static inline float vcc__dc_bits(const vcc__cost *cs, int64_t res) {
  uint32_t ex, t = vcc__hyb_tok(vf_zigzag((int32_t)res), &ex);
  return cs->tok[VF_DC_CTX][t] + (float)ex;
}

/* size-optimized normalization: freq >= 1 for every seen symbol, sum exactly VF_PROB_SCALE,
 * minimizing sum count * log2(SCALE / freq) (greedy marginal fix-up, then pairwise moves) */
static bool vcc__normalize(const uint32_t counts[VF_NTOK], uint32_t freq[VF_NTOK]) {
  uint64_t total = 0;
  uint32_t nsym = 0;
  for (uint32_t s = 0; s < VF_NTOK; s++) total += counts[s], nsym += counts[s] != 0;
  if (total == 0 || nsym > VF_PROB_SCALE) return false;
  int32_t sum = 0;
  for (uint32_t s = 0; s < VF_NTOK; s++) {
    if (!counts[s]) {
      freq[s] = 0;
      continue;
    }
    uint64_t f = (uint64_t)counts[s] * VF_PROB_SCALE / total;
    freq[s] = f ? (uint32_t)f : 1u;
    sum += (int32_t)freq[s];
  }
  while (sum < (int32_t)VF_PROB_SCALE) { /* add where one more slot saves the most */
    uint32_t best = VF_NTOK;
    double bg = -1.0;
    for (uint32_t s = 0; s < VF_NTOK; s++)
      if (counts[s]) {
        double gain = (double)counts[s] * log2((double)(freq[s] + 1u) / (double)freq[s]);
        if (gain > bg) bg = gain, best = s;
      }
    freq[best]++, sum++;
  }
  while (sum > (int32_t)VF_PROB_SCALE) { /* take where one slot fewer costs the least */
    uint32_t best = VF_NTOK;
    double bl = DBL_MAX;
    for (uint32_t s = 0; s < VF_NTOK; s++)
      if (freq[s] > 1u) {
        double loss = (double)counts[s] * log2((double)freq[s] / (double)(freq[s] - 1u));
        if (loss < bl) bl = loss, best = s;
      }
    if (best == VF_NTOK) return false;
    freq[best]--, sum--;
  }
  for (int it = 0; it < 64; it++) { /* move one slot from the cheapest donor to the best taker */
    uint32_t give = VF_NTOK, take = VF_NTOK;
    double bl = DBL_MAX, bg = -1.0;
    for (uint32_t s = 0; s < VF_NTOK; s++) {
      if (!counts[s]) continue;
      if (freq[s] > 1u) {
        double loss = (double)counts[s] * log2((double)freq[s] / (double)(freq[s] - 1u));
        if (loss < bl) bl = loss, give = s;
      }
      double gain = (double)counts[s] * log2((double)(freq[s] + 1u) / (double)freq[s]);
      if (gain > bg) bg = gain, take = s;
    }
    if (give == VF_NTOK || take == VF_NTOK || give == take || bg <= bl + 1e-9) break;
    freq[give]--, freq[take]++;
  }
  return true;
}
static bool vcc__model_build(vf_model *m, const uint32_t counts[VF_NTOK], int optimized) {
  if (!optimized) return vf_model_build(m, counts);
  uint32_t f[VF_NTOK];
  if (!vcc__normalize(counts, f)) return false;
  return vf_model_from_freqs(m, f);
}
static void vcc__cost_from_counts(vcc__cost *cs, const uint32_t counts[VF_NMODELS][VF_NTOK]) {
  for (uint32_t m = 0; m < VF_NMODELS; m++) {
    uint32_t f[VF_NTOK];
    bool ok = vcc__normalize(counts[m], f);
    for (uint32_t t = 0; t < VF_NTOK; t++)
      cs->tok[m][t] = ok && f[t] ? (float)log2((double)VF_PROB_SCALE / (double)f[t]) : (float)VF_PROB_BITS + 1.0f;
  }
  for (uint32_t c = 0; c < 3; c++) {
    for (uint32_t r = 0; r < VF_BLKV; r++) {
      uint32_t ex, t = vcc__hyb_tok(r, &ex);
      cs->run[c][r] = cs->tok[c][t] + (float)ex;
    }
    cs->eob[c] = cs->tok[c][VF_TOK_EOB];
  }
  for (uint32_t lc = 0; lc < 6; lc++) {
    cs->lvl[lc][0] = 0.0f;
    for (uint32_t mag = 1; mag < VCC_LVL_TAB; mag++) {
      uint32_t ex, t = vcc__hyb_tok(mag - 1u, &ex);
      cs->lvl[lc][mag] = cs->tok[3u + lc][t] + (float)ex + 1.0f;
    }
  }
}

static void vcc__cost_scale(vcc__cost *cs, float lam) {
  for (uint32_t c = 0; c < 3; c++)
    for (uint32_t r = 0; r < VF_BLKV; r++) cs->lrun[c][r] = lam * cs->run[c][r];
}

/* volcomp's reconstruction of a level, in steps */
static inline float vcc__rec(uint32_t mag) {
  return mag == 0 ? 0.0f : (float)mag + (mag == 1u ? VF_DZ_DQ1 : VF_DZ_DQ);
}

/* ---- encoder state ---- */
typedef struct vcc__ctx {
  int kern;
  float M[256];
  float *coef;            /* 512 blocks x 4096 unnormalized coefficients (natural order) */
  uint8_t flat[VF_BLOCKS];
  /* per q */
  float qe;
  float rstep[VF_BLKV], g[VF_BLKV], g_dc;
  uint32_t *cand;         /* packed candidates, all blocks */
  size_t cand_cap;
  uint32_t cand_off[VF_BLOCKS + 1];
  int32_t dc_lvl[VF_BLOCKS];
  float dc_u[VF_BLOCKS];
  double floor_d;         /* weighted energy of the never-coded coefficients (normalized by q^2) */
  double plain_d;         /* normalized distortion of volcomp's own quantizer at this q (estimate) */
  double dc_d;            /* the part of plain_d from rounding the DC levels */
  uint32_t nnz_plain;
  /* trellis scratch */
  double *carry;
  int32_t *prev;
  uint32_t *lev;
  float *cu, *cg, *lc0, *lc1;
  uint32_t *cl0, *cl1, *cpos, *sb;
  uint32_t *sortbuf;
  /* tokens (volcomp's encoder state, reused for vf_tokenize_block) */
  vf_enc e;
  vf_etab *es;
  uint32_t *fields;
  size_t sz_stage;
  uint8_t *dec;           /* decode scratch for targets */
  void *mem;
} vcc__ctx;

/* phase 0: transform every block once (the q search reuses the coefficients) */
static void vcc__analyze(vcc__ctx *x, const uint8_t *src) {
  for (uint32_t bi = 0; bi < VF_BLOCKS; bi++) {
    float *blk = x->coef + (size_t)bi * VF_BLKV;
    uint32_t bz = bi >> 6, by = (bi >> 3) & 7u, bx = bi & 7u;
    bool flat;
    switch (x->kern) {
#if VCC_HAVE_AVX512
    case VCC_K_AVX512: flat = vcc__gather_v16(src, bz, by, bx, blk); break;
#endif
    case VCC_K_VEC4: flat = vcc__gather_v4(src, bz, by, bx, blk); break;
    default: flat = vf_gather_block(src, bz, by, bx, blk); break;
    }
    x->flat[bi] = flat;
    if (flat) { /* DC only, as volcomp: the unnormalized DC of a constant block */
      float c0 = blk[0] * 4096.0f;
      memset(blk, 0, VF_BLKV * sizeof(float));
      blk[0] = c0;
      continue;
    }
    switch (x->kern) {
#if VCC_HAVE_AVX512
    case VCC_K_AVX512: vcc__fwd_v16(blk, x->M); break;
#endif
    case VCC_K_VEC4: vcc__fwd_v4(blk, x->M); break;
#if VF_HAVE_AVX2
    case VCC_K_AVX2: vf_dct16_fwd_avx2(blk); break;
#endif
    default: vf_dct16_fwd_c(blk); break;
    }
  }
}

static void vcc__set_q(vcc__ctx *x, uint32_t qraw) {
  const float qe = (float)qraw * (1.0f / 256.0f); /* exactly what the decoder sees */
  x->qe = qe;
  float step[VF_NRADII], inv[VF_NRADII];
  vf_steps(qe, step);
  for (uint32_t r = 0; r < VF_NRADII; r++) inv[r] = 1.0f / step[r];
  for (uint32_t c = 0; c < VF_BLKV; c++) {
    x->rstep[c] = inv[vf_radius(c)] * vf_dct_scale(c); /* volcomp's reciprocal step, bit for bit */
    float s = step[vf_radius(c)] / qe;
    x->g[c] = s * s;
  }
  x->g_dc = (step[0] / qe) * (step[0] / qe);
}

static inline int32_t vcc__dc_round(float c0, float rstep0) { /* volcomp: DC rounds to nearest */
  float a = fabsf(c0) * rstep0 + VF_DZ_Q_DC;
  int32_t l = (int32_t)a;
  return c0 < 0.0f ? -l : l;
}

/* phase 1 at one q: DC levels and the RDO candidates of every block */
static bool vcc__extract(vcc__ctx *x, float promote) {
  const float thr = promote + VF_DZ_Q;
  size_t n = 0;
  x->floor_d = 0.0;
  x->plain_d = 0.0;
  x->dc_d = 0.0;
  x->nnz_plain = 0;
  for (uint32_t bi = 0; bi < VF_BLOCKS; bi++) {
    const float *c = x->coef + (size_t)bi * VF_BLKV;
    x->cand_off[bi] = (uint32_t)n;
    x->dc_lvl[bi] = vcc__dc_round(c[0], x->rstep[0]);
    x->dc_u[bi] = c[0] * x->rstep[0];
    {
      float er = x->dc_u[bi] - (float)x->dc_lvl[bi];
      x->dc_d += (double)x->g_dc * er * er;
    }
    if (x->flat[bi]) continue;
    if (x->cand_cap - n < VF_BLKV) {
      size_t nc = x->cand_cap * 2 + VF_BLKV;
      uint32_t *p = (uint32_t *)VCC_REALLOC(x->cand, nc * sizeof(uint32_t));
      if (!p) return false;
      x->cand = p, x->cand_cap = nc;
    }
    uint32_t *out = x->cand + n, k;
#if VCC_HAVE_AVX512
    if (x->kern == VCC_K_AVX512)
      k = vcc__cands_v16(c, x->rstep, x->g, thr, out, &x->floor_d);
    else
#endif
      k = vcc__cands_c(c, x->rstep, x->g, thr, out, &x->floor_d);
    /* ascending scan order: insertion sort when sparse, two 6-bit radix passes on the scan position */
    if (k < 64) {
      for (uint32_t a = 1; a < k; a++) {
        uint32_t v = out[a], b = a;
        while (b > 0 && out[b - 1] > v) out[b] = out[b - 1], b--;
        out[b] = v;
      }
    } else {
      uint32_t *tmp = x->sortbuf, c1[65] = {0}, c2[65] = {0};
      for (uint32_t a = 0; a < k; a++) c1[((out[a] >> 12) & 63u) + 1]++;
      for (uint32_t a = 0; a < 64; a++) c1[a + 1] += c1[a];
      for (uint32_t a = 0; a < k; a++) tmp[c1[(out[a] >> 12) & 63u]++] = out[a];
      for (uint32_t a = 0; a < k; a++) c2[(tmp[a] >> 18) + 1]++;
      for (uint32_t a = 0; a < 64; a++) c2[a + 1] += c2[a];
      for (uint32_t a = 0; a < k; a++) out[c2[tmp[a] >> 18]++] = tmp[a];
    }
    for (uint32_t a = 0; a < k; a++) {
      uint32_t nat = out[a] & 4095u;
      float u = fabsf(c[nat]) * x->rstep[nat];
      uint32_t l0 = (uint32_t)(int32_t)(u + VF_DZ_Q);
      x->nnz_plain += l0 != 0;
      float er = u - vcc__rec(l0);
      x->plain_d += (double)x->g[nat] * er * er;
    }
    n += k;
  }
  x->cand_off[VF_BLOCKS] = (uint32_t)n;
  x->plain_d += x->floor_d + x->dc_d;
  return true;
}

static inline uint32_t vcc__band(uint32_t pos) { return vf_band_of(pos); }

/* Trellis RDOQ of block bi. Writes lvl[1..nnz] and npos[0..nnz-1] (scan positions, ascending) in
 * the form vf_tokenize_block takes (lvl[0], the DC level, is set by the caller); returns nnz and
 * adds the block's normalized distortion (AC only) to *dist. */
static uint32_t vcc__rdo_block(vcc__ctx *x, uint32_t bi, const vcc__cost *cs, float lam, int window,
                               int32_t *lvl, uint16_t *npos, double *dist) {
  const float *c = x->coef + (size_t)bi * VF_BLKV;
  const uint32_t *cd = x->cand + x->cand_off[bi];
  const uint32_t K = x->cand_off[bi + 1] - x->cand_off[bi];
  if (K == 0) return 0;
  float *cu = x->cu, *cg = x->cg, *lc0 = x->lc0, *lc1 = x->lc1;
  uint32_t *cl0 = x->cl0, *cl1 = x->cl1, *cpos = x->cpos;
  double *carry = x->carry;
  int32_t *prev = x->prev;
  double zc = 0.0; /* sum of D(0) over candidates before k */
  /* per candidate: the cheapest nonzero level for "run > 0" and "run == 0" level contexts */
  for (uint32_t k = 0; k < K; k++) {
    uint32_t nat = cd[k] & 4095u, pos = cd[k] >> 12;
    float u = fabsf(c[nat]) * x->rstep[nat], gw = x->g[nat];
    cu[k] = u, cg[k] = gw, cpos[k] = pos;
    /* the level whose reconstruction is nearest (at least 1), and the level below it */
    uint32_t la = 1u;
    if (u >= 0.5f * (vcc__rec(1) + vcc__rec(2))) {
      float r = u - VF_DZ_DQ + 0.5f; /* rec(l) = l + 0.3 for l >= 2 */
      la = r >= (float)VF_AC_MAG_MAX ? VF_AC_MAG_MAX : (uint32_t)r;
      if (la < 2u) la = 2u;
    }
    const uint32_t band = vcc__band(pos);
    for (int rz = 0; rz < 2; rz++) {
      const uint32_t lc = 3u + band * 2u + (uint32_t)rz;
      float best = FLT_MAX;
      uint32_t bl = la;
      for (uint32_t l = la; l + 1u >= la && l >= 1u; l--) {
        float e = u - vcc__rec(l);
        float j = gw * e * e + lam * vcc__lvl_bits(cs, lc, l);
        if (j < best) best = j, bl = l;
        if (l == 1u) break;
      }
      if (rz) lc1[k] = best, cl1[k] = bl;
      else lc0[k] = best, cl0[k] = bl;
    }
  }
  uint32_t *sb = x->sb; /* run context of the run that follows candidate j */
  for (uint32_t k = 0; k < K; k++) sb[k] = vcc__band(cpos[k] + 1u);
  const float *run0 = cs->lrun[0];
  int32_t bo = -1; /* best carry among predecessors that have left the window */
  for (uint32_t k = 0; k < K; k++) {
    const uint32_t pk = cpos[k];
    const double l0c = lc0[k], l1c = lc1[k];
    /* predecessor: the block start (scan position 0 = DC) */
    double best = run0[pk - 1u] + (pk == 1u ? l1c : l0c);
    int32_t bj = -1;
    const int32_t j0 = (int32_t)k - window < 0 ? 0 : (int32_t)k - window;
    if (j0 > 0 && (bo < 0 || carry[j0 - 1] < carry[bo])) bo = j0 - 1;
    if (bo >= 0) {
      const uint32_t run = pk - cpos[bo] - 1u;
      double cost = carry[bo] + cs->lrun[sb[bo]][run] + (run == 0 ? l1c : l0c);
      if (cost < best) best = cost, bj = bo;
    }
    for (int32_t j = j0; j < (int32_t)k; j++) {
      const uint32_t run = pk - cpos[j] - 1u;
      double cost = carry[j] + cs->lrun[sb[j]][run] + (run == 0 ? l1c : l0c);
      if (cost < best) best = cost, bj = j;
    }
    const double d0 = (double)cg[k] * cu[k] * cu[k];
    prev[k] = bj;
    carry[k] = best - d0; /* cost so far with k the last nonzero, minus zc(k+1) */
    zc += d0;
  }
  /* end of block: after the best last nonzero, or nothing */
  double best = zc + lam * cs->eob[0];
  int32_t last = -1;
  for (uint32_t k = 0; k < K; k++) {
    double e = carry[k] + zc + lam * cs->eob[sb[k]];
    if (e < best) best = e, last = (int32_t)k;
  }
  uint32_t n = 0;
  uint32_t *lev = x->lev;
  for (int32_t k = last; k >= 0; k = prev[k]) {
    int32_t pj = prev[k];
    uint32_t ppos = pj < 0 ? 0u : cpos[pj];
    lev[n++] = (uint32_t)k | (cpos[k] == ppos + 1u ? 1u << 31 : 0u);
  }
  double dsum = zc;
  for (uint32_t a = 0; a < n; a++) {
    uint32_t e = lev[n - 1u - a], k = e & 0x7fffffffu;
    uint32_t mag = (e >> 31) ? cl1[k] : cl0[k];
    uint32_t nat = cd[k] & 4095u;
    npos[a] = (uint16_t)cpos[k];
    lvl[1u + a] = c[nat] < 0.0f ? -(int32_t)mag : (int32_t)mag;
    float er = cu[k] - vcc__rec(mag);
    dsum += (double)cg[k] * er * er - (double)cg[k] * cu[k] * cu[k];
  }
  *dist += dsum;
  return n;
}

/* volcomp's plain quantizer on stored coefficients (vf_analyse_block without the transform) */
static uint32_t vcc__plain_block(vcc__ctx *x, uint32_t bi, int32_t *lvl, uint16_t *npos) {
  const float *c = x->coef + (size_t)bi * VF_BLKV;
  lvl[0] = x->dc_lvl[bi];
  if (x->flat[bi]) return 0;
  int32_t qn[VF_BLKV];
  uint32_t n = vf_quantise_block(c, x->rstep, qn, npos);
  if (n < 64) {
    for (uint32_t a = 1; a < n; a++) {
      uint16_t v = npos[a];
      uint32_t b = a;
      while (b > 0 && npos[b - 1] > v) npos[b] = npos[b - 1], b--;
      npos[b] = v;
    }
  } else {
    uint16_t tmp[VF_BLKV];
    uint32_t c1[65] = {0}, c2[65] = {0};
    for (uint32_t a = 0; a < n; a++) c1[(npos[a] & 63u) + 1]++;
    for (uint32_t a = 0; a < 64; a++) c1[a + 1] += c1[a];
    for (uint32_t a = 0; a < n; a++) tmp[c1[npos[a] & 63u]++] = npos[a];
    for (uint32_t a = 0; a < n; a++) c2[(tmp[a] >> 6) + 1]++;
    for (uint32_t a = 0; a < 64; a++) c2[a + 1] += c2[a];
    for (uint32_t a = 0; a < n; a++) npos[c2[tmp[a] >> 6]++] = tmp[a];
  }
  for (uint32_t a = 0; a < n; a++) lvl[1 + a] = qn[VF_SCAN16[npos[a]]];
  return n;
}

/* volcomp's levels rebuilt from the candidate list (the candidates include every l0 >= 1), for
 * the first pass's rate tables; the C rounding may differ from volcomp's AVX2 FMA by one level in
 * rare ties, which only nudges a starting estimate */
static uint32_t vcc__plain_from_cands(const vcc__ctx *x, uint32_t bi, int32_t *lvl, uint16_t *npos) {
  const float *c = x->coef + (size_t)bi * VF_BLKV;
  const uint32_t *cd = x->cand + x->cand_off[bi];
  const uint32_t K = x->cand_off[bi + 1] - x->cand_off[bi];
  lvl[0] = x->dc_lvl[bi];
  uint32_t n = 0;
  for (uint32_t k = 0; k < K; k++) {
    uint32_t nat = cd[k] & 4095u;
    int32_t l = (int32_t)(fabsf(c[nat]) * x->rstep[nat] + VF_DZ_Q);
    if (!l) continue;
    npos[n] = (uint16_t)(cd[k] >> 12);
    lvl[1 + n++] = c[nat] < 0.0f ? -l : l;
  }
  return n;
}

/* token counts of one block, exactly as vf_tokenize_block would count them */
static void vcc__count_block(uint32_t counts[VF_NMODELS][VF_NTOK], const int32_t *lvl, const uint16_t *npos,
                             uint32_t nnz, int64_t *prev_dc) {
  uint32_t ex;
  counts[VF_DC_CTX][vcc__hyb_tok(vf_zigzag((int32_t)(lvl[0] - *prev_dc)), &ex)]++;
  *prev_dc = lvl[0];
  uint32_t prev = 0;
  for (uint32_t k = 0; k < nnz; k++) {
    uint32_t i = npos[k], run = i - prev - 1u;
    counts[vf_run_ctx(i - run)][vcc__hyb_tok(run, &ex)]++;
    int32_t L = lvl[1 + k];
    counts[vf_level_ctx(i, run)][vcc__hyb_tok((uint32_t)(L < 0 ? -L : L) - 1u, &ex)]++;
    prev = i;
  }
  counts[vf_run_ctx(nnz > 0 ? (uint32_t)npos[nnz - 1] + 1u : 1u)][VF_TOK_EOB]++;
}

/* DC trellis over one substream: picks the 16 DC levels (DPCM from 0 within the substream) that
 * minimize sum g_dc (u - L)^2 + lam bits, each within dc_range of the rounded level; adds the
 * normalized DC distortion to *dist. */
#define VCC_DC_MAXR 8
static void vcc__dc_trellis(vcc__ctx *x, uint32_t s, const vcc__cost *cs, float lam, int R, int32_t *out,
                            double *dist) {
  if (R > VCC_DC_MAXR) R = VCC_DC_MAXR;
  const int NS = 2 * R + 1;
  double cost[2 * VCC_DC_MAXR + 1], ncost[2 * VCC_DC_MAXR + 1];
  int8_t from[VF_BLOCKS_PER_SUB][2 * VCC_DC_MAXR + 1];
  const uint32_t b0 = s * VF_BLOCKS_PER_SUB;
  for (uint32_t b = 0; b < VF_BLOCKS_PER_SUB; b++) {
    const int32_t l = x->dc_lvl[b0 + b];
    const float u = x->dc_u[b0 + b];
    for (int d = 0; d < NS; d++) {
      int64_t L = (int64_t)l + d - R;
      double dd = (double)u - (double)L;
      double base = (L < -VF_DC_ABS_MAX || L > VF_DC_ABS_MAX) ? DBL_MAX : (double)x->g_dc * dd * dd;
      double best = DBL_MAX;
      int bf = 0;
      if (base < DBL_MAX) {
        if (b == 0) {
          best = lam * vcc__dc_bits(cs, L);
        } else {
          const int32_t lp = x->dc_lvl[b0 + b - 1];
          for (int dp = 0; dp < NS; dp++) {
            if (cost[dp] == DBL_MAX) continue;
            double j = cost[dp] + lam * vcc__dc_bits(cs, L - ((int64_t)lp + dp - R));
            if (j < best) best = j, bf = dp;
          }
        }
        best += base;
      }
      ncost[d] = best;
      from[b][d] = (int8_t)bf;
    }
    memcpy(cost, ncost, sizeof(double) * (size_t)NS);
  }
  int bd = R;
  for (int d = 0; d < NS; d++)
    if (cost[d] < cost[bd]) bd = d;
  for (int b = VF_BLOCKS_PER_SUB - 1; b >= 0; b--) {
    int32_t L = x->dc_lvl[b0 + (uint32_t)b] + bd - R;
    out[b] = L;
    double dd = (double)x->dc_u[b0 + (uint32_t)b] - (double)L;
    *dist += (double)x->g_dc * dd * dd;
    bd = from[b][bd];
  }
}

/* phase 3: models, header, tables, directory, entropy coding (volcomp's vf_encode_lossy, phases B and C) */
static volcomp_status vcc__write_stream(vcc__ctx *x, uint32_t qraw, int tables, uint8_t *dst, size_t dst_cap,
                                        size_t *out_n) {
  vf_enc *e = &x->e;
  vf_model models[VF_NMODELS];
  for (uint32_t m = 0; m < VF_NMODELS; m++) {
    bool any = false;
    for (uint32_t t = 0; t < VF_NTOK; t++) any |= e->counts[m][t] != 0;
    if (!any) e->counts[m][0] = 1; /* unused model: minimal valid table */
    if (!vcc__model_build(&models[m], e->counts[m], tables)) return VOLCOMP_ERR_CORRUPT;
  }
  vf_etabs_init(models, x->es, VF_NMODELS);
  uint8_t tabs[VF_TABLES_MAX_BYTES];
  size_t tn = vf_tables_write(models, tabs, VF_NMODELS);
  size_t pos = VF_HDR_BYTES + tn + VF_DIR_BYTES;
  if (dst_cap < pos) return VOLCOMP_ERR_SHORT_BUF;
  dst[0] = 'V';
  dst[1] = 'O';
  dst[2] = 'L';
  dst[3] = 'C';
  dst[4] = VF_VERSION;
  dst[5] = (uint8_t)VLL_MODE_LOSSY;
  vf_wr_u16(dst + 6, qraw);
  memcpy(dst + VF_HDR_BYTES, tabs, tn);
  uint8_t *dir = dst + VF_HDR_BYTES + tn;
  for (uint32_t s = 0; s < VF_NSUB; s++) {
    size_t ntok = e->tok_off[s + 1] - e->tok_off[s];
    size_t rn = vf_tans_encode2(x->es, e->toks + e->tok_off[s], ntok, x->fields, e->stage, x->sz_stage);
    if (rn == 0) return VOLCOMP_ERR_CORRUPT;
    size_t bn = e->byp_off[s + 1] - e->byp_off[s];
    if (dst_cap - pos < rn + bn) return VOLCOMP_ERR_SHORT_BUF;
    memcpy(dst + pos, e->stage, rn);
    pos += rn;
    memcpy(dst + pos, e->byp + e->byp_off[s], bn);
    pos += bn;
    vf_wr_u32(dir + s * 8, (uint32_t)rn);
    vf_wr_u32(dir + s * 8 + 4, (uint32_t)bn);
  }
  *out_n = pos;
  return VOLCOMP_OK;
}

/* One full encode at qraw from the stored coefficients. */
static volcomp_status vcc__encode_q(vcc__ctx *x, uint32_t qraw, const vcc_options *o, uint8_t *dst, size_t dst_cap,
                                    size_t *out_n, uint32_t *nnz_out, double *mse_est) {
  vcc__set_q(x, qraw);
  const bool rdo = o->rdo != 0;
  float lam = o->lam < 0.0f ? VCC_LAM_DEFAULT : o->lam;
  const int window = o->window > 0 ? o->window : VCC_WINDOW_DEFAULT;
  const int iters = o->iters > 0 ? o->iters : 1;
  if (!vcc__extract(x, rdo ? o->promote : 0.8f)) return VOLCOMP_ERR_NOMEM;
  if (o->lam_mode == 1) { /* lambda in units of the plain quantizer's MSE (rounding to integers adds 1/12) */
    double mse = x->plain_d * (double)x->qe * (double)x->qe / (double)VOLCOMP_CHUNK_VOXELS + 1.0 / 12.0;
    lam = (float)((double)lam * mse / ((double)x->qe * (double)x->qe));
  }
  vf_enc *e = &x->e;
  int32_t lvl[VF_BLKV + 1];
  uint16_t npos[VF_BLKV];
  vcc__cost cs;
  uint32_t counts[VF_NMODELS][VF_NTOK];
  if (rdo) { /* rate tables: first from volcomp's quantizer, then from each RDO pass */
    memset(counts, 0, sizeof counts);
    for (uint32_t s = 0; s < VF_NSUB; s++) {
      int64_t pdc = 0;
      for (uint32_t bi = s * VF_BLOCKS_PER_SUB; bi < (s + 1) * VF_BLOCKS_PER_SUB; bi++) {
        uint32_t n = vcc__plain_from_cands(x, bi, lvl, npos);
        vcc__count_block(counts, lvl, npos, n, &pdc);
      }
    }
    for (int it = 1; it < iters; it++) {
      vcc__cost_from_counts(&cs, counts);
      vcc__cost_scale(&cs, lam);
      memset(counts, 0, sizeof counts);
      double dist = 0.0;
      for (uint32_t s = 0; s < VF_NSUB; s++) {
        int32_t dcs[VF_BLOCKS_PER_SUB];
        if (o->dc_trellis) vcc__dc_trellis(x, s, &cs, lam, o->dc_range, dcs, &dist);
        int64_t pdc = 0;
        for (uint32_t bi = s * VF_BLOCKS_PER_SUB; bi < (s + 1) * VF_BLOCKS_PER_SUB; bi++) {
          lvl[0] = o->dc_trellis ? dcs[bi - s * VF_BLOCKS_PER_SUB] : x->dc_lvl[bi];
          uint32_t n = vcc__rdo_block(x, bi, &cs, lam, window, lvl, npos, &dist);
          vcc__count_block(counts, lvl, npos, n, &pdc);
        }
      }
    }
    vcc__cost_from_counts(&cs, counts);
    vcc__cost_scale(&cs, lam);
  }
  /* final pass: quantize and tokenize into volcomp's encoder buffers */
  memset(e->counts, 0, sizeof e->counts);
  uint16_t *tp = e->toks;
  size_t byp_pos = 0;
  uint32_t nnz_total = 0;
  double dist = 0.0;
  for (uint32_t s = 0; s < VF_NSUB; s++) {
    e->tok_off[s] = (size_t)(tp - e->toks);
    e->byp_off[s] = byp_pos;
    vf_bitw bw;
    vf_bw_init(&bw, e->byp + byp_pos, VF_SUB_BYP_MAX);
    int64_t prev_dc = 0;
    int32_t dcs[VF_BLOCKS_PER_SUB];
    if (rdo && o->dc_trellis) vcc__dc_trellis(x, s, &cs, lam, o->dc_range, dcs, &dist);
    for (uint32_t bi = s * VF_BLOCKS_PER_SUB; bi < (s + 1) * VF_BLOCKS_PER_SUB; bi++) {
      uint32_t n;
      if (rdo) {
        lvl[0] = o->dc_trellis ? dcs[bi - s * VF_BLOCKS_PER_SUB] : x->dc_lvl[bi];
        n = vcc__rdo_block(x, bi, &cs, lam, window, lvl, npos, &dist);
      } else {
        n = vcc__plain_block(x, bi, lvl, npos);
      }
      nnz_total += n;
      if (!vf_tokenize_block(e, &tp, &bw, lvl, npos, n, &prev_dc)) return VOLCOMP_ERR_CORRUPT;
    }
    size_t bn;
    if (!vf_bw_flush(&bw, &bn)) return VOLCOMP_ERR_CORRUPT;
    byp_pos += bn;
  }
  e->tok_off[VF_NSUB] = (size_t)(tp - e->toks);
  e->byp_off[VF_NSUB] = byp_pos;
  if (nnz_out) *nnz_out = nnz_total;
  if (mse_est) {
    double d = rdo ? dist + x->floor_d + (o->dc_trellis ? 0.0 : x->dc_d) : x->plain_d;
    *mse_est = d * (double)x->qe * (double)x->qe / (double)VOLCOMP_CHUNK_VOXELS + 1.0 / 12.0;
  }
  return vcc__write_stream(x, qraw, o->tables, dst, dst_cap, out_n);
}

static void vcc__free(vcc__ctx *x) {
  free(x->cand);
  VOLCOMP_FREE(x->mem);
}
static volcomp_status vcc__init(vcc__ctx *x, int kernel_req) {
  memset(x, 0, sizeof *x);
  x->kern = vcc__resolve_kernel(kernel_req);
  vcc__dct_matrix(x->M);
  const size_t sz_coef = (size_t)VF_BLOCKS * VF_BLKV * sizeof(float);
  const size_t sz_toks = (size_t)VF_BLOCKS * 8192u * sizeof(uint16_t);
  const size_t sz_byp = (size_t)VF_SUB_BYP_MAX * VF_NSUB;
  const size_t sz_stage = VF_SUB_TOK_MAX;
  const size_t sz_es = sizeof(vf_etab) * VF_NMODELS;
  const size_t sz_fields = ((size_t)VF_BLOCKS_PER_SUB * 8192u + 2u) * sizeof(uint32_t);
  const size_t sz_tr = (size_t)VF_BLKV * (sizeof(double) + sizeof(int32_t) + 4 * sizeof(uint32_t) +
                                          4 * sizeof(float) + sizeof(uint32_t) + sizeof(uint32_t));
  const size_t sz_dec = VOLCOMP_CHUNK_VOXELS;
  uint8_t *mem = (uint8_t *)VOLCOMP_MALLOC(sz_coef + sz_toks + sz_byp + sz_stage + sz_es + sz_fields + sz_tr +
                                           sz_dec + 64);
  if (!mem) return VOLCOMP_ERR_NOMEM;
  x->mem = mem;
  uint8_t *p = mem;
  x->coef = (float *)(void *)p, p += sz_coef;
  x->e.toks = (uint16_t *)(void *)p, p += sz_toks;
  x->fields = (uint32_t *)(void *)p, p += sz_fields;
  x->es = (vf_etab *)(void *)p, p += sz_es;
  x->carry = (double *)(void *)p, p += VF_BLKV * sizeof(double);
  x->prev = (int32_t *)(void *)p, p += VF_BLKV * sizeof(int32_t);
  x->lev = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->cl0 = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->cl1 = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->cpos = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->cu = (float *)(void *)p, p += VF_BLKV * sizeof(float);
  x->cg = (float *)(void *)p, p += VF_BLKV * sizeof(float);
  x->lc0 = (float *)(void *)p, p += VF_BLKV * sizeof(float);
  x->lc1 = (float *)(void *)p, p += VF_BLKV * sizeof(float);
  x->sortbuf = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->sb = (uint32_t *)(void *)p, p += VF_BLKV * sizeof(uint32_t);
  x->e.byp = p, p += sz_byp;
  x->e.stage = p, p += sz_stage;
  x->sz_stage = sz_stage;
  x->dec = p;
  return VOLCOMP_OK;
}

/* distortion of a decoded chunk */
static void vcc__measure(const uint8_t *src, const uint8_t *dec, double *mse, int *maxe) {
  uint64_t sse = 0;
  int mx = 0;
  for (size_t i = 0; i < VOLCOMP_CHUNK_VOXELS; i++) {
    int d = (int)dec[i] - (int)src[i];
    if (d < 0) d = -d;
    sse += (uint64_t)(d * d);
    if (d > mx) mx = d;
  }
  *mse = (double)sse / (double)VOLCOMP_CHUNK_VOXELS;
  *maxe = mx;
}

static inline volcomp_status vcc_encode(const uint8_t *restrict src_zyx, const vcc_options *o, void *restrict dst_v,
                                        size_t dst_cap, size_t *out_n, vcc_info *info) {
  if (!src_zyx || !o || !dst_v || !out_n) return VOLCOMP_ERR_ARG;
  *out_n = 0;
  const int tgt = o->target;
  if (tgt < VCC_TARGET_NONE || tgt > VCC_TARGET_BYTES) return VOLCOMP_ERR_ARG;
  /* written so that a NaN fails each comparison; q also holds with a target, where the search starts from it */
  if (!(o->q >= VOLCOMP_Q_MIN && o->q <= VOLCOMP_Q_MAX)) return VOLCOMP_ERR_ARG;
  if (tgt != VCC_TARGET_NONE &&
      !(o->q_min >= VOLCOMP_Q_MIN && o->q_max <= VOLCOMP_Q_MAX && o->q_min <= o->q_max && o->target_value > 0.0 &&
        o->target_value <= DBL_MAX))
    return VOLCOMP_ERR_ARG;
  if (o->rdo && !(o->promote > 0.0f && o->promote <= FLT_MAX)) return VOLCOMP_ERR_ARG;
  if (!(o->lam >= -FLT_MAX && o->lam <= VCC_LAM_MAX)) return VOLCOMP_ERR_ARG;
  if (o->dc_range < 0) return VOLCOMP_ERR_ARG; /* vcc__dc_trellis indexes its arrays by it */
  uint8_t *dst = (uint8_t *)dst_v;
  vcc__ctx x;
  volcomp_status st = vcc__init(&x, o->kernel);
  if (st != VOLCOMP_OK) return st;
  vcc__analyze(&x, src_zyx);
  vcc_info inf;
  memset(&inf, 0, sizeof inf);
  inf.kernel = vcc__kname(x.kern);
  uint32_t nnz = 0;
  if (tgt == VCC_TARGET_NONE) {
    uint32_t qraw = vf_q_raw(o->q);
    st = vcc__encode_q(&x, qraw, o, dst, dst_cap, out_n, &nnz, &inf.mse_est);
    inf.q = (float)qraw / 256.0f;
  } else {
    /* bisection on qraw (log-spaced) for the coarsest q that meets the target, each trial checked
     * with volcomp_decode (PSNR, max error) or by its length (bytes) */
    uint8_t *trial = (uint8_t *)VOLCOMP_MALLOC(VOLCOMP_ENCODE_BOUND);
    if (!trial) {
      vcc__free(&x);
      return VOLCOMP_ERR_NOMEM;
    }
    uint32_t lo = vf_q_raw(o->q_min), hi = vf_q_raw(o->q_max); /* qraw range */
    const double mse_cap = tgt == VCC_TARGET_PSNR ? 65025.0 / pow(10.0, o->target_value / 10.0) : 0.0;
    int have = 0;
    size_t best_n = 0;
    uint32_t best_q = 0, best_nnz = 0;
    double best_mse = 0.0;
    int best_max = 0;
    /* ok(q): does q meet the target; sizes and qualities are monotone enough in q for bisection,
     * and every accepted stream was itself checked */
    uint32_t a = lo, b = hi;
    uint32_t qtry = vf_q_raw(o->q);
    if (qtry < a) qtry = a;
    if (qtry > b) qtry = b;
    int first = 1;
    while (st == VOLCOMP_OK) {
      uint32_t q = first ? qtry : (uint32_t)(sqrt((double)a * (double)b) + 0.5);
      first = 0;
      size_t n = 0;
      uint32_t tn = 0;
      double me = 0.0;
      st = vcc__encode_q(&x, q, o, trial, VOLCOMP_ENCODE_BOUND, &n, &tn, &me);
      if (st != VOLCOMP_OK) break;
      inf.trials++;
      double mse = 0.0;
      int mx = 0;
      bool ok;
      if (tgt == VCC_TARGET_BYTES) {
        ok = (double)n <= o->target_value;
      } else {
        st = volcomp_decode(trial, n, x.dec, VOLCOMP_CHUNK_VOXELS);
        if (st != VOLCOMP_OK) break;
        vcc__measure(src_zyx, x.dec, &mse, &mx);
        ok = tgt == VCC_TARGET_PSNR ? mse <= mse_cap : (double)mx <= o->target_value;
      }
      /* PSNR and max error: a larger q is worse, so keep the largest q that is ok and look coarser;
       * bytes: a larger q is smaller, so keep the smallest q that is ok and look finer */
      const bool coarser = tgt != VCC_TARGET_BYTES;
      if (ok && (!have || (coarser ? q > best_q : q < best_q))) {
        if (n > dst_cap) {
          st = VOLCOMP_ERR_SHORT_BUF;
          break;
        }
        memcpy(dst, trial, n);
        have = 1, best_n = n, best_q = q, best_nnz = tn, best_mse = mse, best_max = mx, inf.mse_est = me;
      }
      if (ok == coarser) a = q + 1u;
      else if (q == 0u) break;
      else b = q - 1u;
      if (a > b || b < lo || a > hi) break;
      if (inf.trials > 40) break;
    }
    if (st == VOLCOMP_OK && !have) { /* nothing in range meets it: the closest end of the range */
      uint32_t q = tgt == VCC_TARGET_BYTES ? hi : lo;
      st = vcc__encode_q(&x, q, o, dst, dst_cap, &best_n, &best_nnz, &inf.mse_est);
      best_q = q;
      inf.trials++;
    }
    VOLCOMP_FREE(trial);
    *out_n = best_n;
    nnz = best_nnz;
    inf.q = (float)best_q / 256.0f;
    inf.target_met = have;
    if (have && tgt != VCC_TARGET_BYTES) inf.measured = 1, inf.mse = best_mse, inf.max_err = best_max;
  }
  if (st == VOLCOMP_OK) {
    inf.bytes = *out_n;
    inf.nnz = nnz;
    inf.nnz_plain = x.nnz_plain;
    if (o->check_smooth) {
      if (volcomp_decode(dst, *out_n, x.dec, VOLCOMP_CHUNK_VOXELS) == VOLCOMP_OK) {
        vcc__measure(src_zyx, x.dec, &inf.mse, &inf.max_err);
        inf.measured = 1;
        if (volcomp_decode_smooth(dst, *out_n, x.dec, VOLCOMP_CHUNK_VOXELS, 2.0f,
                                  VOLCOMP_SMOOTH_GATED | VOLCOMP_DEBLOCK_ZERO_GUARD) == VOLCOMP_OK) {
          int m2;
          vcc__measure(src_zyx, x.dec, &inf.mse_smooth, &m2);
          inf.smooth_better = inf.mse_smooth < inf.mse;
        }
      }
    }
    if (info) *info = inf;
  } else {
    *out_n = 0;
  }
  vcc__free(&x);
  return st;
}

/* ======================================================================== */
/*         decoder with AVX-512 and 4-lane (NEON) inverse transforms         */
/* ======================================================================== */
/* The entropy decoding below is volcomp 1.3.0's vf_decode_sub (Forrest McDonald, MIT), unchanged;
 * only the inverse transform is dispatched to the kernels here. */

/* 4-lane inverse, operation for operation volcomp's vf_dct16_inv_c (same skip logic) */
static void vcc__inv_v4(float *restrict blk, uint32_t zmask, uint32_t hmask, float *restrict outv) {
  VF_FASTMATH_BEGIN /* volcomp's own setting for its kernels (clang only) */
  for (int z = 0; z < 16; z++) {
    if (!(zmask >> z & 1u)) continue;
    float *pl = blk + z * 256;
    const int ny = hmask >> z & 1u ? 16 : 8; /* upper eight x lines are empty */
    for (int y0 = 0; y0 < ny; y0 += 4) { /* x lines, four rows at a time through 4x4 transposes */
      vcc_f4 in[16], out[16];
      vcc__rows_in4(pl, y0, in);
      { VF_DCT16_INV_BODY(vcc_f4) }
      vcc__rows_out4(pl, y0, out);
    }
    for (int q4 = 0; q4 < 4; q4++) { /* y lines */
      float *p = pl + 4 * q4;
      vcc_f4 in[16], out[16];
      for (int t = 0; t < 16; t++) memcpy(&in[t], p + t * 16, 16);
      { VF_DCT16_INV_BODY(vcc_f4) }
      for (int t = 0; t < 16; t++) memcpy(p + t * 16, &out[t], 16);
    }
  }
  for (int i = 0; i < 256; i += 4) { /* z lines, out of place; empty planes read as zero */
    vcc_f4 in[16], out[16];
    for (int t = 0; t < 16; t++) {
      if (zmask >> t & 1u) memcpy(&in[t], blk + t * 256 + i, 16);
      else in[t] = (vcc_f4){0.0f, 0.0f, 0.0f, 0.0f};
    }
    { VF_DCT16_INV_BODY(vcc_f4) }
    for (int t = 0; t < 16; t++) memcpy(outv + t * 256 + i, &out[t], 16);
  }
}

#if VCC_HAVE_AVX512
#define VCC_TARGET_AVX512F_FMA __attribute__((target("avx512f,fma")))
/* in-register 16x16 transpose of r[0..15] */
VCC_TARGET_AVX512F_FMA static inline void vcc__tr16(__m512 r[16]) {
  __m512 t[16], u[16];
  for (int i = 0; i < 16; i += 2) {
    t[i] = _mm512_unpacklo_ps(r[i], r[i + 1]);
    t[i + 1] = _mm512_unpackhi_ps(r[i], r[i + 1]);
  }
  for (int i = 0; i < 16; i += 4) {
    u[i] = _mm512_castpd_ps(_mm512_unpacklo_pd(_mm512_castps_pd(t[i]), _mm512_castps_pd(t[i + 2])));
    u[i + 1] = _mm512_castpd_ps(_mm512_unpackhi_pd(_mm512_castps_pd(t[i]), _mm512_castps_pd(t[i + 2])));
    u[i + 2] = _mm512_castpd_ps(_mm512_unpacklo_pd(_mm512_castps_pd(t[i + 1]), _mm512_castps_pd(t[i + 3])));
    u[i + 3] = _mm512_castpd_ps(_mm512_unpackhi_pd(_mm512_castps_pd(t[i + 1]), _mm512_castps_pd(t[i + 3])));
  }
  /* u[4g + j] holds, in each 128-bit lane L, column 4L + j of rows 4g..4g+3 */
  for (int j = 0; j < 4; j++) {
    __m512 a = _mm512_shuffle_f32x4(u[j], u[4 + j], 0x88), b = _mm512_shuffle_f32x4(u[j], u[4 + j], 0xdd);
    __m512 c = _mm512_shuffle_f32x4(u[8 + j], u[12 + j], 0x88), d = _mm512_shuffle_f32x4(u[8 + j], u[12 + j], 0xdd);
    r[j] = _mm512_shuffle_f32x4(a, c, 0x88);
    r[8 + j] = _mm512_shuffle_f32x4(a, c, 0xdd);
    r[4 + j] = _mm512_shuffle_f32x4(b, d, 0x88);
    r[12 + j] = _mm512_shuffle_f32x4(b, d, 0xdd);
  }
}
/* 16-lane inverse, lane for lane volcomp's vf_dct16_inv_avx2 (FMA-fused the same way) */
VCC_TARGET_AVX512F_FMA static void vcc__inv_v16(float *restrict blk, uint32_t zmask, uint32_t hmask,
                                                float *restrict outv) {
  VF_FASTMATH_BEGIN /* volcomp's own setting for its kernels (clang only) */
  (void)hmask; /* the x pass runs all 16 rows at once; empty rows stay zero */
  for (int z = 0; z < 16; z++) {
    if (!(zmask >> z & 1u)) continue;
    float *pl = blk + z * 256;
    __m512 r[16];
    for (int y = 0; y < 16; y++) r[y] = _mm512_loadu_ps(pl + y * 16);
    vcc__tr16(r);
    {
      vcc_f16 in[16], out[16];
      memcpy(in, r, sizeof in);
      { VF_DCT16_INV_BODY(vcc_f16) }
      memcpy(r, out, sizeof r);
    }
    vcc__tr16(r);
    { /* y lines: all sixteen x lanes */
      vcc_f16 in[16], out[16];
      memcpy(in, r, sizeof in);
      { VF_DCT16_INV_BODY(vcc_f16) }
      for (int t = 0; t < 16; t++) memcpy(pl + t * 16, &out[t], 64);
    }
  }
  for (int y = 0; y < 16; y++) { /* z lines, out of place */
    vcc_f16 in[16], out[16];
    for (int t = 0; t < 16; t++) {
      if (zmask >> t & 1u) memcpy(&in[t], blk + t * 256 + y * 16, 64);
      else memset(&in[t], 0, 64);
    }
    { VF_DCT16_INV_BODY(vcc_f16) }
    for (int t = 0; t < 16; t++) memcpy(outv + t * 256 + y * 16, &out[t], 64);
  }
}
#endif

static inline void vcc__inv(int kern, float *blk, uint32_t zmask, uint32_t hmask, float *out) {
  switch (kern) {
#if VCC_HAVE_AVX512
  case VCC_K_AVX512: vcc__inv_v16(blk, zmask, hmask, out); return;
#endif
  case VCC_K_VEC4: vcc__inv_v4(blk, zmask, hmask, out); return;
#if VF_HAVE_AVX2
  case VCC_K_AVX2: vf_dct16_inv_avx2(blk, zmask, hmask, out); return;
#endif
  default: vf_dct16_inv_c(blk, zmask, hmask, out); return;
  }
}

/* volcomp's vf_decode_sub for whole chunks, with the inverse transform dispatched */
static volcomp_status vcc__decode_sub(const vf_parsed *restrict p, uint32_t s, uint8_t *restrict dst, int kern) {
  const uint8_t *rb = p->payload + p->off[s];
  vf_rdec rd;
  if (!vf_rdec_init(&rd, rb, p->tok_n[s])) return VOLCOMP_ERR_CORRUPT;
  vf_bitr br;
  vf_br_init(&br, rb + p->tok_n[s], p->byp_n[s]);
  int64_t prev_dc = 0;
  _Alignas(64) float blk[VF_BLKV] = {0};
  _Alignas(64) float vox[VF_BLKV];
  for (uint32_t bi = s * VF_BLOCKS_PER_SUB; bi < (s + 1) * VF_BLOCKS_PER_SUB; bi++) {
    int t = vf_rdec_get(&rd, &p->models[VF_DC_CTX]);
    if (t < 0 || (uint32_t)t > VF_TOKMAX_DC) return VOLCOMP_ERR_CORRUPT;
    uint32_t u;
    if (!vf_hyb_read(&br, (uint32_t)t, &u)) return VOLCOMP_ERR_CORRUPT;
    int64_t dc = prev_dc + vf_unzigzag(u);
    if (dc < -VF_DC_ABS_MAX || dc > VF_DC_ABS_MAX) return VOLCOMP_ERR_CORRUPT;
    prev_dc = dc;
    if (dc != 0) {
      float mag = vf_dequant_dc((uint32_t)(dc < 0 ? -dc : dc), p->step[0]) * 0.015625f;
      blk[0] = dc < 0 ? -mag : mag;
    }
    uint32_t pos = 1, nnz_ac = 0, zmask = 1u, hmask = 0;
    for (;;) {
      t = vf_rdec_get(&rd, &p->models[vf_run_ctx(pos)]);
      if (t < 0) return VOLCOMP_ERR_CORRUPT;
      if ((uint32_t)t == VF_TOK_EOB) break;
      if ((uint32_t)t > VF_TOKMAX_RUN) return VOLCOMP_ERR_CORRUPT;
      uint32_t run;
      if (!vf_hyb_read(&br, (uint32_t)t, &run)) return VOLCOMP_ERR_CORRUPT;
      pos += run;
      if (pos >= VF_BLKV) return VOLCOMP_ERR_CORRUPT;
      int lt = vf_rdec_get(&rd, &p->models[vf_level_ctx(pos, run)]);
      if (lt < 0 || (uint32_t)lt > VF_TOKMAX_LVL) return VOLCOMP_ERR_CORRUPT;
      uint32_t mag1, sign;
      if (!vf_hyb_read(&br, (uint32_t)lt, &mag1) || !vf_br_get(&br, 1, &sign)) return VOLCOMP_ERR_CORRUPT;
      if (mag1 + 1u > VF_AC_MAG_MAX) return VOLCOMP_ERR_CORRUPT;
      uint32_t nat = VF_SCAN16[pos];
      float stp = p->step[vf_radius(nat)];
      float v = vf_dequant_ac(mag1 + 1u, stp) * vf_dct_scale(nat);
      blk[nat] = sign ? -v : v;
      zmask |= 1u << (nat >> 8);
      hmask |= (nat >> 7 & 1u) << (nat >> 8);
      nnz_ac++;
      pos++;
    }
    uint32_t bz = bi >> 6, by = (bi >> 3) & 7u, bx = bi & 7u;
    if (nnz_ac == 0) { /* only blk[0] was written */
      uint8_t bv = vf_flat_value(blk[0]);
      blk[0] = 0.0f;
      for (uint32_t z = 0; z < 16; z++)
        for (uint32_t y = 0; y < 16; y++) memset(dst + vf_row_off(bz, by, bx, z, y), bv, 16);
      continue;
    }
    vcc__inv(kern, blk, zmask, hmask, vox);
    vf_clear_planes(blk, zmask);
    vf_scatter_block(dst + vf_row_off(bz, by, bx, 0, 0), (size_t)VOLCOMP_CHUNK_DIM * VOLCOMP_CHUNK_DIM,
                     VOLCOMP_CHUNK_DIM, vox);
  }
  if (!vf_rdec_finished(&rd) || !vf_br_finished(&br)) return VOLCOMP_ERR_CORRUPT;
  return VOLCOMP_OK;
}

static inline volcomp_status vcc_decode(const void *restrict enc, size_t enc_n, uint8_t *restrict dst_zyx,
                                        size_t dst_cap, int kernel) {
  if (!enc || !dst_zyx) return VOLCOMP_ERR_ARG;
  if (dst_cap < VOLCOMP_CHUNK_VOXELS) return VOLCOMP_ERR_SHORT_BUF;
  uint32_t mode;
  volcomp_status st = vll_chunk_mode(enc, enc_n, &mode);
  if (st != VOLCOMP_OK) return st;
  if (mode != VLL_MODE_LOSSY) return volcomp_decode(enc, enc_n, dst_zyx, dst_cap);
  const int kern = vcc__resolve_kernel(kernel);
  vf_parsed p;
  st = vf_parse(enc, enc_n, &p);
  if (st != VOLCOMP_OK) return st;
  for (uint32_t s = 0; s < VF_NSUB; s++) {
    st = vcc__decode_sub(&p, s, dst_zyx, kern);
    if (st != VOLCOMP_OK) return st;
  }
  return VOLCOMP_OK;
}

#endif /* VOLCODEC_COMPAT_H */
