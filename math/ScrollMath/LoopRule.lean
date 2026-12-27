import Mathlib

/-!
# Loop rule: when sheet numbers exist

Patches (or cells of a slice) are the vertices of a graph `G`. For neighbours `u` and `v`,
`d u v : ℤ` is the signed number of sheets crossed on the step from `u` to `v`: plus one for each
sheet crossed outward, minus one inward. A sheet numbering `w` is consistent when
`w v - w u = d u v` for every pair of neighbours.

* `unique_of_connected`: on a connected graph, two consistent numberings that agree at one patch
  agree everywhere.
* `existsUnique_of_closedWalksZero`: if every closed walk has zero sum, a starting value extends to
  exactly one consistent numbering. `closedWalksZero_of_consistent` is the converse.
* `hole_counterexample`: around the core of a roll the sum of a loop is one, not zero, so no
  consistent numbering of the whole ring exists. The turn around the core must be taken out first.

Assumptions: the crossing counts are given as integers. Noise, sheets that end or touch inside a
patch, and the geometry of the sheet are outside the model. That a region without holes has zero
loops is a separate argument and is not proved here.

Known mathematics: the discrete Poincaré lemma; in phase unwrapping, the residue test of
Goldstein, Zebker and Werner (Radio Science 23(4), 1988).
-/

namespace ScrollMath.LoopRule

open SimpleGraph

variable {V : Type*} (G : SimpleGraph V)

/-- A labelling `w` agrees with the local crossing data `d` on every edge. -/
def Consistent (d : V → V → ℤ) (w : V → ℤ) : Prop :=
  ∀ u v, G.Adj u v → w v - w u = d u v

/-- Signed sheet crossings accumulated along a walk. -/
def walkSum (d : V → V → ℤ) : ∀ {u v : V}, G.Walk u v → ℤ
  | _, _, Walk.nil => 0
  | u, _, @Walk.cons _ _ _ x _ _ p => d u x + walkSum d p

/-- Every closed walk crosses as many sheets outward as inward. -/
def ClosedWalksZero (d : V → V → ℤ) : Prop :=
  ∀ (u : V) (c : G.Walk u u), walkSum G d c = 0

/-- Crossing data read from oriented sheets is antisymmetric. -/
def Antisymm (d : V → V → ℤ) : Prop := ∀ u v, d u v = - d v u

variable {G}

theorem walkSum_append (d : V → V → ℤ) :
    ∀ {u v x : V} (p : G.Walk u v) (q : G.Walk v x),
      walkSum G d (p.append q) = walkSum G d p + walkSum G d q
  | _, _, _, Walk.nil, q => by simp [walkSum]
  | _, _, _, Walk.cons _ p, q => by
      simp only [Walk.cons_append, walkSum]
      rw [walkSum_append d p q]
      ring

theorem walkSum_reverse {d : V → V → ℤ} (had : Antisymm d) :
    ∀ {u v : V} (p : G.Walk u v), walkSum G d p.reverse = - walkSum G d p
  | _, _, Walk.nil => by simp [walkSum]
  | u, _, @Walk.cons _ _ _ x _ h p => by
      rw [Walk.reverse_cons, walkSum_append, walkSum_reverse had p]
      simp only [walkSum]
      rw [had x u]
      ring

/-- Along any walk, a consistent labelling changes by exactly the walk sum. -/
theorem consistent_walk {d : V → V → ℤ} {w : V → ℤ} (hw : Consistent G d w) :
    ∀ {u v : V} (p : G.Walk u v), w v - w u = walkSum G d p
  | _, _, Walk.nil => by simp [walkSum]
  | u, _, @Walk.cons _ _ _ x _ h p => by
      have h1 := hw u x h
      have h2 := consistent_walk hw p
      simp only [walkSum]
      linarith

/-- **Uniqueness.** On a connected region, two labellings that agree with the
local data and agree at one seed cell agree everywhere. Needs connectivity only. -/
theorem unique_of_connected (hG : G.Connected) {d : V → V → ℤ} {w₁ w₂ : V → ℤ}
    (h₁ : Consistent G d w₁) (h₂ : Consistent G d w₂) (s : V)
    (hs : w₁ s = w₂ s) : w₁ = w₂ := by
  funext v
  obtain ⟨p⟩ := hG.preconnected s v
  have a := consistent_walk h₁ p
  have b := consistent_walk h₂ p
  linarith

/-- If a consistent labelling exists, every closed walk has zero sum, so the
hypothesis of the existence theorem is also necessary. -/
theorem closedWalksZero_of_consistent {d : V → V → ℤ} {w : V → ℤ}
    (hw : Consistent G d w) : ClosedWalksZero G d := by
  intro u c
  have := consistent_walk hw c
  linarith

/-- **Existence.** On a connected region where every closed walk crosses zero net
sheets, the seed value propagates to a consistent labelling of every cell. -/
theorem exists_of_closedWalksZero (hG : G.Connected) {d : V → V → ℤ}
    (had : Antisymm d) (hcl : ClosedWalksZero G d) (s : V) (a : ℤ) :
    ∃ w : V → ℤ, Consistent G d w ∧ w s = a := by
  classical
  let path : ∀ v, G.Walk s v := fun v => Classical.choice (hG.preconnected s v)
  refine ⟨fun v => a + walkSum G d (path v), ?_, ?_⟩
  · intro u v huv
    -- the closed walk s -> u -> v -> s has zero sum
    have hc := hcl s ((path u).append ((Walk.cons huv Walk.nil).append (path v).reverse))
    rw [walkSum_append, walkSum_append, walkSum_reverse had] at hc
    simp only [walkSum] at hc
    simp only
    linarith
  · have hc := hcl s (path s)
    simp only
    linarith

/-- **Main theorem.** Existence and uniqueness together:
exactly one labelling agrees with the local data and the seed. -/
theorem existsUnique_of_closedWalksZero (hG : G.Connected) {d : V → V → ℤ}
    (had : Antisymm d) (hcl : ClosedWalksZero G d) (s : V) (a : ℤ) :
    ∃! w : V → ℤ, Consistent G d w ∧ w s = a := by
  obtain ⟨w, hw, hws⟩ := exists_of_closedWalksZero hG had hcl s a
  refine ⟨w, ⟨hw, hws⟩, ?_⟩
  rintro w' ⟨hw', hws'⟩
  exact unique_of_connected hG hw' hw s (by rw [hws, hws'])

/-! ### Counterexample: a region with a hole

Three cells around the scroll core form a ring `0 - 1 - 2 - 0` (the smallest
discrete annulus). One spiral sheet runs between cells 2 and 0: going once
around the core you cross it once outward, as a circle around an Archimedean
spiral's centre meets the spiral once per turn. Every edge is locally fine, but
no global labelling exists, and cutting the ring in two different places gives
two different labellings with the same seed. -/

/-- Crossing data on the ring: one outward crossing from 2 to 0. -/
def dRing : Fin 3 → Fin 3 → ℤ := fun u v =>
  if u = 2 ∧ v = 0 then 1 else if u = 0 ∧ v = 2 then -1 else 0

theorem dRing_antisymm : Antisymm dRing := by
  intro u v; fin_cases u <;> fin_cases v <;> decide

/-- The ring (every pair of the three cells is adjacent). -/
abbrev ring3 : SimpleGraph (Fin 3) := ⊤

/-- No labelling of the whole ring agrees with the local data. -/
theorem ring_no_labelling : ¬ ∃ w : Fin 3 → ℤ, Consistent ring3 dRing w := by
  rintro ⟨w, hw⟩
  have h01 := hw 0 1 (by decide)
  have h12 := hw 1 2 (by decide)
  have h20 := hw 2 0 (by decide)
  simp [dRing] at h01 h12 h20
  omega

/-- The ring cut between cells 2 and 0. -/
def cutA : SimpleGraph (Fin 3) where
  Adj a b := (a = 0 ∧ b = 1) ∨ (a = 1 ∧ b = 0) ∨ (a = 1 ∧ b = 2) ∨ (a = 2 ∧ b = 1)
  symm := ⟨by intro a b h; omega⟩
  loopless := ⟨by intro a h; omega⟩

/-- The ring cut between cells 0 and 1. -/
def cutB : SimpleGraph (Fin 3) where
  Adj a b := (a = 1 ∧ b = 2) ∨ (a = 2 ∧ b = 1) ∨ (a = 2 ∧ b = 0) ∨ (a = 0 ∧ b = 2)
  symm := ⟨by intro a b h; omega⟩
  loopless := ⟨by intro a h; omega⟩

def wA : Fin 3 → ℤ := fun _ => 0
def wB : Fin 3 → ℤ := fun v => if v = 0 then 0 else -1

theorem wA_consistent : Consistent cutA dRing wA := by
  intro u v h
  fin_cases u <;> fin_cases v <;> simp_all [cutA, dRing, wA]

theorem wB_consistent : Consistent cutB dRing wB := by
  intro u v h
  fin_cases u <;> fin_cases v <;> simp_all [cutB, dRing, wB]

/-- **Counterexample.** Same local data, same seed `w 0 = 0`, both cut regions
connected, yet the two labellings differ at cell 1. On a region with a hole the
local data and one seed do not fix the winding numbers: the answer depends on
where the ring is cut. -/
theorem hole_counterexample :
    Consistent cutA dRing wA ∧ Consistent cutB dRing wB ∧
      wA 0 = wB 0 ∧ wA 1 ≠ wB 1 ∧ ¬ ∃ w, Consistent ring3 dRing w :=
  ⟨wA_consistent, wB_consistent, by decide, by decide, ring_no_labelling⟩

end ScrollMath.LoopRule
