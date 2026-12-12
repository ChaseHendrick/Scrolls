"""Tests for kit.atlasqa: every QA flag can fire and stay quiet, tiers follow the flags, dates parse, first_seen is
carried forward, the representations catalog reads names only, and typed Parquet keeps its types."""

import tempfile
import unittest
from pathlib import Path

from kit import atlas
from kit import atlasqa as Q

CLEAN = {"id": "S/20250510172639/m", "segment": "20250510172639", "kind": "mesh", "voxel_um": 8.64,
         "voxel_um_from": "folder name", "area_cm2": 10.0, "filled_share": 0.9, "within_10pct": 0.99,
         "meta_area_ratio": 1.0, "holes_nodes": 0, "folds_nodes": 0, "stretched_nodes": 0, "holes_mm2": 0.0,
         "folds_mm2": 0.0, "stretched_mm2": 0.0, "error": None}


class Flags(unittest.TestCase):
    def test_a_clean_row_has_no_flag_and_tier_a(self):
        self.assertEqual(Q.flags_of(CLEAN), [])
        self.assertEqual(Q.quality_of(CLEAN), "A")

    def test_each_flag_fires_on_its_own_fault(self):
        faults = {
            "error": {"error": "HTTP 404"},
            "no_voxel_size": {"voxel_um": None, "area_cm2": None},
            "voxel_guess": {"voxel_um_from": "the scroll's only volume"},
            "holes": {"holes_nodes": 3, "holes_mm2": 0.1},
            "folds": {"folds_nodes": 2, "folds_mm2": 0.1},
            "stretched": {"stretched_nodes": 5, "stretched_mm2": 0.1},
            "sparse": {"filled_share": 0.3},
            "anisotropic": {"within_10pct": 0.5},
            "area_mismatch": {"meta_area_ratio": 0.8},
            "tiny": {"area_cm2": 0.5},
        }
        self.assertEqual(set(faults), set(Q.QA_FLAGS))
        for flag, change in faults.items():
            self.assertIn(flag, Q.flags_of({**CLEAN, **change}), flag)

    def test_tiers(self):
        small = {**CLEAN, "holes_nodes": 3, "holes_mm2": 5.0}            # 5 mm2 of 1,000: 0.5 %
        big = {**CLEAN, "holes_nodes": 30, "holes_mm2": 50.0}            # 5 %
        self.assertEqual(Q.quality_of(small), "B")
        self.assertEqual(Q.quality_of(big), "C")
        self.assertEqual(Q.quality_of({**CLEAN, "within_10pct": 0.5}), "C")
        self.assertEqual(Q.quality_of({**CLEAN, "error": "x"}), "U")
        self.assertEqual(Q.quality_of({**CLEAN, "voxel_um": None, "area_cm2": None}), "U")


class Dates(unittest.TestCase):
    def test_segment_date(self):
        self.assertEqual(Q.segment_date("20250510172639-w012"), "2025-05-10")
        self.assertIsNone(Q.segment_date("w025"))
        self.assertIsNone(Q.segment_date("20251399000000"))               # no 13th month

    def test_first_seen_from_history_takes_the_earliest_day(self):
        got = Q.first_seen_from_history([("2026-11-02", ["a", "b"]), ("2026-10-24", ["a"]), ("2026-12-01", ["c"])])
        self.assertEqual(got, {"a": "2026-10-24", "b": "2026-11-02", "c": "2026-12-01"})

    def test_derive_keeps_a_rows_own_first_seen(self):
        rows = [{**CLEAN, "first_seen": "2026-10-24"}, {**CLEAN, "id": "S/x/y"}, {**CLEAN, "id": "S/z/y"}]
        Q.derive(rows, "2026-12-12T06:00:00Z", {"S/z/y": "2026-11-05"})
        self.assertEqual([r["first_seen"] for r in rows], ["2026-10-24", "2026-12-12", "2026-11-05"])
        self.assertEqual(rows[0]["license"], "cc-by-nc-4.0")
        self.assertEqual(rows[0]["segment_date"], "2025-05-10")


class Catalog(unittest.TestCase):
    def test_names_are_parsed_and_nothing_inside_is_listed(self):
        tree = {
            "S/representations/": (["S/representations/predictions/", "S/representations/umbilicus/"], []),
            "S/representations/predictions/": (["S/representations/predictions/surfaces/"], []),
            "S/representations/predictions/surfaces/": (
                ["S/representations/predictions/surfaces/20250728140407-surface-20260413222639-surface-m7-L0-th0.2.zarr/"],
                []),
            "S/representations/umbilicus/": ([], [{"key": "S/representations/umbilicus/20260102150214-umbilicus-20260826112529.json"}]),
        }
        calls = []

        def lk(prefix, get=None):
            calls.append(prefix)
            return tree.get(prefix, ([], []))
        rows = Q.survey_representations(["S"], lk)
        self.assertEqual(len(rows), 2)
        surf = [r for r in rows if r["kind"] == "surfaces"][0]
        self.assertEqual((surf["volume"], surf["model"], surf["level"], surf["format"]),
                         ("20250728140407", "20260413222639", "L0", "zarr"))
        umb = [r for r in rows if r["category"] == "umbilicus"][0]
        self.assertEqual(umb["format"], "json")
        self.assertFalse([c for c in calls if ".zarr" in c])                # never lists inside an item


class Typed(unittest.TestCase):
    def test_parquet_keeps_types_and_empties(self):
        try:
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not installed")
        with tempfile.TemporaryDirectory() as d:
            ok = Q.write_parquet(Path(d) / "t.parquet", ("a", "b", "c", "d"),
                                 {"a": "integer", "b": "number", "c": "boolean", "d": "string"},
                                 [{"a": "3", "b": 1.5, "c": "True", "d": ["x", "y"]}, {"a": None, "b": "", "c": False}])
            self.assertTrue(ok)
            t = pq.read_table(Path(d) / "t.parquet").to_pylist()
            self.assertEqual(t, [{"a": 3, "b": 1.5, "c": True, "d": "x;y"}, {"a": None, "b": None, "c": False, "d": None}])

    def test_atlas_tables_match_their_schema_docs(self):
        self.assertEqual(set(atlas.SCROLL_DOCS), set(atlas.SCROLL_COLUMNS))
        self.assertTrue(set(atlas.SEGMENT_COLUMNS) <= set(atlas.SEGMENT_DOCS))
        self.assertEqual(atlas.COLUMNS[-len(atlas.DERIVED):], atlas.DERIVED)   # derived columns go last
        self.assertFalse(set(atlas.DERIVED) & set(atlas.NEWER))                # never a reason to measure again


if __name__ == "__main__":
    unittest.main()
