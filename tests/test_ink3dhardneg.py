import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAVE = all(importlib.util.find_spec(m) is not None for m in ("numpy", "tifffile"))
if HAVE:
    import numpy as np
    import tifffile
    from kit import ink3dhardneg as H

VOL_OK = "PHerc0009B/volumes/20250521125136-8.640um-1.2m-116keV-masked.zarr"
VOL_RESERVED = "PHerc1447/volumes/20250521151220-8.640um-1.2m-116keV-masked.zarr"


def make_case(root, cid, kind="negative", split="dev", cause="crack_gap", volume=VOL_OK, z=4000.0):
    """A flat 26 x 26 node surface at z, nodes 20 voxels apart from (x, y) = (1000, 2000); a 40 x 40 px mark in the
    middle of a 428 px crop. Render px = node * 20, node window starting at node (10, 10)."""
    d = Path(root) / cid
    (d / "surface.tifxyz").mkdir(parents=True)
    n = 26
    yy, xx = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    for c, a in (("x", 1000 + 20.0 * xx), ("y", 2000 + 20.0 * yy), ("z", np.full((n, n), z))):
        tifffile.imwrite(d / "surface.tifxyz" / f"{c}.tif", a.astype(np.float32))
    (d / "surface.tifxyz" / "meta.json").write_text(json.dumps({"format": "tifxyz", "scale": [0.05, 0.05]}))
    mark = np.zeros((428, 428), np.uint8)
    mark[194:234, 194:234] = 255
    tifffile.imwrite(d / "mark.tif", mark)
    tifffile.imwrite(d / "v3_f.tif", (mark // 2 + 10).astype(np.uint8))
    # crop render px (y, x) = (220, 220) in the full render: node window origin (10, 10) is render px (200, 200)
    case = {"id": cid, "kind": kind, "split": split, "scroll": volume.split("/")[0], "volume": volume,
            "voxel_um": 8.64, "side_of_case": "f",
            "surface": {"node_window_rc": [10, 10, 36, 36], "render_px_per_node": 20},
            "crop_render_px_yxhw": [220, 220, 428, 428],
            # mark centre: render (434, 434) -> node (21.7, 21.7) - (10, 10) -> x 1000 + 234, y 2000 + 234
            "mark_centre_xyz_voxel": [1234.0, 2234.0, z], "cause": {"code": cause}}
    (d / "case.json").write_text(json.dumps(case))
    return case


def pred_for(case, at_mark=True, edge=256):
    """A prediction over the case's box: a bright layer at the surface z, inside the mark (or a same-size patch
    away from it), plus a little noise."""
    rng = np.random.default_rng(0)
    p = rng.random((edge, edge, edge), dtype=np.float32) * 0.1
    x, y, z = (int(round(v)) for v in case["mark_centre_xyz_voxel"])
    o = [z - edge // 2, y - edge // 2, x - edge // 2]
    zc = int(case["mark_centre_xyz_voxel"][2]) - o[0]
    cy, cx = (y - o[1], x - o[2]) if at_mark else (y - o[1] - 80, x - o[2] - 80)
    p[zc - 1:zc + 2, cy - 18:cy + 18, cx - 18:cx + 18] = 1.0
    return p


@unittest.skipUnless(HAVE, "needs numpy and tifffile")
class HardNegTest(unittest.TestCase):
    def test_boxes_drop_set_aside_and_reserved(self):
        with tempfile.TemporaryDirectory() as t:
            make_case(t, "a_neg")
            make_case(t, "b_aside", kind="set_aside")
            make_case(t, "c_top", volume=VOL_RESERVED, z=20000.0)
            make_case(t, "d_low", volume=VOL_RESERVED, z=4000.0, kind="positive")
            kept, dropped = H.boxes(t)
            self.assertEqual(sorted(b["id"] for b in kept), ["a_neg", "d_low"])
            why = {d["id"]: d["why"] for d in dropped}
            self.assertIn("set aside", why["b_aside"])
            self.assertTrue(why["c_top"].startswith("REFUSED"))
            b = [b for b in kept if b["id"] == "a_neg"][0]
            self.assertEqual(b["origin"], [4000 - 128, 2234 - 128, 1234 - 128])

    def test_mark_auc_follows_the_prediction(self):
        with tempfile.TemporaryDirectory() as t:
            c = make_case(t, "a_neg")
            c["_dir"] = str(Path(t) / "a_neg")
            o = [4000 - 128, 2234 - 128, 1234 - 128]
            hit = H.mark_auc(pred_for(c, True), o, c)
            miss = H.mark_auc(pred_for(c, False), o, c)
            self.assertGreater(hit["mark_auc"], 0.9)
            self.assertLess(miss["mark_auc"], 0.6)
            self.assertGreater(hit["mark_px"], 1000)

    def test_score_summary_and_controls(self):
        with tempfile.TemporaryDirectory() as t:
            root, preds = Path(t) / "set", Path(t) / "preds"
            preds.mkdir()
            cases = [make_case(root, "n1"), make_case(root, "n2", cause="plain_papyrus"),
                     make_case(root, "p1", kind="positive", split="test")]
            np.save(preds / "n1.npy", pred_for(cases[0], True))      # fires on a look-alike
            np.save(preds / "n2.npy", pred_for(cases[1], False))     # quiet on a look-alike
            np.save(preds / "p1.npy", pred_for(cases[2], True))      # fires on text
            res = H.score(root, preds)
            s = res["summary"]["all"]
            self.assertEqual((s["negatives"], s["positives"]), (2, 1))
            self.assertEqual(s["false_alarm_rate"], 0.5)
            self.assertEqual(s["hit_rate"], 1.0)
            self.assertEqual(res["summary"]["by_cause"]["plain_papyrus"]["false_alarm_rate"], 0.0)
            # a missing prediction is unscored, never counted as quiet
            (preds / "n2.npy").unlink()
            self.assertEqual(H.score(root, preds)["summary"]["unscored"], ["n2"])
            # a wrong shape is refused
            np.save(preds / "n2.npy", np.zeros((10, 10, 10), np.float32))
            with self.assertRaises(H.HardNegError):
                H.score(root, preds)

    def test_baseline_reads_the_shipped_maps(self):
        with tempfile.TemporaryDirectory() as t:
            make_case(t, "n1")
            res = H.baseline(t)
            self.assertEqual(res["cases"][0]["mark_auc"], 1.0)

    def test_sums(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "hard-negatives-v1"
            make_case(root, "n1")
            import hashlib
            f = root / "n1" / "case.json"
            (Path(t) / "SHA256SUMS").write_text(
                f"{hashlib.sha256(f.read_bytes()).hexdigest()}  hard-negatives-v1/n1/case.json\n"
                + "0" * 64 + "  hard-negatives-v1.tar\n")
            self.assertEqual(H.check_sums(root), 1)
            f.write_text(f.read_text() + " ")
            with self.assertRaises(H.HardNegError):
                H.check_sums(root)


if __name__ == "__main__":
    unittest.main()
