import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)                       # sibling test helpers import by module name
sys.path.insert(0, os.path.dirname(_HERE))      # this folder's kit comes first

from kit import onsheetv2 as v2


def rec(seated, plus, minus, inside=1.0, spacing=33.3):
    return {"winding": 1, "inside_share": inside, "seated": seated, "displaced_plus": plus,
            "displaced_minus": minus, "spacing_l0": spacing}


class MarginRuleTest(unittest.TestCase):
    def test_high_controls_with_a_wide_margin_pass(self):
        # invented numbers: controls over version 1's cap of 0.40, and a margin of 0.25
        self.assertEqual(v2.onsheet.verdict(rec(0.875, 0.625, 0.5625))[0], "FAIL")
        self.assertEqual(v2.verdict(rec(0.875, 0.625, 0.5625))[0], "PASS")

    def test_margin_can_fail(self):
        self.assertEqual(v2.verdict(rec(0.90, 0.75, 0.30))[0], "FAIL")    # a solid block, not sheets
        self.assertEqual(v2.verdict(rec(0.66, 0.10, 0.10))[0], "FAIL")    # under the seated bar

    def test_void(self):
        self.assertEqual(v2.verdict(rec(0.9, 0.1, 0.1, inside=0.2))[0], "VOID")
        self.assertEqual(v2.verdict(rec(0.9, 0.1, 0.1, spacing=None))[0], "VOID")

    def test_rejudge_keeps_v1_beside(self):
        old = {"windings": [dict(rec(0.875, 0.625, 0.5625), verdict="FAIL", why="controls"),
                            dict(rec(0.95, 0.10, 0.12), verdict="PASS", why="ok"),
                            {"winding": 3, "inside_share": 0.0, "seated": None, "displaced_plus": None,
                             "displaced_minus": None, "spacing_l0": 33.3, "verdict": "VOID", "why": "none inside"}]}
        out = v2.rejudge(old)
        self.assertEqual([r["verdict"] for r in out["windings"]], ["PASS", "PASS", "VOID"])
        self.assertEqual(out["counts_v1"]["PASS"], 1)
        self.assertEqual(out["counts"]["PASS"], 2)
        self.assertEqual(out["rule"]["version"], 2)

    def test_a_share_that_is_not_a_number_never_passes(self):
        nan = float("nan")
        self.assertEqual(v2.verdict(rec(0.9, 0.1, nan))[0], "VOID")
        self.assertEqual(v2.verdict(rec(nan, 0.1, 0.1))[0], "VOID")

    def test_rejudge_refuses_numbers_no_measurement_gives(self):
        good = dict(rec(0.875, 0.625, 0.5625), verdict="FAIL", why="x")
        v2.rejudge({"windings": [good]})
        for change in ({"seated": 1.5}, {"displaced_plus": -0.5}, {"displaced_minus": float("nan")},
                       {"inside_share": 2}, {"seated": "1"}, {"seated": True}, {"spacing_l0": float("inf")},
                       {"spacing_l0": float("nan")}, {"spacing_l0": 0}):
            with self.assertRaises(v2.onsheet.OnSheetError, msg=str(change)):
                v2.rejudge({"windings": [dict(good, **change)]})

    def test_rejudge_keeps_the_sample_and_refuses_a_version_2_record(self):
        old = {"rule": {"version": 1, "per_winding": 50, "seed": 7},
               "windings": [dict(rec(0.875, 0.625, 0.5625), verdict="FAIL", why="x")]}
        out = v2.rejudge(old)
        self.assertEqual((out["rule"]["version"], out["rule"]["per_winding"], out["rule"]["seed"]), (2, 50, 7))
        with self.assertRaisesRegex(v2.onsheet.OnSheetError, "already judged"):
            v2.rejudge(out)                     # its verdicts are not version 1 verdicts

    def test_cli_bad_record_exits_2(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "r.json"
            for text in ("[]", "{}", "not json", '{"windings": [3]}'):
                p.write_text(text)
                with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                    self.assertEqual(v2.main(["rejudge", str(p)]), 2, text)

    def test_rejudge_may_not_overwrite_its_record(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "r.json"
            p.write_text(json.dumps({"windings": [dict(rec(0.875, 0.625, 0.5625), verdict="FAIL", why="x")]}))
            (Path(t) / "soft").symlink_to(p)
            os.link(p, Path(t) / "hard")
            before = p.read_bytes()
            for name in ("r.json", "soft", "hard"):
                err = io.StringIO()
                with redirect_stderr(err), redirect_stdout(io.StringIO()), \
                        mock.patch.object(v2, "rejudge", side_effect=AssertionError("no work may be done")):
                    self.assertEqual(v2.main(["rejudge", str(p), "--out", str(Path(t) / name)]), 2, name)
                self.assertIn("may not replace a file of the input", err.getvalue())
            self.assertEqual(p.read_bytes(), before)

    def test_cli_rejudge(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "r.json"
            p.write_text(json.dumps({"windings": [dict(rec(0.875, 0.625, 0.5625), verdict="FAIL", why="x")]}))
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = v2.main(["rejudge", str(p), "--out", str(Path(t) / "o.json")])
            self.assertEqual(code, 0)
            self.assertIn("1 PASS", buf.getvalue())
            self.assertTrue((Path(t) / "o.json").exists())


import test_onsheet as _t1  # noqa: E402
from test_onsheet import make_mesh, make_volume  # noqa: E402

np = _t1.np        # None without numpy and tifffile


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class MeasuredTest(unittest.TestCase):
    def test_check_may_not_overwrite_its_input(self):
        with tempfile.TemporaryDirectory() as t:
            vol, mesh = make_volume(Path(t) / "pred.zarr"), make_mesh(Path(t) / "fit.tifxyz")
            (Path(t) / "soft").symlink_to(mesh / "x.tif")
            os.link(vol / "0" / ".zarray", Path(t) / "hard")
            for out in (mesh / "meta.json", vol / "0" / ".zarray", Path(t) / "soft", Path(t) / "hard"):
                err = io.StringIO()
                with redirect_stderr(err), mock.patch.object(v2, "check", side_effect=AssertionError("no work")):
                    self.assertEqual(v2.main(["check", str(mesh), "--volume", str(vol), "--out", str(out)]), 2, out)
                self.assertIn("may not replace a file of the input", err.getvalue())

    def test_same_measurement_as_v1(self):
        from kit import onsheet
        with tempfile.TemporaryDirectory() as t:
            vol = make_volume(Path(t) / "pred.zarr")
            mesh = make_mesh(Path(t) / "fit.tifxyz")
            a = onsheet.check(mesh, str(vol), level=0, per_winding=100)
            b = v2.check(mesh, str(vol), level=0, per_winding=100)
            for r1, r2 in zip(a["windings"], b["windings"]):
                self.assertEqual(r1["seated"], r2["seated"])
                self.assertEqual(r1["verdict"], r2["verdict_v1"])
            by = {r["winding"]: r for r in b["windings"]}
            self.assertEqual(by[10]["verdict"], "PASS")
            self.assertEqual(by[11]["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
