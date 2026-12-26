"""kit.streambench: the measurement, the repeat check with its control, the listed baseline and the area."""

import array
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from kit import streambench as sb  # noqa: E402


def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


class Manifests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def run_dir(self, name, payload, log="t0"):
        d = self.tmp / name
        write(d / "layers.zarr" / "0" / "0.0.0", payload)
        write(d / "layers.zarr" / ".zarray", b'{"shape": [1]}')
        write(d / "render.log", log.encode())
        return d

    def test_identical_runs_and_differing_control_pass(self):
        a = sb.manifest(self.run_dir("a", b"\x01\x02", "first"), exclude=["*.log"])
        b = sb.manifest(self.run_dir("b", b"\x01\x02", "second"), exclude=["*.log"])
        c = sb.manifest(self.run_dir("c", b"\x01\x03"), exclude=["*.log"])
        self.assertEqual(a["excluded"], ["render.log"])
        res = sb.compare(a, b, c)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["control_diff_counts"]["changed"], 1)

    def test_differing_runs_fail(self):
        a = sb.manifest(self.run_dir("a", b"\x01\x02"), exclude=["*.log"])
        b = sb.manifest(self.run_dir("b", b"\x01\x09"), exclude=["*.log"])
        c = sb.manifest(self.run_dir("c", b"\x01\x03"), exclude=["*.log"])
        res = sb.compare(a, b, c)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["diff"]["changed"], ["layers.zarr/0/0.0.0"])

    def test_control_that_cannot_fail_is_void(self):
        a = sb.manifest(self.run_dir("a", b"\x01"), exclude=["*.log"])
        b = sb.manifest(self.run_dir("b", b"\x01"), exclude=["*.log"])
        self.assertEqual(sb.compare(a, b, a)["verdict"], "VOID")
        self.assertEqual(sb.compare(a, b)["verdict"], "VOID")

    def test_one_manifest_against_itself_is_void(self):
        a = sb.manifest(self.run_dir("a", b"\x01"))
        c = sb.manifest(self.run_dir("c", b"\x02"))
        self.assertEqual(sb.compare(a, a, c)["verdict"], "VOID")
        self.assertEqual(sb.compare(a, json.loads(json.dumps(a)), c)["verdict"], "VOID")      # and a copy of it

    def test_a_crashed_control_is_void(self):
        a, b = (sb.manifest(self.run_dir(n, b"\x01"), exclude=["*.log"]) for n in "ab")
        (self.tmp / "c").mkdir()
        write(self.tmp / "c" / "layers.zarr" / ".zarray", b'{"shape": [1]}')        # it stopped after the header
        c = sb.manifest(self.tmp / "c", exclude=["*.log"])
        res = sb.compare(a, b, c)
        self.assertEqual((res["verdict"], res["control_differs"]), ("VOID", False))
        self.assertIn("may have crashed", res["why"])

    def test_links_make_it_void_unless_they_are_left_out(self):
        for n, v in (("a", b"1"), ("b", b"1"), ("c", b"2")):
            write(self.tmp / n / "f", v)
            (self.tmp / n / "big").symlink_to(self.tmp / "elsewhere")
        res = sb.compare(*(sb.manifest(self.tmp / n) for n in "abc"))
        self.assertEqual(res["verdict"], "VOID")
        self.assertIn("symbolic links", res["why"])
        self.assertEqual(sb.compare(*(sb.manifest(self.tmp / n, ["big"]) for n in "abc"))["verdict"], "PASS")

    def test_a_file_that_is_no_manifest_is_exit_2(self):
        good = self.tmp / "good.json"
        good.write_text(json.dumps(sb.manifest(self.run_dir("a", b"\x01"))))
        odd = dict(sb.manifest(self.run_dir("o", b"\x01")), exclude=[1])
        for text in (json.dumps(odd), "{}", "[]", "5", '{"files": [], "digest": "x"}', '{"files": {"f": 3}}'):
            bad = self.tmp / "bad.json"
            bad.write_text(text)
            for args in ([good, bad], [bad, good], [bad, bad], [good, good, "--control", bad]):
                with self.subTest(text=text, args=args):
                    self.assertEqual(sb.main(["compare", *map(str, args)]), 2)

    def test_a_folder_or_file_that_cannot_be_read_is_no_manifest(self):
        d = self.run_dir("a", b"\x01")
        real_scan, real_stat, real_sha = sb.os.scandir, sb.os.lstat, sb.sha256_file

        def shut(name, real):
            def f(path=".", *a, **k):
                if str(path).endswith(name):
                    raise PermissionError(13, "Permission denied", str(path))
                return real(path, *a, **k)
            return f
        for target, attr, hook in ((sb.os, "scandir", shut("layers.zarr", real_scan)),
                                   (sb.os, "lstat", shut("0.0.0", real_stat)),
                                   (sb, "sha256_file", shut("0.0.0", real_sha))):
            with self.subTest(attr=attr), mock.patch.object(target, attr, hook):
                with self.assertRaisesRegex(sb.StreamBenchError, "cannot be read .Permission denied.; no manifest"):
                    sb.manifest(d)
                self.assertEqual(sb.main(["manifest", str(d)]), 2)

    def test_unexcluded_log_makes_runs_differ(self):
        a = sb.manifest(self.run_dir("a", b"\x01", "x"))
        b = sb.manifest(self.run_dir("b", b"\x01", "y"))
        self.assertEqual(sb.compare(a, b)["verdict"], "FAIL")

    def test_empty_manifest_is_void(self):
        (self.tmp / "e1").mkdir()
        (self.tmp / "e2").mkdir()
        e1, e2 = sb.manifest(self.tmp / "e1"), sb.manifest(self.tmp / "e2")
        c = sb.manifest(self.run_dir("c", b"\x05"))
        self.assertEqual(sb.compare(e1, e2, c)["verdict"], "VOID")

    def test_empty_control_is_void(self):
        a = sb.manifest(self.run_dir("a", b"\x01"), exclude=["*.log"])
        b = sb.manifest(self.run_dir("b", b"\x01"), exclude=["*.log"])
        (self.tmp / "c").mkdir()
        c = sb.manifest(self.tmp / "c", exclude=["*.log"])
        self.assertEqual(sb.compare(a, b, c)["verdict"], "VOID")

    def test_different_excludes_are_refused(self):
        a = sb.manifest(self.run_dir("a", b"\x01"), exclude=["*.log"])
        c = sb.manifest(self.run_dir("c", b"\x01"))
        with self.assertRaises(sb.StreamBenchError):
            sb.compare(a, a, c)

    def test_edited_manifest_is_refused(self):
        a = sb.manifest(self.run_dir("a", b"\x01"))
        a["files"]["render.log"]["sha256"] = "0" * 64
        with self.assertRaises(sb.StreamBenchError):
            sb.compare(a, a)


class Measure(unittest.TestCase):
    def test_measure_records_disk_memory_and_exit(self):
        tmp = Path(tempfile.mkdtemp())
        out = tmp / "out"
        code = ("import os, sys, time; os.makedirs(sys.argv[1], exist_ok=True); b = bytearray(64 << 20); "
                "open(os.path.join(sys.argv[1], 'f.bin'), 'wb').write(b'x' * (3 << 20)); time.sleep(0.6)")
        rec = sb.measure([sys.executable, "-c", code, str(out)], watch=[out], every=0.1, label="t")
        self.assertEqual(rec["exit"], 0)
        self.assertEqual(rec["disk"][str(out)]["end"], 3 << 20)
        self.assertGreaterEqual(rec["disk_peak_total_bytes"], 3 << 20)
        if Path("/proc/self/status").exists():
            self.assertGreater(rec["peak_tree_rss_bytes"], 32 << 20)
        self.assertGreater(rec["wall_s"], 0.5)

    def test_a_sampling_time_that_is_no_number_is_refused(self):
        for bad in ("nan", "inf", "0", "-1"):
            with self.assertRaises(SystemExit):
                sb.main(["measure", "--every", bad, "--", sys.executable, "-c", ""])
            with self.assertRaises(sb.StreamBenchError):
                sb.measure([sys.executable, "-c", ""], every=float(bad))

    def test_failed_command_keeps_its_exit(self):
        rec = sb.measure([sys.executable, "-c", "raise SystemExit(4)"], every=0.05)
        self.assertEqual(rec["exit"], 4)

    def test_net_bytes_skips_loopback(self):
        tmp = Path(tempfile.mkdtemp()) / "dev"
        tmp.write_text("Inter-|   Receive |  Transmit\n face |bytes packets errs drop fifo frame compressed multicast|"
                       "bytes\n    lo: 500 1 0 0 0 0 0 0 700 1 0 0 0 0 0 0\n  eth0: 1000 2 0 0 0 0 0 0 30 1 0 0 0 0 0 0\n"
                       "  eth1: 24 2 0 0 0 0 0 0 6 1 0 0 0 0 0 0\n")
        self.assertEqual(sb.net_bytes(tmp), (1024, 36))
        self.assertIsNone(sb.net_bytes(tmp.parent / "missing"))

    def test_tree_rss_sums_descendants(self):
        proc = Path(tempfile.mkdtemp())
        for pid, ppid, kb in ((10, 1, 100), (11, 10, 50), (12, 11, 25), (13, 1, 1000)):
            (proc / str(pid)).mkdir()
            (proc / str(pid) / "stat").write_text(f"{pid} (a b) c) S {ppid} 0 0")
            (proc / str(pid) / "status").write_text(f"Name: x\nVmRSS:\t{kb} kB\n")
        self.assertEqual(sb.tree_rss(10, proc=str(proc)), 175 * 1024)


class Listing(unittest.TestCase):
    def page(self, keys, token=None):
        items = "".join(f"<Contents><Key>{k}</Key><Size>{s}</Size></Contents>" for k, s in keys)
        more = f"<IsTruncated>true</IsTruncated><NextContinuationToken>{token}</NextContinuationToken>" if token \
            else "<IsTruncated>false</IsTruncated>"
        return (f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{items}{more}'
                "</ListBucketResult>").encode()

    def test_listing_totals_and_box(self):
        p = "S/volumes/v.zarr/0/"
        pages = [self.page([(p + ".zarray", 300), (p + "0/0/0", 10), (p + "0/0/1", 20)], token="T"),
                 self.page([(p + "1/2/3", 40), (p + "5/0/0", 80)])]
        urls = []

        def get(url):
            urls.append(url)
            return pages[len(urls) - 1]

        ranges = sb.chunk_box([0, 256, 0, 384, 0, 256], [128, 128, 128])
        self.assertEqual(ranges, [(0, 2), (0, 3), (0, 2)])
        res = sb.listing("https://bkt.s3.us-east-1.amazonaws.com/S/volumes/v.zarr/0", ranges, get=get)
        self.assertEqual((res["level_objects"], res["level_bytes"]), (4, 150))
        self.assertEqual((res["box_objects"], res["box_bytes"]), (2, 30))
        self.assertTrue(res["complete"])
        self.assertIn("continuation-token=T", urls[1])
        self.assertIn("prefix=S%2Fvolumes%2Fv.zarr%2F0%2F", urls[0])

    def test_a_level_with_no_chunk_is_an_error(self):
        url = "https://bkt.s3.us-east-1.amazonaws.com/typo.zarr/0"
        for page in (self.page([]), self.page([("typo.zarr/0/.zarray", 300)])):
            with mock.patch.object(sb, "_get", return_value=page):
                with self.assertRaisesRegex(sb.StreamBenchError, "no chunk under"):
                    sb.listing(url, get=sb._get)
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(self.page([]))):
            self.assertEqual(sb.main(["listing", url]), 2)

    def test_non_s3_url_is_refused(self):
        with self.assertRaises(sb.StreamBenchError):
            sb.split_s3_url("https://huggingface.co/x")

    def test_in_chunks_reads_dot_keys(self):
        self.assertTrue(sb.in_chunks("1.2.3", [(0, 2), (2, 3), (3, 4)]))
        self.assertFalse(sb.in_chunks("1/2", [(0, 2), (2, 3)]))


class Area(unittest.TestCase):
    def test_flat_grid_area_and_invalid_points(self):
        h, w = 3, 4
        xs = [float(c * 2) for r in range(h) for c in range(w)]
        ys = [float(r * 3) for r in range(h) for c in range(w)]
        zs = [5.0] * (h * w)
        area, quads = sb.grid_area(xs, ys, zs, h, w)
        self.assertAlmostEqual(area, 6 * 6.0)
        self.assertEqual(quads, 6)
        xs[0] = -1.0
        area, quads = sb.grid_area(xs, ys, zs, h, w)
        self.assertEqual(quads, 5)

    def test_tifxyz_area_in_cm2(self):
        from kit import vc3d_io
        d = Path(tempfile.mkdtemp())
        h, w = 2, 2
        vals = {"x": [0.0, 100.0, 0.0, 100.0], "y": [0.0, 0.0, 100.0, 100.0], "z": [7.0] * 4}
        for a, v in vals.items():
            vc3d_io.write_tiff(d / f"{a}.tif", vc3d_io.Raster(h, w, "f32", array.array("f", v)))
        res = sb.tifxyz_area(d, voxel_um=10.0)
        self.assertAlmostEqual(res["area_vox2"], 10000.0)
        self.assertAlmostEqual(res["area_cm2"], 0.01)   # 1 mm x 1 mm

    def test_holes_count_as_no_surface_however_they_are_written(self):
        from kit import vc3d_io
        h, w = 12, 12
        hole = [c >= 6 for r in range(h) for c in range(w)]                 # the right half is no surface
        grid = {"x": [100.0 + 20 * c for r in range(h) for c in range(w)],
                "y": [100.0 + 20 * r for r in range(h) for c in range(w)], "z": [50.0] * (h * w)}

        def area(value=None, mask=None):
            d = Path(tempfile.mkdtemp())
            for a, v in grid.items():
                v = v if value is None else [value if o else x for x, o in zip(v, hole)]
                vc3d_io.write_tiff(d / f"{a}.tif", vc3d_io.Raster(h, w, "f32", array.array("f", v)))
            if mask:
                k, m = mask
                px = [0 if hole[(r // k) * w + c // k] else 255 for r in range(h * k) for c in range(w * k)]
                px = px[:h * k * (w * k + m)] if m >= 0 else px[:h * k * w * k + m * w * k]
                vc3d_io.write_tiff(d / "mask.tif", vc3d_io.Raster(len(px) // (w * k), w * k, "u8", array.array("B", px)))
            return sb.tifxyz_area(d, voxel_um=10.0)

        want = area(-1.0)
        self.assertEqual((want["points_valid"], want["quads"], want["area_vox2"], want["mask"]), (72, 55, 22000.0, "none"))
        for value in (0.0, float("nan"), float("inf")):
            self.assertEqual(area(value), want, value)
        for k in (1, 2):                                                     # VC3D also reads a mask of twice the size
            self.assertEqual(area(mask=(k, 0)), {**want, "mask": "applied"})
        self.assertEqual(area(mask=(1, -1))["quads"], 121)                   # one row short: VC3D ignores it too
        self.assertIn("ignored", area(mask=(1, -1))["mask"])



class Prefetch(unittest.TestCase):
    def mesh(self, d, z0=200.0):
        from kit import vc3d_io
        h, w = 3, 3
        xs = [float(100 + 20 * c) for r in range(h) for c in range(w)]
        ys = [float(100 + 20 * r) for r in range(h) for c in range(w)]
        zs = [z0] * (h * w)
        d.mkdir(parents=True, exist_ok=True)
        for a, v in (("x", xs), ("y", ys), ("z", zs)):
            vc3d_io.write_tiff(d / f"{a}.tif", vc3d_io.Raster(h, w, "f32", array.array("f", v)))
        return d

    def test_prefetch_writes_headers_and_only_stored_chunks_under_the_surface(self):
        tmp = Path(tempfile.mkdtemp())
        mesh = self.mesh(tmp / "mesh")
        za = {"shape": [512, 512, 512], "chunks": [128, 128, 128], "dtype": "|u1", "dimension_separator": "/"}
        attrs = {"multiscales": [{"datasets": [{"path": "0"}, {"path": "1"}]}]}
        store = {"V/.zattrs": json.dumps(attrs).encode(), "V/.zgroup": b"{}", "V/0/.zarray": json.dumps(za).encode(),
                 "V/1/.zarray": b"{}", "V/0/1/0/0": b"a" * 10, "V/0/1/1/1": b"b" * 7, "V/0/3/3/3": b"far"}
        asked = []

        def get(url):
            asked.append(url)
            return store.get(url.split("://x/", 1)[1])

        rec = sb.prefetch(mesh, "https://x/V/0", tmp / "local", margin=16, workers=4, get=get)
        # the surface sits at z 200 (chunk 1), x and y 100 to 140 (chunks 0 and 1): 1 x 2 x 2 chunks wanted
        self.assertEqual(rec["chunks"], 4)
        self.assertEqual((rec["fetched"], rec["not_stored"], rec["bytes"]), (2, 2, 17))
        self.assertTrue((tmp / "local" / "1" / ".zarray").exists())
        self.assertEqual((tmp / "local" / "0" / "1" / "1" / "1").read_bytes(), b"b" * 7)
        self.assertFalse((tmp / "local" / "0" / "3" / "3" / "3").exists())
        self.assertFalse(any(u.endswith("/3/3/3") for u in asked))

    def _store(self):
        za = {"shape": [512, 512, 512], "chunks": [128, 128, 128], "dtype": "|u1", "dimension_separator": "/"}
        return {"https://x/V/0/.zarray": json.dumps(za).encode(), "https://x/V/0/1/0/0": b"a" * 10}

    def test_a_folder_with_somebody_elses_files_is_refused_untouched(self):
        tmp = Path(tempfile.mkdtemp())
        mesh, dest = self.mesh(tmp / "mesh"), tmp / "local"
        write(dest / "0" / ".zarray", b"another volume")
        write(dest / "notes.txt", b"mine")
        before = sb.manifest(dest)
        with self.assertRaisesRegex(sb.StreamBenchError, "did not write"):
            sb.prefetch(mesh, "https://x/V/0", dest, get=self._store().get)
        self.assertEqual(sb.manifest(dest)["files"], before["files"])

    def test_a_second_prefetch_of_the_same_level_adds_and_another_volume_is_refused(self):
        tmp = Path(tempfile.mkdtemp())
        mesh, dest = self.mesh(tmp / "mesh"), tmp / "local"
        for _ in range(2):
            self.assertEqual(sb.prefetch(mesh, "https://x/V/0", dest, get=self._store().get)["fetched"], 1)
        self.assertTrue(json.loads((dest / sb.PREFETCH_MARK).read_text())["complete"])
        with self.assertRaisesRegex(sb.StreamBenchError, "another volume"):
            sb.prefetch(mesh, "https://x/W/0", dest, get=self._store().get)

    def test_a_surface_outside_the_volume_is_refused_before_anything_is_written(self):
        tmp = Path(tempfile.mkdtemp())
        with self.assertRaisesRegex(sb.StreamBenchError, "no point lies inside the volume"):
            sb.prefetch(self.mesh(tmp / "mesh", z0=9000.0), "https://x/V/0", tmp / "local", get=self._store().get)
        self.assertFalse((tmp / "local").exists())
        with mock.patch.object(sb, "_get_or_none", self._store().get):
            self.assertEqual(sb.main(["prefetch", str(tmp / "mesh"), "https://x/V/0", "--dest", str(tmp / "l")]), 2)

    def test_a_prefetch_that_finds_no_chunk_is_an_error_and_not_complete(self):
        tmp = Path(tempfile.mkdtemp())
        store = {k: v for k, v in self._store().items() if k.endswith(".zarray")}
        with self.assertRaisesRegex(sb.StreamBenchError, "none of the 4 chunks"):
            sb.prefetch(self.mesh(tmp / "mesh"), "https://x/V/0", tmp / "local", get=store.get)
        self.assertFalse(json.loads((tmp / "local" / sb.PREFETCH_MARK).read_text())["complete"])

    def test_a_prefetch_that_fails_says_it_is_not_complete(self):
        tmp = Path(tempfile.mkdtemp())
        store = self._store()

        def get(url):
            if url.endswith("/1/1/1"):
                raise OSError("the network went away")
            return store.get(url)
        with self.assertRaises(OSError):
            sb.prefetch(self.mesh(tmp / "mesh"), "https://x/V/0", tmp / "local", get=get)
        self.assertFalse(json.loads((tmp / "local" / sb.PREFETCH_MARK).read_text())["complete"])

    def test_a_header_cannot_name_a_path_outside_the_folder(self):
        tmp = Path(tempfile.mkdtemp())
        store = dict(self._store(), **{"https://x/V/.zattrs": json.dumps(
            {"multiscales": [{"datasets": [{"path": "../../evil"}]}]}).encode()})
        with self.assertRaisesRegex(sb.StreamBenchError, "outside the volume"):
            sb.prefetch(self.mesh(tmp / "mesh"), "https://x/V/0", tmp / "local", get=store.get)
        self.assertFalse((tmp / "local").exists())

    def test_a_header_cannot_send_a_chunk_outside_the_folder(self):
        tmp = Path(tempfile.mkdtemp())
        mesh = self.mesh(tmp / "mesh")
        za = json.loads(self._store()["https://x/V/0/.zarray"])
        for sep in ("/../../../victim/", "", "..", "\\", None, ["/"]):
            head = json.dumps({**za, "dimension_separator": sep}).encode()
            with self.assertRaisesRegex(sb.StreamBenchError, "dimension_separator"):
                sb.prefetch(mesh, "https://x/V/0", tmp / "local",
                            get=lambda url: head if url.endswith("/0/.zarray") else
                            None if url.endswith((".zattrs", ".zgroup")) else b"evil")
            self.assertEqual([p.name for p in tmp.iterdir()], ["mesh"])

    def test_a_header_of_another_form_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            mesh, good = self.mesh(tmp / "mesh"), json.loads(self._store()["https://x/V/0/.zarray"])
            arrays = [b"[]", b"3", b"null", b"\"x\"", b"{", b"{}", *(json.dumps(dict(good, **kw)).encode() for kw in (
                {"shape": "abc"}, {"shape": [1, 2]}, {"chunks": None}, {"chunks": [0, 1, 1]}, {"chunks": [1.5, 1, 1]}))]
            groups = [b"[]", b"3", b"{", *(json.dumps({"multiscales": m}).encode() for m in (
                {"a": 1}, 3, [3], [[]], [{"datasets": 3}], [{"datasets": [3]}], [{"datasets": [{}]}]))]
            for key, docs in (("https://x/V/0/.zarray", arrays), ("https://x/V/.zattrs", groups)):
                for n, raw in enumerate(docs):
                    with self.subTest(key=key, raw=raw), self.assertRaises(sb.StreamBenchError):
                        sb.prefetch(mesh, "https://x/V/0", tmp / f"{key[-6:]}{n}",
                                    get=dict(self._store(), **{key: raw}).get)

    def test_a_header_cannot_name_an_unsafe_level(self):
        tmp = Path(tempfile.mkdtemp())
        mesh = self.mesh(tmp / "mesh")
        for name in ("", "/etc", "../x", "a/../../x", "..\\x", "C:x", "a\0b", ".", "a//b", 1, None):
            store = self._store()
            store["https://x/V/.zattrs"] = json.dumps({"multiscales": [{"datasets": [{"path": name}]}]}).encode()
            with self.assertRaisesRegex(sb.StreamBenchError, "or by an unsafe path"):
                sb.prefetch(mesh, "https://x/V/0", tmp / "local", get=store.get)
            self.assertFalse((tmp / "local").exists())
        with self.assertRaisesRegex(sb.StreamBenchError, "does not end in a level's name"):
            sb.prefetch(mesh, "https://x/V/..", tmp / "local", get=lambda url: b"{}")

    def test_get_or_none_raises_on_a_server_error_and_reads_404_as_absent(self):
        import urllib.error
        def boom(code):
            def f(url, timeout=None):
                raise urllib.error.HTTPError(url, code, "x", {}, None)
            return f
        with mock.patch("urllib.request.urlopen", boom(503)), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                sb._get_or_none("https://x/y", attempts=3)
        with mock.patch("urllib.request.urlopen", boom(404)), mock.patch("time.sleep"):
            self.assertIsNone(sb._get_or_none("https://x/y"))

    def test_wider_margin_wants_more_chunks(self):
        tmp = Path(tempfile.mkdtemp())
        mesh = self.mesh(tmp / "mesh", z0=230.0)
        za = {"shape": [512, 512, 512], "chunks": [128, 128, 128]}
        near, _ = sb.surface_chunks(mesh, za, margin=2)
        far, _ = sb.surface_chunks(mesh, za, margin=30)
        self.assertLess(len(near), len(far))      # z 230 + 11 + 30 reaches chunk 2

class Ratios(unittest.TestCase):
    def test_ratios(self):
        run = {"net_rx_bytes": 1000, "disk_peak_total_bytes": 500, "wall_s": 10.0}
        r = sb.ratios(run, {"level_bytes": 100000, "box_bytes": 4000}, area_cm2=2.0, items=50)
        self.assertEqual(r["level_bytes_over_streamed"], 100.0)
        self.assertEqual(r["box_bytes_over_disk_peak"], 8.0)
        self.assertEqual(r["streamed_bytes_per_cm2"], 500)
        self.assertEqual(r["streamed_bytes_per_fiber"], 20.0)


class Cli(unittest.TestCase):
    def test_manifest_and_compare_exit_codes(self):
        tmp = Path(tempfile.mkdtemp())
        for n, b in (("a", b"1"), ("b", b"1"), ("c", b"2")):
            write(tmp / n / "f", b)
            self.assertEqual(sb.main(["manifest", str(tmp / n), "--out", str(tmp / f"{n}.json")]), 0)
        self.assertEqual(sb.main(["compare", str(tmp / "a.json"), str(tmp / "b.json"), "--control",
                                  str(tmp / "c.json"), "--out", str(tmp / "r.json")]), 0)
        self.assertEqual(json.loads((tmp / "r.json").read_text())["verdict"], "PASS")
        self.assertEqual(sb.main(["compare", str(tmp / "a.json"), str(tmp / "c.json")]), 1)
        self.assertEqual(sb.main(["compare", str(tmp / "a.json"), str(tmp / "b.json")]), 3)

    def test_an_output_file_that_exists_stops_the_run_before_it_starts(self):
        tmp = Path(tempfile.mkdtemp())
        out, ran = tmp / "rec.json", tmp / "ran"
        out.write_text("an earlier record")
        cmd = [sys.executable, "-c", f"open({str(ran)!r}, 'w')"]
        self.assertEqual(sb.main(["measure", "--out", str(out), "--", *cmd]), 2)
        self.assertEqual((out.read_text(), ran.exists()), ("an earlier record", False))

    def test_a_refusal_is_not_the_exit_code_of_a_fail(self):
        tmp = Path(tempfile.mkdtemp())
        self.assertEqual(sb.main(["manifest", str(tmp / "missing")]), 2)
        self.assertEqual(sb.main(["compare", str(tmp / "a.json"), str(tmp / "b.json")]), 2)
        self.assertEqual(sb.main(["measure", "--", str(tmp / "no-such-program")]), 2)

    def test_links_are_named_in_the_manifest(self):
        tmp = Path(tempfile.mkdtemp())
        write(tmp / "d" / "f", b"1")
        (tmp / "d" / "l").symlink_to(tmp / "d" / "f")
        self.assertEqual(sb.manifest(tmp / "d")["links"], ["l"])

    def test_the_parser_builds_without_the_resource_module(self):
        """As on Windows: every kit command must still load, and measure must refuse without running anything."""
        code = ("import sys\nsys.modules['resource'] = None\nfrom kit import cli, streambench as sb\n"
                "cli.build_parser()\n"
                "try:\n    sb.measure([sys.executable, '-c', 'print(\"ran\")'])\n"
                "except sb.StreamBenchError as exc:\n    print(exc)\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           cwd=Path(sb.__file__).resolve().parents[1])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nothing was run", r.stdout)
        self.assertNotIn("ran\n", r.stdout)

    def test_kit_cli_knows_the_command(self):
        from kit import cli
        a = cli.build_parser().parse_args(["streambench", "manifest", "."])
        self.assertEqual(a.action, "manifest")


if __name__ == "__main__":
    unittest.main()
