# hfbundle: one checked tar per bucket folder of many small files

Packs a Hugging Face bucket folder of many small files into one tar beside it, so that a job downloads one large file instead of thousands of small ones, and refuses a tar whose folder has changed since.

| Field | Value |
| --- | --- |
| Id | `hfbundle` |
| Status | Experimental |
| Kind | kit module |
| Area | Compute and cost |
| Run | `python -m kit.hfbundle pack`, `python -m kit.hfbundle check`, `python -m kit.hfbundle unpack`; `from kit import hfbundle` |
| Code | `kit/hfbundle.py` |
| Tests | `tests/test_hfbundle.py` |
| Needs | Python 3.10 or newer; `huggingface_hub` with bucket support (tested with 2.8.0) |
| Runs on | Any machine. `pack` needs free disk space of about twice the folder's size, `unpack` too |
| Network | huggingface.co: lists and downloads the bucket you name; `pack` uploads to it |
| Writes | `pack`: `DEST/NAME.tar` and `DEST/NAME.json` in the bucket; it replaces only its own earlier bundle of the same folder. `unpack`: `TO/FOLDER`, which must be missing or empty. Temporary copies are removed. `check`: nothing |
| Go-ahead | Needed for `pack`: it uploads to a bucket. Not needed for `check` and `unpack` |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

The Hub serves bucket files at about 40 to 60 a second whatever their size ([hfpull](hfpull.md) has the measurement). A folder of 20,000 small zarr chunks therefore takes minutes, even when it is only a few megabytes, and a rented GPU waits meanwhile.

`pack` downloads such a folder once, writes one uncompressed tar and a **record** (a JSON file with the size, sha256 and Hub content hash of every file), and uploads both to a bucket folder, `bundles` by default. `unpack` fetches the tar on the machine that needs it, checks it and unpacks it.

A bundle is a copy, so it can go out of date. `unpack` compares the record with the folder as it is in the bucket now, and refuses a **stale** bundle: one whose folder has files added, removed or changed since.

It never replaces files it did not make. In the bucket, a file at the bundle's name that is not a bundle of the same folder stops `pack`. On disk, a target folder that holds files stops `unpack`, unless it is this very bundle already.

## When to use it

- A bucket folder of thousands of different small files that several jobs download.

Do not use it:

- When most files are copies of a few, such as label stores with many empty chunks: [hfpull](hfpull.md) downloads each distinct file once and is fast already.
- For a folder that changes often: every change needs a new `pack`.
- For a bucket you cannot write to: `pack` puts the bundle in the same bucket as the folder.

## Quick start

```bash
python -m pip install huggingface_hub
python -m kit.hfbundle pack --bucket OWNER/NAME FOLDER            # once, with a token that may write
python -m kit.hfbundle check --bucket OWNER/NAME FOLDER
python -m kit.hfbundle unpack --bucket OWNER/NAME --to DATA FOLDER
```

`OWNER/NAME` is the bucket, `FOLDER` a folder in it and `DATA` a local folder; the files land in `DATA/FOLDER`. A trial on 25 December 2026 read a real folder of the public bucket `scrollprize/datasets` (PHerc0139 w016, a validation mask of 3,138 small chunk files). The upload was kept on the local disk instead of the Hub, on a Linux cloud container, so the 1.4 s below holds no download:

```
hfbundle pack .../pherc0139-w016_validation_mask.zarr: 3138 files, 0.01 GB
hfbundle unpack: 1 folders, 3138 files, 0.01 GB in 1.4 s; 0 there already
```

`diff -r` found no difference between the unpacked folder and a direct download. That folder is a case for hfpull: only 26 of its files are distinct, and hfpull fetched it in 2.4 s.

## Checks and controls

The tests use a made-up bucket in memory. They change the folder after packing in three ways (a new file, a new size, the same size with new content), and each must be refused as stale. They damage a tar, and build tars that reach outside their folder or hold a link. They put somebody else's files at the target folder, in the work folder and at the bundle's names in the bucket, before and during the packing, and check that every byte stays. They make every call of the Hub's client fail, and take each field out of the record.

Not checked: a real upload to the Hub, and the time saved on a large folder.

Claim label: None (a download helper; it makes no claim about scrolls).

## Commands and options

### `python -m kit.hfbundle pack`

```
usage: python -m kit.hfbundle pack [-h] [--dest DEST] [--work WORK]
                                   [--changed-only] --bucket BUCKET [--json]
                                   folders [folders ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `folders` | required | folders in the bucket |
| `--bucket BUCKET` | required | the bucket, as `OWNER/NAME` |
| `--dest DEST` | `bundles` | the bucket folder that receives `NAME.tar` and `NAME.json` |
| `--work WORK` | none | folder for the temporary copies (default the system's temporary folder) |
| `--changed-only` | off | pack only the folders whose bundle is missing or stale |
| `--json` | off | print the records without their file lists |

### `python -m kit.hfbundle check`

```
usage: python -m kit.hfbundle check [-h] [--src SRC] --bucket BUCKET [--json]
                                    folders [folders ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `folders` | required | folders in the bucket |
| `--bucket BUCKET` | required | the bucket, as `OWNER/NAME` |
| `--src SRC` | `bundles` | the bucket folder of the bundles |
| `--json` | off | print `{folder: state}` |

### `python -m kit.hfbundle unpack`

```
usage: python -m kit.hfbundle unpack [-h] [--src SRC] --to TO [--work WORK]
                                     [--allow-stale] --bucket BUCKET [--json]
                                     folders [folders ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `folders` | required | folders in the bucket |
| `--bucket BUCKET` | required | the bucket, as `OWNER/NAME` |
| `--to TO` | required | the local folder; FOLDER is made inside it and must not hold files |
| `--src SRC` | `bundles` | the bucket folder of the bundles |
| `--work WORK` | none | folder for the downloaded tars (default the system's temporary folder) |
| `--allow-stale` | off | take a bundle although its folder has changed since |
| `--json` | off | print the result as JSON |

The Hub's client finds your token by itself (`HF_TOKEN`, or `hf auth login`).

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `pack(folder, bucket, dest=BUNDLES, *, api=None, work=None, say=print)` | the record without its file list | `BundleError` | Uploads |
| `check(folders, bucket, src=BUNDLES, *, api=None)` | `{folder: "fresh", "missing" or "stale: N files differ"}` | `BundleError` | Downloads the records only |
| `unpack(folders, bucket, to, src=BUNDLES, *, api=None, work=None, allow_stale=False, workers=8, say=print)` | dict: `seconds`, `bytes`, `files`, `kept` | `StaleBundle`, `BundleError` | Every refusal about a folder comes before the first tar is downloaded |
| `extract(rec, tar, dest)` | None | `BundleError` | Unpacks one tar beside `dest`, checks it and renames it |
| `listing(api, bucket, folder)`, `stale(rec, now)` | `{path: (size, hash)}`, list of paths | `BundleError` (the first) | |
| `clean(folder)`, `name_of(folder)`, `sha256(path)` | strings | `BundleError` (the first two) | |
| `BundleError`, `StaleBundle` | exceptions | | `StaleBundle` is a `BundleError` |
| `add_arguments(p)`, `run(a, api=None)`, `main(argv=None)` | None, exit code, exit code | | The command line |

## Inputs

A Hugging Face bucket and folders in it. Files whose names end in `.part` are left out, as in hfpull.

## Outputs

`DEST/NAME.json`, where NAME is the folder's path with `/` written as `__`:

| Field | Type | Meaning |
| --- | --- | --- |
| `kind` | string | `kit-hfbundle/1` |
| `folder` | string | the bucket folder |
| `files`, `bytes` | integer | how many files, and their total size |
| `tar_bytes`, `tar_sha256` | integer, string | the tar |
| `packed` | string | when, UTC |
| `members` | object | per file: size, sha256, and the Hub's content hash or null |

`unpack` returns `seconds`, `bytes` (of the tars), `files` and `kept` (folders that held their bundle already).

| Exit code | Meaning |
| --- | --- |
| `0` | done; for `check`, every bundle is fresh |
| `2` | a refusal, a failed download or a wrong argument |
| `3` | `check`: a bundle is missing or stale; `unpack`: a bundle is stale |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `hfbundle: MESSAGE` on stderr, exit code 2 or 3 | A refusal, or an error of the Hub's client | The message is one of those below, or the client's own |
| `FOLDER: changed since its bundle of DATE (N files differ, such as FILE); pack it again` | The bundle is stale | Pack it again, or take the old files with `--allow-stale` |
| `listing FOLDER in BUCKET: ERROR`, `looking in BUCKET: ERROR`, `downloading from BUCKET: ERROR`, `downloading FOLDER from BUCKET: ERROR`, `uploading to BUCKET: ERROR` | The Hub's client failed: no network, no access, a wrong name | Read ERROR; check the network, the names and your token |
| `FOLDER: no bundle in SRC/; pack it first` | No bundle there | Run `pack`, or fix `--src` |
| `DIR: holds files already; nothing was written there` | The target folder has files | Choose another `--to` |
| `PATH.tar or .json is there and is not a whole bundle of FOLDER: look at it, then remove it or name another bundle folder` | Somebody else's file, another folder with the same bundle name, a damaged record, or an upload that was cut off | Look at the file; choose another `--dest` if it is not yours |
| `the bundle folder 'DEST' lies inside 'FOLDER': name another with --dest` | The bundle would become part of its own folder | Choose another `--dest` |
| `INNER lies inside OUTER: unpack them one after the other, into two --to folders` | You named a folder and one inside it | Do that; nothing was downloaded |
| `not a bucket folder: 'PATH'` | An empty path, or one with `..` | Fix it |
| `FOLDER: no files in the bucket BUCKET` | A wrong name, or a folder you may not see | Check the name and your token |
| `FOLDER: changed while it was being read; pack it again` | Somebody wrote to the folder meanwhile | Run it again |
| `NAME.tar: N bytes in the bucket, M packed` | The upload did not arrive whole | Pack it again |
| `NAME.tar: sha256 differs from its record`, `NAME.tar: members differ from its record`, `FOLDER/FILE: unpacked file differs from its record` | A damaged download or bundle | Try again; if it stays, pack it again |
| `NAME.tar: holds something else than plain files inside its folder` | Not a tar of this tool | Do not use it |
| `this needs the huggingface_hub package (pip install huggingface_hub)` | It is not installed | Install it |
| `this huggingface_hub has no bucket support; install a newer one` | An old version | `python -m pip install -U huggingface_hub` |

## How it works

1. `pack` lists the folder, downloads it with [hfpull](hfpull.md), hashes every file, writes the tar and lists the folder again. Any difference between the two listings stops it.
2. It looks once more at the bundle's names in the bucket, since the download can take long, then uploads the tar and after it the record, and compares the tar's size in the bucket. An upload that is cut off between the two leaves a tar without a matching record, which `unpack` refuses. The Hub has no way to claim a name, so a file that somebody uploads in the seconds between the look and the upload would be replaced.
3. `unpack` reads the records, checks for stale bundles and for full target folders, and only then downloads the tars.
4. Each tar's sha256 is checked. It is unpacked into a new folder beside its target, every file's size and sha256 is checked, and the folder is renamed into place.

## Cost and time

Not measured on a large folder. `check` costs one listing per folder. The bundle takes about as much bucket storage as the folder itself.

## For agents

- **Command:** `python -m kit.hfbundle unpack --bucket OWNER/NAME --to DATA FOLDER --json`.
- **Parse:** the JSON on stdout; for `check`, one state per folder.
- **Rerun:** safe; a folder that holds its whole bundle is kept, and `pack` replaces only its own bundle.
- **Success:** exit 0.
- **Not a pass:** a bundle taken with `--allow-stale`: the folder has changed since.
- **Go-ahead:** `pack` uploads to a bucket: ask first.
- **Never:** pack a folder into a bucket that more people can read than the folder's own.

## Tests

`python -m unittest tests.test_hfbundle`: everything under Checks and controls, and the exit codes. No network is used.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [hfpull](hfpull.md): downloads a bucket folder file by file, each distinct file once.
- [mountsafe](mountsafe.md): copies inputs from a storage mount.
- [hubcall](hubcall.md): retries for Hub calls.
