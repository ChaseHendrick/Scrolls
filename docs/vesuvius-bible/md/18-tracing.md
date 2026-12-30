<a id="ch-tracing"></a>

# Meshing and Surface Tracing {#ch-tracing}

> **Chapter summary.** Meshing turns surface predictions into explicit surfaces with connectivity. The lineage runs from manual slice-by-slice tracing in Volume Cartographer (2023), through Khartes, ThaumatoAnakalyptor and patch stitching (2023 to 2024), to the 2026 toolset in VC3D: GrowPatch, Copy Out/In, the Neural Tracer, the Lasagna optimizer and fiber tracing, plus community pipelines such as ScrollFiesta and William Stevens's patch-based unwrapping. All are still described as semi-automated. In the last quarter of 2026 the work moved toward fibers and windings: fibers traced over whole volumes, neural tracers that grow a sheet row by row, and community methods that solve for all windings at once. The team's verdict stood on 23 December 2026: "No method yet traces a complete, correct surface through a scroll automatically" [VC-OpenProblems2026].

## Why meshes

"The purpose of the meshing step is to determine the geometrical connectivity of the scroll. It supplies the necessary information we cannot recover from the voxel grid alone: the ability to say 'this point is next to that point, on the same surface'" [VC-OpenProblems2026]. The analogy given is a faint trail: "The mesh is then a map of the path you've chosen to take, whether right or wrong. If the map is wrong in one place, you'll end up off-course" [VC-OpenProblems2026].

## History

| Period | Approach | Representative tools | Source |
|---|---|---|---|
| 2013 to 2023 | Volume Cartographer, created by Seth Parker at EduceLab for the 2009 scans; first success En-Gedi (2016) | Volume Cartographer | [VC-NewScans2023] |
| 2023 | manual tracing by the segmentation team; faster tracers and viewers | optical-flow segmentation (Julian Schilliger), Khartes (Chuck), VA Sheet Tracer, Volume Viewer, Segment Viewer | [VC-Winners] |
| late 2023 | autosegmentation from point clouds | ThaumatoAnakalyptor (Julian Schilliger) | [VC-GrandPrize] |
| 2024 | volumetric labels; fiber following; patch generation and stitching; first global spiral fit | Khartes3D, napari tools, fiber following (Sean Johnson), patch generation (Hendrik Schilling) | [VC-Winners] [VC-FASP] |
| 2025 | VC3D becomes the team's main tool (Hendrik Schilling's packages, 16-bit Zarr support and new tools in early 2025); ball-and-spring surface growing | VC3D, Will Stevens's ball-and-spring method | [VC-FebProgress2025] [VC-AprilProgress2025] [VC-MayProgress2025] |
| 2026 | normal grids, GrowPatch, Copy Out/In, Neural Tracer, Lasagna; community meshers | VC3D, ScrollFiesta, patch-based unwrapping | [VC-OpenProblems2026] [VC-Winners] |
| October to December 2026 | fibers traced over whole volumes; neural fiber and sheet tracers; windings solved and unrolled together instead of patch by patch | VC3D and villa, Automated Fiber Volumes, winding-field, HerculeX, HercUnwrap | [Villa-2026-12-23] [VC-Winners] |

## VC3D

VC3D, Volume Cartographer 3D [VC-OpenProblems2026], is "our specialized software for virtual unwrapping" [VC-VC3DTutorial]. It visualizes "the CT scans, meshes, and annotations all in one tool", streaming volumes that "can reach dozens of terabytes" from the open-data bucket [VC-OpenProblems2026]. Installation options are a macOS disk image for Apple Silicon, a Windows installer, a Linux AppImage, a build script and Docker images [VC-VC3DTutorial]; a Linux AppImage for ARM computers was added on 30 November 2026 (#2763) [Villa-2026-12-23]. Take the newest download from the releases page, which is packaged automatically from the main branch. The tutorial notes that the Docker tags *edge* and *main* still carry the build of 13 May 2026 [VC-VC3DTutorial]. Remote streaming was added by Forrest McDonald [VC-WeAreCooking]. Philip Allgaier's 2025 work restored prebuilt Docker packages and improved stability [VC-MayProgress2025].

A first segment in VC3D takes a few steps [VC-VC3DTutorial]:

1. **File > Open Data Catalog**, select a sample (the tutorial uses PHerc. 1447), **Open Sample**.
2. Navigate: wheel to zoom, right-drag to pan, Ctrl-click or R to move the focus point, Shift plus wheel to move through slices.
3. Ctrl plus right-click, **Create Segment (GrowPatch)**, choose the volume containing "surface", set growth iterations (35 in the tutorial).
4. Inspect the segment under **Volume Package**: "A high quality segment should follow the sheets in the cross-section views, and also have the horizontal and vertical fibers clearly visible in the flattened view".
5. Extend it under **Segmentation > Enable Editing** with keys 1 to 5 (left, up, down, right, all directions), each step "roughly 20 voxels".

### What changed in VC3D from October to December 2026

The tutorial still carries the date of 12 July 2026 [VC-VC3DTutorial], so a newcomer meets functions it does not describe. All items are from the villa commit log and documents; numbers are pull requests, dates are in UTC [Villa-2026-12-23]. Three of the changes (#2274, with Sean Johnson, #2690 and the command palette) were written by the owner of the repository that publishes this book.

- **Projects and storage.** Fibers (26 October, #2316) and surfaces (29 October, #2358) moved into an *object store*, a *.vcobj* database with revision history. A project is a small *.vcproj* file that points to one or more stores, volumes and normal grids. Several people can work on one store through a server, and older store-based projects are not converted.
- **Extending a segment by hand.** *Manual Add* could only fill holes. Since 3 November (#2274) there are two methods, *Manual Fill* for holes and *Manual Grow*, which grows a segment past its edge, with clicks in the slice views to bend the new strip. Manual Grow can follow the direction of the sheet measured in the CT, and *FoldBridge* (10 December, #2855) is one more way for it to walk along the sheet. The command-line tool is *vc_extend_edge*.
- **GrowPatch.** Since the same change (#2274) the seed dialog offers two extra modes, *Projection* and *Streamline*, that follow the sheet direction in the raw CT and need no normal grid. Their documentation warns that they do not snap back to a particular sheet. An optional *sheet lock* (16 December, #2900) is meant to stop jumps where two sheets merge like a Y.
- **Fibers.** VC3D can create an *Automated Fiber Volume* (.afv) from a chosen zone with a fiber model (#1934) and show fibers in a linked 3D view (#2309), both since 1 November.
- **Finding and measuring.** A command palette with searchable settings (5 December), and histogram, line profile, coordinate grid and loupe overlays for the slice views (1 December, #2690).

## GrowPatch and normal grids

"A GrowPatch-style routine starts from a seed point or an existing patch and extends a local mesh along the predicted surface." It optimizes several objectives at once: "follow the predicted papyrus surface, keep the local geometry smooth, hold mesh spacing to something reasonable, follow whatever local orientation evidence is available, and resist the pull of a nearby sheet it could easily jump onto instead" [VC-OpenProblems2026]. It uses the Ceres nonlinear least-squares solver [Ceres] "inside an iterative growth loop that adds quads progressively and repeatedly re-optimizes an outer fringe". It "works well when the prediction is clean and the layers are separable" but fails "when the prediction topology does not match the real papyrus topology", so "the current system is therefore best described as semi-automated" [VC-OpenProblems2026].

GrowPatch does not give the same patch twice unless its random seed is fixed, because it adds a small random offset to each new grid point. Yupeng Tang measured the effect: a second run from the same seed point reproduced 95 to 97 percent of a patch in a loose region of PHerc. 1447, but only 66 to 79 percent in two compressed regions, with 10 to 15 percent of the patch landing on a neighboring sheet. With a fixed random seed the runs were identical. Growing one seed point several times and keeping only what the runs agree on is therefore a cheap check; in that test it removed about 40 percent of the sheet switches at the cost of about a third of the area. The other switches are systematic, and only patches grown from other starting points can expose them [SurfaceComparison2026]. An option to set the random seed, *--rng-seed*, was added on 21 October 2026 (#2145); it makes a run repeatable only on a single thread [Villa-2026-12-23].

## Copy Out/In and the Neural Tracer

"Once one wrap has been traced well, nearby wraps further in or out may have similar local curvature." Copy Out/In uses an existing mesh as a reference to trace a neighboring wrap; it is "useful as an acceleration tool, not as an unchecked replacement for validation" because errors propagate [VC-OpenProblems2026]. A learned version predicts the displacement to the next wrap; its checkpoint *copy_displacement_latest* was "trained on 2.4 µm data downscaled once" to 4.8 µm and runs in VC3D's Neural Tracer panel [VC-OpenProblems2026]. In March 2026 the Neural Tracer "still does not perform on par with the state of the art", but its training "scales well with the size of the dataset" [VC-WeAreCooking]. In June it was reported to drift and to be slow [VC-HardParts]. Two other neural approaches, an extrapolation mode and neural mesh autoregression on frozen DINO features, are "on hold" because of slow inference and "rollout drift" [VC-OpenProblems2026].

In October 2026 a further family appeared in villa under the name *tracers*: networks that follow a structure crop by crop. The **sheet tracer** starts from a curve on a sheet and grows the surface row by row, with a confidence for every point; doubtful points are left empty in the output. Its checkpoint *sheet_tracer_7pt_gap60* is public [HF-ScrollPrize]. It was trained on short rows of seven points, and on a held-out part of PHerc. 139 its coverage fell from 0.64 with 9 points to 0.40 with 15, so long rows can now be traced in overlapping pieces (#2508) [Villa-2026-12-23].

## Lasagna

The Lasagna is "a more flexible optimization framework" that "can better fit complex, curved regions of the scroll, at the expense of being somewhat more computationally intensive" [VC-OpenProblems2026]. It can optimize several stacked sheets jointly ("like the layers of a lasagna. When an annotator corrects one, he corrects all of them"), and make local corrections that move a draft surface toward the true surface while holding user "correction points" fixed [VC-WeAreCooking] [VC-OpenProblems2026]. Surfaces are "a stack of non-intersecting quad-meshes" adjusted in PyTorch to agree with the predicted normal and gradient-magnitude volumes ([Chapter 17](17-surface.md#ch-surface)). The tool was expected to make annotation "at least 3x faster" when complete [VC-WeAreCooking]. By June 2026 it had semi-automated fiber tracing ("2 cm / minute") and inpainting to bridge noisy gaps [VC-HardParts]. Code: villa/lasagna [VC-OpenProblems2026].

On 23 December 2026 the open data catalog offered ready Lasagna predictions for 23 samples [VC-Catalog]. An optional tool added on 7 December (#2620) checks the result of an *Offset* fit, the mode that moves from one wrap to the next: it snaps the surface onto the nearest papyrus in the CT, counts the air gaps it crossed, and refuses the surface when it did not clearly cross exactly one. Its report still marks the winding as not verified, since a sheet can split and two sheets can touch [Villa-2026-12-23].

## Fibers

"Within each sheet are vascular bundles oriented vertically or horizontally and each one, if perfectly segmented, could be used directly as an individual row or column" of the flattened parameterization [VC-OpenProblems2026]. Fibers are both "a blessing and a curse": they carry geometry, but beam decohesion on fibers also blurs the volume ([Chapter 7](07-xray.md#ch-xray)).

Tools and data:

- the VC3D **line annotation** tool, which adds control points to a fiber with interpolation from Lasagna normals [VC-VC3DTutorial];
- *atlas.py*, which pairs fibers or skeleton annotations and optimizes a patch through them [VC-OpenProblems2026];
- hand-traced skeletons in WebKnossos on the 7.91 µm scans, the *fiber_hz_vt* model trained on them, and **cross-frame training** that maps old annotations to new ESRF scans with an affine transform stored in a *transform.json* sidecar [VC-OpenProblems2026];
- **automated fiber extraction** (Samir Lerognon, September 2026 best submission), which "fine-tunes existing fiber models on data from more scrolls, fits splines to the predicted fibers, and integrates the results with VC3D and the spiral fitter" [VC-Winners]; further work on the models, the tracing and the display won $2,500 in October [VC-Winners];
- a fiber neural tracing model added to VC3D in October 2026 [Recent-2026-10-15], with public checkpoints such as *fiber_tracer_large* and *fiber_strip_small_v1* [HF-ScrollPrize]; the second also predicts a strip of the sheet on both sides of the fiber [Villa-2026-12-23];
- tracing of all fibers in a volume, in villa since 29 October 2026 (#2359), and *vc_wgraph*, a set of commands that sorts traced fibers into horizontal, vertical and broken, finds which way each one faces, and solves for the winding each lies on [Villa-2026-12-23];
- whole-scroll fiber and fiber-strip predictions for 20 open-data scrolls by Praveen Perera ($500, November 2026) [VC-Winners].

The open-problems document compares the task to **connectomics**, which traces axons through teravoxel electron-microscopy volumes, and advises that "a tracer that confidently follows fewer fibers correctly is more useful than one that follows more fibers with a higher error rate" [VC-OpenProblems2026].

## How the autumn 2026 First Letters surfaces were traced

Six First Letters prizes were announced between 8 October and 17 December 2026, and the last four, for PHerc. 125, 257, 1218 and 1545, on 28 December. The post of 28 December describes how those four surfaces were made [VC-SantaLetters]; they are not in this table. For the first six, the announcements say how five of the surfaces were made:

| Scroll | Announced | Where the surface came from |
|---|---|---|
| PHerc. 343 | 8 October | the team's spiral fitter, adapted to the 8.64 µm scan, with the winner's own scroll axis and a new way to snap the result to the papyrus; two neighboring windings joined into one segment [VC-PHerc343] |
| PHerc. 306B | 2 November | GrowPatch on the public *m7* predictions, with a seed on a line found by screening windings of the spiral fitter; one end corrected by snapping to the *m7* surface [VC-PHerc306B] |
| PHerc. 211 | 15 November | a full-height spiral fit; neighboring windings joined, refined by hand in a changed copy of VC3D, then extended with help from a dinovol model [VC-PHerc211] |
| PHerc. 846A | 24 November | first tracer growth, then remade with the winners' scripts and the *afv_fiber_9um_v2* fiber model, then finished in VC3D [VC-PHerc846] |
| PHerc. 846B | 24 November | not described in the announcement [VC-PHerc846]; the winner's repository lists a grown patch of 19.69 cm2 and does not say how it was grown [Koenders-PHerc846B] |
| PHerc. 358 | 17 December | the winners' own scripts, which follow one face of the sheet through a fold in the 9.36 µm CT and flatten it along the fibers; the ink predictions were never used to place the surface [VC-PHerc358] |

Three of the five used the spiral fitter ([Chapter 19](19-spiral.md#ch-spiral)) at some step. None of the five came straight out of one standard tool.

## Community meshing pipelines in 2026

| Pipeline | Author | Idea | Recognition |
|---|---|---|---|
| ScrollFiesta | Ben Kyles and collaborators | automatic mesher: per-cube meshing, welding, surface parameterization, snapping to raw CT intensity; reads zarr volumes and writes tifxyz patches; integrated with VC3D; by November also "one-shot unwrapping over large regions or whole scrolls" | $10,000 (May), $20,000 (July), $2,500 (August), $5,000 (September), $1,000 (October), $5,000 (November 2026) [VC-Winners] [VC-July2026] |
| Patch-based unwrapping | William Stevens | "detects when the 2D alignments of overlapping patches imply incompatible 3D locations, drops the offending patches, and joins the rest into flattened components", about 365 cm2 on PHerc. 1667 | $2,500 (July), $20,000 (August), $500 (October), $500 (November 2026) [VC-Winners] |
| PLatS | Houjing Huang | "trains a model to learn an instance embedding of papyrus sheets" | $1,000 (September 2026) [VC-Winners] |
| Assigning patches to windings | Thomas Kelly | assigning surface patches to global windings | $1,000 (September 2026) [VC-Winners] |
| UFSM | Forrest McDonald | fast end-to-end unwrapping, with "some large stretches of coherent surface across multiple windings" | $1,000 (October 2026) [VC-Winners] |
| winding-field | Leonel Wainer | fits a continuous field over the scroll whose whole-number levels are the windings; its page calls the results "diagnostics, not validated readings" [WindingField] | $1,000 (October), $500 (November 2026) [VC-Winners] |
| HercUnwrap | Jaime Lomeli-Rodriguez | takes the windings out of such a field, inflates them together, molds them onto an ideal cylinder and reads off one flat strip; the solver that makes the author's own field is not public [HercUNet] | $2,500 (November 2026) [VC-Winners] |
| HerculeX | Adam Betka | finds sheets in the CT, or follows published surface predictions, solves for whole-number windings and lays all pieces out as one strip [HerculeX] | $2,500 (November 2026) [VC-Winners] |
| lattice-unroll | Matt Watts | gives every published surface track one winding number, chosen so that the tracks contradict one another as little as possible [LatticeUnroll] | $500 (November 2026) [VC-Winners] |

Models that extend or correct a patch, such as SurfNet, are in [Chapter 17](17-surface.md#ch-surface).

Large areas have become easy to produce and are still hard to check. HerculeX's author reports 9,659 cm2 from one scroll scanned at 9.36 µm, laid out as a strip of 7.75 m, and also that 16.9 percent of the strip is covered more than once, mostly at folds or where winding errors remain [HerculeX]. The progress prize rules now ask unwrapping entries for the flattened surface with visible fibers and for the same region in cross-section, "showing that it doesn't jump across sheets", next to the surfaces of other methods [VC-Prizes].

Will Stevens's earlier ball-and-spring method grows a mesh by inserting candidate vertices and relaxing it as a mass-spring system; "the resulting per-vertex stress map acts as an intrinsic quality check, clearly exposing layer 'sheet switches'" [VC-AprilProgress2025]. The open-problems document points to ScrollFiesta as an example of the "alternative, scalable meshing algorithms" it wants [VC-OpenProblems2026].

## Speed

The January 2026 report put the VC3D pipeline at "more than 10x faster than a fully manual workflow in the original Volume Cartographer", with sheet-switch fixing as the main remaining manual work [VC-PHerc172Seventy]. Unwrapping PHerc. 172's lower 70 percent produced about 7 m by 14 cm of surface [VC-PHerc172Seventy].
