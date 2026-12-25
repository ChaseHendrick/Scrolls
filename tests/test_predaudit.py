"""kit/predaudit.py: the audit of a surface prediction on made-up sheets, where the answer is known."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

from kit import predaudit

SMALL = dict(predaudit.RULE, margin=20, pitch_range=[6, 30], valid_min=4, blocks=6)


def sheets(shape=(112, 112, 112), pitch=16, thick=6, normal=(0.05, 0.25, 1.0), phase=0.0, noise=12, seed=0):
    """Planar sheets along `normal`: CT bright on papyrus, a face band on each sheet's far face, a band in the gaps."""
    rng = np.random.default_rng(seed)
    n = np.asarray(normal, dtype=float)
    n /= np.linalg.norm(n)
    z, y, x = np.meshgrid(*(np.arange(s, dtype=float) for s in shape), indexing="ij")
    u = np.mod(z * n[0] + y * n[1] + x * n[2] + phase, pitch)
    paper = u < thick
    ct = np.clip(60 + 120 * paper + rng.normal(0, noise, shape), 1, 255).astype(np.uint8)
    face = ((u >= thick - 2) & (u < thick)).astype(np.uint8) * 255
    mid = thick + (pitch - thick) / 2.0
    gap = (np.abs(u - mid) < 1.0).astype(np.uint8) * 255
    return ct, face, gap


@unittest.skipIf(np is None, "numpy missing")
class PartsTest(unittest.TestCase):
    def test_moved_shifts_content_and_zero_fills(self):
        a = np.zeros((5, 5, 5), bool)
        a[2, 2, 2] = True
        b = predaudit.moved(a, [1, 0, -2])
        self.assertTrue(b[3, 2, 0])
        self.assertEqual(int(b.sum()), 1)
        self.assertFalse(predaudit.moved(a, [9, 0, 0]).any())

    def test_normal_and_pitch_of_tilted_sheets(self):
        ct, _, _ = sheets(pitch=14)
        n, coh, _ = predaudit.block_normal(ct, margin=20)
        want = np.array([0.05, 0.25, 1.0]) / np.linalg.norm([0.05, 0.25, 1.0])
        self.assertGreater(abs(float(np.dot(n, want))), 0.98)
        self.assertGreater(coh, 0.5)
        pitch, curve = predaudit.sheet_pitch(ct, n, kmax=30)
        self.assertIsNotNone(pitch, curve)
        self.assertLess(abs(pitch - 14), 1.6)

    def test_noise_has_no_pitch_or_coherence(self):
        rng = np.random.default_rng(3)
        ct = rng.integers(1, 255, (96, 96, 96)).astype(np.uint8)
        n, coh, _ = predaudit.block_normal(ct, margin=20)
        self.assertLess(coh, predaudit.RULE["coherence_min"])
        pitch, _ = predaudit.sheet_pitch(ct, n, kmax=30)
        self.assertIsNone(pitch)

    def test_continuity_sheets_against_crumbs(self):
        _, face, _ = sheets()
        good = predaudit.continuity(face >= 128)
        self.assertGreater(good["large_share"], 0.9)
        self.assertGreaterEqual(good["large"], 5)
        rng = np.random.default_rng(1)
        crumbs = rng.random(face.shape) < 0.03
        bad = predaudit.continuity(crumbs)
        self.assertLess(bad["large_share"], 0.05)
        self.assertLess(bad["span_share"], 0.05)


@unittest.skipIf(np is None, "numpy missing")
class BlockTest(unittest.TestCase):
    def test_face_band_passes_contrast_seating_continuity(self):
        ct, face, _ = sheets()
        rec, _ = predaudit.audit_block(ct, face, SMALL)
        self.assertFalse(rec["void"])
        self.assertGreater(rec["contrast"]["auc"], 0.55)
        self.assertTrue(rec["seat"]["pass"], rec["seat"])
        self.assertTrue(rec["continuity"]["pass"])
        self.assertEqual(rec["garbage"]["verdict"], 0)

    def test_gap_band_fails_contrast_and_seating(self):
        ct, _, gap = sheets()
        rec, _ = predaudit.audit_block(ct, gap, SMALL)
        self.assertLess(rec["contrast"]["auc"], 0.55)
        self.assertFalse(rec["seat"]["pass"], rec["seat"])

    def test_empty_prediction_is_void_and_counts_as_a_coverage_miss(self):
        ct, face, _ = sheets()
        rec, _ = predaudit.audit_block(ct, np.zeros_like(face), SMALL)
        self.assertTrue(rec["void"])
        self.assertTrue(rec["sheets_in_ct"])

    def test_solid_prediction_is_void(self):
        ct, face, _ = sheets()
        rec, _ = predaudit.audit_block(ct, np.full_like(face, 255), SMALL)
        self.assertTrue(rec["void"])

    def test_a_block_with_no_scan_in_it_is_void(self):
        ct, face, _ = sheets()
        rec, _ = predaudit.audit_block(np.zeros_like(ct), face, SMALL)
        self.assertTrue(rec["void"])
        self.assertFalse(rec["sheets_in_ct"])

    def test_the_scan_given_as_its_own_prediction_is_refused(self):
        ct, _, _ = sheets(shape=(80, 80, 80))
        with self.assertRaises(predaudit.AuditError) as cm:
            predaudit.audit_block(ct, ct.copy(), SMALL)
        self.assertIn("the scan's own values", str(cm.exception))

    def test_refuses_other_dtypes_and_shapes(self):
        ct, face, _ = sheets(shape=(80, 80, 80))
        with self.assertRaises(predaudit.AuditError):
            predaudit.audit_block(ct.astype(np.uint16), face, SMALL)
        with self.assertRaises(predaudit.AuditError):
            predaudit.audit_block(ct, face[:-1], SMALL)


@unittest.skipIf(np is None, "numpy missing")
class JudgeTest(unittest.TestCase):
    def _run(self, kind, n=6, empty=(), solid=()):
        blocks, cts, masks = [], [], []
        for i in range(n):
            ct, face, gap = sheets(pitch=14 + i % 3, phase=3.7 * i, seed=i)
            pred = {"face": face, "gap": gap}[kind] if i not in empty else np.zeros_like(face)
            if i in solid:
                pred = np.full_like(face, 255)
            rec, mask = predaudit.audit_block(ct, pred, SMALL)
            blocks.append(rec)
            cts.append(ct)
            masks.append(mask)
        predaudit.swap_control(blocks, cts, masks, SMALL)
        return blocks, predaudit.judge(blocks, SMALL)

    def test_face_bands_pass_and_the_swap_control_scores_lower(self):
        blocks, v = self._run("face")
        self.assertEqual(v["overall"], "PASS", v)
        for b in blocks:
            self.assertLess(b["contrast"]["swap"]["auc"], b["contrast"]["auc"] - 0.05)

    def test_gap_bands_fail(self):
        _, v = self._run("gap")
        self.assertEqual(v["overall"], "FAIL")
        by = {c["check"]: c["verdict"] for c in v["checks"]}
        self.assertEqual(by["C1 contrast"], "FAIL")
        self.assertEqual(by["C2 seating"], "FAIL")

    def test_missing_coverage_fails_c5_and_too_few_valid_blocks_void(self):
        _, v = self._run("face", n=6, empty=(0, 1, 2))
        by = {c["check"]: c for c in v["checks"]}
        self.assertEqual(by["C5 coverage"]["verdict"], "FAIL")
        self.assertEqual(by["C1 contrast"]["verdict"], "VOID")
        self.assertEqual(v["overall"], "FAIL")


    def test_no_blocks_is_void_even_under_a_rule_that_asks_for_none(self):
        for blocks in ([], self._run("face", n=3, empty=(0, 1, 2))[0]):
            for rule in (SMALL, dict(SMALL, valid_min=0)):
                v = predaudit.judge(blocks, rule)
                self.assertNotEqual(v["overall"], "PASS")
                self.assertEqual(v["checks"][0]["verdict"], "VOID")

    def test_one_block_has_no_swap_control_and_does_not_pass(self):
        blocks, v = self._run("face", n=1)
        self.assertIsNone(blocks[0]["contrast"]["swap"])
        self.assertFalse(blocks[0]["contrast"]["pass"])
        self.assertNotEqual(predaudit.judge(blocks, dict(SMALL, valid_min=1))["overall"], "PASS")

    def test_filled_blocks_count_as_garbage(self):
        _, v = self._run("face", n=6, solid=(4, 5))
        by = {c["check"]: c for c in v["checks"]}
        self.assertEqual(by["C1 contrast"]["verdict"], "PASS")
        self.assertEqual((by["C4 garbage"]["verdict"], by["C4 garbage"]["filled"]), ("FAIL", 2))
        self.assertEqual(v["overall"], "FAIL")


@unittest.skipIf(np is None, "numpy missing")
class DephasedSwapTest(unittest.TestCase):
    """On identical periodic sheets the unmoved swap lands in phase on some blocks."""

    def _blocks(self, kind, n=6):
        # one pitch for every block and phases a whole number of pitches apart: every unmoved swap is in phase
        blocks, cts, masks = [], [], []
        for i in range(n):
            ct, face, gap = sheets(pitch=16, phase=16.0 * i, seed=i)
            rec, mask = predaudit.audit_block(ct, {"face": face, "gap": gap}[kind], SMALL)
            blocks.append(rec)
            cts.append(ct)
            masks.append(mask)
        return blocks, cts, masks

    def test_in_phase_swaps_fail_unmoved_and_pass_when_moved(self):
        b1, cts, masks = self._blocks("face")
        predaudit.swap_control(b1, cts, masks, dict(SMALL, swap_mode="next"))
        v1 = {c["check"]: c["verdict"] for c in predaudit.judge(b1, SMALL)["checks"]}
        self.assertEqual(v1["C1 contrast"], "FAIL")
        for b in b1:
            self.assertLess(b["contrast"]["swap"]["margin"], 0.05)
        b2, cts, masks = self._blocks("face")
        predaudit.swap_control(b2, cts, masks, SMALL, seed=3)
        v2 = {c["check"]: c["verdict"] for c in predaudit.judge(b2, SMALL)["checks"]}
        self.assertEqual(v2["C1 contrast"], "PASS")
        for b in b2:
            sw = b["contrast"]["swap"]
            self.assertTrue(sw["dephased"])
            self.assertEqual(len(sw["phase_aucs"]), SMALL["swap_phases"])
            self.assertGreater(sw["auc_unmoved"], b["contrast"]["auc"] - 0.05)   # the in-phase swap is still reported
            self.assertLess(sw["auc"], b["contrast"]["auc"] - 0.05)

    def test_gap_bands_still_fail_with_the_dephased_swap(self):
        blocks, cts, masks = self._blocks("gap")
        predaudit.swap_control(blocks, cts, masks, SMALL, seed=3)
        by = {c["check"]: c["verdict"] for c in predaudit.judge(blocks, SMALL)["checks"]}
        self.assertEqual(by["C1 contrast"], "FAIL")
        self.assertEqual(by["C2 seating"], "FAIL")

    def test_next_mode_reproduces_the_unmoved_swap(self):
        b1, cts, masks = self._blocks("face")
        predaudit.swap_control(b1, cts, masks, dict(SMALL, swap_mode="next"))
        b2, cts, masks = self._blocks("face")
        predaudit.swap_control(b2, cts, masks, SMALL, seed=3)
        for x, y in zip(b1, b2):
            self.assertEqual(x["contrast"]["swap"]["auc"], y["contrast"]["swap"]["auc_unmoved"])

    def test_phase_vectors_stay_under_half_a_pitch_and_are_seeded(self):
        import random
        a = predaudit.swap_phase_vectors([0.0, 0.0, 1.0], 20.0, 4, random.Random("s"))
        b = predaudit.swap_phase_vectors([0.0, 0.0, 1.0], 20.0, 4, random.Random("s"))
        self.assertEqual(a, b)
        xs = sorted(v[2] for v in a)
        self.assertTrue(all(-10 <= x < 10 for x in xs))
        self.assertEqual(len(set(xs)), 4)
        gaps = [((xs[(k + 1) % 4] - xs[k]) % 20) for k in range(4)]
        self.assertTrue(all(4 <= g <= 6 for g in gaps), gaps)

    def test_no_pitch_keeps_the_unmoved_swap_and_bad_mode_refuses(self):
        blocks, cts, masks = self._blocks("face", n=3)
        blocks[0]["pitch"] = None
        predaudit.swap_control(blocks, cts, masks, SMALL)
        sw = blocks[0]["contrast"]["swap"]
        self.assertFalse(sw["dephased"])
        self.assertEqual(sw["auc"], sw["auc_unmoved"])
        with self.assertRaises(predaudit.AuditError):
            predaudit.swap_control(blocks, cts, masks, dict(SMALL, swap_mode="other"))


def write_zarr(root, arr, missing=False):
    """A two-level zarr v2 pyramid; with `missing`, the headers and no chunks."""
    root.mkdir(parents=True)
    (root / ".zattrs").write_text(json.dumps({"multiscales": [{"datasets": [{"path": "0"}, {"path": "1"}]}]}))
    for lv, a in (("0", arr), ("1", arr[::2, ::2, ::2])):
        d = root / lv
        d.mkdir()
        (d / ".zarray").write_text(json.dumps({"shape": list(a.shape), "chunks": [64, 64, 64], "dtype": a.dtype.str,
                                                "fill_value": 0, "order": "C", "filters": None, "compressor": None,
                                                "zarr_format": 2, "dimension_separator": "/"}))
        if missing:
            continue
        for cz, cy, cx in np.ndindex(*(-(-s // 64) for s in a.shape)):
            blk = np.zeros((64, 64, 64), a.dtype)
            part = a[cz * 64:(cz + 1) * 64, cy * 64:(cy + 1) * 64, cx * 64:(cx + 1) * 64]
            blk[:part.shape[0], :part.shape[1], :part.shape[2]] = part
            (d / str(cz) / str(cy)).mkdir(parents=True, exist_ok=True)
            (d / str(cz) / str(cy) / str(cx)).write_bytes(blk.tobytes())


@unittest.skipIf(np is None, "numpy missing")
class RunTest(unittest.TestCase):
    RULE = dict(SMALL, block=96, align=32, valid_min=3)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.ct, self.face, self.gap = sheets(shape=(192, 192, 192), seed=5)
        write_zarr(self.d / "scan.zarr", self.ct)
        write_zarr(self.d / "pred.zarr", self.face)

    def run_audit(self, pred="pred.zarr", scan="scan.zarr", rule=None, **kw):
        kw = dict(dict(n=4, seed=7, workers=2), **kw)
        return predaudit.run(self.d / scan, self.d / pred, rule=dict(self.RULE, **(rule or {})), **kw)

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = predaudit.main(["run", *map(str, argv)])
        return code, out.getvalue(), err.getvalue()

    def test_run_draws_from_the_scan_only(self):
        rec = self.run_audit()
        self.assertEqual(len(rec["blocks"]), 4)
        self.assertEqual(rec["verdict"]["overall"], "PASS", rec["verdict"])
        write_zarr(self.d / "gap.zarr", self.gap)
        again = self.run_audit("gap.zarr")
        self.assertEqual(again["verdict"]["overall"], "FAIL")
        self.assertEqual([b["corner_zyx"] for b in rec["blocks"]], [b["corner_zyx"] for b in again["blocks"]])

    def test_missing_or_empty_predictions_never_pass(self):
        write_zarr(self.d / "nochunks.zarr", self.face, missing=True)
        rec = self.run_audit("nochunks.zarr")
        self.assertEqual(rec["verdict"]["overall"], "FAIL")           # sheets in the CT, nothing predicted
        self.assertGreater(rec["reads"]["prediction_missing"], 0)
        write_zarr(self.d / "noscan.zarr", self.ct, missing=True)
        rec = self.run_audit(scan="noscan.zarr", max_tries=5)
        self.assertEqual((rec["blocks"], rec["verdict"]["overall"]), ([], "VOID"))

    def test_refusals(self):
        write_zarr(self.d / "small.zarr", self.face[:128])
        write_zarr(self.d / "u16.zarr", self.face.astype("<u2") * 257)
        for text, kw in (("same location", {"pred": "scan.zarr"}), ("the prediction's is", {"pred": "small.zarr"}),
                         ("uint8 predictions", {"pred": "u16.zarr"}), ("not a directory", {"pred": "none.zarr"}),
                         ("the level", {"level": -1}), ("not in both pyramids", {"level": 2}),
                         ("number of blocks", {"n": 0}), ("threshold", {"threshold": 0}),
                         ("threshold", {"threshold": 256}), ("smaller than a block", {"rule": {"block": 224}}),
                         ("too small", {"rule": {"pitch_range": [6, 64]}})):
            with self.assertRaises(ValueError, msg=text) as cm:
                self.run_audit(**kw)
            self.assertIn(text, str(cm.exception))

    def test_command_line_exit_codes_and_output_file(self):
        base = [self.d / "scan.zarr", self.d / "pred.zarr", "--block", 128, "--pitch-max", 30, "--n", 2]
        out = self.d / "audit.json"
        code, text, err = self.cli(*base, "--out", out)
        self.assertEqual(code, 3, err)                                 # two blocks are too few to judge
        self.assertEqual(json.loads(text)["overall"], "VOID")
        self.assertEqual(json.loads(out.read_text())["verdict"], json.loads(text))
        out.write_text("mine")
        code, _, err = self.cli(*base, "--out", out)
        self.assertEqual((code, out.read_text()), (2, "mine"))
        self.assertIn("exists", err)
        code, _, err = self.cli(*base, "--out", self.d / "pred.zarr" / "0" / ".zarray", "--overwrite")
        self.assertEqual(code, 2)
        self.assertIn("may not replace a file of the input", err)
        self.assertEqual(self.cli(*base, "--out", out, "--overwrite")[0], 3)
        code, _, err = self.cli(self.d / "scan.zarr", self.d / "none.zarr")
        self.assertEqual(code, 2)

    def test_command_line_pass_and_fail(self):
        from unittest import mock
        base = [self.d / "scan.zarr", self.d / "pred.zarr", "--block", 96, "--pitch-max", 30, "--n", 4, "--seed", 7]
        with mock.patch.dict(predaudit.RULE, self.RULE):
            self.assertEqual(self.cli(*base)[0], 0)
            write_zarr(self.d / "gap.zarr", self.gap)
            base[1] = self.d / "gap.zarr"
            self.assertEqual(self.cli(*base)[0], 1)


if __name__ == "__main__":
    unittest.main()
