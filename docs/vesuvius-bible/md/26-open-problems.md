<a id="ch-open-problems"></a>

# Open Problems {#ch-open-problems}

> **Chapter summary.** This chapter lists 14 open problems as they stood on 24 December 2026, each with a test that would show it is solved. Parts of several closed scrolls have been read on a computer. No method yet works on any scroll, gives whole columns and needs little human help.

**How to read it.** This is an independent book. The Vesuvius Challenge has its own [Open Problems page](https://scrollprize.org/2026_open_problems), and this chapter builds on it. The tests under "Solved when" are our suggestions, except where a prize rule is cited.

- An ink map is the output of a model, not a reading. Readings are made by papyrologists.
- An "author's own score" has not been repeated by anyone else, as far as we found. An AUC of 0.5 is chance and 1 is perfect.
- "This project" is the [Scrolls repository](https://github.com/ChaseHendrick/Scrolls) that hosts this book. Read its scores with the same care.
- Keys in square brackets are listed with their links in [Appendix G](37-appendix-g-bibliography.md#app-bibliography).

> **If you think you see letters in an unread scroll, do not post the picture.** The data terms forbid publishing "any revelation of hidden text" without written approval ([official FAQ](https://scrollprize.org/faq)), and an early post can cost you a prize. Ask the challenge first. The First Letters Prize, which paid for such finds, closed on 24 December 2026 [VC-FirstLettersClosed]; the prizes that are still open are on the [prize page](https://scrollprize.org/prizes). PHerc. Paris 4 (Scroll 1) has an extra rule until 25 June 2027: nobody may publish readings, translations or formal analyses based on its data without permission ([notice](https://scrollprize.org/data_browser/PHercParis4)).

<a id="op-list"></a>

## The list at a glance

| Problem | Where it stands, 24 December 2026 | You need, to start |
|---|---|---|
| [1. Crushed, folded and broken regions](#op-crushed) | Open. Small pieces can be saved with patience | Browser |
| [2. Staying on one sheet](#op-switches) | Open. First repair tools exist | Laptop |
| [3. A whole scroll with little help](#op-whole) | Open. Whole-scroll sheets exist, none is shown to be correct | Strong graphics card |
| [4. Following fibers](#op-fibers) | Moved a lot. Long traces still change sheets | Laptop |
| [5. Labels for the sheet surface](#op-labels) | Many more labels, few checked ones in hard places | Laptop, some Python |
| [6. Ink models for unseen scrolls](#op-transfer) | Moved the most. Works on patches of some scrolls | Strong graphics card |
| [7. Ink straight from the 3D scan](#op-3d) | Open. $150,000 prize until 10 January 2027 | Laptop, some Python |
| [8. No ink, or ink that was missed?](#op-noink) | Open. No accepted test | Browser |
| [9. Real letters, or invented ones?](#op-false) | Good habits, no agreed error rate | Laptop, some Python |
| [10. The right scan](#op-scan) | Open. One scroll can now be compared under two recipes | Browser |
| [11. What a whole scroll costs](#op-size) | Access is solved. Ink in 3D is still expensive | Laptop, some Python |
| [12. From ten letters to whole columns](#op-columns) | Open. This is the 2027 Grand Prize | Browser |
| [13. The title of PHerc. Paris 4](#op-title) | Open. $50,000 prize | Browser |
| [14. The rest of the library](#op-library) | Open. Most of the collection is not scanned | Browser |

Each section ends with a first step. If all of this is new to you, begin with the two browser exercises on the challenge's [Get Started page](https://scrollprize.org/get_started): in one you paint ink, in the other you follow a sheet.

**Which problem matters most?** People close to the work differ. The challenge team calls ink detection "the biggest barrier to success" for the Grand Prize [VC-Ink3DPrize]. Jeff Chen, who won a prize for crushed PHerc. 846A, called it "arguably the easier half" there [VC-PHerc846]. Our interpretation: in calm papyrus the ink is the limit, in crushed papyrus the sheet is.

## Getting the sheets out

<a id="op-crushed"></a>

### 1. Crushed, folded and broken regions

**The problem.** Where papyrus is pressed together, neighboring sheets blur into one. Other parts are sharply bent, torn or broken. Quality changes from place to place: "A scan can hold excellent regions and nearly-impossible-to-unwrap ones in the very same volume" [VC-OpenProblems2026].

**Why it is hard.** Dense papyrus "scatters the beam into haze that no downstream algorithm may fully undo" [VC-OpenProblems2026] ([Chapter 7](07-xray.md#ch-xray)). Where two sheets really touch, there may be no gap to find. In one part of PHerc. 139, the place where two traced sheets touch held about as much material as one sheet, not two, even at 1.129 µm (this project, a development test, [finding 33](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/FINDINGS.md)).

**What was tried.** The winning text of PHerc. 846A came from "an extraordinarily dense region of the scroll", and its finders finished the sheet by hand [VC-PHerc846]. For PHerc. 358 the winners wrote scripts that follow one face of the sheet through a fold [VC-PHerc358]. In the crumpled core of the same scroll, Andreas Hadjinicolaou grew patches along the sheet direction that a new model of the team predicts. They can be trusted for about 3 mm ([herculaneum-core-peel](https://github.com/AndreasHad04/herculaneum-core-peel), author's own score).

**Where it stands.** Open. We know of no automatic method that does this reliably.

**Solved when** test blocks are picked by a rule before anyone looks, people or a finer scan mark every sheet in them, and an automatic tracer that saw neither stays on the right sheets.

**First step (browser).** Look at the picture pair of one crushed region at 7.91 µm and 2.4 µm on the [official page](https://scrollprize.org/2026_open_problems). Then open both kinds of scan through the Neuroglancer links on the [PHerc. Paris 4 page](https://scrollprize.org/data_browser/PHercParis4).

<a id="op-switches"></a>

### 2. Staying on one sheet

**The problem.** A tracer grows a surface step by step, and "a small local error can send a traced mesh onto the wrong wrap entirely, with no easy way to recover" [VC-OpenProblems2026] ([Chapter 18](18-tracing.md#ch-tracing)).

**Why it is hard.** A patch that has jumped looks as smooth as a correct one, and the scan does not say which voxels belong to the same sheet.

**What was tried.**

- Yupeng Tang started new patches from points on older ones, in PHerc. 1447 and 814. With every surface model in the test, only 43 to 49 percent of the test points came back, and 31 to 37 percent had moved to a neighboring sheet ([comparison](https://github.com/yupengtang/vesuvius-scroll-inference/blob/main/eval/report/comparison.md)). This tests agreement, not truth.
- The author of [sheet-reseat](https://github.com/hayasheesh/vesuvius-sheet-reseat) (22 December) compared automatic patches on five scrolls with ATLAS-15k (problem 5), a reference that was not checked by hand. They were on the wrong sheet for 25 to 37 percent of it, and for 2 to 5 percent after a repair with the team's winding model (author's own score).
- GrowPatch, the tracer in VC3D, has had an optional sheet lock since 16 December (Po-Han Shih, [#2900](https://github.com/ScrollPrize/villa/pull/2900)). In the sheet-reseat test, with default settings and growth stopped early, the lock did not lower the share on the wrong sheet.
- This project released [three geometry checks](https://github.com/ChaseHendrick/Scrolls/tree/release/sheet-checks-1.0.0) on 24 December. The first measures how much of each turn of a spiral fit lies on papyrus that a surface model predicted, and compares it with the same turn moved by half a sheet. The second judges the difference between the two. Its pass mark was set on the same 8 published turns that pass it, so it is not confirmed. The third measures how much a flattening stretches the sheet. A turn that jumped to the neighboring sheet can still pass the first two.

**Where it stands.** Open. "No method yet traces a complete, correct surface through a scroll automatically" [VC-OpenProblems2026].

**Solved when** long automatic traces match sheets that people checked and the tracer never saw, on several scrolls, crushed parts included. As a control, a patch that was moved over by one sheet on purpose has to be caught.

**First step (laptop).** Grow a patch in [VC3D](https://scrollprize.org/tutorial_VC3D), grow a second one from a point on the first, and see where they part.

<a id="op-whole"></a>

### 3. A whole scroll with little human help

**The problem.** The 2027 Grand Prize asks for the whole written side of a scroll with at most 8 documented hours of human input. Hand work on general training data does not count, but that data must be published [VC-Prizes].

**Why it is hard.** All pieces must agree on which turn of the spiral they belong to, and one wrong count shifts everything behind it. The spiral fit bends an ideal spiral until it matches the evidence ([Chapter 19](19-spiral.md#ch-spiral)). Where evidence is thin, it "won't necessarily follow the true sheet surfaces" [VC-OpenProblems2026].

**What was tried.**

- **Networks that predict the turns.** One is now the standard source of sheet spacing in the official fit [VC-SpiralTutorial]. The team published three newer ones on 9, 15 and 18 December, without model cards [HF-ScrollPrize]. By Paulo Camillo's measure, the third followed the sheets well in 38 of 56 blocks from eight scrolls ([wsm-phase-check](https://github.com/pscamillo/wsm-phase-check)).
- **A fit without annotation.** Pray Apostel fitted all of PHerc. 332 with only the axis, the winding direction and a few settings given by hand. On 51 hand-traced lines it ties with the team's annotated fit: 57.0 percent of the points stayed within a quarter turn. On a second measure, automatic fiber strips, it is well behind (54.9 against 70.4 percent), and it counts about three turns fewer than the team toward the outside. The method was chosen on the same 51 lines, and the input was a 2.4 µm scan read at 9.6 µm ([windcon](https://github.com/praysimanjuntak/windcon/tree/main/experiments/annotation_free), author's own score).
- **Whole-scroll sheets made by programs.** Public tools: [ScrollFiesta](https://github.com/Hob3rMallow/scrollfiesta_public) by Ben Kyles and colleagues, [HerculeX](https://github.com/adambetka2/HerculeX) by Adam Betka, [winding-field](https://github.com/LimeGS/winding-field) by Leonel Wainer and [HercUnwrap](https://github.com/jimmylomro/hercUNet) by Jaime Lomeli-Rodriguez. Ready-made sheets exist too: [HerculeX sheets of 14 scrolls and scroll halves](https://huggingface.co/datasets/broekzak/herculex_sheets), and [turn-by-turn sheets of three scrolls](https://huggingface.co/datasets/GreenTomato5/herculaneum-winding-meshes) by GreenTomato5. The HerculeX page warns that the joins between its pieces, and their order, are approximate.
- **Two tools of this project.** [slicechains](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/tools/slicechains.md) finds the winding direction: right on 9 of 12 scrolls, no answer on 3. [windlabel-box](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/tools/windlabel-box.md) counts turns inside a small box. Of its steps that could be judged, 95 to 98 percent matched published hand windings. But only a small share of the steps could be judged, and cutting steps at random scored almost as high (up to 93 to 95 percent). Fed to the spiral fit of PHerc. 172, its counts made the fit worse. The surface model it starts from, m7, had been trained on pieces of all three scrolls in these tests, so none of them was new to that model ([correction of 24 December 2026](https://github.com/ChaseHendrick/Scrolls/pull/477)).

**Where it stands.** Open. We found no public whole-scroll result at 8 to 9 µm that has been checked from end to end and shown to be correct.

**Solved when** hand-traced lines are hidden before any setting is chosen, several scrolls are unrolled with every human hour logged, and nearly all points of the hidden lines land on the right turn.

**First step (strong graphics card, about a weekend).** Run the [spiral tutorial](https://scrollprize.org/tutorial_spiral) on about 1,000 slices. It needs Python 3.14 or newer, an NVIDIA card or a Mac with an Apple chip, and about 90 GB of inputs.

<a id="op-fibers"></a>

### 4. Following fibers

**The problem.** Papyrus is made of long plant fibers. A fiber stays on its sheet, so a traced fiber says which points belong together. The official wish is "a tracer that confidently follows fewer fibers correctly" [VC-OpenProblems2026].

**Why it is hard.** Fibers break, touch and cross, and they are also what blurs the scan in dense places.

**What was tried.** Since 29 October a whole volume can be traced (Hendrik Schilling, [#2359](https://github.com/ScrollPrize/villa/pull/2359)). Since 1 November VC3D can trace the fibers of a chosen zone (Samir Lerognon, [#1934](https://github.com/ScrollPrize/villa/pull/1934)). Praveen Perera published fibers for 20 scrolls [VC-Winners].

TAUIL-Abd-Elilah tested the team's tracer on PHerc. 139 and 1451 ([fibre-fit](https://github.com/TAUIL-Abd-Elilah/fibre-fit), author's own score). At its default setting, 28 and 32 percent of the runs were still right after 10 mm, and 1 percent were on a wrong sheet. Set to run longer, 79 and 77 percent were right, and 16 and 11 percent were on a wrong sheet. The longer runs also helped a spiral fit more: the share of hidden hand-traced fiber that the fit kept on one turn rose from 0.103 to 0.170 on PHerc. 1451 and from 0.096 to 0.129 on PHerc. 139. These low shares describe the fit, not the tracer.

**Where it stands.** Moved a lot, not solved. The right setting depends on the use. Set to run long, the tracer was on a wrong sheet after 1 cm in about one run in seven.

**Solved when** a tracer is scored on hidden hand-traced fibers, by how far it runs before its first wrong step, for each scroll and region, and its fibers improve an unwrapping that is checked against hand-checked sheets.

**First step (laptop).** Follow one fiber for 1 cm with the line annotation tool in [VC3D](https://scrollprize.org/tutorial_VC3D). Start again at the far end and see if you come back the same way.

<a id="op-labels"></a>

### 5. Labels for the sheet surface

**The problem.** Networks learn where the papyrus surface is from examples. The examples are "enormously valuable, but approximate", and "label quality is now one of the main unwrapping bottlenecks" [VC-OpenProblems2026] ([Chapter 17](17-surface.md#ch-surface)).

**Why it is hard.** Drawing labels is slow. In crushed places, where they are needed most, even people are unsure.

**What was tried.**

- A Kaggle contest with $200,000 in prizes ran from November 2025 to March 2026 [VC-Winners]. The surface model m7, which many tools here use, is part of its winning solution [VC-OpenProblems2026].
- Samir Lerognon published [ATLAS-15k](https://huggingface.co/datasets/Qualzz20/ATLAS-15k) on 27 November: 14,678 patches of the written side from 28 scrolls, about 2,306 cm² [VC-Winners]. [ATLAS-30K](https://huggingface.co/datasets/Qualzz20/ATLAS-30K) followed on 22 December. Coverage is uneven: ATLAS-15k has 2,022 patches from PHerc. 800, but only 6 from PHerc. 1451.
- Several tools move existing labels onto the sheet: RectoRefine in [ScrollFiesta](https://github.com/Hob3rMallow/scrollfiesta_public), [scroll-label-snap](https://github.com/aqsnyder/scroll-label-snap) by A.Q. Snyder, vc_objrefine in VC3D by Hendrik Schilling, the [recto solver](https://github.com/nestorvfx/RectoLocalScrollSolvers) by Mihajlo Nestorović, and this project's [labelsnap](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/tools/labelsnap.md). With labelsnap, 71 and 79 percent of the points on two scrolls lay within one voxel of the face seen in a finer scan, against 24 percent before. On a third sample, PHerc. 9B, a clear gain was not shown.

**Where it stands.** The number of labels is less of a limit now. Checked labels in crushed regions still are.

**Solved when** labels in regions picked beforehand agree with an independent finer scan to about one voxel, and a copy shifted on purpose scores clearly worse. The same network, trained on the better labels, must also trace crushed regions better than before.

**First step (laptop, some Python).** Load one patch with the short example on the [ATLAS-15k page](https://huggingface.co/datasets/Qualzz20/ATLAS-15k) and look at the scan on its surface.

## Finding the ink

<a id="op-transfer"></a>

### 6. Ink models that work on a scroll they never saw

**The problem.** A model that finds ink in one scroll may find nothing in the next. Most scrolls have no labels of their own.

**Why it is hard.** The signal in the scan may be weak, the surface or the labels may be slightly off, or the ink itself may differ, "and sometimes we have no explanation!" [VC-OpenProblems2026].

**What was tried.** This problem has moved the most since October. The texts of PHerc. 343, 211 and 358 were found with models that were not trained on those scrolls [VC-PHerc343] [VC-PHerc211] [VC-PHerc358]. For PHerc. 846B, Domenico Russo's public reader-v3 was enough [VC-PHerc846]. For PHerc. 306B and 846A the winners also trained on other parts of the same scroll [VC-PHerc306B] [VC-PHerc846]. Priyank Aranke, the winner for PHerc. 211, wrote that training data "mattered much more" than the design of the network. Labels carried over from fine scans to 9 µm scans were "likely the single biggest driver" of the gain [VC-PHerc211].

**Where it stands.** It works on patches of some scrolls. The challenge's home page still says that models trained on one scroll "rarely transfer to the next" [VC-Home]. On 23 December, 16 scan volumes in which nothing had been read were still on the First Letters list [VC-Prizes]. That prize closed a day later [VC-FirstLettersClosed]. On 28 December the challenge announced first letters in four of the 16: PHerc. 125, 257, 1218 and 1545 [VC-SantaLetters].

**Solved when** one model with fixed settings is published first and then run on a list of scrolls that played no part in its training or its settings, and papyrologists can read lines on most of them.

**First step (strong graphics card).** Do the [ink tutorial](https://scrollprize.org/tutorial5). It needs Linux (or WSL2 on Windows), an NVIDIA card and about 25 GB of data. The first training run takes about 1.5 hours on an H100, a data center card. Then try your model on a labeled segment of another scroll and compare.

<a id="op-3d"></a>

### 7. Ink straight from the 3D scan

**The problem.** Most ink models need a traced and flattened sheet. A 3D model would mark the ink in the raw scan, once per scroll, and any sheet traced later could look it up [VC-Ink3DPrize].

**Why it is hard.** The model has to find the sheets by itself inside a small cube. Good examples are rare too: photographs of fragments show where ink is on a page, but not how deep it lies in the scan.

**What was tried.** Forrest McDonald released 3D ink volumes of about 50 scans in October 2026 ([ink96](https://dl.ash2txt.org/community-uploads/forrest/ink3d/)). On 6 December the prize announcement named two public models, stos and gambiarra, both made for finer scans [VC-Ink3DPrize]. [incrop-3d-ink](https://github.com/Grudgeboy/incrop-3d-ink) by Grudgeboy (13 December) takes another way: it finds the sheets inside the cube and runs a flat reader on them. ink3d builds on it.

These scores all come from one small patch of PHerc. 841. The two methods without a traced sheet that score well chose their settings on that scroll:

| Method | Needs a traced sheet | AUC |
|---|---|---|
| Reader-v3 | yes | 0.875 |
| vesuvius-3d-ink by Yupeng Tang | no | 0.876 |
| [ink3d](https://github.com/ToukoUrsin/ink3d) by ToukoUrsin | no | 0.791 |
| stos, on the 2.4 µm scan | no | 0.571 |
| stos, on the 9.4 µm scan | no | 0.550 |

The Reader-v3 and stos rows are by DeepakEz ([#2877](https://github.com/ScrollPrize/villa/pull/2877), open), the others are the authors' own scores. On other scrolls ink3d reports 0.786 (PHerc. 1447) and 0.565 (crushed PHerc. 846A, where a reader with a traced sheet gets 0.72). Its author writes: "We show no legible text".

On 24 December Ooze1317 published a [model made for the prize](https://huggingface.co/Ooze1317/vesuvius-3d-ink-2027), with weights and part of its [training data](https://huggingface.co/datasets/Ooze1317/vesuvius-3d-ink-2027-data); its card describes the code, but the code was not in either repository when we looked. Inside each small cube the method finds the sheets with m7, runs flat readers on them and adds a second model that works directly in 3D. It reports an AUC of 0.878 on one traced page of PHerc. 841, without using that trace (author's own score).

A good score can mislead. In a test by loganspitler-oss on the same patch, a model called [stos-distill](https://github.com/IKKO-Ohta/stos-distill) scored 0.672 at the sheet, 0.655 about 84 µm to one side of it, and 0.591 to the other ([ink-depth-check](https://github.com/loganspitler-oss/ink-depth-check)). So a score alone does not prove that the ink sits on the right sheet.

**Where it stands.** Open. The prize of $150,000 closes on 10 January 2027, and there is no winner yet.

**Solved when** one method, unchanged for every scroll, gives readable lines in most of the 13 regions kept back for judging, with the ink on one sheet only. The prize's own bar is a first proof: at least ten consecutive letters in at least five of these regions [VC-Prizes]. As a control, read at a wrong depth on purpose: the letters should go away.

**First step (no computer power needed).** Read the [ink-depth-check](https://github.com/loganspitler-oss/ink-depth-check) page and see how much of a score is left when the reader looks at the wrong depth.

<a id="op-noink"></a>

### 8. No ink, or ink that was missed?

**The problem.** An empty ink map can mean two things. The signal "may be absent, or it may be present but not yet exploitable" [VC-OpenProblems2026].

**Why it is hard.** For a closed scroll nobody has the answer key. A cut-off that suits one scroll can also hide the ink of another: with one public model, a value taken from a training page of PHerc. 139 found only 2 to 4 percent of the ink that people had marked on PHerc. 841 (this project, [finding 3](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/FINDINGS.md)).

**What was tried.** Mostly waiting for better models. History warns against early verdicts: in July 2025 the challenge's master plan said that "ink remains elusive in all our new data" [VC-MasterPlan]. Text has since been read in several scrolls scanned that year.

**Where it stands.** Open. We found no accepted test. The official page lists "stronger diagnostics" among the things that would help, and asks how to reliably tell "no ink" apart from "no ink recovered yet" [VC-OpenProblems2026]. It counts in practice: under the Grand Prize rules an area without text is not legible unless the team accepts an explanation [VC-Prizes].

**Solved when** a method is given pages with known text and papyrus that is known to be blank, without being told which is which, and says for each how much ink it could have missed.

**First step (browser).** Open a hand-labeled page in the [HercuLabels viewer](https://huggingface.co/spaces/Dreamskid/herculabels-viewer) by dreamskid, for example w058 of PHerc. 1447. Switch between the marked ink and the ink map, and count what the map misses.

<a id="op-false"></a>

### 9. Real letters, or invented ones?

**The problem.** Models can draw letter shapes where there is no ink. "The larger your model's window size, the easier it is for it to invent plausible letterforms instead of recovering real ink" [VC-Prizes].

**Why it is hard.** Fibers and cracks look like strokes, and people who hope to see letters see them.

**What was tried.** The prize rules allow large windows, but the entrant must show that the text is not invented [VC-Prizes]. The winners of PHerc. 358 fed the layers in reverse order, and the lines disappeared. Three models showed the same lines, though one of them was fine-tuned from another [VC-PHerc358]. The author of [first-letters-field-notes](https://github.com/cabbry/first-letters-field-notes) tested five checks on public data. Only two held: the reverse order, used only to reject, and a rule for letter size. In [blindline](https://github.com/GeiserX/blindline), two vision models judged 72 pieces of flat papyrus with no known text. One called 1 of them writing, the other none. The author warns that this "does not show a rate under 5%".

**Where it stands.** There are good habits, and papyrologists read independently of the finders, but there is no agreed error rate. It can be high: set to find 80 percent of the ink on one patch of PHerc. 841, ink3d also marked 35 percent of the blank papyrus, and reader-v3 with a traced sheet 17 percent ([ink3d](https://github.com/ToukoUrsin/ink3d)).

**Solved when** someone measures how many false letters turn up per 4 cm² of blank papyrus, for several window sizes and on scrolls the model never saw, while the same method still finds known text.

**First step (laptop, some Python).** Run the check in [first-letters-field-notes](https://github.com/cabbry/first-letters-field-notes) that compares a map with one made in reverse order. It needs no graphics card.

## The scan and its data

<a id="op-scan"></a>

### 10. The right scan

**The problem.** Voxel size, X-ray energy and the distance to the detector pull against each other. The team's recipe for fine scans (about 2.4 µm, 22 cm, about 78 keV) "isn't a universal recipe" [VC-OpenProblems2026] ([Chapter 8](08-scans.md#ch-scans)).

**Why it is hard.** Voxels half as wide give eight times as much data. Too much distance blurs the picture. And "no single contrast mechanism explains every scroll" [VC-OpenProblems2026].

**What was tried.**

- Finer helps: the team gets cleaner results at 1.1 µm than at 2.4 µm, but "scanning at high resolution is impractical" [VC-OpenProblems2026]. Coarser can be enough: all six prize texts of autumn 2026 come from scans with 8.64 or 9.36 µm voxels [VC-DataBrowser].
- In December, PHerc. 1447 was scanned again, at 8.139 µm and 99 keV instead of 8.64 µm and 116 keV, along with seven other objects [VC-DataBrowser]. So two recipes can now be compared on one scroll that already has ink labels.
- Raw X-ray projections of some scrolls have been public since 26 November. The team's program to turn them into volumes followed on 7 December (Sean Johnson, [#2881](https://github.com/ScrollPrize/villa/pull/2881)). By the evening of 23 December, 19 scrolls and two fragments had a new volume made from an older scan [VC-Catalog].
- Two small tests found no gain for today's readers, one from less noise ([herculaneum-scan-noise](https://github.com/AndreasHad04/herculaneum-scan-noise) by Andreas Hadjinicolaou), one from a newer reconstruction ([retrained model](https://huggingface.co/LynnHenry/ink_9um-vctomo-PHerc0172-seed42) by Marco Büeler).

**Where it stands.** Open. The question is now less how to scan finer and more how to read reliably at 8 to 9 µm, which the team says "will allow us to unlock the rest of the Herculaneum collection" [VC-PHerc306B].

**Solved when** the same piece is scanned in two ways, traced and read with the same tools, and judged by people who do not know which is which. The better recipe has to win on a second scroll as well.

**First step (browser).** On the [PHerc. 172 page](https://scrollprize.org/data_browser/PHerc0172), open volumes 20241024131838 and 20261206143101 at one spot. They are two reconstructions of the same scan.

<a id="op-size"></a>

### 11. What a whole scroll costs

**The problem.** Full scans are "too large for ordinary local workflows" [VC-OpenProblems2026] ([Chapter 25](25-compute.md#ch-compute)). Reading a library needs a chain, from scan to ink map, that is cheap enough to run hundreds of times.

**Why it is hard.** Detail and size grow together, and ink models must look at every sheet.

**What was tried.** Scans are stored in small blocks (the OME-Zarr format), so a program loads only the ones it needs. Many scans now also have a copy of about 27 percent of the size ([vc-delta3d](https://github.com/ScrollPrize/vc-delta3d) by Sean Johnson, partly built on work by this project's owner). VC3D can open such copies since 1 November ([#2412](https://github.com/ScrollPrize/villa/pull/2412)). Pray Apostel's first whole-scroll fit (problem 3) took 6.7 hours on one rented gaming card, about $2.40, from ready-made inputs. Yupeng Tang published a 3D ink volume of all of PHerc. 841 (problem 7).

**Where it stands.** Access is solved. A whole-scroll fit costs a few dollars once its inputs exist. Ink in 3D is still expensive: the author of ink3d estimates about 1,346 hours on a data center card for the 13 regions of the 3D prize.

**Solved when** someone outside the team runs the full chain on a whole scroll from the public files, within a budget stated beforehand, gets the published result, and reports the hours and the cost of every step.

**First step (laptop, some Python).** Load one small block of a scan without downloading the rest ([Chapter 23](23-formats.md#ch-formats)).

## From letters to books

<a id="op-columns"></a>

### 12. From ten letters to whole columns

**The problem.** The First Letters Prize, closed on 24 December 2026 [VC-FirstLettersClosed], asked for 10 letters within 4 cm². The Grand Prize asks for a whole scroll, with at least 70 percent of the preserved characters legible in every counted column [VC-Prizes].

**Why it is hard.** Problems 1 to 9 must be solved together, in every part of a scroll and not only in its best spot.

**What was tried.** Long stretches of three closed scrolls have been unwrapped: PHerc. 1667 (about 22 columns, all that is left of it) [VC-FirstScroll], about 70 percent of PHerc. 172 [VC-PHerc172Seventy] and about 140 columns of PHerc. Paris 4 [VC-GP2027]. Unwrapped does not mean read. The first and the third used scans of 2.4 µm. For the Grand Prize, finer scans of the scroll you submit may not be used, nor anything derived from them. Finer scans of other scrolls may be used, for example to make training labels [VC-Prizes]. The authors of the PHerc. 1667 paper write: "This workflow does not imply that all sealed Herculaneum rolls are automatically readable" [Angelotti2026a].

**Where it stands.** Open. For the 13 Grand Prize scans we found no published full column.

**Solved when** a submission meets all Grand Prize criteria. This is the clearest public test there is: 100 percent of the written side (loose outer patches under 10 percent may be skipped), at least 70 percent of the letters in each counted column legible without guessing from context, at most 8 hours of human input, and no training on the regions that are read. An award alone would not prove it, because the rules also allow awards to teams that only came closest. The prize pays $1,000,000 in all, $800,000 of it for first place, and closes on 25 June 2027 [VC-Prizes].

**First step (browser).** Take one column of [PHerc. 1667](https://scrollprize.org/firstscroll) and count the letters that you can tell apart without guessing.

<a id="op-title"></a>

### 13. The title of PHerc. Paris 4

**The problem.** Long passages of PHerc. Paris 4 (Scroll 1) have been read, but nobody knows its author or title.

**Why it is hard.** "The expected title region has shown no detectable ink so far". The ink may be different there, and the top rows are missing [VC-Prizes].

**What was tried.** A new scan at 2.4 µm showed the ink of this scroll directly [VC-FirstScroll], but not in the expected title region. Titles were found in PHerc. 172 and PHerc. 139, so a title can survive [VC-Prizes].

**Where it stands.** Open. The prize is $50,000, any scan may be used, and it closes on 25 June 2027 [VC-Prizes].

**Solved when** papyrologists can read the title in a submitted image that has no hand-drawn letters in it. A claim that it is lost would first need an answer to problem 8.

**First step (browser).** Read how [the first title](https://scrollprize.substack.com/p/60000-first-title-prize-awarded) was found.

<a id="op-library"></a>

### 14. The rest of the library

**The problem.** The collection has 659 catalog numbers for unopened material. At least 388 may hold substantial continuous text, and 179 of them may be complete or nearly complete scrolls [Angelotti2026a]. The challenge counts 52 scrolls and fragments scanned so far ([Get Started page](https://scrollprize.org/get_started)).

**Why it is hard.** Scrolls are fragile, they belong to libraries, and scanning needs time at a synchrotron. After that, every reading waits for a small group of papyrologists.

**What was tried.** The challenge's plan of July 2025 was to read "all the remaining 300 scrolls" in two to three years. That page is now marked as archived [VC-MasterPlan]. In December the team still had "a mountain of submissions to review" [VC-PHerc358].

**Where it stands.** Open. We found no current public timetable for scans or editions.

**Solved when** there is a public plan with a yearly number of scans, readings and scholarly editions, and the yearly count keeps up with it.

**First step (browser).** Pick one scroll in the [Data Browser](https://scrollprize.org/data_browser) and see how far it has come: scanned, traced, ink, text.

<a id="op-settled"></a>

## Settled since the October edition

The first edition is dated 15 October 2026. The PHerc. 343 prize came one week earlier.

| Date (2026) | What was settled | Who |
|---|---|---|
| 8 October | Readable ink in PHerc. 343 [VC-PHerc343] | Erwin Nieuwlaar |
| 2 November | Readable ink in PHerc. 306B [VC-PHerc306B] | Liam Warner and Nicola Bodill |
| 15 November | Readable ink in PHerc. 211 [VC-PHerc211] | Priyank Aranke |
| 24 November | Readable ink in PHerc. 846A and 846B [VC-PHerc846] | Jeff Chen and David Chen (846A), Brian Koenders (846B) |
| 17 December | Readable ink in PHerc. 358 [VC-PHerc358] | Jules Deret, Thibault Wagret and Luc Pommeret |
| 29 October and 1 November | Fibers can be traced automatically, over whole volumes and inside VC3D | Hendrik Schilling, Samir Lerognon |
| 27 November | A large, open set of surface patches exists | Samir Lerognon |
| 26 November to 7 December | Raw projections and a program to rebuild volumes are public | The challenge team |

The six letter prizes paid $50,000 each [VC-Winners], and the challenge's papyrologists made the readings. They settle that these scrolls have readable ink, and no more. No author or title has been announced for any of them.

<a id="op-official"></a>

## The official list

The challenge's [Open Problems page](https://scrollprize.org/2026_open_problems) is dated 14 October 2026, and its wording was last changed on 5 November ([#2450](https://github.com/ScrollPrize/villa/pull/2450)). It names seven bottlenecks ([Chapter 16](16-pipeline.md#ch-pipeline) has the table). Here they are problems 1 (compressed regions), 2 (sheet switches), 3 and 4 (no built-in connectivity), 5 (approximate labels), 6 (transfer between scrolls), 7 (ink depth) and 11 (data scale).

**How work is judged.** Work that makes one of these problems easier can win a Progress Prize. The best entry each month gets $20,000, and the next deadline is 31 December 2026. The rules ask for side-by-side comparisons "on diverse real data" and discourage "standalone analytic, auditing or evaluation tools" [VC-Prizes]. So a good test is worth most when it comes with the tool that it improves.

## Smaller open questions

- **How do you choose an ink model for a scroll without labels?** "Different checkpoints behave a bit differently on different segments" [VC-InkTutorial]. Many people run several, for example with [ink-sdk](https://github.com/LimeGS/ink-sdk) by Leonel Wainer and Paulo Camillo. We found no rule that picks the best one.
- **Can ink be found without any training?** Oleksandr Korotetskyi and Michal Haindl tried ten classical texture measures on PHerc. 172, whose ink is unusually visible. On the 25 letters used to choose them, they agreed with an existing ink map better than plain brightness did. On five other scrolls there was no useful gain ([preprint, 20 November 2026](https://zenodo.org/records/24391747)).
