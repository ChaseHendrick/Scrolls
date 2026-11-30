import contextlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from kit import cli

try:
    import numpy as np
    from kit import greeklm
except ImportError:  # the core kit is standard library only
    np = greeklm = None

TEXT = "ΚΑΙΤΟΝΘΕΟΝΚΑΙΤΟΥϹΘΕΟΥϹΚΑΙΤΗΝΑΡΕΤΗΝ" * 30

TEI = """<TEI><teiHeader><title>header text must not count</title></teiHeader>
<text><body><div><p>καὶ τὸν θεὸν <note>ignore this</note> καὶ τοὺς θεούς, ἀρετή.</p></div></body></text></TEI>"""


@unittest.skipIf(np is None, "numpy not installed")
class GreekLMTest(unittest.TestCase):
    def test_clean_text(self):
        self.assertEqual(greeklm.clean_text("Καὶ τοὺς θεούς, ἀρετή."), "ΚΑΙΤΟΥϹΘΕΟΥϹΑΡΕΤΗ")
        self.assertEqual(greeklm.clean_text("abc 123"), "")

    def test_tei_drops_header_and_notes(self):
        t = greeklm.clean_text(greeklm.tei_text(TEI))
        self.assertEqual(t, "ΚΑΙΤΟΝΘΕΟΝΚΑΙΤΟΥϹΘΕΟΥϹΑΡΕΤΗ")

    def test_distribution_sums_to_one_in_every_context(self):
        lm = greeklm.KNLetterLM(order=4).fit([TEXT])
        for prefix in ("", "Κ", "ΚΑΙ", "ΞΨΩ", "ΘΕΟΥ"):
            self.assertAlmostEqual(float(np.exp(lm.logp_next(prefix)).sum()), 1.0, places=6)
            self.assertTrue(np.all(np.exp(lm.logp_next(prefix)) > 0))

    def test_learns_and_beats_uniform(self):
        lm = greeklm.KNLetterLM(order=5).fit([TEXT])
        self.assertLess(lm.bits_per_letter("ΚΑΙΤΟΝΘΕΟΝ"), 1.0)
        self.assertGreater(lm.bits_per_letter("ΨΞΖΨΞΖΨΞΖ"), math.log2(24) - 1)
        p = np.exp(lm.logp_next("ΚΑ"))
        self.assertEqual(greeklm.ALPHABET[int(p.argmax())], "Ι")

    def test_save_load_round_trip(self):
        lm = greeklm.KNLetterLM(order=4).fit([TEXT])
        with tempfile.TemporaryDirectory() as d:
            lm.save(Path(d) / "lm.npz")
            lm2 = greeklm.KNLetterLM.load(Path(d) / "lm.npz")
        for prefix in ("", "ΚΑ", "ΘΕΟ"):
            self.assertTrue(np.allclose(lm.logp_next(prefix), lm2.logp_next(prefix), atol=1e-6))

    def test_save_keeps_the_exact_path_and_makes_its_folder(self):
        lm = greeklm.KNLetterLM(order=3).fit([TEXT])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "new" / "sub" / "greek3"            # no .npz suffix, folder missing
            lm.save(out)
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["greek3"])
            lm2 = greeklm.KNLetterLM.load(out)
            self.assertAlmostEqual(lm.score("ΚΑΙΤΟΝ"), lm2.score("ΚΑΙΤΟΝ"), places=5)

    def test_cli_build_and_score(self):
        with tempfile.TemporaryDirectory() as d:
            tei = Path(d) / "t.xml"
            tei.write_text(TEI.replace("<p>", "<p>" + "καὶ τὸν θεὸν " * 200), encoding="utf-8")
            out = Path(d) / "lm.npz"
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(cli.main(["greeklm", "build", str(out), str(tei), "--order", "3"]), 0)
            self.assertGreater(json.loads(buf.getvalue())["train_letters"], 1000)
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(cli.main(["greeklm", "score", str(out), "καὶ", "τὸν", "θεόν"]), 0)
            res = json.loads(buf.getvalue())
            self.assertEqual(res["letters"], "ΚΑΙΤΟΝΘΕΟΝ")
            self.assertLess(res["bits_per_letter"], 2.0)


@unittest.skipIf(np is None, "numpy not installed")
class BackendTest(unittest.TestCase):
    """The swappable backends: either kind of model file by path or by name, picked by name or
    KIT_STAGE_LANGMODEL, none by default."""

    def _files(self, d):
        from kit import knlm
        a = Path(d) / "perseus2-kn5.npz"
        greeklm.KNLetterLM(order=4).fit([TEXT]).save(a)
        b = Path(d) / "socratos-kn.npz"
        knlm.KNModel(5).fit_texts([TEXT]).save(b)
        return a, b

    def test_load_tells_the_kinds_apart_and_both_answer_the_same_interface(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self._files(d)
            la, lb = greeklm.load(a), greeklm.load(b)
            self.assertEqual((la.kind, lb.kind), ("kn-letter", "kn-modified"))
            self.assertIsNone(la.backend)
            for lm in (la, lb):
                p = np.exp(lm.logp_next("ΚΑ"))
                self.assertEqual(p.shape, (24,))
                self.assertAlmostEqual(float(p.sum()), 1.0, places=6)
                self.assertEqual(greeklm.ALPHABET[int(p.argmax())], "Ι")
                self.assertLess(lm.bits_per_letter("ΚΑΙΤΟΝΘΕΟΝ"), 2.0)
            self.assertEqual(len(greeklm.describe(lb)["sha256"]), 64)

    def test_names_resolve_in_the_model_folder(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d)
            env = {greeklm.LM_DIR_ENV: d}
            lm = greeklm.load("socratos-kn", env)
            self.assertEqual((lm.backend, lm.kind), ("socratos-kn", "kn-modified"))
            self.assertEqual(greeklm.load("perseus2-kn5", env).kind, "kn-letter")
            with self.assertRaises(FileNotFoundError) as e:
                greeklm.load("socratos-kn", {greeklm.LM_DIR_ENV: str(Path(d) / "empty")})
            self.assertIn("socratoslm build", str(e.exception))
            with self.assertRaises(FileNotFoundError):
                greeklm.load("no-such-backend", env)

    def test_pick_is_none_by_default_and_follows_the_name_then_the_environment(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d)
            self.assertEqual(greeklm.pick(None, {}), (None, None))
            env = {greeklm.LM_DIR_ENV: d, "KIT_STAGE_LANGMODEL": "socratos-kn"}
            lm, how = greeklm.pick(None, env)
            self.assertEqual((lm.backend, how), ("socratos-kn", "KIT_STAGE_LANGMODEL"))
            lm, how = greeklm.pick("perseus2-kn5", env)
            self.assertEqual((lm.backend, how), ("perseus2-kn5", "named"))

    def test_the_reader_beam_takes_either_model(self):
        from kit import letterread
        with tempfile.TemporaryDirectory() as d:
            a, b = self._files(d)
            lp = np.log(np.full((6, 25), 1 / 25))       # a flat read: the model alone decides
            for path in (a, b):
                s, _ = letterread.ctc_beam(lp, greeklm.ALPHABET, greeklm.load(path), 1.0, beam=8)
                self.assertIsInstance(s, str)


if __name__ == "__main__":
    unittest.main()
