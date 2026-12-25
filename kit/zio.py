"""Lossless packing for large outputs: write compressed, read either form, check every round trip bit for bit.

Long runs write large files raw: rendered volumes as .npy, float TIFFs, large JSON. This module stores any file as
zstd (or xz) and lets code read it by its plain name, whichever form is on disk.

  python -m kit zio pack PATH... [--level 9] [--keep] [--min-bytes 1000000] [--min-ratio 1.1] [--json]
  python -m kit zio unpack PATH... [--keep] [--json]      PATH.zst (or a folder of them) back to PATH
  python -m kit zio cat PATH                              the original bytes of PATH or PATH.zst/.xz/.gz to stdout
  python -m kit zio verify PATH...                        decompress each PATH.zst and check its recorded sha256
  python -m kit zio scan DIR [--min-bytes 1000000] [--json]  large files stored raw, with a sampled zstd ratio
  python -m kit zio unpacked [--base REF] [FILE...]       added code lines that write large arrays raw
  python -m kit zio retiff PATH... [--dry-run] [--json]   float TIFFs (tifxyz) to deflate + float predictor, pixel-exact

Format. PATH.zst is the whole original file as one zstd stream, so `zstd -d PATH.zst` restores it without kit.
Beside it, PATH.zst.json (the row) records the original's name, bytes and sha256, the compressed bytes and the level.

What it replaces and removes. `pack` removes an original only after its .zst was flushed to disk, decompressed again
and matched by length and sha256, and after the original was hashed once more; on any mismatch the .zst is removed and
the original stays. A file that would not get min_ratio times smaller stays raw (already compressed data), and so does
everything inside a zarr or N5 store, whose readers take a missing chunk for an empty one. Do not pack a file that a
program still has open: what it writes after the last check is lost. `unpack` removes a compressed file only when its
row proves the result; a .gz, .xz or .zst that this tool did not make is left alone inside a folder, and kept beside
the result when it is named directly. No function replaces a file that is already there unless you pass overwrite=True.

In code:
  zio.save_npy("out/vol.npy", arr)             writes out/vol.npy.zst (+ .zst.json), checked bit-exact
  arr = zio.load_npy("out/vol.npy")            reads vol.npy, or vol.npy.zst/.xz/.gz when vol.npy is absent
  arr = zio.load_npy("out/vol.npy", mmap_mode="r")   decompresses once into a cache file and memory-maps it
  with zio.open_read("x.json") as fh: ...      a binary stream of the original bytes, whichever form is stored
  zio.pack(["out/"]) / zio.unpack(["out/"])     a folder in place, after the checks above
  tifffile.imwrite(p, a, **zio.tiff_kwargs(a))  deflate TIFF, lossless
  zarr ... compressor=zio.zarr_compressor()     numcodecs Blosc zstd with byte shuffle (zarr v2 stores)

Lossless only. Standard library at import time; zstandard (pip install zstandard) when a .zst is written or read,
numpy for the .npy helpers. codec="auto" uses xz (stdlib lzma, slower, also lossless) when zstandard is missing.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import gzip
import hashlib
import io
import json
import lzma
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

LEVEL = 9          # pack: offline, a little smaller than level 3 and slower
WRITE_LEVEL = 3    # save_npy inside a run: faster
MIN_BYTES = 1_000_000
MIN_RATIO = 1.1
SAMPLE = 8 << 20
CHUNK = 1 << 22
SIDECAR = ".json"  # PATH.zst -> PATH.zst.json
SUFFIXES = (".zst", ".xz", ".gz")
SKIP_EXT = (".zst", ".gz", ".tgz", ".bz2", ".xz", ".zip", ".7z", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4",
            ".webm", ".parquet", ".jp2", ".avif", ".pdf")
SKIP_NAMES = {".DS_Store"}
SKIP_DIRS = {".git", ".cache", "venv", ".venv", "__pycache__", "node_modules"}
CACHE_ENV = "KIT_ZIO_CACHE"


class ZioError(RuntimeError):
    pass


class RoundTripError(ZioError):
    """The decompressed bytes differ from the source; nothing was replaced."""


class InUseError(ZioError):
    """A name this module would write is taken; nothing was written."""


class _LeftRaw(Exception):
    """pack_file's reason to drop a compressed copy before it gets its name."""


def _zstd():
    try:
        import zstandard
    except ImportError as exc:
        raise ZioError("zstd needs the zstandard package (pip install zstandard)") from exc
    return zstandard


def _file_errors():
    """What reading, writing or decompressing one bad file can raise, for an except clause."""
    return (ZioError, OSError, EOFError, ValueError, ImportError, lzma.LZMAError, zlib.error,
            *((_zstd().ZstdError,) if have_zstd() else ()))


def have_zstd():
    try:
        _zstd()
    except ZioError:
        return False
    return True


def threads():
    """Worker threads for zstd: the cgroup CPU quota when there is one (os.cpu_count() reports the host's CPUs, not
    the container's share), else the CPU count, at most 16."""
    n = os.cpu_count() or 1
    try:
        quota, _, period = Path("/sys/fs/cgroup/cpu.max").read_text().strip().partition(" ")
        if quota != "max" and period:
            n = max(1, -(-int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    return max(1, min(16, n))


class _Hashing(io.RawIOBase):
    """A write-only stream that hashes and counts what passes through to an optional target."""

    def __init__(self, target=None):
        self.h, self.n, self.target = hashlib.sha256(), 0, target

    def writable(self):
        return True

    def write(self, b):
        b = memoryview(b).cast("B")
        self.h.update(b)
        self.n += len(b)
        if self.target is not None:
            self.target.write(b)
        return len(b)


def sha_stream(fh):
    h, n = hashlib.sha256(), 0
    for block in iter(lambda: fh.read(CHUNK), b""):
        h.update(block)
        n += len(block)
    return h.hexdigest(), n


def sha_file(path):
    with open(path, "rb") as fh:
        return sha_stream(fh)[0]


def _codec_of(path):
    s = str(path)
    for suf, name in ((".zst", "zstd"), (".xz", "xz"), (".gz", "gzip")):
        if s.endswith(suf):
            return name
    return "raw"


def _pick(codec):
    if codec == "auto":
        return "zstd" if have_zstd() else "xz"
    if codec not in ("zstd", "xz"):
        raise ZioError(f"codec {codec!r}: use zstd, xz or auto (lossless only)")
    return codec


def _suffix(codec):
    return {"zstd": ".zst", "xz": ".xz"}[codec]


def _part(dest):
    """An unused temporary name beside DEST, so nobody else's file is written over. A run that is killed can leave
    one behind; every command here skips names that end in .part."""
    return dest.with_name(f".{dest.name}.{os.getpid()}-{secrets.token_hex(4)}.part")


def _free(*paths):
    """Refuse a path that something already holds."""
    for p in paths:
        if os.path.lexists(p):
            raise InUseError(f"{p}: already exists; nothing written")


def _claim(path):
    """Make PATH as an empty file, which only one of several runs can do; InUseError for the others."""
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        raise InUseError(f"{path}: already exists; nothing written") from None


def _sync(path):
    """Flush a file's bytes to the disk."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sync_dir(folder):
    """Flush a folder's names to the disk, where the system can do that."""
    try:
        _sync(folder)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EACCES, errno.EISDIR, errno.EBADF):
            raise


def _give(part, dest):
    """Give the file PART the name DEST in one step, or raise InUseError when something has that name. A run killed at
    any point leaves DEST either absent or whole. Only where the file system has no hard links is DEST claimed as an
    empty file first and renamed over."""
    try:
        os.link(part, dest)
    except FileExistsError:
        raise InUseError(f"{dest}: already exists; nothing written") from None
    except OSError:
        _claim(dest)
        try:
            os.replace(part, dest)
        except BaseException:
            dest.unlink(missing_ok=True)                # the empty file made just above
            raise
        return
    part.unlink(missing_ok=True)


def _same(a, b):
    """Do two stat results describe one unchanged file?"""
    return (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns) == (b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns)


def _state(path, st):
    """Like _take, but it removes nothing: True when PATH is still the file that ST describes, None when it is gone,
    False when another file has the name."""
    try:
        return _same(path.stat(), st)
    except FileNotFoundError:
        return None


def _holds(path, st, sha):
    """True when PATH is still the file that ST describes, with the bytes of this sha256."""
    try:
        return _same(path.stat(), st) and sha_file(path) == sha
    except FileNotFoundError:
        return False


def _lift(path, st):
    """Move PATH to a hidden name beside it if it is still the file that ST describes, and return that name. None:
    PATH is gone. False: another file has the name now, and keeps it. The look comes again after the move, because
    another program can replace PATH between a look and any act on its name."""
    aside = _part(path)
    try:
        if not _same(path.stat(), st):
            return False
        os.rename(path, aside)
    except FileNotFoundError:
        return None
    if _same(aside.stat(), st):
        return aside
    _put_back(aside, path)
    return False


def _put_back(aside, path):
    """Give a file that _lift moved its name back. When that cannot be done, because a still newer file has the name or
    the disk refuses, nothing is removed: the file stays under the hidden name, which the error tells."""
    try:
        _give(aside, path)
    except (InUseError, OSError) as exc:
        raise ZioError(f"{path}: a file that had this name could not get it back ({exc}); it is now {aside}") from exc


def _take(path, st):
    """Remove PATH if it is still the file that ST describes: True. None when it is gone already, False when another
    file has the name, which stays."""
    aside = _lift(path, st)
    if aside:
        aside.unlink(missing_ok=True)
        return True
    return aside


def _publish(pairs, overwrite=False):
    """Give each PART of the (part, dest) pairs its name, all or none; the stat results of the files, which tell this
    run's files from others that get the same names later. Without overwrite a name in use is never replaced."""
    marks = [part.stat() for part, _ in pairs]
    made = []
    try:
        for (part, dest), st in zip(pairs, marks):
            if overwrite:
                os.replace(part, dest)
            else:
                _give(part, dest)
                made.append((dest, st))
    except BaseException:
        for dest, st in made:
            _take(dest, st)
        raise
    _sync_dir(pairs[0][1].parent)
    return marks


def _writer(fh, codec, level):
    """A writable stream that compresses into fh. Closing it does not close fh."""
    if codec == "zstd":
        z = _zstd()
        return z.ZstdCompressor(level=level, threads=threads(), write_checksum=True).stream_writer(fh, closefd=False)
    return lzma.LZMAFile(fh, "wb", preset=min(9, max(0, level)))


class _Frames(io.RawIOBase):
    """The decompressed bytes of every frame in a .zst, one after another. ZioError at the end when the last frame is
    not whole: zstandard's own stream reader just stops there."""

    OUT = 1 << 22        # about how much to decompress at a time

    def __init__(self, path):
        self.fh = None                                  # close() also runs when the next line fails
        self.path, self.ctx, self.fh = path, _zstd().ZstdDecompressor(), open(path, "rb")
        self.frame, self.rest, self.out, self.pos = None, b"", b"", 0
        self.take = 1 << 10     # compressed bytes a step: few at first, since long runs of one value expand hugely

    def readable(self):
        return True

    def readinto(self, b):
        while self.pos == len(self.out):
            data = self.rest[:self.take] or self.fh.read(self.take)
            self.rest = self.rest[self.take:]
            if not data:
                if self.frame is not None:
                    raise ZioError(f"{self.path}: cut off; its last frame is not whole")
                return 0
            if self.frame is None:
                self.frame = self.ctx.decompressobj()
            self.out, self.pos = self.frame.decompress(data), 0
            self.take = min(1 << 17, max(1 << 8, int(len(data) * min(4, self.OUT / max(1, len(self.out))))))
            if self.frame.eof:
                self.rest, self.frame = self.frame.unused_data + self.rest, None
        n = min(len(b), len(self.out) - self.pos)
        b[:n] = self.out[self.pos:self.pos + n]
        self.pos += n
        return n

    def read(self, n=-1):
        """N bytes, fewer only at the end; all of them without N."""
        if n is None or n < 0:
            return b"".join(iter(lambda: self.read(self.OUT), b""))
        out = bytearray(n)
        view, got = memoryview(out), 0
        while got < n:
            k = self.readinto(view[got:])
            if not k:
                break
            got += k
        return bytes(view[:got])

    def close(self):
        if self.fh:
            self.fh.close()
        super().close()


def _reader(path, codec=None):
    codec = codec or _codec_of(path)
    if codec != "raw" and os.path.getsize(path) == 0:
        raise ZioError(f"{path}: cut off; it is empty")
    if codec == "zstd":
        return _Frames(path)
    if codec == "xz":
        return lzma.open(path, "rb")
    if codec == "gzip":
        return gzip.open(path, "rb")
    return open(path, "rb")


def find(path):
    """The stored file for PATH: PATH itself when present, else PATH.zst, PATH.xz or PATH.gz."""
    p = Path(path)
    if p.is_file():
        return p
    for suf in SUFFIXES:
        q = p.with_name(p.name + suf)
        if q.is_file():
            return q
    raise FileNotFoundError(f"{p}: neither it nor {p.name}.zst/.xz/.gz exists")


def open_read(path):
    """A readable binary stream of the original bytes of PATH, whichever form is stored. Close it after use."""
    return _reader(find(path))


def read_bytes(path):
    with open_read(path) as fh:
        return fh.read()


def cat(path, out):
    """Write the original bytes of PATH to the binary stream OUT; raise at the end when they do not match the row."""
    p = Path(path)
    src = p if p.is_file() else find(p)
    row = _read_row(src) if _codec_of(src) != "raw" else None
    hw = _Hashing(out)
    with _reader(src) as fh:
        shutil.copyfileobj(fh, hw, CHUNK)
    if row:
        if (hw.h.hexdigest(), hw.n) != (row["sha256"], row["bytes"]):
            raise RoundTripError(f"{src}: decompressed bytes do not match the sha256 in {row_path(src).name}")


def read_json(path):
    return json.loads(read_bytes(path))


def row_path(zpath):
    return Path(str(zpath) + SIDECAR)


def _row(orig_name, n, sha, zbytes, level, codec):
    return {"path": orig_name, "bytes": n, "sha256": sha, "zst_bytes": zbytes, "level": level, "codec": codec,
            "made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": "kit zio"}


def _check(zpath, n, sha, codec=None):
    with _reader(zpath, codec) as fh:
        back_sha, back_n = sha_stream(fh)
    if (back_sha, back_n) != (sha, n):
        raise RoundTripError(f"{zpath}: decompressed {back_n} bytes sha {back_sha[:12]}, source {n} bytes sha "
                             f"{sha[:12]}")


def _finish(part, dest, n, sha, level, codec, orig_name, sidecar, like=None, overwrite=False, before=None):
    """Check PART, write its row beside it and give both their names; returns the row and the stat results of the new
    files. BEFORE gets the row just before that and may raise to stop it. PART is gone afterwards, whatever
    happens."""
    row_part = _part(row_path(dest))
    try:
        _sync(part)
        _check(part, n, sha, codec)
        row = _row(orig_name, n, sha, part.stat().st_size, level, codec)
        pairs = [(part, dest)]
        if sidecar:
            with open(row_part, "x") as fh:
                fh.write(json.dumps(row, indent=1, sort_keys=True) + "\n")
            _sync(row_part)
            pairs.append((row_part, row_path(dest)))
        if like is not None:
            for q, _ in pairs:
                shutil.copymode(like, q)      # a private file stays private when it is packed
        if before is not None:
            before(row)
        if overwrite:
            row_path(dest).unlink(missing_ok=True)       # an old row must not stand beside the new file
        return row, _publish(pairs, overwrite)
    finally:
        part.unlink(missing_ok=True)
        row_part.unlink(missing_ok=True)


def compress_file(src, dest=None, level=LEVEL, codec="zstd", sidecar=True, overwrite=False):
    """SRC to DEST (default SRC.zst or SRC.xz), checked by decompressing and comparing sha256 and length before DEST
    exists. SRC is left in place. Refuses a DEST or row that exists, unless overwrite. Without a sidecar an old row of
    DEST goes too. Returns the row."""
    return _compress(src, dest, level, codec, sidecar, overwrite)[0]


def _compress(src, dest, level, codec, sidecar, overwrite, before=None):
    src = Path(src)
    codec = _pick(codec)
    dest = Path(dest) if dest else src.with_name(src.name + _suffix(codec))
    if not overwrite:
        _free(dest, *([row_path(dest)] if sidecar else []))
    part = _part(dest)
    try:
        with open(src, "rb") as i, open(part, "xb") as o:
            hw = _Hashing()
            w = _writer(o, codec, level)
            for block in iter(lambda: i.read(CHUNK), b""):
                hw.write(block)
                w.write(block)
            w.close()
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return _finish(part, dest, hw.n, hw.h.hexdigest(), level, codec, src.name, sidecar, src, overwrite, before)


def _is_row(row):
    return (isinstance(row, dict) and row.get("by") == "kit zio" and isinstance(row.get("sha256"), str)
            and isinstance(row.get("bytes"), int))


def _peek_row(zpath):
    """The row this module wrote beside ZPATH, which names the original's bytes and sha256; None for anything else."""
    try:
        row = json.loads(row_path(zpath).read_text())
    except (OSError, ValueError):
        return None
    return row if _is_row(row) else None


def _read_row(zpath):
    """The row beside ZPATH, or None when there is no such file; ZioError when the file there is not a row."""
    rp = row_path(zpath)
    if not rp.is_file():
        return None
    row = _peek_row(zpath)
    if row is None:
        raise ZioError(f"{rp}: is not a row of kit zio, so {Path(zpath).name} cannot be checked against it")
    return row


def decompress_file(src, dest=None, overwrite=False):
    """SRC.zst/.xz/.gz to DEST (default SRC without the suffix), checked against the row's sha256 when there is a
    row. SRC is left in place. Refuses a DEST that exists, unless overwrite. Returns DEST."""
    return _decompress(src, dest, overwrite)[0]


def _decompress(src, dest=None, overwrite=False):
    """decompress_file, which returns DEST and the stat result of the file made."""
    src = Path(src)
    if _codec_of(src) == "raw":
        raise ZioError(f"{src}: not a .zst, .xz or .gz file")
    dest = Path(dest) if dest else src.with_name(src.name.rsplit(".", 1)[0])
    if not overwrite:
        _free(dest)
    row = _read_row(src)
    part = _part(dest)
    try:
        with _reader(src) as i, open(part, "xb") as o:
            hw = _Hashing(o)
            shutil.copyfileobj(i, hw, CHUNK)
        if row and (hw.h.hexdigest(), hw.n) != (row["sha256"], row["bytes"]):
            raise RoundTripError(f"{src}: decompressed bytes do not match the sha256 in {row_path(src).name}")
        shutil.copymode(src, part)
        _sync(part)
        return dest, _publish([(part, dest)], overwrite)[0]
    finally:
        part.unlink(missing_ok=True)


def ratio_sample(path, level=3, sample=SAMPLE, parts=8):
    """Compressed ratio of SAMPLE bytes taken as PARTS slices spread evenly through the file, at a fast level: the
    cheap test before a full pack. One slice from the start misleads: a mesh or a render can open with megabytes of
    padding that compress far better than the rest."""
    size = Path(path).stat().st_size
    if size == 0:
        return 1.0
    step = max(1, sample // parts)
    starts = [0] if size <= sample else [int(i * (size - step) / (parts - 1)) for i in range(parts)]
    comp = _zstd().ZstdCompressor(level=level) if have_zstd() else None
    raw = packed = 0
    with open(path, "rb") as fh:
        for s0 in starts:
            fh.seek(s0)
            data = fh.read(sample if size <= sample else step)
            raw += len(data)
            packed += len(comp.compress(data) if comp else lzma.compress(data, preset=1))
    return raw / max(1, packed)


STORE_FILES = (".zarray", ".zgroup", ".zattrs", ".zmetadata", "zarr.json", "attributes.json")
STORE_NAMES = (".zarr", ".n5")


def in_store(path):
    """True for a file inside a zarr or N5 store: a parent folder, as written or behind links, has a store's name or
    holds one of its header files. A packed chunk is gone from the store under its own name, and a reader then
    returns fill values, usually zeros, with no error."""
    folders = {d for q in (os.path.abspath(path), os.path.realpath(path)) for d in Path(q).parents}
    return any(d.name.lower().endswith(STORE_NAMES) or any(os.path.isfile(d / n) for n in STORE_FILES) for d in folders)


def _skip_reason(p, min_bytes):
    if p.name in SKIP_NAMES or p.name.endswith((".part", ".zst.json", ".xz.json", ".gz.json")):
        return "kit file"
    if p.name.lower().endswith(SKIP_EXT):
        return "compressed format"
    if p.is_symlink():
        return "symlink"
    if p.stat().st_size < min_bytes:
        return "small"
    if in_store(p):
        return "inside a zarr or N5 store, which would read it as empty"
    return None


def walk(paths):
    """Files under each path (a file or a folder), skipping caches, venvs and git folders, sorted; each file once,
    even when it is named twice. ZioError for a folder that cannot be read, which would be left out in silence."""
    def unreadable(exc):
        raise ZioError(f"{exc.filename}: cannot be read ({exc.strerror}); nothing was done") from exc

    out = []
    for path in paths:
        p = Path(path)
        if p.is_file():
            out.append(p)
            continue
        if not p.is_dir():
            raise ZioError(f"{p}: no such file or folder")
        for dirpath, dirs, names in os.walk(p, onerror=unreadable):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            out += [Path(dirpath) / n for n in sorted(names)]
    once = {}
    for p in out:
        once.setdefault((os.path.realpath(p.parent), p.name), p)
    return list(once.values())


def _need_ratio(min_ratio):
    if not (math.isfinite(min_ratio) and min_ratio > 0):
        raise ZioError(f"min ratio {min_ratio}: give a number above 0")


def _drop(p, sha):
    """Remove P if it still holds the bytes with this sha256: True. None when it is gone already, False when it holds
    others."""
    try:
        st = p.stat()
        if sha_file(p) != sha:
            return False
    except FileNotFoundError:
        return None
    return _take(p, st)


def pack_file(path, level=LEVEL, keep=False, min_bytes=MIN_BYTES, min_ratio=MIN_RATIO, codec="zstd"):
    """PATH to PATH.zst in place, checked bit-exact, original removed unless keep. Returns a row with status packed
    or skipped (and why)."""
    p = Path(path)
    changed = "changed while it was packed (a writer is still on it)"

    def skipped(why):
        return {"path": str(p), "status": "skipped", "why": why}

    _need_ratio(min_ratio)
    codec = _pick(codec)
    dest = p.with_name(p.name + _suffix(codec))
    try:
        why = _skip_reason(p, min_bytes)
        if why:
            return skipped(why)
        est = ratio_sample(p)
        if est < min_ratio:
            return skipped(f"sample ratio {est:.2f} under {min_ratio}")
        for q in (dest, row_path(dest)):
            if os.path.lexists(q):
                return skipped(f"{q.name} already exists")
        st = p.stat()

        def before(row):                     # the last look before the copy gets its name
            if not _same(p.stat(), st) or row["bytes"] != st.st_size:
                raise _LeftRaw(changed)
            if row["bytes"] < min_ratio * row["zst_bytes"]:
                raise _LeftRaw(f"ratio {row['bytes'] / row['zst_bytes']:.2f} under {min_ratio}")

        row, marks = _compress(p, dest, level, codec, True, False, before)
    except _LeftRaw as exc:
        return skipped(str(exc))
    except InUseError as exc:                # another run was faster
        return skipped(str(exc))
    except FileNotFoundError:
        if os.path.lexists(p):
            raise
        return skipped("gone while it was packed (another run may have packed it)")
    if not os.path.lexists(dest):
        _take(row_path(dest), marks[1])
        return skipped(f"{dest.name} was removed by another program meanwhile")
    if not keep and _drop(p, row["sha256"]) is False:
        for q, mark in zip((dest, row_path(dest)), marks):
            _take(q, mark)                   # only what this run made: the original is still there
        return skipped(changed)
    return dict(row, path=str(p), zst=str(dest), status="packed", ratio=round(row["bytes"] / row["zst_bytes"], 3))


def _failed(p, exc):
    return {"path": str(p), "status": "failed", "why": " ".join(str(exc).split()) or type(exc).__name__}


def pack(paths, level=LEVEL, keep=False, min_bytes=MIN_BYTES, min_ratio=MIN_RATIO, codec="zstd", say=None):
    """pack_file for every raw file under PATHS. A file that cannot be packed gets a row with status failed, stays as
    it was, and the others go on."""
    _need_ratio(min_ratio)
    if _pick(codec) == "zstd":
        _zstd()                              # one clear error when the package is missing, not one per file
    rows = []
    for p in walk(paths):
        if _codec_of(p) != "raw" or p.name.endswith(".part"):
            continue
        try:
            row = pack_file(p, level, keep, min_bytes, min_ratio, codec)
        except _file_errors() as exc:
            row = _failed(p, exc)
        rows.append(row)
        if say and row["status"] == "packed":
            say(f"packed {p} {row['bytes'] / 1e6:.1f} MB -> {row['zst_bytes'] / 1e6:.1f} MB ({row['ratio']}x)")
    return rows


def unpack(paths, keep=False, say=None, overwrite=False):
    """Every file this module packed under paths back to PATH, checked against its row; the compressed copy and its
    row are removed unless keep. An existing PATH is skipped (and reported), or replaced with overwrite. A .zst, .xz
    or .gz without a row of ours is somebody else's: skipped inside a folder, and when named directly it is unpacked
    but always kept, because nothing proves the result. A damaged file gets a row with status failed, and the others
    go on."""
    rows = []
    named = {Path(x) for x in paths}
    for p in walk(paths):
        if _codec_of(p) == "raw":
            continue
        dest, rp = p.with_name(p.name.rsplit(".", 1)[0]), row_path(p)
        try:
            seen, seen_row = p.stat(), rp.stat() if rp.is_file() else None      # before the first byte is read
            row = _peek_row(p) if seen_row else None
            ours = row is not None
            if not ours and p not in named:
                rows.append({"path": str(p), "status": "skipped", "why": "no row: not packed by kit zio"})
                continue
            if os.path.lexists(dest) and not overwrite:
                rows.append({"path": str(p), "status": "skipped", "why": f"{dest.name} exists"})
                continue
            kept = keep or not ours
            _, mine = _decompress(p, dest, overwrite)
            # from here on only the very files seen above are removed: a new array may have been saved meanwhile
            try:
                whole = kept or _holds(dest, mine, row["sha256"])
                kept = kept or not whole                 # somebody wrote to the result: the packed copy stays
                took = _state(p, seen) if kept else _take(p, seen)
                # gone, and packed in another way: a save with another codec replaced it
                if took is False or took is None and any(os.path.exists(f"{dest}{suf}") for suf in SUFFIXES):
                    raise ZioError(f"{p}: replaced by another program meanwhile; left packed")
                if not whole and not os.path.lexists(dest):
                    raise ZioError(f"{dest}: removed by another program meanwhile; {p.name} stays")
            except ZioError:
                _take(dest, mine)                        # the old array must not hide the new one
                raise
            if not kept:
                _take(rp, seen_row)
            rows.append({"path": str(dest), "status": "unpacked", "bytes": mine.st_size, "kept": kept})
        except InUseError:
            rows.append({"path": str(p), "status": "skipped", "why": f"{dest.name} exists"})
            continue
        except _file_errors() as exc:
            rows.append(_failed(p, exc))
            continue
        if say:
            say(f"unpacked {dest}")
    return rows


def verify(paths):
    """(path, ok, message) for each compressed file: decompressed length and sha256 against its row."""
    out = []
    for p in walk(paths):
        if _codec_of(p) == "raw":
            continue
        try:
            row = _read_row(p)
            if row is None:
                out.append((str(p), False, "no row to check it against"))
                continue
            _check(p, row["bytes"], row["sha256"])
            out.append((str(p), True, "ok"))
        except _file_errors() as exc:  # a corrupt frame raises from the decompressor
            out.append((str(p), False, str(exc)[:200]))
    return out


def scan(root, min_bytes=MIN_BYTES, sample=SAMPLE):
    """Large files under root stored raw: path, bytes, sampled ratio and the estimated saving, largest saving first."""
    rows = []
    for p in walk([root]):
        if _codec_of(p) != "raw" or _skip_reason(p, min_bytes):
            continue
        r = ratio_sample(p, sample=sample)
        size = p.stat().st_size
        rows.append({"path": str(p), "bytes": size, "ratio": round(r, 2), "saving": int(size - size / r)})
    return sorted(rows, key=lambda x: -x["saving"])


# ---------------------------------------------------------------- numpy

def save_npy(path, arr, codec="zstd", level=WRITE_LEVEL, sidecar=True, overwrite=False):
    """Store arr as PATH (.npy bytes) compressed: PATH.zst (or PATH.xz), checked bit-exact before it is renamed
    into place. codec raw writes a plain PATH. Refuses when PATH is already stored in any form (PATH, .zst, .xz, .gz),
    since a reader takes PATH first and would get the old array; overwrite=True replaces every form of it that was
    there, but not one that another save has just written. Returns the row (sha256 is of the .npy bytes)."""
    import numpy as np
    p = Path(path)
    codec = codec if codec == "raw" else _pick(codec)
    dest = p if codec == "raw" else p.with_name(p.name + _suffix(codec))
    forms = [p] + [p.with_name(p.name + suf) for suf in SUFFIXES]
    if not overwrite:
        _free(*forms, *([row_path(dest)] if sidecar and codec != "raw" else []))
    part = _part(dest)
    old, old_sha = {}, set()

    def before(_row):
        """Just before the new file gets its name: which files are the old array."""
        for q in forms if overwrite else ():
            row = _peek_row(q)
            if q != p and row:
                old_sha.add(row["sha256"])
        for q in forms if overwrite else ():
            for f in (q, row_path(q)) if q != p else (q,):
                try:
                    old[f] = f.stat()
                except FileNotFoundError:
                    pass

    try:
        with open(part, "xb") as o:
            w = o if codec == "raw" else _writer(o, codec, level)
            hw = _Hashing(w)
            np.lib.format.write_array(hw, np.asanyarray(arr), allow_pickle=False)
            if codec != "raw":
                w.close()
        if codec == "raw":
            _sync(part)
            before(None)
            _publish([(part, dest)], overwrite)
            row = {"path": p.name, "bytes": hw.n, "sha256": hw.h.hexdigest(), "codec": "raw"}
        else:
            row, _ = _finish(part, dest, hw.n, hw.h.hexdigest(), level, codec, p.name, sidecar, None, overwrite, before)
    finally:
        part.unlink(missing_ok=True)
    for f, st in old.items():                 # with overwrite only: the older forms of this same array
        if f not in (dest, row_path(dest)):
            _take(f, st)
    if old_sha and dest != p:
        with contextlib.suppress(FileNotFoundError):  # an unpack may have just written the old array to PATH
            st = p.stat()
            if sha_file(p) in old_sha:
                _take(p, st)
    return row


def _cache_dir(cache=None):
    """The cache folder. The default lies in the shared temp folder, so it is one per user, closed to others, and
    refused when somebody else owns it."""
    given = cache or os.environ.get(CACHE_ENV)
    uid = getattr(os, "getuid", lambda: 0)()
    d = Path(given) if given else Path(tempfile.gettempdir()) / f"kit-zio-cache-{uid}"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not given and hasattr(os, "getuid") and (d.is_symlink() or d.stat().st_uid != uid):
        raise ZioError(f"{d}: belongs to another user; set {CACHE_ENV} to a folder of your own")
    return d


def materialize(path, dest=None, cache=None):
    """A plain file with PATH's original bytes: PATH itself when stored raw, else decompressed once to DEST, which
    must not exist yet (default a cache file keyed by the compressed file's path, size and mtime, under KIT_ZIO_CACHE
    or the temp folder)."""
    src = find(path)
    if _codec_of(src) == "raw":
        return src
    if dest is None:
        st = src.stat()
        key = hashlib.sha256(f"{src.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]
        dest = _cache_dir(cache) / f"{key}-{src.name.rsplit('.', 1)[0]}"
        if dest.is_file():
            return dest
        return decompress_file(src, dest, overwrite=True)      # another process may have just made the same file
    return decompress_file(src, dest)


def load_npy(path, mmap_mode=None, cache=None):
    """The array stored at PATH (.npy) or PATH.zst/.xz/.gz. With mmap_mode a compressed file is decompressed once
    into the cache (materialize) and memory-mapped; without, it streams straight into memory."""
    import numpy as np
    src = find(path)
    if _codec_of(src) == "raw":
        return np.load(src, mmap_mode=mmap_mode, allow_pickle=False)
    if mmap_mode:
        return np.load(materialize(src, cache=cache), mmap_mode=mmap_mode, allow_pickle=False)
    with _reader(src) as fh:
        return np.lib.format.read_array(fh, allow_pickle=False)


# ---------------------------------------------------------------- other formats

def tiff_kwargs(arr=None):
    """tifffile.imwrite keywords for lossless deflate (zlib) TIFF. With ARR given and floating point, adds the TIFF
    floating-point predictor (3), which usually stores smooth coordinates smaller than plain zlib. Without the
    predictor nearly every TIFF reader opens the file; with it, check your reader first (tifffile needs the
    imagecodecs package to read or write it)."""
    kw = {"compression": "zlib"}
    if arr is not None and getattr(getattr(arr, "dtype", None), "kind", "") == "f":
        kw["predictor"] = 3
    return kw


# Tags that describe how the pixels are stored: tifffile writes its own. Any other tag would be lost in a rewrite.
LAYOUT_TAGS = {256, 257, 258, 259, 273, 277, 278, 279, 284, 317, 322, 323, 324, 325, 339}
# Tags with a meaning of their own, and the one value that says nothing special: a full image (254, 255), black is
# zero (262), bits in the usual order (266), the first row on top (274), no resolution (296).
NEUTRAL_TAGS = {254: 0, 255: 1, 262: 1, 266: 1, 274: 1, 296: 1}


def _other_tags(page):
    """The names of tags a rewrite would drop, leaving out tifffile's own defaults and a neutral resolution."""
    out = []
    for t in page.tags.values():
        v = t.value
        if (t.code in LAYOUT_TAGS or t.code in (282, 283) and tuple(v) == (1, 1)
                or t.code in NEUTRAL_TAGS and v == NEUTRAL_TAGS[t.code]
                or t.code == 305 and str(v).startswith("tifffile")
                or t.code == 270 and re.fullmatch(r'\{"shape": \[[\d, ]*\]\}', str(v))):
            continue
        out.append(t.name)
    return sorted(out)


def _tif_plain(path):
    """(array, compression code, predictor code, other tags) of a single-page TIFF, or None for any other file."""
    import tifffile
    try:
        tf = tifffile.TiffFile(str(path))
    except tifffile.TiffFileError:
        return None
    with tf:
        if len(tf.pages) != 1 or tf.series and len(tf.series) != 1:
            return None
        pg = tf.pages[0]
        return pg.asarray(), int(pg.compression), int(getattr(pg, "predictor", 1) or 1), _other_tags(pg)


def retiff(path, min_ratio=1.05, dry_run=False):
    """Rewrite one float TIFF (a tifxyz x.tif, y.tif or z.tif, or any float32 or float64 image) as deflate with
    the floating-point predictor, in place, when that is at least MIN_RATIO times smaller. Lossless: the new file is
    read back and its pixels compared byte for byte (shape, dtype and every bit, NaN payloads included) before it
    replaces the original; on any mismatch the original stays. Left alone: integer images, multi-page files, files
    already stored with predictor 3, symlinks, and files with tags a rewrite would drop (a description, a resolution,
    georeferencing). The file's bytes and sha256 change even though its pixels do not, so never run it on a file whose
    hash is recorded somewhere. Returns a row."""
    import numpy as np
    import tifffile
    try:
        import imagecodecs  # noqa: F401
    except ImportError as exc:
        raise ZioError("retiff needs the imagecodecs package (pip install imagecodecs)") from exc
    _need_ratio(min_ratio)
    path = Path(path)
    row = {"path": str(path), "bytes": path.stat().st_size, "status": "skipped"}
    if path.is_symlink():
        row["why"] = "symlink"
        return row
    st, sha = path.stat(), sha_file(path)
    got = _tif_plain(path)
    if got is None:
        row["why"] = "not a single-page TIFF"
        return row
    a, comp, pred, tags = got
    row.update(dtype=str(a.dtype), compression=comp, predictor=pred)
    if a.dtype.kind != "f":
        row["why"] = "not floating point"
        return row
    if pred == 3:
        row["why"] = "already has the floating-point predictor"
        return row
    if tags:
        row["why"] = "a rewrite would drop its tags: " + ", ".join(tags)
        return row
    part = _part(path)
    try:
        tifffile.imwrite(str(part), np.ascontiguousarray(a), **tiff_kwargs(a))
        b = tifffile.imread(str(part))
        if b.shape != a.shape or b.dtype != a.dtype or not np.array_equal(
                np.ascontiguousarray(a).view(np.uint8), np.ascontiguousarray(b).view(np.uint8)):
            raise ZioError(f"{path}: the rewritten TIFF does not read back bit for bit; original kept")
        new = part.stat().st_size
        row["new_bytes"] = new
        row["ratio"] = round(row["bytes"] / max(1, new), 3)
        if row["bytes"] < min_ratio * new:
            row["why"] = f"ratio {row['ratio']} under {min_ratio}"
            return row
        if dry_run:
            row["status"] = "would rewrite"
            return row
        shutil.copymode(path, part)
        _sync(part)
        if sha_file(path) != sha:
            raise ZioError(f"{path}: changed while it was being rewritten; original kept")
        aside = _lift(path, st)              # not a plain replace: a newer file may have come since the line above
        if not aside:
            raise ZioError(f"{path}: changed while it was being rewritten; original kept")
        try:
            _give(part, path)
        except BaseException:
            _put_back(aside, path)
            raise
        aside.unlink(missing_ok=True)
        _sync_dir(path.parent)
        row["status"] = "rewritten"
        return row
    finally:
        part.unlink(missing_ok=True)


def retiff_tree(paths, min_ratio=1.05, dry_run=False, say=None):
    """retiff every .tif and .tiff under PATHS (files or folders). One that cannot be read or rewritten gets a row
    with status failed and stays as it was, and the others go on."""
    rows = []
    for p in walk(paths):
        if p.suffix.lower() not in (".tif", ".tiff"):
            continue
        try:
            rows.append(retiff(p, min_ratio, dry_run))
        except (*_file_errors(), LookupError, TypeError, RuntimeError) as exc:      # tifffile raises many kinds
            rows.append(_failed(p, exc))
            continue
        if say:
            r = rows[-1]
            say(f"{r['status']:13s} {r.get('ratio', ''):>6} {p}" + (f"  ({r['why']})" if "why" in r else ""))
    return rows


def zarr_compressor(clevel=5):
    """A numcodecs Blosc zstd compressor with byte shuffle for zarr v2 arrays (lossless)."""
    from numcodecs import Blosc
    return Blosc(cname="zstd", clevel=clevel, shuffle=Blosc.SHUFFLE)


# ---------------------------------------------------------------- unpacked

UNPACKED_SKIP = ("tests/", "docs/")
RAW_WRITES = (
    (re.compile(r"\bnp\.savez\("), "np.savez stores arrays raw: np.savez_compressed, or zio.save_npy per array"),
    (re.compile(r"\bnp\.save\("), "np.save of a large array: zio.save_npy (zstd, read back with zio.load_npy)"),
    (re.compile(r"\.tofile\("), "tofile writes raw bytes: zio.save_npy, or zio.pack the output folder"),
    (re.compile(r"compressors?\s*=\s*None"), "a zarr array without a compressor: zio.zarr_compressor()"),
)
TIFF_WRITE = re.compile(r"\b(?:tifffile\.)?imwrite\(")
UNPACKED_OK = re.compile(r"#\s*(?:zio|raw)\s*:\s*ok|noqa:\s*zio", re.I)


def unpacked_lines(path, lines):
    """(path, line, why) for each line that writes a large output raw. A line may say why with '# zio: ok'."""
    out = []
    if path.startswith(UNPACKED_SKIP) or not path.endswith(".py"):
        return out
    for ln in lines:
        if UNPACKED_OK.search(ln) or ln.lstrip().startswith("#"):
            continue
        for rx, why in RAW_WRITES:
            if rx.search(ln):
                out.append((path, ln.strip(), why))
                break
        else:
            if TIFF_WRITE.search(ln) and "compress" not in ln and "tiff_kwargs" not in ln and "cv2" not in ln and "iio" not in ln:
                out.append((path, ln.strip(), "an uncompressed TIFF: add **zio.tiff_kwargs() (deflate, lossless)"))
    return out


def unpacked_input(root=".", base="origin/main", files=None):
    """{path: lines} that `unpacked` judges: the .py lines this branch adds against BASE (untracked files whole), or
    FILES whole. Files that unpacked_lines leaves out (not Python, or under UNPACKED_SKIP) are left out here too."""
    root, added = Path(root), {}
    if files:
        added = {str(f): Path(root, f).read_text("utf-8", "replace").splitlines() for f in files}
    else:
        def git(*a):
            return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)

        mb = git("merge-base", base, "HEAD")
        if mb.returncode != 0:
            raise ZioError(f"git finds no merge base with {base}; nothing was checked (give --base REF or the files)")
        d = git("diff", "-U0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/",
                mb.stdout.strip(), "--", "*.py")
        u = git("ls-files", "--others", "--exclude-standard", "--", "*.py")
        if d.returncode or u.returncode:
            raise ZioError(f"git diff failed; nothing was checked: {(d.stderr + u.stderr).strip()[:200]}")
        path = None
        for line in d.stdout.splitlines():
            if line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else None
            elif line.startswith("+") and path:
                added.setdefault(path, []).append(line[1:])
        for rel in u.stdout.splitlines():
            added[rel] = (root / rel).read_text("utf-8", "replace").splitlines()
    return {p: v for p, v in sorted(added.items()) if p.endswith(".py") and not p.startswith(UNPACKED_SKIP)}


def unpacked(root=".", base="origin/main", files=None):
    """Raw writes on lines this branch adds against BASE (untracked .py files whole), or in FILES whole. The rules
    read text, one line at a time, so they miss a call split over lines and may flag a small array. An empty list can
    also mean that there was nothing to judge: see unpacked_input."""
    return [hit for p, lines in unpacked_input(root, base, files).items() for hit in unpacked_lines(p, lines)]


# ---------------------------------------------------------------- CLI

def _gb(b):
    return f"{b / 1e9:.2f} GB" if b >= 1e8 else f"{b / 1e6:.1f} MB"


def _ratio(text):
    v = float(text)
    if not (math.isfinite(v) and v > 0):
        raise argparse.ArgumentTypeError(f"{text}: give a number above 0")
    return v


def _tell_failed(rows):
    """Name the failed rows on stderr; the exit code for them."""
    bad = [r for r in rows if r["status"] == "failed"]
    for row in bad:
        print(f"zio: {row['path']}: failed: {row['why']}", file=sys.stderr)
    return 2 if bad else 0


def add_arguments(ap):
    sub = ap.add_subparsers(dest="zio_cmd", required=True)
    p = sub.add_parser("pack", help="compress files or folders in place (zstd), checked bit-exact")
    p.add_argument("paths", nargs="+")
    p.add_argument("--level", type=int, default=LEVEL)
    p.add_argument("--keep", action="store_true", help="keep the originals beside the .zst")
    p.add_argument("--min-bytes", type=int, default=MIN_BYTES)
    p.add_argument("--min-ratio", type=_ratio, default=MIN_RATIO)
    p.add_argument("--codec", default="zstd", choices=("zstd", "xz", "auto"))
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("unpack", help="PATH.zst/.xz/.gz (or folders of them) back to PATH")
    p.add_argument("paths", nargs="+")
    p.add_argument("--keep", action="store_true", help="keep the compressed copies (one this tool did not make is always kept)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("cat", help="the original bytes of PATH (or PATH.zst/.xz/.gz) to stdout")
    p.add_argument("path")
    p = sub.add_parser("verify", help="decompress each .zst and check the sha256 its row records")
    p.add_argument("paths", nargs="+")
    p = sub.add_parser("scan", help="large files stored raw, with a sampled ratio and the saving")
    p.add_argument("root")
    p.add_argument("--min-bytes", type=int, default=MIN_BYTES)
    p.add_argument("--top", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("retiff", help="float TIFFs (tifxyz) to deflate with the float predictor, pixel-exact, in place")
    p.add_argument("paths", nargs="+")
    p.add_argument("--min-ratio", type=_ratio, default=1.05)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("unpacked", help="added code lines that write large outputs raw")
    p.add_argument("files", nargs="*")
    p.add_argument("--base", default="origin/main", help="check the lines added since the merge base with this ref")
    p.add_argument("--json", action="store_true")
    return ap


def run(a):
    try:
        if a.zio_cmd == "pack":
            rows = pack(a.paths, a.level, a.keep, a.min_bytes, a.min_ratio, a.codec,
                        say=None if a.json else print)
            done = [r for r in rows if r["status"] == "packed"]
            if a.json:
                print(json.dumps(rows, indent=1))
            else:
                before, after = sum(r["bytes"] for r in done), sum(r["zst_bytes"] for r in done)
                print(f"{len(done)} packed, {len(rows) - len(done)} left raw; {_gb(before)} -> {_gb(after)}")
            return _tell_failed(rows)
        if a.zio_cmd == "unpack":
            rows = unpack(a.paths, a.keep, say=None if a.json else print)
            if a.json:
                print(json.dumps(rows, indent=1))
            else:
                print(f"{sum(r['status'] == 'unpacked' for r in rows)} unpacked, "
                      f"{sum(r['status'] != 'unpacked' for r in rows)} skipped or failed")
            return _tell_failed(rows)
        if a.zio_cmd == "cat":
            cat(a.path, sys.stdout.buffer)
            return 0
        if a.zio_cmd == "verify":
            res = verify(a.paths)
            for p, ok, msg in res:
                print(f"{'ok  ' if ok else 'FAIL'} {p} {'' if ok else msg}".rstrip())
            if not res:
                raise ZioError("no compressed file there; nothing was verified")
            return 0 if all(ok for _, ok, _ in res) else 1
        if a.zio_cmd == "scan":
            rows = scan(a.root, a.min_bytes)
            if a.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows[:a.top]:
                    print(f"{_gb(r['bytes']):>10}  {r['ratio']:5.2f}x  saves {_gb(r['saving']):>10}  {r['path']}")
                print(f"{len(rows)} raw files, {_gb(sum(r['bytes'] for r in rows))}; "
                      f"{'zstd' if have_zstd() else 'xz (zstandard is not installed)'} would save about "
                      f"{_gb(sum(r['saving'] for r in rows))} (sampled ratio)")
            return 0
        if a.zio_cmd == "retiff":
            rows = retiff_tree(a.paths, a.min_ratio, a.dry_run, say=None if a.json else print)
            if a.json:
                print(json.dumps(rows, indent=1))
            else:
                done = [r for r in rows if r["status"] in ("rewritten", "would rewrite")]
                print(f"{len(done)} {'would be ' if a.dry_run else ''}rewritten, {len(rows) - len(done)} left; "
                      f"{_gb(sum(r['bytes'] for r in done))} -> {_gb(sum(r['new_bytes'] for r in done))}")
            return _tell_failed(rows)
        if a.zio_cmd == "unpacked":
            found = unpacked_input(".", a.base, a.files or None)
            judged = sum(len(v) for v in found.values())
            hits = [h for p, lines in found.items() for h in unpacked_lines(p, lines)]
            if a.json:
                print(json.dumps([{"path": p, "line": ln, "why": w} for p, ln, w in hits], indent=1))
            else:
                for p, ln, w in hits:
                    print(f"{p}: {ln[:100]}  ({w})")
                print(f"{len(hits)} raw write(s) in {judged} line(s) of {len(found)} file(s)")
            if not judged:
                raise ZioError("no added Python line outside tests/ and docs/; nothing was checked")
            return 1 if hits else 0
    except _file_errors() as exc:
        print(f"zio: {exc}", file=sys.stderr)
        return 2
    return 2


def main(argv=None):
    ap = add_arguments(argparse.ArgumentParser(prog="python -m kit zio", description=__doc__.split("\n")[0]))
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
