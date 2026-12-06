# simjit: optional numba kernels for ScrollSim renders, bit for bit

Compiled versions of the lookups a profile found hottest in kit.scrollfast's render, used when numba is installed, with the same output bit for bit and a numpy fallback when it is not.

| Field | Value |
| --- | --- |
| Id | `simjit` |
| Status | Experimental |
| Kind | kit module |
| Area | Compute and cost |
| Run | `python -m kit.simjit bench`; used by kit.scrollfast (and so simfarm) when numba is installed |
| Code | `kit/simjit.py` |
| Tests | `tests/test_simjit.py` |
| Needs | Python 3.10 or newer, numpy, scipy; numba optional (`pip install -e ".[jit]"` or `pip install numba`; BSD license per its package metadata; measured with 0.68.1). No scroll data |
| Runs on | CPU. A 64^3 block: 0.38 s with the kernels against 0.67 s without; 128^3: 2.35 s against 3.94 s (4-core x86_64 container, 5 Dec 2026, [record](../evidence/2026-12-05-simjit/README.md)) |
| Network | None |
| Writes | Nothing (prints only); numba's own cache in `kit/__pycache__` |
| Go-ahead | Not needed |
| Released | Public on `main` since 2026-12-05 (optional, needs numba); not yet listed in the README's "Released tools" section |
| Checked | 2026-12-05 against commit `0e17e96` |

## What it does

A cProfile of a kit.scrollfast block put about half its own time in five lookups: scipy's `map_coordinates` for the displacement field and the coarse bias and cupping fields (18.5 percent), `_lookup3` (17.0), the fiber texture lookup `_tex_at` (7.8), `_bilerp` (6.1) and the radius lookup inside `locate_turn` ([profile](../evidence/2026-12-05-simjit/README.md)). kit.simjit compiles those loops with numba: `bilerp`, `lookup3`, `trilinear` (map_coordinates of order 1 with nearest edges) and `tex_at`. Each does the numpy code's operations in the same order without fast-math, so the results are equal bit for bit. `FastScroll2` (kit.scrollfast) calls them when `enabled()` is true; otherwise it runs the numpy code, unchanged. Nothing else in the render changes.

simfarm renders patches through FastScroll2, so with numba installed `simfarm run` and `simfarm estimate` use the kernels; `estimate` reports `jit` true and times the faster path.

## When to use it

- Install numba on any machine that renders many ScrollSim blocks or simfarm patches; there is nothing to switch on.
- `KIT_SIM_JIT=0` turns the kernels off (to compare, or if numba misbehaves).
- Not for: kit.scrollsim2's own `Scroll2` and `make` (they keep the numpy path); the fiber tile set-up, which dominates small simfarm items and is a Gaussian filter the kernels leave alone.

## Quick start

```bash
pip install numba
python -m kit.simjit bench --edge 64 --repeat 3
KIT_SIM_JIT=0 python -m kit simfarm estimate spec.json     # the numpy path, for comparison
```

## Checks and controls

Claim label: Model output (timings of this code on one machine; equality checked bit for bit).

`bench` renders the same block with the kernels off and on and fails (exit 1) unless the CT, labels, air flag and ink truth are equal. The tests compare each kernel with the numpy code or scipy on random inputs (edges, exact integers and ties included), and a full FastScroll2 render (scan model, physics, sheet ends, ink, the twin, quantization, and the contact, u, v, w and turn truth) with the kernels on and off. One test shifts the input to show the comparison can fail.

## Commands and options

### `python -m kit.simjit bench`

| Option | Default | Meaning |
| --- | --- | --- |
| `--edge` | `64` | edge of the cubic block, voxels |
| `--repeat` | `3` | timed renders per path; the best counts |
| `--json` | off | one line of JSON: `edge`, `repeat`, `box`, `params`, `numpy_s`, `numba_s`, `speedup`, `bit_exact`, `cpus` |

Exit 0 when bit exact, 1 when not, 2 without numba.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `available()` | bool | | numba imports |
| `enabled(environ=None)` | bool | | numba imports and `KIT_SIM_JIT` is not `0` |
| `kernels()` | dict (`bilerp`, `lookup3`, `trilinear`, `tex_at`) or None | | the compiled kernels, built once per process; None when not enabled |
| `bench(edge=64, repeat=3, progress=None)` | dict as `--json` | `SimError` without numba | times one block both ways and compares them |
| `main(argv=None)` | exit code | | the command line |

## Inputs

None from disk. `KIT_SIM_JIT` (`ENV`): `0` turns the kernels off; anything else, or unset, leaves them on when numba is installed.

## Outputs

`bench` prints a line or JSON. Renders are the same bytes as without the kernels.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `bench needs numba (pip install numba)` | numba is not installed | install it, or skip the bench |
| `bit exact False` and exit 1 | a kernel disagrees with numpy on this machine (for example a numba build that contracts multiply-adds) | set `KIT_SIM_JIT=0` and report it |
| a first render several seconds slower | numba compiles the kernels once, then caches them | nothing; later runs load the cache |

## How it works

Each kernel loops over points in compiled code: the bilinear lookups clamp and weight as `_bilerp` does; `trilinear` takes, for each point, the floor and fraction per axis, the 8 corners with nearest-edge clamping in the order scipy visits them (last axis fastest) and multiplies the corner value by the three weights in turn before adding, which is scipy's order 1 spline arithmetic; `tex_at` rounds half to even and wraps as numpy's `rint` and `mod` do. `FastScroll2` overrides `at`, `R_at`, `_lookup3`, `_tex_at`, `_disp` and `_coarse_at` to call them, reading `kernels()` once per scroll.

## Cost and time

| Measurement | numpy | numba | Speed-up |
| --- | --- | --- | --- |
| kit.scrollfast block, 64^3 | 0.670 s | 0.380 s | 1.76x |
| kit.scrollfast block, 128^3 | 3.941 s | 2.350 s | 1.68x |
| simfarm estimate, eight 64^3 patches per item, group 2 | 18.01 s per item | 11.73 s per item | 1.54x |

4-core x86_64 container, one core each, 5 Dec 2026, one run each ([record](../evidence/2026-12-05-simjit/README.md)). numba adds about 90 MB of peak memory.

## For agents

- **Command:** `python -m kit.simjit bench --json`.
- **Parse:** `bit_exact`, `speedup`.
- **Rerun:** safe; writes nothing but numba's cache.
- **Success:** exit 0 and `bit_exact` true.
- **Not a pass:** a speed-up with `bit_exact` false.
- **Go-ahead:** Nothing.
- **Never:** report a score on simulated volumes as evidence about a real scroll.

## Tests

`python -m unittest tests.test_simjit -v` (7 tests, about a minute; the kernel tests skip without numba, every test without numpy and scipy): the fallbacks (`KIT_SIM_JIT=0`, numba missing), each kernel against numpy or scipy, a full render on and off, and the bench command.

## History

- 2026-12-05: first version (`0e17e96`).

## Related

- [scrollfast](scrollfast.md): the renderer that calls the kernels.
- [scrollsim2](scrollsim2.md): the simulator.
- [simfarm](simfarm.md): datasets; `estimate` reports `jit`.
