import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import cli, ledger, verify

try:
    import numpy as np
    import tifffile
except ImportError:  # the core kit is standard library only
    np = tifffile = None

try:
    import imagecodecs  # noqa: F401
    HAVE_LZW = True
except ImportError:
    HAVE_LZW = False


def synthetic_map(seed=0, shape=(300, 400)):
    """Background near 64 (label smoothing puts background low), rows of bright strokes."""
    rng = np.random.default_rng(seed)
    image = np.full(shape, 64, dtype=np.uint8)
    image += rng.integers(0, 4, size=shape, dtype=np.uint8)
    for row in range(40, shape[0] - 40, 60):
        for col in range(20, shape[1] - 30, 35):
            image[row:row + 25, col:col + 6] = 190
    return image


@unittest.skipIf(np is None, "numpy and tifffile are needed for kit verify")
class VerifyArraysTest(unittest.TestCase):
    def setUp(self):
        self.reference = synthetic_map()
        rng = np.random.default_rng(1)
        self.candidate = self.reference.copy()
        # Like the PR #1865 report: a few pixels off by one gray level.
        idx = rng.choice(self.reference.size, size=3, replace=False)
        self.candidate.flat[idx] += 1
        # A wrong-method control: the map with its strokes moved, as a reverse read would.
        self.control = np.roll(self.reference, 17, axis=1)

    def test_pass_needs_agreement_and_a_caught_control(self):
        result = verify.verify_arrays(self.reference, self.candidate, self.control)
        self.assertEqual(result["verdict"], verify.PASS)
        self.assertEqual(result["candidate"]["max_abs_diff"], 1.0)
        self.assertGreater(result["control"]["fraction_over_tolerance"], 0.01)

    def test_without_control_the_verdict_says_so(self):
        result = verify.verify_arrays(self.reference, self.candidate)
        self.assertEqual(result["verdict"], verify.PASS_UNCONTROLLED)

    def test_control_that_agrees_invalidates_the_check(self):
        result = verify.verify_arrays(self.reference, self.candidate, self.candidate)
        self.assertEqual(result["verdict"], verify.CONTROL_NOT_CAUGHT)

    def test_a_different_map_fails(self):
        result = verify.verify_arrays(self.reference, self.control, self.control)
        self.assertEqual(result["verdict"], verify.FAIL)

    def test_shape_mismatch_fails(self):
        result = verify.verify_arrays(self.reference, self.reference[:-1])
        self.assertFalse(result["candidate"]["shape_match"])
        self.assertEqual(result["verdict"], verify.FAIL)

    def test_block_statistics_match_whole_array(self):
        old = verify.ROWS_PER_BLOCK
        verify.ROWS_PER_BLOCK = 7
        try:
            blocked = verify.compare(self.reference, self.control)
        finally:
            verify.ROWS_PER_BLOCK = old
        whole = verify.compare(self.reference, self.control)
        for key in ("max_abs_diff", "pixels_over_tolerance"):
            self.assertEqual(blocked[key], whole[key])
        self.assertAlmostEqual(blocked["mean_abs_diff"], whole["mean_abs_diff"], places=9)
        self.assertAlmostEqual(blocked["pearson"], whole["pearson"], places=9)
        expected = np.corrcoef(self.reference.ravel().astype(float), self.control.ravel().astype(float))[0, 1]
        self.assertAlmostEqual(whole["pearson"], expected, places=9)

    def test_constant_maps_have_no_pearson(self):
        flat = np.zeros((10, 10), dtype=np.uint8)
        self.assertIsNone(verify.compare(flat, flat)["pearson"])


@unittest.skipIf(np is None, "numpy and tifffile are needed for kit verify")
class VerifyFilesTest(unittest.TestCase):
    def write(self, path, array):
        kwargs = {"tile": (128, 128), "bigtiff": True}
        if HAVE_LZW:
            kwargs["compression"] = "lzw"  # what villa's write_output_tiff uses
        tifffile.imwrite(path, array, **kwargs)

    def test_cli_on_villa_style_tiffs_and_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            reference = synthetic_map()
            candidate = reference.copy()
            candidate[0, 0] += 1
            self.write(tmp / "cpu.tif", reference)
            self.write(tmp / "mps.tif", candidate)
            self.write(tmp / "cpu_reverse.tif", np.roll(reference, 17, axis=1))
            root = tmp / "experiments"
            ledger.init("mps", "PHerc0826", "q", "r", root=root)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["verify", str(tmp / "cpu.tif"), str(tmp / "mps.tif"),
                                 "--control", str(tmp / "cpu_reverse.tif"), "--json",
                                 "--slug", "mps", "--root", str(root)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["verdict"], verify.PASS)
            record = ledger.load("mps", root)
            self.assertEqual(record["checks"][0]["result"]["verdict"], verify.PASS)
            self.assertEqual(ledger.check("mps", root), [])

    def test_uncontrolled_exit_code_and_unreadable_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.tif"
            self.write(path, synthetic_map())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["verify", str(path), str(path)]), 3)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["verify", str(path), str(Path(tmp) / "missing.tif")]), 2)


class ProvenanceTest(unittest.TestCase):
    def test_record_hashes_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            ckpt = tmp / "step-075000.pth"
            ckpt.write_bytes(b"weights")
            ledger.init("p", "PHerc0826", "q", "r", root=tmp)
            record = ledger.add_provenance("p", "infer ...", [str(ckpt)], root=tmp)
            self.assertEqual(record["provenance"][0]["sha256"][str(ckpt)],
                             hashlib.sha256(b"weights").hexdigest())
            with self.assertRaises(ledger.LedgerError):
                ledger.add_provenance("p", "x", [str(tmp / "nope")], root=tmp)



class InstallHintTest(unittest.TestCase):
    """A missing map dependency names the command actually run and the maps extra (standard library only)."""

    def run_without(self, module, main, argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(sys.modules, {module: None}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, err.getvalue()

    def test_library_use_names_the_extra(self):
        with mock.patch.dict(sys.modules, {"numpy": None}):
            with self.assertRaises(verify.VerifyError) as ctx:
                verify._numpy()
        text = str(ctx.exception)
        self.assertIn("numpy is required.", text)
        self.assertIn(verify.MAPS_INSTALL, text)
        self.assertIn('"scrolls-workbench[maps]"', text)
        self.assertIn("python -m kit COMMAND ...", text)

    def test_numpy_hint_names_the_command_run(self):
        code, err = self.run_without("numpy", cli.main, ["auc", "a.tif", "--labels", "l", "--mask", "m"])
        self.assertEqual(code, 2)
        self.assertIn("numpy is required for python -m kit auc.", err)
        self.assertIn(verify.MAPS_INSTALL, err)
        self.assertIn("--extra models python -m kit auc ...", err)
        self.assertNotIn("kit verify", err)
        self.assertIsNone(verify.RUNNING)                    # set only while the command runs

    def test_zarr_hint_names_the_console_command(self):
        with tempfile.TemporaryDirectory() as d:
            code, err = self.run_without("zarr", cli.workbench_main, ["layers", str(Path(d) / "v.zarr"), d])
        self.assertEqual(code, 2)
        self.assertIn("zarr is required for scrolls-workbench layers.", err)
        self.assertIn("Python 3.11 or newer", err)
        self.assertIn(verify.MAPS_INSTALL, err)
        self.assertIn("python -m kit layers ...", err)
        self.assertIsNone(verify.RUNNING)


@unittest.skipIf(np is None, "numpy and tifffile are needed for kit verify")
class ZeroToOneMapsTest(unittest.TestCase):
    """On a 0 to 1 map a tolerance of 2 gray levels, taken as is, lets any candidate agree."""

    def setUp(self):
        rng = np.random.default_rng(0)
        self.a, self.b = (rng.random((60, 80)).astype(np.float32) for _ in range(2))

    def test_unrelated_maps_fail_and_a_true_match_passes(self):
        r = verify.verify_arrays(self.a, self.b)
        self.assertEqual(r["verdict"], verify.FAIL)
        self.assertTrue(r["scaled_from_0_1"])
        near = np.clip(self.a + 1 / 255, 0, 1)                           # one gray level
        self.assertEqual(verify.verify_arrays(self.a, near, self.b)["verdict"], verify.PASS)

    def test_a_slight_undershoot_or_overshoot_is_still_a_0_to_1_map(self):
        a, b = self.a.copy(), self.b.copy()
        a[0, 0], b[0, 0], b[0, 1] = -0.0005, -0.0004, 1.0005              # as after cubic resampling
        self.assertEqual(verify.verify_arrays(a, b)["verdict"], verify.FAIL)

    def test_stray_pixels_do_not_turn_the_scaling_off(self):
        for v in (1.01, 1.5, np.inf, -0.5, 200.0):
            a, b = self.a.copy(), self.b.copy()
            b[0, 0] = v
            self.assertEqual(verify.verify_arrays(a, b)["verdict"], verify.FAIL, v)
            a[0, 0] = v
            self.assertEqual(verify.verify_arrays(a, b)["verdict"], verify.FAIL, v)
        self.assertEqual(verify.verify_arrays(self.a, self.b * 3 - 1)["verdict"], verify.FAIL)     # raw scores beside 0 to 1

    def test_an_overshoot_or_a_no_data_value_is_still_0_to_1(self):
        for v in (1.05, -1.0):
            a, b = self.a.copy(), self.b.copy()
            a[:2], b[:2] = v, v                                          # 3 % of the pixels
            self.assertEqual(verify.verify_arrays(a, b)["verdict"], verify.FAIL, v)

    def test_gray_level_floats_keep_their_scale_beside_a_dead_control(self):
        gray = self.a * 255
        dead = np.full_like(gray, 0.3)
        r = verify.verify_arrays(gray, gray + 0.5, dead)
        self.assertEqual(r["verdict"], verify.PASS)
        self.assertNotIn("scaled_from_0_1", r)

    def test_a_blank_integer_map_fits_any_scale(self):
        blank = np.zeros(self.a.shape, np.uint8)
        self.assertEqual(verify.verify_arrays(self.a, self.a, blank)["verdict"], verify.PASS)
        self.assertEqual(verify.verify_arrays(blank, blank.astype(np.uint16))["verdict"], verify.PASS_UNCONTROLLED)

    def test_mixed_scales_are_refused(self):
        u8 = np.round(self.a * 255).astype(np.uint8)
        u16 = np.round(self.a * 65535).astype(np.uint16)
        for pair in ((self.a, u8), (u16, self.a), (u8, u16)):
            with self.assertRaisesRegex(verify.VerifyError, "different scales"):
                verify.verify_arrays(*pair)

    def test_gray_level_floats_and_blank_maps_compare_as_before(self):
        u8 = np.round(self.a * 255).astype(np.uint8)
        r = verify.verify_arrays(u8, u8.astype(np.float32))
        self.assertEqual(r["verdict"], verify.PASS_UNCONTROLLED)
        self.assertNotIn("scaled_from_0_1", r)
        self.assertEqual(verify.verify_arrays(u8, np.zeros_like(self.a))["verdict"], verify.FAIL)


if __name__ == "__main__":
    unittest.main()
