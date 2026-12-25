"""Our own stroke alphabet: 24 plain capitals (C-shaped sigma) drawn at any height and pen width."""
import numpy as np
from numba import njit
def arc(cx, cy, rx, ry, a, b, n=28): t = np.deg2rad(np.linspace(a, b, n)); return [(cx + rx * np.cos(u), cy + ry * np.sin(u)) for u in t]
L = dict(alpha=[[(0,1),(.5,0),(1,1)],[(.2,.64),(.8,.64)]], beta=[[(0,0),(0,1)],[(0,0),(.5,0)]+arc(.5,.24,.35,.24,-90,90)+[(0,.48)],[(.5,.48)]+arc(.55,.74,.4,.26,-90,90)+[(0,1)]],
 gamma=[[(0,1),(0,0),(.85,0)]], delta=[[(0,1),(.5,0),(1,1),(0,1)]], epsilon=[[(.85,0),(0,0),(0,1),(.85,1)],[(0,.48),(.75,.48)]], zeta=[[(0,0),(.95,0),(0,1),(1,1)]],
 eta=[[(0,0),(0,1)],[(.9,0),(.9,1)],[(0,.48),(.9,.48)]], theta=[arc(.5,.5,.5,.5,0,360,60),[(.25,.5),(.75,.5)]], iota=[[(.5,0),(.5,1)]], kappa=[[(0,0),(0,1)],[(.9,0),(0,.55)],[(.3,.38),(.95,1)]],
 mu=[[(0,1),(0,0),(.5,.65),(1,0),(1,1)]], nu=[[(0,1),(0,0),(.85,1),(.85,0)]], xi=[[(0,0),(.9,0)],[(.1,.48),(.8,.48)],[(0,1),(.9,1)]], omicron=[arc(.5,.5,.5,.5,0,360,60)], pi=[[(0,1),(0,0),(.9,0),(.9,1)]],
 rho=[[(0,1),(0,0),(.5,0)]+arc(.5,.27,.35,.27,-90,90)+[(0,.54)]], sigma=[arc(.55,.5,.55,.5,-50,-310,50)], tau=[[(0,0),(1,0)],[(.5,0),(.5,1)]], upsilon=[[(0,0),(.5,.48),(1,0)],[(.5,.48),(.5,1)]],
 phi=[arc(.5,.5,.5,.32,0,360,60),[(.5,0),(.5,1)]], chi=[[(0,0),(.95,1)],[(.95,0),(0,1)]], psi=[[(.5,0),(.5,1)],[(0,0),(0,.35)]+arc(.5,.35,.5,.3,180,0)+[(1,0)]],
 omega=[[(0,1),(.32,1)]+arc(.5,.45,.48,.45,120,420,50)+[(.68,1),(1,1)]])
L['lambda'] = [[(0,1),(.5,0),(1,1)]]
@njit(cache=True)
def dist(H, W, P):
    D = np.full((H, W), 1e9)
    for i in range(P.shape[0]):
        ax, az, bx, bz = P[i]; dx = bx - ax; dz = bz - az; q = dx * dx + dz * dz + 1e-12
        for z in range(H):
            for x in range(W):
                t = min(1.0, max(0.0, ((x - ax) * dx + (z - az) * dz) / q)); d = np.sqrt((x - ax - t * dx) ** 2 + (z - az - t * dz) ** 2)
                if d < D[z, x]: D[z, x] = d
    return D
def draw(name, h, width, H, W, dz=0, dx=0):
    """coverage 0..1 of the strokes; h = letter height from outer edge to outer edge, box aspect 0.8"""
    hh = h - width; ww = .8 * h - width; z0 = (H - h) / 2 + width / 2 + dz; x0 = (W - .8 * h) / 2 + width / 2 + dx; S = []
    for p in L[name]: S += [(x0 + a[0] * ww, z0 + a[1] * hh, x0 + b[0] * ww, z0 + b[1] * hh) for a, b in zip(p[:-1], p[1:])]
    return np.clip(width / 2 + .5 - dist(H, W, np.array(S, float)), 0, 1)
