# cubescore: score surface predictions on labeled cubes

`python -m kit cubescore` measures surface predictions against labeled cubes: Dice, merged and broken sheets, two controls that no model is behind, and intervals over cubes. It also compares two predictions cube by cube.

| Field | Value |
| --- | --- |
| Id | `cubescore` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Scoring and controls |
| Run | `python -m kit cubescore score`, `python -m kit cubescore compare`, `from kit import cubescore` |
| Code | `kit/cubescore.py` |
| Tests | `tests/test_cubescore.py` |
| Needs | Python 3.10 or newer, numpy. tifffile for TIFF cubes. scipy is optional and faster; the zarr package only for zarrs that `kit/vc3d_io.py` cannot read |
| Runs on | Any CPU |
| Network | None |
| Writes | Nothing by default (prints a table). `--out OUT`: the result as JSON. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-26 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

You have cubes of a scan with labeled sheets, and one or more surface predictions for them. `score` measures each prediction in each cube:

- **Dice:** the overlap of prediction and label, from 0 to 1.
- **Merges:** how often one predicted piece covers at least 30 % of two different sheets. Two sheets joined by a bridge count 1, three joined sheets 3.
- **Fragments:** how many extra pieces of at least 5 % each sheet is broken into.

Beside the prediction it scores two controls: the brightest voxels of the CT, as many as the prediction has (`control:ct_threshold`), and the label grown by two voxels (`control:dilated_label`). A prediction that does not beat the first has learned nothing beyond brightness on those cubes.

A prediction can be scored as scanned (view `zyx`) and as made on the cube with z and y swapped (view `yzx`, also called `swapped`), which shows how much a model depends on the scan's direction.

`compare` takes two result files, or two sources in one file, and reports the difference with an interval from resampling whole cubes. It refuses results that were not made from the same cubes, labels and metric settings. It does not refuse two different thresholds, or `--match-volume-of` on one side only: compare `settings` in the two files yourself.

The merge and fragment rules are Chris Scheirer's (Shribyr Labs, MIT), and `--preset gate_eval` uses the settings of his `gate_eval.py`. The full definitions are in the docstring of `kit/cubescore.py`.

## When to use it

- To choose between two surface predictions, thresholds or models on the same labeled cubes.
- To check whether a prediction with a good Dice joins neighboring sheets.

Do not use it:

- Without labels: use [predaudit](predaudit.md).
- On cubes that the model was trained on, unless you say so: it cannot know.
- To score ink maps: use [auc](auc.md).

## Quick start

This makes four small cubes, where the prediction joins two sheets in two of them, and scores them:

```bash
D=$(mktemp -d); python - "$D" <<'PY'
import json, sys
import numpy as np
out, cubes, rng = sys.argv[1], [], np.random.default_rng(1)
for i in range(4):
    label = np.zeros((48, 48, 48), np.uint8)
    label[[12, 24, 36]] = 1                                        # three flat sheets
    prob = label * 0.8 + rng.random(label.shape) * 0.1
    if i < 2:
        prob[12:25, 20:28, 20:28] = 0.8                            # a bridge that joins two of them
    ct = label * 60 + rng.random(label.shape) * 100
    for name, a in (("label", label), ("ct", ct), ("prob", prob)):
        np.save(f"{out}/{name}{i}.npy", a.astype("uint8" if name == "label" else "float32"))
    cubes.append({"id": f"cube{i}", "label": f"label{i}.npy", "ct": f"ct{i}.npy",
                  "predictions": {"zyx": f"prob{i}.npy"}})
json.dump({"cubes": cubes}, open(f"{out}/manifest.json", "w"))
PY
python -m kit cubescore score "$D/manifest.json" --out "$D/score.json"
python -m kit cubescore compare "$D/score.json" "$D/score.json" --b control:ct_threshold
```

It prints:

```
4 cubes; connectivity 26; crop 0; dice dilation 0
  zyx                          dice 0.9758 [0.9515, 1.0000]  merges 0.5000 [0.0000, 1.0000]  fragments_per_sheet 0.0000 [0.0000, 0.0000]
  control:ct_threshold:zyx     dice 0.6117 [0.6013, 0.6222]  merges 0.0000 [0.0000, 0.0000]  fragments_per_sheet 0.0000 [0.0000, 0.0000]
  control:dilated_label        dice 0.3333 [0.3333, 0.3333]  merges 0.0000 [0.0000, 0.0000]  fragments_per_sheet 0.0000 [0.0000, 0.0000]
cluster bootstrap by cube (4 clusters): 10000 draws, seed 0
dice: A zyx 0.9758  B control:ct_threshold:zyx 0.6117  A - B 0.3641 [0.3503, 0.3778]  (4 of 4 cubes compared, in 4 clusters by cube, share of draws A - B <= 0: 0.0000)
```

Each value is followed by its 95 % interval. The Dice is high and yet half of the cubes hold a merge, which is why both are measured.

## Checks and controls

The tests score cubes with a known answer: a bridge between two sheets is one merge, three joined sheets are three, a broken sheet is one fragment, and a swapped view scores the same as the scanned one when the prediction is the same. The numpy labeling gives the same numbers as scipy's.

A score is refused, not guessed, when there is nothing to compare: a label with no sheet inside the crop, a prediction that is empty in every cube, NaN or infinite values, a cut file, a zarr without a chunk, a shape that does not fit, or two empty sides in `compare`. Merges and fragments are null, not 0, when the prediction of a cube is empty.

**What it cannot see:**

- Whether the label is right, or whether the model was trained on these cubes.
- The same cube listed twice under two ids.
- A zarr in which only some chunks are missing: they read as the fill value.
- A prediction that is not empty but touches no sheet: it has 0 merges and 0 fragments, which looks good in `compare --metric merges`. Read both only beside Dice.
- With few cubes the interval is narrow by luck as easily as by merit. Four cubes, as above, are far too few to decide anything. Cubes cut close together are not independent; use `--cluster superblock` or `field`.

It was not tried on real scroll data for this release.

Claim label: Model output (the numbers measure a prediction against labels).

## Commands and options

### `python -m kit cubescore score`

```
usage: python -m kit cubescore score [-h] [--out OUT] [--overwrite]
                                     [--threshold THRESHOLD] [--inclusive]
                                     [--match-volume-of SCORE.json]
                                     [--match-at-least T] [--ties {keep,rank}]
                                     [--crop CROP] [--dice-dilate DICE_DILATE]
                                     [--connectivity {6,18,26}]
                                     [--min-sheet-vox MIN_SHEET_VOX]
                                     [--merge-cover MERGE_COVER]
                                     [--fragment-cover FRAGMENT_COVER]
                                     [--dilate DILATE] [--ct-frac CT_FRAC]
                                     [--reference-threshold T]
                                     [--unmatched-masks]
                                     [--preset {gate_eval}]
                                     [--cluster {cube,superblock,field}]
                                     [--draws DRAWS] [--seed SEED]
                                     [--numpy-only] [--json]
                                     manifest
```

| Option | Default | Meaning |
| --- | --- | --- |
| `manifest` | required | JSON manifest of cubes: label, ct, predictions by orientation (see the module) |
| `--out OUT` | none | write the full result as JSON here |
| `--overwrite` | off | let --out replace an existing file |
| `--threshold THRESHOLD` | `0.5` | foreground is value > threshold after scaling (default 0.5) |
| `--inclusive` | off | foreground is value >= threshold (gate_eval's reference >= 0.2) |
| `--match-volume-of SCORE.json` | none | binarize each cube view to the foreground count this reference score file measured there |
| `--match-at-least T` | none | refuse a reference that did not threshold every view at value >= T |
| `--ties TIES` | `keep` | matched volumes: keep is gate_eval's inclusive quantile (default); rank takes exactly round(f N) voxels with a fixed tie-break |
| `--crop CROP` | `0` | score inside a border of this many voxels (gate_eval: 16; default 0) |
| `--dice-dilate DICE_DILATE` | `0` | add dice_tol against the label dilated this many times (gate_eval: 1; default 0, off) |
| `--connectivity CONNECTIVITY` | `26` | which voxels touch, for pieces and sheets: 6 (faces), 18 (and edges) or 26 (and corners) |
| `--min-sheet-vox MIN_SHEET_VOX` | `500` | smallest sheet, in voxels inside the crop, that counts for merges and fragments |
| `--merge-cover MERGE_COVER` | `0.3` | a piece holds a sheet when it covers at least this share of it |
| `--fragment-cover FRAGMENT_COVER` | `0.05` | a piece counts as a part of a sheet from this share of it |
| `--dilate DILATE` | `2` | dilated-label control radius (0: off) |
| `--ct-frac CT_FRAC` | `auto` | CT-threshold control volume per view: reference (that view's reference >= T share), pred (that view's prediction), label, or F; auto (default) is reference when the manifest names one |
| `--reference-threshold T` | `0.2` | a cube's reference sets each view's volume as its share at value >= T on the crop (default 0.2) |
| `--unmatched-masks` | off | score entries marked "mask": true as given, without volume matching, beside a reference |
| `--preset PRESET` | none | gate_eval: the settings of ShribyrLabs' gate_eval.py (crop 16, dice_tol against the label dilated once, reference >= 0.2, 26-connected merges of sheets >= 500 at cover 0.3); refuses a conflicting option |
| `--cluster CLUSTER` | `cube` | bootstrap clusters: cube (default), superblock (manifest chunk // 2), field (manifest cluster) |
| `--draws DRAWS` | `10000` | times the clusters are drawn again, at least 100 |
| `--seed SEED` | `0` | seed of those draws |
| `--numpy-only` | off | label components with numpy even if scipy is present |
| `--json` | off | print the full JSON result |

### `python -m kit cubescore compare`

```
usage: python -m kit cubescore compare [-h]
                                       [--metric {dice,dice_tol,merges,merge_pairs_distinct,fragments,fragments_per_sheet}]
                                       [--a SOURCE_A] [--b SOURCE_B]
                                       [--cluster {cube,superblock,field}]
                                       [--draws DRAWS] [--seed SEED]
                                       [--out OUT] [--overwrite] [--json]
                                       a b
```

| Option | Default | Meaning |
| --- | --- | --- |
| `a` | required | score JSON of arm A |
| `b` | required | score JSON of arm B (may be the same file) |
| `--metric METRIC` | `dice` | what to compare; `dice_tol` needs scores made with `--dice-dilate` |
| `--a SOURCE_A` | `zyx` | a view key, swapped (yzx), control:dilated_label or control:ct_threshold[:VIEW] (default zyx) |
| `--b SOURCE_B` | `zyx` | the same for arm B; a bare control:ct_threshold takes the other side's view |
| `--cluster CLUSTER` | `cube` | the same as in `score`; both files are grouped anew |
| `--draws DRAWS` | `10000` | times the clusters are drawn again, at least 100 |
| `--seed SEED` | `0` | seed of those draws |
| `--out OUT` | none | write the result as JSON here |
| `--overwrite` | off | let --out replace an existing file |
| `--json` | off | print the JSON result |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `CubeScoreError()` | An exception | Nothing | A `ValueError`: an input or a setting that cannot be scored |
| `Instances(array)` | A marker object | Nothing | Marks a prediction as an instance map, whose distinct positive values are the pieces |
| `orientation_perm(key)` | Tuple of three axes | `CubeScoreError` | The model saw `ct.transpose(perm)` |
| `to_scan_frame(np, array, key, scan_shape)` | The array in the scan's axes | `CubeScoreError` when the shape does not fit | Undoes a view's swap |
| `from_scan_frame(np, array, key)` | The array in the view's axes | `CubeScoreError` | The other way round |
| `crop_border(array, c)` | The array without `c` voxels on every face | `CubeScoreError` when nothing is left | `c` 0 returns it unchanged |
| `array_sha256(array)` | str | Nothing | Hash of type, shape and values, so a TIFF and an .npy of one array agree |
| `binarize_info(pred, threshold=DEFAULTS['threshold'], frac=None, scale=None, inclusive=False, ties=DEFAULTS['ties'], mask=False, require_prob=False, refuse_miss=False, what='prediction')` | (bool array, record) | `CubeScoreError` | The foreground of a map or a mask, by threshold or by matched volume, and how it was chosen |
| `binarize(pred, threshold=DEFAULTS['threshold'], frac=None, scale=None, inclusive=False, ties=DEFAULTS['ties'], mask=False)` | bool array | `CubeScoreError` | The first part of `binarize_info` |
| `label_components(mask, connectivity=26, use_scipy=None)` | (labels, n) | `CubeScoreError` | Connected pieces, numbered in the order of their first voxel |
| `relabel(instances)` | (ids, n) | `CubeScoreError` | Numbers the positive values of an instance map 1 to n |
| `dilate(mask, k)` | bool array | Nothing | Grows a mask by `k` steps through faces |
| `label_sheets(label, connectivity=26, instances=False, ignore_value=None, use_scipy=None)` | (sheet ids, n, foreground) | `CubeScoreError` | The labeled sheets of a cube |
| `piece_table(pieces, n_pieces, sheets, n_sheets)` | (sheet, piece, overlap) arrays and sheet sizes | Nothing | One row per pair that overlaps |
| `merges_and_fragments(pieces, n_pieces, sheets, n_sheets, min_sheet_vox=DEFAULTS['min_sheet_vox'], merge_cover=DEFAULTS['merge_cover'], fragment_cover=DEFAULTS['fragment_cover'])` | dict | Nothing | The counts; None where there is nothing to count |
| `dice(pred_fg, label_fg, valid=None)` | float or None | Nothing | None when both maps are empty |
| `score_map(pred, sheets, n_sheets, label_fg, valid=None, connectivity=26, min_sheet_vox=500, merge_cover=0.3, fragment_cover=0.05, use_scipy=None, tol_fg=None)` | dict | `CubeScoreError` | Every metric of one prediction in the scan's axes |
| `ct_threshold(ct, frac, ties=DEFAULTS['ties'])` | (bool array, record) | `CubeScoreError` | The brightest share `frac` of the CT |
| `check_views(keys, cube_id=None, what='predictions')` | None | `CubeScoreError` | Refuses every view but `zyx` and `yzx` |
| `reference_fraction(ref, key, scan_shape, crop=0, threshold=DEFAULTS['reference_threshold'], scale=None, cube_id=None)` | (fraction, record) | `CubeScoreError` | Share of the cropped reference at or above the threshold |
| `score_cube(label, predictions, ct=None, cube_id=None, threshold=DEFAULTS['threshold'], fracs=None, scales=None, connectivity=DEFAULTS['connectivity'], min_sheet_vox=DEFAULTS['min_sheet_vox'], merge_cover=DEFAULTS['merge_cover'], fragment_cover=DEFAULTS['fragment_cover'], dilate_k=DEFAULTS['dilate'], ct_frac=DEFAULTS['ct_frac'], label_instances=False, ignore_value=None, use_scipy=None, crop=DEFAULTS['crop'], dice_dilate=DEFAULTS['dice_dilate'], inclusive=DEFAULTS['inclusive'], ties=DEFAULTS['ties'], masks=(), references=None, reference_threshold=DEFAULTS['reference_threshold'], reference_scales=None, unmatched_masks=DEFAULTS['unmatched_masks'])` | dict, one cube of the result | `CubeScoreError` | Scores arrays directly. It does not refuse an empty label or an empty prediction: `score_manifest` does |
| `parse_source(source)` | (kind, control, view) | `CubeScoreError` | Reads a source name such as `control:ct_threshold:zyx` |
| `per_cube(records, source, metric)` | (numerators, denominators) | `CubeScoreError` | The metric over any set of cubes is the ratio of the sums; a cube with denominator 0 is undefined |
| `superblock(chunk, stratum=None, factor=SUPERBLOCK)` | str | `CubeScoreError` | The group of a chunk key |
| `cluster_labels(records, mode=DEFAULTS['cluster'])` | List, one group per cube | `CubeScoreError` | For the resampling |
| `sources_of(records)` | List of str | Nothing | The views and controls that every cube has |
| `aggregate(records, draws=DEFAULTS['draws'], seed=DEFAULTS['seed'], metrics=None, cluster=DEFAULTS['cluster'])` | dict | `CubeScoreError` | Each metric of each source with its 95 % interval |
| `pair_sources(source_a, source_b)` | (source, source) | `CubeScoreError` | Gives a bare `control:ct_threshold` the other side's view |
| `paired(records_a, records_b, metric='dice', source_a=SCAN, source_b=SCAN, draws=DEFAULTS['draws'], seed=DEFAULTS['seed'], cluster=DEFAULTS['cluster'])` | dict | `CubeScoreError` | The difference A minus B over the cubes where both are defined |
| `tie_warnings(records, share=TIE_WARN_SHARE)` | List of dict | Nothing | Views and CT controls where equal values moved more than `share` of the foreground |
| `load_array(entry, base=None)` | 3D array | `CubeScoreError`, `OSError` | From .npy, TIFF or zarr |
| `load_reference(path, crop=DEFAULTS['crop'], at_least=None)` | (fractions, record) | `CubeScoreError` | Reads the score file of `--match-volume-of` |
| `load_manifest(path)` | (dict, path) | `CubeScoreError` | Checks the manifest's shape |
| `manifest_files(path)` | List of paths | `CubeScoreError` | Every file a manifest names, and the manifest |
| `score_manifest(manifest, threshold=DEFAULTS['threshold'], match_volume_of=None, connectivity=DEFAULTS['connectivity'], min_sheet_vox=DEFAULTS['min_sheet_vox'], merge_cover=DEFAULTS['merge_cover'], fragment_cover=DEFAULTS['fragment_cover'], dilate_k=DEFAULTS['dilate'], ct_frac=DEFAULTS['ct_frac'], draws=DEFAULTS['draws'], seed=DEFAULTS['seed'], use_scipy=None, crop=DEFAULTS['crop'], dice_dilate=DEFAULTS['dice_dilate'], inclusive=DEFAULTS['inclusive'], ties=DEFAULTS['ties'], match_at_least=None, cluster=DEFAULTS['cluster'], reference_threshold=DEFAULTS['reference_threshold'], preset=None, unmatched_masks=DEFAULTS['unmatched_masks'])` | The result under Outputs | `CubeScoreError`, `OSError` | What `score` runs. `preset` is only checked: pass its settings too |
| `compare_files(a, b, metric='dice', source_a=SCAN, source_b=SCAN, draws=DEFAULTS['draws'], seed=DEFAULTS['seed'], cluster=DEFAULTS['cluster'])` | The comparison under Outputs | `CubeScoreError` | What `compare` runs |
| `format_score(result)` | str | Nothing | The printed table |
| `format_compare(r)` | str | Nothing | The printed line |
| `build_parser(p)` | None | Nothing | Adds the two actions to a parser |
| `apply_preset(args)` | None | `CubeScoreError` | Sets a preset's values and refuses an option set to something else. An option set to its own default is not seen as a clash |
| `cmd_cubescore(args)` | Exit code | Nothing for bad input, which it prints | What `python -m kit cubescore` runs |

## Inputs

`score` reads a JSON manifest. Paths are relative to its folder:

```
{"label_instances": false, "ignore_value": null,
 "cubes": [{"id": "cube_001", "label": "labels/cube_001.tif", "ct": "images/cube_001.tif",
            "chunk": "0.0.0", "stratum": "scroll_a",
            "predictions": {"zyx": "pred/zyx/cube_001.npy", "yzx": "pred/yzx/cube_001.npy"}}]}
```

| Key | Needed | Meaning |
| --- | --- | --- |
| `id`, `label`, `predictions` | yes | A distinct name, the label cube, and one array per view. Every cube needs the same views |
| `ct` | no | The CT cube, for the brightness control: in every cube or in none |
| `reference` | with `--preset gate_eval` | One probability map per view; its share at 0.2 or above sets the volume of that view's prediction |
| `label_instances` | no | true when each positive label value is its own sheet. Else sheets are the connected parts of the label |
| `ignore_value` | no | A label value that means no label, such as 2 |
| `chunk`, `stratum`, `cluster` | no | Groups for `--cluster`; `chunk` is three whole numbers `cz.cy.cx`, such as `0.0.0` |

An array is a 3D .npy, TIFF or zarr in z, y, x order, given as a path or as `{"path": P, "array": NAME}` for a zarr group. Add `"mask": true` when it is a mask, `"instances": true` when its values number the pieces, or `"scale": S` when its values must be divided by S. Without these, uint8 is divided by 255 and uint16 by 65535, and any other array must lie in 0 to 1.

A prediction for view `yzx` is given in the swapped axes, as the model wrote it.

## Outputs

A table, or with `--json` or `--out` the result as JSON. `score`:

| Field | Type | Meaning |
| --- | --- | --- |
| `tool`, `version`, `manifest`, `manifest_sha256`, `settings` | | What was scored, and how |
| `cubes` | list | Per cube: hashes, `label_sheets`, the metrics of each view under `orientations` and of each control under `controls` |
| `aggregate` | object | Per source and metric: `point`, `ci95` and `n_cubes` |
| `tie_warnings` | list | Views where equal values made a matched volume inexact |
| `empty_predictions` | list | Cubes and views whose prediction is empty. Their Dice is 0, and merges and fragments are null |
| `note` | str | What the file is |

Metrics: `dice`, `dice_tol` (with `--dice-dilate`), `merges`, `merge_pairs_distinct`, `fragments`, `fragments_per_sheet`, and the counts `n_sheets`, `n_pieces` and `fg_voxels`.

`compare`:

| Field | Type | Meaning |
| --- | --- | --- |
| `a`, `b` | object | Each side's `source` and `point` |
| `difference`, `ci95` | float, list | A minus B, and its 95 % interval |
| `share_draws_diff_at_most_0` | float | Share of the draws in which A was not above B |
| `n_cubes`, `n_cubes_compared` | int | Cubes in the files, and those where both sides are defined |
| `checked`, `settings`, `control_settings` | object | What was found equal in both files |

| Exit code | Meaning |
| --- | --- |
| `0` | The numbers were computed. It says nothing about whether they are good |
| `2` | Bad input, nothing to score or compare, or a usage error; the reason is on stderr |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `an array spec is a path or {'path': ..., 'array': ...}, not...` | An entry of the manifest is not a path or an object with `path` | Fix the manifest |
| `the...holds..., not numbers` | A text or object array | Export the array as numbers |
| `the...holds...NaN or infinite values` | The array holds NaN or inf | Find out why; replace them only if you know what they mean |
| `orientation...is not a permutation of the letters z, y and x` | A view name other than `zyx` or `yzx` | Use one of the two |
| `prediction...has shape...; the label's shape...in that orientation is...` | The arrays of a cube are not on one grid, or a `yzx` array is not swapped | Give the array made for that cube, in the view's axes |
| `the crop must be at least 0, not...` | A setting outside its choices or range | See Commands and options |
| `a crop of...voxels leaves nothing of a cube of shape...` | `--crop` does not fit the cube | Use a smaller crop |
| `--ties is one of..., not...` | A setting outside its choices or range | See Commands and options |
| `a map with NaN or infinite values cannot be volume-matched` | The array holds NaN or inf | Find out why; replace them only if you know what they mean |
| `a volume fraction must lie in [0, 1], not...` | A setting outside its choices or range | See Commands and options |
| `volume matching kept...voxels for a target of...(...tied at level...): the map has too many equal values for numpy.quantile's rule; pass a float probability map, or --ties rank` | Many voxels share the value at the cut, as in uint8 maps | Give the float map, or `--ties rank` |
| `the...holds values in [...,...], not probabilities in [0, 1]; give its "scale" in the manifest or store probabilities` | Logits, an unscaled map, or a threshold outside 0 to 1 | Give probabilities, or `scale` |
| `the...holds only 0 and 1: a binary map, not probabilities; volume matching and the reference threshold need the model's probabilities (mark a true mask "mask": true)` | A mask where a probability map is needed | Give the probability map, or `--unmatched-masks` with `"mask": true` |
| `a prediction is either a mask or has a scale, not both` | `mask` and `scale` or `instances` together | Keep one |
| `expected a 3D mask, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `connectivity must be one of..., not...` | A setting outside its choices or range | See Commands and options |
| `scipy is not installed` | Only from Python, with `use_scipy=True` | Leave it at None |
| `expected a 3D instance map, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `an instance map must hold integers, not...` | A float instance map | Convert it to integers |
| `expected a 3D label cube, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `prediction shape...differs from the label's...` | The arrays of a cube are not on one grid, or a `yzx` array is not swapped | Give the array made for that cube, in the view's axes |
| `expected a 3D CT cube, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `the CT holds one value (...) everywhere: no control can be made from it` | The CT is blank, so it has no brightest part | Fix the path, or leave out `ct` |
| `cube...: expected a 3D label, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `cube...: the label is empty, shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `cube...: no predictions` | A cube of the manifest lacks a key, or repeats an id | Fix the manifest |
| `cube...: CT shape...differs from the label's...` | The arrays of a cube are not on one grid, or a `yzx` array is not swapped | Give the array made for that cube, in the view's axes |
| `dilation radii must be at least 0` | A setting outside its choices or range | See Commands and options |
| `a source is a text, not...` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `unknown metric...; one of...` | A setting outside its choices or range | See Commands and options |
| `no...in the score file: score it with --dice-dilate K` | `dice_tol` was not computed | Score both again with `--dice-dilate` |
| `a chunk key is 'cz.cy.cx' with three whole numbers, not...` | `--cluster` needs `chunk` or `cluster` in the manifest | Add it, or use `--cluster cube` |
| `--cluster is one of..., not...` | A setting outside its choices or range | See Commands and options |
| `use at least 100 bootstrap draws` | `--draws` below 100 | Give more |
| `the seed must be at least 0` | A setting outside its choices or range | See Commands and options |
| `a cluster bootstrap needs at least 2 clusters` | All cubes are in one group, or the score files hold one cube, so there is nothing to resample. | Use more cubes, or another `cluster` |
| `name the view of at least one control:ct_threshold (for example :swapped)` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `cube ids repeat inside a score file` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `the two arms were scored on different cubes (only in A:..., only in B:...)` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `...is undefined in every cube for...or...: nothing to compare` | There is nothing to compare, or a source is compared with itself | Choose another metric or source |
| `...: not a .npy, TIFF or zarr array` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `...does not exist` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `...: expected a 3D cube, got shape...` | An array with more or fewer axes, or none of its voxels | Export one 3D cube |
| `...is not a kit cubescore score file of version...; score it again` | Another file, or one of another version | Score again |
| `the reference...was scored with --crop..., not...` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `the reference...is itself volume-matched; match to a thresholded reference (gate_eval: a reference model at >= 0.2)` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `the manifest lists no cubes` | The manifest has another layout | See Inputs |
| `every cube of the manifest is an object with id, label and predictions` | The manifest has another layout | See Inputs |
| `cube...: the label holds no labeled voxel inside the crop: nothing to score` | The label is empty, all ignored, or cropped away | Check the label and `--crop`, or drop the cube |
| `unknown preset...; one of...` | A setting outside its choices or range | See Commands and options |
| `the smallest counted sheet needs at least 1 voxel, not...` | `--min-sheet-vox` below 1 | Give 1 or more |
| `every cube needs a distinct string id` | A cube of the manifest lacks a key, or repeats an id | Fix the manifest |
| `--match-at-least checks the reference of --match-volume-of; give that too` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `the ignore_value is a number or null, not...` | `ignore_value` is a text or a list | Give a number or null |
| `some cubes name a reference and some do not; every cube needs one, or none` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `the manifest names reference maps; do not also give --match-volume-of` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `--preset...needs every cube's "reference" (a reference model's probabilities per view)` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `the reference threshold is a probability, not...` | Logits, an unscaled map, or a threshold outside 0 to 1 | Give probabilities, or `scale` |
| `the cubes hold different views...; a view that some cubes lack would drop out of the totals` | The cubes are not alike, so the totals would mix them | Make the cubes alike, or score them apart |
| `some cubes name a CT and some do not; the CT control needs all of them, or none` | The cubes are not alike, so the totals would mix them | Make the cubes alike, or score them apart |
| `both sides are...of the same scores: nothing to compare` | There is nothing to compare, or a source is compared with itself | Choose another metric or source |
| `the two score files define the metrics differently:...` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `--ct-frac must lie in [0, 1]` | A setting outside its choices or range | See Commands and options |
| `must be at least 0` | A setting outside its choices or range | See Commands and options |
| `--preset...sets...; drop those options (...)` | The preset fixes an option that you also set | Drop the option or the preset |
| `kit cubescore needs numpy` | A package is missing | Install it with `python -m pip install` |
| `a prediction scale must be positive, not...` | `scale` is 0, negative or not finite | Give the value that means 1 |
| `the...is binary; a matched volume or a reference needs a probability map` | A mask where a probability map is needed | Give the probability map, or `--unmatched-masks` with `"mask": true` |
| `the...is a...map with values in [...,...]; the threshold is on 0 to 1, so give its "scale"` | A map outside 0 to 1 whose scale is not known | Add `"scale": 255`, for example |
| `cube...:...view...is not scored; the views are...(as scanned) and...(swapped, ct.transpose(1, 0, 2)) only` | A view name other than `zyx` or `yzx` | Use one of the two |
| `cube...: the reference holds views..., the predictions...` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `cube...: give a reference or matched fractions, not both` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `unknown control...; one of...` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `control:ct_threshold needs a view: control:ct_threshold:zyx, :yzx or :swapped` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `cube...has no...` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `a chunk key is 'cz.cy.cx', not...` | `--cluster` needs `chunk` or `cluster` in the manifest | Add it, or use `--cluster cube` |
| `a chunk key is 'cz.cy.cx' with whole numbers, not...` | `--cluster` needs `chunk` or `cluster` in the manifest | Add it, or use `--cluster cube` |
| `cube...: arm A was scored in views..., arm B in...; score both arms in the same views` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...: a record has no label_sha256; score it again with this version` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...: the two arms were scored against different label arrays` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...: one arm was volume-matched to a reference and the other was not` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...: cluster...in arm A but...in arm B` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `...is empty in every cube: nothing to compare` | There is nothing to compare, or a source is compared with itself | Choose another metric or source |
| `...: the zarr array holds no chunk` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `...: cannot read (...:...)` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `cannot read the...:...` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `cannot read manifest...:...` | The file is missing, empty, cut short or of another kind | Check the path, or copy the file again |
| `cube...: the label holds...different positive values (such as...); set "ignore_value" if one of them means no label, or "label_instances": true if each is a sheet` | The label may number its sheets, or mark voxels without a label | Set the one that is true |
| `preset...means other settings than...:...` | Only from Python: `preset` was named without its settings | Pass the settings of `PRESETS` |
| `cube...: no label` | A cube of the manifest lacks a key, or repeats an id | Fix the manifest |
| `the...prediction is empty in every cube: nothing was scored (check the threshold and the scale; an array of 0 and 1 stored as uint8 needs "mask": true)` | No voxel passes the threshold, often because a mask was read as a uint8 map | Add `"mask": true` or fix the scale |
| `--ct-frac is auto, reference, pred, label or a fraction` | A setting outside its choices or range | See Commands and options |
| `cube...: --ct-frac reference needs the cube's reference maps` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `--ct-frac is one of...or a fraction, not...` | A setting outside its choices or range | See Commands and options |
| `cube...: a mask cannot be volume-matched to the reference; score it as given with --unmatched-masks, or give the probability map` | A mask beside a reference | `--unmatched-masks`, or give the probability map |
| `control:dilated_label has no view` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `control:ct_threshold has no view to take from...; name one` | `--a` or `--b` names something that the file does not hold | Use a view or control that the table of `score` lists |
| `cube...: the two arms were scored with different CT arrays` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...: the two arms were matched to different reference arrays` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `...: reading TIFF needs tifffile` | A package is missing | Install it with `python -m pip install` |
| `...: is a zarr group; name its array with "array"` | The zarr holds several arrays | Name one |
| `the reference..., cube..., is not value >=...(threshold..., inclusive...)` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `cube...: not in the reference...` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `cube...: the reference holds views..., the manifest...` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `cube...: a mask has neither a scale nor instances` | `mask` and `scale` or `instances` together | Keep one |
| `cube...: "reference" maps views to array specs` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `cube...: the reference was scored against a different label array` | The two results cannot be compared | Score both again on the same cubes with the same settings |
| `cube...has no manifest 'cluster'` | `--cluster` needs `chunk` or `cluster` in the manifest | Add it, or use `--cluster cube` |
| `cube...has no manifest 'chunk' (cz.cy.cx) for --cluster superblock` | `--cluster` needs `chunk` or `cluster` in the manifest | Add it, or use `--cluster cube` |
| `cube...reference...: a reference is a probability map` | The reference maps are incomplete, or given in two ways | Give one probability map per view in every cube |
| `cube...: the reference scored...voxels, this run...` | The file of `--match-volume-of` does not fit this run | Score the reference with the same cubes, crop and a threshold |
| `THE threshold is a share from 0 to 1, not V` and the like for the two covers | A share outside 0 to 1; the covers must be above 0 | Give a share |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link. `--overwrite` does not change this | Give another path |
| `FILE: is a folder, not a file to write`, `FILE: is a link; give the file itself`, `FILE: its folder does not exist` | The output path cannot be written | Give a file name in a folder that exists |
| `warning: ...` under the table | A prediction is empty in some cubes, or equal values made a matched volume inexact | Look at `empty_predictions` or `tie_warnings` |

## How it works

1. Each prediction is turned back to the scan's axes, and its border voxels are cropped.
2. What is left is made into foreground: above the threshold, or, with a reference, the highest values up to the reference's volume inside the crop.
3. Sheets are the connected parts of the label, or its values with `label_instances`. Pieces are the connected parts of the prediction.
4. For every sheet and piece the share of the sheet inside the piece is counted, and merges and fragments follow from the shares.
5. Totals are ratios of sums over cubes. The interval comes from drawing the groups of cubes again, with replacement, 10,000 times.

`--preset gate_eval` crops 16 voxels, adds `dice_tol` against the label grown by one voxel, and matches each view's volume to a reference map at 0.2. It follows the published script's rules, but was not run against that script here.

## Cost and time

Scoring the four cubes of the quick start took 4 s, most of it starting Python and drawing the intervals. One made-up cube of 256 x 256 x 256 voxels in two views with both controls took 4.8 s with scipy and 7.6 s without, and under 1 GB of memory (measured on a cloud container with 4 CPU cores (Linux), 2026-12-25).

## For agents

- **Command:** `python -m kit cubescore score MANIFEST --out SCORE.json`, then `python -m kit cubescore compare A.json B.json --json`.
- **Parse:** `aggregate.sources` of the score file; `difference`, `ci95` and `n_cubes_compared` of the comparison.
- **Rerun:** the same files, settings and seed give the same numbers. `--out` refuses an existing file unless `--overwrite` is given.
- **Success:** exit 0 and an empty `empty_predictions`.
- **Not a pass:** a high Dice beside a control that is as high, or an interval from a handful of cubes.
- **Go-ahead:** none for scoring. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** compare `dice_tol` of one run with `dice` of another.

## Tests

```bash
python -m unittest tests.test_cubescore -v
```

58 tests on small made-up cubes, no network: the definitions, views, matched volumes, controls, intervals and comparisons, and one planted fault for each input that must be refused.

## History

- 2026-12-26: first version on public `main` (added after `284f5ad2`).

## Related

- [predaudit](predaudit.md): checks a surface prediction without labels.
- [meshqa](meshqa.md): its labeling is used when scipy is missing.
- [mapscale](mapscale.md): the scale of a map.
- [auc](auc.md): scores ink maps.
