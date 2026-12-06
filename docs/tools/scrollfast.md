# scrollfast: ScrollSim v2 renders, faster and bit for bit

A drop-in kit.scrollsim2.Scroll2 that renders the same bytes in less time and makes the noink twin of a crop from the same geometry pass, at about 2.4 times the speed of rendering both.

| Field | Value |
| --- | --- |
| Id | `scrollfast` |
| Status | Experimental |
| Kind | kit module |
| Area | Compute and cost |
| Run | `python -m kit.scrollfast bench`; library `from kit.scrollfast import FastScroll2` |
| Code | `kit/scrollfast.py` |
| Tests | `tests/test_scrollfast.py` |
| Needs | Python 3.10 or newer, numpy, scipy. No scroll data |
| Runs on | CPU. A 256^3 benchmark crop: 54.7 s, or 51.1 s with its noink twin, against 63.2 s and 122.0 s for kit.scrollsim2 (measured 2026-12-02, 4-core x86_64 container, [record](../evidence/2026-12-02-scrollfast-bench/README.md)) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public on `main` since 2026-12-02 (ScrollSim 3.2), in the Scrolls kit entry of the README's "Released tools" section ([`releases.json`](../releases.json)); GitHub release `scrollsim-v3.2` |
| Checked | 2026-12-02 against commit `eeab147` |

## What it does

[scrollsim2](scrollsim2.md) renders a synthetic scroll block by block. `FastScroll2` is a subclass with the same parameters, geometry, truth and refusals; it changes only how a block is computed, and every output byte stays the same.

Two changes. The density, the costly part, is rendered on a smaller halo: only as wide as the filters that act on it (phase, blur and point spread, edge). The noise fields need a wider halo, but they are hashed by position and cheap, so they are made on the full box and cut down. And `scan_block(..., twin=True)` also returns the noink twin, the same scroll with the ink taken out, from the same geometry pass: the ply density is kept before the ink writer paints it, and the twin reuses the scroll's noise fields. An inked crop and its ink-free twin, equal except for the ink, are the pair a 3D ink method can be checked against.

It is a simulator: its volumes are synthetic, and a score on them says nothing about a real scroll.

## When to use it

- Making many ScrollSim crops or patches, especially inked and ink-free pairs.
- Any code that builds a `kit.scrollsim2.Scroll2` and calls `scan_block` or `density_block`: swap the class.

Do not use it:

- To change what a scroll looks like: it renders the same bytes. Use [scrollsim2](scrollsim2.md) parameters.
- For the whole-scroll `make` command: that stays in [scrollsim2](scrollsim2.md).

## Quick start

```bash
python -m kit.scrollfast bench --crop t01
```

Printed (2 Dec 2026, 4-core container):

```
crop t01 [256, 256, 256]: scrollsim2 63.2 s, scrollfast 54.67 s, 1.16x; bit exact True, manifest True
scroll and noink twin: 121.98 s as two scrolls, 51.05 s from one pass, 2.39x; twin exact True
```

It worked when it exits 0 and both lines say True.

## Checks and controls

`bench` fails (exit 1) unless the crop is equal byte for byte to kit.scrollsim2's, its hashes match the published [ScrollSim 3D ink benchmark manifest](../benchmarks/scrollsim-ink3d/manifest.json), and the twin equals a separate `kit.scrollsim2.noink` scroll. The tests make the same comparisons with every scan model part, sheet physics, sheet ends, the ink writer, a texture library and supersampling on.

Claim label: Sourced fact, for byte equality (tests and the bench record); the speed is a measurement on one machine.

## Commands and options

`python -m kit.scrollfast bench`: time kit.scrollsim2 against scrollfast on a kit.simink3d test crop.

| Option | Default | Meaning |
| --- | --- | --- |
| `--crop` | `t01` | the test crop id |
| `--edge` | `256` | block edge, voxels (kit.simink3d renders 256) |
| `--repeat` | `1` | runs of each render; the best counts |
| `--no-twin` | off | skip the noink twin timing |
| `--json` | off | print one JSON object |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `FastScroll2(p)` | a scroll | `SimError` on bad parameters, as Scroll2 | `scan_block(z0, z1, y0, y1, x0, x1, air=None, with_ink=False, twin=False)` returns Scroll2's tuple, plus the twin's CT last when `twin`; `density_block(..., pair=True)` adds the twin's density |
| `make(params)` | a FastScroll2 | `SimError` | Of PARAMS (an OVER dict or full parameters) |
| `bench(crop='t01', edge=256, repeat=1, twin=True, progress=None)` | dict (see Outputs) | `SimError` for an unknown crop | Times Scroll2 against FastScroll2 on a kit.simink3d test crop; best of REPEAT |
| `main(argv=None)` | exit code | none | The command line |

## Inputs

kit.scrollsim2 parameters (see [scrollsim2](scrollsim2.md)). `bench` takes a kit.simink3d test crop id (t01 to t09, L01, L02) and a block edge in voxels.

## Outputs

`bench --json` prints one JSON object:

| Field | Type | Meaning |
| --- | --- | --- |
| `scrollsim2_s`, `scrollfast_s` | float | render seconds of the inked crop, set-up included |
| `speedup` | float | their ratio |
| `scrollsim2_pair_s`, `scrollfast_pair_s`, `pair_speedup` | float | the crop and its noink twin: two Scroll2 scrolls against one FastScroll2 pass |
| `bit_exact`, `twin_exact` | bool | byte equality of CT, ink, labels; of the twin |
| `manifest` | bool or null | the hashes match the published benchmark manifest (null: none published) |
| `machine` | object | CPU count, Python, numpy |

| Exit code | Meaning |
| --- | --- |
| `0` | every equality holds |
| `1` | an output differs from scrollsim2 or the manifest |
| `2` | refused: unknown crop |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `unknown crop...: one of...` | the id is not a kit.simink3d test crop | pick one it lists |
| `manifest` false but `bit_exact` true | platform rounding differs from the machine that made the manifest | compare with `python -m kit.simink3d verify`; scrollsim2 differs the same way |

## How it works

- `density_halo`: `ceil(4 (max(hypot(blur, psf_z), hypot(blur, psf_xy)) + edge_sigma)) + 2`, plus the phase filter's halo, at most `halo()`; the full halo when a texture library is set, because its tiles read the density.
- `voxels(..., pair=True)` adds each winding's ply density to the twin before the ink writer changes it.
- `_scan_chain` is Scroll2's scan model with the noise fields made on the box grown by `halo() - density_halo()` voxels and cut back; a dict keeps them for the twin.
- With numba installed, `at`, `R_at`, `_lookup3`, `_tex_at`, `_disp` and `_coarse_at` call [simjit](simjit.md)'s compiled kernels, equal bit for bit; `KIT_SIM_JIT=0` or no numba keeps the numpy code.
- The last step is Scroll2's `to_gray`: plain rounding, or with `quant` 1 the scanner-style quantization with the scroll's one window, its dither hashed by position, so the smaller density box changes nothing. The twin uses the scroll's window, which equals the noink twin scroll's own (the probe is rendered without ink).

## Cost and time

See the [record](../evidence/2026-12-02-scrollfast-bench/README.md): 1.16x on one 256^3 crop, 2.39x for a crop and its twin (4-core x86_64, 2 Dec 2026, one run each). Smaller blocks gain more from the smaller halo.

## For agents

- **Command:** `python -m kit.scrollfast bench --crop t01 --json`.
- **Parse:** `bit_exact`, `manifest`, `twin_exact`, `speedup`, `pair_speedup`.
- **Rerun:** safe; writes nothing.
- **Success:** exit 0 and every equality true.
- **Not a pass:** a speedup with `bit_exact` false.
- **Go-ahead:** Nothing.
- **Never:** report a score on its volumes as evidence about a real scroll.

## Tests

`python -m unittest tests.test_scrollfast -v` (9 tests, about 5 minutes on 4 cores): CT, labels, ink truth and the twin against Scroll2 and a separate noink scroll, bit for bit, with the scan model, sheet physics, sheet ends, ink, a texture library and supersampling; air blocks; block independence; the density halo; the bench's refusal. `tests/test_scrollsim2_quant.py` checks the same equality, twin included, with scanner-style quantization on. The bench itself is not run by the tests (about 3 minutes).

## History

- 2026-12-05: optional numba kernels through kit.simjit, bit for bit (`0e17e96`).
- 2026-12-05: equal bit for bit with scanner-style quantization on (`14df7fa`).
- 2026-12-02: first version ([PR 419](https://github.com/ChaseHendrick/Scrolls/pull/419)).

## Related

- [scrollsim2](scrollsim2.md): the simulator it speeds up.
- [simjit](simjit.md): the optional numba kernels it calls.
- [simink3d](simink3d.md): the benchmark whose crops `bench` renders.
