# scrollproj: projection-domain CT for ScrollSim

Turns a simulated scroll slice into CT the way a synchrotron makes it: projections, propagation, photon noise, detector blur, flat-field rings, the scan's own phase retrieval and filtered back-projection.

| Field | Value |
| --- | --- |
| Id | `scrollproj` |
| Status | Experimental |
| Kind | kit module,script |
| Area | Training |
| Run | `from kit import scrollproj`; `python -m kit.scrollproj params`, `phantom`, `slice` |
| Code | `kit/scrollproj.py` |
| Tests | `tests/test_scrollproj.py` |
| Needs | Python 3.10 or newer, numpy; scipy for `slice` (kit.scrollsim2) |
| Runs on | CPU. One 768 px object, 552 px region, 1,707 angles: about 60 to 75 s on one core (container, 5 Dec 2026); a 128 px phantom 3 s. The `pilot` scroll's set-up peaks at 5.4 GB once, then 1.2 GB resident |
| Network | None |
| Writes | `phantom --out` and `slice --out`: one .npy |
| Go-ahead | Not needed (CPU, local) |
| Released | Public `main`, ScrollSim physics models (9 Dec 2026) |
| Checked | 2026-12-09 against commit `7732343` |

## What it does

kit.scrollsim2 makes CT texture in image space. Real synchrotron texture is made in the projections and then shaped by the phase retrieval and the ramp filter. This module models that chain slice by slice for a parallel beam, at the scan's native pixel (2.215 um for PHerc0343P), and pools the result to the OME level the comparison uses.

It is one of ScrollSim's optional physics models. Nothing in kit.scrollsim2 calls it, so default ScrollSim renders are unchanged. Its output is simulated CT, never a scan. It has not yet made ScrollSim slices that our realism critics mistake for real CT.

## When to use it

- To render ScrollSim slices through a scan's own reconstruction recipe (voxel size, energy, propagation distance, Paganin and unsharp settings), for realism work or scan-design studies that need photon noise, phase fringes or rings with the right spectrum.
- As the CT carrier for other ScrollSim physics models, such as [carbon](carbon.md).

Do not use it:
- For 3D blocks with exact labels at scale: use `kit.scrollsim2 make` (image-space CT, fast).
- As evidence that simulated CT looks real: it does not yet.

## Quick start

```bash
python -m kit.scrollproj phantom --preset absorption --n 128 --set photons=1e9
```

Printed (5 Dec 2026): `{"centre_mean": 150.069, "centre_sd": 0.873, "expect": 150.0, ...}`. It worked when the centre mean is within about 1.5 gray of `expect` (the gray of density 1).

## Checks and controls

The tests are the controls: a disk reconstructs at its density with pure absorption and with matched Paganin; raw propagation shows edge fringes that the retrieval removes; noise halves at four times the photons; static flat-field errors put their variance on rings about the rotation axis (a fail would show no ring share above white noise); a uniform delta/beta map equals the single-material path, and a different one changes the fringes.

Cross-scroll validation: claim-dependent; no claim is made. The default photon count and detector blur were set from noise spectra of one public fragment scan (PHerc0343P, volume 20260304131111), never from a realism critic.

Claim label: Model output (the renders); Interpretation (the readings in the log).

## Commands and options

### `python -m kit.scrollproj params`

| Option | Default | Meaning |
| --- | --- | --- |
| `--preset` | `pherc0343p` | `pherc0343p`, `pherc0343p-raw` (no retrieval), `absorption` |
| `--frame FILE` | none | a JSON scan record (catalogue and reconstruction fields) to take the scan from |
| `--set KEY=VALUE` | none | override a parameter (repeatable) |

### `python -m kit.scrollproj phantom`

Reconstructs a disk and prints its centre mean and sd.

| Option | Default | Meaning |
| --- | --- | --- |
| `--preset` | `pherc0343p` | scan preset |
| `--set KEY=VALUE` | none | override a parameter |
| `--n` | 128 | phantom size, px |
| `--out` | none | write the reconstruction (.npy) |

### `python -m kit.scrollproj slice`

| Option | Default | Meaning |
| --- | --- | --- |
| `--preset`, `--set` | `pherc0343p` | as above |
| `--sim-preset` | `smoke` | kit.scrollsim2 preset of the scroll |
| `--z` | required | slice, scroll voxels |
| `--y0` | required | first row of the object grid, scroll voxels |
| `--x0` | required | first column, scroll voxels |
| `--n` | 256 | native pixels of the object slice |
| `--roi` | 128 | native pixels reconstructed (central) |
| `--axis CX CY` | 0 0 | rotation axis offset from the slice centre, native px |
| `--seed` | 0 | noise seed |
| `--out` | required | output .npy (gray, float32, native) |


## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `ProjError()` | | | the module's error |
| `params(over=None, preset=None)` | dict | ProjError | DEFAULTS, then PRESETS[preset], then OVER; unknown keys and impossible values raise ProjError. |
| `from_frame(rec, over=None)` | dict | ProjError | Parameters from a scan's record: a JSON dict of the scan's catalogue and reconstruction fields (voxel_um, |
| `fresnel_number(p)` | float | | lambda z / px^2: the propagation's strength in pixel units (0 for no propagation). |
| `mu_px(p)` | float | | Attenuation of density 1 per native pixel. |
| `paganin_length(p)` | float | | The Paganin filter's length scale, px: sqrt(pi F delta/beta) (0 without retrieval). |
| `n_angles(p, n)` | int | | Projections over 180 degrees for an N x N object: `angles`, or pi/2 times its diagonal (Nyquist). |
| `project(mu, theta, cx=0.0, cy=0.0, start=None, width=None)` | array (angles, width) | | Line integrals of the N x N image MU (per pixel) at angles THETA (radians), pixel-driven with linear |
| `detector_rows(P, p, flat_abs, starts, rng, abs0, Q=None)` | array (B, W) | | Steps 2 to 6 for a batch of projections P (B, W): the retrieved, pooled detector rows (B, W). Q: the |
| `simulate(mu, p, cx=0.0, cy=0.0, roi=None, seed=0, progress=None, db=None)` | float32 (roi, roi) | ProjError | Reconstruct the N x N slice MU (attenuation per pixel; zero outside the object) through the whole chain. |
| `to_gray(rec, p)` | array | | Reconstruction (attenuation per pixel) to gray: air + (bright - air) * rec / mu_px (float). |
| `quantize(g)` | uint8 array | | rint and clip to 0..255 |
| `pool(img, f)` | array | | Mean of F x F blocks (an OME pyramid level step of F), cropping any remainder. |
| `scroll_slice(scroll, z, y0, x0, n, factor=4, pool_z=4, chunk=1 << 16)` | array (n, n) | | Density (kit.scrollsim2 units, a ply about 1) of an N x N native grid with FACTOR native pixels per scroll |
| `taper(n, edge)` | array (n, n) | | A separable cosine window of N with EDGE pixels ramping from 0 to 1 at each side. |
| `render(dens, p, roi, cx=0.0, cy=0.0, seed=0, edge=64, progress=None, db=None)` | array | ProjError | A density slice (N x N native, scrollsim2 units) through the chain: gray (float) on the central ROI. DB: an |
| `report(p)` | dict | | The derived numbers a run should record. |
| `main(argv=None)` | int | | the CLI |

## Inputs

A density slice (N x N float, kit.scrollsim2 units, a ply about 1, zero outside the object) or a kit.scrollsim2 scroll; optionally a delta/beta map of the same shape; a scan record (JSON) or a preset.

## Outputs

Reconstructions in attenuation per native pixel (`simulate`) or gray (`render`, float; `quantize` for uint8). `params` prints `{"params": ..., "derived": {"fresnel_number", "paganin_length_px", "mu_px", "noise_rel_per_projection", "flat_rel"}}`.

| Exit code | Meaning |
| --- | --- |
| `0` | done |
| `2` | a parameter or preset was refused (message on stderr) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `pool_z must not exceed nz` | more pooled rows than simulated detector rows | raise `nz` or lower `pool_z` |
| `n_angles must be a whole number, not 100.5` | a count (`n_angles`, `nz`, `pool_z` and the like) was given a fraction, which was cut down without a word before | pass a whole number |
| `bright must differ from air` | the gray map would divide by zero | set two different grays |
| `the record has N different phase entries; pick one by hand` | the scan record holds two retrieval recipes | read the record and pass the one you want with `--set` |
| `mu must be square` | `simulate` takes an N x N slice | pad or crop the slice |
| `unknown preset 'X'; one of [...]` | a typo | use one of the listed presets |
| `scrollproj: MESSAGE` on stderr, exit code 2 | the command line hit one of the errors in this table | fix the input the message names |
| `unknown parameter` | a typo or a key of another module | check DEFAULTS |
| `must be above 0` | a size or count of 0 | use a positive value |
| `must be 0 or more` | a negative length or rate | use 0 to turn the effect off |
| `--set wants KEY=VALUE, not` | a malformed `--set` | write KEY=VALUE |
| Killed (out of memory) | several `pilot` scrolls set up at once (5.4 GB peak each) | start workers about 45 s apart |

## How it works

Per angle (`detector_rows`): line integrals P of mu; exit wave amplitude exp(-P/2), phase -(db_object/2) P (or the projected delta/beta map); Fresnel propagation exp(-i pi F f^2), F = lambda z / px^2 (0.91 for PHerc0343P); counts I0 |psi|^2 with Gaussian-approximated Poisson noise on `nz` = 64 rows; scintillator blur (`det_sigma`); division by a flat field averaged over `n_flats` frames, static in absolute detector coordinates; Paganin 1 / (1 + pi F (delta/beta) f^2) and nabu's unsharp (1 + c) I - c G(I), both before -ln (nabu's convention, read from its source; literature log section 1); the mean of the `pool_z` central rows taken from the spectrum. Then the spatial Ram-Lak filter and linear-interpolation back-projection onto the region of interest, with the rotation axis at (cx, cy) from it. Defaults: 2.215 um, 111 keV, 400 mm, db_object 1300 (electron density of carbonized papyrus at 111 keV; Interpretation), mu 0.0097 per mm at density 1 (assumption), photons 2e4, n_flats 20, det_sigma 1.0. The fitted values for PHerc0343P dev windows are in the evidence folder (`fit-void.json`: det_sigma 2.0, 1,329 effective photons).

## Cost and time

CPU only, 0 USD. Measured 5 Dec 2026 in the cloud container (4 cores): 60 to 75 s per 552 px window with 1,707 angles; 150 windows in about 40 to 60 minutes on 3 to 4 workers.

## For agents

- **Command:** `python -m kit.scrollproj params --preset pherc0343p` (JSON).
- **Parse:** `derived.paganin_length_px`, `derived.fresnel_number`; `phantom` prints `centre_mean` against `expect`.
- **Rerun:** safe; `render` and `fitrender` skip files that exist, and write each file atomically.
- **Success:** exit 0 and finite outputs; a phantom centre within 1.5 gray of `expect` with many photons.
- **Not a pass:** any realism number without the real-against-real control beside it; a feature-critic drop without a second-critic drop (Goodhart).
- **Go-ahead:** Nothing (CPU, local).
- **Never:** fit its parameters to a realism critic or its AUC; read held-apart or reserved bands; call its output a scan.

## Tests

`python -m unittest tests.test_scrollproj` (17 tests, about 15 s): parameters, frame records, derived numbers, the physics controls above, determinism, the delta/beta map, helpers and the scroll sampler on the smoke scroll. Not covered: realism.

## History

- 2026-12-05: first version (ported in `7732343`); unsharp moved before the log after the literature check read nabu's source.
- 2026-12-09: released on public `main` (`7732343`).

## Related

- [Literature check](../logs/2026-12-05-scrollsim-physics-literature.md): prior work (syris, TomoTwin, nabu) and parameters.
- [scrollsim2](scrollsim2.md): the image-space CT it is compared with; [carbon](carbon.md): carbonization; [simcritic](simcritic.md): a realism critic.
