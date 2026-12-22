"""The download helpers of the Spaces, framecheck and fiberstream ask again when a transfer is cut off part way
(http.client.IncompleteRead, which is neither an OSError nor a URLError), as they do for a refused connection.
Offline: urlopen is a stand-in."""

import http.client
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SPACES = ROOT / "spaces"
HELPERS = [("afv-fibers", "fibers", "http_get", "FiberError"), ("fiber-checker", "fibercat", "http_get", "CatalogError"),
           ("ink-lens", "volio", "_get", "VolumeError"), ("lasagna-fields", "lasfield", "http_get", "FieldError"),
           ("scroll-lens", "lens", "_get", "LensError")]


def load(space, name):
    key = f"space_downloads_{name}"
    spec = importlib.util.spec_from_file_location(key, SPACES / space / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


class Reply:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return "https://example.invalid/x"

    def read(self):
        if self.data is None:
            raise http.client.IncompleteRead(b"half", 4)
        return self.data


@unittest.skipIf(importlib.util.find_spec("numpy") is None, "needs numpy")
class CutOffDownloads(unittest.TestCase):
    def test_a_cut_off_download_is_asked_again(self):
        for space, name, get, _ in HELPERS:
            with self.subTest(space=space):
                mod = load(space, name)
                with mock.patch("urllib.request.urlopen", side_effect=[Reply(None), Reply(b"whole")]), \
                        mock.patch("time.sleep"):
                    self.assertEqual(getattr(mod, get)("https://example.invalid/x"), b"whole")

    def test_one_that_never_completes_is_the_spaces_own_error(self):
        for space, name, get, error in HELPERS:
            with self.subTest(space=space):
                mod = load(space, name)
                with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: Reply(None)), \
                        mock.patch("time.sleep"), self.assertRaises(getattr(mod, error)):
                    getattr(mod, get)("https://example.invalid/x")


@unittest.skipIf(importlib.util.find_spec("numpy") is None, "needs numpy")
class CutOffKitDownloads(unittest.TestCase):
    def getters(self):
        from kit import fiberstream, framecheck
        remote = fiberstream.Source(base_url="https://example.invalid")
        return [(framecheck.http_getter("https://example.invalid", sleep=lambda s: None), framecheck.FrameError),
                (lambda rel: remote._get("https://example.invalid/" + rel)[0], fiberstream.FiberStreamError)]

    def test_a_cut_off_download_is_asked_again(self):
        for get, error in self.getters():
            with self.subTest(error=error.__name__):
                with mock.patch("urllib.request.urlopen", side_effect=[Reply(None), Reply(b"whole")]), \
                        mock.patch("time.sleep"):
                    self.assertEqual(get("x"), b"whole")
                with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: Reply(None)), \
                        mock.patch("time.sleep"), self.assertRaises(error):
                    get("x")


if __name__ == "__main__":
    unittest.main()
