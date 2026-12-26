"""Draw one mesh's tifxyz grid from three maps side by side: plane, cylinder and kit mesh2tifxyz.

    python scripts/media/mesh2tifxyz_compare.py MESH.obj docs/assets/mesh2tifxyz/side-by-side.png

MESH.obj is the organizers' winding w1 of PHercMANBp (its address is in the sidecar this writes beside the picture).

Surface shape only: no CT, no ink. Top: every cell of each grid, colored by how far its edges are from the grid
step. Bottom: one horizontal cut through the scroll at the same place for all three, the mesh in gray and the grid
on top. The cut is chosen by rule, not by eye: the z with the most doubled nodes of the plane map, and the window
around the median of those nodes.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent.parent)]
import common  # noqa: E402
from kit import mesh2tifxyz as m  # noqa: E402

SEGMENT = "20251217233843-w1_20251217233843496"
SOURCE = ("https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHercMANBp/segments/%s/mesh/intermediate/"
          "%s_original.obj" % (SEGMENT, SEGMENT))
LABEL = "PHercMANBp, winding w1"
META = {
    "label": "Real data render",
    "alt": "Three columns for one mesh. The plane and cylinder grids have black jump marks along their edges and orange "
           "patches of wrong step length; mesh2tifxyz's grid has almost no jumps, some orange at its right edge and a few "
           "round holes. In the cut below, the first two grids leap between layers and the third follows them.",
    "caption": "Real data render: the organizers' mesh of PHercMANBp winding w1 made into a tifxyz grid by a plane "
               "projection, a cylinder projection and mesh2tifxyz. Surface shape only: no CT, no labels, no ink. "
               + common.DATA_CREDIT + ".",
    "license": common.DATA_LICENSE,
    "data": {"scan": "PHercMANBp", "segment": SEGMENT, "volume": "20251216152116", "voxel_size": "2.399 um",
             "labels": "none", "credit": common.DATA_CREDIT},
    "sources": [SOURCE],
}

OK, OFF, JUMP, INK, SOFT, WINDOW = "#cfd6de", "#f47230", "#191919", "#191919", "#666666", 700


def cells(xyz, valid, step):
    """0 no cell, 1 all four edges within 10 percent of the step, 2 an edge outside that, 3 an edge over 3 steps"""
    h = np.linalg.norm(xyz[:, 1:] - xyz[:, :-1], axis=-1) / step
    v = np.linalg.norm(xyz[1:] - xyz[:-1], axis=-1) / step
    e = np.stack([h[:-1], h[1:], v[:, :-1], v[:, 1:]])
    ok = valid[:-1, :-1] & valid[1:, :-1] & valid[:-1, 1:] & valid[1:, 1:]
    out = np.where((np.abs(e - 1) <= 0.10).all(0), 1, 2)
    return np.where(ok, np.where((e > 3).any(0), 3, out), 0)


def cut(tri, z):
    """segments (n, 2, 2) where the triangles (n, 3, 3) cross the height z, and which triangles they came from"""
    d = tri[..., 2] - z
    d[d == 0] = 1e-6
    seg, src = [], []
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):      # the corner a alone on its side
        i = np.nonzero((d[:, a] > 0) != (d[:, b] > 0))[0]
        i = i[(d[i, b] > 0) == (d[i, c] > 0)]
        p = [tri[i, a] + (d[i, a] / (d[i, a] - d[i, q]))[:, None] * (tri[i, q] - tri[i, a]) for q in (b, c)]
        seg.append(np.stack(p, 1)[..., :2])
        src.append(i)
    return np.concatenate(seg), np.concatenate(src)


def grid_tris(xyz, kind):
    i, j = np.nonzero(kind)
    a, b, c, d = xyz[i, j], xyz[i, j + 1], xyz[i + 1, j], xyz[i + 1, j + 1]
    return np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)]), np.tile(kind[i, j], 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mesh")
    ap.add_argument("out")
    ap.add_argument("--step", type=float, default=20)
    a = ap.parse_args()
    V0, F0, UV0 = m.read_obj(a.mesh)
    V, F, _, center, _ = m.prepare(V0, F0, UV0)
    rows = []
    for name in ("plane", "cylinder"):
        UV = m.plain_uv(V, F, name, center)
        if UV is not None:
            hole = m.rasterize(V, F, UV, a.step)
            xyz, valid, info = m.rasterize(V, F, UV, a.step, mode="first")
            rows.append((name + " projection", xyz, valid, info["contested"], valid & ~hole[1]))
    xyz, valid, rec, _ = m.convert_mesh(V, F, step=a.step, center=center, side="keep")
    rows.append(("mesh2tifxyz", xyz, valid, rec["raster"]["contested"], None))

    twice = rows[0][1][rows[0][4]]                          # doubled nodes of the plane map
    if not len(twice):
        raise SystemExit("the plane map doubles no node on this mesh: nothing to compare at a cut")
    zs = np.floor(twice[:, 2] / a.step)
    u, n = np.unique(zs, return_counts=True)
    z = (u[n.argmax()] + 0.5) * a.step
    x0, y0 = np.median(twice[zs == u[n.argmax()]][:, :2], 0)

    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    k = len(rows)
    fig, ax = plt.subplots(2, k, figsize=(4.6 * k, 9.9), facecolor="white",
                           gridspec_kw={"left": .02, "right": .98, "top": .85, "bottom": .10, "hspace": .27, "wspace": .06})
    H, W = max(r[1].shape[0] for r in rows), max(r[1].shape[1] for r in rows)
    mseg, _ = cut(V[F].copy(), z)
    for c, (name, xyz, valid, doubled, _) in enumerate(rows):
        kind = cells(xyz, valid, a.step)
        g = m.grid_metrics(xyz, valid, a.step, mesh=(V, F))
        t = ax[0, c]
        t.imshow(np.ma.masked_equal(kind, 0), cmap=ListedColormap([OK, OFF, OFF]), vmin=1, vmax=3, interpolation="nearest")
        jy, jx = np.nonzero(kind == 3)
        t.plot(jx, jy, "s", ms=2.6, color=JUMP, mew=0)
        h, w = kind.shape
        t.set_xlim(w / 2 - W / 2, w / 2 + W / 2)
        t.set_ylim(h / 2 + H / 2, h / 2 - H / 2)
        left = .02 + (c + .12) * .96 / k
        fig.text(left, .915, name, fontsize=14, fontweight="bold", va="bottom")
        fig.text(left, .872, "%s doubled nodes%s, %s jumps\n%.1f%% of steps right, %.1f%% of mesh covered"
                 % (format(doubled, ","), " (left as holes)" if name == "mesh2tifxyz" else "", format(g["jump_edges"], ","),
                    100 * g["edges_within_10pct"], 100 * g["mesh_covered_share"]), fontsize=10.5, color=SOFT, va="bottom")
        b = ax[1, c]
        b.add_collection(LineCollection(mseg, colors="#b9c0c8", linewidths=5, capstyle="round"))
        tri, tk = grid_tris(xyz, kind)
        seg, src = cut(tri, z)
        for sel, col, lw in ((tk[src] < 3, "#257de0", 1.5), (tk[src] == 3, JUMP, 2.0)):
            b.add_collection(LineCollection(seg[sel], colors=col, linewidths=lw, capstyle="round"))
        b.set_xlim(x0 - WINDOW / 2, x0 + WINDOW / 2)
        b.set_ylim(y0 + WINDOW / 2, y0 - WINDOW / 2)
        b.set_aspect("equal")
        for q in (t, b):
            q.set_xticks([])
            q.set_yticks([])
            for s in q.spines.values():
                s.set_visible(q is b)
                s.set_color("#d5d9de")
    ax[1, 0].plot([x0 - 320, x0 - 220], [y0 + 320] * 2, color=INK, lw=2)
    ax[1, 0].text(x0 - 270, y0 + 305, "100 voxels", ha="center", fontsize=9.5)
    fig.text(.02, .975, "One mesh, three ways to make its tifxyz grid" + ": " + LABEL, fontsize=15.5, va="top")
    fig.legend(handles=[Patch(color=OK, label="all edges within 10% of the grid step"), Patch(color=OFF, label="an edge outside 10%"),
                        Line2D([], [], marker="s", ls="", color=JUMP, label="jump: an edge over 3 steps")],
               loc="center", bbox_to_anchor=(.5, .478), ncol=3, frameon=False, fontsize=10.5)
    fig.legend(handles=[Line2D([], [], color="#b9c0c8", lw=5, label="the mesh"), Line2D([], [], color="#257de0", lw=1.8, label="the grid"),
                        Line2D([], [], color=JUMP, lw=2, label="the grid where it jumps")],
               loc="center", bbox_to_anchor=(.5, .075), ncol=3, frameon=False, fontsize=10.5)
    fig.text(.02, .012, "Top: the whole grid. Bottom: a cut at z = %d, where the plane doubles the most nodes. Surface shape only, no CT and no ink.\n"
             "%s." % (z, common.DATA_CREDIT), fontsize=9.5, color=SOFT, va="bottom")
    common.write_guard(META["label"], a.out, META)
    fig.savefig(a.out, dpi=139, facecolor="white")
    common.size_guard(a.out)
    w, h = common.media_size(Path(a.out))
    common.write_sidecar(Path(a.out).with_suffix(".json"), META, [common.output_record(a.out, w, h, kind="still", format="png")],
                         command="python scripts/media/mesh2tifxyz_compare.py MESH.obj docs/assets/mesh2tifxyz/side-by-side.png",
                         scripts=["common.py", "mesh2tifxyz_compare.py"],
                         inputs=[{"file": SEGMENT + "_original.obj", "sha256": common.sha256(a.mesh)}])


if __name__ == "__main__":
    main()
