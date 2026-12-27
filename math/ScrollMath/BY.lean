import Mathlib
import ScrollMath.BH

/-!
# Benjamini and Yekutieli: the share of false finds under any dependence

The same rule as in `BH`, with no assumption on how the p-values depend on each other. Let
`harm m = 1 + 1/2 + ... + 1/m`.

* `bh_fdr_arbitrary`: at level `q` the expected share of false finds is at most
  `|H0| (q / m) harm m`.
* `by_fdr`: at level `q / harm m` it is at most `|H0| q / m`, so at most `q`.

Each true null must still have a valid p-value: `P(p ≤ t) ≤ t`.

Known mathematics: Benjamini and Yekutieli (Ann. Statist. 29(4), 2001); the pointwise proof is in
the style of Blanchard and Roquain (Electron. J. Statist. 2, 2008).
-/

open MeasureTheory Finset

namespace ScrollMath.BY

open ScrollMath.BH

/-- `H(m) = ∑_{j=1}^m 1/j`. -/
noncomputable def harm (m : ℕ) : ℝ := ∑ j ∈ range m, 1 / ((j : ℝ) + 1)

/-- Weight of threshold `j + 1` (0-based `j`): `1/(j+1) - 1/(j+2)`. -/
noncomputable def w (j : ℕ) : ℝ := 1 / ((j : ℝ) + 1) - 1 / ((j : ℝ) + 2)

lemma w_nonneg (j : ℕ) : 0 ≤ w j := by
  unfold w
  have h1 : (0 : ℝ) < (j : ℝ) + 1 := by positivity
  rw [sub_nonneg]
  exact one_div_le_one_div_of_le h1 (by linarith)

/-- Telescoping: the weights from threshold `r` to `m`, plus `1/(m+1)`, sum to `1/r`. -/
lemma tele (m r : ℕ) (hr : 1 ≤ r) (hrm : r ≤ m + 1) :
    ∑ j ∈ range m, (if r ≤ j + 1 then w j else 0) + 1 / ((m : ℝ) + 1) = 1 / (r : ℝ) := by
  induction m with
  | zero =>
    have : r = 1 := by omega
    subst this; simp
  | succ n ih =>
    rw [Finset.sum_range_succ]
    rcases Nat.lt_or_ge r (n + 2) with h | h
    · have := ih (by omega)
      simp only [show r ≤ n + 1 from by omega, ↓reduceIte]
      rw [← this]
      unfold w
      push_cast
      ring
    · have hr' : r = n + 2 := by omega
      subst hr'
      have hz : ∑ j ∈ range n, (if n + 2 ≤ j + 1 then w j else 0) = 0 := by
        apply Finset.sum_eq_zero
        intro j hj
        have := Finset.mem_range.mp hj
        simp only [show ¬ (n + 2 ≤ j + 1) from by omega, ↓reduceIte]
      rw [hz]
      simp only [show ¬ (n + 2 ≤ n + 1) from by omega, ↓reduceIte]
      push_cast
      ring

/-- The weights times their thresholds add up to `H(m)`. -/
lemma weighted (m : ℕ) :
    ∑ j ∈ range m, w j * ((j : ℝ) + 1) + (m : ℝ) / ((m : ℝ) + 1) = harm m := by
  induction m with
  | zero => simp [harm]
  | succ n ih =>
    rw [Finset.sum_range_succ, harm, Finset.sum_range_succ, ← harm, ← ih]
    unfold w
    push_cast
    field_simp
    ring

variable {m : ℕ}

/-- The pointwise bound's right side for null `i`. -/
noncomputable def g (p : Fin m → ℝ) (q : ℝ) (i : Fin m) : ℝ :=
  open Classical in
  ∑ j ∈ range m, w j * (if p i ≤ q * ((j : ℝ) + 1) / m then 1 else 0) +
    1 / ((m : ℝ) + 1) * (if p i ≤ q then 1 else 0)

lemma g_nonneg (p : Fin m → ℝ) (q : ℝ) (i : Fin m) : 0 ≤ g p q i := by
  unfold g
  apply add_nonneg
  · exact Finset.sum_nonneg (fun j _ => mul_nonneg (w_nonneg j) (by split_ifs <;> norm_num))
  · exact mul_nonneg (by positivity) (by split_ifs <;> norm_num)

/-- Pointwise: a rejected null contributes `1 / max(R, 1) ≤ g`, with no assumption on the other p-values. -/
lemma term_le (p : Fin m → ℝ) (q : ℝ) (hq : 0 ≤ q) (i : Fin m) (hr : rejects p q i) :
    1 / ((max (numRej p q) 1 : ℕ) : ℝ) ≤ g p q i := by
  classical
  have hm : 0 < m := Fin.pos i
  have hmR : (0 : ℝ) < m := by exact_mod_cast hm
  set r := max (numRej p q) 1 with hrdef
  have hr1 : 1 ≤ r := le_max_right _ _
  have hrm : r ≤ m := max_le (numRej_le p q) hm
  have hpr : p i ≤ q * (r : ℝ) / m := by
    refine le_trans hr ?_
    apply div_le_div_of_nonneg_right _ hmR.le
    exact mul_le_mul_of_nonneg_left (by exact_mod_cast le_max_left _ _) hq
  rw [← tele m r hr1 (by omega)]
  unfold g
  apply add_le_add
  · apply Finset.sum_le_sum
    intro j _
    split_ifs with h1 h2
    · simp
    · exfalso; apply h2
      refine le_trans hpr ?_
      apply div_le_div_of_nonneg_right _ hmR.le
      apply mul_le_mul_of_nonneg_left _ hq
      exact_mod_cast h1
    · simpa using w_nonneg j
    · simp
  · have : p i ≤ q := by
      refine le_trans hpr ?_
      rw [div_le_iff₀ hmR]
      exact mul_le_mul_of_nonneg_left (by exact_mod_cast hrm) hq
    simp [this]

/-- BH at level `q` under arbitrary dependence: `E[FDP] ≤ |H0| (q / m) H(m)`. -/
theorem bh_fdr_arbitrary {Ω : Type*} [MeasurableSpace Ω] (μ : Measure Ω) [IsProbabilityMeasure μ]
    (P : Ω → Fin m → ℝ) (hP : Measurable P) (q : ℝ) (hq : 0 ≤ q) (H0 : Finset (Fin m))
    (hsuper : ∀ i ∈ H0, ∀ t : ℝ, μ {ω | P ω i ≤ t} ≤ ENNReal.ofReal t) :
    ∫⁻ ω, fdp (P ω) q H0 ∂μ ≤ H0.card * ENNReal.ofReal (q / m * harm m) := by
  classical
  set A : Fin m → ℕ → Set Ω := fun i j => {ω | P ω i ≤ q * ((j : ℝ) + 1) / m}
  set B : Fin m → Set Ω := fun i => {ω | P ω i ≤ q}
  have hY : ∀ i, Measurable (fun ω => P ω i) := fun i => (measurable_pi_apply i).comp hP
  have hA : ∀ i j, MeasurableSet (A i j) := fun i j => measurableSet_le (hY i) measurable_const
  have hB : ∀ i, MeasurableSet (B i) := fun i => measurableSet_le (hY i) measurable_const
  set G : Fin m → Ω → ENNReal := fun i ω =>
    ∑ j ∈ range m, ENNReal.ofReal (w j) * (A i j).indicator 1 ω +
      ENNReal.ofReal (1 / ((m : ℝ) + 1)) * (B i).indicator 1 ω
  have hG : ∀ i ω, ENNReal.ofReal (g (P ω) q i) = G i ω := by
    intro i ω
    unfold g
    rw [ENNReal.ofReal_add (Finset.sum_nonneg (fun j _ => mul_nonneg (w_nonneg j)
      (by split_ifs <;> norm_num))) (mul_nonneg (by positivity) (by split_ifs <;> norm_num)),
      ENNReal.ofReal_sum_of_nonneg (fun j _ => mul_nonneg (w_nonneg j) (by split_ifs <;> norm_num))]
    simp only [G]
    congr 1
    · refine Finset.sum_congr rfl (fun j _ => ?_)
      by_cases h : P ω i ≤ q * ((j : ℝ) + 1) / m
      · have hm : ω ∈ A i j := h
        simp [h, Set.indicator_of_mem hm]
      · have hm : ω ∉ A i j := h
        simp [h, Set.indicator_of_notMem hm]
    · by_cases h : P ω i ≤ q
      · have hm : ω ∈ B i := h
        simp [h, Set.indicator_of_mem hm]
      · have hm : ω ∉ B i := h
        simp [h, Set.indicator_of_notMem hm]
  have hpt : ∀ ω, fdp (P ω) q H0 ≤ ∑ i ∈ H0, G i ω := by
    intro ω
    unfold fdp
    rw [ENNReal.div_eq_inv_mul, Finset.mul_sum]
    refine Finset.sum_le_sum (fun i _ => ?_)
    rw [← hG]
    by_cases hr : rejects (P ω) q i
    · simp only [hr, ↓reduceIte, mul_one]
      have := term_le (P ω) q hq i hr
      calc ((max (numRej (P ω) q) 1 : ℕ) : ENNReal)⁻¹
          = ENNReal.ofReal (1 / ((max (numRej (P ω) q) 1 : ℕ) : ℝ)) := by
            rw [one_div, ENNReal.ofReal_inv_of_pos (by positivity), ENNReal.ofReal_natCast]
        _ ≤ ENNReal.ofReal (g (P ω) q i) := ENNReal.ofReal_le_ofReal this
    · simp [hr]
  have hGm : ∀ i, Measurable (G i) := fun i =>
    (Finset.measurable_sum _ (fun j _ => (measurable_one.indicator (hA i j)).const_mul _)).add
      ((measurable_one.indicator (hB i)).const_mul _)
  calc ∫⁻ ω, fdp (P ω) q H0 ∂μ ≤ ∫⁻ ω, ∑ i ∈ H0, G i ω ∂μ := lintegral_mono hpt
    _ = ∑ i ∈ H0, ∫⁻ ω, G i ω ∂μ := lintegral_finsetSum _ (fun i _ => hGm i)
    _ ≤ ∑ _i ∈ H0, ENNReal.ofReal (q / m * harm m) := by
      refine Finset.sum_le_sum (fun i hi => ?_)
      simp only [G]
      rw [lintegral_add_right _ ((measurable_one.indicator (hB i)).const_mul _),
        lintegral_finsetSum _ (fun j _ => (measurable_one.indicator (hA i j)).const_mul _),
        lintegral_const_mul _ (measurable_one.indicator (hB i)), lintegral_indicator_one (hB i)]
      simp_rw [lintegral_const_mul _ (measurable_one.indicator (hA i _)), lintegral_indicator_one (hA i _)]
      calc ∑ j ∈ range m, ENNReal.ofReal (w j) * μ (A i j) + ENNReal.ofReal (1 / ((m : ℝ) + 1)) * μ (B i)
          ≤ ∑ j ∈ range m, ENNReal.ofReal (w j) * ENNReal.ofReal (q * ((j : ℝ) + 1) / m) +
              ENNReal.ofReal (1 / ((m : ℝ) + 1)) * ENNReal.ofReal q := by
            gcongr with j
            · exact hsuper i hi _
            · exact hsuper i hi _
        _ = ENNReal.ofReal (q / m * harm m) := by
            rw [← weighted m]
            simp_rw [← ENNReal.ofReal_mul (w_nonneg _)]
            rw [← ENNReal.ofReal_mul (by positivity),
              ← ENNReal.ofReal_sum_of_nonneg (fun j _ => mul_nonneg (w_nonneg j) (by positivity)),
              ← ENNReal.ofReal_add (Finset.sum_nonneg (fun j _ => mul_nonneg (w_nonneg j) (by positivity)))
                (by positivity)]
            congr 1
            rw [mul_add, Finset.mul_sum]
            rcases Nat.eq_zero_or_pos m with h0 | hpos
            · exact absurd (Fin.pos i) (by omega)
            · have : (0 : ℝ) < m := by exact_mod_cast hpos
              congr 1
              · refine Finset.sum_congr rfl (fun j _ => ?_)
                field_simp
              · field_simp
    _ = H0.card * ENNReal.ofReal (q / m * harm m) := by rw [Finset.sum_const, nsmul_eq_mul]

/-- Benjamini-Yekutieli: BH run at level `q / H(m)` has `E[FDP] ≤ |H0| q / m` under any dependence. -/
theorem by_fdr {Ω : Type*} [MeasurableSpace Ω] (μ : Measure Ω) [IsProbabilityMeasure μ]
    (P : Ω → Fin m → ℝ) (hP : Measurable P) (q : ℝ) (hq : 0 ≤ q) (H0 : Finset (Fin m))
    (hsuper : ∀ i ∈ H0, ∀ t : ℝ, μ {ω | P ω i ≤ t} ≤ ENNReal.ofReal t) :
    ∫⁻ ω, fdp (P ω) (q / harm m) H0 ∂μ ≤ H0.card * ENNReal.ofReal (q / m) := by
  rcases Nat.eq_zero_or_pos m with h0 | hpos
  · subst h0
    have : H0 = ∅ := Finset.eq_empty_of_forall_notMem (fun i => Fin.elim0 i)
    subst this
    simp [fdp]
  have hH : 0 < harm m := by
    unfold harm
    exact Finset.sum_pos (fun j _ => by positivity) (Finset.nonempty_range_iff.mpr hpos.ne')
  have := bh_fdr_arbitrary μ P hP (q / harm m) (div_nonneg hq hH.le) H0 hsuper
  convert this using 3
  field_simp

end ScrollMath.BY
