# Can a training-free matcher tell Greek letters from blank papyrus?

An independent check of a letter-matching package dated 20 December 2026, on made-up data and one public papyrus fragment. Version 2, 25 December 2026 (version 1: 24 December; [what changed](#changes)). **Not peer reviewed.** Prepared with AI agents (Anthropic Claude); no human specialist has reviewed it.

![Left: a made-up sheet of papyrus fibers with no ink. Right: the same sheet after the matcher, with red marks on the brightest fibers and sixteen red labels, each a Greek capital.](../../assets/letter-matcher-check/blank-sheet.png)

**Figure 1. Made-up blank papyrus gives letters too.** Left, a sheet of invented papyrus fibers with no ink. Right, the same sheet after our rebuild of the package's engine. It marks bright ridges (red) and gives every group of points the closest of 24 letters. On this sheet, 3.9 by 2.4 mm, it finds 70 shapes and names 17 different Greek letters. The labels show the 16 largest shapes. We made eight such sheets and show the one whose larger shapes got the most different letters. The test in Figure 2 did not choose.

## Abstract

The package reports a scan of 14 Herculaneum scrolls with no trained model: 362.7 million shapes scored, and all 24 Greek letters on every scroll. Several of its own reports say that a high score is not a confirmed letter. Its main readme does not repeat that warning.

We read the code and reports, rebuilt the matching step in our own code, and ran that on made-up data and on one public fragment whose ink is known from an infrared photograph. We did not run the authors' programs, and we used no scan of a rolled scroll. The engine behind 94 percent of the shapes was not in the material we read, so we tested the closest ones we had.

The engineering is careful and repeatable. But the matching step names a letter every time, so made-up papyrus fibers, cracks and plain noise also produce all 24 letters. On the three scrolls we could compare most closely, the published letter counts look like the counts we get from smooth noise. The engine shipped in the package does read shape on clean made-up sheets: it named 40 to 67 percent of drawn letters correctly when they were small and thin, or when the resolution was a quarter. At full resolution, with a realistic pen width and on made-up fibers, the largest shape on a letter got the right name about 4 percent of the time, which is chance. When we gave it the exact outline of the drawn letter and joined only the points inside, it reached 27 percent; we have no ink-free comparison for that. On the fragment, none of five rebuilt engines reached the mark we had set for finding ink; one showed a weak sign of it, and the package's engine did so on a second measure. A check we had written down beforehand failed there, so we show that test as a description, not as a verdict.

Some of the shapes could still be ink. Our tests cannot rule that out, and the published numbers cannot show it. We end with steps that could change that.

**What kind of claims these are.** Results on made-up data and on the fragment are measured. Everything quoted about a scroll is a community report by the package's authors, copied from their files. It is not our result and not an organizer result. We quote only the parts of the package that are marked for public release, and we name no scroll. What the numbers mean together is our interpretation. We did not use, show or judge any letter position from a scroll.

## How the method works

1. **Cut.** The scan is cut into blocks 1.2 mm wide.
2. **Find a surface.** Along one fixed axis, it looks for the place where brightness jumps.
3. **Find ridges.** Short strips in 8 directions ask if a line is brighter than both its sides.
4. **Group.** Nearby ridge points become one shape.
5. **Name it.** The shape gets the closest of 24 letter templates, however poor the match.

Step 3 responds to any thin bright line: ink, a fiber, the edge of a crack or a mineral grain. Step 5 is like a multiple-choice question with 24 answers and no "none of these". A separate set of stroke rules names a few letters from the layout of strokes, and those rules can answer "unassigned". The 362.7 million shapes and the 24 letters come from the matching step.

## Results

### All 24 letters turn up in anything

We sent five kinds of made-up input through the matcher, none with ink. Every kind gave all 24 letters, after 67 to 1,501 shapes. With millions of shapes per scroll, seeing all 24 is what you would expect with or without writing.

![Line chart: the number of different letters rises to 24 within about a thousand shapes for smooth noise, cracks, random points and blank fibers.](figures/fig2-letters-seen.svg)

**Figure 2. Different letters seen as more shapes are named.** Each line is the mean of three runs. The fifth kind, random points in larger groups, needed 190, 202 and 1,501. The published total is far off the right edge.

### For three scrolls, the letter counts look like smooth noise

If the shapes were letters, their mix should follow the text. Instead, the mix published for three scrolls is about as close to smooth noise as those scrolls are to each other. On a scale where 0 means equal and 1 means nothing shared, the noise is 0.03 to 0.05 away, and the scrolls differ from each other by 0.03 to 0.05.

![Bars show the share of each letter in smooth noise, dots show the published share for three scrolls. The dots sit near the tops of the bars for nearly every letter.](figures/fig3-letter-mix.svg)

**Figure 3. Share of each letter.** Gray bars: smooth noise with no papyrus in it and a grain of 1.2 to 2.5 voxels, 12 points or more per shape. Blue dots: the published counts for three scrolls that share one engine. When we added drawn letters to the noise, the mix hardly changed, so these counts say nothing about ink in either direction.

These three scrolls hold about 3 percent of all shapes. For the other scrolls we tried, the match was looser or needed a different size cut, and we did not have the right engine for them.

### At full resolution, a drawn pen-width stroke is too wide for it

![Left: a thin drawn tau, fully traced in red. Right: the same tau at pen width, with only a few red points at its ends.](../../assets/letter-matcher-check/pen-width.png)

**Figure 4. The same letter, two pen widths.** Left, a stroke 0.05 mm wide: traced, and named tau. Right, 0.19 mm, like a pen: almost nothing marked, and the largest shape is named zeta. Both are drawn 2.2 mm high on a clean sheet, much brighter than real carbon ink usually is. The package engine compares each point with neighbors up to 0.08 mm away, so the middle of a wide stroke looks flat to it. By our versions, the widest clean bar that leaves any mark is 0.06 to 0.11 mm in three engines and 0.19 mm in a fourth. A fifth marks only the edges of a wide bar.

On clean sheets the matcher does read shape, and that deserves to be said clearly: 48 to 67 percent right for small, thin letters, and 40 to 60 percent for real-size letters at a quarter of the resolution. Chance is 4.2 percent. Fibers cut this to 19 to 42 and 6 to 11 percent. Real-size letters at full resolution came out near chance, with fibers or without, when we counted the largest shape on each letter.

That count is strict, because a letter often breaks into many shapes. As a second look we gave the engine the exact outline of the drawn letter and joined only the points inside it. At full resolution, with a pen of 0.19 mm, it then named 27 percent right on fibers and 48 percent on a clean sheet (48 drawings each). We have no ink-free comparison for those two numbers. For the three-scroll engine at quarter resolution the same help gave 25 to 56 percent, against 10 to 17 percent on sheets without ink. So some of the letter's shape survives in the points, but this help is more than a real search would have.

![Bars: small thin letters on a clean sheet 48 to 67 percent right, on fibers 19 to 42. Real size at quarter resolution 40 to 60 on a clean sheet, 6 to 11 on fibers. Real size at full resolution 0 to 8, on a clean sheet and on fibers. Chance is 4.2 percent.](figures/fig5-drawn-letters.svg)

**Figure 5. Drawn letters named correctly.** Only the shape with the most points on the letter counts. The paler part of a bar is the range over stroke widths or runs. The ink is 40 gray levels brighter than the sheet; for the small thin letters the range also covers other brightness, 20 to 80. These are small tests, 24 to 144 drawings per result, with our rebuild of the package engine only. The full-resolution bar on fibers is three runs, 0, 8 and 4 percent. In the files we read, the authors did not run this engine at quarter resolution; the one they did run there scored 8 to 15 percent on a clean sheet and 0 to 10 on fibers.

### On a real fragment with known ink: at most a weak sign

Fragment 1 of the challenge's open data lies open, and its ink is known from an infrared photograph. That is the easiest real case: the sheet is already flat, and the answer can be checked. We ran five rebuilt engines on 1.2 to 1.7 square centimeters of it, in 13 settings, some with help such as planes placed on the sheet. The score is the AUC: 0.50 is a coin flip, and we had set 0.60 as the mark for finding ink.

**First, a warning.** One validity check in our plan failed: thin planted ink had to give the package's engine 0.60, and it gave 0.53. By that plan the whole test is void, so read these numbers as a description, not as a verdict. We tried three engines and two plain filters on that thin ink. The best engine gave 0.5996, just under the mark, and the rest less, so the check itself may have been too hard.

| Question | Result |
| --- | --- |
| Do the marked points sit on ink? | None of the 13 settings reached 0.60. By our rules twelve showed no sign of ink and one a weak one: AUC 0.547, points 12 percent more often on ink. The same engine came close to that in its other layer order (0.543) and on its own planes (0.551, an extra run). On a second measure, which compares ink and bare papyrus only inside the same 2.5 mm tile, the package's engine also gave a weak sign (0.561, 95 percent range 0.542 to 0.583); we added that measure after its first result. On the first measure, a plain contrast filter with no letter method did about as well (0.529); on the second it gave 0.532, below the package's engine. |
| Is the weak sign solid? | Not very. For the first one, the 95 percent range is 0.516 to 0.579. Corrected for the number of tries, the lower bound is 0.5002. |
| Which letters come up? | All 24, in this one small piece, with four of the five engines. |
| Are the letters right? | On the scan, for 13 whole letters, the package's engine was right in 12 of 156 answers, about what chance gives. |
| And with perfect ink? | On a clean made-up sheet, with lines 0.04 mm wide along the middle of the same handwriting, two engines named 6 to 10 of 17 letters right, where chance is about 1. With ink as wide as the real strokes, the package's engine named at most 3 of 17. |
| Could it have seen bright ink? | Bright ink planted at full pen width was seen by plain brightness (0.92) but hardly by the package's engine at full resolution (0.55), so there "no sign" does not mean "no ink". On the scan shrunk three times the same engine did see it (0.73), and another engine saw it at full resolution (0.78). |

The fragment is data we had used in earlier work, and nothing was trained on it here. Which letter stands where on the fragment was decided by an AI agent looking at the public ink label, not by a papyrologist.

## What the controls show

The authors ran several controls and reported the results, also those that did not help their case. For each one we ask what it could have caught.

![Log scale: the published ratio is 17,739 to 1, the ratio per surface at most 2.4 to 1, and invented fibers with no ink reach 13 to 17 to 1.](figures/fig6-shuffle-control.svg)

**Figure 6. The shuffled-voxel control for one scroll.** As we read the code, the published ratio, 17,739 to 1, divides shapes from 683,642 surfaces by shapes from at most 94, because the control ran once per band. If so, it is at most 2.4 to 1 per surface. Two smaller shuffled tests in the report for this scroll gave nothing at all; we did not recheck those. Invented fibers with no ink pass the same kind of control by 13 to 17 to 1.

| Control in the package | Published result | What it can tell us |
| --- | --- | --- |
| Shuffled voxels, one scroll | 17,739 to 1 | Shuffling destroys fibers as well as letters, so our made-up blank sheets pass too. |
| Automatic legibility checker, one scroll | 439 candidates, 0 accepted | Not proof of no ink: the input was an unflattened mosaic, and for 363 the reason given was size. The result is in the package. The main readme points to the checker's file but does not state it. |
| Looking at the best 24, one scroll | No clearly legible letters | Honest and useful. The readme for that scroll describes "dense papyrus fiber bundles, mineral bright inclusions, and sheet-fold delamination creases". |
| Repeat runs and second programs | Pass | The numbers repeat. That is not the same as the letters being real. |

The package holds more reports that are not marked for release. We left them out, also where they speak for the authors.

In the files we read, we found no run on a text that has already been read, no blank papyrus, no mirrored or turned alphabet, no reversed depth, and no reader who did not know the answer.

## The package's statements, one by one

| Statement in the main readme | Our reading |
| --- | --- |
| "Zero learned weights, zero training coordinates, zero stochastic sampling" | Holds. How the 24 templates were made is not stated. |
| "training-free and deterministic" | Holds. It is a family of engines with different rules, not one method for all scrolls. |
| "no surface meshes or 2D unwrapping required" | Holds. The fixed axis suits only the parts of a round scroll that lie flat to it. |
| 362,733,686 shapes scored | The sum fits. One run on six scrolls gives 94 percent of them. We did not find the source of that run. |
| All 24 letters on 14 of 14 scrolls | True. Our ink-free inputs gave all 24 too, so this alone does not show writing, and it does not rule it out (Figure 2). |

## What is good

- **The rounding fix is right.** The authors found that a graphics card and a processor disagreed on exact ties, and mended it with whole numbers. Our test gave their counts.
- **The work is repeatable.** Fixed order, tie rules and checksums.
- **The scale is real.** About 3.2 trillion voxels on 14 scrolls.
- **Their reports state the limit.** One calls its top scores "not a confirmed transcription". Another says plainly that the best shapes are not clearly legible letters.
- **They published enough to be checked.** Without code and counts, this study would not exist.

## What we would try next

This is meant as help. The steps are in the order we think would teach the most.

1. **Allow the answer "no letter".** Set a threshold on papyrus without ink, for each shape size. In our test, random dots scored 0.40 with 12 points and 0.84 with 3,000.
2. **Start with a known answer.** Before any unread scroll, run a detached fragment that has an infrared photo and [public labels](https://scrollprize.org/data), as we did above, with the authors' own programs. Report letters found, missed and invented.
3. **Use a control that keeps the fibers.** Compare with blank papyrus instead of shuffled voxels, and give shapes per square centimeter.
4. **Score mirrored and shifted letters too.** Use the letters that change when mirrored. With thin strokes the true alphabet beat its mirror image about 84 percent of the time. With pen-width strokes it was about half.
5. **Allow real pen widths.** Pen strokes are usually a few tenths of a millimeter, and letters 2 to 3 mm tall. Two engines stop a shape at 0.9 mm. A coarser scale already helped on clean sheets in our tests.
6. **Follow the sheet.** Turn the search toward the scroll's center, then try a surface mesh.
7. **Use one engine,** or print a table of the differences, and add the source of the six-scroll run.
8. **Put the checker's result beside the headline.**

## Methods and limits

We read the code and reports as text and wrote our own Python version of the matching step and of the surface and ridge steps of five engines, three of them used for the main tests. For the main tests (Figure 2, the full-resolution letters, the mirrored alphabet and the shuffle control) questions and pass marks were written down first. Figure 3, the quarter-resolution letters, and the letters added to noise had no written mark; Figure 3 was added after the first results. The fragment test had its own written plan. Three things were added after its first results: the extra run, the plain brightness number on planted ink, and the second engine's letters on perfect ink. A second checker, also an AI agent, rewrote two engines from the code and repeated the main tests with new seeds. It found one slip in our three-scroll engine. Mending it moved the letter mix by at most 0.008. Figure 3 shows the run before the mend.

- We did not run the authors' programs, so we could not compare our rebuild with them. Except for the one fragment, sheets, fibers, cracks and ink are invented. We cannot say how many shapes a rolled scroll's blank papyrus would give.
- Figures 1, 4 and 5 and most of Figure 2 use our rebuild of the engine shipped in the package. In the files we read, the published counts come from other engines of the same family, not from this one.
- The engines behind about 96 percent of the shapes were not in the material we read, the one for the six-scroll run among them. We used the closest one we had.
- The noise in Figure 3 has a grain of 1.2 to 2.5 voxels. The fit is best at about 1.5 to 2. With finer or coarser grain it lies 0.12 to 0.62 away. Our fiber sheets did not match the published mix as well either (0.24 to 0.28 away). For four other scrolls the nearest noise was 0.09 to 0.17 away, but we did not have the right engine for that comparison.
- Our ink-free inputs scored up to 0.900 and did not reach the very best scores in the package. The authors had many more tries, and a plain straight bar with no letter in it scores 0.97.
- The fiber result in Figure 6 comes from one rebuilt engine, with 20 to 23 shapes left in each shuffled set.
- Pen width and letter height are general knowledge, not measured here.
- Two further tests, on harder made-up fakes and on a computer-made scroll without ink, were stopped before they were complete and will not be finished. We had seen part of their results by then, including main results; none are reported here, and nothing on this page rests on them.
- Nothing here shows that any single shape is not ink.

## Files and how to check them

| File | What it is |
| --- | --- |
| [`data/results.json`](data/results.json) | The main measured, published and derived numbers on this page |
| [`data/figures.json`](data/figures.json) | The numbers behind Figures 2 and 3 |
| [`code/check_numbers.py`](code/check_numbers.py) | Recomputes the derived numbers and checks that this page prints the main ones |
| [`code/make_figures.py`](code/make_figures.py) | Draws Figures 2, 3, 5 and 6 from `data/` |
| [`code/sheets.py`](code/sheets.py), [`code/letters.py`](code/letters.py) | Our made-up papyrus and our own stroke alphabet, the input of the tests (numpy, scipy, numba) |

```bash
python3 docs/manuscripts/letter-matcher-check/code/check_numbers.py
```

Our Python version of the authors' engines is not in this folder. It follows their code closely, and their parts carry different terms: the package engine is marked MIT, the letter table CC BY-NC 4.0, and we found no license on the other two engines used for the main tests. This is a real limit. Every measured result here came from that version, the fragment test included, so from this folder you can check our arithmetic and redraw Figures 2, 3, 5 and 6, but you cannot repeat the measurements or redraw Figures 1 and 4.

We leave the authors' names out on purpose: this page is about a method, not about people. If you are one of the authors and something here is wrong or unfair, please open an issue. We will correct the page and note the change here.

## Changes

**25 December 2026, version 2.** A second reading compared the page with our notes. It found results that speak for the method and were missing, and some wording that was too strong.

- Added: the engine names 27 percent (fibers) and 48 percent (clean sheet) of real-size letters at full resolution when it is given the letter's exact outline.
- Added: the package's engine also shows a weak sign of ink on the fragment on a second measure, and another engine saw planted bright ink at full resolution.
- Added: the best engine missed the mark of the failed validity check by only 0.0004.
- Changed: small thin letters on a clean sheet came out right 48 to 67 percent of the time. Version 1 said 60 to 62, and we could not trace that narrower range to a saved result.
- Removed: two remarks that rested on reports we could not confirm as marked for release. Both spoke for the authors.
- Corrected: version 1 said two further tests were running. They had been stopped, and they will not be finished. Version 1 promised to add their results; we no longer will.

## Sources

1. The authors' package: Stage 1 and Stage 2 full-scroll submission container and per-scroll reports, dated 20 December 2026, which the authors shared through an open link. Downloaded on 24 December 2026. Archive SHA-256 `73da62bfc5831e93d3d7bc764e1f1202a8ea27b52d1b299f0a2ac0864245df39`. The main readme states MIT; the letter table and some reports are marked CC BY-NC 4.0. The quoted words and the published counts are the authors', and this repository's license does not cover them. None of their code or templates is copied here.
2. [Vesuvius Challenge data page](https://scrollprize.org/data): the open scans, and Fragment 1 with its infrared photograph and ink labels (CC BY-NC 4.0).
