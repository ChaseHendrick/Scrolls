import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit import ink3dreserve as r  # noqa: E402

B1447 = "20250521151220"     # PHerc1447's listed volume, 8.64 um, z 24,297: reserved from z 16,198
U = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc1447/volumes/" \
    "20250521151220-8.640um-1.2m-116keV-masked.zarr"


def box(z0, z1):
    return ((z0, z1), (0, 256), (0, 256))


class BundledListTest(unittest.TestCase):
    def test_bundled_list_has_the_13_scrolls_and_the_rule(self):
        doc = r.load()
        self.assertEqual(sorted(x["scroll"] for x in doc["scrolls"]), sorted(r.LISTED))
        for row in doc["scrolls"]:
            z = row["shape_zyx"][0]
            self.assertEqual(row["reserved_z"], [(2 * z) // 3, z])
            self.assertEqual(doc["index"][row["volume"]]["sample"], row["scroll"])

    def test_boundary_and_margin(self):
        z0 = r.reserved_z0(24297)
        self.assertEqual(z0, 16198)
        mv = r.margin_vox(8.64)
        self.assertEqual(mv, 348)        # ceil(3000 / 8.64)
        self.assertEqual(r.check(B1447, box(z0 - mv - 256, z0 - mv))["verdict"], r.OK)
        self.assertEqual(r.check(B1447, box(z0 - mv - 255, z0 - mv + 1))["verdict"], r.MARGIN)
        self.assertEqual(r.check(B1447, box(z0 - 256, z0))["verdict"], r.MARGIN)
        self.assertEqual(r.check(B1447, box(z0 - 255, z0 + 1))["verdict"], r.REFUSED)
        # the bare rule: no margin
        self.assertEqual(r.check(B1447, box(z0 - 256, z0), margin_mm=0)["verdict"], r.OK)
        self.assertEqual(r.check(B1447, box(z0 - 255, z0 + 1), margin_mm=0)["verdict"], r.REFUSED)

    def test_other_scans_of_a_reserved_scroll_are_reserved_whole(self):
        v = r.check("20260319130212", box(0, 10))           # PHerc1203's 2.403 um volume
        self.assertEqual(v["verdict"], r.REFUSED)
        self.assertIn("reserved whole", v["reason"])

    def test_scan_or_segment_id_of_a_reserved_scroll_is_refused(self):
        scan = r.load()["scrolls"][-2]["scan"]               # PHerc1447's scan id
        self.assertEqual(r.check(scan, box(0, 10))["verdict"], r.REFUSED)

    def test_unknown_store_is_never_ok(self):
        for v in ("hf://buckets/someone/stage/a.zarr", "/data/copy.zarr", "s3://bucket/x.zarr", "", "PHerc0172"):
            self.assertEqual(r.check(v, box(0, 10), scroll="PHerc0172")["verdict"], r.UNKNOWN, v)

    def test_scroll_label_is_checked_not_trusted(self):
        for name in ("PHerc0172", "PHerc_1447x", "0306B"):
            self.assertEqual(r.check(B1447, box(0, 10), scroll=name)["verdict"], r.REFUSED, name)
        for name in ("PHerc1447", "pherc1447", "PHerc_1447", "PHerc. 1447", "P.Herc. 1447", "1447"):
            self.assertEqual(r.norm_scroll(name), "PHerc1447", name)
            self.assertNotEqual(r.check(B1447, box(0, 10), scroll=name)["verdict"], r.REFUSED, name)

    def test_level_from_the_store_path(self):
        z0 = 16198
        for v in (U + "/2", U + "/s2", "20250521151220-L2.zarr", "20250521151220_level2.zarr"):
            self.assertEqual(r.level_of(v), 2, v)
            self.assertEqual(r.check(v, box(4500, 4564))["verdict"], r.REFUSED, v)    # level-0 z 18,000
        self.assertEqual(r.check(U + "/2", box(4500, 4564), level=0)["verdict"], r.REFUSED)   # disagree
        self.assertEqual(r.check(U + "/0", box(z0 - 2000, z0 - 1900))["verdict"], r.OK)
        # a voxel size that does not match the level is refused
        self.assertEqual(r.check(B1447, box(4000, 4064), voxel_um=8.64)["verdict"], r.OK)
        self.assertEqual(r.check(B1447, box(4000, 4064), voxel_um=34.56)["verdict"], r.REFUSED)
        self.assertEqual(r.check(B1447, box(1000, 1064), level=2, voxel_um=34.56)["verdict"], r.OK)

    def test_two_samples_in_one_name_are_refused(self):
        v = r.check(f"{B1447}/vs/20250521125136", box(0, 10))
        self.assertEqual(v["verdict"], r.REFUSED)

    def test_other_scroll_is_ok(self):
        v = r.check("20250521125136-8.640um-1.2m-116keV-masked.zarr", box(0, 10))     # PHerc0009B
        self.assertEqual((v["verdict"], v["sample"]), (r.OK, "PHerc0009B"))

    def test_manifest_and_exit_codes(self):
        man = {"crops": [{"volume": B1447, "z": [0, 256], "y": [0, 256], "x": [0, 256]},
                         {"volume": B1447, "z": [16100, 16356], "y": [0, 256], "x": [0, 256]},
                         {"volume": "hf://x/y.zarr", "z": [0, 1], "y": [0, 1], "x": [0, 1]},
                         {"volume": B1447, "z": [5, 5], "y": [0, 1], "x": [0, 1]}]}
        res = r.check_manifest(man)
        self.assertEqual([v["verdict"] for v in res], [r.OK, r.REFUSED, r.UNKNOWN, r.UNKNOWN])
        self.assertEqual(r.exit_code(res[:1]), 0)
        self.assertEqual(r.exit_code(res[:2]), 1)
        self.assertEqual(r.exit_code(res), 2)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.json"
            p.write_text(json.dumps(man))
            self.assertEqual(r.main(["check-manifest", str(p)]), 2)
            self.assertEqual(r.main(["check", "--volume", B1447, "--box", "0-256,0-256,0-256"]), 0)
            self.assertEqual(r.main(["check", "--volume", B1447, "--box", "20000-20256,0-256,0-256"]), 1)


class BuildTest(unittest.TestCase):
    def meta(self):
        vol = lambda z, um, scan: {"scan_id": scan, "long_id": "x", "properties": {"shape": [z, 10, 10],  # noqa
                                                                                    "pixel_size_um": um}}
        samples = {s: {"volumes": {v: vol(300, 9.362, "9" * 14)}, "scans": {}, "segments": {}}
                   for s, v in r.LISTED.items()}
        for i, s in enumerate(samples):
            samples[s]["volumes"][r.LISTED[s]]["scan_id"] = f"2024{i:010d}"
            samples[s]["scans"] = {f"2024{i:010d}": {}}
        samples["PHerc1447"]["volumes"]["20990101000000"] = vol(50, 2.4, "20240000000099")
        samples["PHerc1447P2"] = {"volumes": {"20990101000001": vol(50, 2.4, "x")}, "scans": {}, "segments": {}}
        samples["PHerc0009B"] = {"volumes": {"20250521125136": vol(900, 8.64, "x")}, "scans": {},
                                 "segments": {"20250919125754": {}}}
        return {"samples": samples}

    def test_build_reserves_other_volumes_and_family_samples(self):
        doc = r.build(self.meta(), read="2026-12-01")
        row = [x for x in doc["scrolls"] if x["scroll"] == "PHerc1447"][0]
        self.assertEqual(row["reserved_z"], [200, 300])
        self.assertEqual(sorted(o["volume"] for o in row["other_volumes"]), ["20990101000000", "20990101000001"])
        self.assertEqual(r.check("20990101000001", box(0, 1), doc=doc)["verdict"], r.REFUSED)
        self.assertEqual(r.check("20250521125136", box(0, 1), doc=doc)["verdict"], r.OK)
        self.assertEqual(r.check("20250919125754", box(0, 1), doc=doc)["verdict"], r.UNKNOWN)   # a segment id

    def test_build_refuses_a_missing_listed_volume(self):
        m = self.meta()
        del m["samples"]["PHerc0125"]
        with self.assertRaises(r.ReserveError):
            r.build(m)


if __name__ == "__main__":
    unittest.main()
