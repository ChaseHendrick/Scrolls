"""A 404 from S3 is not always a missing key.

Measured from this project's cloud on 2026-10-08 (docs/tools/s3retry.md): the open-data bucket
answered 11 to 32 percent of new connections with HTTP 404 and an S3 error body naming NoSuchBucket, for chunks
that exist, at every concurrency from 1 to 32 threads. The answers carry S3's own headers and request ids. A
connection that gets one keeps getting them, so a client that reuses connections (VC3D's libcurl) can lose a run
of chunks at once; HEAD requests never got one in 1580 tries. Whether the cloud's egress proxy has a part in it
is not known; a machine without that proxy may never see it.

A reader that takes every 404 for a missing chunk blanks real data: zarr reads a missing chunk as fill_value,
and VC3D caches a 404 chunk as empty for good. So here a 404 is a missing key only when its body names
NoSuchKey, or when it carries no S3 error code at all (a server that is not S3). Any other code is retried on a
new connection, and a key that keeps getting it is reported as unknown, never as missing.

A transient network failure is retried the same way: a connection reset, aborted or refused, a timeout, a body
cut short (http.client.IncompleteRead) or a server that closed without an answer (http.client.RemoteDisconnected),
raised bare or inside a URLError. An HTTP answer (HTTPError) other than a false 404 is never retried. At most NETWORK_TRIES
such failures are taken, so a host that never answers costs four timeouts. read_url
retries the open and the whole body read together, so a caller never gets part of a body. A caller with its own
retry loop passes network=False, so the two loops do not multiply.
"""

import errno
import io
import re
import socket
import time
import urllib.error  # urllib.request and http.client are imported where used: `python -m kit` imports this module

MISSING_CODE = "NoSuchKey"
NETWORK_TRIES = 4           # network failures in all, so a host that never answers costs four timeouts, not ten
TRIES = 10                  # attempts in all: 0.32 ** 10 is about 1e-5 at the worst rate measured
PRESENT, MISSING, UNKNOWN = "present", "missing", "unknown"
REMOTE = re.compile(r"^(https?|s3|gs|gcs|az|abfs)://", re.I)
_CODE = re.compile(rb"<Code>\s*([A-Za-z0-9_.-]+)\s*</Code>")
# errno values of a transient failure, for an OSError that is not raised as its own subclass
TRANSIENT_ERRNO = frozenset({errno.ECONNRESET, errno.ECONNABORTED, errno.ECONNREFUSED, errno.ETIMEDOUT})


def error_code(body):
    """The <Code> of an S3 XML error body, or None (no body, or not S3's error XML)."""
    if not body:
        return None
    m = _CODE.search(body if isinstance(body, bytes) else str(body).encode("utf-8", "replace"))
    return m.group(1).decode() if m else None


def false_404(status, body):
    """True when a 404 is not a missing key: its S3 error body names another code than NoSuchKey."""
    code = error_code(body)
    return status == 404 and code is not None and code != MISSING_CODE


def _backoff(attempt):
    return min(2.0, 0.1 * 2 ** attempt)


def transient(exc):
    """True for a network failure worth another try: a connection reset, aborted or refused, a timeout,
    http.client.IncompleteRead or RemoteDisconnected, bare or as a URLError's reason. Never for an HTTPError (an
    answer from the server) or any other error."""
    import http.client
    if isinstance(exc, urllib.error.HTTPError):
        return False
    if isinstance(exc, urllib.error.URLError):
        exc = exc.reason
        if not isinstance(exc, BaseException):
            return False
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, ConnectionRefusedError, TimeoutError,
                        socket.timeout, http.client.IncompleteRead, http.client.RemoteDisconnected)):
        return True
    return isinstance(exc, OSError) and exc.errno in TRANSIENT_ERRNO


def _attempts(req, opener, timeout, tries, sleep, counter, read, network=True):
    if opener is None:
        from urllib.request import urlopen as opener
    tries, failed = max(1, tries), 0
    for attempt in range(tries):
        try:
            resp = opener(req, timeout=timeout)
            if not read:
                return resp
            try:
                return resp.read()
            finally:
                getattr(resp, "close", lambda: None)()
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            body = exc.read() or b""
            exc.close()
            if not false_404(404, body):
                raise urllib.error.HTTPError(exc.url, exc.code, exc.msg, exc.hdrs, io.BytesIO(body)) from None
            if counter is not None:
                counter["false_404"] = counter.get("false_404", 0) + 1
            if attempt == tries - 1:
                raise urllib.error.HTTPError(
                    exc.url, 404, f"S3 answered 404 {error_code(body)} {tries} times; not taken as a "
                                  "missing key", exc.hdrs, io.BytesIO(body)) from None
        except Exception as exc:
            if not network or not transient(exc):
                raise
            if counter is not None:
                counter["transient"] = counter.get("transient", 0) + 1
            failed += 1
            if attempt == tries - 1 or failed >= NETWORK_TRIES:
                raise
        sleep(_backoff(attempt))


def open_url(req, opener=None, timeout=60, tries=TRIES, sleep=time.sleep, counter=None, network=True):
    """opener(req, timeout=timeout) with a false 404 or a transient network failure (transient) retried, up to
    `tries` attempts in all. Any other answer is returned or raised as the opener gives it; a key that answers a
    false 404 every time raises that HTTPError with a reason that says so, and a failure that stays transient
    raises the last one. counter: a dict whose "false_404" and "transient" entries count the retried answers. Fewer
    than one try is taken as one. A failure while the caller reads the body is not retried here: use read_url.
    network=False leaves network failures to the caller's own retries."""
    return _attempts(req, opener, timeout, tries, sleep, counter, read=False, network=network)


def read_url(req, opener=None, timeout=60, tries=TRIES, sleep=time.sleep, counter=None):
    """The whole body of req as bytes, as open_url, but each try opens and reads the body in full, so a transient
    failure during the read (a reset, IncompleteRead) is retried too and no part of a body is ever returned."""
    return _attempts(req, opener, timeout, tries, sleep, counter, read=True)


def key_state(url, opener=None, timeout=30, tries=TRIES, sleep=time.sleep, counter=None):
    """(present | missing | unknown, detail) for one object, from a one-byte ranged GET with false 404s retried:
    present on 200 or 206; missing on a 404 that names NoSuchKey or names no code; unknown otherwise (403,
    which S3 also gives for missing keys in buckets it will not list, failures, a false 404 every time)."""
    from http.client import HTTPException
    from urllib.request import Request
    req = Request(url, headers={"Range": "bytes=0-0", "User-Agent": "kit-s3retry"})
    try:
        with open_url(req, opener, timeout, tries, sleep, counter) as resp:
            resp.read()
            return PRESENT, f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            body = exc.read() or b""
            if not false_404(404, body):
                return MISSING, f"HTTP 404 {error_code(body) or '(no S3 code)'}"
        return UNKNOWN, f"HTTP {exc.code} {exc.reason}"
    except (urllib.error.URLError, OSError, HTTPException) as exc:
        return UNKNOWN, str(getattr(exc, "reason", exc))


def refuse_remote(path, what="this command"):
    """Raise ValueError for a URL: zarr reads a chunk that answers 404 as fill_value, so a remote store would be
    read with holes and no error. Local paths pass."""
    if REMOTE.match(str(path)):
        raise ValueError(f"{what} reads local zarr only: over the network a chunk that answers 404 reads as "
                         f"fill_value with no error, and S3 sometimes answers 404 for chunks that exist "
                         f"(kit/s3retry.py). Fetch it first: python -m kit fetch PREFIX DEST")
    return path

