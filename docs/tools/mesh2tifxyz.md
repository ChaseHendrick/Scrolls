# mesh2tifxyz: turn a triangle mesh with no UV map into a tifxyz grid

Unwraps a scroll sheet's triangle mesh (marching cubes or mesher output, no UV map) with a near-isometric map built from the mesh itself, and rasterizes it into a tifxyz grid in which the jumps, pinches and folds of a plain projection are mostly gone.

| Field | Value |
| --- | --- |
| Id | `mesh2tifxyz` |
| Status | Experimental |
| Kind | kit entry point |
| Area | Surfaces and tracing |
| Run | `python -m kit.mesh2tifxyz convert`, `python -m kit.mesh2tifxyz info`, `python -m kit.mesh2tifxyz bench`, `from kit import mesh2tifxyz` |
| Code | `kit/mesh2tifxyz.py` |
| Tests | `tests/test_mesh2tifxyz.py`, `tests/mesh2tifxyz_fixtures.py` |
| Needs | Python 3.10 or newer, numpy and scipy (tested with numpy 2.5.3 and scipy 1.18.1); tifffile is not needed (kit's standard-library TIFF writer); libigl (`pip install libigl`, tested 2.6.3) only for meshes with handles |
| Runs on | CPU anywhere. A 224k-face PHerc0139 winding mesh unwraps in about 17 s and a 1.7M-face marching-cubes shell of a whole winding in about 180 s (measured 2026-11-06, 4-core cloud container) |
| Network | None |
| Writes | `convert`: the OUT folder (`x.tif`, `y.tif`, `z.tif` float32 with -1 at holes, `meta.json` with the full record) and, with `--obj-out`, one OBJ with UVs. Refuses an OUT inside a git work tree and a non-empty OUT without `--force`. `bench --out FILE` writes one JSON file. `info` writes nothing |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

A tifxyz grid (x.tif, y.tif, z.tif, meta.json) samples a sheet on a regular (u, v) lattice, one node every 20 voxels of surface in villa's meshes. Making one needs a map from the sheet to the plane that is one-to-one. Meshes made by marching cubes or by a mesher from a sheet prediction have no such map. The obvious shortcut, projecting the triangles onto one plane (or cylinder) and gathering each grid node by barycentric interpolation, breaks wherever the sheet turns past the projection direction: two layers land on one node and the grid jumps between them, the sheet stands on its edge and nodes pinch together, or it folds back and cells flip.

This tool builds the map from the mesh itself. It cleans the mesh, keeps one side of a two-sided shell (marching cubes gives both faces of a thin sheet), cuts a ring that closes around the scroll's center line along one seam, fills holes with temporary faces, and computes an unwrap: a start from the winding angle (u = R theta with theta unwrapped along the mesh, v = z), a least squares conformal map (LSCM) or a Tutte embedding, refined by as-rigid-as-possible (ARAP) steps. If triangles are still flipped after that, a second run cuts each step short before any good triangle would flip. The result is close to isometric (1 UV unit is 1 voxel of surface), so nearly all grid edges come out at the step length. The record says how many flipped triangles are left (`flipped_after`); it is not always 0. Each grid node is then the barycentric point of the single triangle that covers it.

It works on geometry only: no CT, no ink. It does not fix a mesh that crosses between sheets (a wrong mesh stays wrong, with a tidy grid), does not snap to the CT, and keeps the mesh's frame. Its output is a surface for rendering; nothing it writes is a reading.

## When to use it

- A triangle mesh with no usable UVs (marching cubes of a sheet prediction, a mesher's output, a tifxyz exported to OBJ whose UVs were lost) has to become a tifxyz grid for villa's renderers, VC3D or kit tools that read tifxyz.
- A mesh's own UVs exist but overlap or fold, and the grid made from them has jumps (`bench` shows it).
- To compare a plane or cylinder projection against a proper unwrap on a given mesh (`bench`).

Do not use it:

- for an OBJ whose UVs are already good: villa's `vc_obj2tifxyz` rasterizes existing UVs;
- for a tifxyz grid that already exists: it is one (check it with `python -m kit tifxyz check`, [page](tifxyz.md)).

## Quick start

```bash
python -m kit.mesh2tifxyz info MESH.obj
python -m kit.mesh2tifxyz convert MESH.obj OUT.tifxyz --obj-out MESH_uv.obj
python -m kit.mesh2tifxyz bench MESH.obj --out bench.json
```

MESH.obj is the mesh, in voxels with z along the scroll axis; OUT.tifxyz is a new folder outside git; MESH_uv.obj is the cleaned mesh with its new UVs. On a synthetic spiral with a Z fold (`spiral_mesh(n=2500, fold=True)` in `tests/mesh2tifxyz_fixtures.py`, written with `write_obj`), `convert` printed:

```
  center line estimated from the normals (radial cos^2 0.9875)
  starts: lscm 0 flips, energy 0.694, tutte 0 flips, energy 1.09, cylinder 536 flips, energy 0.378
  unwrap: from lscm, 0 flipped faces left, ARAP energy 0.000796
wrote spiral.tifxyz: grid 15 x 69 at step 20, 815 nodes, 0 contested, singular share 0.0, 0.9298 of the mesh covered, edges within 10%: 0.9851
```

It worked when `contested` and the singular share are 0 or close to it and nearly every edge is within 10 percent of the step. The mesh covered share was 0.98 to 0.996 on the PHerc0139 meshes below at step 20; the grid misses a margin under half a step at the mesh's edge, so a small mesh like this one scores lower.

## Checks and controls

`bench` runs the same rasterizer and the same grid measures on four maps of one cleaned mesh: `plane` (the plane the sheet faces most, the plain projection), `cylinder` (the winding-angle cylinder with no correction; needs a center line), `stored_uv` (the mesh's own UVs scaled per axis, when it has them) and `mesh2tifxyz`. The plain maps rasterize with the first face holding a node (`mode first`), so their jumps show; this tool's grid leaves a contested node empty instead. Measures:

| Measure | Meaning |
| --- | --- |
| contested nodes | grid nodes covered by two faces more than 2 voxels apart: the projection is not one-to-one there |
| singular share | share of complete cells with an edge over 3 steps (a jump between layers) or under 0.25 step (a pinch) |
| fold cells | cells whose normal turns more than 90 degrees from a neighbor's; a real tight fold shows here too, so compare with the reference |
| edges within 10% | share of grid edges within 10 percent of the step (an isometric grid gives 1) |
| mesh covered | share of 20,000 area-weighted mesh samples within step / 4 voxels of the grid surface |
| flipped area | share of mesh area whose map is mirrored (minority orientation) |
| stretch p95 | area-weighted 95th percentile of max(s1, 1/s2) of the map, after a global scale |

Results of 2026-11-06, at step 20, on public scans that are on no prize list and on made-up meshes (Model output of the tool; geometry only). The PHerc0139 rows are the organizers' `*_original.obj` meshes of windings w027 and w033 ([source](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/index.html#PHerc0139/segments/)). The marching-cubes shells stand in for meshes made from a sheet prediction: the winding's mesh was sampled, voxelized at 6 or 8 voxels, blurred and meshed again with scikit-image, which gives both faces of the sheet, holes and small pieces. The synthetic rows are sizes of the fixtures larger than the ones the tests build.

Each cell is plane / cylinder / stored UV / this tool; "-" means the method does not apply.

| Mesh | Faces | Contested nodes (plane / cylinder / stored UV / this tool) | Singular share | Edges within 10% | Mesh covered | Seconds (this tool) |
| --- | --- | --- | --- | --- | --- | --- |
| Synthetic spiral, 1.4 turns | 10,388 | 178 / 0 / - / 0 | 0.72105 / 0.0 / - / 0.0 | 0.3701 / 0.7313 / - / 1.0 | 0.1306 / 0.9968 / - / 0.9925 | 0.44 |
| Synthetic spiral with a Z fold | 10,396 | 187 / 91 / - / 0 | 0.72778 / 0.0 / - / 0.0 | 0.3695 / 0.625 / - / 0.9845 | 0.1325 / 0.8066 / - / 0.9296 | 0.69 |
| Same, with a hole | 10,346 | 187 / 91 / - / 0 | 0.71667 / 0.0 / - / 0.0 | 0.3747 / 0.6283 / - / 0.9857 | 0.1366 / 0.8116 / - / 0.928 | 0.7 |
| Synthetic ring (full turn, both ends open) | 4,560 | 180 / 685 / - / 0 | 0.52105 / 0.63279 / - / 0.0 | 0.5428 / 0.5197 / - / 1.0 | 0.2389 / 0.4371 / - / 0.9788 | 0.38 |
| Synthetic two-sided shell with a Z fold | 4,064 | 156 / 0 / - / 0 | 0.60674 / 0.0 / - / 0.0 | 0.5457 / 0.9917 / - / 0.9876 | 0.2441 / 0.9314 / - / 0.9425 | 0.28 |
| PHerc0139 w027 organizers' mesh | 223,680 | 33192 / 127 / 0 / 3 | 0.03602 / 0.00521 / 3e-05 / 2e-05 | 0.6725 / 0.5123 / 0.9103 / 0.9967 | 0.3884 / 0.9738 / 0.9963 / 0.9955 | 17.49 |
| PHerc0139 w033 organizers' mesh | 238,492 | 35538 / 61 / 0 / 0 | 0.08838 / 0.00354 / 2e-05 / 3e-05 | 0.6208 / 0.5325 / 0.9415 / 0.9983 | 0.4032 / 0.9823 / 0.9964 / 0.9958 | 16.85 |
| w027 marching-cubes shell, part of the winding (8 vx) | 237,542 | 4506 / 11402 / - / 0 | 0.03223 / 0.03424 / - / 0.0 | 0.7436 / 0.5172 / - / 1.0 | 0.5163 / 0.9243 / - / 0.9827 | 13.71 |
| w033 marching-cubes shell, part of the winding (6 vx) | 621,008 | 6649 / 17638 / - / 4 | 0.02807 / 0.04011 / - / 0.0 | 0.6759 / 0.5792 / - / 0.9987 | 0.5298 / 0.9261 / - / 0.9855 | 43.34 |
| w027 marching-cubes shell, whole winding (8 vx) | 1,707,437 | 33740 / 80585 / - / 31 | 0.02843 / 0.08429 / - / 0.0 | 0.6722 / 0.5152 / - / 0.9996 | 0.4444 / 0.8907 / - / 0.9929 | 180.21 |

On the synthetic spirals the true unroll is known: the grid made from it has 0 contested nodes, 0 singular cells and 48 fold cells on the Z fold (the fold is real), against 0, 0 and 44 for this tool.

This tool left 0 contested nodes on 7 of the 10 meshes and 3, 4 and 31 on the other three, so a grid can still hold a few holes where the map overlaps itself. The singular share was at most 0.00003.

Claim label: Model output (tool measures on the named meshes); Interpretation for whether a grid is good enough for a given render.

## Commands and options

### `python -m kit.mesh2tifxyz convert`

```
usage: python -m kit.mesh2tifxyz convert [-h] [--center X Y]
                                         [--centerline CENTERLINE]
                                         [--side {auto,outer,inner,keep}]
                                         [--step STEP] [--iters ITERS]
                                         [--json]
                                         [--init {auto,lscm,cylinder,tutte}]
                                         [--all-pieces]
                                         [--contested-tol CONTESTED_TOL]
                                         [--obj-out OBJ_OUT] [--uuid UUID]
                                         [--force]
                                         mesh out
```

| Option | Default | Meaning |
| --- | --- | --- |
| `mesh` | required | a Wavefront OBJ triangle (or polygon) mesh in voxels, z along the scroll axis |
| `out` | required | the tifxyz folder to write (outside any git work tree) |
| `--center X Y` | estimated | the center line as a fixed x, y |
| `--centerline CENTERLINE` | estimated | a JSON list of [x, y, z] center points (or `{"points": [...]}`) |
| `--side` | `auto` | for a two-sided shell: keep the side facing away from the center (`outer`) or toward it (`inner`); `auto` splits only when the shell test says two-sided; `keep` never splits |
| `--step` | `20` | grid step in voxels of surface (meta scale 1 / step, 0.05 by default) |
| `--iters` | `80` | ARAP iterations at most |
| `--json` | off | print the full record as JSON (progress lines off) |
| `--init` | `auto` | the unwrap's start: `auto` tries the winding-angle cylinder (with a center), LSCM (when the cylinder is not usable) and Tutte, and keeps the best |
| `--all-pieces` | off | convert every piece (OUT_1, OUT_2, ...) instead of only the largest; a piece that cannot be converted is recorded with its error, the rest go on and the exit code is 1 |
| `--contested-tol` | `2` | a grid node two faces put more than this many voxels apart is a hole |
| `--obj-out OBJ_OUT` | none | also write the cleaned mesh with its new UVs (voxels) as OBJ, in OUT or elsewhere; ignored when `--all-pieces` finds several pieces |
| `--uuid` | mesh name | meta.json uuid |
| `--force` | off | overwrite a non-empty OUT (files of other names in it stay) and an existing `--obj-out` file; an input is never overwritten |

### `python -m kit.mesh2tifxyz info`

Prints pieces, boundary loops and their winding numbers around the center, the Euler characteristic, the shell share and side, and where the center came from. Writes nothing.

```
usage: python -m kit.mesh2tifxyz info [-h] [--center X Y]
                                      [--centerline CENTERLINE]
                                      [--side {auto,outer,inner,keep}]
                                      [--step STEP] [--iters ITERS] [--json]
                                      mesh
```

| Option | Default | Meaning |
| --- | --- | --- |
| `mesh` | required | a Wavefront OBJ mesh |
| `--center X Y` | estimated | as for `convert` |
| `--centerline CENTERLINE` | estimated | as for `convert` |
| `--side` | `auto` | as for `convert` |
| `--step` | `20` | accepted but not used |
| `--iters` | `80` | accepted but not used |
| `--json` | off | print the full record as JSON (progress lines off) |

### `python -m kit.mesh2tifxyz bench`

Prints the measures above for each method and mesh as a table, or as JSON.

```
usage: python -m kit.mesh2tifxyz bench [-h] [--center X Y]
                                       [--centerline CENTERLINE]
                                       [--side {auto,outer,inner,keep}]
                                       [--step STEP] [--iters ITERS] [--json]
                                       [--out OUT] [--force]
                                       mesh [mesh ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `mesh` | required | one or more Wavefront OBJ meshes |
| `--out OUT` | none | write the records as JSON here; an existing file is refused without `--force` |
| `--force` | off | overwrite an existing `--out` file; an input is never overwritten |
| `--center X Y` | estimated | as for `convert`; one center for every mesh |
| `--centerline CENTERLINE` | estimated | as for `convert`; one center line for every mesh |
| `--side` | `auto` | as for `convert` |
| `--step` | `20` | as for `convert` |
| `--iters` | `80` | as for `convert` |
| `--json` | off | print the full record as JSON (progress lines off) |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `read_obj(path)` | `(V, F, UV or None)` | `MeshError` | polygons fanned; UV per vertex only when each vertex has one |
| `write_obj(path, V, F, UV=None)` | None | | |
| `clean(V, F, UV=None, keep="largest")` | `(V, F, UV, record)` | | merge, degenerate, duplicate, non-manifold, bowtie split, orient, pieces |
| `estimate_center(V, F)` | `Center` or None | | None for a patch too flat to place it |
| `shell_test(V, F)` | share 0 to 1 | | over 0.5: two-sided |
| `convert_mesh(V, F, step=20, center=None, side="auto", init="auto")` | `(xyz, valid, record, (V, F, UV))` | `MeshError` | the whole conversion |
| `rasterize(V, F, UV, step, contested_tol=2, mode="hole")` | `(xyz, valid, info)` | `MeshError` | `mode="first"` is the plain projection's behavior |
| `grid_metrics(xyz, valid, step, mesh=None)` | dict | | the bench measures |
| `uv_metrics(V, F, UV)` | dict | | map distortion |
| `bench_mesh(path, step=20)` | dict | `MeshError` | one mesh, every method |
| `face_normals(V, F)` | `(unit normals, areas)` | | |
| `edge_counts(F, n)` | `(edge keys, inverse, counts)` | | faces per undirected edge |
| `face_adjacency(F, n)` | `(graph, f1, f2, same)` | | faces sharing a manifold edge |
| `components(F, n)` | `(count, labels)` | | pieces by shared edges |
| `remove_unreferenced(V, F, *extra)` | `[V, F, *extra]` | | drops unused vertices |
| `split_bowties(F, n)` | `({"F", "src"}, extra vertices)` | | one vertex copy per fan |
| `orient(F, n)` | `(F, flipped, non-orientable pieces)` | | breadth first |
| `boundary_loops(F, n)` | list of vertex arrays | | follow boundary half-edges |
| `euler(V, F)` | int | | V - E + F |
| `load_center(center, line)` | `Center` or None | | from `--center` or `--centerline` |
| `pick_side(V, F, center, side)` | `(faces, record)` | | one side of a shell |
| `winding(center, V, loop)` | float | | turns of a loop around the center |
| `cut_ring(V, F, center)` | `(V, F, src, angle)` | | seam cut of a ring |
| `fill_holes(V, F, loops)` | `(V, F, real face count)` | | fans to centroids |
| `make_disk(V, F, center, log)` | `(V, F, real faces, src, record)` | `MeshError` | closed mesh or handles without libigl |
| `Ops(V, F, m_real=None)` | object | | per-face gradients, ARAP system, weights |
| `flips(ops, UV)` | int | | flipped real faces |
| `lscm(ops, V, boundary)` | UV | | |
| `tutte(V, F, loop, aspect)` | UV | | always one-to-one on a disk |
| `unwrap_theta(V, F, center)` | `(theta, r)` | | angle unwrapped along edges |
| `cylinder_uv(V, F, center)` | `(UV, theta)` | | the winding-angle start |
| `max_step(ops, UV, D)` | float | | first flip along D of a good face |
| `arap(ops, UV, iters)` | `(UV, record)` | | plain then guarded ARAP |
| `parameterize(V, F, m_real, center, init)` | `(UV, record)` | `MeshError` | starts and ARAP |
| `orient_uv(V, UV, theta)` | UV | | rows along z, columns along theta |
| `prepare(V, F, UV, center, side, keep)` | `(V, F, UV, center, record)` | `MeshError` | clean, center, side |
| `plain_uv(V, F, kind, center)` | UV or None | | the plane and cylinder baselines |
| `axis_scale(V, F, UV)` | UV | | a file's UVs scaled per axis to voxels |
| `check_numbers(step, iters, contested_tol)` | None | `MeshError` | a step of 0 or less, or a number that is not finite |
| `check_file(path, inputs, force, flag, made)` | None | `MeshError` | an output file that is an input, exists or has no folder |
| `check_grid_folder(out, force, inputs)` | None | `MeshError` | an OUT that must not be written; writes nothing |
| `write_tifxyz(path, xyz, valid, meta=None)` | the folder | | x.tif, y.tif, z.tif and meta.json, with the bounding box added |
| `write_grid(out, xyz, valid, step, rec, name, force)` | None | `MeshError` | `write_tifxyz` after checking OUT |
| `MeshError()` | an exception | | every refusal of this tool |
| `Center(pts, source)` | object | | the center line; `at(z)`, `theta_r(V)`, `record()` |
| `add_arguments(p)`, `run(args)`, `main(argv)` | parser, exit code | | the command line |

## Inputs

A Wavefront OBJ (`v`, optional `vt` and `vn`, `f` with `v`, `v/vt`, `v//vn` or `v/vt/vn`, negative indices allowed) in the voxels of one volume, x, y, z with z along the scroll axis. Any number of faces; peak memory was not measured. A center line, when given, is in the same frame.

## Outputs

`convert` prints one progress line per stage on stderr and a summary line; `--json` prints `{"pieces": [record, ...]}`. The record is also written into `meta.json` under `mesh2tifxyz`. `meta.json` has `format` `tifxyz`, `type` `seg`, `uuid`, `scale` `[1/step, 1/step]`, `area_vx2` and `bbox`.

| Field | Type | Meaning |
| --- | --- | --- |
| `clean` | object | vertices and faces in and out, merged vertices, degenerate, duplicate and non-manifold faces dropped, split vertices, flipped faces, pieces and their areas |
| `center` | object or null | the center line used: source and points, with the estimate's `radial_cos2` |
| `shell_share`, `side` | number, object | the shell test and the side kept with its share of the area |
| `disk` | object | boundary loops in, loops around the center, seam angle, holes filled, Euler characteristic after |
| `param` | object | each start's flips and ARAP energy, the ARAP runs (iterations, energy, flipped faces at start and end), `start`, `flipped_after` |
| `raster` | object | grid height and width, step, filled and contested nodes |
| `uv` | object | map distortion (see Checks and controls) |
| `grid` | object | grid measures (see Checks and controls) |
| `seconds` | number | wall time of the conversion |

| Exit code | Meaning |
| --- | --- |
| `0` | success: every grid (or the report) was written |
| `1` | `convert --all-pieces`: at least one piece could not be converted (its `error` is in the record) |
| `2` | a refusal or a file error, as one line `mesh2tifxyz: ...` on stderr, or a usage error. The output paths are checked before the conversion starts |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `cannot read PATH: No such file or directory` | The mesh or the center line file is missing or not readable | Fix the path |
| `PATH line 4 is not a readable f: f a b c` (Python code finds the reason in the error's `__cause__`, such as `a face needs three corners`) | A line of the OBJ is not what its first word says (a cut-off file, a word where a number belongs) | Export the mesh again |
| `the mesh has no usable face (every face is degenerate or has a vertex that is not finite)`, `the mesh has no usable face (every face lies on an edge shared by more than two faces)` | Nothing is left after cleaning | Export the mesh again |
| `has no vertices or no faces` | Not an OBJ mesh | Check the file |
| `has a face index outside its` | A broken OBJ: a face names a vertex the file does not have | Export the mesh again |
| `the mesh looks two-sided ... but no center line is known` | A shell with no center to tell its sides apart | Give `--center X Y` or `--centerline FILE`, or `--side keep` |
| `the mesh has N handle(s) ...; install libigl` | Handles (tunnels) need a cut graph | `pip install libigl` |
| `the grid has 1 nodes and no complete cell at step 20, so no surface: the unwrapped mesh is 50 x 1 voxels; lower --step` | The mesh is smaller or narrower than the step, so nothing could be written | Lower `--step`, and check that the mesh is in voxels |
| `the unwrap failed (` | The solver could not handle the mesh | Run `info`; clean the mesh |
| `--step must be a number above 0, not 0.0`, `--iters must be 0 or more, not -1`, `--contested-tol must be 0 or more, not nan`, `--center must be two finite numbers` | An option out of its range | Correct it |
| `PATH is not JSON (`, `PATH holds no list of [x, y, z] points` | A broken `--centerline` file | Give a JSON list of [x, y, z] points |
| `no start could be built` | Every start failed (a broken mesh) | Run `info`; check pieces and loops |
| `grid would be H x W; raise --step` | Over 40,000 nodes on a side | Raise `--step` |
| `... is inside the git work tree ...` | OUT inside a repository | Write outside git |
| `... exists and is not empty (--force to overwrite)` | OUT has files | Pick a new OUT or pass `--force` |
| `PATH exists and is not a folder` | OUT is a file | Pick a new OUT |
| `--obj-out PATH is the input PATH; give another file` (or `--out`), `the output PATH is the input PATH; give another OUT` | An output would replace the mesh or the center line file; `--force` does not lift this | Give another path |
| `--obj-out PATH exists (--force to overwrite)` (or `--out`) | The file exists | Give another file or pass `--force` |
| `--obj-out PATH exists and is not a file`, `--obj-out PATH: no such folder`, `--obj-out PATH is part of OUT; give another file` (or `--out`) | The path cannot hold the file | Give another file |
| `contested` above 0 or `flipped_after` above 0 in the record | Faces still overlap in the map (a fold the unwrap could not open) | The nodes there are holes; check `fold cells`, try `--init tutte` or more `--iters` |
| `the mesh is closed (no boundary); pick one side of the shell (--side) or cut it first` | The mesh has no boundary loop (a closed shell kept whole, for example with `--side keep`) | Rerun with `--side outer` or `--side inner` (and `--center` if no center line is found) |
| `kit mesh2tifxyz needs numpy and scipy: pip install numpy scipy` | numpy is missing | Install both, then rerun |
| `kit mesh2tifxyz needs scipy: pip install scipy` | scipy is missing | Install it, then rerun |

## How it works

1. Clean (`clean`): vertices within 1e-9 of the mesh's span are merged; faces with a repeated vertex or near zero area, duplicate faces and faces on edges shared by more than two faces are dropped; each fan of faces around a vertex gets its own copy of it (corners joined across shared edges); faces are oriented breadth first; the largest piece by area is kept.
2. Center (`estimate_center`): the point that maximizes the area-weighted mean cos^2 between face normals and the direction away from it, searched on shrinking grids, in up to three z slabs, fit as a line. None when the normals' mean direction is over 0.97 long (flat), the score is under 0.5 or the best point is on the search box's edge.
3. One side (`shell_test`, `pick_side`): a sampled face counts as two-sided when a face within max(12, 6 median edges) voxels behind it faces the other way; over half (`SHELL_SHARE` 0.5) means a shell. Faces are split by the sign of normal dot radial direction, smoothed by 4 rounds of neighbor majority, and the largest piece of the chosen side kept.
4. Disk (`make_disk`): boundary loops whose winding number around the center is over 0.5 in size are ring ends; with two or more, the mesh is cut along the half plane at the angle crossed by the fewest faces (72 candidates). Other loops but the longest are filled with fans to their centroid; these faces carry weight 1e-4 of their area and are never rasterized. If the Euler characteristic is still not 1, libigl's `cut_to_disk` and `cut_mesh` cut the handles.
5. Starts (`parameterize`): the winding-angle cylinder (u = median radius times theta unwrapped breadth first, v = z), LSCM (two farthest boundary vertices pinned; skipped when the cylinder has at most `FLIP_SHARE` 0.5 percent flipped faces) and Tutte (uniform weights, boundary on an ellipse with the start's aspect), each mirrored to the majority orientation and scaled to the mesh's area. The two best (flips under the limit by energy, then by flips) are refined.
6. ARAP (`arap`): local closest rotations and one global solve of the cotangent system with vertex 0 pinned (factored once). First the plain iteration, which usually opens the few folds a start has (on the 1.7M-face shell of PHerc0139 w027 it went from 68 flipped faces to 0 in 5 iterations); if faces are still flipped, a guarded iteration whose step stops at 0.9 of the first root of any good face's Jacobian determinant (`max_step`), so good faces never flip and flipped ones may unflip. Each step is halved up to 12 times until the energy drops; at most `ARAP_ITERS` 80 iterations, stopping when the energy drops less than 1e-5 relative. Of the two best starts, the result with flips under `TINY_FLIPS` (1 in 10,000 faces) and the lower energy wins.
7. Orient (`orient_uv`): rotate so z grows down the rows and theta along the columns.
8. Rasterize (`rasterize`): nodes every step on a lattice centered in the UV box; a node inside a face (barycentric tolerance 1e-7) gets the barycentric point; a node two faces put more than `CONTESTED_TOL` 2 voxels apart is a hole.

Methods followed: LSCM (Levy et al., SIGGRAPH 2002), Tutte embedding (Tutte 1963; Floater 1997), ARAP parameterization (Liu et al., SGP 2008), flip-preventing line search as in SLIM (Rabinovich et al., ACM TOG 2017).

## Cost and time

Measured 2026-11-06 in a 4-core cloud container (CPU only): 0.3 to 0.7 s for the made-up meshes of 4k to 10k faces, 17 s for 224k to 238k faces, 43 s for 621k faces and 180 s for 1.7M faces (the bench's timing of this tool, after cleaning and side selection; reading and cleaning a 3.4M-face OBJ adds about 80 s). Peak memory was not logged; the 1.7M-face run fit in 15 GB.

## For agents

- **Command:** `python -m kit.mesh2tifxyz convert MESH.obj OUT --json`; `python -m kit.mesh2tifxyz info MESH.obj --json` first for topology.
- **Parse:** `pieces[0].raster.contested`, `pieces[0].grid.singular_share`, `pieces[0].grid.edges_within_10pct`, `pieces[0].grid.mesh_covered_share`, `pieces[0].param.flipped_after`, `pieces[0].side`, `pieces[0].disk`.
- **Rerun:** safe and deterministic; a non-empty OUT needs `--force` and is overwritten.
- **Success:** exit 0, `contested` 0 or a handful, `flipped_after` 0, `singular_share` 0, `mesh_covered_share` near 0.98 or more at step 20.
- **Not a pass:** a clean grid of a mesh that crosses sheets (the tool keeps the mesh's geometry); a two-sided shell split about a wrong center (check `center` and `side.kept_share_area` near 0.5).
- **Go-ahead:** Nothing.
- **Never:** call a grid a reading, or a tidy grid proof that the mesh follows one sheet.

## Tests

`python -m unittest tests.test_mesh2tifxyz -v` (17 tests, about 12 s): OBJ reading with polygons and UVs, cleaning, a flat sheet converted exactly, a synthetic spiral with a Z fold (0 contested against over 20 for the plane projection, unrolled length within 2 percent), center estimation and its refusal on a flat patch, a ring cut along one seam (width within 3 percent of the circumference), a hole kept empty, a two-sided shell split to one side, the flip-step root, the CLI writing a tifxyz folder, the exit code when `--all-pieces` skips a piece, the one-line refusal of broken meshes, center lines and options, and that no file is overwritten unasked. Not covered: libigl's handle cut, meshes over a million faces.

## History

- 2026-12-25: first public release, prepared from commit `c98cf21`. The tool was written and measured on 2026-11-06.

## Related

- [tifxyz](tifxyz.md): check, preview or export the grid this tool writes.
- [tifxyzrescale](tifxyzrescale.md): set a grid's declared scale to its measured step.
- [snap](snap.md): move a grid's vertices onto a predicted sheet; this tool never looks at the CT.
