<a id="ch-surface"></a>

# Surface Prediction {#ch-surface}

> **Chapter summary.** Surface prediction labels each voxel as papyrus recto surface or background, producing the cue that meshing follows. The standard architecture is a 3D U-Net, and since the 2025 to 2026 Kaggle competition, nnU-Net ensembles trained for very long schedules. Predictions are not final geometry: holes, mergers and sheet switches remain, and approximate training labels are now a main bottleneck. In the last quarter of 2026 the new public work went into larger label sets (ATLAS-15k), networks that predict the surface together with its winding, and models that correct an existing surface.

## The task

"A common starting point for surface localization is semantic segmentation: assigning a class label to every voxel: either it's the recto surface of the papyrus, or the 'background'" [VC-OpenProblems2026]. The **recto** is the written surface with horizontal fibers, "always rolled facing inward, toward the center of the scroll"; the **verso** is the back, where fibers run vertically [VC-OpenProblems2026].

The output is "a dense 3D prediction that later steps can use as geometric cues", not "a finished scroll surface" [VC-OpenProblems2026].

## Architectures

- **U-Net and 3D U-Net.** Encoder-decoder convolutional networks for dense segmentation [Ronneberger2015] [Cicek2016]. The 3D U-Net "learns local and contextual patterns in the CT data and produces a voxelwise surface probability" [VC-OpenProblems2026].
- **nnU-Net.** "A self-configuring 3D U-Net framework that automatically adapts its own architecture and training pipeline to a given dataset's geometry and voxel spacing" [VC-OpenProblems2026] [Isensee2021].

Two released checkpoints "anchor the current pipeline": *surface_recto_3dunet*, used in the pipeline of the PHerc. 1667 paper, and *surface_m7_nnunet*, a component of the first-place Kaggle solution [VC-OpenProblems2026]. On 23 December 2026 the open data catalog listed four surface models and a ready *m7* prediction for 36 of its 60 samples [VC-Catalog].

The Grand Prize rules limit how such models may be used: "No overlap between training and prediction regions, for every learned stage of the pipeline", surface prediction included [VC-Prizes]. A surface model that learned from a part of a scroll cannot be used to unwrap that part in an entry.

The same question matters outside the prizes: did the model already see the scroll it is tested on? On 24 December 2026 the Scrolls project, which hosts this book, corrected three of its own results on this point. It had compared samples of *m7*'s public training cubes with the scans, and they matched PHerc. 172 (3 of 3), PHerc. 1667 (16 of 20) and PHerc. 139 (3 of 3). So a test that starts from an *m7* surface on one of these scrolls is not a test on a scroll that *m7* never saw. No score changed [Scrolls-PR477].

## The Kaggle surface-detection competition

- **Task:** "Detect the papyrus surface inside 3D CT scans" from CT chunks and binary masks of smoothed sheet positions [VC-KaggleSurface].
- **Metric:** "a topology-aware linear blend rewarding both voxel accuracy and surface connectivity (no gaps, holes, sheet-switches or mergers)" [VC-KaggleSurface].
- **Prizes:** $100,000, doubled to $200,000 [VC-Scroll4Letters]; awarded March 2026 ([Chapter 13](13-2026.md#ch-2026)).
- **What won:** "take an off-the-shelf nnU-Net model configured for a couple of patch sizes, train it for a very long time (well over the default 1,000 epochs), and average their predictions together" [VC-OpenProblems2026]. "Almost all of the top 10 submissions used large ensembles of our baseline, a ResEncUNet trained with the nn-UNet framework", some training "for more than 4,000 epochs", with post-processing against holes [VC-WeAreCooking]. The fifth-place write-up used a distance transform rather than binary segmentation, which the challenge highlights as worth investigating [VC-OpenProblems2026].

The challenge then planned to retrain "using a combination of the best shared techniques, but this time on our 2.4 um high resolution dataset" [VC-WeAreCooking].

## Other predicted fields

The Lasagna optimizer ([Chapter 18](18-tracing.md#ch-tracing)) needs richer fields [VC-OpenProblems2026]:

- **Normals.** "A normal is simply a vector perpendicular to a surface"; a coarse 3D field of them is a **normal grid**, built by *vc_gen_normalgrids*. A U-Net also predicts a dense normal volume.
- **Fractional winding position** and **gradient magnitude.** A second U-Net predicts, for each voxel, "how much further out in the scroll do we get, moving from one side of this voxel to the other point, expressed as a fraction of one full winding". The field is built from distance transforms to sheet skeletons and normalized into a monotone field; its gradient magnitude measures local winding density: "High gradient magnitude means sheets are packed tightly together locally; low means they're far apart."
- **Fibers.** A checkpoint *fiber_hz_vt* is "an nnUNet model trained on 'horizontal/vertical' fibers manually traced by annotators on the older 7.91 µm scans" in WebKnossos [VC-OpenProblems2026] [Boergens2017]. Later community models work at about 9 µm. Samir Lerognon's *afv_fiber_9um_v2*, trained on regions of 30 scrolls, predicts horizontal and vertical fibers and their direction [AFVFiberV2], and villa can run it over a whole volume [Villa-2026-12-23].
- **Surface and winding together.** The team's newest models answer two questions at once: where is a sheet, and which turn is it on? *winding_model_9um* (August 2026) predicts windings for the spiral fit ([Chapter 19](19-spiral.md#ch-spiral)). Three *winding_surface_model* checkpoints followed on 9, 15 and 18 December 2026 [HF-ScrollPrize]. By 23 December villa kept *winding_model_9um* and the first of the three as legacy models, for inference only. The current code (*winding_models/atlas_surface*) starts from a dinovol encoder and writes, for a whole scroll, a band around each sheet, the sheet's orientation, and a winding phase whose whole-number levels are the sheets, plus tifxyz surfaces cut from each cube [Villa-2026-12-23]. The three checkpoints had no model card and no published scores on 23 December, so how well they work is not yet known from public sources.

## Why predictions are not geometry

"Dense predictions often contain holes, local deviations, false positives, or accidental mergers between nearby layers. In a normal image/volume segmentation task, a small local error may be tolerable. Here, a small local error can send a traced mesh onto the wrong wrap entirely, with no easy way to recover" [VC-OpenProblems2026]. In June 2026 the team reported that surface predictions "disappear and barely make sense" in the hardest spots, and that the team was "close to saturating the performance of models trained on the approximate surface labels our annotators can produce" [VC-HardParts].

An independent test in the autumn put numbers on this. Yupeng Tang fed three public surface models to GrowPatch ([Chapter 18](18-tracing.md#ch-tracing)) in parts of PHerc. 1447 and PHerc. 814, then started a second patch about 160 voxels from the first seed and measured how much of the first patch it reproduced. There are no verified labels for these scans, so the test shows agreement, not truth. The result was 49.1 percent for *Socratic*, the model of the ScrollFiesta team, 47.9 for a new run of *m7* and 44.0 for *HercUNet*, against 43.0 for the ready *m7* masks in the open data bucket. The first two could not be told apart, and both were clearly better than the ready masks, which the author calls worth replacing. The place mattered more than the model: 56 to 70 percent in a loose region, 30 to 47 percent in two compressed ones. *HercUNet* fused far fewer sheets in cross-sections, but GrowPatch did not profit from it. The author advises not to trust a single patch in a compressed region, whichever model it was grown on [SurfaceComparison2026]. The study won $500 [VC-Winners].

## Label quality

"Machine learning needs labels. For surface models, those labels often come from human-generated meshes or annotations: enormously valuable, but approximate. They may wiggle. They may drift slightly off the true surface. They may avoid the most ambiguous regions" [VC-OpenProblems2026]. The document calls label quality "one of the main unwrapping bottlenecks" and suggests two directions:

- **Label snapping:** "using the raw CT signal and local geometry to move approximate labels back onto the most plausible papyrus surface / fiber".
- **Active learning:** the model identifies the most uncertain or valuable regions "and asks humans to correct only those".

Its conclusion: "a smaller set of precise labels in hard regions may be more useful than a larger set of approximate labels in easy regions" [VC-OpenProblems2026]. A 2026 progress prize rewarded label refinement with nnInteractive (Benjamin Hamm), and another a trained model that grows a single sheet from a seed together with harder training data (Mihajlo Nestorović) [VC-Winners].

Three label sources a newcomer should know:

- **surface-labels** (July 2026), the team's own set: recto labels paired with the CT sub-volumes they belong to [VC-Datasets].
- **ATLAS-15k** (Samir Lerognon, November 2026, $20,000): 14,678 recto patches traced in 28 scrolls, about 2,306 cm2 of papyrus [ATLAS15k]. The award text says it exceeds "all previous surface datasets in both size and quality" [VC-Winners]. A flag marks the patches that lie outside the regions reserved for the 3D Ink Detection Prize [ATLAS15k].
- **Synthetic-Slices** (Vincent Lemonnier, November 2026, $1,000): CT slices generated around sheet lines that are known exactly [VC-Winners]. The author reports that a small detector trained only on them beat the same detector trained on real slices with *m7* labels on PHerc. Paris 4, F1 0.573 against 0.431, while a classic ridge filter without any learning still led with 0.706 [SyntheticSlices].

## New surface models, October to December 2026

| Work | Author | Idea | Recognition |
|---|---|---|---|
| HercUNet and HercuViT | Jaime Lomeli-Rodriguez | HercUNet starts from the *m7* weights, reads its own previous output and corrects it over 3 to 4 passes; HercuViT separates sheets with a small decoder on a frozen dinovol encoder; both learn mainly from labels made without annotators [HercUNet] | $20,000 (October 2026) |
| atlas-mini-h | Samir Lerognon | predicts the recto band and its normal, trained on ATLAS-15k on top of a dinovol encoder; Dice 0.867 on held-out blocks of that dataset [AtlasMiniH] | with ATLAS-15k |
| SurfNet and recto local solver | Mihajlo Nestorović | extend an approved patch or fill a hole; correcting GrowPatch's surface with SurfNet cut the failed cases from 24 to 11 percent of 80 on PHerc. 139 [SurfNet] | $1,000 (November 2026) |

Awards: [VC-Winners]. The scores are the authors' own, each on a different test, so they cannot be compared with one another. *HercUNet* also aims at a different target, the middle of the sheet instead of its recto face, and for that reason its author reports no Dice against recto labels [HercUNet].

## Self-supervised features

Sean Johnson adapted Meta's DINO [Caron2021] to full volumes ("DINO 3D") [VC-WeAreCooking]. The implementation, *dinovol*, has released checkpoints, and a version fine-tuned with supervised contrastive learning on three classes (air, fiber, ignore) on the PHerc. Paris 4 2.4 µm scan guides a background and fiber segmentation model, *fiber_dinoguided_2class* [VC-OpenProblems2026]. "The future likely lies in training self-supervised methods to extract relevant features without (or with minimal) annotation" [VC-HardParts].

In October 2026 the team added checkpoints trained for coarser scans, among them *dinovol_ps8_9.6um_101626* and *dinovol_8um_ps192_102126* [HF-ScrollPrize]. They have become a common base: atlas-mini-h, HercuViT and the team's own winding surface code all start from a dinovol encoder [AtlasMiniH] [HercUNet] [Villa-2026-12-23]. The rules of the 3D Ink Detection Prize allow the released dinovol checkpoints although they were trained partly on the scroll parts used for judging, because that training used no information about ink [VC-Prizes].
