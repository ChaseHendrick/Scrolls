"""Bundle Hugging Face bucket folders of many small files into one tar each, so a job downloads a few large files.

The Hub serves bucket files at about 40 to 60 a second whatever their size (docs/tools/hfpull.md), so a folder of
thousands of zarr chunks is slow to fetch however small it is. One tar of the same folder is one request.

  python -m kit.hfbundle pack --bucket OWNER/NAME FOLDER [...]              make the bundles (needs write access)
  python -m kit.hfbundle check --bucket OWNER/NAME FOLDER [...]             fresh, missing or stale; changes nothing
  python -m kit.hfbundle unpack --bucket OWNER/NAME --to DIR FOLDER [...]   on the machine that needs the files

    from kit import hfbundle
    hfbundle.unpack(["fields/a"], "OWNER/NAME", "/tmp/data")      # /tmp/data/fields/a now holds the folder's files

`pack` downloads a folder (kit.hfpull), writes NAME.tar (uncompressed: zarr chunks are compressed already) and
NAME.json, the record: each file's size, sha256 and the Hub's content hash, and the tar's size and sha256. NAME is the
folder's path with "/" as "__". It uploads both to the bucket folder --dest ("bundles"). It replaces only a bundle of
the same folder that this tool made; any other file at those two names is refused.

`unpack` first compares each record with the folder as it is in the bucket now, and refuses a bundle whose files were
added, removed or changed since (stale). It then downloads the tars, checks them, unpacks each beside its place and
renames it into place. A target folder that already holds files is refused, unless it holds this very bundle.

Standard library at import time; huggingface_hub (with bucket support) when no `api` is passed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUNDLES = "bundles"            # the default bucket folder of the bundles
KIND = "kit-hfbundle/1"


class BundleError(RuntimeError):
    """A bundle or a target this module refuses."""


class StaleBundle(BundleError):
    """The bucket folder no longer holds the files its bundle was made from."""


def _api():
    try:
        from huggingface_hub import HfApi
    except ImportError as exc:
        raise BundleError("this needs the huggingface_hub package (pip install huggingface_hub)") from exc
    api = HfApi()
    if not hasattr(api, "batch_bucket_files"):
        raise BundleError("this huggingface_hub has no bucket support; install a newer one")
    return api


def _hub(what, call, *a, **kw):
    """The answer of a Hub call; BundleError for any error of the client, whose connection errors are not OSErrors."""
    try:
        out = call(*a, **kw)
        return out if out is None or isinstance(out, (dict, list)) else list(out)    # listings fail while they are read
    except BundleError:
        raise
    except Exception as exc:
        raise BundleError(f"{what}: {type(exc).__name__}: {' '.join(str(exc).split())[:300]}") from exc


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def clean(folder):
    """The bucket folder without slashes at its ends; BundleError for an empty path or one with '..' in it."""
    out = str(folder).strip("/")
    if not out or any(p in ("", ".", "..") for p in out.split("/")):
        raise BundleError(f"not a bucket folder: {folder!r}")
    return out


def name_of(folder):
    """The bundle's file name stem: the folder path with '/' as '__'."""
    return clean(folder).replace("/", "__")


def listing(api, bucket, folder):
    """{path under the folder: (size, content hash or None)} of every file in a bucket folder, names that end in
    .part left out, as kit.hfpull does. The hash is the listing's xet_hash, which changes with the content even when
    the size does not."""
    root = clean(folder) + "/"
    out = {}
    for e in _hub(f"listing {folder} in {bucket}", api.list_bucket_tree, bucket, prefix=root, recursive=True):
        path = getattr(e, "path", "")
        if getattr(e, "type", "file") == "file" and path.startswith(root) and not path.endswith(".part"):
            out[path[len(root):]] = (int(getattr(e, "size", 0) or 0), getattr(e, "xet_hash", None))
    return out


def stale(rec, now):
    """The paths whose file in the bucket listing `now` differs from the record's: added, removed, resized or
    changed in content."""
    had = rec["members"]
    out = set(now) ^ set(had)
    for rel in set(now) & set(had):
        size, xet = now[rel]
        if size != had[rel][0] or had[rel][2] and xet and xet != had[rel][2]:
            out.add(rel)
    return sorted(out)


def _is_record(rec, folder):
    """True for a whole record of this folder: every field there, and [size, sha256, hash or None] for each file."""
    if not (isinstance(rec, dict) and rec.get("kind") == KIND and rec.get("folder") == folder
            and all(isinstance(rec.get(k), int) for k in ("files", "bytes", "tar_bytes"))
            and all(isinstance(rec.get(k), str) for k in ("tar_sha256", "packed"))
            and isinstance(rec.get("members"), dict) and rec["members"] and len(rec["members"]) == rec["files"]):
        return False
    return all(isinstance(m, list) and len(m) == 3 and isinstance(m[0], int) and isinstance(m[1], str)
               and (m[2] is None or isinstance(m[2], str)) for m in rec["members"].values())


def _records(api, bucket, folders, src, work):
    """{folder: its record, or None when there is no whole bundle}; BundleError for files that are not a bundle of
    the folder."""
    src, out = clean(src), {}
    names = {f: f"{src}/{name_of(f)}" for f in folders}
    paths = [n + x for n in names.values() for x in (".json", ".tar")]
    have = {getattr(e, "path", "") for e in _hub(f"looking in {bucket}", api.get_bucket_paths_info, bucket, paths)}
    get = {f: Path(work) / (name_of(f) + ".json") for f in folders if names[f] + ".json" in have}
    if get:
        _hub(f"downloading from {bucket}", api.download_bucket_files, bucket,
             [(names[f] + ".json", str(p)) for f, p in get.items()], raise_on_missing_files=True)
    for f in folders:
        rec = None
        if f in get:
            try:
                rec = json.loads(get[f].read_text())
            except ValueError:
                rec = None
        if not _is_record(rec, f) and (f in get or names[f] + ".tar" in have):
            raise BundleError(f"{names[f]}.tar or .json is there and is not a whole bundle of {f}: look at it, then "
                              "remove it or name another bundle folder")
        out[f] = rec if rec and names[f] + ".tar" in have else None
    return out


def _holds(dest, rec):
    """True when folder dest already holds every file of the record, unchanged."""
    try:
        return all((dest / rel).stat().st_size == m[0] and sha256(dest / rel) == m[1]
                   for rel, m in rec["members"].items())
    except OSError:
        return False


def extract(rec, tar, dest):
    """Check tar against its record, unpack it beside dest, check every file's size and sha256, then rename it to
    dest, which must be missing or empty."""
    tar, dest = Path(tar), Path(dest)
    if sha256(tar) != rec["tar_sha256"]:
        raise BundleError(f"{tar.name}: sha256 differs from its record")
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{dest.name}.hfbundle-", dir=dest.parent))
    try:
        with tarfile.open(tar) as t:
            members = t.getmembers()
            if any(not m.isreg() or m.name.startswith("/") or ".." in m.name.split("/") for m in members):
                raise BundleError(f"{tar.name}: holds something else than plain files inside its folder")
            if {m.name for m in members} != set(rec["members"]):
                raise BundleError(f"{tar.name}: members differ from its record")
            t.extractall(stage, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        for rel, m in rec["members"].items():
            p = stage / rel
            if p.stat().st_size != m[0] or sha256(p) != m[1]:
                raise BundleError(f"{rec['folder']}/{rel}: unpacked file differs from its record")
        stage.chmod(0o755)
        try:
            os.rename(stage, dest)                      # works on a missing or an empty folder, never on a full one
        except OSError as exc:
            raise BundleError(f"{dest}: holds files already; nothing was written there") from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)        # the staging folder made above; gone after the rename


def pack(folder, bucket, dest=BUNDLES, *, api=None, work=None, say=print):
    """Bundle bucket folder `folder` as DEST/NAME.tar and DEST/NAME.json; returns the record without its members.
    work: where the temporary copies go (default the system's temp folder); needs about twice the folder's size."""
    from kit import hfpull
    api = api or _api()
    folder, dest = clean(folder), clean(dest)
    if (dest + "/").startswith(folder + "/"):
        raise BundleError(f"the bundle folder {dest!r} lies inside {folder!r}: name another with --dest")
    if work:
        Path(work).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hfbundle-", dir=work) as tmp:
        tmp = Path(tmp)
        _records(api, bucket, [folder], dest, tmp)      # refuses names that hold somebody else's files
        listed = listing(api, bucket, folder)
        if not listed:
            raise BundleError(f"{folder}: no files in the bucket {bucket}")
        local = tmp / "src"
        _hub(f"downloading {folder} from {bucket}", hfpull.pull, folder, str(local), api=api, bucket=bucket,
             say=lambda m: None)
        tar, js = tmp / "bundle.tar", tmp / "bundle.json"
        members = {}
        with tarfile.open(tar, "w", format=tarfile.PAX_FORMAT) as t:
            for p in sorted(local.rglob("*")):
                if p.is_file():
                    rel = p.relative_to(local).as_posix()
                    members[rel] = [p.stat().st_size, sha256(p), listed.get(rel, (0, None))[1]]
                    t.add(p, arcname=rel, recursive=False)
        if {k: v[0] for k, v in members.items()} != {k: v[0] for k, v in listed.items()} \
                or listing(api, bucket, folder) != listed:
            raise BundleError(f"{folder}: changed while it was being read; pack it again")
        rec = {"kind": KIND, "folder": folder, "files": len(members), "bytes": sum(v[0] for v in members.values()),
               "tar_bytes": tar.stat().st_size, "tar_sha256": sha256(tar),
               "packed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "members": members}
        js.write_text(json.dumps(rec))
        remote = f"{dest}/{name_of(folder)}"
        (tmp / "again").mkdir()
        _records(api, bucket, [folder], dest, tmp / "again")      # again: the download above can take long
        up = f"uploading to {bucket}"
        _hub(up, api.batch_bucket_files, bucket, add=[(str(tar), remote + ".tar")])
        _hub(up, api.batch_bucket_files, bucket, add=[(str(js), remote + ".json")])   # last: it vouches for the tar
        landed = {getattr(e, "path", ""): int(getattr(e, "size", 0) or 0) for e in
                  _hub(f"looking in {bucket}", api.get_bucket_paths_info, bucket, [remote + ".tar"])}.get(remote + ".tar")
        if landed != rec["tar_bytes"]:
            raise BundleError(f"{remote}.tar: {landed} bytes in the bucket, {rec['tar_bytes']} packed")
    say(f"hfbundle pack {folder}: {rec['files']} files, {rec['tar_bytes'] / 1e9:.2f} GB")
    return {k: v for k, v in rec.items() if k != "members"}


def check(folders, bucket, src=BUNDLES, *, api=None):
    """{folder: "fresh" | "missing" | "stale: N files differ"} from each bundle's record against the folder's listing
    in the bucket. Downloads the records only."""
    api = api or _api()
    folders = list(dict.fromkeys(clean(f) for f in folders))
    with tempfile.TemporaryDirectory(prefix="hfbundle-") as tmp:
        recs = _records(api, bucket, folders, src, tmp)
    out = {}
    for f in folders:
        diff = stale(recs[f], listing(api, bucket, f)) if recs[f] else None
        out[f] = "missing" if diff is None else f"stale: {len(diff)} files differ" if diff else "fresh"
    return out


def unpack(folders, bucket, to, src=BUNDLES, *, api=None, work=None, allow_stale=False, workers=8, say=print):
    """Each folder's bundle unpacked to TO/FOLDER and checked; returns {"seconds", "bytes", "files", "kept"}. kept
    names the folders that held their bundle already. allow_stale takes a bundle although the folder in the bucket
    has changed since. Every refusal comes before the first tar is downloaded."""
    api = api or _api()
    t0 = time.time()
    folders = list(dict.fromkeys(clean(f) for f in folders))
    for f in folders:
        for g in folders:
            if g.startswith(f + "/"):
                raise BundleError(f"{g} lies inside {f}: unpack them one after the other, into two --to folders")
    if work:
        Path(work).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hfbundle-", dir=work) as tmp:
        recs, todo, kept = _records(api, bucket, folders, src, tmp), [], []
        for f in folders:
            rec, dest = recs[f], Path(to) / f
            if rec is None:
                raise BundleError(f"{f}: no bundle in {clean(src)}/; pack it first")
            diff = [] if allow_stale else stale(rec, listing(api, bucket, f))
            if diff:
                raise StaleBundle(f"{f}: changed since its bundle of {rec['packed']} ({len(diff)} files differ, such "
                                  f"as {diff[0]}); pack it again")
            if os.path.lexists(dest) and (not dest.is_dir() or any(dest.iterdir())):
                if not dest.is_dir() or not _holds(dest, rec):
                    raise BundleError(f"{dest}: holds files already; nothing was written there")
                kept.append(f)
            else:
                todo.append(f)
        tars = {f: Path(tmp) / f"{name_of(f)}.tar" for f in todo}
        if tars:
            _hub(f"downloading from {bucket}", api.download_bucket_files, bucket,
                 [(f"{clean(src)}/{p.name}", str(p)) for p in tars.values()], raise_on_missing_files=True)
        with ThreadPoolExecutor(max(1, workers)) as ex:
            list(ex.map(lambda f: extract(recs[f], tars[f], Path(to) / f), todo))
    out = {"seconds": round(time.time() - t0, 1), "bytes": sum(recs[f]["tar_bytes"] for f in todo),
           "files": sum(recs[f]["files"] for f in todo), "kept": kept}
    say(f"hfbundle unpack: {len(todo)} folders, {out['files']} files, {out['bytes'] / 1e9:.2f} GB in "
        f"{out['seconds']} s; {len(kept)} there already")
    return out


def add_arguments(p):
    """The pack, check and unpack subcommands."""
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("pack", help="bundle bucket folders, one tar each, and upload them")
    k.add_argument("--dest", default=BUNDLES, help="the bucket folder that receives NAME.tar and NAME.json")
    k.add_argument("--work", help="folder for the temporary copies (default the system's temp folder)")
    k.add_argument("--changed-only", action="store_true", help="pack only the folders whose bundle is missing or stale")
    c = sub.add_parser("check", help="say which bundles are fresh, missing or stale; changes nothing")
    c.add_argument("--src", default=BUNDLES, help="the bucket folder of the bundles")
    u = sub.add_parser("unpack", help="download, check and unpack bundles")
    u.add_argument("--src", default=BUNDLES, help="the bucket folder of the bundles")
    u.add_argument("--to", required=True, help="the local folder; FOLDER is made inside it and must not hold files")
    u.add_argument("--work", help="folder for the downloaded tars (default the system's temp folder)")
    u.add_argument("--allow-stale", action="store_true", help="take a bundle although its folder has changed since")
    for q in (k, c, u):
        q.add_argument("--bucket", required=True, help="the bucket, as OWNER/NAME")
        q.add_argument("--json", action="store_true")
        q.add_argument("folders", nargs="+", help="folders in the bucket")


def run(a, api=None):
    """The command line's work; returns the exit code."""
    def say(m):
        print(m, file=sys.stderr if a.json else sys.stdout)

    try:
        api = api or _api()
        if a.cmd == "check":
            st = check(a.folders, a.bucket, a.src, api=api)
            print(json.dumps(st) if a.json else "\n".join(f"{f}: {v}" for f, v in st.items()))
            return 0 if all(v == "fresh" for v in st.values()) else 3
        if a.cmd == "pack":
            folders = wanted = list(dict.fromkeys(clean(f) for f in a.folders))
            if a.changed_only:
                st = check(folders, a.bucket, a.dest, api=api)
                folders = [f for f in folders if st[f] != "fresh"]
                say(f"hfbundle: {len(wanted) - len(folders)} fresh, {len(folders)} to pack")
            recs = [pack(f, a.bucket, a.dest, api=api, work=a.work, say=say) for f in folders]
            if a.json:
                print(json.dumps(recs))
            return 0
        r = unpack(a.folders, a.bucket, a.to, a.src, api=api, work=a.work, allow_stale=a.allow_stale, say=say)
        if a.json:
            print(json.dumps(r))
        return 0
    except StaleBundle as exc:
        print(f"hfbundle: {exc}", file=sys.stderr)
        return 3
    except (BundleError, OSError, tarfile.TarError) as exc:
        print(f"hfbundle: {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.hfbundle", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
