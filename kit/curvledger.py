"""Curvature ledger: how much of a mesh's stretch no flattening can remove, vertex by vertex.

Papyrus barely stretches, so a correct mesh of one sheet can be laid flat however the scroll was crushed: bending does
not change its Gaussian curvature, which is near 0 (Gauss's theorema egregium). On a triangle mesh the curvature at an
interior vertex v is the angle defect

    delta_v = 2 pi - (sum of the triangle angles at v)

The floor. In any flattening that does not fold and goes round v once, the n triangle angles around v sum to exactly 2 pi. They change by
delta_v in total, so at least one of them changes by |delta_v| / n or more. A linear map whose singular values have
ratio kappa >= 1 turns a direction by at most arcsin((kappa - 1) / (kappa + 1)), so it changes an angle by at most
twice that. Hence at least one triangle around v has

    kappa >= (1 + sin(|delta_v| / (2 n))) / (1 - sin(|delta_v| / (2 n)))

This argument about piecewise linear flattenings of this triangulation is made by hand, not computer-checked. Stretch
above the floor may come from the flattener; the floor itself comes from the mesh, and only moving vertices removes
it. The floor is for one vertex at a time, so a low floor does not promise that a good flattening exists.

Grid and triangles: the tifxyz grid P (H, W, 3) with valid (H, W). Each quad (a = [i, j], b = [i, j+1], c = [i+1, j],
d = [i+1, j+1]) is cut into triangles (a, b, c) and (d, c, b), so an interior vertex has exactly 6 triangles. The grid
itself is the flattening a tifxyz carries.

Reads the geometry of a mesh only: no labels, ink or CT.
"""

import math

SCHEMA = "curvledger/2"
KAPPA_GATE = 1.5625        # 1.25 / 0.8: a triangle stretched 25 percent one way and shrunk 20 percent the other
NOISE_VOX = 0.25           # planted vertex noise of the cylinder control, voxels


def _np():
    import numpy
    return numpy


def _angle(u, v):
    np = _np()
    nu = np.linalg.norm(u, axis=-1)
    nv = np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        c = (u * v).sum(-1) / (nu * nv)
    return np.arccos(np.clip(c, -1.0, 1.0))


def triangles(P, valid):
    """Per quad, the two triangles' corner angles and areas: ang (H-1, W-1, 2, 3), area (H-1, W-1, 2), q (H-1, W-1).

    Triangle 0 is (a, b, c), triangle 1 is (d, c, b); angles in corner order. A quad counts only with four valid,
    finite corners and two triangles of positive area."""
    np = _np()
    P = np.asarray(P, dtype=np.float64)
    valid = np.asarray(valid, bool) & np.isfinite(P).all(-1)
    a, b, c, d = P[:-1, :-1], P[:-1, 1:], P[1:, :-1], P[1:, 1:]
    q = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    ang = np.full(q.shape + (2, 3), np.nan)
    area = np.full(q.shape + (2,), np.nan)
    for t, (p0, p1, p2) in enumerate(((a, b, c), (d, c, b))):
        ang[..., t, 0] = _angle(p1 - p0, p2 - p0)
        ang[..., t, 1] = _angle(p0 - p1, p2 - p1)
        ang[..., t, 2] = _angle(p0 - p2, p1 - p2)
        area[..., t] = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=-1)
    q = q & (area > 1e-12).all(-1) & np.isfinite(ang).all((-1, -2))
    ang[~q] = np.nan
    area[~q] = np.nan
    return ang, area, q


def angle_defects(P, valid):
    """delta (H, W): 2 pi minus the angle sum at each interior vertex whose 4 quads all count, else nan.

    Also returns the vertex area (a third of its triangles' area, H, W) and the per-quad mask q."""
    np = _np()
    ang, area, q = triangles(P, valid)
    H, W = q.shape[0] + 1, q.shape[1] + 1
    s = np.zeros((H, W))
    A = np.zeros((H, W))
    n = np.zeros((H, W), int)
    z = np.where(q[..., None, None], ang, 0.0)
    za = np.where(q[..., None], area, 0.0)
    # triangle 0 (a, b, c): a = [i, j], b = [i, j+1], c = [i+1, j]; triangle 1 (d, c, b): d = [i+1, j+1]
    corners = (((0, 0), 0, 0), ((0, 1), 0, 1), ((1, 0), 0, 2), ((1, 1), 1, 0), ((1, 0), 1, 1), ((0, 1), 1, 2))
    for (di, dj), t, k in corners:
        s[di:di + H - 1, dj:dj + W - 1] += z[..., t, k]
        A[di:di + H - 1, dj:dj + W - 1] += za[..., t] / 3.0
        n[di:di + H - 1, dj:dj + W - 1] += q.astype(int)
    full = np.zeros((H, W), bool)
    full[1:-1, 1:-1] = q[:-1, :-1] & q[:-1, 1:] & q[1:, :-1] & q[1:, 1:]
    delta = np.where(full, 2 * math.pi - s, np.nan)
    return delta, np.where(full, A, np.nan), q


def kappa_floor(delta, n_tri=6):
    """The anisotropy at least one triangle around each vertex must have under any flattening (nan stays nan)."""
    np = _np()
    x = np.sin(np.minimum(np.abs(delta) / (2.0 * n_tri), math.pi / 2 - 1e-9))
    return (1 + x) / (1 - x)


def uv_sign(uv):
    """Sign of each triangle's area in a flattening uv (H, W, 2): (H-1, W-1, 2), 0 where it has collapsed."""
    np = _np()
    uv = np.asarray(uv, dtype=np.float64)
    a, b, c, d = uv[:-1, :-1], uv[:-1, 1:], uv[1:, :-1], uv[1:, 1:]
    out = []
    for u0, u1, u2 in ((a, b, c), (d, c, b)):
        e, f = u1 - u0, u2 - u0
        det = e[..., 0] * f[..., 1] - e[..., 1] * f[..., 0]
        out.append(np.where(np.abs(det) > 1e-12, np.sign(det), 0.0))
    return np.stack(out, -1)


def triangle_kappa(P, q, uv):
    """sigma1 / sigma2 of each triangle's map between a flattening uv (H, W, 2) and the mesh P: (H-1, W-1, 2)."""
    np = _np()
    P = np.asarray(P, dtype=np.float64)
    uv = np.asarray(uv, dtype=np.float64)
    a, b, c, d = P[:-1, :-1], P[:-1, 1:], P[1:, :-1], P[1:, 1:]
    ua, ub, uc, ud = uv[:-1, :-1], uv[:-1, 1:], uv[1:, :-1], uv[1:, 1:]
    out = []
    for (p0, p1, p2), (u0, u1, u2) in (((a, b, c), (ua, ub, uc)), ((d, c, b), (ud, uc, ub))):
        E = np.stack([p1 - p0, p2 - p0], -1)              # (.., 3, 2) mesh edges
        U = np.stack([u1 - u0, u2 - u0], -1)              # (.., 2, 2) plane edges
        with np.errstate(invalid="ignore", divide="ignore"):
            det = U[..., 0, 0] * U[..., 1, 1] - U[..., 0, 1] * U[..., 1, 0]
            Ui = np.stack([np.stack([U[..., 1, 1], -U[..., 0, 1]], -1),
                           np.stack([-U[..., 1, 0], U[..., 0, 0]], -1)], -2) / det[..., None, None]
            J = E @ Ui                                     # (.., 3, 2) Jacobian plane -> mesh
            G = np.swapaxes(J, -1, -2) @ J
            tr = G[..., 0, 0] + G[..., 1, 1]
            dt = G[..., 0, 0] * G[..., 1, 1] - G[..., 0, 1] ** 2
            disc = np.sqrt(np.maximum(tr * tr / 4 - dt, 0))
            l1 = tr / 2 + disc
            l2 = np.maximum(tr / 2 - disc, 1e-300)
            k = np.sqrt(l1 / l2)
        out.append(np.where(q & (np.abs(det) > 1e-12), k, np.nan))
    return np.stack(out, -1)


def ring_max(tri_val, shape):
    """Per vertex, the largest value over its (up to 6) triangles; tri_val (H-1, W-1, 2) as triangles()."""
    np = _np()
    H, W = shape
    out = np.full((H, W), -np.inf)
    t = np.where(np.isfinite(tri_val), tri_val, -np.inf)
    corners = (((0, 0), 0), ((0, 1), 0), ((1, 0), 0), ((1, 1), 1), ((1, 0), 1), ((0, 1), 1))
    for (di, dj), k in corners:
        sl = out[di:di + H - 1, dj:dj + W - 1]
        np.maximum(sl, t[..., k], out=sl)
    return np.where(np.isfinite(out), out, np.nan)


def grid_uv(shape, step_i=1.0, step_j=1.0):
    np = _np()
    H, W = shape
    i, j = np.meshgrid(np.arange(H, dtype=float), np.arange(W, dtype=float), indexing="ij")
    return np.stack([j * step_j, i * step_i], -1)


def quad_score(delta):
    """Per quad, the largest |delta| over its 4 corners (nan where no corner has a defect)."""
    np = _np()
    a = np.abs(delta)
    st = np.stack([a[:-1, :-1], a[:-1, 1:], a[1:, :-1], a[1:, 1:]], 0)
    with np.errstate(invalid="ignore"):
        allnan = ~np.isfinite(st).any(0)
        m = np.nanmax(np.where(np.isfinite(st), st, -1.0), 0)
    return np.where(allnan, np.nan, m)


def auc(pos, neg):
    """P(score of a positive > score of a negative), ties half; nan scores dropped. None if a side is empty."""
    np = _np()
    from scipy.stats import rankdata
    pos = np.asarray(pos, float)
    neg = np.asarray(neg, float)
    pos = pos[np.isfinite(pos)]
    neg = neg[np.isfinite(neg)]
    if pos.size == 0 or neg.size == 0:
        return None
    ranks = rankdata(np.concatenate([pos, neg]))
    rp = ranks[:pos.size].sum()
    return float((rp - pos.size * (pos.size + 1) / 2) / (pos.size * neg.size))


def ledger(P, valid, step_i=1.0, step_j=1.0, uv=None, voxel_um=None):
    """The ledger of one mesh: defect statistics, the floor, the carried flattening's anisotropy and the floor check.

    uv defaults to the grid itself (the flattening a tifxyz carries). Returns (report, arrays)."""
    np = _np()
    P = np.asarray(P, dtype=np.float64)
    delta, Av, q = angle_defects(P, valid)
    H, W = delta.shape
    fl = kappa_floor(delta)
    if uv is None:
        uv = grid_uv((H, W), step_i, step_j)
    kt = triangle_kappa(P, q, uv)
    km = ring_max(kt, (H, W))
    # The floor speaks only of flattenings that do not fold: leave out vertices with a flipped or collapsed triangle.
    sign = np.where(q[..., None], uv_sign(uv), np.nan)
    main_sign = 1.0 if np.nansum(sign) >= 0 else -1.0
    folded = q[..., None] & (sign != main_sign)
    near_fold = ring_max(folded.astype(float), (H, W)) > 0
    full = np.isfinite(delta)
    m = full & np.isfinite(km) & ~near_fold
    viol = m & (km < fl * (1 - 1e-9))
    d = np.abs(delta[np.isfinite(delta)])
    to_cm2 = (voxel_um * 1e-4) ** 2 if voxel_um else None
    ang, area, _ = triangles(P, valid)
    qa = np.nansum(area, -1)
    fq = ring_quads(fl, q)
    rep = {
        "schema": SCHEMA, "grid": [H, W], "quads": int(q.sum()), "vertices": int(np.isfinite(delta).sum()),
        "defect": {"sum": float(np.nansum(delta)), "abs_sum": float(d.sum()) if d.size else 0.0,
                   "p50": float(np.percentile(d, 50)) if d.size else None,
                   "p95": float(np.percentile(d, 95)) if d.size else None,
                   "max": float(d.max()) if d.size else None},
        "floor": {"p50": float(np.nanpercentile(fl, 50)) if d.size else None,
                  "p95": float(np.nanpercentile(fl, 95)) if d.size else None,
                  "max": float(np.nanmax(fl)) if d.size else None,
                  "quads_over_gate": int((fq > KAPPA_GATE).sum()),
                  "area_over_gate_cm2": (float(qa[fq > KAPPA_GATE].sum()) * to_cm2) if to_cm2 else None},
        "carried": {"kappa_ring_p50": float(np.nanpercentile(km[m], 50)) if m.any() else None,
                    "kappa_ring_p95": float(np.nanpercentile(km[m], 95)) if m.any() else None},
        "floor_check": {"vertices": int(m.sum()), "left_out": int((full & ~m).sum()),
                        "folded_triangles": int(folded.sum()), "violations": int(viol.sum()),
                        "ok": bool(m.any() and not viol.any())},
        "kappa_gate": KAPPA_GATE,
        "total_cm2": (float(np.nansum(qa)) * to_cm2) if to_cm2 else None,
        "note": "Geometry of a mesh only. The floor holds for every piecewise linear flattening of this triangulation "
                "that does not fold.",
    }
    return rep, {"delta": delta, "vertex_area": Av, "floor": fl, "kappa_ring": km, "quad_score": quad_score(delta),
                 "floor_quad": fq, "q": q}


def ring_quads(vertex_val, q):
    """Per quad, the largest vertex value over its 4 corners, nan where none is finite or the quad does not count."""
    np = _np()
    v = np.where(np.isfinite(vertex_val), vertex_val, -np.inf)
    st = np.maximum.reduce([v[:-1, :-1], v[:-1, 1:], v[1:, :-1], v[1:, 1:]])
    return np.where(q & np.isfinite(st), st, np.nan)


def gauss_bonnet_patch(P, valid):
    """Interior defect sum + boundary geodesic turning for a full rectangular grid (all valid); must equal 2 pi.

    The boundary turning at a boundary vertex is pi minus its angle sum (corners included). Returns the total."""
    np = _np()
    ang, area, q = triangles(P, valid)
    if not q.all():
        raise ValueError("gauss_bonnet_patch needs a fully valid grid")
    H, W = q.shape[0] + 1, q.shape[1] + 1
    s = np.zeros((H, W))
    corners = (((0, 0), 0, 0), ((0, 1), 0, 1), ((1, 0), 0, 2), ((1, 1), 1, 0), ((1, 0), 1, 1), ((0, 1), 1, 2))
    for (di, dj), t, k in corners:
        s[di:di + H - 1, dj:dj + W - 1] += ang[..., t, k]
    inner = np.zeros((H, W), bool)
    inner[1:-1, 1:-1] = True
    return float((2 * math.pi - s[inner]).sum() + (math.pi - s[~inner]).sum())


# ---------- planted meshes for the controls and tests

def cylinder(H=40, W=120, step=20.0, R=1500.0, noise=0.0, seed=0):
    """An exact cylinder sampled at arc length steps (developable: every defect 0 up to noise)."""
    np = _np()
    rng = np.random.default_rng(seed)
    i, j = np.meshgrid(np.arange(H, dtype=float), np.arange(W, dtype=float), indexing="ij")
    th = j * step / R
    P = np.stack([R * np.cos(th), R * np.sin(th), i * step], -1)
    if noise:
        P = P + rng.normal(0, noise, P.shape)
    return P, np.ones((H, W), bool)


def sphere_cap(H=41, W=41, step=20.0, R=600.0):
    """A sphere cap (K = 1 / R^2 everywhere): the defects must sum to about K times the area."""
    np = _np()
    i, j = np.meshgrid(np.arange(H, dtype=float) - H // 2, np.arange(W, dtype=float) - W // 2, indexing="ij")
    x, y = j * step, i * step
    z = np.sqrt(np.maximum(R * R - x * x - y * y, 0))
    return np.stack([x, y, z], -1), np.ones((H, W), bool)


def switch_step(H=40, W=120, step=20.0, R=1500.0, pitch=14.0, j0=60, i0=10, i1=30):
    """A cylinder whose columns j >= j0 on rows i0..i1 step out by half a pitch along the normal: a switch that
    starts and ends inside the mesh. Returns P, valid and the planted switch-quad mask (quads touching the step)."""
    np = _np()
    P, v = cylinder(H, W, step, R)
    n = P.copy()
    n[..., 2] = 0
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    m = np.zeros((H, W), bool)
    m[i0:i1, j0:] = True
    P = P + np.where(m[..., None], 0.5 * pitch * n, 0)
    sw = np.zeros((H - 1, W - 1), bool)
    edge = np.zeros((H, W), bool)
    edge[i0:i1, j0] = True
    edge[i0, j0:] = True
    edge[i1 - 1, j0:] = True
    ei, ej = np.nonzero(edge)
    for a, b in zip(ei, ej):
        sw[max(a - 1, 0):min(a + 1, H - 1), max(b - 1, 0):min(b + 1, W - 1)] = True
    return P, v, sw


def controls(seed=0):
    """Planted checks; each can fail. Returns a list of dicts with name, ok, value and want."""
    np = _np()
    out = []
    P, v = cylinder(noise=NOISE_VOX, seed=seed)
    rep, arr = ledger(P, v)
    out.append({"name": "cylinder_noise_floor", "value": rep["floor"]["p95"],
                "ok": rep["floor"]["p95"] is not None and rep["floor"]["p95"] < 1.01,
                "want": "an exact cylinder with 0.25 voxel noise: floor p95 under 1.01 (defects at noise level)"})
    P, v = sphere_cap()
    d, A, q = angle_defects(P, v)
    K = 1 / 600.0 ** 2
    ratio = float(np.nansum(d) / (K * np.nansum(A)))
    out.append({"name": "sphere_cap_gauss", "value": ratio, "ok": abs(ratio - 1) < 0.05,
                "want": "sphere cap R 600: defect sum / (K area) within 5 percent of 1"})
    P, v = sphere_cap(21, 21, 20.0, 300.0)
    gb = gauss_bonnet_patch(P, v)
    out.append({"name": "gauss_bonnet", "value": gb, "ok": abs(gb - 2 * math.pi) < 1e-6,
                "want": "interior defects plus boundary turning equal 2 pi"})
    P, v, sw = switch_step()
    rep, arr = ledger(P, v)
    qs = arr["quad_score"]
    a = auc(qs[sw], qs[~sw & arr["q"]])
    out.append({"name": "planted_switch_auc", "value": a, "ok": a is not None and a >= 0.8,
                "want": "a half-pitch step ending inside the mesh: switch quads above the rest at AUC 0.8 or more"})
    out.append({"name": "floor_check_switch", "value": rep["floor_check"]["violations"], "ok": rep["floor_check"]["ok"],
                "want": "the grid flattening never falls below the floor"})
    rng = np.random.default_rng(seed)
    Pp, vv = cylinder()
    uv = grid_uv(vv.shape, 20.0, 20.0) + rng.normal(0, 3.0, vv.shape + (2,))
    rep2, _ = ledger(P, v, uv=uv)
    out.append({"name": "floor_check_perturbed_uv", "value": rep2["floor_check"]["violations"],
                "ok": rep2["floor_check"]["ok"], "want": "a perturbed flattening of the switch mesh stays above the floor"})
    return out
