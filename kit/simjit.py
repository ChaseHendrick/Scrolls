#!/usr/bin/env python3
"""simjit: optional numba kernels for ScrollSim's measured hot spots, equal bit for bit to the numpy code.

A profile of kit.scrollfast's block render (docs/evidence/2026-12-05-simjit/) put most of a block's time in a few
lookups: the displacement field's trilinear interpolation (scipy map_coordinates, order 1), the bilinear lookups of
the radius, thickness and delamination grids (`_lookup3`, `_bilerp`), the fiber texture lookup (`_tex_at`) and the
coarse bias and cupping fields. This module compiles those loops with numba when it is installed. Each kernel does
the numpy code's arithmetic in the same order, without fast-math, so the results are equal bit for bit (the tests
compare them); kit.scrollfast.FastScroll2 calls them when `enabled()` is true, and falls back to the numpy code
otherwise. Nothing else changes: with numba absent, or KIT_SIM_JIT=0, every render is the numpy render.

    pip install numba              # optional
    KIT_SIM_JIT=0 python ...       # turn the kernels off

    python -m kit.simjit bench [--edge 64] [--repeat 3] [--json]
"""
import argparse
import json
import os
import sys
import time

ENV = "KIT_SIM_JIT"
_K = {}


def available():
    """True when numba imports."""
    try:
        import numba  # noqa: F401
        return True
    except ImportError:
        return False


def enabled(environ=None):
    """True when numba imports and KIT_SIM_JIT is not 0."""
    env = os.environ if environ is None else environ
    return env.get(ENV, "1") != "0" and available()


def _build():
    """Compile the kernels once per process (numba's own cache keeps them on disk between runs)."""
    if _K:
        return _K
    import numpy as np
    from numba import njit, prange  # noqa: F401

    @njit(cache=True)
    def bilerp(g, fi, fj):
        n0, n1 = g.shape
        hi0, hi1 = n0 - 1.000001, n1 - 1.000001
        gf = g.ravel()
        out = np.empty(fi.shape[0])
        for p in range(fi.shape[0]):
            a0 = min(max(fi[p], 0.0), hi0)
            b0 = min(max(fj[p], 0.0), hi1)
            i0 = np.int64(a0)
            j0 = np.int64(b0)
            a = a0 - i0
            b = b0 - j0
            k = i0 * n1 + j0
            out[p] = (1 - a) * ((1 - b) * gf[k] + b * gf[k + 1]) + a * ((1 - b) * gf[k + n1] + b * gf[k + n1 + 1])
        return out

    @njit(cache=True)
    def lookup3(g1, g2, g3, fi, fj):
        n0, n1 = g1.shape
        hi0, hi1 = n0 - 1.000001, n1 - 1.000001
        f1, f2, f3 = g1.ravel(), g2.ravel(), g3.ravel()
        N = fi.shape[0]
        o1, o2, o3 = np.empty(N), np.empty(N), np.empty(N)
        for p in range(N):
            a0 = min(max(fi[p], 0.0), hi0)
            b0 = min(max(fj[p], 0.0), hi1)
            i0 = np.int64(a0)
            j0 = np.int64(b0)
            a = a0 - i0
            b = b0 - j0
            k = i0 * n1 + j0
            o1[p] = (1 - a) * ((1 - b) * f1[k] + b * f1[k + 1]) + a * ((1 - b) * f1[k + n1] + b * f1[k + n1 + 1])
            o2[p] = (1 - a) * ((1 - b) * f2[k] + b * f2[k + 1]) + a * ((1 - b) * f2[k + n1] + b * f2[k + n1 + 1])
            o3[p] = (1 - a) * ((1 - b) * f3[k] + b * f3[k + 1]) + a * ((1 - b) * f3[k + n1] + b * f3[k + n1 + 1])
        return o1, o2, o3

    @njit(cache=True)
    def trilinear(g, cz, cy, cx):
        # scipy.ndimage.map_coordinates(g, (cz, cy, cx), order=1, mode="nearest"): the same weights, corner order
        # (last axis fastest) and products, so the same bits
        Z, Y, X = g.shape
        out = np.empty(cz.shape[0])
        for p in range(cz.shape[0]):
            sz, sy, sx = np.floor(cz[p]), np.floor(cy[p]), np.floor(cx[p])
            tz, ty, tx = cz[p] - sz, cy[p] - sy, cx[p] - sx
            iz0, iy0, ix0 = np.int64(sz), np.int64(sy), np.int64(sx)
            t = 0.0
            for a in range(2):
                iz = min(max(iz0 + a, 0), Z - 1)
                wz = tz if a else 1.0 - tz
                for b in range(2):
                    iy = min(max(iy0 + b, 0), Y - 1)
                    wy = ty if b else 1.0 - ty
                    for c in range(2):
                        ix = min(max(ix0 + c, 0), X - 1)
                        wx = tx if c else 1.0 - tx
                        coeff = g[iz, iy, ix]
                        coeff *= wz
                        coeff *= wy
                        coeff *= wx
                        t += coeff
            out[p] = t
        return out

    @njit(cache=True)
    def tex_at(a, z, s):
        H, W = a.shape
        out = np.empty(z.shape[0], a.dtype)
        for p in range(z.shape[0]):
            i = np.int64(np.rint(z[p])) % H
            j = np.int64(np.rint(s[p])) % W
            out[p] = a[i, j]
        return out

    _K.update(bilerp=bilerp, lookup3=lookup3, trilinear=trilinear, tex_at=tex_at)
    return _K


def kernels():
    """The compiled kernels (dict: bilerp, lookup3, trilinear, tex_at), or None when `enabled()` is false."""
    return _build() if enabled() else None


def bench(edge=64, repeat=3, progress=None):
    """Time one block of edge EDGE through FastScroll2 with the kernels and without (best of REPEAT each, after a
    warm-up), on the default smoke-sized scroll widened to hold the block; check both CTs and labels are equal."""
    import numpy as np
    from .scrollfast import FastScroll2
    from .scrollsim2 import SimError
    if not available():
        raise SimError("bench needs numba (pip install numba)")
    e = int(edge)
    over = {"shape": [max(64, e), max(320, 2 * e + 64), max(320, 2 * e + 64)], "seed": 3}
    box = (0, e, 64, 64 + e, 64, 64 + e)
    res = {}
    outs = {}
    for name, flag in (("numpy", "0"), ("numba", "1")):
        old = os.environ.get(ENV)
        os.environ[ENV] = flag
        try:
            sc = FastScroll2(dict(over))
            sc.prepare()
            sc.textures()
            sc.scan_block(0, 8, 100, 116, 100, 116)          # warm-up: compile, fill caches
            best = None
            for _ in range(int(repeat)):
                t = time.time()
                outs[name] = sc.scan_block(*box, with_ink=True)
                dt = time.time() - t
                best = dt if best is None else min(best, dt)
            res[name + "_s"] = round(best, 3)
            if progress:
                progress(f"{name}: {best:.3f} s")
        finally:
            if old is None:
                os.environ.pop(ENV, None)
            else:
                os.environ[ENV] = old
    same = all(np.array_equal(np.asarray(a), np.asarray(b)) for a, b in zip(outs["numpy"], outs["numba"]))
    return {"tool": "kit.simjit bench", "edge": e, "repeat": int(repeat), "box": list(box), "params": over,
            "numpy_s": res["numpy_s"], "numba_s": res["numba_s"],
            "speedup": round(res["numpy_s"] / res["numba_s"], 3), "bit_exact": bool(same),
            "cpus": os.cpu_count()}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.simjit", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bench", help="time one block with and without the kernels and check they agree")
    b.add_argument("--edge", type=int, default=64)
    b.add_argument("--repeat", type=int, default=3)
    b.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from .scrollsim2 import SimError
    try:
        r = bench(a.edge, a.repeat, progress=None if a.json else print)
    except SimError as e:
        print(f"simjit: {e}")
        return 2
    if a.json:
        print(json.dumps(r))
    else:
        print(f"block {r['edge']}^3: numpy {r['numpy_s']} s, numba {r['numba_s']} s, {r['speedup']}x, "
              f"bit exact {r['bit_exact']}")
    return 0 if r["bit_exact"] else 1


if __name__ == "__main__":
    sys.exit(main())
