"""Adaptive polling: how long to wait before the next look, instead of a fixed sleep.

    from kit import backoff
    p = backoff.Poller(base_s=30, max_s=300)
    while not done():
        ...
        time.sleep(p.next(changed=state != last, eta_s=eta))        # or p.next(error=True, retry_after=s)

    python -m kit backoff plan [--base 30] [--max 300] [--eta 600] [--unchanged 6] [--json]   the gaps it would use

Short fixed sleeps read a server over and over while nothing changes, and can run into its rate limit. Long ones add
minutes before the next step starts. One policy serves both cases:

- something changed: the gap returns to base_s (things are moving, look again soon);
- nothing changed: the gap grows by `growth` (1.5) per look, up to max_s;
- an ETA is known: the gap is at most eta_share (a quarter) of the time left, and
  at least min_s, so a wait near its end looks often and a long run is not read every 30 s;
- an error (a failed read, HTTP 429 or 5xx): exponential backoff from base_s, doubling per consecutive error up
  to err_max_s, at least a server's Retry-After (your own deadline, left_s, still comes first);
- jitter: each gap is spread by plus or minus `jitter` (10 %) from a seeded generator, so many waiting programs do
  not read the server in step.

Pure arithmetic; it never sleeps itself (callers pass the gap to their own sleep, so tests run instantly).
Standard library only.
"""
import argparse
import json
import math
import random
import sys
import time
from email.utils import parsedate_to_datetime


def retry_after_s(value, now=None):
    """The seconds a Retry-After header asks for, given as a number of seconds or as an HTTP date (0 when that is
    past); ValueError when it is neither."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        try:
            when = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, IndexError):
            raise ValueError(f"Retry-After {value!r}: neither seconds nor a date") from None
        out = when.timestamp() - (time.time() if now is None else now)
    if not math.isfinite(out):
        raise ValueError(f"Retry-After {value!r}: neither seconds nor a date")
    return max(0.0, out)


class Poller:
    """Gives the seconds to wait before each look. It keeps the current gap and the number of errors in a row."""

    def __init__(self, base_s=30.0, max_s=300.0, growth=1.5, min_s=5.0, eta_share=0.25, err_max_s=900.0,
                 jitter=0.1, seed=None):
        sizes = (base_s, max_s, growth, min_s, eta_share, err_max_s, jitter)
        if (not all(map(math.isfinite, sizes)) or not (0 < min_s <= base_s <= max_s) or growth < 1
                or not (0 < eta_share <= 1) or not (0 <= jitter < 1)):
            raise ValueError("need 0 < min_s <= base_s <= max_s, growth >= 1, 0 < eta_share <= 1, 0 <= jitter < 1")
        self.base_s, self.max_s, self.growth, self.min_s = float(base_s), float(max_s), float(growth), float(min_s)
        self.eta_share, self.err_max_s, self.jitter = float(eta_share), max(float(err_max_s), float(base_s)), jitter
        self.gap = self.base_s
        self.errors = 0
        self.rng = random.Random(seed)

    def reset(self):
        """Back to the base gap and no errors."""
        self.gap, self.errors = self.base_s, 0

    def next(self, changed=False, eta_s=None, error=False, retry_after=None, left_s=None):
        """The seconds to wait before the next look. retry_after: a Retry-After header's value (retry_after_s reads
        it). left_s: time left before the caller's own deadline (the gap
        never passes it, except that it is at least 1 s). An eta_s or left_s that is not finite counts as not given."""
        eta_s, left_s = (None if v is None or not math.isfinite(v) else v for v in (eta_s, left_s))
        if error:
            floor = 0.0 if retry_after is None else retry_after_s(retry_after)
            self.errors += 1
            gap = max(floor, min(self.base_s * 2 ** min(self.errors - 1, 60), self.err_max_s))
            return self._bound(self._spread(gap), left_s, floor=floor)
        self.errors = 0
        if changed:
            self.gap = self.base_s
        else:
            self.gap = min(self.gap * self.growth, self.max_s)
        gap = self.gap
        if eta_s is not None and eta_s >= 0:
            gap = min(gap, max(self.min_s, self.eta_share * float(eta_s)))
        return self._bound(self._spread(gap), left_s)

    def _spread(self, gap):
        return gap * (1 + self.rng.uniform(-self.jitter, self.jitter)) if self.jitter else gap

    def _bound(self, gap, left_s, floor=0.0):
        gap = max(gap, self.min_s, floor)
        if left_s is not None:
            gap = min(gap, max(1.0, float(left_s)))
        return gap


def plan(base_s=30.0, max_s=300.0, eta_s=None, unchanged=6, growth=1.5, eta_share=0.25):
    """The gaps of `unchanged` looks in a row that saw no change (no jitter), with the ETA counting down by each gap
    when it is given: what a wait would do, for checking a setting."""
    if unchanged < 1:
        raise ValueError(f"unchanged {unchanged}: give 1 or more looks")
    p = Poller(base_s=base_s, max_s=max_s, growth=growth, eta_share=eta_share, jitter=0)
    out, eta = [], eta_s
    for _ in range(unchanged):
        g = p.next(changed=False, eta_s=eta)
        out.append(round(g, 1))
        if eta is not None:
            eta = max(0.0, eta - g)
    return out


def add_arguments(p):
    sub = p.add_subparsers(dest="what", required=True)
    q = sub.add_parser("plan", help="the gaps a wait would use while nothing changes")
    q.add_argument("--base", type=float, default=30.0)
    q.add_argument("--max", type=float, default=300.0)
    q.add_argument("--eta", type=float, default=None, help="seconds left, when known")
    q.add_argument("--unchanged", type=int, default=6)
    q.add_argument("--json", action="store_true")


def run(args, say=print):
    try:
        gaps = plan(args.base, args.max, args.eta, args.unchanged)
    except ValueError as e:
        say(f"backoff: {e}")
        return 2
    say(json.dumps({"gaps_s": gaps}) if args.json else "backoff gaps (s): " + ", ".join(f"{g:g}" for g in gaps))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit backoff", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
