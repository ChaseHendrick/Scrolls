# simink3dload: load the ScrollSim 3.1 synthetic 3D ink crops for training, and stage their dataset card

Reads the synthetic crops `kit.simink3d` makes into random training patches (numpy or PyTorch), refuses the benchmark's test split for training, and stages the crops as a dataset folder with a card that passes the scroll dataset card standard.

| Field | Value |
| --- | --- |
| Id | `simink3dload` |
| Status | Experimental |
| Kind | kit module |
| Area | Ink maps and models |
| Run | `python -m kit.simink3dload info`, `sample`, `stage`; library `from kit import simink3dload` |
| Code | `kit/simink3dload.py` |
| Tests | `tests/test_simink3dload.py` |
| Needs | Python 3.9 or newer, numpy; torch for `TorchDataset`; the crops from `python -m kit.simink3d make` |
| Runs on | CPU. Patches come from memory-mapped crops: milliseconds each. `stage` copies or hard-links the crops (the test split is 1.3 GB) and hashes every file |
| Network | None |
| Writes | `sample --out`: one `.npz`; `stage OUT`: the dataset folder (`test/`, `train/`, `README.md`, `provenance.json`, `SHA256SUMS`) |
| Go-ahead | Not needed to run; uploading the staged dataset to Hugging Face needs the owner's yes |
| Released | Scrolls kit, 3D ink community tools (December 2026) |
| Checked | 2026-12-01 against commit `460c687` |

## What it does

ScrollSim 3.1 ([simink3d](simink3d.md)) makes synthetic scroll crops with exact voxel ink truth: a fixed test split (the benchmark, seeds 1001 to 1009 and 1101 to 1102) and a train split (seeds 50000 and up). Everything in them is procedural; nothing comes from a real scan.

This module reads a made folder and hands a 3D ink model training patches: CT as float32 in 0 to 1, ink as 0 or 1, and the five-way class map (not sheet, ink, same sheet near ink, other sheet near ink, sheet elsewhere). A set share of patches is centred on ink; the rest are anywhere. The same seed gives the same patches. It refuses to give training patches from the test split, because the benchmark's scores are honest only for models that never trained on its test crops (`allow_test=True` reads them for scoring).

`stage` packs the made splits into a dataset folder that follows the scroll dataset card standard ([datacard](datacard.md)): the card (synthetic in its first paragraph, limits, every spent seed, license and credit, changelog), `provenance.json` and `SHA256SUMS`, then runs the card checker on it. Uploading it is a separate step that needs the owner's yes.

A model trained on these crops has learned the simulator, not real ink.

## When to use it

- Train or pretrain a 3D ink model where the ink truth is exact.
- Package the crops for others to download, with a card that says what they are and what they are not.

Do not use it:

- to score maps: use `python -m kit.simink3d score`;
- as evidence about real scrolls: the simulator's look is not calibrated against real CT.

## Quick start

```bash
python -m kit.simink3d make train --split train --count 12 --workers 4
python -m kit.simink3dload info train
python -m kit.simink3dload sample train --n 256 --size 64 --seed 0 --out patches.npz
```

```python
from kit import simink3dload as L
p = L.patches("train", n=256, size=64, seed=0, ink_frac=0.5)   # numpy arrays
ds = L.TorchDataset("train", length=10000, size=64)           # a torch Dataset
```

It worked when `sample` prints a JSON line with `ink_share` above 0 and the train crop ids. See Results for the staged dataset's check.

## Checks and controls

- **Test split refused for training** (tests): `patches` and `sample` on a test-split folder exit 2 unless `--allow-test`.
- **Seeds checked** (tests): a test folder with a seed outside 1001 to 1009 and 1101 to 1102, or a train folder with a seed under 50000, is refused; so is a crop with a missing file.
- **Determinism** (tests): the same seed gives the same patches.
- **The card** (tests): a staged fake set passes `kit.datacard check`, the card says synthetic in its first paragraph, and every spent seed is written in it.
- **The test split matches the benchmark**: `stage` runs `kit.simink3d verify` against the published manifest and refuses a mismatch.

Claim label: Untested idea for real-ink transfer (none is claimed); the loader's behaviour is checked by tests.

## Commands and options

### `python -m kit.simink3dload info`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | a folder `kit.simink3d make` wrote |
| `--json` | off | print the crop list |

### `python -m kit.simink3dload sample`

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the made folder |
| `--n` | required | number of patches |
| `--size` | `64` | patch edge, voxels |
| `--seed` | `0` | the sampling seed |
| `--ink-frac` | `0.5` | share of patches centred on ink |
| `--out` | none | write the patches to this `.npz` |
| `--allow-test` | off | read the test split (for scoring, never training) |

### `python -m kit.simink3dload stage`

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | the dataset folder to write |
| `--test` | required | the made test split |
| `--train` | none | the made train split |
| `--repo` | `SharpMeow/scrollsim-ink3d` | the dataset id written in the card |
| `--commit` | this checkout's | the Scrolls commit that made the crops |
| `--link` | off | hard-link the crop files instead of copying |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `open_split(root)` | list of crop dicts (id, split, tier, seed, shape, paths) | `LoadError` | checks the manifest, files and seeds |
| `load_crop(row, mmap=True)` | `(ct, ink, classes)` arrays | | memory mapped |
| `patches(root, n, size=64, seed=0, ink_frac=0.5, allow_test=False, rows=None)` | dict `ct`, `ink`, `classes`, `ids`, `origins` | `LoadError` | deterministic |
| `TorchDataset(root, length=1000, size=64, seed=0, ink_frac=0.5, allow_test=False)` | a torch Dataset | `LoadError` without torch | one patch per index |
| `stage(out, test_dir, train_dir=None, repo=..., commit=None, link=False, date=None)` | the `kit.datacard check` record with `exit` | `LoadError` | |
| `datacard_check(path)` | the checker's JSON record with `exit` | | |
| `main(argv=None)` | exit code | | the command line |

## Inputs

A folder from `python -m kit.simink3d make OUT [--split train --count N]`: `manifest.json` and per crop `ct.npy` (uint8), `truth/ink.npy` (uint8), `truth/labels.npy` (uint16), `truth/classes.npy` (uint8), `crop.json`; 9 um voxels, z y x.

## Outputs

`sample` prints `{"n", "size", "ink_share", "crops", "out"}`; the `.npz` holds `ct` (n, s, s, s) float32, `ink` uint8, `classes` uint8, `ids`, `origins` (n, 3) int32 (z, y, x in the crop). `stage` writes the dataset folder and prints the checker's verdict.

| Exit code | Meaning |
| --- | --- |
| `0` | done; for `stage`, the card check passed |
| `1` | `stage`: the card check failed |
| `2` | refused input (no manifest, missing files, wrong seeds, test split for training) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `simink3dload: ROOT: no manifest.json; make the crops with python -m kit.simink3d make` | Not a made folder | Make the crops first |
| `simink3dload: crops [...] are the benchmark's test split: train on the train split (python -m kit.simink3d make OUT --split train), or pass allow_test=True to read them for scoring only` | Training patches from the test split | Make and use the train split |
| `simink3dload: CROP: missing [...]; run make again (it keeps finished crops)` | An interrupted make | Run make again |
| `simink3dload: CROP: seed N is not a benchmark test seed`, `CROP: seed N is below the train seeds (50000 and up)` | A folder whose seeds do not match its split | Remake it with `kit.simink3d make` |
| `MANIFEST: split ..., want test or train`, `MANIFEST: no crops` | A broken manifest | Remake the folder |
| `ink_frac is between 0 and 1`, `patch edge N is larger than crop ...` | A bad sampling option | Fix the option |
| `TorchDataset needs torch: pip install torch` | torch is not installed | Install it, or use `patches` |
| `PATH holds the test split, not train`, `the test split is required`, `no git commit found; pass --commit`, `PATH: the test crops do not match the published manifest: ...` | `stage` got the wrong folders or a changed test set | Pass the right folders; remake the test split |

## How it works

`open_split` reads `manifest.json`, checks each crop's files and its seed against the split. `patches` draws a crop per patch (seeded), then for an ink-centred patch a random slice that holds ink and a random ink voxel in it, clamping the patch inside the crop; other patches are uniform. CT is divided by 255. `stage` copies (or hard-links) the folders, fills the card template `CARD`, writes `provenance.json` in the `scroll-dataset-card/0.1` format with every seed (`1001-1009`, `1101-1102`, and the train range), writes `SHA256SUMS` with `kit.datacard sums --write` and runs `kit.datacard check`.

## Cost and time

Not measured beyond the tests (0.1 s for four tests on small fake crops). The made test split is 1.3 GB (per [simink3d](simink3d.md)).

## Results

Staged on 2026-12-01 from the test split (all 11 crops `exact` against the published manifest) and a 12-crop train split (seeds 50000 to 50011), both made in a 4-core cloud container: 2.3 GB, 118 data files, `kit.datacard check` PASS with no warnings. 64 patches of 64^3 from the train split hold 3.0 % ink voxels with `--ink-frac 0.5`. Uploaded on 2026-12-01, with Chase's yes, as the public dataset [SharpMeow/scrollsim-ink3d](https://huggingface.co/datasets/SharpMeow/scrollsim-ink3d) (121 files).

## For agents

- **Command:** `python -m kit.simink3dload sample ROOT --n N --out P.npz`; `python -m kit.simink3dload stage OUT --test T --train R`
- **Parse:** `sample`'s JSON line; `stage`'s `verdict` and `exit`.
- **Rerun:** safe; `stage` replaces the split folders in OUT.
- **Success:** exit 0.
- **Not a pass:** patches from the test split; a staged card that was edited after `SHA256SUMS` was written without rerunning `stage`.
- **Go-ahead:** uploading the staged dataset to Hugging Face needs the owner's yes.
- **Never:** train on the test split; describe a model trained here as finding real ink.

## Tests

`python -m unittest tests.test_simink3dload`: patches and determinism, the test-split refusal, seed and file checks, and a staged fake set passing the card checker. They do not render real ScrollSim crops.

## History

- 2026-12-01: first version (`460c687`).
- 2026-12-12: the staged provenance pins its ScrollSim source with `revision` (the commit), as card standard 0.2 asks (`6c1d1c7`).

## Related

- [simink3d](simink3d.md): makes the crops and scores maps on them.
- [datacard](datacard.md): the dataset card standard and its checker.
