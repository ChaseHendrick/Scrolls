"""ScrollSim carbonization: density drift, gas voids, blisters and shrinkage cracks in the plies.

One of ScrollSim's optional physics models (5 Dec 2026). Off by default: `CarbonMixin` wraps a scroll's `ply_fiber`
(kit.scrollsim2's hook, inherited by kit.scrollfast), so kit.scrollsim2's own renders are unchanged.

What carbonization does to papyrus (sources and numbers: docs/logs/2026-12-05-scrollsim-physics-literature.md,
section 3). Heated to about 300 to 400 C in a pyroclastic flow, the
plant polymers soften (hemicellulose and lignin go fluid near 200 C), lose mass as gas and shrink, more across the
fibres than along them. Gas trapped in softened material leaves voids; where the two plies are sealed together it can
lift them apart (blisters, delamination); the shrinkage cracks the brittle char across the fibres; and how far each
part carbonized varies with its depth in the roll, so the density drifts.

The model, per ply, as factors on the ply's density (s the arc length, z the height, c the depth from the ply's
centre; scroll voxels; lengths in micrometres converted with `voxel_um`):
  drift     1 + drift_grad (s / s_end - 1/2) + drift_sd n(s, z), n a smooth hashed field of correlation drift_len
  voids     hashed sparse spheres in (s, z, c) (`void_share` of cells of `void_um`), radius log-normal around
            void_um / 2, density 1 - void_depth inside (a smooth edge)
  blisters  lens-shaped voids on the plane between the plies (c = +half for the recto, -half for the verso), each
            `blister_um` across and up to `blister_h` thicknesses high, on `blister_share` of the sheet's area
  cracks    lines across the fibres (constant s for the recto, constant z for the verso), spaced about `crack_um`
            apart with jitter, `crack_w_um` wide, each through `crack_depth` of the density, broken along their length
            (`crack_len_um` segments)
Model output only; parameters are provisional literature values, never fitted to a realism critic.
"""
import math

from kit import scrollsim2 as s2

VERSION = 1
SALT = {"drift": 601, "void": 602, "blister": 603, "crack": 604}

DEFAULTS = {
    "voxel_um": 8.86,
    "drift_grad": 0.15,      # density change from the core to the outside of the roll (share)
    "drift_sd": 0.10,        # smooth density variation (relative sd)
    "drift_len_um": 3000.0,
    "void_share": 0.03,      # share of void cells holding a void
    "void_um": 40.0,         # void cell size; mean void diameter about half of it
    "void_depth": 0.9,
    "blister_share": 0.04,   # share of the sheet's area under a blister
    "blister_um": 800.0,
    "blister_h": 0.6,        # blister height, share of the sheet thickness
    "crack_um": 500.0,       # mean crack spacing across the fibres
    "crack_w_um": 6.0,
    "crack_depth": 0.8,
    "crack_len_um": 1500.0,  # crack segment length along the crack
    "amp": 1.0,              # 0 turns every effect off
}


class CarbonError(ValueError):
    pass


def params(over=None):
    p = dict(DEFAULTS)
    for k, v in (over or {}).items():
        if k not in DEFAULTS:
            raise CarbonError(f"unknown parameter {k!r}")
        p[k] = float(v)
    for k in ("voxel_um", "drift_len_um", "void_um", "blister_um", "crack_um", "crack_w_um", "crack_len_um"):
        if not p[k] > 0:
            raise CarbonError(f"{k} must be above 0")
    for k in ("void_share", "void_depth", "blister_share", "crack_depth"):
        if not 0 <= p[k] <= 1:
            raise CarbonError(f"{k} must be in [0, 1]")
    return p


def _np():
    import numpy as np
    return np


def _u(np, seed, salt, k, *ints):
    a = list(ints) + [0] * (3 - len(ints))
    return s2._u01(np, s2._hash3(np, seed, salt, *a[:3]), k)


def value_noise(np, seed, salt, x, y):
    """Smooth unit-variance noise: bilinear value noise on the integer lattice of (x, y), cosine-eased."""
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - ix, y - iy
    fx, fy = 0.5 - 0.5 * np.cos(math.pi * fx), 0.5 - 0.5 * np.cos(math.pi * fy)
    g = lambda a, b: 2 * _u(np, seed, salt, 0, a, b) - 1                       # noqa: E731
    v = (g(ix, iy) * (1 - fx) * (1 - fy) + g(ix + 1, iy) * fx * (1 - fy)
         + g(ix, iy + 1) * (1 - fx) * fy + g(ix + 1, iy + 1) * fx * fy)
    return v / 0.45                                                               # about unit sd after easing


def drift(np, p, seed, s, z, s_end):
    L = p["drift_len_um"] / p["voxel_um"]
    return 1 + p["drift_grad"] * (s / max(s_end, 1.0) - 0.5) + p["drift_sd"] * value_noise(np, seed, SALT["drift"], s / L, z / L)


def voids(np, p, seed, ply, s, z, c):
    v = p["void_um"] / p["voxel_um"]
    out = np.ones(np.shape(s))
    i, j, k = (np.floor(x / v).astype(np.int64) for x in (s, z, c))
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for dk in (-1, 0, 1):
                a, b, cc = i + di, j + dj, k + dk
                key = a * 7 + ply
                on = _u(np, seed, SALT["void"], 0, key, b, cc) < p["void_share"]
                cx = (a + _u(np, seed, SALT["void"], 1, key, b, cc)) * v
                cy = (b + _u(np, seed, SALT["void"], 2, key, b, cc)) * v
                cz = (cc + _u(np, seed, SALT["void"], 3, key, b, cc)) * v
                r = 0.25 * v * np.exp(0.4 * (2 * _u(np, seed, SALT["void"], 4, key, b, cc) - 1))
                d2 = ((s - cx) ** 2 + (z - cy) ** 2 + (c - cz) ** 2) / np.maximum(r, 0.3) ** 2
                out *= np.where(on, 1 - p["void_depth"] * np.exp(-d2 ** 2), 1.0)
    return out


def blisters(np, p, seed, ply, s, z, c, half, t):
    """Voids on the inter-ply plane: lens of footprint blister_um, centre height blister_h t / 2."""
    B = p["blister_um"] / p["voxel_um"]
    cell = B / math.sqrt(max(p["blister_share"], 1e-9))
    out = np.ones(np.shape(s))
    i, j = np.floor(s / cell).astype(np.int64), np.floor(z / cell).astype(np.int64)
    plane = half if ply == 0 else -half                                     # the face toward the other ply
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            a, b = i + di, j + dj
            cs = (a + _u(np, seed, SALT["blister"], 0, a, b)) * cell
            cz = (b + _u(np, seed, SALT["blister"], 1, a, b)) * cell
            q = ((s - cs) ** 2 + (z - cz) ** 2) / (0.5 * B) ** 2
            h = p["blister_h"] * t * 0.5 * np.sqrt(np.clip(1 - q, 0, 1))      # the lens's half height
            inside = np.abs(c - plane) < h
            out *= np.where((q < 1) & inside, 0.1, 1.0)
    return out


def cracks(np, p, seed, ply, s, z):
    """Cracks across the fibres: the recto's fibres run along s, so its cracks are lines of constant s."""
    across, along = (s, z) if ply == 0 else (z, s)
    sp = p["crack_um"] / p["voxel_um"]
    w = p["crack_w_um"] / p["voxel_um"]
    seg = p["crack_len_um"] / p["voxel_um"]
    k = np.floor(across / sp).astype(np.int64)
    out = np.ones(np.shape(s))
    for dk in (0, 1):
        kk = k + dk
        pos = (kk + 0.8 * _u(np, seed, SALT["crack"], 0, kk, ply)) * sp
        m = np.floor(along / seg).astype(np.int64)
        on = _u(np, seed, SALT["crack"], 1, kk, m, ply) < 0.7                  # broken along its length
        out *= np.where(on, 1 - p["crack_depth"] * np.exp(-((across - pos) / max(w, 0.2)) ** 2), 1.0)
    return out


class CarbonMixin:
    """Mix in before a scroll class: `type("C", (CarbonMixin, Scroll2), {})` or `carbon_class(Scroll2)`. CARBON: this module's parameters."""

    def __init__(self, p, *a, carbon=None, **kw):
        self.carbon = params(carbon)
        super().__init__(p, *a, **kw)

    def ply_fiber(self, which, tex, fib, s, z, c, t):
        np = _np()
        f = super().ply_fiber(which, tex, fib, s, z, c, t)
        q = self.carbon
        if q["amp"] == 0:
            return f
        ply = 0 if which == "recto" else 1
        seed = int(self.p["seed"])
        s, z, c, t = (np.broadcast_to(np.asarray(x, np.float64), np.shape(f)) for x in (s, z, c, t))
        half = t / 4
        g = np.ones(np.shape(f))
        m = np.isfinite(c) & (np.abs(c) < 3 * half + 2)
        if m.any():
            sm_, zm, cm, hm, tm = s[m], z[m], c[m], half[m], t[m]
            gm = drift(np, q, seed, sm_, zm, float(self.s_end))
            gm = gm * voids(np, q, seed, ply, sm_, zm, cm) * cracks(np, q, seed, ply, sm_, zm)
            gm = gm * blisters(np, q, seed, ply, sm_, zm, cm, hm, tm)
            g[m] = 1 + q["amp"] * (gm - 1)
        return f * g


def carbon_class(base):
    """A carbonized version of the scroll class BASE."""
    return type("Carbon" + base.__name__, (CarbonMixin, base), {})
