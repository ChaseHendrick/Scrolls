"""Bit-exactness and timing check for kit.compilecache: the same torch.compile model run with no cache, with a cold
cache and with a warm cache restored into a fresh process, outputs and every gradient compared with torch.equal.

  python scripts/compilecache/ccbench.py suite --device cpu|cuda --modes default[,max-autotune-no-cudagraphs]
                                             --work DIR --out RESULT.json [--size tiny|small|gpu] [--store DIR]
                                             [--budget-s S] [--smoke]
  python scripts/compilecache/ccbench.py case --device D --mode M --size S --out OUT.pt --json OUT.json

`suite` runs, for each mode, three fresh processes of `case`: nocache (the FX graph and AOTAutograd caches off and
empty cache directories, so everything compiles from scratch), cold and warm (both through
`python -m kit.compilecache run` on one store, so warm restores what cold saved). It writes compile seconds,
Inductor's cache counters, the wrapper's restore and save records, and torch.equal of every output and gradient
between the arms, after every arm (so a run stopped at a time limit keeps what ran). Recorded beside them: the eager
model's largest difference from the compiled one (compiled code is not expected to match eager bit for bit) and a
second step inside each process (run-to-run determinism). Under max-autotune a fresh compile may pick other kernels
than an earlier one, so nocache against cold is reported for every mode but required only for default; warm against
cold of the same suite is the claim. Deterministic algorithms are on, so a difference can only come from the compiled
code. The suite wants a WORK/MODE folder that is missing or empty and an --out that does not exist. Used by
tests/test_compilecache.py on CPU.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
SIZES = {   # channels, spatial edge, batch, MLP width
    "tiny": (4, 8, 2, 32),
    "small": (8, 16, 2, 128),
    "gpu": (32, 48, 4, 1024),
}
ARMS = ("nocache", "cold", "warm")
CACHE_ENV = ("TORCHINDUCTOR_CACHE_DIR", "TRITON_CACHE_DIR", "TORCHINDUCTOR_FX_GRAPH_CACHE",
             "TORCHINDUCTOR_AUTOGRAD_CACHE", "TORCHINDUCTOR_FORCE_DISABLE_CACHES")
COUNTERS = ("fxgraph_cache_hit", "fxgraph_cache_miss", "fxgraph_cache_bypass", "autograd_cache_hit",
            "autograd_cache_miss", "autograd_cache_saved", "autograd_cache_bypass")


def build(size):
    """The seeded test model and its input."""
    import torch
    nn = torch.nn
    c, edge, batch, width = SIZES[size]

    class Block(nn.Module):
        """A U-Net-like 3D block (conv, norm, GELU, strided conv down, transposed conv back up, skip), then an MLP
        head on the pooled features."""
        def __init__(self):
            super().__init__()
            self.inp = nn.Conv3d(1, c, 3, padding=1)
            self.norm = nn.GroupNorm(2, c)
            self.down = nn.Conv3d(c, 2 * c, 3, stride=2, padding=1)
            self.up = nn.ConvTranspose3d(2 * c, c, 2, stride=2)
            self.out = nn.Conv3d(c, c, 3, padding=1)
            self.mlp = nn.Sequential(nn.Linear(c, width), nn.GELU(), nn.Linear(width, width), nn.GELU(),
                                     nn.Linear(width, 8))

        def forward(self, x):
            h = torch.nn.functional.gelu(self.norm(self.inp(x)))
            s = self.up(torch.nn.functional.gelu(self.down(h)))
            h = torch.nn.functional.gelu(self.out(h + s))
            pooled = h.mean(dim=(2, 3, 4))
            return self.mlp(pooled), h

    torch.manual_seed(0)
    model = Block()
    x = torch.randn(batch, 1, edge, edge, edge)
    return model, x


def case(a):
    """One process: compile the model, step twice, save the first step's tensors and a JSON record."""
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    import torch
    from torch._dynamo.utils import counters
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    dev = torch.device(a.device)
    model, x = build(a.size)
    model, x = model.to(dev), x.to(dev)
    sync = (lambda: torch.cuda.synchronize()) if dev.type == "cuda" else (lambda: None)

    def step(fn):
        """One forward and backward: both outputs, the input's gradient and every parameter's gradient."""
        model.zero_grad(set_to_none=True)
        xi = x.detach().clone().requires_grad_(True)
        y, h = fn(xi)
        (y.square().sum() + h.mean()).backward()
        sync()
        out = {"y": y.detach().cpu(), "h": h.detach().cpu(), "grad.x": xi.grad.detach().cpu()}
        out.update({f"grad.{n}": p.grad.detach().cpu() for n, p in model.named_parameters()})
        return out

    eager = step(model)
    kw = {} if a.mode == "default" else {"mode": a.mode}
    compiled = torch.compile(model, **kw)
    t = time.perf_counter()
    first = step(compiled)
    compile_s = time.perf_counter() - t
    t = time.perf_counter()
    second = step(compiled)
    step_s = time.perf_counter() - t
    torch.save(first, a.out)
    flat = {k: v for grp in ("inductor", "aot_autograd") for k, v in counters[grp].items() if k in COUNTERS}
    out = {"device": str(dev), "gpu": torch.cuda.get_device_name(0) if dev.type == "cuda" else None,
           "mode": a.mode, "size": a.size, "torch": torch.__version__, "compile_s": round(compile_s, 3),
           "step_s": round(step_s, 4), "counters": flat, "tensors": len(first),
           "repeat_equal": all(torch.equal(first[k], second[k]) for k in first),
           "eager_equal": all(torch.equal(first[k], eager[k]) for k in first),
           "eager_max_abs_diff": max(float((first[k] - eager[k]).abs().max()) for k in first),
           "cache_env": {k: os.environ.get(k) for k in CACHE_ENV}}
    Path(a.json).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out), flush=True)
    return 0


def compare(p, q):
    """torch.equal of every tensor of two saved steps: {equal, per_tensor}; a name in only one file is unequal."""
    import torch
    a, b = torch.load(p), torch.load(q)
    per = {k: bool(k in b and torch.equal(a[k], b[k])) for k in a}
    per.update({k: False for k in b if k not in a})
    return {"equal": all(per.values()), "per_tensor": per}


def _write(path, result):
    """Write the result through a random .part name that nothing uses; on a mount that cannot rename, write it in place."""
    text = json.dumps(result, indent=1) + "\n"
    tmp = Path(path).with_name(f".{Path(path).name}.{os.getpid()}.{os.urandom(8).hex()}.part")
    with open(tmp, "x", encoding="utf-8") as f:              # never onto a file that is there
        f.write(text)
    try:
        os.replace(tmp, path)
    except OSError:
        Path(path).write_text(text)
        tmp.unlink(missing_ok=True)


def refuse(why):
    """Say why nothing was run; the exit code for it."""
    print(f"ccbench: {why}", file=sys.stderr)
    return 2


def suite(a):
    """The three runs of every mode and their comparisons; the result goes to a.out. Returns 0 when every comparison
    the claim needs was made and equal, 1 when one was unequal, 3 when one could not be made, 2 for a refusal."""
    if os.path.lexists(a.out):
        return refuse(f"{a.out}: already exists; nothing was run")
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    if not Path(a.out).resolve().parent.is_dir():       # before the first arm, so a long run's result is not lost
        return refuse(f"{a.out}: its folder does not exist; nothing was run")
    py = a.python or sys.executable
    root = str(HERE.parents[2])                         # the repository
    env0 = {k: v for k, v in os.environ.items() if k not in CACHE_ENV and k != "KIT_RUN"}
    env0["PYTHONPATH"] = root + os.pathsep + os.environ.get("PYTHONPATH", "")
    result = {"device": a.device, "size": a.size, "python": py, "modes": {}, "skipped": []}
    if a.smoke:
        found = subprocess.run([py, "-c", "import importlib.util as u;print(bool(u.find_spec('torch')))"],
                               capture_output=True, text=True)
        result["smoke"] = {"torch": found.stdout.strip() == "True", "kit": root,
                           "compilecache": (Path(root) / "kit" / "compilecache.py").is_file()}
        _write(a.out, result)
        print(json.dumps(result))
        return 0 if result["smoke"]["torch"] and result["smoke"]["compilecache"] else 1
    t_start = time.perf_counter()
    modes = [m for m in a.modes.split(",") if m]
    for mode in modes:
        if not re.fullmatch(r"[a-z-]+", mode):
            return refuse(f"not a torch.compile mode: {mode!r}")
        if (work / mode).is_dir() and any((work / mode).iterdir()) or (work / mode).is_file():
            return refuse(f"{work / mode}: already there and not empty; give a new --work folder")
    for mode in modes:
        d = work / mode
        d.mkdir(parents=True, exist_ok=True)
        store = Path(a.store) / mode if a.store else d / "store"
        res = result["modes"][mode] = {"store": str(store)}
        for arm in ARMS:
            if a.budget_s and time.perf_counter() - t_start > a.budget_s:
                result["skipped"].append(f"{mode}/{arm}")
                print(f"PROGRESS {mode} {arm} skipped: budget {a.budget_s} s spent", flush=True)
                continue
            case_cmd = [py, str(HERE), "case", "--device", a.device, "--mode", mode, "--size", a.size,
                        "--out", str(d / f"{arm}.pt"), "--json", str(d / f"{arm}.json")]
            env = dict(env0)
            if arm == "nocache":
                env.update(TORCHINDUCTOR_CACHE_DIR=str(d / "nocache-ind"), TRITON_CACHE_DIR=str(d / "nocache-tri"),
                           TORCHINDUCTOR_FX_GRAPH_CACHE="0", TORCHINDUCTOR_AUTOGRAD_CACHE="0")
                cmd = case_cmd
            else:
                cmd = [py, "-m", "kit.compilecache", "run", "--store", str(store), "--run", a.run,
                       "--report", str(d / f"{arm}-cache.json"), "--"] + case_cmd
            t = time.perf_counter()
            code = subprocess.call(cmd, env=env)
            wall = time.perf_counter() - t
            print(f"PROGRESS {mode} {arm} exit {code} wall {wall:.1f} s", flush=True)
            row = {"exit": code, "process_wall_s": round(wall, 3)}
            for name, field in ((f"{arm}.json", "case"), (f"{arm}-cache.json", "cache")):
                if (d / name).exists():
                    row[field] = json.loads((d / name).read_text())
            res[arm] = row
            _write(a.out, result)
        if all(res.get(x, {}).get("exit") == 0 for x in ARMS):
            res["warm_vs_cold"] = compare(d / "cold.pt", d / "warm.pt")
            res["cold_vs_nocache"] = compare(d / "nocache.pt", d / "cold.pt")
            res["warm_vs_nocache"] = compare(d / "nocache.pt", d / "warm.pt")
        _write(a.out, result)
    summary = {m: {arm: r.get(arm, {}).get("case", {}).get("compile_s") for arm in ARMS} for m, r in
               result["modes"].items()}
    for m, r in result["modes"].items():
        summary[m].update({k: r[k]["equal"] for k in ("warm_vs_cold", "cold_vs_nocache") if k in r})
    print(json.dumps(summary), flush=True)
    code = 0 if modes else 3
    for mode, res in result["modes"].items():
        for name in ("warm_vs_cold",) + (("cold_vs_nocache", "warm_vs_nocache") if mode == "default" else ()):
            if name not in res:
                print(f"ccbench: {mode}: {name} was not made", file=sys.stderr)
                code = code or 3
            elif not res[name]["equal"]:
                print(f"ccbench: {mode}: {name} is not equal", file=sys.stderr)
                code = 1
    return code


def main(argv=None):
    if sys.stdout.isatty():                            # the Scrolls look
        sys.path.insert(0, str(HERE.parents[2]))
        from kit import termstyle
        termstyle.script()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="action", required=True)
    c = sub.add_parser("case", help="one process: compile, step twice, save the first step's tensors")
    c.add_argument("--device", default="cpu")
    c.add_argument("--mode", default="default", help="torch.compile mode; default is torch.compile's own")
    c.add_argument("--size", default="tiny", choices=sorted(SIZES))
    c.add_argument("--out", required=True, help="the .pt file of the first compiled step's tensors")
    c.add_argument("--json", required=True, help="the case's JSON record")
    s = sub.add_parser("suite", help="nocache, cold and warm cases for each mode, then the comparisons")
    s.add_argument("--device", default="cpu")
    s.add_argument("--modes", default="default", help="comma-separated torch.compile modes")
    s.add_argument("--size", default="tiny", choices=sorted(SIZES))
    s.add_argument("--work", required=True, help="the local working folder; its MODE subfolders must be missing or empty")
    s.add_argument("--out", required=True, help="the result JSON, which must not exist; rewritten after every arm")
    s.add_argument("--store", help="the cache store's parent, one subfolder per mode (default: WORK/MODE/store)")
    s.add_argument("--python", help="the Python with torch (default: this one)")
    s.add_argument("--run", default="compilecache-bench", help="the run name passed to kit.compilecache")
    s.add_argument("--budget-s", type=float, default=0, help="start no new arm after this many seconds (0: none)")
    s.add_argument("--smoke", action="store_true", help="check the files are in place and exit")
    a = p.parse_args(argv)
    return case(a) if a.action == "case" else suite(a)


if __name__ == "__main__":
    sys.exit(main())
