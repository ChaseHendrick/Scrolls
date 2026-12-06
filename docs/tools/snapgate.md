# snapgate: flag a snapped label vertex exact from its own placement evidence

`kit.snapgate` labels each placed vertex of a snapped surface label "exact" or "not exact" from five checks on the placement scan alone (face agreement, a lone band, registration, smoothness, band width); it reads no truth scan.

| Field | Value |
| --- | --- |
| Id | `snapgate` |
| Status | Experimental |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | None (library): `from kit import snapgate` |
| Code | `kit/snapgate.py` |
| Tests | `tests/test_finesnap_late.py` |
| Needs | Python 3.10 or newer, numpy; kit's `snaptruth`. Data: the placement scan's profile along the normal at the vertex, its registration, the placed offsets of its neighbors |
| Runs on | Any CPU; the flag itself is fast, the profile reads dominate (a 3,556-vertex PHerc0139 segment band took 126 s with 4 workers on a 2-vCPU cloud CPU, 28 Oct 2026) |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main` from the pull request that adds this page (December 2026); written 28 October 2026 |
| Checked | 2026-12-05 against commit `be3d7f1` |

## What it does

A snapped surface label moves each vertex of a traced mesh onto the recto face of its sheet in a CT scan. Some placements rest on weak evidence: a band split in two, two pressed sheets, a registration near its floor, a vertex that jumps away from its neighbors. The same profiles often make an independent truth scan abstain too.

`kit.snapgate` reads only what the placement read and flags a vertex exact when all five checks hold: **agree** (the half-level face and the steepest-edge face of its band within `face_agree` = 0.5 voxel), **alone** (every face of every other band at least `second_min` = 3 voxels away), **registered** (registration peak at least `peak_min` = 0.9 and not at its search edge, or a borrowed shift from at least `borrow_min` = 4 anchors), **smooth** (the placed offset within `resid_max` = 1 voxel of its 4 neighbors' mean, with at least 2 neighbors), **single** (band width at most `width_ratio_max` = 1.6 times the segment's median). The thresholds were fixed before any truth was read (voxel-exact push, 28 Oct 2026).

It never moves a vertex. "Exact" means "passed these checks", not "measured within one voxel": only a preregistered test against an independent scan can say whether flagged vertices are nearer the face. A snapped label is geometry, which is model output, not a reading.

## When to use it

- To mark which vertices of a finesnap or late placement (`kit.finesnap.late_place`) rest on clean evidence.
- To split a test's strata by the flag and check whether the flag selects (gate validity).

Do not use it:
- as accuracy: use a test against an independent scan (kit snaptruth);
- on fills or unplaced vertices: they have no measured face and are never flagged;
- as a release claim on all vertices: on development its coverage was 29 % of code 0 vertices.

## Quick start

```bash
python3 - <<'PY'
import numpy as np
from kit import snapgate as G
t = np.arange(-24, 24.25, 0.25)
prof = np.where((t >= -2) & (t <= 4), 200.0, 20.0)            # one clear band
f = G.profile_features(t, prof, 1.0, -2.0)
f.update(shift_kind="local", peak=0.95, edge=False, anchors=0, resid=0.2, width_median=f["width"])
print(G.flag(f))
PY
```

A clean band prints `(True, [])`; a second band 2 voxels away flips `alone`, and `resid=1.5` flips `smooth`.

## Checks and controls

Development only (PHerc0139, spent sites, 28 Oct 2026; Model output): on 154 code 0 sites of the released snapped labels, the flagged share within one voxel of the recto face of an independent 1.129 um scan was 0.932 against 0.773 for not-flagged sites (difference -0.159, bootstrap 5 to 95 %: -0.238 to -0.065); a random flag with the same coverage gave -0.037 (-0.137 to +0.067). So on development the flag selects, but it covered 0.286 of those vertices, under the 0.60 bar set for a claim on all vertices. A frozen retest on fresh sites has not run yet.

Claim label: Model output

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `profile_features(t, prof, recto_sign, x, opts=None)` | dict: face_half, face_grad, agree, second, width, ok | nothing; nan fields when a face is missing | the band nearest the placed offset x, in the profile's own frame |
| `neighbor_residual(D, r, c, min_n=GATE['resid_min_neighbors'])` | float, nan with too few neighbors | nothing | \|D[r, c] minus the mean of its finite 4-neighbors\| |
| `flag(feat, opts=None)` | (exact, failed checks) | nothing; a missing value fails its check | feat also holds peak, edge, shift_kind, anchors, resid, width_median |

## Inputs

A profile `prof` sampled at offsets `t` (voxels of the placement scan's level) along the vertex normal, the recto sign (+1 or -1), the placed offset `x` in the same frame; for `flag`, the registration's peak, edge flag and kind ("local", "borrowed" or "matrix"), anchor count, the neighbor residual and the segment's median band width.

## Outputs

`flag` returns `(exact, failed)`, `failed` a list of check names from `CHECKS`. No files, no exit codes (library).

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| Most vertices fail `smooth` | the offsets carry the published mesh's own roughness (released vertices sit within 1 voxel of their neighbors' mean only 21 to 32 % of the time) | read it as coverage; do not loosen the threshold after seeing truth |
| Every matrix-only vertex fails `registered` | by design: no registration evidence | none |

## How it works

`profile_features` finds the bands of the profile (`kit.snaptruth.bands`, sigma 1.0), takes the band nearest x, its half-level recto face (`sheet_faces`) and steepest-edge recto face (`gradient_faces`, grad_sigma 1.0), and the nearest face of any other band. `flag` applies the five thresholds in `GATE` (version 1).

## Cost and time

Not measured on its own; the profile reads dominate (see Runs on).

## For agents

- **Command:** `from kit import snapgate as G; G.flag({**G.profile_features(t, prof, rs, x), **extra})`
- **Parse:** `exact` (bool) and the failed check names
- **Rerun:** pure function, safe
- **Success:** returns without error
- **Not a pass:** a flagged vertex is not shown to be within a voxel until a frozen truth test says so
- **Go-ahead:** Nothing
- **Never:** tune `GATE` on truth-scan outcomes; call a flagged vertex "measured exact" without the retest's verdict

## Tests

`python3 -m unittest tests.test_finesnap_late`: each of the five checks flips the flag on a synthetic case. Not covered: real-scan calibration.

## History

- 2026-12-05: on public `main` with the labelsnap update (the code as written 28 Oct 2026, with private paths removed from its notes) (`be3d7f1`).
- 2026-10-28: first version, in Scrolls-private, with finesnap's late placement; public from `be3d7f1`.

## Related

- [finesnap](finesnap.md): the fine snap and `late_place`, whose placements this flags.
