<a id="ch-flatten"></a>

# Flattening and Rendering {#ch-flatten}

> **Chapter summary.** Flattening assigns each mesh point a 2D coordinate with as little distortion as possible; VC3D's production tool, flatboi, uses SLIM to minimize the symmetric Dirichlet energy. Rendering then samples the CT volume along the mesh and its normals to produce a **surface volume**, a stack of flat images centered on the papyrus surface, which is what most ink models read. How the render is made matters: a wrong scale, a shifted depth or a page turned at an angle all change what an ink model shows.

## Flattening

"Flattening takes each point on the 3D mesh and assigns it a 2D coordinate. The same trick as making a flat map from a curved globe, but in our case we are aiming to preserve local distances as much as possible: we are looking for a transformation from 3D -> 2D which is isometric" [VC-OpenProblems2026].

- **flatboi** is "VC3D's current production flattening tool"; it "uses SLIM (Scalable Locally Injective Mappings), minimizing the Symmetric Dirichlet Energy (which is small the lower the isometric distortion induced by the map)" [VC-OpenProblems2026] [Rabinovich2017].
- An earlier community variant, *slim-flatboi*, by Giorgio Angelotti, was reported to improve L2 and L-infinity stretch metrics and won part of a $20,000 prize in March 2024 [VC-MarchProgress2024].
- Particle-based flattening (William Stevens) received a progress prize in February 2025 [VC-Winners]. In November 2026 he won another for "a new least-squares method for aligning patches in UV space", the flat coordinates of the page [VC-Winners].
- The ScrollFiesta team was rewarded in October 2026 for work that included "fiber-guided UV flattening" [VC-Winners], in which the papyrus fibers help to set the flat coordinates.
- flatboi itself got leaner: since 1 November 2026 (#2158) it assembles its equations directly from the triangles, which reduces memory use and computing time [Villa-2026-12-23].
- For spiral fits, flattening is largely implicit: the inverse deformation maps scan points to the ideal sheet, and *render_ink.py* SLIM-flattens concatenated windings before rendering [VC-SpiralTutorial]. The live previews of a running fit in VC3D are flattened with Lasagna instead [VC-SpiralTutorial].
- The 2027 Grand Prize requires each tifxyz mesh to "already include a low-distortion isometric 2D parametrization (flattening)" [VC-Prizes].

Fibers provide a physical check: in a good flattening the horizontal and vertical fibers appear straight in the flat view, and the VC3D tutorial uses visible fibers as the sign of an accurate segment [VC-VC3DTutorial] [VC-OpenProblems2026].

## Rendering surface volumes

"A surface-conditioned render, or a surface volume, is a flattened 3D subvolume centered on a segmented sheet surface. Using the mesh's 2D flattened coordinates, each point on the sheet is mapped back into the original CT volume. The center layer corresponds to the sheet surface, while additional layers are sampled at positive and negative voxel offsets along the local surface normal" [VC-OpenProblems2026].

The tool is **vc_render_tifxyz**. The ink tutorial's example renders a PHerc. 139 segment (w035) against the native 9.362 µm volume, streamed from S3, into a Zarr with 28 slices, which "takes about five minutes and writes a ~900 MB Zarr" of 5820 x 5240 pixels per slice [VC-InkTutorial]. Key options [VC-InkTutorial]:

| Option | Purpose |
|---|---|
| `--volume s3://...` | stream the scroll volume; chunks persist in VC3D's remote cache (default `~/.VC3D/remote_cache`) |
| `--segmentation ...tifxyz` | the surface mesh |
| `--zarr-output` | output surface volume |
| `--num-slices 28` | depth of the stack, matching released renders |
| `--voxel-size 9.362 --voxel-unit micrometer` | physical metadata |
| `--flip-normals` | reproduce the depth orientation of published renders and labels |
| `--cache-gb 16` | cache size; without it, 16 GB or half of the available memory, whichever is less (since 24 November 2026, #2411 [Villa-2026-12-23]) |

In VC3D, right-clicking a segment and choosing **Render** runs the same tool with a dialog [VC-InkTutorial]. A September 2026 progress prize made the renderer "load only the chunks actually needed along the surface, greatly reducing memory use" [VC-Winners], and an October 2026 change allowed remote OME-Zarr input [Recent-2026-10-15].

Two changes of late November 2026 guard against silent errors [Villa-2026-12-23]:

- The renderer warns when the scale stated in a mesh's *meta.json* does not match the real spacing of its points (#2686). According to the change, several public meshes were off by 14 to 67 percent, "which silently squeezes or stretches the render".
- It refuses a `--voxel-size` that belongs to a reduced level of the volume instead of the full-resolution level (#2717).

A third change concerns `--surface-interpolation linear`, an alternative to the default *bicubic*: the layers above and below the surface now follow normals that turn smoothly across the mesh (#2449) [Villa-2026-12-23].

## Depth and orientation

Surface volumes are sensitive to where the surface sits in depth. The ink tutorial warns that 9 µm models "are sensitive to depth offsets" and suggests shifting the window with `--layer-start` and `--layer-end` or averaging nearby windows; when the facing direction is unknown, `--direction both` writes both orientations [VC-InkTutorial]. An August 2026 progress prize studied "how many depth slices the 9 µm ink model actually needs" (Paulo Sergio Camillo) [VC-Winners]. The answer, from the author's own trainings of the official recipe: five slices, 48 µm in all, did as well as the usual 17 in a blind comparison, but only when the random depth shift used in training was switched off. With the usual shift of up to two slices, the 17-slice model won 58 comparisons to none [DepthWindow2026].

**Angle on the page matters too.** A patch grown from a seed with GrowPatch comes out at an arbitrary angle, while the ink models were trained on pages with level lines of text [Kartoun2026]. Carson Rodrigues measured the effect on the prize-winning letters of PHerc. 343, turning the same mesh by 0 to 45 degrees and rendering it again each time. With level lines, three ink models marked 3 to 5 percent of the pixels as ink on the blank side of the sheet. At 30 degrees two of them marked 27 and 69 percent there, and the third, reader-v3, lost most of its strong signal [Rodrigues2026]. Rodrigues and Uri Kartoun each won $250 for such tests in November 2026 [VC-Winners]. The practical advice is to turn the mesh until the text rows are level, then render, then run the model.

**Check the depth of ready-made volumes.** Ehimen Nathaniel found that in 18 of the 33 surface volumes in the team's public ink-label dataset, the reduced level 2 held only the first 17 of 65 slices instead of an average over all of them, while the metadata said otherwise [Nathaniel2026]. In the author's own tests the ink_9um model scored an AUC of 0.54 on such a file and 0.91 to 0.93 after a rebuild from level 0. The find, together with a smaller ink model, won $250 in October 2026 [VC-Winners]. The sources consulted do not say whether the files have been replaced, so check them before training: a reduced level with fewer slices must also declare a larger step in depth, and the faulty ones declared the same step as the full level.

## Beyond surface volumes

Native 3D ink models skip rendering: "for every training patch it uses the .tifxyz coordinates to find where the segment passes through the original scroll volume, samples a 3D crop there on the fly, and projects the 2D labels into the crop around the surface" [VC-InkTutorial]. Hecate stands in between: it reads a normal surface volume but predicts ink in 3D inside it [VC-Ink3DPrize]. Full 3D methods, the subject of a $150,000 prize since December 2026, take a raw cube of the scan and no mesh at all [VC-Prizes]. Their output still has to be sampled along a flattened surface before anyone can view it as a page. [Chapter 21](21-ink.md#ch-ink) describes all three.
