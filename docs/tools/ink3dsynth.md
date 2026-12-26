# ink3dsynth: synthetic 3D ink training crops from ScrollSim

Cuts prize-sized CT crops (at most 256^3) with exact per-voxel 3D ink, sheet, recto-side and no-ink-twin targets from many ScrollSim scrolls and Hard Cases layouts, as training data for 3D ink models (it does not show that such training helps on real CT).

| Field | Value |
| --- | --- |
| Id | `ink3dsynth` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | `python -m kit ink3dsynth`, `python -m kit hardink`, `python -m kit.ink3dsynth config`, `python -m kit.ink3dsynth shard`, `python -m kit.ink3dsynth check`, `python -m kit.ink3dsynth leakcheck`, `python -m kit.hardink crop`, `python -m kit.hardink shard`, `python -m kit.hardink check` |
| Code | `kit/ink3dsynth.py`, `kit/hardink.py` |
| Tests | `tests/test_ink3dsynth.py`, `tests/test_ink3dsynth_reach.py`, `tests/test_hardink.py` |
| Needs | Python 3.10 or newer, numpy, scipy; Pillow for font glyphs (else stroke glyphs). No scroll data |
| Runs on | CPU. A 64^3 shard of one scroll with 2 crops: 15 s; three 64^3 hard-case crops: 4.3 s (one core of a 4-core cloud container, 4 Dec 2026) |
| Network | None |
| Writes | `shard OUT`: `OUT/sSEED-cII.npz` per crop and `OUT/manifest.json` |
| Go-ahead | Not needed on a local CPU |
| Released | 2026-12-04, with ScrollSim 4 |
| Checked | 2026-12-04 against commit `99fe291` |

## What it does

The 3D Ink Detection Prize (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026) wants ink found straight from a CT crop of at most 2.5 mm a side, with no segmentation, localised to one sheet. ScrollSim (`kit.scrollsim2`) renders a whole synthetic scroll with exact ink truth, so any box of it is a training crop with exact targets, and nothing comes from a reserved scroll.

`ink3dsynth` samples a different scroll for every seed (crushing 0.3 to 0.85, contact share, warp, pitch, thickness, waviness, cracks, bubbles, debris, kolleseis, ply density; ink thickness 1 to 8 um, depth 0 to 14 um, density contrast 0.05 to 0.8 and sometimes negative, ink texture, letter height 48 to 360 voxels; a synchrotron or lab scan model with jittered blur, noise spectrum, rings and bias; voxel size 7.9 to 9.4 um), picks boxes that hold at least 12 percent sheet, and writes each crop with:

- `ct`: the scan (uint8, z y x).
- `labels`: winding id plus 1 at every sheet voxel (uint16, 0 in the gaps).
- `ink`: at every voxel the ink reaches, the label of the sheet it sits on (uint16). One sheet's target is `ink == w`; ink on other windings in the same crop is the neighbour-sheet negative a one-sheet model must learn to reject.
- `ct_noink` (on `--twin-share` of crops): the same box of the noink twin (same seed and geometry, ink left out of the CT), the paired negative.
- `w4` (on `--w-share` of crops): signed offset from the winding's centre surface in quarter voxels, recto side positive, -128 off the sheet; the exact target for which face is the recto.
- `ink_reach` (version 2 on, every crop): 1 on every voxel the ink layer could reach, inked or not. Score ink inside this mask (see Checks and controls).

An optional real texture option (`--real`) takes a label-free texture library and noise spectrum that you cut from CT yourself, on half the scrolls. The source must name its scroll, volume and box; `check_real` refuses an unnamed source, a source on any of the 13 prize-reserved scrolls (by its declared scroll or a scroll its volume path names; stricter than the prize, which reserves the top third of their volumes: check boxes with [ink3dreserve](ink3dreserve.md)) and a volume path naming another scroll than the one declared. The manifest's `texture_scans` records the checked source.

Everything here is synthetic. It is a training-data generator: nothing shows yet that training on these crops improves ink detection on real CT. An ink score on these crops is model output on synthetic data, never a reading. The ink layer is uncalibrated: no real ink reader has been shown to see it ([scrollsim2](scrollsim2.md)), and synthetic crops are easy to tell from real CT; [ink3daug](ink3daug.md) widens their look.

## When to use it

- Training data for a crop-local 3D model (sheet, recto side, ink), to be judged on real labels.
- Checking a 3D ink pipeline's plumbing and one-sheet localisation against exact truth, with the noink twin as the paired control.

Do not use it:

- To claim anything about a real scroll: score on real, published labels.
- For a whole synthetic scroll as an OME-zarr: use [scrollsim2](scrollsim2.md) `make`.

## Quick start

```bash
python -m kit.ink3dsynth shard OUT --first 0 --scrolls 2 --crops 2 --crop 64 --workers 2 --twin-share 1
python -m kit.ink3dsynth check OUT
```

`OUT` is a new folder. `shard` prints a line such as `{"n_crops": 4, "seconds": 44.4, "first": 0, "scrolls": 2}` and `check` prints `{"ok": true, "checked": 4, "bad": []}`. It worked if `check` says ok.

## Checks and controls

- `check` re-hashes every crop against the manifest and checks shapes, dtypes, that every ink label is a winding present in the crop, and that the twin and `w4` arrays are where the manifest says; a changed byte fails it (test).
- The twin's labels must equal the scroll's, else the render stops (`SynthError`).
- Scored zone (version 2, December 2026): every crop carries `ink_reach`, 1 on every voxel the ink layer could reach, inked or not (the same scroll rendered with its page fully inked, `reach_scroll`; ink outside it stops the render). Score ink inside `ink_reach`. The old zone `labels > 0 | ink > 0` admits gap voxels only where ink is (ScrollSim's deposit sits partly in the gap on the recto face), so a map that knows the sheets but not the ink beats chance there without seeing any ink (test: on a toy crop a sheet-only map scores above 0.65 in the old zone and 0.5 inside `ink_reach`).
- Page height (version 3, December 2026): `center_page` splits the blank left over by whole lines evenly above and below the text block. Before, the page filled from its top margin and all of it lay at high z, so ink leaned to low z in a crop: on 20 scrolls rendered both ways, z scores ink at AUC 0.4515 in version 2 and 0.508 in version 3 ([record](../evidence/2026-12-21-ink3dsynth-center/record.json)). To cure crops already made with version 2, turn a random half of them upside down (reverse z and y together, on every array). `sample_scroll(seed, center=False)` rebuilds a version 1 or 2 page.
- `leakcheck` (the standing control): label-free maps that know the sheets but not the ink (outside the sheet, nearness to a face, z, y, x) must score ink at chance inside `ink_reach`: mean AUC within 0.45 to 0.55, or within 2.5 standard errors of 0.5 when that is wider (position maps swing with where each crop's letters fall). Exit 1 on a map outside its allowance, or on a shard without `ink_reach` (tests).
- Defaults: scrollsim2's and Hard Cases' default outputs hash to the values recorded before kit.hardink (test); the ink strength range `INK_SCALE` is a plain log-uniform decade, 0.1 to 1, not fitted to any scan (test).

Cross-scroll validation: not applicable to the generator (synthetic data, no claim about any scroll).

Claim label: Model output on synthetic data (the crops); Untested idea (that training on them helps on real CT).

## Commands and options

### `python -m kit ink3dsynth`

```text
usage: python -m kit ink3dsynth [-h] ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `cmd` | none | a subcommand of `python -m kit.ink3dsynth` and its options (below) |

### `python -m kit hardink`

```text
usage: python -m kit hardink [-h] ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `cmd` | none | a subcommand of `python -m kit.hardink` and its options (below) |

### `python -m kit.ink3dsynth config SEED`

Prints the scrollsim2 parameters sampled for SEED (without the real option).

| Option | Default | Meaning |
| --- | --- | --- |
| `seed` | required | The scroll seed |

### `python -m kit.ink3dsynth shard OUT`

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | The shard folder (new or partly written) |
| `--first` | required | First scroll seed |
| `--scrolls` | required | Number of scroll seeds (`first` to `first + scrolls - 1`) |
| `--crops` | 4 | Crops per scroll |
| `--crop` | 256 | Crop edge in voxels; over 256 is refused (the prize's limit) |
| `--twin-share` | 0.5 | Share of crops with the noink twin `ct_noink` |
| `--w-share` | 0.0 | Share of crops with the recto-side target `w4` |
| `--workers` | 1 | Forked workers, one scroll each at a time |
| `--stop-s` | none | Stop taking finished scrolls after this many seconds and end the workers |
| `--real` | none | JSON with `library` (a scrollsim2 texture library .npz), `nps` (a measured noise spectrum, 7 bands) and `source` (`scroll`, `volume`, level-0 `box`); a prize-scroll source is refused. |
| `--hard [WEIGHTS]` | off | Pick boxes toward hard cases: draw 6 times as many boxes as asked and keep those of highest `hard_score` (`default`, or weights such as `contact=1,crush=1,bend=1,end=1`). Each crop row then carries `hard` (its features and score) and the manifest `hard`. Off, the boxes and crops are those of v1 bit for bit |

### `python -m kit.ink3dsynth check OUT`

Checks OUT against its manifest; prints `{"ok", "checked", "bad"}`. On a version 2 shard it also checks that every crop has `ink_reach` and that no ink lies outside it.

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | The shard folder to check |

### `python -m kit.ink3dsynth leakcheck OUT`

The standing control for a shard (see Checks and controls): per geometry map, the mean AUC, its standard error and allowance in the old zone and inside `ink_reach`; `ok` and exit 0 only when every map is inside its allowance in `ink_reach` and every crop has one. Version 2 always writes the mask; it costs one more truth pass per crop.

| Option | Default | Meaning |
| --- | --- | --- |
| `out` | required | The shard folder to check |

### Hard boxes and hard-case crops (2 Dec 2026)

Two opt-in additions weight a shard toward the cases a one-sheet ink model finds hard: pressed contacts, crushing, folds and sheet ends. Defaults are unchanged.

`--hard` ranks a ScrollSim scroll's candidate boxes by `hard_features`, read from exact truth on the 16-voxel coarse grid: `contact` (share of sheet points in a pressed contact zone), `crush` (median squeeze of the local sheet spacing by the crush, 1 round to 1/squash across the minor axis), `bend` (the largest turn of one winding's tangent inside the box; a crushed scroll's tips and its centre turn fast) and `end` (a sheet end inside). Crush and bend leave out the crush's displacement field: they are proxies for choosing boxes, never truth. ScrollSim scrolls have no folds, so `bend` is the nearest they come.

`python -m kit.hardink` makes crops from kit.hardcases (ScrollSim Hard Cases) layouts instead, in this tool's format, so anything that reads ink3dsynth shards reads them unchanged:

```bash
python -m kit.hardink shard OUT --first 0 --crops 12 --crop 256 --workers 3 [--twin-share 1] [--kinds hairpin,mush,...]
python -m kit.hardink check OUT
python -m kit.hardink crop hairpin 3 OUT.npz --crop 128      # one crop, prints its row
```

| Option (`python -m kit.hardink shard OUT`) | Default | Meaning |
| --- | --- | --- |
| `out` | required | The shard folder |
| `--first` | required | First crop seed |
| `--crops` | required | Number of crops, one layout each |
| `--crop` | 256 | Crop edge in voxels; over 256 is refused |
| `--twin-share` | 1.0 | Share of crops with the noink twin |
| `--workers` | 1 | Forked workers, one crop each at a time (about 2 GB each at 256^3) |
| `--kinds` | all | Comma-separated kinds; spiral or an unknown kind is refused (`unknown kinds`) |

| Option (`python -m kit.hardink crop KIND SEED OUT`) | Default | Meaning |
| --- | --- | --- |
| `kind` | required | One of plain, hairpin, tight_u, tight_bend, accordion, mush, delamination, crack, edge |
| `seed` | required | The crop seed |
| `out` | required | The `.npz` file to write |
| `--crop` | 128 | Crop edge in voxels |

| Option (`python -m kit.hardink check OUT`) | Default | Meaning |
| --- | --- | --- |
| `out` | required | The shard folder to check (as `kit.ink3dsynth check`) |

Each crop is one layout of kind hairpin, tight_u, tight_bend (folds keeping one sheet id round the fold), accordion, mush (crushed), delamination, crack, edge or plain, with pressed contact patches on 60 percent and a crushed patch on 35 percent (spirals are left out: their along-sheet coordinate jumps at the branch cut). The layout gets a page: an in-sheet coordinate (arc length along each offset sheet round a fold, the along-stack coordinate elsewhere) plus z, with each sheet's page shifted by a fixed share of a column so sheets carry different text. Ink is painted on each sheet's recto face with scrollsim2's own page model (`Scroll2._ink` and `ink_cover`, called unchanged on a `kit.hardink.InkPage`; the same glyph atlas) and layer model (deposit `ink_um`, absorbed layer `ink_depth_um`, density `ink_rho`, grain `ink_tex`, exact partial volume `ink_share`), with ink parameters from `ink_draws`, the same draws as this tool's scrolls. The recto side is one face of every sheet throughout a crop (its sign drawn per crop), so a folded sheet's ink stays on one physical face round the fold. `ink` labels each inked voxel with the sheet whose recto face it lies on, from the layout, not from the nearest sheet voxel: where two sheets touch, ink on the neighbour's voxels keeps its own sheet's label (the row's `hard.ink_off_own_sheet` counts them). `ct_noink` is the same render without the ink: same seed, geometry and noise, so it differs from `ct` only within the reach of the blur, rim and crushed look (about 30 voxels) of the ink. `w4` is on every crop. Rows add `hard`: kind, `fold_share`, `fold_present`, `crushed_share`, `ink_in_contact`, `ink_in_fold`, `ink_off_own_sheet`; `contact_share` is the share of sheet voxels in a contact zone.

Hard-case CT is the Hard Cases physics render at 9.362 um voxels, not ScrollSim's scan model, so its texture and noise differ from the scroll crops; it is uncalibrated like the rest.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `sample_scroll(seed, real=None, center=True)` | dict (scrollsim2 OVER) | `SimError` | Every draw from SEED alone; `center=False` gives the version 1 and 2 page |
| `center_page(over)` | float | | The `ink_margin` that puts the text block in the middle of the page height, with the same lines |
| `box_y(X, squash, margin, warp)` | int | | Smallest box height for a crushed roll of width X (alpha 0) |
| `pick_boxes(sc, n, crop, rng, min_sheet=0.12, tries=400, hard=None, pool=6)` | list of (z0, y0, x0) | `SynthError` | Coarse exact-label check before rendering; `hard` ranks POOL times N boxes by `hard_score` |
| `hard_features(sc, box, crop, step=16)` | dict | | `contact`, `crush`, `bend` (radians), `end` |
| `hard_score(feat, weights)` / `parse_hard(text)` | float / dict | `SynthError` | Weighted sum of features mapped to 0 to 1 / weights from `default` or `k=v,...` |
| `ink_draws(rng)` | dict | | The ink_* draws of `sample_scroll`, in its order; `kit.hardink` uses them |
| `make_crop(seed, crop=128, twin=True, kinds=None, kind=None)` (kit.hardink) | (arrays, info) | `HardInkError`, `SimError` | One hard-case crop |
| `paint(lay, r, pg, page, twin=False)` (kit.hardink) | dict | | PG an `InkPage(p, Z=4096)` (scrollsim2 ink model and page via `Scroll2._ink`, `ink_cover`); ink truth, deposit and depth shares, grain, `w` on a `hardcases.raster(..., extra=True)` |
| `sample_ink(seed)` (kit.hardink) | (P, page) | `SimError` | The crop's ink parameters (`ink_draws`) and page placement (recto sign, shifts) |
| `crop_row(arrs, info)` (kit.hardink) | dict | | One hard-case crop's manifest row without the file fields |
| `kit.hardink.shard(out, first, crops, crop=256, twin_share=1.0, workers=1, kinds=None)` | the manifest dict | `HardInkError` | One layout per crop |
| `render_crop(sc, twin, box, crop, with_w=False, reach=None)` | dict of arrays | `SynthError` | `ct`, `labels`, `ink`, optional `ct_noink`, `w4`, `ink_reach` (with REACH, a `reach_scroll`; ink outside it raises) |
| `reach_scroll(scroll)` | the scroll | | SCROLL (prepared) with its page fully inked, so its ink truth is every voxel the ink layer can reach |
| `reach_block(reach, box, crop)` | bool array | | The ink-eligible mask of one box from a `reach_scroll` (truth pass alone, no scan model) |
| `geometry_maps(labels)` | dict of arrays | | Label-free maps that know the sheets but not the ink: `outside_sheet`, `near_face`, `z`, `y`, `x` |
| `zone_of(labels, ink, reach=None)` | bool array | | The scored voxels: REACH when given, else the leaking old zone `labels > 0 \| ink > 0` |
| `leak_rows(crops)` | list of dicts | | Per crop, each geometry map's AUC in the old zone and inside `ink_reach` |
| `leak_report(crops, band=(0.45, 0.55), k_se=2.5)` | dict | | The standing control: `ok` false when a map's mean AUC inside `ink_reach` lies outside its allowance, or a crop has no `ink_reach` |
| `load_shard(out)` | list of dicts | | A shard's crops with seed, labels, ink and reach (None without `ink_reach`) |
| `ink_by_sheet(labels, ink)` | uint16 array | | Nearest sheet label at each ink voxel |
| `winding_rows(labels, inkw, step=4)` | list of dicts | | Per winding: `label`, `sheet_vox`, `ink_vox`, `seed_zyx` |
| `shard(out, first, scrolls, crops=4, crop=256, twin_share=0.5, workers=1, real=None, progress=print, w_share=0.0, stop_s=None, hard=None, reach=True)` | the manifest dict | `SynthError` | |
| `check(out)` | dict | | |
| `check_real(real)` | dict or None | `SynthError` | Refuses an unnamed or prize-scroll texture source; the manifest record of the source |
| `prize_scroll(name)` | bool | | One of the 13 prize scrolls, by number |
| `coarse_view(sc, z0, y0, x0, crop, step=16, kinds=("contact", "uvw"))` | dict of arrays | | Exact truth on a coarse grid of the box |
| `crop_meta(sc, box, crop, arrs)` | dict | | One crop's manifest row without the file fields |
| `paired_auc(ct, ct_noink, ink, labels, n=50000, seed=0)` | float or None | | The ink cue's strength: grey AUC of ink over near-sheet voxels, CT minus twin |
| `rank_auc(pos, neg)` | float or None | | Rank AUC, ties half |
| `main(argv=None)` | exit code | `SystemExit` with the refusal | The CLI |

## Inputs

Parameters only. With `--real`: a texture library `.npz` from `python -m kit.scrollsim2 library` and a 7-band noise spectrum from `python -m kit.scrollsim2 nps`, both cut label-free from CT you choose on a scroll that is not one of the 13 prize scrolls (PHerc0125, 0191, 0211, 0257, 0268, 0358, 0800, 0813, 0826, 1203, 1218, 1447, 1545).

## Outputs

`OUT/sSEED-cII.npz` (compressed): `ct` uint8, `labels` uint16, `ink` uint16, optional `ct_noink` uint8 and `w4` int8, all (crop, crop, crop) z y x.

`OUT/manifest.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `tool`, `version` | str, int | `ink3dsynth`, 4 |
| `seam_fix` | int | The scrollsim2 layout of the sheets: 1 since version 4; not named before, when it was 0 |
| `code_sha256`, `scrollsim2_code_sha256` | str | The code that rendered |
| `first`, `scrolls`, `crops_per_scroll`, `crop`, `twin_share`, `w_share`, `real` | | The request |
| `complete`, `stopped_early` | bool | All scrolls done; stopped by `--stop-s` |
| `n_crops`, `seconds` | int, float | |
| `scroll_rows[]` | list | Per scroll: `seed`, `params` (scrollsim2 OVER), `turns`, `s_end` (sheet length, voxels), `seconds`, `crops[]` |
| `crops[]` | list | `file`, `seed`, `index`, `box_zyx`, `crop`, `sheet_share`, `ink_share`, `contact_share` (share of sheet in pressed contact, coarse), `has_end` (a sheet end within 64 voxels of arc length), `windings[]` (`label`, `sheet_vox`, `ink_vox`, `seed_zyx`), `inked_windings`, `twin`, `w4`, `sha256`, `seconds` |

| Exit code | Meaning |
| --- | --- |
| `0` | Done (`shard`: every scroll; `check`: every file matches) |
| `1` | `check`: a file is missing, changed or inconsistent |
| `75` | `shard`: stopped early by `--stop-s`; the manifest lists what finished |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `texture source PHercNNNN is one of the 13 prize-reserved scrolls: refused` | `--real` names a prize scroll | Cut the library from CT of another scroll |
| `texture source declares X but its volume path names Y: refused` | The volume path names another scroll than the declared one | Fix the declared scroll or the path |
| `hard: unknown feature 'X' (known: contact, crush, bend, end)` | `--hard` names a feature other than contact, crush, bend, end | Use those names |
| `hardink: unknown kinds [...]; one of ...`, `kind ... is not one of ...` or `no kind left from ...; one of ...` | `--kinds` or `crop KIND` names spiral or an unknown kind | Use kinds from `kit.hardink.KINDS` |
| `hardink: crop N: no valid layout after 20 tries` | Every layout drawn for that seed was refused by kit.hardcases (very small crops) | Use a larger `--crop` or another seed |
| `the real texture option needs ...` or `the real texture source must name scroll, volume and box` | An old or incomplete `--real` JSON | Give `library`, `nps` and `source` with `scroll`, `volume` and `box` |
| `ink3dsynth: the prize's crops are at most 256^3` | `--crop` over 256 | Use 256 or less |
| `ink3dsynth: kolle_len must stay below ...` or another scrollsim2 refusal | A sampled parameter out of scrollsim2's range | A bug in `sample_scroll`: the test samples 30 seeds; widen it and fix the range |
| `ink3dsynth: the volume (...) is smaller than the crop N` | A sampled box smaller than the crop | Use a smaller `--crop`; the sampled boxes are 512 or more in z |
| `the noink twin's labels differ from the scroll's` | The twin's geometry is not the scroll's (a scrollsim2 change broke `noink`) | Stop and fix scrollsim2; never train on such a shard |
| `ink3dsynth: ink outside the reach mask: the reach scroll does not match the scroll` | The fully inked copy of a scroll put no ink where the scroll has some: a different seed or code between the two | A bug: rerender the seed; report it if it repeats |
| `leakcheck` prints `"ok": false` with `missing_reach` above 0, exit 1 | A version 1 shard (no `ink_reach`) | Rerender it with this version |
| `leakcheck` prints `"ok": false` with a map in `outside_band`, exit 1 | A map that knows the sheets but not the ink scores ink above chance inside `ink_reach`: a leak in the generator or the mask | Do not train or test on the shard; find the cause first |
| Fewer crops than asked for a scroll | No box with 12 percent sheet in 400 tries (a thin roll) | Expected now and then; the manifest lists what was written |

## How it works

1. `sample_scroll` draws the parameters from `numpy.random.default_rng([seed, 3101])`, sizes the box so the crushed roll fits (`box_y`), and sets `supersample` 1 (a 256^3 crop at 2 costs 8 times as much).
2. `Scroll2` builds the geometry once per scroll (and once more for the noink twin, `scrollsim2.noink`).
3. `pick_boxes` draws box corners and keeps those whose exact labels on a 16 voxel grid are at least 12 percent sheet.
4. `render_crop` calls `scan_block(..., with_ink=True)` for CT, labels and ink truth; the ink is assigned to the nearest sheet voxel's label by a Euclidean distance transform (the deposit sits on the recto face, just outside the ply band). The twin is the same box of the twin scroll. `w4` comes from `truth_block(kinds=("uvw",))`.
5. `crop_meta` adds contact share and sheet-end flags from exact truth on the coarse grid, and per winding counts and a seed voxel.

## Cost and time

Measured 2026-12-04 on one core of a 4-core cloud container: a one-scroll shard of two 64^3 crops 15 s (most of it the scroll's geometry and textures), three 64^3 hard-case crops 4.3 s. An earlier run on a laptop CPU: one 128^3 crop 13.7 s on one core. Memory: under 0.5 GB per worker at 64^3; a 256^3 crop with its halo needs about 2 GB per worker (estimate). Storage: about 15 to 30 MB per 256^3 crop compressed (estimate). Time a small shard before sizing a batch run.

## For agents

- **Command:** `python -m kit.ink3dsynth shard OUT --first F --scrolls N --crops 4 --workers W --twin-share 0.5 --w-share 0.25 --stop-s S`, then `python -m kit.ink3dsynth check OUT`.
- **Parse:** `OUT/manifest.json`: `complete`, `n_crops`, and per crop `windings[]` to choose a target sheet (`ink_vox > 0`) or a neighbour-sheet negative (`ink_vox == 0` while another winding has ink).
- **Rerun:** Same seeds give the same crops; a rerun into the same folder overwrites them.
- **Success:** exit 0, `check` ok and `leakcheck` ok. Score ink inside `ink_reach`, never in `labels > 0 | ink > 0`.
- **Not a pass:** any ink score on these crops is model output on synthetic data; it says nothing about real CT.
- **Go-ahead:** none on a local CPU; a batch run on rented compute costs money on your account.
- **Never:** call a synthetic ink score a reading; cut a texture library from any of the 13 prize scrolls; claim the crops improve a real model without a test on real labels.

## Tests

`python -m unittest tests.test_ink3dsynth -v`: sampling is deterministic and always passes scrollsim2's refusals; `box_y` is tight against Scroll2's own check; ink goes to the nearest sheet; per-winding rows; a shard round trip with the twin, a tampered file failing `check`, the recto-side target defined exactly on the sheet with both faces present, early stop, and the crop size limit. Not covered: 256^3 speed and memory.

`python -m unittest tests.test_ink3dsynth_reach -v`: the old zone lets a sheet-only map score ink (above 0.65) and `ink_reach` puts it at chance while a true ink map still scores; `leak_report` fails without `ink_reach`, passes with it, flags a gap-only ink layer, and allows a noisy map by its standard error but never below the fixed band; `reach_scroll` marks every reachable voxel; a 32^3 shard carries an `ink_reach` wider than its ink that holds all of it, and a reach that misses an ink voxel fails `check`; `render_crop` refuses such a reach; `leakcheck` exits 0 on a good shard and 1 without `ink_reach`.

`python -m unittest tests.test_hardink -v`: hard-case ink lies on the recto face of the sheet its label names (also in pressed contacts, folds and crushed mush), never in a crack where the sheet is gone; a contact keeps ink on its own sheet; a folded sheet is one connected piece with one id and a continuous page coordinate, its ink on one face; the twin paints nothing and keeps the truth; ink in one corner changes the CT only near it (crushed look included); the crop format passes `ink3dsynth check`; hard box choice ranks boxes and leaves the default choice unchanged; and on Linux x86_64 the default outputs of scrollsim2, ink3dsynth and hardcases hash as before this change (kit/scrollsim2.py itself is not edited).

## History

- 2026-12-26: on `d9ff198`: version 4: the sheets have no break where turns join (scrollsim2 `seam_fix` 1), and the manifest names `seam_fix`; a version 1 to 3 shard was made with 0.
- 2026-12-21: version 3 ([#471](https://github.com/ChaseHendrick/Scrolls/pull/471)): the text block is centered on the page (`center_page`), so height in a crop no longer hints at ink. The same seed gives a different page than version 2; do not mix the two in one shard set.
- 2026-12-18: version 2 (`2800b52` plus this change): `ink_reach` (the ink-eligible mask) on every crop, `reach_scroll`, `leakcheck` and `leak_report`; `check` validates the mask. kit/scrollsim2.py untouched.
- 2026-12-04: released publicly with ScrollSim 4 (`99fe291` plus this change): crops, twins, `w4`, the opt-in `--hard` box choice and `kit.hardink` hard-case crops; the ink strength range is a plain decade (0.1 to 1).

## Related

- [scrollsim2](scrollsim2.md): the renderer; [hardcases](hardcases.md): the hard-case layouts.
- [ink3daug](ink3daug.md): CT domain randomization for these crops.
- [ink3dreserve](ink3dreserve.md): the prize's reserved regions.
- [simink3d](simink3d.md): the ScrollSim 3.1 3D ink benchmark.
