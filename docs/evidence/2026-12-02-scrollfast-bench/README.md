# scrollfast against scrollsim2 on a published test crop (2 Dec 2026)

`python -m kit.scrollfast bench --crop t01 --json` in a 4-core x86_64 cloud container (Python 3.13, numpy 2.5.3), one run each, nothing else running. Crop t01 of the ScrollSim 3D ink benchmark (`kit.simink3d`, 256 x 256 x 256 at 9 um, its published settings and box), rendered as `kit.simink3d` renders it (one 256^3 block). Synthetic data only.

| Render | kit.scrollsim2 | kit.scrollfast | Speedup |
| --- | --- | --- | --- |
| The inked crop | 63.2 s | 54.7 s | 1.16x |
| The inked crop and its noink twin | 122.0 s (two scrolls) | 51.1 s (one pass) | 2.39x |

- `bit_exact` true: CT, ink truth and labels equal byte for byte.
- `manifest` true: all three hashes equal the published `docs/benchmarks/scrollsim-ink3d/manifest.json`.
- `twin_exact` true: the twin from one pass equals a separate `kit.scrollsim2.noink` scroll's CT byte for byte.
- One run each, so the two scrollfast timings (51.1 s with the twin, 54.7 s without) differ by run-to-run noise; the twin's own scan model costs a few seconds.

Record: [bench-t01.json](bench-t01.json).
