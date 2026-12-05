#!/usr/bin/env python3
"""Measurements behind ScrollSim 4.0's "What's new" table, on synthetic scrolls only (no scan data):

- render time of one 32 x 256 x 256 block for the round (affine squash), stadium (crushed, no buckle), crushed and
  folded arms, and of its turn and kollesis truth;
- the map's round trip (output to rolled to output) on 20,000 points;
- sheet thickness: the gradient of the rolled radius (|grad rho|, 1 where sheets keep their thickness) for the affine
  squash (the control: sheets thin along its short axis) against the stadium flattening;
- winding length: a rolled circle's length after the map, over 2 pi rho;
- the turn coordinate's error on the generator's own center surface, and on another seed's (the control).

  python scripts/scrollsim4/measure.py --out docs/evidence/2026-12-04-scrollsim4/measure.json
"""
import argparse
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

BASE = {"shape": [32, 320, 320], "seed": 21, "pitch": 12.0, "thick": 5.0}
KOLLE = {"kolle_every": 400.0, "kolle_len": 120.0, "kolle_glue": 0.8}


def main(argv=None):
    import numpy as np
    from kit import scrollsim2 as s2
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = {"tool": "scripts/scrollsim4/measure.py", "machine": {"cpus": os.cpu_count(), "platform": platform.platform()},
           "base": BASE, "kolle": KOLLE, "arms": {}}
    box = (0, 32, 32, 288, 32, 288)
    rng = np.random.default_rng(0)
    pts = rng.uniform([40, 40, 2], [280, 280, 29], (20000, 3))
    arms = (("round", None, {}), ("stadium", "crushed", {"buckle": 0.0}), ("crushed", "crushed", {}),
            ("folded", "folded", {}))
    for name, preset, extra in arms:
        sc = s2.Scroll2(s2.params(dict(BASE, **KOLLE, **extra), preset=preset))
        arm = {}
        t = time.perf_counter()
        sc.scan_block(*box)
        arm["render_s"] = round(time.perf_counter() - t, 2)
        t = time.perf_counter()
        sc.truth_block(*box, kinds=("turn", "kolle"))
        arm["turn_kolle_truth_s"] = round(time.perf_counter() - t, 2)
        back, _ = sc.forward(sc.rolled(pts))
        arm["round_trip_max_vox"] = float(np.abs(back - pts).max())
        flat = s2.Scroll2(s2.params(dict(BASE, warp=0.0, **extra), preset=preset))      # warp off: the map alone
        g = []
        h = 1e-3
        for ax in (0, 1):
            e = np.zeros(3)
            e[ax] = h
            r1 = np.hypot(*(flat.rolled(pts + e)[:, :2] - flat.center).T)
            r0 = np.hypot(*(flat.rolled(pts - e)[:, :2] - flat.center).T)
            g.append((r1 - r0) / (2 * h))
        gr = np.hypot(*g)
        rho = np.hypot(*(flat.rolled(pts)[:, :2] - flat.center).T)
        inside = (rho > flat.r_inner) & (rho < flat.r_outer)
        arm["grad_rho_q05_50_95"] = [round(float(x), 4) for x in np.percentile(gr[inside], [5, 50, 95])]
        arm["sheet_thickness_kept_share"] = round(float(np.mean(np.abs(gr[inside] - 1) < 0.01)), 4)
        rr = 0.5 * (flat.r_inner + flat.r_outer)
        ph = np.linspace(0, 2 * math.pi, 20001)
        ring = np.stack([flat.center[0] + rr * np.cos(ph), flat.center[1] + rr * np.sin(ph), np.full_like(ph, 9.0)], 1)
        o = flat.forward(ring)[0]
        arm["winding_length_ratio"] = round(float(np.hypot(*np.diff(o[:, :2], axis=0).T).sum() / (2 * math.pi * rr)), 5)
        surf = sc.surface(6.0)
        P, th = surf["P"][surf["valid"]], surf["theta"][surf["valid"]]
        keep = (th > 2 * math.pi) & (th < sc.theta_end - 2 * math.pi)
        w = sc.wind_field(sc.rolled(P[keep]))
        ok = np.isfinite(w)
        arm["turn_error_own_max"] = float(np.abs(w[ok] - th[keep][ok] / (2 * math.pi)).max())
        other = s2.Scroll2(s2.params(dict(BASE, **dict(KOLLE, seed=22), **extra), preset=preset))
        wo = other.wind_field(other.rolled(P[keep]))
        okb = np.isfinite(wo)
        arm["turn_error_other_seed_median"] = round(float(np.median(np.abs(wo[okb] - th[keep][okb] / (2 * math.pi)))), 4)
        arm["crush"] = sc.crush_report()
        res["arms"][name] = arm
        print(name, json.dumps(arm), flush=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
