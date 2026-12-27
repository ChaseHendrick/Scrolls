import Mathlib

/-!
# Drift over turns: how a small spacing error grows

Ring model of a roll: turn `j` is a circle of radius `r0 + s 0 + ... + s (j-1)`, where `s k` is the
spacing between turns `k` and `k+1`. Someone who unrolls it knows each spacing only as `s' k`, with
`|s' k - s k| ≤ ε`, and lays the turns end to end.

* `radius_err`: after `n` turns the radius is off by at most `n ε`.
* `arcLen_err`: the flattened position is off by at most `π ε n (n-1)`.
* `radius_err_tight`, `arcLen_err_tight`: both bounds are reached when every spacing is too large
  by exactly `ε`.

Assumptions: round turns, a known centre and an exact first radius; no crushing, folds or mesh
distortion.

An elementary sum. No source is claimed and nothing here is called new.
-/

namespace ScrollMath.Drift

open Finset Real

/-- Radius of turn `j` given the spacings. -/
def radius (r0 : ℝ) (s : ℕ → ℝ) (j : ℕ) : ℝ := r0 + ∑ k ∈ range j, s k

/-- Flattened length of the first `n` turns, ring model. -/
noncomputable def arcLen (r0 : ℝ) (s : ℕ → ℝ) (n : ℕ) : ℝ := ∑ j ∈ range n, 2 * π * radius r0 s j

lemma radius_sub (r0 : ℝ) (s s' : ℕ → ℝ) (j : ℕ) :
    radius r0 s' j - radius r0 s j = ∑ k ∈ range j, (s' k - s k) := by
  simp only [radius, sum_sub_distrib]
  ring

lemma arcLen_sub (r0 : ℝ) (s s' : ℕ → ℝ) (n : ℕ) :
    arcLen r0 s' n - arcLen r0 s n =
      2 * π * ∑ j ∈ range n, (radius r0 s' j - radius r0 s j) := by
  simp only [arcLen, mul_sum, ← sum_sub_distrib]
  refine sum_congr rfl (fun j _ => ?_)
  ring

lemma sum_range_cast (n : ℕ) : (∑ j ∈ range n, (j : ℝ)) * 2 = n * (n - 1) := by
  induction n with
  | zero => simp
  | succ n ih =>
      rw [sum_range_succ]
      push_cast
      linear_combination ih

/-- Radial error grows at most linearly in the number of turns. -/
theorem radius_err (r0 ε : ℝ) (s s' : ℕ → ℝ) (h : ∀ k, |s' k - s k| ≤ ε) (n : ℕ) :
    |radius r0 s' n - radius r0 s n| ≤ n * ε := by
  rw [radius_sub]
  calc |∑ k ∈ range n, (s' k - s k)| ≤ ∑ k ∈ range n, |s' k - s k| :=
        abs_sum_le_sum_abs _ _
    _ ≤ ∑ _k ∈ range n, ε := sum_le_sum (fun k _ => h k)
    _ = n * ε := by simp

/-- Flattened arc-length error grows at most quadratically in the number of turns. -/
theorem arcLen_err (r0 ε : ℝ) (s s' : ℕ → ℝ) (h : ∀ k, |s' k - s k| ≤ ε) (n : ℕ) :
    |arcLen r0 s' n - arcLen r0 s n| ≤ π * ε * n * (n - 1) := by
  rw [arcLen_sub, abs_mul]
  have h2pi : |2 * π| = 2 * π := abs_of_pos (by positivity)
  rw [h2pi]
  have hsum : |∑ j ∈ range n, (radius r0 s' j - radius r0 s j)|
      ≤ ∑ j ∈ range n, (j : ℝ) * ε :=
    (abs_sum_le_sum_abs _ _).trans (sum_le_sum (fun j _ => radius_err r0 ε s s' h j))
  have hclosed : ∑ j ∈ range n, (j : ℝ) * ε = ε * (n * (n - 1)) / 2 := by
    rw [← sum_mul, ← sum_range_cast n]
    ring
  calc 2 * π * |∑ j ∈ range n, (radius r0 s' j - radius r0 s j)|
      ≤ 2 * π * (ε * (n * (n - 1)) / 2) := by
        rw [← hclosed]
        exact mul_le_mul_of_nonneg_left hsum (by positivity)
    _ = π * ε * n * (n - 1) := by ring

/-- Tightness of the radial bound: overestimating every spacing by `ε`. -/
theorem radius_err_tight (r0 ε : ℝ) (s : ℕ → ℝ) (n : ℕ) :
    radius r0 (fun k => s k + ε) n - radius r0 s n = n * ε := by
  rw [radius_sub]
  simp

/-- Tightness of the arc-length bound: the error is exactly `π ε n (n-1)`. -/
theorem arcLen_err_tight (r0 ε : ℝ) (s : ℕ → ℝ) (n : ℕ) :
    arcLen r0 (fun k => s k + ε) n - arcLen r0 s n = π * ε * n * (n - 1) := by
  rw [arcLen_sub]
  have : ∀ j ∈ range n, radius r0 (fun k => s k + ε) j - radius r0 s j = (j : ℝ) * ε :=
    fun j _ => radius_err_tight r0 ε s j
  rw [sum_congr rfl this, ← sum_mul]
  have hc := sum_range_cast n
  linear_combination (π * ε) * hc

/-- If `π ε n (n-1) ≤ τ`, the flattened position drifts by at most `τ` over `n` turns. -/
theorem drift_le_of_turns (r0 ε τ : ℝ) (s s' : ℕ → ℝ) (h : ∀ k, |s' k - s k| ≤ ε)
    (n : ℕ) (hn : π * ε * n * (n - 1) ≤ τ) :
    |arcLen r0 s' n - arcLen r0 s n| ≤ τ :=
  (arcLen_err r0 ε s s' h n).trans hn

end ScrollMath.Drift
