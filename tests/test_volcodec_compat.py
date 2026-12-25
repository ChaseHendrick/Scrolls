"""scripts/volcodec-compat: the encoder and decoder against volcomp itself, the vcc command, and the recorded sizes.

The tests that compile need a C compiler and VOLCOMP_DIR, a folder with villa's volcomp.h 1.3.x; without them they
skip. All volumes are made up. VCC_QUICK=0 runs test_compat.c in full."""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scripts" / "volcodec-compat"
ROWS = ROOT / "docs" / "evidence" / "2026-10-18-volcodec-compat" / "rows.json"
CC = os.environ.get("CC", "cc")
VOLCOMP = os.environ.get("VOLCOMP_DIR", "")
READY = bool(VOLCOMP) and Path(VOLCOMP, "volcomp.h").is_file() and shutil.which(CC) is not None
N = 128 ** 3


def build(source, out, *flags):
    subprocess.run([CC, "-std=gnu2x", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", *flags, f"-I{SRC}",
                    "-isystem", VOLCOMP, str(SRC / source), "-lm", "-o", str(out)], check=True)


def sheets(seed=0, chunks=2):
    """Raw bytes of a chunks x 1 x 1 volume: waves plus noise."""
    import random
    rng = random.Random(seed)
    noise = [rng.randrange(9) for _ in range(4099)]
    return bytes((90 + int(40 * math.sin((z + y / 5) / 6)) + noise[(z * 131 + y * 17 + x) % 4099]) & 255
                 for z in range(128 * chunks) for y in range(128) for x in range(128))


@unittest.skipUnless(READY, "needs a C compiler and VOLCOMP_DIR with villa's volcomp.h")
class TestCode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        cls.top = Path(cls.dir.name)
        cls.vcc = cls.top / "vcc"
        build("vcc.c", cls.vcc)
        cls.raw = sheets()
        (cls.top / "in.u8").write_bytes(cls.raw)
        (cls.top / "chunk.u8").write_bytes(cls.raw[:N])
        cls.run_vcc(cls, "encode", "--shape", "256,128,128", "--q", "3", "in.u8", "in.vcs")

    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=self.top)
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)

    def run_vcc(self, *args, code=0):
        r = subprocess.run([str(self.vcc), *map(str, args)], cwd=self.top, capture_output=True, text=True)
        if r.returncode != code:
            raise AssertionError(f"{args}: exit {r.returncode}, not {code}: {r.stdout}{r.stderr}")
        return r

    def refused(self, *args, why="", code=2):
        r = self.run_vcc(*args, code=code)
        self.assertEqual(r.stdout, "")
        self.assertRegex(r.stderr, r"\Avcc: [^\n]+\n\Z")
        self.assertIn(why, r.stderr)

    def test_against_volcomp(self):
        """test_compat.c: with the search off the bytes are volcomp_encode's; every stream decodes with volcomp_decode;
        vcc_decode gives volcomp_decode's voxels; targets; damaged streams. Twice: volcomp with and without AVX2."""
        quick = [] if os.environ.get("VCC_QUICK") == "0" else ["--quick"]
        for flags in ((), ("-DVOLCOMP_NO_AVX2",)):
            build("test_compat.c", self.d / "t", *flags)
            r = subprocess.run([str(self.d / "t"), *quick], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(" 0 failures", r.stdout)

    def test_round_trip_and_summary(self):
        s = json.loads(self.run_vcc("encode", "--shape", "256,128,128", "--q", "3", "--json", "in.u8",
                                    self.d / "a.vcs").stdout)
        self.assertEqual((self.d / "a.vcs").read_bytes(), (self.top / "in.vcs").read_bytes())
        self.run_vcc("decode", self.d / "a.vcs", self.d / "a.u8")
        out = (self.d / "a.u8").read_bytes()
        self.assertEqual(len(out), len(self.raw))
        d = [abs(a - b) for a, b in zip(out, self.raw)]
        self.assertAlmostEqual(sum(v * v for v in d) / len(d), s["mse"], places=6)
        self.assertEqual((max(d), s["chunks"], s["bytes"]), (s["max_err"], 2, (self.d / "a.vcs").stat().st_size))
        self.assertGreater(s["enc_s"], 0)

    def test_target(self):
        r = self.run_vcc("encode", "--shape", "256,128,128", "--target", "maxerr:12", "in.u8", self.d / "a.vcs")
        self.assertIn("target met in 2 of 2", r.stdout)
        self.run_vcc("decode", self.d / "a.vcs", self.d / "a.u8")
        self.assertLessEqual(max(abs(a - b) for a, b in zip((self.d / "a.u8").read_bytes(), self.raw)), 12)
        r = self.run_vcc("encode", "--shape", "256,128,128", "--target", "maxerr:2", "in.u8", self.d / "b.vcs", code=3)
        self.assertIn("target met in 0 of 2", r.stdout)      # out of reach at the finest q: written, and said so
        self.run_vcc("chunk-encode", "--target", "bytes:10", "chunk.u8", self.d / "c.volc", code=3)

    def test_chunk_commands(self):
        self.run_vcc("chunk-encode", "--q", "3", "chunk.u8", self.d / "c.volc")
        self.assertEqual((self.d / "c.volc").read_bytes()[:4], b"VOLC")
        self.run_vcc("chunk-decode", self.d / "c.volc", self.d / "c.u8")
        self.run_vcc("decode", "in.vcs", self.d / "a.u8")
        self.assertEqual((self.d / "c.u8").read_bytes(), (self.d / "a.u8").read_bytes()[:N])

    def test_no_file_is_lost(self):
        keep = self.d / "keep"
        shape = ("--shape", "256,128,128")
        for text in (b"", b"notes", b"VCC", self.raw):
            keep.write_bytes(text)
            for args in (("encode", *shape, "in.u8", keep), ("encode", "--overwrite", *shape, "in.u8", keep),
                         ("decode", "in.vcs", keep), ("chunk-encode", "--overwrite", "chunk.u8", keep)):
                self.refused(*args, why="the output exists")
                self.assertEqual(keep.read_bytes(), text)
        self.refused("decode", "--overwrite", "in.vcs", keep, why="does not take --overwrite")
        (self.d / "folder").mkdir()
        self.refused("encode", "--overwrite", *shape, "in.u8", self.d / "folder", why="not a regular file")
        (self.d / "link").symlink_to(keep)
        self.refused("encode", "--overwrite", *shape, "in.u8", self.d / "link", why="not a regular file")
        magic = self.d / "in.u8"                             # an input that looks like this tool's own output
        magic.write_bytes(b"VCCS" + self.raw[4:])
        os.link(magic, self.d / "same")
        for out in (magic, self.d / "same"):
            self.refused("encode", "--overwrite", *shape, magic, out, why="the output is the input")
        self.assertEqual(magic.read_bytes(), b"VCCS" + self.raw[4:])
        self.run_vcc("encode", *shape, "in.u8", self.d / "a.vcs")
        self.refused("encode", *shape, "in.u8", self.d / "a.vcs", why="--overwrite")
        self.run_vcc("encode", "--overwrite", "--q", "9", *shape, "in.u8", self.d / "a.vcs")
        self.assertEqual([p.name for p in self.d.glob("*.part")], [])

    def test_cut_off_and_damaged_inputs(self):
        good = (self.top / "in.vcs").read_bytes()
        bad = self.d / "bad.vcs"
        blank = good[:24] + bytes(16) + good[40:]            # the first chunk's index entry blanked
        for data in (b"", good[:10], good[:40], good[:-1], good[:len(good) // 2], good + b"\0", blank,
                     good[:8] + b"\xff" * 16 + good[24:], good[:8] + bytes(16) + good[24:]):
            bad.write_bytes(data)
            for args in (("decode", bad, self.d / "o.u8"), ("info", bad), ("bench", bad)):
                self.refused(*args)
        self.assertFalse((self.d / "o.u8").exists())
        for data in (b"", self.raw[:-1]):
            bad.write_bytes(data)
            self.refused("encode", "--shape", "256,128,128", bad, self.d / "o.vcs", why="does not match --shape")
        for data in (b"", good[56:200]):
            bad.write_bytes(data)
            self.refused("chunk-decode", bad, self.d / "o.u8", code=1)

    def test_bad_arguments(self):
        for args in (("--shape", "100,128,128"), ("--shape", "256,128"), ("--shape", "-256,128,128"),
                     ("--shape", "256,128,128x"), ("--q", "abc"), ("--q", "nan"), ("--q", ""), ("--window", "1.5"),
                     ("--target", "psnr"), ("--target", "psnr:high"), ("--kernel", "gpu"), ("--nonsense",), ("--q",)):
            self.refused("encode", *args, "in.u8", self.d / "o.vcs")
        self.refused("decode", "--q", "3", "in.vcs", self.d / "o.u8", why="does not take --q")
        self.refused("info", "no-such-file")
        self.assertEqual(list(self.d.iterdir()), [])

    def test_option_values_the_encoder_cannot_use(self):
        """Exit 1 and one line from both commands. A negative --dc-range once wrote past a buffer; the rest became
        infinite as a float, or was replaced by another value without a word."""
        target = ("--target", "maxerr:12")
        for args in (("--q", "0"), ("--q", "256"), ("--q", "1e300"), ("--dc-range", "-1"), ("--dc-range", "-1000000000"),
                     ("--dc-range", "-1", "--rdo", "0"), ("--lam", "1e300"), ("--lam", "1e30"), ("--promote", "0"),
                     ("--promote", "1e300"), (*target, "--q", "1e300"), (*target, "--q", "-3"),
                     (*target, "--q-min", "0"), (*target, "--q-max", "1e300"), ("--target", "maxerr:-1")):
            with self.subTest(args):
                self.refused("chunk-encode", *args, "chunk.u8", self.d / "o.volc", why="invalid argument", code=1)
                self.refused("encode", "--shape", "256,128,128", *args, "in.u8", self.d / "o.vcs",
                             why="chunk 0: invalid argument", code=1)
        self.assertEqual(list(self.d.iterdir()), [])
        for args in (("--dc-range", "0"), ("--dc-range", "1000000000"), ("--window", "1000000000"), ("--lam", "0"),
                     ("--lam", "1000000"), ("--promote", "1e-30"), ("--promote", "1e30"), ("--window", "-5")):
            with self.subTest(args):                         # odd, but a stream that decodes
                self.run_vcc("chunk-encode", "--overwrite", *args, "chunk.u8", self.d / "o.volc")
                (self.d / "o.u8").unlink(missing_ok=True)
                self.run_vcc("chunk-decode", self.d / "o.volc", self.d / "o.u8")

    def test_a_flipped_bit_can_go_unnoticed(self):
        """The page's warning: the format has no checksum, so some damaged streams decode, to other voxels, exit 0."""
        good = (self.top / "in.vcs").read_bytes()
        self.run_vcc("decode", "in.vcs", self.d / "good.u8")
        want, silent = (self.d / "good.u8").read_bytes(), 0
        for i in range(40):
            bad = bytearray(good)
            bad[len(good) - 1 - 97 * i] ^= 1 << i % 8
            (self.d / "bad.vcs").write_bytes(bad)
            (self.d / "o.u8").unlink(missing_ok=True)
            r = subprocess.run([str(self.vcc), "decode", "bad.vcs", "o.u8"], cwd=self.d, capture_output=True)
            self.assertIn(r.returncode, (0, 1))
            silent += r.returncode == 0 and (self.d / "o.u8").read_bytes() != want
        self.assertGreater(silent, 0)

    @unittest.skipUnless(sys.platform == "linux", "needs LD_PRELOAD")
    def test_a_file_that_appears_after_the_look_is_not_replaced(self):
        """lstat is made to say that the output is not there, as when another program makes it a moment later. Once
        with hard links and once on a disk that has none."""
        shape, keep = ("--shape", "256,128,128"), self.d / "keep"
        for links in (True, False):
            src, lib = self.d / "blind.c", self.d / f"blind{links}.so"
            src.write_text("#include <errno.h>\n#include <sys/stat.h>\n"
                           "int lstat(const char *p, struct stat *s) { (void)p; (void)s; errno = ENOENT; return -1; }\n"
                           + ("" if links else "int link(const char *a, const char *b) { (void)a; (void)b; "
                                               "errno = EPERM; return -1; }\n"))
            subprocess.run([CC, "-shared", "-fPIC", "-o", str(lib), str(src)], check=True, capture_output=True)
            extra = dict(os.environ, LD_PRELOAD=str(lib))
            keep.write_bytes(b"theirs")
            for args in (("encode", *shape, "in.u8", keep), ("decode", "in.vcs", keep)):
                r = subprocess.run([str(self.vcc), *map(str, args)], cwd=self.top, env=extra, capture_output=True,
                                   text=True)
                self.assertEqual((r.returncode, keep.read_bytes()), (2, b"theirs"), r.stderr)
                self.assertIn("another program made it meanwhile", r.stderr)
            new = self.d / f"new{links}.vcs"
            subprocess.run([str(self.vcc), "encode", *shape, "--q", "3", "in.u8", str(new)], cwd=self.top, env=extra,
                           check=True, capture_output=True)
            self.assertEqual(new.read_bytes(), (self.top / "in.vcs").read_bytes())
            self.assertFalse(list(self.d.glob("*.part")))

    def test_bench_and_empty_volumes(self):
        r = json.loads(self.run_vcc("bench", "--reps", "2", "--json", "in.vcs").stdout)
        self.assertEqual((r["chunks"], r["differ"]), (2, 0))
        self.assertGreater(r["vcc_decode"]["min_s"], 0)
        (self.d / "zero.u8").write_bytes(bytes(N))
        s = json.loads(self.run_vcc("encode", "--shape", "128,128,128", "--json", self.d / "zero.u8",
                                    self.d / "zero.vcs").stdout)
        self.assertEqual((s["zero_chunks"], s["enc_s"], s["psnr"]), (1, None, None))
        self.refused("bench", self.d / "zero.vcs", why="nothing was compared or timed")
        self.run_vcc("decode", self.d / "zero.vcs", self.d / "zero2.u8")
        self.assertEqual((self.d / "zero2.u8").read_bytes(), bytes(N))


class TestRecordedSizes(unittest.TestCase):
    """The sizes on the page, from the recorded rows: far from the goal of 20 % that was set before the run."""
    PAGE = {"PHerc1667": (-1.4, -1.2), "PHerc0009B": (-2.5, 0.6)}

    def bd_rate(self, scan, codec, axis):
        import numpy as np
        from scipy.interpolate import PchipInterpolator
        rows = json.loads(ROWS.read_text())["rows"]
        curves = []
        for name in ("volcomp", codec):
            pts = {}
            for c, crop, q, size, mse, ssim, *_ in rows:
                if c == name and crop.startswith(scan):
                    pts.setdefault(q, []).append((size, mse, ssim))
            self.assertEqual(len(pts), 6)
            size, mse, ssim = np.array([np.mean(v, axis=0) for v in pts.values()]).T
            quality = -10 * np.log10(mse if axis == "psnr" else 1 - ssim)
            order = np.argsort(quality)
            curves.append((quality[order], np.log(size[order])))
        lo, hi = max(q[0] for q, _ in curves), min(q[-1] for q, _ in curves)
        a, b = (PchipInterpolator(q, r).integrate(lo, hi) / (hi - lo) for q, r in curves)
        return 100 * (math.exp(b - a) - 1)

    def test_page_numbers_and_the_missed_goal(self):
        try:
            import scipy  # noqa: F401
        except ImportError:
            self.skipTest("needs numpy and scipy")
        for scan, page in self.PAGE.items():
            got = [self.bd_rate(scan, "volcodec-compat", axis) for axis in ("psnr", "ssim")]
            for g, p in zip(got, page):
                self.assertAlmostEqual(g, p, delta=0.051)
                self.assertGreater(g, -20)


if __name__ == "__main__":
    unittest.main()
