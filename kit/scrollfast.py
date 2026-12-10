#!/usr/bin/env python3
"""scrollfast: kit.scrollsim2's renderer, faster, with the same output bit for bit.

FastScroll2 is a kit.scrollsim2.Scroll2 (same parameters, geometry, truth and refusals) whose block render costs less:

- The density on its own, smaller halo (`density_halo`): the density needs a halo only as wide as the filters that
  act on it (phase, blur and point spread, edge); the noise fields need more (`halo`) but are cheap, so they are made
  on the full box and cut to the density's. Most of a block's time is the density, so a smaller density box is most
  of the gain.
- The noink twin from the same geometry pass: `scan_block(..., twin=True)` returns the twin's CT (the same scroll
  with ink_off 1) beside the scroll's, from one density pass that keeps the ply density before the ink writer
  paints it, and with the twin's noise fields reused from the scroll's (they are hashed by position and seed, so
  equal). The twin costs its scan model only, not a second geometry pass or a second scroll's set-up. An inked and
  an ink-free volume that differ only in the ink are the paired input a 3D ink method can be checked against.

Both keep every value: tests/test_scrollfast.py checks the CT, labels, ink truth and the twin against Scroll2 and a
separate noink twin scroll, bit for bit, with every scan model part, sheet physics, sheet ends, the ink writer and
supersampling on; `bench` times both on a kit.simink3d test crop and checks its hashes against the published manifest.
kit/scrollsim2.py itself is unchanged.

    from kit.scrollfast import FastScroll2
    sc = FastScroll2(params)
    ct, labels, air, ink, ct_noink = sc.scan_block(z0, z1, y0, y1, x0, x1, with_ink=True, twin=True)

    python -m kit.scrollfast bench [--crop t01] [--edge 128] [--repeat 1] [--json]

A simulator: its volumes are synthetic, and a score on them says nothing about a real scroll.
"""
import math

from . import scrollsim2 as s2
from . import simjit
from .scrollsim2 import (HALFMAX, HASH_SALT, NPS_SIGMAS, POINTS_PER_PASS, _ndi, _np, _smooth_noise_gain,
                         apply_phase, hashed_normal, nps_band_gain)


class FastScroll2(s2.Scroll2):
    """kit.scrollsim2.Scroll2 with the twin pass and the density halo (module docstring); output equal bit for bit.
    With numba installed (kit.simjit) its lookups run as compiled kernels, still bit for bit."""

    # ------------------------------------------------------------------ compiled lookups (kit.simjit), optional
    def _jit(self):
        """kit.simjit's kernels, or None (numba absent or KIT_SIM_JIT=0); read once per scroll."""
        if "_jk" not in self.__dict__:
            self._jk = simjit.kernels()
        return self._jk

    def _grid64(self, grid):
        np = _np()
        return grid if grid.dtype == np.float64 and grid.flags.c_contiguous else self._f64(grid)

    def at(self, grid, theta, z):
        k = self._jit()
        if k is None:
            return super().at(grid, theta, z)
        np = _np()
        fi, fj = np.broadcast_arrays(np.asarray(self._fi(theta), np.float64), np.asarray(self._fz(z), np.float64))
        return k["bilerp"](self._grid64(grid), np.ascontiguousarray(fi).ravel(),
                           np.ascontiguousarray(fj).ravel()).reshape(fi.shape)

    def R_at(self, theta, z):
        k = self._jit()
        if k is None:
            return super().R_at(theta, z)
        np = _np()
        fi, fj = np.broadcast_arrays(np.asarray(self._fi(theta), np.float64), np.asarray(self._fz(z), np.float64))
        r = k["bilerp"](self._grid64(self.R), np.ascontiguousarray(fi).ravel(),
                        np.ascontiguousarray(fj).ravel()).reshape(fi.shape)
        return np.where((theta >= 0) & (theta <= self.theta_end), r, np.inf)

    def _lookup3(self, theta, z):
        k = self._jit()
        if k is None:
            return super()._lookup3(theta, z)
        np = _np()
        fi, fj = np.broadcast_arrays(np.asarray(self._fi(theta), np.float64), np.asarray(self._fz(z), np.float64))
        out = k["lookup3"](self._grid64(self.R), self._grid64(self.thick), self._grid64(self.delam),
                           np.ascontiguousarray(fi).ravel(), np.ascontiguousarray(fj).ravel())
        return [o.reshape(fi.shape) for o in out]

    def _tex_at(self, name, z, s):
        k = self._jit()
        if k is None:
            return super()._tex_at(name, z, s)
        np = _np()
        a = self.textures()[name]
        zz, ss = np.broadcast_arrays(np.asarray(z, np.float64), np.asarray(s, np.float64))
        return k["tex_at"](a, np.ascontiguousarray(zz).ravel(), np.ascontiguousarray(ss).ravel()).reshape(zz.shape)

    def _disp(self, xyz):
        k = self._jit()
        if k is None:
            return super()._disp(xyz)
        np = _np()
        cz = np.ascontiguousarray(xyz[:, 2] / s2.WG + 1, np.float64)
        cy = np.ascontiguousarray(xyz[:, 1] / s2.WG + 1, np.float64)
        cx = np.ascontiguousarray(xyz[:, 0] / s2.WG + 1, np.float64)
        return np.stack([k["trilinear"](self.D[i], cz, cy, cx).astype(self.D[i].dtype, copy=False)
                         for i in range(3)], 1)

    def _coarse_at(self, field, Z0, Z1, Y0, Y1, X0, X1):
        k = self._jit()
        if k is None:
            return super()._coarse_at(field, Z0, Z1, Y0, Y1, X0, X1)
        np = _np()
        gz = (np.arange(Z0, Z1) + 0.5) / self.Z * field.shape[0] - 0.5
        gy = (np.arange(Y0, Y1) + 0.5) / self.Y * field.shape[1] - 0.5
        gx = (np.arange(X0, X1) + 0.5) / self.X * field.shape[2] - 0.5
        G = np.meshgrid(gz, gy, gx, indexing="ij")
        f = field if field.dtype == np.float64 else field.astype(np.float64)
        v = k["trilinear"](np.ascontiguousarray(f), *(np.ascontiguousarray(g, np.float64).ravel() for g in G))
        return v.reshape(G[0].shape).astype(field.dtype, copy=False)

    def voxels(self, out, width=1.0, ink=True, pair=False):
        """As Scroll2.voxels (density, label as turn index, its theta, the ink writer's 3D ink truth, all false when
        it is off, and the distance to the nearest winding center, inf outside the roll). WIDTH is the edge
        of the cube each point stands for (output voxels), for the ink's partial volume; INK false leaves ink out.
        PAIR true adds a sixth value, the density of the noink twin (the same scroll with ink_off 1) from the same
        geometry pass: equal bit for bit to the twin's own `voxels`, at no geometry cost."""
        np = _np()
        p = self.p
        rolled = self.rolled(out)
        rho, phi, z, j = self.locate_turn(rolled)
        N = len(rho)
        inked = np.zeros(N, bool)
        ik = self._ink_ctx(phi, width) if (ink and self.ink_on) else None
        dens = np.zeros(N, np.float64)
        dens2 = np.zeros(N, np.float64) if pair else None
        best = np.full(N, np.inf)
        near_any = np.full(N, np.inf)
        lab = np.full(N, -1, np.int64)
        for dk in (-1, 0, 1, 2):
            k = j + dk
            ok = (k >= 0) & (k <= self.max_k)
            kk = np.clip(k, 0, self.max_k)
            thk = phi + 2 * math.pi * kk
            inr = (thk >= 0) & (thk <= self.theta_end)
            ok &= inr
            if not ok.any():
                continue
            thz = np.where(ok, thk, 0)
            rk, t, dl = self._lookup3(thz, z)
            d = np.where(ok, rho - rk, np.inf)
            half = t / 4 + dl / 2
            sig = float(p["ply_sigma"]) * t / 4
            s = self.s_at(thz)
            tr = self._tex_at("recto", z, s)
            tv = self._tex_at("verso", z, s)
            hole = self.hole_at(thz, z)
            ok &= ~self.end_at(thz, z)                          # a sheet end: no sheet, no label, no ink
            amp = np.where(hole, 0.2, 1.0)
            fib = float(p["fiber"])
            recto = np.exp(-0.5 * ((d + half) / sig) ** 2) * self.ply_fiber("recto", tr, fib, s, z, d + half, t)
            verso = np.exp(-0.5 * ((d - half) / sig) ** 2) * self.ply_fiber("verso", tv, fib, s, z, d - half, t)
            if self._crack_p > 0 or self._ply is not None:   # sheet physics: cracks and ply variation, labels kept
                gr, gv = self._sheet_gains(s, z, ok & (np.abs(d) < half + 4 * sig))
                recto, verso = recto * gr, verso * gv
            if pair:                                            # the twin: the same ply, nothing painted
                dens2 += np.where(ok, amp * (recto + verso), 0)
            if ik is not None:                                  # the ink writer
                recto, hit = self._ink_apply(ik, ok, d, half, sig, s, z, hole, tr, recto, dens)
                inked |= hit
            dens += np.where(ok, amp * (recto + verso), 0)
            if self._glue > 0:                                  # the glue band of a join, in both volumes
                gl = self.glue_density(ok, d, s)
                dens += gl
                if pair:
                    dens2 += gl
            band = np.abs(d) <= half + HALFMAX * sig
            near = ok & band & (np.abs(d) < best)
            best = np.where(near, np.abs(d), best)
            lab = np.where(near, kk, lab)
            near_any = np.minimum(near_any, np.abs(d))
        theta = phi + 2 * math.pi * np.clip(lab, 0, self.max_k)
        if pair:
            return dens, lab, theta, inked, near_any, dens2
        return dens, lab, theta, inked, near_any

    def density_block(self, z0, z1, y0, y1, x0, x1, pair=False):
        """Density, winding labels (id + 1, 0 none), distance to the nearest winding and the 3D ink truth (bool) on a
        box, no scan model. PAIR true adds a fifth value, the noink twin's density from the same geometry pass."""
        np = _np()
        shape = (z1 - z0, y1 - y0, x1 - x0)
        n = int(self.p2["supersample"])
        zz, yy, xx = np.meshgrid(np.arange(z0, z1, dtype=np.float64), np.arange(y0, y1, dtype=np.float64),
                                 np.arange(x0, x1, dtype=np.float64), indexing="ij")
        cen = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1)
        del zz, yy, xx
        N = len(cen)
        dens = np.zeros(N, np.float32)
        dens2 = np.zeros(N, np.float32) if pair else None
        labels = np.zeros(N, np.uint16)
        near = np.zeros(N, np.float32)
        inkv = np.zeros(N, bool)
        offs = (np.arange(n) + 0.5) / n - 0.5
        kw = {"pair": True} if pair else {}
        for a in range(0, N, POINTS_PER_PASS):           # bounded memory: about 1 GB per pass at most
            c = cen[a:a + POINTS_PER_PASS]
            r = self.voxels(c, **kw)
            d0, lab, th, ik, nr = r[:5]
            inkv[a:a + len(c)] = ik
            wid = self.winding_id(th, c[:, :2], self.cl, c[:, 2])
            labels[a:a + len(c)] = np.where(lab >= 0, wid + 1, 0)
            near[a:a + len(c)] = nr
            if n == 1:
                dens[a:a + len(c)] = d0
                if pair:
                    dens2[a:a + len(c)] = r[5]
            else:
                acc = np.zeros(len(c))
                acc2 = np.zeros(len(c)) if pair else None
                for oz in offs:
                    for oy in offs:
                        for ox in offs:
                            rs = self.voxels(c + np.array([ox, oy, oz]), width=1.0 / n, **kw)
                            acc += rs[0]
                            if pair:
                                acc2 += rs[5]
                dens[a:a + len(c)] = acc / n ** 3
                if pair:
                    dens2[a:a + len(c)] = acc2 / n ** 3
        dens, labels, near, inkv = dens.reshape(shape), labels.reshape(shape), near.reshape(shape), inkv.reshape(shape)
        if self._phys_vox:                               # sheet physics: gap debris and bubbles, hashed by position
            dens = self._physics_voxels(dens, labels, near, z0, z1, y0, y1, x0, x1)
        if not pair:
            return dens, labels, near, inkv
        dens2 = dens2.reshape(shape)
        if self._phys_vox:
            dens2 = self._physics_voxels(dens2, labels, near, z0, z1, y0, y1, x0, x1)
        return dens, labels, near, inkv, dens2

    def density_halo(self):
        """The halo the density needs: the reach of the filters that act on it (phase, blur and point spread, edge).
        The noise fields need more (halo()), but they are hashed by position and cheap, so scan_block renders the
        density on this smaller box and the noise on the full one; the box's CT is the same bit for bit. With a
        texture library, whose tiles read the density, the full halo."""
        p = self.p2
        if p["library"]:
            return self.halo()
        sz = math.hypot(float(p["blur"]), float(p["psf_z"]))
        sxy = math.hypot(float(p["blur"]), float(p["psf_xy"]))
        e = float(p["edge_sigma"]) if float(p["edge"]) > 0 else 0.0
        h = int(math.ceil(4 * (max(sz, sxy) + e))) + 2
        ph = self.phase()
        if ph is not None:
            h += ph["halo"]
        return min(h, self.halo())

    def scan_block(self, z0, z1, y0, y1, x0, x1, air=None, with_ink=False, twin=False):
        """The CT (uint8) and labels of the box, rendered with a halo so no filter sees the block edge. WITH_INK adds
        a fourth value, the 3D ink truth of the box (uint8, 1 inside the ink). TWIN true adds a last value, the CT of the
        noink twin (the same scroll with ink_off 1) from the same geometry pass, equal bit for bit to the twin's own
        scan_block: the twin costs its scan model only."""
        np = _np()
        if air is None:
            H = self.halo()
            air = self.block_is_air(z0 - H, z1 + H, y0 - H, y1 + H, x0 - H, x1 + H)
        h = self.density_halo()
        nh = self.halo() - h                            # the noise fields' extra reach (density_halo)
        Z0, Z1, Y0, Y1, X0, X1 = z0 - h, z1 + h, y0 - h, y1 + h, x0 - h, x1 + h
        shape = (Z1 - Z0, Y1 - Y0, X1 - X0)
        if air:
            dens = np.zeros(shape, np.float32)
            labels = np.zeros(shape, np.uint16)
            near = np.full(shape, np.inf, np.float32)
            inkv = np.zeros(shape, bool)
            dens2 = dens
        elif twin:
            dens, labels, near, inkv, dens2 = self.density_block(Z0, Z1, Y0, Y1, X0, X1, pair=True)
        else:
            dens, labels, near, inkv = self.density_block(Z0, Z1, Y0, Y1, X0, X1)
        core = (slice(h, h + z1 - z0), slice(h, h + y1 - y0), slice(h, h + x1 - x0))
        noise = {} if twin else None                    # the twin's noise fields are the scroll's: made once
        ct = self._scan_chain(dens, near, air, (Z0, Z1, Y0, Y1, X0, X1), noise, nh)
        extra = (self._scan_chain(dens2, near, air, (Z0, Z1, Y0, Y1, X0, X1), noise, nh)[core],) if twin else ()
        if with_ink:
            return (ct[core], labels[core], bool(air), inkv[core].astype(np.uint8)) + extra
        return (ct[core], labels[core], bool(air)) + extra

    def _scan_chain(self, dens, near, air, box, noise=None, nh=0):
        """The scan model on a density block with its halo: grey values (uint8) of the whole block. NOISE, a dict,
        keeps the additive noise terms of the box, so a second density on the same box (the twin) reuses them. NH:
        the noise fields are made on the box grown by NH voxels a side, then cut to it (their filters reach further
        than the density's; density_halo)."""
        np = _np()
        nd = _ndi()
        p = self.p2
        Z0, Z1, Y0, Y1, X0, X1 = box
        nb = (Z0 - nh, Z1 + nh, Y0 - nh, Y1 + nh, X0 - nh, X1 + nh)
        cut = (slice(nh, nh + Z1 - Z0), slice(nh, nh + Y1 - Y0), slice(nh, nh + X1 - X0))
        shape = dens.shape
        v = float(p["air"]) + (float(p["bright"]) - float(p["air"])) * np.clip(dens, 0, 1.6)
        if float(p["cupping"]) > 0 and not air:
            c = self._coarse_at(self._cup_field(), Z0, Z1, Y0, Y1, X0, X1)
            v = float(p["air"]) + (v - float(p["air"])) * (1 - float(p["cupping"]) * c).astype(np.float32)
        ph = self.phase()
        if ph is not None and not air:                  # an air block is constant, which the phase model keeps
            v = apply_phase(v, ph)
        sz = math.hypot(float(p["blur"]), float(p["psf_z"]))
        sxy = math.hypot(float(p["blur"]), float(p["psf_xy"]))
        if sz > 0 or sxy > 0:
            v = nd.gaussian_filter(v, (sz, sxy, sxy), mode="nearest")
        if float(p["edge"]) > 0:
            v = v + float(p["edge"]) * (v - nd.gaussian_filter(v, float(p["edge_sigma"]), mode="nearest"))
        if p["library"]:
            v = v + self._library_block(Z0, Y0, X0, shape, dens, near)
        b = self._bias_field()
        if float(p["bias"]) > 0:
            v = v * (1 + float(p["bias"]) * self._coarse_at(b, Z0, Z1, Y0, Y1, X0, X1)).astype(np.float32)
        slab_z, gain, rings = self._slabs()
        sidx = np.clip(np.arange(Z0, Z1) // slab_z, 0, len(gain) - 1) if slab_z > 0 else np.zeros(Z1 - Z0, np.int64)
        if float(p["slab_gain"]) > 0:
            v = v * gain[sidx][:, None, None]
        if float(p["rings"]) > 0:
            ay, ax = self._axis()
            yy, xx = np.mgrid[Y0:Y1, X0:X1]
            r = np.clip(np.rint(np.hypot(yy - ay, xx - ax)).astype(np.int64), 0, rings.shape[1] - 1)
            for k in np.unique(sidx):
                m = sidx == k
                v[m] = v[m] + (rings[k][r] * float(p["rings"]))[None].astype(np.float32)
        if float(p["noise"]) > 0:
            if noise is None or "white" not in noise:
                w = hashed_normal(p["seed"], *nb)
                c = float(p["noise_corr"])
                if c > 0:
                    w = nd.gaussian_filter(w, c, mode="nearest") / _smooth_noise_gain(max(c, 1e-6))
                term = (float(p["noise"]) * w)[cut]
                if noise is not None:
                    noise["white"] = term
            else:
                term = noise["white"]
            v = v + term
        for j, sd in enumerate(p["nps"]):
            if sd <= 0:
                continue
            if noise is None or j not in noise:
                w = hashed_normal(p["seed"], *nb, salt=HASH_SALT["nps"] + j)
                s0, s1 = NPS_SIGMAS[j], (NPS_SIGMAS[j + 1] if j + 1 < len(NPS_SIGMAS) else None)
                band = nd.gaussian_filter(w, s0, mode="nearest") if s0 > 0 else w
                if s1 is not None:
                    band = band - nd.gaussian_filter(w, s1, mode="nearest")
                term = (np.float32(sd / nps_band_gain(j)) * band)[cut]
                if noise is not None:
                    noise[j] = term
            else:
                term = noise[j]
            v = v + term
        return self.to_gray(v, box)


def make(params):
    """A FastScroll2 of PARAMS (an OVER dict or full parameters)."""
    return FastScroll2(s2.params(params))


# ---------------------------------------------------------------- bench

def _render(cls, p, size, y0, x0, edge, twin=False):
    """The crop SIZE at (0, y0, x0) of a CLS scroll, block by block as kit.simink3d renders it: CT, ink truth,
    labels, (twin CT) and the render seconds (set-up included, the crop search not)."""
    import time
    np = _np()
    t = time.perf_counter()
    sc = cls(dict(p))
    ct = np.zeros(size, np.uint8)
    ink = np.zeros(size, np.uint8)
    lab = np.zeros(size, np.uint16)
    tw = np.zeros(size, np.uint8) if twin else None
    for by in range(0, size[1], edge):
        for bx in range(0, size[2], edge):
            ey, ex = min(by + edge, size[1]), min(bx + edge, size[2])
            box = (0, size[0], y0 + by, y0 + ey, x0 + bx, x0 + ex)
            r = sc.scan_block(*box, with_ink=True, twin=True) if twin else sc.scan_block(*box, with_ink=True)
            ct[:, by:ey, bx:ex], lab[:, by:ey, bx:ex], ink[:, by:ey, bx:ex] = r[0], r[1], r[3]
            if twin:
                tw[:, by:ey, bx:ex] = r[4]
    return ct, ink, lab, tw, time.perf_counter() - t


def bench(crop="t01", edge=256, repeat=1, twin=True, progress=None):
    """Time kit.scrollsim2.Scroll2 against FastScroll2 on one kit.simink3d test crop (its published settings and
    box), check both against the published manifest's hashes, and (TWIN) time the noink twin both ways: a second
    Scroll2 scroll with ink_off 1 against FastScroll2's twin pass. Best of REPEAT runs each."""
    import os
    import platform
    from . import simink3d as B
    rows = {c["id"]: c for c in B.crops("test")}
    if crop not in rows:
        raise s2.SimError(f"unknown crop {crop}: one of {', '.join(rows)}")
    c = rows[crop]
    p = B.params(c)
    size = c["size"]
    y0, x0 = B.place(s2.Scroll2(dict(p)), size)
    man = (B.published_manifest() or {}).get("crops", {}).get(crop, {}).get("sha256")

    def run(name, fn):
        best = None
        for _ in range(max(1, int(repeat))):
            r = fn()
            best = r if best is None or r[-1] < best[-1] else best
            if progress:
                progress(f"{name}: {r[-1]:.1f} s")
        return best

    ref = run("scrollsim2", lambda: _render(s2.Scroll2, p, size, y0, x0, edge))
    fast = run("scrollfast", lambda: _render(FastScroll2, p, size, y0, x0, edge, twin=twin))
    np = _np()
    same = all(np.array_equal(a, b) for a, b in zip(ref[:3], fast[:3]))
    hashes = {"ct": B.sha256_array(fast[0]), "ink": B.sha256_array(fast[1]), "labels": B.sha256_array(fast[2])}
    out = {"crop": crop, "size": size, "edge": int(edge), "repeat": int(repeat),
           "machine": {"cpus": os.cpu_count(), "python": platform.python_version(), "numpy": np.__version__,
                       "machine": platform.machine()},
           "scrollsim2_s": round(ref[-1], 2), "bit_exact": bool(same),
           "manifest": None if man is None else all(man[k] == v for k, v in hashes.items())}
    if twin:
        nref = run("scrollsim2 noink twin", lambda: _render(s2.Scroll2, s2.noink(p), size, y0, x0, edge))
        out["twin_exact"] = bool(np.array_equal(nref[0], fast[3]))
        out["scrollsim2_pair_s"] = round(ref[-1] + nref[-1], 2)
        out["scrollfast_pair_s"] = round(fast[-1], 2)
        out["pair_speedup"] = round((ref[-1] + nref[-1]) / fast[-1], 2)
        fast1 = run("scrollfast, no twin", lambda: _render(FastScroll2, p, size, y0, x0, edge))
    else:
        fast1 = fast
    out["scrollfast_s"] = round(fast1[-1], 2)
    out["speedup"] = round(ref[-1] / fast1[-1], 2)
    return out


def main(argv=None):
    import argparse
    import json
    ap = argparse.ArgumentParser(prog="python -m kit.scrollfast", description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bench", help="time scrollsim2 against scrollfast on a kit.simink3d test crop")
    b.add_argument("--crop", default="t01")
    b.add_argument("--edge", type=int, default=256, help="block edge, voxels (kit.simink3d renders 256)")
    b.add_argument("--repeat", type=int, default=1)
    b.add_argument("--no-twin", action="store_true", help="skip the noink twin timing")
    b.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        r = bench(a.crop, a.edge, a.repeat, not a.no_twin, progress=None if a.json else print)
    except s2.SimError as e:
        print(f"scrollfast: {e}")
        return 2
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(f"crop {r['crop']} {r['size']}: scrollsim2 {r['scrollsim2_s']} s, scrollfast {r['scrollfast_s']} s, "
              f"{r['speedup']}x; bit exact {r['bit_exact']}, manifest {r['manifest']}")
        if "pair_speedup" in r:
            print(f"scroll and noink twin: {r['scrollsim2_pair_s']} s as two scrolls, {r['scrollfast_pair_s']} s "
                  f"from one pass, {r['pair_speedup']}x; twin exact {r['twin_exact']}")
    return 0 if r["bit_exact"] and r["manifest"] is not False and r.get("twin_exact", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
