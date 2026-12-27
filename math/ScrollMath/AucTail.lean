import Mathlib

/-!
# Enough samples, part 1: a count that is enough

A fixed scorer gives scores to `k` samples of one kind and `k` samples of another. The AUC is the
share of pairs in which the first kind scores higher, with ties counted as one half.

* `auc_upper_tail`, `auc_lower_tail`: the measured AUC is off by `ε` or more, on either side, with
  probability at most `exp(-2 k ε²)`.
* `wrong_call`, `missed`, `enough`: put the line halfway between 1/2 and `1/2 + Δ`. With
  `k ≥ 2 log (2 / δ) / Δ²` samples per side, the chance of a false alarm and the chance of a miss
  add up to at most `δ`.

Assumptions, which are hypotheses of the theorems: for every cyclic shift `s` the `k` pairs
(sample `i`, sample `i + s`) are independent, which holds when all `2 k` samples are independent;
all pairs share one true AUC; and the scorer was fixed before it saw these samples. Neighbouring
patches of a scan are not independent samples.

Known mathematics: Hoeffding (J. Amer. Statist. Assoc. 58, 1963), section 5 on U-statistics.
-/

namespace ScrollMath.AucTail

open Finset MeasureTheory

/-- Mann-Whitney kernel: 1 if the first score is larger, 1/2 on a tie,
0 otherwise. -/
noncomputable def kern (a b : ℝ) : ℝ := if b < a then 1 else if a = b then 1 / 2 else 0

lemma kern_nonneg (a b : ℝ) : 0 ≤ kern a b := by
  unfold kern; split_ifs <;> norm_num

lemma kern_le_one (a b : ℝ) : kern a b ≤ 1 := by
  unfold kern; split_ifs <;> norm_num

/-- Empirical AUC of the scores `x` (`m` samples) against the scores `y`
(`n` samples). -/
noncomputable def auc {m n : ℕ} (x : Fin m → ℝ) (y : Fin n → ℝ) : ℝ :=
  (∑ i, ∑ j, kern (x i) (y j)) / (m * n)

open ProbabilityTheory Real

variable {Ω : Type*} [MeasurableSpace Ω] {μ : Measure Ω} [IsProbabilityMeasure μ]

lemma measurable_kern : Measurable (fun p : ℝ × ℝ => kern p.1 p.2) := by
  unfold kern
  exact Measurable.ite (measurableSet_lt measurable_snd measurable_fst) measurable_const
    (Measurable.ite (measurableSet_eq_fun measurable_fst measurable_snd) measurable_const
      measurable_const)

lemma auc_nonneg {m n : ℕ} (x : Fin m → ℝ) (y : Fin n → ℝ) : 0 ≤ auc x y := by
  unfold auc
  apply div_nonneg
  · exact sum_nonneg (fun i _ => sum_nonneg (fun j _ => kern_nonneg _ _))
  · positivity

lemma auc_le_one {m n : ℕ} (hm : 0 < m) (hn : 0 < n) (x : Fin m → ℝ) (y : Fin n → ℝ) :
    auc x y ≤ 1 := by
  unfold auc
  rw [div_le_one (by positivity)]
  calc ∑ i, ∑ j, kern (x i) (y j) ≤ ∑ _i : Fin m, ∑ _j : Fin n, (1 : ℝ) :=
        sum_le_sum (fun i _ => sum_le_sum (fun j _ => kern_le_one _ _))
    _ = m * n := by simp

variable {k : ℕ} [NeZero k]

lemma sum_shift (f : Fin k → Fin k → ℝ) :
    ∑ s, ∑ i, f i (i + s) = ∑ i, ∑ j, f i j := by
  rw [sum_comm]
  refine sum_congr rfl (fun i _ => ?_)
  exact Equiv.sum_comp (Equiv.addLeft i) (f i)

/-- One shift's centred mean. -/
noncomputable def shiftMean (X Y : Fin k → Ω → ℝ) (A : ℝ) (s : Fin k) (ω : Ω) : ℝ :=
  ∑ i, (kern (X i ω) (Y (i + s) ω) - A) / k

lemma auc_sub_eq (X Y : Fin k → Ω → ℝ) (A : ℝ) (ω : Ω) :
    auc (fun i => X i ω) (fun j => Y j ω) - A = ∑ s, (1 / (k : ℝ)) * shiftMean X Y A s ω := by
  have hk : (k : ℝ) ≠ 0 := by exact_mod_cast NeZero.ne k
  have h1 : ∑ s, ∑ i, (kern (X i ω) (Y (i + s) ω) - A) / k
      = (∑ i, ∑ j, kern (X i ω) (Y j ω)) / k - k * A := by
    rw [← sum_shift (fun i j => kern (X i ω) (Y j ω))]
    simp only [sub_div, sum_sub_distrib, sum_div, sum_const, card_univ, Fintype.card_fin,
      nsmul_eq_mul]
    field_simp
  unfold auc shiftMean
  rw [← mul_sum, h1]
  field_simp

variable {X Y : Fin k → Ω → ℝ} {A : ℝ}

lemma shiftMean_subG (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = A) (s : Fin k) :
    HasSubgaussianMGF (shiftMean X Y A s) (∑ _i : Fin k, (‖(1 - A) / k - (0 - A) / k‖₊ / 2) ^ 2) μ := by
  have hk : (0 : ℝ) < k := by exact_mod_cast Nat.pos_of_ne_zero (NeZero.ne k)
  have hmeas : ∀ i, Measurable (fun ω => kern (X i ω) (Y (i + s) ω)) := fun i =>
    measurable_kern.comp ((hX i).prodMk (hY (i + s)))
  have hInd' : iIndepFun (fun i ω => (kern (X i ω) (Y (i + s) ω) - A) / k) μ :=
    (hInd s).comp (fun _ x => (x - A) / k) (fun _ => by fun_prop)
  have h := HasSubgaussianMGF.sum_of_iIndepFun hInd' (s := univ) (c := fun _ => (‖(1 - A) / k - (0 - A) / k‖₊ / 2) ^ 2)
    (fun i _ => by
      apply hasSubgaussianMGF_of_mem_Icc_of_integral_eq_zero
      · exact ((hmeas i).sub_const A).div_const _ |>.aemeasurable
      · refine ae_of_all _ (fun ω => ⟨?_, ?_⟩)
        · have := kern_nonneg (X i ω) (Y (i + s) ω)
          exact div_le_div_of_nonneg_right (by linarith) hk.le
        · have := kern_le_one (X i ω) (Y (i + s) ω)
          exact div_le_div_of_nonneg_right (by linarith) hk.le
      · have hint : Integrable (fun ω => kern (X i ω) (Y (i + s) ω)) μ := by
          refine Integrable.of_bound (hmeas i).aestronglyMeasurable 1 (ae_of_all _ (fun ω => ?_))
          rw [Real.norm_eq_abs, abs_le]
          constructor <;> linarith [kern_nonneg (X i ω) (Y (i + s) ω), kern_le_one (X i ω) (Y (i + s) ω)]
        rw [integral_div, integral_sub hint (integrable_const A), hA, integral_const]
        simp)
  exact h.congr (ae_of_all _ (fun ω => by simp [shiftMean]))

/-- **Hoeffding's bound for the AUC.** With `k` samples per side, independent pairs for every
cyclic shift and true AUC `A`, the measured AUC minus `A` is sub-Gaussian. -/
theorem auc_subG (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = A) :
    HasSubgaussianMGF (fun ω => auc (fun i => X i ω) (fun j => Y j ω) - A)
      (∑ _i : Fin k, (‖(1 - A) / k - (0 - A) / k‖₊ / 2) ^ 2) μ := by
  set c := (∑ _i : Fin k, (‖(1 - A) / k - (0 - A) / k‖₊ / 2) ^ 2)
  have hk : (0 : ℝ) < k := by exact_mod_cast Nat.pos_of_ne_zero (NeZero.ne k)
  have hS := shiftMean_subG (μ := μ) hX hY hInd hA
  have hmeasU : Measurable (fun ω => auc (fun i => X i ω) (fun j => Y j ω) - A) := by
    unfold auc
    refine Measurable.sub_const (Measurable.div_const ?_ _) _
    exact Finset.measurable_sum _ (fun i _ => Finset.measurable_sum _ (fun j _ =>
      measurable_kern.comp ((hX i).prodMk (hY j))))
  have hintU : ∀ t : ℝ, Integrable
      (fun ω => exp (t * (auc (fun i => X i ω) (fun j => Y j ω) - A))) μ := by
    intro t
    refine integrable_exp_mul_of_mem_Icc (a := -1 - A) (b := 1 - A) hmeasU.aemeasurable
      (ae_of_all _ (fun ω => ⟨?_, ?_⟩))
    · have := auc_nonneg (fun i => X i ω) (fun j => Y j ω); linarith
    · have := auc_le_one (Nat.pos_of_ne_zero (NeZero.ne k)) (Nat.pos_of_ne_zero (NeZero.ne k))
        (fun i => X i ω) (fun j => Y j ω); linarith
  refine ⟨hintU, fun t => ?_⟩
  -- Jensen: exp of an average is at most the average of exps
  have hpt : ∀ ω, exp (t * (auc (fun i => X i ω) (fun j => Y j ω) - A))
      ≤ ∑ s, (1 / (k : ℝ)) * exp (t * shiftMean X Y A s ω) := by
    intro ω
    rw [auc_sub_eq, mul_sum]
    have hw : ∑ _s : Fin k, (1 / (k : ℝ)) = 1 := by simp
    have := (convexOn_exp).map_sum_le (t := univ) (w := fun _ => 1 / (k : ℝ))
      (p := fun s => t * shiftMean X Y A s ω) (fun _ _ => by positivity) hw (fun _ _ => Set.mem_univ _)
    simp only [smul_eq_mul] at this
    calc exp (∑ s, t * (1 / (k : ℝ) * shiftMean X Y A s ω))
        = exp (∑ s, 1 / (k : ℝ) * (t * shiftMean X Y A s ω)) := by
          congr 1; refine sum_congr rfl (fun s _ => by ring)
      _ ≤ _ := this
  calc mgf (fun ω => auc (fun i => X i ω) (fun j => Y j ω) - A) μ t
      ≤ μ[fun ω => ∑ s, (1 / (k : ℝ)) * exp (t * shiftMean X Y A s ω)] := by
        unfold mgf
        refine integral_mono (hintU t) ?_ hpt
        exact integrable_finsetSum _ (fun s _ => ((hS s).integrable_exp_mul t).const_mul _)
    _ = ∑ s, (1 / (k : ℝ)) * mgf (shiftMean X Y A s) μ t := by
        rw [integral_finsetSum _ (fun s _ => ((hS s).integrable_exp_mul t).const_mul _)]
        refine sum_congr rfl (fun s _ => ?_)
        rw [integral_const_mul]; rfl
    _ ≤ ∑ _s : Fin k, (1 / (k : ℝ)) * exp (c * t ^ 2 / 2) :=
        sum_le_sum (fun s _ => mul_le_mul_of_nonneg_left ((hS s).mgf_le t) (by positivity))
    _ = exp (c * t ^ 2 / 2) := by
        rw [← sum_mul]; simp

/-- The sub-Gaussian constant equals `1 / (4 k)`. -/
lemma subG_const_eq (A : ℝ) :
    ((∑ _i : Fin k, (‖(1 - A) / k - (0 - A) / k‖₊ / 2) ^ 2 : NNReal) : ℝ) = 1 / (4 * k) := by
  have hk : (0 : ℝ) < k := by exact_mod_cast Nat.pos_of_ne_zero (NeZero.ne k)
  have : (1 - A) / k - (0 - A) / k = 1 / (k : ℝ) := by field_simp; ring
  push_cast
  rw [this, Real.norm_eq_abs, abs_of_pos (by positivity)]
  simp
  field_simp
  ring

/-- Upper tail: P(AUC - A ≥ ε) ≤ exp(-2 k ε²). -/
theorem auc_upper_tail (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = A) {ε : ℝ} (hε : 0 ≤ ε) :
    μ.real {ω | ε ≤ auc (fun i => X i ω) (fun j => Y j ω) - A} ≤ exp (-2 * k * ε ^ 2) := by
  have hk : (0 : ℝ) < k := by exact_mod_cast Nat.pos_of_ne_zero (NeZero.ne k)
  have h := (auc_subG hX hY hInd hA).measure_ge_le hε
  rw [subG_const_eq] at h
  convert h using 2
  field_simp
  ring

/-- Lower tail: P(AUC - A ≤ -ε) ≤ exp(-2 k ε²). -/
theorem auc_lower_tail (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = A) {ε : ℝ} (hε : 0 ≤ ε) :
    μ.real {ω | auc (fun i => X i ω) (fun j => Y j ω) - A ≤ -ε} ≤ exp (-2 * k * ε ^ 2) := by
  have hk : (0 : ℝ) < k := by exact_mod_cast Nat.pos_of_ne_zero (NeZero.ne k)
  have h := (auc_subG hX hY hInd hA).neg.measure_ge_le hε
  rw [subG_const_eq] at h
  have hset : {ω | auc (fun i => X i ω) (fun j => Y j ω) - A ≤ -ε}
      = {ω | ε ≤ (-fun ω => auc (fun i => X i ω) (fun j => Y j ω) - A) ω} := by
    ext ω; simp only [Set.mem_ofPred_eq, Pi.neg_apply]; constructor <;> intro h <;> linarith
  rw [hset]
  convert h using 2
  field_simp
  ring

/-- **Enough samples, no difference.** If the true AUC is 1/2, the measured AUC reaches the halfway
line `1/2 + Δ/2` with probability at most `exp(-k Δ² / 2)`. -/
theorem wrong_call (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = 1 / 2) {Δ : ℝ} (hΔ : 0 ≤ Δ) :
    μ.real {ω | 1 / 2 + Δ / 2 ≤ auc (fun i => X i ω) (fun j => Y j ω)} ≤ exp (-(k * Δ ^ 2 / 2)) := by
  have h := auc_upper_tail hX hY hInd hA (by positivity : (0 : ℝ) ≤ Δ / 2)
  have hset : {ω | 1 / 2 + Δ / 2 ≤ auc (fun i => X i ω) (fun j => Y j ω)}
      = {ω | Δ / 2 ≤ auc (fun i => X i ω) (fun j => Y j ω) - 1 / 2} := by
    ext ω; simp only [Set.mem_ofPred_eq]; constructor <;> intro h <;> linarith
  rw [hset]
  refine h.trans (le_of_eq ?_)
  congr 1; ring

/-- **Enough samples, a real difference.** If the true AUC is at least `1/2 + Δ`, the measured AUC
stays at or under the halfway line with probability at most `exp(-k Δ² / 2)`. -/
theorem missed (hX : ∀ i, Measurable (X i)) (hY : ∀ j, Measurable (Y j))
    (hInd : ∀ s : Fin k, iIndepFun (fun i ω => kern (X i ω) (Y (i + s) ω)) μ)
    (hA : ∀ i j, μ[fun ω => kern (X i ω) (Y j ω)] = A) {Δ : ℝ} (hΔ : 0 ≤ Δ) (hgap : 1 / 2 + Δ ≤ A) :
    μ.real {ω | auc (fun i => X i ω) (fun j => Y j ω) ≤ 1 / 2 + Δ / 2} ≤ exp (-(k * Δ ^ 2 / 2)) := by
  have h := auc_lower_tail hX hY hInd hA (by positivity : (0 : ℝ) ≤ Δ / 2)
  have hsub : {ω | auc (fun i => X i ω) (fun j => Y j ω) ≤ 1 / 2 + Δ / 2}
      ⊆ {ω | auc (fun i => X i ω) (fun j => Y j ω) - A ≤ -(Δ / 2)} := by
    intro ω hω; simp only [Set.mem_ofPred_eq] at hω ⊢; linarith
  refine (measureReal_mono hsub).trans (h.trans (le_of_eq ?_))
  congr 1; ring

omit [NeZero k] in
/-- **The count.** From `k ≥ 2 log (2 / δ) / Δ²` on, the two error chances add up to at most `δ`. -/
theorem enough {Δ δ : ℝ} (hΔ : 0 < Δ) (hδ : 0 < δ) (hk : 2 * log (2 / δ) / Δ ^ 2 ≤ k) :
    exp (-(k * Δ ^ 2 / 2)) + exp (-(k * Δ ^ 2 / 2)) ≤ δ := by
  rw [div_le_iff₀ (by positivity)] at hk
  have h1 : -(k * Δ ^ 2 / 2) ≤ log (δ / 2) := by
    have : log (δ / 2) = -log (2 / δ) := by rw [← Real.log_inv, inv_div]
    rw [this]; linarith
  have h2 := (Real.exp_le_exp.mpr h1)
  rw [Real.exp_log (by positivity)] at h2
  linarith

end ScrollMath.AucTail
