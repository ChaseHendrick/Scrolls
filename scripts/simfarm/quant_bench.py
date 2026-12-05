#!/usr/bin/env python3
"""Benchmark of simfarm storage quantization (spec `quant`) on synthetic ScrollSim patches: bytes per patch and read
throughput of the current format (zarr v2 with the default compressor, and npz) against quantized arrays in zarr v2
and in zarr v3 with one shard per array, zstd and bitshuffle.

  python scripts/simfarm/quant_bench.py --out docs/evidence/2026-12-05-simfarm-quant/bench.json

Synthetic data only; timings depend on the machine and on what else runs, and are a rough guide.
"""
import argparse
import json
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

INK = {"ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3, "ink_letter": 20.0, "ink_line": 30.0, "ink_col": 300.0,
       "ink_gap": 60.0, "ink_margin": 8.0}
SPEC = {"name": "bench", "kind": "patches", "items": 4, "seed": 1205, "format": "zarr",
        "set": dict({"shape": [96, 256, 256]}, **INK), "vary": {"pitch": {"uniform": [12, 16]}},
        "patch": {"size": 64, "per_item": 4, "truth": ["contact", "uvw", "turn", "kolle"]}}
QUANT = {"u": {"int32": 0.01}, "v": {"int16": 0.01}, "w": {"int16": 0.01}, "turn": {"int16": 0.001},
         "wind": {"int16": 0.001}, "labels": "smallest", "contact": "smallest", "kolle": "smallest", "ink": "bitpack"}
V3 = {"shard": True, "codec": "zstd", "level": 3, "bitshuffle": True}
VARIANTS = [("zarr v2, as rendered (current)", "zarr", {}), ("npz, as rendered", "npz", {}),
            ("zarr v2, quantized", "zarr", QUANT),
            ("zarr v3 sharded, zstd and bitshuffle, as rendered", "zarr", {"zarr": V3}),
            ("zarr v3 sharded, zstd and bitshuffle, quantized", "zarr", dict(QUANT, zarr=V3))]


def _bytes(p):
    return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file())


def main(argv=None):
    from kit import simfarm as sf
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = {"tool": "scripts/simfarm/quant_bench.py", "spec": SPEC, "quant": QUANT,
           "machine": {"cpus": os.cpu_count(), "platform": platform.platform()}, "variants": []}
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for k, (name, fmt, q) in enumerate(VARIANTS):
            out = d / f"v{k}"
            sf.plan(dict(SPEC, format=fmt, quant=q), out)
            t = time.time()
            sf.run(out, "0/1", workers=1, progress=None)
            render = time.time() - t
            ds = sf.Patches(out)
            n = len(ds)
            for i in range(n):                                   # open every shard once
                ds[i]
            t = time.time()
            for _ in range(3):
                for i in range(n):
                    ds[i]
            read = time.time() - t
            res["variants"].append({"name": name, "format": fmt, "quant": q, "patches": n,
                                    "bytes_per_patch": int(_bytes(out / "shards") / n),
                                    "read_patches_per_s": round(3 * n / read, 1), "render_s": round(render, 1)})
            print(json.dumps(res["variants"][-1]), flush=True)
    base = res["variants"][0]["bytes_per_patch"]
    for v in res["variants"]:
        v["size_vs_current"] = round(v["bytes_per_patch"] / base, 3)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
