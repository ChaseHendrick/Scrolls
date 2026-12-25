"""Made-up papyrus for the tests: flat sheets with fibers, cracks, noise and optional ink. No scan data.

Arrays are in z, y, x order and the sheets lie flat across y. Needs numpy, scipy and numba.
"""
import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter

@njit(cache=True)
def _xs(s):
    s ^= (s >> np.uint64(12)); s ^= (s << np.uint64(25)); s ^= (s >> np.uint64(27)); return s

@njit(cache=True)
def fill(out, tops, thick, tex, tex2, air, base, noise, seed):
    """air + sheets; tex = brightness added at the top face, tex2 = added deeper in (blends over 7 voxels). noise = triangular, in gray levels"""
    nz, ny, nx = out.shape; ns = tops.shape[0]; s = np.uint64(seed * 2654435761 + 88172645463325252)
    k = noise / 127.5
    for z in range(nz):
        for x in range(nx):
            for y in range(ny):
                v = air
                for i in range(ns):
                    d = y - tops[i, z, x]
                    if 0 <= d < thick:
                        w = max(0.0, 1.0 - d / 7.0); v = base + w * tex[i, z, x] + (1 - w) * tex2[i, z, x]; break
                s = _xs(s); r = s >> np.uint64(40)
                v += k * (float(r & np.uint64(255)) + float((r >> np.uint64(8)) & np.uint64(255)) - 255.0)
                out[z, y, x] = 0 if v < 0 else (255 if v > 255 else int(v))

@njit(cache=True)
def lines(img, ang, gap, wlo, whi, amp, sd, breaks, rnd):
    """parallel fibers at one angle: random spacing, width wlo..whi px, brightness amp +- sd, broken into lengths"""
    H, W = img.shape; c = np.cos(ang); s = np.sin(ang); R = 1.5 * max(H, W); q = -R
    j = 0; n = rnd.shape[0]
    while q < R:
        q += gap * (0.4 + 1.2 * rnd[j % n]); w = wlo + (whi - wlo) * rnd[(j + 1) % n]; a = amp + sd * (2 * rnd[(j + 2) % n] - 1)
        L = breaks * (0.5 + rnd[(j + 3) % n]); ph = L * rnd[(j + 4) % n]; j += 5
        for z in range(H):
            for x in range(W):
                u = -s * (x - W / 2) + c * (z - H / 2) - q
                if abs(u) > w: continue
                t = c * (x - W / 2) + s * (z - H / 2) + ph + 4 * R
                if (t % (L * 1.25)) > L: continue
                img[z, x] += a * max(0.0, min(1.0, w / 2 + 0.5 - abs(u)))

@njit(cache=True)
def walk(img, z, x, ang, n, turn, w, val, rim, rimval, rnd):
    """one crack: a random walk line of half width w set to val, with a rim of width rim raised by rimval"""
    H, W = img.shape; mark = np.zeros((H, W), np.int8); r = int(w + rim + 1)
    for i in range(n):
        ang += turn * (2 * rnd[i] - 1); z += np.sin(ang); x += np.cos(ang)
        for a in range(max(0, int(z) - r), min(H, int(z) + r + 1)):
            for b in range(max(0, int(x) - r), min(W, int(x) + r + 1)):
                d = np.sqrt((a - z) ** 2 + (b - x) ** 2)
                if d <= w: mark[a, b] = 2
                elif d <= w + rim and mark[a, b] == 0: mark[a, b] = 1
    for a in range(H):
        for b in range(W):
            if mark[a, b] == 2: img[a, b] = val
            elif mark[a, b] == 1: img[a, b] += rimval

def undul(rng, H, W, sd):
    a = gaussian_filter(rng.normal(size=(H // 8 + 3, W // 8 + 3)), 2.0); a = np.kron(a, np.ones((8, 8)))[:H, :W]
    a = gaussian_filter(a, 5); return a / (a.std() + 1e-9) * sd

def fiber_tex(rng, H, W, amp=35.0):
    a = np.zeros((H, W)); b = np.zeros((H, W)); t0 = np.deg2rad(rng.normal(0, 4)); t1 = np.deg2rad(90 + rng.normal(0, 4))
    # spacing, strength and length of the fibers differ from sheet to sheet
    lines(a, t0, np.exp(rng.uniform(np.log(10), np.log(60))), 1.5, 6.0, amp * rng.uniform(.3, 1.3), amp * .5, rng.uniform(8, 80), rng.random(997))
    lines(b, t1, np.exp(rng.uniform(np.log(10), np.log(60))), 1.5, 6.0, amp * rng.uniform(.3, 1.3), amp * .5, rng.uniform(8, 80), rng.random(997))
    return a + 0.4 * b, b + 0.2 * a

def crack_tex(rng, H, W, amp=35.0):
    amp = amp * rng.uniform(.3, 1.3)
    a = undul(rng, H, W, 6.0)
    for _ in range(rng.integers(1, 7)):
        walk(a, rng.uniform(0, H), rng.uniform(0, W), rng.uniform(0, 2 * np.pi), int(rng.integers(10, 160)), rng.uniform(.1, .5), rng.uniform(.8, 2.2), -60.0, rng.uniform(1, 3), amp, rng.random(200))
    return a, a

def slab(kind, rng, H=128, W=128, ny=72, noise=8.0, amp=35.0, sheets=2, extra=None):
    if kind == 'S':
        g = gaussian_filter(rng.normal(size=(H, ny, W)).astype(np.float32), rng.uniform(1.2, 2.5)); return np.clip(g / g.std() * 40 + 110, 0, 255).astype(np.uint8)
    y0 = [18, 48][:sheets] if sheets > 1 else [28]
    tops = np.array([np.rint(y + undul(rng, H, W, 1.2)) for y in y0]).astype(np.int32)
    tx = [dict(F=fiber_tex, C=crack_tex)[kind](rng, H, W, amp) if kind in 'FC' else (np.zeros((H, W)),) * 2 for _ in y0]
    a = np.array([t[0] for t in tx]); b = np.array([t[1] for t in tx])
    if extra is not None: a = a + extra; b = b + 0.0
    v = np.empty((H, ny, W), np.uint8); fill(v, tops, 14, a, b, 40.0, 130.0, noise, int(rng.integers(1, 2**31))); return v

def random_nodes(rng, N, big=False):
    """shapes that are only random points with random directions (0 to 7): returns a list of (z, x, direction) and the point counts.
    Turning points into the 72 counts of the checked engine is not included here."""
    n = np.rint(np.exp(rng.uniform(np.log(12), np.log(200), N))).astype(int) if big else rng.geometric(1 / 4.77, N)
    shapes = []
    for k in n:
        h, w = rng.integers(1, 97, 2) if big else rng.integers(1, 8 * k + 1, 2).clip(1, 96)
        z = rng.integers(0, h, k); x = rng.integers(0, w, k); d = rng.integers(0, 8, k); z -= z.min(); x -= x.min()
        shapes.append((z, x, d))
    return shapes, n

@njit(cache=True)
def add_ink(v, tops, i, ink, depth, seedless=0):
    """brightness added to the first `depth` voxels under the top face of sheet i"""
    nz, ny, nx = v.shape
    for z in range(nz):
        for x in range(nx):
            if ink[z, x] == 0: continue
            for d in range(depth):
                y = tops[z, x] + d
                if 0 <= y < ny: v[z, y, x] = max(0, min(255, int(v[z, y, x]) + int(round(ink[z, x]))))

def sheet_with_ink(rng, ink, H, W, ny=48, y0=20, fibers=True, amp=35.0, noise=8.0, depth=4, thick=14):
    """one flat sheet, fiber background or plain, ink = gray levels to add on its top face"""
    tops = np.rint(y0 + undul(rng, H, W, 1.2)).astype(np.int32)
    a, b = fiber_tex(rng, H, W, amp) if fibers else (np.zeros((H, W)),) * 2
    v = np.empty((H, ny, W), np.uint8); fill(v, tops[None], thick, a[None], b[None], 40.0, 130.0, noise, int(rng.integers(1, 2**31)))
    if ink is not None: add_ink(v, tops, 0, ink, depth)
    return v
