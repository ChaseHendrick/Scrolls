<a id="ch-formats"></a>

# Data Formats {#ch-formats}

> **Chapter summary.** Volumes are distributed as chunked, multiresolution OME-Zarr; surfaces as tifxyz quad meshes (three float32 TIFFs of x, y and z plus metadata) or OBJ; surface volumes as Zarr or TIFF stacks; labels as binary images; metadata as JSON. Since November 2026 most volumes also exist in a much smaller lossless form, Zarr 3 with the vc-delta3d codec, and the newest volumes exist only in that form. VC3D and the spiral fit now keep geometry in one database file, the object store (`.vcobj`), but tifxyz stays the format for exchange and for prize entries. The bucket is organized by sample, then volumes, segments and representations, and for many samples also the raw X-ray projections. Scan identifiers encode date, voxel size, propagation distance and energy.

## Formats at a glance

| Data type | Represents | Formats |
|---|---|---|
| Volumes | 3D CT reconstruction | OME-Zarr (primary), sometimes TIFF stacks |
| Segment surface volumes | data sampled along a papyrus surface at several depths | OME-Zarr and/or TIFF stacks (00.tif, 01.tif, ...) |
| Surface geometry | 3D sheet and its flattened mapping | OBJ meshes, tifxyz |
| Model outputs | predicted surfaces, ink maps | OME-Zarr (volumetric), TIFF (images) |
| Metadata | provenance, parameters, identifiers | JSON |
| Geometry store | surfaces, fibers, points, tracks and scroll axes of a project, with history | SQLite database (`.vcobj`) |
| Raw projections | the detector's X-ray frames | HDF5 (ESRF) and NeXus (Diamond) |

Source: [VC-Data] for the first five rows, [Villa-2026-12-23] and [Villa-VcTomography] for the last two.

## OME-Zarr

OME-Zarr "stores large multidimensional arrays in chunks and often at multiple resolutions, letting software read only the region it needs rather than loading an entire scroll" [VC-OpenProblems2026]. It is "the primary distribution format because it is cloud-optimized (chunked, multi-resolution) and supports streaming / partial reads" [VC-Data]. The specification is OME-NGFF [Moore2021]. Practical notes:

- Volumes are pyramids: level 0 is full resolution and each higher level is downsampled (the ink tutorial's native 3D configuration trains "at pyramid level 2 instead of full resolution") [VC-InkTutorial].
- Values are 8-bit. The export limits the 16-bit values of the reconstruction to a window and writes them as 8 bits [VC-OpenDataDocs]. *The same gray value can therefore mean different things in two volumes (editors' inference).*
- The older copies of the volumes are stored as OME-Zarr v2; a community catalog tool includes "working openers for the bucket's OME-Zarr v2 stores under zarr-python 3" [VC-CommunityProjects], and a 2026 progress prize fixed Zarr 3 reading [VC-Winners].
- Volume names include a mask suffix when masked, for example `20250728140407-9.362um-1.2m-113keV-masked.zarr` [VC-InkTutorial].

### Two copies of a volume

Between 13 and 16 November 2026 the bucket received a second, compressed copy of nearly every volume [VC-Catalog]. Of the 104 volumes in the catalog on 24 December 2026, 69 have both copies, 8 only an older one, and 27 only the newer one. The 27 with only the newer copy are the eight volumes of the new scans of December 2026 and the 19 reconstructions of older scans that joined the catalog on the evening of 23 December ([Chapter 15](15-inventory.md#ch-inventory)). Seven of the 8 with only an older copy are Diamond volumes under the EduceLab Data License. They are not in the open bucket at all: the catalog points to `https://data.aws.ash2txt.org` for them [VC-CatalogSchema]. One volume of PHerc. 139 at 9.362 µm shows the difference:

| | Older copy | Newer copy |
|---|---|---|
| Name ends in | `-masked.zarr` | `-masked-fast-q1-c64-v0.3.2.vcd3d.zarr` |
| Zarr version | 2 | 3 |
| Chunks | 128 x 128 x 128 voxels, one file each | 64 x 64 x 64 voxels, packed into files of 1,024 x 1,024 x 1,024 voxels |
| Compression | none | vc-delta3d, lossless |
| Stored size at full resolution | 265 GB in about 126,000 files | 88 GB in about 470 files |

Source: the array headers and the public file listing of the bucket, read by the editors on 23 December 2026 [VC-Catalog]. The full array would be 919 GB; the older copy is smaller because empty chunks outside the scroll are not stored.

vc-delta3d predicts each voxel from its neighbors and stores the difference. It combines work by Chase Hendrick and Sean Johnson and is under the MIT license [VcDelta3D]. VC3D and `vc_reader` read it directly [Villa-2026-12-23]. In Python, the package `vc-delta3d` on PyPI, installed with its `zarr` extra, adds it to zarr-python 3 [VcDelta3D]. A tool that knows only Zarr 2 cannot open the newer copy, so it cannot see the December scans or the reconstructions of 23 December. To look at them in a web browser, use the Neuroglancer links in the data browser: since 24 December 2026 they open a build of that viewer which can read both copies [Villa-PR3114].

### Volume identifiers

A catalog long identifier has the form `YYYYMMDDHHMMSS-<voxel>um-<distance>m-<energy>keV`, for example `20250509053741-8.640um-1.2m-116keV` (PHerc. 9B) [VC-Catalog]. The leading timestamp is the scan or volume identifier used in prize rules (for example the Grand Prize volume `20250521151220` for PHerc. 1447) [VC-Prizes]. A volume's identifier is the time of its export, "not the scan time", so a volume and its scan usually have different numbers; the 2023 Diamond volumes of PHerc. Paris 4 share the number of their scan [VC-Catalog]. The catalog's own description asks readers to treat the long form as a label and to take numbers from the numeric fields: a distance of 220 mm and one of 225 mm both appear as 0.2m [VC-CatalogSchema].

### Sizes

Uncompressed size is voxels times bytes per voxel. The catalog's largest volume, PHerc. Paris 3 at 2.4 µm, has shape 68,417 x 42,403 x 42,403, about 1.23 x 10^14 voxels, roughly 123 TB at one byte per voxel ([Chapter 8](08-scans.md#ch-scans)) [VC-Catalog]. This is why tools stream chunks instead of downloading.

## tifxyz

"The unwrapping software used by our team, VC3D, uses a custom format called 'tifxyz' ... Its key benefit is that it enforces grid topology on the surface mesh, meaning, again, a single flat sheet" [VC-OpenProblems2026].

- **Structure:** "a 2D array of 3D vertex coordinates: the array's shape determines the mesh's grid structure, and the vertices define its actual shape in space" [VC-OpenProblems2026].
- **Files:** "three separate TIFF images, one each for x, y, and z coordinates (as float32)", with a meta.json [VC-OpenProblems2026] [VC-InkTutorial].
- **Missing cells:** "either by setting each coordinate to -1 or via an optional sidecar mask image" [VC-OpenProblems2026]. Readers drop every point whose z is zero or less, and every point where `mask.tif` is below 255 [Villa-2026-12-23].
- **Scale:** `meta.json` holds `scale`, the number of grid cells per voxel. It is the reciprocal of the point spacing: a surface with a point every 20 voxels has the scale 0.05, and a file that says 20 is wrong [Villa-2026-12-23]. The mistake is easy to make; since 29 November 2026 `vc_render_tifxyz` warns when the scale does not match the points (#2686) [Villa-2026-12-23].
- **Code:** QuadSurface in C++ (QuadSurface.cpp) [VC-OpenProblems2026]. In Python, use `vc_reader.tifxyz`, with `read()` and `read_metadata()`. The older `vesuvius.tifxyz` module, still named on the open-problems page, was replaced on 3 November 2026 (#2440) [Villa-2026-12-23].
- **Conversion:** `vc_tifxyz2obj` and `vc_obj2tifxyz`. The second one sizes the grid from the mesh's UV coordinates, or from the original tifxyz if you name it with `--tifxyz-source`. The `.griduv` side file that the first edition of this book mentioned is no longer used (#2372) [Villa-2026-12-23].

A minimal tifxyz folder [VC-InkTutorial]:

```
w00_20231016151002/
  x.tif   y.tif   z.tif   meta.json
```

The 2027 prize rules require submissions as tifxyz meshes with a low-distortion flattening included, one per column, named `column_01.tifxyz`, `column_02.tifxyz` and so on [VC-Prizes].

## Object stores and project files

Since late October 2026 VC3D keeps fibers and surfaces in an **object store**: one SQLite file with the ending `.vcobj` [Villa-2026-12-23].

- **What it holds:** surfaces, fibers, tracks, point collections and umbilici, the links between them, and who approved what.
- **History:** every change gets a new version number. An older state can be read back without a copy of the file, unless history was switched off for that store.
- **Checked writes:** if two people change the same object, the second write is refused instead of silently replacing the first.
- **Getting data in and out:** `vc_object_ingest` imports the loose files once, and `vc_object_export` writes any version back in its own format, tifxyz for surfaces.
- **Sharing:** `vc_object_server` lets several people work on one store.

A **project** is a small JSON file, `.vcproj`, that names one or more stores, volumes and normal grids. Older store-based projects "are not converted or imported" [Villa-2026-12-23]. The format still changes: the store schema had reached number 22 on 23 December 2026, and a store with an older number must be converted before the current programs open it [Villa-2026-12-23]. Keep a tifxyz export of work that matters.

## Bucket layout

```
{SAMPLE_ID}/
  volumes/          # 3D reconstructed volumes (OME-Zarr, sometimes TIFF)
  segments/         # meshes, surface volumes, optional ink results
  representations/  # derived artifacts such as predictions
  projections/      # raw X-ray frames, by scan (since late November 2026)
  transforms/       # affine transforms between volumes
  photos/
```

Source: [VC-Data] for the first three folders, the bucket listing of 23 December 2026 for the others [VC-RawProjections]. Not every sample has every folder. Raw projections exist for 48 of the 84 scans and are large: the two helical scans that make up one scan of PHerc. 125 take 2.8 TB in 5,752 files, against 1.5 TB for the uncompressed volume made from them (listed by the editors) [VC-RawProjections]. [Chapter 8](08-scans.md#ch-scans) describes them.

A segment folder holds `mesh/`, `surface-volumes/` and, where they exist, `ink-detection/` [VC-OpenDataDocs] and `ink-labels/` [VC-CatalogSchema]. The mesh folder can hold several tifxyz, one for each volume that the segment was carried over to, because every volume has its own coordinates. Take the one whose name contains the volume you want to render. A segment path from the ink tutorial: `PHerc0139/segments/20260317000000-w035_2026031718/mesh/20260317000000-on-20250728140407-9.362um.tifxyz/` [VC-InkTutorial].

## metadata.json

The catalog is a JSON document with `samples` and `models`. On 23 December 2026 it listed 60 samples, 84 scans, 85 volumes and 22 models; a version written late that evening lists 104 volumes [VC-Catalog]. Each sample lists photographs, scans with parameters (voxel size, energy, detector distance, location, beamline), volumes with shapes, segments and affine **volume_transforms** between volumes of the same sample (for example from the 2023 Diamond volume of PHerc. Paris 4 to its 2026 ESRF volumes) [VC-Catalog]. This book's data/catalog_*.csv files were extracted from it on that day, except data/catalog_volumes.csv, which still holds the state of 15 October 2026, and the numbers of volumes in data/catalog_samples.csv and data/scroll_inventory.csv, which are those of 24 December. On 15 October 2026 it listed 13 models.

The format is now documented. A JSON Schema, `metadata.schema.json`, lies beside the catalog in the bucket [VC-CatalogSchema]. Its main rules:

- Points are written as x, y, z in full-resolution voxels of the volume they belong to; array shapes are written as z, y, x.
- Level N of a volume has a voxel size of the listed value times 2 to the power N.
- A volume that has been replaced carries a `superseded_by` entry. The 2.4 µm volume of PHerc. 139 from January 2026, for example, was replaced by one with a better mask in the same voxel frame [VC-Catalog].
- A reference can name data that is not public.

Dated snapshots of the catalog are kept under `metadata/history/` in the bucket since 16 November 2026 [VC-Catalog]. Name the snapshot, or at least the date, when you publish numbers from the catalog.

## Labels and masks

Ink training segments use binary label images and **supervision masks** (only masked pixels contribute to the loss), with optional **validation masks**; prefixes must match the segment folder name exactly [VC-InkTutorial]. Labels are edited as TIFF or PNG and converted with `create_label_zarrs` [VC-InkTutorial].

Labels that sit directly in the 3D scan are newer. The *stos* set (December 2026) holds scribbles of ink and no ink from six scrolls, and regions grown from them, in one Parquet table [HF-Stos]. The *surfaces* folder pairs CT cubes with masks of the written side of the sheet [VC-Datasets].

## Spiral-fit inputs

The *spiral-input* dataset (July 2026) is organized by scroll and contains verified and unverified patches, line annotations, point collections, same, relative and absolute winding graphs, the fitted umbilicus and outer-shell geometry. For PHerc. Paris 4 it has "~27,000 verified and ~204,000 unverified surface patches" and is "~49.6 GB total" [VC-Datasets]; the spiral tutorial labels the download "~90 GB" [VC-SpiralTutorial], so the figure depends on what is included. Its coordinates are in voxels of about 9.6 µm (level 2 of the 2.4 µm scan), not in full-resolution voxels; the README was corrected on 18 October 2026 (#1960) [Villa-2026-12-23].

The fit no longer reads this folder layout by itself. Patches, points, fibers, tracks and the outer shell must first go into an object store, and a small JSON *input manifest* names the rest: the reference volume, the voxel size, the direction in which the scroll turns, the umbilicus, and optional fields such as the Lasagna normals. Older `spiral-scroll.json` files "are not read" [VC-SpiralTutorial]. See [Chapter 19](19-spiral.md#ch-spiral).

## Legacy formats

- **volpkg:** Volume Cartographer's volume package directory, used on the legacy server (for example `full-scrolls/Scroll1/PHercParis4.volpkg/`) [VC-Catalog]; VC3D also streams remote volpkg folders [VC-WeAreCooking].
- **.nrrd** cubes in the 2024 volumetric instance labels dataset [VC-Datasets].
- **Fiber skeletons** in WebKnossos NML, convertible to CSV, JSON and SWC by a 2026 community tool [VC-GP2027].

## Citing data

New scans: "Vesuvius Challenge - CT Scans of Herculaneum Papyri", with the author list given on the data page. Scrolls 1 to 4 and Fragments 1 to 6 scanned at Diamond before 2025: cite EduceLab-Scrolls (Parsons et al. 2023) and state that data "were obtained from the EduceLab-Scrolls dataset" [VC-Data] [Parsons2023].

Software: villa has a citation file since 8 December 2026 (#2917). It asks for the PHerc. 1667 paper [Angelotti2026a]; for the spiral fit also Henderson's paper [Henderson2026]; and for VC3D also EduceLab's original Volume Cartographer (doi:10.5281/zenodo.4604881) [Villa-2026-12-23].
