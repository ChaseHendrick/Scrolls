import contextlib
import io
import json
import math
import unittest

from kit import samplebound as sb


def brute_error(d, k):
    """The same optimum over both counts, without the shortcut to their sum."""
    def b(x, p):
        return math.comb(k, x) * p ** x * (1 - p) ** (k - x)
    return sum(min(b(x, 0.5) * b(y, 0.5), b(x, 0.5 - d) * b(y, 0.5 + d)) for x in range(k + 1) for y in range(k + 1))


class SampleBoundTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sb.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_two_point_auc(self):
        for d in (0.01, 0.1, 0.4):
            auc, acc = sb.two_point_auc(d)
            self.assertAlmostEqual(auc, 0.5 + d)
            self.assertAlmostEqual(acc, 0.5 + d)

    def test_exact_error_equals_the_full_sum(self):
        for d in (0.05, 0.25, 0.5):
            for k in (1, 7, 30):
                self.assertAlmostEqual(sb.exact_min_error(d, k), brute_error(d, k), places=10)

    def test_exact_above_lecam(self):
        for d in (0.05, 0.25):
            for k in (1, 10, 80):
                self.assertGreaterEqual(sb.exact_min_error(d, k), sb.lecam_lower(d, k) - 1e-12)

    def test_order_and_edges_of_the_counts(self):
        for d in (0.05, 0.1, 0.3, 0.5):
            for err in (0.02, 0.1, 0.6):
                lo, ex, up = sb.k_lower(d, err), sb.k_exact(d, err), sb.k_enough(d, err)
                self.assertLessEqual(lo, ex)
                self.assertLessEqual(ex, up)
                self.assertLessEqual(2 * math.exp(-up * d * d / 2), err)
                self.assertLessEqual(sb.lecam_lower(d, lo), err)
                if lo > 1:
                    self.assertGreater(sb.lecam_lower(d, lo - 1), err)
                if ex > 1:
                    self.assertGreater(sb.exact_min_error(d, ex - 1), err)

    def test_verdicts(self):
        self.assertEqual(sb.need(0.1, 0.05, 738)["verdict"], "ENOUGH")
        self.assertEqual(sb.need(0.1, 0.05, 737)["verdict"], "NOT GUARANTEED")
        r = sb.need(0.1, 0.05, 150)
        self.assertEqual(r["verdict"], "TOO FEW")   # above k_lower 114, under k_exact 190
        self.assertGreater(r["error_floor"], 0.05)
        self.assertIn("not independent", r["note"])

    def test_wrong_input_is_refused(self):
        for args in (("--delta-auc", "0"), ("--delta-auc", "0.6"), ("--delta-auc", "0.1", "--err", "0"),
                     ("--delta-auc", "0.1", "--groups", "0"), ("--delta-auc", "nan")):
            code, out, err = self.run_cli("need", *args)
            self.assertEqual((code, out), (2, ""), args)
            self.assertIn("samplebound:", err)

    def test_every_output_carries_the_warning(self):
        for argv in (["need", "--delta-auc", "0.2"], ["table"], ["table", "--json"]):
            code, out, _ = self.run_cli(*argv)
            self.assertEqual(code, 0)
            self.assertIn("neighboring scan patches are not independent", out)
        self.assertEqual(json.loads(self.run_cli("need", "--delta-auc", "0.1")[1])["k_enough"], 738)

    def test_selftest(self):
        self.assertTrue(sb.selftest()["pass"])


if __name__ == "__main__":
    unittest.main()
