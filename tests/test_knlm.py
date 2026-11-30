"""kit.knlm: the interpolated modified Kneser-Ney letter model behind socratos-kn."""
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from kit import knlm
except ImportError:  # the core kit is standard library only
    np = knlm = None

TEXT = "ΚΑΙΤΟΝΘΕΟΝ ΚΑΙ ΤΟΥϹ ΘΕΟΥϹ ΚΑΙ ΤΗΝ ΑΡΕΤΗΝ"


@unittest.skipIf(np is None, "numpy not installed")
class KNModelTest(unittest.TestCase):
    def setUp(self):
        self.m = knlm.KNModel(5).fit_texts([TEXT] * 20)

    def test_clean_and_encode(self):
        self.assertEqual(knlm.clean("Καὶ τοὺς θεούς, ἀρετή."), "ΚΑΙ ΤΟΥϹ ΘΕΟΥϹ ΑΡΕΤΗ")
        e = knlm.encode("καί", pad=2)
        self.assertEqual(e.tolist(), [knlm.B, knlm.B, knlm.IDX["Κ"], knlm.IDX["Α"], knlm.IDX["Ι"], knlm.B])

    def test_next_distributions_sum_to_one_and_learn_the_text(self):
        lp = self.m.next_logprobs(["", "ΚΑ", "ΘΕΟ", "ΧΨΩ"])
        self.assertEqual(lp.shape, (4, knlm.V))
        np.testing.assert_allclose(np.exp(lp).sum(1), 1.0, atol=1e-9)
        self.assertEqual(knlm.SYMBOLS[int(lp[1].argmax())], "Ι")

    def test_seq_logprobs_match_next_logprobs(self):
        seq = knlm.encode("ΚΑΙΤΟΝ", pad=4)
        lp = self.m.seq_logprobs(seq)
        hist = ""
        for i, ch in enumerate("ΚΑΙΤΟΝ"):
            want = self.m.next_logprobs([" " * 4 + hist])[0][knlm.IDX[ch]]
            self.assertAlmostEqual(float(lp[3 + i]), float(want), places=9)
            hist += ch

    def test_save_and_load_keep_every_probability(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.npz"
            self.m.save(p)
            m2 = knlm.KNModel.load(p)
        self.assertEqual((m2.order, m2.n_train), (self.m.order, self.m.n_train))
        h = ["", "ΚΑΙ", "ΤΗΝΑ"]
        np.testing.assert_allclose(m2.next_logprobs(h), self.m.next_logprobs(h), atol=1e-12)

    def test_order_is_checked(self):
        with self.assertRaises(ValueError):
            knlm.KNModel(0)
        with self.assertRaises(ValueError):
            knlm.KNModel(knlm.MAX_ORDER + 1)


if __name__ == "__main__":
    unittest.main()
