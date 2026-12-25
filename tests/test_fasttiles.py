"""kit.fasttiles on made-up volumes: the streaming readers against the plain one, byte for byte, on disk and over HTTP;
each chunk read once; and the failures that must stop a read (a cut-off chunk, a server that keeps failing, a volume
or window the reader cannot use). No network beyond this machine."""
import contextlib
import http.server
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ImportError:      # pragma: no cover
    raise unittest.SkipTest("needs numpy") from None
try:
    import urllib3
except ImportError:      # pragma: no cover
    urllib3 = None

from kit import fasttiles as ft

C, Z = 16, 12
WINDOW = dict(rows=range(0, 4), cols=range(0, 5), layers=(2, 9), tile=32, stride=16)


def make(root, ny=5, nx=6, hole=((2, 3),), sep="/", **changes):
    """A level folder of random chunks with some not stored; the last row and column are only part full."""
    rng = np.random.default_rng(0)
    meta = {"zarr_format": 2, "shape": [Z, ny * C - 5, nx * C - 3], "chunks": [Z, C, C], "dtype": "|u1",
            "compressor": None, "fill_value": 0, "order": "C", "filters": None, "dimension_separator": sep}
    meta.update(changes)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / ".zarray").write_text(json.dumps(meta))
    for cy in range(ny):
        for cx in range(nx):
            if (cy, cx) not in hole:
                p = root / f"0{sep}{cy}{sep}{cx}"
                p.parent.mkdir(parents=True, exist_ok=True)
                rng.integers(0, 256, (Z, C, C), dtype=np.uint8).tofile(p)
    return str(root)


def tiles(batches):
    return {tuple(int(v) for v in o): t.copy() for b in batches for t, o in zip(b.tiles, b.origins)}


def same(a, b):
    return list(a) == list(b) and all(np.array_equal(a[o], b[o]) for o in a)


@contextlib.contextmanager
def served(root, answer=None):
    """The folder over HTTP with byte ranges. answer(path, handler) may take a request over by returning True."""
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def send(self, status, body, **headers):
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if answer and answer(self.path, self):
                return
            p = Path(root) / self.path.strip("/")
            if not p.is_file():
                return self.send(404, b"<Error><Code>NoSuchKey</Code></Error>")
            data = p.read_bytes()
            if "Range" not in self.headers:
                return self.send(200, data)
            a, b = (int(v) for v in self.headers["Range"].split("=")[1].split("-"))
            part = data[a:b + 1]
            self.send(206, part, Content_Range=f"bytes {a}-{a + len(part) - 1}/{len(data)}")

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 128                          # the readers open many connections at once

    s = Server(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{s.server_port}"
    finally:
        s.shutdown()
        s.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.vol = make(self.tmp / "v")


class TestReaders(Case):
    def test_stream_gives_the_plain_readers_tiles_and_reads_each_chunk_once(self):
        a, b = ft.open_source(self.vol), ft.open_source(self.vol)
        got = tiles(ft.stream_tiles(a, workers=4, batch=5, **WINDOW))
        ref = tiles(ft.naive_tiles(b, batch=5, **WINDOW))
        self.assertEqual(len(ref), 20)
        self.assertTrue(same(got, ref))
        self.assertEqual((a.stats.chunks, a.stats.missing, a.stats.bytes), (30, 1, 29 * 7 * C * C))
        self.assertEqual(b.stats.chunks, 4 * 20)
        self.assertAlmostEqual(b.stats.chunks / a.stats.chunks, ft.reuse_factor(32, 16, 4, 5, chunk=16))

    def test_tiles_hold_the_volumes_voxels(self):
        """Against the array itself, so an error shared by both readers would show."""
        g = ft.open_source(self.vol).grid
        full = np.zeros((Z, g.rows * C, g.cols * C), np.uint8)
        for cy in range(g.rows):
            for cx in range(g.cols):
                p = Path(self.vol) / f"0/{cy}/{cx}"
                if p.exists():
                    full[:, cy * C:(cy + 1) * C, cx * C:(cx + 1) * C] = np.fromfile(p, np.uint8).reshape(Z, C, C)
        full[:, g.height:], full[:, :, g.width:] = 0, 0       # the chunks are random to their end, the volume is not
        for (y, x), t in tiles(ft.stream_tiles(ft.open_source(self.vol), **WINDOW)).items():
            np.testing.assert_array_equal(t, full[2:9, y:y + 32, x:x + 32])

    def test_strides_tile_sizes_edges_and_threads(self):
        for tile, stride, rows, cols in ((32, 32, range(0, 5), range(0, 6)), (48, 16, range(1, 5), range(2, 6)),
                                         (16, 16, range(0, 5), range(0, 6)), (16, 32, range(0, 5), range(0, 6)),
                                         (48, 32, range(0, 3), range(5, 6))):
            for depth in (1, 9):
                kw = dict(rows=rows, cols=cols, tile=tile, stride=stride)
                got = tiles(ft.stream_tiles(ft.open_source(self.vol), depth=depth, **kw))
                self.assertTrue(got)
                self.assertTrue(same(got, tiles(ft.naive_tiles(ft.open_source(self.vol), workers=3, **kw))), kw)

    def ragged(self, stray=False):
        """A 5 x 11 volume in 8 x 8 chunks filled with 7 to their padding; stray adds a chunk past the volume."""
        root = self.tmp / f"ragged{stray}"
        root.mkdir()
        (root / ".zarray").write_text(json.dumps({
            "zarr_format": 2, "shape": [2, 5, 11], "chunks": [2, 8, 8], "dtype": "|u1", "compressor": None,
            "fill_value": 0, "order": "C", "filters": None}))
        for name in ("0.0.0", "0.0.1") + (("0.1.0", "0.0.2") if stray else ()):
            (root / name).write_bytes(b"\7" * 128)
        full = np.zeros((2, 32, 32), np.uint8)
        full[:, :5, :11] = 7
        return str(root), full

    def test_past_the_volumes_edge_is_zero(self):
        for stray in (False, True):
            vol, full = self.ragged(stray)
            for tile in (8, 16):
                kw = dict(rows=range(0, 1), cols=range(0, 2), tile=tile, stride=8)
                with served(vol) as url:
                    readers = {"naive": ft.naive_tiles(ft.open_source(vol), **kw),
                               "stream": ft.stream_tiles(ft.open_source(vol), **kw),
                               "http": ft.stream_tiles(ft.open_source(url), **kw)}
                    if urllib3 is not None:
                        readers["fast"] = ft.stream_tiles_fast(url, procs=2, conns=2, depth=2, **kw)
                        bands = ft.stream_tiles_fast(url, procs=2, conns=2, depth=2, bands=True, **kw)
                        readers["band"] = [ft.Batch(*b.tiles(8)) for b in bands]
                    for name, r in readers.items():
                        got = tiles(r)
                        self.assertEqual(len(got), 2)
                        for (y, x), t in got.items():
                            np.testing.assert_array_equal(t, full[:, y:y + tile, x:x + tile], f"{name} {tile} {stray}")

    def test_dot_separator_and_empty_tiles(self):
        vol = make(self.tmp / "dot", sep=".", hole=[(y, x) for y in range(5) for x in range(3)])
        kw = dict(rows=range(0, 4), cols=range(0, 5), tile=32, stride=16)
        got = tiles(ft.stream_tiles(ft.open_source(vol), **kw))
        self.assertEqual(len(got), 12)                    # columns 0 and 1 hold no stored chunk
        every = tiles(ft.stream_tiles(ft.open_source(vol), skip_empty=False, **kw))
        self.assertEqual(len(every), 20)
        self.assertFalse(every[(0, 0)].any())
        self.assertTrue(same(every, tiles(ft.naive_tiles(ft.open_source(vol), skip_empty=False, **kw))))

    def test_reuse_factor(self):
        self.assertEqual(ft.reuse_factor(256, 128), 4.0)
        self.assertAlmostEqual(ft.reuse_factor(256, 128, 2, 2), 16 / 9)
        self.assertEqual(ft.reuse_factor(256, 256, 7, 9), 1.0)
        self.assertEqual(ft.reuse_factor(384, 128), 9.0)
        for bad in ((250, 128), (256, 512), (0, 0)):
            with self.assertRaises(ft.FastTilesError):
                ft.reuse_factor(*bad)


class TestHttp(Case):
    def setUp(self):
        super().setUp()
        self.ref = tiles(ft.naive_tiles(ft.open_source(self.vol), **WINDOW))
        p = mock.patch.object(ft.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def test_http_source(self):
        with served(self.vol) as url:
            src = ft.open_source(url)
            self.assertTrue(same(tiles(ft.stream_tiles(src, **WINDOW)), self.ref))
            self.assertEqual((src.stats.chunks, src.stats.missing), (30, 1))

    @unittest.skipIf(urllib3 is None, "urllib3")
    def test_fast_reader_batches_and_bands(self):
        with served(self.vol) as url:
            for procs, depth in ((1, 1), (3, 2), (2, 40)):
                st = ft.Stats()
                got = tiles(ft.stream_tiles_fast(url, procs=procs, conns=2, depth=depth, stats=st, batch=3, **WINDOW))
                self.assertTrue(same(got, self.ref))
                self.assertEqual((st.chunks, st.missing, st.bytes), (30, 1, 29 * 7 * C * C))
            got, kept = {}, []
            for b in ft.stream_tiles_fast(url, procs=2, conns=2, depth=2, bands=True, **WINDOW):
                got.update((o, t) for t, o in zip(*b.tiles(16)))
                kept.append(b)
            self.assertTrue(same(got, self.ref))
            for b in kept:                               # a kept Band says so; it does not show newer rows
                with self.assertRaisesRegex(ft.FastTilesError, "expired"):
                    b.tiles(16)

    def test_failures_are_errors_not_zeros(self):
        """503, a false 404 and a short answer on every try stop each reader; an answer that recovers does not."""
        def always(status, body=b""):
            def answer(path, h):
                if path == "/0/1/1":
                    h.send(status, body)
                    return True
            return answer

        def short(path, h):
            if path == "/0/1/1":
                n = 7 * C * C
                h.send(206, bytes(n // 2), Content_Range=f"bytes {2 * C * C}-{9 * C * C - 1}/{Z * C * C}")
                return True

        def cut(path, h):                                 # the stored object itself is cut off
            if path == "/0/1/1":
                h.send(206, bytes(7 * C * C), Content_Range=f"bytes {2 * C * C}-{9 * C * C - 1}/{9 * C * C}")
                return True

        false = b"<Error><Code>InternalError</Code></Error>"
        for answer in (always(503), always(404, false), always(200, bytes(Z * C * C)), short, cut):
            with served(self.vol, answer) as url:
                with self.assertRaisesRegex(ft.FastTilesError, "no usable answer in 8 tries"):
                    tiles(ft.stream_tiles(ft.open_source(url), **WINDOW))
                if urllib3 is not None:
                    with self.assertRaisesRegex(ft.FastTilesError, "no usable answer in 8 tries"):
                        tiles(ft.stream_tiles_fast(url, procs=2, conns=2, depth=2, **WINDOW))
        seen = []

        def flaky(path, h):
            if path == "/0/1/1" and len(seen) < 3:
                seen.append(path)
                h.send(*((404, false) if len(seen) == 2 else (503, b"")))
                return True

        with served(self.vol, flaky) as url:
            self.assertTrue(same(tiles(ft.stream_tiles(ft.open_source(url), **WINDOW)), self.ref))
            seen.clear()
            if urllib3 is not None:
                got = tiles(ft.stream_tiles_fast(url, procs=2, conns=2, depth=2, **WINDOW))
                self.assertTrue(same(got, self.ref))

    def test_no_volume_at_the_address(self):
        with served(self.tmp) as url:
            with self.assertRaisesRegex(ft.FastTilesError, "the server has no .zarray here"):
                ft.open_source(url)

    @unittest.skipIf(urllib3 is None, "urllib3")
    def test_fast_reader_refuses_a_folder_and_a_ring_that_does_not_fit(self):
        with self.assertRaisesRegex(ft.FastTilesError, "use stream_tiles for a folder"):
            tiles(ft.stream_tiles_fast(self.vol, **WINDOW))
        with served(self.vol) as url, mock.patch.object(ft, "_shm_free", return_value=1000):
            with self.assertRaisesRegex(ft.FastTilesError, "/dev/shm has 1000"):
                tiles(ft.stream_tiles_fast(url, **WINDOW))
        self.assertEqual(ft.ring_bytes(range(0, 5), 7, 32, 16, 2), 5 * 6 * 7 * 16 * 16)


class TestRefusals(Case):
    def test_a_cut_off_or_empty_chunk_is_an_error(self):
        p = Path(self.vol) / "0/1/1"
        whole = p.read_bytes()
        for n in (0, 100, len(whole) - 1, len(whole) + 1):    # one byte short is past the layers asked for
            p.write_bytes((whole + b"\0")[:n])
            for reader in (ft.stream_tiles, ft.naive_tiles):
                with self.assertRaisesRegex(ft.FastTilesError, "cut off or not this volume's"):
                    tiles(reader(ft.open_source(self.vol), **WINDOW))

    def test_volumes_it_cannot_read(self):
        for i, (bad, why) in enumerate((({"dtype": "<u2"}, "must be"), ({"compressor": {"id": "zstd"}}, "must be"),
                                        ({"order": "F"}, "must be"), ({"chunks": [4, C, C]}, "every layer"),
                                        ({"chunks": [Z, C, 8]}, "every layer"), ({"fill_value": 7}, "fill_value 7"),
                                        ({"zarr_format": 3}, "zarr v2 array"), ({"shape": [Z, 80]}, "zarr v2 array"))):
            with self.assertRaisesRegex(ft.FastTilesError, why):
                ft.open_source(make(self.tmp / f"bad{i}", **bad))
        for text in ("", "{", "[]", '{"zarr_format": 2}'):
            with self.assertRaisesRegex(ft.FastTilesError, "not zarr v2 metadata"):
                ft.parse_grid(text)
        with self.assertRaisesRegex(ft.FastTilesError, "no readable .zarray"):
            ft.open_source(self.tmp / "nowhere")

    def test_windows_it_cannot_read(self):
        for change in (dict(rows=range(0, 6)), dict(rows=range(2, 2)), dict(cols=range(0, 4, 2)), dict(layers=(3, 3)),
                       dict(layers=(0, Z + 1)), dict(tile=24), dict(tile=16 * 99), dict(stride=0)):
            for reader in (ft.stream_tiles, ft.naive_tiles):
                with self.assertRaises(ft.FastTilesError):
                    tiles(reader(ft.open_source(self.vol), **{**WINDOW, **change}))


class TestCheck(Case):
    ARGS = ["--tile", "32", "--stride", "16", "--rows", "0", "4", "--cols", "0", "5"]

    def run_main(self, vol, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ft.main(["check", str(vol), *self.ARGS, *extra])
        return code, out.getvalue(), err.getvalue()

    def test_same_tiles(self):
        code, out, _ = self.run_main(self.vol, "--json")
        rec = json.loads(out)
        self.assertEqual((code, rec["same"], rec["tiles"]), (0, True, 20))
        self.assertEqual(rec["readers"]["naive_tiles"]["chunk_reads"], 80)
        self.assertEqual(rec["readers"]["stream_tiles"]["chunk_reads"], 30)
        self.assertEqual(len(rec["readers"]["stream_tiles"]["seconds"]), 3)
        self.assertIn("the same bytes from every reader", self.run_main(self.vol)[1])

    @unittest.skipIf(urllib3 is None, "urllib3")
    def test_fast_over_http(self):
        with served(self.vol) as url:
            code, out, _ = self.run_main(url, "--json", "--fast", "--procs", "2", "--conns", "2", "--repeats", "1")
        self.assertEqual((code, json.loads(out)["readers"]["stream_tiles_fast"]["chunk_reads"]), (0, 30))

    def test_a_reader_that_gives_tiles_twice_or_out_of_order_fails(self):
        real = ft.stream_tiles

        def backward(*a, **kw):
            return iter([ft.Batch(b.tiles[::-1], b.origins[::-1]) for b in real(*a, **kw)][::-1])

        def twice(*a, **kw):
            return (b for b in list(real(*a, **kw)) for _ in range(2))

        for name, bad in (("backward", backward), ("twice", twice)):
            with self.subTest(name), mock.patch.object(ft, "stream_tiles", bad):
                code, out, _ = self.run_main(self.vol, "--repeats", "0")
                self.assertEqual(code, 1, out)
                self.assertIn("NOT the same", out)

    def test_a_reader_that_is_off_by_one_voxel_fails(self):
        real = ft.stream_tiles

        def off(*a, **kw):
            for b in real(*a, **kw):
                b.tiles[0, 0, 0, 0] ^= 1
                yield b

        with mock.patch.object(ft, "stream_tiles", off):
            code, out, _ = self.run_main(self.vol)
        self.assertEqual(code, 1)
        self.assertIn("NOT the same", out)
        self.assertNotIn("seconds", out)                  # a wrong reader gets no speed

    def test_an_empty_window_is_no_pass_and_has_no_speed(self):
        vol = make(self.tmp / "empty", hole=[(y, x) for y in range(5) for x in range(6)])
        code, out, _ = self.run_main(vol, "--json")
        rec = json.loads(out)
        self.assertEqual((code, rec["same"], rec["tiles"]), (1, False, 0))
        self.assertIsNone(rec["readers"]["stream_tiles"]["seconds"])
        code, out, _ = self.run_main(vol)
        self.assertEqual(code, 1)
        self.assertIn("nothing was compared", out)
        self.assertNotIn("seconds", out)

    def test_bad_input_is_one_line_and_exit_2(self):
        (Path(self.vol) / "0/1/1").write_bytes(b"")
        for vol, extra in ((self.vol, ()), (self.tmp / "nowhere", ()), (self.vol, ("--layers", "5", "99"))):
            code, out, err = self.run_main(vol, *extra)
            self.assertEqual((code, out), (2, ""))
            self.assertRegex(err, r"\Afasttiles: [^\n]+\n\Z")

    def test_nothing_is_written(self):
        before = sorted(os.walk(self.tmp))
        self.run_main(self.vol)
        self.assertEqual(sorted(os.walk(self.tmp)), before)


if __name__ == "__main__":
    unittest.main()
