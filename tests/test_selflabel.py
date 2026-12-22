"""kit.selflabel: the line decode, open-start language model, sham, folds, pseudo-label pick and paired scores."""
import unittest

try:
    import numpy as np
    from kit import selflabel as S
except ImportError:  # the core kit is standard library only
    np = S = None


class ToyLM:
    """After A always B, after B always A, otherwise uniform."""

    order = 2

    def next_logprobs(self, histories):
        out = np.full((len(histories), 24), np.log(1e-6))
        for k, h in enumerate(histories):
            if not h:
                out[k] = -np.log(24)
            elif h[-1] == "Α":
                out[k, 1] = 0.0
            elif h[-1] == "Β":
                out[k, 0] = 0.0
            else:
                out[k] = -np.log(24)
        return out - np.logaddexp.reduce(out, axis=1, keepdims=True)


def onehot(i, strength=3.0):
    v = np.zeros(24)
    v[i] = strength
    return v - np.logaddexp.reduce(v)


@unittest.skipIf(np is None, "numpy not installed")
class SelfLabelTests(unittest.TestCase):
    def test_lm_corrects_a_weak_wrong_letter(self):
        emit = [onehot(0), onehot(1), onehot(5, 0.5), onehot(1)]   # A B (weakly Z) B: the LM wants A third
        letters, marg = S.decode_line(emit, [0, 1, 2, 3], ToyLM(), beam=32)
        self.assertEqual(letters, ["Α", "Β", "Α", "Β"])
        self.assertTrue(all(0 < p <= 1 for p in marg))

    def test_gap_is_marginalised_not_emitted(self):
        emit = [onehot(0), onehot(0)]                             # A ? A with the middle place unboxed
        letters, _ = S.decode_line(emit, [4, 6], ToyLM(), beam=32)
        self.assertEqual(letters, ["Α", "Α"])

    def test_unigram_sham_keeps_strong_reads(self):
        lm = S.UnigramLM(np.zeros(24))
        letters, _ = S.decode_line([onehot(3), onehot(7)], [0, 1], lm)
        self.assertEqual(letters, ["Δ", "Θ"])
        self.assertEqual(S.UnigramLM.from_lm(ToyLM()).next_logprobs(["Α", ""]).shape, (2, 24))

    def test_lines_and_folds_need_no_letters(self):
        boxes = {"boxes": [{"id": f"s{s}:c1:l{k}:{j}", "segment": f"s{s}", "column": 1, "line": k, "index": j}
                           for s in (2, 1, 3) for k in (1, 2) for j in (3, 0, 1)]}
        L = S.lines(boxes)
        self.assertEqual(len(L), 6)
        self.assertEqual(L[0]["index"], [0, 1, 3])
        self.assertEqual(S.folds(L), {"s1": "A", "s2": "B", "s3": "A"})

    def test_pick_keeps_the_most_confident_share(self):
        dec = {"a": {"letter": "Α", "p": 0.9}, "b": {"letter": "Β", "p": 0.2}, "c": {"letter": "Γ", "p": 0.5}}
        self.assertEqual(S.pick(dec, ["a", "b", "c"], 0.6), {"a": "Α", "c": "Γ"})

    def test_paired_difference_and_interval(self):
        truth = {"x": "Α", "y": "Β", "z": "Γ"}
        lines_ = [{"ids": ["x", "y"]}, {"ids": ["z"]}]
        r = S.paired({"x": "Α", "y": "Β", "z": "Γ"}, {"x": "Α", "y": "Α", "z": "Ϲ"}, truth, lines_, n_boot=200)
        self.assertAlmostEqual(r["diff"], 2 / 3, places=3)
        self.assertEqual(r["lines"], 2)
        self.assertLessEqual(r["ci95"][0], r["diff"])
        self.assertEqual(S.accuracy({"x": "Α"}, truth, ["x", "y"]), 0.5)

    def test_a_missing_answer_is_never_right(self):
        """A box with no answer counts as wrong whatever its true letter, sigma included."""
        truth = {"x": "Σ", "y": "Ϲ"}
        self.assertEqual(S.accuracy({}, truth, ["x", "y"]), 0.0)
        r = S.paired({"x": "Σ", "y": "Σ"}, {}, truth, [{"ids": ["x"]}, {"ids": ["y"]}], n_boot=50)
        self.assertEqual(r["diff"], 1.0)

    def test_decode_uses_prior_and_skips_unread(self):
        lines_ = [{"unit": "u", "segment": "s", "ids": ["a", "b"], "index": [0, 1]}]
        dec = S.decode({"a": onehot(0).tolist()}, np.full(24, -np.log(24)), lines_, ToyLM())
        self.assertEqual(list(dec), ["a"])
        self.assertEqual(dec["a"]["letter"], "Α")

    def test_empirical_prior_is_the_mean_prediction(self):
        lp = {"a": onehot(0).tolist(), "b": onehot(1).tolist(), "c": onehot(1).tolist()}
        pr = S.empirical_prior(lp, ["a", "b", "c", "zz"])
        self.assertAlmostEqual(float(np.exp(pr).sum()), 1.0, places=9)
        want = (np.exp(onehot(0)) + 2 * np.exp(onehot(1))) / 3
        np.testing.assert_allclose(np.exp(pr), want, atol=1e-12)
        self.assertGreater(pr[1], pr[0])
        np.testing.assert_allclose(S.empirical_prior({}, ["a"]), np.full(24, -np.log(24)))

    def test_lm_text_spelling(self):
        self.assertEqual(S.lm_text("ΑΣ?ΒΣ"), "ΑϹΒϹ")

    def test_posterior_ranks_weak_below_strong_with_gaps(self):
        lm = S.UnigramLM(np.zeros(24))
        emit = [onehot(0, 6.0), onehot(1, 0.8), onehot(2, 6.0)]
        letters, p = S.decode_line(emit, [0, 2, 5], lm)
        self.assertEqual(letters, ["Α", "Β", "Γ"])
        self.assertGreater(p[0], 0.9)
        self.assertLess(p[1], 0.5)
        self.assertGreater(p[0], p[1])

    def _tiny_model(self):
        from kit import knlm
        text = "ΚΑΙΤΟΝΘΕΟΝ" * 50
        o = 4
        seq = np.concatenate([np.full(o - 1, knlm.B, np.int8),
                              np.fromiter((knlm.IDX[c] for c in text), np.int8, len(text)),
                              np.full(1, knlm.B, np.int8)])
        return knlm.KNModel(o).fit_sequences([seq])

    def test_open_start_differs_from_document_start(self):
        m = self._tiny_model()
        from kit.greeklm import KNModelLM
        doc = KNModelLM(m).next_logprobs([""])[0]
        open_ = S.OpenLM(m).next_logprobs([""])[0]
        k = S.LM_ALPHABET.index("Κ")
        self.assertGreater(doc[k], open_[k])          # the document always starts with K; an open start does not
        self.assertAlmostEqual(float(np.exp(open_).sum()), 1.0, places=6)
        uni = S.UnigramLM.from_lm(KNModelLM(m)).lp
        np.testing.assert_allclose(uni, open_, atol=1e-9)
        after = S.OpenLM(m).next_logprobs(["ΚΑΙ"])[0]
        self.assertEqual(int(np.argmax(after)), S.LM_ALPHABET.index("Τ"))

    def test_c3_bits_counts_only_known_context(self):
        m = self._tiny_model()
        lm = S.OpenLM(m)
        bits, n = S.c3_bits(["ΚΑΙΤΟΝΘΕΟΝΚΑΙ?ΤΟΝ"], lm, need=3)
        self.assertEqual(n, 10)                         # 13 letters before the '?', 3 of them context; 'ΤΟΝ' too short
        self.assertLess(bits, 1.0)                      # the model saw this text
        self.assertEqual(S.c3_bits(["ΚΑ"], lm, need=3), (None, 0))


if __name__ == "__main__":
    unittest.main()
