# Recto fibers per vertical cm from AFV V2 traces (7 Dec 2026)

**Label: model output.** These numbers come from the AFV V2 fiber traces (Qual's model; the public streams `SharpMeow/<scan>-afv-fibers` on Hugging Face), not from a hand count, and nothing here is held out. Nothing is about ink or text. Tool: [`kit fiberdensity`](../../tools/fiberdensity.md). Asked on the Vesuvius Challenge Discord on 7 Dec 2026: how many recto fibers appear per vertical cm on a few scrolls?

## Answer

Where AFV traces a horizontal (recto) fiber with a traced neighbour on the same sheet, the nearest neighbour above sits **0.30 to 0.33 mm** away: **about 31 to 34 traced recto fibers per vertical cm**, on all four scrolls traced at full resolution (run 3, reportable on all four).

| Scan | Voxel um | Fibers per cm (95 % CI) | Spacing mm | Tau 2 / 3 / 4 | Spacing ratio real / shuffled | Traced count per cm at tau 3 (coverage) |
| --- | --- | --- | --- | --- | --- | --- |
| PHerc0009B | 8.64 | 33.8 (32.1 to 43.4) | 0.296 | 33.0 / 33.8 / 34.6 | 0.593 / 0.485 | 14.0 (0.41) |
| PHerc0139 | 9.362 | 33.9 (32.1 to 36.3) | 0.295 | 32.6 / 33.9 / 34.9 | 0.585 / 0.489 | 15.0 (0.44) |
| PHerc0814 | 9.362 | 31.6 (31.1 to 32.6) | 0.317 | 30.9 / 31.6 / 33.6 | 0.606 / 0.491 | 14.1 (0.45) |
| PHerc0841 | 9.366 | 30.6 (29.5 to 32.9) | 0.326 | 29.5 / 30.6 / 31.1 | 0.599 / 0.492 | 12.9 (0.42) |

What it means and does not:

- It counts fibers AFV traced. AFV traces about 40 % of the neighbours this spacing implies (the coverage column), so the recto holds at least this density; fibers finer than the 9 um scans resolve are not seen at all.
- Counting every traced fiber along the sheet gives 13 to 15 per cm, but that count grows with the slab width (tau), so it is context, not a single-layer count.
- PHerc0332 and PHerc1667 are excluded: their traces are on a coarser grid where neighbours merge.

## Method

Only horizontal (H family) fibers, resampled at 1 voxel. At a sample point p with tangent t (|t_z| at most 0.5), the sheet normal is n = unit(t x z) and the in-sheet vertical u = n x t. Another fiber's point q is a neighbour when |(q - p).t| is at most 1.5 voxels and |(q - p).n| at most tau (3 voxels; 2 and 4 as checks). The gap is the smallest offset along u above 1.5 voxels (smaller ones are duplicate traces) and below 0.6 mm; a box's value is the median gap; density = 10 / gap in mm. Scan values are medians over 10 boxes (256 x 256 x 512 voxels) drawn at random from the larger shards, with bootstrap intervals.

Controls: planted-spacing selftests (40 and 100 um spacings recovered within 5 %; a second sheet kept out at tau 3); a z-shuffle of every fiber within +-1 mm; and the spacing ratio r = min(gap up, gap down) / max(gap up, gap down), which does not depend on local density. On synthetic multi-sheet boxes, random placement gives a ratio excess over the shuffle of about 0, and a lattice with 25 % jitter and 40 % of its fibers traced gives 0.09 to 0.12; the bar (0.05) was set from synthetic boxes alone.

## The three runs

Each protocol was written and frozen in our workbench before its run; all three are reported.

### Run 1 (v1)

Gap estimator plus a transect check (median count within +-0.25 mm) on 256^3 boxes. **Not reportable on all four scans**: the 0.5 mm transect window is under two spacings, so its median was quantized at 20 or 40 per cm and could not agree with the gap estimator; PHerc0009B also missed the shuffle bar (real gap CV at least 0.15 below shuffled) by 0.013. Gap densities 31.4 to 34.1 per cm. Records: [`run1-v1/`](run1-v1/).

### Run 2 (v2)

Designed after run 1, fresh boxes: mean transects over +-1.0 and +-1.5 mm in 512-tall boxes, and a coverage figure. **VOID**: the CV shuffle bar failed on PHerc0009B (0.117) and PHerc0139 (0.145), and the traced count moved 45 % between tau 2 and tau 4 on every scan. Gap densities 30.9 to 35.4 per cm, tau-stable. Records: [`run2-v2/`](run2-v2/).

### Run 3 (v3)

Designed after runs 1 and 2, on boxes neither used. The traced count is reported, not barred; the CV margin is replaced by the spacing-ratio control, after synthetic boxes showed a regular layer traced at 40 % clears a 0.15 CV margin only about half the time; the gap density must replicate within 15 % of run 2. Bars: at least 6 of 10 boxes with 200 gap samples; tau 2 and 4 within 30 %; duplicates at most 20 %; ratio excess at least 0.05; replication. **Reportable on all four scans**: ratio excess 0.100 to 0.108 (positive in 38 of 39 boxes), replication within 5 %, duplicates under 0.2 %, Spearman -0.14 between density and fragment length. The old CV rule would still fail on PHerc0009B and PHerc0139. Records: [`run3-v3/`](run3-v3/).

Rerun: `python -m kit fiberdensity run --protocol v3 --exclude-from docs/evidence/2026-12-07-recto-fiber-density/run1-v1 docs/evidence/2026-12-07-recto-fiber-density/run2-v2 --out OUT` (CPU, about 25 minutes, free; HTTP range reads only).
