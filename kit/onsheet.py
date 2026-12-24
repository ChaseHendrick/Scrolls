"""On-sheet share per winding of a spiral fit: `python -m kit.onsheet check SURFACE --volume PRED`.

Why it exists. A blank render cannot tell "no ink" from "off the papyrus". A winding of villa's fit_spiral export is
worth rendering and inking only when its vertices lie on the papyrus sheets a surface prediction marks; this check
measures that per winding, with a control that must be able to fail.

Rule (version 1). For each winding (villa's combined export: meta.json winding_column_ranges and
component_winding_ids), up to PER_WINDING valid vertices are drawn with a fixed seed, with grid normals from the
mesh. A vertex is seated when a voxel of the prediction (above 0) lies within TOL_L0 level-0 voxels of it (a cube,
read at --level, so TOL_L0 / 2**level voxels there, at least 1). The control moves the same vertices half a sheet
spacing along their normals both ways; one spacing is measured per run, on the prediction along the normals (the
median gap to the next sheet over every winding read). A winding PASSES when its seated share reaches
SEAT_MIN and both displaced shares stay at or under CONTROL_MAX; VOID when too few of its vertices fall inside the
volume (MIN_INSIDE) or no spacing can be measured; FAIL otherwise.

Sources. SEAT_MIN 0.70 is a bar reported in the community, not calibrated here. CONTROL_MAX 0.40 caps the displaced
controls and is not calibrated either. The prediction is a model's output too: a seated winding lies where the
prediction says papyrus is, which is not evidence of ink or of the right winding order.

Per-sector report. With a centre line (--center X,Y or --umbilicus FILE), each winding and the whole fit also get a
`by_sector` table: the same seated share, both displaced controls and the margin (seated minus the larger control,
kit.onsheetv2's margin) over the sampled vertices whose angle about the centre falls in each of --sectors equal
sectors, with the median |n . r| (the normal against the radial direction in the x-y plane: 1 where the sheet faces
the centre line, near 0 where it meets the rays at a slant), and a `by_slant` table over |n . r| bins. Misses that
gather where the sheet meets the rays at a slant are hidden by one share per winding. The tables are a report only:
no verdict reads them, and without a centre the record is as before.

Reads zarr v2 chunks over HTTPS (or a local copy with the same layout), such as a scroll's public surface prediction
in the Vesuvius Challenge open-data bucket; numpy and tifffile, numcodecs for blosc, zstd and lz4 chunks. No GPU.
"""

import argparse
import concurrent.futures as cf
import http.client
import json
import math
import os
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from kit import vc3d_io

VERSION = 1
PER_WINDING = 600
TOL_L0 = 2
SEAT_MIN = 0.70
CONTROL_MAX = 0.40
MIN_INSIDE = 0.5
SPACING_SAMPLE = 400
SPACING_REACH_L0 = 120
SEED = 0
RETRIES = 5            # a chunk GET is retried on a dropped or cut connection, a 429 or a 5xx, waiting 1, 2, 4, 8 s
MAX_CHUNK = 2 ** 30    # voxels in one chunk; a .zarray that asks for more is refused before anything is allocated
CODECS = ("blosc", "zstd", "gzip", "zlib", "lz4")   # the compressors read; some others in numcodecs can run code
SECTORS = 8                       # per-sector report: equal angular sectors about the centre line
MAX_SECTORS = 360                 # one degree each; more would hold too few sampled vertices to say anything
SLANT_BINS = (0.0, 0.25, 0.5, 0.75, 1.0001)   # per-slant report: |n . r| bins
RULE = {"version": VERSION, "per_winding": PER_WINDING, "tol_l0": TOL_L0, "seat_min": SEAT_MIN,
        "control_max": CONTROL_MAX, "min_inside": MIN_INSIDE, "seed": SEED}


class OnSheetError(ValueError):
    pass


def _np():
    import numpy
    return numpy


def _ctx():
    for f in (os.environ.get("SSL_CERT_FILE"), os.environ.get("REQUESTS_CA_BUNDLE")):
        if f and os.path.exists(f):
            return ssl.create_default_context(cafile=f)
    return ssl.create_default_context()


def _decompress(codec, raw, size):
    """raw decompressed by the zarr compressor `codec` into exactly `size` bytes; any other length is refused, and
    never more than `size` (plus one) is written, whatever the chunk claims to hold."""
    np = _np()
    if codec["id"] in ("gzip", "zlib"):
        d = zlib.decompressobj(31 if codec["id"] == "gzip" else 15)
        try:
            data = d.decompress(raw, size + 1)
        except zlib.error as e:
            raise OnSheetError(f"a {codec['id']} chunk does not decompress ({e})") from e
        if len(data) != size or not d.eof or d.unused_data:
            raise OnSheetError(f"a {codec['id']} chunk does not hold exactly {size} bytes")
        return data
    try:
        import numcodecs
    except ImportError:
        raise OnSheetError(f"{codec['id']} chunks need numcodecs (pip install numcodecs)") from None
    if codec["id"] == "blosc" and (len(raw) < 16 or int.from_bytes(raw[12:16], "little") > len(raw)):
        raise OnSheetError("a blosc chunk is cut short")      # its header names more bytes than there are to read
    dec, out = numcodecs.get_codec(codec), np.empty(size, np.uint8)
    for mark in (165, 90):               # a short chunk leaves the last byte as marked, and that both times
        out[-1] = mark
        try:
            dec.decode(raw, out=out)     # numcodecs refuses data that does not fit the buffer
        except Exception as e:
            raise OnSheetError(f"a {codec['id']} chunk does not decompress into {size} bytes ({e})") from e
        if out[-1] != mark:
            return out
    raise OnSheetError(f"a {codec['id']} chunk holds under {size} bytes")


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to another https:// address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise OnSheetError(f"the server redirects to an address that is not https: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Volume:
    """One level of a zarr v2 uint8 array (dimension separator '/'), read chunk by chunk from an https:// URL or a
    folder; a missing chunk (over https, a 403 or 404) reads as 0. Decoded chunks are kept in a small cache."""

    def __init__(self, base, level, cache=96, workers=8):
        self.base, self.level, self.workers = str(base).rstrip("/"), int(level), workers
        if self.base.startswith("http://"):
            raise OnSheetError("plain http:// is not read; give an https:// URL or a folder")
        if cache < 1 or workers < 1:
            raise OnSheetError("cache and workers take 1 or more")
        self.remote = self.base.startswith("https://")
        self.limit = 2 ** 20                        # bytes read for .zarray; set from the chunk size below
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx()),
                                                  _HttpsOnly()) if self.remote else None
        raw = self._get(".zarray")
        if raw is None:
            raise OnSheetError(f"no {self.base}/{self.level}/.zarray")
        self.meta = json.loads(raw)
        if not isinstance(self.meta, dict) or self.meta.get("zarr_format", 2) != 2 or \
                self.meta.get("dimension_separator", ".") != "/" or self.meta.get("dtype") not in ("|u1", "<u1"):
            raise OnSheetError("only uint8 zarr v2 arrays with '/' chunk keys are read")
        if self.meta.get("order", "C") != "C" or self.meta.get("filters") or \
                self.meta.get("fill_value") not in (0, None):
            raise OnSheetError("only zarr arrays in C order, with no filters and fill value 0, are read")
        codec = self.meta.get("compressor")
        if codec is not None and (not isinstance(codec, dict) or codec.get("id") not in CODECS):
            raise OnSheetError(f"only chunks with no compressor or one of {', '.join(CODECS)} are read")
        self.shape, self.chunks = tuple(self.meta.get("shape") or ()), tuple(self.meta.get("chunks") or ())
        if len(self.shape) != 3 or len(self.chunks) != 3 or \
                not all(type(v) is int and v > 0 for v in self.shape + self.chunks):
            raise OnSheetError("the prediction must be a 3-D array with positive shape and chunks")
        if math.prod(self.chunks) > MAX_CHUNK:
            raise OnSheetError(f"chunks {self.chunks} hold over {MAX_CHUNK} voxels")
        self.limit = 2 * math.prod(self.chunks) + 2 ** 20
        self.cache, self.size, self.reads = {}, cache, 0

    def _get(self, key):
        if self.remote:
            for attempt in range(RETRIES):
                try:
                    with self.opener.open(f"{self.base}/{self.level}/{key}", timeout=120) as r:
                        raw = r.read(self.limit + 1)
                    if len(raw) > self.limit:
                        raise OnSheetError(f"{key}: the server sent over {self.limit} bytes")
                    return raw
                except urllib.error.HTTPError as e:
                    if e.code in (403, 404):
                        return None
                    if attempt == RETRIES - 1 or (e.code < 500 and e.code != 429):
                        raise
                except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError):
                    if attempt == RETRIES - 1:
                        raise
                time.sleep(2 ** attempt)
        p = Path(self.base) / str(self.level) / key
        return p.read_bytes() if p.is_file() else None

    def _decode(self, raw):
        np = _np()
        if raw is None:
            return np.zeros(self.chunks, np.uint8)
        if self.meta.get("compressor") is not None:
            raw = _decompress(self.meta["compressor"], raw, math.prod(self.chunks))
        return np.frombuffer(raw, np.uint8).reshape(self.chunks)

    def fetch(self, idxs):
        """Decode every chunk in idxs not yet cached (in parallel), then trim the cache."""
        need = [i for i in dict.fromkeys(idxs) if i not in self.cache]
        if need:
            with cf.ThreadPoolExecutor(self.workers) as ex:
                for i, raw in zip(need, ex.map(lambda i: self._get("/".join(map(str, i))), need)):
                    self.cache[i] = self._decode(raw)
                    self.reads += 1
        keep = set(idxs)
        for k in [k for k in self.cache if k not in keep][:max(0, len(self.cache) - max(self.size, len(keep)))]:
            del self.cache[k]

    def values(self, zyx):
        """uint8 values at integer level voxels zyx (N, 3); outside the array reads 0, with an inside mask."""
        np = _np()
        zyx = np.asarray(zyx, dtype=np.int64)
        shape = np.array(self.shape)
        inside = np.all((zyx >= 0) & (zyx < shape), axis=1)
        out = np.zeros(len(zyx), np.uint8)
        if not inside.any():
            return out, inside
        p = zyx[inside]
        cs = np.array(self.chunks)
        cidx = p // cs
        keys = [tuple(int(v) for v in k) for k in np.unique(cidx, axis=0)]
        vals = np.zeros(len(p), np.uint8)
        for start in range(0, len(keys), self.size):
            part = keys[start:start + self.size]
            self.fetch(part)
            for k in part:
                m = np.all(cidx == np.array(k), axis=1)
                loc = p[m] - np.array(k) * cs
                vals[m] = self.cache[k][loc[:, 0], loc[:, 1], loc[:, 2]]
        out[inside] = vals
        return out, inside


# ---------------------------------------------------------------- centre line (for the per-sector report)

class Center:
    """The scroll's centre line as x(z), y(z): a fixed point, or points (N, 3) in x, y, z interpolated in z."""

    def __init__(self, xy=None, points=None):
        np = _np()
        if points is not None:
            p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
            if len(p) < 1 or not np.isfinite(p).all():
                raise OnSheetError("a centre line needs at least one point, and finite ones")
            o = np.argsort(p[:, 2])
            self.pts = p[o]
            self.xy = None
        elif xy is not None:
            self.xy = (float(xy[0]), float(xy[1]))
            self.pts = None
            if not all(map(math.isfinite, self.xy)):
                raise OnSheetError("a centre point must be finite")
        else:
            raise OnSheetError("give a centre point or centre-line points")

    def at(self, z):
        np = _np()
        z = np.asarray(z, dtype=np.float64)
        if self.pts is None:
            return np.full(z.shape, self.xy[0]), np.full(z.shape, self.xy[1])
        return (np.interp(z, self.pts[:, 2], self.pts[:, 0]), np.interp(z, self.pts[:, 2], self.pts[:, 1]))

    @classmethod
    def from_file(cls, path, order="xyz", scale=1.0):
        np = _np()
        a = np.loadtxt(path, delimiter="," if "," in Path(path).read_text()[:200] else None)
        a = np.atleast_2d(a).astype(np.float64)
        if a.shape[1] != 3:
            raise OnSheetError(f"{path}: a centre-line file has three numbers a line (x y z), not {a.shape[1]}")
        if order == "zyx":
            a = a[:, ::-1]
        return cls(points=a * float(scale))


def angles(xyz, center):
    np = _np()
    cx, cy = center.at(xyz[..., 2])
    return np.arctan2(xyz[..., 1] - cy, xyz[..., 0] - cx)


def radial_dot(xyz, normals, ok, center):
    """normal . radial unit (in the x-y plane) per node; NaN where no normal or on the centre line."""
    np = _np()
    cx, cy = center.at(xyz[..., 2])
    rx, ry = xyz[..., 0] - cx, xyz[..., 1] - cy
    rn = np.hypot(rx, ry)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = (normals[..., 0] * rx + normals[..., 1] * ry) / rn
    return np.where(ok & (rn > 0), d, np.nan)


def offsets(tol):
    np = _np()
    r = np.arange(-tol, tol + 1)
    return np.stack(np.meshgrid(r, r, r, indexing="ij"), -1).reshape(-1, 3)


def seated(vol, pts_xyz, tol_l0=TOL_L0):
    """(seated bool, inside bool) for level-0 points (N, 3) as x, y, z: any prediction voxel above 0 within the
    tolerance cube at the volume's level."""
    np = _np()
    s = 2 ** vol.level
    tol = max(1, int(round(tol_l0 / s)))
    zyx = np.rint(np.asarray(pts_xyz, dtype=np.float64)[:, ::-1] / s).astype(np.int64)
    _, inside = vol.values(zyx)
    offs = offsets(tol)                         # every offset in one read, so each chunk is fetched once a call
    v, _ = vol.values((zyx[None, :, :] + offs[:, None, :]).reshape(-1, 3))
    hit = (v.reshape(len(offs), len(zyx)) > 0).any(axis=0)
    return hit, inside


def sheet_spacing(vol, pts_xyz, normals, reach_l0=SPACING_REACH_L0, sample=SPACING_SAMPLE, seed=SEED):
    """Median level-0 distance along the normals between the sheet nearest a vertex and the next one either side
    (sampled every level voxel); None when no vertex sees two sheets."""
    np = _np()
    if not len(pts_xyz):
        return None
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(pts_xyz), size=min(sample, len(pts_xyz)), replace=False)
    s = 2 ** vol.level
    t = np.arange(-reach_l0, reach_l0 + s / 2, float(s))
    lines = pts_xyz[pick][:, None, :] + t[None, :, None] * normals[pick][:, None, :]
    zyx = np.rint(lines.reshape(-1, 3)[:, ::-1] / s).astype(np.int64)
    v, inside = vol.values(zyx)
    on = (v > 0).reshape(len(pick), len(t))       # samples outside the volume read as no sheet
    gaps = []
    for row in on:
        idx = np.flatnonzero(row)
        if len(idx) < 2:
            continue
        runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
        centers = np.array([t[r].mean() for r in runs])
        if len(centers) < 2:
            continue
        k = int(np.argmin(np.abs(centers)))
        near = [abs(centers[k] - centers[j]) for j in (k - 1, k + 1) if 0 <= j < len(centers)]
        gaps.append(min(near))
    return round(float(np.median(gaps)), 3) if gaps else None


def read_tifxyz(folder):
    import tifffile
    np = _np()
    folder = Path(folder)
    for p in vc3d_io.tifxyz_files(folder):
        if not p.is_file():                         # a pipe would be waited on for ever
            raise OnSheetError(f"{p}: missing, or not a regular file")
    x, y, z = (tifffile.imread(str(folder / f"{c}.tif")).astype(np.float64) for c in "xyz")
    if x.ndim != 2 or not x.shape == y.shape == z.shape:
        raise OnSheetError(f"{folder}: x, y and z tifs must be 2-D grids of one size")
    meta = json.loads((folder / "meta.json").read_text())
    return x, y, z, meta


def windings_of(meta):
    ranges, ids = meta.get("winding_column_ranges"), meta.get("component_winding_ids")
    try:                       # villa's flatten_spiral_checkpoint.py may write both as JSON text
        ranges = json.loads(ranges) if isinstance(ranges, str) else ranges
        ids = json.loads(ids) if isinstance(ids, str) else ids
    except ValueError:
        raise OnSheetError("meta.json's winding_column_ranges or component_winding_ids is text but not JSON")
    if not ranges or not ids or len(ranges) != len(ids):
        raise OnSheetError("meta.json has no winding_column_ranges and component_winding_ids of one length")
    out = [(int(w), (int(a), int(b))) for w, (a, b) in zip(ids, ranges)]
    if len({w for w, _ in out}) != len(out):
        raise OnSheetError("meta.json's component_winding_ids names a winding twice")
    return out


def grid_normals(x, y, z):
    """Unit normals of one winding's tifxyz grid (rows, cols) from central differences; invalid at the grid edge
    and where a neighbor is invalid."""
    np = _np()
    P = np.stack([x, y, z], -1)
    valid = (x > -0.5) & (y > -0.5) & (z > -0.5) & np.isfinite(P).all(-1)
    dr = np.zeros_like(P)
    dc = np.zeros_like(P)
    dr[1:-1] = P[2:] - P[:-2]
    dc[:, 1:-1] = P[:, 2:] - P[:, :-2]
    n = np.cross(dc, dr)
    norm = np.linalg.norm(n, axis=-1)
    ok = np.zeros_like(valid)
    ok[1:-1, 1:-1] = (valid[1:-1, 1:-1] & valid[2:, 1:-1] & valid[:-2, 1:-1] & valid[1:-1, 2:] & valid[1:-1, :-2]
                      & (norm[1:-1, 1:-1] > 1e-9))
    out = np.zeros_like(P)
    out[ok] = n[ok] / norm[ok][:, None]
    return out, ok


def verdict(rec, seat_min=SEAT_MIN, control_max=CONTROL_MAX, min_inside=MIN_INSIDE):
    if rec["inside_share"] is None or rec["inside_share"] < min_inside:
        return "VOID", f"under {min_inside:.0%} of the sampled vertices are inside the volume"
    if rec["spacing_l0"] is None:
        return "VOID", "no sheet spacing could be measured along the normals"
    if rec["seated"] >= seat_min and max(rec["displaced_plus"], rec["displaced_minus"]) <= control_max:
        return "PASS", f"seated {rec['seated']:.2f} >= {seat_min}, controls <= {control_max}"
    return "FAIL", (f"seated {rec['seated']:.2f} (bar {seat_min}), controls {rec['displaced_plus']:.2f} and "
                    f"{rec['displaced_minus']:.2f} (max {control_max})")


def _shares(hit, inside, hp, inp, hm, inm, sel):
    """seated, displaced_plus, displaced_minus and margin over the vertices `sel` (check's own rule: a displaced
    share is over vertices inside at both places, 1.0 when there are none)."""
    np = _np()
    i = sel & inside
    row = {"vertices": int(sel.sum()), "inside": int(i.sum()), "seated": None, "displaced_plus": None,
           "displaced_minus": None, "margin": None}
    if not i.any():
        return row
    row["seated"] = round(float(hit[i].mean()), 4)
    if hp is not None:
        for name, h2, in2 in (("displaced_plus", hp, inp), ("displaced_minus", hm, inm)):
            both = i & in2
            row[name] = round(float(h2[both].mean()), 4) if both.any() else 1.0
        row["margin"] = round(row["seated"] - max(row["displaced_plus"], row["displaced_minus"]), 4)
    return row


def breakdown(theta, slant, hit, inside, hp, inp, hm, inm, sectors=SECTORS):
    """The per-sector and per-slant tables of one set of sampled vertices: theta (radians about the centre line),
    slant (|n . r|), the seated hits, inside masks and the two displaced controls (None when no spacing)."""
    np = _np()
    np_theta = np.mod(np.asarray(theta, dtype=np.float64), 2 * np.pi)
    k = np.minimum((np_theta / (2 * np.pi) * sectors).astype(np.int64), sectors - 1)
    slant = np.asarray(slant, dtype=np.float64)
    by_sector = []
    for j in range(sectors):
        sel = k == j
        row = {"sector": j, "deg": [round(360.0 * j / sectors, 2), round(360.0 * (j + 1) / sectors, 2)]}
        row.update(_shares(hit, inside, hp, inp, hm, inm, sel))
        ok = sel & np.isfinite(slant)
        row["slant_median"] = round(float(np.median(slant[ok])), 4) if ok.any() else None
        by_sector.append(row)
    by_slant = []
    for a, b in zip(SLANT_BINS[:-1], SLANT_BINS[1:]):
        sel = np.isfinite(slant) & (slant >= a) & (slant < b)
        row = {"slant": [a, min(b, 1.0)]}
        row.update(_shares(hit, inside, hp, inp, hm, inm, sel))
        by_slant.append(row)
    worst = [r for r in by_sector if r["margin"] is not None and r["inside"] > 0]
    worst = min(worst, key=lambda r: r["margin"]) if worst else None
    return {"sectors": sectors, "by_sector": by_sector, "by_slant": by_slant,
            "worst_sector": None if worst is None else {"sector": worst["sector"], "margin": worst["margin"],
                                                        "seated": worst["seated"], "inside": worst["inside"]}}


def check(surface, volume, level=1, per_winding=PER_WINDING, only=None, seed=SEED, say=None, cache=96, workers=8,
          center=None, sectors=SECTORS):
    """The rule above over every winding of SURFACE (a tifxyz folder); returns the record. cache (decoded chunks
    kept) and workers (parallel reads) change the speed and the memory used, no result: neighbor windings share chunks, so a cache
    that holds one winding's chunks reads each about once.
    center (a Center) adds the per-sector and per-slant report (`breakdown`) to every winding and to
    the record (`by_sector_all`); it changes no share and no verdict."""
    np = _np()
    if not 1 <= int(sectors) <= MAX_SECTORS:
        raise OnSheetError(f"sectors takes 1 to {MAX_SECTORS}")
    if per_winding < 1:
        raise OnSheetError("per_winding takes 1 or more")
    x, y, z, meta = read_tifxyz(surface)
    wins = windings_of(meta)
    for w, (c0, c1) in wins:
        if not 0 <= c0 <= c1 <= x.shape[1]:
            raise OnSheetError(f"winding {w}'s columns {c0} to {c1} are not in a grid of {x.shape[1]} columns")
    unknown = sorted(set(only or ()) - {w for w, _ in wins})
    if unknown:
        raise OnSheetError(f"no winding {', '.join(map(str, unknown))} in meta.json")
    normals, ok = np.zeros(x.shape + (3,)), np.zeros(x.shape, bool)
    for _, (c0, c1) in wins:                    # per winding: neighbor columns of two windings are not a surface
        normals[:, c0:c1], ok[:, c0:c1] = grid_normals(x[:, c0:c1], y[:, c0:c1], z[:, c0:c1])
    vol = volume if isinstance(volume, Volume) else Volume(volume, level, cache=cache, workers=workers)
    rng = np.random.default_rng(seed)
    picks = {}
    for w, (c0, c1) in wins:
        if only and w not in only:
            continue
        rr, cc = np.nonzero(ok[:, c0:c1])
        if not len(rr):
            picks[w] = None
            continue
        k = rng.choice(len(rr), size=min(per_winding, len(rr)), replace=False)
        r, c = rr[k], cc[k] + c0
        picks[w] = (np.stack([x[r, c], y[r, c], z[r, c]], -1), normals[r, c])
    allp = [p for p in picks.values() if p is not None]
    if not allp:
        raise OnSheetError("no valid vertex with a normal in any winding")
    spacing = sheet_spacing(vol, np.concatenate([p[0] for p in allp]), np.concatenate([p[1] for p in allp]))
    rows, pooled = [], []
    for w, p in picks.items():
        rec = {"winding": w, "vertices": 0 if p is None else int(len(p[0])), "inside_share": None, "seated": None,
               "displaced_plus": None, "displaced_minus": None, "spacing_l0": spacing}
        if p is not None:
            pts, nrm = p
            hit, inside = seated(vol, pts)
            ctl = {}
            rec["inside_share"] = round(float(inside.mean()), 4)
            if inside.any():
                rec["seated"] = round(float(hit[inside].mean()), 4)
                if spacing is not None:
                    for sign, name in ((1, "displaced_plus"), (-1, "displaced_minus")):
                        h2, in2 = seated(vol, pts + sign * spacing / 2.0 * nrm)
                        ctl[name] = (h2, in2)
                        both = inside & in2
                        rec[name] = round(float(h2[both].mean()), 4) if both.any() else 1.0
            if center is not None:
                theta = angles(pts, center)
                slant = np.abs(radial_dot(pts, nrm, np.ones(len(pts), bool), center))
                hp, inp = ctl.get("displaced_plus", (None, None))
                hm, inm = ctl.get("displaced_minus", (None, None))
                rec["sectors"] = breakdown(theta, slant, hit, inside, hp, inp, hm, inm, int(sectors))
                pooled.append((theta, slant, hit, inside, hp, inp, hm, inm))
        if p is None:
            rec["verdict"], rec["why"] = "VOID", "no valid vertex with a normal"
        elif rec["seated"] is None:
            rec["verdict"], rec["why"] = "VOID", "no sampled vertex is inside the volume"
        else:
            rec["verdict"], rec["why"] = verdict(rec)
        rows.append(rec)
        if say:
            say(f"winding {w}: {rec['verdict']} seated {rec['seated']} controls {rec['displaced_plus']} "
                f"{rec['displaced_minus']}")
    passing = [r["winding"] for r in rows if r["verdict"] == "PASS"]
    out = {"surface": str(surface), "volume": vol.base, "level": vol.level,
           "rule": dict(RULE, per_winding=int(per_winding), seed=seed),
           "spacing_l0": spacing, "chunks_read": vol.reads, "windings": rows, "passing": passing,
           "counts": {v: sum(r["verdict"] == v for r in rows) for v in ("PASS", "FAIL", "VOID")},
           "note": "Model output: the share of a fitted surface on the prediction's sheets; not a reading and not "
                   "evidence of ink."}
    if center is not None and pooled:
        cat = [np.concatenate([q[i] for q in pooled]) for i in range(4)]
        ctl = []
        for i in (4, 6):
            if all(q[i] is not None for q in pooled):
                ctl += [np.concatenate([q[i] for q in pooled]), np.concatenate([q[i + 1] for q in pooled])]
            else:
                ctl += [None, None]
        out["by_sector_all"] = breakdown(*cat, *ctl, int(sectors))
        out["by_sector_all"]["note"] = "every winding's sampled vertices pooled; a report, no verdict reads it"
    return out


def _build_parser():
    ap = argparse.ArgumentParser(prog="python -m kit.onsheet", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="the on-sheet share of every winding of a tifxyz")
    c.add_argument("surface", help="a tifxyz folder (x.tif, y.tif, z.tif, meta.json with winding columns)")
    c.add_argument("--volume", required=True, help="the surface prediction zarr (URL or folder) without the level")
    c.add_argument("--level", type=int, default=1, help="the level read (default 1)")
    c.add_argument("--per-winding", type=int, default=PER_WINDING,
                   help=f"vertices sampled per winding (default {PER_WINDING})")
    c.add_argument("--windings", help="comma-separated winding ids (default all)")
    c.add_argument("--out", help="write the record here as JSON")
    c.add_argument("--json", action="store_true", help="print the record as JSON")
    c.add_argument("--cache", type=int, default=96,
                   help="decoded chunks kept (speed and memory; one decoded chunk each)")
    c.add_argument("--workers", type=int, default=8, help="parallel chunk reads (speed only)")
    c.add_argument("--center", help="X,Y of a straight centre line (level-0 voxels): adds the per-sector report")
    c.add_argument("--umbilicus", help="centre-line points file (x y z per line): adds the "
                                       "per-sector report")
    c.add_argument("--umbilicus-order", choices=("xyz", "zyx"), default="xyz",
                   help="column order of the centre-line file (default xyz)")
    c.add_argument("--umbilicus-scale", type=float, default=1.0,
                   help="scale applied to the centre-line points (default 1.0)")
    c.add_argument("--sectors", type=int, default=SECTORS,
                   help=f"angular sectors of the report, 1 to {MAX_SECTORS} (default {SECTORS})")
    return ap


def center_of(a):
    """The Center named by --center or --umbilicus, or None."""
    if getattr(a, "center", None) and getattr(a, "umbilicus", None):
        raise OnSheetError("give --center or --umbilicus, not both")
    if getattr(a, "center", None):
        try:
            x, y = (float(v) for v in a.center.split(","))
        except ValueError:
            raise OnSheetError("--center takes X,Y")
        return Center(xy=(x, y))
    if getattr(a, "umbilicus", None):
        return Center.from_file(a.umbilicus, order=a.umbilicus_order, scale=a.umbilicus_scale)
    return None


def windings_arg(text):
    """The winding ids of --windings, or None for all."""
    if text is None:
        return None
    try:
        return {int(w) for w in text.split(",")}
    except ValueError:
        raise OnSheetError("--windings takes whole numbers with commas between") from None


def check_out(out, files, folder=None):
    """Refuse an --out that cannot be written, or that is an input file (of `files`, or anywhere in the prediction
    `folder`), before the measurement is paid for, not after."""
    if out and (not Path(out).absolute().parent.is_dir() or Path(out).is_dir()):
        raise OnSheetError(f"--out {out}: not a file in an existing folder")
    clash = vc3d_io.output_clash([out], files, folder)
    if clash:
        raise OnSheetError(f"--out {clash}")


def write_record(rec, out):
    """Write the record to a new file of its own in the target's folder, then move it into place: no file or link
    already there is written through, and a link at `out` is replaced, not followed."""
    text = json.dumps(rec, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".onsheet-", suffix=".part", dir=Path(out).absolute().parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(tmp, 0o666 & ~mask)            # mkstemp makes it private; give it a plain new file's mode
        os.replace(tmp, out)
    except BaseException:
        os.unlink(tmp)
        raise


def main(argv=None):
    a = _build_parser().parse_args(argv)
    try:
        check_out(a.out, vc3d_io.tifxyz_files(a.surface) + ([a.umbilicus] if a.umbilicus else []), a.volume)
        only = windings_arg(a.windings)
        if a.cache < 1 or a.workers < 1:
            raise OnSheetError("--cache and --workers take 1 or more")
        rec = check(a.surface, a.volume, a.level, a.per_winding, only,
                    say=None if a.json else (lambda m: print(m, flush=True)), cache=a.cache, workers=a.workers,
                    center=center_of(a), sectors=a.sectors)
        if a.out:
            write_record(rec, a.out)
    except Exception as e:  # noqa: BLE001 - a traceback would exit 1, which here means "no winding passed"
        print(f"refused: {e if isinstance(e, OnSheetError) else f'{type(e).__name__}: {e}'}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rec, indent=1))
    else:
        print(f"{rec['counts']['PASS']} PASS, {rec['counts']['FAIL']} FAIL, {rec['counts']['VOID']} VOID of "
              f"{len(rec['windings'])} windings; spacing {rec['spacing_l0']} level-0 voxels")
        if "by_sector_all" in rec:
            for r in rec["by_sector_all"]["by_sector"]:
                print(f"sector {r['sector']} ({r['deg'][0]:g} to {r['deg'][1]:g} deg): seated {r['seated']} "
                      f"margin {r['margin']} |n.r| {r['slant_median']} ({r['inside']} vertices inside)")
    return 0 if rec["passing"] else 1


if __name__ == "__main__":
    sys.exit(main())
