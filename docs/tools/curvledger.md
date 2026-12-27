# curvledger: how much of a mesh cannot be laid flat without stretch

Measures, vertex by vertex, how much a triangle mesh of a sheet must stretch in any flattening that does not fold, and compares a given flattening with that floor.

| Field | Value |
| --- | --- |
| Id | `curvledger` |
| Status | Experimental |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `from kit import curvledger` |
| Code | `kit/curvledger.py` |
| Tests | `tests/test_curvledger.py` |
| Needs | Python 3.10 or newer and numpy; `auc` and `controls` also need scipy |
| Runs on | Any CPU, about 2 s for a grid of 1,000 x 1,000 vertices (measured 2026-12-26, 4-core cloud container) |
| Network | None |
| Writes | Nothing (returns values) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-27 |
| Checked | 2026-12-26 against commit `6972f9b` |

## What it does

Papyrus barely stretches. So a correct mesh of one sheet can be laid flat nearly without stretch, however the scroll was crushed. Where the triangles around a vertex do not add up to a full turn, that is impossible: some triangle must stretch. The missing or extra angle is called the angle defect.

The tool computes the defect of every inner vertex of a tifxyz grid and from it a floor: the least stretch that some triangle around the vertex has in every flattening that does not fold. Stretch is the ratio of the longest to the shortest direction, 1 for none. It also measures the flattening that you use and checks that it lies above the floor, as it must.

A high floor points to a place where the mesh, not the flattening, is at fault, or where the sheet itself was deformed. It does not say which of the two. A low floor does not promise a good flattening: the floor looks at one vertex at a time.

It reads the shape of a mesh only: no labels, ink or CT.

## When to use it

- When a flattened render looks stretched and you want to know whether another flattening could help.
- To rank places of a traced mesh for a second look.

Do not use it:

- to approve a mesh: a mesh that jumps smoothly to the next winding can have a low floor;
- to measure the stretch of a render; use [flatcheck](flatcheck.md).

## Quick start

```python
from kit import curvledger

P, valid, _ = curvledger.switch_step()   # a made-up sheet with a step; use your own (H, W, 3) grid here
report, arrays = curvledger.ledger(P, valid)
print(report["floor"], report["floor_check"])
```

It printed:

```
{'p50': 1.0, 'p95': 1.000734376749669, 'max': 1.019082019069443, 'quads_over_gate': 0, 'area_over_gate_cm2': None} {'vertices': 4484, 'left_out': 0, 'folded_triangles': 0, 'violations': 0, 'ok': True}
```

The step raises the floor to 1.019 at its corners. So the floor asks for no more than about 2 percent anywhere, although the mesh is wrong. The real need may be higher: the floor is a lower limit, one vertex at a time.

## Checks and controls

`controls()` builds six cases with known answers: a cylinder with a little noise (floor near 1), a sphere cap (the defects add up to curvature times area, within 5 percent), a patch whose defects and edge turning add up to a full turn, a planted step that must stand out, and two flattenings that must not fall below the floor. All six passed on 2026-12-26. The unit tests also give folded and empty meshes, where the check must not say ok.

Claim label: None (tested on made-up shapes; no result on a scroll is claimed).

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `ledger(P, valid, step_i=1.0, step_j=1.0, uv=None, voxel_um=None)` | (report, arrays) | | the whole report; `uv` is your flattening, else the grid itself |
| `angle_defects(P, valid)` | (defect, vertex area, quads that count) | | nan at the border and next to a missing quad |
| `kappa_floor(delta, n_tri=6)` | array | | the floor for each defect |
| `triangles(P, valid)` | (angles, areas, quads that count) | | two triangles for each quad |
| `triangle_kappa(P, q, uv)` | array | | stretch of each triangle in the flattening `uv` |
| `uv_sign(uv)` | array | | 1 or -1 for the side a triangle shows, 0 if it has collapsed |
| `ring_max(tri_val, shape)` | array | | per vertex, the largest value of its triangles |
| `ring_quads(vertex_val, q)` | array | | per quad, the largest value of its corners |
| `quad_score(delta)` | array | | per quad, the largest defect of its corners, without sign |
| `grid_uv(shape, step_i=1.0, step_j=1.0)` | array | | the flattening that a tifxyz grid carries |
| `gauss_bonnet_patch(P, valid)` | float | `ValueError` | defects plus edge turning of a full grid; 2 pi if all is well |
| `auc(pos, neg)` | float or None | | share of pairs in which a positive scores higher; a tie counts one half |
| `cylinder(H=40, W=120, step=20.0, R=1500.0, noise=0.0, seed=0)` | (P, valid) | | made-up cylinder |
| `sphere_cap(H=41, W=41, step=20.0, R=600.0)` | (P, valid) | | made-up sphere cap |
| `switch_step(H=40, W=120, step=20.0, R=1500.0, pitch=14.0, j0=60, i0=10, i1=30)` | (P, valid, step quads) | | made-up cylinder with a step |
| `controls(seed=0)` | list of dicts | | the six checks |

## Inputs

- `P`: float array (H, W, 3), the positions of a tifxyz grid, in voxels.
- `valid`: bool array (H, W). A quad counts only if its four corners are valid and finite and its triangles have an area.
- `uv`: optional float array (H, W, 2), a flattening of the same grid.
- `step_i`, `step_j`: grid spacing used when no `uv` is given. `voxel_um`: voxel size, needed for areas in cm².

## Outputs

`ledger` returns a report and a dict of arrays (`delta`, `vertex_area`, `floor`, `kappa_ring`, `quad_score`, `floor_quad`, `q`). It writes nothing.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema` | str | `curvledger/2` |
| `grid`, `quads`, `vertices` | list, int, int | grid size, quads that count, inner vertices measured |
| `defect` | dict | angle defects in radians: `sum`, `abs_sum`, and `p50`, `p95`, `max` of the sizes |
| `floor` | dict | `p50`, `p95`, `max` of the floor; `quads_over_gate` and `area_over_gate_cm2` where it is above `kappa_gate` |
| `carried` | dict | `kappa_ring_p50`, `kappa_ring_p95`: per vertex, the largest stretch around it in your flattening |
| `floor_check` | dict | `vertices` compared, `left_out` (next to a fold), `folded_triangles`, `violations`, `ok` |
| `kappa_gate` | float | 1.5625: 25 percent longer one way and 20 percent shorter the other |
| `total_cm2` | float or None | area of the mesh |
| `note` | str | what the floor covers |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `floor_check` has `ok` false and `violations` 0 | nothing could be compared: no full quads, or folds everywhere | Look at `vertices`, `left_out` and `folded_triangles` |
| `floor_check` has `violations` above 0 | `uv` does not belong to this grid, or a numerical fault | Check that `uv` and `P` have the same rows and columns |
| `gauss_bonnet_patch needs a fully valid grid` | the grid has holes | Use a patch without holes |
| `ModuleNotFoundError: No module named 'scipy'` | `auc` or `controls` without scipy | Install scipy, or use the other functions |

## How it works

Each quad is cut into two triangles, so an inner vertex has n = 6 triangles. In a flattening that does not fold, their angles at the vertex add up to 2 pi. In the mesh they add up to 2 pi minus the defect. So one of them changes by at least the size of the defect divided by n. A linear map whose longest and shortest direction have the ratio k changes an angle by at most 2 arcsin((k - 1) / (k + 1)). Solving for k gives the floor (1 + s) / (1 - s), with s = sin(size of the defect / (2 n)).

The angles add up to 2 pi only when the flattening goes round the vertex once. One that winds round it twice has no flipped triangle, so `floor_check` does not see it, and the floor does not apply there. This can matter only at a vertex whose defect is below -pi.

This is a short argument from standard facts, argued by hand, not computer-checked. No human expert has reviewed it. The defect as a measure of curvature is standard; see for example Crane, [Discrete Differential Geometry](https://www.cs.cmu.edu/~kmcrane/Projects/DDG/).

## Cost and time

2.0 s for a grid of 1,000 x 1,000 vertices (measured 2026-12-26, 4-core cloud container).

## For agents

- **Command:** `python -c "from kit import curvledger; print(all(c['ok'] for c in curvledger.controls()))"` runs the controls.
- **Parse:** `report["floor"]["p95"]`, `report["floor"]["quads_over_gate"]` and `report["floor_check"]`.
- **Rerun:** safe; it writes nothing.
- **Success:** `floor_check.ok` is true: the flattening was compared and lies above the floor. That says nothing about the mesh.
- **Not a pass:** a low floor.
- **Go-ahead:** Nothing.
- **Never:** call a mesh correct because its floor is low.

## Tests

`python3 -m unittest tests.test_curvledger` covers known shapes, folded and empty meshes, missing quads and the six controls. It reads no real mesh.

## History

- 2026-12-27: first public release, prepared from commit `6972f9b`.

## Related

- [flatcheck](flatcheck.md): the stretch of a flattening, triangle by triangle.
- [meshqa](meshqa.md): other checks of a traced surface.
