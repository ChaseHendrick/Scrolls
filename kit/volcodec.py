"""VolCodec lossless: a Python binding and command line for the volcodec_ng lossless chunk codec.

volcodec_ng codes one 128^3 uint8 CT chunk (z-major) losslessly: each voxel is predicted from 40 causal neighbours
with weights fitted per chunk, and the residual is rANS coded. Every voxel decodes exactly; the encoder writes the
same bytes on every build. The C sources are in kit/volcodec_ng/ (MIT, Copyright Chase Hendrick); this module
compiles them once with the system C compiler into a cache folder and calls them through ctypes:

  python3 -m kit volcodec selftest [--json]
  python3 -m kit volcodec encode CHUNK.u8 OUT.vcng
  python3 -m kit volcodec decode IN.vcng OUT.u8
  python3 -m kit volcodec bench CHUNK.u8 [CHUNK.u8 ...] [--json]

A chunk file is 2,097,152 raw bytes, the layout of an uncompressed 128^3 zarr chunk. bench compares the codec with
zlib level 9 and lzma preset 6 from the standard library on the same chunks, checks every round trip, and reports
sizes and speeds.

Environment: CC picks the compiler (default cc), VOLCODEC_LIB names a ready-built library (skips compiling), and
XDG_CACHE_HOME moves the cache (default ~/.cache/scrolls-volcodec/).

Exit codes: 0 ok, 1 a round trip or a pinned stream did not match, 2 bad arguments, no compiler, or a codec error.
"""

import argparse
import ctypes
import hashlib
import json
import lzma
import os
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

SRC = Path(__file__).resolve().parent / "volcodec_ng"
SOURCES = ("volcodec_ng_lib.c", "volcodec_ng_lib.h", "volcodec_ng_lossless.h")
EDGE = 128
VOXELS = EDGE ** 3
FORMAT_REVISION = 2
STATUS = {0: "ok", -1: "bad argument", -2: "output too small", -3: "corrupt stream", -4: "out of memory",
          -5: "chunk mode not supported", -6: "unsupported stream version"}
# The pinned streams: FNV-1a 64 over the encodings of the five pin chunks, as the codec source writes them (the
# same value villa branch volcodec-ng-lossless pins in its C++ test), and each chunk's mode.
PIN_FNV = 0xCDA62457224282E0
PIN_MODES = (3, 2, 6, 6, 6)

_lib = None


class CodecError(Exception):
    """The codec refused a chunk or a stream, or the library could not be built."""


def _cache_dir():
    root = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(root) / "scrolls-volcodec"


def _source_digest():
    h = hashlib.sha256()
    for name in SOURCES:
        h.update((SRC / name).read_bytes())
    return h.hexdigest()[:16]


def library_path():
    """The compiled library, built on first use. Raises CodecError without a C compiler."""
    if os.environ.get("VOLCODEC_LIB"):
        return Path(os.environ["VOLCODEC_LIB"])
    suffix = ".dylib" if sys.platform == "darwin" else (".dll" if os.name == "nt" else ".so")
    out = _cache_dir() / f"libvolcodec_ng-{_source_digest()}{suffix}"
    if out.is_file():
        return out
    cc = os.environ.get("CC", "cc")
    if not shutil.which(cc):
        raise CodecError(f"no C compiler ({cc}) on PATH: install one (Xcode command line tools, gcc or clang) or "
                         "set VOLCODEC_LIB to a built library")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    cmd = [cc, "-O2", "-shared", "-fPIC", "-o", str(tmp), str(SRC / "volcodec_ng_lib.c"), "-lm"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise CodecError("compiling volcodec_ng failed: " + " ".join(cmd) + "\n" + res.stderr[-2000:])
    os.replace(tmp, out)
    return out


def _load():
    global _lib
    if _lib is None:
        lib = ctypes.CDLL(str(library_path()))
        lib.volcodec_ng_lib_format_revision.restype = ctypes.c_uint
        lib.volcodec_ng_lib_encode_bound.restype = ctypes.c_size_t
        lib.volcodec_ng_lib_kernels.restype = ctypes.c_char_p
        lib.volcodec_ng_lib_encode.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t,
                                               ctypes.POINTER(ctypes.c_size_t)]
        lib.volcodec_ng_lib_decode.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        lib.volcodec_ng_lib_chunk_mode.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        if lib.volcodec_ng_lib_format_revision() != FORMAT_REVISION:
            raise CodecError(f"the library writes format revision {lib.volcodec_ng_lib_format_revision()}, "
                             f"not {FORMAT_REVISION}")
        _lib = lib
    return _lib


def kernels():
    """'avx2', 'neon' or 'c': the kernel set in use (all write the same bytes)."""
    return _load().volcodec_ng_lib_kernels().decode()


def _as_chunk(chunk):
    data = bytes(chunk) if not hasattr(chunk, "tobytes") else chunk.tobytes()
    if hasattr(chunk, "dtype") and str(chunk.dtype) != "uint8":
        raise CodecError(f"a chunk is uint8, not {chunk.dtype}")
    if len(data) != VOXELS:
        raise CodecError(f"a chunk is {VOXELS} bytes (128^3 uint8, z-major), not {len(data)}")
    return data


def encode(chunk):
    """The lossless stream of one 128^3 uint8 chunk (bytes, bytearray or a uint8 array)."""
    lib = _load()
    src = _as_chunk(chunk)
    cap = lib.volcodec_ng_lib_encode_bound()
    dst = ctypes.create_string_buffer(cap)
    n = ctypes.c_size_t(0)
    st = lib.volcodec_ng_lib_encode(src, dst, cap, ctypes.byref(n))
    if st != 0:
        raise CodecError(f"encode failed: {STATUS.get(st, st)}")
    return dst.raw[:n.value]


def decode(stream):
    """The 2,097,152 voxel bytes of one stream. Raises CodecError on a corrupt or unsupported stream."""
    lib = _load()
    stream = bytes(stream)
    out = ctypes.create_string_buffer(VOXELS)
    st = lib.volcodec_ng_lib_decode(stream, len(stream), out, VOXELS)
    if st != 0:
        raise CodecError(f"decode failed: {STATUS.get(st, st)}")
    return out.raw


def chunk_mode(stream):
    """2 raw, 3 constant, 5 or 6 lossless, or -1 when the bytes are not a volcodec_ng stream."""
    stream = bytes(stream)
    return _load().volcodec_ng_lib_chunk_mode(stream, len(stream))


def pin_chunk(kind):
    """One of the five integer-only pin chunks (0 constant, 1 noise, 2 ramp, 3 noisy blocks, 4 thin layer), as
    the codec source's own test builds them."""
    out = bytearray(VOXELS)
    r = (0x9E3779B9 + kind) & 0xFFFFFFFF

    def rnd():
        nonlocal r
        r ^= (r << 13) & 0xFFFFFFFF
        r ^= r >> 17
        r ^= (r << 5) & 0xFFFFFFFF
        return r

    i = 0
    for z in range(EDGE):
        for y in range(EDGE):
            for x in range(EDGE):
                if kind == 0:
                    val = 77
                elif kind == 1:
                    val = rnd() & 255
                elif kind == 2:
                    val = (x + 2 * y + 3 * z) & 255
                elif kind == 3:
                    val = 100 + ((x // 16 + y // 16 + z // 16) & 1) * 60 + (rnd() % 9)
                else:
                    d = z - 64 - (x * 3 + y * 5) % 23
                    val = 140 + (6 - abs(d)) * 12 + (rnd() % 5) if -6 < d < 6 else 0
                out[i] = val & 255
                i += 1
    return bytes(out)


def fnv1a(h, data):
    for b in data:
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def selftest():
    """Encode the five pin chunks: each decodes exactly, has its expected mode, and the FNV-1a over the five
    streams equals the codec source's pin. Returns a record with ok."""
    h = 1469598103934665603
    rows, ok = [], True
    for k in range(5):
        src = pin_chunk(k)
        enc = encode(src)
        mode = chunk_mode(enc)
        exact = decode(enc) == src
        ok &= exact and mode == PIN_MODES[k]
        h = fnv1a(h, enc)
        rows.append({"chunk": k, "bytes": len(enc), "mode": mode, "exact": exact})
    ok &= h == PIN_FNV
    return {"ok": bool(ok), "fnv1a": f"{h:016x}", "expected": f"{PIN_FNV:016x}", "kernels": kernels(),
            "chunks": rows}


def bench(paths, repeat=1):
    """Sizes and speeds of volcodec_ng, zlib -9 and lzma -6 on the chunk files; every round trip is checked."""
    totals = {name: {"bytes": 0, "enc_s": 0.0, "dec_s": 0.0, "exact": True} for name in ("volcodec_ng", "zlib-9",
                                                                                         "lzma-6")}
    codecs = {
        "volcodec_ng": (encode, decode),
        "zlib-9": (lambda b: zlib.compress(b, 9), zlib.decompress),
        "lzma-6": (lambda b: lzma.compress(b, preset=6), lzma.decompress),
    }
    raw = 0
    for p in paths:
        src = _as_chunk(Path(p).read_bytes())
        raw += len(src)
        for name, (enc_f, dec_f) in codecs.items():
            t = totals[name]
            for _ in range(repeat):
                t0 = time.perf_counter()
                enc = enc_f(src)
                t1 = time.perf_counter()
                out = dec_f(enc)
                t2 = time.perf_counter()
                t["enc_s"] += (t1 - t0) / repeat
                t["dec_s"] += (t2 - t1) / repeat
            t["bytes"] += len(enc)
            t["exact"] &= out == src
    rows = []
    for name, t in totals.items():
        mb = raw / 1e6
        rows.append({"codec": name, "ratio": round(raw / t["bytes"], 3), "bits_per_voxel": round(8 * t["bytes"] / raw, 3),
                     "enc_MBps": round(mb / t["enc_s"], 1), "dec_MBps": round(mb / t["dec_s"], 1),
                     "exact": t["exact"], "bytes": t["bytes"]})
    return {"chunks": len(paths), "raw_bytes": raw, "kernels": kernels(), "codecs": rows}


# ------------------------------------------------------------------ command line

def add_arguments(p):
    sub = p.add_subparsers(dest="volcodec_cmd", required=True)
    s = sub.add_parser("selftest", help="build the library and check the five pinned streams")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("encode", help="encode one raw 128^3 uint8 chunk file")
    s.add_argument("chunk")
    s.add_argument("out")
    s = sub.add_parser("decode", help="decode one stream to a raw chunk file")
    s.add_argument("stream")
    s.add_argument("out")
    s = sub.add_parser("bench", help="sizes and speeds against zlib and lzma on raw chunk files")
    s.add_argument("chunks", nargs="+")
    s.add_argument("--repeat", type=int, default=1, help="time each codec this many times per chunk (mean)")
    s.add_argument("--json", action="store_true")


def run(args):
    cmd = args.volcodec_cmd
    try:
        if cmd == "selftest":
            rec = selftest()
            if args.json:
                print(json.dumps(rec, indent=2))
            else:
                for row in rec["chunks"]:
                    print(f"pin chunk {row['chunk']}: {row['bytes']} bytes, mode {row['mode']}, "
                          f"{'exact' if row['exact'] else 'NOT EXACT'}")
                print(f"streams fnv1a {rec['fnv1a']} (pinned {rec['expected']}), kernels {rec['kernels']}: "
                      + ("PASS" if rec["ok"] else "FAIL"))
            return 0 if rec["ok"] else 1
        if cmd == "encode":
            enc = encode(Path(args.chunk).read_bytes())
            Path(args.out).write_bytes(enc)
            print(f"{args.chunk}: {VOXELS} -> {len(enc)} bytes (mode {chunk_mode(enc)}) -> {args.out}")
            return 0
        if cmd == "decode":
            Path(args.out).write_bytes(decode(Path(args.stream).read_bytes()))
            print(f"{args.stream} -> {args.out} ({VOXELS} bytes)")
            return 0
        if cmd == "bench":
            if args.repeat < 1:
                print("kit volcodec: --repeat must be 1 or more", file=sys.stderr)
                return 2
            rec = bench(args.chunks, args.repeat)
            if args.json:
                print(json.dumps(rec, indent=2))
            else:
                print(f"{rec['chunks']} chunk(s), {rec['raw_bytes']} bytes, kernels {rec['kernels']}")
                for row in rec["codecs"]:
                    print(f"{row['codec']:<12} ratio {row['ratio']:>6}  {row['bits_per_voxel']:>5} bits/voxel  "
                          f"encode {row['enc_MBps']:>7} MB/s  decode {row['dec_MBps']:>7} MB/s  "
                          f"{'exact' if row['exact'] else 'NOT EXACT'}")
            return 0 if all(r["exact"] for r in rec["codecs"]) else 1
    except CodecError as e:
        print(f"kit volcodec: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"kit volcodec: {e}", file=sys.stderr)
        return 2
    return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.volcodec", description=__doc__.split("\n")[0])
    add_arguments(p)
    args = p.parse_args(argv)
    if sys.stdout.isatty():
        try:
            from . import termstyle
            termstyle.script()
        except Exception:
            pass
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
