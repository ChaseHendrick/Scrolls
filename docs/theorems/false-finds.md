# False finds: three standard rules

When you test many places at once, some look like finds by chance. Each place gets a p-value: how often something at least this strong would turn up if nothing were there. Three standard rules decide which places to report.

| Rule | What it promises | What it needs |
| --- | --- | --- |
| Benjamini and Hochberg (BH) | On average, at most a share q of the reported places are false. | The p-value of each empty place is independent of the other p-values. |
| Benjamini and Yekutieli (BY) | The same promise. | Nothing about dependence. The price: BH is run at q divided by 1 + 1/2 + ... + 1/m, for m places. |
| Holm | The chance of even one false report is at most α. | Nothing about dependence. |

**How to run them.** Sort the m p-values from small to large. BH finds the largest k for which the k-th value is at most q k / m and reports the first k. Holm goes from the smallest up, compares the values with α/m, α/(m - 1), α/(m - 2) and so on, and stops at the first that is larger.

Example: for the p-values 0.001, 0.012, 0.02, 0.04 and 0.6 and a limit of 0.05, BH reports 4 places, BY 1 and Holm 2.

## What is assumed

- The p-values are valid: for an empty place, a p-value of t or less turns up with a chance of at most t.
- The number of places m was fixed beforehand, and every place that was tested is counted, also those that looked dull.

## What it cannot tell you on a real scroll

- Neighboring places in a scan share papyrus, noise and often voxels. They are not independent, so the promise of BH in this form does not hold for them. BY and Holm still hold.
- The rules cannot repair wrong p-values. If "nothing there" was described badly, all three promises fail.
- The promise of BH and BY is an average over many runs, not a statement about one list.
- A place that passes is not a letter and not a reading.

## Proof

Proved in Lean, over general probability spaces: [`BH.lean`](../../math/ScrollMath/BH.lean) (`bh_fdr`), [`BY.lean`](../../math/ScrollMath/BY.lean) (`bh_fdr_arbitrary`, `by_fdr`) and [`Holm.lean`](../../math/ScrollMath/Holm.lean) (`holm_fwer`). We do not claim to be the first to do this in Lean. Other Lean work on false finds exists, for example Sargsyan, [arXiv:2511.06701](https://arxiv.org/abs/2511.06701).

No human expert has reviewed this.

## Closest known results

- Benjamini and Hochberg, [Controlling the False Discovery Rate](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x), J. R. Statist. Soc. B 57(1), 1995. The proof in Lean follows the idea of leaving one p-value out, as in Ferreira and Zwinderman, [On the Benjamini-Hochberg method](https://doi.org/10.1214/009053606000000425), Ann. Statist. 34(4), 2006.
- Benjamini and Yekutieli, [The control of the false discovery rate in multiple testing under dependency](https://doi.org/10.1214/aos/1013699998), Ann. Statist. 29(4), 2001. They also show that BH holds under some kinds of positive dependence. See also Blanchard and Roquain, [Two simple sufficient conditions for FDR control](https://doi.org/10.1214/08-EJS180), Electron. J. Statist. 2, 2008.
- Holm, [A Simple Sequentially Rejective Multiple Test Procedure](https://www.jstor.org/stable/4615733), Scand. J. Statist. 6(2), 1979.
