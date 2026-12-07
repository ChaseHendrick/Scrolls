# fiberdensity: horizontal (recto) fibers per vertical cm on one sheet

Counts how many distinct horizontal fibers AFV V2 traces per cm along a scroll's height on one sheet, from our public fiber datasets, by streaming only the boxes it needs. Model output: AFV V2 is a 9 um fiber model, so this is what the traces resolve, not a count of real plant fibers.

| Field | Value |
| --- | --- |
| Id | `fiberdensity` |
| Status | Experimental |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit fiberdensity selftest`; `python -m kit fiberdensity box --scan SCAN --box Z0 Z1 Y0 Y1 X0 X1`; `python -m kit fiberdensity scan --scan SCAN [--boxes 10] [--json OUT]`; `python -m kit fiberdensity run --out DIR` |
| Code | `kit/fiberdensity.py`; box reads through [fibers](fibers.md) |
| Tests | `tests/test_fiberdensity.py` |
| Needs | Python 3.10 or later; numpy, scipy, pyarrow |
| Runs on | CPU. selftest about 6 s; one 256^3 box about 45 s (5 s to stream 24 MB, the rest four tau settings and the shuffle) on a cloud container, 7 Dec 2026 |
| Network | Hugging Face dataset files of `SharpMeow/SCAN-afv-fibers` by HTTP range reads (never the HF connector); `selftest` none |
| Writes | `run`: `DIR/c1-selftest.json`, `DIR/SCAN.json` per scan, `DIR/record.json`; `scan --json OUT`; nothing else |
| Go-ahead | Not needed: public model output, CPU, no upload |
| Released | Public Scrolls, 7 Dec 2026 |
| Checked | 2026-12-07 against commit `7f69f98909` |

## What it does

Recto fibers run along the roll, AFV family H. On one sheet they lie side by side, stacked up the scroll's height. The tool samples points on H fibers, finds the other H fibers at the same place along the fiber and on the same sheet, and measures how far apart they are up the sheet. It reports fibers per cm from the nearest gap, with planted-spacing selftests, a z-shuffle and a spacing-ratio control, and the traced count along the sheet as context. Three protocols are kept (`--protocol v1`, `v2`, `v3`); v3 is the one that passed, on four scans ([results](../evidence/2026-12-07-recto-fiber-density/README.md)). Answers the community question "how many recto fibers per vertical cm" (Discord, 7 Dec 2026) for the scans our AFV datasets cover.

## When to use it

- To state a per-scroll horizontal fiber density from AFV V2 traces, with its controls.
- To check a box: is this region's H layer traced densely and regularly, or sparse and patchy?
- Not for real fiber counts below AFV's resolution, and not for scans traced on the level-2 grid (PHerc0332, PHerc1667).

## Quick start

```bash
python3 -m kit fiberdensity selftest
python3 -m kit fiberdensity box --scan PHerc0814 --box 12544 12800 3328 3584 2304 2560
```

## Checks and controls

- C1 planted spacing (`selftest`): must recover 40 and 100 um within 5 % and keep a second sheet 20 voxels away out. A test widens tau to 25 voxels and requires the second sheet to come in, so the sheet test can fail.
- C1 for the ratio control (`ratio_selftest`): random placement must stay under 0.05 and a 40 %-traced jittered lattice must clear it (0.007 and 0.118 on 7 Dec 2026).
- C2 (v3): spacing ratio min(gap up, gap down) / max(...), real minus z-shuffled, median over boxes at least 0.05. (v1 and v2 used a CV margin of 0.15, which a regular layer traced at 40 % clears only about half the time.)
- v3 bars: 6 of 10 boxes with 200 gaps; tau 2 and 4 within 30 %; duplicates at most 20 %; the ratio control; replication within 15 % of the run-2 gap densities. Any failure: `not reportable` with the bar named; VOID if C1 fails or C2 fails on 2 scans.

Claim label: Model output

## Commands and options

### `python -m kit fiberdensity selftest`

```
usage: python -m kit fiberdensity selftest [-h]
```

C1: synthetic H fibers at 40 and 100 um spacing on a curved sheet (radius 400 voxels), a second sheet 20 voxels out, 10 % traced twice 0.7 voxels apart, every fiber in pieces. Exit 0 when the gap estimator is within 5 % of both; else 1.

### `python -m kit fiberdensity box`

```
usage: python -m kit fiberdensity box [-h] --scan SCAN --box Z0 Z1 Y0 Y1 X0 X1
                                      [--seed SEED]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--scan SCAN` | required | a scan with an AFV dataset on the level-0 grid |
| `--box Z0 Z1 Y0 Y1 X0 X1` | required | the box in level-0 voxels, lows inclusive, highs exclusive |
| `--seed SEED` | `0` | seed of the sample draw and the shuffle |

`--scan SCAN --box Z0 Z1 Y0 Y1 X0 X1 [--seed N]`. Streams the box's H fibers and prints one record: H fiber count, voxel size, bytes read, median fragment length, and per tau (2, 3, 4, 6) samples, samples with a gap, gap and transect densities, gap CV and duplicate fraction, plus the z-shuffled control at tau 3.

### `python -m kit fiberdensity scan`

```
usage: python -m kit fiberdensity scan [-h] --scan SCAN [--boxes BOXES]
                                       [--json JSON]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--scan SCAN` | required | one of PHerc0009B, PHerc0139, PHerc0814, PHerc0841 |
| `--boxes BOXES` | `10` | boxes drawn by the preregistration rule |
| `--json JSON` | none | write every box record and the summary here |

`--scan SCAN [--boxes 10] [--json OUT]`. The preregistration's boxes (upper half of the L0 shard files by bytes, drawn with a scan-seeded Random, 256^3 at each shard's centre), one record each, then the summary: medians, bootstrap intervals over boxes, the tau sweep, CV real and shuffled, bars 1 to 5 and the verdict.

### `python -m kit fiberdensity run`

```
usage: python -m kit fiberdensity run [-h] --out OUT [--boxes BOXES]
                                      [--protocol {v1,v2,v3}]
                                      [--exclude-from [EXCLUDE_FROM ...]]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out OUT` | required | folder for c1-selftest.json, SCAN.json and record.json |
| `--boxes BOXES` | `10` | boxes per scan |
| `--protocol PROTOCOL` | `v1` | `v1` the first preregistration; `v2` mean transects of +-1.0 and +-1.5 mm in 512-tall boxes, coverage, fresh boxes ([run 2](../evidence/2026-12-07-recto-fiber-density/README.md#run-2-v2)); `v3` spacing-ratio control, replication against v2, boxes unused by earlier runs ([run 3](../evidence/2026-12-07-recto-fiber-density/README.md#run-3-v3)) |
| `--exclude-from [EXCLUDE_FROM ...]` | none | earlier output folders whose per-scan JSON shards are left out of the draw (v3) |

`--out DIR [--boxes 10]`. C1 first (stops on a failure), then `scan` on PHerc0009B, PHerc0139, PHerc0814 and PHerc0841, then `record.json` with the C3 Spearman correlation and the VOID rule.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `clip_runs(points, lo, hi)` | runs of one polyline inside the box | none | splits where it leaves |
| `resample(points, step=1.0)` | the polyline at `step` voxels | none | |
| `prepare(polylines, lo, hi)` | points, fiber index, tangents, sample mask | none | |
| `offsets_at(k, pts, ids, tans, tree, tau, reach)` | `{fiber: offset}` for sample k | none | None at a vertical tangent |
| `measure(polylines, lo, hi, voxel_um, tau=3.0, samples=2000, seed=0, windows_mm=())` | one box's statistics | none | densities in fibers per cm |
| `z_shuffle(polylines, lo, hi, voxel_um, seed)` | shifted, wrapped, split polylines | none | C2 |
| `fragment_median(polylines, lo, hi)` | median piece length in voxels | none | C3 |
| `fetch_box(scan, box_zyx)` | H polylines, voxel size, stream stats | `FiberStreamError` from the stream | network |
| `draw_boxes(scan, n=10)` | the preregistration's boxes | `FiberStreamError` from the stream | network (index only) |
| `lohi(box_zyx)` | xyz low and high corners | none | |
| `box_record(scan, box_zyx, seed)` | the `box` record | `FiberStreamError` from the stream | network |
| `scan_summary(scan, records)` | summary, bars, verdict | none | |
| `spearman(x, y)` | rho or None | none | |
| `synthetic(spacing_vox, seed=0, dup_frac=0.10, second_sheet=20.0, radius=400.0, jitter=0.05, keep=1.0, poisson=False)` | planted polylines and box | none | |
| `tall(box_zyx, z=512)` | the box made 512 tall around its centre | none | v2 |
| `box_record_v2(scan, box_zyx, seed)` | the v2 box record | `FiberStreamError` from the stream | network; adds `transect_mean` per window |
| `scan_summary_v2(scan, records)` | v2 summary: gap and traced densities, coverage, bars 1 to 6 | none | |
| `used_shards(paths)` | set of shard paths named in earlier per-scan records | none (unreadable files skipped) | |
| `ratio_excess(rec, tau=None)` | box spacing ratio, real minus z-shuffled, or None | none | |
| `scan_summary_v3(scan, records)` | v3 summary: gap density, ratio excess, replication against v2, bars 1 to 5 | none | traced density reported, not barred |
| `multisheet(spacing_vox, seed=0, sheets=5, gap=40.0, **kw)` | synthetic box with several sheets | none | |
| `ratio_selftest(voxel_um=9.0, seeds=8, samples=1500)` | C1 for the v3 control | none | about 16 s |
| `selftest(voxel_um=9.0)` | C1 result | none | |
| `add_arguments(p)`, `run(args)`, `main(argv=None)` | the CLI | none | |

## Inputs

AFV V2 stream shards of `SharpMeow/SCAN-afv-fibers` (PHerc0009B, PHerc0139, PHerc0814, PHerc0841 on the level-0 grid), read through `kit.fiberstream.stream` with `family="H"`. Boxes in level-0 voxels, z y x order.

## Outputs

JSON. Box record keys: `box_zyx`, `h_fibers`, `voxel_um`, `bytes`, `fragment_median_vox`, `tau` (per tau: `samples`, `with_gap`, `gap_mm`, `gap_density`, `transect_density`, `cv`, `duplicate_fraction`), `shuffled`. Scan summary keys: `gap_density`, `gap_ci`, `transect_density`, `transect_ci`, `spacing_mm`, `tau_sweep`, `duplicate_fraction`, `cv_real`, `cv_shuffled`, `bars`, `verdict`.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `C1 failed: the run stops (the protocol's C1)` | the estimator no longer recovers planted spacings | fix the code before any real run |
| `pyarrow is needed to read or write stream shards` | missing dependency | `pip install pyarrow` |
| `no stream dataset known for` a scan | the scan has no AFV dataset | use one of the four scans |
| `gap_density` None in a box | no H fiber has a neighbour on its sheet | sparse traces; the box does not count toward bar 1 |
| `not reportable: 2_estimators` | gaps and transect counts disagree | the traces are too sparse or patchy for one number |

## How it works

At a sample point p on an H fiber with unit tangent t (central difference over +-3 voxels; |t_z| <= 0.5), the sheet normal is n = unit(t x z) and the in-sheet vertical u = n x t, signed so u_z >= 0. Another H fiber is a neighbour when one of its points q has |(q-p).t| <= 1.5 voxels and |(q-p).n| <= tau. Its offset is the (q-p).u of smallest magnitude. Polylines are clipped to the box and resampled at 1 voxel; samples stay 16 voxels inside the box and 3 voxels from fiber ends; up to 2,000 per box.

- Gap estimator: the nearest offset above 1.5 voxels and under 0.6 mm. Offsets at or under 1.5 voxels are duplicates. Density = 10 / median gap (mm).
- Transect estimator: 1 plus the distinct fibers within +-0.25 mm (offsets within 1.5 voxels of one already counted merge), per 0.5 mm, times 20.
- Voxel size per scan from the fibers table: median of 1000 * length_mm / length.

Limits:

- Model output from one fiber model; fibers closer than about 2 voxels merge in the traces.
- Boxes come from the denser half of each scan's stream shards.
- tau assumes sheets more than about 2 tau apart along the normal.

## Cost and time

Free (CPU, public data). About 45 s and 24 MB per box; a 10-box scan about 8 minutes; `run` about 30 minutes.

## For agents

- **Command:** `python3 -m kit fiberdensity run --protocol v3 --exclude-from docs/evidence/2026-12-07-recto-fiber-density/run1-v1 docs/evidence/2026-12-07-recto-fiber-density/run2-v2 --out OUT`, or one scan with `scan --scan SCAN --json OUT`
- **Parse:** `OUT/record.json`: `void`, `scans[].gap_density`, `scans[].gap_ci`, `scans[].ratio_excess`, `scans[].verdict`, `scans[].bars`
- **Rerun:** same command; boxes and sampling are seeded, so a rerun on the same dataset revision gives the same numbers
- **Success:** exit 0 and `verdict` `reportable`
- **Not a pass:** a number with `verdict` `not reportable: ...`; a box with `with_gap` under 200; a selftest exit 1
- **Go-ahead:** none
- **Never:** call the count real fibers; use the HF connector; run on level-2 scans and report it

## Tests

`tests/test_fiberdensity.py`: planted spacings recovered; a wide slab lets the second sheet in; the z shuffle raises the gap CV; clipping splits at box exits; an empty box; v1, v2 and v3 bars and verdicts; mean transects and window fitting; coverage drops for patchy traces; the ratio control separates random placement from a thinned lattice; earlier shards are read for exclusion. No network.

## History

- 2026-12-07: public, with three runs on PHerc0009B, 0139, 0814 and 0841 ([results](../evidence/2026-12-07-recto-fiber-density/README.md)): v1 not reportable (quantized transect), v2 VOID (CV shuffle margin and a slab-dependent traced count), v3 reportable on all four (spacing-ratio control, replication against v2, boxes neither earlier run used); commit `HASH`.

## Related

[fibers](fibers.md) (box streaming), [afv-fibers](afv-fibers.md) (the AFV fiber datasets).
