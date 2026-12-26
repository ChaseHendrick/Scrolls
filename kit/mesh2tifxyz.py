"""Triangle meshes with no UV map to tifxyz grids, avoiding the jumps and folds of a plain projection:
`python -m kit.mesh2tifxyz`.

A tifxyz grid (x.tif, y.tif, z.tif, meta.json) samples a sheet on a regular (u, v) lattice, so it needs a map from
the sheet to the plane that is one-to-one. A mesh made by marching cubes or a mesher from a sheet prediction has no
such map. Projecting its triangles onto one plane or cylinder and gathering grid vertices by barycentric
interpolation breaks wherever the sheet turns past the projection direction: two layers land on one grid vertex
(the grid jumps between them), the sheet stands on its edge (vertices pinch together) or folds back (cells flip). This
tool builds the map from the mesh itself instead:

  1. clean: merge duplicate vertices, drop degenerate and duplicate faces and faces on edges shared by more than two
     faces, split bowtie vertices, orient the faces consistently, keep the largest piece (or every piece);
  2. one side: a closed or two-sided shell (both faces of a thin sheet, as marching cubes gives) is split by the
     sign of the face normal against the direction away from the scroll's center line, and one side is kept;
  3. a disk: a ring that closes around the center line (a full turn, both ends open) is cut along one seam at a
     fixed angle; holes are filled with temporary faces that are never written to the grid; handles are cut with
     libigl's cut_to_disk when libigl is installed;
  4. an unwrap: candidate starts are the winding-angle cylinder (u = R theta with theta unwrapped along the mesh,
     v = z), a least squares conformal map (LSCM) and a Tutte embedding on an ellipse. The best starts are refined
     by as-rigid-as-possible (ARAP) local and global steps toward an isometric map (1 UV unit = 1 voxel of
     surface). When that leaves flipped triangles, a second run cuts each step short before any good triangle
     flips. The record counts the flipped triangles that are left (param.flipped_after);
  5. orient: rotate the plane so rows follow z and columns follow the winding angle;
  6. rasterize: one grid vertex every --step voxels of surface, each the barycentric point of the one triangle that
     covers it. A vertex covered by two triangles more than --contested-tol voxels apart is a hole (and counted).

  convert  MESH OUT       the tifxyz folder (and, with --obj-out, the cleaned mesh with its new UVs for villa's
                          vc_obj2tifxyz or Blender)
  info     MESH           topology: pieces, boundary loops, rings around the center, holes, handles, shell test
  bench    MESH ...       the same grid metrics for a plane projection, the plain winding-angle cylinder, the
                          mesh's own UVs when it has them, and this tool, one table per mesh

Geometry only: no CT, no ink. Coordinates stay in the mesh's frame (x, y, z voxels, z along the scroll axis).
Needs numpy and scipy; tifffile is not needed (kit's own TIFF writer); libigl only for meshes with handles.

Methods followed: LSCM (Levy et al., SIGGRAPH 2002), Tutte embedding (Tutte 1963; Floater 1997), ARAP
parameterization (Liu et al., SGP 2008), flip-preventing line search as in SLIM (Rabinovich et al., ACM TOG 2017).
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

DEFAULT_STEP = 20.0
CONTESTED_TOL = 2.0
ARAP_ITERS = 80
SHELL_SHARE = 0.5
SHELL_THICKNESS = 12.0
FLIP_SHARE = 0.005
TINY_FLIPS = 1e-3    # a map with at most this share of its faces flipped may be ranked by stretch
MAX_OVERLAP = 0.02   # and only when at most this share of its grid nodes is covered twice: such nodes become holes
GOOD_ENERGY = 5e-3   # a flip-free map at or under this ARAP energy ends the search


class MeshError(Exception):
    pass


def _np():
    try:
        import numpy
    except ImportError as exc:
        raise MeshError("kit mesh2tifxyz needs numpy and scipy: pip install numpy scipy") from exc
    return numpy


def _sp():
    try:
        import scipy.sparse
        import scipy.sparse.csgraph
        import scipy.sparse.linalg
        import scipy.spatial
    except ImportError as exc:
        raise MeshError("kit mesh2tifxyz needs scipy: pip install scipy") from exc
    return scipy


def _r(x, n=4):
    return None if x is None else round(float(x), n)


# ---------------------------------------------------------------- reading and writing meshes

def _obj_line(line, vs, vts, faces, ftex):
    if line.startswith("v "):
        p = line.split()
        vs.append((float(p[1]), float(p[2]), float(p[3])))
    elif line.startswith("vt "):
        p = line.split()
        vts.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
    elif line.startswith("f "):
        toks = line.split()[1:]
        if len(toks) < 3:
            raise ValueError("a face needs three corners")
        vi, ti = [], []
        for t in toks:
            parts = t.split("/")
            vi.append(int(parts[0]))
            ti.append(int(parts[1]) if len(parts) > 1 and parts[1] else 0)
        for k in range(1, len(vi) - 1):
            faces.append((vi[0], vi[k], vi[k + 1]))
            ftex.append((ti[0], ti[k], ti[k + 1]))


def read_obj(path):
    """(V (n, 3) float64, F (m, 3) int64, UV (n, 2) or None) from a Wavefront OBJ. Polygons are split into fans;
    negative indices count from the end. UV is per vertex only when every vertex uses one texture coordinate."""
    np = _np()
    vs, vts, faces, ftex = [], [], [], []
    try:
        fh = open(path, "r", errors="replace")
    except OSError as exc:
        raise MeshError("cannot read %s: %s" % (path, exc.strerror or exc)) from exc
    with fh:
        for no, line in enumerate(fh, 1):
            try:
                _obj_line(line, vs, vts, faces, ftex)
            except (ValueError, IndexError) as exc:
                raise MeshError("%s line %d is not a readable %s: %s"
                                % (path, no, line.split()[0], line.strip()[:60])) from exc
    if not vs or not faces:
        raise MeshError("%s has no vertices or no faces" % path)
    V = np.array(vs, float)
    F = np.array(faces, np.int64)
    n = len(V)
    F = np.where(F < 0, F + n, F - 1)
    if (F < 0).any() or (F >= n).any():
        raise MeshError("%s has a face index outside its %d vertices" % (path, n))
    UV = None
    if vts:
        T = np.array(ftex, np.int64)
        if (T != 0).all():
            T = np.where(T < 0, T + len(vts), T - 1)
            owner = np.full(n, -1, np.int64)
            owner[F.ravel()] = T.ravel()
            same = owner[F.ravel()] == T.ravel()
            if same.all() and (owner >= 0).all():
                UV = np.array(vts, float)[owner]
    return V, F, UV


def write_obj(path, V, F, UV=None):
    np = _np()
    with open(path, "w") as fh:
        fh.write("# kit mesh2tifxyz\n")
        np.savetxt(fh, V, fmt="v %.4f %.4f %.4f")
        if UV is not None:
            np.savetxt(fh, UV, fmt="vt %.6f %.6f")
            G = F + 1
            np.savetxt(fh, np.repeat(G, 2, axis=1), fmt="f %d/%d %d/%d %d/%d")
        else:
            np.savetxt(fh, F + 1, fmt="f %d %d %d")


# ---------------------------------------------------------------- mesh basics

def face_normals(V, F):
    """(unit normals (m, 3), areas (m,))."""
    np = _np()
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    a = np.linalg.norm(n, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        u = n / a[:, None]
    return np.nan_to_num(u), a / 2


def _edges(F, n):
    """Half-edges a -> b of every face: (a, b, face, key) with key the undirected edge id."""
    np = _np()
    a = F[:, [0, 1, 2]].ravel()
    b = F[:, [1, 2, 0]].ravel()
    fid = np.repeat(np.arange(len(F)), 3)
    key = np.minimum(a, b) * n + np.maximum(a, b)
    return a, b, fid, key


def edge_counts(F, n):
    np = _np()
    _, _, _, key = _edges(F, n)
    k, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    return key, inv.ravel(), cnt


def face_adjacency(F, n):
    """Sparse face graph: faces sharing an edge (manifold edges only), and for each pair whether the shared edge runs
    the same way in both (so one of them must flip to agree)."""
    np, sp = _np(), _sp()
    a, b, fid, key = _edges(F, n)
    o = np.argsort(key, kind="stable")
    ks = key[o]
    pair = np.flatnonzero(ks[1:] == ks[:-1])
    single = np.ones(len(pair), bool)
    if len(pair) > 1:
        single = np.r_[True, pair[1:] != pair[:-1] + 1] & np.r_[pair[:-1] + 1 != pair[1:], True]
    pair = pair[single]
    h1, h2 = o[pair], o[pair + 1]
    f1, f2 = fid[h1], fid[h2]
    same = a[h1] == a[h2]
    m = len(F)
    G = sp.sparse.coo_matrix((np.ones(len(f1)), (f1, f2)), shape=(m, m)).tocsr()
    return G + G.T, f1, f2, same


def components(F, n):
    np, sp = _np(), _sp()
    G, _, _, _ = face_adjacency(F, n)
    k, lab = sp.sparse.csgraph.connected_components(G, directed=False)
    return k, lab


def remove_unreferenced(V, F, *extra):
    np = _np()
    used = np.zeros(len(V), bool)
    used[F.ravel()] = True
    remap = np.full(len(V), -1, np.int64)
    remap[used] = np.arange(used.sum())
    out = [V[used], remap[F]]
    for e in extra:
        out.append(None if e is None else e[used])
    return out


def clean(V, F, UV=None, keep="largest", min_area=0.0):
    """The cleaned (V, F, UV) and a record of what was changed. keep: 'largest' piece by area, or 'all'."""
    np, sp = _np(), _sp()
    rec = {"vertices_in": int(len(V)), "faces_in": int(len(F))}
    fin = np.isfinite(V).all(1)
    F = F[fin[F].all(1)]
    V = np.where(fin[:, None], V, 0.0)          # no face uses these any more
    span = float(np.ptp(V[fin], axis=0).max()) if fin.any() else 1.0
    q = np.round(V / max(span * 1e-9, 1e-6)).astype(np.int64)
    _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    rec["merged_vertices"] = int(len(V) - len(first))
    V, F = V[first], inv[F]
    UV = UV[first] if UV is not None else None
    bad = (F[:, 0] == F[:, 1]) | (F[:, 1] == F[:, 2]) | (F[:, 0] == F[:, 2])
    _, area = face_normals(V, F)
    bad |= area <= max(span * span * 1e-14, 1e-12)
    rec["degenerate_faces"] = int(bad.sum())
    F = F[~bad]
    s = np.sort(F, axis=1)
    _, keepf = np.unique(s, axis=0, return_index=True)
    rec["duplicate_faces"] = int(len(F) - len(keepf))
    F = F[np.sort(keepf)]
    if not len(F):
        raise MeshError("the mesh has no usable face (every face is degenerate or has a vertex that is not finite)")
    dropped = 0
    for _ in range(8):
        key, inv, cnt = edge_counts(F, len(V))
        over = cnt[inv].reshape(-1, 3) > 2
        if not over.any():
            break
        hit = over.any(1)
        dropped += int(hit.sum())
        F = F[~hit]
    rec["nonmanifold_edge_faces"] = dropped
    if not len(F):
        raise MeshError("the mesh has no usable face (every face lies on an edge shared by more than two faces)")
    res, split = split_bowties(F, len(V))
    F, idx = res["F"], res["src"]
    V = V[idx]
    UV = UV[idx] if UV is not None else None
    rec["split_vertices"] = int(split)
    F, flipped, nonorient = orient(F, len(V))
    rec["flipped_faces"] = int(flipped)
    rec["nonorientable_pieces"] = int(nonorient)
    k, lab = components(F, len(V))
    _, area = face_normals(V, F)
    per = np.bincount(lab, weights=area, minlength=k)
    rec["pieces"] = int(k)
    rec["piece_areas_vx2"] = [_r(a, 1) for a in sorted(per, reverse=True)[:10]]
    if keep == "largest":
        F = F[lab == int(np.argmax(per))]
    elif min_area > 0:
        F = F[per[lab] >= min_area]
    V, F, UV = remove_unreferenced(V, F, UV)
    rec["vertices_out"], rec["faces_out"] = int(len(V)), int(len(F))
    return V, F, UV, rec


def split_bowties(F, n):
    """Give every fan of faces around a vertex its own copy of the vertex (corners joined across shared manifold
    edges), so that the mesh is vertex-manifold. Returns ({'F': new faces, 'src': source vertex per new vertex},
    number of extra vertices)."""
    np, sp = _np(), _sp()
    m = len(F)
    a, b, fid, key = _edges(F, n)
    loc = np.tile(np.arange(3), m)
    o = np.argsort(key, kind="stable")
    ks = key[o]
    p = np.flatnonzero(ks[1:] == ks[:-1])
    h1, h2 = o[p], o[p + 1]
    corner_a1 = 3 * fid[h1] + loc[h1]
    corner_b1 = 3 * fid[h1] + (loc[h1] + 1) % 3
    # in face 2 the same vertex a sits at the start or the end of its half-edge
    s2 = a[h2] == a[h1]
    ca2 = np.where(s2, 3 * fid[h2] + loc[h2], 3 * fid[h2] + (loc[h2] + 1) % 3)
    cb2 = np.where(s2, 3 * fid[h2] + (loc[h2] + 1) % 3, 3 * fid[h2] + loc[h2])
    r = np.r_[corner_a1, corner_b1]
    c = np.r_[ca2, cb2]
    G = sp.sparse.coo_matrix((np.ones(len(r)), (r, c)), shape=(3 * m, 3 * m))
    k, lab = sp.sparse.csgraph.connected_components(G, directed=False)
    src = np.zeros(k, np.int64)
    src[lab] = F.ravel()
    NF = lab.reshape(m, 3).astype(np.int64)
    used = np.zeros(k, bool)
    used[NF.ravel()] = True
    extra = int(k - len(np.unique(F.ravel())))
    return {"F": NF, "src": src}, extra


def orient(F, n):
    """Flip faces so that neighbors agree, piece by piece (breadth first). Returns (F, faces flipped, pieces that
    could not be oriented)."""
    np, sp = _np(), _sp()
    G, f1, f2, same = face_adjacency(F, n)
    m = len(F)
    W = sp.sparse.coo_matrix((np.r_[same, same].astype(np.int8) + 1, (np.r_[f1, f2], np.r_[f2, f1])),
                             shape=(m, m)).tocsr()
    flip = np.zeros(m, bool)
    seen = np.zeros(m, bool)
    bad_pieces = 0
    indptr, indices, data = W.indptr, W.indices, W.data
    for s in range(m):
        if seen[s]:
            continue
        seen[s] = True
        stack = [s]
        bad = False
        while stack:
            f = stack.pop()
            for j in range(indptr[f], indptr[f + 1]):
                g = indices[j]
                want = flip[f] ^ (data[j] == 2)
                if not seen[g]:
                    seen[g] = True
                    flip[g] = want
                    stack.append(g)
                elif flip[g] != want:
                    bad = True
        bad_pieces += int(bad)
    F = F.copy()
    F[flip] = F[flip][:, [0, 2, 1]]
    return F, int(flip.sum()), bad_pieces


def boundary_loops(F, n):
    """Boundary loops as ordered vertex arrays, following the boundary half-edges (which run with the faces)."""
    np = _np()
    a, b, fid, key = _edges(F, n)
    _, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    one = cnt[inv.ravel()] == 1
    ba, bb = a[one], b[one]
    nxt = {}
    for x, y in zip(ba.tolist(), bb.tolist()):
        nxt.setdefault(x, []).append(y)
    loops = []
    for s in list(nxt):
        while nxt.get(s):
            loop = [s]
            cur = s
            while True:
                y = nxt[cur].pop()
                if y == s:
                    break
                loop.append(y)
                cur = y
                if not nxt.get(cur):
                    break
            loops.append(np.array(loop, np.int64))
    return loops


def euler(V, F):
    np = _np()
    _, _, _, key = _edges(F, len(V))
    e = len(np.unique(key))
    return int(len(np.unique(F.ravel())) - e + len(F))


# ---------------------------------------------------------------- the scroll's center line

class Center:
    """A center line: (cx, cy) as a function of z, constant or linear or a polyline."""

    def __init__(self, pts, source):
        np = _np()
        self.pts = np.asarray(pts, float).reshape(-1, 3)
        self.source = source
        o = np.argsort(self.pts[:, 2])
        self.pts = self.pts[o]

    def at(self, z):
        np = _np()
        z = np.asarray(z, float)
        P = self.pts
        if len(P) == 1:
            return np.broadcast_to(P[0, :2], z.shape + (2,)).copy()
        cx = np.interp(z, P[:, 2], P[:, 0], left=np.nan, right=np.nan)
        cy = np.interp(z, P[:, 2], P[:, 1], left=np.nan, right=np.nan)
        # straight extrapolation from the end segments
        for end, (i, j) in (("lo", (0, 1)), ("hi", (-2, -1))):
            dz = P[j, 2] - P[i, 2]
            if abs(dz) < 1e-9:
                continue
            sl = (P[j, :2] - P[i, :2]) / dz
            m = np.isnan(cx)
            if m.any():
                base = P[i] if end == "lo" else P[j]
                sel = m & ((z < P[0, 2]) if end == "lo" else (z > P[-1, 2]))
                cx = np.where(sel, base[0] + sl[0] * (z - base[2]), cx)
                cy = np.where(sel, base[1] + sl[1] * (z - base[2]), cy)
        return np.stack([cx, cy], -1)

    def theta_r(self, V):
        np = _np()
        c = self.at(V[:, 2])
        d = V[:, :2] - c
        return np.arctan2(d[:, 1], d[:, 0]), np.hypot(d[:, 0], d[:, 1]), d

    def record(self):
        return {"source": self.source, "points": [[_r(v, 2) for v in p] for p in self.pts.tolist()]}


def _radial_score(C, N, w, c):
    """Area-weighted mean cos^2 between the normals (xy part) and the direction away from the point c."""
    np = _np()
    d = C[:, :2] - c
    dn = np.linalg.norm(d, axis=1)
    cosv = (d * N[:, :2]).sum(1) / np.maximum(dn, 1e-9)
    return float((w * cosv * cosv).sum() / w.sum())


def _search_center(C, N, w, box, rounds=6, k=21):
    np = _np()
    (x0, x1), (y0, y1) = box
    best = None
    for _ in range(rounds):
        xs, ys = np.linspace(x0, x1, k), np.linspace(y0, y1, k)
        for x in xs:
            for y in ys:
                sc = _radial_score(C, N, w, np.array([x, y]))
                if best is None or sc > best[0]:
                    best = (sc, x, y)
        hx, hy = (x1 - x0) / (k - 1) * 2, (y1 - y0) / (k - 1) * 2
        x0, x1, y0, y1 = best[1] - hx, best[1] + hx, best[2] - hy, best[2] + hy
    return best


def estimate_center(V, F, min_score=0.5, sample=20000, seed=0):
    """The center line as the point the sheet's normals point away from most: the point c maximizing the
    area-weighted mean cos^2 between each face normal and the direction from c (scroll sheets are wound around
    their center, so their normals are mostly radial), searched on shrinking grids, in up to three z slabs and
    fit as a line. None when the normals barely turn (their mean direction is over 0.97 long), the best score is
    under min_score or the search sits on the box edge: a patch too flat to place the center."""
    np = _np()
    N, A = face_normals(V, F)
    C = V[F].mean(1)
    ok = np.linalg.norm(N[:, :2], axis=1) > 0.3
    if ok.sum() < 20:
        return None
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero(ok)
    if len(idx) > sample:
        idx = rng.choice(idx, sample, replace=False, p=A[idx] / A[idx].sum())
    C, N, w = C[idx], N[idx], np.ones(len(idx))
    nxy = N[:, :2] / np.linalg.norm(N[:, :2], axis=1)[:, None]
    if float(np.linalg.norm(nxy.mean(0))) > 0.97:
        return None                        # the normals barely turn: too flat to place a center
    lo, hi = C.min(0), C.max(0)
    ext = float(max(hi[0] - lo[0], hi[1] - lo[1], 1.0))
    box = ((lo[0] - 2 * ext, hi[0] + 2 * ext), (lo[1] - 2 * ext, hi[1] + 2 * ext))
    sc, x, y = _search_center(C, N, w, box)
    edge = min(abs(x - box[0][0]), abs(x - box[0][1]), abs(y - box[1][0]), abs(y - box[1][1])) < 0.05 * ext
    if sc < min_score or edge:
        return None
    zr = float(hi[2] - lo[2])
    pts = []
    if zr > 3 * ext / 4 and len(idx) > 600:
        cuts = np.quantile(C[:, 2], [0, 1 / 3, 2 / 3, 1])
        lb = ((x - ext, x + ext), (y - ext, y + ext))
        for j in range(3):
            m = (C[:, 2] >= cuts[j]) & (C[:, 2] <= cuts[j + 1])
            if m.sum() < 200:
                continue
            s2, x2, y2 = _search_center(C[m], N[m], w[m], lb, rounds=5)
            pts.append([x2, y2, float(np.median(C[m, 2]))])
    if len(pts) >= 2:
        P = np.array(pts)
        z = P[:, 2]
        fx = np.polyfit(z, P[:, 0], 1)
        fy = np.polyfit(z, P[:, 1], 1)
        z0, z1 = float(lo[2]), float(hi[2])
        line = [[np.polyval(fx, z0), np.polyval(fy, z0), z0], [np.polyval(fx, z1), np.polyval(fy, z1), z1]]
    else:
        line = [[x, y, float(np.median(C[:, 2]))]]
    c = Center(line, "estimated from face normals")
    c.fit = {"radial_cos2": _r(sc, 4), "slabs": len(pts)}
    return c


def load_center(arg_center=None, arg_line=None):
    if arg_center:
        x, y = arg_center
        if not (math.isfinite(x) and math.isfinite(y)):
            raise MeshError("--center must be two finite numbers")
        return Center([[x, y, 0.0]], "given (--center)")
    if arg_line:
        try:
            data = json.loads(Path(arg_line).read_text())
        except OSError as exc:
            raise MeshError("cannot read %s: %s" % (arg_line, exc.strerror or exc)) from exc
        except ValueError as exc:
            raise MeshError("%s is not JSON (%s)" % (arg_line, exc)) from exc
        if isinstance(data, dict):
            data = data.get("points") or data.get("line") or data.get("umbilicus")
        try:
            pts = [[float(p[0]), float(p[1]), float(p[2])] for p in data]
        except (TypeError, ValueError, KeyError, IndexError):
            pts = []
        if not pts or not all(math.isfinite(v) for p in pts for v in p):
            raise MeshError("%s holds no list of [x, y, z] points" % arg_line)
        return Center(pts, "given (%s)" % Path(arg_line).name)
    return None


# ---------------------------------------------------------------- one side of a shell

def shell_test(V, F, thickness=None, sample=3000, seed=0):
    """Share of sampled faces that have a face behind them (within `thickness` voxels along -normal, default the
    larger of 12 and 6 median edge lengths) facing the other way: near 1 for both faces of a thin closed sheet,
    near 0 for a single sheet."""
    np, sp = _np(), _sp()
    N, A = face_normals(V, F)
    if thickness is None:
        e = np.linalg.norm(V[F[:, 1]] - V[F[:, 0]], axis=1)
        thickness = max(SHELL_THICKNESS, 6 * float(np.median(e)))
    C = V[F].mean(1)
    tree = sp.spatial.cKDTree(C)
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(F), size=min(sample, len(F)), replace=False, p=A / A.sum())
    hits = 0
    for i in idx.tolist():
        nb = tree.query_ball_point(C[i], thickness)
        if len(nb) < 2:
            continue
        nb = np.array(nb)
        off = C[nb] - C[i]
        along = -(off @ N[i])
        side = np.linalg.norm(off + along[:, None] * N[i], axis=1)
        ok = (along > 0.3) & (side < 0.5 * np.maximum(along, 1.0) + 1.0) & ((N[nb] @ N[i]) < -0.5)
        hits += bool(ok.any())
    return hits / max(len(idx), 1)


def pick_side(V, F, center, side="outer", smooth=4):
    """Faces of one side of a shell: normals pointing away from the center line ('outer') or toward it ('inner'),
    smoothed by a few rounds of neighbor majority, then the largest piece."""
    np = _np()
    N, A = face_normals(V, F)
    C = V[F].mean(1)
    c = center.at(C[:, 2])
    r = C[:, :2] - c
    r /= np.maximum(np.linalg.norm(r, axis=1), 1e-9)[:, None]
    s = (N[:, :2] * r).sum(1)
    want = s > 0 if side == "outer" else s < 0
    G, _, _, _ = face_adjacency(F, len(V))
    for _ in range(smooth):
        votes = G @ want.astype(float)
        deg = np.asarray(G.sum(1)).ravel()
        want = np.where(deg > 0, (votes + want) / (deg + 1) > 0.5, want)
    F2 = F[want]
    return F2, {"side": side, "kept_share_area": _r(A[want].sum() / A.sum(), 4)}


# ---------------------------------------------------------------- making a disk

def winding(center, V, loop):
    np = _np()
    th, _, _ = center.theta_r(V[loop])
    d = np.diff(np.r_[th, th[:1]])
    d = (d + np.pi) % (2 * np.pi) - np.pi
    return float(d.sum() / (2 * np.pi))


def cut_ring(V, F, center):
    """Cut a mesh that closes around the center line along the half plane at the angle crossed by the fewest
    faces. Faces that straddle the half plane keep their vertices on the far side (angle just past the plane) as
    new copies. Returns (V, F, src index per vertex, the seam angle)."""
    np = _np()
    th, _, _ = center.theta_r(V)
    best = None
    for t0 in np.linspace(-np.pi, np.pi, 72, endpoint=False):
        a = (th - t0) % (2 * np.pi)
        fa = a[F]
        st = (fa.max(1) - fa.min(1)) > np.pi
        if best is None or st.sum() < best[0]:
            best = (int(st.sum()), float(t0))
    t0 = best[1]
    a = (th - t0) % (2 * np.pi)
    fa = a[F]
    st = (fa.max(1) - fa.min(1)) > np.pi
    corner = st[:, None] & (fa < np.pi)
    verts = np.unique(F[corner])
    newid = np.full(len(V), -1, np.int64)
    newid[verts] = len(V) + np.arange(len(verts))
    F = F.copy()
    F[corner] = newid[F[corner]]
    src = np.r_[np.arange(len(V)), verts]
    return V[src], F, src, t0


def fill_holes(V, F, loops):
    """Close each loop with a fan to its centroid (temporary faces). Returns (V, F with the fans appended, number
    of real faces)."""
    np = _np()
    m = len(F)
    newV = [V]
    newF = [F]
    nv = len(V)
    for L in loops:
        c = V[L].mean(0)
        newV.append(c[None])
        # boundary half-edges run L[i] -> L[i+1] inside the faces; the fan runs the other way
        fan = np.stack([np.roll(L, -1), L, np.full(len(L), nv)], 1)
        newF.append(fan)
        nv += 1
    return np.concatenate(newV), np.concatenate(newF), m


def make_disk(V, F, center, log):
    """(V, F, real face count, src index per vertex, record): a disk with one boundary loop, the holes filled."""
    np = _np()
    src = np.arange(len(V))
    rec = {}
    loops = boundary_loops(F, len(V))
    rec["boundary_loops_in"] = len(loops)
    if center is not None and loops:
        w = [winding(center, V, L) for L in loops]
        ring = [i for i, x in enumerate(w) if abs(x) > 0.5]
        rec["loops_around_center"] = len(ring)
        if len(ring) >= 2:
            V, F, s2, t0 = cut_ring(V, F, center)
            src = src[s2]
            used = np.zeros(len(V), bool)
            used[F.ravel()] = True
            remap = np.cumsum(used) - 1
            V, F, src = V[used], remap[F], src[used]
            rec["seam_angle_deg"] = _r(math.degrees(t0), 1)
            log("ring around the center line: cut along a seam at %.0f degrees" % math.degrees(t0))
            loops = boundary_loops(F, len(V))
    if not loops:
        raise MeshError("the mesh is closed (no boundary); pick one side of the shell (--side) or cut it first")
    per = [float(np.linalg.norm(V[np.roll(L, -1)] - V[L], axis=1).sum()) for L in loops]
    outer = int(np.argmax(per))
    holes = [L for i, L in enumerate(loops) if i != outer]
    rec["holes_filled"] = len(holes)
    m = len(F)
    if holes:
        nv0 = len(V)
        V, F, m = fill_holes(V, F, holes)
        src = np.r_[src, np.full(len(V) - nv0, -1)]
    chi = euler(V, F)
    rec["euler_after"] = chi
    if chi != 1:
        handles = (1 - chi) // 2
        rec["handles"] = int(handles)
        try:
            import igl
        except ImportError as exc:
            raise MeshError("the mesh has %d handle(s) (Euler characteristic %d after filling holes); install libigl "
                            "(pip install libigl) to cut them" % (handles, chi)) from exc
        cuts = igl.cut_to_disk(F.astype(np.int64))
        C = np.zeros(F.shape, np.int64)
        cut_edges = set()
        for path in cuts:
            for i in range(len(path) - 1):
                cut_edges.add((min(path[i], path[i + 1]), max(path[i], path[i + 1])))
        for j in range(3):
            a, b = F[:, j], F[:, (j + 1) % 3]
            C[:, j] = [((min(x, y), max(x, y)) in cut_edges) for x, y in zip(a.tolist(), b.tolist())]
        Vc, Fc = igl.cut_mesh(V, F.astype(np.int64), C)[:2]
        # cut_mesh appends duplicates; map them back by position
        from scipy.spatial import cKDTree
        _, nn = cKDTree(V).query(Vc)
        src = src[nn]
        V, F = np.asarray(Vc, float), np.asarray(Fc, np.int64)
        rec["euler_after_cut"] = euler(V, F)
        log("cut %d handle(s) with libigl" % handles)
    return V, F, m, src, rec


# ---------------------------------------------------------------- parameterization

class Ops:
    """Per-triangle gradient operators in each triangle's own 2D frame: J = [[Gx u, Gy u], [Gx v, Gy v]]."""

    def __init__(self, V, F, m_real=None):
        np, sp = _np(), _sp()
        p0, p1, p2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        e1, e2 = p1 - p0, p2 - p0
        l1 = np.maximum(np.linalg.norm(e1, axis=1), 1e-12)
        x = e1 / l1[:, None]
        n = np.cross(e1, e2)
        an = np.maximum(np.linalg.norm(n, axis=1), 1e-24)
        y = np.cross(n / an[:, None], x)
        q2x = (e2 * x).sum(1)
        q2y = np.maximum((e2 * y).sum(1), 1e-12)
        m, nv = len(F), len(V)
        self.A = an / 2
        self.m, self.n = m, nv
        # temporary faces that fill holes carry (almost) no weight and may fold: only real faces count
        self.real = np.ones(m, bool) if m_real is None else np.arange(m) < m_real
        self.w = np.where(self.real, self.A, self.A * 1e-4)
        rows = np.repeat(np.arange(m), 3)
        cols = F.ravel()
        gx = np.stack([-1 / l1, 1 / l1, np.zeros(m)], 1)
        gy = np.stack([q2x / (l1 * q2y) - 1 / q2y, -q2x / (l1 * q2y), 1 / q2y], 1)
        self.Gx = sp.sparse.csr_matrix((gx.ravel(), (rows, cols)), shape=(m, nv))
        self.Gy = sp.sparse.csr_matrix((gy.ravel(), (rows, cols)), shape=(m, nv))
        Aw = sp.sparse.diags(self.w)
        self.K = (self.Gx.T @ Aw @ self.Gx + self.Gy.T @ Aw @ self.Gy).tocsc()
        self.F = F

    def jac(self, UV):
        u, v = UV[:, 0], UV[:, 1]
        return self.Gx @ u, self.Gy @ u, self.Gx @ v, self.Gy @ v

    def sv(self, UV):
        """(sigma1, sigma2, det) per triangle."""
        np = _np()
        a, b, c, d = self.jac(UV)
        E, Fq, G, H = (a + d) / 2, (a - d) / 2, (c + b) / 2, (c - b) / 2
        Q, R = np.hypot(E, H), np.hypot(Fq, G)
        return Q + R, np.abs(Q - R), a * d - b * c

    def arap_energy(self, UV):
        np = _np()
        s1, s2, det = self.sv(UV)
        s2s = np.where(det < 0, -s2, s2)
        return float((self.w * ((s1 - 1) ** 2 + (s2s - 1) ** 2)).sum())


def flips(ops, UV):
    """Flipped real faces."""
    _, _, det = ops.sv(UV)
    return int(((det <= 0) & ops.real).sum())


def lscm(ops, V, bnd):
    """Least squares conformal map with the two boundary vertices farthest apart pinned at their 3D distance."""
    np, sp = _np(), _sp()
    P = V[bnd]
    c = P.mean(0)
    _, _, vt = np.linalg.svd(P - c, full_matrices=False)
    t = (P - c) @ vt[0]
    i, j = int(bnd[np.argmin(t)]), int(bnd[np.argmax(t)])
    d = float(np.linalg.norm(V[i] - V[j]))
    sA = sp.sparse.diags(np.sqrt(ops.A))
    Gx, Gy = sA @ ops.Gx, sA @ ops.Gy
    M = sp.sparse.bmat([[Gx, -Gy], [Gy, Gx]]).tocsc()
    n = ops.n
    fixed = np.array([i, j, n + i, n + j])
    vals = np.array([0.0, d, 0.0, 0.0])
    free = np.setdiff1d(np.arange(2 * n), fixed)
    Mf, Mx = M[:, free], M[:, fixed]
    rhs = -(Mx @ vals)
    x = sp.sparse.linalg.spsolve((Mf.T @ Mf).tocsc(), Mf.T @ rhs)
    out = np.zeros(2 * n)
    out[free] = x
    out[fixed] = vals
    return np.stack([out[:n], out[n:]], 1)


def tutte(V, F, loop, aspect=1.0):
    """Tutte embedding with uniform weights, the boundary on an ellipse (by arc length) of the given aspect: always
    one-to-one on a disk."""
    np, sp = _np(), _sp()
    n = len(V)
    a, b, _, _ = _edges(F, n)
    W = sp.sparse.coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n)).tocsr()
    W = ((W + W.T) > 0).astype(float)
    L = sp.sparse.diags(np.asarray(W.sum(1)).ravel()) - W
    seg = np.linalg.norm(V[np.roll(loop, -1)] - V[loop], axis=1)
    s = np.r_[0, np.cumsum(seg)[:-1]] / seg.sum()
    ang = 2 * np.pi * s
    per = seg.sum()
    ry = per / (2 * np.pi * math.sqrt((1 + aspect * aspect) / 2))
    rx = aspect * ry
    B = np.stack([rx * np.cos(ang), ry * np.sin(ang)], 1)
    inner = np.setdiff1d(np.arange(n), loop)
    L = L.tocsr()
    Lii = L[inner][:, inner].tocsc()
    Lib = L[inner][:, loop]
    UV = np.zeros((n, 2))
    UV[loop] = B
    lu = sp.sparse.linalg.splu(Lii)
    for k in range(2):
        UV[inner, k] = lu.solve(-(Lib @ B[:, k]))
    return UV


def unwrap_theta(V, F, center):
    """The winding angle about the center line, unwrapped along the mesh's edges (breadth first)."""
    np, sp = _np(), _sp()
    th, r, _ = center.theta_r(V)
    n = len(V)
    a, b, _, _ = _edges(F, n)
    G = sp.sparse.coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n)).tocsr()
    G = G + G.T
    out = np.full(n, np.nan)
    k, lab = sp.sparse.csgraph.connected_components(G, directed=False)
    for c in range(k):
        root = int(np.flatnonzero(lab == c)[0])
        order, pred = sp.sparse.csgraph.breadth_first_order(G, root, directed=False, return_predecessors=True)
        out[root] = th[root]
        p = pred[order[1:]]
        d = (th[order[1:]] - th[p] + np.pi) % (2 * np.pi) - np.pi
        # parents come before children in breadth-first order
        for v, pv, dv in zip(order[1:].tolist(), p.tolist(), d.tolist()):
            out[v] = out[pv] + dv
    return out, r


def cylinder_uv(V, F, center, A=None):
    np = _np()
    th, r = unwrap_theta(V, F, center)
    R = float(np.median(r))
    return np.stack([R * th, V[:, 2]], 1), th


def _fix_orientation(ops, UV):
    np = _np()
    _, _, det = ops.sv(UV)
    if (ops.w * (det < 0)).sum() > (ops.w * (det > 0)).sum():
        UV = UV * np.array([-1.0, 1.0])
    return UV


def _fit_scale(ops, UV):
    np = _np()
    s1, s2, det = ops.sv(UV)
    uvA = float((ops.w * np.abs(det)).sum())
    k = math.sqrt(ops.w.sum() / max(uvA, 1e-12))
    return UV * k


def max_step(ops, UV, D):
    """The largest t in (0, 1] for which UV + t D flips no triangle (smallest positive root of each det(t))."""
    np = _np()
    F = ops.F
    E1 = UV[F[:, 1]] - UV[F[:, 0]]
    E2 = UV[F[:, 2]] - UV[F[:, 0]]
    D1 = D[F[:, 1]] - D[F[:, 0]]
    D2 = D[F[:, 2]] - D[F[:, 0]]

    def cr(p, q):
        return p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]

    c = cr(E1, E2)
    b = cr(E1, D2) + cr(D1, E2)
    a = cr(D1, D2)
    t = np.full(len(F), np.inf)
    lin = np.abs(a) < 1e-14 * np.maximum(np.abs(b), 1e-300)
    with np.errstate(divide="ignore", invalid="ignore"):
        tl = -c / b
        t = np.where(lin & (tl > 0), tl, t)
        disc = b * b - 4 * a * c
        sq = np.sqrt(np.maximum(disc, 0))
        r1 = (-b - sq) / (2 * a)
        r2 = (-b + sq) / (2 * a)
        for r in (r1, r2):
            ok = ~lin & (disc >= 0) & (r > 0)
            t = np.where(ok, np.minimum(t, r), t)
    guard = ops.real & (c > 0)                 # faces already flipped may move freely (and unflip)
    t = t[guard]
    tm = float(t.min()) if len(t) else np.inf
    return tm


def _arap_loop(ops, lu, K10, UV, iters, tol, guard):
    np = _np()
    E = ops.arap_energy(UV)
    hist = []
    it = 0
    for it in range(1, iters + 1):
        a, b, c, d = ops.jac(UV)
        phi = np.arctan2(c - b, a + d)
        co, si = np.cos(phi), np.sin(phi)
        A = ops.w
        ru = ops.Gx.T @ (A * co) + ops.Gy.T @ (A * -si)
        rv = ops.Gx.T @ (A * si) + ops.Gy.T @ (A * co)
        new = UV.copy()
        for k, rhs in enumerate((ru, rv)):
            new[1:, k] = lu.solve(rhs[1:] - K10 * UV[0, k])
        D = new - UV
        t = min(1.0, 0.9 * max_step(ops, UV, D)) if guard else 1.0
        cand = UV + t * D
        En = ops.arap_energy(cand)
        tries = 0
        while En > E and tries < 12:
            t *= 0.5
            cand = UV + t * D
            En = ops.arap_energy(cand)
            tries += 1
        if En > E:
            break
        rel = (E - En) / max(E, 1e-12)
        UV, E = cand, En
        hist.append(_r(t, 3))
        if rel < tol:
            break
    return UV, E, it, hist


def arap(ops, UV, iters=ARAP_ITERS, tol=1e-5, log=None):
    """ARAP (Liu et al. 2008): local closest rotations and one global solve per iteration (vertex 0 pinned, the
    system factored once). First the plain iteration, which usually opens the few folds a start has; if faces are
    still flipped, the guarded iteration as well, whose step stops at 0.9 of the first flip of any face that is not
    flipped now (good faces stay good, flipped ones may unflip), from the start when it had no flips and from the
    plain result otherwise. The result with fewer flipped faces wins, then the lower energy. Returns (UV, record)."""
    np, sp = _np(), _sp()
    K = ops.K
    lu = sp.sparse.linalg.splu(K[1:, 1:].tocsc())
    K10 = K[1:, 0].toarray().ravel()
    E0 = ops.arap_energy(UV)
    f0 = flips(ops, UV)
    U1, E1, it1, h1 = _arap_loop(ops, lu, K10, UV, iters, tol, guard=False)
    f1 = flips(ops, U1)
    best = (f1, E1, U1, "plain", it1, h1)
    if f1 > 0:
        base = UV if f0 == 0 else U1
        U2, E2, it2, h2 = _arap_loop(ops, lu, K10, base, iters, tol, guard=True)
        f2 = flips(ops, U2)
        if (f2, E2) < (f1, E1):
            best = (f2, E2, U2, "guarded", it1 + it2, h2)
    f, E, U, mode, it, hist = best
    return U, {"iterations": it, "mode": mode, "energy_start": _r(E0 / ops.w.sum(), 6),
               "energy_end": _r(E / ops.w.sum(), 6), "flipped_start": f0, "flipped_end": f,
               "steps": hist[:5] + (["..."] if len(hist) > 5 else [])}


def overlap_share(V, F, UV, step=DEFAULT_STEP):
    """Share of the grid nodes a map covers that two faces cover at different places of the sheet."""
    try:
        _, _, info = rasterize(V, F, UV, step)
    except MeshError:                 # a map too large to grid cannot be the good one
        return 1.0
    return info["contested"] / max(info["contested"] + info["filled"], 1)


def parameterize(V, F, m_real, center, init="auto", iters=ARAP_ITERS, log=print, step=DEFAULT_STEP):
    """UV (n, 2) in voxels of surface for the disk mesh (V, F), and a record."""
    np = _np()
    ops = Ops(V, F, m_real)
    loops = boundary_loops(F, len(V))
    loop = max(loops, key=len)
    cands = {}
    rec = {"starts": {}}
    want = ["cylinder", "lscm", "tutte"] if init == "auto" else [init]
    lim = FLIP_SHARE * int(ops.real.sum())
    for name in want:
        if init == "auto" and name == "lscm" and "cylinder" in cands and cands["cylinder"][1] <= lim:
            continue                       # the winding-angle start is good: skip the slower LSCM solve
        t0 = time.time()
        try:
            if name == "lscm":
                UV = lscm(ops, V, loop)
            elif name == "cylinder":
                if center is None:
                    continue
                UV, _ = cylinder_uv(V, F, center)
            elif name == "tutte":
                ref = cands.get("lscm") or cands.get("cylinder")
                asp = 1.0
                if ref is not None:
                    sd = np.std(ref[0], axis=0)
                    asp = float(np.clip(sd[0] / max(sd[1], 1e-9), 0.05, 20))
                UV = tutte(V, F, loop, asp)
            else:
                raise MeshError("unknown --init %s" % name)
        except (np.linalg.LinAlgError, RuntimeError, ValueError) as exc:
            rec["starts"][name] = {"error": str(exc)[:200]}
            continue
        UV = _fix_orientation(ops, UV)
        UV = _fit_scale(ops, UV)
        nf = flips(ops, UV)
        e = ops.arap_energy(UV) / ops.w.sum()
        rec["starts"][name] = {"flipped": nf, "arap_energy": _r(e, 6), "seconds": _r(time.time() - t0, 2)}
        cands[name] = (UV, nf, e)
    if "tutte" not in cands and init == "auto":
        UV = _fit_scale(ops, _fix_orientation(ops, tutte(V, F, loop)))
        cands["tutte"] = (UV, flips(ops, UV), ops.arap_energy(UV) / ops.w.sum())
    if not cands:
        raise MeshError("no start could be built")
    # rank: a start with at most FLIP_SHARE of its real faces flipped by energy, then the rest by flips
    order = sorted(cands, key=lambda k: (cands[k][1] > lim, cands[k][2] if cands[k][1] <= lim else cands[k][1]))
    log("starts: %s" % ", ".join("%s %s flips, energy %.3g" % (k, cands[k][1], cands[k][2]) for k in order))
    best = None
    tried = []
    for name in order[:2]:
        t0 = time.time()
        UVa, ar = arap(ops, cands[name][0], iters=iters)
        ar["seconds"] = _r(time.time() - t0, 2)
        ar["start"] = name
        tried.append(ar)
        # Flips alone do not show a map that lies over itself, and each node it covers twice is a hole in the
        # grid. So rank by energy only maps with few flips and little overlap.
        ar["overlap"] = _r(overlap_share(V, F[ops.real], UVa, step), 5)
        good = ar["flipped_end"] <= TINY_FLIPS * int(ops.real.sum()) and ar["overlap"] <= MAX_OVERLAP
        key = (not good, ar["energy_end"], ar["flipped_end"])
        if best is None or key < best[0]:
            best = (key, name, UVa)
        if good and ar["flipped_end"] == 0 and ar["energy_end"] <= GOOD_ENERGY:
            break                          # a clean, nearly isometric map: the second start cannot add much
    rec["arap_runs"] = tried
    rec["start"] = best[1]
    UV = best[2]
    rec["flipped_after"] = flips(ops, UV)
    rec["energy_after"] = best[0][1]
    log("unwrap: from %s, %d flipped faces left, ARAP energy %.4g" % (best[1], rec["flipped_after"], best[0][1]))
    return UV, rec


def orient_uv(V, UV, theta=None):
    """Rotate so that z grows down the rows (v) and, when the winding angle is known, the angle grows along the
    columns (u); then shift to start at 0."""
    np = _np()
    M = np.c_[UV - UV.mean(0), np.ones(len(UV))]
    g, *_ = np.linalg.lstsq(M, V[:, 2], rcond=None)
    gu, gv = g[0], g[1]
    if math.hypot(gu, gv) > 1e-6:
        alpha = math.pi / 2 - math.atan2(gv, gu)
        c, s = math.cos(alpha), math.sin(alpha)
        UV = UV @ np.array([[c, s], [-s, c]])
    if theta is not None:
        ok = np.isfinite(theta)
        if ok.sum() > 3 and np.corrcoef(UV[ok, 0], theta[ok])[0, 1] < 0:
            UV = UV * np.array([-1.0, 1.0])
    return UV - UV.min(0)


# ---------------------------------------------------------------- rasterizing

def rasterize(V, F, UV, step=DEFAULT_STEP, contested_tol=CONTESTED_TOL, mode="hole", max_dim=40000):
    """Grid vertices every `step` UV units, each the barycentric 3D point of the triangle covering it. A vertex
    covered by two triangles whose points are more than contested_tol apart is contested: a hole (mode 'hole') or
    the first face's point (mode 'first', the plain projection). Returns (xyz (H, W, 3), valid, info)."""
    np = _np()
    lo = UV.min(0)
    span = UV.max(0) - lo
    W = int(math.floor(span[0] / step)) + 1
    H = int(math.floor(span[1] / step)) + 1
    if W > max_dim or H > max_dim:
        raise MeshError("grid would be %d x %d; raise --step" % (H, W))
    lo = lo + (span - np.array([W - 1, H - 1]) * step) / 2       # center the lattice in the UV box
    fu = (UV[F, 0] - lo[0]) / step
    fv = (UV[F, 1] - lo[1]) / step
    d = (fv[:, 1] - fv[:, 2]) * (fu[:, 0] - fu[:, 2]) + (fu[:, 2] - fu[:, 1]) * (fv[:, 0] - fv[:, 2])
    keep = np.abs(d) > 1e-12
    tri = np.flatnonzero(keep)
    fu, fv, d = fu[keep], fv[keep], d[keep]
    x0 = np.clip(np.ceil(fu.min(1) - 1e-9).astype(np.int64), 0, W - 1)
    x1 = np.clip(np.floor(fu.max(1) + 1e-9).astype(np.int64), 0, W - 1)
    y0 = np.clip(np.ceil(fv.min(1) - 1e-9).astype(np.int64), 0, H - 1)
    y1 = np.clip(np.floor(fv.max(1) + 1e-9).astype(np.int64), 0, H - 1)
    has = (x1 >= x0) & (y1 >= y0)
    tri, fu, fv, d, x0, x1, y0, y1 = (a[has] for a in (tri, fu, fv, d, x0, x1, y0, y1))
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    cells, order, world = [], [], []
    eps = 1e-7
    if len(tri):
        sizes, inv = np.unique(np.stack([bh, bw], 1), axis=0, return_inverse=True)
        inv = np.asarray(inv).ravel()
        for g, (h, w) in enumerate(sizes.tolist()):
            members = np.flatnonzero(inv == g)
            oy, ox = np.divmod(np.arange(h * w), w)
            per = max(1, (1 << 21) // (h * w))
            for s in range(0, len(members), per):
                mm = members[s:s + per]
                px = x0[mm, None] + ox[None, :]
                py = y0[mm, None] + oy[None, :]
                a0, a1, a2 = fu[mm, 0:1], fu[mm, 1:2], fu[mm, 2:3]
                b0, b1, b2 = fv[mm, 0:1], fv[mm, 1:2], fv[mm, 2:3]
                dd = d[mm, None]
                l0 = ((b1 - b2) * (px - a2) + (a2 - a1) * (py - b2)) / dd
                l1 = ((b2 - b0) * (px - a2) + (a0 - a2) * (py - b2)) / dd
                l2 = 1.0 - l0 - l1
                ins = (l0 >= -eps) & (l1 >= -eps) & (l2 >= -eps)
                if not ins.any():
                    continue
                ti, oi = np.nonzero(ins)
                fi = F[tri[mm[ti]]]
                pt = (l0[ti, oi][:, None] * V[fi[:, 0]] + l1[ti, oi][:, None] * V[fi[:, 1]]
                      + l2[ti, oi][:, None] * V[fi[:, 2]])
                cells.append(py[ti, oi] * W + px[ti, oi])
                order.append(tri[mm[ti]])
                world.append(pt)
    xyz = np.full((H, W, 3), -1.0)
    valid = np.zeros((H, W), bool)
    filled = contested = 0
    if cells:
        cells, order, world = np.concatenate(cells), np.concatenate(order), np.concatenate(world)
        s = np.lexsort((order, cells))
        cells, world = cells[s], world[s]
        first = np.r_[True, cells[1:] != cells[:-1]]
        grp = np.cumsum(first) - 1
        head = np.flatnonzero(first)
        far = ((world - world[head][grp]) ** 2).sum(1) > contested_tol ** 2
        bad = np.bincount(grp, weights=far.astype(float), minlength=len(head)) > 0
        contested = int(bad.sum())
        use = head if mode == "first" else head[~bad]
        flat = xyz.reshape(-1, 3)
        flat[cells[use]] = world[use]
        valid.ravel()[cells[use]] = True
        filled = int(len(use))
    return xyz, valid, {"height": H, "width": W, "step": step, "filled": filled, "contested": contested}


# ---------------------------------------------------------------- measures

def _quant(x, qs=(5, 50, 95)):
    np = _np()
    if len(x) == 0:
        return [None] * len(qs)
    return [_r(v, 3) for v in np.percentile(x, qs)]


def grid_metrics(xyz, valid, step, mesh=None, sample=20000, near=None, seed=0):
    """Method-agnostic measures of a grid: edge length over the step, angle between the grid directions, jumps
    (an edge over 3 steps: the grid crosses between layers), pinches (under 0.25 step), singular cells (a jump or
    pinch edge), folds (neighboring cells whose normals turn by more than 90 degrees: a real tight fold of the
    sheet shows here too, so compare with a reference), and, with the mesh, the share of the mesh within `near`
    voxels of the grid surface."""
    np, sp = _np(), _sp()
    out = {"nodes": int(valid.sum())}
    eh = np.linalg.norm(xyz[:, 1:] - xyz[:, :-1], axis=-1)[valid[:, 1:] & valid[:, :-1]] / step
    ev = np.linalg.norm(xyz[1:] - xyz[:-1], axis=-1)[valid[1:] & valid[:-1]] / step
    e = np.r_[eh, ev]
    out["edges"] = int(len(e))
    if len(e):
        out["edge_ratio_p5_p50_p95"] = _quant(e)
        out["edges_within_10pct"] = _r((np.abs(e - 1) <= 0.10).mean(), 4)
        out["edges_within_25pct"] = _r((np.abs(e - 1) <= 0.25).mean(), 4)
        out["median_abs_log_edge"] = _r(np.median(np.abs(np.log(np.maximum(e, 1e-9)))), 4)
        out["jump_edges"] = int((e > 3).sum())
        out["pinch_edges"] = int((e < 0.25).sum())
    c = valid[:-1, :-1] & valid[1:, :-1] & valid[:-1, 1:] & valid[1:, 1:]
    out["cells"] = int(c.sum())
    if c.any():
        P00, P01, P10, P11 = xyz[:-1, :-1], xyz[:-1, 1:], xyz[1:, :-1], xyz[1:, 1:]
        du = (P01 - P00 + P11 - P10) / 2
        dv = (P10 - P00 + P11 - P01) / 2
        n = np.cross(du, dv)
        nn = np.linalg.norm(n, axis=-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            cosang = (du * dv).sum(-1) / (np.linalg.norm(du, axis=-1) * np.linalg.norm(dv, axis=-1))
            un = n / nn[..., None]
        ang = np.degrees(np.arccos(np.clip(cosang[c & (nn > 0)], -1, 1)))
        out["grid_angle_deg_p5_p50_p95"] = _quant(ang)
        folds = np.zeros(c.shape, bool)
        for sl_a, sl_b in (((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
                           ((slice(None, -1), slice(None)), (slice(1, None), slice(None)))):
            both = c[sl_a] & c[sl_b]
            dot = (un[sl_a] * un[sl_b]).sum(-1)
            f = both & (dot < 0)
            folds[sl_a] |= f
            folds[sl_b] |= f
        out["fold_cells"] = int(folds.sum())
        el_h = np.linalg.norm(xyz[:, 1:] - xyz[:, :-1], axis=-1) / step
        el_v = np.linalg.norm(xyz[1:] - xyz[:-1], axis=-1) / step
        jump = (el_h[:-1] > 3) | (el_h[1:] > 3) | (el_v[:, :-1] > 3) | (el_v[:, 1:] > 3)
        pinch = (el_h[:-1] < 0.25) | (el_h[1:] < 0.25) | (el_v[:, :-1] < 0.25) | (el_v[:, 1:] < 0.25)
        bad = c & (jump | pinch)
        out["singular_cells"] = int(bad.sum())
        out["singular_share"] = _r(bad.sum() / c.sum(), 5)
        good = c & ~jump
        a1 = np.linalg.norm(np.cross(P01 - P00, P10 - P00), axis=-1) / 2
        a2 = np.linalg.norm(np.cross(P01 - P11, P10 - P11), axis=-1) / 2
        out["area_vx2"] = _r(float((a1 + a2)[good].sum()), 1)
    if mesh is not None:
        V, F = mesh
        near = step / 4 if near is None else near
        N, A = face_normals(V, F)
        out["mesh_area_vx2"] = _r(float(A.sum()), 1)
        if "area_vx2" in out:
            out["area_over_mesh"] = _r(out["area_vx2"] / max(A.sum(), 1e-9), 4)
        rng = np.random.default_rng(seed)
        fi = rng.choice(len(F), size=sample, p=A / A.sum())
        r1, r2 = rng.random(sample), rng.random(sample)
        sw = r1 + r2 > 1
        r1[sw], r2[sw] = 1 - r1[sw], 1 - r2[sw]
        P = V[F[fi, 0]] + r1[:, None] * (V[F[fi, 1]] - V[F[fi, 0]]) + r2[:, None] * (V[F[fi, 2]] - V[F[fi, 0]])
        if c.any():
            k = max(2, int(math.ceil(step / max(near * 0.7, 1e-6))))
            pts = []
            ii, jj = np.nonzero(c & ~jump if c.any() else c)
            for s in range(k):
                for t in range(k):
                    a_, b_ = s / k, t / k
                    pts.append((1 - a_) * (1 - b_) * xyz[ii, jj] + a_ * (1 - b_) * xyz[ii + 1, jj]
                               + (1 - a_) * b_ * xyz[ii, jj + 1] + a_ * b_ * xyz[ii + 1, jj + 1])
            Q = np.concatenate(pts + [xyz[valid]])
            dist, _ = sp.spatial.cKDTree(Q).query(P, distance_upper_bound=4 * near)
            out["mesh_covered_share"] = _r((dist <= near).mean(), 4)
            out["mesh_cover_tol_vx"] = _r(near, 2)
        else:
            out["mesh_covered_share"] = 0.0
    return out


def uv_metrics(V, F, UV):
    """Distortion of a UV map per triangle, area weighted: flipped share, stretch max(s1, 1/s2) p50 p95, area ratio
    s1 s2 p5 p95, and the conformal ratio s1/s2 p50 p95 (after a global scale to equal area)."""
    np = _np()
    ops = Ops(V, F)
    s1, s2, det = ops.sv(UV)
    A = ops.A
    k = math.sqrt(A.sum() / max(float((A * np.abs(det)).sum()), 1e-12))
    s1, s2 = s1 * k, s2 * k
    w = A / A.sum()
    flipped = det <= 0
    if w[flipped].sum() > 0.5:             # a mirrored map: count the minority orientation
        flipped = ~flipped

    def wq(x, q):
        o = np.argsort(x)
        cw = np.cumsum(w[o])
        return _r(x[o][min(np.searchsorted(cw, q), len(x) - 1)], 3)

    st = np.maximum(s1, 1 / np.maximum(s2, 1e-9))
    ar = s1 * s2
    cr = s1 / np.maximum(s2, 1e-9)
    return {"flipped_area_share": _r(w[flipped].sum(), 5), "flipped_faces": int(flipped.sum()),
            "stretch_p50": wq(st, 0.5), "stretch_p95": wq(st, 0.95),
            "area_ratio_p5": wq(ar, 0.05), "area_ratio_p95": wq(ar, 0.95),
            "conformal_p50": wq(cr, 0.5), "conformal_p95": wq(cr, 0.95)}


# ---------------------------------------------------------------- the whole conversion

def prepare(V, F, UV=None, center=None, side="auto", keep="largest", log=print, center_args=(None, None)):
    """Clean, pick a side and find the center. Returns (V, F, UV, center, record)."""
    np = _np()
    rec = {}
    V, F, UV, rec["clean"] = clean(V, F, UV, keep=keep)
    if center is None:
        center = load_center(*center_args)
    if center is None:
        center = estimate_center(V, F)
        if center is not None:
            log("center line estimated from the normals (radial cos^2 %s)" % center.fit["radial_cos2"])
    rec["center"] = center.record() if center is not None else None
    if center is not None and hasattr(center, "fit"):
        rec["center"]["fit"] = center.fit
    sh = shell_test(V, F)
    rec["shell_share"] = _r(sh, 3)
    chosen = side
    if side == "auto":
        chosen = "outer" if sh >= SHELL_SHARE else "keep"
    if chosen in ("outer", "inner"):
        if center is None:
            raise MeshError("the mesh looks two-sided (shell share %.2f) but no center line is known; give --center "
                            "X Y or --centerline FILE, or --side keep" % sh)
        F2, srec = pick_side(V, F, center, chosen)
        V, F, UV, crec = clean(V, F2, UV, keep="largest")
        srec["clean"] = {k: crec[k] for k in ("pieces", "faces_out")}
        rec["side"] = srec
        log("two-sided shell (share %.2f): kept the %s side, %d faces" % (sh, chosen, len(F)))
    else:
        rec["side"] = {"side": "keep"}
    return V, F, UV, center, rec


def check_numbers(step, iters=ARAP_ITERS, contested_tol=CONTESTED_TOL):
    """MeshError for a step, an iteration count or a tolerance no grid can be made with."""
    if not (math.isfinite(step) and step > 0):
        raise MeshError("--step must be a number above 0, not %s" % step)
    if iters < 0:
        raise MeshError("--iters must be 0 or more, not %s" % iters)
    if not contested_tol >= 0:
        raise MeshError("--contested-tol must be 0 or more, not %s" % contested_tol)


def convert_mesh(V, F, step=DEFAULT_STEP, center=None, side="auto", keep="largest", init="auto", iters=ARAP_ITERS,
                 contested_tol=CONTESTED_TOL, log=print, center_args=(None, None)):
    """(xyz, valid, record, (V, F, UV) of the disk mesh's real faces)."""
    np = _np()
    t0 = time.time()
    check_numbers(step, iters, contested_tol)
    V, F, _, center, rec = prepare(V, F, None, center, side, keep, log, center_args)
    Vd, Fd, m_real, src, drec = make_disk(V, F, center, log)
    rec["disk"] = drec
    try:
        UV, prec = parameterize(Vd, Fd, m_real, center, init=init, iters=iters, log=log, step=step)
    except (RuntimeError, np.linalg.LinAlgError) as exc:
        raise MeshError("the unwrap failed (%s)" % exc) from exc
    rec["param"] = prec
    theta = None
    if center is not None:
        theta, _ = unwrap_theta(Vd, Fd, center)
    UV = orient_uv(Vd, UV, theta)
    Fr = Fd[:m_real]
    xyz, valid, rinfo = rasterize(Vd, Fr, UV, step, contested_tol)
    if not (valid[:-1, :-1] & valid[1:, :-1] & valid[:-1, 1:] & valid[1:, 1:]).any():
        raise MeshError("the grid has %d nodes and no complete cell at step %g, so no surface: the unwrapped mesh is "
                        "%.4g x %.4g voxels; lower --step" % (valid.sum(), step, *(UV.max(0) - UV.min(0))))
    rec["raster"] = rinfo
    Vr, Fr2, UVr = remove_unreferenced(Vd, Fr, UV)
    rec["uv"] = uv_metrics(Vr, Fr2, UVr)
    rec["grid"] = grid_metrics(xyz, valid, step, mesh=(Vr, Fr2))
    rec["seconds"] = _r(time.time() - t0, 2)
    return xyz, valid, rec, (Vr, Fr2, UVr)


def plain_uv(V, F, kind, center=None):
    """The naive maps: 'plane' (the best fit plane, as projecting onto a regular grid) and 'cylinder' (R theta with
    theta unwrapped along the mesh, and z: the winding-angle cylinder with no correction)."""
    np = _np()
    if kind == "plane":
        # the plane the sheet faces most: normal = top eigenvector of sum(area n n^T), the largest projected area
        N, A = face_normals(V, F)
        w, ev = np.linalg.eigh((N * A[:, None]).T @ N)
        n = ev[:, -1]
        e1 = np.cross(n, [0.0, 0.0, 1.0])
        if np.linalg.norm(e1) < 1e-6:
            e1 = np.array([1.0, 0.0, 0.0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(n, e1)
        UV = np.stack([V @ e1, V @ e2], 1)
        return UV - UV.min(0)
    if kind == "cylinder":
        if center is None:
            return None
        UV, _ = cylinder_uv(V, F, center)
        return UV - UV.min(0)
    raise MeshError(kind)


def axis_scale(V, F, UV):
    """A mesh's own UVs scaled per axis to voxels of surface (OBJ UVs are often normalized to 0 to 1 on each axis):
    least squares of |edge|^2 = (sx du)^2 + (sy dv)^2 over every edge."""
    np = _np()
    a, b, _, _ = _edges(F, len(V))
    d3 = ((V[a] - V[b]) ** 2).sum(1)
    du = (UV[a] - UV[b]) ** 2
    k, *_ = np.linalg.lstsq(du, d3, rcond=None)
    k = np.sqrt(np.maximum(k, 1e-12))
    return UV * k


def bench_mesh(path, step=DEFAULT_STEP, side="auto", center_args=(None, None), iters=ARAP_ITERS, log=print):
    """One mesh: the same grid measures for each method."""
    check_numbers(step, iters)
    V0, F0, UV0 = read_obj(path)
    V, F, UVs, center, prep = prepare(V0, F0, UV0, None, side, "largest", log, center_args)
    rows = {}
    for kind in ("plane", "cylinder"):
        UV = plain_uv(V, F, kind, center)
        if UV is None:
            continue
        t0 = time.time()
        xyz, valid, info = rasterize(V, F, UV, step, mode="first")
        rows[kind] = {"raster": info, "grid": grid_metrics(xyz, valid, step, mesh=(V, F)),
                      "uv": uv_metrics(V, F, UV), "seconds": _r(time.time() - t0, 2)}
    if UVs is not None:
        Vs, Fs, UVs2 = V, F, UVs
        UVo = orient_uv(Vs, axis_scale(Vs, Fs, UVs2))
        xyz, valid, info = rasterize(Vs, Fs, UVo, step, mode="first")
        rows["stored_uv"] = {"raster": info, "grid": grid_metrics(xyz, valid, step, mesh=(Vs, Fs)),
                             "uv": uv_metrics(Vs, Fs, UVo)}
    xyz, valid, rec, _ = convert_mesh(V, F, step=step, center=center, side="keep", iters=iters, log=log)
    rows["mesh2tifxyz"] = {"raster": rec["raster"], "grid": rec["grid"], "uv": rec["uv"], "seconds": rec["seconds"],
                           "param": rec["param"], "disk": rec["disk"]}
    return {"mesh": str(path), "prepare": prep, "methods": rows}


# ---------------------------------------------------------------- command line

def _git_root(path):
    p = Path(os.path.abspath(path))
    for q in [p] + list(p.parents):
        if (q / ".git").exists():
            return str(q)
    return None


def write_tifxyz(path, xyz, valid, meta=None):
    """x.tif, y.tif and z.tif (float32, -1 at holes) and meta.json, with kit's standard-library TIFF writer."""
    np = _np()
    from . import vc3d_io
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate("xyz"):
        a = np.where(valid, xyz[..., i], -1.0).astype(np.float32)
        vc3d_io.write_tiff(path / f"{c}.tif", vc3d_io.raster_from_numpy(a))
    m = dict(meta or {"format": "tifxyz", "type": "seg", "scale": [0.05, 0.05]})
    if valid.any():
        p = xyz[valid]
        m["bbox"] = [p.min(0).tolist(), p.max(0).tolist()]
    (path / "meta.json").write_text(json.dumps(m, indent=2))
    return path


GRID_FILES = ("x.tif", "y.tif", "z.tif", "meta.json")


def _same_file(p, q):
    """Whether two paths name one file, through links too."""
    p, q = Path(p), Path(q)
    return (p.exists() and q.exists() and p.samefile(q)) or p.resolve() == q.resolve()


def check_file(path, inputs=(), force=False, flag="--obj-out", made=None):
    """MeshError when the output file PATH is an input (force does not lift that), exists without force, is no
    regular file or has no folder to go into. made: a folder that will exist when PATH is written."""
    path = Path(path)
    for i in inputs:
        if i and _same_file(path, i):
            raise MeshError("%s %s is the input %s; give another file" % (flag, path, i))
    if os.path.lexists(path):
        if not path.is_file():
            raise MeshError("%s %s exists and is not a file" % (flag, path))
        if not force:
            raise MeshError("%s %s exists (--force to overwrite)" % (flag, path))
    elif not path.parent.is_dir() and not (made and _same_file(path.parent, made)):
        raise MeshError("%s %s: no such folder" % (flag, path))


def check_grid_folder(out, force=False, inputs=()):
    """MeshError when the tifxyz folder OUT cannot or must not be written. Writes nothing."""
    out = Path(out)
    repo = _git_root(out)
    if repo:
        raise MeshError("%s is inside the git work tree %s; write mesh-derived grids outside git" % (out, repo))
    if os.path.lexists(out) and not out.is_dir():
        raise MeshError("%s exists and is not a folder" % out)
    if out.is_dir() and any(out.iterdir()) and not force:
        raise MeshError("%s exists and is not empty (--force to overwrite)" % out)
    for f in GRID_FILES:
        for i in inputs:
            if i and _same_file(out / f, i):
                raise MeshError("the output %s is the input %s; give another OUT" % (out / f, i))


def write_grid(out, xyz, valid, step, rec, name, force=False):
    out = Path(out)
    check_grid_folder(out, force)
    meta = {"format": "tifxyz", "type": "seg", "uuid": name, "scale": [1.0 / step, 1.0 / step],
            "area_vx2": rec["grid"].get("area_vx2"), "mesh2tifxyz": rec}
    write_tifxyz(out, xyz, valid, meta)


def _table(res):
    keys = [("contested nodes", ("raster", "contested")), ("singular share", ("grid", "singular_share")),
            ("fold cells", ("grid", "fold_cells")), ("jump edges", ("grid", "jump_edges")),
            ("pinch edges", ("grid", "pinch_edges")), ("edges within 10%", ("grid", "edges_within_10pct")),
            ("mesh covered", ("grid", "mesh_covered_share")), ("flipped area", ("uv", "flipped_area_share")),
            ("stretch p95", ("uv", "stretch_p95"))]
    names = list(res["methods"])
    lines = ["%-18s" % "" + "".join("%14s" % n for n in names)]
    for label, (a, b) in keys:
        vals = []
        for n in names:
            v = res["methods"][n].get(a, {}).get(b)
            vals.append("%14s" % ("-" if v is None else v))
        lines.append("%-18s" % label + "".join(vals))
    return lines


def add_arguments(p):
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(q):
        q.add_argument("--center", nargs=2, type=float, metavar=("X", "Y"), help="the center line as a fixed x, y")
        q.add_argument("--centerline", help="a JSON list of [x, y, z] center points (or {points: [...]})")
        q.add_argument("--side", choices=["auto", "outer", "inner", "keep"], default="auto",
                       help="for a two-sided shell: keep the side facing away from the center (outer) or toward it "
                            "(inner); auto splits only when the shell test says two-sided (default)")
        q.add_argument("--step", type=float, default=DEFAULT_STEP,
                       help="grid step in voxels of surface (default 20, villa's tifxyz step, meta scale 0.05)")
        q.add_argument("--iters", type=int, default=ARAP_ITERS, help="ARAP iterations at most (default 80)")
        q.add_argument("--json", action="store_true", help="print the full record as JSON (progress lines off)")

    c = sub.add_parser("convert", help="MESH.obj to a tifxyz folder")
    c.add_argument("mesh", help="a Wavefront OBJ triangle (or polygon) mesh in voxels, z along the scroll axis")
    c.add_argument("out", help="the tifxyz folder to write (outside any git work tree)")
    common(c)
    c.add_argument("--init", choices=["auto", "lscm", "cylinder", "tutte"], default="auto",
                   help="the unwrap's start: auto tries the winding-angle cylinder (with a center), LSCM and Tutte "
                        "and keeps the best (default)")
    c.add_argument("--all-pieces", action="store_true", help="convert every piece (OUT_1, OUT_2, ...) instead of "
                   "only the largest")
    c.add_argument("--contested-tol", type=float, default=CONTESTED_TOL,
                   help="a grid node two faces put more than this many voxels apart is a hole (default 2)")
    c.add_argument("--obj-out", help="also write the cleaned mesh with its new UVs (voxels) as OBJ "
                   "(one piece only: ignored when --all-pieces finds several)")
    c.add_argument("--uuid", help="meta.json uuid (default: the mesh file's name)")
    c.add_argument("--force", action="store_true", help="overwrite a non-empty OUT and an existing --obj-out file (never an input)")
    i = sub.add_parser("info", help="topology and shell report for a mesh")
    i.add_argument("mesh", help="a Wavefront OBJ mesh")
    common(i)
    b = sub.add_parser("bench", help="plane, cylinder, stored UVs and this tool, side by side")
    b.add_argument("mesh", nargs="+", help="one or more Wavefront OBJ meshes")
    common(b)
    b.add_argument("--out", help="write the records as JSON here (refused when the file exists, without --force)")
    b.add_argument("--force", action="store_true", help="overwrite an existing --out file (never an input)")
    return p


def run(args):
    log = (lambda *a: None) if getattr(args, "json", False) else (lambda s: print("  " + s, file=sys.stderr))
    cargs = (args.center, args.centerline)
    try:
        check_numbers(args.step, args.iters, getattr(args, "contested_tol", CONTESTED_TOL))
        if args.cmd == "info":
            V, F, UV = read_obj(args.mesh)
            V, F, UV, center, rec = prepare(V, F, UV, None, args.side, "largest", log, cargs)
            loops = boundary_loops(F, len(V))
            rec["boundary_loops"] = len(loops)
            if center is not None:
                rec["loop_windings"] = [_r(winding(center, V, L), 2) for L in loops][:20]
            rec["euler"] = euler(V, F)
            rec["has_uv"] = UV is not None
            res = rec
        elif args.cmd == "convert":
            inputs = (args.mesh, args.centerline)
            check_grid_folder(args.out, args.force, inputs)           # before the long part
            if args.obj_out:
                check_file(args.obj_out, inputs, args.force, made=args.out)
                if any(_same_file(args.obj_out, p) for p in [args.out] + [Path(args.out) / f for f in GRID_FILES]):
                    raise MeshError("--obj-out %s is part of OUT; give another file" % args.obj_out)
            V, F, _ = read_obj(args.mesh)
            name = args.uuid or Path(args.mesh).stem
            pieces = [(V, F)]
            if args.all_pieces:
                V1, F1, _, _ = clean(V, F, keep="all")
                k, lab = components(F1, len(V1))
                pieces = [(V1, F1[lab == j]) for j in range(k)]
                for j in range(k if k > 1 else 0):
                    check_grid_folder("%s_%d" % (args.out, j + 1), args.force, inputs)
            res = {"pieces": []}
            for j, (Vp, Fp) in enumerate(pieces):
                out = args.out if len(pieces) == 1 else "%s_%d" % (args.out, j + 1)
                try:
                    xyz, valid, rec, (Vr, Fr, UVr) = convert_mesh(
                        Vp, Fp, step=args.step, side=args.side, init=args.init, iters=args.iters,
                        contested_tol=args.contested_tol, log=log, center_args=cargs)
                except MeshError as exc:
                    if len(pieces) == 1:
                        raise
                    res["pieces"].append({"out": out, "error": str(exc)})
                    continue
                rec["source"] = Path(args.mesh).name
                write_grid(out, xyz, valid, args.step, rec, name if len(pieces) == 1 else "%s_%d" % (name, j + 1),
                           force=args.force)
                if args.obj_out and len(pieces) == 1:
                    write_obj(args.obj_out, Vr, Fr, UVr)
                res["pieces"].append(dict(rec, out=out))
        else:
            if args.out:
                check_file(args.out, tuple(args.mesh) + (args.centerline,), args.force, "--out")
            res = {"meshes": [bench_mesh(m, step=args.step, side=args.side, center_args=cargs, iters=args.iters,
                                         log=log) for m in args.mesh]}
            if args.out:
                Path(args.out).write_text(json.dumps(res, indent=1))
    except (MeshError, OSError) as exc:
        print("mesh2tifxyz: %s" % exc, file=sys.stderr)
        return 2
    # --all-pieces records a piece it could not convert and goes on; the exit code says so
    code = 1 if args.cmd == "convert" and any("error" in p for p in res["pieces"]) else 0
    if args.json:
        print(json.dumps(res, indent=1))
        return code
    if args.cmd == "info":
        cl = res["clean"]
        print("%s: %d faces after cleaning (%d pieces in, largest kept), %d boundary loops, Euler %d"
              % (args.mesh, cl["faces_out"], cl["pieces"], res["boundary_loops"], res["euler"]))
        print("  shell share %.2f (two-sided above %.2f), side: %s" % (res["shell_share"], SHELL_SHARE,
                                                                       res["side"]["side"]))
        if res.get("loop_windings"):
            print("  loop windings around the center: %s" % res["loop_windings"])
        print("  center: %s" % ((res["center"] or {}).get("source") or "unknown"))
    elif args.cmd == "convert":
        for p in res["pieces"]:
            if "error" in p:
                print("%s: skipped (%s)" % (p["out"], p["error"]))
                continue
            g, r = p["grid"], p["raster"]
            print("wrote %s: grid %d x %d at step %g, %d nodes, %d contested, singular share %s, %s of the mesh "
                  "covered, edges within 10%%: %s" % (p["out"], r["height"], r["width"], r["step"], g["nodes"],
                                                    r["contested"], g.get("singular_share"),
                                                    g.get("mesh_covered_share"), g.get("edges_within_10pct")))
    else:
        for m in res["meshes"]:
            print(m["mesh"])
            for line in _table(m):
                print("  " + line)
    return code


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.mesh2tifxyz", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(p)
    args = p.parse_args(argv)
    if sys.stdout.isatty() and not getattr(args, "json", False):
        try:
            from . import termstyle
            termstyle.script()
        except Exception:
            pass
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
