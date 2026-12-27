import Mathlib

/-!
# Benjamini and Hochberg: the share of false finds, independent nulls

There are `m` p-values and a level `q`. Let `count k` be the number of p-values at most `q k / m`,
and let `R` be the largest `k ≤ m` with `k ≤ count k`. The rule reports every p-value that is at
most `q R / m`. This is the usual step-up rule on the sorted p-values.

* `bh_fdr`: if every true null has a valid p-value (`P(p ≤ t) ≤ t`) and is independent of the other
  p-values, the expected share of false finds is at most `q |H0| / m`, so at most `q`.

Scan neighbours are usually not independent. `BY` covers any dependence at a higher price.

Known mathematics: Benjamini and Hochberg (J. R. Statist. Soc. B 57, 1995). The proof leaves one
p-value out, as in Ferreira and Zwinderman (Ann. Statist. 34, 2006).
-/

open MeasureTheory ProbabilityTheory Finset

namespace ScrollMath.BH

variable {m : ℕ}

/-- `#{j | p j ≤ q k / m}`. -/
noncomputable def count (p : Fin m → ℝ) (q : ℝ) (k : ℕ) : ℕ :=
  (univ.filter (fun j => p j ≤ q * k / m)).card

/-- The BH number of rejections. -/
noncomputable def numRej (p : Fin m → ℝ) (q : ℝ) : ℕ :=
  (range (m + 1)).sup' nonempty_range_add_one (fun k => if k ≤ count p q k then k else 0)

/-- BH rejects `i`. -/
def rejects (p : Fin m → ℝ) (q : ℝ) (i : Fin m) : Prop := p i ≤ q * numRej p q / m

lemma numRej_le (p : Fin m → ℝ) (q : ℝ) : numRej p q ≤ m := by
  unfold numRej
  apply Finset.sup'_le
  intro k hk
  have := Finset.mem_range.mp hk
  split_ifs <;> omega

lemma numRej_le_count (p : Fin m → ℝ) (q : ℝ) : numRej p q ≤ count p q (numRej p q) := by
  obtain ⟨k, _, hk⟩ := Finset.exists_mem_eq_sup' (nonempty_range_add_one (n := m))
    (fun k => if k ≤ count p q k then k else 0)
  unfold numRej
  rw [hk]
  split_ifs with h
  · exact h
  · exact Nat.zero_le _

lemma le_numRej (p : Fin m → ℝ) (q : ℝ) (k : ℕ) (hk : k ≤ m) (hc : k ≤ count p q k) :
    k ≤ numRej p q := by
  unfold numRej
  exact Finset.le_sup'_of_le _ (Finset.mem_range.mpr (Nat.lt_succ_of_le hk)) (by simp [hc])

/-- Lowering one p-value to 0 only raises the counts. -/
lemma count_le_update (p : Fin m → ℝ) (q : ℝ) (hq : 0 ≤ q) (i : Fin m) (k : ℕ) :
    count p q k ≤ count (Function.update p i 0) q k := by
  unfold count
  apply Finset.card_le_card
  intro j hj
  simp only [mem_filter, mem_univ, true_and] at hj ⊢
  by_cases h : j = i
  · subst h; simp only [Function.update_self]; positivity
  · rw [Function.update_of_ne h]; exact hj

/-- When `p i` is under the threshold at `k`, lowering it to 0 leaves the count at `k` alone. -/
lemma count_update_eq (p : Fin m → ℝ) (q : ℝ) (hq : 0 ≤ q) (i : Fin m) (k : ℕ)
    (hi : p i ≤ q * k / m) : count (Function.update p i 0) q k = count p q k := by
  unfold count
  congr 1
  ext j
  simp only [mem_filter, mem_univ, true_and]
  by_cases h : j = i
  · subst h; simp only [Function.update_self]
    exact ⟨fun _ => hi, fun _ => by positivity⟩
  · rw [Function.update_of_ne h]

/-- Leave-one-out: whether BH rejects `i`, and the rejection count when it does, can be read off
the BH count of the p-values with `p i` set to 0. -/
lemma loo (p : Fin m → ℝ) (q : ℝ) (hq : 0 ≤ q) (i : Fin m) :
    (rejects p q i ↔ p i ≤ q * numRej (Function.update p i 0) q / m) ∧
    (rejects p q i → numRej p q = numRej (Function.update p i 0) q) := by
  set p' := Function.update p i 0
  have hRR' : numRej p q ≤ numRej p' q :=
    le_numRej p' q _ (numRej_le p q) ((numRej_le_count p q).trans (count_le_update p q hq i _))
  have hback : p i ≤ q * numRej p' q / m → numRej p' q ≤ numRej p q := by
    intro h
    apply le_numRej p q _ (numRej_le p' q)
    rw [← count_update_eq p q hq i _ h]
    exact numRej_le_count p' q
  have hmono : q * numRej p q / m ≤ q * numRej p' q / m := by
    apply div_le_div_of_nonneg_right _ (Nat.cast_nonneg _)
    exact mul_le_mul_of_nonneg_left (by exact_mod_cast hRR') hq
  refine ⟨⟨fun h => h.trans hmono, fun h => ?_⟩, fun h => le_antisymm hRR' (hback (h.trans hmono))⟩
  have := le_antisymm hRR' (hback h)
  unfold rejects; rw [this]; exact h

lemma measurable_count (q : ℝ) (k : ℕ) : Measurable (fun p : Fin m → ℝ => count p q k) := by
  have : (fun p : Fin m → ℝ => count p q k) = fun p => ∑ j, (if p j ≤ q * k / m then 1 else 0) := by
    ext p; unfold count; rw [Finset.card_filter]
  rw [this]
  exact Finset.measurable_sum _ (fun j _ => Measurable.ite
    (measurableSet_le (measurable_pi_apply j) measurable_const) measurable_const measurable_const)

lemma measurable_numRej (q : ℝ) : Measurable (fun p : Fin m → ℝ => numRej p q) := by
  have h := Finset.measurable_range_sup' (n := m)
    (f := fun k (p : Fin m → ℝ) => if k ≤ count p q k then k else 0) (fun k _ =>
      Measurable.ite (measurableSet_le measurable_const (measurable_count q k))
        measurable_const measurable_const)
  convert h using 1
  ext p
  unfold numRej
  rw [Finset.sup'_apply]

/-- The false discovery proportion, as an extended nonnegative real. -/
noncomputable def fdp (p : Fin m → ℝ) (q : ℝ) (H0 : Finset (Fin m)) : ENNReal :=
  open Classical in
  (∑ i ∈ H0, if rejects p q i then (1 : ENNReal) else 0) / (max (numRej p q) 1 : ℕ)

/-- Benjamini-Hochberg controls the false discovery rate: `E[FDP] ≤ q |H0| / m`. -/
theorem bh_fdr {Ω : Type*} [MeasurableSpace Ω] (μ : Measure Ω) [IsProbabilityMeasure μ]
    (P : Ω → Fin m → ℝ) (hP : Measurable P) (q : ℝ) (hq : 0 ≤ q) (H0 : Finset (Fin m))
    (hsuper : ∀ i ∈ H0, ∀ t : ℝ, μ {ω | P ω i ≤ t} ≤ ENNReal.ofReal t)
    (hind : ∀ i ∈ H0, IndepFun (fun ω => P ω i) (fun ω => Function.update (P ω) i 0) μ) :
    ∫⁻ ω, fdp (P ω) q H0 ∂μ ≤ H0.card * ENNReal.ofReal (q / m) := by
  classical
  -- K i: the BH count with p i set to 0; E i k: that count is k and p i is under q k / m
  set K : Fin m → Ω → ℕ := fun i ω => numRej (Function.update (P ω) i 0) q with hK
  set E : Fin m → ℕ → Set Ω := fun i k => (K i) ⁻¹' {k} ∩ {ω | P ω i ≤ q * k / m} with hE
  set c : ℕ → ENNReal := fun k => ((max k 1 : ℕ) : ENNReal)⁻¹ with hc
  have hKm : ∀ i, Measurable (K i) := fun i =>
    (measurable_numRej q).comp (Measurable.of_eval (fun j => by
      by_cases h : j = i
      · subst h; simp only [Function.update_self]; exact measurable_const
      · simp only [Function.update_of_ne h]; exact (measurable_pi_apply j).comp hP))
  have hYm : ∀ i, Measurable (fun ω => P ω i) := fun i => (measurable_pi_apply i).comp hP
  have hEm : ∀ i k, MeasurableSet (E i k) := fun i k =>
    (hKm i (measurableSet_singleton k)).inter (measurableSet_le (hYm i) measurable_const)
  -- pointwise: the FDP is a finite sum of constants times indicators
  have hpt : ∀ ω, fdp (P ω) q H0 = ∑ i ∈ H0, ∑ k ∈ range (m + 1), c k * (E i k).indicator 1 ω := by
    intro ω
    unfold fdp
    rw [ENNReal.div_eq_inv_mul, Finset.mul_sum]
    refine Finset.sum_congr rfl (fun i _ => ?_)
    have hKr : K i ω ∈ range (m + 1) := Finset.mem_range.mpr (Nat.lt_succ_of_le (numRej_le _ q))
    rw [Finset.sum_eq_single_of_mem (K i ω) hKr]
    · have hl := loo (P ω) q hq i
      by_cases hr : rejects (P ω) q i
      · have hin : ω ∈ E i (K i ω) := ⟨rfl, hl.1.mp hr⟩
        simp only [hr, ↓reduceIte]
        rw [Set.indicator_of_mem hin, hl.2 hr]
        simp [hc, hK]
      · have hout : ω ∉ E i (K i ω) := fun h => hr (hl.1.mpr h.2)
        simp only [hr, ↓reduceIte]
        rw [Set.indicator_of_notMem hout]
        simp
    · intro k _ hk
      have hout : ω ∉ E i k := fun h => hk h.1.symm
      rw [Set.indicator_of_notMem hout, mul_zero]
  simp_rw [hpt]
  have hmeasInner : ∀ i, Measurable (fun ω => ∑ k ∈ range (m + 1), c k * (E i k).indicator 1 ω) :=
    fun i => Finset.measurable_sum _ (fun k _ =>
      (measurable_one.indicator (hEm i k)).const_mul _)
  rw [lintegral_finsetSum _ (fun i _ => hmeasInner i)]
  rw [← nsmul_eq_mul, ← Finset.sum_const]
  apply Finset.sum_le_sum
  intro i hi
  rw [lintegral_finsetSum (range (m + 1)) (f := fun k ω => c k * (E i k).indicator 1 ω)
    (fun k _ => (measurable_one.indicator (hEm i k)).const_mul _)]
  have hindi : IndepFun (fun ω => P ω i) (K i) μ := by
    have := (hind i hi).comp measurable_id (measurable_numRej q)
    exact this
  calc ∑ k ∈ range (m + 1), ∫⁻ ω, c k * (E i k).indicator 1 ω ∂μ
      = ∑ k ∈ range (m + 1), c k * (μ ((K i) ⁻¹' {k}) * μ {ω | P ω i ≤ q * k / m}) := by
        refine Finset.sum_congr rfl (fun k _ => ?_)
        rw [lintegral_const_mul _ (measurable_one.indicator (hEm i k)),
          lintegral_indicator_one (hEm i k)]
        congr 1
        have := hindi.measure_inter_preimage_eq_mul (Set.Iic (q * k / m)) {k}
          measurableSet_Iic (measurableSet_singleton k)
        simp only [hE]
        rw [Set.inter_comm]
        exact (by simpa [Set.preimage, mul_comm] using this)
    _ ≤ ∑ k ∈ range (m + 1), μ ((K i) ⁻¹' {k}) * ENNReal.ofReal (q / m) := by
        refine Finset.sum_le_sum (fun k _ => ?_)
        calc c k * (μ ((K i) ⁻¹' {k}) * μ {ω | P ω i ≤ q * k / m})
            ≤ c k * (μ ((K i) ⁻¹' {k}) * ENNReal.ofReal (q * k / m)) := by
              gcongr; exact hsuper i hi _
          _ = μ ((K i) ⁻¹' {k}) * (c k * ENNReal.ofReal (q * k / m)) := by ring
          _ ≤ μ ((K i) ⁻¹' {k}) * ENNReal.ofReal (q / m) := by
              gcongr
              rcases Nat.eq_zero_or_pos k with h0 | hpos
              · subst h0; simp
              · have hmax : max k 1 = k := max_eq_left hpos
                have hk0 : (k : ENNReal) ≠ 0 := by exact_mod_cast hpos.ne'
                have heq : ENNReal.ofReal (q * k / m) = (k : ENNReal) * ENNReal.ofReal (q / m) := by
                  rw [← ENNReal.ofReal_natCast, ← ENNReal.ofReal_mul (Nat.cast_nonneg _)]
                  congr 1; ring
                simp only [hc]
                rw [hmax, heq, ← mul_assoc, ENNReal.inv_mul_cancel hk0 (ENNReal.natCast_ne_top k),
                  one_mul]
    _ = (∑ k ∈ range (m + 1), μ ((K i) ⁻¹' {k})) * ENNReal.ofReal (q / m) := by
        rw [Finset.sum_mul]
    _ ≤ 1 * ENNReal.ofReal (q / m) := by
        gcongr
        rw [sum_measure_preimage_singleton _ (fun k _ => hKm i (measurableSet_singleton k))]
        exact prob_le_one
    _ = ENNReal.ofReal (q / m) := one_mul _

end ScrollMath.BH
