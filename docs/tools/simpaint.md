# simpaint: learned CT texture over ScrollSim's exact layouts

Paints ScrollSim Hard Cases sheet layouts with Synthetic-Slices' learned diffusion texture (their v0.2 generator), as 2D tiles or as z-coherent 3D stacks, so the texture is learned while every sheet label stays exact.

| Field | Value |
| --- | --- |
| Id | `simpaint` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | `python -m kit.simpaint tiles\|volume\|check`; library: `from kit import simpaint` |
| Code | `kit/simpaint.py` |
| Tests | `tests/test_simpaint.py` |
| Needs | Python 3.10 or newer, numpy, scipy, torch, safetensors, huggingface_hub, scikit-image, opencv-python-headless; the `synthetic_slices` package at commit `bf8d26f502ed38c188c409d7f3011a7a11c4cf89` (`pip install --no-deps git+https://github.com/vincentl065/Synthetic-Slices@bf8d26f502ed38c188c409d7f3011a7a11c4cf89`) |
| Runs on | GPU (cuda) or CPU. CPU in a 4-core cloud container: about 2.8 s per 256 px tile per sampling step (2 tiles, 2 steps, 2 Dec 2026), so the default 32 steps take about 1.5 minutes a tile; their README gives 34 s a tile on 8 CPU threads |
| Network | huggingface.co once per weight file (`vincentl065/Synthetic-Slices`), cached by huggingface_hub; github.com for the package install |
| Writes | `tiles`: one `.npz` (the shard with `image` painted, `image_phys` kept, `style`, `credit`); `volume`: one `.npz` with `ct`, `sheet`, `lines` |
| Go-ahead | Not needed on your own machine |
| Released | Scrolls kit (2 Dec 2026) |
| Checked | 2026-12-02 against commit `eeab147` plus this module (12 tests; the quick start below run on CPU with the real package and weights) |

## What it does

[ScrollSim Hard Cases](hardcases.md) draws exact papyrus sheet layouts (spirals, 3D folds, delamination, cracks, frayed edges, contact) and renders them with hand-made CT physics. [Synthetic-Slices](https://github.com/vincentl065/Synthetic-Slices) v0.2 by vincentl065 trains a diffusion model (an EDM U-Net of about 36 M parameters) on real 9.4 um scroll CT, conditioned on sheet lines, the distance to the nearest line and a scan style. simpaint feeds that model the Hard Cases lines instead of its own 2D layouts, so the papyrus texture is learned while the geometry stays exact. Their post-painting steps (crushed look, crack opening, inclusions, debris) run after the model, as in their benchmark recipe.

`volume` paints a z stack with the same starting noise on every slice and churn 0, so the sampler is a deterministic function of the condition: neighboring slices, whose lines move little, get nearly the same texture. That gives 3D-coherent learned texture over 3D geometry, which Synthetic-Slices (2D slices only) does not offer. `coherence(vol)` measures it as the mean correlation of neighboring slices.

Licenses and credit: their code is MIT and is installed, not copied into this repository; their weights, and anything painted with them, are CC BY-NC 4.0. Weights are fetched at run time and checked against the sha256 pins in `WEIGHTS`. `CREDIT` is stored in every painted shard. The pinned generator is the one their README says was retrained without any Paris 4 data so that Paris 4 can serve as a fair test (read 2 Dec 2026); simpaint never draws its `Paris4` style.

The painted texture is model output; painted tiles are synthetic data.

## When to use it

- To train a sheet detector or tracer on learned-texture tiles with exact labels from [ScrollSim Hard Cases](hardcases.md).
- To make a small z-coherent painted 3D block with exact sheet truth.

Do not use it for a full scroll (use [scrollsim2](scrollsim2.md)), or on a CPU for more than a handful of tiles. For a texture learned from your own real CT, see [simgan](simgan.md).

## Quick start

```bash
pip install --no-deps git+https://github.com/vincentl065/Synthetic-Slices@bf8d26f502ed38c188c409d7f3011a7a11c4cf89
python -m kit hardcases tiles /tmp/t.npz --n 2 --seed 5
python -m kit.simpaint tiles /tmp/t.npz /tmp/tp.npz --device cuda
python -m kit.simpaint volume /tmp/v.npz --kind hairpin --seed 3 --shape 32,256,256 --device cuda
```

Success: exit 0 and a JSON line, `{"out": ..., "n": 2}` for `tiles`; `volume` adds `coherence` (0.999 on a 4-slice CPU run with 2 steps) and the layout. `check` prints the pinned weight paths after their hashes pass.

## Checks and controls

- Pins: a weight whose sha256 differs from `WEIGHTS` is refused (`PaintError`), and so is a name outside `WEIGHTS`; the package commit to install is `PIN_COMMIT`.
- Coherence: identical slices give 1.0, independent noise slices about 0 (tested).
- The flow is tested with a stand-in package (no weights, no network): the physics render is kept as `image_phys`, the `Paris4` style is never drawn, the shard is seeded (same seed, same tiles), each guidance group is sampled with its own guidance, and `volume` uses churn 0 with one starting noise.
- Not checked here: whether painted tiles help a model on real CT. Their README reports that a detector trained on their own synthetic tiles beat one trained on real labeled slices on Paris 4; that result is theirs and was not reproduced with Hard Cases layouts.

Cross-scroll validation: claim-dependent; this page makes no real-data claim.

Claim label: Model output (the texture), synthetic data (the tiles).

## Commands and options

### `python -m kit.simpaint tiles IN OUT`

| Option | Default | Meaning |
| --- | --- | --- |
| `IN` (`inp`) | required | A Hard Cases shard (`python -m kit hardcases tiles`) |
| `OUT` | required | The painted shard (`.npz`) |
| `--seed` | 1 | Sampler and style seed |
| `--steps` | 32 | Heun steps |
| `--device` | auto | `cuda` when available, else `cpu` |
| `--style` | random | `random` (one of their scan styles, never `Paris4`) or `unknown` (their no-style id) |
| `--batch` | 16 | Tiles per sampler call |

### `python -m kit.simpaint volume OUT`

| Option | Default | Meaning |
| --- | --- | --- |
| `OUT` | required | The painted block (`.npz`) |
| `--kind` | hairpin | The Hard Cases kind |
| `--seed` | 1 | Layout, style and noise seed |
| `--shape` | 32,256,256 | z,y,x |
| `--steps` | 32 | Heun steps |
| `--device` | auto | `cuda` when available, else `cpu` |

### `python -m kit.simpaint check`

Imports the package and downloads and checks every pinned weight file.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `weight(name)` | local path | `PaintError` | downloads once, checks sha256 |
| `package()` | the synthetic_slices module | `PaintError` | |
| `load(device='auto')` | (package, network, device) | `PaintError` | |
| `condition_arrays(lines)` | (lines uint8, distance float32 at 1/4 px) | | their condition inputs |
| `paint(net, S, lines, styles, guidance, gen, device, steps=32, churn=30.0, dtype='auto')` | uint8 (B, H, W) | | one batch |
| `paint_shard(shard, seed=1, device='auto', steps=32, style='random', batch=16, progress=print)` | shard dict | `PaintError` | adds `image_phys`, `style`, `credit` |
| `paint_volume(lines_zyx, seed=1, device='auto', steps=32, style=None, guidance=1.6, progress=print)` | uint8 (Z, H, W) | `PaintError` | same noise every slice, churn 0 |
| `coherence(vol)` | float | | mean neighboring-slice correlation; nan for one slice |
| `main(argv=None)` | exit code | | the command line |

## Inputs

A Hard Cases shard with `image`, `lines`, `guidance`, `crushed`, `crack` and `air`; tiles of 256 px or multiples of 128 (their sampler's windows), at 9.362 um.

## Outputs

`tiles`: the shard with `image` painted (uint8), `image_phys` (the physics render), `style` (their style index, never `Paris4`) and `credit`, every label array unchanged. `volume`: `ct` (uint8, z,y,x), `sheet` (sheet id plus 1) and `lines`. Exit 0 written, 2 refused (`kit simpaint: ...`).

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit simpaint: ...` | any refusal below, exit 2 | read the rest of the line |
| `needs huggingface_hub` | the package is missing | `pip install huggingface_hub` |
| `needs the synthetic_slices package: pip install --no-deps git+URL@COMMIT` | not installed | install at `PIN_COMMIT` with `--no-deps` |
| `NAME: sha256 HASH differs from the pin PIN` | the weight file on the Hub changed | stop; review the new weights before pinning them |
| `is not a pinned weight file` | a name outside `WEIGHTS` | use a pinned name |
| very slow | CPU | run on a GPU |

## How it works

For each tile, the lines and the quarter-pixel distance to the nearest line form their condition (`synthetic_slices.condition`); their EDM Heun sampler (32 steps, churn 30, 256 px windows) samples with classifier-free guidance 1.6 for folds and hard cases and 1.0 for plain stacks and spirals, as the shard's `guidance` says; their `v3.paint_after` adds the crushed look, crack opening, inclusions and debris. `volume` rasterizes one 3D layout slice by slice and samples each slice from the same seeded noise with churn 0.

## Cost and time

CPU, 4-core cloud container, 2 Dec 2026: 2 tiles of 256 px at 2 steps in 11 s of sampling (20 s with model load); a 4 x 256 x 256 volume at 2 steps in 21 s. Sampling time grows with steps, so plan on a GPU for real sets. GPU time not measured here.

## For agents

- **Command:** `python -m kit.simpaint tiles IN.npz OUT.npz --device cuda`
- **Parse:** the JSON line; the shard's `image` and `image_phys`
- **Rerun:** safe, overwrites OUT
- **Success:** exit 0
- **Not a pass:** painted tiles that look real; realism is judged only by a real-data test ([simscore](simscore.md))
- **Go-ahead:** none on your own machine
- **Never:** copy their weights or painted tiles anywhere without their CC BY-NC 4.0 credit; use the `Paris4` style

## Tests

`python -m unittest tests.test_simpaint` (pins, refusal of an unpinned or changed weight, a missing package, condition arrays, coherence, and the painting flow with a stand-in package; the flow tests skip without torch).

## History

- 2026-12-02: released in the Scrolls kit (`b0c57d6`), with its own tests and a stand-in package for the painting flow.

## Related

- [ScrollSim Hard Cases](hardcases.md), [simgan](simgan.md), [simscore](simscore.md), [scrollsim2](scrollsim2.md)
- Synthetic-Slices: https://github.com/vincentl065/Synthetic-Slices and https://huggingface.co/vincentl065/Synthetic-Slices
