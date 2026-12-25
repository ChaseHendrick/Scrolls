"""Synthetic sheet meshes for kit mesh2tifxyz: spirals with a Z fold, rings, holes, two-sided shells.

All in voxels with the scroll axis along z and the center line at (cx, cy). Triangles come from a Delaunay
triangulation of random points in the sheet's own (t, z) domain, so they are irregular like a mesher's output.
"""

import math

import numpy as np


def _delaunay(P):
    from scipy.spatial import Delaunay
    return Delaunay(P).simplices.astype(np.int64)


def spiral_curve(t, r0=120.0, pitch=40.0, fold=True, fold_at=4.0, fold_depth=2.4, fold_width=0.35, gap=22.0):
    """(theta, r) along the cross-section. With fold, theta runs backward for a while around t = fold_at (a Z fold)
    while r steps out by `gap`, so the three layers of the fold do not meet."""
    t = np.asarray(t, float)
    theta = t.copy()
    r = r0 + pitch * t / (2 * math.pi)
    if fold:
        # theta' = 1 - fold_depth * exp(-((t - fold_at) / fold_width)^2 / 2)
        from math import erf, sqrt
        k = fold_depth * fold_width * sqrt(math.pi / 2)
        e = np.array([erf((x - fold_at) / (fold_width * sqrt(2))) for x in t.ravel()]).reshape(t.shape)
        theta = t - k * (e + 1)
        r = r + gap * (e + 1) / 2
    return theta, r


def spiral_mesh(t0=0.0, t1=9.0, height=240.0, n=5000, seed=0, center=(1000.0, 1000.0), fold=True, hole=None,
                **kw):
    """A spiral sheet over t in [t0, t1] (radians of the unfolded curve) and z in [0, height]."""
    rng = np.random.default_rng(seed)
    # density by arc length: sample t on a fine curve and pick points uniformly in (arc, z)
    tt = np.linspace(t0, t1, 4000)
    th, r = spiral_curve(tt, fold=fold, **kw)
    xy = np.stack([r * np.cos(th), r * np.sin(th)], 1)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    L = s[-1]
    m_edge = max(6, int(L / 8))
    z_edge = max(4, int(height / 8))
    P = [np.stack([rng.uniform(0, L, n), rng.uniform(0, height, n)], 1)]
    P.append(np.stack([np.linspace(0, L, m_edge), np.zeros(m_edge)], 1))
    P.append(np.stack([np.linspace(0, L, m_edge), np.full(m_edge, height)], 1))
    P.append(np.stack([np.zeros(z_edge), np.linspace(0, height, z_edge)], 1))
    P.append(np.stack([np.full(z_edge, L), np.linspace(0, height, z_edge)], 1))
    P = np.concatenate(P)
    F = _delaunay(P)
    if hole is not None:
        hc, hr = hole
        C = P[F].mean(1)
        F = F[np.hypot(C[:, 0] - hc[0] * L, C[:, 1] - hc[1] * height) > hr]
    tq = np.interp(P[:, 0], s, tt)
    thq, rq = spiral_curve(tq, fold=fold, **kw)
    V = np.stack([center[0] + rq * np.cos(thq), center[1] + rq * np.sin(thq), P[:, 1]], 1)
    used = np.zeros(len(V), bool)
    used[F.ravel()] = True
    remap = np.cumsum(used) - 1
    return V[used], remap[F[:, :]], P[used]


def ring_mesh(radius=200.0, height=200.0, nt=120, nz=20, center=(500.0, 500.0), jitter=0.2, seed=0):
    """A closed ring (a full turn around the center line, open at both ends), quads split into triangles."""
    rng = np.random.default_rng(seed)
    th = np.linspace(0, 2 * math.pi, nt, endpoint=False)
    z = np.linspace(0, height, nz)
    T, Z = np.meshgrid(th, z)
    T = T + rng.uniform(-jitter, jitter, T.shape) * (2 * math.pi / nt)
    V = np.stack([center[0] + radius * np.cos(T), center[1] + radius * np.sin(T), Z], -1).reshape(-1, 3)
    idx = np.arange(nt * nz).reshape(nz, nt)
    a = idx[:-1]
    b = np.roll(idx, -1, axis=1)[:-1]
    c = idx[1:]
    d = np.roll(idx, -1, axis=1)[1:]
    F = np.concatenate([np.stack([a, b, d], -1).reshape(-1, 3), np.stack([a, d, c], -1).reshape(-1, 3)])
    return V, F


def shell_from_sheet(V, F, thickness=4.0):
    """Both faces of a thin sheet: the sheet moved half the thickness each way along its vertex normals, the back
    copy reversed, and the rims joined by a strip, so the result is closed."""
    import kit.mesh2tifxyz as m
    N, A = m.face_normals(V, F)
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, F[:, k], N * A[:, None])
    vn /= np.maximum(np.linalg.norm(vn, axis=1), 1e-9)[:, None]
    n = len(V)
    Vs = np.concatenate([V + vn * thickness / 2, V - vn * thickness / 2])
    Fs = [F, F[:, [0, 2, 1]] + n]
    for L in m.boundary_loops(F, n):
        Ln = np.roll(L, -1)
        # boundary half-edge L -> Ln on the front; the strip runs Ln -> L on the front side
        Fs.append(np.stack([Ln, L, L + n], 1))
        Fs.append(np.stack([Ln, L + n, Ln + n], 1))
    return Vs, np.concatenate(Fs)
