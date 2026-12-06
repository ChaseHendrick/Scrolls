"""Tests for kit/volcodec.py: the five pinned streams match the codec source's own pin (an outside value, not one
made here), round trips are exact, bad input and corrupt streams are refused. Skipped without a C compiler."""

import contextlib
import io
import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from kit import volcodec as vc

HAVE_CC = bool(os.environ.get("VOLCODEC_LIB") or shutil.which(os.environ.get("CC", "cc")))


def _smooth_chunk(seed):
    """A chunk with structure and noise, so mode 6 is used."""
    rng = random.Random(seed)
    out = bytearray(vc.VOXELS)
    i = 0
    for z in range(vc.EDGE):
        for y in range(vc.EDGE):
            base = (z * 2 + y) & 127
            for x in range(vc.EDGE):
                out[i] = (base + (x >> 2) + rng.randrange(4)) & 255
                i += 1
    return bytes(out)


@unittest.skipUnless(HAVE_CC, "no C compiler")
class Codec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._old = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = cls._tmp.name
        vc._lib = None

    @classmethod
    def tearDownClass(cls):
        if cls._old is None:
            os.environ.pop("XDG_CACHE_HOME", None)
        else:
            os.environ["XDG_CACHE_HOME"] = cls._old
        vc._lib = None
        cls._tmp.cleanup()

    def test_selftest_matches_the_source_pin(self):
        rec = vc.selftest()
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(rec["fnv1a"], "cda62457224282e0")
        self.assertEqual([r["mode"] for r in rec["chunks"]], [3, 2, 6, 6, 6])
        self.assertEqual(rec["chunks"][0]["bytes"], 13)
        self.assertIn(rec["kernels"], ("avx2", "neon", "c"))

    def test_pin_control_fails_when_a_chunk_changes(self):
        h = 1469598103934665603
        for k in range(5):
            src = bytearray(vc.pin_chunk(k))
            if k == 2:
                src[12345] ^= 1
            h = vc.fnv1a(h, vc.encode(bytes(src)))
        self.assertNotEqual(h, vc.PIN_FNV)

    def test_round_trip_and_mode6(self):
        src = _smooth_chunk(7)
        enc = vc.encode(src)
        self.assertEqual(vc.chunk_mode(enc), 6)
        self.assertLess(len(enc), vc.VOXELS // 2)
        self.assertEqual(vc.decode(enc), src)
        self.assertEqual(vc.encode(src), enc, "the encoder is deterministic")

    def test_refusals(self):
        with self.assertRaises(vc.CodecError):
            vc.encode(b"\x00" * 100)
        enc = vc.encode(_smooth_chunk(3))
        with self.assertRaises(vc.CodecError):
            vc.decode(enc[: len(enc) // 2])
        with self.assertRaises(vc.CodecError):
            vc.decode(b"VCNG" + bytes([2, 4]) + bytes(6))
        self.assertEqual(vc.chunk_mode(b"not a stream at all"), -1)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            chunk = Path(tmp) / "c.u8"
            chunk.write_bytes(_smooth_chunk(1))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(vc.main(["encode", str(chunk), str(Path(tmp) / "c.vcng")]), 0)
                self.assertEqual(vc.main(["decode", str(Path(tmp) / "c.vcng"), str(Path(tmp) / "d.u8")]), 0)
            self.assertEqual((Path(tmp) / "d.u8").read_bytes(), chunk.read_bytes())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(vc.main(["bench", str(chunk), "--json"]), 0)
            rec = json.loads(out.getvalue())
            self.assertTrue(all(r["exact"] for r in rec["codecs"]))
            self.assertEqual([r["codec"] for r in rec["codecs"]], ["volcodec_ng", "zlib-9", "lzma-6"])
            bad = Path(tmp) / "short.u8"
            bad.write_bytes(b"x" * 10)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(vc.main(["encode", str(bad), str(Path(tmp) / "x")]), 2)
            self.assertIn("2097152 bytes", err.getvalue())


class NoCompiler(unittest.TestCase):
    def test_no_compiler_is_a_clear_error(self):
        old = {k: os.environ.get(k) for k in ("CC", "VOLCODEC_LIB", "XDG_CACHE_HOME")}
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.environ["CC"] = "no-such-compiler-xyz"
                os.environ.pop("VOLCODEC_LIB", None)
                os.environ["XDG_CACHE_HOME"] = tmp
                with self.assertRaises(vc.CodecError) as cm:
                    vc.library_path()
                self.assertIn("no C compiler", str(cm.exception))
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
