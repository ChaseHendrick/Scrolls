#!/usr/bin/env python3
"""Count the places where a traced sheet of a rolled scroll slid onto its neighbor. One file, numpy and scipy only.

    python3 jumpcount.py count FILE.npz [--side 256] [--json]
    python3 jumpcount.py example [--out FILE.npz] [--json]      a small made-up roll with one jump and one hole

FILE.npz holds the found sheets and a reference that you trust, all in voxels, in one axis order, in one cube whose
first voxel is 0:

    points  (K, A, B, 3)           K found pieces, each a grid of points about 1 voxel apart
    mask    (K, A, B)              true where a point of the piece exists
    V       (R, ROWS, COLS, 3)     R reference sheets, one after the other as they lie, a vertex about every 4 voxels
    N       (R, ROWS, COLS, 3)     unit normals of the reference sheets at these vertices
    side    one whole number       optional: side of the cube in voxels (256 if it is missing)

Each piece gets a home, the reference sheet that most of it lies on. Every reference vertex then asks where the pieces
at home on its sheet went:

    0 RIGHT   here
    1 JUMP    on the next reference sheet, or a loose piece there has the shape of the gap here
    2 DOUBT   between two reference sheets: a sheet on its way over, or the reference is wrong here
    3 HOLE    nowhere within one and a half sheet spacings
   -1         not scored: within 8 voxels of a face of the cube

One counted jump is one connected group of JUMP vertices on one reference sheet. What the count is worth, and what it
cannot see, stands in docs/tools/jumpcount.md. Exit codes: 0 counted; 1 the example went wrong; 2 input refused, no count given.
"""
import argparse
import json
import sys
import zipfile
import zlib

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

# ------------------------------------------------------------------ the tested counter, unchanged

RIGHT, JUMP, DOUBT, HOLE = 0, 1, 2, 3
NEAR = 0.35          # share of the local sheet spacing within which a point counts as on a reference sheet
FIT, RIM = 0.7, 0.7  # a slid piece: share of it over missing surface, share of its rim that is found
BAND = 4             # vertices the empty band between a slid piece and its gap may be wide: breaks to about 16 voxels
LATERAL = 1.0        # voxels from the normal line
MARGIN = 8


def _offset(tree, v, n, q):
    """Signed distance of points q from one reference sheet, along the normal of its nearest vertex."""
    k = tree.query(q)[1]
    return ((q - v[k]) * n[k]).sum(1)


def _spacing(trees, V, N, r, m):
    """Half the distance between the sheets on both sides of r, which stays right when r itself is moved; at the first
    and last reference sheet the one gap there is."""
    gaps = [np.abs(_offset(trees[j], V[j], N[j], m)) for j in (r - 1, r + 1) if 0 <= j < len(trees)]
    return np.mean(gaps, axis=0)


def homes(points, mask, V, N, trees, side=256, step=6):
    """{found sheet: its reference sheet}: the one most of its points lie on; none when fewer than half do."""
    out = {}
    for s in range(len(points)):
        p = points[s][mask[s]]
        p = p[((p >= MARGIN) & (p <= side - 1 - MARGIN)).all(1)][::step * step + 1]
        if len(p) < 8:
            continue
        d = np.stack([np.abs(_offset(t, V[r], N[r], p)) for r, t in enumerate(trees)])
        best = d.argmin(0)
        gap = np.empty(len(p))
        for r in np.unique(best):                          # the mesh's own spacing: a sheet past the last one has no home
            gap[best == r] = _spacing(trees, V, N, r, V[r][trees[r].query(p[best == r])[1]])
        on = best[d.min(0) <= NEAR * gap]
        if len(on) >= 0.5 * len(p):
            out[s] = int(np.bincount(on).argmax())
    return out


def _slid(pieces, V, N, tree, m, gap, grid, lost, shape):
    """Vertices of one reference sheet whose own surface slid, as a loose piece, onto the next sheet (V, tree).

    A slid piece fits its gap: most of it lies over missing surface (FIT), it doubles what is found on the next sheet,
    and found surface runs around it (RIM), after an empty band of one width where both edges are frayed. A stray
    second copy over a hairline break or inside a larger hole mostly does not; one that fills its hole cannot be told."""
    at = tree.query(m)[1]
    foot, normal = V[at], N[at]
    cover = np.zeros((len(pieces), len(m)), bool)
    for c, p in zip(cover, pieces):                        # above the vertex, not beside it: a rim that reads one vertex
        d, k = p.query(foot, distance_upper_bound=LATERAL + NEAR * gap.max())     # too wide spoils the fit of a small piece
        hit = np.isfinite(d)
        q = p.data[k[hit]] - foot[hit]
        up = (q * normal[hit]).sum(1)
        c[hit] = (np.abs(up) <= NEAR * gap[hit]) & (np.sqrt(np.maximum((q * q).sum(1) - up * up, 0)) <= LATERAL)
    twice = cover.sum(0) >= 2
    out = np.zeros(len(m), bool)
    scored = np.zeros(shape, bool)
    scored.flat[grid] = True
    for c in cover:
        if c.sum() < 4 or (c & twice).sum() < 0.5 * c.sum() or (c & lost).sum() < FIT * c.sum():
            continue
        f = np.zeros(shape, bool)
        f.flat[grid[c]] = True
        for _ in range(BAND + 1):                          # the empty band round the piece has one width, zero to BAND
            wide = ndi.binary_dilation(f, np.ones((3, 3)))
            inside, ring = f.ravel()[grid], (wide & ~f & scored).ravel()[grid]
            if (inside & lost).sum() >= FIT * inside.sum() and ring.any() and (ring & ~lost).sum() >= RIM * ring.sum():
                out |= inside & lost
                break
            f = wide & scored
    return out


def follow(points, mask, V, N, side=256):
    """(classes, offset of the own sheet) for reference sheets V, normals N, both (R, rows, cols, 3); points (K, a, b, 3)."""
    shape = V.shape[:3]
    V, N = V.reshape(shape[0], -1, 3), N.reshape(shape[0], -1, 3)
    trees = [cKDTree(v) for v in V]
    home = homes(points, mask, V, N, trees, side)
    pieces = {r: [cKDTree(points[s][mask[s]]) for s, h in home.items() if h == r] for r in range(len(V))}
    cls, off = np.full(V.shape[:2], -1), np.full(V.shape[:2], np.nan)
    for r in range(len(V)):
        ok = np.flatnonzero(((V[r] >= MARGIN) & (V[r] <= side - 1 - MARGIN)).all(1))
        cls[r, ok] = HOLE
        own = [points[s][mask[s]] for s, h in home.items() if h == r]
        if not own or not len(ok):
            continue
        own = np.concatenate(own)
        m, n = V[r, ok], N[r, ok]
        gap = _spacing(trees, V, N, r, m)
        tree = cKDTree(own)
        t = np.arange(0, 1.5 * gap.max() + 0.5, 0.5)
        t = np.unique(np.concatenate([-t, t]))
        t = t[np.argsort(np.abs(t), kind="stable")]
        left, at = np.arange(len(ok)), np.full(len(ok), np.nan)
        for u in t:                                        # outward from the vertex: the nearest own point wins
            left = left[np.abs(u) <= 1.5 * gap[left]]
            if not len(left):
                break
            d, k = tree.query(m[left] + u * n[left], distance_upper_bound=LATERAL)
            hit = np.isfinite(d)
            at[left[hit]] = ((own[k[hit]] - m[left[hit]]) * n[left[hit]]).sum(1)
            left = left[~hit]
        seen = np.flatnonzero(np.isfinite(at))
        q = m[seen] + at[seen, None] * n[seen]
        g = gap[seen]
        other = np.full(len(seen), np.inf)
        for j in (r - 1, r + 1):
            if 0 <= j < len(V):
                other = np.minimum(other, np.abs(_offset(trees[j], V[j], N[j], q)))
            else:                                          # no reference beyond the last sheet: one spacing further
                inner = _offset(trees[2 * r - j], V[2 * r - j], N[2 * r - j], m[seen])
                other = np.minimum(other, np.abs(at[seen] - np.sign(inner) * g))
        a = np.abs(at[seen])
        c = np.where((a <= NEAR * g), RIGHT, np.where(other <= NEAR * g, JUMP, DOUBT))
        cls[r, ok[seen]] = c
        off[r, ok[seen]] = at[seen]
        lost = ~np.isfinite(at)
        for j in (r - 1, r + 1):
            if 0 <= j < len(V) and lost.any() and len(pieces[j]) > 1:
                cls[r, ok[_slid(pieces[j], V[j], N[j], trees[j], m, gap, ok, lost, shape[1:])]] = JUMP
    return cls.reshape(shape), off.reshape(shape)


STEP = 4                 # voxels between two reference vertices in the test


def events(flag):
    """One counted jump = one 8-connected group of flagged vertices on one reference sheet: [(sheet, (n, 2) zx)]."""
    out = []
    for k, f in enumerate(flag):
        lab, n = ndi.label(f, np.ones((3, 3)))
        out += [(k, np.argwhere(lab == i + 1) * STEP) for i in range(n)]
    return out


# ------------------------------------------------------------------ refusals: no count is better than a comforting zero

TEST = {"on": "30 made-up crops, no real surface", "found": 0.84, "invented_per_crop": 0.03}
WORTH = ("Tested on made-up crops only: it found 0.84 of the jumps between inner sheets and invented 0.03 a crop in the "
         "worst of the three sets that had a bar. Traded pieces, doubled surface or a wrong reference give more, one "
         "jump can show as two places, and a slide that takes more than half of a piece can count as none, so read the "
         "count as rough.")


class Refused(ValueError):
    """The input cannot be counted. `code` names the check."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def check_types(d):
    for k in ("points", "V", "N"):
        if d[k].dtype.kind not in "fiu":
            raise Refused("types", f"{k} must hold plain numbers, not {d[k].dtype}")
    if d["mask"].dtype.kind not in "biu" or (d["mask"].dtype.kind != "b" and not np.isin(d["mask"], (0, 1)).all()):
        raise Refused("types", "mask must hold true and false, or 0 and 1")


def check_shapes(d):
    p, m, v, n = (d[k].shape for k in ("points", "mask", "V", "N"))
    if len(p) != 4 or p[-1] != 3:
        raise Refused("shapes", f"points must be (pieces, a, b, 3), not {p}")
    if m != p[:3]:
        raise Refused("shapes", f"mask must be {p[:3]} like points, not {m}")
    if len(v) != 4 or v[-1] != 3 or min(v[1:3]) < 4:
        raise Refused("shapes", f"V must be (sheets, rows, columns, 3) with at least 4 rows and columns, not {v}")
    if n != v:
        raise Refused("shapes", f"N must be {v} like V, not {n}")


def check_sheets(d):
    if len(d["V"]) < 2:
        raise Refused("sheets", f"the reference has {len(d['V'])} sheet; a jump needs at least two to go between")


def check_empty(d):
    if not d["mask"].any():
        raise Refused("empty", "mask selects no point: nothing was found, so nothing can be counted")


def check_finite(d):
    good = np.isfinite(d["points"][d["mask"].astype(bool)]).all(-1)
    if not good.any():
        raise Refused("finite", "no point under the mask is finite")
    if not good.all():
        raise Refused("finite", f"{int((~good).sum())} points under the mask are NaN or infinite: take them out of it")
    for k in ("V", "N"):
        bad = ~np.isfinite(d[k]).all(-1)
        if bad.any():
            raise Refused("finite", f"{int(bad.sum())} vertices of {k} are NaN or infinite; cut the reference to a full grid")


def check_units(d):
    far = np.abs(np.linalg.norm(d["N"], axis=-1) - 1)
    if far.max() > 0.01:
        raise Refused("units", f"{int((far > 0.01).sum())} normals in N do not have length 1")


def check_frame(d):
    lo, hi = d["V"].min((0, 1, 2)), d["V"].max((0, 1, 2))
    share = ((d["V"] >= MARGIN) & (d["V"] <= d["side"] - 1 - MARGIN)).all(-1).mean()
    if share < 0.25:
        raise Refused("frame", f"only {share:.0%} of the reference lies in the cube, {MARGIN} voxels or more from its faces, "
                      f"too little to score; V runs from {lo.round(1).tolist()} to {hi.round(1).tolist()}. Coordinates must "
                      "be voxels that start at 0 in the cube's corner")


def check_step(d):
    for name, axis in (("rows", 1), ("columns", 2)):
        s = float(np.median(np.linalg.norm(np.diff(d["V"], axis=axis), axis=-1)))
        if not 3 <= s <= 5:
            raise Refused("step", f"neighboring {name} of V lie {s:.2f} voxels apart; the rule was tested at 4 and its "
                          "widths are counted in vertices: resample the reference to 4 (3 to 5 is taken)")


def check_density(d):
    """A point must lie within 1 voxel of a vertex's normal line, so a thin grid of points would read as holes."""
    sparse = total = 0
    for p, m in zip(d["points"], d["mask"].astype(bool)):
        q = p[m]
        if len(q) >= 30:
            total += len(q)
            near = cKDTree(q).query(q[::max(1, len(q) // 300)], k=5)[0][:, 4]
            sparse += len(q) * (np.median(near) > 1.4)
    if sparse > 0.1 * total:
        raise Refused("density", "the found points lie more than 1.4 voxels apart; they must lie about 1 voxel apart in both "
                      "directions, or found surface reads as holes")


def check_axes(d):
    for r, (v, n) in enumerate(zip(d["V"], d["N"])):
        c = np.cross(np.gradient(v, axis=0), np.gradient(v, axis=1))
        size = np.linalg.norm(c, axis=-1)
        along = np.abs((c * n).sum(-1)) / np.maximum(size, 1e-12)
        if np.median(along) < 0.8:
            raise Refused("axes", f"the normals of reference sheet {r} do not stand on the surface that V describes: V and N "
                          "must have the same axis order")


def check_order(d):
    """Sheets must be stacked as they lie: each inner sheet has one neighbor on either side of it."""
    V = [v.reshape(-1, 3) for v in d["V"]]
    trees = [cKDTree(v) for v in V]
    for r in range(len(V)):
        q, n = V[r][::7], d["N"][r].reshape(-1, 3)[::7]
        to = {j: V[j][trees[j].query(q)[1]] - q for j in (r - 1, r + 1) if 0 <= j < len(V)}
        for j, t in to.items():
            gap = float(np.median(np.linalg.norm(t, axis=1)))
            if gap < 3:
                raise Refused("order", f"reference sheets {r} and {j} lie {gap:.1f} voxels apart: the same sheet twice, or "
                              "sheets too tight for this rule")
        if len(to) == 2 and np.mean((to[r - 1] * n).sum(1) * (to[r + 1] * n).sum(1) < 0) < 0.5:
            raise Refused("order", f"reference sheet {r} does not lie between sheets {r - 1} and {r + 1}: V must hold the "
                          "sheets in the order in which they lie")


def check_seen(d, cls):
    s = cls[cls >= 0]
    seen = float((s != HOLE).mean())
    if seen < 0.5:
        raise Refused("seen", f"found sheets were met at only {seen:.0%} of the scored reference, so a count would say "
                      "little. Too little was found, or the reference lies beside the sheets, or points and V differ in "
                      "axis order, origin or scale")


def check_doubt(d, cls):
    s = cls[cls >= 0]
    doubt = float((s == DOUBT).mean())
    if doubt > 0.10:                                       # the test never had more than 0.039
        raise Refused("doubt", f"at {doubt:.0%} of the scored reference the found sheets lie between reference sheets: the "
                      "reference does not follow the surface well enough to count against it, or points and V differ in "
                      "axis order, origin or scale")


BEFORE = [check_types, check_shapes, check_sheets, check_empty, check_finite, check_units, check_frame, check_step,
          check_density, check_axes, check_order]
AFTER = [check_seen, check_doubt]


# ------------------------------------------------------------------ count


def count(points, mask, V, N, side=256):
    """Check, class and count. Returns a dictionary of plain numbers; raises Refused when a check fails."""
    number = isinstance(side, (int, float, np.integer, np.floating)) and not isinstance(side, bool) and np.isfinite(side)
    if not number or int(side) != side or side < 4 * MARGIN:
        raise Refused("side", f"side must be a whole number of voxels, at least {4 * MARGIN}, not {side}")
    try:
        d = {k: np.asarray(v) for k, v in (("points", points), ("mask", mask), ("V", V), ("N", N))} | {"side": int(side)}
    except ValueError as err:
        raise Refused("shapes", f"points, mask, V and N must be full arrays: {err}") from None
    for k in ("points", "V", "N"):
        if d[k].dtype.kind in "iu":                        # a difference of unsigned numbers wraps round
            d[k] = d[k].astype(float)
    for check in BEFORE:
        check(d)
    P, M, V, N = d["points"].astype(float), d["mask"].astype(bool), d["V"].astype(float), d["N"].astype(float)
    cls = follow(P, M, V, N, side=d["side"])[0]
    for check in AFTER:
        check(d, cls)
    return report(cls, M, V, N, d["side"])


def report(cls, M, V, N, side):
    R, places, notes = len(V), [], []
    for r, q in events(cls == JUMP):
        q = q // STEP
        c = q[np.argmin(((q - q.mean(0)) ** 2).sum(1))]
        places.append({"sheet": int(r), "vertices": len(q), "row": int(c[0]), "column": int(c[1]),
                       "at": [round(float(x), 1) for x in V[r][tuple(c)]]})
    s = cls[cls >= 0]
    share = {k: float((s == v).mean()) for k, v in (("right", RIGHT), ("jump", JUMP), ("doubt", DOUBT), ("hole", HOLE))}
    scored = float((cls >= 0).mean())
    blind = [r for r in range(R) if not (cls[r] >= 0).any() or (cls[r][cls[r] >= 0] == HOLE).all()]
    trees = [cKDTree(v.reshape(-1, 3)) for v in V]
    gaps = [trees[r + 1].query(V[r].reshape(-1, 3)[::7])[0] for r in range(R - 1)]
    gap = float(np.median(np.concatenate(gaps)))
    wide = [r for r, g in enumerate(gaps) if R > 2 and np.median(g) > 1.6 * np.median([np.median(h) for h in gaps])]
    size = M.sum((1, 2))
    small = int(((size > 0) & (size < 300)).sum())
    if blind:
        notes.append(f"Nothing was scored or met on reference sheets {blind}: a jump there would not show.")
    if scored < 0.75:
        notes.append(f"Only {scored:.0%} of the reference lies inside the cube and was scored.")
    if share["hole"] > 0.25:
        notes.append("There are more holes than in the test (at most 0.21 of the surface). Breaks wider than about 16 voxels "
                     "hide jumps.")
    if share["doubt"] > 0.01:
        notes.append("Part of the reference may be wrong (see doubt). Beside wrong reference the test saw 1.7 false jumps a "
                     "crop, most of them one vertex small.")
    if wide:
        notes.append("A reference sheet may be missing after sheet " + ", ".join(map(str, wide)) + ": the next one lies much "
                     "further away than the others. A jump onto a missing sheet reads as a hole.")
    if small:
        notes.append(f"{small} found pieces have fewer than about 300 points; such pieces may be ignored.")
    if not 10 <= gap <= 18:
        notes.append(f"The sheets lie {gap:.1f} voxels apart; the test had 10 to 18, and down to 6 in pressed places.")
    if side != 256:
        notes.append("The test used cubes of 256 voxels: its number of false jumps is for one such cube.")
    return {"jumps": len(places), "places": places, "share": {k: round(v, 4) for k, v in share.items()},
            "scored_vertices": len(s), "scored_share": round(scored, 4), "reference_sheets": R, "sheets_not_seen": blind,
            "sheet_spacing": round(gap, 1), "side": side, "notes": notes, "test": TEST, "worth": WORTH}


def text(r):
    out = [f"{r['jumps']} jump{'' if r['jumps'] == 1 else 's'} counted on {r['reference_sheets']} reference sheets"]
    for p in r["places"]:
        out.append(f"  sheet {p['sheet']}, {p['vertices']} vertices about row {p['row']}, column {p['column']}, "
                   f"voxel {p['at']}")
    s = r["share"]
    out += [f"Scored {r['scored_vertices']} vertices: right {s['right']:.3f}, jump {s['jump']:.3f}, doubt {s['doubt']:.3f}, "
            f"hole {s['hole']:.3f}", WORTH]
    return "\n".join(out + [f"Note: {n}" for n in r["notes"]])


def read(path, side=None):
    try:
        with np.load(path, allow_pickle=False) as z:
            gone = [k for k in ("points", "mask", "V", "N") if k not in z.files]
            if gone:
                raise Refused("file", f"{path} has no array named {', '.join(gone)}")
            d = {k: z[k] for k in ("points", "mask", "V", "N")}
            own = z["side"] if "side" in z.files else np.array(256)
    except Refused:
        raise
    except (OSError, ValueError, TypeError, AttributeError, EOFError, NotImplementedError, RuntimeError,
            zipfile.BadZipFile, zlib.error) as err:
        raise Refused("file", f"cannot read {path} as an .npz file of plain arrays: {err}") from None
    if side is None:
        if own.size != 1 or own.dtype.kind not in "iu":
            raise Refused("side", "side in the file must be one whole number")
        side = int(own.reshape(-1)[0])
    return d | {"side": side}


# ------------------------------------------------------------------ the example: all made up


def roll(side=128, pitch=12.0, seed=1):
    """Heights y[sheet, z, x] of a made-up spiral roll in a cube, its axis far below the cube, with a slow wave along z."""
    z, x = np.meshgrid(np.arange(side, dtype=float), np.arange(side, dtype=float), indexing="ij")
    depth, across = 1.5 * side, x - side / 2
    H = []
    for k in range(-2, int(side / pitch) + 3):
        y = np.full(x.shape, depth + k * pitch)
        for _ in range(30):                                # the spiral r = depth + pitch * (k + angle / turn), solved for y
            r = depth + pitch * (k + np.arctan2(across, y) / (2 * np.pi)) + 1.5 * np.sin(z / 20 + seed)
            y = np.sqrt(r * r - across * across)
        H.append(y - depth)
    return np.stack(H)


def grid(H):
    """Points (z, y, x) of sheets given as heights, and their unit normals."""
    z, x = np.meshgrid(np.arange(H.shape[1], dtype=float), np.arange(H.shape[2], dtype=float), indexing="ij")
    P = np.stack([np.broadcast_to(z, H.shape), H, np.broadcast_to(x, H.shape)], -1)
    n = np.stack([np.gradient(H, axis=1), -np.ones_like(H), np.gradient(H, axis=2)], -1)
    return P, n / np.linalg.norm(n, axis=-1, keepdims=True)


def example(side=128, seed=1):
    """(input arrays, plants): a made-up roll, one piece of a sheet slid onto the next sheet, one round hole."""
    rng = np.random.default_rng(seed)
    H = roll(side, seed=seed)
    P, N = grid(H)
    inside = [k for k in range(len(H)) if H[k].min() >= MARGIN and H[k].max() <= side - 1 - MARGIN]
    V, N = P[inside][:, ::STEP, ::STEP], N[inside][:, ::STEP, ::STEP]
    M = (H >= 0) & (H <= side - 1)
    found = P.copy()
    found[..., 1] += rng.normal(0, 0.2, H.shape)           # a found sheet is never exact
    z, x = np.mgrid[:side, :side]
    i, j = len(inside) // 2, len(inside) // 2 - 2
    a, b = side * 3 // 8, side * 3 // 8 + 48
    block = (z >= a) & (z < b) & (x >= a) & (x < b)
    core = (z >= a + 6) & (z < b - 6) & (x >= a + 6) & (x < b - 6)     # 6 voxels are lost on each side of the break
    M[inside[i]] &= ~block
    slid = found[inside[i] + 1][None] + [0, 0.3, 0]
    M[inside[j]] &= (z - side / 2) ** 2 + (x - side / 2) ** 2 > 20 ** 2
    points, mask = np.concatenate([found, slid]), np.concatenate([M, core[None]])
    order = rng.permutation(len(points))                   # the counter is not told which piece belongs where
    return ({"points": points[order], "mask": mask[order], "V": V, "N": N, "side": side},
            {"jump_on_sheet": i, "hole_in_sheet": j, "block": [a, b]})


def check_example(r, plant):
    """True when exactly the planted jump was counted, at its place, and the planted hole was not."""
    a, b = plant["block"]
    return (r["jumps"] == 1 and r["places"][0]["sheet"] == plant["jump_on_sheet"]
            and all(a <= r["places"][0]["at"][k] < b for k in (0, 2)) and r["share"]["hole"] > 0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("count", help="count the jumps in an .npz file")
    c.add_argument("file", help="arrays points, mask, V, N and optionally side; see the top of this file")
    c.add_argument("--side", type=int, help="side of the cube in voxels (default: the file's own, else 256)")
    e = sub.add_parser("example", help="make a small made-up roll, plant a jump and a hole, count")
    e.add_argument("--out", help="also write the made-up input to this .npz file")
    for s in (c, e):
        s.add_argument("--json", action="store_true", help="print JSON")
    a = p.parse_args(argv)
    try:
        if a.cmd == "count":
            r = count(**read(a.file, a.side))
            print(json.dumps(r, indent=1, allow_nan=False) if a.json else text(r))
            return 0
        d, plant = example()
        if a.out:
            try:
                np.savez_compressed(a.out, **d)
            except OSError as err:
                raise Refused("file", f"cannot write {a.out}: {err}") from None
        r = count(**d)
    except Refused as err:
        if a.json:
            print(json.dumps({"jumps": None, "refused": err.code, "why": str(err)}))
        print(f"jumpcount: refused, no count: {err}", file=sys.stderr)
        return 2
    good = check_example(r, plant)
    if a.json:
        print(json.dumps(r | {"planted": plant, "as_planted": good}, indent=1, allow_nan=False))
    else:
        print(f"Made-up roll: one piece of sheet {plant['jump_on_sheet']} was slid onto sheet {plant['jump_on_sheet'] + 1}, "
              f"and sheet {plant['hole_in_sheet']} got a hole.\n{text(r)}")
        print("As planted: the jump was counted and the hole was not." if good else "NOT as planted: do not use this copy.")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
