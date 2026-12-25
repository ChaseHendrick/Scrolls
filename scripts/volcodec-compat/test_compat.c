/* test_compat.c: tests for volcodec_compat.h. Run by tests/test_volcodec_compat.py.
 *
 *   test_compat [--quick] [CROP.u8 ...]     (crops: optional 256^3 uint8 cubes of real CT)
 *
 * Every check can fail, and each says what it compares:
 *   1  rdo=0 + tables=0 + volcomp kernels gives volcomp_encode's bytes (the driver is faithful)
 *   2  default streams decode with the unmodified volcomp_decode; volcomp_decode_block matches every
 *      block of the full decode; encoding is deterministic
 *   3  vcc_decode is byte for byte volcomp_decode with the matching kernels: AVX-512 vs volcomp's
 *      AVX2 (when the CPU has both), 4-lane vs volcomp's C kernels; the AVX2 vs C difference is
 *      printed as the control that shows the comparison can see a 1-LSB change
 *   4  every forward kernel gives a valid stream of about the same size and quality
 *   5  targets: PSNR and max error measured with volcomp_decode, bytes by length; an unreachable
 *      target says so (target_met = 0) and still returns a valid stream
 *   6  fuzz: random volumes (noise, constants, ramps, spikes, 0/255 patterns) x random q and options
 *   7  truncated and corrupted streams are refused or decode identically in both decoders, never crash
 *   8  argument checks
 * MIT, see LICENSE beside this file. */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "volcodec_compat.h"

#define N VOLCOMP_CHUNK_VOXELS
static int failures = 0, checks = 0;
#define CHECK(cond, ...)                                                                                     \
  do {                                                                                                       \
    checks++;                                                                                                \
    if (!(cond)) {                                                                                           \
      failures++;                                                                                            \
      fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__);                                                  \
      fprintf(stderr, __VA_ARGS__);                                                                          \
      fprintf(stderr, "\n");                                                                                 \
    }                                                                                                        \
  } while (0)

static uint64_t rng_s = 0x9e3779b97f4a7c15ull;
static uint64_t rnd(void) {
  rng_s ^= rng_s << 13;
  rng_s ^= rng_s >> 7;
  rng_s ^= rng_s << 17;
  return rng_s;
}
static double rndu(void) { return (double)(rnd() >> 11) / 9007199254740992.0; }

/* CT-like synthetic chunk: smooth value noise in layered sheets plus white noise */
static void make_ct(uint8_t *v, uint64_t seed, double noise, double contrast) {
  float lat[9 * 9 * 9];
  rng_s = seed | 1u;
  for (int i = 0; i < 9 * 9 * 9; i++) lat[i] = (float)rndu();
  for (int z = 0; z < 128; z++)
    for (int y = 0; y < 128; y++)
      for (int x = 0; x < 128; x++) {
        float fz = z / 16.0f, fy = y / 16.0f, fx = x / 16.0f;
        int iz = (int)fz, iy = (int)fy, ix = (int)fx;
        float tz = fz - iz, ty = fy - iy, tx = fx - ix, s = 0.0f;
        for (int dz = 0; dz < 2; dz++)
          for (int dy = 0; dy < 2; dy++)
            for (int dx = 0; dx < 2; dx++)
              s += lat[((iz + dz) * 9 + iy + dy) * 9 + ix + dx] * (dz ? tz : 1 - tz) * (dy ? ty : 1 - ty) *
                   (dx ? tx : 1 - tx);
        double sheet = 0.5 + 0.5 * sin(0.35 * (z + 6.0 * s));
        double val = 90.0 + contrast * sheet * s + noise * (rndu() + rndu() + rndu() - 1.5);
        v[((size_t)z * 128 + y) * 128 + x] = (uint8_t)(val < 0 ? 0 : val > 255 ? 255 : val);
      }
}
static void make_pattern(uint8_t *v, int kind, uint64_t seed) {
  rng_s = seed | 1u;
  switch (kind) {
  case 0: for (size_t i = 0; i < N; i++) v[i] = (uint8_t)rnd(); break;              /* white noise */
  case 1: memset(v, (int)(rnd() & 255), N); break;                                    /* constant */
  case 2: for (size_t i = 0; i < N; i++) v[i] = (uint8_t)((i >> 14) + (i & 127)); break; /* ramps */
  case 3: memset(v, 0, N); for (int k = 0; k < 300; k++) v[rnd() % N] = 255; break;   /* spikes in air */
  case 4: for (size_t i = 0; i < N; i++) v[i] = ((i ^ (i >> 7) ^ (i >> 14)) & 1) ? 255 : 0; break; /* 0/255 */
  case 5: make_ct(v, seed, 6.0, 120.0); for (size_t i = 0; i < N / 3; i++) v[i] = 0; break; /* masked CT */
  default: make_ct(v, seed, 20.0, 160.0); break;                                       /* noisy CT */
  }
}

static uint8_t *enc, *enc2, *d0, *d1, *blk;

static double mse_of(const uint8_t *a, const uint8_t *b, int *maxe) {
  double s = 0;
  int m = 0;
  for (size_t i = 0; i < N; i++) {
    int d = abs((int)a[i] - (int)b[i]);
    s += d * d;
    if (d > m) m = d;
  }
  if (maxe) *maxe = m;
  return s / N;
}

/* 1 */
static void t_equivalence(const uint8_t *src, const char *what) {
  const float qs[] = {1.0f, 2.5f, 8.0f, 31.0f, 200.0f};
  for (int i = 0; i < 5; i++) {
    size_t n0 = 0, n1 = 0;
    CHECK(volcomp_encode(src, qs[i], enc, VOLCOMP_ENCODE_BOUND, &n0) == VOLCOMP_OK, "volcomp_encode");
    vcc_options o;
    vcc_options_default(&o);
    o.q = qs[i], o.rdo = 0, o.tables = 0, o.kernel = VCC_KERNEL_VOLCOMP;
    CHECK(vcc_encode(src, &o, enc2, VOLCOMP_ENCODE_BOUND, &n1, NULL) == VOLCOMP_OK, "vcc_encode rdo=0");
    CHECK(n0 == n1 && memcmp(enc, enc2, n0) == 0, "%s q %g: rdo=0 stream differs from volcomp_encode (%zu vs %zu)",
          what, qs[i], n1, n0);
  }
}

/* 2 and 3 */
static void t_stream(const uint8_t *src, const vcc_options *o, const char *what, int all_blocks) {
  size_t n = 0, n2 = 0;
  vcc_info inf;
  volcomp_status st = vcc_encode(src, o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf);
  CHECK(st == VOLCOMP_OK, "%s: vcc_encode status %d", what, st);
  if (st != VOLCOMP_OK) return;
  CHECK(n == inf.bytes && n > 0, "%s: info.bytes", what);
  bool ll = true;
  CHECK(volcomp_is_lossless(enc, n, &ll) == VOLCOMP_OK && !ll, "%s: not a lossy volcomp stream", what);
  float sq = 0;
  CHECK(volcomp_stream_q(enc, n, &sq) == VOLCOMP_OK && sq == inf.q, "%s: stream q %g vs info %g", what, sq, inf.q);
  CHECK(volcomp_decode(enc, n, d0, N) == VOLCOMP_OK, "%s: volcomp_decode refused the stream", what);
  CHECK(vcc_encode(src, o, enc2, VOLCOMP_ENCODE_BOUND, &n2, NULL) == VOLCOMP_OK && n2 == n && !memcmp(enc, enc2, n),
        "%s: encoding is not deterministic", what);
  /* block access agrees with the full decode */
  for (uint32_t b = 0; b < 512; b += all_blocks ? 1u : 37u) {
    uint32_t bz = b >> 6, by = (b >> 3) & 7u, bx = b & 7u;
    CHECK(volcomp_decode_block(enc, n, bz, by, bx, blk, VOLCOMP_BLOCK_VOXELS) == VOLCOMP_OK, "%s: block decode", what);
    int same = 1;
    for (uint32_t z = 0; z < 16 && same; z++)
      for (uint32_t y = 0; y < 16 && same; y++)
        same = !memcmp(blk + (z * 16 + y) * 16, d0 + ((bz * 16 + z) * 128 + by * 16 + y) * 128 + bx * 16, 16);
    CHECK(same, "%s: volcomp_decode_block differs from volcomp_decode at block %u", what, b);
  }
  /* vcc_decode against volcomp's decoder with the matching kernels */
  uint8_t *ref_c = d1;
  CHECK(vcc_decode(enc, n, ref_c, N, VCC_KERNEL_C) == VOLCOMP_OK, "%s: vcc_decode C", what);
  static uint8_t tmp[N];
  CHECK(vcc_decode(enc, n, tmp, N, VCC_KERNEL_VEC4) == VOLCOMP_OK && !memcmp(tmp, ref_c, N),
        "%s: 4-lane decode differs from volcomp's C kernels", what);
  if (!strcmp(volcomp_kernels(), "c")) {
    CHECK(!memcmp(d0, ref_c, N), "%s: volcomp_decode (C build) differs from the C-kernel path", what);
  } else {
    CHECK(vcc_decode(enc, n, tmp, N, VCC_KERNEL_VOLCOMP) == VOLCOMP_OK && !memcmp(tmp, d0, N),
          "%s: volcomp-kernel path differs from volcomp_decode", what);
    if (!strcmp(vcc_kernel_name(VCC_KERNEL_AVX512), "avx512"))
      CHECK(vcc_decode(enc, n, tmp, N, VCC_KERNEL_AVX512) == VOLCOMP_OK && !memcmp(tmp, d0, N),
            "%s: AVX-512 decode differs from volcomp's AVX2 decode", what);
  }
}

static int control_avx2_vs_c(const uint8_t *src) { /* how many voxels volcomp's own kernel sets disagree on */
  size_t n;
  if (volcomp_encode(src, 2.0f, enc, VOLCOMP_ENCODE_BOUND, &n) != VOLCOMP_OK) return -1;
  volcomp_decode(enc, n, d0, N);
  vcc_decode(enc, n, d1, N, VCC_KERNEL_C);
  int diff = 0;
  for (size_t i = 0; i < N; i++) diff += d0[i] != d1[i];
  return diff;
}

/* 4 */
static void t_kernels(const uint8_t *src, const char *what) {
  const int ks[] = {VCC_KERNEL_C, VCC_KERNEL_VOLCOMP, VCC_KERNEL_AVX512, VCC_KERNEL_VEC4};
  double m0 = 0;
  size_t n0 = 0;
  for (int i = 0; i < 4; i++) {
    vcc_options o;
    vcc_options_default(&o);
    o.q = 4.0f, o.kernel = ks[i];
    size_t n;
    vcc_info inf;
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf) == VOLCOMP_OK, "%s kernel %d", what, ks[i]);
    CHECK(volcomp_decode(enc, n, d0, N) == VOLCOMP_OK, "%s kernel %s: decode", what, inf.kernel);
    double m = mse_of(src, d0, NULL);
    if (i == 0) m0 = m, n0 = n;
    else {
      CHECK(fabs((double)n - (double)n0) <= 0.01 * (double)n0 + 64, "%s kernel %s: %zu bytes vs %zu with C", what,
            inf.kernel, n, n0);
      CHECK(fabs(m - m0) <= 0.01 * m0 + 0.01, "%s kernel %s: MSE %.4f vs %.4f with C", what, inf.kernel, m, m0);
    }
  }
}

/* 5 */
static void t_targets(const uint8_t *src, const char *what) {
  vcc_options o;
  vcc_info inf;
  size_t n, n4;
  int mx, m2;
  /* reachable targets, set from what q 2 and q 4 give on this chunk */
  vcc_options_default(&o);
  o.q = 2.0f;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_OK, "q 2");
  volcomp_decode(enc, n, d0, N);
  const double p2 = 10 * log10(65025.0 / mse_of(src, d0, &m2));
  o.q = 4.0f;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n4, NULL) == VOLCOMP_OK, "q 4");
  vcc_options_default(&o);
  o.target = VCC_TARGET_PSNR, o.target_value = p2 - 0.5;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf) == VOLCOMP_OK, "psnr target");
  volcomp_decode(enc, n, d0, N);
  double m = mse_of(src, d0, &mx), psnr = 10 * log10(65025.0 / m);
  CHECK(inf.target_met && psnr >= o.target_value && fabs(m - inf.mse) < 1e-9 && inf.q >= 2.0f,
        "%s: PSNR target %.2f: got %.3f dB at q %g, met %d", what, o.target_value, psnr, inf.q, inf.target_met);
  o.target = VCC_TARGET_MAXERR, o.target_value = m2 + 2;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf) == VOLCOMP_OK, "maxerr target");
  volcomp_decode(enc, n, d0, N);
  mse_of(src, d0, &mx);
  CHECK(inf.target_met && mx <= m2 + 2 && mx == inf.max_err, "%s: max-error target %d: got %d, met %d", what, m2 + 2,
        mx, inf.target_met);
  o.target = VCC_TARGET_BYTES, o.target_value = (double)n4;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf) == VOLCOMP_OK, "bytes target");
  CHECK(volcomp_decode(enc, n, d0, N) == VOLCOMP_OK, "bytes target decode");
  CHECK(inf.target_met && n <= n4 && inf.q <= 4.0f, "%s: bytes target %zu: got %zu at q %g, met %d", what, n4, n,
        inf.q, inf.target_met);
  o.target = VCC_TARGET_MAXERR, o.target_value = 0.5; /* below what any lossy q can promise on this data */
  o.q_min = 200.0f;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, &inf) == VOLCOMP_OK, "unreachable target");
  CHECK(!inf.target_met && volcomp_decode(enc, n, d0, N) == VOLCOMP_OK, "%s: unreachable target: met %d", what,
        inf.target_met);
}

/* 6 */
static void t_fuzz(int rounds, uint8_t *src) {
  for (int r = 0; r < rounds; r++) {
    uint64_t seed = 0x1234567ull + (uint64_t)r * 7919u;
    make_pattern(src, r % 7, seed);
    rng_s = seed * 31u + 1u;
    vcc_options o;
    vcc_options_default(&o);
    o.q = 1.0f + (float)(rndu() * rndu() * 254.0);
    o.lam = rnd() % 4 ? (float)(rndu() * 6.0) : -1.0f;
    o.rdo = (int)(rnd() % 4 != 0);
    o.window = 1 + (int)(rnd() % 16);
    o.iters = 1 + (int)(rnd() % 3);
    o.promote = 0.2f + (float)rndu();
    o.dc_trellis = (int)(rnd() & 1);
    o.dc_range = (int)(rnd() % 12);
    o.tables = (int)(rnd() & 1);
    o.lam_mode = (int)(rnd() % 3 == 0);
    o.kernel = (int)(rnd() % 5);
    o.check_smooth = (int)(rnd() % 5 == 0);
    char what[96];
    snprintf(what, sizeof what, "fuzz %d (pattern %d, q %.3f, rdo %d, kernel %d)", r, r % 7, o.q, o.rdo, o.kernel);
    t_stream(src, &o, what, 0);
  }
}

/* 7 */
static void t_corrupt(const uint8_t *src, int rounds) {
  vcc_options o;
  vcc_options_default(&o);
  o.q = 3.0f;
  size_t n;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_OK, "corrupt: encode");
  for (int r = 0; r < rounds; r++) { /* truncations: the format's exact accounting must refuse them */
    size_t cut = (size_t)(rnd() % n);
    memcpy(enc2, enc, cut);
    volcomp_status a = volcomp_decode(enc2, cut, d0, N), b = vcc_decode(enc2, cut, d1, N, VCC_KERNEL_AUTO);
    CHECK(a != VOLCOMP_OK && b != VOLCOMP_OK, "truncated stream (%zu of %zu bytes) accepted: %d %d", cut, n, a, b);
  }
  int both_ok = 0;
  for (int r = 0; r < rounds; r++) { /* byte flips: refused, or the same output from both decoders */
    memcpy(enc2, enc, n);
    int flips = 1 + (int)(rnd() % 4);
    for (int k = 0; k < flips; k++) enc2[rnd() % n] ^= (uint8_t)(1u << (rnd() % 8));
    volcomp_status a = volcomp_decode(enc2, n, d0, N), b = vcc_decode(enc2, n, d1, N, VCC_KERNEL_VOLCOMP);
    CHECK(a == b, "corrupted stream: volcomp_decode %d vs vcc_decode %d", a, b);
    if (a == VOLCOMP_OK && b == VOLCOMP_OK) {
      both_ok++;
      CHECK(!memcmp(d0, d1, N), "corrupted stream decoded differently by the two decoders");
    }
  }
  printf("  corruption: %d of %d flipped streams still parse (both decoders agree on all)\n", both_ok, rounds);
  /* random garbage with a valid header */
  for (int r = 0; r < rounds; r++) {
    size_t len = 8 + (size_t)(rnd() % 4096);
    for (size_t i = 0; i < len; i++) enc2[i] = (uint8_t)rnd();
    memcpy(enc2, enc, 8);
    volcomp_status a = volcomp_decode(enc2, len, d0, N), b = vcc_decode(enc2, len, d1, N, VCC_KERNEL_VOLCOMP);
    CHECK(a == b, "garbage: %d vs %d", a, b);
  }
}

/* 8 */
static void t_args(const uint8_t *src) {
  vcc_options o;
  vcc_options_default(&o);
  size_t n;
  CHECK(vcc_encode(NULL, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "NULL src");
  CHECK(vcc_encode(src, NULL, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "NULL options");
  CHECK(vcc_encode(src, &o, NULL, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "NULL dst");
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, NULL, NULL) == VOLCOMP_ERR_ARG, "NULL out_n");
  const float bad[] = {0.0f, 0.99f, 255.5f, -1.0f, NAN, INFINITY};
  for (int i = 0; i < 6; i++) {
    o.q = bad[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "q %g accepted", bad[i]);
  }
  vcc_options_default(&o);
  o.promote = 0.0f;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "promote 0 accepted");
  const float inf_nan[] = {NAN, INFINITY, -INFINITY};
  for (int i = 0; i < 3; i++) {
    vcc_options_default(&o);
    o.promote = inf_nan[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "promote %g", inf_nan[i]);
    vcc_options_default(&o);
    o.lam = inf_nan[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "lam %g", inf_nan[i]);
    vcc_options_default(&o);
    o.target = VCC_TARGET_MAXERR, o.target_value = 20.0, o.q = inf_nan[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "start q %g", inf_nan[i]);
    vcc_options_default(&o);
    o.target = VCC_TARGET_MAXERR, o.target_value = inf_nan[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "target %g", inf_nan[i]);
  }
  const int ranges[] = {-1, -8, INT_MIN};
  for (int i = 0; i < 3; i++) {
    vcc_options_default(&o);
    o.dc_range = ranges[i];
    CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "dc_range %d", ranges[i]);
  }
  vcc_options_default(&o);
  o.target = 7;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "unknown target accepted");
  o.target = VCC_TARGET_PSNR, o.target_value = 40.0, o.q_min = 9.0f, o.q_max = 4.0f;
  CHECK(vcc_encode(src, &o, enc, VOLCOMP_ENCODE_BOUND, &n, NULL) == VOLCOMP_ERR_ARG, "q_min > q_max accepted");
  vcc_options_default(&o);
  o.q = 2.0f;
  CHECK(vcc_encode(src, &o, enc, 100, &n, NULL) == VOLCOMP_ERR_SHORT_BUF, "short dst not reported");
  o.target = VCC_TARGET_PSNR, o.target_value = 40.0;
  CHECK(vcc_encode(src, &o, enc, 100, &n, NULL) == VOLCOMP_ERR_SHORT_BUF, "short dst with a target not reported");
  CHECK(vcc_decode(NULL, 10, d0, N, 0) == VOLCOMP_ERR_ARG, "decode NULL");
  CHECK(vcc_decode(enc, 10, d0, N - 1, 0) == VOLCOMP_ERR_SHORT_BUF, "decode short dst");
  /* a lossless stream goes through volcomp_decode */
  CHECK(volcomp_encode(src, 0.0f, enc, VOLCOMP_ENCODE_BOUND, &n) == VOLCOMP_OK &&
            vcc_decode(enc, n, d0, N, 0) == VOLCOMP_OK && !memcmp(d0, src, N),
        "lossless stream through vcc_decode");
}

static int read_crop(const char *path, uint8_t *cube) {
  FILE *f = fopen(path, "rb");
  if (!f) return 0;
  size_t got = fread(cube, 1, 256u * 256u * 256u, f);
  fclose(f);
  return got == 256u * 256u * 256u;
}

int main(int argc, char **argv) {
  int quick = 0, a = 1;
  if (a < argc && !strcmp(argv[a], "--quick")) quick = 1, a++;
  enc = malloc(VOLCOMP_ENCODE_BOUND), enc2 = malloc(VOLCOMP_ENCODE_BOUND);
  d0 = malloc(N), d1 = malloc(N), blk = malloc(VOLCOMP_BLOCK_VOXELS);
  uint8_t *src = malloc(N);
  if (!enc || !enc2 || !d0 || !d1 || !blk || !src) return 2;
  printf("volcodec_compat %s on volcomp %s; volcomp kernels %s, encoder kernels (auto) %s\n", VCC_VERSION_STRING,
         VOLCOMP_VERSION_STRING, volcomp_kernels(), vcc_kernel_name(VCC_KERNEL_AUTO));

  make_ct(src, 11, 6.0, 120.0);
  printf("1 equivalence with volcomp_encode\n");
  t_equivalence(src, "synthetic CT");
  printf("2-3 streams, block access, decoders\n");
  vcc_options o;
  vcc_options_default(&o);
  o.q = 4.0f;
  t_stream(src, &o, "synthetic CT q 4", 1);
  int ctrl = control_avx2_vs_c(src);
  printf("  control: volcomp's own AVX2 and C kernels disagree on %d voxels of this chunk at q 2%s\n", ctrl,
         strcmp(volcomp_kernels(), "c") ? "" : " (C build: 0 expected)");
  printf("4 forward kernels\n");
  t_kernels(src, "synthetic CT");
  printf("5 targets\n");
  t_targets(src, "synthetic CT");
  printf("6 fuzz\n");
  t_fuzz(quick ? 10 : 40, src);
  printf("7 truncated and corrupted streams\n");
  make_ct(src, 5, 12.0, 140.0);
  t_corrupt(src, quick ? 30 : 200);
  printf("8 arguments\n");
  t_args(src);

  if (a < argc) {
    uint8_t *cube = malloc(256u * 256u * 256u);
    for (; a < argc; a++) {
      if (!read_crop(argv[a], cube)) {
        fprintf(stderr, "skip %s (not a 256^3 uint8 cube)\n", argv[a]);
        continue;
      }
      for (int c = 0; c < 8; c += quick ? 7 : 3) {
        int cz = c / 4, cy = (c / 2) % 2, cx = c % 2;
        for (int z = 0; z < 128; z++)
          for (int y = 0; y < 128; y++)
            memcpy(src + ((size_t)z * 128 + y) * 128,
                   cube + ((size_t)(cz * 128 + z) * 256 + cy * 128 + y) * 256 + cx * 128, 128);
        char what[300];
        snprintf(what, sizeof what, "%s chunk %d", strrchr(argv[a], '/') ? strrchr(argv[a], '/') + 1 : argv[a], c);
        printf("crop %s\n", what);
        t_equivalence(src, what);
        vcc_options_default(&o);
        o.q = 2.0f;
        t_stream(src, &o, what, !quick);
        if (!quick) t_targets(src, what);
      }
    }
    free(cube);
  }
  printf("%d checks, %d failures\n", checks, failures);
  free(src), free(enc), free(enc2), free(d0), free(d1), free(blk);
  return failures ? 1 : 0;
}
