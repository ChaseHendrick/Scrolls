import ScrollMath.AucTail
import ScrollMath.BH
import ScrollMath.BY
import ScrollMath.CutRule
import ScrollMath.Drift
import ScrollMath.Holm
import ScrollMath.Involute
import ScrollMath.LoopRule
import ScrollMath.RolledSheet
import ScrollMath.SampleLB
import ScrollMath.WrongJoins

/-! Prints the axioms behind every theorem of the pack: `lake env lean Axioms.lean`.
Only `propext`, `Classical.choice` and `Quot.sound` may appear. -/

#print axioms ScrollMath.AucTail.auc_subG
#print axioms ScrollMath.AucTail.auc_upper_tail
#print axioms ScrollMath.AucTail.auc_lower_tail
#print axioms ScrollMath.AucTail.wrong_call
#print axioms ScrollMath.AucTail.missed
#print axioms ScrollMath.AucTail.enough
#print axioms ScrollMath.BH.bh_fdr
#print axioms ScrollMath.BY.bh_fdr_arbitrary
#print axioms ScrollMath.BY.by_fdr
#print axioms ScrollMath.CutRule.peel
#print axioms ScrollMath.CutRule.cut_sufficient_bounded
#print axioms ScrollMath.CutRule.cut_sufficient
#print axioms ScrollMath.CutRule.cut_necessary
#print axioms ScrollMath.CutRule.l1_exact
#print axioms ScrollMath.CutRule.cost_shift
#print axioms ScrollMath.CutRule.cut_rule
#print axioms ScrollMath.Drift.radius_err
#print axioms ScrollMath.Drift.arcLen_err
#print axioms ScrollMath.Drift.radius_err_tight
#print axioms ScrollMath.Drift.arcLen_err_tight
#print axioms ScrollMath.Drift.drift_le_of_turns
#print axioms ScrollMath.Holm.holm_core
#print axioms ScrollMath.Holm.holm_fwer
#print axioms ScrollMath.Involute.ix_deriv
#print axioms ScrollMath.Involute.iy_deriv
#print axioms ScrollMath.Involute.ix_deriv2
#print axioms ScrollMath.Involute.iy_deriv2
#print axioms ScrollMath.Involute.speed
#print axioms ScrollMath.Involute.radius_sq
#print axioms ScrollMath.Involute.turn_gap
#print axioms ScrollMath.Involute.turn_gap_normal
#print axioms ScrollMath.Involute.turn_gap_length
#print axioms ScrollMath.Involute.length_eq_area
#print axioms ScrollMath.Involute.curvature
#print axioms ScrollMath.Involute.ikr_eq
#print axioms ScrollMath.Involute.one_lt_ikr
#print axioms ScrollMath.Involute.ikr_strictAntiOn
#print axioms ScrollMath.Involute.ikr_le
#print axioms ScrollMath.Involute.ikr_upper_sharp
#print axioms ScrollMath.Involute.ikr_gt_lower
#print axioms ScrollMath.Involute.ikr_lower_sharp
#print axioms ScrollMath.Involute.kr_lt_ikr
#print axioms ScrollMath.LoopRule.walkSum_append
#print axioms ScrollMath.LoopRule.walkSum_reverse
#print axioms ScrollMath.LoopRule.consistent_walk
#print axioms ScrollMath.LoopRule.unique_of_connected
#print axioms ScrollMath.LoopRule.closedWalksZero_of_consistent
#print axioms ScrollMath.LoopRule.exists_of_closedWalksZero
#print axioms ScrollMath.LoopRule.existsUnique_of_closedWalksZero
#print axioms ScrollMath.LoopRule.dRing_antisymm
#print axioms ScrollMath.LoopRule.ring_no_labelling
#print axioms ScrollMath.LoopRule.wA_consistent
#print axioms ScrollMath.LoopRule.wB_consistent
#print axioms ScrollMath.LoopRule.hole_counterexample
#print axioms ScrollMath.RolledSheet.kr_eq_polar
#print axioms ScrollMath.RolledSheet.kr_le_max
#print axioms ScrollMath.RolledSheet.kr_eq_max_iff
#print axioms ScrollMath.RolledSheet.kr_le_one_add
#print axioms ScrollMath.RolledSheet.kr_coeff_sharp
#print axioms ScrollMath.RolledSheet.one_le_kr_iff
#print axioms ScrollMath.RolledSheet.kb_strictAnti
#print axioms ScrollMath.RolledSheet.rollLength_ge
#print axioms ScrollMath.RolledSheet.rollLength_le
#print axioms ScrollMath.SampleLB.lecam
#print axioms ScrollMath.SampleLB.affinity_mul
#print axioms ScrollMath.SampleLB.bern_affinity
#print axioms ScrollMath.WrongJoins.detect
#print axioms ScrollMath.WrongJoins.correct
#print axioms ScrollMath.WrongJoins.decode_unique
#print axioms ScrollMath.WrongJoins.ambiguous_ring
