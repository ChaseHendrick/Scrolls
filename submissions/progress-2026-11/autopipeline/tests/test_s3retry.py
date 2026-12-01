"""A 404 is a missing key only when S3 says NoSuchKey (kit/s3retry.py)."""

import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import vc3d_fakes as fakes  # noqa: E402

from kit import fetch, s3retry, vc3d_audit  # noqa: E402

BUCKET = b"<?xml version='1.0'?><Error><Code>NoSuchBucket</Code><Message>x</Message></Error>"
NOKEY = b"<Error><Code>NoSuchKey</Code></Error>"


def http_error(code, body):
    return urllib.error.HTTPError("https://bucket.example/k", code, "x", {}, io.BytesIO(body))


class Opener:
    """Answers from a list: bytes are a 200 body, an int and body an HTTPError."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def __call__(self, req, timeout=None):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, tuple):
            raise http_error(*a)
        return io.BytesIO(a)


class TestCodes(unittest.TestCase):
    def test_error_codes(self):
        self.assertEqual(s3retry.error_code(BUCKET), "NoSuchBucket")
        self.assertEqual(s3retry.error_code("<Code> NoSuchKey </Code>"), "NoSuchKey")
        self.assertIsNone(s3retry.error_code(b""))
        self.assertIsNone(s3retry.error_code(b"<html>not found</html>"))
        self.assertTrue(s3retry.false_404(404, BUCKET))
        self.assertFalse(s3retry.false_404(404, NOKEY))
        self.assertFalse(s3retry.false_404(404, b"plain not found"))   # a server that is not S3: missing
        self.assertFalse(s3retry.false_404(403, BUCKET))

    def test_remote_zarr_is_refused(self):
        for url in ("https://a/b.zarr", "s3://bucket/x.zarr", "GS://b/c"):
            with self.assertRaises(ValueError):
                s3retry.refuse_remote(url)
        self.assertEqual(s3retry.refuse_remote("/data/x.zarr"), "/data/x.zarr")


class TestOpenUrl(unittest.TestCase):
    def test_false_404s_are_asked_again(self):
        op, count = Opener([(404, BUCKET), (404, BUCKET), b"data"]), {}
        resp = s3retry.open_url("u", op, sleep=lambda s: None, counter=count)
        self.assertEqual((resp.read(), op.calls, count["false_404"]), (b"data", 3, 2))

    def test_a_missing_key_is_raised_at_once_with_its_body(self):
        op = Opener([(404, NOKEY), b"never"])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            s3retry.open_url("u", op, sleep=lambda s: None)
        self.assertEqual((op.calls, cm.exception.read()), (1, NOKEY))

    def test_a_false_404_every_time_is_not_a_missing_key(self):
        op = Opener([(404, BUCKET)] * 4)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            s3retry.open_url("u", op, tries=4, sleep=lambda s: None)
        self.assertEqual(op.calls, 4)
        self.assertIn("not taken as a missing key", str(cm.exception.reason))

    def test_tries_below_one_still_asks_once(self):
        # as the relay and the store audit do, fewer than one try is taken as one, never as no request at all
        for tries in (0, -3):
            op = Opener([b"data"])
            resp = s3retry.open_url("u", op, tries=tries, sleep=lambda s: None)
            self.assertEqual((resp.read(), op.calls), (b"data", 1))
            op = Opener([(404, BUCKET)])
            with self.assertRaises(urllib.error.HTTPError) as cm:
                s3retry.open_url("u", op, tries=tries, sleep=lambda s: None)
            self.assertIn("not taken as a missing key", str(cm.exception.reason))
            state, _ = s3retry.key_state("https://bucket.example/k", Opener([(404, BUCKET)]), tries=tries,
                                         sleep=lambda s: None)
            self.assertEqual(state, s3retry.UNKNOWN)

    def test_other_errors_pass_through(self):
        op = Opener([(500, b"oops")])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            s3retry.open_url("u", op, sleep=lambda s: None)
        self.assertEqual((cm.exception.code, op.calls), (500, 1))


class Flaky:
    """Fails with each exception in turn, raised when opened ("open", exc) or while the body is read
    ("read", exc), then answers body."""

    def __init__(self, failures, body=b"0123456789"):
        self.failures, self.body, self.calls = list(failures), body, 0

    def __call__(self, req, timeout=None):
        self.calls += 1
        if self.failures:
            when, exc = self.failures.pop(0)
            if when == "open":
                raise exc
            return _BadBody(self.body[:3], exc)
        return _Body(self.body)


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class _BadBody(_Body):
    def __init__(self, head, exc):
        super().__init__(head)
        self.exc = exc

    def read(self, *a):
        raise self.exc


def reset():
    return ConnectionResetError(54, "Connection reset by peer")


class TestTransient(unittest.TestCase):
    """A reset, aborted or refused connection, a timeout or a cut body is asked again (12 Nov 2026: one reset
    ended the frozen run unwrap3d-dev-1112 after 31 s); an HTTP answer never is, beyond a false 404."""

    def test_which_failures_are_transient(self):
        import errno
        import http.client
        import socket
        yes = [reset(), ConnectionAbortedError(), ConnectionRefusedError(), TimeoutError(), socket.timeout("t"),
               http.client.IncompleteRead(b"abc", 7), http.client.RemoteDisconnected("closed"),
               OSError(errno.ECONNRESET, "reset"), OSError(errno.ETIMEDOUT, "timed out"),
               urllib.error.URLError(reset()), urllib.error.URLError(socket.timeout("timed out")),
               urllib.error.URLError(ConnectionRefusedError(61, "refused"))]
        no = [http_error(500, b"oops"), http_error(503, b"slow down"), http_error(404, NOKEY),
              urllib.error.URLError("unknown url type"), urllib.error.URLError(socket.gaierror(8, "no host")),
              OSError(errno.ENOENT, "no file"), ValueError("x"), http.client.InvalidURL("x")]
        for exc in yes:
            self.assertTrue(s3retry.transient(exc), repr(exc))
        for exc in no:
            self.assertFalse(s3retry.transient(exc), repr(exc))

    def test_open_url_asks_again_after_a_reset(self):
        op, count = Flaky([("open", urllib.error.URLError(reset())), ("open", TimeoutError())]), {}
        resp = s3retry.open_url("u", op, sleep=lambda s: None, counter=count)
        self.assertEqual((resp.read(), op.calls, count["transient"]), (b"0123456789", 3, 2))

    def test_the_same_backoff_and_tries(self):
        waits = []
        op = Flaky([("open", urllib.error.URLError(reset()))] * 20)
        with self.assertRaises(urllib.error.URLError) as cm:
            s3retry.open_url("u", op, sleep=waits.append)
        self.assertIsInstance(cm.exception.reason, ConnectionResetError)
        self.assertEqual(op.calls, s3retry.TRIES)
        self.assertEqual(waits, [s3retry._backoff(a) for a in range(s3retry.TRIES - 1)])
        op = Flaky([("open", reset())] * 3)
        with self.assertRaises(ConnectionResetError):
            s3retry.open_url("u", op, tries=3, sleep=lambda s: None)
        self.assertEqual(op.calls, 3)

    def test_http_answers_are_not_retried(self):
        for code, body in ((500, b"oops"), (503, b"slow"), (403, b"denied"), (404, NOKEY)):
            for call in (s3retry.open_url, s3retry.read_url):
                op = Opener([(code, body), b"data"])
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    call("u", op, sleep=lambda s: None)
                self.assertEqual((cm.exception.code, op.calls), (code, 1))

    def test_other_failures_are_not_retried(self):
        import socket
        for exc in (urllib.error.URLError(socket.gaierror(8, "no host")), ValueError("bad url")):
            op = Flaky([("open", exc)])
            with self.assertRaises(type(exc)):
                s3retry.read_url("u", op, sleep=lambda s: None)
            self.assertEqual(op.calls, 1)

    def test_read_url_asks_again_when_the_body_is_cut(self):
        import http.client
        op, count = Flaky([("read", http.client.IncompleteRead(b"012", 7)), ("read", reset()),
                           ("open", urllib.error.URLError(reset())), ("open", TimeoutError())]), {}
        self.assertEqual(s3retry.read_url("u", op, sleep=lambda s: None, counter=count), b"0123456789")
        self.assertEqual((op.calls, count["transient"]), (5, 4))
        op = Flaky([("read", reset())] * 4)
        with self.assertRaises(ConnectionResetError):
            s3retry.read_url("u", op, tries=4, sleep=lambda s: None)
        self.assertEqual(op.calls, 4)

    def test_read_url_mixes_false_404s_and_resets_in_one_budget(self):
        calls = []

        def op(req, timeout=None):
            calls.append(1)
            if len(calls) == 1:
                raise http_error(404, BUCKET)
            if len(calls) == 2:
                raise urllib.error.URLError(reset())
            return _Body(b"ok")
        count = {}
        self.assertEqual(s3retry.read_url("u", op, sleep=lambda s: None, counter=count), b"ok")
        self.assertEqual(count, {"false_404": 1, "transient": 1})

    def test_a_cut_body_from_a_real_server_is_asked_again(self):
        import http.server
        import threading
        hits = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", "10")
                self.end_headers()
                self.wfile.write(b"012" if len(hits) == 1 else b"0123456789")
                self.wfile.flush()
                self.close_connection = True

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}/k"
            count = {}
            got = s3retry.read_url(url, fakes.no_proxy_opener(), timeout=10, sleep=lambda s: None, counter=count)
            self.assertEqual((got, len(hits), count), (b"0123456789", 2, {"transient": 1}))
        finally:
            srv.shutdown()
            srv.server_close()


class TestDownloadKeepsNoPart(unittest.TestCase):
    """kit.autopipe.download (and kit.surfbench._download, every CT fetch of a meshrace run) writes dest only
    from a body read in full: a cut body is fetched again, and a fetch that fails every try leaves no file."""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        p = mock.patch.object(s3retry, "_backoff", return_value=0)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_a_reset_then_a_cut_body_then_the_chunk(self):
        import http.client
        from kit import autopipe, surfbench
        op = Flaky([("open", urllib.error.URLError(reset())), ("read", http.client.IncompleteRead(b"012", 7))])
        dest = self.d / "PHerc0172" / "c" / "0" / "26" / "28" / "56"
        self.assertTrue(surfbench._download("https://bucket.example/PHerc0172/c/0/26/28/56", dest, op))
        self.assertEqual((dest.read_bytes(), op.calls), (b"0123456789", 3))
        self.assertEqual(sorted(p.name for p in dest.parent.iterdir()), ["56"])
        op = Flaky([("read", reset())])
        self.assertTrue(autopipe.download("https://bucket.example/k", self.d / "k", op))
        self.assertEqual((self.d / "k").read_bytes(), b"0123456789")

    def test_failing_every_try_leaves_no_file(self):
        from kit import surfbench
        op = Flaky([("read", reset())] * s3retry.TRIES)
        dest = self.d / "x" / "56"
        with self.assertRaises(surfbench.BenchError) as cm:
            surfbench._download("https://bucket.example/PHerc0172/x/56", dest, op)
        self.assertIn("Connection reset", str(cm.exception))
        self.assertEqual(op.calls, s3retry.TRIES)
        self.assertFalse(dest.exists())
        self.assertEqual(list(dest.parent.iterdir()) if dest.parent.exists() else [], [])

    def test_a_missing_chunk_is_still_optional(self):
        from kit import surfbench
        op = Opener([(404, NOKEY)])
        self.assertFalse(surfbench._download("https://bucket.example/PHerc0172/x/1", self.d / "1", op,
                                             optional=True))
        self.assertEqual(op.calls, 1)


class TestAgainstAServer(unittest.TestCase):
    """A local server that answers like S3, false 404s included."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "k").write_bytes(b"0123456789")
        self.opener = fakes.no_proxy_opener()

    def tearDown(self):
        self.tmp.cleanup()

    def test_key_state(self):
        with fakes.S3LikeServer(self.d, false=2, always_false={"bad"}) as srv:
            st = lambda key: s3retry.key_state(f"{srv.url}/{key}", self.opener, sleep=lambda s: None)[0]  # noqa
            self.assertEqual(st("k"), s3retry.PRESENT)
            self.assertEqual(st("gone"), s3retry.MISSING)
            self.assertEqual(st("bad"), s3retry.UNKNOWN)
            self.assertEqual(srv.hits["k"], 3)   # two false 404s, then the byte

    def test_audit_store_retries_and_confirms(self):
        with fakes.S3LikeServer(self.d, false=1, always_false={"bad"}) as srv:
            store = vc3d_audit.HttpStore(srv.url, rate=0, opener=self.opener, false_404_tries=3)
            self.assertEqual(store.read("k", 2, 3), b"234")
            self.assertIsNone(store.read("gone"))
            with self.assertRaises(vc3d_audit.AuditError):
                store.read("bad")
            self.assertEqual(store.states(["k", "gone", "bad"]),
                             {"k": "present", "gone": "missing", "bad": "unknown"})
            self.assertGreaterEqual(store.false_404s, 3)

    def test_fetch_survives_false_404s(self):
        listing = ("<ListBucketResult><Contents><Key>p/a.zarr/k</Key><Size>10</Size></Contents>"
                   "</ListBucketResult>")
        (self.d / "p" / "a.zarr").mkdir(parents=True)
        (self.d / "p" / "a.zarr" / "k").write_bytes(b"0123456789")
        with fakes.S3LikeServer(self.d, false=3) as srv:
            def opener(url, timeout=None):
                if "list-type=2" in str(url):
                    return io.BytesIO(listing.encode())
                return self.opener(url, timeout=timeout)
            out = self.d / "out"
            self.assertEqual(fetch.fetch_prefix("p/a.zarr", out, workers=1, opener=opener, base=srv.url),
                             (1, 10, 10))
            self.assertEqual((out / "k").read_bytes(), b"0123456789")


class TestLazyNetworkImports(unittest.TestCase):
    """`python -m kit` imports s3retry, fetch and scancatalog; urllib.request and http.client (about 30 ms
    with ssl and email) load only when a request is made."""

    def test_importing_does_not_load_the_http_stack(self):
        import subprocess
        code = ("import sys\nfrom kit import fetch, s3retry, scancatalog\n"
                "print(','.join(m for m in ('urllib.request', 'http.client', 'concurrent.futures') if m in sys.modules))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                             cwd=str(Path(__file__).resolve().parents[1]))
        self.assertEqual(out.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
