# zio: lossless packing for large outputs, checked bit for bit

`python -m kit zio` stores large files as zstd, checks each one bit for bit before it removes an original, and reads either form back by the plain name, so runs and uploads take less room without changing the data.

| Field | Value |
| --- | --- |
| Id | `zio` |
| Status | Current |
| Kind | kit command |
| Area | Compute and cost |
| Run | `python -m kit zio`; `from kit import zio` |
| Code | `kit/zio.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_zio.py` |
| Needs | Python 3.10 or newer; `zstandard` for .zst (tested with 0.26.0), else `--codec xz` (standard library); numpy for `save_npy` and `load_npy`; tifffile and imagecodecs for `retiff`; numcodecs for `zarr_compressor()`; git for `unpacked` |
| Runs on | Any CPU, on Linux or macOS; not tried on Windows |
| Network | None |
| Writes | `pack`: `FILE.zst` and `FILE.zst.json` beside each packed file, then removes `FILE` (unless `--keep`). `unpack`: `FILE`, then removes the `.zst` and row it made (unless `--keep`). `retiff`: replaces a TIFF with a smaller one that has the same pixels. `save_npy`: `PATH.zst` and `PATH.zst.json`. `load_npy(..., mmap_mode=...)` of a packed file: one decompressed copy under `KIT_ZIO_CACHE`. `cat`, `verify`, `scan`, `unpacked`: nothing |
| Go-ahead | Not needed: it works on local files |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

Runs often write large files raw: rendered volumes as `.npy`, float TIFFs, large JSON. Many of them get smaller without losing a bit, but a compressed copy that was never checked is a risk, and every reader has to know which form is on disk.

`pack` turns `FILE` into `FILE.zst`, one zstd stream of the whole file, so the stock `zstd -d` restores it without this tool. Beside it goes `FILE.zst.json`, called the **row** here: the original's name, bytes and sha256. The new file is flushed to disk, decompressed again and compared by length and sha256, and the original is hashed once more, before the original is removed. On a mismatch the `.zst` is removed and the original stays. Files that do not get at least `--min-ratio` times smaller stay raw, and so does everything inside a zarr or N5 store: a reader takes a missing chunk for an empty one and returns zeros without an error.

Readers do not need to know which form is stored: `load_npy`, `open_read`, `read_bytes` and `cat` take the plain name and find `FILE`, `FILE.zst`, `FILE.xz` or `FILE.gz`.

It does not replace a file that is already there. A name in use is skipped (`pack`, `unpack`) or refused (`save_npy`, `compress_file`, `decompress_file`), also when the file appears while the tool works, unless you pass `overwrite=True` in Python. A `.zst`, `.xz` or `.gz` that this tool did not make is never removed. Two runs over the same files are safe: one packs a file, the other skips it. The tool removes only the very file it read, so an array that `save_npy(overwrite=True)` writes while `pack` or `unpack` works on the old one stays. With two codecs both copies can stay; readers then take `FILE`, else `.zst`, `.xz` and `.gz`, in that order, which need not be the newest.

Every codec here is lossless. `retiff` and `zarr_compressor` keep the pixels but change the file's bytes, so its sha256 changes.

## When to use it

- A run writes arrays: `zio.save_npy(path, arr)` instead of `np.save`, and `zio.load_npy(path)` to read them.
- A finished output folder before you upload or store it: `python -m kit zio pack DIR`.
- Finding out what is worth packing: `python -m kit zio scan DIR`.
- Float TIFFs, such as the `x.tif`, `y.tif` and `z.tif` of a tifxyz surface: `python -m kit zio retiff DIR --dry-run`, after checking that your reader opens a TIFF with the floating-point predictor.

Do not use it:

- On a folder that another program reads by plain name, without `zio`, such as a tifxyz surface that VC3D opens: it will not find `FILE.zst`.
- On files that a program still has open. A write is noticed when it comes before the last check, also one through a memory map, which need not change the file's time. A write after that check goes into a file that is no longer there.
- When owner, access lists, extended attributes, modification time or the holes of a sparse file matter: only the bytes and the permission bits are kept.
- On files whose sha256 is recorded somewhere, for `retiff`: the hash changes.
- For lossy compression of a CT volume: use [volcodec](volcodec.md), which measures the error.

## Quick start

```bash
python -m pip install zstandard
python -m kit zio scan DIR            # what is raw and what zstd would save
python -m kit zio pack DIR            # pack in place, checked bit for bit
python -m kit zio verify DIR          # decompress every .zst again and check its sha256
python -m kit zio cat DIR/FILE > F    # the original bytes, whichever form is stored
python -m kit zio unpack DIR          # back to the originals
```

`DIR` is a folder or a file, `FILE` the original name, `F` a file to write. On a made-up folder (noise as a 64 x 512 x 512 uint8 volume, a JSON-lines file and a short note), 25 December 2026:

```
$ python -m kit zio scan out
    6.3 MB  76.76x  saves     6.2 MB  out/rows.json
   16.8 MB   1.52x  saves     5.7 MB  out/vol.npy
2 raw files, 23.1 MB; zstd would save about 11.9 MB (sampled ratio)
$ python -m kit zio pack out
packed out/rows.json 6.3 MB -> 0.1 MB (78.726x)
packed out/vol.npy 16.8 MB -> 11.2 MB (1.494x)
2 packed, 1 left raw; 23.1 MB -> 11.3 MB
$ python -m kit zio verify out
ok   out/rows.json.zst
ok   out/vol.npy.zst
```

It worked when `pack` exits 0 and `verify` prints `ok` for each file and exits 0.

## Checks and controls

Every packed file is flushed to disk and decompressed, and its length and sha256 must equal the source's; then the source is hashed again, right before it is removed. `verify` repeats that later against the row. The tests make the check fail on purpose: a damaged `.zst` and a cut-off one, with and without a row (`verify` exits 1 and `unpack` refuses), a wrong sha256 in the row, a forced check failure (the original stays and nothing else is left), and a file that grows, or is changed through a memory map, while it is packed (left raw). One test forces the worst order of two runs with different settings, and another lets two processes race over 150 files; the original bytes must be readable afterwards. By hand, 6,100 made-up files were raced by two to four processes (two settings, two codecs, and `unpack` at the same time), 25 December 2026: none was lost. Further tests put somebody else's file at every name the tool would write and check that all bytes in the folder stay as they were.

The ratios above are for made-up data. Yours will differ; `scan` gives an estimate from 8 slices of each file.

Claim label: None (file handling; it makes no claim about scrolls).

## Commands and options

### `python -m kit zio pack`

```
usage: python -m kit zio pack [-h] [--level LEVEL] [--keep]
                              [--min-bytes MIN_BYTES] [--min-ratio MIN_RATIO]
                              [--codec {zstd,xz,auto}] [--json]
                              paths [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | files or folders; folders are walked, skipping `.git`, `.cache`, `node_modules`, `__pycache__` and virtual environments |
| `--level LEVEL` | `9` | zstd level (or xz preset, at most 9) |
| `--keep` | off | keep the originals beside the .zst |
| `--min-bytes MIN_BYTES` | `1000000` | smaller files stay raw |
| `--min-ratio MIN_RATIO` | `1.1` | a file stays raw unless its sampled and then its full ratio reach this |
| `--codec CODEC` | `zstd` | zstd, xz (standard library, slower), or auto (zstd when installed, else xz) |
| `--json` | off | one JSON row per file instead of lines |

### `python -m kit zio unpack`

```
usage: python -m kit zio unpack [-h] [--keep] [--json] paths [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | .zst, .xz or .gz files, or folders of them; inside a folder only files with a row of this tool are unpacked |
| `--keep` | off | keep the compressed copies (one this tool did not make is always kept) |
| `--json` | off | one JSON row per file instead of lines |

### `python -m kit zio cat`

```
usage: python -m kit zio cat [-h] path
```

| Option | Default | Meaning |
| --- | --- | --- |
| `path` | required | the original name; FILE.zst, .xz or .gz is used when FILE is absent |

### `python -m kit zio verify`

```
usage: python -m kit zio verify [-h] paths [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | .zst files or folders; each needs its .zst.json row |

### `python -m kit zio scan`

```
usage: python -m kit zio scan [-h] [--min-bytes MIN_BYTES] [--top TOP]
                              [--json]
                              root
```

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the folder to scan |
| `--min-bytes MIN_BYTES` | `1000000` | smaller files are left out |
| `--top TOP` | `30` | rows printed, largest saving first |
| `--json` | off | one JSON row per file instead of lines |

### `python -m kit zio retiff`

```
usage: python -m kit zio retiff [-h] [--min-ratio MIN_RATIO] [--dry-run]
                                [--json]
                                paths [paths ...]
```

Rewrites single-page float TIFFs in place as deflate with the TIFF floating-point predictor. Each new file is read back and compared bit for bit (shape, dtype, every byte, NaN payloads included) before it replaces the original. A file with tags of its own (a description, a resolution, georeferencing), or whose tags change how the pixels are read or shown (orientation, white as zero, a reduced image), is left alone, because the rewrite would drop them.

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | required | files or folders; every `.tif` and `.tiff` under them |
| `--min-ratio MIN_RATIO` | `1.05` | keep the original unless the rewrite is at least this many times smaller |
| `--dry-run` | off | measure and check the round trip, change nothing |
| `--json` | off | one JSON row per file |

### `python -m kit zio unpacked`

```
usage: python -m kit zio unpacked [-h] [--base BASE] [--json] [files ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `files` | none | check these files whole instead of the branch's added lines |
| `--base BASE` | `origin/main` | added lines are counted from the merge base with this ref |
| `--json` | off | one JSON row per line found |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_ZIO_CACHE` | `TMPDIR/kit-zio-cache-UID` | where `load_npy(..., mmap_mode=...)` and `materialize` put decompressed copies, one per compressed file, keyed by its path, size and mtime. Nothing clears it; delete it freely |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `save_npy(path, arr, codec='zstd', level=WRITE_LEVEL, sidecar=True, overwrite=False)` | the row | `ZioError`, `RoundTripError` | Writes PATH.zst. Refuses when PATH, .zst, .xz or .gz exists; `overwrite=True` replaces every form |
| `load_npy(path, mmap_mode=None, cache=None)` | array | `FileNotFoundError`, `ZioError` | PATH first, else the packed form |
| `open_read(path)`, `read_bytes(path)`, `read_json(path)` | stream, bytes, object | `FileNotFoundError`, `ZioError` | The original bytes, whichever form is stored; not checked against the row |
| `cat(path, out)` | None | `RoundTripError` | Writes the original bytes to a binary stream and checks them against the row at the end |
| `find(path)` | path | `FileNotFoundError` | PATH when it exists, else PATH.zst, .xz or .gz |
| `materialize(path, dest=None, cache=None)` | path | `ZioError`, `RoundTripError` | A plain file with the original bytes, in the cache unless DEST is given |
| `pack(paths, level=LEVEL, keep=False, min_bytes=MIN_BYTES, min_ratio=MIN_RATIO, codec='zstd', say=None)` | rows | `ZioError` | In place; `status` is packed, skipped or failed, with `why`. One bad file does not stop the others |
| `pack_file(path, level=LEVEL, keep=False, min_bytes=MIN_BYTES, min_ratio=MIN_RATIO, codec='zstd')` | one row | `ZioError`, `RoundTripError`, `OSError` | Raises where `pack` gives a failed row |
| `unpack(paths, keep=False, say=None, overwrite=False)` | rows | `ZioError` | Removes only what this tool packed; a damaged file gets a failed row |
| `compress_file(src, dest=None, level=LEVEL, codec='zstd', sidecar=True, overwrite=False)` | the row | `ZioError`, `RoundTripError` | SRC stays; refuses a DEST that exists |
| `decompress_file(src, dest=None, overwrite=False)` | DEST | `ZioError`, `RoundTripError` | SRC stays; refuses a DEST that exists |
| `verify(paths)` | list of (path, ok, message) | `ZioError` | |
| `in_store(path)` | bool | nothing | True for a file inside a zarr or N5 store, which `pack` and `scan` leave out |
| `scan(root, min_bytes=MIN_BYTES, sample=SAMPLE)` | rows | `ZioError` | Largest estimated saving first |
| `ratio_sample(path, level=3, sample=SAMPLE, parts=8)` | float | `OSError` | The estimate `scan` and `pack` use |
| `tiff_kwargs(arr=None)` | dict | nothing | `tifffile.imwrite` keywords for deflate; with a float array also the predictor, which needs imagecodecs |
| `retiff(path, min_ratio=1.05, dry_run=False)`, `retiff_tree(paths, min_ratio=1.05, dry_run=False, say=None)` | row, rows | `ZioError` | |
| `zarr_compressor(clevel=5)` | numcodecs Blosc | `ImportError` | zstd with byte shuffle, for zarr v2 arrays |
| `unpacked(root='.', base='origin/main', files=None)`, `unpacked_lines(path, lines)` | list of (path, line, why) | `ZioError` | `# zio: ok` on a line silences it |
| `unpacked_input(root='.', base='origin/main', files=None)` | dict of path to lines | `ZioError` | What `unpacked` judges; empty when there is nothing to judge |
| `walk(paths)`, `row_path(zpath)`, `sha_file(path)`, `sha_stream(fh)`, `threads()`, `have_zstd()` | helpers | `ZioError` (walk) | |
| `ZioError`, `RoundTripError`, `InUseError` | exceptions | | `RoundTripError`: the decompressed bytes differ from the source; nothing was replaced. `InUseError`: a name is taken; nothing was written |
| `add_arguments(ap)`, `run(a)`, `main(argv=None)` | parser, exit code, exit code | | The command line |

## Inputs

Any file. `save_npy` takes any numpy array without object dtype. A `.zst`, `.xz` or `.gz` made elsewhere can be read, but without a row nothing can be checked against the original.

## Outputs

`FILE.zst.json`, one per packed file:

| Field | Type | Meaning |
| --- | --- | --- |
| `path` | string | the original file name |
| `bytes` | integer | original size in bytes |
| `sha256` | string | sha256 of the original bytes (for `save_npy`, of the `.npy` bytes `np.save` would write) |
| `zst_bytes` | integer | compressed size in bytes |
| `level` | integer | zstd level or xz preset |
| `codec` | string | `zstd` or `xz` |
| `made` | string | UTC time, ISO 8601 |
| `by` | string | `kit zio` |

`pack --json` prints the fields above plus `zst`, `status` (`packed`, `skipped` or `failed`) and `ratio`, or `why` for a skipped or failed file. `unpack --json` prints `path`, `status`, `bytes` and `kept` (true when the compressed copy is still there), or `why`. File permissions are copied to the new file; modification times are not.

| Exit code | Meaning |
| --- | --- |
| `0` | done, and no file failed; for `verify`, every file matched its row; for `unpacked`, no raw write found |
| `1` | `verify`: at least one file failed its check; `unpacked`: at least one raw write found |
| `2` | bad arguments, a missing file or package, nothing to verify or to check; for `pack`, `unpack` and `retiff`, at least one file failed: each is named on stderr and stays as it was, and the others are done |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `PATH: already exists; nothing written` | A file has the name the tool would write | Move it, choose another name, or pass `overwrite=True` in Python |
| `PATH: failed: WHY` on stderr, and `"status": "failed"` with `--json` | This one file could not be read, written or checked | Read WHY; the file is as it was, and the others were done |
| `PATH: replaced by another program meanwhile; left packed` | Somebody saved a new version of the packed file while `unpack` read the old one | Nothing is lost: the new version is there. Run `unpack` again if you want it |
| `PATH: removed by another program meanwhile; NAME stays`, `NAME was removed by another program meanwhile` | The new copy was removed before the old one went | The old one is as it was |
| `PATH: a file that had this name could not get it back (WHY); it is now HIDDEN` | Two other programs wrote this file at the same moment | Nothing was removed: HIDDEN is the older of the two; compare them |
| `DIR: cannot be read (WHY); nothing was done` | A folder below the one you named is closed to you | Fix its permissions, or name the readable folders |
| `PATH: cut off; its last frame is not whole`, `PATH: cut off; it is empty` | The end of a packed file is missing | Restore it from another copy; `cat` has already written what there was |
| `gone while it was packed (another run may have packed it)` in a skipped row | Another program removed the file | Look for `FILE.zst` |
| `changed while it was packed (a writer is still on it)` in a skipped row | Its bytes changed before the last check | Pack it when that program is done |
| `NAME already exists`, `NAME exists` or `already exists; nothing written` in a skipped row | The same, inside `pack` or `unpack` | Look at that file first; nothing was changed |
| `inside a zarr or N5 store, which would read it as empty` in a skipped row | The file is a chunk | Leave it; choose a compressor when you write the store (`zarr_compressor()`) |
| `no row to check it against` after `FAIL` | `verify` met a compressed file made by something else | Nothing is wrong with it as far as this tool can tell |
| `no row: not packed by kit zio` in a skipped row | `unpack` met a compressed file made by something else | Name that file directly to unpack it; it is kept |
| `sample ratio R under M` or `ratio R under M` in a skipped row | The file would not get small enough | Leave it raw, or lower `--min-ratio` |
| `NAME.json: is not a row of kit zio, so NAME cannot be checked against it` | A file with the row's name is something else, or is damaged | Look at it; move it away to unpack without a check |
| `min ratio N: give a number above 0`, `N: give a number above 0` | `--min-ratio` is not a usable number | Give a number such as 1.1 |
| `PATH: neither it nor NAME.zst/.xz/.gz exists` | No form of the file is stored there | Check the path |
| `codec 'NAME': use zstd, xz or auto (lossless only)` | Another codec was asked for | Use one of the three |
| `PATH: decompressed N bytes sha S, source M bytes sha T` | The round trip did not match (disk or memory fault, or a damaged file) | Nothing was replaced; pack again from the original |
| `PATH: not a .zst, .xz or .gz file` | `decompress_file` got a raw file | Pass the compressed file |
| `zstd needs the zstandard package (pip install zstandard)` | zstandard is not installed | Install it, or use `--codec xz` |
| `PATH: decompressed bytes do not match the sha256 in NAME.zst.json` | The .zst or its row was changed or damaged | Do not use the file; restore it from another copy. `cat` has already written the bytes to its output |
| `PATH: no such file or folder` | A path is missing | Check the path |
| `no compressed file there; nothing was verified` | `verify` found no .zst, .xz or .gz | Check the path; this is not a pass |
| `DIR: belongs to another user; set KIT_ZIO_CACHE to a folder of your own` | Another user owns the default cache folder | Set `KIT_ZIO_CACHE` |
| `no added Python line outside tests/ and docs/; nothing was checked` | `unpacked` had nothing to judge | This is not a pass; check `--base` or the file names |
| `git diff failed; nothing was checked: ...` | git stopped with an error | Read git's message |
| `git finds no merge base with REF; nothing was checked (give --base REF or the files)` | `unpacked` outside a git checkout, or an unknown ref | Give `--base` or file names |
| `retiff needs the imagecodecs package (pip install imagecodecs)` | tifffile writes the predictor through imagecodecs | Install it |
| `PATH: the rewritten TIFF does not read back bit for bit; original kept` | A codec or library fault | Nothing changed; note the tifffile and imagecodecs versions |
| `PATH: changed while it was being rewritten; original kept` | Another process wrote the file during `retiff` | Run it again after that writer finishes |

## How it works

1. `pack` walks the paths and skips rows, temporary files, formats in `SKIP_EXT` (already compressed), symlinks, files under `MIN_BYTES` (1,000,000) and names already in use. It skips files inside a zarr or N5 store: a parent folder, as written or behind links, whose name ends in `.zarr` or `.n5` or that holds `.zarray`, `.zgroup`, `.zattrs`, `.zmetadata`, `zarr.json` or `attributes.json`.
2. It samples `SAMPLE` (8 MiB) as 8 slices spread through the file at zstd level 3 and skips the file when the ratio is under `MIN_RATIO` (1.1). Spread slices matter, because a file can open with padding that compresses far better than the rest.
3. It streams the file into a temporary name beside it at `LEVEL` (9; `save_npy` uses `WRITE_LEVEL` 3), hashing the source as it reads, with zstd's frame checksum and `threads()` workers (the container's CPU quota, at most 16).
4. It flushes that file to disk, decompresses it and compares length and sha256 with the source. A full ratio under `MIN_RATIO`, or a source that changed meanwhile, ends it here. Then it gives the file and its row their names, each in one step (a hard link) that fails when the name is in use, and flushes the folder. A run killed at any point leaves no empty or half file under a real name. Only where the file system has no hard links does it make an empty file first and rename over it; a kill between the two leaves an empty `FILE.zst` beside the untouched `FILE`: delete the empty one.
5. It hashes `FILE` again and removes it only when the hash is the same and it is still the same file (inode, size and time). For the last look it moves the file to a hidden name first, because another program could replace it between a look and the removal; a newer file gets its name back. `unpack` goes the other way with the same steps, and `retiff` replaces a TIFF the same way.
6. A killed run can leave hidden files whose names end in `.part`. Every command here skips them. Before you delete one, check that the file it was made for is there and whole: a kill inside `retiff`, or while a file waits for its last look, can leave the only copy under the hidden name.
7. `find(path)` returns `FILE` when it exists, else the first of `FILE.zst`, `FILE.xz` and `FILE.gz`. That is why `save_npy` refuses to write `FILE.zst` beside an older `FILE`: readers would keep getting the old array.

zstd is the Zstandard format, [RFC 8878](https://www.rfc-editor.org/rfc/rfc8878). `retiff` uses the floating-point predictor of Adobe's TIFF Technical Note 3.

## Cost and time

Not measured here beyond the example above, which ran in seconds. It streams in 4 MiB blocks; `load_npy` without `mmap_mode` needs the array's size in memory. Packing reads each file twice and its packed copy once. It needs free disk space for the compressed copy before the original goes.

## For agents

- **Command:** `python -m kit zio pack DIR --json`; in code `zio.save_npy` and `zio.load_npy`.
- **Parse:** rows with `status` `packed` (with `bytes`, `zst_bytes`, `ratio`) or `skipped` (with `why`).
- **Rerun:** safe; packed files are gone from the raw list and names in use are skipped.
- **Success:** exit 0; `verify` exits 0 with `ok` on every line.
- **Not a pass:** exit 2 with some files packed: read the failed rows; `scan` ratios are sampled estimates; a `.zst` with no row cannot be checked.
- **Go-ahead:** Nothing for your own local outputs.
- **Never:** pack a file a program still has open; pack a folder another program reads by plain name; run `retiff` on a file whose hash is recorded; delete an original by hand before `verify` passes.

## Tests

`python -m unittest tests.test_zio`: pack and unpack bit for bit, small and already compressed files left raw, damaged and cut-off files caught, a forced round-trip failure, a file that changes while it is packed, two runs at once, a save during `pack`, `unpack` or another save, a kill before every single step that changes a name, a file system without hard links, the order of flushing and removing, folders that cannot be read, one bad file among good ones, somebody else's files at every output name, chunks of zarr and N5 stores, also behind links, files made by other tools, `.zst` files of several frames, file modes, `save_npy` and `load_npy` for five dtypes and an empty array, `retiff` with NaN values, tags and a non-TIFF, the rules of `unpacked` and the exit codes. Tests that need zstandard, numpy, tifffile or imagecodecs are skipped without them. Network folders and very large files are not covered.

## History

- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [volcodec](volcodec.md): lossy and lossless codecs for CT volumes, with the error measured.
- [hfpull](hfpull.md): fast download of a Hugging Face bucket folder.

