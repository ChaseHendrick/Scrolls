# simjit: profile and speed, 5 December 2026

Where ScrollSim v2's render spends its time, and what kit.simjit's numba kernels change. 4-core x86_64 cloud container, Python 3.13, numpy and scipy as installed, numba 0.68.1; one process, one core each; other work idle. Every number is a property of the simulator's code, not of any scan.

Files:

- `profile.py`: the profile script (cProfile, top functions by own time).
- `profile-numpy.json`, `profile-numba.json`: its output with `KIT_SIM_JIT=0` and with the kernels on: a 64 x 128 x 128 block of a 64 x 320 x 320 default scroll through kit.scrollfast, and one kit.simfarm item of eight 32^3 patches with contact and u, v, w truth.
- `bench.jsonl`: `python -m kit.simjit bench --edge 64` and `--edge 128` (`--repeat 3`, best of three after a warm-up), with the bit-for-bit check.
- `estimate.jsonl`, `estimate-spec.json`: `python -m kit simfarm estimate estimate-spec.json --workers 1` with `KIT_SIM_JIT=0`, then with the kernels on.

Profile, numpy path (the block, 2.22 s): own time in scipy's `map_coordinates` (the displacement field and the coarse bias, 18.5 percent), `_lookup3` (17.0), `voxels` (12.4), `_tex_at` (7.8), `_bilerp` (6.1), `locate_turn` (4.8). The simfarm item (3.73 s) is dominated by its set-up: `correlate1d` (46 percent) and `textures` (14), the Gaussian filtering of the fiber tiles each new scroll makes once; the kernels leave that alone.

Kernels: the bilinear lookups (`_bilerp`, `_lookup3`, `R_at`), the fiber texture lookup and the trilinear interpolation that replaces `map_coordinates` (order 1, nearest), each written with the numpy code's operations in the same order and no fast-math, so the outputs are equal bit for bit (checked by the bench and `tests/test_simjit.py`).

| Measurement | numpy | numba | Speed-up | Bit exact |
| --- | --- | --- | --- | --- |
| kit.scrollfast block, 64^3 (bench) | 0.670 s | 0.380 s | 1.76x | yes |
| kit.scrollfast block, 128^3 (bench) | 3.941 s | 2.350 s | 1.68x | yes |
| profiled block, 64 x 128 x 128 | 2.218 s | 1.309 s | 1.69x | not compared here |
| simfarm item, eight 32^3 patches (profile) | 3.725 s | 3.153 s | 1.18x | not compared here |
| simfarm estimate, eight 64^3 patches per item, group 2 | 18.01 s per item | 11.73 s per item | 1.54x | not compared here |

Peak RSS of the estimate rose from 430 MB to 517 MB with numba loaded. One run each; expect a few percent of noise.
