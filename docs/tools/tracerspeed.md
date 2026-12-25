# tracerspeed: decode villa's autoreg_mesh model without repeating work

Runs the inference loop of villa's autoreg_mesh model with the keys and values of earlier steps kept, with the same ids and offset bins as villa's loop in less time, and a script that checks both against each other on your villa checkout.

| Field | Value |
| --- | --- |
| Id | `tracerspeed` |
| Status | Experimental |
| Kind | script folder |
| Area | Surfaces and tracing |
| Run | `python3 scripts/tracerspeed/check.py`; in Python, with `scripts/tracerspeed` on the path, `from autoreg_kv import infer_autoreg_mesh_cached` |
| Code | `scripts/tracerspeed/` |
| Tests | `tests/test_tracerspeed.py` |
| Needs | Python 3.10 or newer, numpy, torch (tested with 2.16.0, CPU build) and a villa checkout (tested with `54e1f07a` of 25 December 2026) |
| Runs on | CPU; a GPU through torch, not tested here. 32 vertices of a made-up input in 0.8 to 2.6 s instead of 6.2 to 16.2 s on one thread of a shared 4-core Intel Xeon (measured 2026-12-25, see [Cost and time](#cost-and-time)) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

villa's autoreg_mesh model continues a traced surface: given a patch of mesh and the CT around it, it emits new vertices one at a time. villa's loop, `infer_autoreg_mesh`, runs the whole decoder again at every step, over the prompt and every vertex so far. `infer_autoreg_mesh_cached` runs each vertex through the decoder once and keeps what later steps need. This is the usual key and value cache of language models.

It is exact in principle, because an earlier vertex never depends on a later one in this model. The ids and offset bins came out the same in every run here. The positions differ by rounding: at most 0.00001 voxel in the runs below.

It covers this one model only. villa's other tracers, and VC3D's, are not touched. The output is a model's guess at a surface: check it as you would check any trace.

## When to use it

- You run villa's autoreg_mesh inference and it is too slow.
- villa has changed and you want to know whether the shortcut still gives its answer: run `check.py`.

Do not use it:

- For sampling (`greedy=False`), batches of more than one, or training: it always takes the likeliest id and needs one sample in eval mode.
- To write a tifxyz surface: it writes nothing. Pass the grid to villa's own writer.

## Quick start

```bash
python3 scripts/tracerspeed/check.py --villa VILLA/vesuvius/src --grid 4 8 --prompt 32 --threads 1
```

`VILLA` is a checkout of https://github.com/ScrollPrize/villa; only its Python files are read, and nothing needs to be built. On 25 December 2026, on the shared 4-core Intel Xeon of [Cost and time](#cost-and-time), it printed:

```
input 0: 32 vertices, same ids True, same bins True, largest difference 7.62939453125e-06 voxel, pass; villa 16.22 s, cached 2.59 s
input 1: 32 vertices, same ids True, same bins True, largest difference 3.814697265625e-06 voxel, pass; villa 16.11 s, cached 2.54 s
```

It worked when every line says `pass` and the exit code is 0. In your own program, with villa installed:

```python
import sys
sys.path.insert(0, "SCROLLS/scripts/tracerspeed")
from autoreg_kv import infer_autoreg_mesh_cached
result = infer_autoreg_mesh_cached(model, sample)      # model and sample as for villa's infer_autoreg_mesh
```

## Checks and controls

`check.py` runs villa's own loop and this one on the same made-up input. It passes when every id and offset bin is the same, no position differs by more than 0.001 voxel (`MAX_XYZ`), no stop probability by more than 0.00001 (`MAX_STOP`), and all are finite. It prints times only for an input that passes.

The control: in the tests a cache that forgets its first entry fails. The tests also cover the four directions, both ways the model can predict a position, sparse cross-attention, and stopping at the same step as villa.

Scope: random weights, made-up inputs, small lattices, one CPU. Not checked: trained weights, half precision, a GPU. Two nearly equal scores could be ranked differently after rounding, and every later vertex would then differ; that did not happen here, and `check.py` would show it.

Claim label: Model output, for the meshes; the times are measurements on one machine.

## Commands and options

### `python3 scripts/tracerspeed/check.py`

```
usage: check.py [-h] [--villa VILLA] [--grid H W] [--prompt PROMPT]
                [--direction {left,right,up,down}] [--inputs INPUTS]
                [--device DEVICE] [--threads THREADS] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--villa VILLA` | the variable `VILLA_SRC` | The `vesuvius/src` folder of a villa checkout |
| `--grid H W` | `8 16` | Vertices to emit |
| `--prompt PROMPT` | `64` | Prompt tokens |
| `--direction {left,right,up,down}` | `left` | The side to continue on |
| `--inputs INPUTS` | `2` | Made-up inputs, each with its own random weights |
| `--device DEVICE` | `cpu` | Torch device |
| `--threads THREADS` | torch's own | Torch CPU threads; on a busy machine use 1 |
| `--json` | off | Print the record as JSON |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `VILLA_SRC` | unset | The default of `--villa`, and what the tests need |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `infer_autoreg_mesh_cached(model, sample_or_batch, *, max_steps=None, stop_probability_threshold=0.5)` | villa's result dict; `saved_tifxyz_path` is always None | `ValueError` | In place of `infer_autoreg_mesh` with `greedy=True` and no `save_path` |
| `generate_cached(model, batch, *, max_steps=None, stop_probability_threshold=0.5)` | dict of lists | `ValueError` | The loop alone, on a collated batch and a model in eval mode |
| `CachedDecoder(model, memory_tokens, memory_patch_centers)` | a decoder | `ValueError` | `feed` runs new tokens, `heads` gives the predictions |

`villa_stub.install(src)` makes the model importable from a checkout without villa's other packages. It replaces what the check never calls with functions that refuse to run, so use it for the check only.

## Inputs

What villa's `infer_autoreg_mesh` takes: an `AutoregMeshModel`, and one sample or a collated batch of one.

## Outputs

`check.py` prints one line per input, or with `--json` one object: `device`, `torch`, `threads`, `grid`, `prompt`, `direction`, `coarse_mode`, `pass`, and `rows` with per input `vertices`, `same_ids`, `same_bins`, `max_xyz_diff` (voxels), `max_stop_diff`, `pass` and, when it passed, `villa_s` and `cached_s` (seconds).

| Exit code | Meaning |
| --- | --- |
| `0` | Every input passed |
| `1` | An id, bin or position differs too much; no time is given for it |
| `2` | A wrong argument, no torch, no villa, or a villa that has changed so that the model cannot be built or run |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: --grid, --prompt, --inputs and --threads must be 1 or more`, exit code 2 | A wrong argument | Check the command |
| `tracerspeed: ERROR: MESSAGE`, exit code 2 | One of the errors below, or one from villa or torch | See its row; for villa's own, compare with the tested commit |
| `villa source not found: pass the vesuvius/src folder of a villa checkout or set VILLA_SRC` | No villa there | Give the folder that holds `vesuvius/neural_tracing/autoreg_mesh` |
| `CachedDecoder needs model.eval(): in training mode the rotary positions are random` | The model is in training mode | Call `model.eval()` |
| `infer_autoreg_mesh_cached expects a batch size of 1` | More than one sample | Loop over them |
| `max_steps must be positive or None` | A wrong `max_steps` | Correct it |
| `villa_stub: pass vol_tokens, or import villa normally to use the DINO backbone`, `villa_stub: pass a collated batch`, `villa_stub: vc_reader is not installed, so tifxyz saving is unavailable` | The check's stand-ins were used for real work | Install villa and import it as usual |

## How it works

1. The prompt runs through the decoder once under a causal mask. Every layer keeps its keys and values, with their rotary positions applied.
2. The volume memory is projected into each layer's cross-attention keys and values once, and into the pointer keys once.
3. For each vertex only its own token runs through the decoder and attends to what was kept. The heads, the choice of ids and the stop rule are villa's.
4. The last part of villa's function builds the grids and the result.

villa's work per step grows with the number of vertices so far; here only the attention over kept keys does. So the gain should grow with the lattice (Interpretation; one size was measured).

## Cost and time

Measured 2026-12-25 on a shared 4-core cloud machine (Intel Xeon, 2.6 GHz) under other load (load average 6 to 11), Python 3.13, torch 2.16.0 on one CPU thread, villa `54e1f07a`. Input: made up, 32 prompt tokens, 4 x 8 vertices, villa's default model size with random weights. Both loops gave the same ids and bins.

| Loop | First session, two inputs | Second session, two inputs |
| --- | --- | --- |
| villa's `infer_autoreg_mesh` | 16.2 s, 16.1 s | 6.5 s, 6.2 s |
| `infer_autoreg_mesh_cached` | 2.6 s, 2.5 s | 0.8 s, 0.9 s |

So it took 6 to 8 times less time in each pair; the sessions differ because of the other load.

The process peaked at 434 MB. GPU: Not measured.

## For agents

- **Command:** `python3 scripts/tracerspeed/check.py --villa VILLA/vesuvius/src --grid 4 8 --prompt 32 --threads 1 --json`
- **Parse:** `pass`, then `rows`.
- **Rerun:** Safe; it writes nothing.
- **Success:** Exit 0 and `pass: true`.
- **Not a pass:** A pass on random weights taken for one on trained weights or in half precision; a speed on this CPU taken for one on a GPU.
- **Go-ahead:** Nothing on your own machine; renting a GPU needs a yes.
- **Never:** Use it after a villa update without running the check again; call its meshes verified surfaces.

## Tests

`VILLA_SRC=VILLA/vesuvius/src python3 -m unittest tests.test_tracerspeed -v`: seven tests with a small model. Five need torch and villa and skip without them. They cover what is listed under Checks and controls, the result dict field by field, and the refusals.

## History

- 2026-12-25: first public version (built on public `main` at `284f5ad2`), checked on villa `54e1f07a`.

## Related

- [scrollperf](scrollperf.md): faster loaders and inference for other models.
- [vc3d-seat](vc3d-seat.md): whether a surface sits on a sheet.
- [tifxyz](tifxyz.md): basic numbers of a surface grid.
