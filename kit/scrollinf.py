#!/usr/bin/env python3
"""scrollinf: a synthetic scroll with no end in z, generated lazily from (seed, position).

A ScrollSim-style rolled sheet whose z axis has no bounds: any box at any height (negative too) is rendered on
demand, and everything in it (sheets, CT noise, truth) is a function of the seed and the absolute voxel position
only, so a chunk rendered alone equals the same chunk cut from a larger box, bit for bit, and neighboring chunks meet
seamlessly. Nothing needs the whole volume: the geometry is kept on z nodes every NODE_Z voxels, each built from
(seed, node index) and cached in a bounded LRU, so memory stays flat on a walk of any length.

The sheet's character drifts along z, slowly and without repeating: spacing, crush (squash and its axis), buckling
folds, contact share and damage (holes) each follow their own 1D value noise over z with lattice step `drift_len`,
hashed from the seed, so no two stretches are alike.

    from kit.scrollinf import InfiniteScroll
    sc = InfiniteScroll(7)
    ct = sc[1_000_000:1_000_064, 0:128, 0:128]            # uint8 CT, any z
    ct, truth = sc.block(0, 64, 0, 128, 0, 128)           # truth: labels, contact, u, v, w, turn

    for item in patches(7, size=(32, 64, 64)):            # fresh patches forever, no repeats
        ...

    python -m kit.scrollinf block 0 64 [--seed 7] [--json]

A simulator: its volumes are synthetic and are not calibrated against any scan; a score on them says nothing about
a real scroll.
"""
import argparse
import json
import math
import sys
from collections import OrderedDict

from .scrollsim2 import SimError, _hash3, _np, _u01, hashed_normal

NA = 512                 # samples of the unwrapped angle per turn
NODE_Z = 8               # z step of the geometry nodes, voxels
CHUNK = 64               # edge of a chunk (`chunk`), voxels
NODE_CACHE = 64          # geometry nodes kept in memory (about 0.3 MB each at the defaults)
GAP_STEP = (32, 64)      # lattice of the spacing noise: unwrapped samples, z voxels
PRESS_STEP = (64, 96)    # lattice of the contact noise
HOLE_STEP = (24, 24)     # lattice of the hole noise: arc length, z voxels
SALT = {"gap": 701, "press": 702, "hole": 703, "noise": 704, "pitch": 711, "contact": 712, "holes": 713,
        "squash": 714, "alpha": 715, "buckle": 716, "phase": 717, "patch": 720}
SHARE_SAMPLES = 1 << 15  # value-noise samples behind the share-to-threshold tables
PRESS_WIDTH = 0.6        # contact noise range over which an interface goes from apart to pressed (soft, so the
                         # windings further out move smoothly)
KINDS = ("labels", "contact", "uvw", "turn")

DEFAULTS = {
    "section": [256, 256],   # y, x of the cross-section, voxels; z has no bounds
    "r0": 12.0,              # radius of the sheet's inner end, voxels
    "pitch": 12.0,           # mean winding spacing where windings lie apart, voxels
    "pitch_sd": 0.12,        # relative variation of the spacing along each winding
    "pitch_drift": 0.15,     # relative drift of the mean spacing along z
    "thick": 5.0,            # winding thickness, two plies, voxels
    "ply_sigma": 0.8,        # each ply's Gaussian sigma, as a share of a quarter of the thickness
    "touch": 0.85,           # spacing at full contact, as a share of the thickness
    "contact": 0.35,         # mean share of the interfaces pressed together
    "contact_drift": 0.2,    # its drift along z (added, then clipped to 0.02 to 0.9)
    "holes": 0.02,           # mean share of the sheet missing
    "squash": 0.7,           # mean minor over major axis of the crush
    "squash_drift": 0.2,     # its drift along z (added, then clipped to 0.3 to 1)
    "alpha_drift": 1.0,      # drift of the crush axis along z, in half turns per drift_len
    "buckle": 4.0,           # largest amplitude of the buckling fold, voxels
    "buckle_len": 96.0,      # its wavelength along the crush's major axis, voxels
    "drift_len": 2048.0,     # lattice step of every drift along z, voxels
    "margin": 6.0,           # air kept between the roll and the section edge, voxels
    "air": 60.0, "bright": 150.0, "noise": 3.0, "blur": 0.9,
    "seed": 0,
}


def params(over=None):
    """DEFAULTS updated by OVER, checked; raises SimError on an unknown key or a value out of range."""
    p = json.loads(json.dumps(DEFAULTS))
    for k, v in (over or {}).items():
        if k not in DEFAULTS:
            raise SimError(f"unknown parameter {k}")
        p[k] = v
    p["section"] = [int(v) for v in p["section"]]
    if len(p["section"]) != 2 or min(p["section"]) < 32:
        raise SimError("section is two sizes (y, x) of 32 voxels or more")
    if float(p["thick"]) <= 0 or float(p["pitch"]) <= float(p["thick"]):
        raise SimError("thick is above 0 and pitch above thick")
    if not 0 < float(p["touch"]) <= 1:
        raise SimError("touch lies in 0 to 1")
    if not (0 <= float(p["contact"]) < 1 and 0 <= float(p["holes"]) < 0.5):
        raise SimError("contact lies in 0 to 1 and holes in 0 to 0.5")
    if not 0.3 <= float(p["squash"]) <= 1:
        raise SimError("squash lies in 0.3 to 1")
    for k in ("pitch_sd", "pitch_drift", "contact_drift", "squash_drift", "alpha_drift", "buckle", "noise", "blur",
              "margin", "r0"):
        if float(p[k]) < 0:
            raise SimError(f"{k} is 0 or more")
    if float(p["pitch_sd"]) + float(p["pitch_drift"]) >= 0.8:
        raise SimError("pitch_sd plus pitch_drift is below 0.8")
    if float(p["drift_len"]) < 64 or float(p["buckle_len"]) < 16:
        raise SimError("drift_len is 64 voxels or more and buckle_len 16 or more")
    return p


def _vnoise(np, seed, salt, a, b, steps):
    """Smooth value noise in -1 to 1 at real coordinates A, B (broadcast arrays) on a lattice of STEPS: hashed lattice
    values, smoothstep weights. A function of the coordinates and the seed only."""
    fa, fb = np.asarray(a, np.float64) / steps[0], np.asarray(b, np.float64) / steps[1]
    ia, ib = np.floor(fa), np.floor(fb)
    ta, tb = fa - ia, fb - ib
    wa, wb = ta * ta * (3 - 2 * ta), tb * tb * (3 - 2 * tb)
    ia, ib = ia.astype(np.int64), ib.astype(np.int64)

    def at(da, db):
        return 2 * _u01(np, _hash3(np, seed, salt, ia + da, ib + db, 0), 0) - 1

    return ((1 - wa) * ((1 - wb) * at(0, 0) + wb * at(0, 1)) + wa * ((1 - wb) * at(1, 0) + wb * at(1, 1)))


class InfiniteScroll:
    """A rolled sheet with no end in z, rendered lazily: `scroll[z0:z1, y0:y1, x0:x1]` (uint8 CT), `block`, `truth`,
    `chunk`, `drift`. Every value is a function of the seed and the voxel position (module docstring)."""

    def __init__(self, seed=0, over=None):
        np = _np()
        self.p = p = params(dict(over or {}, seed=int(seed)))
        self.seed = int(seed)
        self.Y, self.X = p["section"]
        self.cy, self.cx = (self.Y - 1) / 2.0, (self.X - 1) / 2.0
        self.gmin = float(p["touch"]) * float(p["thick"])
        self.rmax = 0.5 * min(self.Y, self.X) - float(p["margin"]) - float(p["buckle"])
        if self.rmax < float(p["r0"]) + 2 * float(p["pitch"]):
            raise SimError("the section holds less than two windings; raise section or lower pitch")
        self.K = int(math.ceil((self.rmax - float(p["r0"])) / self.gmin)) + 2
        self.alpha0 = float(_u01(np, _hash3(np, self.seed, SALT["alpha"], -1, 0, 0), 0)) * math.pi
        rng = np.random.default_rng([self.seed & 0xFFFFFFFF, 7])       # share-to-threshold tables
        pa, pb = rng.uniform(0, 1e6, SHARE_SAMPLES), rng.uniform(0, 1e6, SHARE_SAMPLES)
        self._q_press = np.sort(_vnoise(np, self.seed, SALT["press"], pa, pb, PRESS_STEP))
        self._q_hole = np.sort(_vnoise(np, self.seed, SALT["hole"], pa, pb, HOLE_STEP))
        self._nodes = OrderedDict()
        self.h = int(4 * float(p["blur"]) + 0.5) + 1 if float(p["blur"]) > 0 else 0
        self.shape = (None, self.Y, self.X)

    # ------------------------------------------------------------------ drifts along z
    def drift(self, z):
        """The slowly drifting parameters at heights Z (array): dict of pitch, contact, holes, squash, alpha (radians),
        buckle (voxels) and phase (radians), each a smooth function of z that does not repeat."""
        np = _np()
        p = self.p
        z = np.asarray(z, np.float64)
        L = (float(p["drift_len"]), 1.0)

        def n(name):
            return _vnoise(np, self.seed, SALT[name], z, 0.0, L)

        return {"pitch": float(p["pitch"]) * (1 + float(p["pitch_drift"]) * n("pitch")),
                "contact": np.clip(float(p["contact"]) + float(p["contact_drift"]) * n("contact"), 0.02, 0.9),
                "holes": np.clip(float(p["holes"]) * (1 + n("holes")), 0.0, 0.49),
                "squash": np.clip(float(p["squash"]) + float(p["squash_drift"]) * n("squash"), 0.3, 1.0),
                "alpha": self.alpha0 + math.pi * float(p["alpha_drift"]) * n("alpha"),
                "buckle": float(p["buckle"]) * (0.5 + 0.5 * n("buckle")),
                "phase": 3 * math.pi * n("phase")}

    # ------------------------------------------------------------------ geometry nodes
    def node(self, m):
        """Geometry of z node M (z = M NODE_Z), built from (seed, M) and cached (at most NODE_CACHE nodes): dict of
        R (radius of each unwrapped angle sample, K NA + 1 values), S (arc length from the inner end) and press (0 to 1,
        the press of the interface each sample's spacing closes)."""
        m = int(m)
        if m in self._nodes:
            self._nodes.move_to_end(m)
            return self._nodes[m]
        np = _np()
        p = self.p
        z = m * NODE_Z
        d = self.drift(np.array([z], np.float64))
        n = (self.K + 1) * NA
        i = np.arange(n, dtype=np.float64)
        gap = d["pitch"][0] * (1 + float(p["pitch_sd"]) * _vnoise(np, self.seed, SALT["gap"], i, z, GAP_STEP))
        thr = float(np.quantile(self._q_press, float(d["contact"][0])))
        c = _vnoise(np, self.seed, SALT["press"], i, z, PRESS_STEP)
        press = np.clip((thr - c) / PRESS_WIDTH + 0.5, 0.0, 1.0)
        gap = np.maximum(gap - press * (gap - self.gmin), self.gmin)
        g = gap.reshape(self.K + 1, NA)
        R = np.empty_like(g)
        phi = np.arange(NA) / NA
        R[0] = float(p["r0"]) + phi * g[1, 0]               # the inner turn meets the next one at the wrap
        R[1:] = R[0] + np.cumsum(g[1:], axis=0)
        R = R.ravel()[:self.K * NA + 1]
        S = np.concatenate([[0.0], np.cumsum(R[:-1] * (2 * math.pi / NA))])
        nd = {"R": R, "S": S, "press": press[:self.K * NA + 1]}
        self._nodes[m] = nd
        if len(self._nodes) > NODE_CACHE:
            self._nodes.popitem(last=False)
        return nd

    def _stack(self, m0, m1):
        np = _np()
        nodes = [self.node(m) for m in range(m0, m1 + 1)]
        return {k: np.stack([nd[k] for nd in nodes]) for k in ("R", "S", "press")}

    # ------------------------------------------------------------------ voxel lookup
    def _drift_at(self, z):
        """`drift` at every point of the array Z, evaluated once per distinct height."""
        np = _np()
        zu, inv = np.unique(z, return_inverse=True)
        d = self.drift(zu)
        d["hole_thr"] = np.quantile(self._q_hole, 1 - d["holes"])
        return {k: v[inv] for k, v in d.items()}

    def rolled(self, z, y, x):
        """Rolled-frame (rx, ry) of output points (z, y, x arrays): undo the buckle, the squash and the crush axis."""
        np = _np()
        d = self._drift_at(z)
        ca, sa = np.cos(d["alpha"]), np.sin(d["alpha"])
        py, px = y - self.cy, x - self.cx
        a = px * ca + py * sa
        b = -px * sa + py * ca
        b = b - d["buckle"] * np.sin(2 * math.pi * a / float(self.p["buckle_len"]) + d["phase"])
        return a, b / d["squash"], d

    def _lookup(self, st, m0, z, k, f, keys=("R", "S", "press")):
        """R, S and press (or KEYS) of winding K at angle fraction F (0 to 1) and heights Z, interpolated."""
        np = _np()
        fz = z / NODE_Z - m0
        mz = np.minimum(np.floor(fz).astype(np.int64), st["R"].shape[0] - 2)
        tz = fz - mz
        fi = k * NA + f * NA
        i0 = np.minimum(np.floor(fi).astype(np.int64), self.K * NA - 1)
        ti = fi - i0
        L = st["R"].shape[1]
        j00 = mz * L + i0
        j10 = j00 + L
        out = []
        for key in keys:
            a = st[key].ravel()
            lo = a.take(j00) + ti * (a.take(j00 + 1) - a.take(j00))
            hi = a.take(j10) + ti * (a.take(j10 + 1) - a.take(j10))
            out.append(lo + tz * (hi - lo))
        return out

    def points(self, z, y, x):
        """Density and truth at points (z, y, x arrays of one shape, float): dict of dens, labels (winding + 1, 0 off
        the sheet), contact (0 air, 1 sheet, 2 pressed), u (arc length), v (z), w (signed offset from the winding's
        center along the rolled radius, inner side positive), turn (theta / 2 pi); u, v, w, turn NaN off the sheet."""
        np = _np()
        p = self.p
        z, y, x = (np.asarray(a, np.float64).ravel() for a in (z, y, x))
        rx, ry, d = self.rolled(z, y, x)
        rho = np.hypot(rx, ry)
        f = np.mod(np.arctan2(ry, rx), 2 * math.pi) / (2 * math.pi)
        f = np.where(f >= 1.0, 0.0, f)
        m0 = int(math.floor(float(z.min()) / NODE_Z))
        m1 = int(math.floor(float(z.max()) / NODE_Z)) + 1
        st = self._stack(m0, m1)
        lo = np.zeros(len(z), np.int64)
        hi = np.full(len(z), self.K - 1, np.int64)
        while True:                                     # largest k with R(k) <= rho (R rises with k at fixed angle)
            act = lo < hi
            if not act.any():
                break
            mid = (lo + hi + 1) // 2
            r = self._lookup(st, m0, z, mid, f, ("R",))[0]
            ok = r <= rho
            lo = np.where(act & ok, mid, lo)
            hi = np.where(act & ~ok, mid - 1, hi)
        thick = float(p["thick"])
        half, sig = thick / 4, float(p["ply_sigma"]) * thick / 4
        dens = np.zeros(len(z))
        best = np.full(len(z), np.inf)
        lab = np.full(len(z), -1, np.int64)
        U = np.full(len(z), np.nan)
        W = np.full(len(z), np.nan)
        P = np.zeros(len(z))
        for j, kk in enumerate((lo, np.minimum(lo + 1, self.K - 1))):
            R, S, _ = self._lookup(st, m0, z, kk, f)
            dd = rho - R
            ok = (R < self.rmax) & ((lo + j) <= self.K - 1)
            hole = _vnoise(np, self.seed, SALT["hole"], S, z, HOLE_STEP) > d["hole_thr"]
            amp = np.where(hole, 0.15, 1.0)
            ply = np.exp(-0.5 * ((dd + half) / sig) ** 2) + np.exp(-0.5 * ((dd - half) / sig) ** 2)
            dens += np.where(ok, amp * ply, 0.0)
            on = ok & ~hole & (np.abs(dd) <= thick / 2) & (np.abs(dd) < best)
            best = np.where(on, np.abs(dd), best)
            lab = np.where(on, kk, lab)
            U = np.where(on, S, U)
            W = np.where(on, -dd, W)
            # the interface a voxel faces: the inner one (spacing that made this winding) on the inner side,
            # the outer one (the next winding's) on the outer side; the outermost winding has no outer neighbor
            pin = self._lookup(st, m0, z, kk, f, ("press",))[0]
            nxt = np.minimum(kk + 1, self.K - 1)
            Rn, pout = self._lookup(st, m0, z, nxt, f, ("R", "press"))
            pout = np.where((Rn < self.rmax) & (nxt > kk), pout, 0.0)
            pr = np.where(kk == 0, np.where(dd > 0, pout, 0.0), np.where(dd > 0, pout, pin))
            P = np.where(on, pr, P)
        sheet = lab >= 0
        return {"dens": dens, "labels": np.where(sheet, lab + 1, 0).astype(np.uint16),
                "contact": np.where(sheet, np.where(P > 0.5, 2, 1), 0).astype(np.uint8),
                "u": U.astype(np.float32), "v": np.where(sheet, z, np.nan).astype(np.float32),
                "w": W.astype(np.float32),
                "turn": np.where(sheet, lab + f, np.nan).astype(np.float32)}

    # ------------------------------------------------------------------ boxes
    def _grid(self, z0, z1, y0, y1, x0, x1):
        np = _np()
        return np.meshgrid(np.arange(z0, z1, dtype=np.float64), np.arange(y0, y1, dtype=np.float64),
                           np.arange(x0, x1, dtype=np.float64), indexing="ij")

    def block(self, z0, z1, y0, y1, x0, x1, kinds=KINDS):
        """The CT (uint8) and truth (dict, `points` names; `uvw` gives u, v and w) of the box [z0, z1) x [y0, y1) x
        [x0, x1). Any integers with z0 < z1, y0 < y1, x0 < x1; outside the section is air. Rendered with a halo so
        the blur never sees the box edge: equal bit for bit to the same voxels of any larger box."""
        np = _np()
        from scipy import ndimage as nd
        for a, b in ((z0, z1), (y0, y1), (x0, x1)):
            if int(b) <= int(a):
                raise SimError("a box needs z0 < z1, y0 < y1 and x0 < x1")
        z0, z1, y0, y1, x0, x1 = (int(v) for v in (z0, z1, y0, y1, x0, x1))
        bad = [k for k in kinds if k not in KINDS]
        if bad:
            raise SimError(f"unknown truth kind {bad[0]}; known: {', '.join(KINDS)}")
        p = self.p
        h = self.h
        Z0, Z1, Y0, Y1, X0, X1 = z0 - h, z1 + h, y0 - h, y1 + h, x0 - h, x1 + h
        shape = (Z1 - Z0, Y1 - Y0, X1 - X0)
        res = self.points(*self._grid(Z0, Z1, Y0, Y1, X0, X1))
        v = float(p["air"]) + (float(p["bright"]) - float(p["air"])) * np.clip(res["dens"].reshape(shape), 0, 1.6)
        v = v.astype(np.float32)
        if float(p["blur"]) > 0:
            v = nd.gaussian_filter(v, float(p["blur"]), mode="nearest")
        if float(p["noise"]) > 0:
            v = v + float(p["noise"]) * hashed_normal(self.seed, Z0, Z1, Y0, Y1, X0, X1, salt=SALT["noise"])
        core = (slice(h, h + z1 - z0), slice(h, h + y1 - y0), slice(h, h + x1 - x0))
        ct = np.clip(np.rint(v), 0, 255).astype(np.uint8)[core]
        names = []
        for k in kinds:
            names += ["u", "v", "w"] if k == "uvw" else [k]
        truth = {k: res[k].reshape(shape)[core] for k in names}
        return ct, truth

    def truth(self, z0, z1, y0, y1, x0, x1, kinds=KINDS):
        """The truth of the box alone, no CT (no halo): dict as `block`."""
        np = _np()
        if min(z1 - z0, y1 - y0, x1 - x0) <= 0:
            raise SimError("a box needs z0 < z1, y0 < y1 and x0 < x1")
        res = self.points(*self._grid(z0, z1, y0, y1, x0, x1))
        shape = (z1 - z0, y1 - y0, x1 - x0)
        names = []
        for k in kinds:
            if k not in KINDS:
                raise SimError(f"unknown truth kind {k}; known: {', '.join(KINDS)}")
            names += ["u", "v", "w"] if k == "uvw" else [k]
        return {k: np.asarray(res[k]).reshape(shape) for k in names}

    def chunk(self, cz, cy=0, cx=0, kinds=KINDS):
        """Chunk (cz, cy, cx) of edge CHUNK: `block` of [cz CHUNK, (cz + 1) CHUNK) and likewise in y and x."""
        c = CHUNK
        return self.block(cz * c, (cz + 1) * c, cy * c, (cy + 1) * c, cx * c, (cx + 1) * c, kinds)

    def __getitem__(self, key):
        """A read-only view: `scroll[z0:z1, y0:y1, x0:x1]` is the CT (uint8) of the box. z needs both bounds (any
        integers, negative too); y and x default to the section; steps must be 1; an integer keeps one plane and
        drops its axis."""
        if not isinstance(key, tuple):
            key = (key,)
        key = key + (slice(None),) * (3 - len(key))
        if len(key) != 3:
            raise SimError("index with at most three axes: z, y, x")
        bounds, drop = [], []
        for ax, k in enumerate(key):
            if isinstance(k, int):
                k, _ = slice(k, k + 1), drop.append(ax)
            if not isinstance(k, slice) or k.step not in (None, 1):
                raise SimError("index with slices of step 1 or integers")
            if ax == 0 and (k.start is None or k.stop is None):
                raise SimError("z has no end: give both bounds, scroll[z0:z1, ...]")
            n = (None, self.Y, self.X)[ax]
            a = 0 if k.start is None else int(k.start)
            b = n if k.stop is None else int(k.stop)
            bounds += [a, b]
        ct = self.block(*bounds, kinds=())[0]
        if drop:
            ct = ct.squeeze(axis=tuple(drop))
        return ct


# ------------------------------------------------------------------ streaming
def patch_origin(seed, n, size, section):
    """Origin (z0, y0, x0) of patch N of a stream: z0 = N size_z, so no two patches share a voxel, and (y0, x0)
    hashed from (seed, N) within the section."""
    np = _np()
    sz, sy, sx = size
    hy = _u01(np, _hash3(np, seed, SALT["patch"], n, 0, 0), 0)
    hx = _u01(np, _hash3(np, seed, SALT["patch"], n, 1, 0), 0)
    return (int(n) * sz, int(hy * (section[0] - sy + 1)), int(hx * (section[1] - sx + 1)))


def patches(seed, size=(32, 64, 64), start=0, shard=0, shards=1, kinds=("labels",), over=None, count=None):
    """Patches of SIZE from InfiniteScroll(SEED, OVER), forever (or COUNT of them): patch n = START + SHARD,
    START + SHARD + SHARDS, ... at `patch_origin`. Shards with the same START and SHARDS never repeat a patch or
    a voxel. Yields dicts: ct (uint8), the truth KINDS, origin, index."""
    size = tuple(int(v) for v in size)
    if len(size) != 3 or min(size) < 1:
        raise SimError("size is three sizes (z, y, x) of 1 voxel or more")
    if not 0 <= int(shard) < int(shards):
        raise SimError("shard lies in 0 to shards - 1")
    sc = InfiniteScroll(seed, over)
    if size[1] > sc.Y or size[2] > sc.X:
        raise SimError("a patch is no larger than the section in y and x")
    n, done = int(start) + int(shard), 0
    while count is None or done < int(count):
        z0, y0, x0 = patch_origin(sc.seed, n, size, (sc.Y, sc.X))
        ct, tr = sc.block(z0, z0 + size[0], y0, y0 + size[1], x0, x0 + size[2], kinds)
        yield dict(tr, ct=ct, origin=(z0, y0, x0), index=n)
        n += int(shards)
        done += 1


def torch_dataset(seed, size=(32, 64, 64), start=0, kinds=("labels",), over=None, rank=0, world=1):
    """A torch IterableDataset streaming `patches` forever, sharded over DataLoader workers and RANK of WORLD
    processes so no two workers yield the same patch. Labels come as int64, the CT as uint8. Needs torch
    (imported here only)."""
    try:
        import torch
        from torch.utils.data import IterableDataset, get_worker_info
    except ImportError as e:
        raise SimError("torch_dataset needs torch") from e

    class InfiniteDataset(IterableDataset):
        def __iter__(self):
            info = get_worker_info()
            wid, nw = (info.id, info.num_workers) if info is not None else (0, 1)
            shard, shards = int(rank) * nw + wid, int(world) * nw
            for it in patches(seed, size, start, shard, shards, kinds, over):
                out = {"ct": torch.from_numpy(it["ct"].copy()), "index": it["index"],
                       "origin": torch.tensor(it["origin"])}
                for k in it:
                    if k not in ("ct", "index", "origin"):
                        a = it[k]
                        out[k] = torch.from_numpy(a.astype("int64") if a.dtype.kind in "ui" else a.copy())
                yield out

    return InfiniteDataset()


# ------------------------------------------------------------------ command line
def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.scrollinf", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("block", help="render one box at any height and print its summary")
    b.add_argument("z0", type=int)
    b.add_argument("z1", type=int)
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--yx", type=int, nargs=4, metavar=("Y0", "Y1", "X0", "X1"), default=None,
                   help="the box in y and x (default: the whole section)")
    b.add_argument("--out", default=None, help="write ct and truth to this .npz")
    b.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        sc = InfiniteScroll(a.seed)
        y0, y1, x0, x1 = a.yx or (0, sc.Y, 0, sc.X)
        ct, tr = sc.block(a.z0, a.z1, y0, y1, x0, x1)
    except SimError as e:
        print(f"scrollinf: {e}")
        return 2
    np = _np()
    d = sc.drift(np.array([(a.z0 + a.z1) / 2.0]))
    lab = tr["labels"]
    res = {"tool": "kit.scrollinf block", "seed": a.seed, "box": [a.z0, a.z1, y0, y1, x0, x1],
           "ct_mean": round(float(ct.mean()), 3), "sheet_share": round(float((lab > 0).mean()), 4),
           "windings": int(len(np.unique(lab[lab > 0]))),
           "pressed_share": round(float((tr["contact"] == 2).sum() / max(1, (lab > 0).sum())), 4),
           "drift": {k: round(float(v[0]), 4) for k, v in d.items()}}
    if a.out:
        np.savez_compressed(a.out, ct=ct, **tr)
        res["out"] = a.out
    if a.json:
        print(json.dumps(res))
    else:
        print(f"box {res['box']}: ct mean {res['ct_mean']}, sheet {res['sheet_share']}, {res['windings']} windings, "
              f"pressed {res['pressed_share']}; drift {res['drift']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
