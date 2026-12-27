"""A test region with a safety margin that costs little training data, and an estimate of the least cost.

A volume is a grid of D = a x b x c blocks. A split picks a test set T of at least TMIN blocks. Every block within
GUARD blocks of T in every axis direction, diagonals included, is lost, so that no training patch looks into the test
region; the rest trains. The tool prints a good split and an estimate of the least loss:

  construction  the best T among boxes that start in a corner of the volume or span an axis (slabs, bars, corner
                boxes), by exact count;
  estimate      a T with t blocks loses (T itself included) at least t + g m blocks, where
                m >= 0 is the least number with  prod_i min(F_i, m + t / (L_i - g + 1)) >= t^2.  L_i is the length
                of axis i and F_i the size of the face across it; an axis with L_i < g counts as F_i.
                A larger T loses at least as much as any TMIN blocks inside it, so t = TMIN is used.

The estimate is checked here against every subset of small grids. No proof for larger volumes is given. The exact
optimum in three dimensions is, as far as we know, open. Nothing here reads scan data.

  python -m kit.guardsplit plan --dims 20 20 40 --guard 1 --tmin 800
  python -m kit.guardsplit selftest [--json]
"""

import argparse
import itertools
import json
import math
import sys


def _check(dims, g, t):
    if len(dims) != 3 or min(dims) < 1:
        raise ValueError(f"--dims needs three block counts of at least 1, not {list(dims)}")
    if g < 0:
        raise ValueError(f"--guard must be 0 or more, not {g}")
    total = dims[0] * dims[1] * dims[2]
    if not 1 <= t <= total:
        raise ValueError(f"--tmin must be between 1 and the {total} blocks of the volume, not {t}")


def neighbourhood_size_box(dims, lo, hi, g):
    """Number of blocks within g of the box [lo, hi), the box included, inside [0, dims)."""
    n = 1
    for L, a, b in zip(dims, lo, hi):
        n *= min(L, b + g) - max(0, a - g)
    return n


def best_box(dims, g, tmin):
    """The best box of at least tmin blocks that starts in the corner: (blocks lost, sides, blocks in the box)."""
    _check(dims, g, tmin)
    best = None
    a, b, c = dims
    for sx in range(1, a + 1):
        for sy in range(1, b + 1):
            sz = math.ceil(tmin / (sx * sy))
            if sz > c:
                continue
            lost = neighbourhood_size_box(dims, (0, 0, 0), (sx, sy, sz), g)
            if best is None or lost < best[0] or (lost == best[0] and sx * sy * sz > best[2]):
                best = (lost, (sx, sy, sz), sx * sy * sz)
    return best


def lower_bound(dims, g, t):
    """The estimate of the module text: how many blocks a test set of t blocks loses at least, itself included."""
    F = (dims[1] * dims[2], dims[0] * dims[2], dims[0] * dims[1])
    if t <= 0:
        return 0.0

    def ok(m):
        p = 1.0
        for Fi, Li in zip(F, dims):
            p *= Fi if Li - g + 1 <= 0 else min(Fi, m + t / (Li - g + 1))
        return p >= t * t * (1 - 1e-12)

    lo, hi = 0.0, float(max(F))
    if ok(0.0) or not ok(hi):
        return float(t)
    for _ in range(80):
        mid = (lo + hi) / 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    return t + g * lo


def exhaustive_min(dims, g):
    """The true least loss for every test size, over all subsets of a small grid (at most 20 blocks)."""
    cells = list(itertools.product(*[range(L) for L in dims]))
    if len(cells) > 20:
        raise ValueError(f"all subsets of {len(cells)} blocks are too many; at most 20 blocks")
    near = [sum(1 << j for j, q in enumerate(cells) if max(abs(p[i] - q[i]) for i in range(3)) <= g) for p in cells]
    reach = [0] * (1 << len(cells))
    best = {}
    for mask in range(1, 1 << len(cells)):
        low = mask & -mask
        reach[mask] = reach[mask ^ low] | near[low.bit_length() - 1]
        t, n = bin(mask).count("1"), bin(reach[mask]).count("1")
        if n < best.get(t, len(cells) + 1):
            best[t] = n
    return best


def plan(dims, g, tmin):
    """The best box found and the estimate for every split with at least tmin test blocks."""
    _check(dims, g, tmin)
    total = dims[0] * dims[1] * dims[2]
    lost, sides, tsize = best_box(dims, g, tmin)
    least = math.ceil(lower_bound(dims, g, tmin) - 1e-6)
    slab = neighbourhood_size_box(dims, (0, 0, 0), (dims[0], dims[1], math.ceil(tmin / (dims[0] * dims[1]))), g)
    return {"dims": list(dims), "guard": g, "tmin": tmin, "blocks": total,
            "best_box": list(sides), "test_blocks": tsize, "lost_best": lost, "train_best": total - lost,
            "lost_z_slab": slab, "train_z_slab": total - slab,
            "lost_at_least": least, "train_at_most": total - least, "gap_blocks": lost - least}


GRIDS = (((2, 3, 3), 1), ((2, 2, 4), 1), ((2, 3, 3), 2))


def selftest(grids=GRIDS):
    """G1: the estimate is never above the true least loss, for every size. G2: no box beats the true least loss."""
    rows, ok, ok2 = [], True, True
    for dims, g in grids:
        ex = exhaustive_min(dims, g)
        for t, n in sorted(ex.items()):
            lb = lower_bound(dims, g, t)
            ok &= n >= math.ceil(lb - 1e-6)
            rows.append({"dims": dims, "g": g, "t": t, "exact": n, "limit": lb})
            box = best_box(dims, g, t)
            ok2 &= box[0] >= ex[box[2]]
    return {"G1": {"rows": rows, "pass": bool(ok)}, "G2": {"pass": bool(ok2)}, "pass": bool(ok and ok2)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.guardsplit", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="a good split and an estimate of the least loss, as JSON")
    p.add_argument("--dims", type=int, nargs=3, required=True, help="blocks along the three axes")
    p.add_argument("--guard", type=int, required=True, help="safety margin in blocks")
    p.add_argument("--tmin", type=int, required=True, help="least number of test blocks")
    s = sub.add_parser("selftest", help="the two checks on small grids")
    s.add_argument("--json", action="store_true", help="print JSON")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        r = selftest()
        print(json.dumps(r, indent=1) if a.json else
              "  ".join(f"{k}: {'PASS' if r[k]['pass'] else 'FAIL'}" for k in ("G1", "G2")))
        return 0 if r["pass"] else 3
    try:
        print(json.dumps(plan(tuple(a.dims), a.guard, a.tmin), indent=1))
    except ValueError as e:
        print(f"guardsplit: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
