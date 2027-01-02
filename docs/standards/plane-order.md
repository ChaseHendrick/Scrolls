# Plane order standard, version 0.1

A small record that says which layer order an ink map was made in and how that order was chosen. `python -m kit.planeorder check` ([page](../tools/planeorder.md)) checks it.

Status: draft, 2 January 2027. The record may change before 1.0.

## Why

A surface volume is a stack of layers sampled along the surface normal, and an ink model reads a window of them in an order. Reversing that order gives the usual control map, so the two maps of one surface are easy to mix up.

villa's folder inference puts the order in the file name: `_forward_` for the layers as stored and `_reverse_` for the last layer first. Its merge step reads the order back from the name (Sourced fact, villa commit [`9ee16ebe`](https://github.com/ScrollPrize/villa/tree/9ee16ebe): [`infer.py`](https://github.com/ScrollPrize/villa/blob/9ee16ebe/vesuvius/src/vesuvius/ink_detection/inference/infer.py#L262-L263) lines 262 to 263 and 1558, [`merge_predictions.py`](https://github.com/ScrollPrize/villa/blob/9ee16ebe/vesuvius/src/vesuvius/ink_detection/preprocessing/merge_predictions.py#L112-L118) lines 112 to 118). The name does not say how the order was chosen. A map saved under another name says neither, so a reader cannot tell it from its control.

## The block

One JSON object, `plane_order`, in one of two places beside the map:

- `SEGDIR/ink-detections.json`, a list of the ink maps of a segment folder: each record may carry a `plane_order`. `kit.villafmt inkmap add` writes this list.
- `SEGDIR/preds/NAME.tif.json`, a sidecar beside a villa prediction file, `{"plane_order": {...}}`, so villa's own file names stay as they are.

VC3D does not show the block. At villa commit `8aa507c1` (October 2026) it read the maps of a segment from `ink-detections.json` ([`OpenDataSegmentCache.cpp`](https://github.com/ScrollPrize/villa/blob/8aa507c1215f1fa8758f13d0538f7af9710e02d7/volume-cartographer/apps/VC3D/OpenDataSegmentCache.cpp#L675) line 675). At commit `9ee16ebe` that file is gone, no file under `volume-cartographer/` names `ink-detections.json`, and the overlay lists the files a catalog surface was published with ([`InkDetectionOverlayController.cpp`](https://github.com/ScrollPrize/villa/blob/9ee16ebe/volume-cartographer/apps/VC3D/overlays/InkDetectionOverlayController.cpp#L427-L441) lines 427 to 441). The block is therefore for people and scripts.

```json
{"order": "forward",
 "chosen_by": "both",
 "labels": {"auc_forward": 0.71, "auc_reversed": 0.52, "source": "my-labels/a", "pixels": 120000},
 "without_labels": {"method": "my-check", "forward": 1.4, "reversed": 0.9, "higher_is_ink": true, "source": "my-check.json"},
 "model": "my-model", "layers": [10, 27], "decided_utc": "2027-01-01T20:00:00Z"}
```

The names and numbers in the example are made up.

| Field | Meaning |
| --- | --- |
| `order` | `forward` (the layers as stored) or `reversed`: the order chosen for the map to read |
| `chosen_by` | `labels`, `without-labels`, `both`, or `assumed` (nothing checked it) |
| `labels` | For `labels` and `both`: the AUC of the map made in each order on one label set, and that set's name |
| `without_labels` | For `without-labels` and `both`: a named check that needs no labels, its score for each order, and whether higher means ink |
| `model` | The model that made the map |
| `layers` | `[start, end)`, the window of stored layers the model read |
| `decided_utc` | When the order was chosen |

## Rules the checker applies

1. `order` and `chosen_by` take the values above, `model` is named, and `layers` has start below end.
2. Labels: both AUCs lie in [0, 1], the label set is named, and `order` is the one with the higher AUC. Under 0.02 apart gives a warning, "undecided". Equal scores give a warning.
3. Without labels: a named method and two finite scores, and `order` is the one they prefer. Equal scores give a warning.
4. `both`: the labels and the check without labels must agree, or the block is refused.
5. `assumed` is allowed, with a warning that nothing checked the order.
6. A file whose villa name says the other direction gets a warning: that file is the control, not the map to read.

`check` passes only when the folder has at least one map and every record of `ink-detections.json` and every `preds/*.tif` has a valid block. A missing block is reported as unrecorded.

## Limits

- The checker reads what a block says. It does not compute an AUC or open a map.
- A control map whose name holds no direction cannot be told apart. Keep villa's `_reverse_` in its name.
- An order chosen on the same labels that later score the map is not independent of that score.

## Open questions

- Whether a viewer should show `order` beside the map's name.
- Which check without labels to name as the default. The checker accepts any named method with two scores.
