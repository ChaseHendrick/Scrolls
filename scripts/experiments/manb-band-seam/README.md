# MANB horizontal band: scan seam check (2 Dec 2026)

A community member asked whether a horizontal band seen in PHercMANB is a stitching seam in the scan. These scripts read low-resolution levels of the public volume (`PHercMANB/volumes/20260323091048-2.399um-0.2m-78keV-masked.zarr`, levels 3 to 5, Vesuvius Challenge open data, CC BY-NC 4.0) and profile it slice by slice along z. They ran on a CPU in a few minutes; nothing is stored here but code.

| Script | What it does |
| --- | --- |
| `fetch.py` | Reads the central x-z and y-z planes of level 5 |
| `l4.py` | Reads two z-ranges of level 4 through the center |
| `l3.py` | Reads a central column of level 3 |
| `an.py`, `inner.py`, `l3an.py` | Per slice: mean grey level of papyrus, high-frequency energy, z-to-z jump, slice-to-slice correlation and sub-pixel x-y shift (phase correlation) |

What it found (Sourced fact for the metadata; the rest are direct measurements of the CT, not model output):

- The scan metadata records one continuous helical scan at ESRF BM18 (`nb_scans: 1`), so there are no separately scanned z-segments to join.
- No step in grey level: the papyrus mean drifts smoothly with density through every slice at about 19 µm voxels.
- No alignment jump: the median slice-to-slice shift is 0.4 µm, with nothing repeating at the helical pitch.
- The band lines up with a crumpled, swirled zone around zarr z 45,500 to 46,500 (full resolution) that covers only part of the width, with continuous layers above and below. That reads as deformed papyrus, not a scan artifact (Interpretation).
- The volume's built-in mask lets the mount and support through in about 40 slices between z 27,000 and 53,000, which can look like non-scroll material.

Limits: low resolution only (levels 3 to 5); no full-resolution slice was examined. No figure is included because PHercMANB is a prize-listed scroll, and the media rule keeps its stills out of this repository.

Run: `python fetch.py` (and `l3.py`, `l4.py`) writes into `data/`; then `python an.py data/FILE.npz`, `python inner.py`, `python l3an.py`. Needs numpy only.
