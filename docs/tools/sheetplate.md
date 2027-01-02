# sheetplate: one picture of a traced surface where it leans most against the papyrus sheets

`python3 -m kit.sheetplate` lays each traced surface of a region flat, and cuts through the CT at the place where that surface leans most against the sheets, with every surface as a line.

| Field | Value |
| --- | --- |
| Id | `sheetplate` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python3 -m kit.sheetplate VOL.npy --surface NAME=FOLDER --out PLATE.png`, `python3 -m kit.sheetplate --example FOLDER` |
| Code | `kit/sheetplate.py` |
| Tests | `tests/test_sheetplate.py` |
| Needs | Python 3.10 or newer, numpy, scipy, tifffile and matplotlib; imagecodecs for compressed TIFF files. The `maps` extra of this package holds all of them but matplotlib |
| Runs on | CPU. Five surfaces in a block of 112 x 300 x 300 voxels took 6 s and 0.6 GB (2 January 2027, 4-core cloud container) |
| Network | None |
| Writes | The picture named by `--out`. `--example`: `VOL.npy` and two surfaces in a new folder |
| Go-ahead | Not needed. Local files only |
| Released | Public `main` since 2027-01-02 |
| Checked | 2027-01-02 against commit `d86c626` |

## What it does

One row for each surface, at most five:

- **Left:** the surface laid flat, gray as the CT is on it, so that its fibers show. A solid and a dashed mark say where the two cuts lie.
- **Middle and right:** two plane cuts through the CT, one along the grid's rows and one along its columns (at right angles only where the grid is). Every surface is a line in them, the row's own the thicker one. Plain blue gray is outside the block or the surface.

To read a cut, follow the thick line from one end to the other:

- It runs along one bright band: the surface stays on its sheet there.
- It is on one band at one end and on the next band at the other: the surface jumps. On the way it crosses a dark gap, or two bands pressed into one. A band twice as thick as the others is often two sheets.
- It leaves its band and comes back to the same one, or runs straight through a dark break in the band: that is no jump. A jump elsewhere on the surface can still be there: look for dark stripes in the flat view and cut a smaller block around them.

The place of the cuts comes from the CT and the surface alone. The command prints how far the surface leans there, in degrees. That number is no verdict: a surface that leaves its sheet and comes back leans as much as one that jumps.

A plate shows geometry. It says nothing about ink and is not a reading.

## When to use it

- To see whether a traced surface stays on its sheet at the place where it leans most.
- To compare the surfaces of several tools in one region.

Do not use it:

- to count the jumps of a long segment: it shows one place for each surface ([meshqa](meshqa.md) goes over a whole surface);
- where two sheets are pressed together nearly everywhere: no cut can tell them apart there;
- across the edge of a masked scan: where part of the block is set to zero, the cut goes to the edge of the mask. Choose a block inside it.

## Quick start

From a clone of this repository:

```bash
python3 -m pip install numpy scipy tifffile imagecodecs matplotlib
python3 -m kit.sheetplate --example toy
python3 -m kit.sheetplate toy/VOL.npy --surface stays=toy/stays --surface jumps=toy/jumps --out toy/plate.png
```

The second line writes a made-up block of flat sheets and two surfaces. The third draws the plate: `stays` leans 0.1 degrees, and `jumps` leans 37 where its line goes from one band to the next.

## Checks and controls

Claim label: Model output (one reader's answers on made-up regions, scored against their exact truth)

**What was tested.** One reader, a language model that saw only the pictures and a page on how to read them, judged 20 made-up regions of rolled sheets on 1 January 2027. In ten, one or all of three surfaces jumped to the next sheet. In the other ten, none did. The rule, at least 9 of 10 jumps found and at most 1 false alarm, was written before the plates were drawn.

| Measure | Result |
| --- | --- |
| Jumps found | 10 of 10 |
| False alarms | 0 of 10 |

**What limits it:**

- Made-up sheets only. Real papyrus is torn and folded, and real tracers fail in other ways. Nothing is shown for a real scan. In our one look at a real scan the lean in degrees did not tell good surfaces from bad ones, so look at the picture and do not sort by the number.
- Ten and ten is a small count. The true share of such jumps a reader finds may be as low as 0.74, and the true share of false alarms as high as 0.26 (one sided, 95 percent).
- Only 2 of the 10 regions without a jump held a near miss, a surface that leaves its sheet by half the way and comes back.
- Regions whose two sheets were pressed together over more than 0.8 of their area were left out by the rule.
- Few jumps lay inside hard pressed sheets, and the reader was least sure on one of those. In an earlier pilot, before the last changes to the tool, the one miss of five jumps was of that kind.
- The reader was not a person who knows papyrus.

The generator of those regions and the 20 plates are not in this repository, so the result cannot be repeated from here. Since then the command trims surfaces to the block and gives no lean where the CT is empty. On the built-in example both changes leave the numbers of a surface inside the block as they were.

The tests can fail: they check on the example that the cut meets the jump and that its line goes from one band to the next, and that a hole in a sheet does not look like a jump.

## Commands and options

| Option | Default | Meaning |
| --- | --- | --- |
| `VOL.npy` | required | The block of CT, z y x |
| `--surface NAME=FOLDER` | required, up to 5 times | A tifxyz surface |
| `--out` | required | The picture; its ending sets the format |
| `--origin Z Y X` | 0 0 0 | Where the block starts, in the surfaces' coordinates |
| `--um` | none | Voxel size in micrometers, for the width of a cut in millimeters |
| `--title` | none | Text at the top |
| `--example FOLDER` | none | Write the made-up block and its two surfaces to a new folder, and stop |

## Python API

`from kit import sheetplate`. A surface is a name, its points (rows, columns, 3) as x, y, z, and a mask of the real points.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `plate(vol, surfaces, out, origin, um, title)` | The places and leans as numbers | `PlateError` | Draws the picture |
| `analyse(vol, surfaces, origin)` | A list, one entry for each surface | `PlateError` | The same without a picture |
| `read_surface(folder)` | Points and mask | `PlateError` | Honors `mask.tif` |
| `trim(P, ok, origin, shape)` | The part of a surface inside the block | `PlateError` when none is | A surface inside already comes back as it is |
| `read_block(path)` | The block as an array | `PlateError` | Turns half floats and foreign byte order into 32 bit floats |
| `resample(P, ok, step)`, `frame(Q, ok)` | The surface on a finer grid; its tangents, its normal and where they hold | `PlateError` | |
| `sheet_normals(vol)`, `lean(T, Q, n, good, origin)`, `pick(L)` | The sheets' direction, the lean in degrees, the place of the largest | `PlateError` | |
| `cut_lines(Q, ok, p, e1, e2)`, `cut_image(vol, origin, p, e1, e2)`, `flat_image(vol, origin, P, ok)` | The lines of a cut, its picture, the flat view | `PlateError` | |
| `example()` | The made-up block and its surfaces | nothing | `write_example(folder)` writes them |
| `main(argv=None)` | Exit code | `SystemExit` on a wrong call | The command line |

## Inputs

- A block of CT as `.npy`, whole numbers or floats, in the order z, y, x. Memory is about 50 bytes a voxel, so keep it to some hundred voxels a side. To cut one from a zarr array: `np.save("VOL.npy", array[z0:z1, y0:y1, x0:x1])`, then `--origin z0 y0 x0`.
- One to five tifxyz folders with `x.tif`, `y.tif` and `z.tif`. A point with a negative coordinate (-1 marks a hole) is left out, and so is one where `mask.tif` is zero; that mask may be finer than the grid by a whole factor. Only the part of a surface inside the block is used.

The block and the surfaces must count the same voxels. If the block is from a smaller level of the scan, divide the surface's coordinates to match. An `--origin` that is wrong by a few voxels gives no error: every surface then usually lies off its band all along the cut, but a shift of one sheet spacing puts it on the next band.

All lengths are set in voxels, for sheets about 14 voxels apart (about 0.12 mm at 8.64 micrometers). On a finer scan take a smaller level, or the cut shows less than one sheet.

## Outputs

One picture, and one JSON line: for each surface the point the cuts go through (`cut_at_xyz`) and the lean there (`lean_deg`).

| Exit code | Meaning |
| --- | --- |
| `0` | The picture, or the example, is written |
| `2` | Bad input or a missing package, one line on stderr; or a wrong argument |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit sheetplate needs ...: python -m pip install numpy scipy tifffile imagecodecs matplotlib` | A package is missing | Run the line it prints |
| `...: no x.tif; a tifxyz surface has x.tif, y.tif and z.tif` | Not a surface folder | Give the folder that holds the three files |
| `...: x.tif, y.tif and z.tif must be single pictures of one size` | Stacked or mixed files | Export them again |
| `... requires the 'imagecodecs' package` | The TIFF files are compressed | `python -m pip install imagecodecs` |
| `...: mask.tif of ... does not fit a grid of ...` | The mask is from another surface | Use its own mask, or move it away |
| `...: no point inside the block; the block is ..., the surface ...: check --origin` | The two do not overlap | Compare the two ranges: a wrong `--origin`, or another level of the scan |
| `...: the surface has no valid point`, `...: no two neighbouring points` | The surface is empty, or only single points of it are valid or in the block | Check the trace, or take a larger block |
| `...: no point at which the lean can be measured` | The CT around the surface has one value, or the surface is a few points wide | Check the block |
| `...: too large to lay flat (... million voxels); a surface that enters the block in several places must be cut into one piece for each` | A long segment enters the block in places far apart on its grid | Cut out one piece of it for each place |
| `...: not one block of numbers in z, y, x`; `the volume is no block of z, y, x` from `plate` | The array has other dimensions, or is an `.npz` | Save one 3D array |
| `...: the block holds NaN or infinity: set those voxels to 0` | A float block marks empty voxels with NaN, or holds infinity | Set them to 0, and keep the block inside the mask |
| `a plate holds 1 to 5 surfaces` | Too many | Draw two plates |
| `--surface ...: write NAME=FOLDER` | The name is missing | Add it |
| `... is not empty: name a new folder` | `--example` does not write over files | Name another folder |
| `--example goes alone` | It was given with a block, a surface or `--out` | Run it by itself, then draw the plate |
| `VOL.npy, --surface and --out are needed (or --example FOLDER)` | One of the three is missing | Add it |
| `kit sheetplate: ...` on stderr with another text, exit code 2 | A file cannot be read or written; the rest of the line says which | Fix what the line names and rerun |

## How it works

The surface is put on a grid of 2 voxels. The structure tensor of the CT, taken over 6 voxels, gives the direction across the sheets at each point. The angle between it and the surface's normal, averaged over 5 voxels, is the lean. Each cut is a plane through the point of the largest lean, spanned by the surface's normal and one of its two tangents. So the sheets look tilted where the surface leans. The lines are the exact crossings of that plane with the triangles of every surface's grid.

## Cost and time

Free, one processor, seconds.

## For agents

- **Command:** `python3 -m kit.sheetplate VOL.npy --surface A=FOLDER --out PLATE.png --origin Z Y X`.
- **Parse:** the one JSON line on stdout.
- **Rerun:** safe; the picture is written again.
- **Success:** exit 0 and the picture.
- **Not a pass:** a plate that looks clean, since it shows one place for each surface; a small `lean_deg`, since no cutoff was tested.
- **Go-ahead:** Nothing.
- **Never:** call a plate a reading.

## Tests

`python3 -m unittest tests.test_sheetplate`. Tests whose packages are missing are skipped.

## History

- 2027-01-02: first public release, prepared from commit `d86c626`.

## Related

- [meshqa](meshqa.md): checks a whole surface for faults and jumps.
- [vc3d-seat](vc3d-seat.md): scores whether a surface lies on a papyrus layer.
- [stackcheck](stackcheck.md): order, spacing and overlaps of neighboring surfaces.
- [tifxyz](tifxyz.md): the surface format.
