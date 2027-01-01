# torchscript-infer: flat ink inference with a TorchScript ink model on CPU, CUDA or Apple MPS, resumable

`scripts/vc3d/torchscript_infer.py` runs a TorchScript export of an ink checkpoint over a box of a surface volume and writes a uint8 probability map, on CPU, CUDA or Apple MPS; with `--resume` a stopped run continues where it left off.

| Field | Value |
| --- | --- |
| Id | `torchscript-infer` |
| Status | Current |
| Kind | script |
| Area | Ink maps and models |
| Run | `python scripts/vc3d/torchscript_infer.py ZARR MODEL.pt OUT.npy --box R0,R1,C0,C1 [--slices 1,22] [--variant f\|r\|s] [--device cpu\|cuda\|mps] [--dtype fp32\|bf16\|fp16] [--resume]`; in Python, `torchscript_infer.run` |
| Code | `scripts/vc3d/torchscript_infer.py` |
| Tests | `tests/test_torchscript_infer_resume.py`, `tests/test_torchscript_names.py` |
| Needs | Python 3.12 or newer for the install below, because the versions it pins need it; numpy, zarr (3.x), and torch. Torch 2.15.0 is the version to install (`requirements-lite.txt` pins it). Torch 2.16.0 works too, but only through a hidden part of torch that a later version can drop (How it works). A TorchScript export of an ink checkpoint whose `meta.json` extra file names its `input_depth` |
| Runs on | CPU, CUDA or Apple MPS. Speed and memory with a real ink checkpoint: not measured here |
| Network | None (the surface volume and the model are local files) |
| Writes | `OUT.npy` (the map) and `OUT.npy.json` (settings and counts); while it runs, `OUT.npy.acc.sum.npy` and `OUT.npy.acc.w.npy` (memory-mapped blend sums), and with `--resume` the folder `OUT.npy.rows/`; all three are removed when the map is written |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (18 Dec 2026). An earlier copy without `--resume` ships inside the AutoPipeline release branches (`submission/progress-2026-10-fix4`) under `submissions/.../autopipeline/scripts/vc3d/` |
| Checked | 2026-12-18 against commit `5e3bbd9`; again on 2027-01-01 with torch 2.15.0 and 2.16.0 on a CPU |

## What it does

An ink model reads a stack of layers of a surface volume and gives each pixel a probability of ink. villa's own flat ink inference has an Apple MPS path (`--device mps`, seen in villa `9ee16ebe` of 31 December 2026; we have not run it on a Mac), so try villa's own command first. This script runs a TorchScript export of the same kind of checkpoint by itself, without villa installed. It reproduces villa's flat inference contract for ink_9um: per-patch robust normalization (clip to the 1st and 99th percentiles, subtract the median, divide by 1.4826 times the MAD), a center crop of the chosen layer window to the model's depth, sigmoid, and floored Hann blending of 128 px patches; patches with no surface are skipped.

It reads one row of patches at a time and keeps its blend sums in memory-mapped files, so memory does not grow with the box. With `--resume`, each row of patches keeps its own sums apart and, once the row is finished, writes them whole to its own file. A kill anywhere loses at most the unfinished row and counts nothing twice, and a rerun skips the rows already written.

Its output is a model's output, not a reading of any text. Run the depth-reversed control (`--variant r`) beside every forward map.

## When to use it

- Ink maps on a Mac (MPS) or a CPU where villa is not installed or its own command does not run.
- Long boxes on machines that may stop: run with `--resume` and rerun the same command.

Do not use it:

- with a torch newer than 2.16.0 without trying it on a small box first: it may no longer load TorchScript models;
- as a replacement for villa's own inference where villa runs: villa stays the reference.

## Quick start

```bash
python -m pip install -r requirements-lite.txt
python scripts/vc3d/torchscript_infer.py SURFACE.zarr MODEL.pt out/ink_f.npy --box 0,2048,0,2048 --device mps --dtype fp16 --resume
python scripts/vc3d/torchscript_infer.py SURFACE.zarr MODEL.pt out/ink_r.npy --box 0,2048,0,2048 --device mps --dtype fp16 --resume --variant r
```

`SURFACE.zarr` is a surface volume group whose array `0` is (layers, height, width); `MODEL.pt` is a TorchScript export of an ink checkpoint. It worked when it prints a JSON line with `patches_run` above 0 and writes `out/ink_f.npy`.

## Checks and controls

Claim label: Model output (the maps). The resume behaviour is a software contract, checked by the tests below.

Every forward map needs its depth-reversed control (`--variant r`), and a shuffled order (`--variant s`) is a second null: a map that keeps its marks under reversal is responding to something other than ink in depth order. For `--resume` the contract is exactness: a run stopped at any point and resumed gives the same bytes as an unbroken `--resume` run, and without `--resume` the script behaves as before.

## Commands and options

```
python scripts/vc3d/torchscript_infer.py ZARR MODEL OUT --box R0,R1,C0,C1 [options]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `ZARR` | required | The surface volume: a zarr group whose array `0` is (layers, height, width) |
| `MODEL` | required | The TorchScript model file |
| `OUT` | required | The output `.npy` path |
| `--box` | required | `r0,r1,c0,c1` on the surface canvas |
| `--slices` | `1,22` | The layer window `start,end` |
| `--variant` | `f` | `f` forward, `r` depth reversed, `s` depth shuffled |
| `--stride` | `96` | Patch stride in px |
| `--batch` | `16` | Patches per forward |
| `--device` | `cpu` | `cpu`, `cuda` or `mps` |
| `--dtype` | `fp32` | `fp32`, `bf16` or `fp16` (autocast) |
| `--threads` | `3` | CPU threads |
| `--seed` | `20261007` | Seed of the shuffled order |
| `--battery-guard` | off | On a Mac on battery below 25 %, pause until charging |
| `--resume` | off | Finish and record each row, so a rerun continues |
| `--stop-after-rows` | `0` | With `--resume`: stop after this many rows (tests) |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `run(zarr_path, model_path, out_path, box, window, variant, stride, batch, device, dtype, threads, seed, battery_guard, log_every, resume, stop_after_rows, fail_after_patches)` | the info dict (also written to `OUT.json`), or `{"partial": True, ...}` after `stop_after_rows` | `SystemExit` on other settings at resume; `RuntimeError` from `fail_after_patches` (tests only) | The map over the box |
| `slice_order(window, depth, variant, seed)` | numpy index array | `ValueError` on a bad variant or a short window | The layer order fed to the model |
| `normalize_robust(patch)` | float32 array | None | villa's per-patch normalisation |
| `hann2d(n)` | float32 array | None | The floored Hann blending window |
| `positions(lo, hi, stride, patch)` | `list` of int | None | Patch positions, the last flush to `hi` |
| `main(argv)` | exit code | `SystemExit` | The command line |

## Inputs

The surface volume (uint8 layers in a zarr group this zarr reads) and a TorchScript model taking (batch, 1, depth, 128, 128) float32 and giving logits at, or resized to, 128 x 128. The box may be smaller than 128 on a side: the patch then also reads the surface beside the box, and 0 past the volume's edge.

## Outputs

`OUT.npy`: uint8 (height, width) of the box, `rint(255 * blended probability)`, 0 where no patch ran. `OUT.npy.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `box`, `window`, `variant`, `stride`, `batch`, `device`, `dtype`, `threads` | as given | The settings |
| `slice_order` | list of int | The layers fed to the model, in order |
| `patches_run`, `patches_skipped_empty` | int | Patches run, and skipped for having no surface |
| `resume`, `rows_resumed` | bool, int or null | Whether `--resume` was on, and how many rows came from an earlier run |
| `wall_s` | float | Wall time of this call in seconds |

| Exit code | Meaning |
| --- | --- |
| `0` | The map is written (or, with `--stop-after-rows`, the rows so far are) |
| `1` | A refusal or error: a resume folder from other settings or another model, a short window, a bad variant |
| `2` | Bad arguments |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `torch VERSION has no TorchScript load: install torch 2.15.0` | A torch that also dropped the hidden code this script falls back to | Install torch 2.15.0 (`requirements-lite.txt`) |
| `AttributeError: module 'torch.jit' has no attribute 'load'` | torch 2.16 or newer with a copy of this script from before 1 January 2027, such as the one in AutoPipeline 0.1.12 | Inside AutoPipeline, install torch 2.15.0: its ink stage needs its own copy, and the script on `main` does not fit it. Elsewhere, take the script from `main`, or install torch 2.15.0 |
| `window has...slices, model needs...` | The layer window is narrower than the model's depth | Widen `--slices` |
| `variant must be f, r or s, got...` | A wrong variant in Python code | Use `f`, `r` or `s` |
| `...was written with other settings or another model: remove it, or use another OUT` | `--resume` found a rows folder from another run | Use another `OUT`, or remove `OUT.npy.rows/` to start over |
| `simulated kill (fail_after_patches)` | The tests' kill switch was set | Leave `fail_after_patches` at 0 outside tests |

## How it works

Torch 2.16 took the public names `torch.jit.load`, `save`, `trace` and `script` away but still ships their code in hidden modules. `jit_part` uses the public name where there is one, and the hidden one (`torch.jit._serialization.load` here) where there is not. Torch promises nothing about hidden modules, so a later version can stop this script again; it then ends with a message that names torch 2.15.0. `scripts/ane/inkpreview.py`, `convert.py` and `export_ckpt.py` carry the same lines.

For each row of patch positions (stride 96, patch 128, the last flush to the box edge), it reads the row's strip of the chosen layers, normalises each patch, runs the model in batches, and adds the probability times the Hann window, and the window, into the sums. At the end the map is the sum over the weight, scaled to uint8. With `--resume` each row's sums are kept apart and saved as `OUT.npy.rows/rowNNNNNN.npz` (written under another name, then renamed into place); the final sums are built from the row files in row order, which is what makes a resumed run identical to an unbroken one.

## Cost and time

Not measured with a real ink checkpoint. The tests (a tiny model on a 600 x 520 synthetic surface) take about 15 s on a 4-core CPU.

## For agents

- **Command:** `python scripts/vc3d/torchscript_infer.py ZARR MODEL OUT.npy --box R0,R1,C0,C1 --resume`, then the same with `--variant r`.
- **Parse:** the JSON line it prints, or `OUT.npy.json`: `patches_run`, `patches_skipped_empty`, `rows_resumed`, `wall_s`.
- **Rerun:** safe with `--resume`: it skips finished rows and writes `OUT.npy` only when the map is complete. Without `--resume` a rerun starts over.
- **Success:** exit 0 and `OUT.npy` exists with `patches_run` above 0.
- **Not a pass:** a forward map without its reversed control.
- **Go-ahead:** Nothing.
- **Never:** call the map a reading or say letters were found.

## Tests

`python -m unittest tests.test_torchscript_infer_resume -v` (needs torch, numpy and zarr; passes on torch 2.15.0 and 2.16.0). A tiny traced model on a synthetic zarr: kills inside rows at four points, and two kills in a row, each resume to the same bytes as an unbroken `--resume` run; a run stopped after two rows resumes the same; a plain run is within one uint8 step of a `--resume` run; other settings are refused; a box under 128 on a side gives the same map as the corner of a larger one; patches with no surface stay 0. Not covered: a real ink checkpoint, CUDA and MPS. `python -m unittest tests.test_torchscript_names` checks the fallback, and that `export_ckpt.py`'s trace of a tiny network runs in `inkpreview.py`'s torchscript backend.

## History

- 2027-01-01: works on torch 2.16.0 as well as 2.15.0 (on top of `5e8af8e`). Before, it stopped there with `AttributeError`; no wrong map came of it. The page no longer says that TorchScript is gone from torch 2.16, or that villa's flat ink inference has no Apple MPS path. AutoPipeline 0.1.12 ships its own copy of this script, which is not changed and still needs torch 2.15 or older.
- 2026-12-26: the page says Python 3.12 or newer. It said 3.10, where `requirements-lite.txt` cannot be installed (on top of `6972f9b`).
- 2026-12-26: a box under 128 on a side works. Before, it stopped with `ValueError: operands could not be broadcast together` once the first batch had run. Maps of larger boxes are unchanged (on top of `6972f9b`).
- 2026-12-18: on public `main`, with `--resume` (per-row files combined in row order) and the torch 2.15 note; earlier copies are in the AutoPipeline release branches (`603fe14`).

## Related

[lasagnetta](lasagnetta.md) (the same lite install), [autopipeline](autopipeline.md) (the release that first shipped this script).
