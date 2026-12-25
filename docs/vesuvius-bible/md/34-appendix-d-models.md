<a id="app-models"></a>

# Appendix D. Models in the Catalog {#app-models}

This appendix has three lists: the models in the open data catalog, the team's models on Hugging Face, and public community models. A model is listed here because it is public, not because it is proven. An ink map is model output, not a reading.

## Models in the open data catalog

The 22 models listed in the catalog [VC-Catalog] on 23 December 2026; on 15 October it listed 13. The date is the model's own, not the day it entered the catalog, so five of the nine new entries are dated before 15 October. Three of the nine are community models: reader-v3, Argus V3 and reader-v4. The last column gives the public copy on Hugging Face where one could be matched by its recipe name, dataset name, date or checkpoint file [HF-ScrollPrize]. An empty field means that no match was found. For the *lasagna* model of 18 October 2026 there is none: the public repository *lasagna-fiber* was last changed on 23 September. Data: data/catalog_models.csv.

| ID | Name | Date | Architecture | Task | Resolution (µm) | Training dataset | Compatible | Hugging Face |
|---|---|---|---|---|---|---|---|---|
| 20230702185753 | 20230702185753 | 2023-07-02 | timesformer | ink-detection | 7.0 to 10.0 | timesformer_GP_scroll1 | PHercParis4 | timesformer_GP_scroll1 |
| 20250701154204 | 20250701154204-surface-recto-090 | 2025-07-01 | nnunet | surface-prediction |  | Dataset090_CEDCrops |  |  |
| 20250713185324 | 20250713185324-timesformer_scroll5_july_retreat | 2025-07-13 | timesformer | ink-detection | 7.0 to 10.0 | timesformer_scroll5_july_retreat | PHerc0172 | timesformer_scroll5_july_retreat |
| 20250807020208 | 20250807020208-canonical-2um | 2025-08-07 | resnet50 | ink-detection | 2.0 to 3.0 | canonical_2um_20250807020208 | none |  |
| 20251222202946 | 20251222202946-timesformer_scroll5_november19 | 2025-12-22 | timesformer | ink-detection | 7.0 to 10.0 | timesformer_scroll5_november19 | PHerc0172 |  |
| 20260203205514 | 20260203205514-surface-recto-2um-ps192 | 2026-02-03 | vesuvius-unet | surface-prediction |  |  |  |  |
| 20260413141734 | 20260413141734-surface-recto-2um-ps256 | 2026-04-13 | vesuvius-unet | surface-prediction |  |  |  |  |
| 20260413222639 | 20260413222639-surface-m7 | 2026-04-13 | nnunet | surface-prediction |  | Dataset100_VesuviusSurface |  | surface_m7_nnunet |
| 20260417190342 | 20260417190342-new_canon_autoresearch_recipe | 2026-04-17 | resnet3d-152-3d-decoder | ink-detection | 2.0 to 3.0 | new_canon_autoresearch_recipe | PHerc0009B;PHerc0139;PHerc0343P;PHerc0500P2;PHerc0814;PHerc0841;PHerc1667;PHercParis4 | ink_canonical_2um |
| 20260419180421 | 20260419180421-lasagna | 2026-04-19 | unet | lasagna |  | scrollprize/lasagna |  | lasagna |
| 20260428123845 | 20260428123845-v3-78k-fullsup | 2026-04-28 | dino3d | ink-detection-3d | 2.0 to 3.0 | dino_guided_v3_78k_fullsup |  | ink_3d_dino_guided |
| 20260709123958 | 20260709123958-mrg20736-1um-s1z2 | 2026-07-09 | resnet3d-152 | ink-detection | 1.0 to 1.5 | mrg20736_1um_s1z2 | PHerc0139;PHerc0814;PHerc1667;PHercMANBp;PHercParis4 |  |
| 20260801084232 | 20260801084232-lasagna | 2026-08-01 | fiber3d/unet | lasagna |  |  |  | lasagna-fiber |
| 20260814010242 | 20260814010242-ink9um-hybrid3d2d-s42-20k | 2026-08-14 | hybrid-3d2d | ink-detection | 9.0 to 9.5 | ink9um_hybrid3d2d_s42_20k | PHerc0139 | ink_9um |
| 20260814010243 | 20260814010243-ink9um-hybrid3d2d-s43-20k | 2026-08-14 | hybrid-3d2d | ink-detection | 8.6 to 9.5 | ink9um_hybrid3d2d_s43_20k |  | ink_9um |
| 20260915161132 | 20260915161132-hecate-9.6um | 2026-09-15 | hecate | ink-detection | 9.6 |  | PHercParis4 | hecate |
| 20260915212757 | 20260915212757-lasagna | 2026-09-15 | fiber3d/unet | lasagna |  | scrollprize/lasagna-fiber |  | lasagna-fiber |
| 20260926084000 | 20260926084000-student-v12A-25000-c7766be9 | 2026-09-26 | unet3d-student | ink-detection-3d | 2.0 to 3.0 |  | PHercParis4 | ink_paris4_3d_4.8um_gambiarra |
| 20261018133330 | 20261018133330-lasagna | 2026-10-18 | fiber3d/unet | lasagna |  | scrollprize/lasagna-fiber |  |  |
| 20261019111505 | 20261019111505-reader-v3 | 2026-10-19 | hybrid-3d2d | ink-detection | 8.6 to 9.5 | reader_v3 |  | domenicor046/reader-v3 |
| 20261117205746 | 20261117205746-argus-v3 | 2026-11-17 | hybrid-3d2d | ink-detection | 8.6 to 9.5 | argus_v3 |  | ruiconte/argus-v3 |
| 20261128161652 | 20261128161652-reader-v4 | 2026-11-28 | hybrid-3d2d | ink-detection | 8.6 to 9.5 | reader_v4 |  | domenicor046/reader-v4 |

The October edition of this appendix called *ink_canonical_2um* a model outside the catalog. That was wrong: its card names the recipe *new_canon_autoresearch_recipe*, the catalog's model of 17 April 2026 [HF-InkCanonical]. *surface_recto_3dunet* may be the public copy of *surface-recto-2um-ps256*. Its card uses the name *ps256* too, but it does not name the catalog model, so the field is left empty [HF-ScrollPrize].

## The team's models on Hugging Face

On 23 December 2026 the team's account held 57 model repositories, ten of them created since 16 October 2026 [HF-ScrollPrize]. The table gives those a reader of this book is most likely to meet. "Created" is the date of the repository, not of the training.

| Model | Created | Task | What it reads | License |
|---|---|---|---|---|
| timesformer_GP_scroll1 | 2024-12-12 | ink, 2.5D | surface volumes of PHerc. Paris 4 | MIT |
| PHerc.1667-iteration-0 to 5 | 2026-06-22 | ink, 2.5D | surface volumes of PHerc. 1667; six stages of pseudo-labeling | MIT |
| ink_canonical_2um | 2026-06-24 | ink, 2.5D | surface volumes at about 2 µm | MIT |
| ink_3d_dino_guided | 2026-06-24 | ink, full 3D | raw CT of PHerc. Paris 4 | MIT |
| fiber_ink_4class_selfdistill | 2026-07-02 | fibers and ink, full 3D | raw CT of PHerc. Paris 4 | MIT |
| ink_9um | 2026-08-14 | ink, 2.5D | surface volumes at about 9 µm; 14 checkpoints | MIT |
| hecate | 2026-09-15 | ink, 2D map and 3D volume | surface volumes at 2.4 or 9.6 µm | MIT |
| ink_paris4_3d_4.8um_gambiarra | 2026-10-20 | ink, full 3D | raw CT of PHerc. Paris 4 at 2.4 µm | MIT |
| stos | 2026-12-05 | ink, full 3D | raw CT at 2.4 µm; trained on six scrolls | MIT |
| ink-coverage-32um | 2026-07-13 | measures ink area for spiral fits | rendered ink images | no model card |
| surface_recto_3dunet | 2026-06-24 | recto surface | raw CT | MIT |
| surface_m7_nnunet | 2026-07-01 | recto surface | raw CT | Apache 2.0 |
| lasagna | 2026-07-19 | normals and winding density | raw CT | MIT |
| lasagna-fiber | 2026-09-21 | fiber direction and presence | raw CT | not stated in the card |
| winding_model_9um | 2026-08-14 | windings for the spiral fit | raw CT at about 9.6 µm | no model card |
| winding_surface_model, _v2, _v3 | 2026-12-09, 12-15, 12-18 | surface and winding together | raw CT | no model card |
| fiber_tracer_large, fiber_strip_small_v1 | 2026-10-16, 10-15 | fiber tracing | raw CT | no model card |
| sheet_tracer_7pt_gap60 | 2026-10-12 | sheet tracing | raw CT | no model card |
| dinovol_v2_ps8_with_paris4_352500 | 2026-06-04 | self-supervised 3D encoder | raw CT | MIT |
| dinovol_ps8_9.6um_101626, dinovol_8um_ps192_102126 | 2026-10-16, 10-21 | the same, for coarser scans | raw CT at 8 and 9.6 µm, going by the names | no model card |

Sources: [HF-ScrollPrize], and the model cards and the tutorials for the tasks [VC-InkTutorial] [VC-SpiralTutorial] [Villa-2026-12-23]. [Chapter 21](21-ink.md#ch-ink) describes the ink models, [Chapter 17](17-surface.md#ch-surface) the surface models and [Chapter 18](18-tracing.md#ch-tracing) the tracers.

## Community ink models

A selection: models that won a progress prize or stood behind a First Letters image, and the first public attempts at full 3D ink. No scores are given here, because the published ones are the authors' own and were measured on different tests ([Chapter 21](21-ink.md#ch-ink)).

| Model | Author | Released | Kind | Trained on | License | Source |
|---|---|---|---|---|---|---|
| reader-v2 | Domenico Russo | September 2026 | 2.5D, 9 µm | published as *reader-v2-labels* | MIT | [ReaderV3] [VC-Winners] |
| v8-in | Youssef Nader | September 2026 | 2.5D, 8 µm | PHerc. Paris 4, 172, 1667, 139, 814, 500P2 and a fragment | MIT | [V8in2026] |
| TRACE v3B | Jashanjot Singh Gill, Nhat Nam Tran | September 2026 | 2.5D, 9 µm; from ink_9um | PHerc. 139, 814, 9B, 343P, 500P2 | code MIT, weights CC BY-NC-SA 4.0 | [TRACE2026] |
| reader-v3 | Domenico Russo | October 2026 | 2.5D, 9 µm | same data and labels as reader-v2 | MIT | [ReaderV3] |
| Studio | Priyank Aranke | October 2026 | 2.5D, 9 µm | PHerc. 814, 841, 9B, then twelve other scroll groups | code MIT, weights CC BY-NC 4.0 | [Studio2026] [VC-PHerc211] |
| A-hn | Liam Warner, Nicola Bodill | October 2026 | 2.5D, 8 µm; from v8-in | PHerc. 1447; machine labels on parts of PHerc. 306B | code MIT, weights CC BY-NC 4.0 | [Ahn2026] [VC-PHerc306B] |
| Rectina m1 to m4 | Giovanni Pellerano | October and November 2026 | 2.5D, 9 µm | eight scrolls (m1) | MIT | [Rectina] |
| HercUeNet | Jeff Chen | November 2026 | 2.5D, 9 µm; called retired in its repository | PHerc. 846A and other scrolls | code MIT | [VC-PHerc846] [HercUeNet2026] |
| inkfond | Luc Pommeret | December 2026 | 2.5D, 9 µm; from reader-v3 | PHerc. 1447 | code MIT | [Inkfond2026] |
| Argus V3 | Louis Conte Roy De Puyfontaine | November 2026 | 2.5D, 9 µm; from reader-v3 | *reader-v2-labels* and the author's own renders | MIT | [ArgusV3] [VC-Winners] |
| reader-v4 | Domenico Russo | November 2026 | 2.5D, 9 µm | the reader-v3 labels thinned to centerlines | MIT | [ReaderV4] |
| reader-v5 | Domenico Russo | December 2026 | 3D inside a surface volume, 8 to 9.4 µm | the reader-v3 data and other public labels | code MIT, weights CC BY-NC 4.0 | [ReaderV5] |
| stos-9um-3d-ink (Lift9) | AndreBurnt | December 2026 | full 3D, 9 µm; from stos | targets made by stos, *reader-v2-labels* and 3D scribbles | MIT | [Lift9] |
| vesuvius-3d-ink-wsm-peel | brettmichaelgreen | December 2026 | full 3D by peeling sheets, 9 µm | see source | MIT | [WSMPeel] |
| TriGeoInk3D | LeeXiangNO1 | December 2026 | full 3D by peeling sheets, 9 µm | see source | MIT | [TriGeoInk3D] |

A license on the weights does not settle everything. Scan data are under CC BY-NC 4.0, and the 3D Ink Detection Prize forbids any training data from its reserved thirds, whatever the license [VC-Prizes]. The author of reader-v5 says that some of its labels are not allowed there [ReaderV5]. Read the card before building on a model.
