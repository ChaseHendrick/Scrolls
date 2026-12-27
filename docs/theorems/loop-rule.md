# Loop rule and wrong joins

## Loop rule

Take a connected map of papyrus patches. For each pair of neighbors, count the sheets crossed on the step from one to the other: plus one for each sheet outward, minus one inward.

**Rule.** Sheet numbers that agree with all the counts exist exactly when the counts around every closed loop add to zero. They are then fixed up to one shift shared by all patches.

Example: three patches with counts 1, 2 and -2 around the triangle cannot be numbered, since the loop adds to 1. With -3 in place of -2 they can. [`kit windconsistency`](../tools/windconsistency.md) runs this check on a list of counts.

## Wrong joins

Suppose at least c joins must be cut before the map falls into two pieces.

**Rule.** If at least one but fewer than c joins carry a wrong count, some loop shows it. If fewer than c/2 do, the explanation with the fewest wrong joins is the true one.

Four patches in a ring have c = 2. One wrong join is seen, but nothing says which join it is.

## What is assumed

- The counts are whole numbers.
- The turn around the core is taken out first. A loop around the core of a roll adds to one, not zero, so without that step no numbering exists. The Lean file holds this as a counterexample.
- For the second rule, a wrong join is the only kind of error. A patch that itself runs over two sheets is not covered.

## What it cannot tell you on a real scroll

- Loops that add to zero do not show that the counts are right. Counts that are wrong in a consistent way pass. This happens when a block of patches slips by one sheet along a narrow bridge.
- You do not know how many joins are wrong, so you cannot tell whether you are under c or c/2.
- The rule says that a best explanation is right, not how to find it quickly.

## Proof

Proved in Lean: [`LoopRule.lean`](../../math/ScrollMath/LoopRule.lean) (`existsUnique_of_closedWalksZero`, `closedWalksZero_of_consistent`, `hole_counterexample`) and [`WrongJoins.lean`](../../math/ScrollMath/WrongJoins.lean) (`detect`, `decode_unique`, `ambiguous_ring`).

Two short steps are argued by hand, not computer-checked: that a region without holes, whose sheets do not end inside it, has only zero loops; and that c joins count as 2c in the Lean file, which counts each join once in each direction.

No human expert has reviewed this.

## Closest known results

- The loop rule is the discrete Poincaré lemma. In phase unwrapping, loops that do not add to zero are called residues: Goldstein, Zebker and Werner, [Satellite radar interferometry: Two-dimensional phase unwrapping](https://doi.org/10.1029/RS023i004p00713), Radio Science 23(4), 1988.
- The rule on wrong joins says that the smallest cut is the distance of a code made from a graph. Such codes were studied by Hakimi and Bredeson, [Graph theoretic error-correcting codes](https://doi.org/10.1109/TIT.1968.1054190), IEEE Trans. Information Theory 14(4), 1968. We have seen the title and reference of that paper, not its text.
