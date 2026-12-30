<a id="ch-ink"></a>

# Ink Detection {#ch-ink}

> **Chapter summary.** Ink detection is "signal recovery, not reading": a model looks at a small patch of a surface volume and predicts, per pixel, the probability of ink. Labels began with fragments photographed in infrared, grew through crackle annotation and the 2023 TimeSformer models, and now come from conservative iterative pseudo-labeling. In 2026 the main families are scroll-specific 2.4 µm models, cross-scroll hybrid 3D to 2D models at about 9 µm (ink_9um and the community's reader-v2 to reader-v4), the team's Hecate, which places ink in depth, and native 3D models (stos, gambiarra), for which a $150,000 prize runs until 10 January 2027. Small windows, held-out validation, reversed-depth controls and papyrological review are the safeguards against hallucination.

## The problem

"The carbon ink and the carbonized papyrus have almost the same density, so in an X-ray scan the ink is nearly invisible to the naked eye." On a detached fragment, letters are faint in color photographs, "crisp and legible" at 1000 nm infrared, and nearly gone in CT [VC-InkTutorial]. The remaining signal varies: in PHerc. Paris 4 ink "often shows up as a crackle, a texture like cracked mud, raised slightly above the papyrus"; elsewhere "the signal is more subtle and heterogeneous" [VC-InkTutorial]. The master plan noted in 2025 that the signal amplified in the first two readable scrolls "corresponds either to large morphological cracks or to brighter spots under X-ray, indicating a higher concentration of metals", and that models trained on those cues did not perform well on other scrolls [VC-MasterPlan]. [Chapter 5](05-inks.md#ch-inks) covers the physics and chemistry.

Two tasks are distinguished [VC-OpenProblems2026]:

- **ink detection:** "decide whether ink is present in a region";
- **ink segmentation:** "locate the ink precisely, ideally in 3D".

## How a model is trained

"We train the model by picking a pixel in a binary label image, sampling a subvolume around the same coordinates from the surface volume, and backpropagating the known label" [VC-InkTutorial]. The data layout of a training segment [VC-InkTutorial]:

| File | Content |
|---|---|
| x.tif, y.tif, z.tif, meta.json | tifxyz surface geometry |
| `<segment>.zarr` | surface volume |
| `<segment>_inklabels.zarr` / `.tif` | binary ink labels |
| `<segment>_supervision_mask.zarr` / `.tif` | where labels are trusted; only these pixels contribute to the loss |
| `<segment>_validation_mask.zarr` (optional) | held-out region for metrics |

The tutorial's 2.5D configuration uses `mode: "flat"`, a `vesuvius_unet` with max projection over depth, patches of 64 x 256 x 256, 20,000 iterations at learning rate 0.01 in fp16, and takes "about an hour and a half on a single H100" [VC-InkTutorial]. Inference slides overlapping windows (50 percent overlap, Hann blending) and writes a grayscale TIFF; a full segment takes "on the order of an hour on a single GPU" [VC-InkTutorial]. Since 21 October 2026 training also runs on Apple-silicon Macs (#1927), and inference can average several checkpoints in one pass with `--ensemble-checkpoint` (#2004) [Villa-2026-12-23].

## Lineage of models

| Year | Model or method | Key facts | Source |
|---|---|---|---|
| 2019 to 2023 | EduceLab ink-id | ML on fragment CT with infrared labels (Stephen Parsons) | [VC-FirstLetters] [Parsons2023] |
| 2023 | Kaggle ink-detection winners | ten open solutions on fragments; resolution gap to scrolls noted | [VC-Winners] [VC-InkFollowupWinners] |
| 2023 | crackle-trained models | Casey Handmer's crackle; Luke Farritor's iterative labeling | [VC-FirstLetters] |
| 2023 | domain transfer | Youssef Nader: unsupervised pretraining on scroll data, fine-tuning Kaggle models | [VC-FirstLetters] |
| 2023 to 2024 | Grand Prize ensemble | three architectures, strongest images from a **TimeSformer** model (64 x 64 window) | [VC-GrandPrize] |
| 2024 | 3D ink detection | Ryan Chesler, $20,000 progress prize | [VC-Winners] |
| 2025 | generalist "ink hound" | curriculum from exposed fragments to hidden layers to closed scrolls | [VC-MultipleScrolls] |
| 2026 | PHerc. 1667 iteration 0 to 5 | ResNet3D-50 backbone from Kinetics-700 weights, 2D U-Net decoder; six checkpoints with growing pseudo-label coverage | [VC-OpenProblems2026] |
| 2026 | ink_canonical_2um | "the current ink detection model, which works on 2.4 µm data"; a 3D ResNet-152, not the ResNet3D-50 of the PHerc. 1667 paper | [VC-OpenProblems2026] [HF-InkCanonical] |
| 2026 | ink_9um | hybrid 3D stem plus 2D U-Net, trained on aligned labels from PHerc. 139, 1667, Paris 4 and 814 at about 9 µm; seeds 42 and 43; seven checkpoints each; published August 2026 | [VC-InkTutorial] [HF-ScrollPrize] |
| 2026 | 3D ink, ink_3d_dino_guided | native volumetric ink for PHerc. 172 "on-par with the 2.5D" state of the art; DINO-guided 3D ink segmentation for PHerc. Paris 4 | [VC-WeAreCooking] [VC-OpenProblems2026] |
| 2026 | Hecate | ink model by Giorgio Angelotti, published September 2026 for 2.4 µm and 9.6 µm; made from ink_canonical_2um; gives a 2D map and a 3D ink volume inside the render; community speed-ups (single pass, about 35 percent faster) | [VC-PHerc343] [HF-Hecate] [VC-Winners] |
| 2026 | reader-v2 | Domenico Russo: "an ink model distilled onto native 9.6 µm volumes, now seeing wide use in the community" | [VC-Winners] |
| 2026 | dense_native | Erwin Nieuwlaar's fine-tune on PHerc. 139 | [VC-PHerc343] |
| 2026 | v8-in | Youssef Nader, September: ResNet3D-50, 64 x 64 window, 24 layers, trained on 508,000 patches from 16 segments; used to find the first letters in PHerc. 1447 | [V8in2026] [VC-PHerc306B] |
| 2026 | TRACE v3B | Jashanjot Singh Gill and Nhat Nam Tran, September: ink_9um trained further on real coarse scans, with the team's 2.4 µm predictions as targets | [TRACE2026] [VC-PHerc306B] |
| 2026 | reader-v3 | Domenico Russo, October: reader-v2 trained further on larger tiles (384 instead of 128 pixels); by November "now used in the majority of First Letters submissions" | [ReaderV3] [VC-Winners] |
| 2026 | Studio | Priyank Aranke, October: residual 3D U-Net on 16 planes, trained from scratch, first on PHerc. 814, 841 and 9B | [Studio2026] [VC-PHerc211] |
| 2026 | gambiarra | the team, October: 3D U-Net for raw CT of PHerc. Paris 4 only, 2.4 µm in, 4.8 µm out | [HF-Gambiarra] |
| 2026 | reader-v4 | Domenico Russo, November: trained from thin stroke centerlines, with everything else left "unlabeled" instead of blank | [ReaderV4] [VC-Winners] |
| 2026 | stos | Elian Rafael, December: 3D U-Net for raw CT, trained on 3D scribbles from six scrolls, 2.4 µm in, 9.6 µm out | [HF-Stos] [VC-Ink3DPrize] |
| 2026 | reader-v5 | Domenico Russo, 22 December: takes 21 layers, stays in 3D and finds the depth of the ink for each spot | [ReaderV5] |

**TimeSformer** is a video transformer with divided space-time attention [Bertasius2021]; applied to surface volumes, the depth axis takes the place of time. It produced the strongest Grand Prize images [VC-GrandPrize]. The ResNet3D choice is explained by the challenge: "A video clip and a CT volume are both fundamentally 3D data ... so a 3D-convolutional network pretrained on one transfers surprisingly well to the other" [VC-OpenProblems2026] [Hara2018] [Carreira2019].

![Diagram of a hybrid 3D-to-2D ink model: a 17-slice surface-volume patch enters a small 3D convolutional stem, is pooled over depth into a 2D feature map, and a 2D U-Net outputs an ink probability map.](../figures/charts/ink_model_diagram.svg)
*Figure 21.1. Schematic of the hybrid 3D to 2D ink model used for ink_9um. Diagram by the editors from the description in [VC-InkTutorial]. License: CC BY 4.0 (this book).*

## Fragments as ground truth

Fragments exist because early unrolling attempts broke scrolls ([Chapter 3](03-unrolling.md#ch-unrolling)); their exposed ink can be photographed in infrared and CT-scanned, which gives a training pair: "input: CT data around the papyrus surface; label: visible ink from the photograph" [VC-OpenProblems2026]. The limitation is that "fragment labels are 2D: the photograph tells us where ink appears on the exposed surface, but not exactly where the ink signal sits in depth" [VC-OpenProblems2026]. The 2025 generalist model trained on PHerc. 500P2, 343P and 9B, registered with infrared images [VC-MultipleScrolls] [VC-Scroll4Letters].

## Iterative pseudo-labeling

The loop [VC-OpenProblems2026] [VC-InkTutorial]:

1. train on fragments (or an existing model);
2. run on a sealed scroll;
3. identify plausible traces;
4. label conservatively, painting clearly visible strokes and extending the supervision mask over strokes and clean background;
5. fine-tune and run again;
6. repeat.

On PHerc. 1667 six models (iterations 0 to 5) were trained with growing label coverage; predictions on a held-out validation region "grow steadily cleaner and more legible" [VC-OpenProblems2026]. But "it is not guaranteed to work everywhere. In some scrolls, predictions improve and then plateau. In others, current models show little or no convincing ink" [VC-OpenProblems2026].

## Cross-scroll models at 9 µm

The ink_9um models exist for "finding ink in scrolls nobody has read yet, where there are no labels to train on" [VC-InkTutorial]. Practical notes from the tutorial:

- Training labels: 24 segments on pooled 2.4 µm renders and 5 on native 9.362 µm renders, in the *ink_9um* dataset [VC-InkTutorial].
- With label smoothing 0.5 "the training targets are 0.25 for background and 0.75 for ink", so outputs occupy a compressed range; rescale as (p - 0.25) / 0.5 for display [VC-InkTutorial].
- "Run both seeds and a few different steps", and both directions [VC-InkTutorial].

Community work in 2026 benchmarked "all 14 released 9 µm ink checkpoints" and retrained from dense teacher labels (Domenico Russo), tested checkpoint averaging (Armando Gaona de Stefani) and ensembling (Alex Clark), fixed an ink-training leakage bug (Miika Kestilä), and filtered pseudo-labels by DINO similarity (ProbeGuide, Sebastien Chicoineau) [VC-Winners]. The PHerc. 343 first letters came from the average of four such models, none trained on PHerc. 343 [VC-PHerc343].

### What the autumn of 2026 added

Between 8 October and 17 December 2026 the team announced six First Letters prizes [VC-Winners]. The announcements name the ink models behind each winning image. The readings themselves are the work of the papyrology team. The last four prizes followed on 28 December and are not in the table: by the winners' accounts, PHerc. 125 used a Studio model and reader-v3, PHerc. 257 and 1218 used Studio models, and PHerc. 1545 used Studio and reader-v3 [VC-SantaLetters].

| Scroll (announced) | Ink models | Trained on the same scroll? |
|---|---|---|
| PHerc. 343 (8 October) | the average of four 9 µm models | no [VC-PHerc343] |
| PHerc. 306B (2 November) | the product of TRACE v3B and *A-hn*, a fine-tune of v8-in, so that a pixel shows as ink "only where both agree" | A-hn partly, on machine labels from other parts of the scroll [VC-PHerc306B] |
| PHerc. 211 (15 November) | Studio | no [VC-PHerc211] |
| PHerc. 846B (24 November) | reader-v3, as released | no fine-tuning mentioned [VC-PHerc846] |
| PHerc. 846A (24 November) | an ensemble of three models: fine-tunes of reader-v3 and v8-in, and the much smaller *HercUeNet* | yes, on other segments of the scroll [VC-PHerc846] |
| PHerc. 358 (17 December) | *inkfond*, a reader-v3 fine-tuned on PHerc. 1447; the same letters also show with Studio | no [VC-PHerc358] |

The table follows the announcements. For PHerc. 846A the winners' own repository, read on 23 December, differs: there the ensemble is made of fine-tunes of Studio, reader-v3 and v8-in, and the original HercUeNet model is called retired [HercUeNet2026].

Three ideas stand out:

- **Teach a coarse model with a fine scan.** Where a papyrus was scanned at both 2.4 and 9 µm, the ink map of the fine scan can serve as the training target for the coarse one. TRACE works this way [TRACE2026]. Priyank Aranke called it "likely the single biggest driver" of his result, and found that "the training data mattered much more" than the architecture [VC-PHerc211].
- **Choose the training scrolls by likeness.** Aranke compared scans with a self-supervised 3D model and trained first on the scrolls most like the unread ones, PHerc. 841, 814 and 9B [VC-PHerc211].
- **Label less, but label what is certain.** Domenico Russo's ScribblePU trains from "scribbled strokes with no negative labels": the unmarked area counts as unknown, not as blank. Reader-v4 was trained with it [VC-Winners] [ReaderV4].

**How to read published scores.** Nearly every number for these models comes from its own author, on test pages, labels and settings that the author chose. Some examples, all authors' own scores:

- TRACE v3B reached an AUC of 0.84 to 0.87 on three segments of PHerc. 841, a scroll it never trained on, against 0.71 to 0.75 for one ink_9um checkpoint. The authors add that they picked the released checkpoints on the same held-out segments, and that the two ink_9um seeds alone differ by up to 0.04 [TRACE2026].
- Reader-v3 marked 30.4 percent of the background as ink in two unseen scrolls at a fixed recall, against 35.3 to 38.8 percent for reader-v2, Hecate and v8-in [ReaderV3]. Its author's caution applies to all such figures: they "rank readers, they do not prove text anywhere".
- Reader-v4, the later model, is "statistically indistinguishable" from reader-v3 in detection; what changes is the look of the strokes [ReaderV4].
- Rectina m4 and Argus V3, two $500 prize winners of November 2026, score slightly above reader-v3 in their authors' tests [Rectina] [ArgusV3]. For Rectina m4 the gain is "a few thousandths of AUC on one run", so its author claims no ranking.

Do not line these numbers up in one table: the labels and masks differ even where the scroll is the same. Since 14 December 2026 the progress prize rules ask ink entries for before and after images "on several different scrolls", next to existing methods, "not just on one cherry-picked region" [VC-Prizes] [Villa-2026-12-23].

## Native 3D ink

Three kinds of model are easy to confuse [VC-Ink3DPrize]:

- **2.5D**, such as reader-v3 and the rest of the ink_9um family: a surface volume goes in, a flat ink map comes out.
- **Hecate**: the same surface volume goes in, but the ink comes out as a 3D volume inside it, next to the usual flat map. It is meant to pick out the middle sheet of the render, which its card calls "an intended behaviour rather than a guarantee" [HF-Hecate]. Its 9.6 µm version reads 16 layers that lie 9.6 µm apart, and its script does not resample. Since 24 December 2026 a small converter, *hecateprep*, brings a surface volume to that grid and puts the finished map back. It comes from the Scrolls project, which hosts this book, and is partly a port of Erwin Nieuwlaar's code. So far it has been tested on made-up data only [Scrolls-Hecateprep].
- **Full 3D**: a raw cube of the scan goes in, with no mesh, and the model must find by itself which surfaces carry ink.

Two native modes exist in the training code: `full_3d`, and `full_3d_single_wrap`, which adds a channel marking the segment's own wrap "so the model isn't confused where neighboring wraps pass through the same crop", the mode "to prefer" [VC-InkTutorial]. In high-resolution PHerc. Paris 4 scans "ink-bearing deposits become visible enough to support direct volumetric segmentation" [VC-OpenProblems2026]. A self-distillation trainer produces four classes (background, vertical fiber, horizontal or angular fiber, ink) from raw CT with no ground-truth labels, using frozen fiber and ink teachers, watershed splitting and PCA orientation [VC-OpenProblems2026]. The March 2026 post anticipated that "3D ink detection will, at some point, become the baseline" [VC-WeAreCooking].

### The 3D Ink Detection Prize

On 1 December 2026 the challenge put $150,000 on that step [Villa-2026-12-23], for "the best model that detects ink directly in the 3D CT volume, without relying on a segmentation", with a deadline of 10 January 2027 [VC-Prizes]. The reasoning: a 3D ink volume is computed once per scroll, and every later mesh can sample it, while today each new segment needs its own run; and ink seen in 3D can show whether a mesh follows the right sheet [VC-Ink3DPrize]. The main rules on 23 December 2026 [VC-Prizes]:

- The input is a single crop of at most 2.5 mm on each side. Nothing from outside the crop may be used, with two exceptions: the umbilicus, and simple blending of overlapping crops. The method may predict surfaces or fibers inside the crop.
- The same weights and settings must serve every scroll.
- The highest third of each Grand Prize scroll volume is reserved for judging. No data from it, or from any other scan of the same part of the scroll, may be used in training, and no model that was trained on it, except the team's dinovol checkpoints; the ATLAS-15k surface patches may be used only outside the reserved thirds.
- A winner is expected to show at least ten consecutive letters in at least five of the reserved thirds. Among those that do, the method with the most readable text wins, as judged by papyrologists.
- Code, weights and training data must be public by the deadline.

### Where full 3D stands

The announcement named two public models. Both work on scans of about 2.4 µm, not on the 8 to 9 µm of the Grand Prize scans [VC-Ink3DPrize]:

- **stos** ("scribble-to-scribe", by Elian Rafael) is a 3D U-Net with 25.6 million parameters [HF-Stos]. Its labels are scribbles: a person draws short ink and no-ink marks in 3D or onto a mesh, the model learns from them, and the marks are then grown along its predictions to make more labels. It was trained on PHerc. 1667, 139, 814, 9B, 500P2 and Paris 4, none of them a Grand Prize scroll [HF-Stos] [VC-Ink3DPrize]. On a 9 µm scan that is enlarged and matched in brightness it "already finds some signal", but the team says that it does not handle such scans natively [VC-Ink3DPrize].
- **gambiarra** is a 3D U-Net with about 24.5 million parameters for PHerc. Paris 4 alone. Its card warns that the output "is an ink score, not a calibrated probability" and that no threshold is supplied [HF-Gambiarra].

"The question now is whether 3D ink detection can work across many scrolls it has never seen" [VC-Ink3DPrize]. At 9 µm the first public answers are modest. The contributor AndreBurnt fine-tuned stos for native 9 µm scans and published the author's own tests in detail [Lift9]. On PHerc. 841, which was kept out of training but helped to choose the released version, the AUC rose from 0.545 to 0.582, where 0.5 is chance; the 95 percent interval of that gain still includes zero. On PHerc. 1447, "every 3D model is near chance": the best version reached 0.547, while v8-in, which reads a rendered surface, reached 0.836. The author calls this last comparison unfair, partly because a model had helped to refine the labels, but takes it as a sign that the ink is in the scan and that these 3D models do not find it yet. Other public projects take a detour. They predict the sheets inside the cube with the help of the team's winding surface model, peel each one flat, run 2.5D models on it, and put the ink back into the cube [WSMPeel] [TriGeoInk3D]. Their authors report higher scores, on 20 to 38 test crops of their own choice. The prize had not been awarded on 23 December 2026 [VC-Prizes].

## Resolution

"We have evidence that working on 1.1 µm data yields cleaner results than 2.4 µm data. But scanning at high resolution is impractical" [VC-OpenProblems2026]. The example given: at 1.1 µm "]οὐδὲ γὰρ ]τὰ μέλλοντα τελεῖϲθαι πρ[" is legible where at 2.4 µm only "τὰ μέλλοντα" is [VC-OpenProblems2026]. The Scroll 4 rescan at 2.4 µm turned "zero evidence of letters" into readable text [VC-Scroll4Letters]. The autumn 2026 results show that coarse scans can be enough: the images for PHerc. 343 and 358 were made at 8.64 and 9.36 µm [VC-PHerc343] [VC-PHerc358]. Scans at 8 to 9 µm are "relatively practical and affordable to acquire", and reliable ink detection on them is what the team says will "unlock the rest of the Herculaneum collection" [VC-PHerc306B]. A topography study found median Dice falling from 0.89 at 0.34 µm to about 0.47 at 10.88 µm ([Chapter 5](05-inks.md#ch-inks)) [Angelotti2026b].

## Guarding against hallucination

The safeguards, as stated by the challenge or used by prize winners:

- **Small windows.** "The model only sees small local patches, smaller than a full letter, so it cannot learn to 'draw' plausible letterforms" [VC-InkTutorial]. The 2024 rules "strongly discourage" windows larger than 0.5 x 0.5 mm, 64 x 64 pixels at 8 µm [VC-GPSubmissions2024]; the 2027 rules say "the larger your model's window size, the easier it is for it to invent plausible letterforms instead of recovering real ink" and require demonstrating real text, for example on parts of a scroll kept out of training [VC-Prizes]. In practice windows have grown. Reader-v3 works on tiles of 384 pixels, about 3.6 mm at 9.36 µm (editors' arithmetic). Its author therefore cut gaps into real strokes to see whether the model would close them, compared open letters with a finer scan, and read the layers backwards; in his examples the gaps stayed open and the backward reading lost the letters [ReaderV3].
- **Reversed depth.** Feed the layers in the opposite order: real ink should go away. The winners of PHerc. 358 used this as their check for false positives [VC-PHerc358]. Those of PHerc. 306B shuffled the layers instead, and the dark pixels in their image fell from 8.6 to 0.00 percent [Ahn2026]. TRACE's authors report near-chance scores for every model they tested when the order is reversed [TRACE2026].
- **Decoy training.** Part of the training labels for A-hn came from PHerc. 306B itself, so its makers also trained a copy on labels shifted by 3.5 x 3.0 mm. They report that its output was only a blur [Ahn2026].
- **Not OCR.** "It is not given Greek words, transcriptions, dictionaries, or language-model targets" [VC-OpenProblems2026].
- **Conservative labels and held-out validation** [VC-InkTutorial].
- **No overlap** between training and prediction regions, "for every learned stage of the pipeline", fixed and reported seeds, public datasets and experiment tracking [VC-Prizes].
- **Convergence** of independent methods on the same text [VC-GrandPrize]. *Interpretation: a shared ancestor makes agreement worth less. Inkfond and Argus V3 are both fine-tunes of reader-v3, which was itself trained on from reader-v2; and TRACE v3B, half of the PHerc. 306B product, was also one of the four models that made the training labels for the other half, A-hn [VC-PHerc306B].*
- **Papyrological review.** "Machine output is never treated as a substitute for reading" [VC-InkTutorial].

## Diagnosing failure

Why do ink models "not generalize well to some scrolls/segments"? "This varies from case to case (and sometimes we have no explanation!)", says the open-problems page. Its examples: the scan may not capture the signal strongly enough; the surface may be slightly misplaced; labels may not match the true ink location; the model may miss the right features; ink may differ across scrolls [VC-OpenProblems2026].

Until 5 November 2026 the page went further. "The right conclusion here is neither 'the scan failed' nor 'the model failed'", it said; the signal may also be present but "below the current pipeline's ability to use it", and so "better diagnostics matter just as much as better models". That text is still in the page's history (#2450) [Villa-2026-12-23].

Before blaming the ink, rule out the handling: a page turned at an angle, a shifted depth, a wrong scale or a faulty reduced level can each spoil an ink map ([Chapter 20](20-flatten.md#ch-flatten)).
