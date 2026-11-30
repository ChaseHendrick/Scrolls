"""kit socratoslm: the Socratos corpus reader, the committed exclusion plan, the contamination audit, the training
text with shared runs cut out, the model build, and the dev scores, on a small synthetic release."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from kit import greeklm, socratoslm
except ImportError:  # the core kit is standard library only
    np = greeklm = socratoslm = None

PROSE = "καὶ τὸν θεὸν ἐτίμων οἱ πολῖται, τὴν δὲ ἀρετὴν ἐπῄνουν. "
OTHER = "ὁ δὲ στρατηγὸς ἔλεγεν ὅτι οἱ στρατιῶται μένουσιν. "
QUOTE = "ΜΗΔΕΙϹΑΓΕΩΜΕΤΡΗΤΟϹΕΙϹΙΤΩΜΟΥΤΗΝϹΤΕΓΗΝ"     # 37 letters shared by a training work and a reference


def _release(d, works):
    """A greek/ folder: works.tsv and passages.tsv from {work: (author, title, [passages])}."""
    g = Path(d) / "greek"
    g.mkdir()
    w = ["work\tauthor\ttitle\tnative_title\tkind"]
    p = ["work\tref\tbook\tchapter\ttext"]
    for k, (author, title, passages) in works.items():
        w.append(f"{k}\t{author}\t{title}\t\tsection")
        for i, t in enumerate(passages):
            p.append(f"{k}\t{i + 1}\t1\t1\t{t}")
    (g / "works.tsv").write_text("\n".join(w) + "\n", encoding="utf-8")
    (g / "passages.tsv").write_text("\n".join(p) + "\n", encoding="utf-8")
    return g


def _plan(**over):
    plan = {"schema": "socratos-exclude/1",
            "rules": {"herculaneum_authors": ["Philodemus", "Epicurus"], "title_words": ["Epicur"]},
            "exclude": {}, "tune": {}, "dev": {},
            "scoring": {"named_dev": [], "max_letters_per_work": 4000, "max_letters_named": 4000},
            "references": {"globs": ["refs/*.json"], "refuse_paths_with": ["seal"], "shingle": 24, "min_hits": 3,
                           "excise_pad": 4, "work_limit_letters": 1000}}
    plan.update(over)
    return plan


@unittest.skipIf(np is None, "numpy not installed")
class CorpusTest(unittest.TestCase):
    def test_reads_works_and_cleans_letters_in_order(self):
        with tempfile.TemporaryDirectory() as d:
            g = _release(d, {"a": ("Xenophon", "Anabasis", ["Καὶ τοὺς θεούς,", "ἀρετή."])})
            self.assertEqual(socratoslm.read_works(g)["a"]["author"], "Xenophon")
            self.assertEqual(socratoslm.read_letters(g)["a"], "ΚΑΙΤΟΥϹΘΕΟΥϹΑΡΕΤΗ")

    def test_missing_files_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(socratoslm.SocratosError):
                socratoslm.read_works(d)

    def test_a_work_listed_under_two_roles_is_an_error(self):
        with self.assertRaises(socratoslm.SocratosError):
            socratoslm.roles(_plan(exclude={"a": "x"}, dev={"a": "y"}))

    def test_reserve_is_reproducible_and_skips_excluded(self):
        ids = [f"w{i}" for i in range(200)]
        a = socratoslm.reserve(ids, {"w1"}, "s:", 0.2)
        self.assertEqual(a, socratoslm.reserve(ids, {"w1"}, "s:", 0.2))
        self.assertNotIn("w1", a)
        self.assertTrue(10 < len(a) < 70)


@unittest.skipIf(np is None, "numpy not installed")
class AuditTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        root = Path(self.d.name)
        self.root = root
        self.g = _release(root, {
            "phil": ("Philodemus", "On Music", ["ἡ μουσικὴ οὐδὲν πρὸς ψυχὴν ποιεῖ. " * 5]),
            "plut": ("Plutarch", "Non posse suaviter vivi secundum Epicurum", [OTHER * 5]),
            "train": ("Plato", "Republic", [PROSE * 20, QUOTE]),
            "dev": ("Xenophon", "Anabasis", [OTHER * 20]),
        })
        (root / "refs").mkdir()
        (root / "refs" / "eval.json").write_text(json.dumps({"items": [{"text": "λλλ" + QUOTE.lower() + "λλλ"}]}),
                                                 encoding="utf-8")
        (root / "refs" / "sealed.json").write_text(json.dumps({"t": PROSE * 3}), encoding="utf-8")

    def tearDown(self):
        self.d.cleanup()

    def test_rules_must_exclude_herculaneum_authors_and_titles(self):
        rep = socratoslm.audit(self.g, _plan(dev={"dev": "x"}), self.root)
        text = "\n".join(rep["problems"])
        self.assertIn("phil", text)
        self.assertIn("plut", text)
        rep = socratoslm.audit(self.g, _plan(exclude={"phil": "a", "plut": "b"}, dev={"dev": "x"}), self.root)
        self.assertEqual(rep["problems"], [])

    def test_overlap_is_found_and_sealed_files_are_never_read(self):
        rep = socratoslm.audit(self.g, _plan(exclude={"phil": "a", "plut": "b"}, dev={"dev": "x"}), self.root)
        self.assertEqual(rep["reference_files"], ["refs/eval.json"])
        row = {r["work"]: r for r in rep["rows"]}["train"]
        self.assertEqual(row["overlap"]["refs/eval.json"]["letters"], len(QUOTE))
        self.assertEqual(row["role"], "train")

    def test_a_large_overlap_must_be_excluded_not_cut(self):
        plan = _plan(exclude={"phil": "a", "plut": "b"}, dev={"dev": "x"})
        plan["references"]["work_limit_letters"] = 10
        rep = socratoslm.audit(self.g, plan, self.root)
        self.assertTrue(any("train" in p and "exclude it" in p for p in rep["problems"]))

    def test_listed_work_missing_from_the_release_is_a_problem(self):
        rep = socratoslm.audit(self.g, _plan(exclude={"phil": "a", "plut": "b", "gone": "c"}), self.root)
        self.assertTrue(any(p.startswith("gone:") for p in rep["problems"]))

    def test_training_text_cuts_shared_runs_and_keeps_held_works_out(self):
        plan = _plan(exclude={"phil": "a", "plut": "b"}, dev={"dev": "x"})
        texts, stats = socratoslm.training_text(self.g, plan, self.root)
        joined = "|".join(texts)
        self.assertNotIn(QUOTE[:24], joined)                  # the reference quotation is cut out
        self.assertNotIn(greeklm.clean_text(OTHER)[:24], joined)   # nothing of the dev work
        self.assertGreater(stats["excised_letters"], 0)
        self.assertEqual(stats["train_works"], 1)

    def test_build_load_and_score(self):
        plan = _plan(exclude={"phil": "a", "plut": "b"}, dev={"dev": "x"})
        out = self.root / "m.npz"
        res = socratoslm.build(self.g, out, order=4, plan=plan, root=self.root)
        self.assertGreater(res["train_letters"], 0)
        lm = greeklm.load(out)
        self.assertEqual(lm.kind, "kn-modified")
        self.assertEqual(lm.order, 4)
        for prefix in ("", "ΚΑΙ", "ΘΕΟ"):
            self.assertAlmostEqual(float(np.exp(lm.logp_next(prefix)).sum()), 1.0, places=6)
        batched = lm.next_logprobs(["ΚΑΙ", "ΘΕΟ"])
        self.assertTrue(np.allclose(batched[1], lm.logp_next("ΘΕΟ")))
        self.assertEqual(greeklm.ALPHABET[int(lm.logp_next("ΚΑ").argmax())], "Ι")
        res = socratoslm.evaluate(self.g, {"s": lm}, "dev", plan)
        row = res["sets"]["dev-works"]["models"]["s"]
        self.assertGreater(row["letters"], 0)
        self.assertLessEqual(row["top1"], row["top3"])
        self.assertIn("gap1", row)


@unittest.skipIf(np is None, "numpy not installed")
class ScoreTest(unittest.TestCase):
    def test_scores_and_gap_fill_on_a_learned_text(self):
        text = greeklm.clean_text(PROSE) * 40
        lm = greeklm.KNLetterLM(order=5).fit([text])
        s = socratoslm.text_scores(lm, [text[:600]])
        self.assertLess(s["bits_per_letter"], 1.0)
        self.assertGreater(s["top1"], 0.8)
        left, right = text[100:124], text[125:149]
        self.assertEqual(socratoslm.fill(lm, left, 1, right), text[124])
        items = socratoslm.gap_items([text], np.random.default_rng(0), lengths=(1, 2), per_len=5)
        self.assertEqual(len(items), 10)
        g = socratoslm.gap_scores(lm, items)
        self.assertGreater(g["gap_letter_acc"], 0.8)

    def test_run_hashes_match_equal_runs_only(self):
        h = socratoslm.run_hashes("ΑΒΓΔΑΒΓΔ", 4)
        self.assertEqual(h[0], h[4])
        self.assertNotEqual(h[0], h[1])
        self.assertEqual(len(socratoslm.run_hashes("ΑΒ", 4)), 0)

    def test_blocks_are_whole_and_evenly_spaced(self):
        t = "Α" * 10_000
        b = socratoslm.blocks(t, 4000, block=2000)
        self.assertEqual([len(x) for x in b], [2000, 2000])


@unittest.skipIf(np is None, "numpy not installed")
class CommittedPlanTest(unittest.TestCase):
    def test_the_committed_plan_is_consistent(self):
        plan = socratoslm.load_plan()
        r = socratoslm.roles(plan)
        for w in ("tlg0004.tlg001", "il", "od", "tlg0093.tlg009", "tlg0007.tlg139", "tlg0007.tlg140"):
            self.assertEqual(r.get(w), "exclude", w)
        for w in plan["scoring"]["named_dev"]:
            self.assertEqual(r.get(w), "dev", w)
        self.assertNotIn("tlg0059.tlg030", r)           # the current model's training text is never scored
        self.assertIn("Philodemus", plan["rules"]["herculaneum_authors"])
        self.assertTrue(all(plan["exclude"].values()))
        refuse = plan["references"]["refuse_paths_with"]
        self.assertIn("seal", refuse)
        for p in socratoslm.reference_files(plan):
            self.assertFalse(any(s in str(p).lower() for s in refuse), p)

    def test_cli_works_needs_the_release(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(socratoslm.main(["works", "/nonexistent-socratos"]), 2)
        self.assertIn("missing", err.getvalue())


if __name__ == "__main__":
    unittest.main()
