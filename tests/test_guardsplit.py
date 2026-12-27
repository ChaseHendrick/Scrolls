import contextlib
import io
import itertools
import random
import unittest

from kit import guardsplit as gs


def reach(T, dims, g):
    return {p for t in T for p in itertools.product(*[range(max(0, t[i] - g), min(dims[i], t[i] + g + 1))
                                                      for i in range(3)])}


class GuardSplitTests(unittest.TestCase):
    def test_box_neighbourhood(self):
        self.assertEqual(gs.neighbourhood_size_box((10, 10, 10), (0, 0, 0), (2, 2, 2), 1), 27)
        self.assertEqual(gs.neighbourhood_size_box((10, 10, 10), (4, 4, 4), (5, 5, 5), 1), 27)

    def test_exhaustive_minimum_against_plain_sets(self):
        dims, g = (2, 2, 3), 1
        cells = list(itertools.product(*[range(L) for L in dims]))
        want = {t: min(len(reach(T, dims, g)) for T in itertools.combinations(cells, t)) for t in range(1, 13)}
        self.assertEqual(gs.exhaustive_min(dims, g), want)

    def test_limit_holds_for_every_subset(self):
        for dims, g in (((2, 2, 3), 1), ((2, 2, 3), 2), ((1, 3, 4), 1), ((1, 4, 4), 3), ((2, 2, 4), 5), ((1, 2, 7), 2)):
            for t, n in gs.exhaustive_min(dims, g).items():
                self.assertGreaterEqual(n + 1e-6, gs.lower_bound(dims, g, t), (dims, g, t))

    def test_the_check_can_fail(self):
        dims, g = (2, 2, 3), 1
        ex = gs.exhaustive_min(dims, g)
        self.assertTrue(any(n < t + 3 * (gs.lower_bound(dims, g, t) - t) + 3 for t, n in ex.items()))

    def test_limit_of_a_plan_covers_larger_test_sets(self):
        # the plan's limit is for "at least tmin": larger random sets must not beat it either
        dims, g, tmin = (6, 7, 8), 1, 40
        least = gs.plan(dims, g, tmin)["lost_at_least"]
        cells = list(itertools.product(*[range(L) for L in dims]))
        rnd = random.Random(0)
        for _ in range(200):
            c = rnd.choice(cells)
            T = sorted(cells, key=lambda p: max(abs(p[i] - c[i]) for i in range(3)))[:rnd.randint(tmin, 120)]
            self.assertGreaterEqual(len(reach(T, dims, g)), least)

    def test_plan_is_an_interval(self):
        r = gs.plan((12, 12, 20), 2, 300)
        self.assertLessEqual(r["lost_at_least"], r["lost_best"])
        self.assertLessEqual(r["lost_best"], r["lost_z_slab"])
        self.assertGreaterEqual(r["test_blocks"], 300)
        whole = gs.plan((3, 3, 3), 1, 27)
        self.assertEqual((whole["train_best"], whole["train_at_most"]), (0, 0))
        self.assertEqual(gs.plan((5, 5, 5), 0, 10)["lost_at_least"], 10)

    def test_impossible_input_is_refused(self):
        for argv in (["--dims", "3", "3", "3", "--guard", "1", "--tmin", "28"],
                     ["--dims", "3", "3", "3", "--guard", "1", "--tmin", "0"],
                     ["--dims", "0", "3", "3", "--guard", "1", "--tmin", "1"],
                     ["--dims", "3", "3", "3", "--guard", "-1", "--tmin", "1"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(gs.main(["plan", *argv]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("guardsplit:", err.getvalue())

    def test_selftest(self):
        self.assertTrue(gs.selftest()["pass"])


if __name__ == "__main__":
    unittest.main()
