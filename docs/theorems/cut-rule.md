# Cut rule

Patches of papyrus have unknown sheet numbers. Many counts say how far apart two patches are, and some counts are wrong. A common method picks the whole numbers that disagree least with the counts: it adds up the sizes of all disagreements and makes the sum as small as possible.

**Rule.** This method gives the true numbers, and nothing else, exactly when the following holds for every way to split the patches into two groups: of the counts that cross the split, fewer than half are wrong in the same direction. "Nothing else" is up to one shift shared by all patches.

The size of an error does not matter. A count that is off by 50 does no more harm than one that is off by 1.

## Example

[`cut_rule.py`](../../math/examples/cut_rule.py) has four patches, numbered 0 1 2 3, with a count between every two of them. It tries all whole numbers in a range.

```
$ python math/examples/cut_rule.py
one join wrong by 50:            [(0, 1, 2, 3)]
two of patch 3's joins wrong +4: [(0, 1, 2, 7)]
```

In the second case two of the three counts at patch 3 are wrong in the same direction. That is more than half of that cut, and the answer is wrong.

## What is assumed

- The counts and the errors are whole numbers, and every count has the same weight.
- The disagreement is the absolute difference. Other costs, such as squares, follow other rules.
- The turn around the core is already taken out (see [Loop rule](loop-rule.md)).

## What it cannot tell you on a real scroll

- **It cannot confirm an answer.** The condition is about which counts are wrong, and on a real scroll nobody knows that.
- It is all or nothing. One patch with a single, wrong join already breaks the condition, although every other patch may be numbered correctly.
- Many patches hang on few joins. By a simple estimate, on a square grid of 1,000 patches with 5 percent wrong counts, about 7 patches have half or more of their own four counts wrong in the same direction: 1,000 x 2 x 6 x 0.025² ≈ 7.5, taking errors as independent and equally likely in both directions.

## Proof

Proved in Lean, in both directions: [`CutRule.lean`](../../math/ScrollMath/CutRule.lean) (`cut_rule`; its two halves are `l1_exact` and `cut_necessary`).

No human expert has reviewed this.

## Closest known results

- The rule follows from the test for a best point of an L-natural-convex function: no step of one, up or down, on any subset lowers the cost. See Murota, Discrete Convex Analysis, SIAM 2003; the test is restated in [arXiv:2307.11491](https://arxiv.org/abs/2307.11491). We have not found this exact wording for counts between patches, and we do not claim that it is new.
- Chen, Suh and Goldsmith, [Information Recovery from Pairwise Measurements](https://arxiv.org/abs/1504.01369), 2015, relate cuts of the measurement graph to when differences can be recovered from random noise.
