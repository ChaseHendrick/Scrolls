# gpurender: render CT along a traced surface, faster on the CPU or on a GPU

Turns a tile of surface points and normals plus CT chunks into layers: `kit.fastrender` on the CPU with the same bytes as the plain scipy loop, `kit.gpurender` on a torch device, and a command that checks and times both on your machine.

| Field | Value |
| --- | --- |
| Id | `gpurender` |
| Status | Experimental |
| Kind | kit module, kit entry point |
| Area | Ink maps and models |
| Run | `python3 -m kit.gpurender check`; `from kit import fastrender`; `from kit import gpurender` |
| Code | `kit/fastrender.py`, `kit/gpurender.py` |
| Tests | `tests/test_gpurender.py` |
| Needs | Python 3.10 or newer, numpy, scipy (tested with 2.5.3 and 1.18.1); torch for `kit.gpurender` (tested with 2.16.0, CPU build) |
| Runs on | Any CPU; a CUDA GPU or Apple's mps through torch, neither of them tested here. A made-up tile of 256 x 512 pixels and 65 layers took 0.7 to 1.7 s with `fastrender.render` on a shared 4-core Intel Xeon (measured 2026-12-25, see [Cost and time](#cost-and-time)) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

An ink model reads a surface volume: the CT resampled in thin layers along a traced sheet. Making one means sampling the CT at point + t * normal for every pixel and every layer offset t.

`kit.fastrender.render_plain` does that the textbook way with scipy: for every layer it converts the whole box of CT to float32 and samples it. `kit.fastrender.render` leaves the box as it is and samples the layers on several threads. The output is the same, byte for byte.

`kit.gpurender.render_chunks` does the same render on a torch device. It uploads the CT chunks once, as uint8, and looks each sample's eight neighbors up through a small table, so it needs no dense box. In float64 it matches the CPU render exactly on the tiles tested here, with torch's CPU device. It is Experimental because no GPU run is recorded in this repository: run the check on your GPU before you rely on it.

These are building blocks, one tile at a time. They do not read a mesh or a zarr volume and do not write files. The layers are CT; an ink map made from them is model output, not a reading.

## When to use it

- You write your own renderer in Python and `map_coordinates` over many layers is slow: `fastrender.render`.
- You have a GPU that would otherwise wait for a CPU render: `gpurender.render_chunks`, after `check` passes on it.

Do not use it:

- To render a whole segment to files: use villa's `vc_render_tifxyz`. This is not that program and is not compared with it.
- For CT that is not uint8: it refuses it, since the output is uint8.
- On torch's CPU device for speed: `fastrender.render` is faster there.

## Quick start

```bash
python3 -m kit.gpurender check
```

On 25 December 2026, on the shared 4-core Intel Xeon of [Cost and time](#cost-and-time), without a GPU and with `OMP_NUM_THREADS=1` and `--batch 500000`, it printed:

```
made-up tile, 256 x 512 pixels, 65 layers, 24 chunks; device cpu
render_plain: the reference; seconds 5.59, 5.23, 5.06
render: 0 of 8519680 voxels differ, at most by 0: pass; seconds 0.70, 0.69, 0.93
render_chunks: 0 of 8519680 voxels differ, at most by 0: pass; seconds 5.24, 4.63, 5.42
```

It worked when both lines say `pass` and the exit code is 0. Without torch, add `--device none`. In your own code:

```python
from kit import fastrender, gpurender
offs = fastrender.offsets(65, 1.0)                                     # 65 layers, 1 voxel apart
need = fastrender.chunks_for(points, normals, ok, offs, volume_shape)  # which chunks to read; same flip as the render
chunks = {c: read_chunk(c) for c in need}                              # uint8 128^3, None if not stored
layers = fastrender.render(*fastrender.dense_box(chunks, need), points, normals, ok, offs)
layers = gpurender.render_chunks(chunks, need, points, normals, ok, offs)          # the same on a GPU
```

`points`, `normals`, `ok`, `volume_shape` and `read_chunk` are yours; see [Inputs](#inputs).

## Checks and controls

- `fastrender.render` must give the bytes of `render_plain`. The tests check three made-up tiles, both directions of the normal, three thread counts and samples outside the box. `render_plain` itself is compared with a trilinear sampler written out in numpy, to within the rounding to whole gray levels.
- `render_chunks` must pass a fixed bar against `fastrender.render`: at least 99.9 % of the voxels the same and none more than 1 gray level apart. In float64 on torch's CPU device no voxel differs in the tests or in the run above. In float32 480 of 8,519,680 voxels differ there, each by 1.
- Controls that must fail: a chunk left out, a render that is off by 2, an all-zero reference, two empty arrays. `check` prints no speed when a render does not pass.

Scope: made-up tiles on one CPU. No GPU, no Apple mps, no real scan and no comparison with VC3D.

Claim label: None (it resamples CT; the timings are measurements on one machine).

## Commands and options

### `python3 -m kit.gpurender check`

```
usage: python3 -m kit.gpurender check [-h] [--device DEVICE]
                                      [--precision {float64,float32}]
                                      [--size H W] [--layers LAYERS]
                                      [--threads THREADS] [--batch BATCH]
                                      [--repeats REPEATS] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--device DEVICE` | `auto` | `auto` (cuda when there is one, else cpu), any torch device name, or `none` for the two CPU renders alone |
| `--precision {float64,float32}` | float64, on mps float32 | Torch arithmetic; float32 is not exact |
| `--size H W` | `256 512` | Tile in pixels |
| `--layers LAYERS` | `65` | Layers, 1.1 voxels apart |
| `--threads THREADS` | the CPUs it may use | Threads of `fastrender.render`, at most one per layer |
| `--batch BATCH` | `BATCH` (2,097,152) | Samples at a time on the device; lower it when memory runs out |
| `--repeats REPEATS` | `3` | Timed runs of each render after the comparison; `0` for no timing |
| `--json` | off | Print the record as JSON |

## Python API

`kit.fastrender`:

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `render(region, origin, points, normals, ok, offs, flip=False, threads=None)` | (layers, h, w) uint8 | `RenderError` | The fast CPU render; `flip` turns the normals around: each layer is sampled at point - t * normal. With offsets symmetric about 0, as from `offsets`, that is the same layers in reverse order; with others it reads other CT |
| `render_plain(region, origin, points, normals, ok, offs, flip=False)` | (layers, h, w) uint8 | `RenderError` | The reference |
| `offsets(layers, step=1.0)` | float64 array | `RenderError` | Layer offsets in voxels, centered on the surface |
| `chunks_for(points, normals, ok, offs, shape_zyx, cs=128, flip=False)` | list of (cz, cy, cx) | `RenderError` | The chunks the tile reads from a volume of that shape. Give it the `flip` of the render |
| `dense_box(chunks, chunk_list, cs=128)` | (box, origin) | `RenderError` | The chunks at their places in one uint8 array, 0 where a chunk is None or not in the list |
| `surface(points, normals, ok, offs)` | the values where `ok` is true | `RenderError` | The input check all renders share |
| `chunk_array(chunks, c, cs)` | uint8 array or None | `RenderError` | One chunk, checked for type and size |
| `default_threads(layers)` | int | Not applicable | The CPUs this process may use, at most one per layer |
| `made_up_tile(height=256, width=512, layers=65, cs=128, seed=0)` | the arguments of a render | `RenderError` | The tile of `check` and the tests |
| `RenderError()` | an exception | Not applicable | A `ValueError`; both modules raise it |

`kit.gpurender`:

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `render_chunks(chunks, chunk_list, points, normals, ok, offs, flip=False, cs=128, device='auto', pool=None, precision=None, batch=BATCH)` | (layers, h, w) uint8 | `RenderError`, torch's own | The torch render |
| `ChunkPool(cs=128, device='cpu', max_chunks=MAX_CHUNKS)` | a pool | `RenderError` | Keeps uploaded chunks between tiles: `MAX_CHUNKS` is 1,024, 2 GiB at 128^3. It knows chunks by index alone: one pool per volume and level |
| `pick_device(device='auto')` | str | `RenderError` | `auto`: cuda when there is one, else cpu |
| `default_precision(device)` | str | Not applicable | float32 on mps, which has no float64; else float64 |
| `parity(ref, new, bar_identical=BAR_IDENTICAL, bar_max_abs=BAR_MAX_ABS)` | dict | Not applicable | `voxels`, `not_zero`, `differ`, `identical_frac`, `max_abs`, `bar`, `pass` |
| `check(device='auto', precision=None, height=256, width=512, layers=65, threads=None, batch=BATCH, repeats=3)` | dict | `RenderError`, torch's own | The record `--json` prints |
| `main(argv=None)` | exit code | Not applicable | The command line |

## Inputs

- `points`, `normals`: (h, w, 3), x, y, z in voxels of the CT level you read. A normal should have length 1, or the layers are not `step` apart; this is not checked.
- `ok`: (h, w), true where the surface exists. Elsewhere the output is 0 and points may be NaN.
- `offs`: layer offsets in voxels, from `offsets`.
- `chunks`: a dict from (cz, cy, cx) to a uint8 array of cs^3 voxels in z, y, x, or to None for a chunk the volume does not store, which reads as zeros. A chunk in `chunk_list` that is missing from the dict, cut off or of another type is an error.
- `region`, `origin`: a uint8 box in z, y, x and the voxel its corner has. A sample outside the box is 0, so a box that is too small gives zeros without a word: build it with `chunks_for`, with the same `flip`, and `dense_box`.

## Outputs

The renders return arrays. `check` prints one line per render, or with `--json` one object:

| Field | Type | Meaning |
| --- | --- | --- |
| `input` | string | Always `made up` |
| `tile`, `layers`, `chunks` | ints | Pixels (h, w), layers and chunks of the tile |
| `device`, `precision`, `threads` | as used | `precision` is null with `--device none` |
| `pass` | bool | `render` gave the reference's bytes and `render_chunks`, if run, met the bar |
| `renders` | object | Per render its `parity` record and `seconds`, a list, or null when a render did not pass or `--repeats` is 0; `render_plain` has `reference` in place of a record |

| Exit code | Meaning |
| --- | --- |
| `0` | Every render passed |
| `1` | A render did not pass; no speed is given |
| `2` | A wrong argument, torch or scipy missing, a device torch cannot use, or not enough memory; the reason on stderr |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: --size, --batch and --threads must be 1 or more`, exit code 2 | A wrong argument | Check the command against Commands and options |
| `gpurender: MESSAGE` on stderr, exit code 2 | One of the errors below, or torch's own, such as `Torch not compiled with CUDA enabled` | See its row; install a torch build for your GPU |
| `kit.gpurender needs torch: python3 -m pip install torch` | torch is not installed | Install it, or use `--device none` |
| `N layers with step S: use 1 or more layers and a step above 0` | A wrong layer count or step | Correct it |
| `points SHAPE, normals SHAPE and ok SHAPE must be (h, w, 3), (h, w, 3) and (h, w)` | The arrays do not fit together | Check the axes |
| `a point, normal or offset is NaN or infinite where ok is true: leave that pixel out of ok` | A hole in the surface was marked as rendered | Set `ok` to false there |
| `chunk C was not given: read it, or set it to None if the volume does not store it` | The dict lacks a chunk of `chunk_list` | Read it |
| `chunk C is TYPE SHAPE, not uint8 SHAPE: cut off, or another type` | A short or wrong chunk | Read it again; pad only a true edge chunk yourself |
| `no chunks were given` | `chunk_list` is empty | The tile may lie outside the volume: check the frame |
| `the CT box is TYPE SHAPE; it must be a uint8 array of z, y, x` | Another type, shape or an empty box | Convert it on purpose, not by clipping |
| `precision P is not float64 or float32` | A wrong `precision` | Use one of the two |
| `the pool holds N^3 chunks on DEVICE, not N^3 on DEVICE` | A pool made for another chunk size or device | Make one pool per volume and device |
| The check is far slower than the numbers here | On a busy machine torch's threads wait for each other | Set `OMP_NUM_THREADS=1` |

## How it works

1. The samples are (point + t * normal) - origin in float64. scipy's `map_coordinates` with order 1 and mode "constant" interpolates between the eight neighbors and gives 0 below voxel 0 or above the last voxel. The result is rounded half to even and clipped to 0 to 255.
2. scipy turns each voxel it reads into a double, from uint8 or from float32, and a uint8 value is exact in both. That is why `render` can skip `render_plain`'s conversion and still give the same bytes. Each thread writes only its own layer.
3. `render_chunks` repeats scipy's arithmetic step by step in torch: weights 1 - (c - floor(c)) and one minus that, products in the order z, y, x, sums in C order. Chunks go to slots of one uint8 tensor; slot 0 stays zero for chunks that are not stored.
4. In float32 the origin is subtracted before the points are rounded to float32, so large coordinates cost no accuracy.

## Cost and time

Measured 2026-12-25 with `check` on a shared 4-core cloud machine (Intel Xeon, 2.6 GHz) under other load (load average 5 to 11), Python 3.13, numpy 2.5.3, scipy 1.18.1, torch 2.16.0 on its CPU device with `OMP_NUM_THREADS=1` and `--batch 500000`. Input: the made-up tile of 256 x 512 pixels, 65 layers, 24 chunks (a box of 50 MB). Output checked voxel by voxel in the same run.

| Render | Seconds, three runs a session | Output against `render_plain` |
| --- | --- | --- |
| `fastrender.render_plain` (three sessions) | 4.8 to 6.5 | the reference |
| `fastrender.render`, 4 threads (two sessions) | 0.7 to 1.7 | the same bytes |
| `fastrender.render`, 1 thread (one session) | 1.8 to 1.9 | the same bytes |
| `gpurender.render_chunks`, torch on the CPU, float64 (two sessions) | 4.6 to 5.9 | the same bytes |

Most of the gain is the float32 copy per layer that is gone, so it grows with the size of the box; a plain loop that converts its box once should come close to the one-thread row (not measured). On a GPU: Not measured.

Memory: `render` needs the box and the output. `render_chunks` holds the chunks and about 250 bytes for each sample of a batch, 0.5 GB with the default `--batch`.

## For agents

- **Command:** `python3 -m kit.gpurender check --device cuda --json`; without a GPU `--device none`.
- **Parse:** `pass`, then per render `differ`, `max_abs` and `seconds`.
- **Rerun:** Safe; it writes nothing.
- **Success:** Exit 0 and `pass: true`.
- **Not a pass:** A pass on the CPU device taken for a pass on a GPU; a pass in float64 taken for one in float32; a render of zeros because the box or chunk list was too small.
- **Go-ahead:** Nothing on your own machine; renting a GPU needs a yes.
- **Never:** Share a `ChunkPool` between two volumes or levels; call the layers or a map made from them a reading.

## Tests

`python3 -m unittest tests.test_gpurender -v`: 26 tests on made-up tiles; the ten that need torch skip without it. They cover the comparisons and controls above, the edges of the box, that `chunks_for` names every chunk a render reads, also with `flip` and offsets on one side of the surface, the pool, refused inputs, and the command's exit codes. Not covered: a GPU, mps, a real scan, VC3D's renders.

## History

- 2026-12-25: first public version (built on public `main` at `284f5ad2`).

## Related

- [fasttiles](fasttiles.md): reads the tiles of a finished surface volume.
- [layers](layers.md): a surface volume to numbered layer TIFFs.
- [vc3d-seat](vc3d-seat.md): whether a rendered stack sits on a sheet.
- [scrollperf](scrollperf.md): loaders for training patches.
