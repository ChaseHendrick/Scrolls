"""slicechains.py: the synthetic self-test (both senses vote their own way, closed rings abstain) and its CLI."""
import contextlib
import functools
import http.server
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "spiralsense" / "slicechains.py"
HAVE = all(importlib.util.find_spec(m) for m in ("numpy", "scipy", "skimage", "numcodecs"))


@unittest.skipUnless(HAVE, "needs numpy, scipy, scikit-image and numcodecs")
class SliceChains(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location("slicechains", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def votes(self, mod, sense, rings=False, mirror=False):
        img, cx, cy, pitch = mod.synthetic(sense, rings)
        img = img.astype("uint8")
        if mirror:
            img, cx = img[:, ::-1], img.shape[1] - 1 - cx
        vs = [q["vote"] for q in mod.plane_chains(img, cx, cy, pitch, r_px=img.shape[0])]
        return vs.count("CW"), vs.count("ACW")

    def test_each_sense_votes_its_own_way(self):
        mod = self.load()
        cw, acw = self.votes(mod, "CW")
        self.assertGreater(cw, 0)
        self.assertEqual(acw, 0)
        cw, acw = self.votes(mod, "ACW")
        self.assertGreater(acw, 0)
        self.assertEqual(cw, 0)

    def test_mirror_flips_the_vote(self):
        mod = self.load()
        cw, acw = self.votes(mod, "CW", mirror=True)
        self.assertGreater(acw, 0)
        self.assertEqual(cw, 0)

    def test_closed_rings_do_not_vote(self):
        mod = self.load()
        self.assertEqual(self.votes(mod, "CW", rings=True), (0, 0))

    def test_selftest_cli_passes_and_prints_json(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "--selftest"], capture_output=True, text=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout.strip().splitlines()[-1])["selftest"], "PASS")


class Handler(http.server.SimpleHTTPRequestHandler):
    """A stand-in data host: 404 for a missing chunk, 403 for every chunk while `refuse` is set, and for the first `false`
    chunk requests the 404 S3 has given for chunks that exist, with `code` in its body."""
    refuse, asked, false, code = False, [], 0, b"NoSuchBucket"

    def do_GET(self):
        if not self.path.endswith(".zarray"):
            Handler.asked.append(self.path)
            if Handler.refuse:
                return self.send_error(403)
            if Handler.false > 0:
                Handler.false -= 1
                body = b"<Error><Code>" + Handler.code + b"</Code></Error>"
                self.send_response(404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
        super().do_GET()

    def log_message(self, *a):
        pass


@unittest.skipUnless(HAVE, "needs numpy, scipy, scikit-image and numcodecs")
class Reading(unittest.TestCase):
    """What the tool does with a cache, a refused or missing chunk, the chunk names and a local path. Made-up planes only."""
    load = SliceChains.load

    def setUp(self):
        self.mod = self.load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        Handler.refuse, Handler.asked, Handler.false, Handler.code = False, [], 0, b"NoSuchBucket"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(self.dir)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"
        p = mock.patch.object(self.mod.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def store(self, name, sense, sep="/", chunks=True):
        """A prediction of 16 planes at level 1 with one spiral of `sense`, and its center line."""
        import numpy as np
        img, cx, cy, self.pitch = self.mod.synthetic(sense)
        root, ch = self.dir / name / "1", 256
        root.mkdir(parents=True)
        h, w = img.shape
        codec = self.mod.numcodecs.Blosc()
        (root / ".zarray").write_text(json.dumps({"shape": [256, h, w], "chunks": [ch, ch, ch], "dtype": "|u1",
                                                  "compressor": codec.get_config(), "dimension_separator": sep}))
        pad = np.zeros((-(-h // ch) * ch, -(-w // ch) * ch), "uint8")
        pad[:h, :w] = img
        for j in range(pad.shape[0] // ch if chunks else 0):
            for i in range(pad.shape[1] // ch):
                p = root / sep.join(("0", str(j), str(i)))
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(codec.encode(np.repeat(pad[None, j * ch:(j + 1) * ch, i * ch:(i + 1) * ch], ch, 0).tobytes()))
        self.line(name, cx * 2, cy * 2)
        return f"{self.url}/{name}"

    def line(self, name, x, y):
        (self.dir / f"{name}.json").write_text(json.dumps([{"z": z, "y": y, "x": x} for z in (0, 500)]))

    def go(self, m7, name, *extra):
        out = self.dir / "out.json"
        argv = ["slicechains.py", "--m7", str(m7), "--line", str(self.dir / f"{name}.json"), "--voxel-um", "9", "--pitch",
                str(self.pitch * 2), "--z-edges", "0,60", "--planes", "2", "--min-votes", "2", "--out", str(out), *extra]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.mod.main()
        return json.loads(out.read_text())

    def test_a_shared_cache_does_not_give_one_scroll_the_planes_of_another(self):
        (self.dir / "cache").mkdir()
        cache = ("--cache", str(self.dir / "cache"))
        a, b = self.store("a", "CW"), self.store("b", "ACW")
        self.assertEqual(self.go(a, "a", *cache)["call"], "CW")
        self.assertEqual(self.go(b, "b", *cache)["call"], "ACW")
        Handler.asked = []
        self.assertEqual(self.go(a, "a", *cache)["call"], "CW")
        self.assertEqual(Handler.asked, [])                                 # the same scroll is still read from the cache
        self.line("a", 900, 900)
        self.go(a, "a", *cache)
        self.assertNotEqual(Handler.asked, [])                              # a corrected center line is not ignored

    def test_a_new_cache_folder_is_made_and_a_partial_local_copy_is_not_kept_in_it(self):
        self.store("a", "CW")
        cache, lost = self.dir / "new" / "cache", self.dir / "a" / "1" / "0" / "0" / "0"
        whole = lost.read_bytes()
        lost.unlink()
        self.assertEqual(self.go(self.dir / "a", "a", "--cache", str(cache))["chunks_missing"], 2)
        self.assertEqual(list(cache.iterdir()), [])
        lost.write_bytes(whole)                                             # the download is finished later
        self.assertEqual(self.go(self.dir / "a", "a", "--cache", str(cache))["chunks_missing"], 0)
        self.assertEqual(len(list(cache.iterdir())), 2)

    def test_an_unreadable_file_and_a_line_outside_the_volume_stop_the_run(self):
        self.store("a", "CW")
        with mock.patch("builtins.open", side_effect=PermissionError(13, "no")), self.assertRaises(PermissionError):
            self.mod.read("/some/chunk", missing_ok=True)
        with self.assertRaises(OSError):
            self.mod.read(str(self.dir / "a" / "1"), missing_ok=True)       # a folder where a chunk should be
        self.assertTrue(self.mod.read(f"file://{self.dir}/a/1/.zarray"))
        self.line("a", 90000, 90000)
        with self.assertRaisesRegex(SystemExit, "outside the volume"):
            self.go(self.dir / "a", "a")

    def test_a_refused_chunk_stops_the_run_and_is_not_cached(self):
        url, cache = self.store("a", "CW"), self.dir / "cache"
        cache.mkdir()
        Handler.refuse = True
        with self.assertRaisesRegex(RuntimeError, "403"):
            self.go(url, "a", "--cache", str(cache))
        self.assertEqual(list(cache.iterdir()), [])
        Handler.refuse = False
        self.assertEqual(self.go(url, "a", "--cache", str(cache))["call"], "CW")

    def test_a_false_404_is_asked_again_and_a_true_one_is_not(self):
        url = self.store("a", "CW")
        whole = self.go(url, "a")
        Handler.false = 3
        self.assertEqual({**self.go(url, "a"), "secs": 0}, {**whole, "secs": 0})   # nothing blank or counted missing
        Handler.false = 10 ** 6
        with self.assertRaisesRegex(RuntimeError, "404.*NoSuchBucket"):
            self.go(url, "a")
        Handler.false, Handler.code, Handler.asked = 1, b"NoSuchKey", []
        self.assertIsNone(self.mod.read(f"{url}/1/0/0/0", missing_ok=True))
        self.assertEqual(len(Handler.asked), 1)
        cut = [self.mod.urllib.error.HTTPError(url, 404, "Not Found", {}, None) for _ in range(5)]
        for e in cut:
            e.read = mock.Mock(side_effect=ConnectionResetError("cut"))
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=cut) as asked, \
                self.assertRaisesRegex(RuntimeError, "404"):
            self.mod.read(url, missing_ok=True)                              # a 404 cut short is no missing chunk
        self.assertEqual(asked.call_count, 5)

    def test_chunk_names_follow_the_separator_of_the_store(self):
        self.assertEqual(self.go(self.store("a", "ACW", sep="."), "a")["call"], "ACW")

    def test_missing_chunks_are_counted_and_a_store_without_any_is_no_abstention(self):
        url = self.store("a", "CW")
        got = self.go(url, "a")
        self.assertEqual(got["chunks_missing"], 0)
        self.assertGreater(got["chunks"], 0)
        (self.dir / "a" / "1" / "0" / "0" / "0").unlink()
        got = self.go(url, "a")
        self.assertEqual((got["call"], got["chunks_missing"]), ("CW", 2))   # one chunk, read for two planes
        self.assertEqual([r["chunks_missing"] for r in got["rows"]], [1, 1])
        (self.dir / "out.json").unlink()
        with self.assertRaisesRegex(SystemExit, "no chunk"):
            self.go(self.store("empty", "CW", chunks=False), "empty")
        self.assertFalse((self.dir / "out.json").exists())

    def test_a_local_path_works_and_a_wrong_one_says_so(self):
        self.store("a", "CW")
        self.assertEqual(self.go(self.dir / "a", "a")["call"], "CW")
        self.assertEqual(Handler.asked, [])
        with self.assertRaisesRegex(SystemExit, "no surface prediction"):
            self.go(self.dir / "nowhere", "a")


if __name__ == "__main__":
    unittest.main()
