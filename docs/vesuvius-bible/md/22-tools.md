<a id="ch-tools"></a>

# Tools and Repositories {#ch-tools}

> **Chapter summary.** Most current code lives in the ScrollPrize/villa monorepository on GitHub: VC3D (Volume Cartographer 3D), the `vesuvius` Python package with the ink-detection pipeline, spiral fitting, Lasagna, neural tracing and dinovol. In the last quarter of 2026 three shared parts joined them: `vc_reader` for reading data, `vc_object_store` for storing geometry, and `vc_tomography` for reconstructing a volume from raw X-ray frames. Data are in an AWS open-data bucket, curated datasets and model checkpoints on Hugging Face. A large set of community tools, cataloged in the challenge's "Awesome Scroll Tools" list and on its winners page, covers viewing, segmentation, ink detection and auditing. This chapter is a map, with links, of what exists on 23 December 2026.

## Where things are

| Resource | Location | Content | Source |
|---|---|---|---|
| villa monorepo | github.com/ScrollPrize/villa | VC3D, vesuvius package, data reader, object store, ink detection, spiral fitting, lasagna, neural tracing, dinovol, reconstruction, website | [VC-OpenProblems2026] [Villa-2026-12-23] |
| Open data bucket | s3://vesuvius-challenge-open-data/ (browsable at vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/index.html) | volumes, segments, representations, metadata and, since late November 2026, raw X-ray projections | [VC-Data] [VC-OpenProblems2026] [VC-RawProjections] |
| Bucket documentation | github.com/ScrollPrize/open-data | folder layout, naming rules, a first notebook; older than the bucket in places (it still says that raw projections are not shared) | [VC-OpenDataDocs] |
| Volume codec | github.com/ScrollPrize/vc-delta3d | the compression used by the newer copies of the volumes ([Chapter 23](23-formats.md#ch-formats)) | [VcDelta3D] |
| Data Browser | scrollprize.org/data_browser | per-sample pages | [VC-OpenProblems2026] |
| Curated datasets | huggingface.co/buckets/scrollprize/datasets | folders ink, ink_9um, surfaces, spiral, stos and two others; 3.7 TB in 11.7 million files | [VC-OpenProblems2026] [VC-Datasets] [HF-Datasets] |
| Model checkpoints | huggingface.co/scrollprize | 57 models on 23 December 2026: surface, fiber, ink, winding, tracer and DINO checkpoints; 18 of them have no model card | [VC-OpenProblems2026] [HF-ScrollPrize] |
| Older Diamond volumes | data.aws.ash2txt.org | the seven volumes under the EduceLab Data License, which are not copied to the open data bucket; the catalog gives each address, and the folders cannot be browsed | [VC-Catalog] [VC-CatalogSchema] |
| Legacy data server | dl.ash2txt.org | older volpkg data (Scrolls 1 to 5, Fragments 1 to 6), the spiral-fit inputs, and community uploads | [VC-Catalog] [VC-Datasets] [VC-CommunityProjects] |
| Discord | the challenge's server | community, announcements, support | [VC-Data] |
| Substack | scrollprize.substack.com | newsletter (73 posts to 17 December 2026 were consulted for this book) | [VC-Substack] |

## The villa monorepo

| Component | Path or name | Purpose | Chapter |
|---|---|---|---|
| VC3D | volume-cartographer/ | viewer and semi-automated unwrapping (GrowPatch, Copy Out/In, Neural Tracer panel, line annotation, rendering) | [18](18-tracing.md#ch-tracing) |
| Command-line tools | vc_render_tifxyz, vc_gen_normalgrids, vc_gen_umbilicus, vc_grow_seg_from_seed, vc_tifxyz2obj, vc_obj2tifxyz, flatboi | rendering, normals, scroll axis, growth, conversion, flattening | [18](18-tracing.md#ch-tracing), [20](20-flatten.md#ch-flatten) |
| vesuvius | vesuvius/ | model training and inference, including `vesuvius.ink_detection`; since November 2026 it reads its data through `vc_reader` | [21](21-ink.md#ch-ink), [23](23-formats.md#ch-formats) |
| Data reader | vc_reader/ | C++ and Python: finds scans in the catalog, reads Zarr volumes and tifxyz surfaces, samples them on CPU or CUDA; added 19 October 2026 | [23](23-formats.md#ch-formats) |
| Object store | vc_object_store/ | one database file (`.vcobj`) for surfaces, fibers, points, tracks and umbilici, with revision history; used by VC3D and the spiral fit | [23](23-formats.md#ch-formats) |
| Spiral fitting | spiral-fitting/ (fit_spiral.py, render_ink.py, get_ink_metrics.py) | global whole-scroll fit | [19](19-spiral.md#ch-spiral) |
| Lasagna | lasagna/ (atlas.py) | multi-sheet optimization, fiber tracing | [18](18-tracing.md#ch-tracing) |
| Neural tracing | vesuvius/src/vesuvius/neural_tracing/ (trace_service.py, autoreg_mesh, tracers, winding_models) | learned displacement, fiber and sheet tracers, winding models; the tracer's extrapolation mode and mesh autoregression are on hold | [18](18-tracing.md#ch-tracing) |
| dinovol | dinovol/ | 3D DINO self-supervised features | [17](17-surface.md#ch-surface) |
| Ink inference | ink-detection/optimized_inference | fast inference for the 2.4 µm model | [21](21-ink.md#ch-ink) |
| Reconstruction | foundation/vc_tomography/ | rebuilds a volume from the raw X-ray frames of BM18 and I12 scans; added 7 December 2026 | [8](08-scans.md#ch-scans) |
| GPU manager | gpu_manager/ | lets several jobs on one Linux machine share GPU and memory budgets by agreement; it enforces nothing | [25](25-compute.md#ch-compute) |

Sources: [VC-OpenProblems2026] [VC-SpiralTutorial] [VC-InkTutorial] [VC-VC3DTutorial] [Villa-2026-12-23]. The repository is under the MIT license, except VC3D, which is under the GNU GPL, version 3 [Villa-2026-12-23].

**Getting VC3D.** Downloads for macOS (Apple Silicon), Windows and Linux are on the villa releases page. The Linux file is an AppImage that holds VC3D and the `vc_*` command-line tools and needs no installation; building from source with build_from_src_debian.sh still works [VC-VC3DTutorial]. The newest download is rebuilt from the main branch, sometimes several times in one day. Since 3 November 2026 replaced builds are kept under tags that start with `vc3d-archive`, so a result can be tied to the build that made it [Villa-2026-12-23]. Docker is behind: the `edge` and `main` images "currently carry the build of 2026-05-13" [VC-VC3DTutorial].

**Accessing a volume in Python.** On 3 November 2026 the data access moved from `vesuvius` to `vc_reader`, and the current `vesuvius` "has no reader of its own". From the villa documentation, for the 2023 scan of PHerc. Paris 4 [Villa-2026-12-23]:

```python
from vc_reader import load, ScrollSource

catalog = load()
scroll = ScrollSource('PHercParis4', catalog=catalog)
ct = scroll.volumes['20230205180739']
with ct.open(level=0) as reader:
    voxels = reader[100:104, 200:204, 300:304]  # Z, Y, X
```

`vc_reader` is not on PyPI; it is built from the villa repository and needs a C++ toolchain and several system libraries. The `vesuvius` release on PyPI (0.2.4, March 2026) is older and "has a different API" [Villa-2026-12-23]. This example, first published in 2024 [VC-EasierToLook], uses the old interface:

```python
import vesuvius
import matplotlib.pyplot as plt
scroll = vesuvius.Volume("Scroll1")
img = scroll[1000,:,:]
plt.imshow(img)
```

## Community tools

The challenge maintains an "Awesome Scroll Tools" list of "awarded open source contributions", divided into data access and visualization, segmentation, ink detection and other [VC-CommunityProjects]. The list lags behind the awards, so the last table of this section adds tools from the October and November 2026 prize rounds. A selection:

### Data access and visualization

| Tool | Author | Description |
|---|---|---|
| Segment Browser | Johannes Rudolph | web tool to browse layers and ink results of all released segments |
| vesuvius-gui | Johannes Rudolph | single-binary GUI rendering volumes and segments on the fly |
| vesuvius-phalanx | Marcel Roth | Python library and CLI for volume and fragment data |
| vesuvius-c | Forrest McDonald | C library (now deprecated in favor of `vesuvius` and VC3D) |
| scroll-data-audit | Matteo Bulloni | reconciles metadata.json against actual Zarr arrays; reported a PHerc. 172 catalog shape error |
| vesuvius-repro | TAUIL Abd Elilah | reproducibility spot checks of surface-prediction artifacts across 36 scrolls (Dice 0.9983 to 1.0000) |
| vesuvius-catalog | (listed) | scriptable catalog CLI for the bucket |
| volcomp | Forrest McDonald | chunked compressor for CT and predictions, supported in VC3D |
| Scroll Slab Viewer | Paul Geiger | 3D viewer made for the Kaggle surface-detection data |

### Segmentation

| Tool | Author | Description |
|---|---|---|
| Volume Cartographer | EduceLab; fork by Philip Allgaier | "the OG virtual unwrapping toolkit" |
| Khartes | Chuck | manual creation and visualization of segment meshes with a rendered preview |
| ThaumatoAnakalyptor | Julian Schilliger | automatic segmentation combining classical edge detection and deep instance segmentation of point clouds |
| ScrollFiesta | Ben Kyles (HariSeldon) and collaborators | automatic meshing and unwrapping, with parameterization and GPU acceleration (CUDA, HIP/ROCm and CubeCL ports) |
| scrollreading | Will Stevens | flood-fill and patch-based surface extraction |
| windcheck | Josep Carreras | finds where a traced surface passes through itself |
| winding-ruler | Paulo Sergio Camillo | measures winding evidence; a winding-pitch atlas for 36 scrolls |
| vesuvius-automesh | spencerdavis-tx | QC-gated automated surface harvest; 279 cm2 of verified Scroll 3 surface with no manual annotation, CPU only |
| Herculaneum Scroll Tools | axiosdevs | CT-consistency audit of published surface predictions |
| Volumetric Vesuvius Labelling | James Darby | napari tools for volumetric masks |
| Mask3D and synthetic data | Lachlan Parker | instance segmentation network and synthetic pretraining |
| spiral-winding-audit | TAUIL Abd Elilah | finds and repairs windings of a spiral fit that were stacked onto one sheet |
| spiralcheck | Nicolas Dolegieviez | scores a finished spiral fit against verified patches withheld from it |
| winding-sync | Joseph Balmaceda | relative winding constraints directly from the CT, before a surface exists |
| tifxyz-repair | Erwin Nieuwlaar | finds and repairs wrong metadata in tifxyz patches |
| spiral-fit-consumer-gpu | Shuhan Yang | runs the spiral fitter on a 12 GB consumer GPU |

### Ink detection

| Tool | Author | Description |
|---|---|---|
| Grand Prize ink model | Youssef Nader, Luke Farritor, Julian Schilliger | the 2023 winning model |
| 3D ink detection | Ryan Chesler | volumetric ink model on full scroll data |
| Inkalyzer | Youssef Nader | explainability package for ink models |
| ScrollMAE; DINO ink experiments | Jorge García | 3D ResNet pretraining; label-free ink detection |
| Vesuvius AutoResearch | mojomast | evidence-gated autonomous experiment search |
| Ink detection validation harness | khj1222 (Hyojun Kwon) | held-out validation masks and k-fold scoring |
| first-letters-survey | Matteo Bulloni | from a First Letters scroll to ink_9um maps on a new patch in one command; its own test shows that "a null from this pipeline says little" |
| Crackle Viewer | Julian Schilliger | browse and annotate crackle |
| Vesuvius Kintsugi | Giorgio Angelotti | label floodfilled surface volumes |
| Omit | Timo Meireman | classical (non-deep-learning) ink detection |

All rows above: [VC-CommunityProjects], with prize details in [VC-Winners].

### Awarded in October and November 2026

| Tool | Author | Description |
|---|---|---|
| Automated fiber extraction (Automated Fiber Volumes) | Samir Lerognon | predicts and traces fibers over large zones; now part of VC3D and an input for the spiral fit |
| ATLAS-15k and atlas-mini-h | Samir Lerognon | 14,678 surface patches traced on 28 scrolls (about 2,306 cm2), and a surface model trained on them |
| HercUNet, HercuViT, HercUnwrap | Jaime Lomeli-Rodriguez | sheet models, and an alternative to the spiral fit that maps the scroll onto an ideal cylinder and back |
| winding-field | Leonel Wainer | fits one number field to the scan whose whole-number levels are the windings |
| HerculeX | Adam Betka | surfaces directly from the CT with a fast optimization that also runs on a CPU |
| lattice-unroll | Matt Watts | gives every existing surface track a whole winding number with an exact solver, on a laptop |
| windcon | Pray Apostel | same-winding constraints from the CT, for use in spiral fits |
| UFSM | Forrest McDonald | an attempt at fast unwrapping from end to end in one program; it gives some large stretches of coherent surface across several windings |
| Surfnet and local solvers | Mihajlo Nestorović | extends patches and snaps them to the surface |
| Synthetic-Slices | Vincent Lemonnier | makes artificial CT slices with exact sheet labels |
| fibrs | Praveen Perera | fiber and fiber-strip predictions for 20 scrolls, with programs for NVIDIA GPUs and, for the fibers, Apple-silicon Macs |
| reader-v3 and Reader V4 | Domenico Russo | 9 µm ink models; the winners page says reader-v3 is "now used in the majority of First Letters submissions" |
| Rectina | Giovanni Pellerano | another family of 9 µm ink models |
| ink-sdk and Ink Viewer | Leonel Wainer, Paulo Sergio Camillo | run many ink models on one segment and compare the maps in a browser |

All rows: [VC-Winners], with details from the tools' own pages. The models behind the First Letters prizes of October to December 2026 are described in [Chapter 21](21-ink.md#ch-ink). An ink map from any of these tools is model output, not a reading.

## Installing a working environment

The tutorials use **uv** throughout: `uv sync --extra models` in villa/vesuvius for ink detection [VC-InkTutorial], `uv sync` in villa/spiral-fitting [VC-SpiralTutorial], and `uvx --from huggingface_hub hf buckets sync ...` to fetch datasets resumably [VC-InkTutorial]. The ink tutorial assumes Linux (Windows users are advised to use WSL2) and an NVIDIA GPU with CUDA [VC-InkTutorial].

Three things changed since the summer of 2026:

- **C++ libraries come first.** Both commands now also build C++ packages of the repository. `uv` does not install the system libraries they need. For `vesuvius` with the `models` extra these include the Qt6 development files, even on a machine without a screen [Villa-2026-12-23]. [Chapter 27](27-howto.md#ch-howto) gives the commands.
- **Python 3.14.** The current `vesuvius` and the spiral fit require it [Villa-2026-12-23] [VC-SpiralTutorial]. `uv` can fetch it.
- **More than NVIDIA.** The spiral fit runs on Apple-silicon Macs [VC-SpiralTutorial], and villa has install notes for AMD GPUs under Linux and for native Windows [Villa-2026-12-23].
