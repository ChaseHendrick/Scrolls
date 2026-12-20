"""Throughput benchmark and order controls for scrollperf.loader.

Spawns one process per GPU rank (torch.distributed with nccl on CUDA, gloo otherwise; plain processes with
RANK/WORLD_SIZE when torch is missing). Each rank runs the scrollperf loader and, as a baseline, a map style torch
Dataset with DistributedSampler and DataLoader on the same patch list. It writes one JSON record with stable keys to
stdout (and appends it to --out), prints PROGRESS n/N to stderr at most once a second, and exits 1 if any control
fails.

Controls (each can fail):
  union_exact: at every measured step the rank batches, interleaved by slot, equal the global batch computed
    independently with the scalar GlobalOrder.index_at.
  same_seed_identical: two control runs with the same seed and different worker counts give the same order digest
    and the same batch bytes checksum.
  other_seed_differs: a control run with seed + 1 gives a different order digest.
  resume_tail_exact: a loader restored from the state saved after step k (with one more worker) reproduces the
    indices and bytes of steps k and later.
  main_matches_control: the measured run and the control runs agree on the steps they share.

Usage:
  python bench/loader_bench.py [--source synthetic|memmap|zarr] [--path P] [--shape Z Y X] [--dtype uint8]
      [--patch 64] [--batch 8] [--gpus 2] [--workers 2] [--steps 40] [--prefetch 2] [--no-pin-memory]
      [--augment] [--seed 0] [--no-baseline] [--no-torch] [--control-steps 8] [--resume-at K]
      [--mp-context fork|spawn|forkserver] [--inject-fault none|dup|seed] [--out FILE]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import multiprocessing as mp
import os
import platform
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from scrollperf import __version__ as scrollperf_version  # noqa: E402
from scrollperf.loader import (  # noqa: E402
    GlobalOrder,
    PatchDataset,
    ShardedLoader,
    order_digest,
)

SCHEMA = "scrollperf.loader_bench/1"


def _have_torch() -> bool:
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def synthetic_volume(shape, dtype) -> np.ndarray:
    """Deterministic pseudo random volume from integer hashing (independent of numpy's RNG)."""
    size = int(np.prod(shape))
    v = (np.arange(size, dtype=np.uint64) * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(40)
    info = np.iinfo(dtype)
    return (v % np.uint64(int(info.max) + 1)).astype(dtype).reshape(shape)


def open_volume(cfg: dict):
    src = cfg["source"]
    dtype = np.dtype(cfg["dtype"])
    if src == "synthetic":
        return synthetic_volume(tuple(cfg["shape"]), dtype)
    if src == "memmap":
        return np.memmap(cfg["path"], dtype=dtype, mode="r", shape=tuple(cfg["shape"]))
    if src == "zarr":
        import zarr
        return zarr.open_array(cfg["path"], mode="r")
    raise ValueError(src)


class Progress:
    def __init__(self, total: int, enabled: bool):
        self.total, self.done, self.enabled, self.last = total, 0, enabled, 0.0

    def tick(self, k: int = 1, force: bool = False):
        self.done += k
        now = time.monotonic()
        if self.enabled and (force or now - self.last >= 1.0):
            self.last = now
            print(f"PROGRESS {self.done}/{self.total}", file=sys.stderr, flush=True)


def _to_numpy(x):
    return x.numpy() if hasattr(x, "numpy") else np.asarray(x)


def run_loader(loader, steps_expected, prog, hash_bytes, device=None, warmup=0):
    """Consume a loader. Returns timing, indices per step and (optionally) per step sha256 of batch bytes."""
    idx, sums = [], []
    nbytes = 0
    t0 = time.perf_counter()
    t_first = t_warm = None
    count = 0
    for batch, ind in loader:
        if device is not None:
            batch = batch.to(device, non_blocking=True)
        count += 1
        if t_first is None:
            t_first = time.perf_counter() - t0
        if count == warmup:
            t_warm = time.perf_counter()
        if count > warmup:
            nbytes += int(batch.numel() * batch.element_size()) if hasattr(batch, "numel") else batch.nbytes
        idx.append(_to_numpy(ind).astype(np.int64).copy())
        if hash_bytes:
            b = batch.cpu() if device is not None else batch
            sums.append(hashlib.sha256(np.ascontiguousarray(_to_numpy(b)).tobytes()).hexdigest())
        prog.tick()
    if device is not None:
        import torch
        torch.cuda.synchronize(device)
    t1 = time.perf_counter()
    start = t_warm if t_warm is not None else t0
    timed = count - (warmup if t_warm is not None else 0)
    samples = sum(len(i) for i in idx[count - timed:]) if timed else 0
    dt = max(t1 - start, 1e-9)
    return {
        "steps": count,
        "timed_steps": timed,
        "samples": samples,
        "bytes": nbytes,
        "wall_s": dt,
        "first_batch_s": t_first,
        "samples_per_s": samples / dt,
        "gb_per_s": nbytes / dt / 1e9,
    }, idx, sums


def _rank_main(rank: int, cfg: dict, out_dir: str, barrier) -> None:
    world = cfg["gpus"]
    os.environ.update({"RANK": str(rank), "WORLD_SIZE": str(world), "LOCAL_RANK": str(rank)})
    use_torch = cfg["use_torch"]
    device = None
    if use_torch:
        import torch
        import torch.distributed as dist
        cuda = torch.cuda.is_available() and torch.cuda.device_count() >= world
        backend = "nccl" if cuda else "gloo"
        if cuda:
            torch.cuda.set_device(rank)
            device = torch.device("cuda", rank)
        dist.init_process_group(backend, init_method=f"file://{out_dir}/dist_init", rank=rank, world_size=world)
        torch.set_num_threads(1)
    vol = open_volume(cfg)
    ds = PatchDataset(vol, cfg["patch"], stride=cfg["stride"], augment=cfg["augment"])
    gb = cfg["batch"] * world
    seed, steps, cs, workers = cfg["seed"], cfg["steps"], cfg["control_steps"], cfg["workers"]
    k = cfg["resume_at"]
    total = steps + cs + cs + cs + (cs - k) + (steps if cfg["baseline"] else 0)
    prog = Progress(total, rank == 0)

    def ours(seed_, nw, max_batches, state=None):
        if use_torch:
            from scrollperf.loader import ShardedTorchLoader
            ld = ShardedTorchLoader(ds, gb, seed=seed_, epochs=None, num_workers=nw, pin_memory=cfg["pin_memory"],
                                    prefetch_factor=cfg["prefetch"] if nw > 0 else None, max_batches=max_batches,
                                    multiprocessing_context=cfg["mp_context"])
        else:
            ld = ShardedLoader(ds, gb, seed=seed_, epochs=None, num_threads=nw, prefetch=cfg["prefetch"],
                               max_batches=max_batches)
        if state is not None:
            ld.load_state_dict(state)
        return ld

    res: dict = {"rank": rank, "world": world, "device": str(device) if device is not None else "cpu"}
    if use_torch:
        res["pin_memory_effective"] = ours(seed, workers, 1).pin_memory_effective

    # Worker capacity: one thread building batches with no parallelism.
    t = time.perf_counter()
    cap_batches = 0
    for _ in ShardedLoader(ds, gb, seed=seed + 7, epochs=None, num_threads=0, max_batches=max(2, cfg["warmup"])):
        cap_batches += 1
    dt = time.perf_counter() - t
    res["worker_capacity_samples_per_s"] = cap_batches * cfg["batch"] / dt
    res["worker_capacity_gb_per_s"] = cap_batches * cfg["batch"] * ds.patch_nbytes / dt / 1e9

    barrier.wait()
    m, main_idx, _ = run_loader(ours(seed, workers, steps), steps, prog, False, device, cfg["warmup"])
    res["ours"] = m
    res["ours"]["per_worker_samples_per_s"] = m["samples_per_s"] / max(1, workers)
    res["ours"]["per_worker_gb_per_s"] = m["gb_per_s"] / max(1, workers)

    barrier.wait()
    _, a_idx, a_sum = run_loader(ours(seed, workers, cs), cs, prog, True)
    _, b_idx, b_sum = run_loader(ours(seed, max(0, workers - 1) if workers > 1 else workers + 1, cs), cs, prog, True)
    other = seed if cfg["inject_fault"] == "seed" else seed + 1
    _, c_idx, c_sum = run_loader(ours(other, workers, cs), cs, prog, True)
    head = ours(seed, workers, k)
    for _ in head:
        pass
    state = head.state_dict()
    _, d_idx, d_sum = run_loader(ours(seed, workers + 1, cs - k, state), cs - k, prog, True)
    res["state_at_k"] = state

    if cfg["baseline"]:
        barrier.wait()
        bl, bl_idx = run_baseline(ds, cfg, rank, world, prog, device)
        res["baseline"] = bl
        np.save(os.path.join(out_dir, f"bl_idx{rank}.npy"), np.stack(bl_idx) if bl_idx else np.zeros((0, 0)))
    prog.tick(0, force=True)

    for name, arr in [("main_idx", main_idx), ("a_idx", a_idx), ("b_idx", b_idx), ("c_idx", c_idx),
                      ("d_idx", d_idx)]:
        np.save(os.path.join(out_dir, f"{name}{rank}.npy"), np.stack(arr) if arr else np.zeros((0, 0)))
    res["sums"] = {"a": a_sum, "b": b_sum, "c": c_sum, "d": d_sum}
    with open(os.path.join(out_dir, f"rank{rank}.json"), "w") as f:
        json.dump(res, f)
    if use_torch:
        import torch.distributed as dist
        dist.barrier()
        dist.destroy_process_group()


_MAP_CLS = None


def _map_patches_cls():
    """Map style Dataset over a PatchDataset, defined at module level so spawned workers can unpickle it."""
    global _MAP_CLS
    if _MAP_CLS is None:
        import torch
        from torch.utils.data import Dataset

        class MapPatches(Dataset):
            def __init__(self, d, seed):
                self.d, self.seed = d, seed

            def __len__(self):
                return len(self.d)

            def __getitem__(self, i):
                return torch.from_numpy(self.d.sample(int(i), epoch=0, seed=self.seed)), int(i)

        MapPatches.__qualname__ = "MapPatches"
        globals()["MapPatches"] = MapPatches
        _MAP_CLS = MapPatches
    return _MAP_CLS


def run_baseline(ds, cfg, rank, world, prog, device):
    """The standard way: map style Dataset, DistributedSampler, DataLoader with batch_size per GPU."""
    import torch
    from torch.utils.data import DataLoader, DistributedSampler

    mds = _map_patches_cls()(ds, cfg["seed"])
    sampler = DistributedSampler(mds, num_replicas=world, rank=rank, shuffle=True, seed=cfg["seed"], drop_last=True)
    workers = cfg["workers"]
    kw = {"batch_size": cfg["batch"], "sampler": sampler, "num_workers": workers, "drop_last": True,
          "pin_memory": bool(cfg["pin_memory"] and torch.cuda.is_available())}
    if workers > 0:
        kw["prefetch_factor"] = cfg["prefetch"]
        kw["multiprocessing_context"] = cfg["mp_context"]
    dl = DataLoader(mds, **kw)
    steps = cfg["steps"]

    def gen():
        n = 0
        epoch = 0
        while True:
            sampler.set_epoch(epoch)
            for b, i in dl:
                yield b, i
                n += 1
                if n >= steps:
                    return
            epoch += 1

    m, idx, _ = run_loader(gen(), steps, prog, False, device, cfg["warmup"])
    m["per_worker_samples_per_s"] = m["samples_per_s"] / max(1, workers)
    m["per_worker_gb_per_s"] = m["gb_per_s"] / max(1, workers)
    return m, idx


def _aggregate(per_rank: list[dict], key: str, workers: int) -> dict:
    rs = [r[key] for r in per_rank]
    samples = sum(r["samples"] for r in rs)
    nbytes = sum(r["bytes"] for r in rs)
    wall = max(r["wall_s"] for r in rs)
    return {
        "samples_per_s": samples / wall,
        "gb_per_s": nbytes / wall / 1e9,
        "per_gpu_samples_per_s": float(np.mean([r["samples_per_s"] for r in rs])),
        "per_gpu_gb_per_s": float(np.mean([r["gb_per_s"] for r in rs])),
        "per_worker_samples_per_s": float(np.mean([r["samples_per_s"] for r in rs])) / max(1, workers),
        "per_worker_gb_per_s": float(np.mean([r["gb_per_s"] for r in rs])) / max(1, workers),
        "wall_s": wall,
        "per_rank": rs,
    }


def _digest_of(rank_arrays: list[np.ndarray]) -> tuple[str, list[str]]:
    rank_digests = [order_digest(list(a)) for a in rank_arrays]
    h = hashlib.sha256("".join(rank_digests).encode()).hexdigest()
    return h, rank_digests


def _check(ok, detail):
    return {"pass": bool(ok), "detail": detail}


def evaluate(cfg: dict, out_dir: str) -> dict:
    world = cfg["gpus"]
    ranks = [json.load(open(os.path.join(out_dir, f"rank{r}.json"))) for r in range(world)]
    load = lambda name: [np.load(os.path.join(out_dir, f"{name}{r}.npy")) for r in range(world)]  # noqa: E731
    main, a, b, c, d = (load(n) for n in ("main_idx", "a_idx", "b_idx", "c_idx", "d_idx"))
    gb = cfg["batch"] * world
    ds_len = cfg["n_samples"]
    order = GlobalOrder(ds_len, gb, cfg["seed"], "drop_last")

    if cfg["inject_fault"] == "dup" and world > 1:
        main[1][0] = main[0][0]
    controls = {}
    # (a) union exact, scalar path.
    bad = []
    for s in range(cfg["steps"]):
        e, st = divmod(s, order.steps_per_epoch)
        want = [order.index_at(e, st * gb + j) for j in range(gb)]
        merged = np.empty(gb, dtype=np.int64)
        for r in range(world):
            merged[r::world] = main[r][s]
        if merged.tolist() != want:
            bad.append(s)
    controls["union_exact"] = _check(not bad and len(main[0]) == cfg["steps"],
                                     {"steps_checked": cfg["steps"], "bad_steps": bad[:10]})
    da, _ = _digest_of(a)
    db, _ = _digest_of(b)
    dc, _ = _digest_of(c)
    sa = [x for r in ranks for x in r["sums"]["a"]]
    sb = [x for r in ranks for x in r["sums"]["b"]]
    controls["same_seed_identical"] = _check(da == db and sa == sb,
                                             {"digest_a": da, "digest_b": db, "bytes_equal": sa == sb})
    controls["other_seed_differs"] = _check(dc != da, {"digest_seed": da, "digest_seed_plus_1": dc})
    k = cfg["resume_at"]
    tail_ok = all(np.array_equal(d[r], a[r][k:]) and ranks[r]["sums"]["d"] == ranks[r]["sums"]["a"][k:]
                  for r in range(world))
    controls["resume_tail_exact"] = _check(tail_ok, {"resume_at": k, "tail_steps": cfg["control_steps"] - k,
                                                                "resumed_workers": cfg["workers"] + 1})
    shared = min(cfg["steps"], cfg["control_steps"])
    controls["main_matches_control"] = _check(all(np.array_equal(main[r][:shared], a[r][:shared])
                                                            for r in range(world)), {"shared_steps": shared})
    ours = _aggregate(ranks, "ours", cfg["workers"])
    ours["order_digest"], ours["rank_digests"] = _digest_of(main)
    ours["worker_capacity_samples_per_s"] = float(np.mean([r["worker_capacity_samples_per_s"] for r in ranks]))
    ours["worker_capacity_gb_per_s"] = float(np.mean([r["worker_capacity_gb_per_s"] for r in ranks]))
    rec = {"ours": ours, "baseline": None, "speedup_samples_per_s": None, "controls": controls,
           "all_controls_pass": all(v["pass"] for v in controls.values()),
           "pin_memory_effective": ranks[0].get("pin_memory_effective", False),
           "devices": [r["device"] for r in ranks]}
    if cfg["baseline"]:
        bl = _aggregate(ranks, "baseline", cfg["workers"])
        bl["order_digest"], bl["rank_digests"] = _digest_of(load("bl_idx"))
        rec["baseline"] = bl
        rec["speedup_samples_per_s"] = ours["samples_per_s"] / bl["samples_per_s"]
    return rec


def host_info() -> dict:
    info = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
            "cpu_count": os.cpu_count()}
    try:
        info["affinity_cpus"] = len(os.sched_getaffinity(0))
    except AttributeError:
        pass
    return info


def versions() -> dict:
    v = {"scrollperf": scrollperf_version, "numpy": np.__version__, "torch": None, "zarr": None, "cuda": None}
    try:
        import torch
        v["torch"] = torch.__version__
        v["cuda"] = torch.version.cuda
        if torch.cuda.is_available():
            v["gpus"] = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
    except ImportError:
        pass
    try:
        import zarr
        v["zarr"] = zarr.__version__
    except ImportError:
        pass
    return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", choices=["synthetic", "memmap", "zarr"], default="synthetic")
    ap.add_argument("--path", help="raw file for memmap, or zarr array path; a synthetic one is written if omitted")
    ap.add_argument("--shape", type=int, nargs=3, default=[128, 256, 256])
    ap.add_argument("--dtype", default="uint8")
    ap.add_argument("--patch", type=int, nargs="+", default=[64])
    ap.add_argument("--stride", type=int, nargs="+", default=None, help="grid stride (default: half the patch)")
    ap.add_argument("--batch", type=int, default=8, help="batch per GPU rank; global batch is batch x gpus")
    ap.add_argument("--gpus", type=int, default=2, help="ranks (GPUs, or simulated ranks without CUDA)")
    ap.add_argument("--workers", type=int, default=2, help="loader workers per rank")
    ap.add_argument("--steps", type=int, default=40, help="measured steps per rank")
    ap.add_argument("--warmup", type=int, default=2, help="steps excluded from timing")
    ap.add_argument("--prefetch", type=int, default=2, help="prefetch factor")
    ap.add_argument("--no-pin-memory", dest="pin_memory", action="store_false")
    ap.add_argument("--augment", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--control-steps", type=int, default=8)
    ap.add_argument("--resume-at", type=int, default=None, help="resume control step k (default: control_steps // 2)")
    ap.add_argument("--no-baseline", dest="baseline", action="store_false")
    ap.add_argument("--no-torch", action="store_true", help="numpy thread loader and plain processes")
    ap.add_argument("--mp-context", default="fork" if "fork" in mp.get_all_start_methods() else "spawn",
                    help="start method for DataLoader workers, same for ours and baseline")
    ap.add_argument("--inject-fault", choices=["none", "dup", "seed"], default="none",
                    help="break one control on purpose to show it can fail (dup: rank 1 repeats rank 0's first "
                         "batch; seed: the other seed run reuses the seed)")
    ap.add_argument("--out", help="append the JSON record to this file")
    args = ap.parse_args(argv)

    use_torch = _have_torch() and not args.no_torch
    patch = args.patch * 3 if len(args.patch) == 1 else args.patch
    stride = (args.stride * 3 if len(args.stride) == 1 else args.stride) if args.stride else [max(1, p // 2)
                                                                                                 for p in patch]
    cs = max(2, args.control_steps)
    cfg = {
        "source": args.source, "path": args.path, "shape": args.shape, "dtype": args.dtype, "patch": patch,
        "stride": stride, "batch": args.batch, "gpus": args.gpus, "workers": args.workers, "steps": args.steps,
        "warmup": min(args.warmup, max(0, args.steps - 1)), "prefetch": args.prefetch,
        "pin_memory": args.pin_memory, "augment": args.augment, "seed": args.seed, "control_steps": cs,
        "resume_at": args.resume_at if args.resume_at is not None else cs // 2,
        "baseline": args.baseline and use_torch, "use_torch": use_torch, "mp_context": args.mp_context,
        "inject_fault": args.inject_fault,
        "loader": "ShardedTorchLoader" if use_torch else "ShardedLoader(threads)",
        "baseline_loader": "DataLoader+DistributedSampler" if args.baseline and use_torch else None,
    }
    if not 0 <= cfg["resume_at"] < cs:
        ap.error("--resume-at must be in [0, control_steps)")

    with tempfile.TemporaryDirectory(prefix="scrollperf_bench_") as tmp:
        if args.source != "synthetic" and not args.path:
            vol = synthetic_volume(tuple(args.shape), np.dtype(args.dtype))
            if args.source == "memmap":
                cfg["path"] = os.path.join(tmp, "volume.raw")
                vol.tofile(cfg["path"])
            else:
                import zarr
                cfg["path"] = os.path.join(tmp, "volume.zarr")
                z = zarr.create_array(store=cfg["path"], shape=vol.shape, chunks=(64, 64, 64), dtype=vol.dtype)
                z[:] = vol
            cfg["path_synthetic"] = True
        probe = open_volume(cfg)
        cfg["shape"] = list(probe.shape)
        cfg["dtype"] = str(np.dtype(probe.dtype))
        ds = PatchDataset(probe, patch, stride=stride)
        cfg["n_samples"] = len(ds)
        cfg["patch_bytes"] = ds.patch_nbytes
        del probe, ds
        order = GlobalOrder(cfg["n_samples"], args.batch * args.gpus, args.seed, "drop_last")
        if order.steps_per_epoch == 0:
            ap.error("volume too small for one global batch")

        ctx = mp.get_context("spawn")
        barrier = ctx.Barrier(args.gpus)
        procs = [ctx.Process(target=_rank_main, args=(r, cfg, tmp, barrier)) for r in range(args.gpus)]
        t0 = time.time()
        for p in procs:
            p.start()
        for p in procs:
            p.join()
        failed = [p.exitcode for p in procs if p.exitcode != 0]
        if failed:
            print(f"rank process failed with exit codes {failed}", file=sys.stderr)
            return 2
        rec = {
            "schema": SCHEMA,
            "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "host": host_info(),
            "versions": versions(),
            "settings": {k: v for k, v in cfg.items() if k != "path" or not cfg.get("path_synthetic")},
            "order": order.describe(),
            "total_wall_s": time.time() - t0,
        }
        rec.update(evaluate(cfg, tmp))
    line = json.dumps(rec, sort_keys=True)
    print(line)
    if args.out:
        with open(args.out, "a") as f:
            f.write(line + "\n")
    return 0 if rec["all_controls_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
