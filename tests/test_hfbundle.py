"""kit.hfbundle against a made-up bucket in memory: round trips, stale and foreign bundles, names in use."""
import contextlib
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kit import hfbundle as B

A = "fields/a"
NAME = "bundles/fields__a"


class FakeApi:
    """A bucket as {path: bytes}; uploads land in it, downloads read from it."""

    def __init__(self, files):
        self.files, self.downloads = dict(files), []

    def list_bucket_tree(self, bucket, prefix=None, recursive=None):
        for path, data in sorted(self.files.items()):
            if path.startswith(prefix):
                yield SimpleNamespace(type="file", path=path, size=len(data), xet_hash=hashlib.sha256(data).hexdigest())

    def download_bucket_files(self, bucket, files, raise_on_missing_files=False):
        self.downloads += [getattr(f, "path", f) for f, _ in files]
        for f, local in files:
            Path(local).write_bytes(self.files[getattr(f, "path", f)])

    def batch_bucket_files(self, bucket, add=()):
        for local, remote in add:
            self.files[remote] = Path(local).read_bytes()

    def get_bucket_paths_info(self, bucket, paths):
        return [SimpleNamespace(type="file", path=p, size=len(self.files[p])) for p in paths if p in self.files]


class Bundle(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.src = {".zarray": b"{}", "0/0.0": b"x" * 300, "1/0.0": b"y" * 7}
        self.api = FakeApi({**{f"{A}/{k}": v for k, v in self.src.items()}, "fields/ab/0.0": b"a sibling, not in a"})
        self.quiet = {"api": self.api, "say": lambda m: None}
        self.work = self.d / "work"

    def pack(self, **kw):
        return B.pack(A, "o/b", work=self.work, **self.quiet, **kw)

    def unpack(self, **kw):
        return B.unpack([A], "o/b", self.d / "out", work=self.work, **self.quiet, **kw)

    def tree(self, root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob("*") if p.is_file()}

    def cli(self, *argv, folders=(A,)):
        out, err = io.StringIO(), io.StringIO()
        p = B.argparse.ArgumentParser()
        B.add_arguments(p)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = B.run(p.parse_args([*argv, "--bucket", "o/b", *folders]), api=self.api)
        return code, out.getvalue(), err.getvalue()

    def test_round_trip_gives_the_folder_byte_for_byte(self):
        rec = self.pack()
        self.assertEqual((rec["folder"], rec["files"], rec["bytes"]), (A, 3, 309))
        self.api.downloads.clear()
        got = self.unpack()
        self.assertEqual(self.api.downloads, [NAME + ".json", NAME + ".tar"])
        self.assertEqual((got["files"], got["kept"]), (3, []))
        self.assertEqual(self.tree(self.d / "out" / A), self.src)
        self.assertEqual(self.tree(self.work), {})                             # every temporary copy is gone
        self.assertEqual([p.name for p in (self.d / "out/fields").iterdir()], ["a"])

    def test_a_changed_folder_makes_the_bundle_stale(self):
        for path, data in ((f"{A}/1/0.0", b"y" * 8), (f"{A}/2/0.0", b"new"), (f"{A}/0/0.0", b"z" * 300)):
            with self.subTest(path=path):
                self.setUp()
                self.pack()
                self.api.files[path] = data
                with self.assertRaisesRegex(B.StaleBundle, "pack it again"):
                    self.unpack()
                self.assertFalse((self.d / "out").exists())
                self.assertEqual(self.cli("check")[:2], (3, f"{A}: stale: 1 files differ\n"))
                self.assertEqual(self.unpack(allow_stale=True)["files"], 3)    # asked for: the bundle as it is
                self.assertEqual(self.tree(self.d / "out" / A), self.src)

    # ---- somebody else's files, here and in the bucket

    def test_a_target_folder_with_other_files_is_refused_untouched(self):
        self.pack()
        dest = self.d / "out" / A
        dest.mkdir(parents=True)
        (dest / "notes.txt").write_bytes(b"mine")
        (dest / ".zarray").write_bytes(b"mine too")
        before = self.tree(self.d / "out")
        self.api.downloads.clear()
        with self.assertRaisesRegex(B.BundleError, "holds files already; nothing was written there"):
            self.unpack()
        self.assertEqual(self.tree(self.d / "out"), before)
        self.assertNotIn(NAME + ".tar", self.api.downloads)                    # refused before the large download

    def test_a_second_unpack_keeps_a_whole_copy_and_refuses_a_changed_one(self):
        self.pack()
        self.unpack()
        (self.d / "out" / A / "notes.txt").write_bytes(b"mine")
        self.assertEqual(self.unpack()["kept"], [A])
        (self.d / "out" / A / "1/0.0").write_bytes(b"edited!")
        with self.assertRaises(B.BundleError):
            self.unpack()
        self.assertEqual((self.d / "out" / A / "1/0.0").read_bytes(), b"edited!")

    def test_files_in_the_bucket_that_are_no_bundle_of_ours_are_not_replaced(self):
        for path, data in ((NAME + ".tar", b"their tar"), (NAME + ".json", b'{"their": "settings"}'),
                           (NAME + ".json", b"no json")):
            with self.subTest(path=path, data=data):
                self.setUp()
                self.api.files[path] = data
                before = dict(self.api.files)
                with self.assertRaisesRegex(B.BundleError, "is not a whole bundle"):
                    self.pack()
                self.assertEqual(self.api.files, before)
                self.assertEqual(self.cli("pack")[0], 2)

    def test_a_folder_with_the_same_bundle_name_is_refused(self):
        self.pack()
        self.api.files["fields__a/x"] = b"1"                                   # also becomes NAME fields__a
        with self.assertRaisesRegex(B.BundleError, "not a whole bundle of fields__a"):
            B.pack("fields__a", "o/b", work=self.work, **self.quiet)

    def test_a_file_that_lands_in_the_bucket_while_packing_is_not_replaced(self):
        real = self.api.download_bucket_files

        def download(bucket, files, **kw):
            real(bucket, files, **kw)
            self.api.files.setdefault(NAME + ".tar", b"their tar")
        self.api.download_bucket_files = download
        with self.assertRaisesRegex(B.BundleError, "is not a whole bundle"):
            self.pack()
        self.assertEqual(self.api.files[NAME + ".tar"], b"their tar")
        self.assertNotIn(NAME + ".json", self.api.files)

    # ---- the Hub's client fails, or a record is damaged

    def test_every_error_of_the_client_is_one_line_and_exit_2(self):
        class ConnectError(Exception):
            """Like the client's connection error, which is not an OSError."""

        def down(*a, **k):
            raise ConnectError("no route to the Hub\nsecond line")

        def lazy(*a, **k):                                     # a listing that fails while it is read
            yield SimpleNamespace(type="file", path=f"{A}/x", size=1, xet_hash="h")
            raise ConnectError("no route to the Hub")
        self.pack()
        for name in ("list_bucket_tree", "download_bucket_files", "get_bucket_paths_info", "batch_bucket_files"):
            for cmd in (["check"], ["pack"], ["unpack", "--to", str(self.d / "out")]):
                for how in (down, lazy) if name == "list_bucket_tree" else (down,):
                    with self.subTest(call=name, cmd=cmd[0], how=how.__name__):
                        setattr(self.api, name, how)
                        code, _, err = self.cli(*cmd)
                        delattr(self.api, name)
                        if (name, cmd[0]) in (("batch_bucket_files", "check"), ("batch_bucket_files", "unpack")):
                            shutil.rmtree(self.d / "out", ignore_errors=True)
                            continue                           # this command never calls it
                        self.assertEqual((code, len(err.splitlines())), (2, 1), err)
                        self.assertIn("ConnectError: no route to the Hub", err)

    def test_an_error_of_hfpull_is_one_line_and_exit_2(self):
        from kit import hfpull
        with mock.patch.object(hfpull, "pull", side_effect=hfpull.HfPullError("no route")):
            code, _, err = self.cli("pack")
        self.assertEqual((code, len(err.splitlines())), (2, 1))
        self.assertIn("HfPullError: no route", err)

    def test_a_record_with_missing_or_odd_fields_is_refused(self):
        self.pack()
        good = json.loads(self.api.files[NAME + ".json"])
        bad = [{k: v for k, v in good.items() if k != gone} for gone in good]
        for members in ({}, {"x": None}, {"x": [1, "a"]}, {"x": ["1", "a", None]}, {"x": [1, 2, None]}, ["x"]):
            bad.append(dict(good, members=members))
        for rec in bad:
            with self.subTest(keys=sorted(rec), members=str(rec.get("members"))[:20]):
                self.api.files[NAME + ".json"] = json.dumps(rec).encode()
                code, _, err = self.cli("unpack", "--to", str(self.d / "out"))
                self.assertEqual((code, len(err.splitlines())), (2, 1))
                self.assertIn("is not a whole bundle", err)

    def test_a_folder_named_twice_is_taken_once(self):
        code, out, _ = self.cli("pack", "--changed-only", folders=(A, A + "/"))
        self.assertEqual((code, out.count("hfbundle pack ")), (0, 1), out)
        got = B.unpack([A, A + "/"], "o/b", self.d / "out", work=self.work, **self.quiet)
        self.assertEqual((got["files"], got["kept"]), (3, []))

    def test_a_folder_and_one_inside_it_are_refused_together(self):
        with self.assertRaisesRegex(B.BundleError, "fields/a/0 lies inside fields/a"):
            B.unpack([A + "/0", A], "o/b", self.d / "out", work=self.work, **self.quiet)
        self.assertEqual(self.api.downloads, [])

    def test_the_work_folder_keeps_what_was_in_it(self):
        for rel in ("src/fields__a/thesis.txt", "fields__a.tar", "fields__a.json"):
            (self.work / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.work / rel).write_bytes(b"mine")
        before = self.tree(self.work)
        self.pack()
        self.unpack()
        self.assertEqual(self.tree(self.work), before)

    # ---- packing again

    def test_check_and_changed_only(self):
        self.assertEqual(self.cli("check")[:2], (3, f"{A}: missing\n"))
        self.assertEqual(self.cli("pack", "--changed-only")[0], 0)
        self.api.downloads.clear()
        self.assertEqual(self.cli("check")[:2], (0, f"{A}: fresh\n"))
        self.assertEqual(self.api.downloads, [NAME + ".json"])                 # the record, never the tar
        self.assertIn("1 fresh, 0 to pack", self.cli("pack", "--changed-only")[1])
        self.api.files[f"{A}/1/0.0"] = b"y" * 9
        self.assertEqual(self.cli("pack", "--changed-only")[0], 0)             # our own bundle is replaced
        self.assertEqual(self.cli("check")[0], 0)

    def test_a_folder_that_changes_while_it_is_read_is_not_packed(self):
        real = self.api.download_bucket_files

        def download(bucket, files, **kw):
            real(bucket, files, **kw)
            self.api.files[f"{A}/1/0.0"] = b"Y" * 7                            # same size, new content
        self.api.download_bucket_files = download
        with self.assertRaisesRegex(B.BundleError, "changed while it was being read"):
            self.pack()
        self.assertNotIn(NAME + ".tar", self.api.files)

    def test_refusals(self):
        with self.assertRaisesRegex(B.BundleError, "no files in the bucket"):
            B.pack("nothing/here", "o/b", work=self.work, **self.quiet)
        with self.assertRaisesRegex(B.BundleError, "lies inside"):
            B.pack("fields", "o/b", "fields/bundles", work=self.work, **self.quiet)
        with self.assertRaisesRegex(B.BundleError, "pack it first"):
            self.unpack()
        for bad in ("", "/", "a/../b", "a//b"):
            with self.assertRaisesRegex(B.BundleError, "not a bucket folder"):
                B.clean(bad)

    # ---- damaged and hostile tars

    def test_a_damaged_tar_is_caught(self):
        self.pack()
        tar = bytearray(self.api.files[NAME + ".tar"])
        tar[600] ^= 1
        self.api.files[NAME + ".tar"] = bytes(tar)
        code, _, err = self.cli("unpack", "--to", str(self.d / "out"))
        self.assertEqual(code, 2)
        self.assertIn("sha256 differs from its record", err)
        self.assertEqual(self.tree(self.d / "out"), {})

    def test_a_tar_that_reaches_outside_its_folder_is_refused(self):
        self.pack()
        for name, kind in (("../../evil", tarfile.REGTYPE), ("/tmp/evil", tarfile.REGTYPE), ("l", tarfile.SYMTYPE)):
            with self.subTest(name=name):
                buf = io.BytesIO()
                with tarfile.open(fileobj=buf, mode="w") as t:
                    info = tarfile.TarInfo(name)
                    info.type, info.linkname = kind, "/etc/passwd" if kind == tarfile.SYMTYPE else ""
                    t.addfile(info)
                rec = json.loads(self.api.files[NAME + ".json"])
                rec.update(tar_sha256=hashlib.sha256(buf.getvalue()).hexdigest(),
                           files=1, members={name: [0, hashlib.sha256(b"").hexdigest(), None]})
                self.api.files[NAME + ".json"] = json.dumps(rec).encode()
                self.api.files[NAME + ".tar"] = buf.getvalue()
                with self.assertRaisesRegex(B.BundleError, "something else than plain files"):
                    self.unpack(allow_stale=True)
                self.assertFalse((self.d / "evil").exists() or (self.d / "out/evil").exists())


if __name__ == "__main__":
    unittest.main()
