"""Streaming reader for chunked Zarr v2, Zarr v3 and OME-Zarr volumes, with a throughput benchmark.

The reader fetches whole chunks over HTTPS (or from a local path or a file:// URL), keeps a bounded
number of requests in flight, retries transient failures, and treats an HTTP 404 as an
absent chunk that reads as the fill value, but only when the server means it: S3 sometimes answers 404
with another error code (NoSuchBucket) for a chunk that exists, so such a 404 is retried and then reported
as an error, and so are a 403 and any 404 for a chunk that `list_present` listed. It is built for very large reads that are split across many
independent machines: `plan_chunks` gives each of N workers an exact share of the chunk list with no
coordination, `bench` writes one JSON record per worker, and `merge` combines those records.

Main entry points:

- `ZarrArrayInfo.from_url(url, level=None)`: array metadata (.zarray or zarr.json).
- `plan_chunks(info, box=None, shard=(i, n), order="zyx", limit=None, sample=None, seed=0)`.
- `ChunkFetcher(info, workers=32, backend="threads").iter_chunks(indices)`: yields `ChunkResult`.
- `read_chunks(info, indices, consumer)` and `read_region(info, box)`.
- `bench(info, indices)`: one JSON-ready record with throughput, latency, CPU time and checksum.
- `merge(records)`: aggregate of the records written by shard workers.

Only the standard library and numpy are required. requests (thread backend over HTTP) and aiohttp
(async backend) are optional; without requests the thread backend falls back to urllib. numcodecs is
needed only for compressed or filtered arrays.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import platform
import queue
import random
import re
import ssl
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, Sequence

import numpy as np

__all__ = [
    "list_present",
    "s3_location",
    "ZarrArrayInfo",
    "ChunkResult",
    "ChunkFetcher",
    "Checksum",
    "plan_chunks",
    "parse_shard",
    "parse_box",
    "chunk_crc",
    "read_chunks",
    "read_region",
    "bench",
    "merge",
    "host_info",
    "BENCH_SCHEMA",
    "MERGE_SCHEMA",
]

BENCH_SCHEMA = "scrollperf.stream.bench/1"
MERGE_SCHEMA = "scrollperf.stream.merge/1"
CHECKSUM_SCHEME = (
    "sum mod 2**64 over chunks of a 64-bit term built from zlib.crc32 of the chunk index (int64 little endian) "
    "and zlib.crc32 of the in-bounds voxels in C order, little endian; absent chunks count as fill"
)
_S3_CODE = re.compile(rb"<Code>\s*([A-Za-z0-9_.-]+)\s*</Code>")
_META_TRIES = 6
RETRY_STATUS = (408, 429, 500, 502, 503, 504)


class ChunkDecodeError(ValueError):
    """A chunk payload could not be decoded or had the wrong size."""


# ----------------------------------------------------------------------------------------------
# Locations


def _is_http(url: str) -> bool:
    return url.startswith("http://") or url.startswith("https://")


def _local_path(url: str) -> str:
    if url.startswith("file://"):
        return urllib.request.url2pathname(urllib.parse.urlparse(url).path)
    return url


def _join(base: str, key: str) -> str:
    if _is_http(base):
        return base.rstrip("/") + "/" + key
    return os.path.join(_local_path(base), *key.split("/"))


def _absent(code: int, body: bytes) -> bool:
    """True when a 404 means the object does not exist: its body names S3's NoSuchKey, or no S3 error code at all (a
    server that is not S3). A 404 with another code is S3's false 404, which it also sends for objects that exist."""
    if code != 404:
        return False
    m = _S3_CODE.search(body or b"")
    return m is None or m.group(1) == b"NoSuchKey"


def _status_text(code: int, body: bytes) -> str:
    m = _S3_CODE.search(body or b"")
    return f"HTTP {code}" + (f" {m.group(1).decode()}" if m else "")


def _read_small(url: str, timeout: float = 30.0) -> bytes | None:
    """Read a small metadata object. Returns None when it does not exist (_absent, or no file); a false 404 is asked
    again and raises OSError when it stays, and so does any other failure."""
    if not _is_http(url):
        try:
            with open(_local_path(url), "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None
    for attempt in range(_META_TRIES):
        if attempt:
            time.sleep(min(2.0, 0.1 * 2**attempt))
        try:
            import requests  # noqa: PLC0415

            r = requests.get(url, timeout=timeout)
            code, body = r.status_code, r.content
        except ImportError:
            try:
                with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310
                    code, body = r.status, r.read()
            except urllib.error.HTTPError as e:
                code, body = e.code, e.read()
        if code == 200:
            return body
        if _absent(code, body):
            return None
        if code != 404:
            break
    raise OSError(f"{url}: {_status_text(code, body)}")


# ----------------------------------------------------------------------------------------------
# Array metadata


def _numcodecs():
    try:
        import numcodecs  # noqa: PLC0415
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("this array is compressed or filtered; install numcodecs to read it") from e
    return numcodecs


def _parse_fill(value: Any, dtype: np.dtype) -> Any:
    if value is None:
        return 0
    if isinstance(value, str):
        low = value.lower()
        if low == "nan":
            return float("nan")
        if low in ("infinity", "inf"):
            return float("inf")
        if low in ("-infinity", "-inf"):
            return float("-inf")
        return value
    return value


_AXIS_NAMES = {1: "x", 2: "yx", 3: "zyx", 4: "czyx", 5: "tczyx"}


class ZarrArrayInfo:
    """Metadata of one chunked array, enough to fetch and decode any chunk.

    Build it with `ZarrArrayInfo.from_url(url)`. `url` may name the array itself (holding .zarray or
    zarr.json) or an OME-Zarr multiscale group, in which case `level` picks the dataset (default 0).
    """

    def __init__(
        self,
        url: str,
        shape: Sequence[int],
        chunks: Sequence[int],
        dtype: Any,
        fill_value: Any = 0,
        zarr_format: int = 2,
        separator: str = ".",
        key_prefix: str = "",
        order: str = "C",
        decoders: Sequence[Callable[[Any], Any]] = (),
        codec_desc: Any = None,
    ):
        self.url = url.rstrip("/") if _is_http(url) else url
        self.shape = tuple(int(s) for s in shape)
        self.chunks = tuple(int(c) for c in chunks)
        if len(self.shape) != len(self.chunks):
            raise ValueError("shape and chunks have different lengths")
        self.dtype = np.dtype(dtype)
        self.fill_value = fill_value
        self.zarr_format = int(zarr_format)
        self.separator = separator
        self.key_prefix = key_prefix
        self.order = order
        self.decoders = tuple(decoders)
        self.codec_desc = codec_desc
        self._fill_crc: dict[tuple[int, ...], int] = {}
        self._fill_lock = threading.Lock()

    # Construction ---------------------------------------------------------------------------

    @classmethod
    def from_url(cls, url: str, level: int | str | None = None, timeout: float = 30.0) -> "ZarrArrayInfo":
        url = url.rstrip("/") if _is_http(url) else url
        raw = _read_small(_join(url, ".zarray"), timeout)
        if raw is not None:
            return cls._from_v2(url, json.loads(raw))
        raw = _read_small(_join(url, "zarr.json"), timeout)
        if raw is not None:
            meta = json.loads(raw)
            if meta.get("node_type") == "array":
                return cls._from_v3(url, meta)
            attrs = meta.get("attributes", {})
            attrs = attrs.get("ome", attrs)
            return cls._from_multiscales(url, attrs, level, timeout)
        raw = _read_small(_join(url, ".zattrs"), timeout)
        if raw is not None:
            return cls._from_multiscales(url, json.loads(raw), level, timeout)
        raise FileNotFoundError(f"no .zarray, zarr.json or .zattrs found under {url}")

    @classmethod
    def _from_multiscales(cls, url: str, attrs: dict, level, timeout: float) -> "ZarrArrayInfo":
        ms = attrs.get("multiscales")
        if not ms:
            raise ValueError(f"{url} is a group without OME-Zarr multiscales metadata")
        datasets = ms[0]["datasets"]
        if level is None:
            level = 0
        if isinstance(level, int):
            path = datasets[level]["path"]
        else:
            path = str(level)
        return cls.from_url(_join(url, path), timeout=timeout)

    @classmethod
    def _from_v2(cls, url: str, meta: dict) -> "ZarrArrayInfo":
        if meta.get("zarr_format", 2) != 2:
            raise ValueError("expected zarr_format 2 in .zarray")
        dtype = np.dtype(meta["dtype"] if isinstance(meta["dtype"], str) else [tuple(f) for f in meta["dtype"]])
        decoders: list[Callable] = []
        comp = meta.get("compressor")
        filters = meta.get("filters") or []
        if comp is not None or filters:
            nc = _numcodecs()
            if comp is not None:
                decoders.append(nc.get_codec(comp).decode)
            for f in reversed(filters):
                decoders.append(nc.get_codec(f).decode)
        return cls(
            url,
            meta["shape"],
            meta["chunks"],
            dtype,
            fill_value=_parse_fill(meta.get("fill_value"), dtype),
            zarr_format=2,
            separator=meta.get("dimension_separator", "."),
            key_prefix="",
            order=meta.get("order", "C"),
            decoders=decoders,
            codec_desc={"compressor": comp, "filters": filters or None},
        )

    @classmethod
    def _from_v3(cls, url: str, meta: dict) -> "ZarrArrayInfo":
        grid = meta.get("chunk_grid", {})
        if grid.get("name") != "regular":
            raise NotImplementedError(f"chunk grid {grid.get('name')!r} is not supported, only regular")
        chunks = grid["configuration"]["chunk_shape"]
        enc = meta.get("chunk_key_encoding", {"name": "default"})
        sep = enc.get("configuration", {}).get("separator")
        if enc.get("name", "default") == "default":
            sep = sep or "/"
            prefix = "c" + sep
        elif enc.get("name") == "v2":
            sep = sep or "."
            prefix = ""
        else:
            raise NotImplementedError(f"chunk key encoding {enc.get('name')!r} is not supported")
        endian = "<"
        decoders: list[Callable] = []
        seen_bytes = False
        for codec in meta.get("codecs", []):
            name = codec["name"]
            conf = codec.get("configuration", {}) or {}
            if name == "bytes":
                endian = {"little": "<", "big": ">"}.get(conf.get("endian", "little"), "<")
                seen_bytes = True
            elif name == "transpose":
                raise NotImplementedError("the transpose codec is not supported")
            elif name == "sharding_indexed":
                raise NotImplementedError("sharded zarr v3 arrays are not supported")
            elif not seen_bytes:
                raise NotImplementedError(f"array-to-array codec {name!r} is not supported")
            elif name == "crc32c":
                decoders.insert(0, lambda b: memoryview(b)[:-4])
            else:
                nc = _numcodecs()
                if name == "gzip":
                    codec_obj = nc.GZip(level=conf.get("level", 1))
                elif name == "zstd":
                    codec_obj = nc.Zstd(level=conf.get("level", 0))
                elif name == "blosc":
                    codec_obj = nc.Blosc()
                else:
                    raise NotImplementedError(f"codec {name!r} is not supported")
                decoders.insert(0, codec_obj.decode)
        dtype = np.dtype(meta["data_type"])
        if dtype.itemsize > 1:
            dtype = dtype.newbyteorder(endian)
        return cls(
            url,
            meta["shape"],
            chunks,
            dtype,
            fill_value=_parse_fill(meta.get("fill_value"), dtype),
            zarr_format=3,
            separator=sep,
            key_prefix=prefix,
            order="C",
            decoders=decoders,
            codec_desc=meta.get("codecs"),
        )

    # Geometry -------------------------------------------------------------------------------

    @property
    def ndim(self) -> int:
        return len(self.shape)

    @property
    def grid(self) -> tuple[int, ...]:
        """Number of chunks along each axis."""
        return tuple(-(-s // c) for s, c in zip(self.shape, self.chunks))

    @property
    def n_chunks(self) -> int:
        return int(np.prod(self.grid, dtype=np.int64))

    @property
    def chunk_nbytes(self) -> int:
        """Decoded size of one stored chunk in bytes (edge chunks are stored full size)."""
        return int(np.prod(self.chunks, dtype=np.int64)) * self.dtype.itemsize

    @property
    def uncompressed(self) -> bool:
        return not self.decoders

    @property
    def axis_names(self) -> str:
        return _AXIS_NAMES.get(self.ndim, "".join(chr(ord("a") + i) for i in range(self.ndim)))

    def chunk_key(self, idx: Sequence[int]) -> str:
        return self.key_prefix + self.separator.join(str(int(i)) for i in idx)

    def chunk_url(self, idx: Sequence[int]) -> str:
        return _join(self.url, self.chunk_key(idx))

    def chunk_box(self, idx: Sequence[int]) -> tuple[slice, ...]:
        """Voxel slices of a chunk, clipped to the array bounds."""
        return tuple(
            slice(i * c, min((i + 1) * c, s)) for i, c, s in zip(idx, self.chunks, self.shape)
        )

    def valid_shape(self, idx: Sequence[int]) -> tuple[int, ...]:
        return tuple(min(c, s - i * c) for i, c, s in zip(idx, self.chunks, self.shape))

    def valid_nbytes(self, idx: Sequence[int]) -> int:
        return int(np.prod(self.valid_shape(idx), dtype=np.int64)) * self.dtype.itemsize

    # Decoding -------------------------------------------------------------------------------

    def decode(self, payload: Any) -> np.ndarray:
        """Decode a stored chunk to an array of shape `chunks`.

        With no compressor this is a zero-copy, read-only view of the payload. The decoded size must
        equal the chunk size exactly; anything else raises ChunkDecodeError.
        """
        buf = payload
        try:
            for d in self.decoders:
                buf = d(buf)
        except Exception as e:  # noqa: BLE001
            raise ChunkDecodeError(f"decode failed: {type(e).__name__}: {e}") from e
        mv = memoryview(buf)
        if mv.nbytes != self.chunk_nbytes:
            raise ChunkDecodeError(f"chunk is {mv.nbytes} bytes, expected {self.chunk_nbytes}")
        if not mv.c_contiguous:
            mv = memoryview(bytes(mv))
        return np.frombuffer(mv.cast("B"), dtype=self.dtype).reshape(self.chunks, order=self.order)

    def fill_chunk(self) -> np.ndarray:
        return np.full(self.chunks, self.fill_value, dtype=self.dtype)

    def fill_crc(self, idx: Sequence[int]) -> int:
        vs = self.valid_shape(idx)
        with self._fill_lock:
            if vs not in self._fill_crc:
                self._fill_crc[vs] = chunk_crc(np.full(vs, self.fill_value, dtype=self.dtype))
            return self._fill_crc[vs]

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "zarr_format": self.zarr_format,
            "shape": list(self.shape),
            "chunks": list(self.chunks),
            "grid": list(self.grid),
            "n_chunks": self.n_chunks,
            "dtype": self.dtype.str,
            "fill_value": None if isinstance(self.fill_value, float) and math.isnan(self.fill_value) else self.fill_value,
            "chunk_nbytes": self.chunk_nbytes,
            "separator": self.separator,
            "key_prefix": self.key_prefix,
            "codecs": self.codec_desc,
        }

    def __repr__(self) -> str:
        return (
            f"ZarrArrayInfo(url={self.url!r}, shape={self.shape}, chunks={self.chunks}, "
            f"dtype={self.dtype.str}, zarr_format={self.zarr_format})"
        )


# ----------------------------------------------------------------------------------------------
# Planning


def parse_shard(shard: Any) -> tuple[int, int]:
    """Accept (i, n), [i, n] or the string "i/n"."""
    if isinstance(shard, str):
        i, n = shard.split("/")
        shard = (int(i), int(n))
    i, n = int(shard[0]), int(shard[1])
    if n < 1 or not 0 <= i < n:
        raise ValueError(f"bad shard {shard!r}: need 0 <= i < n")
    return i, n


def parse_box(box: Any, ndim: int | None = None) -> list[tuple[int, int]] | None:
    """Accept None, a list of (start, stop) pairs, a tuple of slices or a string "z0:z1,y0:y1,x0:x1".

    An empty side such as ":100" or "5:" means the array edge.
    """
    if box is None:
        return None
    if isinstance(box, str):
        parts = []
        for p in box.split(","):
            a, b = p.split(":")
            parts.append((int(a) if a.strip() else None, int(b) if b.strip() else None))
        box = parts
    out = []
    for b in box:
        if isinstance(b, slice):
            out.append((b.start, b.stop))
        else:
            out.append((b[0], b[1]))
    if ndim is not None and len(out) != ndim:
        raise ValueError(f"box has {len(out)} axes, array has {ndim}")
    return out


def plan_chunks(
    info: ZarrArrayInfo,
    box: Any = None,
    shard: Any = (0, 1),
    order: str | None = None,
    limit: int | None = None,
    sample: int | None = None,
    seed: int = 0,
    split: str = "contiguous",
) -> list[tuple[int, ...]]:
    """List the chunk indices one worker should read.

    The global list holds every chunk that intersects `box` (voxel (start, stop) pairs, default the
    whole array), in `order`: a string of axis names from slowest to fastest varying ("zyx", the
    default for 3D, is C order). `sample` keeps a seeded random subset of that many chunks (still
    in list order), then `limit` keeps the first `limit`. Both apply before the split, so the shards
    of a sampled or limited plan still partition it exactly. `shard=(i, n)` returns part i of n:
    `split="contiguous"` gives the i-th block of consecutive entries, `split="strided"` gives every
    n-th entry starting at i. Over i in range(n) the parts are disjoint and their union is the list.
    """
    i_shard, n_shard = parse_shard(shard)
    grid = info.grid
    ndim = len(grid)
    names = info.axis_names if hasattr(info, "axis_names") else _AXIS_NAMES.get(ndim, "")
    if order is None:
        perm = list(range(ndim))
    else:
        if sorted(order) != sorted(names) or len(order) != ndim:
            raise ValueError(f"order {order!r} must be a permutation of {names!r}")
        perm = [names.index(a) for a in order]
    lo = [0] * ndim
    hi = list(grid)
    pbox = parse_box(box, ndim)
    if pbox is not None:
        for ax, (a, b) in enumerate(pbox):
            s, c = info.shape[ax], info.chunks[ax]
            a = 0 if a is None else max(0, int(a))
            b = s if b is None else min(s, int(b))
            if b <= a:
                return []
            lo[ax] = a // c
            hi[ax] = -(-b // c)
    dims = [hi[ax] - lo[ax] for ax in perm]
    total = int(np.prod(dims, dtype=np.int64)) if dims else 1
    if sample is not None and sample < total:
        rng = np.random.default_rng(seed)
        pos = np.sort(rng.choice(total, size=int(sample), replace=False)).astype(np.int64)
    else:
        pos = None
    m = total if pos is None else len(pos)
    if limit is not None:
        m = min(m, int(limit))
    if split == "contiguous":
        a, b = i_shard * m // n_shard, (i_shard + 1) * m // n_shard
        sel = np.arange(a, b, dtype=np.int64)
    elif split == "strided":
        sel = np.arange(i_shard, m, n_shard, dtype=np.int64)
    else:
        raise ValueError("split must be 'contiguous' or 'strided'")
    if pos is not None:
        sel = pos[sel]
    if len(sel) == 0:
        return []
    coords = np.unravel_index(sel, dims)
    out = np.empty((len(sel), ndim), dtype=np.int64)
    for k, ax in enumerate(perm):
        out[:, ax] = coords[k] + lo[ax]
    return [tuple(int(v) for v in row) for row in out]


# ----------------------------------------------------------------------------------------------
# Checksum


def chunk_crc(arr: np.ndarray) -> int:
    """zlib.crc32 of an array's voxels in C order, little endian."""
    a = arr
    if a.dtype.byteorder == ">" or (a.dtype.byteorder == "=" and sys.byteorder == "big"):
        a = a.astype(a.dtype.newbyteorder("<"))
    a = np.ascontiguousarray(a)
    return zlib.crc32(memoryview(a).cast("B"))


def _term(idx: Sequence[int], crc: int) -> int:
    ib = struct.pack("<%dq" % len(idx), *idx)
    cb = struct.pack("<I", crc & 0xFFFFFFFF)
    return (zlib.crc32(ib + cb) << 32) | zlib.crc32(cb + ib, 0x9E3779B9)


class Checksum:
    """Order-independent checksum over (chunk index, chunk content) pairs.

    Each chunk contributes a 64-bit term derived from its index and the crc32 of its in-bounds
    voxels; terms are summed mod 2**64, so the value does not depend on arrival order or on how the
    chunks were split across workers. Checksums of disjoint chunk sets add.
    """

    MASK = (1 << 64) - 1

    def __init__(self, value: int = 0, count: int = 0):
        self.value = value & self.MASK
        self.count = count

    def add(self, idx: Sequence[int], crc: int) -> None:
        self.value = (self.value + _term(idx, crc)) & self.MASK
        self.count += 1

    def __add__(self, other: "Checksum") -> "Checksum":
        return Checksum(self.value + other.value, self.count + other.count)

    @property
    def hex(self) -> str:
        return f"{self.value:016x}"

    @staticmethod
    def from_hex(h: str, count: int = 0) -> "Checksum":
        return Checksum(int(h, 16), count)


def _digest(info: ZarrArrayInfo, idx: Sequence[int], data: np.ndarray | None) -> int:
    if data is None:
        return info.fill_crc(idx)
    vs = info.valid_shape(idx)
    if vs != data.shape:
        data = data[tuple(slice(0, v) for v in vs)]
    return chunk_crc(data)


# ----------------------------------------------------------------------------------------------
# Fetching


@dataclass
class ChunkResult:
    """Outcome of one chunk fetch.

    status is "present", "missing" (absent, reads as fill) or "error". data is the decoded chunk
    (a view on the payload when uncompressed) or None. nbytes is the payload size as received.
    """

    index: tuple[int, ...]
    status: str
    data: np.ndarray | None
    nbytes: int
    latency_s: float
    attempts: int
    error: str | None = None
    t_done: float = 0.0


class _Retry(Exception):
    pass


class ChunkFetcher:
    """Fetch and decode chunks with a bounded number of requests in flight.

    backend="threads" uses a thread pool over one requests.Session whose connection pool holds
    `pool_size` keep-alive connections (default `workers`). backend="async" runs aiohttp in a
    background event loop with `workers` concurrent requests. Local paths always use threads.
    At most about 2 x workers chunks are held in memory at once (in flight plus finished and not yet
    consumed). 5xx, 408, 429, timeouts and connection errors are retried `retries` times with
    exponential backoff and jitter, and so is a 404 that does not mean absent (_absent: S3's false 404)
    or that answers for a chunk in known_present. A chunk still failing after that, or refused with a
    403, has status "error", never "missing".
    """

    def __init__(
        self,
        info: ZarrArrayInfo,
        workers: int = 32,
        pool_size: int | None = None,
        backend: str = "threads",
        retries: int = 5,
        backoff: float = 0.25,
        backoff_max: float = 8.0,
        timeout: float = 60.0,
        decode: bool = True,
        known_present: Iterable[Sequence[int]] | None = None,
    ):
        if backend not in ("threads", "async"):
            raise ValueError("backend must be 'threads' or 'async'")
        self.info = info
        self.workers = max(1, int(workers))
        self.pool_size = int(pool_size or self.workers)
        self.backend = backend
        self.retries = int(retries)
        self.backoff = float(backoff)
        self.backoff_max = float(backoff_max)
        self.timeout = float(timeout)
        self.decode = decode
        # With a listing of the chunks that exist (list_present), an absent chunk is answered as fill with no
        # request: on a masked volume most chunk slots are empty, and their requests cost the store's request budget.
        self.known_present = None if known_present is None else {tuple(int(v) for v in i) for i in known_present}
        self._http = _is_http(info.url)
        self._session = None
        self._lock = threading.Lock()

    # Session ---------------------------------------------------------------------------------

    def _get_session(self):
        with self._lock:
            if self._session is None:
                try:
                    import requests  # noqa: PLC0415
                    from requests.adapters import HTTPAdapter  # noqa: PLC0415
                except ImportError:
                    self._session = False
                else:
                    s = requests.Session()
                    ad = HTTPAdapter(pool_connections=4, pool_maxsize=self.pool_size, max_retries=0, pool_block=True)
                    s.mount("https://", ad)
                    s.mount("http://", ad)
                    self._session = s
            return self._session

    def close(self) -> None:
        if self._session:
            self._session.close()
        self._session = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _sleep_backoff(self, attempt: int) -> float:
        d = min(self.backoff_max, self.backoff * (2**attempt)) * (0.5 + random.random())
        return d

    # Raw fetch (sync) ------------------------------------------------------------------------

    def _get_once(self, url: str, listed: bool = False):
        """Return ("present", payload) or ("missing", None); raise _Retry or another exception."""
        if not self._http:
            try:
                with open(url, "rb") as f:
                    return "present", f.read()
            except FileNotFoundError:
                return "missing", None
        s = self._get_session()
        if s:
            import requests  # noqa: PLC0415

            import urllib3  # noqa: PLC0415

            try:
                r = s.get(url, timeout=self.timeout, stream=True)
                try:
                    code = r.status_code
                    n = int(r.headers.get("Content-Length") or 0)
                    if code == 200 and n > 0 and not r.headers.get("Content-Encoding"):
                        # One preallocated buffer filled by readinto: requests' r.content joins 10 KB pieces in
                        # Python, which costs most of the CPU time on multi-megabyte chunks.
                        body = bytearray(n)
                        mv = memoryview(body)
                        got = 0
                        while got < n:
                            k = r.raw.readinto(mv[got:])
                            if not k:
                                break
                            got += k
                        if got != n:
                            raise _Retry(f"short read: {got} of {n} bytes")
                    else:
                        body = r.content
                finally:
                    r.close()
            except (requests.ConnectionError, requests.Timeout) as e:
                raise _Retry(f"{type(e).__name__}: {e}") from e
            except requests.exceptions.ChunkedEncodingError as e:
                raise _Retry(f"ChunkedEncodingError: {e}") from e
            except urllib3.exceptions.HTTPError as e:
                raise _Retry(f"{type(e).__name__}: {e}") from e
        else:
            try:
                with urllib.request.urlopen(url, timeout=self.timeout) as r:  # noqa: S310
                    body, code = r.read(), r.status
            except urllib.error.HTTPError as e:
                body, code = e.read(), e.code
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                raise _Retry(f"{type(e).__name__}: {e}") from e
        return self._classify(code, body, listed)

    @staticmethod
    def _classify(code: int, body: bytes, listed: bool = False):
        if code == 200:
            return "present", body
        if _absent(code, body) and not listed:
            return "missing", None
        if code == 404:
            raise _Retry(_status_text(code, body) + (" for a listed chunk" if listed else "") + ", not taken as absent")
        if code in RETRY_STATUS or code >= 500:
            raise _Retry(f"HTTP {code}")
        raise RuntimeError(_status_text(code, body))

    def _finish(self, idx, status, payload, t0, attempts, err=None) -> ChunkResult:
        data = None
        nbytes = len(payload) if payload is not None else 0
        if status == "present" and self.decode:
            try:
                data = self.info.decode(payload)
            except ChunkDecodeError as e:
                status, err = "error", str(e)
        t1 = time.perf_counter()
        return ChunkResult(tuple(idx), status, data, nbytes, t1 - t0, attempts, err, t1)

    def fetch(self, idx: Sequence[int]) -> ChunkResult:
        """Fetch and decode one chunk (blocking, with retries)."""
        url = self.info.chunk_url(idx)
        t0 = time.perf_counter()
        if self.known_present is not None and tuple(int(v) for v in idx) not in self.known_present:
            return self._finish(idx, "missing", None, t0, 0)
        attempt = 0
        while True:
            attempt += 1
            try:
                status, payload = self._get_once(url, self.known_present is not None)
                return self._finish(idx, status, payload, t0, attempt)
            except _Retry as e:
                if attempt > self.retries:
                    return self._finish(idx, "error", None, t0, attempt, f"gave up after {attempt} tries: {e}")
                time.sleep(self._sleep_backoff(attempt - 1))
            except Exception as e:  # noqa: BLE001
                return self._finish(idx, "error", None, t0, attempt, f"{type(e).__name__}: {e}")

    # Iteration -------------------------------------------------------------------------------

    def iter_chunks(self, indices: Iterable[Sequence[int]]) -> Iterator[ChunkResult]:
        """Yield one ChunkResult per index, in completion order."""
        if self.backend == "async" and self._http:
            yield from self._iter_async(indices)
        else:
            yield from self._iter_threads(indices)

    def _iter_threads(self, indices):
        it = iter(indices)
        inflight = set()
        ex = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="scrollperf-fetch")
        try:
            for idx in it:
                inflight.add(ex.submit(self.fetch, idx))
                if len(inflight) >= self.workers:
                    break
            while inflight:
                done, inflight = wait(inflight, return_when=FIRST_COMPLETED)
                for f in done:
                    nxt = next(it, None)
                    if nxt is not None:
                        inflight.add(ex.submit(self.fetch, nxt))
                    yield f.result()
        finally:
            ex.shutdown(wait=True, cancel_futures=True)

    def _iter_async(self, indices):
        try:
            import aiohttp  # noqa: F401, PLC0415
        except ImportError as e:
            raise ImportError("backend='async' needs aiohttp") from e
        q: queue.Queue = queue.Queue(maxsize=self.workers)
        stop = threading.Event()
        done_marker = object()

        def runner():
            try:
                asyncio.run(self._amain(iter(indices), q, stop))
            except BaseException as e:  # noqa: BLE001
                _put(q, stop, e)
            _put(q, stop, done_marker)

        th = threading.Thread(target=runner, name="scrollperf-aio", daemon=True)
        th.start()
        try:
            while True:
                item = q.get()
                if item is done_marker:
                    break
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            stop.set()
            while th.is_alive():
                try:
                    q.get(timeout=0.05)
                except queue.Empty:
                    pass
            th.join()

    async def _amain(self, it, q, stop):
        import aiohttp  # noqa: PLC0415

        ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        conn = aiohttp.TCPConnector(limit=self.pool_size, ssl=ctx)
        tmo = aiohttp.ClientTimeout(total=self.timeout)
        async with aiohttp.ClientSession(connector=conn, timeout=tmo, trust_env=True) as sess:

            async def one(idx):
                url = self.info.chunk_url(idx)
                t0 = time.perf_counter()
                if self.known_present is not None and tuple(int(v) for v in idx) not in self.known_present:
                    return self._finish(idx, "missing", None, t0, 0)
                attempt = 0
                while True:
                    attempt += 1
                    try:
                        try:
                            async with sess.get(url) as r:
                                body = await r.read()
                                code = r.status
                        except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, asyncio.TimeoutError) as e:
                            raise _Retry(f"{type(e).__name__}: {e}") from e
                        status, payload = self._classify(code, body, self.known_present is not None)
                        if self.info.decoders:
                            return await asyncio.to_thread(self._finish, idx, status, payload, t0, attempt)
                        return self._finish(idx, status, payload, t0, attempt)
                    except _Retry as e:
                        if attempt > self.retries:
                            return self._finish(idx, "error", None, t0, attempt, f"gave up after {attempt} tries: {e}")
                        await asyncio.sleep(self._sleep_backoff(attempt - 1))
                    except Exception as e:  # noqa: BLE001
                        return self._finish(idx, "error", None, t0, attempt, f"{type(e).__name__}: {e}")

            async def worker():
                for idx in it:
                    if stop.is_set():
                        return
                    res = await one(idx)
                    while True:
                        if stop.is_set():
                            return
                        try:
                            q.put_nowait(res)
                            break
                        except queue.Full:
                            await asyncio.sleep(0.001)

            await asyncio.gather(*(worker() for _ in range(self.workers)))


_S3_HOST = re.compile(r"^(?P<bucket>[a-z0-9.\-]+)\.s3[.\-](?:[a-z0-9\-]+\.)?amazonaws\.com$")


def s3_location(url: str):
    """(endpoint, bucket, key prefix) for a virtual-hosted S3 URL, or None for any other URL."""
    u = urllib.parse.urlsplit(url)
    m = _S3_HOST.match(u.hostname or "")
    if u.scheme != "https" or not m:
        return None
    return f"https://{u.hostname}", m.group("bucket"), u.path.lstrip("/").rstrip("/") + "/"


def list_present(info: ZarrArrayInfo, workers: int = 32, timeout: float = 60.0, retries: int = 8) -> set:
    """The chunk indices that exist, from S3 ListObjectsV2 (1,000 keys a call), one listing per first-axis index in
    parallel. Only for zarr v2 keys under a public S3 bucket; returns None where listing does not apply."""
    loc = s3_location(info.url)
    if loc is None or info.zarr_format != 2:
        return None
    import requests  # noqa: PLC0415
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    endpoint, _bucket, prefix = loc
    sep = info.separator
    ns = "{http://s3.amazonaws.com/doc/2006-03-01/}"
    sess = requests.Session()

    def one(z):
        out, token = [], None
        p = f"{prefix}{z}{sep}"
        while True:
            params = {"list-type": "2", "prefix": p, "max-keys": "1000"}
            if token:
                params["continuation-token"] = token
            for a in range(retries + 1):
                try:
                    r = sess.get(endpoint + "/", params=params, timeout=timeout)
                    if r.status_code == 200:
                        break
                    if r.status_code not in RETRY_STATUS and r.status_code < 500:
                        raise RuntimeError(f"S3 listing HTTP {r.status_code}")
                except (requests.ConnectionError, requests.Timeout):
                    pass
                time.sleep(min(8.0, 0.25 * 2 ** a))
            else:
                raise RuntimeError(f"S3 listing of {p} failed after {retries + 1} tries")
            root = ET.fromstring(r.content)
            for k in root.iter(ns + "Key"):
                rest = k.text[len(prefix):]
                parts = rest.split(sep)
                if len(parts) == info.ndim and all(x.isdigit() for x in parts):
                    out.append(tuple(int(x) for x in parts))
            if (root.findtext(ns + "IsTruncated") or "").lower() != "true":
                return out
            token = root.findtext(ns + "NextContinuationToken")

    present = set()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for part in ex.map(one, range(info.grid[0])):
            present.update(part)
    return present


def _put(q, stop, item):
    while not stop.is_set():
        try:
            q.put(item, timeout=0.05)
            return
        except queue.Full:
            continue


# ----------------------------------------------------------------------------------------------
# Convenience readers


def _as_info(source) -> ZarrArrayInfo:
    return source if isinstance(source, ZarrArrayInfo) else ZarrArrayInfo.from_url(str(source))


def read_chunks(
    source,
    indices: Iterable[Sequence[int]],
    consumer: Callable[[ChunkResult], Any] | None = None,
    **fetcher_kw,
) -> Iterator[ChunkResult] | None:
    """Read chunks. With a consumer, call it on each result and return None; else return an iterator."""
    info = _as_info(source)
    fetcher = ChunkFetcher(info, **fetcher_kw)
    if consumer is None:

        def gen():
            with fetcher:
                yield from fetcher.iter_chunks(indices)

        return gen()
    with fetcher:
        for res in fetcher.iter_chunks(indices):
            consumer(res)
    return None


def read_region(source, box: Any = None, **fetcher_kw) -> np.ndarray:
    """Read a voxel box into a numpy array. Absent chunks read as fill; any error raises."""
    info = _as_info(source)
    pbox = parse_box(box, info.ndim) or [(0, s) for s in info.shape]
    pbox = [(0 if a is None else a, s if b is None else min(b, s)) for (a, b), s in zip(pbox, info.shape)]
    out = np.full([b - a for a, b in pbox], info.fill_value, dtype=info.dtype)
    idxs = plan_chunks(info, box=pbox)

    def put(res: ChunkResult):
        if res.status == "error":
            raise IOError(f"chunk {res.index}: {res.error}")
        if res.data is None:
            return
        src, dst = [], []
        for ax, (a, b) in enumerate(pbox):
            c0 = res.index[ax] * info.chunks[ax]
            lo, hi = max(a, c0), min(b, c0 + info.chunks[ax])
            src.append(slice(lo - c0, hi - c0))
            dst.append(slice(lo - a, hi - a))
        out[tuple(dst)] = res.data[tuple(src)]

    read_chunks(info, idxs, put, **fetcher_kw)
    return out


# ----------------------------------------------------------------------------------------------
# Benchmark


def _version(mod: str) -> str | None:
    try:
        from importlib.metadata import version  # noqa: PLC0415

        return version(mod)
    except Exception:  # noqa: BLE001
        return None


def host_info() -> dict:
    try:
        affinity = len(os.sched_getaffinity(0))
    except AttributeError:
        affinity = None
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "cpu_affinity": affinity,
        "python": platform.python_version(),
        "libraries": {m: _version(m) for m in ("numpy", "requests", "urllib3", "aiohttp", "fsspec", "zarr", "numcodecs", "tensorstore")},
    }


def _pct(a: np.ndarray, q: float) -> float | None:
    return None if a.size == 0 else round(float(np.percentile(a, q)) * 1e3, 3)


def bench(
    source,
    indices: Sequence[Sequence[int]] | None = None,
    *,
    plan: dict | None = None,
    workers: int = 32,
    pool_size: int | None = None,
    backend: str = "threads",
    retries: int = 5,
    timeout: float = 60.0,
    warmup_s: float = 2.0,
    warmup_frac: float = 0.05,
    progress: bool = True,
    consumer: Callable[[ChunkResult], Any] | None = None,
    subset: Iterable[Sequence[int]] | None = None,
    label: str = "ours",
    max_errors_kept: int = 20,
    known_present: Iterable[Sequence[int]] | None = None,
    backoff_max: float = 8.0,
) -> dict:
    """Read a chunk list with ChunkFetcher and return one JSON-ready record.

    `indices` defaults to `plan_chunks(info, **plan)`; `plan` is also stored in the record. The
    steady window starts after the warmup, which is the smaller of `warmup_s` seconds and
    `warmup_frac` of the wall time. `subset` (optional) is a set of chunk indices whose own checksum
    is reported as `subset_checksum`, for a control against another reader that reads only those.
    `consumer`, if given, is called on every ChunkResult inside the timed loop.
    """
    info = _as_info(source)
    plan = dict(plan or {})
    if indices is None:
        indices = plan_chunks(info, **plan)
    indices = list(indices)
    n = len(indices)
    subset_set = {tuple(int(v) for v in s) for s in subset} if subset is not None else None
    ck = Checksum()
    sub_ck = Checksum()
    present = missing = errored = 0
    nbytes = 0
    retries_total = 0
    voxel_bytes = 0
    lat = np.empty(n, dtype=np.float64)
    tdone = np.empty(n, dtype=np.float64)
    sizes = np.zeros(n, dtype=np.int64)
    errors: list[dict] = []
    last_progress = 0.0
    fetcher = ChunkFetcher(info, workers=workers, pool_size=pool_size, backend=backend, retries=retries, timeout=timeout,
                           known_present=known_present, backoff_max=backoff_max)
    cpu0 = os.times()
    t_start_unix = time.time()
    t0 = time.perf_counter()
    k = 0
    with fetcher:
        for res in fetcher.iter_chunks(indices):
            lat[k] = res.latency_s
            tdone[k] = res.t_done - t0
            sizes[k] = res.nbytes
            retries_total += max(0, res.attempts - 1)   # a chunk answered from the presence listing has 0 attempts
            nbytes += res.nbytes
            if res.status == "error":
                errored += 1
                if len(errors) < max_errors_kept:
                    errors.append({"index": list(res.index), "error": res.error})
            else:
                if res.status == "present":
                    present += 1
                else:
                    missing += 1
                crc = _digest(info, res.index, res.data)
                ck.add(res.index, crc)
                if subset_set is not None and res.index in subset_set:
                    sub_ck.add(res.index, crc)
                voxel_bytes += info.valid_nbytes(res.index)
            if consumer is not None:
                consumer(res)
            k += 1
            if progress:
                now = time.perf_counter()
                if now - last_progress >= 1.0:
                    print(f"PROGRESS {k}/{n}", file=sys.stderr, flush=True)
                    last_progress = now
    t1 = time.perf_counter()
    t_end_unix = t_start_unix + (t1 - t0)
    cpu1 = os.times()
    if progress:
        print(f"PROGRESS {k}/{n}", file=sys.stderr, flush=True)
    wall = t1 - t0
    lat, tdone, sizes = lat[:k], tdone[:k], sizes[:k]
    cut = min(warmup_s, warmup_frac * wall)
    steady_mask = tdone > cut
    steady_bytes = int(sizes[steady_mask].sum())
    steady_window = wall - cut
    nbins = max(1, int(math.ceil(wall)))
    timeline = np.bincount(np.minimum(tdone.astype(np.int64), nbins - 1), weights=sizes, minlength=nbins) if k else np.zeros(nbins)
    cpu_user = cpu1.user - cpu0.user
    cpu_sys = cpu1.system - cpu0.system
    rec = {
        "schema": BENCH_SCHEMA,
        "label": label,
        "reader": "scrollperf.stream",
        "url": info.url,
        "array": info.to_dict(),
        "shard": list(parse_shard(plan.get("shard", (0, 1)))),
        "plan": {k2: (list(v) if isinstance(v, tuple) else v) for k2, v in plan.items()},
        "settings": {
            "backend": backend,
            "workers": workers,
            "pool_size": pool_size or workers,
            "retries": retries,
            "timeout_s": timeout,
            "warmup_s": warmup_s,
            "warmup_frac": warmup_frac,
        },
        "host": host_info(),
        "n_chunks": n,
        "chunks_done": k,
        "chunks_present": present,
        "chunks_missing": missing,
        "chunks_errored": errored,
        "bytes_fetched": int(nbytes),
        "bytes_expected_present": present * info.chunk_nbytes,
        "bytes_voxels": int(voxel_bytes),
        "t_start_unix": t_start_unix,
        "t_end_unix": t_end_unix,
        "wall_s": round(wall, 6),
        "gbps_total": round(nbytes / wall / 1e9, 6) if wall > 0 else None,
        "voxel_gbps_total": round(voxel_bytes / wall / 1e9, 6) if wall > 0 else None,
        "chunks_per_s_total": round(k / wall, 3) if wall > 0 else None,
        "steady": {
            "warmup_cut_s": round(cut, 6),
            "window_s": round(steady_window, 6),
            "bytes": steady_bytes,
            "chunks": int(steady_mask.sum()),
            "gbps": round(steady_bytes / steady_window / 1e9, 6) if steady_window > 0 else None,
            "chunks_per_s": round(int(steady_mask.sum()) / steady_window, 3) if steady_window > 0 else None,
        },
        "timeline_gbps": [round(float(v) / 1e9, 6) for v in timeline],
        "latency_ms": {
            "n": int(k),
            "p50": _pct(lat, 50),
            "p95": _pct(lat, 95),
            "p99": _pct(lat, 99),
            "mean": round(float(lat.mean()) * 1e3, 3) if k else None,
            "max": round(float(lat.max()) * 1e3, 3) if k else None,
        },
        "cpu_s": {"user": round(cpu_user, 4), "system": round(cpu_sys, 4), "total": round(cpu_user + cpu_sys, 4)},
        "cpu_util": round((cpu_user + cpu_sys) / wall, 4) if wall > 0 else None,
        "retries_total": int(retries_total),
        "checksum": ck.hex,
        "checksum_count": ck.count,
        "checksum_scheme": CHECKSUM_SCHEME,
        "subset_checksum": sub_ck.hex if subset_set is not None else None,
        "subset_count": sub_ck.count if subset_set is not None else None,
        "errors": errors,
    }
    return rec


# ----------------------------------------------------------------------------------------------
# Merge


def _ours(rec: dict) -> dict:
    if "runs" in rec:
        return rec["runs"]["ours"]
    return rec


def merge(records: Sequence[dict]) -> dict:
    """Combine bench records from shard workers (plain records or stream_bench outputs).

    Aggregate rate is total payload bytes over (latest end minus earliest start) of the wall-clock
    timestamps. The per-worker steady rates are also summed. Checksums of disjoint shards add, so
    the combined checksum equals that of one worker reading every chunk.
    """
    if not records:
        raise ValueError("no records to merge")
    rs = [_ours(r) for r in records]
    shards = [tuple(r.get("shard", (0, 1))) for r in rs]
    ns = {n for _, n in shards}
    shard_n = ns.pop() if len(ns) == 1 else None
    seen: dict[int, int] = {}
    for i, _ in shards:
        seen[i] = seen.get(i, 0) + 1
    missing_shards = sorted(set(range(shard_n)) - set(seen)) if shard_n else None
    dup = sorted(i for i, c in seen.items() if c > 1)
    ck = Checksum()
    for r in rs:
        ck = ck + Checksum.from_hex(r["checksum"], r.get("checksum_count", 0))
    total = sum(int(r["bytes_fetched"]) for r in rs)
    voxels = sum(int(r.get("bytes_voxels", 0)) for r in rs)
    t0 = min(float(r["t_start_unix"]) for r in rs)
    t1 = max(float(r["t_end_unix"]) for r in rs)
    span = t1 - t0
    steady = [r.get("steady", {}).get("gbps") for r in rs]
    controls = [rec.get("controls", {}).get("pass") for rec in records if "controls" in rec]
    out = {
        "schema": MERGE_SCHEMA,
        "n_records": len(rs),
        "urls": sorted({r["url"] for r in rs}),
        "plans_consistent": len({json.dumps({k: v for k, v in r.get("plan", {}).items() if k != "shard"}, sort_keys=True) for r in rs}) == 1,
        "shard_n": shard_n,
        "shards": sorted([list(s) for s in shards]),
        "missing_shards": missing_shards,
        "duplicate_shards": dup,
        "shards_complete": bool(shard_n) and not missing_shards and not dup,
        "n_chunks": sum(int(r["n_chunks"]) for r in rs),
        "chunks_present": sum(int(r["chunks_present"]) for r in rs),
        "chunks_missing": sum(int(r["chunks_missing"]) for r in rs),
        "chunks_errored": sum(int(r["chunks_errored"]) for r in rs),
        "bytes_fetched": total,
        "bytes_voxels": voxels,
        "t_start_unix": t0,
        "t_end_unix": t1,
        "span_s": round(span, 6),
        "gbps_aggregate": round(total / span / 1e9, 6) if span > 0 else None,
        "voxel_gbps_aggregate": round(voxels / span / 1e9, 6) if span > 0 else None,
        "gbps_steady_sum": round(sum(s for s in steady if s is not None), 6),
        "gbps_total_sum": round(sum(float(r.get("gbps_total") or 0) for r in rs), 6),
        "cpu_s_total": round(sum(float(r.get("cpu_s", {}).get("total", 0)) for r in rs), 4),
        "checksum": ck.hex,
        "checksum_count": ck.count,
        "controls_pass": (all(bool(c) for c in controls) if controls else None),
        # what a reader needs to trace the run without the per-worker records: retries, request concurrency, settings
        "retries_total": sum(max(0, int(r.get("retries_total") or 0)) for r in rs),
        "requests_in_flight": sum(int((r.get("settings") or {}).get("workers") or 0) for r in rs),
        "settings": sorted({json.dumps(r.get("settings") or {}, sort_keys=True) for r in rs}),
        "errors_kept_by_kind": _error_kinds(rs),   # a sample: each worker keeps at most max_errors_kept messages
    }
    return out


def _error_kinds(rs) -> dict:
    """Count the kept error messages by kind (the text before any URL or index), over every record."""
    kinds: dict = {}
    for r in rs:
        for e in r.get("errors") or []:
            msg = str(e.get("error") if isinstance(e, dict) else e)
            key = re.split(r"[,(]|url=", msg)[0].strip()[:80]
            kinds[key] = kinds.get(key, 0) + 1
    return dict(sorted(kinds.items(), key=lambda kv: -kv[1]))
