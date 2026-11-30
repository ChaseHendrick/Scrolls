"""Agreement of two AFV fiber files inside one box: how much of each one's fibre length lies near the other's.

  python3 afv_compare.py REF.afv OURS.afv --box X0 X1 Y0 Y1 Z0 Z1 [--margin 48] [--dist 2 4] [--json OUT]

Both files are read through their block R-tree; every polyline is resampled at 0.5 native voxels and only samples
inside the box shrunk by --margin are scored, so fibres cut by the box faces count the same in both. For each family
(V, H) and distance d: recall is the share of REF's samples with an OURS sample of the same family within d voxels,
precision the share of OURS's samples with a REF sample within d. A pipeline check between runs of one model, not an
accuracy measure: neither file is ground truth.
"""
import argparse
import json
import sqlite3
import sys

import numpy as np


def samples(path, box, step=0.5):
    """{family: ((N, 3) xyz samples, (N,) voxel length each sample stands for)} of every fibre with a block touching
    the box. Samples are at most `step` apart; the weights make lengths and shares independent of point spacing."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    x0, x1, y0, y1, z0, z1 = box
    q = ("SELECT b.points, f.family FROM block_bounds r JOIN blocks b ON b.id = r.id JOIN fibers f ON f.id = b.fiber_id "
         "WHERE r.max_x >= ? AND r.min_x <= ? AND r.max_y >= ? AND r.min_y <= ? AND r.max_z >= ? AND r.min_z <= ?")
    out = {"V": [], "H": []}
    for blob, fam in db.execute(q, (x0, x1, y0, y1, z0, z1)):
        p = np.frombuffer(blob, "<f8").reshape(-1, 3)
        seg = np.diff(p, axis=0)
        L = np.linalg.norm(seg, axis=1)
        n = np.maximum(1, np.ceil(L / step).astype(int))
        pts = [p[:-1][i] + seg[i] * (np.arange(n[i])[:, None] / n[i]) for i in range(len(seg))]
        if pts:
            out[fam].append((np.concatenate(pts), np.repeat(L / n, n)))
    db.close()
    return {k: ((np.concatenate([a for a, _ in v]), np.concatenate([w for _, w in v])) if v
                else (np.zeros((0, 3)), np.zeros(0))) for k, v in out.items()}


def inside(pw, box, margin):
    p, w = pw
    x0, x1, y0, y1, z0, z1 = box
    lo = np.array([x0, y0, z0]) + margin
    hi = np.array([x1, y1, z1]) - margin
    m = ((p >= lo) & (p < hi)).all(1)
    return p[m], w[m]


def compare(ref, ours, box, margin, dists):
    from scipy.spatial import cKDTree
    a, b = samples(ref, box), samples(ours, box)
    res = {"box_xyz": list(box), "margin": margin, "families": {}}
    for fam in ("V", "H"):
        (ra, wa), (rb, wb) = inside(a[fam], box, margin), inside(b[fam], box, margin)
        row = {"ref_voxels_inside": round(float(wa.sum()), 1), "ours_voxels_inside": round(float(wb.sum()), 1)}
        if len(ra) and len(rb):
            da = cKDTree(b[fam][0]).query(ra, k=1)[0]
            db = cKDTree(a[fam][0]).query(rb, k=1)[0]
            for d in dists:
                row[f"recall@{d}"] = round(float(wa[da <= d].sum() / wa.sum()), 4)
                row[f"precision@{d}"] = round(float(wb[db <= d].sum() / wb.sum()), 4)
        res["families"][fam] = row
    res["note"] = "lengths in native voxels; shares weighted by length"
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("ref")
    p.add_argument("ours")
    p.add_argument("--box", type=float, nargs=6, required=True, metavar=("X0", "X1", "Y0", "Y1", "Z0", "Z1"))
    p.add_argument("--margin", type=float, default=48)
    p.add_argument("--dist", type=float, nargs="+", default=[2, 4])
    p.add_argument("--json")
    a = p.parse_args(argv)
    res = compare(a.ref, a.ours, a.box, a.margin, a.dist)
    if a.json:
        open(a.json, "w").write(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
