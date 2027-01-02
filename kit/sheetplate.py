"""Surface plates: one picture of a traced surface where it leans most against the papyrus sheets.

    python3 -m kit.sheetplate VOL.npy --surface NAME=FOLDER [--surface NAME=FOLDER ...] --out PLATE.png
        [--origin Z Y X] [--um 8.64] [--title TEXT]
    python3 -m kit.sheetplate --example FOLDER

VOL.npy is a block of CT (z, y, x); each FOLDER is a tifxyz surface (x.tif, y.tif, z.tif) in the coordinates of the
volume the block was cut from; --origin says where the block starts. The plate has one row for each surface:

    left    the surface laid flat, gray as the CT is on it, so that its fibers show; two colored marks say where the
            two cuts of this row lie
    middle  a plane cut through the CT, along the surface's columns, at the place where this surface leans most
            against the sheets around it; every surface is a line in it, this row's own surface the thick one
    right   the same at the same place along the surface's rows

A surface that stays on its sheet runs along one bright band. A surface that jumps crosses a dark gap, or a pressed
contact, from one band to the next. The place of the cuts is chosen from the CT and the surface alone (`lean`); no
truth and no model enters. A plate is a picture of geometry: it says nothing about ink and is not a reading.

Only the part of a surface inside the block is used. Every length here is in voxels and was set on sheets about 14 voxels
apart. --example writes a small made-up block with one surface that stays on its sheet and one that jumps.
"""
import argparse
import json
import sys
from pathlib import Path

COLORS = ["#ff5a36", "#19b3ff", "#ffd000", "#3ddc68", "#e46bff"]      # one a surface, in the order given
HALF = 64          # half length of a cut, voxels
DEPTH = 34         # half height of a cut, voxels
ZOOM = 4           # screen pixels a voxel
STEP = 2.0         # spacing of the points at which the lean is measured, voxels
MOST = 16e6        # most points of a surface laid flat, one a voxel: about 4000 x 4000


class PlateError(ValueError):
    pass


def _np():
    import numpy as np
    return np


def _nd():
    from scipy import ndimage
    return ndimage


# ---------------------------------------------------------------------------------------------------- input


def read_surface(folder):
    """P (rows, columns, 3) as x, y, z and the mask of real points. A point is real when it is finite, no coordinate
    is negative (tifxyz marks a hole with -1) and mask.tif, where there is one, is not zero there."""
    np = _np()
    import tifffile
    folder = Path(folder)
    miss = [c for c in "xyz" if not (folder / f"{c}.tif").is_file()]
    if miss:
        raise PlateError(f"{folder}: no {miss[0]}.tif; a tifxyz surface has x.tif, y.tif and z.tif")
    try:
        xyz = [tifffile.imread(folder / f"{c}.tif").astype(np.float64) for c in "xyz"]
        mask = folder / "mask.tif"
        m = tifffile.imread(mask) if mask.is_file() else None
    except (tifffile.TiffFileError, ValueError) as e:            # broken, or a compression that needs imagecodecs
        raise PlateError(f"{folder}: {e}") from e
    if xyz[0].ndim != 2 or len({a.shape for a in xyz}) != 1:
        raise PlateError(f"{folder}: x.tif, y.tif and z.tif must be single pictures of one size")
    P = np.stack(xyz, -1)
    ok = np.isfinite(P).all(-1) & (P >= 0).all(-1)
    if m is not None:
        if m.shape[:2] != ok.shape:
            k = m.shape[0] // ok.shape[0], m.shape[1] // ok.shape[1]          # villa stores it finer than the grid
            if min(k) < 1 or (ok.shape[0] * k[0], ok.shape[1] * k[1]) != tuple(m.shape[:2]):
                raise PlateError(f"{folder}: mask.tif of {m.shape[:2]} does not fit a grid of {ok.shape}")
            m = m[::k[0], ::k[1]]
        ok &= (m if m.ndim == 2 else m[..., 0]) > 0
    return P, ok


def trim(P, ok, origin, shape):
    """The part of a surface inside the block (z, y, x): points outside become holes, and rows and columns without a
    point are cut off. A surface that lies inside already comes back as it is."""
    np = _np()
    lo = np.asarray(origin, float)[::-1]
    hi = np.asarray(origin, float)[::-1] + np.asarray(shape)[::-1] - 1
    k = ok & (np.where(ok[..., None], P, -1) >= lo).all(-1) & (np.where(ok[..., None], P, -1) <= hi).all(-1)
    if not k.any():
        raise PlateError("no point inside the block")
    if (k == ok).all():
        return P, ok
    r, c = np.flatnonzero(k.any(1)), np.flatnonzero(k.any(0))
    cut = np.s_[r[0]:r[-1] + 1, c[0]:c[-1] + 1]
    return P[cut], k[cut]


def _spacing(P, ok):
    """Median distance between neighbouring points along rows and along columns, voxels."""
    np = _np()
    out = []
    for ax in (0, 1):
        d = np.linalg.norm(np.diff(P, axis=ax), axis=-1)
        k = ok[1:] & ok[:-1] if ax == 0 else ok[:, 1:] & ok[:, :-1]
        if not k.any():
            raise PlateError("no two neighbouring points")
        out.append(float(np.median(d[k])))
    return out


def resample(P, ok, step):
    """The surface on a grid with about `step` voxels between points (linear), and its mask: a new point is real
    only where all four corners of its cell are."""
    np, nd = _np(), _nd()
    sp = _spacing(P, ok)
    n = [max(2, int(round((s - 1) * d / step)) + 1) for s, d in zip(ok.shape, sp)]
    g = np.meshgrid(np.linspace(0, ok.shape[0] - 1, n[0]), np.linspace(0, ok.shape[1] - 1, n[1]), indexing="ij")
    Q = np.stack([nd.map_coordinates(np.where(ok, P[..., i], 0.0), g, order=1) for i in range(3)], -1)
    return Q, nd.map_coordinates(ok.astype(np.float64), g, order=1) > 0.999


def frame(Q, ok):
    """Unit tangents along columns (eu) and rows (ev) and the unit normal, and where they are defined."""
    np = _np()
    ev, eu = np.gradient(Q, axis=(0, 1))
    good = ok.copy()
    good[1:] &= ok[:-1]
    good[:-1] &= ok[1:]
    good[:, 1:] &= ok[:, :-1]
    good[:, :-1] &= ok[:, 1:]

    def unit(a):
        n = np.linalg.norm(a, axis=-1, keepdims=True)
        return a / np.maximum(n, 1e-9)

    eu = unit(eu)
    n = np.cross(eu, unit(ev))
    good &= np.linalg.norm(n, axis=-1) > 0.2
    return eu, unit(ev), unit(n), good


def _sample(vol, pts, origin, order=1):
    """CT at points (..., 3) given as x, y, z of the whole volume; nan outside the block."""
    np, nd = _np(), _nd()
    q = [pts[..., 2] - origin[0], pts[..., 1] - origin[1], pts[..., 0] - origin[2]]
    v = nd.map_coordinates(vol, q, order=order, mode="nearest")
    inside = np.ones(v.shape, bool)
    for a, s in zip(q, vol.shape):
        inside &= (a >= 0) & (a <= s - 1)
    return np.where(inside, v, np.nan)


# ---------------------------------------------------------------------------------------------------- where to cut


def sheet_normals(vol, grad=1.0, smooth=6.0):
    """The local direction across the sheets at every voxel, from the structure tensor: six smoothed products. The
    neighbourhood is wide (6 voxels) so that the sheets around a hole outvote the hole's own rim; with 3 voxels the
    largest lean of a surface that stays was 59 degrees, at a hole, on made-up regions, with 6 it was 6."""
    np, nd = _np(), _nd()
    v = vol.astype(np.float32)
    g = [nd.gaussian_filter(v, grad, order=[int(i == a) for i in range(3)]) for a in range(3)]    # z, y, x
    return {(a, b): nd.gaussian_filter(g[a] * g[b], smooth) for a in range(3) for b in range(a, 3)}


def lean(T, Q, n, good, origin, smooth=5.0):
    """How far the surface leans against the sheets at each point, degrees: the angle between its normal and the
    direction across the sheets, averaged over about `smooth` voxels. nan where it is not defined: outside the block,
    and where the CT has one value all around, as in the part of a scan that was masked to zero."""
    np, nd = _np(), _nd()
    M = np.zeros(Q.shape[:2] + (3, 3))
    for (a, b), t in T.items():
        v = _sample(t, Q, origin)
        good = good & np.isfinite(v)                                             # outside the block there is no CT
        M[..., a, b] = M[..., b, a] = np.nan_to_num(v)
    good = good & (np.trace(M, axis1=-2, axis2=-1) > 0)
    _, vec = np.linalg.eigh(M)
    across = vec[..., -1][..., ::-1]                                             # z, y, x to x, y, z
    ang = np.degrees(np.arccos(np.clip(np.abs((across * n).sum(-1)), 0, 1)))
    w = good.astype(np.float64)
    s = smooth / STEP
    den = nd.gaussian_filter(w, s, mode="constant")
    return np.where(good & (den > 0.35), nd.gaussian_filter(ang * w, s, mode="constant") / np.maximum(den, 1e-9), np.nan)


def pick(L, edge=4):
    """Row and column of the largest lean, not within `edge` points of the grid's rim where others exist."""
    np = _np()
    if not np.isfinite(L).any():
        raise PlateError("no point at which the lean can be measured")
    K = L.copy()
    K[:edge] = K[-edge:] = np.nan
    K[:, :edge] = K[:, -edge:] = np.nan
    if not np.isfinite(K).any():
        K = L
    return tuple(int(i) for i in np.unravel_index(np.nanargmax(K), K.shape))


# ---------------------------------------------------------------------------------------------------- cuts


def cut_lines(Q, ok, p, e1, e2):
    """Where the surface crosses the plane through p spanned by e1 and e2: pieces (N, 2, 2) in the plane's own
    coordinates (along e1, along e2), from the two triangles of every whole cell."""
    np = _np()
    k = np.cross(e1, e2)
    d = ((Q - p) * k).sum(-1)
    uv = np.stack([((Q - p) * e1).sum(-1), ((Q - p) * e2).sum(-1)], -1)
    cell = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    a, b, c, e = (slice(None, -1),) * 2, (slice(1, None), slice(None, -1)), (slice(None, -1), slice(1, None)), \
        (slice(1, None),) * 2
    out = []
    for tri in ((a, b, c), (e, c, b)):
        D = np.stack([d[t][cell] for t in tri], 1)
        U = np.stack([uv[t][cell] for t in tri], 1)
        side = D > 0
        hit = side.any(1) & ~side.all(1)
        D, U, side = D[hit], U[hit], side[hit]
        if not len(D):
            continue
        ends = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            x = side[:, i] != side[:, j]
            t = np.where(x, D[:, i] / np.where(x, D[:, i] - D[:, j], 1), 0)
            ends.append(np.where(x[:, None], U[:, i] + t[:, None] * (U[:, j] - U[:, i]), np.nan))
        E = np.stack(ends, 1)
        E = np.take_along_axis(E, np.argsort(np.isnan(E[..., 0]), 1, kind="stable")[..., None], 1)
        out.append(E[:, :2])
    return np.concatenate(out) if out else np.zeros((0, 2, 2))


def cut_image(vol, origin, p, e1, e2, half=HALF, depth=DEPTH, zoom=ZOOM):
    np = _np()
    a = np.arange(-half, half + 1e-9, 1 / zoom)
    b = np.arange(-depth, depth + 1e-9, 1 / zoom)
    B, A = np.meshgrid(b, a, indexing="ij")
    return _sample(vol, p + A[..., None] * e1 + B[..., None] * e2, origin)


def flat_image(vol, origin, P, ok, layers=(-1.0, 0.0, 1.0)):
    """The CT on the surface at one voxel a pixel, mean of a few layers along the normal."""
    np = _np()
    Q, k = resample(P, ok, 1.0)
    _, _, n, good = frame(Q, k)
    v = np.mean([_sample(vol, Q + t * n, origin) for t in layers], 0)
    return np.where(good, v, np.nan)


# ---------------------------------------------------------------------------------------------------- the plate


def analyse(vol, surfaces, origin=(0, 0, 0)):
    """For every surface (name, P, ok): its resampled points, its lean map, the place of its cuts and their axes."""
    np = _np()
    for name, P, ok in surfaces:
        try:
            size = np.prod([(s - 1) * d for s, d in zip(ok.shape, _spacing(P, ok))])
        except PlateError as e:
            raise PlateError(f"{name}: {e}") from e
        if size > MOST:
            raise PlateError(f"{name}: too large to lay flat ({size / 1e6:.0f} million voxels); a surface that enters the "
                             "block in several places must be cut into one piece for each")
    T = sheet_normals(vol)
    rows = []
    for name, P, ok in surfaces:
        Q, k = resample(P, ok, STEP)
        eu, ev, n, good = frame(Q, k)
        L = lean(T, Q, n, good, origin)
        try:
            i, j = pick(L)
        except PlateError as e:
            raise PlateError(f"{name}: {e}") from e
        rows.append({"name": name, "P": P, "ok": ok, "Q": Q, "k": k, "lean": L, "at": (i, j), "p": Q[i, j],
                     "axes": [(_perp(np, eu[i, j], n[i, j]), n[i, j]), (_perp(np, ev[i, j], n[i, j]), n[i, j])],
                     "lean_deg": float(L[i, j])})
    return rows


def _perp(np, e, n):
    e = e - (e * n).sum() * n
    return e / np.linalg.norm(e)


def plate(vol, surfaces, out, origin=(0, 0, 0), um=None, title=""):
    """Draw the plate to `out`; returns what it shows as plain numbers."""
    np = _np()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    if vol.ndim != 3:
        raise PlateError("the volume is no block of z, y, x")
    if not 1 <= len(surfaces) <= len(COLORS):
        raise PlateError(f"a plate holds 1 to {len(COLORS)} surfaces")
    rows = analyse(vol, surfaces, origin)
    lo, hi = np.percentile(vol, [1, 99.95])
    n = len(rows)
    fig, axs = plt.subplots(n, 3, figsize=(17.5, 3.55 * n + 0.7), squeeze=False, constrained_layout=True,
                            gridspec_kw={"width_ratios": [1.15, 1.25, 1.25]})
    fig.patch.set_facecolor("white")
    for r, row in enumerate(rows):
        col = COLORS[r]
        ax = axs[r, 0]
        F = flat_image(vol, origin, row["P"], row["ok"])
        ax.set_facecolor("#3a4a63")
        ax.imshow(np.ma.masked_invalid(F), cmap="gray", vmin=lo, vmax=hi, interpolation="nearest")
        sy, sx = (F.shape[0] - 1) / (row["Q"].shape[0] - 1), (F.shape[1] - 1) / (row["Q"].shape[1] - 1)
        cy, cx = row["at"][0] * sy, row["at"][1] * sx
        ax.axhline(cy, color=col, lw=1.3, alpha=0.9)
        ax.axvline(cx, color=col, lw=1.3, ls=(0, (4, 3)), alpha=0.9)
        ax.set_title(f"{row['name']} laid flat", fontsize=11, color="black", loc="left")
        for c, (e1, e2) in enumerate(row["axes"]):
            ax = axs[r, c + 1]
            ax.imshow(np.ma.masked_invalid(cut_image(vol, origin, row["p"], e1, e2)), cmap="gray", vmin=lo, vmax=hi,
                      extent=(-HALF, HALF, DEPTH, -DEPTH), interpolation="nearest")
            ax.set_facecolor("#3a4a63")
            for q in sorted(range(n), key=lambda q: q == r):
                seg = cut_lines(rows[q]["Q"], rows[q]["k"], row["p"], e1, e2)
                ax.add_collection(LineCollection(seg, colors=COLORS[q], linewidths=1.7 if q == r else 0.8,
                                                 capstyle="round"))
            ax.plot([0, 0], [-DEPTH, -DEPTH + 4], color="white", lw=1.5)
            ax.plot([0, 0], [DEPTH - 4, DEPTH], color="white", lw=1.5)
            ax.set_xlim(-HALF, HALF)
            ax.set_ylim(DEPTH, -DEPTH)
            ax.set_title(f"{row['name']}: cut along the {'solid' if c == 0 else 'dashed'} mark", fontsize=11, loc="left")
        for ax in axs[r]:
            ax.set_xticks([])
            ax.set_yticks([])
    unit = f"{2 * HALF} voxels" + (f", {2 * HALF * um / 1000:.2f} mm" if um else "")
    key = "   ".join(f"{row['name']}: {c}" for row, c in zip(rows, ("red", "blue", "yellow", "green", "violet")))
    fig.suptitle((title + "     " if title else "") + f"Lines: {key}.     Each cut is {unit} wide.", fontsize=11, x=0.01,
                 ha="left")
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return {"surfaces": [{"name": w["name"], "cut_at_xyz": [round(float(x), 2) for x in w["p"]],
                          "lean_deg": round(w["lean_deg"], 2)} for w in rows], "out": str(out)}


# ---------------------------------------------------------------------------------------------------- made-up example


def example():
    """A made-up block of flat sheets, 14 voxels apart along z, and two surfaces that start on the same sheet: the first
    stays on it, the second goes over to the next one. Returns the block and a list of (name, P, ok)."""
    np, nd = _np(), _nd()
    z, y, x = np.meshgrid(np.arange(80.0), np.arange(100.0), np.arange(120.0), indexing="ij")
    sheet = np.exp(-0.5 * (((z - 3) % 14 - 7) / 2.0) ** 2)                       # centers at z = 10, 24, 38, 52, 66
    noise = nd.gaussian_filter(np.random.default_rng(0).normal(size=z.shape), 1.0)
    vol = 40 + sheet * (150 + 12 * np.sin(x / 1.5) + 12 * np.sin(y / 1.5)) + 15 * noise
    y, x = np.meshgrid(np.arange(8, 92, 4.0), np.arange(8, 112, 4.0), indexing="ij")
    ok = np.ones(x.shape, bool)
    return np.clip(vol, 0, 255).astype(np.uint8), [
        ("stays", np.stack([x, y, np.full_like(x, 38)], -1), ok),
        ("jumps", np.stack([x, y, 38 + 14 * np.clip((x - 52) / 16, 0, 1)], -1), ok)]


def write_example(folder):
    """`example` as files: FOLDER/VOL.npy and the tifxyz folders FOLDER/stays and FOLDER/jumps."""
    np = _np()
    import tifffile
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise PlateError(f"{folder} is not empty: name a new folder")
    vol, surfaces = example()
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "VOL.npy", vol)
    for name, P, _ in surfaces:
        (folder / name).mkdir()
        for i, c in enumerate("xyz"):
            tifffile.imwrite(folder / name / f"{c}.tif", P[..., i].astype(np.float32))
    return {"volume": str(folder / "VOL.npy"), "surfaces": {name: str(folder / name) for name, _, _ in surfaces}}


# ---------------------------------------------------------------------------------------------------- command


def read_block(path):
    """The block as an array of z, y, x that scipy can read."""
    np = _np()
    vol = np.load(path, allow_pickle=False)
    if getattr(vol, "ndim", 0) != 3 or vol.dtype.kind not in "uif":
        raise PlateError(f"{path}: not one block of numbers in z, y, x")
    if vol.dtype.kind == "f" and not np.isfinite(vol).all():
        raise PlateError(f"{path}: the block holds NaN or infinity: set those voxels to 0")
    return np.asarray(vol, np.float32) if vol.dtype == np.float16 or not vol.dtype.isnative else np.asarray(vol)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m kit.sheetplate", description=__doc__.split("\n")[0])
    ap.add_argument("volume", nargs="?", metavar="VOL.npy", help="the block of CT: z, y, x")
    ap.add_argument("--surface", action="append", default=[], metavar="NAME=FOLDER",
                    help=f"a tifxyz surface; up to {len(COLORS)}")
    ap.add_argument("--out", help="the picture to write")
    ap.add_argument("--origin", type=float, nargs=3, metavar=("Z", "Y", "X"), default=(0, 0, 0),
                    help="where the block starts, in the surfaces' coordinates")
    ap.add_argument("--um", type=float, help="voxel size in micrometers, for the width of a cut")
    ap.add_argument("--title", default="", help="text at the top")
    ap.add_argument("--example", metavar="FOLDER", help="write a small made-up block with two surfaces there, and stop")
    a = ap.parse_args(argv)
    if a.example and (a.volume or a.surface or a.out):
        ap.error("--example goes alone")
    if not a.example and not (a.volume and a.surface and a.out):
        ap.error("VOL.npy, --surface and --out are needed (or --example FOLDER)")
    try:
        if a.example:
            print(json.dumps(write_example(a.example)))
            return 0
        if len(a.surface) > len(COLORS):
            raise PlateError(f"a plate holds 1 to {len(COLORS)} surfaces")
        vol = read_block(a.volume)
        surf = []
        for s in a.surface:
            name, _, folder = s.partition("=")
            if not name or not folder:
                raise PlateError(f"--surface {s}: write NAME=FOLDER")
            P, ok = read_surface(folder)
            if not ok.any():
                raise PlateError(f"{name}: the surface has no valid point")
            try:
                surf.append((name, *trim(P, ok, a.origin, vol.shape)))
            except PlateError as e:
                block = ", ".join(f"{c} {o:g} to {o + n - 1:g}" for c, o, n in zip("zyx", a.origin, vol.shape))
                own = ", ".join(f"{c} {P[ok][:, i].min():.0f} to {P[ok][:, i].max():.0f}" for c, i in zip("zyx", (2, 1, 0)))
                raise PlateError(f"{name}: {e}; the block is {block}, the surface {own}: check --origin") from e
        print(json.dumps(plate(vol, surf, a.out, tuple(a.origin), a.um, a.title)))
    except ModuleNotFoundError as e:
        print(f"kit sheetplate needs {e.name}: python -m pip install numpy scipy tifffile imagecodecs matplotlib",
              file=sys.stderr)
        return 2
    except (PlateError, OSError, ValueError, EOFError) as e:
        print(f"kit sheetplate: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
