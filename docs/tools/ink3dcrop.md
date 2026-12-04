# ink3dcrop: score a 3D ink prediction on one CT crop, with controls that can fail

Scores a 3D ink prediction on a crop of at most 2.5 mm a side against published 2D ink labels, in a thin slab around a published segment's surface, with one- and two-sheets-away, shuffled-depth and bleed controls, so 3D ink models can be compared on the prize's crop format.

| Field | Value |
| --- | --- |
| Id | `ink3dcrop` |
| Status | Experimental |
| Kind | kit module |
| Area | Scoring and controls |
| Run | `python -m kit.ink3dcrop score`, `synth`, `controls`; library `from kit import ink3dcrop` |
| Code | `kit/ink3dcrop.py` |
| Tests | `tests/test_ink3dcrop.py` |
| Needs | Python 3.9 or newer, numpy, tifffile; zarr 3 for the organizers' zarr labels; `kit.tifxyz`, `kit.auc`, `kit.finite`, `kit.ink3dreserve` |
| Runs on | CPU. One 256^3 crop with a 116,281-pixel scoring grid: about 1.5 s with 200 bootstrap draws (measured 2026-12-01, cloud container, PHerc0009B). Memory: the prediction plus about 200 MB |
| Network | None (you fetch the crop, mesh and labels; Quick start shows how) |
| Writes | Nothing, or the JSON record with `--out`; `synth OUT` writes a small synthetic crop |
| Go-ahead | Not needed |
| Released | Scrolls kit, 3D ink community tools (December 2026) |
| Checked | 2026-12-01 against commit `eeab147` |

## What it does

The 3D Ink Detection Prize (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026) runs a model on CT crops of at most 2.5 mm a side, with no segmentation as input, and judges its 3D ink prediction in a thin slab around the recto; ink localised to one sheet is favoured. The judged regions are reserved, so entrants need a stand-in they may score on.

This tool scores one crop's prediction where the organizers have published 2D ink labels for a segment. It reads the prediction along the normals of that segment's surface (used only for scoring, as the prize uses reference surfaces, never as model input), takes the maximum over a slab of plus or minus 2 voxels, and scores the flattened map against the labels (AUC and recall at a 5 % false-positive rate). It reads the same slab moved one and two sheet pitches each way, and the same pixels at shuffled depths.

Terms: **gap1** and **gap2** are the AUC at the sheet minus the AUC one and two sheets away (worse side); **bleed1** is the share of the sheet's ink excess seen one sheet away; **onesheet** is the sheet's share of the ink excess over the five shifts (chance 0.2); **depth_drop** is the AUC at the sheet minus the shuffled-depth AUC.

Every score is model output on published labels: spent truth that many public models trained on, not a held-out test, and never a reading of text.

## When to use it

- You have a 3D ink model and want numbers on real CT that say whether its ink sits at the surface and on one sheet.
- You want to compare two models on the same crops, with controls that catch a model that only finds sheets.

Do not use it:

- for a 2.5D ink map on a flattened render: use [auc](auc.md) with its reverse-depth control;
- for exact voxel truth: use the synthetic [simink3d](simink3d.md) benchmark;
- on a crop from a reserved region: there are no public labels there, and training or reading for training is not allowed ([ink3dreserve](ink3dreserve.md)).

## Quick start

```bash
python -m kit.ink3dcrop controls
python -m kit.ink3dcrop synth demo && python -m kit.ink3dcrop score --pred demo/pred.npy --origin 1000,2000,3000 \
  --voxel-um 9 --mesh demo/mesh --labels demo/inklabels.npy --mask demo/supervision.npy --ct demo/ct.npy --out demo/r.json
```

Printed on 1 Dec 2026:

```text
PASS  truth scores AUC above 0.99 at the sheet  (1.0)
PASS  one-sheet model: gap1 above 0.3  (0.4214)
PASS  smeared model: same AUC, gap1 under 0.05  (0.0)
PASS  smeared model: bleed1 above 0.8  (1.0078)
PASS  one-sheet model: shuffled-depth control drops AUC by 0.05 or more  (0.1178)
PASS  smeared model: fails the shuffled-depth control  (0.0089)
PASS  random volume: AUC within 0.1 of 0.5  (0.5113)
PASS  random volume: fails the shuffled-depth control  (-0.0084)
SCORED: auc0 1.0  gap1 0.4214  bleed1 0.011  onesheet 0.2907  shuffled-depth 0.8822 (drop 0.1178)  -> demo/r.json
```

On real data (PHerc0009B, segment `20250919125754-auto_grown_20250919055754487_inp_hr`, the 8.64 um volume `20250521125136`): fetch the tifxyz mesh folder and level 2 of `inklabels.zarr` and `supervision.zarr` under its `ink-labels/2.401um-volume-20250820154339/20260918/` from the open-data bucket, cut a crop of the volume with any OME-Zarr reader, run your model on it, then:

```bash
python -m kit.ink3dcrop score --pred PRED.npy --origin Z,Y,X --voxel-um 8.64 --mesh MESH --labels INK.zarr \
  --mask SUP.zarr --label-level 2 --ct CT.npy --volume 20250521125136 --label "my model" --draws 200 --out OUT.json
```

PRED is your prediction on the crop (z, y, x), Z,Y,X the level-0 position of its first voxel, MESH the tifxyz folder, CT the same crop's CT (for the sheet pitch; or give `--pitch`). It worked when the exit code is 0 and OUT.json has `"verdict": "SCORED"`.

## Checks and controls

- **One and two sheets away** (`gap1`, `gap2`): on the synthetic crops a one-sheet model scores gap1 0.42, a model that copies ink onto every sheet 0.0, though both score AUC 1.0 at the sheet.
- **Shuffled depth** (`control.depth_drop`, `depth_ok` at 0.05 or more): each scoring pixel's slab samples are taken from random depths within one pitch of the surface (five seeds, a separate permutation per pixel). A model whose ink sits at the surface loses AUC (one-sheet model: 0.118); one that ignores depth does not (smeared: 0.009; random: -0.008). A single permutation shared by all pixels would only read another depth everywhere and keep the ranking; the tests show that and use the per-pixel shuffle.
- **Bleed and onesheet** (label-free): bleed1 0.011 for the one-sheet model against 1.008 smeared.
- **Real CT as a null model**: the CT itself as the prediction on a 256^3 PHerc0009B crop scores AUC 0.519 (95 % interval 0.483 to 0.582) with gap1 -0.037; the inverted CT 0.534, gap1 0.006. A score near those is no ink signal.
- **Refusals**: a crop over 2.5 mm a side (unless `--allow-large`), a prediction with Inf (NaN means no prediction), a surface that misses the crop, and a crop with no labeled ink or background (VOID, exit 3).

Claim label: Model output (every score); the shuffled-depth control is our construction, not the organizers' metric.

## Commands and options

### `python -m kit.ink3dcrop score`

| Option | Default | Meaning |
| --- | --- | --- |
| `--pred` | required | the 3D prediction: `.npy`, `.npz` (array `ink`) or zarr |
| `--origin` | required | level-0 `Z,Y,X` of the prediction's first voxel |
| `--factor` | `1.0` | level-0 voxels per prediction voxel |
| `--voxel-um` | required | the volume's level-0 voxel size |
| `--mesh` | required | the reference surface: a published segment's tifxyz folder |
| `--labels` | required | ink labels: a zarr store, or `.npy`, `.tif`, `.png` on the render grid |
| `--mask` | every pixel | supervision mask on the same grid |
| `--label-level` | `0` | zarr level of labels and mask |
| `--pitch` | from `--ct` | sheet pitch, level-0 voxels |
| `--ct` | none | the crop's CT, same grid and origin, for the pitch |
| `--half` | `2.0` | slab half thickness, voxels |
| `--step` | `0.5` | sample step along the normal |
| `--reduce` | `max` | `max` or `mean` over the slab |
| `--px-per-node` | about one per voxel | scoring pixels per mesh node step |
| `--draws` | `0` | block-bootstrap draws for `auc0_ci95` |
| `--volume` | none | the crop's volume; checked with [ink3dreserve](ink3dreserve.md) and recorded |
| `--allow-large` | off | score a crop over 2.5 mm a side |
| `--label` | empty | the model's name in the record |
| `--out` | print | the JSON record |
| `--json` | off | print the whole record |

### `python -m kit.ink3dcrop synth`

A 96^3 synthetic crop with flat sheets every 10 voxels.

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the folder to write |
| `--model` | `one-sheet` | `one-sheet`, `smeared`, `random` or `truth` |
| `--seed` | `0` | the stroke and noise seed |

### `python -m kit.ink3dcrop controls`

The scorer's checks on synthetic crops; exit 1 when one fails.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `score(pred, origin, xyz, valid, ink, sup, pitch, factor=1.0, half=2.0, step=0.5, reduce="max", px_per_node=None, draws=0)` | the record (numbers plus `_maps`, the five slab maps) | `CropError`, `kit.finite.NonFinite` | `xyz` (H, W, 3) in x, y, z voxel order |
| `ct_pitch(ct, origin, xyz, valid, factor=1.0)` | pitch in voxels, or None | `CropError` | first CT profile peak on each side, past 3 voxels |
| `check_crop(shape, voxel_um, factor=1.0)` | side lengths in mm | `CropError` over 2.5 mm | |
| `load_pred(path)` | the 3D array (memory-mapped for `.npy`) | `CropError` | `.npy`, `.npz`, zarr |
| `load_labels(ink, mask=None, level="0")` | `(ink, supervision or None)` | `CropError` | zarr or 2D images |
| `load_mesh(path)` | `(xyz, valid)` | `kit.tifxyz` errors | |
| `node_normals(xyz, valid)` | unit normals per node | | central differences |
| `footprint(xyz, valid, origin, shape, factor, reach)` | node window `(r0, r1, c0, c1)` | `CropError` when the surface misses the crop | |
| `scoring_grid(xyz, valid, win, labels_shape, px_per_node)` | dict of points, normals, label indices | | |
| `Reader(arr, origin, factor)` | nearest-voxel reader (`values(zyx)`) | `CropError` on Inf | |
| `depth_stack(reader, zyx, nrm, offsets)`, `reduce_rows(vals, how)` | values along normals; their max or mean | | |
| `recall_at(m, ink, use, fpr)`, `bleed(maps, use, top)`, `onesheet(maps, use)` | the scores above | | |
| `main(argv=None)` | exit code | | the command line |
| `synth(model, ...)`, `write_synth(out, model)` | arrays, or a folder | | |
| `controls()` | `(all_ok, rows)` | | |

## Inputs

The prediction is any float or integer 3D array on the crop (integers are scaled to 0 to 1; NaN marks voxels with no prediction). The mesh is a tifxyz folder (`x.tif`, `y.tif`, `z.tif`, `meta.json`) in level-0 voxels of the same volume. The labels are the organizers' `inklabels.zarr` and `supervision.zarr` for that segment (any level; the label grid is matched to the mesh grid by its size ratio) or 2D images on the same render grid.

## Outputs

| Field | Type | Meaning |
| --- | --- | --- |
| `verdict` | string | SCORED or VOID |
| `auc0`, `auc0_ci95` | number, list | AUC at the sheet and its block-bootstrap interval |
| `recall_fpr05` | number | share of ink pixels above the background's 95th percentile |
| `gap1`, `gap2`, `pairs` | number, dict | AUC lost one and two sheets away, per side |
| `bleed1`, `bleed2`, `onesheet` | number | label-free localisation |
| `control` | dict | `shuffled_depth_auc`, each seed's, `depth_drop`, `depth_ok` |
| `coverage`, `pixels`, `supervised_px`, `ink_px` | numbers | how much of the surface the crop covers |
| `reserve` | dict | the [ink3dreserve](ink3dreserve.md) verdict, when `--volume` is given |
| `pitch_vox`, `crop_mm` | numbers | the pitch used and the crop size |

| Exit code | Meaning |
| --- | --- |
| `0` | scored |
| `1` | `controls` found a failing check |
| `2` | refused input (size, Inf, surface outside the crop, no pitch) |
| `3` | VOID: no labeled ink or no labeled background in the slab |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `the surface does not pass through the crop: no mesh vertex lies within N voxels of the box A to B` | The origin or the mesh is in another frame | Give the crop's level-0 origin in the mesh's volume |
| `ink3dcrop: PATH: a prediction is a 3D array (z, y, x); got shape ...`, `ink3dcrop: PATH: dtype ... is not numeric`, `ink3dcrop: PATH: name the array 'ink' (arrays: ...)` | The prediction file is not one 3D numeric array | Save the prediction as (z, y, x); in an `.npz` name it `ink` |
| `ink3dcrop: crop ... at ... um is ... mm, over the prize's 2.5 mm per side` | The crop is larger than the prize's crops | Cut a smaller crop, or `--allow-large` for development |
| `ink3dcrop: labels ... and mask ... differ in shape`, `ink3dcrop: PATH: no level ...` | Labels and mask from different levels or segments | Use the same level of both stores |
| `ink3dcrop: the sheet pitch (...) must exceed the slab thickness (... voxels)` | `--pitch` is smaller than the slab | Check the pitch, or narrow `--half` |
| `ink3dcrop: want Z,Y,X, got ...` | `--origin` is not three numbers | Write it as `Z,Y,X` |
| `ink3dcrop: the prediction holds ... infinite value(s): fix the model's output (NaN marks no prediction)` | Inf in the prediction | Fix the model; use NaN for no prediction |
| `ink3dcrop: give --pitch, or --ct for a pitch from the CT` | Neither a pitch nor a CT | Give one |
| `ink3dcrop: no sheet pitch found in the CT profile; give --pitch` | The CT profile has no peak | Give `--pitch` |
| `kit ink3dcrop needs numpy: pip install numpy tifffile`, `zarr labels need zarr: pip install zarr`, `reading a zarr prediction needs zarr` | A missing package | Install it |
| `unknown synthetic model ...` | A model name `synth` does not make (library call) | Use one-sheet, smeared, random or truth |
| `VOID` | No labeled ink or background inside the slab | Choose a crop over labeled text |

## How it works

The mesh nodes within two pitches of the crop are interpolated to a grid of about one pixel per voxel; normals come from central differences. At each pixel the prediction is read (nearest voxel) at offsets `-HALF` to `HALF` (2.0) by `STEP` (0.5) along the normal, and at the same offsets plus `k * pitch` for k in -2 to 2. Each pixel's label is the label pixel at its fractional mesh position (label size over mesh size). AUC uses `kit.auc.auc_scores` (exact, ties half). The shuffled-depth control reads every whole-voxel depth within one pitch, then, per pixel and seed, keeps a random subset the size of the slab (`SHUFFLE_SEEDS` 0 to 4) and takes its maximum. `CONTROL_MARGIN` is 0.05.

## Cost and time

About 1.5 s per 256^3 crop on a CPU with bootstrap draws (measured 2026-12-01). It never runs a model.

## Results

Null baselines on a 256^3 crop of PHerc0009B at z 7,665, y 4,306, x 4,384 (level 0, 8.64 um), 71,259 supervised pixels, pitch 8.5 voxels from the CT (2026-12-01): CT as prediction AUC 0.519, gap1 -0.037, depth_drop -0.020; inverted CT AUC 0.534, gap1 0.006, depth_drop 0.058. Model output; these are the floor a model must clear.

## For agents

- **Command:** `python -m kit.ink3dcrop score ... --out OUT.json`
- **Parse:** `verdict`, `auc0`, `gap1`, `control.depth_drop`, `control.depth_ok`, `bleed1`, `reserve.verdict`.
- **Rerun:** safe; `--out` is overwritten.
- **Success:** exit 0, `verdict` SCORED, finite numbers.
- **Not a pass:** an AUC with gap1 near 0 or `depth_ok` false; a score on a crop whose `reserve.verdict` is not OK; any number called held out.
- **Go-ahead:** Nothing.
- **Never:** train on the scored crops and report the score as a test; call a score a reading.

## Tests

`python -m unittest tests.test_ink3dcrop`: the controls, one-sheet against smeared, per-pixel against global depth shuffles, Inf and NaN handling, the crop size limit, a surface outside the crop, VOID, the CT pitch and the command line with the reserve check. Real-CT numbers are not in the tests.

## History

- 2026-12-01: first version (`460c687`).

## Related

- [ink3dreserve](ink3dreserve.md): the reserved-region check it runs.
- [simink3d](simink3d.md): the synthetic benchmark with exact voxel truth.
- [auc](auc.md): the 2D scorer and its reverse-depth control.
