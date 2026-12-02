# ink3dhardneg: how often does a 3D ink model fire on non-ink look-alikes?

Turns a public, cause-labelled hard-negative set (cracks, plain papyrus, neighbouring layers and inclusions that a 2D ink model marked as ink) into 3D crops of at most 2.5 mm, and reports a 3D model's false-alarm rate on them beside its hit rate on published text.

| Field | Value |
| --- | --- |
| Id | `ink3dhardneg` |
| Status | Experimental |
| Kind | kit module |
| Area | Scoring and controls |
| Run | `python -m kit.ink3dhardneg boxes`, `cut`, `score`, `baseline`; library `from kit import ink3dhardneg` |
| Code | `kit/ink3dhardneg.py` |
| Tests | `tests/test_ink3dhardneg.py` |
| Needs | Python 3.9 or newer, numpy, tifffile; `kit.ink3dcrop`, `kit.ink3dreserve`, and `kit.vc3d_region` for `cut`; the set itself, [john6383/vesuvius-hard-negatives](https://huggingface.co/datasets/john6383/vesuvius-hard-negatives) (66 MB) |
| Runs on | CPU. `score` on 68 cases: 22 s; `cut` reads 68 boxes of 256^3 from the open-data bucket, about 1.1 GB, a few minutes (measured 2026-12-01, cloud container) |
| Network | `cut` only: the open-data bucket (vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com) |
| Writes | `boxes --out`: a manifest; `cut OUT`: one `.npy` per case; `score` and `baseline --out`: a JSON record |
| Go-ahead | Not needed |
| Released | Scrolls kit, 3D ink community tools (December 2026) |
| Checked | 2026-12-01 against commit `460c687` |

## What it does

A 3D ink model can score well on labeled text and still mark ink on cracks, gaps and plain papyrus. The set "Hard negatives for 9 um ink models" (Community report: [dataset](https://huggingface.co/datasets/john6383/vesuvius-hard-negatives), [datasheet](https://github.com/mg255/vesuvius-inclusion-test/tree/main/dataset), CC BY-NC 4.0, both read 1 Dec 2026) collects places where the public 2D model Reader v3 marked ink that its authors judged is not there: 50 counted negatives with a cause from the CT alone (28 crack or gap, 16 plain papyrus, 4 neighbouring layer, 2 bright inclusion) on PHerc0306B, 0846A and 0846B, and 18 confirmed positives on published text (PHerc0211, 0306B, 0343, 0841). Each case ships its mesh nodes, the mark as a mask on the surface render, the volume and the voxel size.

This tool gives every case a CT box of 256 voxels a side centred on the mark, checks each box against the 3D Ink Detection Prize's reserved regions with [ink3dreserve](ink3dreserve.md), and scores your model's prediction on each box: it reads the prediction in a thin slab along the case's surface and computes **mark_auc**, the AUC of the slab map inside the mark against the rest of the case's crop. 0.5 is no special response at the mark. A case **fires** at mark_auc 0.7 or more. The summary gives the false-alarm rate (negatives that fire), the hit rate (positives that fire), and the **separation AUC** between positives and negatives by mark_auc, overall, by cause and by the set's own dev and test split (fixed by surface before any judgement, per the datasheet).

Not ground truth: the negatives are "nobody reported text there", one team's judgement on one render layer; the positives are published text that many public models trained on. Every number is model output, never a reading. A model trained on these cases cannot be scored on them honestly.

## When to use it

- Before you trust a 3D ink model's marks: does it fire on cracks and plain papyrus as often as on text?
- To compare two models' false alarms on the same judged cases, by cause.

Do not use it:

- as a held-out test of ink detection: use [ink3dcrop](ink3dcrop.md) on labeled crops, and remember those labels are public too;
- to train on: every case is a public test case; training on it spends it.

## Quick start

```bash
hf download john6383/vesuvius-hard-negatives --repo-type dataset --local-dir hn && tar xf hn/hard-negatives-v1.tar -C hn
python -m kit.ink3dhardneg boxes hn/hard-negatives-v1 --out boxes.json
python -m kit.ink3dhardneg cut hn/hard-negatives-v1 ct
# run your model on each ct/CASE.npy and save its prediction as preds/CASE.npy (z, y, x, same 256^3 box)
python -m kit.ink3dhardneg score hn/hard-negatives-v1 preds --out score.json
```

Printed on 1 Dec 2026 (`boxes`, then `score` with the CT itself as the prediction, a null model):

```text
68 boxes kept (50 negatives, 18 positives), 3 dropped
  dropped 0306B_w052_f1: kind 'set_aside' (set aside by the authors)
false alarms 0.0 of 50 negatives, hits 0.0 of 18 positives, separation AUC 0.5672 (mark_auc >= 0.7 fires)
```

It worked when `score` exits 0 and no case is listed as unscored. Every kept box passed `ink3dreserve` (all 68 OK, including the 7 PHerc0211 boxes, which lie between z 7,710 and 8,940, below that volume's reserved third from z 12,944).

## Checks and controls

- **Reserved regions**: each box goes through `kit.ink3dreserve.check` with the 3.0 mm margin; a box that is not OK is dropped and listed.
- **A null model**: the CT itself as the prediction: false alarms 0 of 50, hits 0 of 18, mean mark_auc 0.536 on negatives and 0.553 on positives, separation AUC 0.567 (2026-12-01). A model must clear these.
- **The set's own Reader v3 maps** (`baseline`): false alarms 50 of 50 and hits 18 of 18 by construction (the negatives were chosen as its strongest marks), separation AUC 0.599 (dev 0.735, test 0.424). Shows the scale, not a fair comparison.
- **Planted cases** (tests): a prediction bright inside the mark scores mark_auc above 0.9, the same patch moved off the mark under 0.6; a missing prediction is unscored, never quiet; a wrong shape is refused; set-aside and reserved cases are dropped; the set's SHA256SUMS is checked.

Claim label: Community report (the set and its labels); Model output (every score).

## Commands and options

### `python -m kit.ink3dhardneg boxes`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the unpacked `hard-negatives-v1` folder |
| `--edge` | `256` | box edge, voxels |
| `--margin-mm` | `3.0` | the reserved-region margin |
| `--out` | none | write the boxes as a manifest ([ink3dreserve](ink3dreserve.md) `check-manifest` reads it) |
| `--json` | off | print it |

### `python -m kit.ink3dhardneg cut`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the set |
| `out` | required | folder for `CASE.npy` CT boxes (uint8) |
| `--edge` | `256` | box edge |

### `python -m kit.ink3dhardneg score`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the set |
| `preds` | required | folder of `CASE.npy` predictions over each box |
| `--edge` | `256` | box edge |
| `--half` | `2.0` | slab half thickness, voxels |
| `--out` | none | the JSON record |
| `--json` | off | print it |

### `python -m kit.ink3dhardneg baseline`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the set |
| `--out` | none | the JSON record |
| `--json` | off | print it |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `load_cases(root)` | list of case dicts (`_dir` added) | `HardNegError` when none | |
| `check_sums(root)` | files checked | `HardNegError` on a mismatch | SHA256SUMS in ROOT or its parent |
| `volume_id(case)` | the 14-digit volume id | `HardNegError` | |
| `boxes(root, edge=256, margin_mm=3.0)` | `(kept, dropped)` | | |
| `case_mesh_and_mark(case)` | `(xyz, valid, mark, crop, px_per_node)` | | the mark on the mesh's render grid |
| `mark_auc(pred, origin, case, half=2.0, step=0.5)` | `{mark_auc, mark_px, rest_px, mark_cover}` | `kit.ink3dcrop.CropError` on Inf | |
| `summarize(rows, fire=0.7)` | the summary | | |
| `score(root, preds, edge=256, half=2.0)` | the record | `HardNegError` on a wrong shape | |
| `baseline(root)` | the record from the shipped Reader v3 maps | | |
| `cut(root, out, edge=256)` | the case ids written | network errors | |
| `main(argv=None)` | exit code | | the command line |

## Inputs

The unpacked set (`hard-negatives-v1/<case>/case.json`, `mark.tif`, `surface.tifxyz/`, `v3_f.tif`, `v3_r.tif`). Predictions: one `.npy` per kept case, shape (256, 256, 256) in z, y, x, over the box `boxes` names (its `z`, `y`, `x` ranges are level-0 voxels of the case's volume); NaN marks no prediction.

## Outputs

`score` and `baseline` records: `cases[]` (id, kind, split, cause, volume, origin, `mark_auc`, `mark_px`, `rest_px`, `mark_cover`), `dropped[]`, and `summary` with `all`, `by_split`, `by_cause` (each: `negatives`, `positives`, `false_alarm_rate`, `hit_rate`, `mean_mark_auc_neg`, `mean_mark_auc_pos`, `separation_auc`) and `unscored`.

| Exit code | Meaning |
| --- | --- |
| `0` | done |
| `2` | refused input (no cases, a wrong prediction shape, a bad checksum) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `ink3dhardneg: ROOT: no */case.json; unpack hard-negatives-v1.tar and pass its folder` | The tar is not unpacked, or ROOT is its parent | Pass the `hard-negatives-v1` folder |
| `ink3dhardneg: PATH: shape ..., want (256, 256, 256)` | A prediction over a different box | Predict over the box `boxes` names |
| `ink3dhardneg: CASE: no volume id in ...` | A case.json without a volume path | Report it to the set's authors; the case is unusable |
| `no SHA256SUMS in ... or its parent; download it with the set`, `PATH: listed in SHA256SUMS but missing`, `PATH: SHA-256 differs from SHA256SUMS` | `check_sums` found a missing or changed file | Download the set again |
| `unscored: N cases` | Predictions missing for N kept cases | Predict every kept case |

## How it works

For each case the box origin is the mark centre (`mark_centre_xyz_voxel`, x y z) minus half the edge. The case's mesh nodes are 20 render pixels apart (`render_px_per_node`); render pixel (Y, X) is node (Y / 20 - r0, X / 20 - c0) of the shipped node window (checked on all 71 cases: the mark centre maps to its voxel within 0.05 voxels). The mark and the crop are drawn on that render grid; the prediction is read with `kit.ink3dcrop`'s reader at -2 to 2 voxels along the normals (step 0.5) and reduced by max; mark_auc compares pixels inside the mark with the rest of the crop, where read. `FIRE` is 0.7.

## Cost and time

`score` 22 s for 68 cases on a 4-core cloud container; `cut` downloads about 1.1 GB (measured 2026-12-01).

## Results

Null model, the CT itself (2026-12-01): separation AUC 0.567, no case fires. Reader v3's own 2D maps: every case fires (by selection), separation AUC 0.599. Model output.

## For agents

- **Command:** `python -m kit.ink3dhardneg score ROOT PREDS --json`
- **Parse:** `summary.all.false_alarm_rate`, `hit_rate`, `separation_auc`; `summary.by_cause`; `summary.unscored`.
- **Rerun:** safe; `cut` keeps boxes already written.
- **Success:** exit 0, `unscored` empty.
- **Not a pass:** a low false-alarm rate with a hit rate near 0 (a model that marks nothing); a model trained on these cases.
- **Go-ahead:** Nothing.
- **Never:** call a fired negative ink, or a positive's mark a reading; train on the set and report its score.

## Tests

`python -m unittest tests.test_ink3dhardneg`: planted cases on and off the mark, box placement, dropping set-aside and reserved cases, missing and wrong-shape predictions, the shipped-map baseline and the checksum check. The real set is not in the tests.

## History

- 2026-12-01: first version (`460c687`).

## Related

- [ink3dcrop](ink3dcrop.md): scores a prediction on labeled crops, with depth and sheet controls.
- [ink3dreserve](ink3dreserve.md): the reserved-region check on every box.
