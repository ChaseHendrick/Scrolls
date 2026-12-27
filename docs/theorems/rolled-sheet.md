# Drift and the rolled sheet

Two rules for an ideal roll. They are useful as exact test cases for unrolling code. They are not a model of a crushed scroll.

## Drift over turns

Someone unrolls a roll turn by turn and knows each gap between turns only up to an error of at most e.

**Rule.** After n turns the radius is off by at most n e, and the flattened position by at most π e n (n - 1). Both limits are reached when every gap is too large by exactly e.

Example: with e = 1 voxel, after 20 turns the radius can be off by 20 voxels and the flattened position by 1,193.8 voxels. A steady error of one voxel per turn is small in the radius and large on the flat page.

## Length and bending of an ideal roll

**Constant thickness.** The center line of a tightly rolled sheet of constant thickness is the involute of a circle; this is standard. Lean shows the other direction, that the turns of an involute lie a constant gap apart. The length of the involute is exactly the area of the ring divided by the thickness. A roll of thickness 2π from radius 10 to radius 100 is π (100² - 10²) / 2π = 4,950 long.

**Even spiral.** In a spiral that steps outward by the same amount each turn, bending times radius is never above √(32/27) ≈ 1.089. It reaches that value once, near the core, and tends to 1 outward. The length is the ring area divided by the step, plus a small term that grows with the logarithm of the outer radius over the inner one.

## What is assumed

- Drift: each turn is a circle, the center is known, and the first radius is exact.
- Rolled sheet: one ideal, round roll without folds, gaps or crushing.
- The curvature formula and the arc length formula of the even spiral are the standard ones and are taken as given in Lean. For the involute the curvature is computed there.

## What it cannot tell you on a real scroll

- Scrolls are crushed, and their turns are not circles. The numbers do not apply to them directly.
- The drift rule is about methods that place each turn from the gaps before it. It says nothing about flattening a mesh piece by piece, as ABF or SLIM do.
- It gives the worst case. Errors that change sign from turn to turn partly cancel.

## Proof

Proved in Lean: [`Drift.lean`](../../math/ScrollMath/Drift.lean) (`radius_err`, `arcLen_err` and the two `_tight` theorems), [`Involute.lean`](../../math/ScrollMath/Involute.lean) (`turn_gap_length`, `length_eq_area`, `curvature`) and [`RolledSheet.lean`](../../math/ScrollMath/RolledSheet.lean) (`kr_le_max`, `kr_eq_max_iff`, `rollLength_ge`, `rollLength_le`).

No human expert has reviewed this.

## Closest known results

The drift rule is an elementary sum; we have no source for it and claim nothing. The rest uses standard curve formulas: see MathWorld on the [Archimedean spiral](https://mathworld.wolfram.com/ArchimedeanSpiral.html) and the [circle involute](https://mathworld.wolfram.com/CircleInvolute.html). For a spiral model fitted to real scrolls, see Henderson, [arXiv:2512.04927](https://arxiv.org/abs/2512.04927).
