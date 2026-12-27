# Enough samples

A fixed method gives a score to samples of two kinds, for example patches with ink and patches without. The AUC is the share of pairs in which the first kind scores higher; a tie counts one half. It is 1/2 when the method cannot tell them apart. How many samples do you need before a measured AUC means something?

**Rule.** Let D be the gap above 1/2 that you want to see, and let the error sum be the chance of a false alarm plus the chance of a miss.

- **Enough:** 2 ln(2 / error sum) / D² independent samples of each kind. Then call a difference when the measured AUC is above 1/2 + D/2.
- **Too few:** below ln(1 / (2 x error sum)) / (2 ln(1/ρ²)) samples of each kind, with ρ² = (1 + √(1 - 4D²)) / 2, no test can promise this for every pair of kinds with that gap.

Example: for a gap of 0.1 and an error sum of 0.05, fewer than 114 independent samples of each kind cannot be enough for any test, and 738 are enough. A sharper count puts the lower limit at 190. [`samplebound`](../tools/samplebound.md) prints all three.

## What is assumed

- The samples are independent of each other.
- All samples of one kind come from the same source, so that there is one true AUC.
- The method was fixed before it saw these samples.

## What it cannot tell you on a real scroll

- **Neighboring patches of a scan are not independent.** A thousand patches from one piece of papyrus may be worth only a few samples. Count separate regions, not patches. The rule cannot tell you how many your patches are worth.
- It does not cover choosing the best of many methods on the same samples.
- "Enough" is a safe count, not the smallest one. "Too few" is about the hardest case, so an easy comparison may do with fewer.

## Proof

- Enough: proved in Lean, [`AucTail.lean`](../../math/ScrollMath/AucTail.lean) (`auc_upper_tail`, `auc_lower_tail`, `wrong_call`, `missed`, `enough`). The Lean file starts from independent pairs: sample 1 with sample 1, 2 with 2 and so on, and the same after every cyclic shift. That independent samples give independent pairs is argued by hand, not computer-checked.
- Too few: the core is in Lean, [`SampleLB.lean`](../../math/ScrollMath/SampleLB.lean) (`lecam`, `affinity_mul`, `bern_affinity`). The step from one sample to k samples, which repeats `affinity_mul`, is argued by hand, not computer-checked, and so is the AUC of the two coins used as the hard case. The sharper count of 190 is a computation, not a Lean proof.

No human expert has reviewed this.

## Closest known results

- Enough: Hoeffding, [Probability Inequalities for Sums of Bounded Random Variables](https://doi.org/10.1080/01621459.1963.10500830), J. Amer. Statist. Assoc. 58, 1963, which treats averages over pairs of this kind.
- Too few: the two-point method of Le Cam, a textbook tool. See Tsybakov, Introduction to Nonparametric Estimation, Springer 2009, chapter 2. We cite the book from memory and did not reread it.
