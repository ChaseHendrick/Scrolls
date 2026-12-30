<a id="app-glossary"></a>

# Appendix A. Glossary {#app-glossary}

Terms are defined as used in this book. The chapter in brackets gives the fuller treatment.

| Term | Definition |
|---|---|
| 2.5D model | An ink model that takes a 3D patch of a surface volume and outputs a 2D ink image, typically by projecting along depth ([21](21-ink.md#ch-ink)). |
| 3D ink detection | Predicting ink directly in the raw CT volume, without a traced surface; the subject of a $150,000 prize with a deadline of 10 January 2027 [VC-Prizes] ([21](21-ink.md#ch-ink)). |
| 3D U-Net | A U-Net with 3D convolutions, used for voxelwise surface prediction [Cicek2016] ([17](17-surface.md#ch-surface)). |
| absorption contrast | Image contrast from differences in how strongly materials attenuate X-rays ([7](07-xray.md#ch-xray)). |
| Adam | A stochastic gradient optimizer [Kingma2015], used in spiral fitting ([19](19-spiral.md#ch-spiral)). |
| agraphon | An unwritten stretch of a roll, such as the blank start or end [Romano2023] ([4](04-papyrus.md#ch-papyrus)). |
| alias | A short name for a sample, for example "Scroll 1" for PHerc. Paris 4 ([15](15-inventory.md#ch-inventory)). |
| ATLAS-15k | A public set of 14,678 recto surface patches traced across 28 scrolls, by Samir Lerognon; together with his model atlas-mini-h it won the $20,000 progress prize of November 2026 [VC-Winners] ([17](17-surface.md#ch-surface)). |
| Automated Fiber Volume | A single read-only file (.afv) with a large collection of automatically traced fibers; VC3D can show it and, since November 2026, make one from a chosen zone of a scan [Villa-2026-12-23] ([18](18-tracing.md#ch-tracing)). |
| autoresearch | Agent-driven automated search over model architectures and training settings, used by the challenge team from 2026 ([13](13-2026.md#ch-2026)). |
| BM18 | ESRF beamline built for large-object phase-contrast tomography; used for scroll scans from 2025 ([8](08-scans.md#ch-scans)). |
| book number | The number of a book in a multi-book work, written in an end title ([6](06-greek.md#ch-greek)). |
| capitals (bookhand) | The upright Greek letters, without word division, in which literary papyri were written ([6](06-greek.md#ch-greek)). |
| carbonization | Conversion of papyrus to carbon-rich material by heat in the eruption ([1](01-eruption.md#ch-eruption), [4](04-papyrus.md#ch-papyrus)). |
| catalog | The challenge's machine-readable listing of samples, scans, volumes and models ([8](08-scans.md#ch-scans), [23](23-formats.md#ch-formats)). |
| Ceres | An open-source C++ library for non-linear least-squares problems, used by GrowPatch [Ceres] ([18](18-tracing.md#ch-tracing)). |
| checkpoint | Saved weights of a trained model ([21](21-ink.md#ch-ink)). |
| column | A block of text on a roll; Herculaneum columns are often 5 to 6 cm wide ([4](04-papyrus.md#ch-papyrus)). |
| compressed region | Part of a scroll where wraps are pressed so tightly that scans lose layer separation ([8](08-scans.md#ch-scans), [26](26-open-problems.md#ch-open-problems)). |
| Copy Out/In | A VC3D tracing method that predicts a neighboring wrap's surface from a traced one ([18](18-tracing.md#ch-tracing)). |
| crackle | A fine cracked texture of ink seen in scroll CT, the first ink signal found directly in a closed scroll ([10](10-2023.md#ch-2023)). |
| CT | Computed tomography: reconstruction of a 3D volume from many X-ray projections ([7](07-xray.md#ch-xray)). |
| data agreement | The terms users accept for challenge data, including citation and no publication of hidden text without approval ([28](28-ethics.md#ch-ethics)). |
| Data Browser | The challenge's web pages for the open data, one page per sample with its scans, volumes and predictions [VC-DataBrowser] ([8](08-scans.md#ch-scans), [15](15-inventory.md#ch-inventory)). |
| Diamond | Diamond Light Source, the UK synchrotron that made the first scroll scans released by the challenge, those of Scrolls 1 to 5 ([8](08-scans.md#ch-scans)). |
| Dice score | A segmentation overlap metric, twice the intersection over the sum of sizes ([21](21-ink.md#ch-ink)). |
| DINO | Self-distillation without labels, a self-supervised learning method [Caron2021]; the challenge trained a 3D version, dinovol ([17](17-surface.md#ch-surface)). |
| dinovol | The challenge's 3D version of DINO; its checkpoints are public, and other models build on them ([17](17-surface.md#ch-surface)). |
| distillation | Training one model on the predictions of another, for example a model for coarse scans on the ink map of a finer scan of the same papyrus ([21](21-ink.md#ch-ink)). |
| EduceLab | The University of Kentucky lab led by Brent Seales that pioneered virtual unwrapping ([9](09-founding.md#ch-founding)). |
| EduceLab-Scrolls | The legacy dataset: Scrolls 1 to 4 and Fragments 1 to 6, scanned at Diamond before 2025 [VC-Data] ([28](28-ethics.md#ch-ethics)). |
| end title (subscriptio) | The title block at the end of a roll's text: author, title, book number, sometimes a line count ([6](06-greek.md#ch-greek)). |
| Epicureanism | The philosophy of Epicurus, which most Herculaneum texts discuss ([2](02-villa.md#ch-villa)). |
| ESRF | European Synchrotron Radiation Facility, Grenoble ([8](08-scans.md#ch-scans)). |
| fiber (fibre) | A strand of the papyrus plant visible in CT; fibers run horizontally on the recto ([4](04-papyrus.md#ch-papyrus), [18](18-tracing.md#ch-tracing)). |
| First Letters prize | A prize for being the first to show letters in a given scroll; the 2026 rules asked for ten letters within 4 cm² and paid $50,000 per scroll [VC-Prizes]; closed on 24 December 2026 [VC-FirstLettersClosed]; all ten prizes are awarded [VC-SantaLetters] ([13](13-2026.md#ch-2026)). |
| flatboi | A community flattening tool based on SLIM ([20](20-flatten.md#ch-flatten)). |
| flattening | Mapping a traced 3D surface onto a plane with low distortion ([20](20-flatten.md#ch-flatten)). |
| fragment | A detached piece of papyrus, often with visible ink, used for ground truth ([15](15-inventory.md#ch-inventory)). |
| gambiarra | A public 3D ink model specialized for PHerc. Paris 4, running at 4.8 µm [VC-Ink3DPrize] ([21](21-ink.md#ch-ink)). |
| Grand Prize | The main prize of a challenge year: $700,000 in 2023, $1 million for 2027 ([10](10-2023.md#ch-2023), [13](13-2026.md#ch-2026)). |
| GrowPatch | A VC3D surface-growing tracer that extends a mesh by optimization ([18](18-tracing.md#ch-tracing)). |
| hallucination | A model producing letterforms not supported by the data ([28](28-ethics.md#ch-ethics)). |
| haze (decohesion) | Blur in phase-contrast scans of compressed papyrus caused by beam scattering ([8](08-scans.md#ch-scans)). |
| Hecate | An ink model by Giorgio Angelotti, used in the PHerc. 343 First Letters result; besides the flat ink map it predicts ink as a 3D volume inside the surface volume [VC-Ink3DPrize]; given a single-pass speed-up in 2026 ([21](21-ink.md#ch-ink)). |
| I12 | Diamond beamline used for scroll scans from 2019 to 2025 ([8](08-scans.md#ch-scans)). |
| ID11 | ESRF beamline used for 0.55 µm scans of a fragment region ([8](08-scans.md#ch-scans)). |
| ink_9um | The challenge's cross-scroll ink models at about 9 µm ([21](21-ink.md#ch-ink)). |
| ink detection | Predicting where ink lies on a rendered surface from CT data ([21](21-ink.md#ch-ink)). |
| intercolumnium | The blank space between two columns of text; its position helps to show whether a traced surface follows the right sheet [VC-Ink3DPrize] ([6](06-greek.md#ch-greek)). |
| Kaggle | The data-science platform that hosted the 2023 ink and 2025 to 2026 surface competitions ([10](10-2023.md#ch-2023), [12](12-2025.md#ch-2025)). |
| keV | Kiloelectronvolt, the unit of X-ray photon energy ([7](07-xray.md#ch-xray)). |
| kollema (kollesis) | A sheet in a roll, and the join between sheets ([4](04-papyrus.md#ch-papyrus)). |
| label smoothing | Training with softened targets; with 0.5, ink is 0.75 and background 0.25 ([21](21-ink.md#ch-ink)). |
| Lasagna | An optimization tool for one or more sheets using normals and gradients ([18](18-tracing.md#ch-tracing)). |
| layer, sheet, wrap, winding | Used interchangeably for one turn of papyrus around the roll [VC-OpenProblems2026]. |
| Leiden conventions | Signs for marking damaged or restored text in editions ([6](06-greek.md#ch-greek)). |
| lunate sigma | The crescent-shaped form of sigma, Ϲ ([6](06-greek.md#ch-greek)). |
| m7 | Short name of surface_m7_nnunet, the public nnU-Net surface model behind the ready surface predictions in the catalog ([17](17-surface.md#ch-surface)). |
| mesh | A connected surface of vertices and faces ([18](18-tracing.md#ch-tracing)). |
| midollo | The inner core of a roll whose outer layers are gone; PHerc. 1667 was listed as one ([3](03-unrolling.md#ch-unrolling)). |
| milestone prize | A prize for a defined result, as opposed to a monthly progress prize ([14](14-ledger.md#ch-ledger)). |
| Neural Tracer | A VC3D tool in which a network extends a mesh directly from the scan image ([18](18-tracing.md#ch-tracing)). |
| nnU-Net | A self-configuring U-Net framework [Isensee2021] ([17](17-surface.md#ch-surface)). |
| normal | A vector perpendicular to a surface; a normal grid is a 3D field of normals ([18](18-tracing.md#ch-tracing)). |
| object store | A .vcobj database that has held VC3D's surfaces and fibers since October 2026; the spiral fitter reads its evidence from it ([18](18-tracing.md#ch-tracing), [19](19-spiral.md#ch-spiral)). |
| Officina dei Papiri | The workshop and archive of the Herculaneum papyri in the National Library, Naples ([2](02-villa.md#ch-villa)). |
| OME-Zarr | A chunked, multi-resolution array format for large images [Moore2021] ([23](23-formats.md#ch-formats)). |
| phase contrast | Contrast from the phase shift of X-rays, revealed by propagation to the detector ([7](07-xray.md#ch-xray)). |
| phase retrieval | Computing the phase signal from phase-contrast images, for example by the Paganin method ([7](07-xray.md#ch-xray)). |
| PHerc. | Abbreviation for Papyrus Herculanensis, followed by an inventory number ([15](15-inventory.md#ch-inventory)). |
| Piaggio machine | The 18th-century unrolling device of Antonio Piaggio ([3](03-unrolling.md#ch-unrolling)). |
| progress prize | Monthly prize for open-source contributions ([14](14-ledger.md#ch-ledger)). |
| propagation distance | Distance from sample to detector; controls phase contrast ([7](07-xray.md#ch-xray)). |
| pseudo-labeling | Training on labels produced by a model's own confident predictions, iteratively ([21](21-ink.md#ch-ink)). |
| raw projections | The single X-ray images from which a CT volume is computed; public for many scans since late 2026 ([8](08-scans.md#ch-scans)). |
| reader-v2 to reader-v5 | Ink models for scans at about 9 µm by Domenico Russo; reader-v3 is, in the challenge's words, "now used in the majority of First Letters submissions" [VC-Winners] ([21](21-ink.md#ch-ink)). |
| recto | The written inner side of a roll, with horizontal fibers ([4](04-papyrus.md#ch-papyrus)). |
| rendering | Sampling the volume along a traced surface into a stack of layers ([20](20-flatten.md#ch-flatten)). |
| reserved thirds | The highest third of each of the 13 Grand Prize volumes, kept back for judging the 3D Ink Detection Prize; no data from it, or from any other scan of the same place, may be used to train a model for that prize, apart from exceptions named in the rules [VC-Prizes] ([21](21-ink.md#ch-ink)). |
| ResNet3D | A 3D residual network [Hara2018], used in early ink models ([21](21-ink.md#ch-ink)). |
| reversed depth | A check for false positives: the layers of a surface volume are fed to the ink model in reverse order, and real ink should disappear [VC-PHerc358] ([21](21-ink.md#ch-ink)). |
| scorza | The hard outer shell of a carbonized roll, removed in early opening ([3](03-unrolling.md#ch-unrolling)). |
| scribble | A short stroke marked by hand as ink or no ink, used as a quick training label [VC-Ink3DPrize] ([21](21-ink.md#ch-ink)). |
| ScrollFiesta | A community meshing pipeline ([18](18-tracing.md#ch-tracing)). |
| segment | A traced piece of surface with its rendered volume ([16](16-pipeline.md#ch-pipeline)). |
| segmentation | The process of tracing the papyrus surface in a volume ([16](16-pipeline.md#ch-pipeline)). |
| sheet switch | A tracing error in which a mesh jumps from one wrap to another ([18](18-tracing.md#ch-tracing)). |
| SLIM | Scalable Locally Injective Mappings, a flattening algorithm [Rabinovich2017] ([20](20-flatten.md#ch-flatten)). |
| spiral fitting | Fitting one deformed spiral to a whole scroll ([19](19-spiral.md#ch-spiral)). |
| stichometry | Counting lines of a book ([6](06-greek.md#ch-greek)). |
| stos | "Scribble-to-scribe", the challenge's baseline 3D ink model by Elian Rafael, released in December 2026 for scans at about 2.4 µm [VC-Ink3DPrize] ([21](21-ink.md#ch-ink)). |
| supervision mask | The region where training labels are trusted ([21](21-ink.md#ch-ink)). |
| surface prediction | Voxelwise prediction of where the recto surface is ([17](17-surface.md#ch-surface)). |
| surface volume | A stack of images rendered at depths around a traced surface ([20](20-flatten.md#ch-flatten)). |
| synchrotron | A particle accelerator that produces intense, coherent X-rays ([7](07-xray.md#ch-xray)). |
| tifxyz | A surface format of three float32 TIFFs giving x, y, z for each grid cell, with -1 for missing cells ([23](23-formats.md#ch-formats)). |
| TimeSformer | A video transformer [Bertasius2021], used in the 2023 Grand Prize ink model ([21](21-ink.md#ch-ink)). |
| topology-aware metric | A score that penalizes holes, mergers and sheet switches ([17](17-surface.md#ch-surface)). |
| TRACE | An ink model by Jashanjot Singh Gill and Nhat Nam Tran; version v3B was used in the PHerc. 306B First Letters result [VC-PHerc306B] ([21](21-ink.md#ch-ink)). |
| uint8 | 8-bit unsigned integer; the data type of catalog volumes ([23](23-formats.md#ch-formats)). |
| umbilicus | The central axis of a roll; in the data, the fitted center line ([19](19-spiral.md#ch-spiral)). |
| underdot | A dot under a letter in an edition, which marks the letter as uncertain ([6](06-greek.md#ch-greek)). |
| v8-in | An ink model by Youssef Nader, used to find the first letters in PHerc. 1447 [VC-PHerc306B] ([21](21-ink.md#ch-ink)). |
| vc_tomography | The challenge's program for computing a CT volume from raw projections, in the villa repository since December 2026 ([8](08-scans.md#ch-scans)). |
| VC3D | Volume Cartographer 3D, the main viewing and tracing application ([18](18-tracing.md#ch-tracing), [22](22-tools.md#ch-tools)). |
| verso | The outer back side of a roll, with vertical fibers ([4](04-papyrus.md#ch-papyrus)). |
| Villa of the Papyri | The Herculaneum villa where the rolls were found ([2](02-villa.md#ch-villa)). |
| villa (repository) | The ScrollPrize monorepository containing VC3D, vesuvius and other tools ([22](22-tools.md#ch-tools)). |
| virtual unwrapping | Recovering a rolled surface's content from 3D imaging without opening it ([3](03-unrolling.md#ch-unrolling)). |
| volume | A reconstructed 3D CT image ([8](08-scans.md#ch-scans)). |
| voxel | A volume element; the voxel size is its edge length in micrometers ([7](07-xray.md#ch-xray)). |
| winding constraint | A point, line, fiber or patch whose relation to the scroll's turns is known, used as evidence in a spiral fit ([19](19-spiral.md#ch-spiral)). |
| winding field | A continuous field over a scroll whose whole-number levels are the windings ([18](18-tracing.md#ch-tracing)). |
| winding number | The count of turns from the center of a spiral; relative winding annotations constrain spiral fits ([19](19-spiral.md#ch-spiral)). |
