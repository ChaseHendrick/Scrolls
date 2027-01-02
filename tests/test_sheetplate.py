"""kit.sheetplate on a small made-up stack of flat sheets (its own --example)."""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import sheetplate as sp


def have(*names):
    return all(importlib.util.find_spec(n) for n in names)


CORE = have("numpy", "scipy")
FILES = CORE and have("tifffile")
DRAW = FILES and have("matplotlib")
if CORE:
    import numpy as np


def run(*args):
    """Exit code, standard output and standard error of the command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = sp.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


@unittest.skipUnless(CORE, "needs numpy and scipy")
class Lean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vol, (cls.stays, cls.jumps) = sp.example()

    def test_the_cut_shows_the_jump_and_the_other_surface_stays_on_its_band(self):
        """The main claim: the cut goes through the jump, and there the line goes from one bright band to the next."""
        stay, jump = sp.analyse(self.vol, [self.stays, self.jumps])
        self.assertLess(stay["lean_deg"], 5)
        self.assertGreater(jump["lean_deg"], 20)
        self.assertTrue(48 < jump["p"][0] < 72, jump["p"])
        for row, bands in ((stay, {38}), (jump, {38, 52})):
            e1, e2 = row["axes"][0]
            uv = sp.cut_lines(row["Q"], row["k"], row["p"], e1, e2).reshape(-1, 2)
            at = row["p"] + uv[:, :1] * e1 + uv[:, 1:] * e2                       # the line of the cut in the block
            on = sp._sample(self.vol.astype(float), at, (0, 0, 0)) > 140          # where it lies on a bright band
            self.assertEqual({int(z) for z in 14 * np.rint((at[on, 2] - 10) / 14) + 10}, bands)
            self.assertEqual(bool((~on).any()), len(bands) > 1)                   # a jump crosses the dark between

    def test_a_hole_in_the_sheet_does_not_look_like_a_jump(self):
        vol = self.vol.copy()
        vol[32:45, 40:60, 50:70] = 40
        self.assertLess(sp.analyse(vol, [self.stays])[0]["lean_deg"], 15)

    def test_cut_line_follows_the_surface(self):
        Q, k = sp.resample(*self.jumps[1:], 2.0)
        seg = sp.cut_lines(Q, k, np.array([60.0, 50.0, 45.0]), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
        a = seg.reshape(-1, 2)
        for x, want in ((-40, -7), (40, 7)):
            self.assertAlmostEqual(a[np.argmin(abs(a[:, 0] - x)), 1], want, delta=0.3)

    def test_a_cut_that_misses_the_surface_has_no_line(self):
        Q, k = sp.resample(*self.stays[1:], 2.0)
        seg = sp.cut_lines(Q, k, np.array([60.0, 500.0, 38.0]), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
        self.assertEqual(len(seg), 0)

    def test_origin_moves_the_block(self):
        name, P, ok = self.jumps
        o = (1000, 2000, 3000)
        here, there = sp.analyse(self.vol, [self.jumps])[0], sp.analyse(self.vol, [(name, P + np.array(o[::-1]), ok)], o)[0]
        self.assertAlmostEqual(here["lean_deg"], there["lean_deg"], places=5)
        with self.assertRaises(sp.PlateError):
            sp.analyse(self.vol, [(name, P + 5000.0, ok)])

    def test_uint16_gives_the_same_as_uint8(self):
        a, b = (sp.analyse(v, [self.jumps])[0] for v in (self.vol, self.vol.astype(np.uint16) * 200))
        self.assertAlmostEqual(a["lean_deg"], b["lean_deg"], places=3)
        self.assertEqual(a["at"], b["at"])

    def test_a_block_of_one_value_has_no_lean(self):
        with self.assertRaisesRegex(sp.PlateError, "stays: no point at which the lean"):
            sp.analyse(np.zeros_like(self.vol), [self.stays])

    def test_a_surface_too_large_to_lay_flat_is_refused_before_any_work(self):
        r, c = np.mgrid[0:60, 0:60].astype(float)
        P = np.stack([c * 100, r * 100, 0 * r], -1)
        with mock.patch.object(sp, "sheet_normals", side_effect=AssertionError("worked")):
            with self.assertRaisesRegex(sp.PlateError, "too large"):
                sp.analyse(self.vol, [("wide", P, np.ones(r.shape, bool))])

    def test_trim_keeps_only_what_lies_in_the_block(self):
        r, c = np.mgrid[0:10, 0:20].astype(float)
        P = np.stack([c * 10, r * 10, np.full_like(r, 30.0)], -1)
        ok = np.ones(r.shape, bool)
        ok[4, 7] = False
        P[4, 7] = np.nan
        Q, k = sp.trim(P, ok, (0, 20, 50), (40, 41, 51))
        self.assertEqual(Q.shape, (5, 6, 3))
        self.assertEqual((int(k.sum()), bool(k[2, 2])), (29, False))
        self.assertEqual((Q[0, 0].tolist(), Q[-1, -1].tolist()), ([50, 20, 30], [100, 60, 30]))
        with self.assertRaises(sp.PlateError):
            sp.trim(P, ok, (100, 0, 0), (40, 40, 40))

    def test_trim_leaves_a_surface_inside_the_block_as_it_is(self):
        _, P, ok = self.stays
        P, ok = P.copy(), ok.copy()
        ok[:2] = False                      # empty rows at the rim stay too
        P[~ok] = -1
        Q, k = sp.trim(P, ok, (0, 0, 0), self.vol.shape)
        self.assertTrue(np.array_equal(P, Q) and np.array_equal(ok, k))


@unittest.skipUnless(FILES, "needs numpy, scipy and tifffile")
class Command(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name) / "toy"
        code, out, _ = run("--example", self.t)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["volume"], str(self.t / "VOL.npy"))
        self.surf = ["--surface", f"stays={self.t / 'stays'}", "--surface", f"jumps={self.t / 'jumps'}"]
        self.out = self.t / "plate.png"

    def put(self, name, a):
        import tifffile
        tifffile.imwrite(self.t / "stays" / f"{name}.tif", a)

    def bad(self, text, *args):
        code, out, err = run(*args)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(text, err)
        self.assertEqual(len(err.splitlines()), 1)
        self.assertFalse(self.out.exists())

    def test_example_keeps_what_is_there(self):
        before = (self.t / "VOL.npy").read_bytes()
        self.bad("is not empty", "--example", self.t)
        self.assertEqual((self.t / "VOL.npy").read_bytes(), before)

    def test_holes_and_a_mask_finer_than_the_grid(self):
        P, ok = sp.read_surface(self.t / "stays")
        self.assertTrue(ok.all())
        x = P[..., 0].astype(np.float32)
        x[5, 6] = -1
        self.put("x", x)
        m = np.full((ok.shape[0] * 4, ok.shape[1] * 4), 255, np.uint8)
        m[:12] = 0                                                                  # the first three rows of the grid
        self.put("mask", m)
        want = np.ones(ok.shape, bool)
        want[:3] = want[5, 6] = False
        self.assertTrue(np.array_equal(sp.read_surface(self.t / "stays")[1], want))
        self.put("mask", m[:-1])
        with self.assertRaisesRegex(sp.PlateError, "does not fit"):
            sp.read_surface(self.t / "stays")

    def test_bad_input_is_one_line(self):
        vol, call = self.t / "VOL.npy", ["--out", self.out]
        self.bad("check --origin", vol, *self.surf, *call, "--origin", 500, 0, 0)
        self.bad("1 to 5 surfaces", vol, *self.surf * 3, *call)
        self.bad("write NAME=FOLDER", vol, "--surface", self.t / "stays", *call)
        np.save(self.t / "flat.npy", np.zeros((4, 4)))
        self.bad("not one block", self.t / "flat.npy", *self.surf, *call)
        self.put("x", np.zeros((3, 3), np.float32))
        self.bad("one size", vol, *self.surf, *call)
        (self.t / "stays" / "x.tif").write_bytes(b"no picture")
        self.bad("stays", vol, *self.surf, *call)
        (self.t / "stays" / "x.tif").unlink()
        self.bad("no x.tif", vol, *self.surf, *call)

    def test_a_float_block_with_nan_or_infinity_is_refused(self):
        for value in (np.nan, np.inf):
            vol = np.load(self.t / "VOL.npy").astype(np.float32)
            vol[0, 0, 0] = value
            np.save(self.t / "float.npy", vol)
            self.bad("NaN or infinity", self.t / "float.npy", *self.surf, "--out", self.out)

    def test_wrong_calls(self):
        for args in ([], [self.t / "VOL.npy"], ["--example", self.t, "--out", self.out]):
            with self.assertRaises(SystemExit) as e:
                run(*args)
            self.assertEqual(e.exception.code, 2)

    def test_a_missing_package_is_named(self):
        for name in ("tifffile", "matplotlib"):
            with mock.patch.dict(sys.modules, {name: None}):
                self.bad(f"needs {name}: python -m pip install", self.t / "VOL.npy", *self.surf, "--out", self.out)

    @unittest.skipUnless(DRAW, "needs matplotlib")
    def test_command_writes_a_picture(self):
        code, out, err = run(self.t / "VOL.npy", *self.surf, "--out", self.out, "--um", 8.64, "--title", "toy")
        self.assertEqual((code, err), (0, ""))
        self.assertGreater(self.out.stat().st_size, 10000)
        stay, jump = json.loads(out)["surfaces"]
        self.assertLess(stay["lean_deg"], 5)
        self.assertGreater(jump["lean_deg"], 20)


class Help(unittest.TestCase):
    def test_help_needs_no_package(self):
        code = "import sys; sys.modules['numpy'] = None; from kit import sheetplate; sheetplate.main(['--help'])"
        r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
