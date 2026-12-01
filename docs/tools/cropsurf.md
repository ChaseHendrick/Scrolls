# cropsurf: find papyrus sheets inside one CT crop, with no mesh

`kit.cropsurf` finds the papyrus sheets inside one CT crop from its own voxels (a Hessian bright-sheet filter, ridge voxels, sheets joined by agreeing normals) and turns each near-flat piece into a height-field patch with normals; kit rectoslab lays ink flat on them.

| Field | Value |
| --- | --- |
| Id | `cropsurf` |
| Status | Experimental |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.cropsurf synth`; library `from kit import cropsurf` |
| Code | `kit/cropsurf.py` |
| Tests | `tests/test_cropsurf.py` |
| Needs | Python 3.10 or newer, numpy, scipy |
| Runs on | CPU. 96^3 synthetic crop: 1.9 s wall; a 256^3 crop: about 55 s (measured 2026-12-01, 4-core Xeon 2.1 GHz container) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public branch `claude/rectoslab-port` (2026-12-01), not yet on `main` |
| Checked | 2026-12-01 against commit `f50fac7` (tests pass) |

## What it does

The 3D Ink Detection Prize ([scrollprize.org/prizes](https://scrollprize.org/prizes#3d-ink-detection-prize), read 2026-12-01) works on CT crops of at most 2.5 mm a side, with no segment mesh. To look at or sample a 3D ink volume along the sheets, something must find the sheets inside the crop. This module does it with no training: the most negative Hessian eigenvalue marks bright sheets and its eigenvector gives the normal; ridge voxels (a maximum along their own normal) are joined where neighboring normals agree, so touching windings with different normals stay apart; each near-flat piece becomes a height field over its mean plane at 9.362 um per pixel.

It is a crop-local surface estimate, not a segment, and it says nothing about ink. `synth` makes a small synthetic crop of curved sheets (stroke ink on every other sheet) for checks; it holds no scan data.

## When to use it

- Sheet patches inside one crop, for [rectoslab](rectoslab.md) or your own slab sampling.
- A training-free baseline surface to compare a learned surface model against (plug it in through `SURFACES`).

Do not use it:

- for whole-scroll segmentation or winding numbers: use villa's surface tools;
- on crops over 2.5 mm a side: `check_crop` refuses them.

## Quick start

```bash
python -m kit.cropsurf synth
```

On 2026-12-01 it printed `{"patches": 37, "pixels": 70499, "flat_mean": 0.9906, "normal_radial_agreement": 0.9898, ...}` (shortened). It worked when `normal_radial_agreement` (mean |n . radial| against the synthetic crop's known sheet normals) is near 1.

## Checks and controls

The synthetic crop's sheet normals are known (radial about an axis outside the crop): the test asks for a mean agreement above 0.95, which a wrong normal (for example the Hessian's other eigenvector) fails. A flat sheet must give one patch at its known height (within 0.3 voxels), the ridge must not fire four voxels off the sheet, and two crossing sheets with perpendicular normals must not merge.

Cross-scroll validation: not applicable; the module makes no detection claim and is tested on synthetic crops only.

Claim label: None (a geometric tool; synthetic checks only).

## Commands and options

### `python -m kit.cropsurf synth`

```
usage: python -m kit.cropsurf synth [-h] [--edge EDGE] [--seed SEED] [--box BOX] [--thr THR]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--edge` | 96 | synthetic crop edge, voxels |
| `--seed` | 0 | stroke seed |
| `--box` | 64 | sub-box edge for joining sheets (0: the whole crop) |
| `--thr` | 0.45 | sheet probability for a ridge voxel |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `Params(...)` | dataclass | nothing | sigma 1.5, thr 0.45, agree 0.9, min_comp 300, min_flat 0.8, mv_std 1.5, hsig 1.5, wmin 0.3, canvas_um 9.362, box 64 |
| `check_crop(shape, voxel_um)` | None | ValueError | over 2.5 mm a side |
| `surface_hessian(ct, p)` | (prob, normals (3, Z, Y, X)) | nothing | prob scaled by its 99.5th percentile |
| `ridge(prob, nrm, p)` | bool volume | nothing | maxima along the normal |
| `sheets(rmask, nrm, p)` | (labels, count) | nothing | 26-neighbor joins with agreeing normals |
| `frame(n)` | (u, v, n) | nothing | orthonormal frame |
| `canonical(n)` | normal | nothing | sign fixed inside the crop |
| `height_patch(pts, nv, p, scale)` | (patch dict or None, reason) | nothing | zyx, nrm, ok, flat |
| `crop_patches(ct, voxel_um, p=None, surface='hessian')` | list of patch dicts | ValueError | the whole pipeline |
| `starts(lo, hi, edge, stride)` | list of int | nothing | crop starts, the last flush with hi |
| `synth(edge=128, seed=0, pitch=12.0, ink_gain=35.0, noise=12.0, wobble=3.0)` | (ct, truth, evalmask, radial, pitch) | nothing | synthetic crop |
| `summary(patches, radial=None)` | dict | nothing | counts, flatness, normal agreement |
| `main(argv=None)` | exit code | nothing | the CLI |

## Inputs

A CT crop as a numpy array (z, y, x), any numeric dtype, brighter meaning denser; its voxel size in micrometers.

## Outputs

`synth` prints one JSON line: patches, pixels, flat_mean, normal_radial_agreement, edge, seed, pitch, params, seconds. A patch dict holds `zyx` (h, w, 3) float32 crop voxels, `nrm` (h, w, 3) unit normals, `ok` (h, w) bool, `flat` float.

| Exit code | Meaning |
| --- | --- |
| `0` | printed |
| `2` | usage error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `ValueError: crop (300, 256, 256) at 9.0 um is 2700 um a side, over 2500 um` | the crop is larger than the prize's limit | cut smaller crops |
| no patches | sheets are dim or thin at this sigma | lower `thr`, or a learned surface through `SURFACES` |

## How it works

1. Six second derivatives of a Gaussian (`sigma` 1.5 voxels), the 3x3 Hessian per voxel, `s = max(0, -l1 - |l2|)`, normal = l1's eigenvector.
2. Ridge: `prob >= thr` and a maximum along the normal (strict on one side, so a plateau gives one voxel).
3. Sheets: 26-neighbor graph, edges where `|n_i . n_j| >= agree`, connected components of at least `min_comp` voxels, inside `box` sub-boxes.
4. Height field over the mean plane: columns whose heights spread more than `mv_std` dropped, smoothed at `hsig`, pixels with support below `wmin` dropped; normals from the height gradient.

## Cost and time

Measured 2026-12-01 in a 4-core Xeon 2.1 GHz container: 96^3 synthetic crop 1.9 s; 256^3 crop about 55 s, mostly the per-voxel eigen-decomposition.

## For agents

- **Command:** `python -m kit.cropsurf synth`; in code `cropsurf.crop_patches(ct, voxel_um)`.
- **Parse:** the JSON line; `normal_radial_agreement` near 1 on the synthetic crop.
- **Rerun:** safe; writes nothing.
- **Success:** exit 0 and patches above 0.
- **Not a pass:** many patches on a real crop do not show the sheets are right; look at them.
- **Go-ahead:** Nothing.
- **Never:** call a patch a segment or a winding.

## Tests

`python -m unittest tests.test_cropsurf -v`: the crop limit, a flat sheet's normal, ridge and patch height, crossing sheets kept apart, crop starts, normals on the synthetic crop, and the CLI. Real scans are not tested.

## History

- 2026-12-01: first public version, the surface half of the private workbench's crop-local ink module (`f50fac7`).

## Related

- [rectoslab](rectoslab.md): lays an ink volume flat on these patches.
- [simink3d](simink3d.md): synthetic 3D ink crops with exact sheet truth.
