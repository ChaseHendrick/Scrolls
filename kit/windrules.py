"""windrules: consistency rules every correct trace and winding count obeys, checked without labels.

  python3 -m kit windrules rules [--json]
  python3 -m kit windrules trace TIFXYZ --umbilicus U [--along cols|rows] [--pitch P] [--max-list N] [--json]
  python3 -m kit windrules points POINTS --umbilicus U [--pitch P] [--bins B] [--zband DZ] [--json]
  python3 -m kit windrules power [--n N] [--seed S] [--noise SIGMA] [--json]

A rolled papyrus obeys rules that need no labels: its windings nest in order around the scroll's axis, one turn
further along the sheet is one sheet spacing further out (or in), a sheet never crosses itself, and two rows of one
traced sheet lie on the same winding. A trace or winding count that breaks a rule is wrong somewhere, or its umbilicus
is. The rules read only a method's own output (a mesh or labeled points), never CT or labels.

Rules on a traced surface (`trace`, a tifxyz grid; each row a curve along the sheet at about constant z, or each
column with --along rows). About the umbilicus c(z) every vertex has a radius r and an angle; the angle is unwrapped
along each contiguous run of a row.

  NEST   one turn further along a run, at the same angle, the trace must be at least half a local spacing further
         out (or in, for a run that goes inward): s * dr >= 0.5 p, where dr is the radius change over exactly one
         turn, s the run's direction and p the local spacing (the median of the positive s * dr of the row, or of
         the whole trace for a row with fewer than 20 pairs, or --pitch). A trace
         that slipped inward onto the turn it already traced fails here.
  SKIP   one turn must not be more than one and a half spacings: s * dr <= 1.5 p. A trace that jumped outward over a
         winding fails here.
  CROSS  the curve of a row (one slice through the sheet, all its runs) must not cross itself in the plane
         perpendicular to the axis (proper segment intersections; neighboring segments excluded).
  AGREE  vertical neighbors (the same column in two adjacent rows) lie on the same winding: their radii differ by
         less than half a local spacing. A band of rows that switched windings fails along its edges.
         Real sheets tilt, so on real traces with rows far apart use --agree-mode tilt: each step is measured
         against the closest neighboring row step (if under agree_tilt spacings), so smooth tilt passes and a
         band edge, a jump of about one spacing between steady rows, still fails. A step over agree_tilt with no
         neighboring step under it is not judged (counted as too_steep): resample rows closer together there. Blind spot: two adjacent rows
         that each jump the same way look like tilt. The default is level.
  SAG    a filled hole is not a flat chord. For each scale w (sag_scales, columns) and center c of a run, D is the
         mean radius over [c - w/4, c + w/4) minus the line through the two flank means ([c - 3w/4, c - w/2) and
         [c + w/2, c + 3w/4), in unwrapped angle), averaged over sag_band (3) consecutive rows and divided by its
         noise (the vertex noise from second differences of the radius). On a sheet about the umbilicus D is noise;
         a straight chord across a span sags toward the axis, so D < 0. A band is flagged when all three hold:
         inward z above sag_z (6); above sag_ratio (1.5) times the largest outward z at that scale in columns more
         than sag_far (6) w/4 away (the trace's own waviness is the control); and each row of the band is straight
         across [c - w/2, c + w/2) in the axial slice (residual variance of a line fit at most sag_flat (2) times
         the vertex noise), because a natural dent curves. A chord that sags more than half a spacing also fails
         NEST and SKIP; SAG catches the shorter ones.

Rules on labeled points (`points`, a winding counter's output: x, y, z and an integer winding label w, with the
counter's seam at angle 0 unless --seam). Points are grouped in z bands and angle bins that do not straddle the seam,
and radially sorted points are split into sheets wherever the radial gap exceeds 0.4 spacings.

  ORDER  a sheet further out never has a smaller label than one further in.
  STEP   radially adjacent sheets less than 1.5 spacings apart differ by exactly 1.
  SPLIT  points of one sheet (in one cell) share one label.

Every rule can fail: `power` plants kit planted's defects (switch, lens, skip, merger, hole, bridged hole) into spiral
surfaces with known windings, adds vertex noise, and reports the share each rule flags, beside the clean and hole
twins, which must stay unflagged (the share flagged wrongly). The rules do not say a passing trace is right: a trace can
obey them all and still sit on the wrong sheet everywhere. They are a necessary condition, never a score. The rules
take each row as one slice at about constant z and do not check that it is one. Where a row is not, CROSS can fail
without a fault. They are not validated on real traces, so do not accept or reject a real trace on these rules alone.
SAG is weaker than the other four trace rules: it is a shape test, not a law of a rolled sheet, and a real sheet
pressed flat for a short span can trip it. `power` reports `any4` (the four winding rules alone) beside `any` (with
SAG).

Every number this module prints is Model output (a property of the input geometry). numpy; standard library at
import.
"""

import argparse
import json
import math
import sys
from pathlib import Path

TWO_PI = 2 * math.pi
CONST = {"nest": 0.5, "skip": 1.5, "agree": 0.5, "sheet_gap": 0.4, "step_max": 1.5, "min_pairs": 20,
         "sag_z": 6.0, "sag_ratio": 1.5, "sag_far": 6, "sag_flat": 2.0, "sag_band": 3, "sag_scales": [8, 12, 16, 20, 24, 32, 40, 48, 64],
         "agree_mode": "level", "agree_tilt": 1.0}
RULES = {
    "NEST": "one turn along a run moves at least 0.5 local spacings outward (or inward, for an inward run)",
    "SKIP": "one turn along a run moves at most 1.5 local spacings",
    "CROSS": "a row's curve (one slice through the sheet) never crosses itself",
    "AGREE": "vertical neighbors differ in radius by less than 0.5 local spacings (with --agree-mode tilt: after "
             "removing the step of the closest neighboring row pair, so smooth sheet tilt passes)",
    "SAG": "no straight span of a run (a flat chord over a filled hole) dips toward the umbilicus by more than 6 "
           "noise units and 1.5 times the trace's largest outward bulge elsewhere at that scale",
    "ORDER": "labeled points: a sheet further out never has a smaller label",
    "STEP": "labeled points: radially adjacent sheets within 1.5 spacings differ by exactly 1",
    "SPLIT": "labeled points: one sheet in one cell carries one label",
}
EXIT_OK, EXIT_FAIL, EXIT_ARGS, EXIT_UNCHECKED = 0, 3, 2, 4


class RuleError(ValueError):
    pass


def _np():
    import numpy
    return numpy


# ------------------------------------------------------------------ axis

class Axis:
    """The umbilicus: x, y of the scroll's axis as a function of z (linear between control points, constant
    outside)."""

    def __init__(self, zs, xs, ys):
        np = _np()
        zs, xs, ys = (np.atleast_1d(np.asarray(a, float)) for a in (zs, xs, ys))
        if not len(zs) or not zs.shape == xs.shape == ys.shape or zs.ndim != 1:
            raise RuleError("the umbilicus needs at least one point, each with x, y and z")
        if not (np.isfinite(zs).all() and np.isfinite(xs).all() and np.isfinite(ys).all()):
            raise RuleError("the umbilicus has a point that is not finite")
        o = np.argsort(zs)
        self.z, self.x, self.y = zs[o], xs[o], ys[o]

    def at(self, z):
        np = _np()
        z = np.asarray(z, float)
        if len(self.z) == 1:
            return np.full(z.shape, self.x[0]), np.full(z.shape, self.y[0])
        return np.interp(z, self.z, self.x), np.interp(z, self.z, self.y)

    @classmethod
    def load(cls, spec):
        """X,Y (a fixed axis), villa's umbilicus JSON ({"control_points": [{x, y, z}]}), or a text file of z y x
        rows."""
        s = str(spec)
        parts = s.split(",")
        if len(parts) == 2 and not Path(s).exists():
            try:
                x, y = float(parts[0]), float(parts[1])
            except ValueError:
                pass
            else:
                return cls([0.0], [x], [y])
        p = Path(s)
        if not p.exists():
            raise RuleError(f"umbilicus {s!r}: not X,Y and no such file")
        try:
            text = p.read_text()
            try:
                d = json.loads(text)
            except ValueError:
                d = None
            if d is not None:
                cp = d["control_points"] if isinstance(d, dict) else d
                pts = [(float(c["z"]), float(c["x"]), float(c["y"])) for c in cp]
            else:
                rows = [ln.replace(",", " ").split() for ln in text.splitlines()
                        if ln.strip() and not ln.lstrip().startswith("#")]
                pts = [(float(z), float(x), float(y)) for z, y, x in rows]
        except (ValueError, KeyError, TypeError):
            pts = []
        if not pts:
            raise RuleError(f"umbilicus {s}: expected JSON control points or z y x rows")
        return cls(*zip(*pts))


# ------------------------------------------------------------------ traces

def _runs(valid_row):
    """(start, stop) of each contiguous run of valid vertices in a row."""
    np = _np()
    v = np.concatenate([[False], valid_row, [False]])
    d = np.diff(v.astype(int))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def _seg_cross(p1, p2, q1, q2):
    """Proper intersections of segment pairs (arrays (N, 2) each)."""
    np = _np()

    def orient(a, b, c):
        return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    d1, d2 = orient(p1, p2, q1), orient(p1, p2, q2)
    d3, d4 = orient(q1, q2, p1), orient(q1, q2, p2)
    return (d1 * d2 < 0) & (d3 * d4 < 0)


def _crossings(segs, group, cell):
    """Index pairs of crossing segments within the same group: segs (N, 2, 2) xy, group (N,) ints (a row: one
    slice through the sheet). Candidate pairs come from a uniform grid hash; the caller drops pairs that share an
    end."""
    np = _np()
    if len(segs) < 2:
        return np.zeros((0, 2), int)
    lo = np.floor(segs.min(axis=1) / cell).astype(np.int64)
    hi = np.floor(segs.max(axis=1) / cell).astype(np.int64)
    ids, keys = [], []
    span = np.maximum(hi - lo, 0)
    if span.max() > 64:
        raise RuleError("a segment spans more than 64 hash cells: the grid has a jump; check the input")
    for dx in range(int(span[:, 0].max()) + 1):
        for dy in range(int(span[:, 1].max()) + 1):
            m = (dx <= span[:, 0]) & (dy <= span[:, 1])
            idx = np.where(m)[0]
            ids.append(idx)
            keys.append(((group[idx].astype(np.int64) * 2_000_003 + lo[idx, 0] + dx) * 2_000_003) + (lo[idx, 1] + dy))
    ids, keys = np.concatenate(ids), np.concatenate(keys)
    o = np.argsort(keys, kind="stable")
    ids, keys = ids[o], keys[o]
    starts = np.r_[0, np.where(np.diff(keys) != 0)[0] + 1]
    stops = np.r_[starts[1:], len(keys)]
    pa, pb = [], []
    for a, b in zip(starts, stops):
        if b - a < 2:
            continue
        g = ids[a:b]
        i, j = np.triu_indices(len(g), 1)
        pa.append(g[i])
        pb.append(g[j])
    if not pa:
        return np.zeros((0, 2), int)
    P = np.unique(np.stack([np.concatenate(pa), np.concatenate(pb)], 1), axis=0)
    P = P[group[P[:, 0]] == group[P[:, 1]]]
    if not len(P):
        return P
    hit = _seg_cross(segs[P[:, 0], 0], segs[P[:, 0], 1], segs[P[:, 1], 0], segs[P[:, 1], 1])
    return P[hit]


def _sag(valid, r, phi, const, xy=None):
    """SAG: inward dips of a run's radius against the line through its two flanks, in bands of rows.

    For each run, each scale w (columns, a multiple of 4, q = w / 4) and each center c: D = mean radius over the
    center [c - q, c + q) minus the radius the line through the flank means ([c - 3q, c - 2q) and [c + 2q, c + 3q),
    in unwrapped angle) gives at the center's mean angle. On a sheet about the umbilicus the radius is smooth in
    angle, so D is noise; a flat chord across a span sags toward the axis, so D < 0. D is averaged over `sag_band`
    consecutive rows (a hole filler spans rows) and divided by its noise (the vertex noise from second differences
    of the radius). A band is flagged when its inward z exceeds both `sag_z` and `sag_ratio` times the largest
    outward z at the same scale anywhere in the trace: the trace's own waviness is the control, so a wavy sheet
    that bulges both ways is not flagged. Returns (flags (band row, col, scale, D, z, threshold), checked, sigma,
    per-scale {inward, outward, threshold} z)."""
    np = _np()
    H, W = valid.shape
    b = int(const["sag_band"])
    scales = [int(w) for w in const["sag_scales"] if int(w) >= 4]
    d2 = []
    runs = []
    for i in range(H):
        for a, e in _runs(valid[i]):
            if e - a < 3:
                continue
            th = np.unwrap(phi[i, a:e])
            if th[-1] < th[0]:
                th = -th
            runs.append((i, a, e, th, r[i, a:e]))
            d2.append(np.diff(r[i, a:e], 2))
    if not runs:
        return [], 0, float("nan"), {}
    d2 = np.concatenate(d2)
    sigma = float(1.4826 * np.median(np.abs(d2 - np.median(d2))) / math.sqrt(6.0)) if len(d2) else float("nan")
    if not sigma > 0:
        return [], 0, sigma, {}
    flags, checked, stats = [], 0, {}
    for w in scales:
        q = w // 4
        if q < 1:
            continue
        D = np.full((H, W), np.nan)
        V = np.full((H, W), np.nan)
        for i, a, e, th, rr in runs:
            n = e - a
            if n < 6 * q + 1:
                continue
            cr = np.r_[0.0, np.cumsum(rr)]
            ct = np.r_[0.0, np.cumsum(th)]
            c = np.arange(3 * q, n - 3 * q + 1)

            def mean(cs, lo, hi):
                return (cs[hi] - cs[lo]) / (hi - lo)
            mC, tC = mean(cr, c - q, c + q), mean(ct, c - q, c + q)
            mL, tL = mean(cr, c - 3 * q, c - 2 * q), mean(ct, c - 3 * q, c - 2 * q)
            mR, tR = mean(cr, c + 2 * q, c + 3 * q), mean(ct, c + 2 * q, c + 3 * q)
            dt = np.where(tR - tL != 0, tR - tL, 1.0)
            al = np.clip((tC - tL) / dt, 0.0, 1.0)
            D[i, a + c] = mC - (mL + al * (mR - mL))
            V[i, a + c] = 1.0 / (2 * q) + ((1 - al) ** 2 + al ** 2) / q
        if H < b:
            continue
        Db = sum(D[k:H - b + 1 + k] for k in range(b)) / b
        Vb = sum(V[k:H - b + 1 + k] for k in range(b)) / (b * b)
        ok = np.isfinite(Db) & np.isfinite(Vb)
        if not ok.any():
            continue
        z = np.where(ok, Db / (sigma * np.sqrt(np.where(ok, Vb, 1.0))), 0.0)
        checked += int(ok.sum())
        # the control: the largest outward z at this scale in columns more than `sag_far` q from the candidate
        # (a dip's own rims bulge outward nearby, so they are left out of its control)
        zo = np.where(ok, z, -np.inf).max(axis=0)
        pm = np.r_[-np.inf, np.maximum.accumulate(zo)]                 # pm[c] = max zo[:c]
        sm = np.r_[np.maximum.accumulate(zo[::-1])[::-1], -np.inf]     # sm[c] = max zo[c:]
        far = int(const["sag_far"]) * q
        cand = ok & (-z > float(const["sag_z"]))
        ii, cc = np.where(cand)
        ctl = np.maximum(pm[np.clip(cc - far, 0, W)], sm[np.clip(cc + far + 1, 0, W)])
        ctl = np.maximum(ctl, 0.0)
        thr = np.maximum(float(const["sag_z"]), float(const["sag_ratio"]) * ctl)
        zin = -z[ii, cc]
        hit = zin > thr
        flat = np.full(len(ii), np.nan)
        if xy is not None and const.get("sag_flat") is not None:
            # a filled hole is flat: across the dip's span [c - 2q, c + 2q) each row of the band lies on a straight
            # line in the axial slice to within the vertex noise; a natural dent curves
            for n_ in np.where(hit)[0]:
                i, c = ii[n_], cc[n_]
                ss, dof = 0.0, 0
                for row in range(i, i + b):
                    seg = xy[row, c - 2 * q:c + 2 * q]
                    seg = seg - seg.mean(0)
                    sv = np.linalg.svd(seg, compute_uv=False)
                    ss += float(sv[-1] ** 2)
                    dof += len(seg) - 2
                flat[n_] = ss / (sigma * sigma * max(dof, 1))
            hit &= flat <= float(const["sag_flat"])
        k = int(np.argmax(zin / thr)) if len(ii) else None
        stats[w] = {"inward": round(float(max(0.0, -z[ok].min())), 2),
                    "outward": round(float(max(0.0, zo[np.isfinite(zo)].max())), 2),
                    "margin": round(float(zin[k] / thr[k]), 3) if k is not None else 0.0}
        for i, c, zv, t in zip(ii[hit], cc[hit], z[ii[hit], cc[hit]], thr[hit]):
            flags.append((int(i), int(c), w, float(Db[i, c]), float(zv), float(t)))
    return flags, checked, sigma, stats


def _agree_step(r, valid, p_at, const):
    """The radius step between vertical neighbors that AGREE tests. Mode "level" (the default): the
    plain step r[i+1] - r[i]. Mode "tilt": the step minus the expected step from real sheet
    tilt, taken from the neighboring row step (i-1 to i, or i+1 to i+2) closest to it, and used only when that
    step is under agree_tilt local spacings. Tilt changes radius smoothly from row to row; a band that switched
    windings jumps by about one spacing at its edge while the rows beside the edge do not. Returns (step, judged):
    in tilt mode a step of agree_tilt spacings or more with no neighboring step under agree_tilt is not judged
    (the rows are too far apart for the tilt there; AGREE counts it as too_steep instead of a break)."""
    np = _np()
    mode = const.get("agree_mode", "level")
    step = r[1:] - r[:-1]
    if mode == "level":
        return step, np.ones(step.shape, bool)
    if mode != "tilt":
        raise RuleError(f"agree_mode is level or tilt, not {mode!r}")
    ok = valid[:-1] & valid[1:]
    st = np.where(ok, step, np.nan)
    pv = np.fmin(p_at[1:], p_at[:-1])
    cap = float(const.get("agree_tilt", 1.0)) * pv
    nan_row = np.full((1, st.shape[1]), np.nan)
    below = np.concatenate([nan_row, st[:-1]], 0)            # the step i-1 to i
    above = np.concatenate([st[1:], nan_row], 0)             # the step i+1 to i+2
    best = np.full(st.shape, np.nan)
    for nb in (below, above):
        use = np.isfinite(nb) & (np.abs(nb) < cap)
        closer = use & (~np.isfinite(best) | (np.abs(st - nb) < np.abs(st - best)))
        best = np.where(closer, nb, best)
    judged = np.isfinite(best) | (np.abs(step) < cap)
    return np.where(np.isfinite(best), step - best, step), judged


def _turns(phi, valid):
    """The largest unwrapped angle, in turns, between the ends of any run of valid vertices along a row."""
    np = _np()
    best = 0.0
    for i in range(valid.shape[0]):
        for a, b in _runs(valid[i]):
            th = np.unwrap(phi[i, a:b])
            best = max(best, abs(float(th[-1] - th[0])) / TWO_PI)
    return best


def _check_pitch(pitch):
    if pitch is not None and not (float(pitch) > 0 and math.isfinite(float(pitch))):
        raise RuleError("--pitch must be a positive number of voxels")


def check_trace(xyz, axis, along="cols", pitch=None, max_list=50, const=CONST):
    """The five trace rules on a tifxyz grid xyz (H, W, 3) in voxels (x, y, z), NaN where invalid."""
    np = _np()
    P = np.asarray(xyz, float)
    if P.ndim != 3 or P.shape[-1] != 3:
        raise RuleError("a trace is an (H, W, 3) grid of x, y, z")
    if along == "rows":
        P = P.transpose(1, 0, 2)
    _check_pitch(pitch)
    if not (float(const.get("agree_tilt", 1.0)) > 0 and math.isfinite(float(const.get("agree_tilt", 1.0)))):
        raise RuleError("--agree-tilt must be a positive number of spacings")
    valid = np.isfinite(P).all(-1)
    if not valid.any():
        raise RuleError("the trace has no valid vertex")
    H, W = valid.shape
    ax, ay = axis.at(np.where(valid, P[..., 2], 0.0))
    dx, dy = P[..., 0] - ax, P[..., 1] - ay
    r = np.hypot(dx, dy)
    phi = np.arctan2(dy, dx)
    # NEST and SKIP: per run, radius change over one turn
    pairs = []                                  # (row, col, s*dr)
    dirs = []
    for i in range(H):
        for a, b in _runs(valid[i]):
            if b - a < 3:
                continue
            th = np.unwrap(phi[i, a:b])
            hand = 1.0 if th[-1] >= th[0] else -1.0
            tm = np.maximum.accumulate(hand * th)
            if tm[-1] - tm[0] < TWO_PI:
                continue
            rr = r[i, a:b]
            tgt = tm + TWO_PI
            j = np.searchsorted(tm, tgt)
            ok = j < len(tm)
            j = np.clip(j, 1, len(tm) - 1)
            t0, t1 = tm[j - 1], tm[j]
            f = np.where(t1 > t0, (tgt - t0) / np.where(t1 > t0, t1 - t0, 1), 0.0)
            r_next = rr[j - 1] + f * (rr[j] - rr[j - 1])
            dr = np.where(ok, r_next - rr, np.nan)
            s = np.sign(np.nanmedian(dr)) if np.isfinite(dr).any() else 1.0
            dirs.append(s)
            sdr = s * dr
            cols = np.arange(a, b)
            for c, v in zip(cols[ok], sdr[ok]):
                pairs.append((i, int(c), float(v)))
    if not pairs:                               # under a turn along the rows: is it the columns that go around?
        here, other = _turns(phi, valid), _turns(phi.T, valid.T)
        if other > max(2 * here, 0.1):
            way = "cols" if along == "rows" else "rows"
            raise RuleError(f"the trace goes around the umbilicus in the other grid direction ({other:.2f} turns, "
                            f"against {here:.2f} with --along {along}): give --along {way}")
    pairs = np.array(pairs, float).reshape(-1, 3)
    # local spacing: the median of the positive s*dr of each row (a defect spoils one turn of a row, not half of it);
    # rows with fewer than min_pairs pairs take the whole trace's median
    if pitch is not None:
        gl = float(pitch)
        p_at = np.full((H, W), gl)
    elif len(pairs):
        gl = float(np.median(pairs[pairs[:, 2] > 0, 2])) if (pairs[:, 2] > 0).any() else float("nan")
        p_at = np.full((H, W), gl)
        for i in np.unique(pairs[:, 0]).astype(int):
            v = pairs[pairs[:, 0] == i, 2]
            v = v[v > 0]
            if len(v) >= const["min_pairs"]:
                p_at[i, :] = float(np.median(v))
    else:
        gl = float("nan")
        p_at = np.full((H, W), gl)
    out = {"rules": {}, "pitch": gl, "shape": [int(H), int(W)], "along": along,
           "valid_vertices": int(valid.sum()), "constants": dict(const)}
    viol = []
    if len(pairs):
        ri, ci, v = pairs[:, 0].astype(int), pairs[:, 1].astype(int), pairs[:, 2]
        p = p_at[ri, ci]
        nest = v < const["nest"] * p
        skip = v > const["skip"] * p
        for name, m in (("NEST", nest), ("SKIP", skip)):
            out["rules"][name] = _verdict(int(m.sum()), len(v), const)
            viol += [{"rule": name, "row": int(a), "col": int(b), "value": round(float(x), 3),
                      "spacing": round(float(q), 3)} for a, b, x, q in zip(ri[m], ci[m], v[m], p[m])]
    else:
        for name in ("NEST", "SKIP"):
            out["rules"][name] = _verdict(0, 0, const)
    # AGREE
    both = valid[:-1] & valid[1:]
    step, judged = _agree_step(r, valid, p_at, const)
    d = np.abs(step)
    pv = np.fmin(p_at[1:], p_at[:-1])
    ag = both & judged & np.isfinite(pv) & (d > const["agree"] * pv)
    out["rules"]["AGREE"] = _verdict(int(ag.sum()), int((both & judged & np.isfinite(pv)).sum()), const)
    if const.get("agree_mode", "level") == "tilt":
        out["rules"]["AGREE"]["too_steep"] = int((both & ~judged & np.isfinite(pv)).sum())
    for a, b in zip(*np.where(ag)):
        viol.append({"rule": "AGREE", "row": int(a), "col": int(b), "value": round(float(d[a, b]), 3),
                     "spacing": round(float(pv[a, b]), 3)})
    # CROSS: each row is one slice through the sheet; its curve (all its runs) must not cross itself
    segs, sid = [], []
    for i in range(H):
        for a, b in _runs(valid[i]):
            if b - a < 2:
                continue
            q = P[i, a:b]
            segs.append(np.stack([q[:-1, :2], q[1:, :2]], 1))
            sid.append(np.stack([np.full(b - a - 1, i), np.arange(a, b - 1)], 1))
    if segs:
        segs, sid = np.concatenate(segs), np.concatenate(sid)
        seglen = np.linalg.norm(segs[:, 1] - segs[:, 0], axis=1)
        cell = max(1.0, float(np.nanpercentile(seglen, 99)) * 1.01)
        X = _crossings(segs, sid[:, 0], cell)
        # drop pairs that share a vertex (adjacent segments of one run; pairs are always within one row)
        if len(X):
            X = X[np.abs(sid[X[:, 0], 1] - sid[X[:, 1], 1]) > 1]
        out["rules"]["CROSS"] = _verdict(int(len(X)), int(len(segs)), const)
        for a, b in X[:max_list]:
            viol.append({"rule": "CROSS", "row": int(sid[a, 0]), "col": int(sid[a, 1]),
                         "other_row": int(sid[b, 0]), "other_col": int(sid[b, 1])})
    else:
        out["rules"]["CROSS"] = _verdict(0, 0, const)
    # SAG: a flat chord across a span (a filled hole) dips toward the umbilicus
    if "sag_z" in const:
        sflags, schecked, ssig, sstats = _sag(valid, r, phi, const, P[..., :2])
        # one violation per flagged (band, column); the strongest scale is listed
        best = {}
        for i, c, w, dv, zv, thr in sflags:
            if (i, c) not in best or zv < best[(i, c)][2]:
                best[(i, c)] = (w, dv, zv, thr)
        out["rules"]["SAG"] = _verdict(len(best), schecked, const)
        out["sag_noise"] = round(ssig, 4) if ssig == ssig else None
        out["sag_scales"] = {str(k): v for k, v in sstats.items()}
        for (i, c), (w, dv, zv, thr) in best.items():
            viol.append({"rule": "SAG", "row": int(i), "col": int(c), "scale": int(w), "value": round(dv, 3),
                         "z": round(zv, 2), "threshold": round(thr, 2)})
    if along == "rows":
        for v_ in viol:
            v_["row"], v_["col"] = v_["col"], v_["row"]
            if "other_row" in v_:
                v_["other_row"], v_["other_col"] = v_["other_col"], v_["other_row"]
    out["violations"] = sorted(viol, key=lambda v_: (v_["rule"], v_["row"], v_["col"]))[:max_list]
    out["violations_total"] = len(viol)
    out["directions"] = {"outward_runs": int(sum(1 for s in dirs if s > 0)),
                         "inward_runs": int(sum(1 for s in dirs if s < 0))}
    out["verdict"] = _overall(out["rules"])
    return out


def _verdict(bad, checked, const):
    if checked < const["min_pairs"]:
        return {"verdict": "UNCHECKED", "violations": bad, "checked": checked}
    return {"verdict": "FAIL" if bad else "PASS", "violations": bad, "checked": checked,
            "share": round(bad / checked, 6)}


def _overall(rules):
    vs = [r["verdict"] for r in rules.values()]
    if "FAIL" in vs:
        return "FAIL"
    if all(v == "UNCHECKED" for v in vs):
        return "UNCHECKED"
    return "PASS" if "UNCHECKED" not in vs else "PASS_PARTIAL"


# ------------------------------------------------------------------ labeled points

def check_points(x, y, z, w, axis, pitch=None, bins=72, zband=None, seam=0.0, max_list=50, const=CONST):
    """ORDER, STEP and SPLIT on a winding counter's labeled points."""
    np = _np()
    _check_pitch(pitch)
    if not (float(bins).is_integer() and bins >= 1):
        raise RuleError("--bins must be a whole number, 1 or more")
    if zband is not None and not (zband > 0 and math.isfinite(zband)):
        raise RuleError("--zband must be a positive number of voxels")
    if not math.isfinite(seam):
        raise RuleError("--seam must be a finite angle in radians")
    bins = int(bins)
    x, y, z, w = (np.asarray(a, float).ravel() for a in (x, y, z, w))
    if not len(x) == len(y) == len(z) == len(w):
        raise RuleError("x, y, z and w differ in length")
    total = len(x)
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(z) & np.isfinite(w)
    x, y, z, w = x[ok], y[ok], z[ok], w[ok]
    if len(x) < 2:
        raise RuleError("need at least two labeled points")
    ax, ay = axis.at(z)
    r = np.hypot(x - ax, y - ay)
    phi = np.mod(np.arctan2(y - ay, x - ax) - seam, TWO_PI)
    b = np.minimum((phi / TWO_PI * bins).astype(int), bins - 1)
    zb = np.zeros(len(z), int) if not zband else np.floor(z / float(zband)).astype(int)
    cell = zb.astype(np.int64) * (bins + 1) + b
    order = np.lexsort((r, cell))
    cs, rs, ws = cell[order], r[order], w[order]
    starts = np.r_[0, np.where(np.diff(cs) != 0)[0] + 1]
    stops = np.r_[starts[1:], len(cs)]
    # spacing: median gap between sheets (gaps larger than a quarter of the median of the larger gaps)
    gaps = np.diff(rs)
    same = np.diff(cs) == 0
    g = gaps[same & (gaps > 0)]
    if pitch is None:
        if not len(g):
            raise RuleError("cannot estimate the spacing: give --pitch")
        big = g[g > 0.5 * np.percentile(g, 99)]           # the gaps between sheets are the large ones
        pitch = float(np.median(big))
    pitch = float(pitch)
    counts = {"ORDER": [0, 0], "STEP": [0, 0], "SPLIT": [0, 0]}
    viol = []
    for a, bb in zip(starts, stops):
        if bb - a < 2:
            continue
        rr, ww = rs[a:bb], ws[a:bb]
        cut = np.where(np.diff(rr) > const["sheet_gap"] * pitch)[0] + 1
        groups = np.split(np.arange(bb - a), cut)
        lab, rad = [], []
        for gi in groups:
            vals, cnt = np.unique(ww[gi], return_counts=True)
            counts["SPLIT"][1] += 1
            if len(vals) > 1:
                counts["SPLIT"][0] += 1
                viol.append({"rule": "SPLIT", "cell": int(cs[a]), "r": round(float(rr[gi].mean()), 3),
                             "labels": [float(v) for v in vals]})
            lab.append(float(vals[np.argmax(cnt)]))
            rad.append(float(rr[gi].mean()))
        for k in range(len(lab) - 1):
            counts["ORDER"][1] += 1
            if lab[k + 1] < lab[k]:
                counts["ORDER"][0] += 1
                viol.append({"rule": "ORDER", "cell": int(cs[a]), "r": round(rad[k], 3),
                             "labels": [lab[k], lab[k + 1]]})
            if rad[k + 1] - rad[k] <= const["step_max"] * pitch:
                counts["STEP"][1] += 1
                if lab[k + 1] - lab[k] != 1:
                    counts["STEP"][0] += 1
                    viol.append({"rule": "STEP", "cell": int(cs[a]), "r": round(rad[k], 3),
                                 "labels": [lab[k], lab[k + 1]], "gap": round(rad[k + 1] - rad[k], 3)})
    if counts["ORDER"][1] >= const["min_pairs"] and not counts["STEP"][1]:
        raise RuleError(f"a spacing of {pitch:g} voxels does not fit these points: no two neighboring sheets lie within "
                        f"{const['step_max']:g} spacings of each other, so no step can be checked. Check --pitch and the units")
    rules = {k: _verdict(v[0], v[1], const) for k, v in counts.items()}
    return {"rules": rules, "pitch": pitch, "points": int(len(x)), "not_finite": int(total - len(x)), "bins": int(bins), "zband": zband,
            "seam": seam, "violations": viol[:max_list], "violations_total": len(viol), "verdict": _overall(rules),
            "constants": dict(const)}


def load_points(path):
    """x, y, z, w from .npz (keys x, y, z, w), .npy ((N, 4) x, y, z, w), .json (list of {x, y, z, w}) or .csv
    (header x,y,z,w)."""
    np = _np()
    p = str(path)
    if not p.endswith((".npz", ".npy", ".json", ".csv")):
        raise RuleError(f"cannot read {p}: give .npz, .npy, .json or .csv")
    try:
        if p.endswith(".npz"):
            with open(p, "rb") as fh, np.load(fh, allow_pickle=False) as d:
                out = [np.asarray(d[k], float) for k in "xyzw"]
        elif p.endswith(".npy"):
            a = np.asarray(np.load(p, allow_pickle=False), float)
            if a.ndim != 2 or a.shape[1] != 4:
                raise ValueError(f"expected N rows of x, y, z, w, got shape {a.shape}")
            out = [a[:, k] for k in range(4)]
        elif p.endswith(".json"):
            d = json.loads(Path(p).read_text())
            out = [np.array([float(q[k]) for q in d], float) for k in "xyzw"]
        else:
            import csv
            with open(p, newline="") as fh:
                rows = list(csv.DictReader(fh))
            out = [np.array([float(q[k]) for q in rows], float) for k in "xyzw"]
    except OSError:
        raise
    except Exception as exc:  # noqa: BLE001 - numpy, zipfile, json and csv each raise their own types
        raise RuleError(f"{p}: cannot read the points ({type(exc).__name__}: {exc})") from exc
    if any(a.ndim != 1 for a in out) or len({len(a) for a in out}) != 1:
        raise RuleError(f"{p}: x, y, z and w must be four lists of one length")
    return tuple(out)


def load_trace(path):
    """The (H, W, 3) grid of a tifxyz folder, NaN at every vertex with a coordinate at or below -1. mask.tif is not
    read. The first page of each TIFF is read, as VC3D does; a file cut short is refused."""
    np = _np()
    from .meshqa import read_tiff_page
    g = []
    for a in "xyz":
        f = Path(path) / f"{a}.tif"
        try:
            g.append(np.asarray(read_tiff_page(f)[0], float))
        except OSError:
            raise
        except Exception as exc:  # noqa: BLE001 - tifffile and its codecs raise several types
            raise RuleError(f"{f}: cannot read ({type(exc).__name__}: {exc})") from exc
    if g[0].ndim != 2 or not g[0].shape == g[1].shape == g[2].shape:
        raise RuleError(f"{path}: x, y and z tifs must be 2-D grids of one size")
    P = np.stack(g, -1)
    P[(P <= -1).any(-1)] = np.nan
    return P


# ------------------------------------------------------------------ power

TRACE_RULES = ("NEST", "SKIP", "CROSS", "AGREE", "SAG")
POWER_FAMILIES = (("clean", None), ("hole", None), ("switch", 1), ("switch", -1), ("lens", 1), ("skip", 2),
                  ("merger", 1), ("bridge", None))


TILT_FAMILIES = (("tilt", None), ("tiltswitch", 1), ("tiltswitch", -1))


def _tilt(xyz, centre, per_row, bend, phase):
    """Move each row of a surface outward: the step from row to row is per_row * (1 + bend sin(...)) voxels, so the
    tilt itself changes slowly with z. Every row keeps its own winding (sheet tilt, not a defect)."""
    np = _np()
    H = xyz.shape[0]
    steps = per_row * (1 + bend * np.sin(np.linspace(0, 2 * np.pi, H) + phase))
    shift = np.concatenate([[0.0], np.cumsum(steps[:-1])])[:, None]
    dx, dy = xyz[..., 0] - centre[0], xyz[..., 1] - centre[1]
    rr = np.hypot(dx, dy)
    rr = np.where(rr > 0, rr, 1.0)
    out = xyz.copy()
    out[..., 0] += shift * dx / rr
    out[..., 1] += shift * dy / rr
    return out


def power(n=20, seed=0, noise=0.5, shape=(16, 1100), max_list=0, const=CONST, tilt=False, tilt_range=(0.4, 0.7)):
    """Plant every kit planted family into spiral surfaces (about 4.4 turns) with vertex noise, run the trace rules
    and count how often each rule flags. Clean and hole must stay unflagged. With tilt, three more families follow
    (after the others, so their draws are unchanged): a clean surface whose rows step outward by tilt_range
    (default 0.4 to 0.7) spacings each, give or take a fifth that varies slowly with z (sheet tilt; must stay unflagged) and switch +1 and -1 planted on such a surface."""
    np = _np()
    if int(n) < 1 or int(seed) < 0 or not (noise >= 0 and math.isfinite(noise)):
        raise RuleError("--n must be 1 or more, --seed 0 or more and --noise a finite number of voxels, 0 or more")
    from . import planted as PL
    rng = np.random.default_rng(int(seed))
    sheets = PL.Sheets("spiral")
    axis = Axis([0.0], [sheets.centre[0]], [sheets.centre[1]])
    base = PL.surface(sheets, shape)
    H, W = shape
    table = {}
    fams = POWER_FAMILIES + (TILT_FAMILIES if tilt else ())
    for fam, dk in fams:
        key = fam if dk is None else f"{fam}{dk:+d}"
        tilted = fam.startswith("tilt")
        plant_fam = {"tilt": "clean", "tiltswitch": "switch"}.get(fam, fam)
        flags = {k: 0 for k in TRACE_RULES + ("any", "any4")}
        for _ in range(int(n)):
            r0 = int(rng.integers(2, H // 2))
            r1 = int(rng.integers(r0 + 3, H - 1))
            c0 = int(rng.integers(int(W * 0.3), int(W * 0.6)))
            if plant_fam in ("switch", "skip"):
                rows, cols = (r0, r1), (c0, W)
            elif plant_fam == "merger":
                rows, cols = (0, H), (c0, W)
            elif plant_fam == "clean":
                rows, cols = None, None
            else:
                rows, cols = (r0, r1), (c0, c0 + int(rng.integers(8, 40)))
            p = PL.plant(base, plant_fam, rows=rows, cols=cols, dk=dk)
            xyz = np.where(p.valid[..., None], p.xyz, np.nan)
            if tilted:
                xyz = _tilt(xyz, sheets.centre, sheets.pitch * float(rng.uniform(*tilt_range)),
                            0.2, float(rng.uniform(0, 2 * np.pi)))
            xyz = xyz + noise * rng.standard_normal(xyz.shape)
            res = check_trace(xyz, axis, max_list=max_list, const=const)
            hit = hit4 = False
            for k in TRACE_RULES:
                if res["rules"][k]["verdict"] == "FAIL":
                    flags[k] += 1
                    hit = True
                    hit4 = hit4 or k != "SAG"
            flags["any"] += int(hit)
            flags["any4"] += int(hit4)
        table[key] = {k: round(v / n, 3) for k, v in flags.items()}
        table[key]["expected"] = PL.FAMILIES[plant_fam]["expected"]
    alarms = max(table["clean"]["any"], table["hole"]["any"])
    extra = {"tilt_wrong_flag": table["tilt"]["any"]} if tilt else {}
    return {"n": int(n), "seed": int(seed), "noise": float(noise), "shape": list(shape), "table": table,
            "agree_mode": const.get("agree_mode", "level"), "agree_tilt": const.get("agree_tilt"),
            **({"tilt_range": [float(x) for x in tilt_range]} if tilt else {}), **extra, "wrong_flag": alarms, "note": "share of planted surfaces each rule flags; Model output on synthetic "
                                           "spirals (kit planted, pitch 20 voxels)"}


# ------------------------------------------------------------------ CLI

def build_parser(p):
    sub = p.add_subparsers(dest="action", required=True)
    r = sub.add_parser("rules", help="the rules and their thresholds")
    r.add_argument("--json", action="store_true")
    t = sub.add_parser("trace", help="NEST, SKIP, CROSS, AGREE and SAG on a tifxyz trace (exit 3 on any FAIL)")
    t.add_argument("tifxyz")
    t.add_argument("--umbilicus", required=True, help="X,Y, villa's umbilicus JSON, or a text file of z y x rows")
    t.add_argument("--along", choices=("cols", "rows"), default="cols",
                   help="which grid direction runs along the sheet around the scroll (default cols)")
    t.add_argument("--pitch", type=float, help="the sheet spacing in voxels (default: measured from the trace)")
    t.add_argument("--max-list", type=int, default=50)
    t.add_argument("--agree-mode", choices=("level", "tilt"), default=CONST["agree_mode"],
                   help="AGREE on plain radius steps (level, the default) or net of sheet tilt (tilt)")
    t.add_argument("--agree-tilt", type=float, default=CONST["agree_tilt"],
                   help="tilt mode: the largest row-to-row step, in spacings, taken as tilt (default 1.0)")
    t.add_argument("--json", action="store_true")
    q = sub.add_parser("points", help="ORDER, STEP and SPLIT on a winding counter's labeled points (exit 3 on FAIL)")
    q.add_argument("points", help=".npz (x, y, z, w), .npy (N, 4), .json or .csv")
    q.add_argument("--umbilicus", required=True)
    q.add_argument("--pitch", type=float)
    q.add_argument("--bins", type=int, default=72, help="angle bins (default 72, 5 degrees)")
    q.add_argument("--zband", type=float, help="z band height in voxels (default one band)")
    q.add_argument("--seam", type=float, default=0.0, help="the counter's seam angle in radians (default 0)")
    q.add_argument("--max-list", type=int, default=50)
    q.add_argument("--json", action="store_true")
    w = sub.add_parser("power", help="planted defects on synthetic spirals: how often each rule flags")
    w.add_argument("--n", type=int, default=20)
    w.add_argument("--seed", type=int, default=0)
    w.add_argument("--noise", type=float, default=0.5)
    w.add_argument("--agree-mode", choices=("level", "tilt"), default=CONST["agree_mode"])
    w.add_argument("--tilt", action="store_true", help="add the tilted families (tilt, tiltswitch+1, tiltswitch-1)")
    w.add_argument("--tilt-range", default="0.4,0.7", help="LO,HI: row-to-row tilt of the tilted families, in spacings")
    w.add_argument("--agree-tilt", type=float, default=CONST["agree_tilt"],
                   help="tilt mode: the largest row-to-row step, in spacings, taken as tilt (default 1.0)")
    w.add_argument("--json", action="store_true")
    return p


def _text(res):
    lines = [f"verdict {res['verdict']}" + (f", spacing {res['pitch']:.2f}" if res.get("pitch") == res.get("pitch")
                                            and res.get("pitch") is not None else "")]
    for k, v in res["rules"].items():
        lines.append(f"  {k:6s} {v['verdict']:9s} {v['violations']} of {v['checked']}")
    for v in res.get("violations", [])[:10]:
        lines.append("  " + json.dumps(v, sort_keys=True))
    return "\n".join(lines)


def cmd_windrules(a):
    try:
        if a.action == "rules":
            print(json.dumps({"rules": RULES, "constants": CONST}, sort_keys=True) if a.json else
                  "\n".join(f"{k:6s} {v}" for k, v in RULES.items()))
            return EXIT_OK
        if a.action == "power":
            try:
                lo, hi = (float(x) for x in a.tilt_range.split(","))
            except ValueError:
                raise RuleError("--tilt-range is LO,HI in spacings, such as 0.4,0.7")
            if not 0 <= lo <= hi:
                raise RuleError("--tilt-range needs 0 <= LO <= HI")
            res = power(a.n, a.seed, a.noise, const={**CONST, "agree_mode": a.agree_mode, "agree_tilt": a.agree_tilt},
                        tilt=a.tilt, tilt_range=(lo, hi))
            if a.json:
                print(json.dumps(res, sort_keys=True))
            else:
                cols = TRACE_RULES + ("any4", "any")
                print(f"{'family':10s} {'expected':9s} " + " ".join(f"{k:>6s}" for k in cols))
                for k, v in res["table"].items():
                    print(f"{k:10s} {v['expected']:9s} " + " ".join(f"{v[x]:6.2f}" for x in cols))
                if "tilt_wrong_flag" in res:
                    print(f"tilt, wrongly flagged: {res['tilt_wrong_flag']:.2f} (AGREE mode {res['agree_mode']})")
                print(f"wrongly flagged (clean, hole): {res['wrong_flag']:.2f}; n {res['n']} per family, noise "
                      f"{res['noise']} voxels; Model output on synthetic spirals")
            return EXIT_OK
        axis = Axis.load(a.umbilicus)
        if a.action == "trace":
            res = check_trace(load_trace(a.tifxyz), axis, a.along, a.pitch, a.max_list,
                              const={**CONST, "agree_mode": a.agree_mode, "agree_tilt": a.agree_tilt})
        else:
            res = check_points(*load_points(a.points), axis, a.pitch, a.bins, a.zband, a.seam, a.max_list)
        print(json.dumps(res, sort_keys=True) if a.json else _text(res))
        return {"FAIL": EXIT_FAIL, "UNCHECKED": EXIT_UNCHECKED}.get(res["verdict"], EXIT_OK)
    except (RuleError, OSError) as exc:
        print(f"kit windrules: {exc}", file=sys.stderr)
        return EXIT_ARGS


def main(argv=None):
    p = build_parser(argparse.ArgumentParser(prog="kit windrules", description=__doc__.split("\n\n")[0]))
    return cmd_windrules(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
