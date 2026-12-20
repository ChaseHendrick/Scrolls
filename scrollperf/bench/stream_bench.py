#!/usr/bin/env python3
"""Throughput benchmark for scrollperf.stream against zarr-python and tensorstore baselines.

Usage:
  stream_bench.py run URL [--level L] [--box z0:z1,y0:y1,x0:x1] [--shard I/N] [--split contiguous|strided]
                  [--order zyx] [--limit N] [--sample N] [--seed S] [--workers W] [--pool-size P]
                  [--backend threads|async] [--retries R] [--timeout S] [--warmup-s S] [--warmup-frac F]
                  [--baselines zarr,zarr-slice,tensorstore|none] [--control-chunks K] [--max-slice-gb G]
                  [--out FILE] [--quiet]
  stream_bench.py merge RECORD.json [RECORD.json ...] [--out FILE]

`run` reads one shard of the chunk plan with scrollperf.stream, then reads the same chunks (or a
seeded control subset of K of them when the shard is larger than K) with the baselines. It writes
one JSON record with every run and a `controls` block. The controls can fail: the checksum of the
chunks read by ours must equal the checksum of the same chunks read by zarr-python (and by
tensorstore when it ran), present chunks times chunk bytes must equal the bytes fetched for an
uncompressed array, and ours must report no errored chunks. A failed control sets
controls.pass to false, prints CONTROL FAILED to stderr, and exits with status 1.

`merge` combines the records written by N shard workers into one aggregate record.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from scrollperf.stream import (  # noqa: E402
    Checksum,
    ZarrArrayInfo,
    _digest,
    _is_http,
    _local_path,
    bench,
    host_info,
    merge,
    parse_shard,
    plan_chunks,
)

RUN_SCHEMA = "scrollperf.stream_bench.run/1"


# ----------------------------------------------------------------------------------------------
# Baselines


def _zarr_open(info: ZarrArrayInfo):
    import zarr  # noqa: PLC0415

    if _is_http(info.url):
        from zarr.storage import FsspecStore  # noqa: PLC0415

        store = FsspecStore.from_url(info.url, read_only=True, storage_options={"client_kwargs": {"trust_env": True}})
        return zarr.open_array(store=store, mode="r")
    return zarr.open_array(_local_path(info.url), mode="r")


def _result(label, info, indices, ck, wall, err=None, extra=None):
    voxel_bytes = sum(info.valid_nbytes(i) for i in indices) if err is None else None
    out = {
        "label": label,
        "status": "ok" if err is None else "error",
        "error": err,
        "n_chunks": len(indices),
        "wall_s": round(wall, 6) if wall is not None else None,
        "bytes_voxels": voxel_bytes,
        "voxel_gbps": round(voxel_bytes / wall / 1e9, 6) if (err is None and wall) else None,
        "checksum": ck.hex if (ck is not None and err is None) else None,
        "checksum_count": ck.count if (ck is not None and err is None) else None,
    }
    out.update(extra or {})
    return out


def baseline_zarr_seq(info, indices):
    """zarr-python defaults: one whole-chunk slice at a time, in plan order."""
    try:
        import zarr  # noqa: PLC0415
    except ImportError as e:
        return {"label": "zarr_seq", "status": "skipped", "reason": f"zarr not importable: {e}"}
    extra = {"zarr_version": zarr.__version__, "zarr_async_concurrency": zarr.config.get("async.concurrency")}
    ck = Checksum()
    t0 = time.perf_counter()
    try:
        arr = _zarr_open(info)
        for idx in indices:
            a = np.asarray(arr[info.chunk_box(idx)])
            ck.add(idx, _digest(info, idx, a))
    except Exception as e:  # noqa: BLE001
        return _result("zarr_seq", info, indices, None, time.perf_counter() - t0, f"{type(e).__name__}: {e}", extra)
    return _result("zarr_seq", info, indices, ck, time.perf_counter() - t0, None, extra)


def baseline_zarr_slice(info, indices, max_bytes):
    """zarr-python defaults with its own concurrency: one slice over the bounding box of the chunks.

    Runs only when the chunks fill their bounding box (a dense plan) and the box is small enough.
    """
    try:
        import zarr  # noqa: PLC0415
    except ImportError as e:
        return {"label": "zarr_slice", "status": "skipped", "reason": f"zarr not importable: {e}"}
    if not indices:
        return {"label": "zarr_slice", "status": "skipped", "reason": "no chunks"}
    a = np.asarray(indices)
    lo, hi = a.min(0), a.max(0) + 1
    if int(np.prod(hi - lo)) != len(indices):
        return {"label": "zarr_slice", "status": "skipped", "reason": "chunk set does not fill its bounding box (sampled or sharded)"}
    box = tuple(slice(int(l) * c, min(int(h) * c, s)) for l, h, c, s in zip(lo, hi, info.chunks, info.shape))
    nbytes = int(np.prod([b.stop - b.start for b in box])) * info.dtype.itemsize
    if nbytes > max_bytes:
        return {"label": "zarr_slice", "status": "skipped", "reason": f"bounding box is {nbytes} bytes, over --max-slice-gb"}
    extra = {"zarr_version": zarr.__version__, "zarr_async_concurrency": zarr.config.get("async.concurrency")}
    t0 = time.perf_counter()
    try:
        arr = _zarr_open(info)
        big = np.asarray(arr[box])
        wall = time.perf_counter() - t0
    except Exception as e:  # noqa: BLE001
        return _result("zarr_slice", info, indices, None, time.perf_counter() - t0, f"{type(e).__name__}: {e}", extra)
    ck = Checksum()
    for idx in indices:
        cb = info.chunk_box(idx)
        sub = big[tuple(slice(s.start - b.start, s.stop - b.start) for s, b in zip(cb, box))]
        ck.add(idx, _digest(info, idx, sub))
    return _result("zarr_slice", info, indices, ck, wall, None, extra)


def _ts_version():
    try:
        from importlib.metadata import version  # noqa: PLC0415
        return version("tensorstore")
    except Exception:  # noqa: BLE001
        return None


def baseline_tensorstore(info, indices, batch=256):
    """tensorstore defaults: issue chunk reads as futures (bounded batches) and wait."""
    try:
        import tensorstore as ts  # noqa: PLC0415
    except ImportError as e:
        return {"label": "tensorstore", "status": "skipped", "reason": f"tensorstore not installed: {e}"}
    driver = "zarr" if info.zarr_format == 2 else "zarr3"
    kv = info.url + "/" if _is_http(info.url) else {"driver": "file", "path": os.path.abspath(_local_path(info.url))}
    ck = Checksum()
    t0 = time.perf_counter()
    try:
        t = ts.open({"driver": driver, "kvstore": kv}, read=True).result()
        for s in range(0, len(indices), batch):
            part = indices[s : s + batch]
            futs = [t[info.chunk_box(i)].read() for i in part]
            for idx, f in zip(part, futs):
                ck.add(idx, _digest(info, idx, np.asarray(f.result())))
    except Exception as e:  # noqa: BLE001
        return _result("tensorstore", info, indices, None, time.perf_counter() - t0, f"{type(e).__name__}: {e}", {"tensorstore_version": _ts_version()})
    return _result("tensorstore", info, indices, ck, time.perf_counter() - t0, None, {"tensorstore_version": _ts_version()})


# ----------------------------------------------------------------------------------------------
# Controls


def controls(info, ours, runs, subset_is_full):
    c: dict = {}
    ref = ours["checksum"] if subset_is_full else ours["subset_checksum"]
    for name in ("zarr_seq", "zarr_slice", "tensorstore"):
        r = runs.get(name)
        if r is None or r.get("status") == "skipped":
            continue
        c[f"checksum_vs_{name}"] = {
            "ours": ref,
            "baseline": r.get("checksum"),
            "pass": r.get("status") == "ok" and r.get("checksum") == ref,
        }
    if "checksum_vs_zarr_seq" not in c:
        c["checksum_vs_zarr_seq"] = {"skipped": True, "reason": "zarr_seq baseline did not run"}
    if info.uncompressed:
        exp = ours["chunks_present"] * info.chunk_nbytes
        c["bytes_accounting"] = {"expected": exp, "fetched": ours["bytes_fetched"], "pass": exp == ours["bytes_fetched"]}
    else:
        c["bytes_accounting"] = {"skipped": True, "reason": "compressed array: payload size varies"}
    c["no_errors"] = {"chunks_errored": ours["chunks_errored"], "pass": ours["chunks_errored"] == 0}
    total = ours["chunks_present"] + ours["chunks_missing"] + ours["chunks_errored"]
    c["counts"] = {"sum": total, "n_chunks": ours["n_chunks"], "pass": total == ours["n_chunks"]}
    checks = [v["pass"] for v in c.values() if isinstance(v, dict) and "pass" in v]
    c["pass"] = bool(checks) and all(checks)
    return c


# ----------------------------------------------------------------------------------------------
# CLI


def cmd_run(args) -> int:
    info = ZarrArrayInfo.from_url(args.url, level=args.level)
    plan = {"box": args.box, "shard": parse_shard(args.shard), "order": args.order, "limit": args.limit,
            "sample": args.sample, "seed": args.seed, "split": args.split}
    indices = plan_chunks(info, **plan)
    if len(indices) <= args.control_chunks:
        subset, subset_is_full = list(indices), True
    else:
        rng = np.random.default_rng(args.seed + 1)
        pick = np.sort(rng.choice(len(indices), size=args.control_chunks, replace=False))
        subset, subset_is_full = [indices[int(p)] for p in pick], False
    known = None
    if args.present_file:
        with open(args.present_file) as f:
            known = [tuple(i) for i in json.load(f)["present"]]
    ours = bench(info, indices, plan=plan, workers=args.workers, pool_size=args.pool_size, backend=args.backend,
                 retries=args.retries, timeout=args.timeout, warmup_s=args.warmup_s, warmup_frac=args.warmup_frac,
                 progress=not args.quiet, subset=subset, known_present=known,
                 backoff_max=args.backoff_max)
    ours["present_file"] = args.present_file
    runs = {"ours": ours}
    wanted = [b.strip() for b in args.baselines.split(",") if b.strip() and b.strip() != "none"]
    for b in wanted:
        if b == "zarr":
            runs["zarr_seq"] = baseline_zarr_seq(info, subset)
        elif b == "zarr-slice":
            runs["zarr_slice"] = baseline_zarr_slice(info, subset, args.max_slice_gb * 1e9)
        elif b == "tensorstore":
            runs["tensorstore"] = baseline_tensorstore(info, subset)
        else:
            raise SystemExit(f"unknown baseline {b!r}")
    ctl = controls(info, ours, runs, subset_is_full)
    summary = {"ours": {"wall_s": ours["wall_s"], "voxel_gbps": ours["voxel_gbps_total"], "gbps_total": ours["gbps_total"],
                        "gbps_steady": ours["steady"]["gbps"]}}
    for k, r in runs.items():
        if k != "ours":
            summary[k] = {"status": r.get("status"), "wall_s": r.get("wall_s"), "voxel_gbps": r.get("voxel_gbps"),
                          "reason": r.get("reason") or r.get("error")}
    out = {
        "schema": RUN_SCHEMA,
        "url": info.url,
        "shard": list(plan["shard"]),
        "plan": {k: (list(v) if isinstance(v, tuple) else v) for k, v in plan.items()},
        "argv": sys.argv[1:],
        "host": host_info(),
        "control_subset": {"n": len(subset), "is_full": subset_is_full, "seed": args.seed + 1},
        "summary": summary,
        "controls": ctl,
        "runs": runs,
    }
    _emit(out, args.out)
    if not ctl["pass"]:
        print("CONTROL FAILED: " + json.dumps({k: v for k, v in ctl.items() if isinstance(v, dict) and v.get("pass") is False}),
              file=sys.stderr)
        return 1
    return 0


def cmd_merge(args) -> int:
    recs = []
    for p in args.records:
        with open(p) as f:
            recs.append(json.load(f))
    out = merge(recs)
    _emit(out, args.out)
    ok = out["shards_complete"] and out["chunks_errored"] == 0 and out["controls_pass"] is not False
    return 0 if ok else 1


def _emit(obj, path):
    text = json.dumps(obj, indent=2, sort_keys=False)
    if path:
        with open(path, "w") as f:
            f.write(text + "\n")
    print(text)


def cmd_list(args) -> int:
    from scrollperf.stream import list_present  # noqa: PLC0415
    info = ZarrArrayInfo.from_url(args.url, level=args.level)
    t0 = time.perf_counter()
    present = list_present(info, workers=args.workers)
    if present is None:
        raise SystemExit("listing applies only to zarr v2 arrays in a public S3 bucket")
    rec = {"schema": "scrollperf.stream.present/1", "url": args.url, "n_chunks": info.n_chunks,
           "n_present": len(present), "list_s": time.perf_counter() - t0, "present": sorted(present)}
    with open(args.out, "w") as f:
        json.dump(rec, f)
    print(json.dumps({k: v for k, v in rec.items() if k != "present"}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="benchmark one shard of a chunk plan")
    r.add_argument("url", help="array URL or path (holding .zarray or zarr.json), or an OME-Zarr group")
    r.add_argument("--level", type=int, default=None, help="multiscale level when URL is an OME-Zarr group")
    r.add_argument("--box", default=None, help="voxel box z0:z1,y0:y1,x0:x1 (empty side means the edge)")
    r.add_argument("--shard", default="0/1", help="I/N: read part I of N (default 0/1)")
    r.add_argument("--split", choices=["contiguous", "strided"], default="contiguous")
    r.add_argument("--order", default=None, help="axis order, slowest first (default zyx, C order)")
    r.add_argument("--limit", type=int, default=None)
    r.add_argument("--sample", type=int, default=None, help="seeded random subset of this many chunks")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--workers", type=int, default=32, help="requests in flight")
    r.add_argument("--pool-size", type=int, default=None, help="HTTP connection pool size (default workers)")
    r.add_argument("--backend", choices=["threads", "async"], default="threads")
    r.add_argument("--retries", type=int, default=5)
    r.add_argument("--timeout", type=float, default=60.0, help="per-request timeout in seconds")
    r.add_argument("--backoff-max", type=float, default=8.0, help="longest wait between retries, seconds")
    r.add_argument("--present-file", default=None,
                   help="JSON from the list subcommand: absent chunks are answered as fill with no request")
    r.add_argument("--warmup-s", type=float, default=2.0)
    r.add_argument("--warmup-frac", type=float, default=0.05)
    r.add_argument("--baselines", default="zarr,zarr-slice,tensorstore", help="comma list of zarr, zarr-slice, tensorstore, or none")
    r.add_argument("--control-chunks", type=int, default=256, help="baselines read at most this many chunks (seeded subset)")
    r.add_argument("--max-slice-gb", type=float, default=1.0, help="largest bounding box the zarr-slice baseline reads")
    r.add_argument("--out", default=None, help="also write the JSON record here")
    r.add_argument("--quiet", action="store_true", help="no PROGRESS lines")
    r.set_defaults(func=cmd_run)
    ls = sub.add_parser("list", help="list the chunks that exist (S3 ListObjectsV2) into a JSON file for --present-file")
    ls.add_argument("url")
    ls.add_argument("--level", default=None)
    ls.add_argument("--workers", type=int, default=32)
    ls.add_argument("--out", required=True)
    ls.set_defaults(func=cmd_list)
    m = sub.add_parser("merge", help="combine shard records into one aggregate")
    m.add_argument("records", nargs="+")
    m.add_argument("--out", default=None)
    m.set_defaults(func=cmd_merge)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
