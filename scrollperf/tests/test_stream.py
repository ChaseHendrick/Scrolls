"""Tests for scrollperf.stream. No network: arrays are built in a tmp dir and served on 127.0.0.1."""
from __future__ import annotations

import functools
import http.server
import json
import os
import sys
import threading

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

from scrollperf import stream  # noqa: E402
from scrollperf.stream import (  # noqa: E402
    Checksum,
    ChunkFetcher,
    ZarrArrayInfo,
    bench,
    merge,
    plan_chunks,
    read_region,
)

SHAPE = (40, 35, 50)
CHUNK = 16
DELETED = [(0, 0, 0), (1, 2, 3), (2, 1, 0), (0, 2, 2)]


def _ref(shape=SHAPE, dtype=np.uint8, seed=1):
    rng = np.random.default_rng(seed)
    return rng.integers(1, 250, size=shape).astype(dtype)


def _write_chunks(root, ref, key_fn, deleted=()):
    grid = [-(-s // CHUNK) for s in ref.shape]
    for idx in np.ndindex(*grid):
        if idx in deleted:
            continue
        block = np.zeros((CHUNK,) * 3, dtype=ref.dtype)
        sl = tuple(slice(i * CHUNK, min((i + 1) * CHUNK, s)) for i, s in zip(idx, ref.shape))
        part = ref[sl]
        block[tuple(slice(0, n) for n in part.shape)] = part
        path = os.path.join(root, *key_fn(idx).split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(block.astype(block.dtype.newbyteorder("<")).tobytes())


def _masked(ref, deleted):
    exp = ref.copy()
    for idx in deleted:
        exp[tuple(slice(i * CHUNK, (i + 1) * CHUNK) for i in idx)] = 0
    return exp


def make_v2(root, sep="/", deleted=DELETED):
    ref = _ref()
    os.makedirs(root, exist_ok=True)
    meta = {"zarr_format": 2, "shape": list(SHAPE), "chunks": [CHUNK] * 3, "dtype": "|u1", "compressor": None,
            "fill_value": 0, "filters": None, "order": "C", "dimension_separator": sep}
    with open(os.path.join(root, ".zarray"), "w") as f:
        json.dump(meta, f)
    _write_chunks(root, ref, lambda idx: sep.join(map(str, idx)), deleted)
    return _masked(ref, deleted)


def make_v3(root, deleted=((1, 1, 1),)):
    ref = _ref(dtype=np.uint16, seed=2) * 200
    os.makedirs(root, exist_ok=True)
    meta = {"zarr_format": 3, "node_type": "array", "shape": list(SHAPE), "data_type": "uint16",
            "chunk_grid": {"name": "regular", "configuration": {"chunk_shape": [CHUNK] * 3}},
            "chunk_key_encoding": {"name": "default", "configuration": {"separator": "/"}},
            "fill_value": 0, "codecs": [{"name": "bytes", "configuration": {"endian": "little"}}],
            "attributes": {}, "dimension_names": None}
    with open(os.path.join(root, "zarr.json"), "w") as f:
        json.dump(meta, f)
    _write_chunks(root, ref, lambda idx: "c/" + "/".join(map(str, idx)), deleted)
    return _masked(ref, deleted)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    root = tmp_path_factory.mktemp("zarr")
    exp2 = make_v2(str(root / "v2.zarr"))
    exp2dot = make_v2(str(root / "v2dot.zarr"), sep=".")
    exp3 = make_v3(str(root / "v3.zarr"))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    httpd.daemon_threads = True
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield {"root": str(root), "base": base, "v2": exp2, "v2dot": exp2dot, "v3": exp3}
    httpd.shutdown()


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")


def test_info_v2(served):
    info = ZarrArrayInfo.from_url(served["base"] + "/v2.zarr/")
    assert info.shape == SHAPE and info.chunks == (16, 16, 16) and info.dtype == np.uint8
    assert info.grid == (3, 3, 4) and info.n_chunks == 36 and info.chunk_nbytes == 4096
    assert info.chunk_key((0, 10, 15)) == "0/10/15"
    dot = ZarrArrayInfo.from_url(os.path.join(served["root"], "v2dot.zarr"))
    assert dot.chunk_key((1, 2, 3)) == "1.2.3"
    v3 = ZarrArrayInfo.from_url("file://" + os.path.join(served["root"], "v3.zarr"))
    assert v3.zarr_format == 3 and v3.chunk_key((1, 2, 3)) == "c/1/2/3" and v3.dtype.itemsize == 2


@pytest.mark.parametrize("split", ["contiguous", "strided"])
@pytest.mark.parametrize("n", [1, 2, 3, 7, 36, 50])
def test_plan_sharding_exact(served, n, split):
    info = ZarrArrayInfo.from_url(os.path.join(served["root"], "v2.zarr"))
    full = plan_chunks(info, split=split)
    assert len(full) == 36 and len(set(full)) == 36
    parts = [plan_chunks(info, shard=(i, n), split=split) for i in range(n)]
    flat = [c for p in parts for c in p]
    assert sorted(flat) == sorted(full) and len(flat) == len(set(flat))
    if split == "contiguous":
        assert flat == full
    sampled = plan_chunks(info, sample=10, seed=5)
    assert sampled == plan_chunks(info, sample=10, seed=5) and len(sampled) == 10
    assert sampled != plan_chunks(info, sample=10, seed=6)
    sp = [c for i in range(n) for c in plan_chunks(info, sample=10, seed=5, shard=(i, n), split=split)]
    assert sorted(sp) == sorted(sampled)


def test_plan_box_order_limit(served):
    info = ZarrArrayInfo.from_url(os.path.join(served["root"], "v2.zarr"))
    got = plan_chunks(info, box="0:17,16:32,:")
    assert got == [(z, 1, x) for z in (0, 1) for x in range(4)]
    xyz = plan_chunks(info, order="xyz")
    assert xyz[:3] == [(0, 0, 0), (1, 0, 0), (2, 0, 0)] and sorted(xyz) == sorted(plan_chunks(info))
    assert plan_chunks(info, limit=5) == plan_chunks(info)[:5]
    with pytest.raises(ValueError):
        plan_chunks(info, shard=(3, 3))


@pytest.mark.parametrize("backend", ["threads", "async"])
@pytest.mark.parametrize("name", ["v2", "v2dot", "v3"])
def test_read_http_matches_reference(served, name, backend):
    info = ZarrArrayInfo.from_url(f"{served['base']}/{name}.zarr")
    got = read_region(info, workers=8, backend=backend)
    np.testing.assert_array_equal(got, served[name])
    sub = read_region(info, box="5:30,3:33,10:49", workers=3, backend=backend)
    np.testing.assert_array_equal(sub, served[name][5:30, 3:33, 10:49])


def test_missing_counted_as_missing(served):
    info = ZarrArrayInfo.from_url(served["base"] + "/v2.zarr")
    res = list(ChunkFetcher(info, workers=4).iter_chunks(plan_chunks(info)))
    missing = sorted(r.index for r in res if r.status == "missing")
    assert missing == sorted(DELETED)
    assert all(r.data is None and r.nbytes == 0 for r in res if r.status == "missing")
    present = [r for r in res if r.status == "present"]
    assert len(present) == 32 and all(r.data.base is not None for r in present)  # zero-copy views
    rec = bench(info, plan_chunks(info), workers=4, progress=False)
    assert rec["chunks_missing"] == 4 and rec["chunks_present"] == 32 and rec["chunks_errored"] == 0
    assert rec["bytes_fetched"] == 32 * 4096


def test_checksum_independent_of_workers_and_order(served):
    info = ZarrArrayInfo.from_url(served["base"] + "/v2.zarr")
    idx = plan_chunks(info)
    a = bench(info, idx, workers=1, progress=False)["checksum"]
    b = bench(info, idx[::-1], workers=16, progress=False)["checksum"]
    c = bench(info, idx, workers=5, backend="async", progress=False)["checksum"]
    assert a == b == c
    parts = [bench(info, plan_chunks(info, shard=(i, 3), split="strided"), plan={"shard": (i, 3)}, workers=2, progress=False)
             for i in range(3)]
    m = merge(parts)
    assert m["checksum"] == a and m["shards_complete"] and m["n_chunks"] == 36
    # The checksum depends on content: a different array gives a different value.
    other = Checksum()
    other.add((0, 0, 0), 123)
    assert other.hex != Checksum().hex


def test_retry_then_error_on_5xx(tmp_path):
    hits = {"n": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits["n"] += 1
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        info = ZarrArrayInfo(f"http://127.0.0.1:{httpd.server_address[1]}/a", (16,), (16,), "u1")
        r = ChunkFetcher(info, retries=2, backoff=0.001).fetch((0,))
        assert r.status == "error" and r.attempts == 3 and hits["n"] == 3
    finally:
        httpd.shutdown()


def test_corrupt_chunk_fails_control(tmp_path, capsys):
    import stream_bench  # noqa: PLC0415

    root = str(tmp_path / "bad.zarr")
    make_v2(root)
    path = os.path.join(root, "1", "1", "1")
    with open(path, "r+b") as f:
        f.truncate(1000)
    info = ZarrArrayInfo.from_url(root)
    res = {r.index: r for r in ChunkFetcher(info).iter_chunks(plan_chunks(info))}
    assert res[(1, 1, 1)].status == "error" and "expected 4096" in res[(1, 1, 1)].error
    rc = stream_bench.main(["run", root, "--quiet", "--baselines", "zarr", "--workers", "4"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 1 and out["controls"]["pass"] is False
    assert out["controls"]["no_errors"]["pass"] is False


def test_bench_cli_controls_pass_and_keys(served, tmp_path, capsys):
    import stream_bench  # noqa: PLC0415

    url = served["base"] + "/v2.zarr"
    outs = []
    for i in range(3):
        p = str(tmp_path / f"s{i}.json")
        rc = stream_bench.main(["run", url, "--quiet", "--shard", f"{i}/3", "--workers", "4", "--out", p,
                                "--baselines", "zarr,zarr-slice,tensorstore"])
        rec = json.loads(capsys.readouterr().out)
        assert rc == 0, rec["controls"]
        assert rec["controls"]["checksum_vs_zarr_seq"]["pass"] and rec["controls"]["bytes_accounting"]["pass"]
        assert rec["runs"]["zarr_slice"]["status"] == "ok"  # each contiguous third is one z slab, a full box
        assert rec["runs"]["tensorstore"]["status"] in ("ok", "skipped")
        outs.append(p)
    ours = rec["runs"]["ours"]
    for k in ("schema", "url", "shard", "plan", "settings", "host", "n_chunks", "chunks_present", "chunks_missing",
              "chunks_errored", "bytes_fetched", "wall_s", "t_start_unix", "t_end_unix", "gbps_total", "steady",
              "timeline_gbps", "latency_ms", "cpu_s", "checksum"):
        assert k in ours, k
    for k in ("p50", "p95", "p99"):
        assert ours["latency_ms"][k] is not None
    for k in ("cpu_count", "python", "libraries"):
        assert k in ours["host"]
    rc = stream_bench.main(["merge", *outs])
    m = json.loads(capsys.readouterr().out)
    full = bench(ZarrArrayInfo.from_url(url), workers=4, progress=False)
    assert rc == 0 and m["checksum"] == full["checksum"] and m["chunks_present"] == 32 and m["controls_pass"] is True


def test_v3_bench_control(served, capsys):
    import stream_bench  # noqa: PLC0415

    rc = stream_bench.main(["run", served["base"] + "/v3.zarr", "--quiet", "--baselines", "zarr", "--sample", "10", "--seed", "3"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["controls"]["pass"] is True and out["runs"]["ours"]["n_chunks"] == 10


def test_merge_arithmetic():
    def rec(i, n, b, t0, t1, steady, ck):
        return {"url": "u", "shard": [i, n], "plan": {"shard": [i, n]}, "n_chunks": 10, "chunks_present": 8,
                "chunks_missing": 2, "chunks_errored": 0, "bytes_fetched": b, "t_start_unix": t0, "t_end_unix": t1,
                "steady": {"gbps": steady}, "gbps_total": 1.0, "checksum": f"{ck:016x}", "checksum_count": 10,
                "cpu_s": {"total": 1.5}}

    m = merge([rec(0, 2, 4e9, 100.0, 104.0, 1.2, 2**64 - 1), rec(1, 2, 6e9, 101.0, 105.0, 1.8, 5)])
    assert m["bytes_fetched"] == 10e9 and m["span_s"] == 5.0 and m["gbps_aggregate"] == 2.0
    assert m["gbps_steady_sum"] == 3.0 and m["checksum"] == f"{4:016x}" and m["shards_complete"]
    m2 = merge([rec(0, 3, 1, 0.0, 1.0, 1.0, 0), rec(0, 3, 1, 0.0, 1.0, 1.0, 0)])
    assert not m2["shards_complete"] and m2["missing_shards"] == [1, 2] and m2["duplicate_shards"] == [0]


def test_no_kit_import():
    src = open(stream.__file__).read()
    assert "import kit" not in src and "from kit" not in src
    for path in (stream.__file__, os.path.join(ROOT, "bench", "stream_bench.py"), __file__):
        text = open(path, encoding="utf-8").read()
        assert "\u2014" not in text and "\u2013" not in text


def test_known_present_skips_requests_and_keeps_checksum(served):
    """With the listing of present chunks, absent chunks are answered as fill with no request, the checksum is
    unchanged, and a wrong listing (a present chunk left out) changes the checksum, so the control can fail."""
    from scrollperf.stream import s3_location
    info = ZarrArrayInfo.from_url(served["base"] + "/v2.zarr")
    idx = plan_chunks(info)
    full = bench(info, idx, workers=4, progress=False)
    present = [i for i in idx if tuple(i) not in set(map(tuple, DELETED))]
    listed = bench(info, idx, workers=4, progress=False, known_present=present)
    assert listed["checksum"] == full["checksum"] and listed["chunks_missing"] == 4
    assert listed["retries_total"] == 0   # chunks answered from the listing count no retries (not -1 each)
    assert listed["bytes_fetched"] == full["bytes_fetched"]
    wrong = bench(info, idx, workers=4, progress=False, known_present=present[1:])
    assert wrong["checksum"] != full["checksum"]
    assert s3_location("https://my-bucket.s3.us-east-1.amazonaws.com/A/v.zarr/0") == (
        "https://my-bucket.s3.us-east-1.amazonaws.com", "my-bucket", "A/v.zarr/0/")
    assert s3_location(served["base"] + "/v2.zarr") is None


def test_merge_keeps_retries_concurrency_and_error_kinds():
    base = {"url": "u", "plan": {"shard": [0, 2]}, "shard": [0, 2], "n_chunks": 2, "chunks_present": 1, "chunks_missing": 1,
            "chunks_errored": 1, "bytes_fetched": 10, "bytes_voxels": 20, "t_start_unix": 0.0, "t_end_unix": 1.0,
            "checksum": "0" * 16, "checksum_count": 1, "retries_total": 3, "settings": {"workers": 16},
            "errors": [{"index": [0, 0, 0], "error": "gave up after 11 tries: HTTP 503"}]}
    other = dict(base, plan={"shard": [1, 2]}, shard=[1, 2], retries_total=-2, errors=[])
    m = merge([base, other])
    assert m["retries_total"] == 3 and m["requests_in_flight"] == 32
    assert m["errors_kept_by_kind"] == {"gave up after 11 tries: HTTP 503": 1}
    assert "hostname" not in __import__("scrollperf.stream", fromlist=["host_info"]).host_info()


class _Scripted(http.server.BaseHTTPRequestHandler):
    """Two chunks of 7s; chunk 0/0/1 answers the scripted (status, body) pairs first, then its data."""

    def do_GET(self):
        srv = self.server
        if self.path.endswith(".zarray"):
            code, body = srv.meta_script.pop(0) if srv.meta_script else (200, json.dumps(
                {"zarr_format": 2, "shape": [4, 4, 8], "chunks": [4, 4, 4], "dtype": "|u1", "compressor": None,
                 "fill_value": 0, "filters": None, "order": "C", "dimension_separator": "/"}).encode())
        elif self.path.endswith("0/0/1") and srv.script:
            code, body = srv.script.pop(0)
        else:
            code, body = 200, bytes([7]) * 64
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture()
def scripted():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Scripted)
    srv.script, srv.meta_script = [], []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/v.zarr"
    yield srv
    srv.shutdown()
    srv.server_close()


FALSE_404 = (404, b"<Error><Code>NoSuchBucket</Code></Error>")
NO_KEY = (404, b"<Error><Code>NoSuchKey</Code></Error>")
BACKENDS = ["threads", "urllib", "async"]


def _fetch_second(srv, backend, monkeypatch, **kw):
    if backend == "async":
        pytest.importorskip("aiohttp")
    if backend == "urllib":
        monkeypatch.setitem(sys.modules, "requests", None)
    info = ZarrArrayInfo.from_url(srv.url)
    with ChunkFetcher(info, workers=1, backoff=0.001, backend="async" if backend == "async" else "threads", **kw) as f:
        return list(f.iter_chunks([(0, 0, 1)]))[0]


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_false_404_is_asked_again_and_never_read_as_empty(scripted, backend, monkeypatch):
    scripted.script = [FALSE_404] * 2
    r = _fetch_second(scripted, backend, monkeypatch)
    assert (r.status, r.attempts, int(r.data.min())) == ("present", 3, 7)
    scripted.script = [FALSE_404] * 50
    r = _fetch_second(scripted, backend, monkeypatch, retries=3)
    assert (r.status, r.attempts) == ("error", 4) and "NoSuchBucket" in r.error


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_true_404_is_absent_and_a_403_is_an_error(scripted, backend, monkeypatch):
    for answer in (NO_KEY, (404, b""), (404, b"<html>not found</html>")):
        scripted.script = [answer]
        r = _fetch_second(scripted, backend, monkeypatch)
        assert (r.status, r.attempts) == ("missing", 1)
    scripted.script = [(403, b"<Error><Code>AccessDenied</Code></Error>")]
    r = _fetch_second(scripted, backend, monkeypatch)
    assert (r.status, r.attempts) == ("error", 1) and "403 AccessDenied" in r.error


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_listed_chunk_is_never_read_as_empty(scripted, backend, monkeypatch):
    scripted.script = [NO_KEY]
    r = _fetch_second(scripted, backend, monkeypatch, known_present=[(0, 0, 1)])
    assert (r.status, r.attempts) == ("present", 2)
    scripted.script = [NO_KEY] * 50
    r = _fetch_second(scripted, backend, monkeypatch, known_present=[(0, 0, 1)], retries=2)
    assert r.status == "error" and "listed" in r.error


def test_read_region_raises_when_a_chunk_stays_unread(scripted):
    info = ZarrArrayInfo.from_url(scripted.url)
    scripted.script = [FALSE_404]
    assert read_region(info, workers=1, backoff=0.001).min() == 7
    scripted.script = [FALSE_404] * 50
    with pytest.raises(IOError):
        read_region(info, workers=1, backoff=0.001, retries=2)


def test_metadata_behind_a_false_404_is_asked_again(scripted, monkeypatch):
    monkeypatch.setattr(stream.time, "sleep", lambda s: None)
    scripted.meta_script = [FALSE_404] * 2
    assert ZarrArrayInfo.from_url(scripted.url).shape == (4, 4, 8)
    scripted.meta_script = [FALSE_404] * 50
    with pytest.raises(OSError, match="NoSuchBucket"):
        ZarrArrayInfo.from_url(scripted.url)
