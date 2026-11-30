"""Selectable AFV tracer backend: Qual's original AVF_SPLINE_GENERATOR or fibrs, with parity, runtime and memory.

  python3 afv_backend.py pins                                    # the pinned revisions, licences and hashes
  python3 afv_backend.py trace --backend original|fibrs --out OUT.afv --work DIR [--original-path DIR]
                               [--fibrs BIN] [--device cpu] [--threads N] -- TRACER ARGS (no --output/--work-dir)
  python3 afv_backend.py compare A.afv B.afv [--dist 1 2 4] [--json OUT]
  python3 afv_backend.py bench --input-args JSON --out DIR [--backends original fibrs] [--threads N]

fibrs (praveenperera, Apache-2.0) is a drop-in for avf-spline-generator 0.2.0: both programs take the same flags, so
`trace` passes the tracer arguments through unchanged and only picks the program, and `bench` runs both on one input.

`compare` first checks logical identity table by table, ignoring only the per-run metadata uuid (the AFV writer
stores a fresh uuid4 each run, so file hashes cannot show parity), then checks every fibre's family and points bit
for bit, then, when they differ, afv_compare's length-weighted recall and precision at fixed distances. Neither file
is ground truth: agreement is a check between two programs on one prediction, never an accuracy measure. Every fibre
is model output, never a reading.
"""
import argparse
import hashlib
import json
import os
import resource
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Pins checked 21 Nov 2026 (git rev-parse in fresh clones; licences read from each repository's LICENSE).
PINS = {
    "fibrs": {"repo": "https://github.com/praveenperera/fibrs", "tag": "v0.4.2",
              "commit": "546e3bd621d3796d22bbc94ab025effabe7ccda6", "license": "Apache-2.0",
              "pypi": "fibrs==0.4.2", "drop_in_for": "avf-spline-generator 0.2.0 @ bee798f",
              "wheel_sha256": {"fibrs-0.4.2-py3-none-manylinux_2_28_x86_64.whl":
                               "bb122d168758d445438c15732c88bdaa4e353965851fb9c6783ade4b6bcb3f3b"}},
    "original": {"repo": "https://github.com/Qualzz/AVF_SPLINE_GENERATOR", "license": "Apache-2.0",
                 "commits": {"bee798f72751169065fe020d4ad02c52519c2d2b": "0.2.0 (main), the revision fibrs matches",
                             "3c8b73628ca56cb28042b9b2e79439b2e1c693d2": "the parent of bee798f (one commit before 0.2.0)"}},
}

UUID_KEYS = {"uuid"}


def fibres(path):
    """(family, float64 points) of every fibre of an AFV, in id order."""
    import numpy as np
    db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    fam = dict(db.execute("SELECT id, family FROM fibers"))
    out = {}
    for fid, blob in db.execute("SELECT fiber_id, points FROM blocks ORDER BY fiber_id, first_segment"):
        p = np.frombuffer(blob, "<f8").reshape(-1, 3)
        if fid in out:
            out[fid].append(p[1:])
        else:
            out[fid] = [p]
    db.close()
    return [(fam[k], np.concatenate(out[k])) for k in sorted(out)]


def same(a, b):
    """Exact comparison of two AFV files: counts, then each fibre's family and points in id order."""
    import numpy as np
    fa, fb = fibres(a), fibres(b)
    res = {"a": str(a), "b": str(b), "fibres_a": len(fa), "fibres_b": len(fb),
           "points_a": int(sum(len(p) for _, p in fa)), "points_b": int(sum(len(p) for _, p in fb))}
    diff = [i for i, (x, y) in enumerate(zip(fa, fb))
            if x[0] != y[0] or x[1].shape != y[1].shape or not np.array_equal(x[1], y[1])]
    res["fibres_differing"] = len(diff) + abs(len(fa) - len(fb))
    res["first_differing"] = diff[:5]
    res["identical"] = res["fibres_differing"] == 0
    return res


def tracer_cmd(backend, out, work, tracer_args, original_path=None, fibrs_bin=None, device="cpu", threads=None,
               py=sys.executable):
    """The command line for one backend. Both get identical tracer flags; fibrs gets --device (its default is auto,
    the original's is cpu, so cpu is passed to match the original's default output)."""
    args = [*tracer_args, "--output", str(out), "--work-dir", str(work)]
    if threads:
        args += ["--threads", str(threads)]
    if backend == "original":
        return [py, "-m", "avf_spline_generator", *args], ({"PYTHONPATH": str(original_path)} if original_path
                                                               else {})
    if backend == "fibrs":
        exe = [str(fibrs_bin)] if fibrs_bin else [py, "-m", "fibrs"]
        return [*exe, *args, "--device", device], {}
    raise ValueError(f"unknown backend {backend!r}: original or fibrs")


def run_measured(cmd, extra_env=None, log=None):
    """Run cmd as a child; wall time and the child's peak resident set (ru_maxrss of wait4, KiB on Linux)."""
    env = dict(os.environ)
    for k, v in (extra_env or {}).items():
        env[k] = v + (os.pathsep + env[k] if k == "PYTHONPATH" and env.get(k) else "")
    t0 = time.time()
    fh = open(log, "w") if log else None
    p = subprocess.Popen(cmd, env=env, stdout=fh or subprocess.DEVNULL, stderr=subprocess.STDOUT)
    _, status, ru = os.wait4(p.pid, 0)
    wall = time.time() - t0
    if fh:
        fh.close()
    rc = os.waitstatus_to_exitcode(status)
    p.returncode = rc
    kib = ru.ru_maxrss if sys.platform != "darwin" else ru.ru_maxrss // 1024
    return {"returncode": rc, "wall_s": round(wall, 2), "user_s": round(ru.ru_utime, 2),
            "sys_s": round(ru.ru_stime, 2), "peak_rss_mib": round(kib / 1024, 1)}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def logical(path):
    """Per-table digests of an AFV file and its metadata without the uuid."""
    db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    # an R-tree's shadow tables hold its node layout, which may differ between SQLite builds for the same rows;
    # the virtual table itself is compared row by row
    virtual = [t for t in tables if "VIRTUAL" in (db.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,))
                                                  .fetchone()[0] or "").upper()]
    tables = [t for t in tables if not any(t in (f"{v}_node", f"{v}_parent", f"{v}_rowid") for v in virtual)]
    out = {"tables": {}}
    for t in tables:
        cols = [r[1] for r in db.execute(f"PRAGMA table_info({t})")]
        if t == "metadata" and "key" in cols:
            rows = db.execute("SELECT * FROM metadata ORDER BY key").fetchall()
            kept = [r for r in rows if r[cols.index("key")] not in UUID_KEYS]
            out["metadata"] = {r[cols.index("key")]: r[cols.index("value")] for r in kept}
            rows = kept
        else:
            order = "id" if "id" in cols else ", ".join(cols)
            rows = db.execute(f"SELECT * FROM {t} ORDER BY {order}").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(repr(r).encode())
        out["tables"][t] = {"rows": len(rows), "sha256": h.hexdigest()}
    db.close()
    return out


def family_stats(path):
    """Fibres, points and polyline length (native voxels) per family."""
    import numpy as np
    st = {}
    for fam, p in fibres(path):
        s = st.setdefault(fam, {"fibres": 0, "points": 0, "length_vox": 0.0})
        s["fibres"] += 1
        s["points"] += len(p)
        s["length_vox"] += float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) if len(p) > 1 else 0.0
    for s in st.values():
        s["length_vox"] = round(s["length_vox"], 1)
    return st


def bounds(path):
    db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    r = db.execute("SELECT min(min_x), max(max_x), min(min_y), max(max_y), min(min_z), max(max_z) "
                   "FROM block_bounds").fetchone()
    db.close()
    return r


def compare(a, b, dists=(1, 2, 4)):
    la, lb = logical(a), logical(b)
    differing = sorted(t for t in set(la["tables"]) | set(lb["tables"])
                       if la["tables"].get(t) != lb["tables"].get(t))
    meta_diff = {k: [la.get("metadata", {}).get(k), lb.get("metadata", {}).get(k)]
                 for k in set(la.get("metadata", {})) | set(lb.get("metadata", {}))
                 if la.get("metadata", {}).get(k) != lb.get("metadata", {}).get(k)}
    res = {"a": str(a), "b": str(b), "logically_identical": not differing, "tables_differing": differing,
           "metadata_differing": meta_diff, "exact": same(a, b), "stats_a": family_stats(a),
           "stats_b": family_stats(b)}
    if differing:
        sys.path.insert(0, str(HERE))
        from afv_compare import compare as near
        ba, bb = bounds(a), bounds(b)
        if None not in ba and None not in bb:
            box = [min(ba[0], bb[0]), max(ba[1], bb[1]) + 1, min(ba[2], bb[2]), max(ba[3], bb[3]) + 1,
                   min(ba[4], bb[4]), max(ba[5], bb[5]) + 1]
            res["near"] = near(a, b, box, 0, list(dists))
    return res


def trace(a, tracer_args):
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    cmd, extra = tracer_cmd(a.backend, a.out, a.work, tracer_args, a.original_path, a.fibrs, a.device, a.threads)
    rec = {"backend": a.backend, "cmd": cmd, **run_measured(cmd, extra, log=str(a.out) + ".log")}
    if rec["returncode"] == 0 and not Path(a.out).exists():
        rec["returncode"], rec["error"] = 2, "tracer exited 0 but wrote no AFV"
    if rec["returncode"] == 0:
        rec["afv_sha256"] = sha256(a.out)
        rec["stats"] = family_stats(a.out)
    Path(str(a.out) + ".run.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))
    return rec


def bench(a):
    """Each backend once per thread count on one input, then pairwise compare against the original."""
    spec = json.loads(Path(a.input_args).read_text())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for threads in a.threads:
        for be in a.backends:
            tag = f"{be}-t{threads}" + (f"-{a.device}" if be == "fibrs" else "")
            ns = argparse.Namespace(backend=be, out=str(out / f"{tag}.afv"), work=str(out / f"{tag}-work"),
                                    original_path=a.original_path, fibrs=a.fibrs, device=a.device, threads=threads)
            rows.append({"tag": tag, "threads": threads, **trace(ns, spec["args"])})
    base = {r["threads"]: r for r in rows if r["backend"] == "original" and r["returncode"] == 0}
    cmp = []
    for r in rows:
        o = base.get(r["threads"])
        if r["backend"] != "original" and o and r["returncode"] == 0 and "stats" in o and "stats" in r:
            c = compare(out / f"{o['tag']}.afv", out / f"{r['tag']}.afv", a.dist)
            c["speedup_wall"] = round(o["wall_s"] / r["wall_s"], 2) if r["wall_s"] else None
            cmp.append(c)
    res = {"input": spec, "pins": PINS, "runs": rows, "compare": cmp, "host": host()}
    (out / "bench.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({"bench": str(out / "bench.json"),
                      "identical": [c["logically_identical"] for c in cmp]}))
    return res


def host():
    info = {"cpus": os.cpu_count(), "platform": sys.platform}
    try:
        info["mem_total_gib"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError):
        pass
    try:
        info["cpu"] = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        pass
    try:
        g = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                           text=True, timeout=20)
        info["gpu"] = g.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        info["gpu"] = None
    return info


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    tracer_args = []
    if "--" in argv:
        i = argv.index("--")
        argv, tracer_args = argv[:i], argv[i + 1:]
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pins")
    t = sub.add_parser("trace")
    t.add_argument("--backend", choices=["original", "fibrs"], required=True)
    t.add_argument("--out", required=True)
    t.add_argument("--work", required=True)
    for q in (t,):
        q.add_argument("--original-path", help="PYTHONPATH holding avf_spline_generator (a pip --target dir)")
        q.add_argument("--fibrs", help="fibrs binary (default: python -m fibrs)")
        q.add_argument("--device", default="cpu", choices=["cpu", "cuda", "auto"])
        q.add_argument("--threads", type=int)
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--dist", type=float, nargs="+", default=[1, 2, 4])
    c.add_argument("--json")
    b = sub.add_parser("bench")
    b.add_argument("--input-args", required=True, help='JSON {"name": ..., "args": [tracer flags]}')
    b.add_argument("--out", required=True)
    b.add_argument("--backends", nargs="+", default=["original", "fibrs"])
    b.add_argument("--threads", type=int, nargs="+", default=[4])
    b.add_argument("--original-path")
    b.add_argument("--fibrs")
    b.add_argument("--device", default="cpu", choices=["cpu", "cuda", "auto"])
    b.add_argument("--dist", type=float, nargs="+", default=[1, 2, 4])
    a = p.parse_args(argv)
    if a.cmd == "pins":
        print(json.dumps(PINS, indent=1))
    elif a.cmd == "trace":
        return 0 if trace(a, tracer_args)["returncode"] == 0 else 1
    elif a.cmd == "compare":
        r = compare(a.a, a.b, a.dist)
        if a.json:
            Path(a.json).write_text(json.dumps(r, indent=1))
        print(json.dumps(r))
        return 0 if r["logically_identical"] else 3
    elif a.cmd == "bench":
        bench(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
