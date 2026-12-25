# macprof: thread settings for the Mac you are on

Reads a Mac's chip, times numpy and torch at several thread counts on the CPU and on the GPU, and prints thread settings, and for shared and background jobs fixed GPU memory limits.

| Field | Value |
| --- | --- |
| Id | `macprof` |
| Status | Experimental |
| Kind | kit module |
| Area | Compute and cost |
| Run | `python -m kit.macprof show`, `python -m kit.macprof bench`, `python -m kit.macprof env`; `from kit import macprof` |
| Code | `kit/macprof.py` |
| Tests | `tests/test_macprof.py` |
| Needs | Python 3.10 or newer, standard library only; `bench` times numpy, and torch when the Python it uses has it |
| Runs on | Apple silicon Macs. On Linux it counts every core as a fast one and skips the GPU. This public version was run on Linux only |
| Network | None |
| Writes | `bench` on a Mac: `macprof-bench.json` and `profile.json` in `MACPROF_HOME` (default `~/.cache/macprof`), unless `--no-save`; with `--out DIR`, `DIR/macprof-bench.json`. It replaces its own files only. `show` and `env`: nothing |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

Numerical libraries pick a number of threads by themselves, and more threads are not always faster: Apple chips mix fast and efficient cores, and a job that takes them all makes the Mac hard to use meanwhile. Settings copied from another Mac can be wrong for yours.

`show` reads the chip: cores by kind, memory, GPU cores, and which numpy and torch a Python has. `bench` times a numpy matrix product and memory copy and a torch matrix product and 3D convolution at several thread counts, each in its own process. On a Mac it also times torch on the GPU (**MPS**, torch's name for Apple's GPU) with 32-bit and 16-bit numbers, and the CPU under macOS's two background classes. `env` prints environment variables for a kind of job. The thread counts can come from the measurement; the GPU memory limits are fixed numbers, not measured:

| Mode | For | Threads |
| --- | --- | --- |
| `heavy` | the job may use the whole CPU | the measured best, else every core that is not an efficiency core |
| `light` | somebody is using the Mac | three quarters of those cores, leaving at least two free where there are enough |
| `gentle` | a job in the background | as many as there are efficiency cores, or as the last kind of core has |

It measures speed only. It does not check that a model gives the same output on another device or with another number type, and the best thread count for a matrix product need not be the best for your program.

## When to use it

- On a new Mac or in a new Python environment: `show`, then `bench`.
- Before a local job: `eval "$(python -m kit.macprof env light)"`.

Do not use it:

- To check that the GPU gives the same result as the CPU: use [verify](verify.md) with its control, or [mpsparity](mpsparity.md).
- To compare two versions of the same function: use [accelbench](accelbench.md).
- To find why a CPU job is slow: use [cpudiag](cpudiag.md).

## Quick start

```bash
python -m kit.macprof show --python PY
python -m kit.macprof bench --python PY
eval "$(python -m kit.macprof env heavy)"
```

`PY` is the Python that your jobs use. A quick bench on 25 December 2026, on a Linux cloud container with 4 cores and no torch, looked like this:

```
threads  numpy f32 GFLOPS  numpy f64 GFLOPS  copy GB/s  torch f32 GFLOPS  conv3d ms
      1              80.2              43.5       19.3                 -          -
      2             151.8              80.1       19.6                 -          -
      4             117.0             109.8       17.3                 -          -
best threads {'numpy_matmul_float32': 2, 'torch_matmul_float32': None}
```

Other programs were running (load 2.4), and four threads were slower than two for 32-bit numbers. It worked when the exit code is 0 and no line starts with `failed`.

## Checks and controls

Each probe runs once to warm up and then takes the best of several repeats. On the GPU it waits for the queued work before it reads the clock. A probe that fails is named in `failed`, gives exit code 4, and never counts toward the best thread count. The machine's load before and after is recorded: when it is near the number of cores, the timings are noise.

The tests use made-up chips: an M1 Pro's core layout, a chip with two kinds of fast core, and one whose core kinds have no names. They also put somebody else's files at every name `bench` writes, and check that it stops before the timings and changes nothing. They do not run on a Mac.

Claim label: None for scrolls. Every timing is a measurement of one run on one machine.

## Commands and options

### `python -m kit.macprof show`

```
usage: python -m kit.macprof show [-h] [--python PYTHON] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--python PYTHON` | none | the Python whose numpy and torch to report (default this one) |
| `--json` | off | print JSON |

### `python -m kit.macprof bench`

```
usage: python -m kit.macprof bench [-h] [--quick] [--python PYTHON] [--no-qos]
                                   [--out OUT] [--no-save] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--quick` | off | smaller arrays and fewer repeats |
| `--python PYTHON` | none | the Python to run the probes with (default this one) |
| `--no-qos` | off | skip the runs under macOS's `utility` and `background` classes |
| `--out OUT` | none | folder to write `macprof-bench.json` in |
| `--no-save` | off | write nothing to `MACPROF_HOME` |
| `--json` | off | print the record as JSON |

### `python -m kit.macprof env`

```
usage: python -m kit.macprof env [-h] [--json] [{heavy,light,gentle}]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `mode` | `light` | `heavy`, `light` or `gentle` |
| `--json` | off | print JSON, with the thread count and its source |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `MACPROF_HOME` | `~/.cache/macprof` | the folder of the saved profile |

`env` prints `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `VECLIB_MAXIMUM_THREADS`, `NUMEXPR_NUM_THREADS` and `NUMBA_NUM_THREADS`. For `light` and `gentle` it adds `PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.8` and `PYTORCH_MPS_LOW_WATERMARK_RATIO=0.6`.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `hardware(sysctl=None, ioreg_text=None, system=None)` | dict | nothing | The chip; the arguments are for tests |
| `split_cores(levels, physical=None)`, `parse_gpu_cores(text)` | dict, int or None | nothing | |
| `formula_threads(hw, mode)` | int | `ValueError` for an unknown mode | From the core counts alone |
| `threads_for(mode, hw=None, profile=None)` | (threads, `measured` or `cores`) | `ValueError` | |
| `env_for(mode, hw=None, profile=None)` | (environment, details) | `ValueError` | |
| `load_profile(hw, path=None)`, `profile_from(rec)`, `home()` | dict or None, dict, path | nothing | A profile of another chip is not used |
| `bench(size='full', python=None, hw=None, qos=True, log=None)` | record | nothing | Writes nothing itself |
| `sweep_counts(hw)`, `run_probe(src, threads, python=None, qos=None, timeout=600)`, `pick_best(rows, key, tolerance=0.05)` | list, dict, int or None | nothing | |
| `show(python=None)` | dict | nothing | |
| `check_free(path, kind)` | None | `MacprofError` | |
| `MacprofError` | exception | | An output name that holds somebody else's file |
| `add_arguments(p)`, `run(args)`, `main(argv=None)` | None, exit code, exit code | | The command line |

## Inputs

None but the machine and the Python you name. The arrays are made up.

## Outputs

`macprof-bench.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `kind`, `schema`, `at`, `size` | | `kit-macprof-bench`, 1, UTC time, `full` or `quick` |
| `hardware` | object | chip, model, cores by kind, memory, GPU cores and macOS version; no host or user name |
| `numpy`, `torch_cpu` | lists | one row per thread count: `matmul_*_gflops`, `copy_gbs`, `conv3d_ms` |
| `mps` | object or null | the GPU timings: `matmul_*_tflops`, `conv*_ms`, copies in GB/s, `recommended_max_gb` |
| `qos` | list | numpy under macOS's background classes |
| `best_threads` | object | the fewest threads within 5 % of the fastest, per library |
| `load1_before`, `load1_after` | number | the machine's load |
| `failed` | list | probes that did not work |

`profile.json` keeps the chip and the larger of the two best thread counts. A bench without any best count leaves the last profile as it is.

| Exit code | Meaning |
| --- | --- |
| `0` | done |
| `2` | a wrong argument, an output name that holds somebody else's file, or a folder that cannot be made or written; nothing was timed |
| `4` | `bench`: a probe failed; its error is in `failed`. `show`: the Python you named did not answer |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `macprof: PATH: holds a file this tool did not write; move it or choose another folder` | A file with that name is there | Choose another `--out` or `MACPROF_HOME`; nothing was changed |
| `macprof: [Errno N] ...` | The folder of `--out` or `MACPROF_HOME` cannot be made or written | Choose another; nothing was timed |
| `failed       could not ask PYTHON for its libraries` | `show --python` names no working Python | Fix the path |
| `failed       numpy@N: ...` | The probe's Python has no numpy, or it broke | Give `--python` a Python with numpy |
| `warning      torch sees no MPS on Apple silicon: ...` | A sandbox hides the GPU, or torch is an Intel or old build | Run outside the sandbox, or install torch for Apple silicon |
| `warning      numpy does not use Apple Accelerate; compare with a numpy that does` | numpy uses another matrix library | Time both |
| `unknown mode 'MODE'` | `formula_threads` got another word | Use `heavy`, `light` or `gentle` |

## How it works

1. `sysctl hw.nperflevels` and `hw.perflevelN.*` give the kinds of core. A kind counts as efficiency only when macOS names it so.
2. `bench` sets the thread variables for a new Python process, because matrix libraries read them once at load. It tries 1 thread, the efficiency cores, the `light` count, the fastest kind, all fast cores and all cores.
3. The best count is the fewest threads within 5 % of the fastest matrix product.
4. PyTorch stops with "invalid low watermark ratio" when the high watermark is set below the low one, whose default is 1.4 ([source](https://github.com/pytorch/pytorch/blob/main/aten/src/ATen/mps/MPSAllocator.mm), read 25 December 2026). That is why `env` sets both. The ratios are parts of the working set that macOS recommends ([PyTorch's page](https://docs.pytorch.org/docs/stable/mps_environment_variables.html)).

`PYTORCH_ENABLE_MPS_FALLBACK` is never set, because a silent fallback hides that an operation ran on the CPU.

## Cost and time

The quick bench above ended within seconds. The full one on a Mac: not measured for this page.

## For agents

- **Command:** `python -m kit.macprof env light --json`; `python -m kit.macprof bench --python PY --out OUT --json`.
- **Parse:** `threads` and `source`; in the record `best_threads` and `failed`.
- **Rerun:** safe; a new bench replaces the last one.
- **Success:** exit 0 and an empty `failed`.
- **Not a pass:** timings taken under load; a fast 16-bit GPU row, which says nothing about a model's output.
- **Go-ahead:** Nothing.
- **Never:** run the full bench while somebody needs the Mac.

## Tests

`python -m unittest tests.test_macprof`: core layouts, thread counts, the watermark order, the saved profile, foreign files, the probes at a small size and the command line. The GPU probe is not run by the tests.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [Apple silicon guide](../mac.md): setup and timings for this repository on a Mac.
- [mpsparity](mpsparity.md): does the GPU give the same output as the CPU.
- [accelbench](accelbench.md): speed and exactness of a changed function.
- [cpudiag](cpudiag.md): why a CPU job is slow.
