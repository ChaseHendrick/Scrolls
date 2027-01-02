"""Tests of kit.joinbench: the truth it plants, what the solver's files give away, the baseline and the score."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from kit import loopcert

HAVE = importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy")
if HAVE:
    import numpy as np

    from kit import joinbench as B


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = B.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def chance(x, planted):
    """The chance that X is larger for a planted join than for another one: 0.5 when X says nothing."""
    from scipy.stats import rankdata
    r, n = rankdata(x), planted.sum()
    return (r[planted].sum() - n * (n + 1) / 2) / (n * (len(x) - n))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class JoinBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clean = B.build(2027, 0, 0)
        cls.wrong = B.build(2027, 0.05, 0)
        cls.cross = B.build(2027, 0.05, 0.02)

    @staticmethod
    def arrays(case):
        _, joins, key = case
        J = np.array([(e["a"], e["b"], e["k"], e["weight"]) for e in joins["edges"]])
        num = np.array(key["numbers"])
        planted = np.zeros(len(J), bool)
        planted[key["planted_joins"]] = True
        return J, num, planted, num[J[:, 1]] - num[J[:, 0]] - J[:, 2]

    def tree(self, case):
        return B.score(B.tree(len(case[2]["numbers"]), case[1]), *case[1:])

    def test_the_tree_is_right_without_faults_and_wrong_with_each(self):
        self.assertEqual(self.tree(self.clean)["wrong_in_all"], 0)
        self.assertEqual(self.tree(self.clean)["surface_in_largest"], 1)
        self.assertGreater(self.tree(self.wrong)["wrong_in_largest"], 0.3)
        self.assertGreater(self.tree(B.build(2027, 0, 0.02))["wrong_in_largest"], 0.3)

    def test_the_true_numbers_score_zero_and_any_whole_shift_is_free(self):
        for case in (self.clean, self.wrong, self.cross):
            for shift in (0, -7):
                r = B.score(np.array(case[2]["numbers"]) + shift, *case[1:])
                self.assertEqual((r["wrong_in_largest"], r["wrong_in_all"]), (0, 0))
                self.assertEqual(r["surface_in_largest"], r["surface_of_true_numbers"])

    def test_numbers_from_shuffled_joins_score_badly(self):
        patches, joins, key = self.clean
        ends = np.random.default_rng(1).permutation([e["b"] for e in joins["edges"]]).tolist()
        seen, mixed = set(), []
        for e, b in zip(joins["edges"], ends):
            pair = (min(e["a"], b), max(e["a"], b))
            if e["a"] != b and pair not in seen:
                seen.add(pair)
                mixed.append(dict(e, b=b))
        L = B.tree(len(key["numbers"]), {"edges": mixed})
        self.assertGreater(B.score(L, joins, key)["wrong_in_all"], 0.8)
        self.assertGreater(B.score(L, {"edges": mixed}, key)["wrong_in_largest"], 0.8)

    def test_planted_joins_are_one_sheet_off_and_all_others_right(self):
        J, _, planted, off = self.arrays(self.wrong)
        self.assertAlmostEqual(planted.mean(), 0.05, delta=0.001)
        self.assertEqual(set(off[planted]), {-1, 1})
        self.assertFalse(off[~planted].any())
        self.assertTrue(J[~planted, 2].any(), "no join goes over the cut of the angle")
        self.assertEqual(len({frozenset(x) for x in J[:, :2].tolist()}), len(J))

    def test_a_crossing_patch_has_the_number_of_its_larger_part_and_puts_only_its_own_joins_off(self):
        J, num, planted, off = self.arrays(self.cross)
        key = self.cross[2]
        cross = np.zeros(len(num), bool)
        cross[key["crossing_patches"]] = True
        self.assertEqual(cross.sum(), round(0.02 * len(num)))
        self.assertEqual(np.flatnonzero((off != 0) & ~planted).tolist(), key["joins_off_by_crossing"])
        self.assertTrue(cross[J[key["joins_off_by_crossing"], :2]].any(1).all())
        self.assertFalse(cross[J[planted, :2]].any())
        roll, moved = B.Roll(2027), 0
        for i in np.flatnonzero(cross):
            a, b = (p[1:3] for p in key["parts"] if p[0] == i)
            self.assertAlmostEqual((a[1] - a[0] + b[1] - b[0]) / B.WIDE, 1, delta=0.25)     # in two parts, on two sheets
            self.assertGreater(abs(sum(a) - sum(b)) / 2, 500)
            if abs(a[1] - a[0] - b[1] + b[0]) < 30:
                continue                                                # no part is clearly the larger one
            turn = np.interp(np.mean(max(a, b, key=lambda x: x[1] - x[0])), roll.s, roll.t)
            self.assertAlmostEqual(turn, num[i] + self.cross[0]["angle"][i], delta=0.2)
            moved += a[1] - a[0] < b[1] - b[0]
        self.assertTrue(0 < moved < cross.sum(), "every crossing patch keeps the sheet it started on, or none does")

    def test_points_lie_on_the_sheet_of_the_true_number_but_for_noise(self):
        patches, _, key = self.cross
        roll, num = B.Roll(2027), np.array(key["numbers"])
        plain = ~np.isin(patches["patch"], key["crossing_patches"])
        q, who = patches["points"][plain].astype(float), patches["patch"][plain]
        a = np.arctan2(q[:, 1], q[:, 0]) / (2 * np.pi) % 1
        k = num[who] + np.rint(patches["angle"][who] - a).astype(int)               # the turn that the point shows
        ok = (k >= 0) & (k < roll.turns)
        miss = np.hypot(q[ok, 0], q[ok, 1]) - roll.radius(k[ok], a[ok], q[ok, 2])
        self.assertAlmostEqual(miss.std(), B.NOISE, delta=0.1)
        self.assertLess(np.abs(miss).max(), 6)                                      # half the usual distance of two sheets

    def test_what_the_solver_gets_does_not_give_the_answers_away(self):
        patches, joins, key = self.cross
        self.assertEqual(sorted(patches), ["angle", "patch", "points"])
        self.assertEqual(sorted(joins), ["edges", "monodromy_removed", "name"])         # no seed, no share of faults
        self.assertEqual({tuple(e) for e in joins["edges"]}, {("a", "b", "k", "weight")})
        self.assertEqual((patches["angle"].dtype, patches["points"].dtype), ("f4", "f4"))
        num, ids = np.array(key["numbers"]), np.arange(len(key["numbers"]))
        self.assertLess(abs(np.corrcoef(ids, num)[0, 1]), 0.08)
        self.assertLess(abs(np.corrcoef(ids, np.isin(ids, key["crossing_patches"]))[0, 1]), 0.08)
        self.assertLess(patches["angle"].max(), 1.0001)
        J, _, planted, _ = self.arrays(self.wrong)
        self.assertLessEqual(J[planted, 3].max(), J[~planted, 3].max())
        for name, x in (("place in the list", np.arange(len(J))), ("weight", J[:, 3]), ("first id", J[:, 0]), ("step", abs(J[:, 2]))):
            self.assertAlmostEqual(chance(x, planted), 0.5, delta=0.06, msg=name)

    def test_the_score_counts_pieces_surface_and_wrong_numbers(self):
        """Six patches in a row on one sheet; the joins are 0-1, 1-2, 3-4, and 2-3 is a wrong one."""
        joins = {"edges": [{"a": a, "b": b, "k": k, "weight": 1} for a, b, k in ((0, 1, 0), (1, 2, 0), (3, 4, 0), (2, 3, 1))]}
        key = {"numbers": [0] * 6, "parts": [[i, 250 * i, 250 * (i + 1), 0, 250] for i in range(6)]}
        r = B.score([0, 0, 0, 1, 1, 0], joins, key)
        self.assertEqual((r["pieces"], r["patches_in_largest"]), (2, 5))
        self.assertAlmostEqual(r["wrong_in_largest"], 2 / 5)
        self.assertAlmostEqual(r["wrong_in_all"], 2 / 6)
        self.assertAlmostEqual(r["surface_in_largest"], 5 / 6)
        r = B.score([5, 5, 5, 5, 5, 0], joins, key)
        self.assertEqual((r["pieces"], r["patches_in_largest"], r["wrong_in_largest"]), (3, 3, 0))
        self.assertAlmostEqual(r["wrong_in_all"], 1 / 6)

    def test_bad_numbers_are_refused(self):
        self.assertEqual(B.read_numbers('{"1": 2.0, "0": -3}', 2).tolist(), [-3, 2])
        for text, want in (('{"0": 1}', "1 patches have no number, the first is 1"), ('{"0": 1, "1": 2, "1": 2}', "patch 1 has two numbers"),
                           ('{"0": 1, "1": 2, "2": 2}', "no patch '2'"), ('{"0": 1, "1": 2.5}', "whole number, not 2.5"),
                           ('{"0": 1, "1": true}', "not True"), ('{"0": 1, "1": null}', "not None"), ('{"0": 1, "1": NaN}', "not nan"),
                           ('{"0": 1, "1": 1e400}', "not inf"), ('{"0": 1, "1": "2"}', "not '2'"), ("[1, 2]", "not a JSON object")):
            with self.assertRaisesRegex(ValueError, want, msg=text):
                B.read_numbers(text, 2)
        for bad in ((-1,), (2027, 0.5), (2027, 0, -0.1), (2027, float("nan"))):
            with self.assertRaises(ValueError):
                B.build(*bad)

    def test_broken_files_end_with_one_line_and_exit_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good"
            self.assertEqual(run("make", "--seed", 7, "--out", good)[0], 0)
            self.assertEqual(run("tree", good, "--out", good / "t.json")[0], 0)
            whole = {f.name: f.read_bytes() for f in good.iterdir()}
            for name, data, way in (("key.json", b"{}", "score"), ("key.json", b"[]", "score"), ("joins.json", b'{"edges": []}', "tree"),
                                    ("joins.json", b"{}", "score"), ("joins.json", b'{"edges": 3}', "tree"), ("joins.json", b'{"edges": [{"a": 1' + b'0' * 30 + b', "b": 1, "k": 0, "weight": 1}]}', "tree"), ("t.json", b"[" * 200000, "score"),
                                    ("patches.npz", whole["patches.npz"][:5000], "tree"), ("patches.npz", b"", "tree"), ("patches.npz", b"text", "tree")):
                (good / name).write_bytes(data)
                code, _, err = run("score", good, good / "t.json") if way == "score" else run("tree", good, "--out", good / "u.json")
                self.assertEqual((code, err.count("\n"), err.startswith("joinbench: ")), (2, 1, True), f"{name} {data[:20]}: {err}")
                (good / name).write_bytes(whole[name])

    def test_loopcert_reads_the_joins(self):
        self.assertEqual(loopcert.certify(self.clean[1])["verdicts"], {"BRIDGED": 1})      # one patch hangs on one join
        self.assertEqual(loopcert.certify(self.wrong[1])["verdicts"], {"LOOPS-FAIL": 1})

    def test_the_whole_round_and_the_same_files_for_the_same_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            one, two, three = (Path(tmp) / x for x in ("one", "two", "three"))
            for out, seed in ((one, 7), (two, 7), (three, 8)):
                self.assertEqual(run("make", "--seed", seed, "--out", out)[0], 0)
            names = sorted(f.name for f in one.iterdir())
            self.assertEqual(names, ["joins.json", "key.json", "patches.npz"])
            for name in names:
                self.assertEqual((one / name).read_bytes(), (two / name).read_bytes(), name)
                self.assertNotEqual((one / name).read_bytes(), (three / name).read_bytes(), name)
            got = one / "numbers.json"
            (one / "key.json").rename(one / "away.json")                     # the baseline does without the key
            self.assertEqual(run("tree", one, "--out", got)[0], 0)
            (one / "away.json").rename(one / "key.json")
            code, out, _ = run("score", one, got, "--json")
            self.assertEqual(code, 0)
            self.assertGreater(json.loads(out)["wrong_in_all"], 0.3)
            code, _, err = run("make", "--seed", 7, "--out", one)
            self.assertEqual(code, 2)
            self.assertIn("is in use", err)
            self.assertEqual(run("score", Path(tmp) / "none", got)[0], 2)


if __name__ == "__main__":
    unittest.main()
