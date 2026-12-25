"""Find thread settings for the Mac a job runs on: read the chip, time it, print settings and fixed GPU memory limits.

  python -m kit.macprof show [--json]                       chip, cores by kind, memory, GPU cores, numpy and torch
  python -m kit.macprof bench [--quick] [--out DIR] [--json] time numpy, torch CPU and MPS at several thread counts
  python -m kit.macprof env [heavy|light|gentle] [--json]   the environment for a job of that kind on this Mac

Nothing here names a chip: cores, memory and GPU cores come from `sysctl` and `ioreg`, so the same commands fit any
Apple silicon Mac. On another system it counts every core as a fast one and skips the GPU.

Modes for `env`:

  heavy   the job may use the whole CPU: the thread count `bench` measured as best, else every core that is not an
          efficiency core.
  light   somebody is using the Mac: three quarters of those cores, leaving at least two free where there are enough.
  gentle  a job in the background: as many threads as there are efficiency cores; on a chip without them, as many as
          its last kind of core has.

`bench` runs each probe in its own Python process, because BLAS and OpenMP read their thread counts once at load.
On a Mac it saves `macprof-bench.json` (every timing) and `profile.json` in MACPROF_HOME (default
~/.cache/macprof), which `env heavy` then reads. Files there that are not its own are never replaced. Timings only:
made-up arrays, and nothing leaves the machine. Standard library at import; numpy and torch are imported only inside
the probes, by the Python that --python names.

Exit codes: 0 done; 2 bad arguments, or an output name in use; 4 a probe failed (its error is in the record), or the
Python given to `show` did not answer.
"""
import argparse
import datetime as _dt
import json
import os
import platform
import re
import subprocess
import sys
import tempfile

THREAD_VARS = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
               "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS")
MODES = ("heavy", "light", "gentle")
HOME_VAR = "MACPROF_HOME"
SCHEMA = 1
KIND = "kit-macprof-bench"
PROFILE_KIND = "kit-macprof-profile"


class MacprofError(RuntimeError):
    """An output name that holds somebody else's file."""


def _out(argv, timeout=10):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _sysctl(name):
    v = _out(["sysctl", "-n", name]).strip()
    return v or None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_gpu_cores(text):
    """`ioreg -rc AGXAccelerator -d 1` -> the GPU core count, or None."""
    m = re.search(r'"gpu-core-count"\s*=\s*(\d+)', text or "")
    return int(m.group(1)) if m else None


def hardware(sysctl=None, ioreg_text=None, system=None):
    """What this machine is. `sysctl` (name -> value) and `ioreg_text` are for tests; read live when None.

    perflevel0 is the fastest core kind on Apple Silicon. See `split_cores` for how kinds are counted. Off a Mac the
    core split is unknown and every core counts as a fast core.
    """
    system = system or platform.system()
    hw = {"system": system, "machine": platform.machine(),
          "logical_cpus": os.cpu_count()}
    if system != "Darwin" and sysctl is None:
        hw.update({"chip": platform.processor() or None, "levels": [], "p_cores": os.cpu_count(), "e_cores": 0,
                   "top_cores": os.cpu_count(),
                   "memory_gb": _linux_mem_gb(), "gpu_cores": None, "macos": None, "model": None})
        return hw
    get = (lambda k: sysctl.get(k)) if sysctl is not None else _sysctl
    levels = []
    for i in range(_int(get("hw.nperflevels")) or 0):
        levels.append({"name": get(f"hw.perflevel{i}.name"), "cores": _int(get(f"hw.perflevel{i}.physicalcpu")),
                       "l2_mb": round((_int(get(f"hw.perflevel{i}.l2cachesize")) or 0) / 2 ** 20, 1)})
    mem = _int(get("hw.memsize"))
    hw.update({
        "chip": get("machdep.cpu.brand_string"),
        "model": get("hw.model"),
        "levels": levels,
        **split_cores(levels, _int(get("hw.physicalcpu"))),
        "memory_gb": round(mem / 2 ** 30) if mem else None,
        "gpu_cores": parse_gpu_cores(ioreg_text if ioreg_text is not None
                                     else _out(["ioreg", "-rc", "AGXAccelerator", "-d", "1"])),
        "macos": platform.mac_ver()[0] or None,
    })
    return hw


def split_cores(levels, physical=None):
    """p_cores (every core that is not an efficiency core), e_cores and top_cores (perflevel0) from the perflevels.

    A kind counts as efficiency only when macOS names it so, since a chip can have two kinds that are both fast. When
    the names are missing and there are two or more kinds, the last kind is taken as efficiency.
    """
    if not levels:
        return {"p_cores": physical, "e_cores": 0, "top_cores": physical}
    if any(v.get("name") for v in levels):
        eff = [v for v in levels if "efficien" in (v.get("name") or "").lower()]
    else:
        eff = levels[-1:] if len(levels) > 1 else []
    e = sum(v.get("cores") or 0 for v in eff)
    total = sum(v.get("cores") or 0 for v in levels)
    return {"p_cores": total - e, "e_cores": e, "top_cores": levels[0].get("cores")}


def _linux_mem_gb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 2 ** 20)
    except OSError:
        pass
    return None


def formula_threads(hw, mode):
    """Thread count for a mode from core counts alone (used until `bench` has measured this machine)."""
    p = hw.get("p_cores") or hw.get("logical_cpus") or 1
    e = hw.get("e_cores") or 0
    if mode == "heavy":
        return p
    if mode == "light":
        return min(p, max(2, min(p - 2, round(0.75 * p))))
    if mode == "gentle":
        if e:
            return e
        levels = hw.get("levels") or []
        return max(1, (levels[-1].get("cores") or 1) if len(levels) > 1 else p // 4)
    raise ValueError(f"unknown mode {mode!r}")


def home():
    """The folder of the saved profile."""
    return os.path.expanduser(os.environ.get(HOME_VAR) or "~/.cache/macprof")


def load_profile(hw, path=None):
    """The measured profile for this chip, or None (missing, unreadable, or measured on another chip)."""
    path = path or os.path.join(home(), "profile.json")
    try:
        with open(path) as f:
            prof = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(prof, dict) or prof.get("kind") != PROFILE_KIND:
        return None
    if prof.get("chip") != hw.get("chip") or prof.get("p_cores") != hw.get("p_cores"):
        return None
    return prof


def check_free(path, kind):
    """Refuse a path that holds anything but an earlier file of this kind."""
    if not os.path.lexists(path):
        return
    try:
        with open(path) as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if not isinstance(old, dict) or old.get("kind") != kind:
        raise MacprofError(f"{path}: holds a file this tool did not write; move it or choose another folder")


def _save(path, doc):
    part = f"{path}.{os.getpid()}.part"
    with open(part, "x") as f:
        json.dump(doc, f, indent=2)
    os.replace(part, path)


def threads_for(mode, hw=None, profile=None):
    """(threads, source) for a mode: `heavy` takes the measured best when this chip has a profile."""
    hw = hw or hardware()
    if mode == "heavy":
        prof = profile if profile is not None else load_profile(hw)
        best = (prof or {}).get("best_threads")
        if isinstance(best, int) and best > 0:
            return best, "measured"
    return formula_threads(hw, mode), "cores"


def env_for(mode, hw=None, profile=None):
    """The environment variables for a job of this mode on this machine.

    Only thread counts and the MPS allocator's limits are set. PYTORCH_ENABLE_MPS_FALLBACK is never set: a silent CPU
    fallback hides that an operation did not run on the GPU. Heavy jobs keep torch's own memory limit (1.7 times the
    recommended working set). Light and gentle jobs get 0.8, so a job fails with an error before it pushes the Mac
    into swap. The low watermark must not be above the high one, or torch stops with "invalid low watermark ratio",
    and its default is 1.4, so it is set too.
    """
    hw = hw or hardware()
    n, source = threads_for(mode, hw, profile)
    env = {k: str(n) for k in THREAD_VARS}
    if mode != "heavy":
        env["PYTORCH_MPS_HIGH_WATERMARK_RATIO"] = "0.8"
        env["PYTORCH_MPS_LOW_WATERMARK_RATIO"] = "0.6"
    return env, {"mode": mode, "threads": n, "source": source, "chip": hw.get("chip")}


# Probes: each runs as `python -c PROBE` in a child with the thread variables set, and prints one JSON line.

PROBE_NUMPY = r"""
import json, time, numpy as np
def best(f, k):
    f(); ts = []
    for _ in range(k):
        t = time.perf_counter(); f(); ts.append(time.perf_counter() - t)
    return min(ts)
R = {}
try:
    cfg = np.show_config(mode="dicts")
    R["blas"] = cfg.get("Build Dependencies", {}).get("blas", {}).get("name")
except Exception as e:
    R["blas"] = None
R["numpy"] = np.__version__
n = N
for dt in ("float32", "float64"):
    a = np.random.default_rng(0).standard_normal((n, n)).astype(dt); b = a.T.copy()
    R["matmul_%s_gflops" % dt] = round(2 * n ** 3 / best(lambda: a @ b, K) / 1e9, 1)
x = np.ones(MB * 2 ** 20 // 8); y = np.empty_like(x)
R["copy_gbs"] = round(2 * x.nbytes / best(lambda: np.copyto(y, x), K) / 1e9, 1)
print(json.dumps(R))
"""

PROBE_TORCH_CPU = r"""
import json, os, time
try:
    import torch
except ImportError:
    print(json.dumps({"skipped": "no torch in this Python"})); raise SystemExit
torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))
def best(f, k):
    f(); ts = []
    for _ in range(k):
        t = time.perf_counter(); f(); ts.append(time.perf_counter() - t)
    return min(ts)
R = {"torch": torch.__version__, "threads": torch.get_num_threads()}
g = torch.Generator().manual_seed(0)
a = torch.randn(N, N, generator=g)
R["matmul_float32_gflops"] = round(2 * N ** 3 / best(lambda: a @ a, K) / 1e9, 1)
conv = torch.nn.Conv3d(16, 32, 3, padding=1).eval()
x = torch.randn(1, 16, C, C, C, generator=g)
with torch.inference_mode():
    R["conv3d_ms"] = round(1000 * best(lambda: conv(x), K), 1)
print(json.dumps(R))
"""

PROBE_MPS = r"""
import json, time
try:
    import torch
except ImportError:
    print(json.dumps({"skipped": "no torch in this Python"})); raise SystemExit
R = {"torch": torch.__version__, "mps": bool(torch.backends.mps.is_available())}
if not R["mps"]:
    print(json.dumps(R)); raise SystemExit
dev = torch.device("mps"); sync = torch.mps.synchronize
def best(f, k):
    f(); sync(); ts = []
    for _ in range(k):
        t = time.perf_counter(); f(); sync(); ts.append(time.perf_counter() - t)
    return min(ts)
try:
    R["recommended_max_gb"] = round(torch.mps.recommended_max_memory() / 2 ** 30, 1)
except Exception:
    R["recommended_max_gb"] = None
torch.manual_seed(0)
for dt in (torch.float32, torch.float16, torch.bfloat16):
    name = str(dt).split(".")[1]
    try:
        a = torch.randn(N, N, device=dev, dtype=dt)
        R["matmul_%s_tflops" % name] = round(2 * N ** 3 / best(lambda: a @ a, K) / 1e12, 2)
    except Exception as e:
        R["matmul_%s_tflops" % name] = None; R["matmul_%s_error" % name] = str(e)[:200]
with torch.inference_mode():
    for dims in (2, 3):
        Conv = torch.nn.Conv2d if dims == 2 else torch.nn.Conv3d
        shape = (B, 32, S2, S2) if dims == 2 else (B, 16, C, C, C)
        conv = Conv(shape[1], 2 * shape[1], 3, padding=1).to(dev).eval()
        x = torch.randn(*shape, device=dev)
        R["conv%dd_fp32_ms" % dims] = round(1000 * best(lambda: conv(x), K), 2)
        cl = torch.channels_last if dims == 2 else torch.channels_last_3d
        try:
            conv_cl = conv.to(memory_format=cl); x_cl = x.contiguous(memory_format=cl)
            R["conv%dd_fp32_channels_last_ms" % dims] = round(1000 * best(lambda: conv_cl(x_cl), K), 2)
        except Exception as e:
            R["conv%dd_fp32_channels_last_ms" % dims] = None
        try:
            conv16 = Conv(shape[1], 2 * shape[1], 3, padding=1).to(dev).half().eval(); x16 = x.half()
            R["conv%dd_fp16_ms" % dims] = round(1000 * best(lambda: conv16(x16), K), 2)
        except Exception as e:
            R["conv%dd_fp16_ms" % dims] = None
h = torch.ones(MB * 2 ** 20 // 4)
R["host_to_mps_gbs"] = round(h.nbytes / best(lambda: h.to(dev), K) / 1e9, 1)
d = h.to(dev)
R["mps_to_host_gbs"] = round(h.nbytes / best(lambda: d.cpu(), K) / 1e9, 1)
print(json.dumps(R))
"""

SIZES = {"full": {"N": 2048, "K": 7, "MB": 512, "C": 48, "B": 4, "S2": 192, "MPS_N": 4096},
         "quick": {"N": 1024, "K": 3, "MB": 128, "C": 32, "B": 2, "S2": 128, "MPS_N": 2048}}


def _probe_src(src, size, mps=False):
    """The probe with its sizes set as globals in front of it."""
    s = dict(SIZES[size])
    if mps:
        s["N"] = s["MPS_N"]
    return "".join(f"{k} = {s[k]}\n" for k in ("N", "K", "MB", "C", "B", "S2")) + src


def sweep_counts(hw):
    """Thread counts to time: 1, the efficiency cores, light, every performance core, every core (deduplicated)."""
    p = hw.get("p_cores") or 1
    e = hw.get("e_cores") or 0
    counts = {1, max(1, e), hw.get("top_cores") or p, formula_threads(hw, "light"), p, p + e}
    return sorted(c for c in counts if c >= 1)


def run_probe(src, threads, python=None, qos=None, timeout=600):
    """Run one probe; returns its JSON dict, or {"error": ...}."""
    env = dict(os.environ)
    for k in THREAD_VARS:
        env[k] = str(threads)
    argv = [python or sys.executable, "-c", src]
    if qos:
        argv = ["taskpolicy", "-c", qos] + argv if qos != "background" else ["taskpolicy", "-b"] + argv
    try:
        p = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": str(e)[:300]}
    if p.returncode != 0:
        return {"error": (p.stderr or p.stdout).strip()[-300:]}
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": "no JSON from probe: " + p.stdout[-200:]}


def pick_best(rows, key, tolerance=0.05):
    """The fewest threads within `tolerance` of the fastest row (higher `key` is faster)."""
    good = [r for r in rows if isinstance(r.get(key), (int, float))]
    if not good:
        return None
    top = max(r[key] for r in good)
    return min(r["threads"] for r in good if r[key] >= (1 - tolerance) * top)


def bench(size="full", python=None, hw=None, qos=True, log=None):
    """Time every probe and return the record; `failed` names the probes that did not work."""
    hw = hw or hardware()
    log = log or (lambda s: None)
    rec = {"schema": SCHEMA, "kind": KIND, "at": _dt.datetime.now(_dt.timezone.utc).isoformat(
        timespec="seconds"), "size": size, "hardware": hw,
        "load1_before": _load1(), "numpy": [], "torch_cpu": [], "mps": None, "qos": [], "failed": []}
    for t in sweep_counts(hw):
        log(f"numpy at {t} threads")
        r = run_probe(_probe_src(PROBE_NUMPY, size), t, python)
        r["threads"] = t
        rec["numpy"].append(r)
        log(f"torch CPU at {t} threads")
        r = run_probe(_probe_src(PROBE_TORCH_CPU, size), t, python)
        r["threads"] = t
        rec["torch_cpu"].append(r)
    if hw.get("system") == "Darwin":
        log("MPS")
        rec["mps"] = run_probe(_probe_src(PROBE_MPS, size, mps=True), formula_threads(hw, "light"), python)
        if qos:
            light = formula_threads(hw, "light")
            for q in ("utility", "background"):
                log(f"numpy at {light} threads under taskpolicy {q}")
                r = run_probe(_probe_src(PROBE_NUMPY, size), light, python, qos=q)
                r.update({"threads": light, "qos": q})
                rec["qos"].append(r)
    for part in ("numpy", "torch_cpu", "qos"):
        rec["failed"] += [f"{part}@{r.get('threads')}: {r['error']}" for r in rec[part] if "error" in r]
    if rec["mps"] and "error" in rec["mps"]:
        rec["failed"].append("mps: " + rec["mps"]["error"])
    rec["best_threads"] = {"numpy_matmul_float32": pick_best(rec["numpy"], "matmul_float32_gflops"),
                           "torch_matmul_float32": pick_best(rec["torch_cpu"], "matmul_float32_gflops")}
    rec["load1_after"] = _load1()
    return rec


def profile_from(rec):
    """The machine profile `env heavy` reads: the bench's chip, and the thread count that served both libraries."""
    hw = rec["hardware"]
    picks = [v for v in rec["best_threads"].values() if v]
    return {"schema": SCHEMA, "kind": PROFILE_KIND, "chip": hw.get("chip"), "p_cores": hw.get("p_cores"), "e_cores": hw.get("e_cores"),
            "memory_gb": hw.get("memory_gb"), "gpu_cores": hw.get("gpu_cores"), "measured_at": rec["at"],
            "best_threads": max(picks) if picks else None, "blas": (rec["numpy"][0] if rec["numpy"] else {}).get(
                "blas"), "bench": "macprof-bench.json"}


def _load1():
    try:
        return round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        return None


def show(python=None):
    """Hardware plus the numpy and torch the given Python would use (one quick child, no timing)."""
    hw = hardware()
    src = ("import json\nR={}\ntry:\n import numpy as np\n R['numpy']=np.__version__\n"
           " R['blas']=np.show_config(mode='dicts').get('Build Dependencies',{}).get('blas',{}).get('name')\n"
           "except Exception as e:\n R['numpy_error']=str(e)[:200]\n"
           "try:\n import torch\n R['torch']=torch.__version__\n R['mps']=bool(torch.backends.mps.is_available())\n"
           " R['torch_threads']=torch.get_num_threads()\nexcept Exception as e:\n R['torch_error']=str(e)[:200]\n"
           "print(json.dumps(R))")
    try:
        p = subprocess.run([python or sys.executable, "-c", src], capture_output=True, text=True, timeout=120)
        libs = json.loads(p.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        libs = {"error": f"could not ask {python or sys.executable} for its libraries"}
    return {"hardware": hw, "python": python or sys.executable, "libraries": libs,
            "profile": load_profile(hw), "env": {m: env_for(m, hw)[1] for m in MODES}}


def _lines_show(s):
    hw, lib = s["hardware"], s["libraries"]
    kinds = ", ".join(f"{v['cores']} {v['name']}" for v in hw.get("levels") or []) or f"{hw.get('p_cores')} cores"
    out = [f"chip         {hw.get('chip')} ({hw.get('model')})", f"cores        {kinds}",
           f"memory       {hw.get('memory_gb')} GB unified" if hw.get("system") == "Darwin"
           else f"memory       {hw.get('memory_gb')} GB", f"GPU cores    {hw.get('gpu_cores')}",
           f"macOS        {hw.get('macos')}", f"python       {s['python']}",
           f"numpy        {lib.get('numpy')} (BLAS {lib.get('blas')})",
           f"torch        {lib.get('torch')} (MPS {lib.get('mps')}, {lib.get('torch_threads')} threads by default)"]
    if lib.get("error"):
        out[-2:] = [f"failed       {lib['error']}"]
    if hw.get("system") == "Darwin" and hw.get("machine") == "arm64" and lib.get("torch") and not lib.get("mps"):
        out.append("warning      torch sees no MPS on Apple silicon: a sandbox can hide the GPU, and an Intel")
        out.append("             (Rosetta) or old torch has none; jobs would fall back to the CPU")
    if lib.get("blas") and "accelerate" not in str(lib["blas"]).lower() and hw.get("system") == "Darwin":
        out.append("warning      numpy does not use Apple Accelerate; compare with a numpy that does")
    for m in MODES:
        e = s["env"][m]
        out.append(f"env {m:<8} {e['threads']} threads ({e['source']})")
    out.append("profile      " + (f"measured {s['profile']['measured_at']}" if s["profile"] else
                                  "none yet: run `python -m kit.macprof bench` on this Mac"))
    return out


def _lines_bench(rec):
    out = [f"{rec['hardware'].get('chip')}, load {rec['load1_before']} before, {rec['load1_after']} after"]
    out.append("threads  numpy f32 GFLOPS  numpy f64 GFLOPS  copy GB/s  torch f32 GFLOPS  conv3d ms")
    for a, b in zip(rec["numpy"], rec["torch_cpu"]):
        out.append(f"{a['threads']:>7}  {a.get('matmul_float32_gflops', '-'):>16}  "
                   f"{a.get('matmul_float64_gflops', '-'):>16}  {a.get('copy_gbs', '-'):>9}  "
                   f"{b.get('matmul_float32_gflops', '-'):>16}  {b.get('conv3d_ms', '-'):>9}")
    for q in rec["qos"]:
        out.append(f"QoS {q['qos']:<10} at {q['threads']} threads: numpy f32 {q.get('matmul_float32_gflops', '-')} "
                   "GFLOPS")
    m = rec.get("mps") or {}
    if m.get("mps"):
        out.append(f"MPS matmul TFLOPS fp32 {m.get('matmul_float32_tflops')} fp16 {m.get('matmul_float16_tflops')} "
                   f"bf16 {m.get('matmul_bfloat16_tflops')}")
        out.append(f"MPS conv2d ms fp32 {m.get('conv2d_fp32_ms')} channels-last {m.get('conv2d_fp32_channels_last_ms')}"
                   f" fp16 {m.get('conv2d_fp16_ms')}")
        out.append(f"MPS conv3d ms fp32 {m.get('conv3d_fp32_ms')} channels-last {m.get('conv3d_fp32_channels_last_ms')}"
                   f" fp16 {m.get('conv3d_fp16_ms')}")
        out.append(f"MPS copies GB/s to device {m.get('host_to_mps_gbs')}, to host {m.get('mps_to_host_gbs')}; "
                   f"recommended max {m.get('recommended_max_gb')} GB")
    out.append(f"best threads {rec['best_threads']}")
    out += [f"failed       {f}" for f in rec["failed"]]
    return out


def _print(lines):
    try:
        from kit import termstyle
        if sys.stdout.isatty():
            termstyle.script()
    except Exception:
        pass
    for line in lines:
        print(line)


def add_arguments(p):
    """The show, bench and env subcommands."""
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("show", help="chip, cores, memory, GPU cores, numpy and torch")
    s.add_argument("--python", help="the Python whose numpy and torch to report (default this one)")
    s.add_argument("--json", action="store_true")
    b = sub.add_parser("bench", help="time numpy, torch CPU and MPS at several thread counts")
    b.add_argument("--quick", action="store_true", help="smaller arrays and fewer repeats")
    b.add_argument("--python", help="the Python to run the probes with (default this one)")
    b.add_argument("--no-qos", action="store_true", help="skip the taskpolicy utility and background runs")
    b.add_argument("--out", help="folder to write macprof-bench.json in")
    b.add_argument("--no-save", action="store_true", help="write nothing to MACPROF_HOME")
    b.add_argument("--json", action="store_true")
    e = sub.add_parser("env", help="environment for a job of this kind on this Mac")
    e.add_argument("mode", nargs="?", default="light", choices=MODES)
    e.add_argument("--json", action="store_true")


def run(args):
    """The command line's work; returns the exit code."""
    if args.action == "show":
        s = show(args.python)
        print(json.dumps(s, indent=2)) if args.json else _print(_lines_show(s))
        return 4 if "error" in s["libraries"] else 0
    if args.action == "env":
        env, meta = env_for(args.mode)
        if args.json:
            print(json.dumps({"env": env, **meta}, indent=2))
        else:
            for k, v in env.items():
                print(f"export {k}={v}")
        return 0
    outs = [args.out] if args.out else []
    save = platform.system() == "Darwin" and not args.no_save
    if save:
        outs.append(home())
    try:                                                     # before the timings, so a long run is not lost
        for d in outs:
            os.makedirs(d, exist_ok=True)
            with tempfile.TemporaryFile(dir=d):              # can this run write there at all
                pass
            check_free(os.path.join(d, "macprof-bench.json"), KIND)
        if save:
            check_free(os.path.join(home(), "profile.json"), PROFILE_KIND)
    except (MacprofError, OSError) as exc:
        print(f"macprof: {exc}", file=sys.stderr)
        return 2
    rec = bench("quick" if args.quick else "full", args.python, qos=not args.no_qos,
                log=(lambda s: print("macprof: " + s, file=sys.stderr)) if not args.json else None)
    for d in outs:
        _save(os.path.join(d, "macprof-bench.json"), rec)
    if save and any(rec["best_threads"].values()):           # a run whose probes failed keeps the last good profile
        _save(os.path.join(home(), "profile.json"), profile_from(rec))
    print(json.dumps(rec, indent=2)) if args.json else _print(_lines_bench(rec))
    return 4 if rec["failed"] else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.macprof", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
