"""kit.simfarm ablate: matched variants of one spec, each with one scrollsim2 stage switched off. A variant has the
same items, seeds and draws as the full dataset and differs only in what its stage controls (noise off: labels and
truth identical, only the CT changes); the manifest records the stage and the card describes each variant."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

from kit import simfarm as sf

SPEC = {"name": "abl", "kind": "patches", "items": 2, "seed": 5, "format": "npz",
        "set": {"shape": [48, 176, 176], "noise": 4.0, "rings": 1.0},
        "vary": {"pitch": {"uniform": [12, 15]}, "noise": {"uniform": [3, 6]}},
        "patch": {"size": 16, "per_item": 2, "truth": ["contact", "uvw"]}}


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class SpecTest(unittest.TestCase):
    def test_stages_are_scrollsim2_parameters(self):
        from kit import scrollsim2 as s2
        for st, over in sf.STAGES.items():
            self.assertIn(st, sf.STAGE_NOTES)
            for k in over:
                self.assertIn(k, s2.DEFAULTS, f"{st}: {k}")
            for preset in ("", "folded"):                        # every stage leaves valid parameters
                sf.load_spec(dict(SPEC, preset=preset, off=[st], set={"shape": [48, 256, 256]}))

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            for off, msg in (("", "at least one stage"), ("nope", "unknown stage nope"),
                             ("noise,noise", "named twice")):
                with self.assertRaises(sf.FarmError) as e:
                    sf.ablate(SPEC, Path(d) / "x", off)
                self.assertIn(msg, str(e.exception))
            with self.assertRaises(sf.FarmError) as e:
                sf.load_spec(dict(SPEC, off=["nope"]))
            self.assertIn("off lists stages from", str(e.exception))
            with self.assertRaises(sf.FarmError) as e:
                sf.ablate(dict(SPEC, off=["noise"]), Path(d) / "y", "blur")
            self.assertIn("ablate starts from a full spec", str(e.exception))
            tiles = {"kind": "hardcases", "items": 1, "format": "npz"}
            with self.assertRaises(sf.FarmError) as e:
                sf.ablate(tiles, Path(d) / "z", "noise")
            self.assertIn("hardcases kind draws its own layouts", str(e.exception))

    def test_off_default_keeps_the_hash(self):
        s = sf.load_spec(SPEC)
        self.assertEqual(s["off"], [])
        old = {k: v for k, v in s.items() if k != "off"}
        self.assertEqual(sf.spec_sha(s), sf.spec_sha(old))        # a manifest planned before `off` keeps its hash

    def test_draws_matched(self):
        full = sf.load_spec(SPEC)
        off = sf.load_spec(dict(SPEC, off=["noise", "blur"]))
        for i in range(3):
            a, b = sf.draw(full, i), sf.draw(off, i)
            self.assertEqual(a["seed"], b["seed"])
            self.assertEqual(a["pitch"], b["pitch"])
            self.assertGreater(a["noise"], 0)
            self.assertEqual((b["noise"], b["nps"], b["blur"]), (0.0, [], 0.0))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class AblateRunTest(unittest.TestCase):
    def test_noise_off_changes_only_the_ct(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "abl"
            r = sf.ablate(SPEC, out, "noise,crush")
            self.assertEqual([v["group"] for v in r["variants"]], ["full", "off-noise", "off-crush"])
            self.assertEqual(sf.group_names(out), ["full", "off-noise", "off-crush"])
            man = sf.load_manifest(sf.group_dir(out, "off-noise"))
            self.assertEqual(man["spec"]["off"], ["noise"])
            self.assertEqual(man["items"][0]["over"]["noise"], 0.0)
            res = sf.run(out, workers=1, progress=None)
            self.assertTrue(res["complete"])
            full = sf.Patches(sf.group_dir(out, "full"))
            quiet = sf.Patches(sf.group_dir(out, "off-noise"))
            flat = sf.Patches(sf.group_dir(out, "off-crush"))
            self.assertEqual(len(full), len(quiet))
            for i in range(len(full)):
                a, b = full[i], quiet[i]
                for k in ("labels", "contact", "u", "v", "w"):
                    np.testing.assert_array_equal(a[k], b[k], err_msg=k)
                self.assertFalse(np.array_equal(a["ct"], b["ct"]))
                # a noise-free CT is smoother: its neighbor differences are smaller
                self.assertLess(np.abs(np.diff(b["ct"].astype(float), axis=2)).mean(),
                                np.abs(np.diff(a["ct"].astype(float), axis=2)).mean())
            self.assertFalse(all(np.array_equal(full[i]["labels"], flat[i]["labels"]) for i in range(len(full))))
            sf.index(out)
            card = (out / "README.md").read_text()
            self.assertIn("| off-noise |", card)
            self.assertIn("no noise (white and banded)", card)
            sub = (sf.group_dir(out, "off-crush") / "README.md").read_text()
            self.assertIn("Ablation variant, switched off: crush", sub)
            self.assertNotIn("Ablation variant", (sf.group_dir(out, "full") / "README.md").read_text())

    def test_cli(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            spec = Path(d) / "s.json"
            spec.write_text(json.dumps(SPEC))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(sf.main(["ablate", str(spec), str(Path(d) / "o"), "--off", "noise"]), 0)
            self.assertEqual(json.loads(buf.getvalue())["tool"], "kit.simfarm ablate")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(sf.main(["ablate", str(spec), str(Path(d) / "p"), "--off", "nope"]), 2)
            self.assertIn("unknown stage nope", err.getvalue())


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class CtOnlyStagesTest(unittest.TestCase):
    def test_each_ct_stage_changes_only_the_ct(self):
        # every stage that acts on the scan model alone: switched off over a base where it is on, the labels and
        # the contact, u, v, w truth are identical and the CT differs
        from kit import scrollsim2 as s2
        base = {"shape": [24, 160, 160], "seed": 9, "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "noise": 3.0, "blur": 0.9,
                "bias": 0.08, "rings": 1.0, "edge": 0.3, "cupping": 0.3, "slab_z": 8, "slab_gain": 0.05,
                "phase_mm": 220.0, "db_object": 2000.0, "nps": [1.0, 2.0, 1.5, 1.0, 0.5, 0.3, 0.2], "quant": 1,
                "quant_dither": 0.5}
        box = (4, 20, 24, 104, 24, 104)
        ref = s2.Scroll2(s2.params(dict(base)))
        ct0, lab0, _ = ref.scan_block(*box)
        tr0 = ref.truth_block(*box, kinds=("contact", "uvw"))
        ct_only = ("phase", "blur", "edge", "noise", "cupping", "rings", "slabs", "bias", "quantization")
        self.assertTrue(set(ct_only) <= set(sf.STAGES))
        for st in ct_only:
            sc = s2.Scroll2(s2.params(dict(base, **sf.STAGES[st])))
            ct, lab, _ = sc.scan_block(*box)
            self.assertTrue(np.array_equal(lab, lab0), st)
            tr = sc.truth_block(*box, kinds=("contact", "uvw"))
            for k, v in tr0.items():
                np.testing.assert_array_equal(tr[k], v, err_msg=f"{st}: {k}")
            self.assertFalse(np.array_equal(ct, ct0), st)
