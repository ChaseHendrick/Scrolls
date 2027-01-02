# ScrollSim 3D ink benchmark (scrollsim-ink3d-v1)

Synthetic scroll crops with exact voxel-level ink and sheet truth, for comparing 3D ink methods where the right answer is known. Part of ScrollSim 3.1. Tool page and full method: [docs/tools/simink3d.md](../../tools/simink3d.md).

**Synthetic only.** Every crop is made by [kit.scrollsim2](../../tools/scrollsim2.md) from fixed seeds and procedural settings: no texture, intensity statistic or scan setting from any real scroll. A score here ranks methods on this simulator; it is not evidence that a method finds ink in real scans.

**Known fault in the layout.** These crops were cut from rolls in which the sheet's radius jumps at one angle, where one turn joins the next, so every winding breaks along one line from the scroll's center. The jump differs by crop, from almost nothing to about 9 voxels. ScrollSim's default layout has had no such jump since 26 December 2026, but this benchmark keeps the old one (`seam_fix` 0) so that the published crops, manifest and scores still match. A model trained on the train split sees the same jump.

## The test set

| Crops | Size (z, y, x) | Voxel | Tiers (ink density change `ink_rho`) |
| --- | --- | --- | --- |
| t01 to t09 | 256 x 256 x 256 | 9 um | easy 0.25 (t01 to t03), medium 0.12 (t04 to t06), hard 0.05 (t07 to t09) |
| L01, L02 | 256 x 512 x 512 | 9 um | medium, hard |

Make it yourself (about 2.5 minutes on 4 cores, 1.3 GB) and check it against [manifest.json](manifest.json):

```bash
python -m kit.simink3d make bench --workers 4
python -m kit.simink3d verify bench
```

Each crop folder holds `ct.npy` (uint8), `truth/ink.npy` (uint8, 1 inside the ink), `truth/labels.npy` (uint16, winding + 1, 0 none), `truth/classes.npy` (0 not sheet, 1 ink, 2 same sheet near ink, 3 other sheet near ink, 4 sheet elsewhere) and `crop.json` (seed, box, the scroll axis per z, settings, counts, hashes). Train on `make OUT --split train`: its seeds never overlap the test seeds.

## Scores

| Score | Meaning |
| --- | --- |
| At sheet AUC | ink against every non-ink sheet voxel: the main column |
| Same sheet AUC | ink against the same sheet within 4 voxels: the map sits on the inked face |
| One sheet away AUC | ink against other sheets within 16 voxels: ink lands on the right sheet |
| Marks found | share of ink marks with half their voxels above the map's 95th percentile over non-ink sheet voxels |
| Depth drop | at sheet AUC lost when the map is moved 4 voxels (half a sheet) in and out from the scroll axis |

Means over t01 to t09. The scorer's own controls (the truth scores 1, a sheet-everywhere map 0.5, a wrong-sheet map under 0.2 one sheet away) pass on this set: `python -m kit.simink3d controls bench`.

## Published baselines

The scores of the four baselines published with the benchmark, none using any truth. Score your own method the same way and compare. This table lists only these baselines and does not take submissions.

<!-- board:begin (python -m kit.simink3d board) -->
| Rank | Method | At sheet AUC | Same sheet AUC | One sheet away AUC | Marks found | Depth drop | Easy, medium, hard | Truth | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Baseline: zcontrast | 0.603 | 0.594 | 0.602 | 0.018 | 0.073 | 0.623, 0.599, 0.587 | exact | [json](results/baseline-zcontrast.json) |
| 2 | Baseline: contrast | 0.462 | 0.462 | 0.456 | 0.005 | -0.013 | 0.477, 0.464, 0.445 | exact | [json](results/baseline-contrast.json) |
| 3 | Baseline: sheet | 0.437 | 0.413 | 0.440 | 0.000 | -0.131 | 0.454, 0.431, 0.425 | exact | [json](results/baseline-sheet.json) |
| 4 | Baseline: ct | 0.423 | 0.383 | 0.431 | 0.069 | -0.154 | 0.443, 0.423, 0.404 | exact | [json](results/baseline-ct.json) |
<!-- board:end -->

## Score your own method

1. Write one map per test crop: `PRED/<crop id>.npy` (or `.npz` with array `ink`), the crop's shape, higher meaning more likely ink.
2. `python -m kit.simink3d score bench PRED --method "NAME" --notes "settings, training data" --out my-result.json`
3. Compare its summary with the table above. To see your result beside the baselines in a table of your own, copy this folder, put your JSON in its `results/` and run `python -m kit.simink3d board --results COPY/results --readme COPY/README.md`.

The result records the scorer's code hash and each crop's truth hash, and `truth` says whether your crops matched the published ones (`exact`, `close` for platform rounding, or `unverified`). The truth is public and reproducible, so train on the train split (`make OUT --split train`), never on test seeds.
