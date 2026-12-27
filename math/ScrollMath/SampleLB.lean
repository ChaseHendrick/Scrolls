import Mathlib

/-!
# Enough samples, part 2: a count below which no test can work

Le Cam's two-point method on a finite set of outcomes.

* `lecam`: for any test that reports a difference on a set `A`, the two error chances add up to at
  least `(1/2) (∑ √(p q))²`.
* `affinity_mul`: the sum `∑ √(p q)` multiplies over two independent parts.
* `bern_affinity`: its value for one coin with chance `1/2 + d` against a fair coin.

On paper, not in this file: repeating `affinity_mul` over `k` samples per side gives the bound
`(1/2) ρ^(4k)` with `ρ² = (1 + √(1 - 4 Δ²)) / 2`, and two coins with chances `1/2 - Δ` and
`1/2 + Δ` have an AUC of exactly `1/2 + Δ`.

Known mathematics: Le Cam's method (Tsybakov, Introduction to Nonparametric Estimation, 2009,
chapter 2).
-/

namespace ScrollMath.SampleLB

open Finset

/-- **Le Cam.** For probability vectors `p`, `q` on `Fin n` and any rejection set `A`,
P_p(A) + P_q(Aᶜ) ≥ (1/2)(Σ √(p q))². -/
theorem lecam {n : ℕ} (p q : Fin n → ℝ) (hp : ∀ i, 0 ≤ p i) (hq : ∀ i, 0 ≤ q i)
    (hp1 : ∑ i, p i = 1) (hq1 : ∑ i, q i = 1) (A : Finset (Fin n)) :
    (1 / 2) * (∑ i, Real.sqrt (p i * q i)) ^ 2
      ≤ (∑ i ∈ A, p i) + (∑ i ∈ Aᶜ, q i) := by
  -- Σ min ≤ P_p(A) + P_q(Aᶜ)
  have hmin : ∑ i, min (p i) (q i) ≤ (∑ i ∈ A, p i) + (∑ i ∈ Aᶜ, q i) := by
    rw [← sum_add_sum_compl A (fun i => min (p i) (q i))]
    exact add_le_add (sum_le_sum fun i _ => min_le_left _ _)
      (sum_le_sum fun i _ => min_le_right _ _)
  -- (Σ √(pq))² ≤ (Σ min)(Σ max) ≤ 2 Σ min
  have hsq : ∀ i, Real.sqrt (p i * q i)
      = Real.sqrt (min (p i) (q i)) * Real.sqrt (max (p i) (q i)) := by
    intro i
    rw [← Real.sqrt_mul (le_min (hp i) (hq i)), min_mul_max]
  have hcs := sum_mul_sq_le_sq_mul_sq univ
    (fun i => Real.sqrt (min (p i) (q i))) (fun i => Real.sqrt (max (p i) (q i)))
  simp only [← hsq, Real.sq_sqrt (le_min (hp _) (hq _)),
    Real.sq_sqrt (le_trans (hp _) (le_max_left _ _))] at hcs
  have hmax : ∑ i, max (p i) (q i) ≤ 2 := by
    calc ∑ i, max (p i) (q i) ≤ ∑ i, (p i + q i) :=
          sum_le_sum fun i _ => max_le (by linarith [hq i]) (by linarith [hp i])
      _ = 2 := by rw [sum_add_distrib, hp1, hq1]; norm_num
  have hmin0 : 0 ≤ ∑ i, min (p i) (q i) := sum_nonneg fun i _ => le_min (hp i) (hq i)
  nlinarith [hcs, hmax, hmin0, hmin]

/-- **Affinity tensorises.** For product laws on `Fin n × Fin m`. -/
theorem affinity_mul {n m : ℕ} (p q : Fin n → ℝ) (p' q' : Fin m → ℝ)
    (hp : ∀ i, 0 ≤ p i) (hq : ∀ i, 0 ≤ q i) (hp' : ∀ j, 0 ≤ p' j) (hq' : ∀ j, 0 ≤ q' j) :
    ∑ x : Fin n × Fin m, Real.sqrt ((p x.1 * p' x.2) * (q x.1 * q' x.2))
      = (∑ i, Real.sqrt (p i * q i)) * (∑ j, Real.sqrt (p' j * q' j)) := by
  rw [Fintype.sum_prod_type, sum_mul_sum]
  refine sum_congr rfl fun i _ => sum_congr rfl fun j _ => ?_
  rw [show p i * p' j * (q i * q' j) = (p i * q i) * (p' j * q' j) by ring,
    Real.sqrt_mul (mul_nonneg (hp i) (hq i))]

/-- **Bernoulli affinity.** Bernoulli(1/2 + d) against Bernoulli(1/2), |d| ≤ 1/2:
the squared affinity is (1 + √(1 − 4d²))/2. -/
theorem bern_affinity (d : ℝ) (h1 : d ≤ 1 / 2) (h2 : -(1 / 2) ≤ d) :
    (Real.sqrt ((1 / 2 + d) * (1 / 2)) + Real.sqrt ((1 / 2 - d) * (1 / 2))) ^ 2
      = (1 + Real.sqrt (1 - 4 * d ^ 2)) / 2 := by
  have ha : 0 ≤ (1 / 2 + d) * (1 / 2) := by nlinarith
  have hb : 0 ≤ (1 / 2 - d) * (1 / 2) := by nlinarith
  rw [add_sq, Real.sq_sqrt ha, Real.sq_sqrt hb, mul_assoc, ← Real.sqrt_mul ha]
  have : (1 / 2 + d) * (1 / 2) * ((1 / 2 - d) * (1 / 2)) = (1 - 4 * d ^ 2) / 16 := by ring
  rw [this, Real.sqrt_div' _ (by norm_num : (0:ℝ) ≤ 16),
    show Real.sqrt 16 = 4 by rw [show (16:ℝ) = 4 ^ 2 by norm_num, Real.sqrt_sq (by norm_num)]]
  ring

end ScrollMath.SampleLB
