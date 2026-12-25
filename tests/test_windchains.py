import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from kit import windchains


def doc(cols):
    return {"vc_pointcollections_json_version": "1",
            "collections": {cid: {"name": cid, "points": {str(i + 1): {"p": p, "wind_a": w}
                                                         for i, (p, w) in enumerate(pts)}}
                            for cid, pts in cols.items()}}


class WindChainsTest(unittest.TestCase):
    def test_one_collection_passes(self):
        r = windchains.check(doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1), ([20, 0, 0], 2)]}))
        self.assertTrue(r["pass"])
        self.assertEqual((r["steps"], r["points"], r["breaks"]), (2, 3, 0))

    def test_fractional_difference_breaks(self):
        r = windchains.check(doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 0.5)]}))
        self.assertFalse(r["pass"])

    def test_join_finds_disagreeing_collections(self):
        # two collections cross the same two places and disagree on the winding between them
        d = doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1)], "2": [([0.4, 0, 0], 5), ([10.3, 0, 0], 7)]})
        self.assertTrue(windchains.check(d)["pass"])             # not joined: each collection alone is fine
        r = windchains.check(d, join=2)
        self.assertFalse(r["pass"])
        self.assertEqual(r["joined_points"], 2)

    def test_join_passes_when_collections_agree(self):
        d = doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1)], "2": [([0.4, 0, 0], 5), ([10.3, 0, 0], 6),
                                                              ([20, 0, 0], 7)]})
        self.assertTrue(windchains.check(d, join=2)["pass"])

    def test_three_collection_loop(self):
        # a to b +1 (collection 1), b to c +1 (2), c to a +1 (3): a loop summing to 3, not 0
        a, b, c = [0, 0, 0], [10, 0, 0], [20, 0, 0]
        d = doc({"1": [(a, 0), (b, 1)], "2": [(b, 0), (c, 1)], "3": [(c, 0), (a, 1)]})
        self.assertFalse(windchains.check(d, join=1)["pass"])

    def test_not_point_collections(self):
        with self.assertRaises(windchains.WindChainsError):
            windchains.check({"collections": []})
        for col in ([1], {"points": [1, 2]}, {"points": {"1": 5}}):
            with self.assertRaises(windchains.WindChainsError):
                windchains.check({"vc_pointcollections_json_version": "1", "collections": {"1": col}})

    def test_single_points_check_nothing_and_do_not_pass(self):
        r = windchains.check(doc({"1": [([0, 0, 0], 0)], "2": [([9, 0, 0], 3)]}))
        self.assertEqual((r["pass"], r["breaks"], r["steps"]), (False, 0, 0))

    def test_extra_fields_are_ignored(self):
        d = doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1)]})
        d["kit"] = {"tool": "x"}
        d["collections"]["1"]["metadata"] = {"winding_is_absolute": False}
        self.assertTrue(windchains.check(d)["pass"])

    def test_a_large_join_radius_can_report_a_contradiction_that_is_not_there(self):
        # windings 10 voxels apart: at R = 30 both ends of the step fall in one cell
        d = doc({"1": [([1, 0, 0], 0), ([11, 0, 0], 1)]})
        self.assertTrue(windchains.check(d, join=2)["pass"])
        self.assertFalse(windchains.check(d, join=30)["pass"])

    def test_every_unusable_point_is_a_break(self):
        a, b, good = [0, 0, 0], [10, 0, 0], ([20, 0, 0], 1)
        for p, w in ((b, None), (b, "1"), (b, True), (None, 1), (["x", 0, 0], 1), ([float("nan"), 0, 0], 1),
                     ([float("inf"), 0, 0], 1), ([1, 2], 1), ([10 ** 400, 0, 0], 1)):
            for join in (0, 2):
                r = windchains.check(doc({"1": [(a, 0), good], "2": [(p, w)]}), join=join)       # a point on its own
                self.assertEqual((r["pass"], r["breaks"], r["unusable_points"], r["steps"]), (False, 1, 1, 1), (p, w))
        r = windchains.check(doc({"1": [(a, 0), (b, None), good, (None, None)]}))
        self.assertEqual((r["pass"], r["breaks"], r["points"]), (False, 2, 4))

    def test_a_winding_that_is_no_winding_makes_the_file_unreadable(self):
        a, b = [0, 0, 0], [10, 0, 0]
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "f.json")
            for w in (float("inf"), float("-inf"), float("nan"), 1e308, 10 ** 400):
                with open(f, "w") as fh:
                    json.dump(doc({"1": [(a, 0), (b, w)]}), fh)
                code, out, err = self.run_check(f)
                self.assertEqual((code, out, err.count("\n")), (2, "", 1), (w, err))
                self.assertIn("is not a winding number", err)
            with open(f, "w") as fh:
                fh.write("[" * 200000)
            self.assertEqual(self.run_check(f)[0], 2)

    def test_a_join_that_is_not_finite_is_refused(self):
        d = doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1)], "2": [([0, 0, 0], 5), ([10, 0, 0], 7)]})
        for join in (float("nan"), float("inf"), -1, 1e-320):
            with self.assertRaisesRegex(windchains.WindChainsError, "--join"):
                windchains.check(d, join=join)
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "f.json")
            with open(f, "w") as fh:
                json.dump(d, fh)
            self.assertEqual(self.run_check(f, "--join", "nan")[0], 2)
            self.assertEqual(self.run_check(f, "--join", "2")[0], 1)

    def test_names_with_a_colon_do_not_run_together(self):
        d = {"vc_pointcollections_json_version": "1", "collections": {
            "a:b": {"points": {"c": {"p": [0, 0, 0], "wind_a": 0}, "d": {"p": [9, 0, 0], "wind_a": 1}}},
            "a": {"points": {"b:c": {"p": [0, 0, 0], "wind_a": 0}, "b:d": {"p": [9, 0, 0], "wind_a": 2}}}}}
        self.assertTrue(windchains.check(d)["pass"])

    def run_check(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = windchains.main(["check", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_a_repeated_name_is_refused(self):
        # json keeps the last of two equal names, so the contradiction in the first collection "1" was never seen
        one = '{"name": "a", "points": {"1": {"p": [0, 0, 0], "wind_a": 0}, "2": {"p": [9, 0, 0], "wind_a": 0.5}}}'
        two = one.replace("0.5", "1")
        text = '{"vc_pointcollections_json_version": "1", "collections": {"1": %s, "%s": %s}}'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "twice.json")
            for name, want in (("1", 2), ("2", 1)):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text % (one, name, two))
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(windchains.main(["check", path]), want)
                if want == 2:
                    self.assertIn("'1' occurs twice", err.getvalue())
                    self.assertEqual(out.getvalue(), "")

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as t:
            good = os.path.join(t, "g.json")
            bad = os.path.join(t, "b.json")
            with open(good, "w") as g, open(bad, "w") as b:
                json.dump(doc({"1": [([0, 0, 0], 0), ([10, 0, 0], 1)]}), g)
                b.write("{")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(windchains.main(["check", good]), 0)
            self.assertTrue(json.loads(out.getvalue())["pass"])
            self.assertEqual(self.run_check(bad)[0], 2)
            self.assertEqual(self.run_check(good, "--join", "-1")[0], 2)


if __name__ == "__main__":
    unittest.main()
