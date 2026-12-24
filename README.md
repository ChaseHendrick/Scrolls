# Sheet checks: three geometry checks for scroll surfaces

Three small command-line checks for surfaces traced or fitted in X-ray CT scans of rolled papyrus. They look at geometry only.

| Check | Question it answers |
| --- | --- |
| `kit.onsheet` | What share of each winding of a spiral fit lies on the sheets a surface prediction marks, and what is that share half a sheet off? |
| `kit.onsheetv2` | The same measurement, judged by a margin over that half-sheet control. |
| `kit.flatcheck` | How far is a flattening from an isometry (no stretch, no shear), triangle by triangle? |

**The version 2 bar is fitted, not confirmed.** The margin bar (seated minus the larger control at least 0.20) was set on the same 8 published windings it passes. That all 8 pass is therefore no evidence that the bar works. Those shares were measured on another vertex sample than the default seed now draws. The bar is not confirmed on any other windings.

Every share and score here is a model output about geometry. None of it is evidence of ink, and none of it is a reading.

## Install

Python 3.10 or newer and numpy. The on-sheet checks also need tifffile, numcodecs when the prediction's chunks are blosc, zstd or lz4, and imagecodecs when the mesh's TIFFs are LZW. There is nothing to build: run the commands from this folder.

```bash
pip install numpy tifffile numcodecs imagecodecs
```

The Python package here is named `kit`. Do not put it on one path with another package of that name.

## Use

```bash
python -m kit.onsheet check EXPORT --volume PREDICTION --out onsheet.json
python -m kit.onsheetv2 rejudge onsheet.json
python -m kit.flatcheck FLAT.tifxyz --json flat.json --png flat.png
```

- `EXPORT` is a tifxyz folder from villa's spiral fit, with `winding_column_ranges` and `component_winding_ids` in its `meta.json`.
- `PREDICTION` is a uint8 zarr v2 surface prediction, without its level: a folder or an `https://` URL. A URL is read without credentials, chunk by chunk, up to 8 at once. Plain `http://` is refused, and so is a redirect to it. `kit.flatcheck` uses no network.
- `FLAT.tifxyz` is a flattened tifxyz folder. An OBJ with `vt` lines works too.

| Exit code | `onsheet`, `onsheetv2` | `flatcheck` |
| --- | --- | --- |
| 0 | at least one winding passed | measured |
| 1 | no winding passed | not used |
| 2 | refused | refused |

Full pages: [onsheet and onsheetv2](docs/tools/onsheet.md), [flatcheck](docs/tools/flatcheck.md).

## The on-sheet rules

Up to 600 vertices are drawn per winding with a fixed seed. A vertex is seated when the prediction marks a voxel in a small cube about it. The control moves the same vertices half a sheet spacing along their normals, both ways.

- Version 1 (`kit.onsheet`): PASS when the seated share is at least 0.70 and both controls are at most 0.40.
- Version 2 (`kit.onsheetv2`): PASS when the seated share is at least 0.70 and seated minus the larger control is at least 0.20. The 0.20 was set on the same 8 published windings it passes, so it is fitted to them and is not confirmed on any others. Version 1's cap can turn away a good winding whose neighbouring sheets are close.

The 0.70 is a bar reported in the community, not calibrated here. The 0.40 is not calibrated either.

A pass says the winding lies where the prediction marks papyrus. The prediction can be wrong, and a winding that jumped to a neighbouring sheet can still pass.

## What is not measured

- This package holds no results on real meshes. Its tests use made-up cylinders, planes, grids and records only.
- Run time and memory on real meshes are not measured.
- How often either on-sheet rule passes a bad winding or fails a good one is not known.
- There is no calibration here of the limits in `flatcheck.validity()`.

## Tests

```bash
python -m unittest tests.test_onsheet tests.test_onsheetv2 tests.test_flatcheck
```

No test uses the network or scroll data. Last run on 2026-12-24 with Python 3.13, numpy 2.5 and tifffile 2026.12.

## License

[Apache-2.0](LICENSE), copyright 2026 Chase Hendrick and Scrolls contributors. The license covers this code, not any scan, mesh or prediction you run it on.
