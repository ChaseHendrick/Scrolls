"""kit.backoff: adaptive polling gaps."""
import contextlib
import io
import json
import unittest

from kit import backoff as B


class PollerGaps(unittest.TestCase):
    def test_grows_while_unchanged_and_resets_on_change(self):
        p = B.Poller(base_s=30, max_s=300, jitter=0)
        gaps = [p.next() for _ in range(8)]
        self.assertEqual(gaps[:3], [45.0, 67.5, 101.25])
        self.assertEqual(gaps[-1], 300.0)
        self.assertEqual(p.next(changed=True), 30.0)

    def test_eta_caps_the_gap_near_the_end(self):
        p = B.Poller(base_s=30, max_s=300, jitter=0)
        for _ in range(8):
            p.next()
        self.assertEqual(p.next(eta_s=60), 15.0)           # a quarter of a minute left
        self.assertEqual(p.next(eta_s=0), 5.0)             # never under min_s
        self.assertEqual(p.next(eta_s=36000), 300.0)        # a long ETA never lifts the gap past max_s

    def test_errors_back_off_exponentially_and_honor_retry_after(self):
        p = B.Poller(base_s=30, max_s=300, err_max_s=600, jitter=0)
        self.assertEqual([p.next(error=True) for _ in range(6)], [30, 60, 120, 240, 480, 600])
        self.assertEqual(p.next(error=True, retry_after=900), 900)
        self.assertEqual(p.next(changed=True), 30.0)        # a good read clears the error count
        self.assertEqual(p.next(error=True), 30)

    def test_retry_after_is_seconds_or_a_date(self):
        now = 1445412420.0                                   # Wed, 21 Oct 2015 07:27:00 GMT
        self.assertEqual(B.retry_after_s("Wed, 21 Oct 2015 07:28:00 GMT", now), 60.0)
        self.assertEqual(B.retry_after_s("Wed, 21 Oct 2015 07:28:00 GMT", now + 999), 0.0)
        self.assertEqual(B.retry_after_s("120"), 120.0)
        p = B.Poller(base_s=30, max_s=300, jitter=0)
        soon = B.time.strftime("%a, %d %b %Y %H:%M:%S GMT", B.time.gmtime(B.time.time() + 1000))
        self.assertAlmostEqual(p.next(error=True, retry_after=soon), 1000, delta=5)
        self.assertEqual(p.next(error=True, retry_after=900, left_s=40), 40)      # the caller's deadline comes first
        for bad in ("soon", "inf", float("nan"), ""):
            with self.assertRaisesRegex(ValueError, "neither seconds nor a date"):
                p.next(error=True, retry_after=bad)

    def test_deadline_and_jitter(self):
        p = B.Poller(base_s=30, max_s=300, jitter=0)
        self.assertEqual(p.next(left_s=10), 10.0)
        for bad in (float("nan"), float("inf"), -float("inf")):                    # counts as not given
            q, r = B.Poller(jitter=0), B.Poller(jitter=0)
            self.assertEqual(q.next(left_s=bad, eta_s=bad), r.next())
            self.assertEqual(q.next(error=True, left_s=bad), r.next(error=True))
        q = B.Poller(base_s=100, max_s=100, jitter=0.1, seed=1)
        gaps = [q.next(changed=True) for _ in range(50)]
        self.assertTrue(all(90 <= g <= 110 for g in gaps))
        self.assertGreater(len(set(gaps)), 10)

    def test_bad_settings_refused(self):
        nan, inf = float("nan"), float("inf")
        for kw in ({"base_s": 0}, {"min_s": 50, "base_s": 30}, {"growth": 0.5}, {"jitter": 1.5}, {"growth": nan},
                   {"growth": inf}, {"max_s": inf}, {"max_s": nan}, {"err_max_s": nan}, {"eta_share": nan}):
            with self.assertRaises(ValueError):
                B.Poller(**kw)

    def test_plan(self):
        self.assertEqual(B.plan(30, 300, None, 3), [45.0, 67.5, 101.2])
        self.assertEqual(B.plan(30, 300, 100, 3), [25.0, 18.8, 14.1])


    def test_thousands_of_errors_in_a_row_stay_at_the_maximum(self):
        p = B.Poller(base_s=30, max_s=300, err_max_s=600, jitter=0)
        self.assertEqual({p.next(error=True) for _ in range(3000)}, {30, 60, 120, 240, 480, 600})

    def test_command_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(B.main(["plan", "--eta", "100", "--unchanged", "3", "--json"]), 0)
            self.assertEqual(B.main(["plan", "--base", "0"]), 2)
            self.assertEqual(B.main(["plan", "--unchanged", "0"]), 2)
        self.assertEqual(json.loads(out.getvalue().splitlines()[0]), {"gaps_s": [25.0, 18.8, 14.1]})


if __name__ == "__main__":
    unittest.main()
