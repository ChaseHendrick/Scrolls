"""How many independent samples a comparison by AUC needs: a count below which no test can work, and one that is enough.

A fixed scorer gives scores to k samples of one kind and k of another. The question is whether the two kinds differ:
AUC 1/2 (no difference) against AUC 1/2 + D. The error sum is the chance of a false alarm plus the chance of a miss.

  too few  Below k_lower no test, however clever, keeps the error sum at or under ERR for every pair of kinds with
           that gap. Le Cam's two-point method on coins with chances 1/2 - D and 1/2 + D against two fair coins:
           error sum >= (1/2) rho^(4k), rho^2 = (1 + sqrt(1 - 4 D^2)) / 2.
  sharper  k_exact is the smallest count at which the best possible test of that one coin problem reaches ERR,
           computed from the binomial law. It is also a lower limit, and always at least k_lower.
  enough   With k_enough = 2 ln(2 / ERR) / D^2 samples per side, the plain test "measured AUC above 1/2 + D/2" keeps
           the error sum at or under ERR (Hoeffding 1963). Proved in math/ScrollMath/AucTail.lean.

The counts are of INDEPENDENT samples. Neighboring patches of one scan are not independent: count separate regions,
not patches. The scorer must be fixed before it sees these samples. Nothing here reads scan data.

  python -m kit.samplebound need --delta-auc 0.1 --err 0.05 [--groups G]
  python -m kit.samplebound table [--json]
  python -m kit.samplebound selftest [--json]
"""

import argparse
import json
import math
import sys

NOTE = ("counts are independent samples per side; neighboring scan patches are not independent; the scorer must be "
        "fixed before it sees them")


def _check(d, err=None, k=None):
    if not 0 < d <= 0.5:
        raise ValueError(f"the AUC gap must be above 0 and at most 0.5, not {d}")
    if err is not None and not 0 < err < 1:
        raise ValueError(f"the error sum must be between 0 and 1, not {err}")
    if k is not None and k < 1:
        raise ValueError(f"the number of samples per side must be at least 1, not {k}")


def rho2(d):
    """The squared affinity of a coin with chance 1/2 + d and a fair coin."""
    _check(d)
    return (1.0 + math.sqrt(1.0 - 4.0 * d * d)) / 2.0


def lecam_lower(d, k):
    """Every test's error sum with k samples per side is at least this."""
    _check(d, k=k)
    return 0.5 * rho2(d) ** (2 * k)


def k_lower(d, err):
    """Smallest k at which the Le Cam limit allows an error sum of err or less; with fewer samples no test can."""
    _check(d, err)
    if err >= 0.5:
        return 1
    return max(1, math.ceil(math.log(1.0 / (2.0 * err)) / (2.0 * math.log(1.0 / rho2(d)))))


def k_enough(d, err):
    """A count that is enough: 2 exp(-k d^2 / 2) <= err, for the line halfway between 1/2 and 1/2 + d."""
    _check(d, err)
    return math.ceil(2.0 * math.log(2.0 / err) / (d * d))


def _binom(n, x, p):
    if p <= 0:
        return 1.0 if x == 0 else 0.0
    return math.exp(math.lgamma(n + 1) - math.lgamma(x + 1) - math.lgamma(n - x + 1)
                    + x * math.log(p) + (n - x) * math.log(1 - p))


def exact_min_error(d, k):
    """Error sum of the best possible test in the two-coin problem. Heads of the first coin plus tails of the second
    hold all the information: Binomial(2k, 1/2) when the kinds are alike, Binomial(2k, 1/2 - d) when they differ."""
    _check(d, k=k)
    n = 2 * k
    return math.fsum(min(_binom(n, x, 0.5), _binom(n, x, 0.5 - d)) for x in range(n + 1))


def k_exact(d, err):
    """Smallest k at which the best possible test of the two-coin problem has an error sum of err or less."""
    lo, hi = 1, k_enough(d, err)
    while lo < hi:
        mid = (lo + hi) // 2
        if exact_min_error(d, mid) <= err:
            hi = mid
        else:
            lo = mid + 1
    return lo


def two_point_auc(d):
    """AUC and best-threshold accuracy of the two coins, chances 1/2 - d and 1/2 + d (ties count one half)."""
    _check(d)
    px, py = 0.5 - d, 0.5 + d
    auc = py * (1 - px) + 0.5 * (py * px + (1 - py) * (1 - px))
    return auc, 0.5 * (1 - px) + 0.5 * py


def need(d, err, groups=None):
    """The three counts for one gap and error sum, and a verdict when `groups` says how many samples there are."""
    rec = {"delta_auc": d, "err_sum": err, "k_lower": k_lower(d, err), "k_exact": k_exact(d, err),
           "k_enough": k_enough(d, err), "note": NOTE}
    if groups is not None:
        _check(d, k=groups)
        rec["groups"] = groups
        rec["verdict"] = ("ENOUGH" if groups >= rec["k_enough"] else
                          "TOO FEW" if groups < rec["k_exact"] else "NOT GUARANTEED")
        rec["error_floor"] = exact_min_error(d, groups)
    return rec


def selftest():
    """L1: the best possible error is never below the Le Cam limit. L2: the three counts come in order."""
    rows, ok = [], True
    for d in (0.05, 0.1, 0.2):
        auc, acc = two_point_auc(d)
        ok &= abs(auc - (0.5 + d)) < 1e-12 and abs(acc - (0.5 + d)) < 1e-12
        for k in (5, 50, 200):
            ex, lb = exact_min_error(d, k), lecam_lower(d, k)
            rows.append({"d": d, "k": k, "exact": ex, "lecam": lb})
            ok &= ex >= lb - 1e-12
    out = {"L1": {"rows": rows, "pass": bool(ok)}}
    rows, ok = [], True
    for d in (0.1, 0.2):
        for err in (0.05, 0.1):
            a, b, c = k_lower(d, err), k_exact(d, err), k_enough(d, err)
            rows.append({"d": d, "err": err, "k_lower": a, "k_exact": b, "k_enough": c})
            ok &= a <= b <= c
    out["L2"] = {"rows": rows, "pass": bool(ok)}
    out["pass"] = out["L1"]["pass"] and out["L2"]["pass"]
    return out


def table():
    return [{"delta_auc": d, "err_sum": err, "k_lower": k_lower(d, err), "k_exact": k_exact(d, err),
             "k_enough": k_enough(d, err)} for d in (0.05, 0.1, 0.15, 0.2, 0.3) for err in (0.01, 0.05, 0.1)]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.samplebound", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("need", help="the counts for one gap and error sum, as JSON")
    n.add_argument("--delta-auc", type=float, required=True, help="the AUC gap above 1/2")
    n.add_argument("--err", type=float, default=0.05, help="false alarm chance plus miss chance")
    n.add_argument("--groups", type=int, help="independent samples per side that you have")
    t = sub.add_parser("table", help="the counts for common gaps")
    t.add_argument("--json", action="store_true", help="print JSON")
    s = sub.add_parser("selftest", help="the two checks")
    s.add_argument("--json", action="store_true", help="print JSON")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        r = selftest()
        print(json.dumps(r, indent=1) if a.json else
              "  ".join(f"{k}: {'PASS' if r[k]['pass'] else 'FAIL'}" for k in ("L1", "L2")))
        return 0 if r["pass"] else 3
    if a.cmd == "table":
        rows = table()
        if a.json:
            print(json.dumps({"rows": rows, "note": NOTE}, indent=1))
            return 0
        print("| AUC gap | error sum | no test can below | best test of the coins | enough |")
        print("| --- | --- | --- | --- | --- |")
        for r in rows:
            print(f"| {r['delta_auc']} | {r['err_sum']} | {r['k_lower']} | {r['k_exact']} | {r['k_enough']} |")
        print(f"\n{NOTE}")
        return 0
    try:
        print(json.dumps(need(a.delta_auc, a.err, a.groups), indent=1))
    except ValueError as e:
        print(f"samplebound: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
