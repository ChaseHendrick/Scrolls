"""Read and write TIFF images and write PNG previews with the standard library: the image part of kit.flatcheck,
and the check, shared with kit.onsheet, that an output does not replace an input.

  read_tiff    TIFF and BigTIFF, one page: 8, 16 or 32-bit integer or 32/64-bit float samples, one per pixel; strips
               or tiles; no compression, LZW, deflate or PackBits; the horizontal predictor (on float samples too)
               and the floating-point predictor
  write_tiff   one uncompressed page
  png_bytes    8-bit grey or RGB PNG
"""

import array
import itertools
import os
import struct
import sys
import zlib
from pathlib import Path

KINDS = {  # kind: (array typecode, bytes per sample)
    "u8": ("B", 1), "i8": ("b", 1), "u16": ("H", 2), "i16": ("h", 2),
    "u32": ("I", 4), "i32": ("i", 4), "f32": ("f", 4), "f64": ("d", 8),
}
LITTLE = sys.byteorder == "little"


class IOFormatError(ValueError):
    """A layout this reader does not know; another reader may."""


class DamagedError(ValueError):
    """A file whose own numbers do not fit it (cut, or made to use up memory): no reader should be tried on it."""


MAX_SAMPLES = 400_000_000           # samples of one image or one tile


class Raster:
    """An h x w image in row-major order; `data` is an array.array (or bytes for u8)."""

    __slots__ = ("h", "w", "kind", "data")

    def __init__(self, h, w, kind, data):
        if len(data) != h * w:
            raise IOFormatError(f"raster {h}x{w} given {len(data)} samples")
        self.h, self.w, self.kind, self.data = h, w, kind, data

    def at(self, r, c):
        return self.data[r * self.w + c]

    def row(self, r):
        return self.data[r * self.w:(r + 1) * self.w]

    def floats(self):
        return as_floats(self.data)


def as_floats(data):
    """Samples as a float32 array.array. Bytes are 8-bit samples (0 to 255), never raw float bytes,
    which is what array.array("f", some_bytes) would read them as."""
    if isinstance(data, array.array):
        return data if data.typecode == "f" else array.array("f", data.tolist())
    return array.array("f", list(data))


def _typed(raw, kind, little):
    code, size = KINDS[kind]
    if size == 1:
        return raw if kind == "u8" else array.array(code, raw)
    out = array.array(code)
    if out.itemsize != size:
        raise IOFormatError(f"this Python's array type {code!r} is not {size} bytes")
    out.frombytes(raw[:len(raw) - len(raw) % size])
    if little != LITTLE:
        out.byteswap()
    return out


def lzw_decode(data, limit):
    """TIFF LZW (MSB first, early change), as written by libtiff and tifffile; stops once past `limit` bytes."""
    out, table, width, prev = bytearray(), [bytes([i]) for i in range(256)] + [b"", b""], 9, None
    acc = nbits = pos = 0
    n = len(data)
    while True:
        if len(out) > limit:
            return bytes(out)
        while nbits < width:
            if pos >= n:
                return bytes(out)
            acc, nbits, pos = (acc << 8) | data[pos], nbits + 8, pos + 1
        nbits -= width
        code, acc = acc >> nbits, acc & ((1 << nbits) - 1)
        if code == 256:
            table, width, prev = table[:258], 9, None
            continue
        if code == 257:
            return bytes(out)
        if prev is None:
            entry = table[code]
        else:
            entry = table[code] if code < len(table) else prev + prev[:1]
            table.append(prev + entry[:1])
            if len(table) + 1 >= 1 << width and width < 12:
                width += 1
        out += entry
        prev = entry


def packbits_decode(data, limit):
    out, i = bytearray(), 0
    while i < len(data) and len(out) <= limit:
        n = data[i] - 256 if data[i] > 127 else data[i]
        if n >= 0:
            out += data[i + 1:i + 2 + n]
            i += 2 + n
        else:
            if n != -128:
                out += data[i + 1:i + 2] * (1 - n)
            i += 2
    return bytes(out)


def inflate(data, limit):
    return zlib.decompressobj().decompress(data, limit + 1)


TIFF_TYPES = {1: "B", 3: "H", 4: "I", 16: "Q", 6: "b", 8: "h", 9: "i", 17: "q"}
TIFF_COMPRESSION = {1: "none", 5: "lzw", 8: "deflate", 32946: "deflate", 32773: "packbits",
                    7: "jpeg", 50000: "zstd", 34925: "lzma", 50001: "webp"}


TIFF_READ = (256, 257, 258, 259, 273, 277, 278, 279, 317, 322, 323, 324, 325, 339)     # the tags read_tiff uses


def tiff_tags(raw, page=0):
    """(byte order, tags) of one page; tags maps number -> tuple of ints, for the numbers in TIFF_READ."""
    order = {b"II": "<", b"MM": ">"}.get(raw[:2])
    if order is None:
        raise IOFormatError("not a TIFF")
    magic = struct.unpack(order + "H", raw[2:4])[0]
    if magic == 42:
        big, at = False, struct.unpack(order + "I", raw[4:8])[0]
    elif magic == 43:
        big, at = True, struct.unpack(order + "Q", raw[8:16])[0]
    else:
        raise IOFormatError(f"TIFF magic {magic} is neither 42 nor 43")
    for _ in range(page):
        count = struct.unpack(order + ("Q" if big else "H"), raw[at:at + (8 if big else 2)])[0]
        at = struct.unpack(order + ("Q" if big else "I"),
                           raw[at + (8 if big else 2) + count * (20 if big else 12):][:8 if big else 4])[0]
        if not at:
            raise IOFormatError(f"TIFF has no page {page}")
    head, entry, inline_size = (8, 20, 8) if big else (2, 12, 4)
    count = struct.unpack(order + ("Q" if big else "H"), raw[at:at + head])[0]
    tags = {}
    for i in range(count):
        e = raw[at + head + entry * i:at + head + entry * (i + 1)]
        if big:
            tag, typ, n = struct.unpack(order + "HHQ", e[:12])
            inline = e[12:20]
        else:
            tag, typ, n = struct.unpack(order + "HHI", e[:8])
            inline = e[8:12]
        if typ not in TIFF_TYPES:
            continue
        if n * struct.calcsize(order + TIFF_TYPES[typ]) > len(raw):
            raise DamagedError(f"TIFF tag {tag} claims {n} values, more than the file holds")
        if tag not in TIFF_READ:
            continue
        if tag in tags:
            raise DamagedError(f"TIFF tag {tag} is given twice")
        fmt = order + TIFF_TYPES[typ] * n
        size = struct.calcsize(fmt)
        if size <= inline_size:
            src = inline
        else:
            off = struct.unpack(order + ("Q" if big else "I"), inline)[0]
            src = raw[off:off + size]
        tags[tag] = struct.unpack(fmt, src[:size])
    return order, tags


def _tiff_kind(bits, fmt):
    kind = {(8, 1): "u8", (16, 1): "u16", (32, 1): "u32", (8, 2): "i8", (16, 2): "i16", (32, 2): "i32",
            (32, 3): "f32", (64, 3): "f64"}.get((bits, fmt))
    if kind is None:
        raise IOFormatError(f"{bits}-bit samples of format {fmt} are not supported")
    return kind


def read_tiff(path, page=0):
    """The first (or given) page of a single-sample TIFF as a Raster."""
    raw = Path(path).read_bytes()
    try:
        order, tags = tiff_tags(raw, page)
    except (struct.error, IndexError) as exc:
        raise DamagedError(f"{path}: truncated TIFF ({exc})") from exc
    w, h = tags[256][0], tags[257][0]
    if w * h > MAX_SAMPLES:       # before any refusal that hands the file to another reader
        raise DamagedError(f"{path}: a {h} x {w} image is not read (at most {MAX_SAMPLES} samples)")
    if tags.get(277, (1,))[0] != 1:
        raise IOFormatError(f"{path}: expected one sample per pixel, found {tags[277][0]}")
    kind = _tiff_kind(tags.get(258, (1,))[0], tags.get(339, (1,))[0])
    size = KINDS[kind][1]
    comp, predictor = tags.get(259, (1,))[0], tags.get(317, (1,))[0]
    decode = {1: lambda data, limit: data[:limit], 5: lzw_decode, 8: inflate, 32946: inflate,
              32773: packbits_decode}.get(comp)
    if decode is None:
        raise IOFormatError(f"{path}: compression {TIFF_COMPRESSION.get(comp, comp)} not supported")
    if predictor not in (1, 2, 3) or (predictor == 3 and not kind.startswith("f")):
        raise IOFormatError(f"{path}: predictor {predictor} not supported for {kind}")
    if 322 in tags:
        bw, bh, offsets, counts = tags[322][0], tags[323][0], tags[324], tags[325]
    else:
        bw, bh, offsets, counts = w, tags.get(278, (h,))[0], tags[273], tags[279]
    bh = min(bh, h) if 322 not in tags else bh
    if min(w, h, bw, bh) < 1 or w * h > MAX_SAMPLES or bw * bh > MAX_SAMPLES:
        raise DamagedError(f"{path}: a {h} x {w} image in {bh} x {bw} blocks is not read (at most {MAX_SAMPLES} "
                           "samples)")
    across = -(-w // bw)
    blocks = across * -(-h // bh)
    if len(offsets) != blocks or len(counts) != blocks:
        raise DamagedError(f"{path}: {len(offsets)} strips or tiles where the image needs {blocks}")
    img = bytearray(w * h * size)
    rowbytes = bw * size
    for n, (off, cnt) in enumerate(zip(offsets, counts)):
        block = bytearray(decode(raw[off:off + cnt], rowbytes * bh))
        if len(block) > rowbytes * bh:
            raise DamagedError(f"{path}: strip or tile {n} unpacks to more than its {rowbytes * bh} bytes")
        rows = bh if 322 in tags else min(bh, h - n * bh)
        if len(block) < rowbytes * rows:
            raise DamagedError(f"{path}: strip or tile {n} holds {len(block)} of {rowbytes * rows} bytes (cut file?)")
        if predictor == 2:
            _undo_predictor(block, bw, rows, kind, order)
        elif predictor == 3:
            _undo_float_predictor(block, bw, rows, size, order)
        y0, x0 = ((n // across) * bh, (n % across) * bw) if 322 in tags else (n * bh, 0)
        span = min(bw, w - x0) * size
        for r in range(min(rows, h - y0)):
            dst = ((y0 + r) * w + x0) * size
            img[dst:dst + span] = block[r * rowbytes:r * rowbytes + span]
    return Raster(h, w, kind, _typed(bytes(img), kind, order == "<"))


def _undo_predictor(block, bw, rows, kind, order):
    size = KINDS[kind][1]
    if size == 1:
        for r in range(rows):
            base = r * bw
            for c in range(base + 1, base + bw):
                block[c] = (block[c] + block[c - 1]) & 255
        return
    code = {2: "H", 4: "I", 8: "Q"}[size]   # on float samples too, as libtiff and tifffile do: the bits, wrapping
    fmt = order + code * bw
    mask = (1 << (8 * size)) - 1
    for r in range(rows):
        vals = list(struct.unpack_from(fmt, block, r * bw * size))
        for c in range(1, bw):
            vals[c] = (vals[c] + vals[c - 1]) & mask
        struct.pack_into(fmt, block, r * bw * size, *vals)


def _undo_float_predictor(block, bw, rows, size, order):
    """Predictor 3 (floating point, libtiff fpAcc): per row, undo the byte-wise horizontal differencing, then
    gather the byte rows, which run from the most significant byte, back into samples in the file's byte order."""
    rb = bw * size
    for r in range(rows):
        lo = r * rb
        row = bytes(itertools.accumulate(block[lo:lo + rb], lambda a, b: (a + b) & 255))
        out = bytearray(rb)
        for k in range(size):
            out[(size - 1 - k if order == "<" else k)::size] = row[k * bw:(k + 1) * bw]
        block[lo:lo + rb] = out


def write_tiff(path, raster):
    """Single-strip uncompressed little-endian TIFF of a Raster (u8, u16 or f32)."""
    bits, fmt = {"u8": (8, 1), "u16": (16, 1), "f32": (32, 3)}[raster.kind]
    data = raster.data if isinstance(raster.data, (bytes, bytearray)) else raster.data.tobytes()
    if raster.kind != "u8" and not LITTLE:
        swapped = array.array(KINDS[raster.kind][0], data)
        swapped.byteswap()
        data = swapped.tobytes()
    tags = [(256, 4, raster.w), (257, 4, raster.h), (258, 3, bits), (259, 3, 1), (262, 3, 1), (273, 4, None),
            (277, 3, 1), (278, 4, raster.h), (279, 4, len(data)), (339, 3, fmt)]
    data_at = 8 + 2 + 12 * len(tags) + 4
    ifd = struct.pack("<H", len(tags))
    for tag, typ, value in tags:
        value = data_at if value is None else value
        ifd += struct.pack("<HHI", tag, typ, 1)
        ifd += struct.pack("<HH", value, 0) if typ == 3 else struct.pack("<I", value)
    Path(path).write_bytes(b"II*\x00" + struct.pack("<I", 8) + ifd + struct.pack("<I", 0) + bytes(data))


def png_bytes(h, w, data, channels=1):
    """8-bit grey (channels=1) or RGB (3) PNG of row-major samples."""
    stride = w * channels
    if len(data) != h * stride:
        raise IOFormatError(f"PNG {w}x{h}x{channels} given {len(data)} bytes")
    raw = b"".join(b"\x00" + bytes(data[r * stride:(r + 1) * stride]) for r in range(h))

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + \
            struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0 if channels == 1 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def numpy_or_none():
    try:
        import numpy
        return numpy
    except ImportError:
        return None


def raster_from_numpy(arr):
    np = numpy_or_none()
    a = np.ascontiguousarray(arr, dtype=np.float32)
    return Raster(a.shape[0], a.shape[1], "f32", array.array("f", a.tobytes()))


def tifxyz_files(folder):
    """The files of a tifxyz folder that the checks read."""
    return [Path(folder) / n for n in ("x.tif", "y.tif", "z.tif", "meta.json")]


def _same(a, b):
    if os.path.exists(a) and os.path.exists(b):
        return os.path.samefile(a, b)
    return os.path.realpath(a) == os.path.realpath(b)


def _in_folder(path, folder):
    """True when path is in folder, by its own place, through a link, or as a hard link to a file there."""
    top = os.path.realpath(folder)
    for p in (os.path.realpath(path), os.path.realpath(os.path.dirname(os.path.abspath(path)))):
        if p == top or p.startswith(os.path.join(top, "")):
            return True
    if not os.path.isfile(path) or os.stat(path).st_nlink < 2:
        return False                    # only a file with a second name is worth a walk through the folder
    return any(os.path.samefile(path, os.path.join(d, n)) for d, _, names in os.walk(top) for n in names
               if os.path.exists(os.path.join(d, n)))


def output_clash(outputs, files, folder=None):
    """Why these output paths may not be written, or None: one is an input file (of `files`, or anywhere in `folder`)
    by any name or link, or one is given twice. Empty outputs are skipped."""
    outputs = [o for o in outputs if o]
    for n, o in enumerate(outputs):
        if any(_same(o, f) for f in files) or (folder and os.path.isdir(folder) and _in_folder(o, folder)):
            return f"{o}: an output may not replace a file of the input"
        if any(_same(o, e) for e in outputs[:n]):
            return f"{o}: given for two outputs"
    return None
