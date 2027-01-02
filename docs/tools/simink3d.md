# simink3d: the ScrollSim 3D ink benchmark

A fixed set of synthetic scroll crops with exact voxel-level ink and sheet truth, a scorer whose controls can fail, and published baseline scores, so 3D ink methods can be compared where the right answer is known.

| Field | Value |
| --- | --- |
| Id | `simink3d` |
| Status | Experimental |
| Kind | kit module |
| Area | Ink maps and models |
| Run | `python -m kit.simink3d make`, `verify`, `baseline`, `score`, `controls`, `board`; library `from kit import simink3d` |
| Code | `kit/simink3d.py` |
| Tests | `tests/test_simink3d.py` |
| Needs | Python 3.10 or newer, numpy, scipy. No scroll data, no network |
| Runs on | CPU. The test set (9 crops of 256 x 256 x 256, 2 of 256 x 512 x 512): about 2.5 minutes on 4 workers of an M5 Pro, 1.3 GB on disk. Scoring one method: about 1 to 2 minutes (measured 1 Dec 2026) |
| Network | None |
| Writes | `make OUT`: `OUT/<crop>/ct.npy`, `OUT/<crop>/truth/ink.npy`, `truth/labels.npy`, `truth/classes.npy`, `OUT/<crop>/crop.json`, `OUT/manifest.json`. `baseline`: one `.npy` per crop in the folder named. `score --out`: one result JSON. `board`: the table in `docs/benchmarks/scrollsim-ink3d/README.md` |
| Go-ahead | Not needed |
| Released | ScrollSim 3.1 in the Scrolls kit (1 Dec 2026) |
| Checked | 2026-12-01 against commit `65cfd8c` (7 tests pass; the test set made twice gives the same bytes) |

## What it does

Every crop comes from [scrollsim2](scrollsim2.md) with its ink writer on: rows of Greek-capital-like strokes on the recto face of a rolled, pressed and crushed sheet, as a thin deposit on the face plus a zone inside it where the density changes. ScrollSim knows exactly which voxels the ink reaches and which winding every sheet voxel belongs to, so a 3D ink map can be scored voxel by voxel.

The crops follow the prize's crop format: 256 x 256 x 256 voxels at 9 um, plus two larger 256 x 512 x 512 volumes. Three tiers set how strongly the ink changes the density: easy (`ink_rho` 0.25), medium (0.12) and hard (0.05). Each crop is placed where its scroll's surface holds the most ink.

**Known fault in the layout.** These crops were cut from rolls in which the sheet's radius jumps at one angle, where one turn joins the next, so every winding breaks along one line from the scroll's center. The jump differs by crop, from almost nothing to about 9 voxels. ScrollSim's default layout has had no such jump since 26 December 2026, but this benchmark keeps the old one (`seam_fix` 0) so that the published crops, manifest and scores still match. A model trained on the train split sees the same jump.

Nothing in a crop comes from a real scan. The geometry, textures, scan model and glyphs are procedural and set in the module (`SCAN`, `INK`, `TIERS`, `SPEC`). `check_spec` refuses a texture library, a scan preset, phase-contrast settings, font glyphs or any parameter outside the benchmark's list, by reading the values. The scrollsim2 scan presets are not used: the synchrotron preset takes its beam settings from a published scan of a real scroll.

Each voxel of a crop gets a class (`truth/classes.npy`):

| Class | Meaning |
| --- | --- |
| 0 | not sheet (gap or air) |
| 1 | ink |
| 2 | the same sheet as the nearest ink, within 4 voxels of it, not ink |
| 3 | another sheet within 16 voxels of ink: one sheet away |
| 4 | sheet elsewhere |

An ink voxel's sheet is its nearest labeled voxel's. The class map is computed in z slabs with a halo; a test checks it equals the whole-box result.

## When to use it

- You build a 3D ink model (on CT around a surface, or in the volume) and want a score where the truth is exact, with controls that show whether the map follows the ink or just the sheet.
- You want to know whether a method puts ink on the right sheet (one sheet away) and on the right face (same sheet near ink).

Do not use it:

- As evidence about a real scroll. A score here ranks methods on this simulator. ScrollSim's look is not calibrated against real CT ([scrollsim2](scrollsim2.md), "Realism: in progress"), so a high score does not mean a method finds ink in real scans, and a real ink map is model output, not a reading.
- To train on the test crops. The truth is public and reproducible, so a score is only as honest as its training data. Train on the train split (`make --split train`), whose seeds never overlap the test seeds.

## Quick start

```bash
python -m kit.simink3d make bench --workers 4              # about 2.5 minutes on 4 cores, 1.3 GB
python -m kit.simink3d verify bench                         # every crop against the published manifest
python -m kit.simink3d controls bench                       # the scorer's own checks
python -m kit.simink3d baseline bench zcontrast pred        # or put your maps in pred/<crop id>.npy
python -m kit.simink3d score bench pred --method "my model" --author me --out my-result.json
```

`verify` prints `"ok": true` and `exact` for each crop when the bytes match the published hashes (`close` when only platform rounding differs: truth counts within 0.1 percent, CT mean within 0.05 gray levels). `score` prints the summary; the result JSON holds every crop's scores.

Compare the summary with the published baselines in [docs/benchmarks/scrollsim-ink3d](../benchmarks/scrollsim-ink3d/README.md). This repository does not take submissions; `board` builds the same table from a results folder of your own.

## Checks and controls

- **Scorer controls** (`controls`, each able to fail): the truth map itself must score exactly 1 on every AUC; a map that is 1 on every sheet voxel must score 0.5 (within 0.01) at the sheet; a map that is 1 only on other sheets near ink must score under 0.2 one sheet away. All pass on the published test set.
- **Depth control** (in every score): the same map moved 4 voxels (about half a sheet) outward and inward from the scroll's axis, scored again at the sheet. `depth_drop` is the AUC lost. A map that follows the ink loses; one that follows something else does not. On a tiny hand-built case the exact map loses more than 0.2 (test).
- **Determinism:** the same crop made twice gives the same bytes (test, and the full test set across runs). `verify` checks a local set against the published hashes.
- **Refusals before scoring:** a missing map, a wrong shape, a non-numeric dtype, or any NaN or Inf.

Claim label: Model output (scores of maps on synthetic data).

## Commands and options

### `python -m kit.simink3d make`

```text
usage: python -m kit.simink3d make [-h] [--split {test,train}] [--count COUNT] [--only [ONLY ...]] [--workers WORKERS] out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | | output folder; crops already complete there are kept |
| `--split` | `test` | `test` (the fixed test set) or `train` (seeds 50000 and up, tiers in turn) |
| `--count` | `none` | how many train crops (12 when not given) |
| `--only` | `none` | crop ids to make |
| `--workers` | `1` | crops rendered in parallel (forked processes) |

### `python -m kit.simink3d verify`

`verify OUT`: each crop's hashes and counts against `docs/benchmarks/scrollsim-ink3d/manifest.json`. Exit 0 with `"ok": true` when every crop is `exact` or `close`, else 1.

### `python -m kit.simink3d baseline`

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | | the test set folder |
| `name` | | `sheet`, `ct`, `contrast` or `zcontrast` |
| `pred` | | the folder to write `<crop id>.npy` maps into |

None of the baselines uses any truth.

### `python -m kit.simink3d score`

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | | the test set folder |
| `pred` | | the folder of maps, `<crop id>.npy` or `<crop id>.npz` with array `ink` |
| `--method` | | the method's name in the result (required) |
| `--author` | `""` | who made it |
| `--url` | `""` | a link to the method |
| `--notes` | `""` | one line on settings or training data |
| `--out` | `none` | write the full result JSON there (else print it) |

### `python -m kit.simink3d controls`

`controls OUT`: the scorer's checks on the first three crops; exit 1 when one fails.

### `python -m kit.simink3d board`

| Option | Default | Meaning |
| --- | --- | --- |
| `--results` | `none` | the results folder (`docs/benchmarks/scrollsim-ink3d/results/`) |
| `--readme` | `none` | the README whose board to rewrite (`docs/benchmarks/scrollsim-ink3d/README.md`) |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `BenchError` | | | every refusal (a `ValueError`) |
| `crops(split='test', count=None)` | list of dicts | `BenchError` on an unknown split | id, seed, tier, scroll shape, crop size |
| `params(crop)` | dict | `BenchError` from `check_spec` | the scrollsim2 parameters of a crop's scroll |
| `check_spec(p)` | P | `BenchError` | refuses library, scan preset, phase, font glyphs, unknown keys |
| `sha256_array(a)` | str | | hash of dtype, shape and bytes |
| `place(sc, size)` | (y0, x0) | `BenchError` when the scroll has no ink | the crop box with the most inked surface vertices |
| `class_map(ink, labels)` | uint8 array | | the classes above |
| `render_crop(crop, progress=None)` | (ct, ink, labels, classes, record) | | one crop |
| `make(out, split='test', count=None, only=None, workers=1, progress=print)` | manifest dict | `BenchError` on an unknown crop id | |
| `published_manifest()` | dict or None | | the manifest in `docs/benchmarks/scrollsim-ink3d/` |
| `verify(out, reference=None)` | dict | `BenchError` with no manifest | exact, close, different or missing per crop |
| `auc(pos, neg)` | float or None | | Mann-Whitney over average ranks, ties count half |
| `load_pred(pred_dir, cid, shape)` | float32 array | `BenchError` | the refusals above |
| `radial_shift(pred, axis_xy, s)` | array | | the map moved S voxels from the axis |
| `score_crop(pred, cls, ink, axis_xy)` | dict | | one crop's scores |
| `score(out, pred_dir, method, author='', url='', notes='', progress=print)` | result dict | `BenchError` | every test crop |
| `control_maps(cls, ink)` | dict of arrays | | oracle, sheet, wrong_sheet |
| `controls(out, ids=None)` | dict | | the scorer's checks |
| `baseline(out, name, pred_dir)` | dict | `BenchError` on an unknown name | |
| `board_rows(results_dir=None)`, `board_table(rows)`, `board(results_dir=None, readme=None)` | | `BenchError` for a result of another benchmark or a README without markers | the results table, for local use |
| `code_sha256()` | str | | this module's hash, written into every result |
| `main(argv=None)` | exit code | | the command line |

Constants: `BENCH`, `EDGE`, `NEAR_SAME`, `NEAR_OTHER`, `SHIFT`, `MARK_MIN`, `MARK_FPR`, `CLASSES`, `SCAN`, `INK`, `TIERS`, `SPEC`, `METRICS`, `BASELINES`.

## Inputs

None for `make`: everything comes from the seeds and settings in the module. For `score`, one map per crop in the crop's shape, any real dtype, higher meaning more likely ink.

## Outputs

A result JSON: `benchmark`, `method`, `author`, `url`, `notes`, `scored`, `scorer_sha256`, `truth` (`exact`, `close` or `unverified` against the published manifest), `summary` and `crops`. The summary is the mean over the nine 256^3 crops of:

| Score | Meaning |
| --- | --- |
| `at_sheet_auc` | ink voxels against every non-ink sheet voxel (classes 2 to 4): the main score |
| `same_sheet_auc` | ink against the same sheet within 4 voxels: does the map sit on the inked face, not the whole sheet |
| `other_sheet_auc` | ink against other sheets within 16 voxels: does the map put ink on the right sheet |
| `marks_found` | share of ink marks (26-connected pieces of 50 voxels or more) with half their voxels above the map's 95th percentile over non-ink sheet voxels |
| `depth_drop` | `at_sheet_auc` minus its mean with the map moved 4 voxels in and out |

plus `by_tier` (at-sheet AUC per tier) and `large_at_sheet_auc` (the two larger volumes).

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `parameters outside the benchmark's list: ...` | a crop's settings were edited | use the module's settings |
| `a texture library is refused: the benchmark is procedural only` | `library` set | leave it empty |
| `a scan preset is refused: the benchmark sets its own scan model` | `scan` set | leave it empty |
| `phase contrast settings are refused` | `phase_mm` above 0 | leave it 0 |
| `glyphs must be procedural strokes, so every machine draws the same letters` | font glyphs asked for | keep `strokes` |
| `unknown split ...: test or train` | another split name | use test or train |
| `unknown crop id in ...` | `--only` names a crop not in the split | use the ids in `SPEC` |
| `no ink on this scroll's surface` | settings that leave the surface blank | use the module's settings |
| `no published manifest to verify against` | run from an install without the docs folder | run from a clone |
| `no prediction for CROP in DIR (CROP.npy or CROP.npz)` | a crop's map is missing | write one map per crop |
| `...: prediction shape ..., crop shape ...` | wrong shape | match the crop |
| `...: prediction dtype ... is not numeric` | a string or object array | save numbers |
| `...: prediction has NaN or Inf; refused before scoring` | non-finite values | fix the map |
| `...npz has no array 'ink'` | an npz without the key | save it as `ink` |
| `score runs on the test split` | `score` on a train folder | score the test set |
| `unknown baseline NAME: sheet, ct, contrast, zcontrast` | another name | use one of those |
| `simink3d: REASON` on stderr, exit 2 | any refusal below, printed by the command line | read the reason |
| `...: benchmark ..., not scrollsim-ink3d-v1` | a result of another benchmark in the results folder | remove it |
| `... has no board markers` | the README lost its board markers | restore them |

## How it works

- **Scrolls.** One kit.scrollsim2 scroll per crop (256 x 640 x 640, or 256 x 768 x 768 for the larger ones), its own seed, the module's ink and scan settings, `supersample` 1, `voxel_um` 9. Noise is filtered back-projection's ramp (`ramp_nps(3.0, 0.5)`, written out as numbers), with no phase contrast, rings, slabs or texture library.
- **Placement.** The scroll's center surface is drawn at 4-voxel steps; the crop is the box, on a 32-voxel grid, holding the most inked surface vertices, at the scroll's full height.
- **Rendering.** `scan_block` renders 256^3 blocks with a halo, so a larger crop is exactly the same as one big block.
- **Classes.** Two distance transforms per z slab: the nearest labeled voxel gives each ink voxel its sheet, the nearest ink voxel gives every other voxel its distance to ink and that ink's sheet.
- **Scores.** AUC as Mann-Whitney U over average ranks, so ties count half (the sheet-everywhere map scores exactly 0.5). The depth control resamples each z slice of the map along the direction from the scroll's axis (stored per z in `crop.json`).

Interpretation, not a measurement: the ink sits on the recto face, where the sheet's gray value falls off, so in these crops ink voxels are on average darker than the rest of the sheet even though the ink raises the density. With the no-ink twin of one easy crop the ink raised the CT by about 11 gray levels at ink voxels, against a spread of about 21 across the sheet (1 Dec 2026). A threshold on the CT therefore scores under 0.5, and a method has to use where a voxel sits on its sheet.

## Cost and time

M5 Pro, 4 workers, 1 Dec 2026: one 256^3 crop 23 s alone (38 to 42 s when four render at once), each larger volume about 100 s, the whole test set about 2.5 minutes, 1.3 GB as `.npy`. Scoring: about 1 to 2 minutes a method, most of it in the depth control.

## Results

Synthetic data, 1 Dec 2026, the published test set, Model output. The same table is in [docs/benchmarks/scrollsim-ink3d](../benchmarks/scrollsim-ink3d/README.md).

| Baseline | At sheet AUC | Same sheet | One sheet away | Marks found | Depth drop | Easy, medium, hard |
| --- | --- | --- | --- | --- | --- | --- |
| zcontrast | 0.603 | 0.594 | 0.602 | 0.018 | 0.073 | 0.623, 0.599, 0.587 |
| contrast | 0.462 | 0.462 | 0.456 | 0.005 | -0.013 | 0.477, 0.464, 0.445 |
| sheet | 0.437 | 0.413 | 0.440 | 0.000 | -0.131 | 0.454, 0.431, 0.425 |
| ct | 0.423 | 0.383 | 0.431 | 0.069 | -0.154 | 0.443, 0.423, 0.404 |

- Only zcontrast (the CT minus its own blur along the scroll axis, where sheets change slowly and letters do not) beats 0.5, and it falls with the tier as it should.
- No learned 3D ink model has been scored here.

## For agents

- **Command:** `python -m kit.simink3d make OUT --workers 4`, then `verify OUT`, `controls OUT`, `score OUT PRED --method NAME --out R.json`.
- **Parse:** each prints one JSON line; `verify` and `controls` exit 1 when not ok, any refusal exits 2 with `simink3d: ` and the reason on stderr.
- **Rerun:** `make` keeps crops already complete; delete a crop's folder to remake it.
- **Success:** `verify` and `controls` print `"ok": true`; `score` prints a summary with every AUC finite.
- **Not a pass:** `truth` other than `exact` or `close` in a result, a control that fails, or a score on crops that do not match the manifest.
- **Go-ahead:** none needed; results stay with whoever runs them (this repository does not take submissions).
- **Never:** train on test seeds, or report a score here as evidence about a real scroll.

## Tests

`python -m unittest tests.test_simink3d -v` (7 tests, about 5 s): spec refusals by value; fixed crop list with test and train seeds apart; AUC on known values and ties; the class map on a hand-built case and its slab equality; scores of the control maps, the depth control and the refusals; the board's sort and refusals; a small crop rendered twice to the same bytes, scored, and verified exact, close and different.

## History

- 2027-01-01: the page and the benchmark's README name the jump in the old layout (on top of `5a03ead`).
- 2026-12-26: on `d9ff198`: `seam_fix` is pinned to 0, so the published crops, manifest and scores stand although ScrollSim's default layout changed.
- 2026-12-01: first release (ScrollSim 3.1, `65cfd8c`): 9 test crops of 256^3 and 2 of 256 x 512 x 512 at 9 um in three tiers, train split, scorer with controls, four baselines, the board.
- 2026-12-01: published baselines only (`c061cbd`): no submissions; `board` stays for building the same table locally.

## Related

- [scrollsim2](scrollsim2.md): the simulator and its ink writer.
- [simcritic](simcritic.md): how far ScrollSim's look is from real CT.
- [auc](auc.md): scoring real ink maps on real published labels, where claims about real scrolls come from.
