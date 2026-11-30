# fibrs-backend: trace AFV fibers with fibrs or Qual's generator, and check that both write the same file

Picks the fiber tracer for an AFV V2 prediction, Qual's AVF_SPLINE_GENERATOR or praveenperera's fibrs, with the same flags, and checks that two `.afv` files hold the same fibers. On a dense PHerc0139 region both wrote the same 72,236 fibers, and fibrs was 14 to 16 times faster.

| Field | Value |
| --- | --- |
| Id | `fibrs-backend` |
| Status | Current |
| Kind | script |
| Area | Surfaces and tracing |
| Run | `python3 scripts/fibrs/afv_backend.py pins`, `python3 scripts/fibrs/afv_backend.py trace`, `python3 scripts/fibrs/afv_backend.py compare`, `python3 scripts/fibrs/afv_backend.py bench`, `python3 scripts/fibrs/afv_compare.py` |
| Code | `scripts/fibrs/afv_backend.py` (backend choice, runs with wall time and peak memory, logical and exact AFV comparison), `scripts/fibrs/afv_compare.py` (length-weighted recall and precision of two AFV files inside a box) |
| Tests | `tests/test_afv_backend.py` (identical flags for both backends, the uuid ignored, any other metadata difference counted, a 3 voxel shift caught at 1 voxel and not at 4, fiber statistics, measured child runs) |
| Needs | Python 3.10 or newer with NumPy; SciPy for `afv_compare.py` and for `compare` on files that differ. One tracer: `pip install fibrs==0.4.2`, or Qual's generator installed with `pip install --target DIR git+https://github.com/Qualzz/AVF_SPLINE_GENERATOR@bee798f72751169065fe020d4ad02c52519c2d2b` |
| Runs on | Any machine the tracer runs on. The check below: a Hugging Face `cpu-upgrade` Job (8 vCPU AMD EPYC 7R13, 8 tracer threads). Only fibrs's Linux x86_64 wheel was tested here |
| Network | None of its own. `pip` reaches PyPI or GitHub when you install a tracer |
| Writes | `trace`: OUT.afv, `OUT.afv.log` and `OUT.afv.run.json`, plus the tracer's own files in `--work`. `bench`: one AFV, log and run record per backend and thread count, and `bench.json`, in `--out`. `compare --json` and `afv_compare.py --json`: the given file |
| Go-ahead | Not needed to run |
| Released | Public `main` (this page) |
| License | This code: Apache 2.0 ([LICENSE](../../LICENSE)). fibrs: Apache 2.0 (praveenperera). AVF_SPLINE_GENERATOR and the `.afv` format: Apache 2.0 (Qual). Scans: Vesuvius Challenge open data, CC BY-NC 4.0 |
| Checked | 2026-11-29 against commit `6b7c277` |

## What it does

[fibrs](https://github.com/praveenperera/fibrs) is praveenperera's Rust reimplementation of Qual's [AVF_SPLINE_GENERATOR](https://github.com/Qualzz/AVF_SPLINE_GENERATOR), the program that turns an AFV V2 fiber probability volume into fiber curves stored as `.afv`, the format villa's object store imports. fibrs says it is a drop-in for the generator's 0.2.0. This tool makes that a switch and checks the claim.

`trace` runs either program with identical tracer flags and records wall time, CPU time and peak memory. `compare` says whether two `.afv` files hold the same fibers. A plain file hash cannot: the writer stores a fresh uuid in each file. So `compare` hashes every table and metadata value except the uuid, then compares every fiber's family and float64 points bit for bit, and when the files differ it measures how much fiber length of each lies within 1, 2 and 4 voxels of the other. `bench` runs both programs on one input and compares them.

We used it to check fibrs on real CT before switching new fiber runs to it. fibrs is praveenperera's work; our part is the switch and the check.

## When to use it

- Tracing new AFV fiber sets: fibrs gave the generator's exact output in a fraction of the time.
- Checking a new fibrs or generator version on your own data before switching: `bench` gives a parity verdict and the speedup in one run.
- Telling whether two `.afv` files are the same fibers, whatever their uuids.

Do not use it:

- To check fibrs's predictor (`fibrs predict`): this tool covers tracing only. See Checks and controls for what we saw when we tried it.
- As an accuracy measure: agreement between two tracers on one prediction says nothing about whether the fibers follow real papyrus fibers.
- To rebuild a published file whose maker used its own seeding or stitching: identical flags give identical files only when the inputs and the scheme match.

## Quick start

```bash
pip install fibrs==0.4.2 numpy scipy
pip install --target /tmp/avfgen git+https://github.com/Qualzz/AVF_SPLINE_GENERATOR@bee798f72751169065fe020d4ad02c52519c2d2b
python3 scripts/fibrs/afv_backend.py pins
python3 scripts/fibrs/afv_backend.py trace --backend fibrs --out run/fibrs.afv --work run/fibrs-work -- TRACER FLAGS
python3 scripts/fibrs/afv_backend.py trace --backend original --original-path /tmp/avfgen --out run/original.afv --work run/original-work -- TRACER FLAGS
python3 scripts/fibrs/afv_backend.py compare run/original.afv run/fibrs.afv --json run/compare.json
```

TRACER FLAGS are the generator's own flags for your prediction (see its README), without `--output` and `--work-dir`, which `trace` sets. It worked when `compare` exits 0 and prints `"logically_identical": true`; it exits 3 when the files differ.

## Checks and controls

Claim label: Model output

On 21 November 2026 we ran fibrs 0.4.2 (`--device cpu`) and the generator at `bee798f` with identical flags on one dense PHerc0139 region, a 1,280 voxel cube at level 0 (z 10,112 to 11,392, y 2,944 to 4,224, x 1,920 to 3,200), from the AFV V2 probability blocks the public [PHerc0139 afv-fibers](https://huggingface.co/datasets/SharpMeow/pherc0139-afv-fibers) dataset was traced from (the blocks and the per-region file below are not published). The rules were written before any output existed. Record: [`docs/evidence/fibrs-backend/trace-parity.json`](../evidence/fibrs-backend/trace-parity.json).

| Check | Result |
| --- | --- |
| Parity: every table and metadata value equal, uuid aside | PASS: 72,236 fibers and 4,015,089 points, 0 fibers differing |
| Control that can fail: the pipeline that made the public PHerc0139 fiber set rebuilds its own file for this region bit for bit from the same blocks (else VOID) | Valid: 42,830 fibers, identical |
| Wall time, 8 threads, same host, two runs | Generator 1,733 s and 1,848 s; fibrs 122 s and 114 s: 14.2 and 16.3 times faster |
| Peak memory (resident) | Generator 9,567 and 9,576 MiB; fibrs 7,961 and 7,963 MiB (17 % less) |
| fibrs against that pipeline file, region core, within 1 voxel | V recall 0.998, precision 0.998; H 0.998 and 0.998. Not identical by design: that file seeds only in the core and is stitched with its neighbors |

On fibrs's own synthetic fixture (117 fibers), fibrs and the generator at `bee798f` and at its parent `3c8b736` wrote logically identical files at 1 and 4 threads.

The detector can fail: in `tests/test_afv_backend.py` a single fiber moved 3 voxels gives recall 0 at 1 voxel and 1 at 4 voxels, and a changed metadata value with identical fibers is still reported as different.

Limits. One region of one scan, on one CPU type; the speedup on other hosts and on macOS was not measured. We also tried `fibrs predict` (AFV V2 inference without PyTorch, NVIDIA GPUs) against our own probability blocks on the same region: it missed our probability bar (0.914 for V and 0.931 for H of voxels within 8/255, against at least 0.99), while fibers traced from its output passed our tracing bar (recall and precision at 2 voxels at least 0.90). fibrs follows villa's tiling (stride 96) and our blocks used stride 64 Gaussian blending, so the two are different recipes from the same model and neither is ground truth; fibers traced from the two agreed at 2 voxels to 0.91 to 0.93 by length, against about 0.995 between fibrs's own fp32 and bf16 runs. Switching the predictor therefore makes a new fiber set; switching only the tracer does not.

## Commands and options

### `afv_backend.py trace`

```text
python3 scripts/fibrs/afv_backend.py trace --backend {original,fibrs} --out OUT --work WORK [--original-path DIR] [--fibrs BIN] [--device {cpu,cuda,auto}] [--threads N] -- TRACER FLAGS
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--backend` | required | `original` (the generator, `python -m avf_spline_generator`) or `fibrs` |
| `--out` | required | The AFV to write |
| `--work` | required | The tracer's work folder |
| `--original-path` | none | A folder put on PYTHONPATH that holds `avf_spline_generator` (a `pip --target` install) |
| `--fibrs` | none | A fibrs binary; without it, `python -m fibrs` |
| `--device` | `cpu` | fibrs only: `cpu`, `cuda` or `auto`. `cpu` matches the generator's default output |
| `--threads` | none | Tracer threads; without it, the tracer's default |

### `afv_backend.py compare`

```text
python3 scripts/fibrs/afv_backend.py compare A B [--dist D ...] [--json OUT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `A`, `B` | required | The two AFV files |
| `--dist` | `[1, 2, 4]` | Distances in voxels for recall and precision when the files differ |
| `--json` | none | Also write the result here |

Exit 0 when logically identical, 3 when not.

### `afv_backend.py bench`

```text
python3 scripts/fibrs/afv_backend.py bench --input-args JSON --out OUT [--backends B ...] [--threads N ...] [--original-path DIR] [--fibrs BIN] [--device {cpu,cuda,auto}] [--dist D ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--input-args` | required | A JSON file `{"name": ..., "args": [tracer flags]}` |
| `--out` | required | Output folder |
| `--backends` | `['original', 'fibrs']` | Backends to run, each at every thread count |
| `--threads` | `[4]` | Thread counts |
| `--original-path` | none | As in `trace` |
| `--fibrs` | none | As in `trace` |
| `--device` | `cpu` | As in `trace` |
| `--dist` | `[1, 2, 4]` | As in `compare` |

### `afv_backend.py pins`

Prints the pinned revisions, licenses and the tested wheel's sha256. No options.

### `afv_compare.py`

```text
python3 scripts/fibrs/afv_compare.py REF OURS --box X0 X1 Y0 Y1 Z0 Z1 [--margin 48] [--dist D ...] [--json OUT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `ref`, `ours` | required | The two AFV files |
| `--box` | required | The box, level-0 voxels |
| `--margin` | `48` | Voxels trimmed from each face before scoring, so fibers cut by the faces count the same in both |
| `--dist` | `[2, 4]` | Distances in voxels |
| `--json` | none | Also write the result here |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `tracer_cmd(backend, out, work, tracer_args, original_path=None, fibrs_bin=None, device="cpu", threads=None)` | (command list, extra environment) | `ValueError` on an unknown backend | Identical tracer flags for both |
| `compare(a, b, dists=(1, 2, 4))` | dict: `logically_identical`, `tables_differing`, `metadata_differing`, `exact`, per-family stats, and `near` when they differ | `sqlite3` errors on a file that is not an AFV | Neither file is ground truth |
| `same(a, b)` | dict: fiber and point counts, `fibres_differing`, `identical` | as above | Bit for bit, in fiber id order |
| `family_stats(path)` | {family: fibers, points, length in voxels} | as above | |
| `run_measured(cmd, extra_env=None, log=None)` | dict: return code, wall, user and system seconds, peak RSS MiB | `OSError` if the program is missing | Peak RSS from the child's `wait4` |

## Inputs

- An AFV V2 fiber probability volume in the form the generator reads, and its flags (see the generator's README).
- For `compare`: two `.afv` files.

## Outputs

- `OUT.afv.run.json`: backend, command, return code, wall, user and system seconds, peak RSS MiB, the AFV's sha256 and per-family fiber, point and length counts.
- `compare`: the JSON printed and optionally written; `exact.identical` and `logically_identical` are the verdicts.
- `bench.json`: input, pins, host, every run and every comparison against the generator at the same thread count, with `speedup_wall`.

| Exit code | Meaning |
| --- | --- |
| 0 | Done; for `compare`, the files are logically identical |
| 1 | `trace`: the tracer failed or wrote no AFV |
| 2 | Bad arguments (argparse) |
| 3 | `compare`: the files differ |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `unknown backend 'X': original or fibrs` | `tracer_cmd` got another name | Use `original` or `fibrs` |
| `tracer exited 0 but wrote no AFV` in the run record (return code 2) | The tracer stopped early without output | Read `OUT.afv.log` |
| `No module named avf_spline_generator` in the log | `--original-path` is missing or wrong | Point it at the `pip --target` folder |
| `compare` exits 3 with only `metadata_differing` | Same fibers, different metadata (for example a source or version field) | Read the listed keys; the fibers are in `exact` |
| `ModuleNotFoundError: scipy` during `compare` | The files differ and the distance check needs SciPy | `pip install scipy` |

## How it works

1. `trace` adds `--output` and `--work-dir` (and `--threads`) to your flags and runs the chosen program as a child, timing it and reading its peak memory from `wait4`.
2. `compare` opens both files read-only, hashes every table row by row in id order (an R-tree is compared through its virtual table, not its shadow tables, whose layout can vary between SQLite builds), and compares metadata with the uuid removed.
3. It then rebuilds each fiber from its blocks and compares family and points exactly.
4. When anything differs, `afv_compare.py` resamples both files at 0.5 voxels inside their joint bounds and reports, per family, the share of each one's length within each distance of the other.

## Cost and time

The PHerc0139 check: about 0.03 USD per trace Job on a Hugging Face `cpu-upgrade` CPU, about 52 minutes for all arms and comparisons. fibrs alone traced the 1,280 voxel cube in about 2 minutes on 8 threads; the generator took about 30.

## For agents

- **Command:** `python3 scripts/fibrs/afv_backend.py bench --input-args args.json --out OUT --threads 8 --original-path DIR`.
- **Parse:** `OUT/bench.json`: `compare[i].logically_identical` and `compare[i].speedup_wall`.
- **Rerun:** Safe; each run overwrites its own files in OUT.
- **Success:** every comparison `logically_identical` true.
- **Not a pass:** equal fiber counts alone; a match after changing flags between the two arms; a speedup measured on two different hosts.
- **Go-ahead:** Nothing to run it.
- **Never:** call a fiber a reading of text; quote fibrs predict as a match for other probability blocks.

## Tests

`python -m unittest tests.test_afv_backend -v`: 7 tests on small synthetic AFV files built in the test (no network, no tracer needed), under a second.

## History

- 2026-11-29: released to public `main` on top of `6b7c277`, with the PHerc0139 parity record of 21 November 2026.
- 2026-11-21: written and checked against fibrs 0.4.2 (`546e3bd`) and the generator at `bee798f`.

## Related

- [afv-fibers](afv-fibers.md): fiber curves for six whole scans, traced with the generator, and a catalog of every public fiber set.
- [fibers](fibers.md): streams the AFV fibers of one box of a scan.
- fibrs: https://github.com/praveenperera/fibrs. AVF_SPLINE_GENERATOR: https://github.com/Qualzz/AVF_SPLINE_GENERATOR.
