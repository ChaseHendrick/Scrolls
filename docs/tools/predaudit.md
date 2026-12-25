# predaudit: check a surface prediction without labels

`python3 -m kit.predaudit run` compares a surface prediction with its own scan on random blocks: is it on the bright sheets, does it form sheets, and are there blocks with sheets in the scan but no prediction. It needs no labels and answers PASS, FAIL or VOID.

| Field | Value |
| --- | --- |
| Id | `predaudit` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python3 -m kit.predaudit run`, `from kit import predaudit` |
| Code | `kit/predaudit.py` |
| Tests | `tests/test_predaudit.py` |
| Needs | Python 3.10 or newer, numpy; numcodecs for zarrs compressed with blosc, zstd or lz4 |
| Runs on | Any CPU |
| Network | None for local zarrs; anonymous reads for https locations |
| Writes | Nothing by default (prints the full record). `--out FILE`: writes it there and prints only the verdict. An existing file is refused without `--overwrite`, and an input file always |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-26 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

You have a scan and a surface prediction for it, but no labeled segment to score the prediction against. This tool draws blocks from the scan with a fixed seed and asks five things of the prediction in them:

| Check | Question | A block passes when |
| --- | --- | --- |
| C1 contrast | Are predicted voxels brighter than the others? | the AUC is at least 0.55, and at least 0.05 above the same AUC for another block's prediction laid on this block |
| C2 seating | Does the prediction sit on the sheets, not between them? | the AUC is at least 0.02 above the mean for the prediction moved half a sheet spacing each way |
| C3 continuity | Does it form sheets, not crumbs? | at least half of the predicted voxels lie in pieces as large as a quarter-block square of sheet |
| C4 garbage | Is a block a solid slab or filled? | it is neither; at most 1 block in all may be |
| C5 coverage | Does the scan show sheets where nothing is predicted? | counted over all blocks; at most 2 such blocks |

AUC here is the chance that a random predicted voxel is brighter than a random other voxel inside the scroll: 0.5 is no better than chance.

C1 to C3 pass when 3 of 4 blocks that could be judged pass. A check with fewer than 8 such blocks is VOID, which means it cannot tell. The whole audit is PASS only when every check passes, FAIL when any fails, else VOID.

A PASS says that the prediction behaves like sheets on those blocks. It does not say that a sheet is in the right place, that two sheets are not joined, or that a tracer will do well on it. It reads no ink.

## When to use it

- Before you spend time tracing on a prediction for a scan that has no labels.
- To compare two predictions of one scan with the same seed, block by block.

Do not use it:

- When you have labeled cubes: [cubescore](cubescore.md) measures against them.
- On the scan itself, or on a prediction for another scan or scale: the two pyramids must have the same shape.

## Quick start

```bash
python3 -m kit.predaudit run SCAN.zarr PREDICTION.zarr --out AUDIT.json
echo "exit $?"
```

- `SCAN.zarr`: the scan, a zarr pyramid or array of uint8, as a folder or an https address.
- `PREDICTION.zarr`: the surface prediction for it, uint8 with 255 for certain, of the same shape.
- `AUDIT.json`: where the full record goes. The verdict is printed.

On a made-up scan of 256 x 256 x 256 voxels with tilted sheets 16 voxels apart, and a prediction on those sheets, `--block 128 --n 8 --pitch-max 32` ended with `"overall": "PASS"` and exit 0 (2026-12-25). The same prediction moved into the gaps gave `"overall": "FAIL"` and exit 1: no block passed C1 or C2.

## Checks and controls

Two controls come from the data itself. C1 lays the next block's prediction on this block, moved out of step with this block's sheets, since evenly spaced sheets can line up by chance. C2 moves the block's own prediction half a sheet spacing to each side.

The tests plant faults with a known answer: a prediction in the gaps, one that ignores the sheets, crumbs, solid and filled blocks, an empty prediction, a scan without sheets, and too few blocks. None passes.

On the made-up scan above the real prediction had an AUC of 0.86 in every block, against 0.45 to 0.56 for the moved control. With `--swap next`, which does not move the other block's prediction, one of the 8 blocks had a control of 0.86 as well: the sheets had lined up.

**What it cannot see:**

- Missing sheets in a block that has some prediction. C5 finds only blocks with sheets and next to no prediction, so a prediction without every second wrap can pass all five checks.
- A prediction that follows sheets well but joins neighbors, skips a wrap, or sits on the wrong side of a sheet.
- Blocks with little prediction are VOID for C1 to C4; they count only in C5, and only when the scan shows sheets there.
- A prediction that is only the scan again. An exact copy is refused, but a copy with changed values, or a plain brightness cut of the scan, can pass.
- Chunks missing from a zarr read as empty. The record counts them under `reads`.

The thresholds were not tuned on real predictions, and this version was not tried on real scroll data.

Claim label: Model output (the verdict describes a prediction under a fixed rule).

## Commands and options

### `python3 -m kit.predaudit run`

```
usage: python3 -m kit.predaudit run [-h] [--level LEVEL] [--n N] [--seed SEED]
                                    [--max-tries MAX_TRIES]
                                    [--threshold THRESHOLD] [--block BLOCK]
                                    [--pitch-max PITCH_MAX]
                                    [--swap {dephased,next}]
                                    [--workers WORKERS] [--out OUT]
                                    [--overwrite]
                                    scan prediction
```

| Option | Default | Meaning |
| --- | --- | --- |
| `scan` | required | The scan: a zarr array or pyramid, folder or https address, uint8 |
| `prediction` | required | The surface prediction for that scan, uint8, with the same shape at `--level` |
| `--level LEVEL` | `0` | Pyramid level to audit, in both |
| `--n N` | `12` | Blocks to draw. A check needs 8 that it can judge |
| `--seed SEED` | `0` | Seed of the draw and of the control's shift |
| `--max-tries MAX_TRIES` | `200` | Corners tried before it stops with fewer blocks |
| `--threshold THRESHOLD` | `128` | A voxel counts as predicted at this value or above, 1 to 255 |
| `--block BLOCK` | `256` | Block side in voxels at the audited level |
| `--pitch-max PITCH_MAX` | `64` | Largest sheet spacing looked for, in voxels |
| `--swap SWAP` | `dephased` | C1's control: `dephased` moves the other block's prediction out of step with the sheets; `next` lays it on unmoved |
| `--workers WORKERS` | `8` | Threads for reading |
| `--out OUT` | none | Write the full record here as JSON, and print only the verdict |
| `--overwrite` | off | Replace an existing `--out` file |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `AuditError()` | An exception | Nothing | A `ValueError`: an input or a setting the audit cannot judge |
| `core_slices(shape, margin)` | Three slices | `AuditError` | The block without `margin` voxels on every side |
| `moved(a, vec)` | An array of the same shape | Nothing | `a` with its content moved by the integer vector `vec` (z, y, x); vacated voxels are 0 (False). |
| `auc_u8(fg, bg)` | float or None | Nothing | Chance that a uint8 value of `fg` is above one of `bg`, ties counting half. None when either is empty |
| `auc_on(ct, mask, inside)` | float or None | Nothing | `auc_u8` of the CT on the mask against the rest, both inside the scroll |
| `pooled(ct, b)` | float32 array | Nothing | Mean over cubes of `b` voxels a side; a remainder at the far edge is dropped |
| `block_normal(ct, sigma=RULE['sigma'], margin=RULE['margin'])` | (unit normal in z, y, x, or None; coherence; eigenvalues) | Nothing | The direction in which the CT changes most |
| `sheet_pitch(ct, normal, kmax=RULE['pitch_range'][1], rise=RULE['pitch_rise'])` | (spacing in voxels or None, curve) | Nothing | From how well the CT matches itself when moved along the normal |
| `continuity(mask, extent=RULE['span_extent'])` | dict | Nothing | Voxels, pieces and the shares under Outputs |
| `garbage(mask)` | dict | Nothing | The kept fields of [meshqa](meshqa.md)'s `pred_reject` |
| `audit_block(ct, pred, rule=RULE)` | dict | `AuditError` | Every number of one block except the swap control |
| `swap_phase_vectors(normal, pitch, phases, rng)` | List of whole-voxel moves | Nothing | Integer (z, y, x) moves for the dephased swap: phases offsets along `normal`, the first at half the pitch plus a random shift, the rest evenly apart; every move stays under half the pitch |
| `swap_control(blocks, cts, masks, rule=RULE, seed=0)` | The blocks, with `contrast` completed | `AuditError` | Lays the next valid block's prediction on each block |
| `judge(blocks, rule=RULE)` | dict with `checks` and `overall` | Nothing | Per-check verdicts and the overall one: PASS only when every check passes, VOID when any is VOID and none fails, else FAIL |
| `draw_corner(rng, shape, block, align)` | [z, y, x] | Nothing | A random block corner on the grid |
| `run(scan, prediction, level=0, n=RULE['blocks'], seed=0, max_tries=200, threshold=None, rule=None, workers=8, log=None)` | The record under Outputs | `AuditError`, `kit.vc3d_audit.AuditError`, `kit.vc3d_region.RegionError`, `OSError` | `rule` overrides keys of `RULE`; `log` is called with progress lines |
| `main(argv=None)` | Exit code | `SystemExit` on a usage error | What `python3 -m kit.predaudit` runs |

## Inputs

- **Scan:** a zarr array or multiscale pyramid, v2 or v3, uint8, in z, y, x order. Voxels at 0 count as outside the scroll.
- **Prediction:** the same, for the same scan at the same voxel size. uint8 where 128 means a probability of one half. Other types are refused, since the threshold is written on uint8.

Both pyramids must have the audited level with the same shape there, and each side must be at least one block long.

## Outputs

Progress goes to stderr. With `--out` the full record goes to that file and the verdict to stdout; without it the full record goes to stdout. The verdict, as JSON:

| Field | Type | Meaning |
| --- | --- | --- |
| `checks` | list | One object per check: `check`, `verdict`, `why` and its counts |
| `overall` | str | `PASS`, `FAIL` or `VOID` |

The full record:

| Field | Type | Meaning |
| --- | --- | --- |
| `tool`, `rule`, `seed`, `level` | | What ran, with every threshold |
| `scan`, `prediction`, `shape_zyx`, `coarse_level` | | The inputs |
| `draws` | list | Each corner tried and why it was taken or not |
| `blocks` | list | One object per block, below |
| `verdict` | object | `checks` and `overall` |
| `seconds`, `reads` | | Time, chunks read and chunks missing |
| `note` | str | What the record is |

Fields of a block:

| Field | Type | Meaning |
| --- | --- | --- |
| `corner_zyx` | list | Its first voxel at the audited level |
| `inside_fraction`, `pred_fraction` | float | Shares of the block inside the scroll, and predicted |
| `normal_zyx`, `coherence`, `pitch`, `sheets_in_ct` | | The sheets found in the CT |
| `void` | bool | True when the block has too little or too much prediction to be judged in C1 to C3 |
| `contrast` | object | C1: `auc`, `pass` and the control under `swap` |
| `seat` | object | C2: the AUCs, `delta` and `pass` |
| `continuity`, `garbage` | object | C3 and C4 |

| Exit code | Meaning |
| --- | --- |
| `0` | PASS |
| `1` | FAIL: at least one check failed |
| `2` | Bad input or a usage error; the reason is on stderr |
| `3` | VOID: no check failed, but at least one could not tell |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `block...is too small for a...voxel margin` | The block has no inside left after its margin | Use a larger `--block`, or a smaller `--pitch-max` |
| `CT is...; the audit reads uint8 scans` | The scan is uint16 or float | Convert it to uint8 first |
| `the prediction is...; the audit reads uint8 predictions` | The prediction is uint16 or 0 to 1 float | Write it as uint8, 255 for certain |
| `prediction...and CT...differ in shape` | The two arrays are not on one grid | Give the prediction made for this scan and level |
| `the prediction holds the scan's own values; give the surface prediction, not the scan` | The prediction argument holds the scan | Give the prediction |
| `swap_mode...is not next or dephased` | A `rule` with another control name | Use `dephased` or `next` |
| `the largest pitch must be above...voxels, not...` | `--pitch-max` is below the smallest spacing looked for | Give a larger one |
| `the scan and the prediction are the same location; the audit needs a surface prediction` | One path was given twice | Give the prediction as the second argument |
| `level...is not in both pyramids (...and...levels)` | One pyramid has fewer levels | Use a level that both have |
| `scan level...has shape...; the audit reads 3D arrays (z, y, x)` | The array has other axes, such as a channel | Give a 3D array |
| `scan level...is...and the prediction's is...` | The two arrays are not on one grid | Give the prediction made for this scan and level |
| `scan level...is..., smaller than a block of...voxels a side` | The volume is too small | Use a smaller `--block` |
| `kit predaudit:...:...` | Any refusal or read error; the reason follows | See the other rows |
| `kit predaudit needs numpy` | numpy is not installed | `python -m pip install numpy` |
| `...; the audit reads uint8 predictions` | The prediction has a type with no known scale | Write it as uint8, 255 for certain |
| `NAME must be a whole number from A to B, not V`, `NAME must be a whole number from A up, not V` | A setting is out of range | Give a whole number in the range |
| `overall` is `VOID` | Too few blocks could be judged: `why` says how many | Raise `--n` and `--max-tries`. If the scan shows no clear sheets at this level, no setting helps |
| `FILE: exists; pass --overwrite to replace it` | The output file is already there | Add `--overwrite`, or give another path |
| `FILE: an output may not replace a file of the input` | An output names a file of the input, by any name or link. `--overwrite` does not change this | Give another path |
| `FILE: is a folder, not a file to write`, `FILE: is a link; give the file itself`, `FILE: its folder does not exist` | The output path cannot be written | Give a file name in a folder that exists |

## How it works

1. Corners are drawn on a grid of 128 voxels with the seed. A block is taken when at least 90 % of it is above 0 in the scan, first on a coarse level and then at the audited one. The prediction is not read before the blocks are fixed.
2. 32 voxels at each side are left out of the brightness checks.
3. The sheets' direction is the main direction in which the smoothed CT changes. Their spacing is the first clear peak in how well the CT matches itself when moved along that direction. A block with no clear direction or spacing is not judged in C2.
4. C1's control averages the AUC over four positions a quarter of a spacing apart, after a first move of half a spacing plus a random shift.
5. Pieces are joined through faces and counted by [meshqa](meshqa.md)'s labeling.

A block with less than 0.2 % or more than 60 % predicted is VOID for C1 to C3. All thresholds are in `RULE`, and the record holds the ones used.

## Cost and time

8 blocks of 128 voxels from a local made-up scan took 7 to 8 s on a cloud container with 4 CPU cores (Linux), 2026-12-25. The default 12 blocks of 256 voxels were not timed; each reads 16.8 million voxels of the scan and as many of the prediction.

## For agents

- **Command:** `python3 -m kit.predaudit run SCAN PREDICTION --out AUDIT.json`.
- **Parse:** `overall` and `checks[].why` from stdout, `blocks` from the `--out` file. Without `--out`, stdout holds the full record, with these under `verdict`.
- **Rerun:** the same seed draws the same blocks. `--out` refuses an existing file unless `--overwrite` is given.
- **Success:** exit 0. Exit 1 and 3 are valid answers, not crashes.
- **Not a pass:** exit 3. Do not lower `valid_min` to get one.
- **Go-ahead:** none for the audit. For a scroll on a prize list, follow hard rule 1 in [AGENTS.md](../../AGENTS.md) before you post a result.
- **Never:** call a PASS a proof that the surface is right.

## Tests

```bash
python -m unittest tests.test_predaudit -v
```

27 tests on made-up sheets, no network, about 35 s: each check with a planted fault, both controls, empty, filled and void blocks, wrong types and shapes, the output rules and the exit codes.

## History

- 2026-12-26: first version on public `main` (added after `284f5ad2`).

## Related

- [cubescore](cubescore.md): the same question with labels.
- [meshqa](meshqa.md): `predcubes` looks for solid and empty cubes in a prediction; `support` compares a trace with it.
- [mapscale](mapscale.md): why a prediction that is not uint8 is refused.
- [traceqa](traceqa.md): checks a trace while it grows.
