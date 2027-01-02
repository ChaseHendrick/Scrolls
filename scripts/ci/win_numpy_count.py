#!/usr/bin/env python3
"""Count how often a process ends by itself in a matrix product, on this branch only (see .github/workflows/win-numpy-count.yml).

Two things are started again and again: a bare numpy script with products like those of the letter reader's dilated layers,
and the reader's own command on its demo page. The results of the starts that end well are compared with each other.
"""
import argparse
import collections
import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import time

BARE = """
import hashlib, numpy as np
r = np.random.default_rng(0)
x, w = r.normal(size=(128, 400)).astype(np.float32), r.normal(size=(3, 128, 128)).astype(np.float32)
h = hashlib.sha256()
for i in range(200):
    d = 1 + i % 8
    p = np.pad(x, ((0, 0), (d, d)))
    out = np.zeros_like(x)
    for j in range(3):
        out += w[j] @ p[:, j * d:j * d + 400]
    h.update(out.tobytes())
print(h.hexdigest())
"""
READ = ["--weights", "letters-v2-ccby", "--letter-px", "32", "--quiet", "--no-orientation"]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--threads", default="", help="OPENBLAS_NUM_THREADS for the started processes; empty leaves it unset")
    a.add_argument("--starts", type=int, default=150)
    a = a.parse_args()
    if a.threads:
        os.environ["OPENBLAS_NUM_THREADS"] = a.threads          # the started processes inherit it
    import numpy
    print("python", platform.python_version(), "numpy", numpy.__version__, "cpus", os.cpu_count(), platform.processor(),
          "threads", a.threads or "default", flush=True)
    numpy.show_config()
    with tempfile.TemporaryDirectory() as tmp:
        setup = collections.Counter()                           # making the demo page reads it too, and can crash
        for _ in range(10):
            setup[subprocess.run(["scrolls-letterdemo", "--out", os.path.join(tmp, "demo")], cwd=tmp, stdout=subprocess.DEVNULL).returncode] += 1
            if setup[0]:
                break
        print(f"COUNT setup: numpy {numpy.__version__}, threads {a.threads or 'default'}, ends {dict(setup)}", flush=True)
        read = ["scrolls-letterread", os.path.join(tmp, "demo", "demo-page.png"), *READ]
        for name, cmd in (("bare numpy", [sys.executable, "-c", BARE]), ("letterread", read)):
            ends, outs, shown, t0 = collections.Counter(), collections.Counter(), 0, time.time()
            for i in range(a.starts):
                if i and i % 15 == 0:
                    print(f"  {name}: {i} starts, ends {dict(ends)}", flush=True)
                try:
                    r = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=30)
                except subprocess.TimeoutExpired:
                    ends["hang over 30 s"] += 1
                    continue
                ends[r.returncode] += 1
                if r.returncode == 0:
                    outs[hashlib.sha256(r.stdout).hexdigest()[:12]] += 1
                elif shown < 3:
                    shown += 1
                    print(r.stderr.decode("utf-8", "replace")[-3000:], flush=True)
            print(f"COUNT {name}: numpy {numpy.__version__}, threads {a.threads or 'default'}, {a.starts} starts, ends {dict(ends)}, "
                  f"different outputs {dict(outs)}, {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
