# vc3d-landmarks: check a cross-scan transform against its landmarks and the CT

`kit.vc3d_landmarks` checks an affine matrix that carries points between two scans of one scroll against the landmark pairs it was fitted to, against the chain it was derived from and, optionally, against the CT itself.

| Field | Value |
| --- | --- |
| Id | `vc3d-landmarks` |
| Status | Current |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `from kit import vc3d_landmarks` |
| Code | `kit/vc3d_landmarks.py` |
| Tests | `tests/test_vc3d_landmarks.py`, `tests/test_snap_support.py` (`as_matrix`, `invert`) |
| Needs | Python 3.10 or newer, standard library only. `image_check` also needs numpy and the two scans as `kit.vc3d_region.Volume` objects |
| Runs on | Any CPU. The quick start takes well under a second. `image_check` was not timed on real scans for this page |
| Network | None, except that `image_check` reads chunks of a `Volume` opened from an address |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main` since October 2026, with [finesnap](finesnap.md), which reads and inverts its `--matrix` through it; this page since 25 December 2026 |
| Checked | 2026-12-25 against commit `ebd8502` |

## What it does

A scroll is often scanned more than once. The open-data catalog maps the scans of one sample to each other with 3 x 4 affine matrices (voxel x, y, z of the source to voxel x, y, z of the target), each fitted to landmark pairs: points marked in both scans. A wrong matrix puts a surface beside its sheet in the other scan, and nothing reports it.

`check_transform` measures one matrix, in micrometers of the target scan: how far it misses its own landmarks, and whether it is their least-squares fit; the leave-one-out error (each landmark predicted from the others, since any fit matches the points it was made from, and four points fit an affine exactly); the same for a similarity (rotation, one scale, translation); how flat the landmark set is; and its scale against the ratio of the voxel sizes, its anisotropy and its handedness. A negative determinant means the two frames are mirror images, so a surface's normal flips between them. Fixed rules turn the numbers into `consistent`, `weak`, `inconsistent` or `unchecked`.

`error_at` and `error_along` estimate how firmly the landmarks pin the mapping down at given points, by the jackknife spread of the mapped position. `check_catalog` runs the checks over a catalog, and compares each derived matrix with the composition of the matrices its path names. `image_check` looks at the CT: it carries a cube of the finer scan through the matrix onto the coarser one and finds, by normalized cross-correlation, where the CT puts it.

**The catalog and its landmarks.** Since its revision of 16 November 2026 the catalog holds no landmarks ([log](../logs/2026-11-18-open-data-r2-transforms.md)): they are in each registration's `transform.json`, as `fixed_landmarks` and `moving_landmarks`. `check_catalog` on such a catalog can check the derived matrices, but every fitted transform comes out `unchecked`. To check one, load its `transform.json` ([voltransform](voltransform.md) has `transform_url` and `fetch_json`) and pass the matrix and the landmark lists to `check_transform` yourself. Many of these registrations also bend (a thin-plate spline); this module checks the affine part only, so a bent one can miss its landmarks here without being wrong.

It does not repair a matrix, and it does not say which scan is right. It measures geometry and reads no ink.

## When to use it

- Before using a segment in another scan's frame through an affine.
- To find out whether a pair of frames is mirrored, before deciding a render's layer order.
- To see how large the error may be where a surface lies, away from the landmarks.
- To invert, compose or fit 3 x 4 matrices without numpy.

Do not use it:

- To move points through the catalog's bent transforms: use [voltransform](voltransform.md).
- To audit the catalog's canvases and render depths: use [meshaudit](meshaudit.md).
- To tell which frame an unlabeled mesh is in: use `frame_score` of [vc3d-prep](vc3d-prep.md).

## Quick start

Run it from the root of this repository. It uses made-up data only and leaves nothing behind.

```bash
python3 - <<'EOF'
from kit import vc3d_landmarks as L

# a made-up pair of scans: 2.4 um voxels to 9.362 um voxels, the same axes, moved by (100, -50, 20) voxels
s = 2.4 / 9.362
true = [[s, 0, 0, 100], [0, s, 0, -50], [0, 0, s, 20]]
src = [(0, 0, 0), (4000, 0, 500), (0, 4000, 900), (0, 300, 4000), (4000, 4000, 4000), (2000, 1000, 3000)]
dst = [L.apply(true, p) for p in src]
moved = [r[:3] + [r[3] + (12 if i == 0 else 0)] for i, r in enumerate(true)]       # 12 voxels off in x

for name, m in (("true", true), ("moved", moved)):
    rep = L.check_transform({"transformation_matrix": m, "from_landmarks": src, "to_landmarks": dst},
                            from_um=2.4, to_um=9.362)
    print(name, rep["verdict"], rep["stored"]["max_um"], rep["affine_refit"]["max_um"], rep["reason"])
print([round(v, 3) for v in L.apply(L.invert(true), (100, -50, 20))])
EOF
```

It printed (2026-12-25):

```
true consistent 0.0 0.0 None
moved inconsistent 112.34 0.0 the matrix misses its own landmarks by up to 112.3 um while an affine refit fits them within 0.0 um: it was not made from these landmarks (or they changed); affine_refit.matrix is the fit
[0.0, 0.0, 0.0]
```

The two numbers are the largest miss of the stored matrix and of a refit, in um. It worked when the true matrix is `consistent` and the one moved by 12 voxels (112 um) is `inconsistent`.

## Checks and controls

- **A shifted matrix must fail**, as in the quick start; so must one misplaced landmark (`tests/test_vc3d_landmarks.py`).
- **A tampered derived entry must fail.** The tests move one entry of a made-up table by half a voxel, and `derived_table` reports that entry only.
- **The image check's control.** Each cube is also matched against another point's neighborhood. If more than a tenth of those swapped pairs match, `control.passed` is False and the report warns that a match shows nothing. With no pair judged, `control.passed` is None and the matches have no control.
- **The tolerance.** `TOLERANCE_UM` (75 um) is half the about 0.15 mm thickness of a carbonized sheet: an interpretation of what matters, not a measured bar. Every number is in the report.
- **What it cannot see.** The jackknife spread does not see bends between landmarks. Leave-one-out errors and the image check do, at the landmarks and points they are given.

Validation scope: made-up transforms, a made-up catalog and made-up volumes. Neither the live catalog nor real CT was checked for this page.

Claim label: Model output, for the verdicts, residuals and offsets; Interpretation, for the tolerance and for what a verdict implies.

## Python API

Matrices are 3 rows of 4 numbers (rows x, y, z; the last column the translation), points `(x, y, z)` in level-0 voxels.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `LandmarkError()` | A `ValueError` subclass | | Raised for the inputs the module refuses |
| `as_matrix(m)` | The first 3 rows of `m` as lists of floats | `LandmarkError` unless 3 rows of 4 numbers; `ValueError` or `TypeError` for an entry that is not a number | A fourth row is ignored, so a 4 x 4 matrix works |
| `apply(m, p)` | `(x, y, z)` | Nothing | Maps one point |
| `det3(a)` | float | Nothing | Determinant of a 3 x 3 matrix |
| `inv3(a)` | 3 x 3 list, or `None` when singular or not finite | Nothing | |
| `invert(m)` | The inverse affine, 3 x 4 | `LandmarkError` (`the matrix is singular`) | |
| `compose(second, first)` | 3 x 4 | Nothing | The affine that applies `first`, then `second` |
| `eig_sym(s, sweeps=60)` | `(eigenvalues, eigenvectors as columns)`, largest first | Nothing | Jacobi rotations on a small symmetric matrix |
| `fit_affine(src, dst)` | 3 x 4, or `None` | Nothing | Least-squares affine taking `src` to `dst`; `None` with fewer than four points, unequal lists, or points in one plane |
| `fit_similarity(src, dst, mirror=False)` | 3 x 4, or `None` | Nothing | Least-squares rotation, one scale and translation (Horn's unit quaternions); with `mirror`, x of `src` is flipped first, so the result has a negative determinant. `None` with fewer than three points or all at one place |
| `decompose(m)` | dict: `scales` (singular values, largest first), `det`, `mirror`, `mean_scale`, `anisotropy` (largest over smallest scale, minus 1), `rotation_deg` | Nothing | The rotation angle is taken after undoing a mirror in x |
| `residuals(m, src, dst)` | list of float | Nothing | Distance from each mapped landmark to its partner, in target voxels |
| `leave_one_out(fit, src, dst)` | list of float or `None` | Nothing | Each landmark's distance from where `fit` of the others puts it, in target voxels |
| `jackknife(fit, src, dst, points)` | list of float or `None` | Nothing | Jackknife standard error of each point's mapped position, in target voxels; all `None` when a fit without one landmark is not possible |
| `spread(points)` | list of 3 floats | Nothing | Standard deviations along the principal axes, largest first |
| `max_difference(m1, m2, box)` | float | Nothing | Largest distance between where two affines put the corners of a box `[[x0, y0, z0], [x1, y1, z1]]` (so anywhere inside it) |
| `check_transform(t, from_um=None, to_um=None, tolerance_um=TOLERANCE_UM, at=None, max_listed=50)` | The per-transform report under Outputs | `LandmarkError` (bad matrix, bad points, unequal landmark lists) | `t` is a stored transform as the catalog has it (`transformation_matrix` or `matrix`, `from_landmarks`, `to_landmarks`). Distances are in µm when `to_um` is given, otherwise in target voxels (`units` says which) |
| `error_at(m, src, dst, points, from_um=None, to_um=None, mirror=False, max_listed=50)` | dict: `points`, `rows` (point, mapped, `jackknife_affine_um`, `jackknife_similarity_um`, `nearest_landmark_um`, `inside_landmark_box`), maxima, medians, `inside_landmark_box_share` | `LandmarkError` for bad points | The affine jackknife needs at least 5 landmarks, the similarity one at least 4 |
| `volume_info(sample_entry, vid)` | `(pixel_size_um, shape)`, each `None` when missing | Nothing | `shape` is z, y, x |
| `stored_transforms(cat, sample=None)` | `[(sample, from volume, transform)]` | `LandmarkError` for an unknown sample | Every registration fitted from a volume, read from the sample's `volume_transforms` table through `kit.voltransform.volume_affines` |
| `parse_path(path)` | `[(from, to, inverted)]` | `LandmarkError` for a hop that is not `FROM-TO` | Paths such as `A-B` or `A-B⁻¹.B-C`; an inverted hop uses the inverse of the transform stored the other way |
| `derived_table(cat, sample)` | `[{from, to, path, max_difference_um, ok, problem?}]` | `LandmarkError` for an unknown sample | A row whose path is malformed, does not lead from its source to its target, or names a hop nobody stores gets `ok` false and the reason in `problem` |
| `path_between(cat, sample, from_volume, to_volume)` | str or `None` | `LandmarkError` for an unknown sample | The table's derivation path for the pair |
| `error_along(cat, sample, from_volume, to_volume, points)` | dict: `path`, `hops`, `points`, `rows` (first 50), `jackknife_affine_max_um`, `jackknife_similarity_max_um`, `outside_target_volume` when any | `LandmarkError` | Carries each point through the path hop by hop; hop spreads add in quadrature. Falls back to a stored transform when the table has no entry |
| `check_catalog(cat, sample=None, from_volume=None, to_volume=None, tolerance_um=TOLERANCE_UM)` | dict: `tolerance_um`, `transforms` (reports with `sample`, `from`, `to`, `same_landmarks_as`), `counts`, `mirrored`, `derived` | `LandmarkError` when no stored transform matches | Checks each picked sample's derived table too |
| `summary_row(rep)` | dict of one transform's key numbers | `KeyError` on a report without `landmarks`, `verdict` or `matrix` | One line's worth of a report, for listings |
| `image_check(matrix, from_vol, to_vol, points, from_um, to_um, to_points=None, tolerance_um=TOLERANCE_UM, work_um=None, patch=None, search=None, margin=None, exclude=None, control=True, progress=None)` | The image-check report under Outputs | `ImportError` without numpy; `LandmarkError` for bad points | `from_vol`, `to_vol` are `kit.vc3d_region.Volume` objects; a point whose region cannot be read gets verdict `unread`. Defaults in `IMAGE_DEFAULTS` |

Constants: `TOLERANCE_UM` 75.0, `FLAT` 0.1, `SCALE_NOTE` 0.01, `DERIVED_UM` 1.0, `INVERSE`, `VERDICTS`, `IMAGE_DEFAULTS` (`work_um` 4.0, `patch` 64, `search` 32, `margin` 0.1, `exclude` 6.0, `min_filled` 0.5).

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| `t` | dict: `transformation_matrix` (or `matrix`), `from_landmarks`, `to_landmarks` | The landmark lists pair up by position, in level-0 voxels of each scan |
| `from_um`, `to_um` | float | Voxel sizes. Without `to_um`, distances are in target voxels and `units` says so |
| `cat` | The open-data `metadata.json`, parsed | Read: `samples.SAMPLE.volumes.VOLUME.properties` (`pixel_size_um`, `shape`) and `samples.SAMPLE.sample.properties.volume_transforms` |
| `from_vol`, `to_vol` | `kit.vc3d_region.Volume` | `image_check` only |

## Outputs

It prints nothing and writes no file. `check_transform` returns:

| Field | Type | Meaning |
| --- | --- | --- |
| `landmarks`, `from_um`, `to_um`, `units` | int, float, float, str | Landmark pairs, voxel sizes, and `um` or `target voxels` |
| `matrix` | object | `scales`, `mirror`, `anisotropy_pct`, `rotation_deg`, `voxel_ratio`, `scale_vs_voxel_ratio_pct` |
| `stored` | object | The matrix's misses of its landmarks: `median_um`, `max_um`, `rms_um`, `per_landmark` |
| `affine_refit` | object | The least-squares affine: its misses, `differs_from_stored_um` and `matrix` |
| `similarity_refit` | object | The same for a similarity, with `scale` and `matrix` |
| `leave_one_out_affine`, `leave_one_out_similarity` | object | Each landmark predicted from the others (from 5 and from 4 landmarks) |
| `geometry` | object | `spread_um`, `flatness` (smallest over largest spread), `box_from_voxels` |
| `verdict`, `reason` | str | See How it works |
| `flags` | object | Any of `mirror`, `scale`, `anisotropy`, `flat`, `similarity`, `not_lsq`, each with its explanation |
| `at` | object | With `at` points: the `error_at` report |

`check_catalog` returns `tolerance_um`, `transforms` (one such report per transform, with `sample`, `from`, `to` and `same_landmarks_as`), `counts` per verdict, `mirrored`, and `derived` (per sample: `entries`, `problems`, `max_difference_um`).

`image_check` returns `setup`, `points`, `counts` per verdict, `rows` (`ncc_peak`, `ncc_elsewhere`, `offset_um`, `offset_norm_um`, `verdict` and more), `median_offset_um_of_matches`, `chunks_read`, `missing_chunks`, `control` (`swapped_pairs`, `judged`, `matched`, `passed`), `landmark_error_um` and, when it applies, `warning`. A point's verdict is `matches`, `offset`, `ambiguous`, `beyond_search`, `no_structure` or `unread`.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `a transform is 3 rows of 4 numbers (x, y, z rows)` | A matrix of another shape | Pass a 3 x 4 or 4 x 4 matrix |
| `the matrix is singular` | It has no inverse | Check the matrix |
| `N from_landmarks but M to_landmarks` | Unequal landmark lists | Pair them up |
| `from_landmarks: not a list of [x, y, z] points` | A point that is not a list of numbers (also for `to_landmarks`, `at` and `points`) | Fix the points |
| `at: every point is [x, y, z]` | A point with other than three numbers | Fix the points |
| `verdict` is `unchecked`, `reason` `no landmarks: nothing to check the matrix against here` | The transform carries no landmarks, as in the catalog since 16 November 2026 | Take them from the registration's `transform.json` |
| `no sample 'X' in the catalog` | The sample id is not in the catalog | Use one of its ids |
| `no stored transform matches in SAMPLE from A to B` | No fitted transform fits the filters | Drop a filter, or use `error_along` for a derived pair |
| `SAMPLE has no transform from A to B` | Neither the table nor a fitted transform connects the pair | Give two scans of one sample |
| `derivation path 'P': hop 'H' is not FROM-TO` | A malformed path in the table | Report the catalog entry |
| `path 'P' does not lead from A to B` | The path's ends or hops do not join | Report the catalog entry |
| `path 'P' names A to B, which no volume stores` | A hop with no fitted transform | Report the catalog entry |
| `control.passed` is False or None | Swapped pairs match too, or none could be judged | Do not count the matches |

## How it works

1. **Verdict.** `unchecked` under 4 landmarks or when they lie in one plane; `inconsistent` when the matrix misses a landmark by more than the tolerance (the reason says whether a refit would fit); `weak` with exactly 4 landmarks, or when a left-out landmark is predicted farther off than the tolerance; else `consistent`.
2. **Flags** do not change the verdict: a mirror, a scale or anisotropy off by over 1 % (`SCALE_NOTE`), landmarks nearly in one plane (`FLAT`), a similarity that predicts better than the affine, and a matrix that is not the landmarks' least-squares fit.
3. **Fits.** The affine by normal equations about the centroids; the similarity by Horn's unit quaternions (B. K. P. Horn, J. Opt. Soc. Am. A 4, 629, 1987), with x flipped first when the matrix is a mirror.
4. **Points.** The jackknife refits without one landmark at a time. `error_along` carries each point hop by hop and adds the hops' spreads in quadrature.
5. **Derived table.** Each matrix is compared with the composition of its path at the corners of the source volume; over `DERIVED_UM` (1 um) apart is a problem.
6. **Image check.** On the coarser scan's grid at about `work_um`, a `patch`-voxel cube of the finer scan is matched at every shift up to `search`. A peak under `margin` above the best correlation more than `exclude` voxels away is `ambiguous`.

## Cost and time

The landmark checks are pure Python over a few dozen points and take milliseconds per transform. `image_check` reads a few chunks of both scans per point; it was not timed on real scans for this page. Memory was not measured. No GPU.

## For agents

- **Command:** `python3 -c "import json; from kit import vc3d_landmarks as l; print(json.dumps(l.check_transform(json.load(open('TRANSFORM.json')), FROM_UM, TO_UM)))"`, where `TRANSFORM.json` holds the three keys under Inputs.
- **Parse:** `verdict`, `reason`, `flags`, `stored.max_um`, `leave_one_out_affine.max_um`; for images `counts`, `control.passed` and `warning`.
- **Rerun:** Safe; it only reads.
- **Success:** `consistent`, or `weak` with the error where your surface lies under the tolerance; for images, matches with `control.passed` True.
- **Not a pass:** `unchecked`; `weak` on four landmarks; a small jackknife spread far from any landmark; image matches with `control.passed` False or None.
- **Go-ahead:** Nothing to run it. Posting a finding about a catalog matrix is public writing and needs the user's yes.
- **Never:** Call a verdict a judgment of a scan or of the people who placed its landmarks, or treat it as evidence of ink.

## Tests

`python3 -m unittest tests.test_vc3d_landmarks -v`: 16 tests: the matrix algebra and the fits, every verdict and most flags on made-up transforms, the error away from the landmarks, a made-up catalog with a tampered entry and a missing hop, chained paths, and the image check on made-up volumes with a known transform (the true matrix matches, a shifted one is caught with the right sign, a blank volume, and a remote volume that answers false 404s). Not covered: the live catalog, `transform.json` files, and real CT.

## History

- 2026-12-25: this page and `tests/test_vc3d_landmarks.py`; no code change (on top of `ebd8502`).

## Related

- [voltransform](voltransform.md): reads the catalog's transforms, splines included, and moves points through them.
- [meshaudit](meshaudit.md): another audit of the catalog's transforms, canvases and render depths.
- [vc3d-orient](vc3d-orient.md): decides a surface's layer order in the frame it is rendered in, which a mirror flips.
- [vc3d-prep](vc3d-prep.md): which frame a mesh sits on a sheet in.
- [finesnap](finesnap.md): reads and inverts its `--matrix` through this module.
