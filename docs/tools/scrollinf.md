# scrollinf: an infinite synthetic scroll, rendered lazily

A ScrollSim-style rolled sheet with no end in z: any box at any height is rendered on demand from the seed and the voxel position, with exact truth, seamless across chunk borders, and a patch stream that never repeats.

| Field | Value |
| --- | --- |
| Id | `scrollinf` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | `python -m kit.scrollinf block Z0 Z1`; library `from kit.scrollinf import InfiniteScroll, patches, torch_dataset` |
| Code | `kit/scrollinf.py` |
| Tests | `tests/test_scrollinf.py` |
| Needs | Python 3.10 or newer, numpy, scipy; torch only for `torch_dataset`. No scroll data |
| Runs on | CPU, one core. One 64^3 chunk inside the roll: 0.59 s; one 64 x 256 x 256 slab (the whole default section): 13.2 s (4-core x86_64 container, 5 Dec 2026, one run each) |
| Network | None |
| Writes | Nothing, or one `.npz` with `block --out` |
| Go-ahead | Not needed |
| Released | Public on `main` since 2026-12-05; not yet listed in the README's "Released tools" section |
| Checked | 2026-12-05 against commit `1dde49f` |

## What it does

`InfiniteScroll(seed)` is a rolled sheet whose z axis has no bounds (negative heights too) and whose cross-section is `section` (256 x 256 voxels by default). Nothing is rendered ahead: `scroll[z0:z1, y0:y1, x0:x1]` renders that box when asked, and `block` returns its truth with it. Every value is a function of the seed and the absolute voxel position only:

- Sheets: the geometry lives on z nodes every `NODE_Z` (8) voxels. Node m holds the radius of every unwrapped angle sample, built from (seed, m): winding k + 1 lies one local spacing outside winding k at the same angle, the spacing a smooth value noise hashed from the seed, the unwrapped index and z, pressed toward `touch` times the thickness where a second noise falls below the contact threshold. Between nodes the radius is interpolated linearly in z. Nodes sit in a bounded LRU (`NODE_CACHE`, 64), so memory does not grow on a walk.
- CT: two Gaussian plies per winding, the gray map of ScrollSim v2 (`air`, `bright`), a Gaussian blur rendered with a halo of `int(4 blur + 0.5) + 1` voxels, and white noise hashed by position. A box alone equals the same voxels cut from any larger box, bit for bit, so chunks meet without seams.
- Truth, exact at every voxel and continuous across chunk borders: `labels` (winding + 1, 0 off the sheet and in holes), `contact` (0 air, 1 sheet, 2 a voxel whose facing interface is pressed above 0.5), `u` (arc length from the sheet's inner end), `v` (z), `w` (signed offset from the winding's center along the rolled radius, inner side positive), `turn` (theta / 2 pi; its floor is the winding). NaN off the sheet.
- Drift: spacing, crush (squash and its axis), buckle amplitude and phase, contact share and hole share each follow a 1D value noise over z with lattice step `drift_len` (2,048 voxels), hashed from the seed, so the character changes slowly along the length and does not repeat. `drift(z)` returns them.
- Streaming: `patches(seed, size)` yields patches forever; patch n starts at z = n size_z, so no two patches share a voxel, with (y, x) hashed from (seed, n). Shards take every `shards`-th patch. `torch_dataset` wraps it as a torch `IterableDataset` sharded over DataLoader workers and over `rank` of `world` processes.

This is a separate, simpler model than kit.scrollsim2: no ink writer, no sheet physics, no CT scan model beyond blur and noise. It is not calibrated against any scan; a score on its volumes says nothing about a real scroll.

## When to use it

- You want training patches without a dataset on disk, as many as the run needs, none repeated.
- You need a test volume larger than memory, or one you can read at any height, with exact truth.
- Not for: a scroll with ScrollSim v2's scan model, ink or physics (use [scrollsim2](scrollsim2.md) and [simfarm](simfarm.md)); claims about real scrolls.

## Quick start

```bash
python -m kit.scrollinf block 1000000 1000032 --seed 7
```

```python
from kit.scrollinf import InfiniteScroll, patches
sc = InfiniteScroll(7)
ct = sc[1_000_000:1_000_064, 64:192, 64:192]          # uint8, rendered now
ct, truth = sc.block(0, 32, 0, 256, 0, 256)            # truth: labels, contact, u, v, w, turn
for p in patches(7, size=(32, 64, 64), count=4):
    print(p["index"], p["origin"], p["ct"].shape, int((p["labels"] > 0).sum()))
```

A demo walk in a training loop:

```python
from torch.utils.data import DataLoader
from kit.scrollinf import torch_dataset
dl = DataLoader(torch_dataset(7, size=(32, 64, 64), kinds=("labels",)), batch_size=4, num_workers=2)
for step, batch in enumerate(dl):          # batch["ct"]: uint8 (4, 32, 64, 64); batch["labels"]: int64
    if step == 2:
        break
```

## Checks and controls

Claim label: Model output (properties of a simulator, checked by its own tests; nothing about real scrolls).

The tests compare a box rendered alone with the same voxels of a larger box (CT and every truth array, bit for bit), the concatenation of two boxes that meet at z = 0 with one box across it, two scrolls of the same seed (equal) and of another seed (different), distant heights (different), and the peak RSS before and after a walk of 100 chunks (under 40 MB of growth, with the node cache at its cap). A patch stream split over two shards covers every index once with disjoint z bands.

## Commands and options

### `python -m kit.scrollinf block`

`python -m kit.scrollinf block Z0 Z1 [--seed N] [--yx Y0 Y1 X0 X1] [--out FILE.npz] [--json]` renders one box and prints its CT mean, sheet share, windings, pressed share and the drift at its middle height. Exit 0 on success, 2 on a refused box or parameter.

| Option | Default | Meaning |
| --- | --- | --- |
| `z0` | required | first z of the box (any integer, negative too) |
| `z1` | required | end of the box in z (above `z0`) |
| `--seed N` | `0` | the scroll's seed |
| `--yx Y0 Y1 X0 X1` | the whole section | the box in y and x |
| `--out FILE.npz` | none | write `ct` and the truth arrays |
| `--json` | off | one line of JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `params(over=None)` | dict | `SimError` on an unknown key or a value out of range | `DEFAULTS` updated by OVER |
| `InfiniteScroll(seed=0, over=None)` | object | `SimError` as `params`, or when the section holds less than two windings | `scroll[z0:z1, y0:y1, x0:x1]` (uint8 CT; z needs both bounds; an integer drops its axis), `block(z0, z1, y0, y1, x0, x1, kinds=KINDS)` (CT, truth dict), `truth(...)` (truth only, no CT), `chunk(cz, cy=0, cx=0, kinds=KINDS)` (the chunk of edge `CHUNK`), `drift(z)`, `node(m)`, `points(z, y, x)` (density and truth at any points), `rolled(z, y, x)` |
| `patch_origin(seed, n, size, section)` | (z0, y0, x0) | | Patch N's origin: z0 = N size_z, (y0, x0) hashed |
| `patches(seed, size=(32, 64, 64), start=0, shard=0, shards=1, kinds=('labels',), over=None, count=None)` | generator of dicts: `ct`, the truth KINDS, `origin`, `index` | `SimError` on a bad size, shard, or a patch larger than the section | Fresh patches forever (or COUNT) |
| `torch_dataset(seed, size=(32, 64, 64), start=0, kinds=('labels',), over=None, rank=0, world=1)` | torch `IterableDataset` | `SimError` without torch | Sharded over DataLoader workers and RANK of WORLD; integer truth as int64 |
| `main(argv=None)` | exit code | | The command line |

`KINDS` is `labels`, `contact`, `uvw` (u, v and w) and `turn`.

## Inputs

None from disk. Parameters (`over`), lengths in voxels:

| Key | Default | Meaning |
| --- | --- | --- |
| `section` | `[256, 256]` | y, x of the cross-section |
| `r0`, `pitch`, `pitch_sd`, `pitch_drift` | 12, 12, 0.12, 0.15 | inner radius, mean spacing, its variation along each winding, its relative drift along z |
| `thick`, `ply_sigma`, `touch` | 5, 0.8, 0.85 | winding thickness (two plies), ply sigma as a share of a quarter thickness, spacing at full contact as a share of the thickness |
| `contact`, `contact_drift` | 0.35, 0.2 | mean share of pressed interfaces and its drift (clipped to 0.02 to 0.9) |
| `holes` | 0.02 | mean share of missing sheet (drifts between 0 and twice it) |
| `squash`, `squash_drift`, `alpha_drift` | 0.7, 0.2, 1 | crush ratio, its drift (clipped to 0.3 to 1), the crush axis's drift in half turns |
| `buckle`, `buckle_len` | 4, 96 | largest buckling fold amplitude and its wavelength |
| `drift_len` | 2048 | lattice step of every drift along z |
| `margin`, `air`, `bright`, `noise`, `blur`, `seed` | 6, 60, 150, 3, 0.9, 0 | air at the section edge, gray levels, noise sd, blur sigma, seed |

These values are assumptions chosen by eye, not a calibration.

## Outputs

Arrays in memory: CT uint8; `labels` uint16; `contact` uint8; `u`, `v`, `w`, `turn` float32 (NaN off the sheet). `block --json` prints `tool`, `seed`, `box`, `ct_mean`, `sheet_share`, `windings`, `pressed_share`, `drift`, and `out` when written.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `unknown parameter KEY` | a key not in `DEFAULTS` | check the spelling |
| `section is two sizes (y, x) of 32 voxels or more` | a bad section | two sizes, 32 or more |
| `thick is above 0 and pitch above thick` | windings would overlap | raise `pitch` |
| `touch lies in 0 to 1` | contact spacing out of range | 0 to 1 |
| `contact lies in 0 to 1 and holes in 0 to 0.5` | a share out of range | fix it |
| `squash lies in 0.3 to 1` | crush too strong | 0.3 to 1 |
| `pitch_sd plus pitch_drift is below 0.8` | spacing could reach zero | lower them |
| `drift_len is 64 voxels or more and buckle_len 16 or more` | drift or fold too short | raise them |
| `KEY is 0 or more` | a negative amplitude or length | 0 or more |
| `the section holds less than two windings; raise section or lower pitch` | the cross-section is too small | a larger `section` |
| `a box needs z0 < z1, y0 < y1 and x0 < x1` | an empty box | fix the bounds |
| `unknown truth kind KIND; known: ...` | a kind not in `KINDS` | one of `labels`, `contact`, `uvw`, `turn` |
| `index with at most three axes: z, y, x` | too many axes | three at most |
| `index with slices of step 1 or integers` | a stepped slice | step 1 |
| `z has no end: give both bounds, scroll[z0:z1, ...]` | an open z slice | give z0 and z1 |
| `size is three sizes (z, y, x) of 1 voxel or more` | a bad patch size | three positive sizes |
| `shard lies in 0 to shards - 1` | a bad shard | fix it |
| `a patch is no larger than the section in y and x` | the patch does not fit | a smaller patch or larger section |
| `torch_dataset needs torch` | torch is not installed | install torch, or use `patches` |

## How it works

For a voxel at (z, y, x): the drift at z gives the crush axis, squash, buckle and phase; the voxel is rotated into the crush frame, the buckle shear removed and the squash undone, giving the rolled point (radius rho, angle fraction f). A binary search over windings at that angle (the radius rises with the winding at a fixed angle) finds the windings just inside and outside rho; each adds its two plies, and the nearer one within half the thickness labels the voxel. Holes are a value noise over (u, z) above the threshold that leaves the drifting hole share. The CT is rendered on the box grown by the blur halo and cut back, so its core never depends on the box. See the module docstring.

## Cost and time

A box costs about 3 microseconds per voxel on one core of a 4-core x86_64 container (5 Dec 2026): 0.59 s for a 64^3 chunk, 13.2 s for a 64 x 256 x 256 slab. Memory: the box's arrays plus at most `NODE_CACHE` geometry nodes (about 0.3 MB each at the defaults). Run several DataLoader workers to stream faster; each renders its own patches.

## For agents

- **Command:** `python -m kit.scrollinf block 0 32 --seed 7 --json`.
- **Parse:** `sheet_share`, `windings`, `pressed_share`, `drift`.
- **Rerun:** safe; writes nothing without `--out`.
- **Success:** exit 0 and `sheet_share` above 0.
- **Not a pass:** a box of only air (outside the section).
- **Go-ahead:** Nothing.
- **Never:** call its volumes realistic, or report a score on them as evidence about a real scroll.

## Tests

`python -m unittest tests.test_scrollinf -v` (9 tests, about a minute on 4 cores; skips without numpy and scipy, the torch test without torch): chunk alone against a larger box, borders and continuity of u and turn, same and other seed, drift along z without a short period, truth consistency (u and w finite on the sheet only, w within half the thickness, the floor of turn equals the winding, pressed voxels present), bounded peak RSS on a 100-chunk walk, the patch stream across shards, the torch dataset over two workers, and the refusals.

## History

- 2026-12-05: first version (`1dde49f`).

## Related

- [scrollsim2](scrollsim2.md): the full simulator with scan model, physics and ink, in a fixed box.
- [simfarm](simfarm.md): datasets on disk from scrollsim2.
- [scrollfast](scrollfast.md): faster scrollsim2 renders.
