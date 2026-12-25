/* vcc: command line of volcodec_compat.h, a volcomp-compatible encoder.
 *
 *   vcc encode [OPTIONS] --shape Z,Y,X IN.u8 OUT.vcs    raw uint8 volume (z-major, each side a multiple of 128)
 *   vcc decode [--kernel K] IN.vcs OUT.u8                back to raw uint8
 *   vcc chunk-encode [OPTIONS] IN128.u8 OUT.volc          one 128^3 chunk -> one volcomp stream (a zarr chunk)
 *   vcc chunk-decode [--kernel K] IN.volc OUT128.u8
 *   vcc info IN.vcs
 *   vcc bench [--kernel K] [--reps R] [--json] IN.vcs      decode with volcomp_decode and vcc_decode, compare, time
 *   vcc version
 *
 * OPTIONS: --q Q (default 4) | --target psnr:DB | maxerr:N | bytes:N  [--q-min Q --q-max Q]
 *          --lam L --window W --iters I --promote P --dc-range R --no-dc-trellis --tables 0|1 --rdo 0|1
 *          --kernel auto|volcomp|avx512|vec4|c --no-measure --json --overwrite
 * No output replaces a file that exists. With --overwrite, encode replaces an earlier .vcs file and chunk-encode an
 * earlier volcomp chunk, never the input and never anything else; raw output has no mark to know it by, so decode
 * and chunk-decode always want a new name.
 *
 * Every chunk in a .vcs file is a plain volcomp stream. The .vcs wrapper is only this tool's container: "VCCS",
 * version 1, three uint32 sides, uint32 chunk count, then (uint64 offset, uint64 length) per chunk in z-major chunk
 * order (length 0 = an all-zero chunk, which zarr would not store), then the streams one after another, to the end of
 * the file. Little-endian. Exit codes: 0 ok; 1 a stream could not be coded or decoded, or bench found a difference;
 * 2 bad arguments or files; 3 written, but a chunk misses its target.
 * MIT, see LICENSE beside this file. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include "volcodec_compat.h"

static double now_s(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}
[[noreturn]] static void die(const char *m) {
  fprintf(stderr, "vcc: %s\n", m);
  exit(2);
}
/* A stream that could not be coded or decoded: exit code 1. */
static int bad_stream(volcomp_status st) {
  fprintf(stderr, "vcc: %s\n", volcomp_status_string(st));
  return 1;
}
static int bad_chunk(size_t k, volcomp_status st) {
  fprintf(stderr, "vcc: chunk %zu: %s\n", k, volcomp_status_string(st));
  return 1;
}
static uint8_t *read_all(const char *path, size_t *n) {
  FILE *f = fopen(path, "rb");
  if (!f) die("cannot open input");
  if (fseek(f, 0, SEEK_END)) die("cannot seek input");
  long len = ftell(f);
  if (len < 0) die("cannot size input");
  rewind(f);
  uint8_t *b = malloc((size_t)len + 1);
  if (!b || fread(b, 1, (size_t)len, f) != (size_t)len) die("cannot read input");
  fclose(f);
  *n = (size_t)len;
  return b;
}
/* Refuse an output that exists, before any work: anything but a regular file, the input itself, and, without
 * --overwrite or when it does not start with this command's magic, any file. magic NULL: never replace. */
static void check_output(const char *in, const char *path, int overwrite, const char *magic) {
  struct stat a, b;
  if (lstat(path, &b)) {
    if (errno != ENOENT) die("cannot look at the output path");
    return;
  }
  if (!S_ISREG(b.st_mode)) die("the output exists and is not a regular file");
  if (!stat(in, &a) && a.st_dev == b.st_dev && a.st_ino == b.st_ino) die("the output is the input");
  if (!magic) die("the output exists: give a new name");
  if (!overwrite) die("the output exists: give a new name or --overwrite");
  char h[4] = {0};
  FILE *f = fopen(path, "rb");
  size_t got = f ? fread(h, 1, 4, f) : 0;
  if (f) fclose(f);
  if (got != 4 || memcmp(h, magic, 4)) die("the output exists and is not a file of this kind: not replaced");
}
/* Give the finished file its name only if nothing has it, also when a file came there since check_output looked: 0, or
 * -1 with errno. link() refuses a name in use. A disk without hard links gets the name from an exclusive empty file. */
static int give_name(const char *tmp, const char *path) {
  if (!link(tmp, path)) return unlink(tmp);
  if (errno != EPERM && errno != EOPNOTSUPP && errno != ENOSYS) return -1;
  int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0666);
  if (fd < 0) return -1;
  close(fd);
  if (!rename(tmp, path)) return 0;
  int e = errno;
  unlink(path); /* the empty file made just above */
  errno = e;
  return -1;
}
/* Write beside the output, then move into place, so a write that fails leaves no part of a file under its name. */
static void write_all(const char *in, const char *path, const void *p, size_t n, int overwrite, const char *magic) {
  check_output(in, path, overwrite, magic);
  char *tmp = malloc(strlen(path) + 32);
  if (!tmp) die("out of memory");
  sprintf(tmp, "%s.%ld.part", path, (long)getpid());
  int fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL, 0666);
  FILE *f = fd < 0 ? NULL : fdopen(fd, "wb");
  if (!f) die("cannot write output");
  int bad = fwrite(p, 1, n, f) != n;
  bad |= fclose(f) != 0;
  errno = 0;
  if (bad || (overwrite && magic ? rename(tmp, path) : give_name(tmp, path))) {
    int taken = !bad && errno == EEXIST;
    unlink(tmp);
    die(taken ? "the output exists: another program made it meanwhile; not replaced" : "cannot write output");
  }
  free(tmp);
}
/* A whole number or decimal and nothing else. */
static double num(const char *s) {
  char *end;
  errno = 0;
  double v = strtod(s, &end);
  if (end == s || *end || errno || !isfinite(v)) die("an option's value is not a number");
  return v;
}
static int whole(const char *s) {
  double v = num(s);
  if (v != floor(v) || fabs(v) > 1e9) die("an option's value is not a whole number");
  return (int)v;
}
static void put32(uint8_t *p, uint32_t v) {
  for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i));
}
static void put64(uint8_t *p, uint64_t v) {
  for (int i = 0; i < 8; i++) p[i] = (uint8_t)(v >> (8 * i));
}
static uint32_t get32(const uint8_t *p) {
  return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static uint64_t get64(const uint8_t *p) { return (uint64_t)get32(p) | (uint64_t)get32(p + 4) << 32; }

static int parse_kernel(const char *s) {
  if (!strcmp(s, "auto")) return VCC_KERNEL_AUTO;
  if (!strcmp(s, "volcomp")) return VCC_KERNEL_VOLCOMP;
  if (!strcmp(s, "avx512")) return VCC_KERNEL_AVX512;
  if (!strcmp(s, "vec4") || !strcmp(s, "neon")) return VCC_KERNEL_VEC4;
  if (!strcmp(s, "c")) return VCC_KERNEL_C;
  die("--kernel must be auto, volcomp, avx512, vec4 (neon) or c");
}

#define MAX_SIDE 1048576u /* so the number of voxels always fits 64 bits */
typedef struct cli {
  vcc_options o;
  int json, measure, overwrite, reps;
  size_t nz, ny, nx;
  int dec_kernel;
} cli;

/* enc: 1 for the encode commands; decoding takes --kernel, and bench --reps and --json too. */
static int parse_opts(int argc, char **argv, cli *c, int enc) {
  vcc_options_default(&c->o);
  c->json = c->overwrite = 0, c->measure = 1, c->reps = 5, c->nz = c->ny = c->nx = 0, c->dec_kernel = VCC_KERNEL_AUTO;
  int i = 0;
  for (; i < argc && argv[i][0] == '-' && argv[i][1] == '-'; i++) {
    const char *k = argv[i];
    const char *v = i + 1 < argc ? argv[i + 1] : NULL;
#define NEEDV (v ? (void)i++ : die("option needs a value"))
    if (!strcmp(k, "--kernel")) {
      NEEDV;
      c->o.kernel = c->dec_kernel = parse_kernel(v);
      continue;
    }
    if (enc < 0 && !strcmp(k, "--reps")) {
      NEEDV;
      c->reps = whole(v);
      if (c->reps < 1) die("--reps must be 1 or more");
      continue;
    }
    if (enc < 0 && !strcmp(k, "--json")) {
      c->json = 1;
      continue;
    }
    if (enc <= 0) {
      fprintf(stderr, "vcc: this command does not take %s\n", k);
      exit(2);
    }
    if (!strcmp(k, "--q")) NEEDV, c->o.q = (float)num(v);
    else if (!strcmp(k, "--lam")) NEEDV, c->o.lam = (float)num(v);
    else if (!strcmp(k, "--window")) NEEDV, c->o.window = whole(v);
    else if (!strcmp(k, "--iters")) NEEDV, c->o.iters = whole(v);
    else if (!strcmp(k, "--promote")) NEEDV, c->o.promote = (float)num(v);
    else if (!strcmp(k, "--dc-range")) NEEDV, c->o.dc_range = whole(v);
    else if (!strcmp(k, "--no-dc-trellis")) c->o.dc_trellis = 0;
    else if (!strcmp(k, "--tables")) NEEDV, c->o.tables = whole(v);
    else if (!strcmp(k, "--rdo")) NEEDV, c->o.rdo = whole(v);
    else if (!strcmp(k, "--q-min")) NEEDV, c->o.q_min = (float)num(v);
    else if (!strcmp(k, "--q-max")) NEEDV, c->o.q_max = (float)num(v);
    else if (!strcmp(k, "--no-measure")) c->measure = 0;
    else if (!strcmp(k, "--json")) c->json = 1;
    else if (!strcmp(k, "--overwrite")) c->overwrite = 1;
    else if (!strcmp(k, "--shape")) {
      NEEDV;
      unsigned z, y, x;
      int used = 0;
      if (strchr(v, '-') || sscanf(v, "%7u,%7u,%7u%n", &z, &y, &x, &used) != 3 || v[used]) die("--shape Z,Y,X");
      c->nz = z, c->ny = y, c->nx = x;
    } else if (!strcmp(k, "--target")) {
      NEEDV;
      const char *colon = strchr(v, ':');
      if (!colon) die("--target psnr:DB | maxerr:N | bytes:N");
      c->o.target_value = num(colon + 1);
      if (!strncmp(v, "psnr:", 5)) c->o.target = VCC_TARGET_PSNR;
      else if (!strncmp(v, "maxerr:", 7)) c->o.target = VCC_TARGET_MAXERR;
      else if (!strncmp(v, "bytes:", 6)) c->o.target = VCC_TARGET_BYTES;
      else die("--target psnr:DB | maxerr:N | bytes:N");
    } else {
      fprintf(stderr, "vcc: unknown option %s\n", k);
      exit(2);
    }
#undef NEEDV
  }
  return i;
}

static void chunk_io(uint8_t *vol, size_t ny, size_t nx, size_t cz, size_t cy, size_t cx, uint8_t *ch, int out) {
  for (size_t z = 0; z < 128; z++)
    for (size_t y = 0; y < 128; y++) {
      uint8_t *row = vol + ((cz * 128 + z) * ny + cy * 128 + y) * nx + cx * 128;
      if (out) memcpy(row, ch + (z * 128 + y) * 128, 128);
      else memcpy(ch + (z * 128 + y) * 128, row, 128);
    }
}

static int cmd_encode(int argc, char **argv) {
  cli c;
  int i = parse_opts(argc, argv, &c, 1);
  if (argc - i != 2) die("usage: vcc encode [OPTIONS] --shape Z,Y,X IN.u8 OUT.vcs");
  if (!c.nz || c.nz % 128 || !c.ny || c.ny % 128 || !c.nx || c.nx % 128) die("--shape: each side a multiple of 128");
  if (c.nz > MAX_SIDE || c.ny > MAX_SIDE || c.nx > MAX_SIDE) die("--shape: a side is larger than 1048576");
  check_output(argv[i], argv[i + 1], c.overwrite, "VCCS");
  size_t n;
  uint8_t *vol = read_all(argv[i], &n);
  if (n != c.nz * c.ny * c.nx) die("input size does not match --shape");
  const size_t gz = c.nz / 128, gy = c.ny / 128, gx = c.nx / 128, nch = gz * gy * gx;
  const size_t head = 4 + 4 + 12 + 4 + 16 * nch;
  size_t cap = head + 1024;
  uint8_t *out = malloc(cap), *ch = malloc(VOLCOMP_CHUNK_VOXELS), *dec = malloc(VOLCOMP_CHUNK_VOXELS);
  uint8_t *enc = malloc(VOLCOMP_ENCODE_BOUND);
  float *qs = calloc(nch, sizeof(float));
  if (!out || !ch || !dec || !enc || !qs) die("out of memory");
  memcpy(out, "VCCS", 4);
  out[4] = 1, out[5] = out[6] = out[7] = 0;
  put32(out + 8, (uint32_t)c.nz), put32(out + 12, (uint32_t)c.ny), put32(out + 16, (uint32_t)c.nx);
  put32(out + 20, (uint32_t)nch);
  size_t pos = head, zero = 0, met = 0;
  double sse = 0, t_enc = 0;
  int maxe = 0;
  for (size_t k = 0; k < nch; k++) {
    size_t cz = k / (gy * gx), cy = (k / gx) % gy, cx = k % gx;
    chunk_io(vol, c.ny, c.nx, cz, cy, cx, ch, 0);
    int allzero = 1;
    for (size_t v = 0; v < VOLCOMP_CHUNK_VOXELS && allzero; v++) allzero = ch[v] == 0;
    size_t len = 0;
    if (allzero) {
      zero++;
      met++;
    } else {
      vcc_info inf;
      double t0 = now_s();
      volcomp_status st = vcc_encode(ch, &c.o, enc, VOLCOMP_ENCODE_BOUND, &len, &inf);
      t_enc += now_s() - t0;
      if (st != VOLCOMP_OK) return bad_chunk(k, st);
      qs[k] = inf.q;
      met += c.o.target == VCC_TARGET_NONE || inf.target_met;
      if (c.measure) {
        st = volcomp_decode(enc, len, dec, VOLCOMP_CHUNK_VOXELS);
        if (st != VOLCOMP_OK) return bad_chunk(k, st);
        for (size_t v = 0; v < VOLCOMP_CHUNK_VOXELS; v++) {
          int d = abs((int)dec[v] - (int)ch[v]);
          sse += (double)(d * d);
          if (d > maxe) maxe = d;
        }
      }
    }
    if (pos + len > cap) {
      cap = (pos + len) * 2;
      out = realloc(out, cap);
      if (!out) die("out of memory");
    }
    memcpy(out + pos, enc, len);
    put64(out + 24 + 16 * k, len ? pos : 0), put64(out + 24 + 16 * k + 8, len);
    pos += len;
  }
  write_all(argv[i], argv[i + 1], out, pos, c.overwrite, "VCCS");
  const double vox = (double)n, mse = sse / vox;
  const double psnr = mse > 0 ? 10 * log10(65025.0 / mse) : INFINITY;
  const int timed = zero < nch; /* no chunk coded, no speed */
  if (c.json) {
    printf("{\"shape\":[%zu,%zu,%zu],\"chunks\":%zu,\"zero_chunks\":%zu,\"bytes\":%zu,\"bpv\":%.6f,", c.nz, c.ny, c.nx,
           nch, zero, pos, 8.0 * (double)pos / vox);
    if (timed) printf("\"enc_s\":%.4f,", t_enc);
    else printf("\"enc_s\":null,");
    printf("\"kernel\":\"%s\",\"targets_met\":%zu", vcc_kernel_name(c.o.kernel), met);
    if (c.measure) {
      printf(",\"mse\":%.9g,\"max_err\":%d,", mse, maxe);
      if (mse > 0) printf("\"psnr\":%.6g", psnr);
      else printf("\"psnr\":null");
    }
    printf(",\"q\":[");
    for (size_t k = 0; k < nch; k++) printf("%s%g", k ? "," : "", qs[k]);
    printf("]}\n");
  } else {
    printf("%zu chunks (%zu all-zero), %zu bytes, %.4f bits/voxel, ratio %.1f", nch, zero, pos,
           8.0 * (double)pos / vox, vox / (double)pos);
    if (timed) printf(", encode %.2f s (%s kernels)\n", t_enc, vcc_kernel_name(c.o.kernel));
    else printf(", nothing to encode\n");
    if (c.measure) printf("PSNR %.2f dB, max error %d (decoded with volcomp_decode)\n", psnr, maxe);
    if (c.o.target != VCC_TARGET_NONE) printf("target met in %zu of %zu chunks\n", met, nch);
  }
  return met == nch ? 0 : 3;
}

typedef struct vcs {
  uint8_t *buf;
  size_t n, nz, ny, nx, nch;
} vcs;
static void vcs_open(const char *path, vcs *v) {
  v->buf = read_all(path, &v->n);
  if (v->n < 24 || memcmp(v->buf, "VCCS", 4) || v->buf[4] != 1) die("not a .vcs file (version 1)");
  v->nz = get32(v->buf + 8), v->ny = get32(v->buf + 12), v->nx = get32(v->buf + 16), v->nch = get32(v->buf + 20);
  if (v->nz > MAX_SIDE || v->ny > MAX_SIDE || v->nx > MAX_SIDE) die("bad .vcs header");
  if (!v->nz || v->nz % 128 || !v->ny || v->ny % 128 || !v->nx || v->nx % 128 ||
      v->nch != (v->nz / 128) * (v->ny / 128) * (v->nx / 128) || 24 + 16 * v->nch > v->n)
    die("bad .vcs header");
  /* The streams follow one another to the end of the file, so an index that was cut or blanked shows here and is
   * not read as empty chunks. */
  uint64_t pos = 24 + 16 * (uint64_t)v->nch;
  for (size_t k = 0; k < v->nch; k++) {
    uint64_t off = get64(v->buf + 24 + 16 * k), len = get64(v->buf + 32 + 16 * k);
    if (len > v->n - pos || off != (len ? pos : 0)) die("bad .vcs index: the file is cut off or damaged");
    pos += len;
  }
  if (pos != v->n) die("bad .vcs index: the file is cut off or damaged");
}

static int cmd_decode(int argc, char **argv) {
  cli c;
  int i = parse_opts(argc, argv, &c, 0);
  if (argc - i != 2) die("usage: vcc decode [--kernel K] IN.vcs OUT.u8");
  check_output(argv[i], argv[i + 1], 0, NULL);
  vcs v;
  vcs_open(argv[i], &v);
  uint8_t *vol = malloc(v.nz * v.ny * v.nx), *ch = malloc(VOLCOMP_CHUNK_VOXELS);
  if (!vol || !ch) die("out of memory");
  const size_t gy = v.ny / 128, gx = v.nx / 128;
  for (size_t k = 0; k < v.nch; k++) {
    uint64_t off = get64(v.buf + 24 + 16 * k), len = get64(v.buf + 32 + 16 * k);
    if (!len) memset(ch, 0, VOLCOMP_CHUNK_VOXELS);
    else {
      volcomp_status st = vcc_decode(v.buf + off, (size_t)len, ch, VOLCOMP_CHUNK_VOXELS, c.dec_kernel);
      if (st != VOLCOMP_OK) return bad_chunk(k, st);
    }
    chunk_io(vol, v.ny, v.nx, k / (gy * gx), (k / gx) % gy, k % gx, ch, 1);
  }
  write_all(argv[i], argv[i + 1], vol, v.nz * v.ny * v.nx, 0, NULL);
  return 0;
}

static int cmd_info(int argc, char **argv) {
  if (argc != 1) die("usage: vcc info IN.vcs");
  vcs v;
  vcs_open(argv[0], &v);
  printf("shape %zu,%zu,%zu, %zu chunks, %zu bytes, %.4f bits/voxel\n", v.nz, v.ny, v.nx, v.nch, v.n,
         8.0 * (double)v.n / (double)(v.nz * v.ny * v.nx));
  for (size_t k = 0; k < v.nch; k++) {
    uint64_t off = get64(v.buf + 24 + 16 * k), len = get64(v.buf + 32 + 16 * k);
    float q = 0;
    if (len && volcomp_stream_q(v.buf + off, (size_t)len, &q) != VOLCOMP_OK) q = -1;
    printf("chunk %zu: %llu bytes, q %g\n", k, (unsigned long long)len, q);
  }
  return 0;
}

static int cmd_chunk(int argc, char **argv, int encode) {
  cli c;
  int i = parse_opts(argc, argv, &c, encode);
  if (argc - i != 2) die(encode ? "usage: vcc chunk-encode [OPTIONS] IN128.u8 OUT.volc"
                                : "usage: vcc chunk-decode [--kernel K] IN.volc OUT128.u8");
  if (c.nz) die("chunk-encode takes no --shape: a chunk is 128,128,128");
  check_output(argv[i], argv[i + 1], c.overwrite, encode ? "VOLC" : NULL);
  size_t n;
  uint8_t *in = read_all(argv[i], &n);
  if (encode) {
    if (n != VOLCOMP_CHUNK_VOXELS) die("input is not a 128^3 uint8 chunk");
    uint8_t *enc = malloc(VOLCOMP_ENCODE_BOUND);
    if (!enc) die("out of memory");
    size_t len;
    vcc_info inf;
    volcomp_status st = vcc_encode(in, &c.o, enc, VOLCOMP_ENCODE_BOUND, &len, &inf);
    if (st != VOLCOMP_OK) return bad_stream(st);
    write_all(argv[i], argv[i + 1], enc, len, c.overwrite, "VOLC");
    printf("%zu bytes, q %g%s\n", len, inf.q, c.o.target && !inf.target_met ? " (target not met)" : "");
    return c.o.target && !inf.target_met ? 3 : 0;
  }
  uint8_t *ch = malloc(VOLCOMP_CHUNK_VOXELS);
  if (!ch) die("out of memory");
  volcomp_status st = vcc_decode(in, n, ch, VOLCOMP_CHUNK_VOXELS, c.dec_kernel);
  if (st != VOLCOMP_OK) return bad_stream(st);
  write_all(argv[i], argv[i + 1], ch, VOLCOMP_CHUNK_VOXELS, 0, NULL);
  return 0;
}

static int by_size(const void *a, const void *b) {
  double x = *(const double *)a, y = *(const double *)b;
  return (x > y) - (x < y);
}
/* Decode every stored chunk with volcomp_decode and with vcc_decode, count the voxels that differ, and only when none
 * does, time both: reps passes each over all chunks, one thread, in alternating order, median and range. */
static int cmd_bench(int argc, char **argv) {
  cli c;
  int i = parse_opts(argc, argv, &c, -1);
  if (argc - i != 1) die("usage: vcc bench [--kernel K] [--reps R] [--json] IN.vcs");
  vcs v;
  vcs_open(argv[i], &v);
  uint8_t *a = malloc(VOLCOMP_CHUNK_VOXELS), *b = malloc(VOLCOMP_CHUNK_VOXELS);
  double *s[2] = {malloc((size_t)c.reps * sizeof(double)), malloc((size_t)c.reps * sizeof(double))};
  if (!a || !b || !s[0] || !s[1]) die("out of memory");
  size_t stored = 0, differ = 0;
  int maxd = 0;
#define STREAM(k) v.buf + get64(v.buf + 24 + 16 * (k)), (size_t)get64(v.buf + 32 + 16 * (k))
  for (size_t k = 0; k < v.nch; k++) {
    if (!get64(v.buf + 32 + 16 * k)) continue;
    stored++;
    volcomp_status st = volcomp_decode(STREAM(k), a, VOLCOMP_CHUNK_VOXELS);
    volcomp_status st2 = vcc_decode(STREAM(k), b, VOLCOMP_CHUNK_VOXELS, c.dec_kernel);
    if (st != VOLCOMP_OK || st2 != VOLCOMP_OK) return bad_chunk(k, st != VOLCOMP_OK ? st : st2);
    for (size_t x = 0; x < VOLCOMP_CHUNK_VOXELS; x++) {
      int d = abs((int)a[x] - (int)b[x]);
      differ += d != 0;
      if (d > maxd) maxd = d;
    }
  }
  if (!stored) die("no stored chunk to decode: nothing was compared or timed");
  if (!differ)
    for (int r = 0; r < c.reps; r++)
      for (int w = 0; w < 2; w++) {
        const int mine = (w + r) & 1;
        double t0 = now_s();
        for (size_t k = 0; k < v.nch; k++)
          if (get64(v.buf + 32 + 16 * k)) {
            if (mine) vcc_decode(STREAM(k), b, VOLCOMP_CHUNK_VOXELS, c.dec_kernel);
            else volcomp_decode(STREAM(k), a, VOLCOMP_CHUNK_VOXELS);
          }
        s[mine][r] = now_s() - t0;
      }
#undef STREAM
  const char *mk = vcc_kernel_name(c.dec_kernel), *vk = volcomp_kernels();
  if (c.json) printf("{\"chunks\":%zu,\"differ\":%zu,\"max_diff\":%d,\"reps\":%d", stored, differ, maxd, c.reps);
  else printf("%zu chunks, %zu voxels differ, at most by %d\n", stored, differ, maxd);
  for (int w = 0; w < 2; w++) {
    const char *name = w ? "vcc_decode" : "volcomp_decode", *kn = w ? mk : vk;
    if (differ) {
      if (c.json) printf(",\"%s\":null", name);
      continue;
    }
    qsort(s[w], (size_t)c.reps, sizeof(double), by_size);
    const double med = s[w][c.reps / 2], lo = s[w][0], hi = s[w][c.reps - 1];
    if (c.json)
      printf(",\"%s\":{\"kernels\":\"%s\",\"median_s\":%.6f,\"min_s\":%.6f,\"max_s\":%.6f}", name, kn, med, lo, hi);
    else
      printf("%-14s (%s kernels): median %.4f s, %.4f to %.4f s in %d passes\n", name, kn, med, lo, hi, c.reps);
  }
  if (c.json) printf("}\n");
  else if (differ) printf("not timed: the two decoders do not agree\n");
  return differ ? 1 : 0;
}

int main(int argc, char **argv) {
  const char *cmd = argc >= 2 ? argv[1] : "";
  if (!strcmp(cmd, "encode")) return cmd_encode(argc - 2, argv + 2);
  if (!strcmp(cmd, "decode")) return cmd_decode(argc - 2, argv + 2);
  if (!strcmp(cmd, "info")) return cmd_info(argc - 2, argv + 2);
  if (!strcmp(cmd, "bench")) return cmd_bench(argc - 2, argv + 2);
  if (!strcmp(cmd, "chunk-encode")) return cmd_chunk(argc - 2, argv + 2, 1);
  if (!strcmp(cmd, "chunk-decode")) return cmd_chunk(argc - 2, argv + 2, 0);
  if (!strcmp(cmd, "version")) {
    printf("vcc %s (volcomp %s; encoder kernels %s, volcomp kernels %s)\n", VCC_VERSION_STRING,
           VOLCOMP_VERSION_STRING, vcc_kernel_name(VCC_KERNEL_AUTO), volcomp_kernels());
    return 0;
  }
  fprintf(stderr, "usage: vcc encode|decode|chunk-encode|chunk-decode|info|bench|version ...\n"
                  "  vcc encode [--q Q | --target psnr:DB|maxerr:N|bytes:N] [--json] [--overwrite] --shape Z,Y,X IN.u8 "
                  "OUT.vcs\n"
                  "  vcc decode [--kernel auto|volcomp|avx512|vec4|c] IN.vcs OUT.u8\n");
  return 2;
}
