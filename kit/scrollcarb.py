#!/usr/bin/env python3
"""scrollcarb: carbonization physics on top of kit.scrollsim2, opt-in, in a subclass (Scroll2C).

kit/scrollsim2.py is not edited; this module adds opt-in keys (all off by default) and `make_scroll(over)`, which
returns a plain kit.scrollsim2.Scroll2 when none is on, so the CT and labels without them are scrollsim2's own, bit
for bit. Sources and claim labels: docs/logs/2026-12-02-carbonization.md. Almost none of the amplitudes is
published: the ranges are wide limits, not a calibration.

- Compaction with an outer-hotter gradient (carb_thin, carb_grad, carb_mass): every winding loses a share of its
  thickness, carb_thin at the outermost winding and carb_thin (1 - carb_grad) at the center, linear in between.
  The thickness grid is thinned and each winding pulled in by what its pressed contacts lost, so contacts stay
  closed; voxels, labels, surfaces and ink truth read the new geometry. carb_mass keeps that share of the lost
  areal mass (the ply peak rises).
- Charred skin (carb_crust, carb_skin_um): density times 1 + carb_crust exp(-depth / skin) under each sheet face.
- Fused contacts (carb_fuse, carb_fuse_gap): the density dip between two touching windings is filled in.
- Ink crackle (carb_ink_crack, carb_ink_cell, carb_ink_crack_w): the ink deposit loses density on the edges of a
  Voronoi tiling of the page. Ink truth and the noink twin are unchanged.

Synthetic data: a score on it is model output, never a reading of a scroll.

  python -m kit.scrollcarb show [--json]            the keys, defaults and ranges
"""
import argparse
import json
import math
import sys

from . import scrollsim2 as s2

# key: (default, low, high). Lengths in voxels unless named _um.
KEYS = {
    "carb_thin": (0.0, 0.0, 0.6),       # share of thickness lost at the hottest (outermost) winding; 0 off
    "carb_grad": (0.5, 0.0, 1.0),       # the innermost winding loses (1 - carb_grad) of the outer loss
    "carb_mass": (0.0, 0.0, 1.0),       # share of the lost areal mass kept (0: peak unchanged, 1: denser)
    "carb_crust": (0.0, -0.9, 1.0),     # relative density change of the skin under each face; 0 off
    "carb_skin_um": (6.0, 0.5, 60.0),   # the skin's e-folding depth, um
    "carb_fuse": (0.0, 0.0, 1.0),       # share of the dip between touching windings filled; 0 off
    "carb_fuse_gap": (1.5, 1e-6, 8.0),  # face gap over which fusing falls from full to none, voxels
    "carb_ink_crack": (0.0, 0.0, 1.0),  # share of the ink deposit removed on its crackle lines; 0 off
    "carb_ink_cell": (12.0, 3.0, 200.0),   # crackle cell size along the sheet and z, voxels
    "carb_ink_crack_w": (0.5, 0.2, 50.0),  # crack half width (Gaussian sigma), voxels; at most cell / 4
}
DEFAULTS = {k: v[0] for k, v in KEYS.items()}
SWITCHES = ("carb_thin", "carb_crust", "carb_fuse", "carb_ink_crack")
SALT = 406                     # hash salt of the crackle's Voronoi seeds (scrollsim2 uses 13 to 405 and 300 to 301)


def _np():
    import numpy
    return numpy


def wants(over):
    """True when OVER turns on any carbonization effect."""
    o = over or {}
    return any(float(o.get(k, 0.0)) != 0 for k in SWITCHES)


def split(over):
    """(scrollsim2 OVER, carbonization keys with defaults filled), the keys checked."""
    o = dict(over or {})
    ck = {k: float(o.pop(k, d)) for k, d in DEFAULTS.items()}
    for k, (_, lo, hi) in KEYS.items():
        if not lo <= ck[k] <= hi:
            raise s2.SimError(f"{k} lies in {lo:g} to {hi:g}")
    if ck["carb_ink_crack_w"] > ck["carb_ink_cell"] / 4:
        raise s2.SimError("carb_ink_crack_w is at most carb_ink_cell / 4")
    return o, ck


def params(over=None):
    """scrollsim2.params of OVER with the carbonization keys checked and put back (the full OVER of Scroll2C)."""
    base, ck = split(over)
    p = s2.params(base)
    p.update(ck)
    return p


def make_scroll(over):
    """A Scroll2C when OVER turns on carbonization, else a plain kit.scrollsim2.Scroll2 (the keys at their defaults
    dropped), so a scroll without them is scrollsim2's own."""
    return Scroll2C(over) if wants(over) else s2.Scroll2(s2.params(split(over)[0]))


class Scroll2C(s2.Scroll2):
    """kit.scrollsim2.Scroll2 with the carbonization keys. OVER may carry the carb_* keys; everything else is
    scrollsim2's. No random stream is drawn here, so every other field of the seed is the parent's."""

    def __init__(self, over):
        base, self.ck = split(over)
        self._carb_ready = False
        super().__init__(base)
        self.p2 = dict(self.p2, **self.ck)

    # ------------------------------------------------------------------ geometry: compaction
    def _physics_build(self):
        """Thin the thickness grid and pull the windings in before the parent's sheet physics (joins, ripple), then
        restore the parent's turn floor (0.75 of the contact spacing) so the turn search stays exact."""
        np = _np()
        ck = self.ck
        self._skin = ck["carb_skin_um"] / float(self.p2["voxel_um"])
        if ck["carb_thin"] > 0:
            n, nz = self.R.shape
            old = self.thick
            self.thick = old * self._keep(np.arange(n) * self.dth)[:, None]
            lost = np.asarray(self.press) * float(self.p2["touch"]) * (old - self.thick)
            lost = lost.reshape(n // s2.ANG, s2.ANG, nz)
            lost[0] = 0                                   # the first turn has no winding inside it
            self.R = self.R - np.cumsum(lost, 0).reshape(n, nz)
        super()._physics_build()
        if ck["carb_thin"] > 0:
            R = self.R.copy()
            tf = 0.75 * float(self.p2["touch"])
            for t in range(1, R.shape[0] // s2.ANG):
                a, b = slice(t * s2.ANG, (t + 1) * s2.ANG), slice((t - 1) * s2.ANG, t * s2.ANG)
                R[a] = np.maximum(R[a], R[b] + tf * 0.5 * (self.thick[a] + self.thick[b]))
            self.R = R
        self._carb_ready = True

    def _keep(self, theta):
        """Share of the thickness kept at winding angle THETA: 1 - carb_thin x heat, heat 1 at the last used
        winding and 1 - carb_grad at the center, linear in the node index (exact under bilinear lookup)."""
        np = _np()
        frac = np.clip(np.asarray(theta, np.float64) / self.dth / max(self.n_end - 1, 1), 0, 1)
        return 1 - self.ck["carb_thin"] * (1 - self.ck["carb_grad"] * (1 - frac))

    def _amp(self, theta):
        """Ply peak gain at THETA: 1 + carb_mass (1 / keep - 1); carb_mass 1 keeps each ply's areal mass."""
        if self.ck["carb_thin"] <= 0 or self.ck["carb_mass"] <= 0:
            return 1.0
        return 1 + self.ck["carb_mass"] * (1 / self._keep(theta) - 1)

    # ------------------------------------------------------------------ density: skin, mass and fusing
    def _two(self, out):
        """For each point, the winding j the turn search finds (largest R at most rho) and j + 1: per winding the
        mask, signed distance d, radius, half ply spacing, ply sigma and theta, as the parent's voxels reads them."""
        np = _np()
        rho, phi, z, j = self.locate_turn(self.rolled(out))
        res = []
        for dk in (0, 1):
            k = j + dk
            ok = (k >= 0) & (k <= self.max_k)
            thk = phi + 2 * math.pi * np.clip(k, 0, self.max_k)
            ok &= (thk >= 0) & (thk <= self.theta_end)
            thz = np.where(ok, thk, 0)
            rk, t, dl = self._lookup3(thz, z)
            hole = self.hole_at(thz, z)
            res.append({"ok": ok, "d": np.where(ok, rho - rk, np.inf), "r": rk, "half": t / 4 + dl / 2,
                        "sig": float(self.p2["ply_sigma"]) * t / 4, "th": thz, "amp": np.where(hole, 0.2, 1.0)})
        return res

    def voxels(self, out, width=1.0, ink=True):
        """The parent's voxels, then the nearer winding's mass and skin gain on the density, then the fused dip.
        Labels, theta, ink truth and the distance are the parent's."""
        np = _np()
        dens, lab, theta, inked, near = super().voxels(out, width, ink)
        ck = self.ck
        if not self._carb_ready or not (ck["carb_thin"] > 0 or ck["carb_crust"] != 0 or ck["carb_fuse"] > 0):
            return dens, lab, theta, inked, near
        w0, w1 = self._two(out)
        if ck["carb_thin"] > 0 or ck["carb_crust"] != 0:
            pick = np.abs(w1["d"]) < np.abs(w0["d"])
            g = {}
            for key in ("d", "half", "sig", "th"):
                g[key] = np.where(pick, w1[key], w0[key])
            gain = self._amp(g["th"]) * np.ones(len(dens))
            if ck["carb_crust"] != 0:
                depth = np.maximum(g["half"] + s2.HALFMAX * g["sig"] - np.abs(g["d"]), 0)
                gain = gain * (1 + ck["carb_crust"] * np.exp(-depth / self._skin))
            dens = np.where(np.isfinite(g["d"]), dens * gain, dens)
        if ck["carb_fuse"] > 0:
            gap = (w1["r"] - w1["half"] - s2.HALFMAX * w1["sig"]) - (w0["r"] + w0["half"] + s2.HALFMAX * w0["sig"])
            bond = np.clip(1 - gap / ck["carb_fuse_gap"], 0, 1)
            between = w0["ok"] & w1["ok"] & (w0["d"] >= w0["half"]) & (w1["d"] <= -w1["half"]) & (bond > 0)
            floor = np.minimum(w0["amp"] * self._amp(w0["th"]), w1["amp"] * self._amp(w1["th"]))
            dens = np.where(between, dens + ck["carb_fuse"] * bond * np.maximum(floor - dens, 0), dens)
        return dens, lab, theta, inked, near

    # ------------------------------------------------------------------ ink crackle
    def _ink_apply(self, ik, ok, d, half, sig, s, z, hole, tr, recto, dens):
        """The parent's ink writer, then the deposit it added to DENS loses carb_ink_crack of itself on the
        crackle lines (the absorbed zone and the truth are the parent's)."""
        np = _np()
        if self.ck["carb_ink_crack"] <= 0:
            return super()._ink_apply(ik, ok, d, half, sig, s, z, hole, tr, recto, dens)
        before = dens.copy()
        recto, hit = super()._ink_apply(ik, ok, d, half, sig, s, z, hole, tr, recto, dens)
        t = np.flatnonzero(dens != before)
        if len(t):
            st, zt = np.broadcast_to(s, dens.shape)[t], np.broadcast_to(z, dens.shape)[t]
            dens[t] -= self.ck["carb_ink_crack"] * self.crackle(st, zt) * (dens[t] - before[t])
        return recto, hit

    def crackle(self, s, z):
        """Crack lines of the ink deposit at along-sheet S and rolled Z, 0 to 1: Gaussian ridges of half width
        carb_ink_crack_w on the edges of a Voronoi tiling whose seeds are hashed one per cell of carb_ink_cell, so a
        point reads only its 3 x 3 cells and any block split gives the same lines."""
        np = _np()
        C, w = self.ck["carb_ink_cell"], self.ck["carb_ink_crack_w"]
        s, z = np.asarray(s, np.float64), np.asarray(z, np.float64)
        cs, cz = np.floor(s / C), np.floor(z / C)
        d1, d2 = np.full(s.shape, np.inf), np.full(s.shape, np.inf)
        p1, p2 = np.zeros(s.shape + (2,)), np.zeros(s.shape + (2,))
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                h = s2._hash3(np, self.p2["seed"], SALT, cs + a, cz + b, 0)
                q = np.stack([(cs + a + s2._u01(np, h, 0)) * C, (cz + b + s2._u01(np, h, 1)) * C], -1)
                dist = np.hypot(q[..., 0] - s, q[..., 1] - z)
                first = dist < d1
                second = ~first & (dist < d2)
                d2 = np.where(first, d1, np.where(second, dist, d2))
                p2 = np.where(first[..., None], p1, np.where(second[..., None], q, p2))
                d1 = np.where(first, dist, d1)
                p1 = np.where(first[..., None], q, p1)
        dq = p2 - p1
        sep = np.maximum(np.hypot(dq[..., 0], dq[..., 1]), 1e-9)
        edge = (d2 ** 2 - d1 ** 2) / (2 * sep)          # distance to the bisector of the two nearest seeds
        return np.exp(-0.5 * (edge / w) ** 2)

    def ink_report(self):
        out = super().ink_report()
        out["carbonization"] = dict(self.ck)
        return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.scrollcarb", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show", help="the carbonization keys, defaults and ranges")
    s.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        if a.json:
            print(json.dumps({k: {"default": v[0], "low": v[1], "high": v[2]} for k, v in KEYS.items()}, indent=1))
        else:
            for k, (dflt, lo, hi) in KEYS.items():
                print(f"{k}: default {dflt:g}, range {lo:g} to {hi:g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
