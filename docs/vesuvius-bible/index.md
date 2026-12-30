# The Vesuvius Challenge Bible: index

Edited reference on the Herculaneum papyri and the Vesuvius Challenge, dated 24 December 2026 (first edition 15 October 2026). 39 Markdown files, 100,888 words. Every fact is cited inline with a [Key] that resolves in Appendix G (`md/37-appendix-g-bibliography.md`, machine-readable in `data/bibliography.json`); chapter 30, and parts of chapter 26, link their sources directly. Unverified statements are marked in italics.

Files: `bible.md` is all chapters in one file; `md/` has one file per chapter; `data/` holds the source CSV or JSON of every chart; `figures/charts/` holds the charts as SVG.

## Chapters

| File | Title | Words | Summary |
|---|---|---|---|
| [00-preface.md](md/00-preface.md) | About This Book | 741 |  |
| [01-eruption.md](md/01-eruption.md) | The Eruption of 79 CE | 2,029 | Mount Vesuvius buried the towns around the Bay of Naples in a two-phase eruption in 79 CE. Herculaneum, upwind of the first ash fall, was overwhelmed by pyroclastic surges that carbonized organic material, including a library of papyrus rolls, and sealed it under roughly 20 meters of volcanic ... |
| [02-villa.md](md/02-villa.md) | The Villa of the Papyri and its Library | 2,605 | The Villa of the Papyri, on the coast just outside Herculaneum, held the only library from the Graeco-Roman world that survives as a physical collection. Tunnelers working for the Bourbon kings of Naples found its carbonized rolls between 1752 and 1754. |
| [03-unrolling.md](md/03-unrolling.md) | Two and a Half Centuries of Unrolling | 2,565 | From 1752 to the end of the twentieth century every attempt to read a Herculaneum roll involved opening it physically, and every method destroyed part of what it revealed. |
| [04-papyrus.md](md/04-papyrus.md) | Papyrus: from Plant to Roll | 3,432 | Papyrus is made from the pith of the sedge *Cyperus papyrus*, cut into strips, laid in two layers at right angles, pressed and dried. Sheets were glued edge to edge into rolls. |
| [05-inks.md](md/05-inks.md) | Inks and Writing | 2,535 | Herculaneum scribes wrote with a reed pen in a carbon-based ink that is chemically almost identical to carbonized papyrus, which is why the ink is so hard to see in X-ray CT. |
| [06-greek.md](md/06-greek.md) | Greek and Papyrology Basics | 3,028 | The Herculaneum papyri are mostly written in Greek capitals in narrow columns, without word division. This chapter gives the minimum that a technical contributor needs to recognize what an ink model is showing: the alphabet and its letterforms on papyrus, the layout of a roll, numerals ... |
| [07-xray.md](md/07-xray.md) | X-ray Tomography for Carbonized Papyrus | 2,410 | A CT scan does not deliver sheets or text; it delivers a three-dimensional grid of voxels, each holding an intensity. |
| [08-scans.md](md/08-scans.md) | Synchrotrons and Scan Campaigns | 3,372 | The Herculaneum scrolls have been scanned at two synchrotrons: the Diamond Light Source in Oxfordshire (beamline I12, from 2019 to 2025) and the European Synchrotron (ESRF) in Grenoble (beamlines BM18 and ID11, from 2025). |
| [09-founding.md](md/09-founding.md) | Founding the Vesuvius Challenge | 1,650 | The Vesuvius Challenge was launched on 15 March 2023 by Nat Friedman, Daniel Gross and Brent Seales, with CT data from EduceLab, a Kaggle ink-detection competition and a grand prize for reading text inside a closed scroll. A week after launch the prize pool reached one million dollars. |
| [10-2023.md](md/10-2023.md) | The 2023 Season: First Letters and the Grand Prize | 1,868 | In 2023 the community built segmentation tools, won a $100,000 Kaggle ink-detection competition on fragments, discovered the "crackle" texture of ink in the scrolls, read the first word (ΠΟΡΦΥΡΑϹ, "purple") in October, and in December produced 15 columns of Epicurean philosophy from Scroll 1. |
| [11-2024.md](md/11-2024.md) | 2024: From Five Percent to Autosegmentation | 1,454 | In 2024 the challenge set a goal of reading 90 percent of four scrolls, launched more than $500,000 in prizes including monthly progress prizes, released the second halves of Scrolls 1 and 2 and a new scroll (PHerc. 172), and pushed segmentation from manual tracing toward automation. |
| [12-2025.md](md/12-2025.md) | 2025: Titles, Scanning at Scale and Better Scans | 1,520 | 2025 brought the first title recovered from a still-rolled Herculaneum scroll (PHerc. 172, *Philodemus, On Vices, Book 1(?)*), a production scanning session of twenty scrolls, the move to phase-contrast tomography at the ESRF, an explanation of the "compressed region" haze, a column ... |
| [13-2026.md](md/13-2026.md) | 2026: A Scroll Read in Full | 3,298 | In 2026 the challenge unwrapped about 70 percent of PHerc. 172, ran agent-driven "autoresearch" and a 3D foundation model, closed the $200,000 Kaggle surface-detection competition, and on 25 June 2026 announced the first complete virtual unwrapping and reading of a Herculaneum scroll ... |
| [14-ledger.md](md/14-ledger.md) | The Prize Ledger | 1,959 | On 23 December 2026 the public winners list records 290 individual awards totaling **$2,287,250** in 39 rounds from April 2023 to December 2026. That is 57 awards and $328,750 more than on 15 October 2026. |
| [15-inventory.md](md/15-inventory.md) | Inventory of Scrolls and Fragments | 4,333 | The open-data catalog (retrieved 24 December 2026) lists 60 samples: 43 scrolls and 17 fragments. On 15 October 2026 it listed 45: 35 scrolls and 10 fragments. |
| [16-pipeline.md](md/16-pipeline.md) | The Pipeline at a Glance | 1,339 | Reading a closed scroll is a chain: scan, predict surfaces, build meshes, fit them into a consistent whole, flatten, render surface volumes, detect ink, and have papyrologists read the result. |
| [17-surface.md](md/17-surface.md) | Surface Prediction | 1,857 | Surface prediction labels each voxel as papyrus recto surface or background, producing the cue that meshing follows. The standard architecture is a 3D U-Net, and since the 2025 to 2026 Kaggle competition, nnU-Net ensembles trained for very long schedules. |
| [18-tracing.md](md/18-tracing.md) | Meshing and Surface Tracing | 2,960 | Meshing turns surface predictions into explicit surfaces with connectivity. The lineage runs from manual slice-by-slice tracing in Volume Cartographer (2023), through Khartes, ThaumatoAnakalyptor and patch stitching (2023 to 2024), to the 2026 toolset in VC3D: GrowPatch, Copy Out/In, the Neural ... |
| [19-spiral.md](md/19-spiral.md) | The Spiral Fit | 2,016 | The spiral fit is the main whole-scroll method in 2026. It models the scroll as an ideal Archimedean spiral deformed by a smooth, invertible map (a diffeomorphism), and fits that map to all available evidence: verified patches, fibers, winding annotations, predicted normals and the umbilicus. |
| [20-flatten.md](md/20-flatten.md) | Flattening and Rendering | 1,292 | Flattening assigns each mesh point a 2D coordinate with as little distortion as possible; VC3D's production tool, flatboi, uses SLIM to minimize the symmetric Dirichlet energy. |
| [21-ink.md](md/21-ink.md) | Ink Detection | 3,838 | Ink detection is "signal recovery, not reading": a model looks at a small patch of a surface volume and predicts, per pixel, the probability of ink. |
| [22-tools.md](md/22-tools.md) | Tools and Repositories | 2,178 | Most current code lives in the ScrollPrize/villa monorepository on GitHub: VC3D (Volume Cartographer 3D), the `vesuvius` Python package with the ink-detection pipeline, spiral fitting, Lasagna, neural tracing and dinovol. |
| [23-formats.md](md/23-formats.md) | Data Formats | 2,339 | Volumes are distributed as chunked, multiresolution OME-Zarr; surfaces as tifxyz quad meshes (three float32 TIFFs of x, y and z plus metadata) or OBJ; surface volumes as Zarr or TIFF stacks; labels as binary images; metadata as JSON. |
| [24-community.md](md/24-community.md) | Community and People | 2,186 | The Vesuvius Challenge is a hybrid of open competition and in-house work: a Discord community, open-source progress prizes, a paid segmentation (annotation) team from 2023, an in-house research team from 2025, a papyrology team, and partners at libraries and synchrotrons. |
| [25-compute.md](md/25-compute.md) | Compute, Storage and Costs | 2,372 | The economics of reading a scroll are dominated by human time for unwrapping, then by data volume. In 2023 manual segmentation cost "more than $100 per square centimeter"; in 2025 the master plan put a whole scroll at $1 to 5 million with current techniques and set a target of $5,000 or less. |
| [26-open-problems.md](md/26-open-problems.md) | Open Problems | 5,605 | This chapter lists 14 open problems as they stood on 24 December 2026, each with a test that would show it is solved. Parts of several closed scrolls have been read on a computer. No method yet works on any scroll, gives whole columns and needs little human help. |
| [27-howto.md](md/27-howto.md) | How-Tos | 3,642 | Step-by-step recipes adapted from the official tutorials, checked against the live pages and the `villa` code on 23 December 2026: getting the code, viewing a scroll and growing a segment in VC3D, rendering a segment, training and running an ink model, searching an unread scroll ... |
| [28-ethics.md](md/28-ethics.md) | Data, Licenses and Responsible Practice | 2,100 | Challenge data is released under CC BY-NC 4.0 unless noted, and the legacy EduceLab-Scrolls scans are copyrighted by EduceLab and the University of Kentucky. A data agreement adds two promises: to cite the dataset, and not to make "any revelation of hidden text" public without written consent. |
| [29-timeline.md](md/29-timeline.md) | Timeline | 1,257 | A single chronology from the eruption to the 2027 prize deadline, compiled from the chapters of this book and brought up to 24 December 2026, with the First Letters awards of 28 December. Each row cites its source; the machine-readable version is data/timeline.csv. |
| [30-faq.md](md/30-faq.md) | Frequently Asked Questions | 1,992 | Almost 2,000 years ago, a volcano turned a library into charcoal. Today people read parts of it without opening the scrolls. Here are short answers for new readers, checked on 23 December 2026; the prizes were checked again on 30 December. This is not the official FAQ of the Vesuvius Challenge. |
| [31-appendix-a-glossary.md](md/31-appendix-a-glossary.md) | Appendix A. Glossary | 2,260 |  |
| [32-appendix-b-ledger.md](md/32-appendix-b-ledger.md) | Appendix B. Prize Ledger | 3,855 |  |
| [33-appendix-c-scans.md](md/33-appendix-c-scans.md) | Appendix C. Scans and Volumes | 3,966 |  |
| [34-appendix-d-models.md](md/34-appendix-d-models.md) | Appendix D. Models in the Catalog | 1,689 |  |
| [35-appendix-e-substack.md](md/35-appendix-e-substack.md) | Appendix E. Newsletter Index | 1,019 |  |
| [36-appendix-f-images.md](md/36-appendix-f-images.md) | Appendix F. Image Credits | 1,087 |  |
| [37-appendix-g-bibliography.md](md/37-appendix-g-bibliography.md) | Appendix G. Bibliography | 4,857 |  |
| [39-index-terms.md](md/39-index-terms.md) | Index | 6,383 |  |

## Data

- [`data/award_sizes.csv`](data/award_sizes.csv)
- [`data/bibliography.json`](data/bibliography.json)
- [`data/catalog_models.csv`](data/catalog_models.csv)
- [`data/catalog_samples.csv`](data/catalog_samples.csv)
- [`data/catalog_scans.csv`](data/catalog_scans.csv)
- [`data/catalog_volumes.csv`](data/catalog_volumes.csv)
- [`data/community_indicators.csv`](data/community_indicators.csv)
- [`data/compute_costs.csv`](data/compute_costs.csv)
- [`data/feature_scales.csv`](data/feature_scales.csv)
- [`data/ink_thickness.csv`](data/ink_thickness.csv)
- [`data/prize_awards.csv`](data/prize_awards.csv)
- [`data/prize_categories.csv`](data/prize_categories.csv)
- [`data/prize_rounds.csv`](data/prize_rounds.csv)
- [`data/scroll_inventory.csv`](data/scroll_inventory.csv)
- [`data/storage_by_voxel.csv`](data/storage_by_voxel.csv)
- [`data/timeline.csv`](data/timeline.csv)
- [`data/topography_dice.csv`](data/topography_dice.csv)
- [`data/voxel_scaling.csv`](data/voxel_scaling.csv)

## Charts (SVG)

- `figures/charts/award_sizes.svg`
- `figures/charts/community_growth.svg`
- `figures/charts/compute_costs.svg`
- `figures/charts/feature_scales.svg`
- `figures/charts/ink_model_diagram.svg`
- `figures/charts/ink_thickness.svg`
- `figures/charts/inventory.svg`
- `figures/charts/phase_contrast_diagram.svg`
- `figures/charts/pipeline_flow.svg`
- `figures/charts/prize_categories.svg`
- `figures/charts/prizes_over_time.svg`
- `figures/charts/scans_energy_voxel.svg`
- `figures/charts/scans_timeline.svg`
- `figures/charts/spiral_diagram.svg`
- `figures/charts/storage_by_voxel.svg`
- `figures/charts/timeline.svg`
- `figures/charts/topography_dice.svg`
- `figures/charts/voxel_scaling.svg`
