# scrollcarb: carbonization physics for ScrollSim

Opt-in carbonization effects on ScrollSim's synthetic scroll CT (kit.scrollsim2): compaction with an outer-hotter gradient, a charred skin, fused contacts and ink crackle, with the truth kept exact.

| Field | Value |
| --- | --- |
| Id | `scrollcarb` |
| Status | Experimental |
| Kind | kit module,kit entry point |
| Area | Training |
| Run | `from kit import scrollcarb` (`scrollcarb.make_scroll(over)`); `python -m kit.scrollcarb show` |
| Code | `kit/scrollcarb.py` |
| Tests | `tests/test_scrollcarb.py` |
| Needs | Python 3.10 or newer, numpy and scipy (as kit.scrollsim2). No scroll data, no network |
| Runs on | CPU. With every effect on, a 128^3 crop takes about 1.3 to 1.6 times the plain render (the two windings around each voxel are looked up again); measured 2026-12-02 in a 4-core cloud container |
| Network | None |
| Writes | Nothing (a library; `show` prints) |
| Go-ahead | Not needed |
| Released | Scrolls kit, with ScrollSim (2 Dec 2026) |
| Checked | 2026-12-02 against commit `eeab147` plus this module (7 tests, about 50 s) |

## What it does

Herculaneum scrolls were carbonized and crushed in 79 CE. [scrollsim2](scrollsim2.md) renders rolled, pressed sheets with exact truth but models carbonization only through bubbles, cracks and ply density variation. This module adds four opt-in effects through a subclass `Scroll2C` of scrollsim2's `Scroll2`, without changing kit/scrollsim2.py. `make_scroll(over)` returns a plain `Scroll2` when no effect is on, so a scroll without the keys is scrollsim2's own, bit for bit.

- *Compaction with an outer-hotter gradient* (`carb_thin`, `carb_grad`, `carb_mass`): each winding loses a share of its thickness, `carb_thin` at the outermost winding and `carb_thin` x (1 - `carb_grad`) at the center, linear in between. Each winding is pulled in by what its pressed contacts lost, so contacts stay closed. `carb_mass` keeps that share of the lost areal mass, so the ply peak rises.
- *Charred skin* (`carb_crust`, `carb_skin_um`): density times 1 + `carb_crust` exp(-depth / skin) under each face of the sheet, either sign.
- *Fused contacts* (`carb_fuse`, `carb_fuse_gap`): the density dip between two touching windings is filled in, fully where their half-maximum faces touch, falling to none over a face gap of `carb_fuse_gap` voxels.
- *Ink crackle* (`carb_ink_crack`, `carb_ink_cell`, `carb_ink_crack_w`): the ink deposit loses density on the edges of a Voronoi tiling of the page, like cracked mud.

Geometry truth stays exact: compaction acts on the parent's own thickness and radius grids, so labels, surfaces, the center line and ink truth follow the sheet. The other effects change density only; labels, ink truth and the noink twin are unchanged.

Almost none of the amplitudes is published. Sources, claim labels and the reasoning behind each range: [`../logs/2026-12-02-carbonization.md`](../logs/2026-12-02-carbonization.md). The ranges are wide limits, not a calibration, and no realism measurement of these effects is published here. Everything is synthetic: a score on these volumes is model output on synthetic data, never a reading.

## When to use it

- Synthetic crops for ink or geometry work that should include carbonization effects, with every voxel's truth still known.
- A probe of one effect: `scrollcarb.make_scroll(dict(over, carb_fuse=1.0)).scan_block(...)`.

Do not use it:

- For full-scroll renders with `python -m kit.scrollsim2 make`: its workers build a plain `Scroll2`, which refuses these keys. Call `Scroll2C.scan_block` per crop instead.
- For scanner effects (blur, noise, grey-value maps): those belong to scrollsim2's scan model.

## Quick start

```bash
python -m kit.scrollcarb show
```

`show` prints each key with its default and range (`carb_thin: default 0, range 0 to 0.6`, ...). In Python:

```python
from kit import scrollcarb
sc = scrollcarb.make_scroll({"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "seed": 4,
                             "contact_share": 0.5, "carb_thin": 0.3, "carb_mass": 0.5, "carb_fuse": 0.7})
ct, labels, _ = sc.scan_block(8, 24, 40, 120, 40, 120)
```

## Checks and controls

`tests/test_scrollcarb.py` pins the CT, labels, ink and truth extras of a block with every sheet-physics feature and the ink writer on to a hash made by `main` before this module existed, so the defaults are bit for bit unchanged; then it checks that each effect does what it says (and only that) and that every effect together is block independent. Each check can fail: the hash on any change to the default path, and the effect tests on a sign or a mask error.

Cross-scroll validation: not applicable to the generator itself (it makes no claim about a real scroll).

Claim label: Interpretation or Untested idea for each range, as the log labels them.

## Commands and options

### `python -m kit.scrollcarb show`

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | Print the keys as JSON (`default`, `low`, `high`) |

### Keys (on top of kit.scrollsim2's)

| Key | Default | Range | Meaning |
| --- | --- | --- | --- |
| `carb_thin` | 0 | 0 to 0.6 | share of thickness lost at the outermost winding; 0 off |
| `carb_grad` | 0.5 | 0 to 1 | the center loses 1 - `carb_grad` of the outer loss |
| `carb_mass` | 0 | 0 to 1 | share of the lost areal mass kept |
| `carb_crust` | 0 | -0.9 to 1 | skin density change; 0 off |
| `carb_skin_um` | 6 | 0.5 to 60 | skin e-folding depth, micrometers (converted with `voxel_um`) |
| `carb_fuse` | 0 | 0 to 1 | share of the dip between touching windings filled; 0 off |
| `carb_fuse_gap` | 1.5 | above 0 to 8 | face gap over which fusing falls to none, voxels |
| `carb_ink_crack` | 0 | 0 to 1 | share of the ink deposit removed on crackle lines; 0 off |
| `carb_ink_cell` | 12 | 3 to 200 | crackle cell size, voxels along the sheet and z |
| `carb_ink_crack_w` | 0.5 | 0.2 to cell / 4 | crack half width (Gaussian sigma), voxels |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `wants(over)` | bool | nothing | True when OVER turns on any effect |
| `split(over)` | (scrollsim2 OVER, carbonization keys) | `SimError` on a value out of range | The keys checked, defaults filled |
| `params(over=None)` | dict | `SimError` | scrollsim2.params of OVER with the carbonization keys put back |
| `make_scroll(over)` | `Scroll2C` or `kit.scrollsim2.Scroll2` | `SimError` | Plain `Scroll2` when no effect is on |
| `Scroll2C(over)` | a scroll | `SimError` | `scan_block`, `density_block`, `voxels`, `truth_block`, `surface` as the parent; `crackle(s, z)` the crack field |
| `main(argv=None)` | exit code | nothing | `show` |

## Inputs

A scrollsim2 parameter dict (lengths in voxels unless named `_um`) with any of the keys above.

## Outputs

The parent's arrays (uint8 CT, labels, ink truth, truth extras); `ink_report()` adds `carbonization` (the keys).

| Exit code | Meaning |
| --- | --- |
| `0` | `show` printed |
| `2` | a usage error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `carb_... lies in A to B` | a value out of range | set it in range |
| `carb_ink_crack_w is at most carb_ink_cell / 4` | cracks wider than a quarter of a cell would cover it | lower the width or raise the cell |
| `unknown parameter carb_...` from kit.scrollsim2 | the keys were passed to `scrollsim2.params` or `scrollsim2 make` | use `scrollcarb.params` and `scrollcarb.make_scroll` |

## How it works

1. `Scroll2C.__init__` takes the `carb_*` keys out, builds the parent with the rest (every random field from the seed in the same order; this module draws no random number), then records the keys in `p2`.
2. `_physics_build` (before the parent's joins and ripple): the kept share is linear in the node index, 1 - `carb_thin` x (1 - `carb_grad` (1 - frac)), frac 0 at the center and 1 at the last used winding, so bilinear lookups and `_keep(theta)` agree exactly. The thickness grid is multiplied by it; each node's lost thickness times `touch` and the node's `press` is summed over the windings inside and taken off the radius. After the parent's sheet physics the turn floor (0.75 of the contact spacing, as the parent's ripple uses) is restored.
3. `voxels`: the parent's voxels, then the two windings around each point (j and j + 1 of the turn search) are looked up again. The nearer one gives the gain 1 + `carb_mass` (1 / keep - 1) times 1 + `carb_crust` exp(-depth / skin), depth below the face at the outer plies' half maximum (0 beyond it). The ink deposit near a face is scaled with the papyrus there (ink_rho is relative to the papyrus). Fusing: between the verso peak of j and the recto peak of j + 1, with face gap g, the density rises by `carb_fuse` x clip(1 - g / `carb_fuse_gap`, 0, 1) of its shortfall below the lower ply peak.
4. `_ink_apply`: the parent's ink writer, then the deposit it added loses `carb_ink_crack` x `crackle(s, z)` of itself. `crackle`: one seed per cell of `carb_ink_cell`, hashed with salt 406, a point reads its 3 x 3 cells and takes a Gaussian (sigma `carb_ink_crack_w`) of its distance to the bisector of its two nearest seeds.

## Cost and time

See Runs on. The added work is one more turn search and two lookups per point when skin, mass or fusing is on, and nine hashes per inked point for the crackle.

## For agents

- **Command:** one scroll in Python: `scrollcarb.make_scroll(over)`, then `scan_block(z0, z1, y0, y1, x0, x1)`; `python -m kit.scrollcarb show --json` for the keys.
- **Parse:** the `--json` key table; `ink_report()["carbonization"]` for the keys a scroll used.
- **Rerun:** deterministic; the same parameters give the same bytes whatever the block split (test).
- **Success:** the tests pass.
- **Not a pass:** a model scoring well on these volumes says nothing about a real scroll.
- **Go-ahead:** Nothing.
- **Never:** pass the keys to kit/scrollsim2.py; call the ranges a calibration; call a score on these crops a reading.

## Tests

`python -m unittest tests.test_scrollcarb` (7 tests, about 50 s): off by default and bit for bit unchanged against a hash made on `main` before the module existed, refusals (and scrollsim2 still refuses the keys), compaction thins the outer windings more and keeps labels and surfaces exact (the all-turns reference lookup agrees), fusing fills only the dip between touching windings and never above a ply peak, the skin scales the sheet either way and keeps labels, the crackle removes only deposit and keeps ink truth and the twin, and block independence with every effect on.

## History

- 2026-12-02: first version, on base `eeab147`: compaction with an outer-hotter gradient, charred skin, fused contacts, ink crackle; defaults unchanged bit for bit.

## Related

- [scrollsim2](scrollsim2.md): the parent simulator and its sheet physics.
- [hardcases](hardcases.md): exact 3D layouts of the hard parts of papyrus CT.
- [`../logs/2026-12-02-carbonization.md`](../logs/2026-12-02-carbonization.md): sources and the reasoning behind each range.
