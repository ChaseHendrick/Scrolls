"""Read overlapping tiles of a surface volume while fetching each stored chunk once.

A surface volume (a zarr v2 array of layers x height x width) is stored in chunks of Z x C x C voxels. An ink model
reads tiles of T x T pixels at stride S. When S is smaller than T the tiles overlap, and a reader that fetches the
chunks of every tile on its own fetches most chunks (T / S)^2 times. `stream_tiles` walks the chunk rows from top to
bottom, keeps the last T / C of them in memory and cuts every tile from there, so each chunk is fetched once.

It works on volumes whose chunks hold every layer, are uint8, not compressed and in C order, as many surface volumes
of the Vesuvius Challenge open data are. In such a chunk the layers z0 to z1 are one run of bytes, so only the layers
asked for are read. A chunk that is not stored reads as zeros, as zarr defines it. Any other failure is an error: a
file of the wrong length or a server that keeps failing never reads as zeros.

  from kit.fasttiles import open_source, stream_tiles
  src = open_source("VOLUME.zarr/0")                        # a folder, or an http(s) address
  for batch in stream_tiles(src, range(0, 4), range(0, 8), layers=(1, 63)):
      batch.tiles      # uint8, (n, 62, 256, 256)
      batch.origins    # int, (n, 2): pixel y, x of each tile's top left corner

`stream_tiles_fast` gives the same tiles from an http(s) address with several processes and kept connections.
`naive_tiles` fetches every tile on its own; it is the reference the tests and `python3 -m kit.fasttiles check`
compare with. numpy; urllib3 for `stream_tiles_fast` only.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from .s3retry import false_404

TRIES = 8            # tries per chunk before the read stops with an error
_REMOTE = re.compile(r"^https?://", re.I)
_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)$")


class FastTilesError(ValueError):
    """A volume, window or answer this reader cannot use."""


@dataclass(frozen=True)
class Grid:
    """The part of a level's .zarray the reader needs."""
    layers: int
    height: int
    width: int
    chunk: int
    sep: str

    @property
    def rows(self):
        return -(-self.height // self.chunk)

    @property
    def cols(self):
        return -(-self.width // self.chunk)

    @property
    def chunk_bytes(self):
        return self.layers * self.chunk * self.chunk


@dataclass
class Stats:
    """Chunks asked for, how many of them are not stored, and bytes read."""
    chunks: int = 0
    missing: int = 0
    bytes: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, n: int) -> None:
        with self.lock:
            self.chunks += 1
            if n < 0:
                self.missing += 1
            else:
                self.bytes += n


@dataclass
class Batch:
    """tiles (n, layers, tile, tile) uint8 and origins (n, 2), the pixel y, x of each tile's top left corner."""
    tiles: np.ndarray
    origins: np.ndarray


def parse_grid(text, where="the volume") -> Grid:
    """The Grid of a .zarray file's text; FastTilesError when the volume is not one this reader can use."""
    try:
        meta = json.loads(text)
        shape, chunks = [int(v) for v in meta["shape"]], [int(v) for v in meta["chunks"]]
        fmt, dtype, order = meta["zarr_format"], meta["dtype"], meta["order"]
        comp, filters, fill = meta["compressor"], meta["filters"], meta["fill_value"]
        sep = meta.get("dimension_separator", ".")
    except (ValueError, KeyError, TypeError) as exc:
        raise FastTilesError(f"{where}: .zarray is not zarr v2 metadata ({exc!r})") from None
    why = None
    if fmt != 2 or len(shape) != 3 or len(chunks) != 3 or min(shape + chunks) < 1 or sep not in ("/", "."):
        why = "it is not a zarr v2 array of layers x height x width"
    elif dtype != "|u1" or comp is not None or filters or order != "C":
        why = f"dtype {dtype}, compressor {comp}, filters {filters}, order {order}; it must be |u1, not compressed, C"
    elif chunks[1] != chunks[2] or chunks[0] != shape[0]:
        why = f"chunks {chunks} of shape {shape}; a chunk must be square and hold every layer"
    elif fill not in (0, None):
        why = f"fill_value {fill}; a chunk that is not stored must read as 0"
    if why:
        raise FastTilesError(f"{where}: this volume cannot be read here: {why}")
    return Grid(shape[0], shape[1], shape[2], chunks[1], sep)


def _in_volume(a, grid, cy, cx):
    """a, the layers of chunk (cy, cx), with what lies past the volume's height and width set to 0. A chunk is stored
    whole, so the last row and column hold padding, which can be anything. A read-only array is copied if it changes."""
    h, w = (max(0, n - i * grid.chunk) for n, i in ((grid.height, cy), (grid.width, cx)))
    if h < grid.chunk or w < grid.chunk:
        a = a if a.flags.writeable else a.copy()
        a[:, h:], a[:, :, w:] = 0, 0
    return a


class LocalSource:
    """Chunks of a level folder on disk (the folder that holds .zarray)."""

    def __init__(self, root):
        self.root, self.stats = str(root), Stats()
        try:
            with open(os.path.join(self.root, ".zarray"), encoding="utf-8") as f:
                self.grid = parse_grid(f.read(), self.root)
        except (OSError, UnicodeDecodeError) as exc:
            raise FastTilesError(f"{self.root}: no readable .zarray here ({exc})") from None

    def get(self, cy, cx, z0, z1):
        """Layers z0 to z1 of chunk (cy, cx) as (z1 - z0, C, C) uint8, or None when it is not stored."""
        g = self.grid
        path = os.path.join(self.root, *f"0/{cy}/{cx}".split("/")) if g.sep == "/" else \
            os.path.join(self.root, f"0.{cy}.{cx}")
        a = g.chunk * g.chunk
        try:
            with open(path, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                f.seek(z0 * a)
                b = f.read((z1 - z0) * a)
        except FileNotFoundError:
            self.stats.add(-1)
            return None
        if size != g.chunk_bytes or len(b) != (z1 - z0) * a:
            raise FastTilesError(f"{path}: {size} bytes, a whole chunk has {g.chunk_bytes}: cut off or not this volume's")
        self.stats.add(len(b))
        return _in_volume(np.frombuffer(b, np.uint8).reshape(z1 - z0, g.chunk, g.chunk), g, cy, cx)


def _absent(status, body):
    """True when an answer says the chunk is not stored: a 404, unless S3 names another reason than NoSuchKey."""
    return status == 404 and not false_404(404, body)


def _whole(content_range, z0, z1, grid):
    """None when a Content-Range is the bytes asked for out of a whole chunk, else what is wrong with it."""
    a = grid.chunk * grid.chunk
    m = _RANGE.match((content_range or "").strip())
    want = (z0 * a, z1 * a - 1, grid.chunk_bytes)
    if m and tuple(int(v) for v in m.groups()) == want:
        return None
    return f"Content-Range {content_range!r}, not 'bytes {want[0]}-{want[1]}/{want[2]}'"


class HttpSource:
    """Chunks of a level at an http(s) address (the address that holds .zarray), one ranged GET each."""

    def __init__(self, base, timeout=60, tries=TRIES):
        self.base, self.timeout, self.tries, self.stats = str(base).rstrip("/"), timeout, max(1, int(tries)), Stats()
        body = self._fetch(self.base + "/.zarray", {}, lambda resp, b: None)
        if body is None:
            raise FastTilesError(f"{self.base}: the server has no .zarray here")
        self.grid = parse_grid(body, self.base)

    def _fetch(self, url, headers, problem):
        """The body of url, or None when the server says it does not exist; every other failure is tried again."""
        why = None
        for attempt in range(self.tries):
            if attempt:
                time.sleep(min(2.0, 0.1 * 2 ** attempt))
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=self.timeout) as r:
                    b = r.read()
                    why = problem(r, b)
                if why is None:
                    return b
            except urllib.error.HTTPError as exc:
                why = f"HTTP {exc.code}"
                try:
                    if _absent(exc.code, exc.read() or b""):
                        return None
                except (OSError, http.client.HTTPException):      # the body was cut off, so it says nothing
                    pass
            except (OSError, http.client.HTTPException, ValueError) as exc:
                why = exc
        raise FastTilesError(f"{url}: no usable answer in {self.tries} tries ({why})")

    def get(self, cy, cx, z0, z1):
        """Layers z0 to z1 of chunk (cy, cx) as (z1 - z0, C, C) uint8, or None when it is not stored."""
        g = self.grid
        a = g.chunk * g.chunk
        n = (z1 - z0) * a

        def problem(resp, body):
            return _whole(resp.headers.get("Content-Range"), z0, z1, g) or \
                (None if len(body) == n else f"{len(body)} of {n} bytes")

        b = self._fetch(f"{self.base}/0{g.sep}{cy}{g.sep}{cx}", {"Range": f"bytes={z0 * a}-{z1 * a - 1}"}, problem)
        self.stats.add(-1 if b is None else len(b))
        if b is None:
            return None
        return _in_volume(np.frombuffer(b, np.uint8).reshape(z1 - z0, g.chunk, g.chunk), g, cy, cx)


def open_source(base, **kw):
    """HttpSource for an http(s) address, LocalSource for a folder."""
    return HttpSource(base, **kw) if _REMOTE.match(str(base)) else LocalSource(base)


def _window(grid, rows, cols, layers, tile, stride):
    """(k, s, z0, z1) after checking that the window fits the grid: k chunks per tile side, s chunks per step."""
    c = grid.chunk
    if tile < c or stride < c or tile % c or stride % c or tile // c > max(grid.rows, grid.cols):
        raise FastTilesError(f"tile {tile} and stride {stride} must be multiples of the chunk edge {c}, and the tile "
                             "no larger than the volume")
    for name, r, n in (("rows", rows, grid.rows), ("cols", cols, grid.cols)):
        if r.step != 1 or not 0 <= r.start < r.stop <= n:
            raise FastTilesError(f"{name} {r.start} to {r.stop} step {r.step}: use a range inside 0 to {n}, step 1")
    z0, z1 = (0, grid.layers) if layers is None else (int(v) for v in layers)
    if not 0 <= z0 < z1 <= grid.layers:
        raise FastTilesError(f"layers {z0} to {z1}: the volume has 0 to {grid.layers}")
    return tile // c, stride // c, z0, z1


def reuse_factor(tile=256, stride=128, ny=None, nx=None, chunk=128):
    """Chunk reads of naive_tiles over those of stream_tiles: (tile / chunk)^2 tiles' worth against one read each.

    With ny x nx tiles, each side k chunks and s chunks apart, the naive reader asks for ny * nx * k^2 chunks and the
    streaming one for the ((ny - 1) * s + k) x ((nx - 1) * s + k) chunks they cover (k >= s). Without ny and nx, the
    limit for a large grid: (k / s)^2."""
    if tile % chunk or stride % chunk or stride > tile or min(tile, stride, chunk) < 1:
        raise FastTilesError("tile and stride must be multiples of the chunk edge, and stride at most tile")
    k, s = tile // chunk, stride // chunk
    if ny is None or nx is None:
        return (k / s) ** 2
    return (ny * nx * k * k) / (((ny - 1) * s + k) * ((nx - 1) * s + k))


def stream_tiles(src, rows, cols, layers=None, tile=256, stride=128, batch=64, workers=32, skip_empty=True, depth=4):
    """Yield a Batch at a time every tile whose top left chunk is in rows x cols, fetching each chunk once.

    rows, cols: ranges of chunk indexes, step 1; a tile's origin is (cy, cx) * C, and with stride S only every S / C-th
    chunk from the start of each range begins a tile. layers: (first, end), default all. A tile that reaches past the
    volume's edge is zero there. skip_empty leaves out tiles of which no chunk is stored. workers: chunks fetched at
    once; depth: chunk rows fetched ahead."""
    k, s, z0, z1 = _window(src.grid, rows, cols, layers, tile, stride)
    c, n_layers = src.grid.chunk, z1 - z0
    c0, ncols = cols.start, len(cols) + k - 1
    r0, r1 = rows.start, rows.stop + k - 1
    depth = max(1, int(depth))
    pool, rowpool = ThreadPoolExecutor(max(1, int(workers))), ThreadPoolExecutor(depth)

    def load_row(cy):
        futs = [pool.submit(src.get, cy, cx, z0, z1) for cx in range(c0, c0 + ncols)]
        band, have = np.zeros((n_layers, c, ncols * c), np.uint8), np.zeros(ncols, bool)
        for i, f in enumerate(futs):
            a = f.result()
            if a is not None:
                band[:, :, i * c:(i + 1) * c] = a
                have[i] = True
        return band, have

    window, buf_t, buf_o = [], [], []
    ahead = deque(rowpool.submit(load_row, r) for r in range(r0, min(r0 + depth, r1)))
    try:
        for cy in range(r0, r1):
            window = window[-(k - 1):] if k > 1 else []
            window.append(ahead.popleft().result())
            if cy + depth < r1:
                ahead.append(rowpool.submit(load_row, cy + depth))
            top = cy - k + 1
            if len(window) < k or (top - r0) % s:
                continue
            band, have = np.concatenate([w[0] for w in window], axis=1), np.any([w[1] for w in window], axis=0)
            for j in range(0, ncols - k + 1, s):
                if skip_empty and not have[j:j + k].any():
                    continue
                buf_t.append(band[:, :, j * c:j * c + tile])
                buf_o.append((top * c, (c0 + j) * c))
                if len(buf_t) == batch:
                    yield Batch(np.stack(buf_t), np.array(buf_o))
                    buf_t, buf_o = [], []
        if buf_t:
            yield Batch(np.stack(buf_t), np.array(buf_o))
    finally:
        rowpool.shutdown(wait=False, cancel_futures=True)
        pool.shutdown(wait=False, cancel_futures=True)


def naive_tiles(src, rows, cols, layers=None, tile=256, stride=128, batch=64, workers=1, skip_empty=True):
    """The reference: the same tiles in the same order, each fetching its own (T / C)^2 chunks, workers tiles at once."""
    k, s, z0, z1 = _window(src.grid, rows, cols, layers, tile, stride)
    c, workers = src.grid.chunk, max(1, int(workers))

    def one(at):
        t, found = np.zeros((z1 - z0, tile, tile), np.uint8), False
        for dy in range(k):
            for dx in range(k):
                a = src.get(at[0] + dy, at[1] + dx, z0, z1)
                if a is not None:
                    t[:, dy * c:(dy + 1) * c, dx * c:(dx + 1) * c] = a
                    found = True
        return t, found, (at[0] * c, at[1] * c)

    todo = ((cy, cx) for cy in range(rows.start, rows.stop, s) for cx in range(cols.start, cols.stop, s))
    buf_t, buf_o, ahead = [], [], deque()
    pool = ThreadPoolExecutor(workers)
    try:
        while True:
            while len(ahead) < workers and (at := next(todo, None)) is not None:
                ahead.append(pool.submit(one, at))
            if not ahead:
                break
            t, found, org = ahead.popleft().result()
            if skip_empty and not found:
                continue
            buf_t.append(t)
            buf_o.append(org)
            if len(buf_t) == batch:
                yield Batch(np.stack(buf_t), np.array(buf_o))
                buf_t, buf_o = [], []
        if buf_t:
            yield Batch(np.stack(buf_t), np.array(buf_o))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------------------
# Several processes with kept connections. Each chunk's bytes are read straight into a ring of chunk rows in shared
# memory, so neither the interpreter lock of one process nor a new connection per chunk limits the read.

_W = {}


@dataclass
class Band:
    """T / C chunk rows as views into the shared ring: rows[i] is (columns, layers, C, C) uint8, have (columns,) says
    which columns have a stored chunk in any row, y0 and x0 are the pixel of the top left corner. Valid until the next
    Band is asked for or the generator ends; after that rows is empty, and a view kept from it must not be read."""
    rows: list
    have: np.ndarray
    y0: int
    x0: int

    def tiles(self, stride=128, skip_empty=True):
        """(list of (layers, T, T) copies, list of (y, x)) for this band's tiles."""
        if not self.rows:
            raise FastTilesError("this Band has expired: use it before asking for the next one")
        k, c = len(self.rows), self.rows[0].shape[-1]
        if stride < c or stride % c:
            raise FastTilesError(f"stride {stride} must be a multiple of the chunk edge {c}")
        out, org = [], []
        for j in range(0, len(self.have) - k + 1, stride // c):
            if skip_empty and not self.have[j:j + k].any():
                continue
            out.append(np.concatenate([np.concatenate([r[j + d] for d in range(k)], axis=-1) for r in self.rows],
                                      axis=-2))
            org.append((self.y0, self.x0 + j * c))
        return out, org


def _connect(base, conns, timeout):
    import urllib3
    kw = dict(maxsize=conns, block=True, timeout=timeout, retries=False)
    scheme, host = base.split("://", 1)[0].lower(), base.split("://", 1)[1].split("/", 1)[0]
    proxy = None if urllib.request.proxy_bypass(host) else urllib.request.getproxies().get(scheme)
    return urllib3.ProxyManager(proxy, **kw) if proxy else urllib3.PoolManager(**kw)


def _winit(base, shm_name, shape, conns, timeout, grid, z0, z1):
    from multiprocessing import shared_memory
    sh = shared_memory.SharedMemory(name=shm_name)
    _W.update(http=_connect(base, conns, timeout), shm=sh, ring=np.ndarray(shape, np.uint8, buffer=sh.buf), base=base,
              grid=grid, z=(z0, z1), ex=ThreadPoolExecutor(conns))


def _fetch_one(cy, cx, dst):
    """Bytes read into dst, or -1 for a chunk that is not stored. Any other failure is tried again, then raised."""
    g, (z0, z1), why = _W["grid"], _W["z"], None
    a = g.chunk * g.chunk
    url = f"{_W['base']}/0{g.sep}{cy}{g.sep}{cx}"
    for attempt in range(TRIES):
        if attempt:
            time.sleep(min(2.0, 0.1 * 2 ** attempt))
        try:
            r = _W["http"].request("GET", url, headers={"Range": f"bytes={z0 * a}-{z1 * a - 1}"},
                                   preload_content=False)
            conn = r.connection                          # taken now: reading the whole body gives it back
            bad = f"HTTP {r.status}" if r.status != 206 else _whole(r.headers.get("Content-Range"), z0, z1, g)
            if bad:
                body = r.read(65536) or b""
                whole = r.headers.get("Content-Length") == str(len(body))
                if conn is not None:                     # S3 can repeat a false 404 on the connection that got it
                    conn.close()
                r.release_conn()
                # a 404 that names no S3 code is believed only when its whole body came
                if _absent(r.status, body) and (whole or b"NoSuchKey" in body):
                    return -1
                why = bad
                continue
            mv, n = memoryview(dst).cast("B"), 0
            while n < len(mv):
                m = r.readinto(mv[n:])
                if not m:
                    break
                n += m
            r.release_conn()
        except Exception as exc:                         # urllib3 has many; the last one is in the error below
            why = exc
            continue
        if n == len(mv):
            _in_volume(dst, g, cy, cx)
            return n
        why = f"{n} of {len(mv)} bytes"
    raise FastTilesError(f"{url}: no usable answer in {TRIES} tries ({why})")


def _fetch_part(slot, cy, cols_idx):
    """Fetch chunks (cy, cx) for (i, cx) in cols_idx into ring slot `slot`; [(i, bytes or -1)]."""
    futs = [(i, _W["ex"].submit(_fetch_one, cy, cx, _W["ring"][slot, i])) for i, cx in cols_idx]
    return [(i, f.result()) for i, f in futs]


def ring_bytes(cols, layers, tile=256, chunk=128, depth=16):
    """Bytes of shared memory stream_tiles_fast takes: depth + T / C + 1 chunk rows of len(cols) + T / C - 1 chunks."""
    k = tile // chunk
    return (depth + k + 1) * (len(cols) + k - 1) * int(layers) * chunk * chunk


def _shm_free():
    try:
        st = os.statvfs("/dev/shm")
        return st.f_bavail * st.f_frsize
    except (OSError, AttributeError):
        return None


def stream_tiles_fast(base, rows, cols, layers=None, tile=256, stride=128, batch=64, procs=4, conns=16, depth=16,
                      skip_empty=True, stats=None, timeout=60, bands=False):
    """The tiles of stream_tiles(HttpSource(base), ...), fetched by procs processes with conns kept connections each.

    depth: chunk rows fetched ahead; the ring they land in takes ring_bytes(...) of shared memory. stats: a Stats to
    fill. bands=True yields a Band per tile row in place of Batches: views into the ring, no copy, for a caller that
    cuts the tiles elsewhere (on a GPU). Needs urllib3. Honors the proxy settings in the environment."""
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_all_start_methods, get_context, shared_memory
    if not _REMOTE.match(str(base)):
        raise FastTilesError(f"{base}: stream_tiles_fast reads http(s) addresses; use stream_tiles for a folder")
    try:
        import urllib3  # noqa: F401
    except ImportError:
        raise FastTilesError("stream_tiles_fast needs urllib3: python3 -m pip install urllib3") from None
    grid = HttpSource(base, timeout=timeout).grid
    base = str(base).rstrip("/")
    k, s, z0, z1 = _window(grid, rows, cols, layers, tile, stride)
    c, n_layers = grid.chunk, z1 - z0
    c0, ncols = cols.start, len(cols) + k - 1
    r0, r1 = rows.start, rows.stop + k - 1
    depth, procs = max(1, int(depth)), max(1, min(int(procs), ncols))
    nslots = depth + k + 1
    shape = (nslots, ncols, n_layers, c, c)
    need, free = ring_bytes(cols, n_layers, tile, c, depth), _shm_free()
    if free is not None and need > free:
        raise FastTilesError(f"the ring needs {need} bytes of shared memory and /dev/shm has {free}: use fewer cols, "
                             "fewer layers or a smaller depth")
    stats = stats if stats is not None else Stats()
    sh = shared_memory.SharedMemory(create=True, size=need)
    ring = np.ndarray(shape, np.uint8, buffer=sh.buf)
    # fork keeps an interactive caller working; where it is not offered the script needs the usual __main__ guard
    ctx = get_context("fork" if sys.platform == "linux" and "fork" in get_all_start_methods() else "spawn")
    ex = ProcessPoolExecutor(procs, mp_context=ctx, initializer=_winit,
                             initargs=(base, sh.name, shape, max(1, int(conns)), timeout, grid, z0, z1))

    def submit(cy):
        slot, idx = (cy - r0) % nslots, list(enumerate(range(c0, c0 + ncols)))
        return slot, [ex.submit(_fetch_part, slot, cy, idx[p::procs]) for p in range(procs)]

    def collect(job):
        slot, futs = job
        have = np.zeros(ncols, bool)
        for f in futs:
            for i, n in f.result():
                stats.add(n)
                have[i] = n > 0
                if n < 0:
                    ring[slot, i] = 0
        return slot, have

    window, buf_t, buf_o, last = [], [], [], None
    try:
        ahead = deque(submit(r) for r in range(r0, min(r0 + depth, r1)))
        for cy in range(r0, r1):
            window = window[-(k - 1):] if k > 1 else []
            window.append(collect(ahead.popleft()))
            if cy + depth < r1:
                ahead.append(submit(cy + depth))
            top = cy - k + 1
            if len(window) < k or (top - r0) % s:
                continue
            have = np.any([w[1] for w in window], axis=0)
            last = Band([ring[slot] for slot, _ in window], have, top * c, c0 * c)
            if bands:
                yield last
                last.rows = []
                continue
            for t, org in zip(*last.tiles(stride, skip_empty)):
                buf_t.append(t)
                buf_o.append(org)
                if len(buf_t) == batch:
                    yield Batch(np.stack(buf_t), np.array(buf_o))
                    buf_t, buf_o = [], []
        if buf_t:
            yield Batch(np.stack(buf_t), np.array(buf_o))
    finally:
        if last is not None:
            last.rows = []
        ex.shutdown(wait=True, cancel_futures=True)
        del ring
        sh.close()
        sh.unlink()


# ---------------------------------------------------------------------------
# The check: every reader over one window, tiles compared by sha256, reads counted; then timed runs of each.

def _digests(batches):
    """[(origin, sha256 of the tile)] in the order a reader gives them, so a tile twice or out of order shows."""
    return [(tuple(int(v) for v in o), hashlib.sha256(np.ascontiguousarray(t)).hexdigest())
            for b in batches for t, o in zip(b.tiles, b.origins)]


def check(base, rows, cols, layers=None, tile=256, stride=128, workers=32, fast=False, procs=4, conns=16, repeats=3):
    """The record of `python3 -m kit.fasttiles check`: naive_tiles, stream_tiles and, with fast, stream_tiles_fast over
    one window. One run of each compares every tile by sha256; then each reader runs `repeats` times without the
    hashing, in alternating order, for its seconds. same is True only when tiles were compared and
    every reader gave the same tiles in the same order."""
    grid = open_source(base).grid
    _window(grid, rows, cols, layers, tile, stride)
    kw = dict(rows=rows, cols=cols, layers=layers, tile=tile, stride=stride)

    def reader(name):
        if name == "stream_tiles_fast":
            st = Stats()
            return stream_tiles_fast(base, procs=procs, conns=conns, depth=4, stats=st, **kw), st
        src = open_source(base)
        return {"naive_tiles": naive_tiles, "stream_tiles": stream_tiles}[name](src, workers=workers, **kw), src.stats

    names = ["naive_tiles", "stream_tiles"] + (["stream_tiles_fast"] if fast else [])
    readers, ref, same = {}, None, True
    for name in names:
        batches, st = reader(name)
        got = _digests(batches)
        ref = got if ref is None else ref
        same = same and got == ref
        readers[name] = {"chunk_reads": st.chunks, "missing": st.missing, "bytes": st.bytes, "seconds": None}
    if ref and same:                                     # no speed for a reader that read nothing or read it wrong
        for r in range(max(0, int(repeats))):
            for name in names if r % 2 == 0 else names[::-1]:
                t0 = time.perf_counter()
                n = sum(len(b.tiles) for b in reader(name)[0])
                sec = time.perf_counter() - t0
                if n != len(ref):
                    raise FastTilesError(f"{name}: a timed run gave {n} tiles, not {len(ref)}")
                readers[name]["seconds"] = (readers[name]["seconds"] or []) + [round(sec, 4)]
    return {"volume": str(base), "rows": [rows.start, rows.stop], "cols": [cols.start, cols.stop], "tile": tile,
            "stride": stride, "layers": list(layers) if layers else [0, grid.layers], "chunk": grid.chunk,
            "tiles": len(ref), "same": bool(ref) and same, "readers": readers}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m kit.fasttiles",
                                 description="Read a surface volume's overlapping tiles, each chunk once.")
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("check", help="compare the streaming readers with the plain one on a window of a volume")
    p.add_argument("volume", help="the level that holds .zarray: a folder or an http(s) address")
    p.add_argument("--rows", nargs=2, type=int, required=True, metavar=("FIRST", "END"), help="chunk rows")
    p.add_argument("--cols", nargs=2, type=int, required=True, metavar=("FIRST", "END"), help="chunk columns")
    p.add_argument("--layers", nargs=2, type=int, metavar=("FIRST", "END"), help="layers (default: all)")
    p.add_argument("--tile", type=int, default=256, help="tile edge in pixels")
    p.add_argument("--stride", type=int, default=128, help="pixels between tiles")
    p.add_argument("--workers", type=int, default=32, help="threads of naive_tiles and stream_tiles")
    p.add_argument("--fast", action="store_true", help="also run stream_tiles_fast (http(s) only, needs urllib3)")
    p.add_argument("--procs", type=int, default=4, help="processes of stream_tiles_fast")
    p.add_argument("--conns", type=int, default=16, help="connections per process of stream_tiles_fast")
    p.add_argument("--repeats", type=int, default=3, help="timed runs of each reader after the comparison")
    p.add_argument("--json", action="store_true", help="print the record as JSON")
    a = ap.parse_args(argv)
    try:
        rec = check(a.volume, range(*a.rows), range(*a.cols), tuple(a.layers) if a.layers else None, a.tile, a.stride,
                    a.workers, a.fast, a.procs, a.conns, a.repeats)
    except (FastTilesError, OSError) as exc:
        print("fasttiles: " + " ".join(str(exc).split()), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rec, allow_nan=False))
    else:
        for name, r in rec["readers"].items():
            took = "not timed" if r["seconds"] is None else "seconds " + ", ".join(f"{v:.2f}" for v in r["seconds"])
            print(f"{name}: {r['chunk_reads']} chunk reads ({r['missing']} not stored), {r['bytes']} bytes, {took}")
        print(f"{rec['tiles']} tiles: " + ("the same bytes from every reader" if rec["same"] else
              "NOT the same" if rec["tiles"] else "nothing is stored in this window, so nothing was compared"))
    return 0 if rec["same"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
