# rectoslab: lay a 3D ink volume's recto slab flat, with no segment mesh

`python -m kit.rectoslab` lays a 3D ink volume's thin slab around each papyrus sheet flat as image tiles, using only sheet surfaces found inside each crop, so a person can look at what a 3D ink model predicts without a mesh.

| Field | Value |
| --- | --- |
| Id | `rectoslab` |
| Status | Experimental |
| Kind | kit module |
| Area | Viewers and apps |
| Run | `python -m kit.rectoslab synth`, `crop`, `window`; library `from kit import rectoslab`; Space source `spaces/rectoslab/` |
| Code | `kit/rectoslab.py`, `spaces/rectoslab/app.py`, `spaces/rectoslab/tools/deploy.py` |
| Tests | `tests/test_rectoslab.py` (the surface: `tests/test_cropsurf.py`) |
| Needs | Python 3.10 or newer, numpy, scipy, Pillow; zarr for a zarr ink volume; zarr, fsspec and aiohttp for `window` over HTTPS; gradio 6.28 for the Space |
| Runs on | CPU. `synth` (128^3 synthetic crop): 5.5 s wall; one ScrollSim 3.1 crop of 256^3: about 57 s, nearly all in the surface (measured 2026-12-01, 4-core Xeon 2.1 GHz container) |
| Network | `window` only: the OME-Zarr level named by `--ct-url`, after `kit.ink3dreserve` clears the window; `synth` and `crop` none |
| Writes | `OUT/tiles/sheetNNN.png`, `OUT/tiles/sheetNNN.valid.png`, `OUT/contact.png`, `OUT/index.json` (earlier tiles in `OUT/tiles` are removed) |
| Go-ahead | Not needed for local runs. Deploying the Space (`spaces/rectoslab/tools/deploy.py`) needs Chase's yes |
| Released | Scrolls kit, 3D ink community tools (December 2026); Space [SharpMeow/rectoslab](https://huggingface.co/spaces/SharpMeow/rectoslab) (2026-12-01) |
| Checked | 2026-12-01 against commit `f50fac7` (tests pass) |

## What it does

A 3D ink volume cannot be judged by eye: strokes show only on a flattened sheet. The usual flattening needs a segment mesh, which a crop-based 3D ink model (as in the [3D Ink Detection Prize](https://scrollprize.org/prizes#3d-ink-detection-prize), read 2026-12-01) does not have. This tool flattens without one.

In each crop of at most 2.5 mm a side, [cropsurf](cropsurf.md) finds the sheets from the CT alone and gives near-flat sheet patches with a normal per pixel. At every patch pixel the ink volume is sampled along the normal over a thin slab (offsets -2 to +2 voxels, step 0.5) and the maximum is kept. Patches that touch (shared or neighboring 2-voxel cells, normals agreeing, similar radius) are joined into sheets, and each sheet is laid flat around the scroll axis estimated from the patch normals: rows are z, columns arc length. Each sheet becomes one PNG tile, with a contact sheet and an index that maps every tile pixel back to voxels.

Nothing is joined across windows: the tiles are window-local charts, not a mesh. The recto side and the reading direction are not knowable inside a crop, so tiles are seen from outside the axis and `--mirror` gives the other view. Every tile of a model's volume is model output, not a reading.

`window` reads CT from an open-data OME-Zarr level by URL and asks [ink3dreserve](ink3dreserve.md) first whether the window touches the prize's reserved regions; it reads nothing unless the verdict is `OK` (`MARGIN` and `UNKNOWN` are refused too).

The Space source `spaces/rectoslab/` (run `python3 spaces/rectoslab/app.py`; environment `RECTOSLAB_CACHE` sets its cache folder, default the system temp folder, and `RECTOSLAB_WARM=0` skips making crop r0001 at start) shows the viewer on ScrollSim 3.1 synthetic crops only: the CT row, the simulator's truth ink and the [simink3d](simink3d.md) zcontrast baseline laid flat on the same sheets, side by side.

## When to use it

- Looking at what a 3D ink model predicts on a crop or a small window, without a mesh.
- Checking a model on [simink3d](simink3d.md) crops by eye, next to the truth ink laid flat the same way.

Do not use it:

- to score ink against truth: use [simink3d](simink3d.md) `score` on synthetic crops;
- on a scroll whose axis is far from z without checking `axis.normal_z_share` (above 0.3 the cylinder layout is wrong; the plane layout per sheet still works);
- to decide whether a tile shows letters: a tile is model output for a person to judge, never a reading.

## Quick start

```bash
python -m kit.rectoslab synth --out OUT
```

- `OUT`: a scratch folder.

On 2026-12-01 it printed `{"patches": 48, "sheets": 13, "axis": {"center_yx": [-166.1, 63.4], "normal_z_share": 0.063, ...}}` (values shortened). It worked when `OUT/contact.png` shows strokes on some sheets and the others stay dark (the synthetic crop inks every other sheet).

Your own crop and model output on the same grid:

```bash
python -m kit.rectoslab crop --ct CT.npy --ink INK.npy --voxel-um UM --out OUT --stretch
```

- `CT.npy`: a CT crop (uint8 or any numeric type); `INK.npy`: the model's volume, same shape; `UM`: voxel size in micrometers.

## Checks and controls

The synthetic crop is the control: its ink lies on alternate sheets, so a correct slab and stitch shows strokes on inked sheets and nothing on the others, and sheet radii step by the pitch (12 voxels). The tests check those, the axis center against the known one, that touching patches join while sheets one pitch apart stay apart, that arc length and mirroring survive the unwrap, that infinite ink values are refused, and that `window` reads no byte when the reserved-region verdict is not `OK` (REFUSED, MARGIN or UNKNOWN), including the real check on a URL with no open-data id and on the top third of a listed volume.

Cross-scroll validation: not applicable. This is a viewer and makes no detection claim; a claim made from its tiles needs its own frozen test.

Claim label: Model output (every tile of a model's volume).

## Commands and options

### `python -m kit.rectoslab`

```
usage: python -m kit.rectoslab [-h] {synth,crop,window} ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `cmd` | none | `synth`, `crop` or `window`, with the options below |

### Options of every subcommand

| Option | Default | Meaning |
| --- | --- | --- |
| `--out` | required | output folder |
| `--half` | 2.0 | slab half thickness, voxels |
| `--face` | 0.0 | slab center offset along the normal, voxels |
| `--mirror` | off | flip tile columns |
| `--box` | 64 | cropsurf sheet sub-box edge |
| `--thr` | 0.45 | cropsurf sheet probability threshold |
| `--surface` | `hessian` | a name in `kit.cropsurf.SURFACES` |

### `synth`

| Option | Default | Meaning |
| --- | --- | --- |
| `--edge` | 128 | synthetic crop edge, voxels |
| `--seed` | 0 | synthetic crop seed |

### `crop`

| Option | Default | Meaning |
| --- | --- | --- |
| `--ct` | required | CT crop (`.npy`, `.npz` or zarr) |
| `--ink` | required | ink volume on the same grid (`.npy`, `.npz` with key `ink`, or zarr) |
| `--voxel-um` | required | voxel size, micrometers |
| `--origin` | 0,0,0 | Z,Y,X of the crop's voxel 0, recorded in the index |
| `--stretch` | off | per-tile 1 to 99.5 percentile stretch instead of the fixed 0..1 scale |

### `window`

| Option | Default | Meaning |
| --- | --- | --- |
| `--ct-url` | required | one OME-Zarr level, such as `.../volume.zarr/2` |
| `--ink` | required | ink volume on that level's grid |
| `--ink-origin` | 0,0,0 | Z,Y,X of the ink volume's voxel 0 in the level |
| `--voxel-um` | required | voxel size of the level, micrometers |
| `--z`, `--y`, `--x` | required | the window, `A-B` half-open in the level's voxels |
| `--edge`, `--stride` | 256, 192 | crop edge and step |
| `--stretch` | off | as for `crop` |

### `python3 spaces/rectoslab/tools/deploy.py` (the Space, only after Chase's yes)

```
usage: deploy.py [-h] [--private] [--yes] [--stage-only DIR] space
```

| Option | Default | Meaning |
| --- | --- | --- |
| `space` | required | OWNER/NAME of the Space |
| `--private` | off | create the Space private |
| `--yes` | off | upload without asking (only when the owner already said yes) |
| `--stage-only` | none | write the staged folder to DIR and upload nothing |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `say(*a)` | None | nothing | log to stderr |
| `crop_patches(ct, voxel_um, p=None, surface='hessian')` | list of patch dicts | ValueError (crop over 2.5 mm) | `cropsurf.crop_patches` |
| `slab_values(src, zyx, nrm, face=0.0, half=HALF, step=STEP)` | float32 array | ValueError (infinite ink) | max over the slab; NaN where no sample |
| `patch_samples(patches, origin, src, face=0.0, half=HALF, step=STEP)` | list of dicts pts, nrm, val, n | as slab_values | global points |
| `axis_center(samples)` | ((y, x) or None, z share) | nothing | least squares over the normal lines |
| `join(samples, pitch=None)` | list of index groups | nothing | union-find, largest first |
| `unwrap(samples, group, center, px_vox, mirror=False)` | (image, record) | nothing | cylinder or plane layout |
| `fill_small(img, iters=2)` | image | nothing | fills pinholes only |
| `to_png(img, path, stretch=None)` | None | OSError | fixed 0..1 scale unless stretch |
| `contact_sheet(imgs, path, gap=8, max_side=4096)` | size or None | OSError | tiles side by side |
| `render_window(samples, out, voxel_um, canvas_um=9.362, mirror=False, min_points=400, stretch=None, pitch=None, crop_edge=256, meta=None, note=NOTE)` | index dict | OSError | writes tiles, contact sheet and index |
| `ArraySource(arr, origin=(0, 0, 0))` | source with `.values(zyx)` | nothing | nearest voxel; integer types scaled by their dtype's max; NaN outside |
| `unit_range(a, lo_pct=1.0, hi_pct=99.5)` | float32 array | nothing | maps a logit or contrast volume to 0..1 |
| `slab_views(ct, voxel_um, inks, out, ...)` | {name: index} | as render_window | one surface, several ink volumes (the Space uses it) |
| `open_level(url)` | zarr array | RuntimeError | one OME-Zarr level |
| `cleared(url, box, check=None)` | verdict dict | `Refused` unless OK | `kit.ink3dreserve.check` |
| `window_samples(read_box, src, box, voxel_um, edge=256, stride=192, p=None, surface='hessian', face=0.0, half=HALF, log=None)` | (samples, crop records) | as read_box | every crop of a box |
| `run_window(url, ink, box, voxel_um, out, ink_origin=(0, 0, 0), edge=256, stride=192, ..., check=None, opener=None, log=None)` | index dict | `Refused`, ValueError | the `window` command as a call |
| `cmd_synth(a)`, `cmd_crop(a)`, `cmd_window(a)`, `main(argv=None)` | exit code | as above | the CLI |

## Inputs

- CT: a crop as `.npy`, `.npz` or zarr (`crop`), or an OME-Zarr level URL (`window`, read only after the reserved-region check). At most 2.5 mm a side per crop.
- Ink: values 0..1, NaN where there is no prediction; integer types are scaled by their dtype's maximum (so a 0/1 uint8 truth must be cast to float first); other ranges with `--stretch` or `unit_range`. Same grid as the CT (`--ink-origin` for `window`). Infinite values are refused.

## Outputs

`index.json`: schema `rectoslab/1`, note (model output, not a reading; or the synthetic note for `synth`), voxel_um, canvas_um (9.362 um per pixel), px_vox, axis (center_yx, normal_z_share), patches, sheets, tiles, contact, and for `window` the box, the reserve verdict and per-crop records. Each tile:

| Field | Type | Meaning |
| --- | --- | --- |
| `tile` | str | PNG path (ink 0..1 to 0..255) |
| `group` | list of int | the samples (patches) joined into this sheet |
| `layout` | str | `cylinder` or `plane` |
| `center_yx`, `radius_vox`, `angle_rad`, `angle_ref` | floats | cylinder: axis center, median radius, angle range (column 0 is the smallest angle) |
| `z` | [float, float] | z range in voxels (row 0 is the smallest z) |
| `patches`, `points`, `shape`, `filled`, `mean`, `finite` | | size and coverage |
| `mirror`, `px_vox`, `s_min_vox` | | to map a pixel back: z = z0 + row px_vox; arc = s_min + col px_vox |

| Exit code | Meaning |
| --- | --- |
| `0` | tiles written |
| `1` | an error: a refused CT read, infinite ink, a missing file |
| `2` | usage error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `rectoslab: ValueError: the ink volume holds infinite values (NaN marks no prediction)` | the model wrote Inf | fix the model's output; NaN marks no prediction |
| `rectoslab: Refused: REFUSED: ...` (or MARGIN, UNKNOWN) | the window touches the prize's reserved regions, or the URL names no open-data volume | pick a cleared window of a named open-data volume |
| all tiles nearly black | a 0/1 integer ink volume was scaled by 255 | cast it to float32 first |
| `rectoslab: ValueError: window side 200 is smaller than the crop edge 256` | the window is smaller than one crop | a smaller `--edge` or a larger window |
| `rectoslab: RuntimeError: reading a CT URL needs zarr (and fsspec with aiohttp for HTTPS)` | a package is missing | `pip install zarr fsspec aiohttp` |
| `rectoslab: RuntimeError: URL is a group, not one level: add the level, for example /0 or /2` | `--ct-url` names the OME-Zarr root | add the level folder |
| `rectoslab: ValueError: crop (300, 256, 256) at 9.0 um is 2700 um a side, over 2500 um` | the crop is over the prize's 2.5 mm | a smaller crop or `--edge` |
| Space: `unknown crop 'x': one of small, r0001, r0002, r0003` | `render_sheet` got a crop id it does not have | call `list_crops` |
| Space: `no sheet large enough in this crop` | no sheet reached 400 surface points | another crop |
| deploy: `app.py is missing (connect.html, CONNECT.md and onescroll.html: python -m kit spaceconnect render spaces/rectoslab)` | a page file was not rendered | run that render |
| deploy: `nothing sent` | the y/N question was not answered y | nothing to do; nothing left the machine |
| many small tiles | patches did not touch (gaps in the surface) | a larger `--box` |
| `normal_z_share` above 0.3 | the scroll axis is not along z | read the plane-layout tiles; do not trust arc lengths |

## How it works

1. `crop_patches`: [cropsurf](cropsurf.md)'s surface, ridge, sheets per `box` sub-box, height-field patches at the canvas pitch.
2. `slab_values`: max of the ink over `face + t`, `t` from -`HALF` to `HALF` (2.0) by `STEP` (0.5) voxels.
3. `join`: cells of `JOIN_CELL` (2) voxels with their 26 neighbors; at least `JOIN_MIN` (8) shared, normals `JOIN_AGREE` (0.9), median radius within a third of a pitch or `JOIN_DR` (3) voxels.
4. `axis_center` then `unwrap`: angle about the center times the sheet's median radius; plane layout when the normals do not meet or the center lies over `FLAT_CENTER` (50) crop edges away.
5. `fill_small` (2 passes), PNG, contact sheet, index.

## Cost and time

Measured 2026-12-01 in a 4-core Xeon 2.1 GHz container: `synth` (128^3) 5.5 s wall; one ScrollSim 3.1 crop (256^3) about 57 s, nearly all the CPU Hessian surface; making that crop with `kit.simink3d make` about 76 s. A window of many crops scales with the crop count. Not measured on real scans.

## For agents

- **Command:** `python -m kit.rectoslab crop --ct CT.npy --ink INK.npy --voxel-um UM --out OUT`; read `OUT/index.json`.
- **Parse:** `tiles[].tile`, `tiles[].z`, `tiles[].angle_rad`, `axis.normal_z_share`.
- **Rerun:** safe; overwrites OUT's files and removes earlier tiles.
- **Success:** exit 0, `sheets` above 0, every tile `finite` true.
- **Not a pass:** a tile that looks like letters is model output for a person to judge, never a reading.
- **Go-ahead:** deploying the Space or posting tiles needs Chase's yes.
- **Never:** read a reserved region (`window` refuses it); publish tiles of a prize scroll.

## Tests

`python -m unittest tests.test_rectoslab tests.test_cropsurf -v`: axis center, joining and separation, arc length and mirror, plane layout, slab max and NaN, infinite values refused, the reserved-region gate (no read unless OK), the `crop` CLI and its rerun, and the synthetic crop end to end. Real scans and HTTPS reads are not tested.

## History

- 2026-12-01: first public version, ported from the private workbench with the surface split out as [cropsurf](cropsurf.md), a local ink reader, and the reserved-region check before any URL read (`f50fac7`).

## Related

- [cropsurf](cropsurf.md): the crop-local surface.
- [simink3d](simink3d.md): the ScrollSim 3D ink benchmark the Space's crops come from, and its zcontrast baseline.
- [ink3dreserve](ink3dreserve.md): the reserved-region check `window` runs first.
