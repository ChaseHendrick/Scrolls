import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAVE = importlib.util.find_spec("numpy") is not None
if HAVE:
    import numpy as np
    from kit import simink3dload as L


def fake_split(root, split="train", seeds=(50000, 50001), edge=32):
    """A made folder in kit.simink3d's layout, with ink on one plane of each crop."""
    root = Path(root)
    man = {"benchmark": "scrollsim-ink3d-v1", "split": split, "crops": {}}
    for k, s in enumerate(seeds):
        cid = f"r{k + 1:04d}" if split == "train" else f"t{k + 1:02d}"
        d = root / cid
        (d / "truth").mkdir(parents=True)
        ct = np.full((edge, edge, edge), 40, np.uint8)
        ct[edge // 2] = 200
        ink = np.zeros_like(ct)
        ink[edge // 2, 4:12, 4:12] = 1
        cls = np.where(ink > 0, 1, np.where(ct > 100, 4, 0)).astype(np.uint8)
        np.save(d / "ct.npy", ct)
        np.save(d / "truth" / "ink.npy", ink)
        np.save(d / "truth" / "labels.npy", (ct > 100).astype(np.uint16))
        np.save(d / "truth" / "classes.npy", cls)
        (d / "crop.json").write_text(json.dumps({"id": cid, "seed": s}))
        man["crops"][cid] = {"seed": s, "tier": "easy", "shape": [edge] * 3}
    (root / "manifest.json").write_text(json.dumps(man))
    return root


@unittest.skipUnless(HAVE, "needs numpy")
class LoadTest(unittest.TestCase):
    def test_open_and_patches(self):
        with tempfile.TemporaryDirectory() as t:
            fake_split(t)
            rows = L.open_split(t)
            self.assertEqual([r["id"] for r in rows], ["r0001", "r0002"])
            p = L.patches(t, 20, size=16, seed=3, ink_frac=1.0)
            self.assertEqual(p["ct"].shape, (20, 16, 16, 16))
            self.assertEqual(p["ct"].dtype, np.float32)
            self.assertLessEqual(float(p["ct"].max()), 1.0)
            self.assertTrue(all(p["ink"][i].any() for i in range(20)))      # every patch centred on ink holds ink
            q = L.patches(t, 20, size=16, seed=3, ink_frac=1.0)
            self.assertTrue(np.array_equal(p["ct"], q["ct"]))                # deterministic
            z = L.patches(t, 50, size=16, seed=4, ink_frac=0.0)
            self.assertLess(float(z["ink"].mean()), float(p["ink"].mean()))

    def test_test_split_refused_for_training(self):
        with tempfile.TemporaryDirectory() as t:
            fake_split(t, "test", seeds=(1001, 1002))
            with self.assertRaises(L.LoadError):
                L.patches(t, 2, size=16)
            self.assertEqual(L.patches(t, 2, size=16, allow_test=True)["ct"].shape[0], 2)
            self.assertEqual(L.main(["sample", t, "--n", "2", "--size", "16"]), 2)

    def test_wrong_seeds_and_missing_files(self):
        with tempfile.TemporaryDirectory() as t:
            fake_split(t, "test", seeds=(1001, 50000))
            with self.assertRaises(L.LoadError):
                L.open_split(t)
        with tempfile.TemporaryDirectory() as t:
            fake_split(t, "train", seeds=(1001,))
            with self.assertRaises(L.LoadError):
                L.open_split(t)
        with tempfile.TemporaryDirectory() as t:
            fake_split(t)
            (Path(t) / "r0001" / "truth" / "ink.npy").unlink()
            with self.assertRaises(L.LoadError):
                L.open_split(t)

    def test_stage_card_passes_the_dataset_card_check(self):
        from kit import simink3d
        with tempfile.TemporaryDirectory() as t:
            test = fake_split(Path(t) / "test", "test", seeds=(1001, 1002))
            train = fake_split(Path(t) / "train", "train", seeds=(50000, 50001))
            saved = simink3d.published_manifest
            simink3d.published_manifest = lambda: None      # the fake crops are not the published test set
            try:
                rec = L.stage(Path(t) / "ds", test, train, commit="abc1234", date="2026-12-01")
            finally:
                simink3d.published_manifest = saved
            self.assertEqual(rec["exit"], 0, rec)
            card = (Path(t) / "ds" / "README.md").read_text()
            self.assertIn("Synthetic data", card.split("\n\n")[2])
            self.assertIn("50000 to 50001", card)
            prov = json.loads((Path(t) / "ds" / "provenance.json").read_text())
            self.assertEqual(prov["spent"]["seeds"], ["1001-1009", "1101-1102", "50000-50001"])


if __name__ == "__main__":
    unittest.main()
