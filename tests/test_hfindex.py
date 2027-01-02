"""scripts/hfindex/build.py on made-up listings: no network, and the cases that must stop the build."""
import contextlib
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("hfindex_build", ROOT / "scripts" / "hfindex" / "build.py")
hf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hf)

A, B = "20200101000000", "20200102000000"
VOL_A, VOL_B = f"{A}-8.000um-masked.zarr", f"{B}-2.400um-masked.zarr"
GB = 10 ** 9


def listings():
    """A whole made-up account: URL -> body."""
    api, page = f"{hf.HUB}/api/datasets/Me/", f"{hf.HUB}/datasets/Me/"

    def dataset(name):
        return {"id": f"Me/{name}", "private": False, "cardData": {"license": "cc-by-nc-4.0"}}

    def line(scan, volume, kind, license, n):
        return {"scroll": "PHerc9001", "scan": scan, "volume": volume, "kind": kind, "licence": license,
                "file": f"lines/PHerc9001/{n}.json"}

    return {
        f"{hf.HUB}/api/datasets?author=Me&full=true&limit=500": [
            dataset(n) for n in ("pherc9001-lasagnetta", "pherc9001-weft-fibers", "toy-tiles", hf.LINES, hf.ATLAS)],
        page + "pherc9001-lasagnetta/resolve/main/README.md":
            f"---\npretty_name: PHerc9001 field\n---\nThe other scan is {B}.\n- Scan: PHerc9001, `{VOL_A}`, level 0\n",
        api + "pherc9001-lasagnetta/treesize/main": {"path": "/", "size": 5 * GB},
        page + "pherc9001-weft-fibers/resolve/main/README.md": f"---\npretty_name: PHerc9001 fibers\n---\nOpen `{VOL_A}`.\n",
        api + "pherc9001-weft-fibers/treesize/main": {"path": "/", "size": 2 * GB},
        page + f"{hf.LINES}/resolve/main/index.json": {
            "files": [line(A, VOL_A, "person", "MIT", 1), line(A, None, "model", "CC BY-NC 4.0", 2)], "other_scans": []},
        api + f"{hf.LINES}/tree/main?recursive=true&limit=1000": [
            {"type": "directory", "path": "lines", "size": 0},
            {"type": "file", "path": "lines/PHerc9001/1.json", "size": 1000},
            {"type": "file", "path": "lines/PHerc9001/2.json", "size": 500}],
        page + f"{hf.ATLAS}/resolve/main/atlas.csv":
            "id,scroll,segment,volume,voxel_um,license\n"
            f"a,PHerc9001,s1,{B},2.4,cc-by-nc-4.0\nb,PHerc9001,s1,{B},2.4,cc-by-nc-4.0\n"
            f"c,PHerc9001,s2,{B},2.4,cc-by-nc-4.0\nd,PHerc9001,s3,,,cc-by-nc-4.0\n",
        f"{hf.HUB}/api/buckets/Me": [{"id": f"Me/{hf.DINOVOL}", "private": False}],
        f"{hf.HUB}/buckets/Me/{hf.DINOVOL}/resolve/README.md":
            f"- **Scan:** PHerc9001, `{VOL_A}`\n- **License:** CC BY-NC 4.0, as the scan\n\n| Everything | 7 GB, 9 files |\n",
    }


class HfIndex(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.urls = listings()

    def run_build(self, *extra):
        saved = self.dir / "saved"
        saved.mkdir(exist_ok=True)
        for url, body in self.urls.items():
            (saved / quote(url, safe="")).write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
        self.page, self.csv = self.dir / "page.md", self.dir / "rows.csv"
        self.before = f"top\n{hf.BEGIN}\nold\n{hf.END}\nend\n"
        self.page.write_text(self.before, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hf.main(["--date", "2027-01-01", "--page", str(self.page), "--csv", str(self.csv), "--account", "Me",
                            "--saved", str(saved), "--offline", *extra])
        return code, err.getvalue()

    def assert_stops(self, words, *extra):
        code, err = self.run_build(*extra)
        self.assertEqual(code, 2, err)
        self.assertIn(words, err)
        self.assertFalse(self.csv.exists())
        self.assertEqual(self.page.read_text(encoding="utf-8"), self.before)

    def key(self, part):
        return next(u for u in self.urls if part in u)

    def test_table(self):
        code, err = self.run_build()
        self.assertEqual(code, 0, err)
        self.assertIn("not in the table: toy-tiles", err)
        with open(self.csv, encoding="utf-8", newline="") as f:
            rows = {(r["scan"], r["what"]): r for r in csv.DictReader(f)}
        self.assertEqual(len(rows), 5)
        lines = rows[A, "center lines"]
        self.assertEqual((lines["count"], lines["size_bytes"], lines["license"], lines["made_by"], lines["voxel_um"]),
                         ("2", "1500", "CC BY-NC 4.0; MIT", "Made by a person; Model output", "8"))
        self.assertEqual(rows[A, "Lasagnetta field"]["size_bytes"], str(5 * GB))
        self.assertEqual(rows[A, "dinovol embeddings"]["size_bytes"], str(7 * GB))
        self.assertEqual(rows[B, "segments measured"]["count"], "2")
        page = self.page.read_text(encoding="utf-8")
        self.assertTrue(page.startswith("top\n") and page.endswith("\nend\n"))
        self.assertIn("on 2027-01-01: 2 scans of 1 scrolls", page)
        self.assertIn("1.5 KB, CC BY-NC 4.0; MIT, some made by people", page)

    def test_unknown_license_stops(self):
        self.urls[self.key("author=")][0]["cardData"]["license"] = "other"
        self.assert_stops("unknown license 'other'")

    def test_missing_scan_id_stops(self):
        self.urls[self.key("lasagnetta/resolve")] = "---\npretty_name: PHerc9001 field\n---\nA field.\n"
        self.assert_stops("no scan id in the card")

    def test_two_scans_in_a_card_stop(self):
        self.urls[self.key("weft-fibers/resolve")] += f"Or `{VOL_B}`.\n"
        self.assert_stops("names 2 scans")

    def test_two_voxel_sizes_stop(self):
        u = self.key("atlas.csv")
        self.urls[u] = self.urls[u].replace(",2.4,", ",2.5,", 1)
        self.assert_stops("um elsewhere")

    def test_not_public_stops(self):
        self.urls[self.key("author=")][0]["private"] = True
        self.assert_stops("does not say that it is public")

    def test_missing_listing_stops_unless_skipped(self):
        del self.urls[self.key("lasagnetta/resolve")]
        self.assert_stops("no saved copy of")
        self.assertEqual(self.run_build("--skip", "pherc9001-lasagnetta")[0], 0)

    def test_skip_a_scroll(self):
        u = self.key("atlas.csv")
        self.urls[u] += "e,PHerc9002,s1,20200103000000,3.0,cc-by-nc-4.0\n"
        self.assertEqual(self.run_build()[0], 0)
        self.assertIn("PHerc9002", self.csv.read_text(encoding="utf-8"))
        self.assertEqual(self.run_build("--skip", "PHerc9002")[0], 0)
        for path in (self.csv, self.page):
            self.assertNotIn("PHerc9002", path.read_text(encoding="utf-8"))
            self.assertIn("PHerc9001", path.read_text(encoding="utf-8"))

    def test_skip_that_matches_nothing_stops(self):
        self.assert_stops("--skip matches no set or scroll", "--skip", "PHerc9009")

    def test_committed_page_and_csv_agree(self):
        with open(ROOT / "docs/data/per-scan.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        page = (ROOT / "docs/data/per-scan.md").read_text(encoding="utf-8")
        date = page.split("public listings on ", 1)[1][:10]
        self.assertIn(hf.markdown(rows, date), page)


if __name__ == "__main__":
    unittest.main()
