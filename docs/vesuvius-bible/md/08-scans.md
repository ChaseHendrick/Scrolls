<a id="ch-scans"></a>

# Synchrotrons and Scan Campaigns {#ch-scans}

> **Chapter summary.** The Herculaneum scrolls have been scanned at two synchrotrons: the Diamond Light Source in Oxfordshire (beamline I12, from 2019 to 2025) and the European Synchrotron (ESRF) in Grenoble (beamlines BM18 and ID11, from 2025). On 23 December 2026 the public open-data catalog lists 60 samples and 84 scans; on 15 October it listed 45 and 67. The newest scans date from the first week of December 2026, and the raw X-ray projections of 48 scans are now public. This chapter describes the facilities, the logistics of a scan session, and every campaign represented in the public data, with voxel sizes, energies and distances.

## What a synchrotron is

A synchrotron is a particle accelerator that keeps electrons circulating at nearly the speed of light in a storage ring. When magnets bend their path, the electrons emit **synchrotron radiation**: intense, highly collimated light from the infrared to hard X-rays [WP-SynchrotronRadiation]. Experimental stations called **beamlines** branch off the ring. For tomography of scrolls the key properties are high flux (short scans at fine resolution), a choice of monochromatic energies, and, at fourth-generation sources, high spatial coherence, which strengthens propagation-based phase contrast ([Chapter 7](07-xray.md#ch-xray)) [VC-SummerHaze].

## Diamond Light Source

Diamond is the United Kingdom's national synchrotron, at the Harwell Science and Innovation Campus in Oxfordshire. It is a 3 GeV medium-energy machine with 32 beamlines; it produced its first user beam in January 2007 and was formally opened in October 2007. Construction cost £260 million, covering the synchrotron building, accelerators, the first seven beamlines and the adjacent office block, Diamond House [WP-Diamond]. Herculaneum scans there were made on beamline **I12**, whose optical modules 2 and 3 give pixel sizes of 7.91 µm and 3.24 µm [VC-NewScans2023].

> **Photograph (not stored in git; see the caption for source and license):** A panoramic view inside the Diamond synchrotron building, showing the curved experimental hall and beamline hutches.
*Figure 8.1. Inside the Diamond Light Source synchrotron building (2018). Photo: Prosthetic Head, via Wikimedia Commons. License: CC BY-SA 4.0. <https://commons.wikimedia.org/wiki/File:Diamond_Inside_Panorama.jpg>*

> **Photograph (not stored in git; see the caption for source and license):** Diamond House, a modern office building with glass and gray panels at the Diamond Light Source site.
*Figure 8.2. Diamond House, the office building of the Diamond Light Source synchrotron. Photo: Sintakso, via Wikimedia Commons. License: CC BY-SA 4.0. <https://commons.wikimedia.org/wiki/File:Diamond-House.jpg>*

## The European Synchrotron (ESRF)

The ESRF in Grenoble, France, is a joint facility supported by 19 countries. Inaugurated in 1994 as the world's first third-generation synchrotron, it has an 844 m storage ring operating at 6 GeV and 46 beamlines. Its Extremely Brilliant Source (EBS) upgrade, built from 2018 to 2020, made it the first fourth-generation high-energy synchrotron, with X-ray intensity improved by a factor of 100; it reopened to users on 25 August 2020 [WP-ESRF]. **BM18** is a beamline "specifically designed to harness the coherence of a 4th generation synchrotron for phase-contrast X-ray tomography" of large objects [VC-SummerHaze]. **ID11** was used for the 0.55 µm region-of-interest scan of a fragment in July 2025 [VC-CompressedRegions].

> **Photograph (not stored in git; see the caption for source and license):** The Grenoble valley seen from the Moucherotte, with the ESRF ring at the confluence of the rivers in the center and the Chartreuse massif behind.
*Figure 8.3. The Grenoble valley with the European Synchrotron in the center and the Massif de la Chartreuse in the background (December 2020). Photo: Marco Cammarata, via Wikimedia Commons. License: CC BY-SA 4.0. <https://commons.wikimedia.org/wiki/File:Esrf_chartreuse_01.jpg>*

## Preparing a scroll for the beam

Scanning a Herculaneum scroll is a logistics project. The steps described by the Vesuvius Challenge and EduceLab [VC-NewScans2023] [VC-ScanningAtScale]:

1. **Selection and photogrammetry.** In Naples, conservators and scientists select scrolls and photograph each one on a rotating platform with a known scale, producing an accurate 3D model of its exterior.
2. **Case design.** From the model, a form-fitting case is designed and 3D printed (in 2023, Nylon 12 by HP Multi Jet Fusion). The scroll is wrapped in PTFE (Teflon) relic wrap inside it and stays in the case for transport and scanning.
3. **Transport.** Cases travel in foam-lined hard cases. In September 2023 storms grounded commercial flights from Naples; Nat Friedman chartered a private plane so the scrolls reached Diamond in time for the scan slot [VC-NewScans2023].
4. **Mounting and settling.** At the facility the case is mounted vertically and allowed to settle before imaging, because shifting during a multi-hour scan would blur the data.
5. **Grid scanning.** Large scrolls exceed the field of view, so they are scanned in overlapping grids ("double-double" scans): centered, rotated 180 degrees, offset, lowered and rotated again, with the parts stitched into full projections. Scrolls taller than the stage travel are scanned in parts using a manual lab jack [VC-ScanningAtScale]. Scrolls 1 and 2 were each scanned in two overlapping halves for this reason [VC-NewData2024].
6. **Reconstruction.** Projections are reconstructed into slices by filtered back-projection. In 2023 a reproducible reconstruction pipeline, run right after each scan, replaced the 2019 workflow in which the team waited days or weeks to see the first slices [VC-NewScans2023].

## Campaigns

The table summarizes the campaigns visible in the public record. Facility and beamline for scans in the open-data catalog are taken from the catalog metadata; counts are numbers of catalog scans, not physical scrolls.

| Period | Facility, beamline | Samples | Voxel sizes | Energies | Notes | Source |
|---|---|---|---|---|---|---|
| 2009 | laboratory micro-CT (Paris) | PHerc. Paris 3 and PHerc. Paris 4 | 27.17 µm (Paris 3); 23.94 µm (Paris 4) | 70 kV | no ink visible | [Parsons2023] [WP-HercPapyri] |
| 2019 | Diamond, I12 | Scrolls 1 and 2 (PHerc. Paris 4, Paris 3), fragments | 7.91 µm (scrolls); 3.24 µm (fragments) | 54 keV (and 88 keV for fragments) | data of the 2023 challenge; catalog timestamps for these volumes are dated February 2023 | [Parsons2023] [VC-NewScans2023] [VC-Catalog] |
| Sept to Oct 2023 | Diamond, I12 | PHerc. 332, PHerc. 1667, two fragments, carbon phantom | 7.91 and 3.24 µm (the phantom at 3.24 µm only) | 53, 70, 88, 105 keV | eight volumes per main sample, four of the phantom | [VC-NewScans2023] |
| Jul 2024 | Diamond, I12 | PHerc. 172 (Scroll 5, Bodleian) | 7.91 µm | 53 keV | visible ink; First Title; scanned in two halves on 15 July 2024, although the catalog dates the scan entry 24 October 2024 | [VC-Scroll5] [VC-Catalog] |
| Mar 2025 | Diamond, I12 | 8 catalog scans: PHerc. 115, 802, 803, 804, 842, 1212, 1455 and 1542 | 7.91 µm | 53 keV | dated 28 to 31 March; raw projections only, no volume yet | [VC-Catalog] |
| Apr 2025 | Diamond | 20 scrolls in one session | not stated in post | | test of the "productionization" of scanning | [VC-ScanningAtScale] |
| May 2025 | ESRF, BM18 | 18 catalog scans (scrolls and fragments PHerc. 9B, 343P, 500P2) | 8.64 µm; 2.215 µm; 4.317 µm | 111 to 116 keV | first BM18 batch | [VC-SummerHaze] [VC-Catalog] |
| Jul 2025 | ESRF, BM18 | 21 catalog scans | 9.362 µm; 2.403 µm | 113 keV; 77 keV | 9 µm survey and 2.4 µm scans | [VC-Catalog] |
| Jul 2025 | ESRF, ID11 | PHerc. 500P2 region | 0.55 µm | 65 keV | explains compressed-region haze | [VC-CompressedRegions] [VC-Catalog] |
| Dec 2025 | ESRF, BM18 | 14 catalog scans | 2.399 µm; 1.129 µm; 8.102 µm | 78 keV; 59 keV; 121 keV | includes PHerc. 1667, 139, 814; the 8.102 µm scan is of the fragment PHerc. MAN Bp, raw projections only | [VC-Catalog] |
| Mar 2026 | ESRF, BM18 | PHerc. Paris 3 and Paris 4 | 2.4 µm; 1.129 µm; 45.532 µm overview | 78, 137 keV; 74, 110 keV | the Scroll 1 rescan | [VC-Catalog] [Angelotti2026a] |
| Dec 2026 | ESRF, BM18 | 8 catalog scans: seven fragments (PHerc. 525, 608p, 1482p, 1585p, 1592p, 1756p and "cass. 94 s. numero") and PHerc. 1447 | 8.139 µm | 99 keV | dated 1 to 5 December | [VC-Catalog] |

**Partly resolved.** On 15 October 2026 the scans of the April 2025 Diamond session could not be found in the catalog under that date. On 20 December 2026 the raw projections of eight scrolls scanned on I12 from 28 to 31 March 2025 were added [VC-Catalog]. The newsletter of 25 April 2025 wrote that the twenty were scanned "this past week" [VC-ScanningAtScale], which does not match those dates, and no source consulted says whether the eight belong to the twenty. Nothing else in the catalog can be matched to that session.

### New since October 2026

Between 15 October and 23 December 2026 the catalog gained 15 samples, 17 scans and 30 volumes [VC-Catalog]:

- **New BM18 scans.** Seven fragments and a second scan of the scroll PHerc. 1447 were scanned at 8.139 µm, 99 keV and a distance of 1.65 m from 1 to 5 December 2026. Their eight volumes were made on 22 and 23 December 2026.
- **Older scans, newly listed.** The eight I12 scans of March 2025 above, and a scan of PHerc. MAN Bp at 8.102 µm and 121 keV from December 2025.
- **New reconstructions of older scans.** PHerc. 125, 172 and 306B each have a new reconstruction, made in early December 2026 from the raw projections with the villa tool `vc_tomography` (see below). On the evening of 23 December 19 more joined the catalog, with the same "vctomo" in their names: a second one of PHerc. 125, and one each of PHerc. 139, 175B, 191, 211, 257, 268, 343, 358, 483A, 490A, 490B, 813, 814, 1203, 1218 and 1447 and of the fragments PHerc. 9B and 343P. All 19 are of scans with 8.64 or 9.362 µm voxels [VC-Catalog] [VC-DataBrowser].

The new entries are not final. Documentation in villa describes a finer scan of PHerc. 608, a four-part mosaic at 2.396 µm made at BM18 on 1 December 2026, that the catalog does not list [Villa-VcTomography].

The eight volumes of the new scans and the 19 reconstructions of 23 December exist only in a new compressed form: Zarr version 3 with the `vc-delta3d` codec, marked `.vcd3d.zarr` [VC-Catalog] [VcDelta3D]. A reader without that codec cannot open them; the codec installs from PyPI as `vc-delta3d`. Its page gives lossless storage at about 27 percent of the raw size on masked scroll data [VcDelta3D]. Since 24 December the Neuroglancer links in the data browser open a build of that viewer which has the codec, so these volumes can be looked at in a web browser [Villa-PR3114]. Of the 104 volumes, 69 have both the older OME-Zarr copy and the new one, 8 only the older one and 27 only the new one [VC-Catalog].

![Scatter plot of public scans: voxel size on a log axis against scan date, colored by facility, with marker size showing X-ray energy. The newest group is at 8.1 micrometers in December 2026.](../figures/charts/scans_timeline.svg)
*Figure 8.4. Every scan in the public open-data catalog by date and voxel size, colored by facility; larger markers mean higher energy. The dates are the catalog's own, so the 2019 scans of PHerc. Paris 4 appear in 2023 and the July 2024 scan of PHerc. 172 in October 2024. Chart by the editors. Data: data/catalog_scans.csv (from the Vesuvius Challenge open-data catalog, metadata.json, retrieved 23 December 2026). License: CC BY 4.0 (this book).*

![Scatter plot of X-ray energy against voxel size for all public scans, showing clusters at 7.91 micrometers and 53 keV (Diamond), 8.6 to 9.4 micrometers at 113 to 116 keV, 8.1 micrometers at 99 keV, and 2.4 micrometers at 77 to 78 keV (ESRF).](../figures/charts/scans_energy_voxel.svg)
*Figure 8.5. Energy versus voxel size for every public scan. The clusters correspond to the regimes in Chapter 7. Chart by the editors. Data: data/catalog_scans.csv. License: CC BY 4.0 (this book).*

## Throughput

The July 2025 master plan, which the challenge now marks as archived, reported that by "pioneering cutting-edge X-ray scanning techniques, such as tetra-, hexa-, and octa-helical acquisitions on the BM18 beamline at ESRF, we can now scan a large scroll at 9.2 µm pixel size in under two hours. This more than halves the scan time compared to our previous sessions, while also improving effective resolution. More than thirty scrolls have been scanned under varied setups" [VC-MasterPlan]. The stated long-term aim is to scan the roughly 300 extant scrolls, mostly in Naples, and the plan estimates that scanning and reading the remainder could take two to three years once unwrapping and ink detection generalize [VC-MasterPlan].

The catalog records start and end times for 20 of the 84 scans, so throughput can be read from the data [VC-Catalog]. The table leaves out two shorter scans of a region of PHerc. Paris 4:

| Scans | Voxel | How the scroll was covered | Recorded time |
|---|---|---|---|
| Diamond I12, March 2025, 8 scrolls | 7.91 µm | grids of 27 to 60 tiles | 82 to 200 minutes |
| ESRF BM18, December 2026, 7 fragments and PHerc. 1447 | 8.139 µm | one helix of 7 to 24 turns | 13 to 73 minutes |
| ESRF BM18, March 2026, PHerc. Paris 4 | 2.4 µm | one helix of 36 turns | 9.7 hours |
| ESRF BM18, March 2026, PHerc. Paris 3 | 2.4 µm | one helix of 33 turns | 9.5 hours |

The times are the difference between the recorded start and end, computed by the editors. They leave out changing the sample, calibration and reconstruction. The two Paris figures are each for one helix, not for the whole scan: the ESRF describes the full scan of PHerc. Paris 4 as assembled from four acquisitions [ESRF-PHercParis4-16bit].

## Raw projections, and making your own volume

In October 2026 the open-data catalog offered finished volumes but no raw projections. The bucket now also holds the projections of 48 of the 84 scans, under `SAMPLE/projections/SCAN_ID/` [VC-Catalog]. The first two sets, PHerc. 125 and 306B, are dated 26 November; most of the others were added on 20 December 2026. They cover the ESRF scans with voxels of 8.1 to 9.4 µm and the Diamond scans made since July 2024. No scan with a voxel size below 7.9 µm has its projections in the catalog, and neither do the 2023 Diamond scans or the two 45.5 µm overviews.

They are large. One helix of PHerc. 1592p is about 1.8 TB in 1,441 files, more than twice the 0.74 TB of its finished 8-bit volume; the grid scan of PHerc. 842 is about 1.2 TB in 55 files (listed by the editors on 23 December 2026).

The matching software is `vc_tomography`, merged into villa on 7 December 2026 [Villa-PR2881]. It measures the geometry and intensity of a scan from its frames and writes slices or OME-Zarr volumes, for BM18 helical scans, BM18 mosaics and Diamond I12 grids. It can read BM18 scans straight from the bucket, a few slices at a time; the I12 layout must first be on disk [Villa-VcTomography]. The user chooses the phase retrieval ([Chapter 7](07-xray.md#ch-xray)). This matters because a second, independent reconstruction can now be compared with the published one on the same scan.

Two cautions. A new reconstruction shows the same X-ray data, not new evidence, and an ink map made from it is still model output. And the rules of the 3D Ink Detection Prize, open until 10 January 2027, bar training on the highest third of each 8 to 9 µm Grand Prize volume "plus any other scan, at any resolution, covering the same physical region" [VC-Prizes]. As the editors read that rule, it also covers the raw projections of those regions, their new reconstructions, and the same third of the new scan of PHerc. 1447.

## Sizes of the largest volumes

The open-data catalog records the array shape of each volume. The largest public volumes are the 2026 BM18 scans at 2.4 µm. Their bounding arrays, at one byte per voxel, are on the order of 10 to 120 TB before compression and masking:

| Sample | Volume | Voxel | Array shape (z, y, x) | Uncompressed size at 8 bits |
|---|---|---|---|---|
| PHerc. Paris 3 | 2026 BM18 | 2.400 µm | 68,417 x 42,403 x 42,403 | about 123 TB |
| PHerc. Paris 4 | 2026 BM18 | 2.400 µm | 75,784 x 32,693 x 32,693 | about 81 TB |
| PHerc. Paris 4 | 2026 BM18 | 1.129 µm | 59,969 x 36,006 x 32,354 | about 70 TB |
| PHerc. 139 | 2025 BM18 | 2.399 µm | 76,945 x 26,511 x 26,511 | about 54 TB |
| PHerc. MAN B | 2025 BM18 | 2.399 µm | 72,681 x 26,723 x 26,723 | about 52 TB |
| PHerc. 814 | 2025 BM18 | 2.399 µm | 74,568 x 23,891 x 23,891 | about 43 TB |

Source: [VC-Catalog] (shape field); sizes are the product of the shape, not the stored size. The stored size is much smaller: the box includes empty space around the scroll, empty chunks are not stored, and the newer copies are also compressed without loss ([Chapter 23](23-formats.md#ch-formats)). The PHerc. 139 row is the remasked volume of 30 September 2026, which the catalog names as the replacement for the volume of 2 January 2026 [VC-Catalog]. None of the volumes added since October is among the largest: the December 2026 volumes are 0.1 to 2.2 TB. See [Chapter 25](25-compute.md#ch-compute) for storage and compute.

## Licenses of the scan data

Scan volumes in the open-data catalog carry one of two licenses: **CC BY-NC 4.0** (97 volumes, including all ESRF data) or the **EduceLab Data License** (7 volumes, the older Diamond data) [VC-Catalog] [VC-DataBrowser]. Publication of hidden text derived from the data is additionally governed by the Vesuvius Challenge data agreement, and the data of PHerc. Paris 4 carry an extra condition until 25 June 2027 ([Chapter 28](28-ethics.md#ch-ethics)). This book reproduces no images derived from the scan data.

## 16-bit reconstructions on the ESRF portal

The ESRF's Cultural Heritage Tomography database holds 16-bit reconstructions of three 2.4 µm Herculaneum scans that the open-data catalog does not link. All were registered with DOIs on 22 July 2026 [DataCite-ESRF]:

- **PHerc. 139** (2.399 µm, 78 keV, 113 files in ZIP parts of about 107 GB) [ESRF-PHerc0139-16bit].
- **PHerc. 1667** (2.399 µm, 78 keV, 17 parts of about 1.79 TB in all, plus a 2x binned JP2 copy of about 224 GB) [ESRF-PHerc1667-16bit].
- **PHerc. Paris 4** (2.4 µm, the complete scroll). Two DOIs carry the same description and point to the same dataset page [ESRF-PHercParis4-16bit]. The editors have not seen its file sizes.

Each is the reconstructed volume exported as 16-bit JP2 axial slices under CC BY-NC 4.0, downloaded through Globus [ESRF-CH-Tomo]. The 16-bit copies are not lossless: the scroll paper says that the 16-bit JPEG 2000 version was made "with a lossy compression of 10" [Angelotti2026a], and 1.79 TB for the 8.6 trillion voxels of PHerc. 1667 is indeed about a tenth of the 17 TB that uncompressed 16-bit data would take. The catalog's own volumes are stored as 8-bit integers [VC-Catalog]. The ESRF's web services are offline for its winter closure from 24 December 2026 to 4 January 2027 [ESRF-Closure2026].

Whether the 8-bit copies lose signal was checked without any model on open-data PHerc. 1667 at 2.399 µm (editors' measurement, 7 November 2026 [Editors-2026-11-07]). In four papyrus blocks the high-pass noise was 2.6 to 4.3 gray levels (a lower bound) and the adjacent-slice difference 7.5 to 9.0 levels (an upper bound that includes structure); rounding to 8 bits adds about 0.29 levels, under 1 percent of the noise variance. The stored 9.6 µm level equals the 4 x 4 x 4 mean of level 0 rounded again to 8 bits, which adds about 0.3 levels more. Interpretation: the 16-bit copies can add little over open-data level 0; the one 8-bit cost seen, the second rounding of the coarse level, is avoided by averaging level 0 in floating point when making a 9.6 µm input.
