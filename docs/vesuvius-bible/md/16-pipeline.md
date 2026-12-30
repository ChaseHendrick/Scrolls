<a id="ch-pipeline"></a>

# The Pipeline at a Glance {#ch-pipeline}

> **Chapter summary.** Reading a closed scroll is a chain: scan, predict surfaces, build meshes, fit them into a consistent whole, flatten, render surface volumes, detect ink, and have papyrologists read the result. The CT scan gives "a 3D grid of voxels" and nothing else; every later stage adds structure that the data do not contain explicitly. This chapter maps the chain, its file formats and its failure modes, and points to the chapters that cover each stage. Since December 2026 the challenge also offers a prize for finding ink directly in the raw 3D volume, a route that leaves out the surface steps before ink detection.

## The core difficulty

The Vesuvius Challenge open-problems document puts the starting point plainly: "We do not get sheets. We do not get a mesh, a graph, or a map of which layer connects to which. We get a 3D grid of voxels." A voxel is "a tiny cube with an intensity value", and "the scan gives us billions or trillions of these cubes" [VC-OpenProblems2026]. The volume "does not tell us where one wrap ... ends and another begins" [VC-OpenProblems2026]. The words wrap, winding, sheet and layer are used "more or less interchangeably" for "one continuous turn of the papyrus as it spirals from the outside of the roll toward the center" [VC-OpenProblems2026].

The challenge summarizes the pipeline as Scanning, Unwrapping, Flattening and Ink Detection, three "complex problems": producing a volume that preserves the signal, inferring and flattening the sheets, and recovering ink on or near the surface [VC-OpenProblems2026].

![Flow diagram of the pipeline from CT scan through surface prediction, meshing and tracing, spiral fit, flattening, rendering of surface volumes, ink detection and papyrological review, with data formats on the arrows.](../figures/charts/pipeline_flow.svg)
*Figure 16.1. The virtual unwrapping pipeline, with the main file formats passed between stages. Drawn in October 2026; the order of the stages was the same on 23 December 2026. The direct 3D ink route described below is not shown. Diagram by the editors from [VC-OpenProblems2026], [VC-SpiralTutorial] and [VC-InkTutorial]. License: CC BY 4.0 (this book).*

## Stages

| Stage | Input | Output | Main tools (Dec 2026) | Chapter |
|---|---|---|---|---|
| 1. Scanning and reconstruction | the scroll | CT volume (OME-Zarr) | synchrotron beamlines, phase retrieval; the team's reconstruction code *vc_tomography*, in villa since December 2026 | [7](07-xray.md#ch-xray), [8](08-scans.md#ch-scans) |
| 2. Surface prediction | CT volume | voxelwise recto-surface probability; normals; winding-density fields | 3D U-Net, nnU-Net (surface_recto_3dunet, surface_m7_nnunet); winding surface models | [17](17-surface.md#ch-surface) |
| 3. Meshing and tracing | surface predictions | patches as tifxyz quad meshes | VC3D GrowPatch, Copy Out/In, Neural Tracer, sheet tracer, Lasagna, ScrollFiesta, fiber tracing | [18](18-tracing.md#ch-tracing) |
| 4. Global fit | patches, fibers, winding annotations, umbilicus | one tifxyz mesh per winding | spiral fitter (fit_spiral.py) | [19](19-spiral.md#ch-spiral) |
| 5. Flattening | 3D mesh | 2D parameterization | flatboi (SLIM) | [20](20-flatten.md#ch-flatten) |
| 6. Rendering | mesh plus volume | surface volume (layers along the normal) | vc_render_tifxyz | [20](20-flatten.md#ch-flatten) |
| 7. Ink detection | surface volume, or the raw volume in 3D modes | ink probability image | 2.5D models (TimeSformer era, hybrid 3D to 2D ink_9um, reader-v2 to reader-v4, Hecate), native 3D models (stos, gambiarra) | [21](21-ink.md#ch-ink) |
| 8. Reading | ink images | transcription | papyrologists | [6](06-greek.md#ch-greek) |

Sources: [VC-OpenProblems2026] [VC-SpiralTutorial] [VC-InkTutorial] [VC-Winners] [VC-Ink3DPrize] [Villa-2026-12-23].

## Failure modes

The open-problems document lists the errors that decide "whether a flattened rendering shows a coherent writing surface or a corrupted one" [VC-OpenProblems2026]:

- **mergers**, where two nearby sheets are joined by mistake;
- **holes**, where the predicted surface disappears;
- **sheet switches**, where a mesh jumps from the intended sheet to a neighboring wrap;
- **compressed regions**, where the image gives weak or ambiguous evidence;
- **damaged regions**, where the papyrus is torn, folded or missing.

The same document gives a bottleneck table [VC-OpenProblems2026]:

| Bottleneck | Current approach | What would help |
|---|---|---|
| Compressed or highly curved regions | better scan regimes, smaller voxels, shorter propagation distance, phase retrieval | scan-quality metrics, scroll-specific acquisition recipes |
| No built-in connectivity | surface prediction plus mesh tracing | geometry priors, fiber tracing, topology-aware tools |
| Approximate surface labels | train 3D surface models from approximate annotations | label snapping, active learning, self-supervised methods |
| Sheet switches | VC3D inspection and manual correction | tracing algorithms that avoid them |
| Ink depth ambiguity | surface-conditioned 3D input with 2D output | direct 3D ink segmentation |
| Cross-scroll generalization | fragment training plus scroll-specific pseudo-labeling | multi-scroll training, better labels, diagnostics |
| Data scale | OME-Zarr, chunked processing, cloud storage | reproducible streaming pipelines, cheaper compute |

## A shorter route: ink in the 3D volume

In December 2026 the team opened a 3D Ink Detection Prize: $150,000 for a method that finds ink directly in the CT volume, without a surface traced beforehand, with a deadline of 10 January 2027 [VC-Prizes] [VC-Ink3DPrize]. The announcement says that the chain in this chapter "works, but it has certain disadvantages". "Today's pipeline is segment, flatten, render, then detect ink", so every new or improved mesh means running ink detection again, and each choice in flattening and rendering changes what the ink model sees. A 3D ink volume "is instead computed once per scroll", and any mesh, past or future, can then sample it. Ink seen in 3D could also show whether a mesh "is tracking the right sheet or has jumped to a neighbour" [VC-Ink3DPrize].

The announcement named two public models that work in full 3D, both on scans of about 2.4 µm: *stos* (scribble-to-scribe, by Elian Rafael) and *gambiarra*, made for PHerc. Paris 4. The open question, in its words, "is whether 3D ink detection can work across many scrolls it has never seen", at the 8 to 9 µm of the Grand Prize scans [VC-Ink3DPrize]. The surface does not go away: a method may predict surfaces inside its own small cube, the judges view the result in a thin slab around the recto [VC-Prizes], and a page still has to be flattened to be read. [Chapter 21](21-ink.md#ch-ink) covers the models.

## How the pipeline changed, 2023 to 2026

| Period | Surface | Ink | Human effort |
|---|---|---|---|
| 2023 | manual tracing in Volume Cartographer slice by slice; ThaumatoAnakalyptor autosegmentation at the end | Kaggle fragment models, crackle-trained models, TimeSformer | "hundreds of hours" for the Grand Prize region [VC-FASP] |
| 2024 | volumetric surface prediction; patch growing and stitching; first spiral fit | same lineage, 3D ink experiments | four hours for the FASP region (Schilling and Johnson) [VC-FASP] |
| 2025 | VC3D semi-automated tracing; Kaggle surface competition launched | generalist fragment-trained model; 2.4 µm scans | VC3D "more than 10x faster" than manual work by January 2026 [VC-PHerc172Seventy] |
| 2026 | nnU-Net surfaces; Lasagna; Neural Tracer; spiral fit as main whole-scroll method; ScrollFiesta; in the last quarter whole-volume fiber tracing and the first winding surface models | iterative pseudo-labeling; ink_9um cross-scroll models; reader-v2 to reader-v4; direct 3D ink in PHerc. Paris 4, then a prize for it | Grand Prize rule: at most 8 documented hours [VC-Prizes] |

The August 2026 workflow post recommends a route for newcomers: "choose an eligible scroll, inspect it in VC3D, recover a papyrus surface, flatten and render a surface volume, run ink detection, inspect, iterate, and search", while noting that "it is not the only way to win" [VC-Workflow2026]. The December newsletter says that the same consistent pipeline was behind the year's First Letters successes and most of the team's other ink research: first find the papyrus surface, flatten it and render it, then look for ink on it [VC-Ink3DPrize]. Ten First Letters prizes were announced from October to December 2026, for PHerc. 343, 306B, 211, 846A, 846B, 358, 125, 257, 1218 and 1545 [VC-Winners], and the prize closed on 24 December [VC-FirstLettersClosed]; [Chapter 18](18-tracing.md#ch-tracing) lists how the surfaces of the first six were traced.
