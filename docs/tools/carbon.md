# carbon: carbonization in ScrollSim plies

Adds what carbonization does to papyrus to any ScrollSim scroll's plies: density drift through the roll, gas voids, blisters between the plies and shrinkage cracks across the fibres.

| Field | Value |
| --- | --- |
| Id | `carbon` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | None (library): `from kit.carbon import carbon_class` |
| Code | `kit/carbon.py` |
| Tests | `tests/test_carbon.py` |
| Needs | Python 3.10 or newer, numpy, scipy (kit.scrollsim2) |
| Runs on | CPU. A 768 px native window of a carbonized scroll through kit.scrollproj: about 100 s on one core (container, 5 Dec 2026) |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main`, ScrollSim physics models (9 Dec 2026) |
| Checked | 2026-12-09 against commit `7732343` |

## What it does

Papyrus heated to a few hundred degrees softens, loses mass as gas and shrinks, more across its fibres than along them. Trapped gas leaves voids and can lift the plies apart; the brittle char cracks across the fibres; and the degree of charring varies with depth in the roll. `carbon_class(base)` wraps a scroll class's `ply_fiber` hook with four multiplicative factors for these, so labels and geometry stay and only the plies' density changes. Physics model 3 of the ScrollSim physics lane (Chase "all 5", 5 Dec 2026). Optional; its output is simulated, never a scan.

## When to use it

- With kit.scrollsim2 or kit.scrollfast scrolls (any class with the `ply_fiber` hook), for plies with voids, blisters and cracks of physical size and orientation; render slices through [scrollproj](scrollproj.md) for projection-domain CT.

Do not use it:
- For gap debris, loose strands or dust: kit.scrollsim2's own sheet-physics options (`debris`, `strands`, `dust`).

## Quick start

```bash
python3 -c "from kit import carbon as cb, scrollsim2 as s2, scrollproj as sp; S = cb.carbon_class(s2.Scroll2)(s2.params(preset='smoke')); print(round(float(sp.scroll_slice(S, 32, 60, 60, 256).mean()), 3))"
```

It worked when it prints a finite mean a few percent under the uncarbonized scroll's (0.343 against 0.364 for the plain smoke scroll, 9 Dec 2026).

## Checks and controls

Tests that can fail: `amp` 0 equals the base scroll bit for bit; labels kept and total density lowered (voids, blisters and cracks only remove); recto cracks vary along the sheet, not along the height; blisters sit on the inter-ply plane, never on the far face; voids and drift as specified. Realism: it has not yet made ScrollSim CT that our realism critics mistake for real CT; no claim is made.

Cross-scroll validation: claim-dependent; no claim is made.

Claim label: Model output (renders); Interpretation (readings).

## Commands and options

None: a library. Parameters (`carbon={...}`):

| Option | Default | Meaning |
| --- | --- | --- |
| `voxel_um` | 8.86 | scroll voxel, um |
| `drift_grad`, `drift_sd`, `drift_len_um` | 0.15, 0.10, 3000 | density change core to outside, smooth variation sd and its length |
| `void_share`, `void_um`, `void_depth` | 0.03, 40, 0.9 | share of void cells, their size, density removed |
| `blister_share`, `blister_um`, `blister_h` | 0.04, 800, 0.6 | area under blisters, their size, height as a share of the sheet's thickness |
| `crack_um`, `crack_w_um`, `crack_depth`, `crack_len_um` | 500, 6, 0.8, 1500 | crack spacing, width, depth, segment length |
| `amp` | 1 | 0 turns everything off |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `CarbonError()` | | | the module's error |
| `params(over=None)` | dict | CarbonError | DEFAULTS then OVER, checked |
| `value_noise(np, seed, salt, x, y)` | array | | Smooth unit-variance noise: bilinear value noise on the integer lattice of (x, y), cosine-eased. |
| `drift(np, p, seed, s, z, s_end)` | array | | the drift factor |
| `voids(np, p, seed, ply, s, z, c)` | array | | the void factor |
| `blisters(np, p, seed, ply, s, z, c, half, t)` | array | | Voids on the inter-ply plane: lens of footprint blister_um, centre height blister_h t / 2. |
| `cracks(np, p, seed, ply, s, z)` | array | | Cracks across the fibres: the recto's fibres run along s, so its cracks are lines of constant s. |
| `CarbonMixin(p, *a, carbon=None, **kw)` | a scroll | CarbonError | Mix in before a scroll class: `type("C", (CarbonMixin, Scroll2), {})` or `carbon_class(Scroll2)`. CARBON: this module's parameters. |
| `carbon_class(base)` | a class | | A carbonized version of the scroll class BASE. |

## Inputs

A scroll class and its parameters, and this module's parameters.

## Outputs

The scroll's densities with the factors applied in the plies.

| Exit code | Meaning |
| --- | --- |
| `0` | not a command; the evaluation script's codes apply |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A wrong argument to the evaluation script | See the scrollproj page |
| `unknown parameter` | a typo | check the table |
| `must be above 0` | a size of 0 | use a positive size |
| `must be in [0, 1]` | a share or depth out of range | use a share |

## How it works

Every factor is hashed by position (no stored tiles): drift is cosine-eased value noise; voids are jittered spheres in (s, z, c) cells with a log-normal radius; blisters are lens-shaped voids on the plane between the plies in (s, z) cells sized for the area share; cracks are jittered lines across the fibres in segments. They multiply the ply's density inside three half-thicknesses of its centre. Sources: literature log section 3 (Pensa et al. 2023 temperatures; papyrus bubbling and delamination) and the bubbly-deposits log section 3.

## Cost and time

CPU only, 0 USD. Adds a few hashed lookups per ply sample (about 20 percent more render time per window in a 5 Dec 2026 test).

## For agents

- **Command:** `python3 -c "from kit import carbon as cb, scrollsim2 as s2; S = cb.carbon_class(s2.Scroll2)(s2.params(preset='smoke'), carbon={'amp': 1.0})"`, then render with the scroll's own methods.
- **Parse:** the density and labels arrays the scroll returns.
- **Rerun:** safe; deterministic for a seed.
- **Success:** finite renders, labels unchanged.
- **Not a pass:** any realism number without a real-against-real control beside it.
- **Go-ahead:** Nothing.
- **Never:** fit its parameters to a realism critic.

## Tests

`python -m unittest tests.test_carbon` (6 tests, about 12 s).

## History

- 2026-12-05: first version (ported in `7732343`).
- 2026-12-09: released on public `main` (`7732343`); works on any scroll with kit.scrollsim2's `ply_fiber` hook.

## Related

- [scrollproj](scrollproj.md), [scrollsim2](scrollsim2.md); [literature check](../logs/2026-12-05-scrollsim-physics-literature.md), section 3.
