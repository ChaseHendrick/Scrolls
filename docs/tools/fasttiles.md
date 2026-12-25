# fasttiles: read overlapping surface tiles, each stored chunk once

Reads the overlapping tiles of a surface volume for an ink model while fetching every stored chunk once, from a folder or over HTTP, and has a command that checks the tiles against a plain reader byte for byte.

| Field | Value |
| --- | --- |
| Id | `fasttiles` |
| Status | Current |
| Kind | kit module, kit entry point |
| Area | Ink maps and models |
| Run | `from kit import fasttiles`; `python3 -m kit.fasttiles check` |
| Code | `kit/fasttiles.py` |
| Tests | `tests/test_fasttiles.py` |
| Needs | Python 3.10 or newer, numpy; urllib3 for `stream_tiles_fast` only (tested with 2.8.0) |
| Runs on | Any CPU; tested on Linux only. 128 tiles from a made-up volume on disk in about half a second on a shared 4-core Intel Xeon (measured 2026-12-25, see [Cost and time](#cost-and-time)) |
| Network | None for a folder; for an http(s) address, that host, and any host it redirects to (through the proxy named in the environment, if any) |
| Writes | Nothing (prints only); `stream_tiles_fast` takes shared memory while it runs and gives it back |
| Go-ahead | Not needed: it only reads |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

A surface volume is the CT resampled along a traced sheet: layers x height x width, stored in chunks of 128 x 128 pixels. An ink model reads it in tiles, usually 256 x 256 pixels every 128 pixels, so neighboring tiles share most of their pixels. A reader that fetches each tile on its own fetches a chunk inside the segment four times.

`stream_tiles` walks the chunk rows from top to bottom, holds the last two rows (tile / chunk rows in general) in memory and cuts every tile from there. Each chunk is fetched once. Because the chunks of these volumes hold all layers one after another, not compressed, it also reads only the layers you ask for.

`stream_tiles_fast` gives the same tiles from an http(s) address with several processes that keep their connections and write straight into shared memory. `naive_tiles` is the plain reader, kept as the reference.

A chunk that is not stored reads as zeros, as zarr defines it. Anything else is an error: a file of the wrong length, a server that keeps failing, S3's 404 that names another reason than a missing key. The tiles are CT values, not ink and not a reading.

## When to use it

- You run an ink model over a published surface volume in overlapping tiles, and reading takes a good part of the time or you pay for requests.
- You want to know that a faster reader gives the same tiles: `python3 -m kit.fasttiles check`.

Do not use it:

- For compressed volumes, volumes with several chunks in depth, or types other than uint8: it refuses them. Use the zarr package.
- When tiles do not overlap (stride equal to the tile size): there is nothing to save.
- For tiles in random order, such as training samples: use [scrollperf](scrollperf.md).
- To make layer TIFFs: use [layers](layers.md).

## Quick start

```bash
python3 -m kit.fasttiles check VOLUME.zarr/0 --rows 0 8 --cols 0 16 --layers 23 85
```

`VOLUME.zarr/0` is the folder or address that holds `.zarray`; `--rows` and `--cols` are chunk numbers. On a made-up volume of random values (109 layers, 9 x 17 chunks of 128 x 128) it printed, with `--repeats 5`, on 25 December 2026 on the machine of [Cost and time](#cost-and-time):

```
naive_tiles: 512 chunk reads (0 not stored), 520093696 bytes, seconds 0.77, 0.72, 0.58, 0.61, 0.58
stream_tiles: 153 chunk reads (0 not stored), 155418624 bytes, seconds 0.62, 0.50, 0.49, 0.46, 0.49
128 tiles: the same bytes from every reader
```

It worked when the last line says the bytes are the same and the exit code is 0. In Python:

```python
from kit.fasttiles import open_source, stream_tiles
src = open_source("VOLUME.zarr/0")
for batch in stream_tiles(src, range(0, 8), range(0, 16), layers=(23, 85)):
    print(batch.tiles.shape, batch.origins[0])      # (64, 62, 256, 256) [0 0]
```

## Checks and controls

`check` runs the plain reader and the streaming ones over the same window and compares the sha256 of every tile and the order of their origins. It can fail: the tests change one voxel of one tile and it exits 1 without printing a speed. A window where nothing is stored is not a pass either; it exits 1 and says that nothing was compared.

The tests also compare the tiles with the array itself, so an error that both readers share would show. Scope: made-up volumes on this machine's disk and on a web server on the same machine. No scan was read for this page, and no speed over a real network is claimed.

Claim label: None (it copies bytes; the timings are measurements on one machine).

## Commands and options

### `python3 -m kit.fasttiles check`

```
usage: python3 -m kit.fasttiles check [-h] --rows FIRST END --cols FIRST END
                                      [--layers FIRST END] [--tile TILE]
                                      [--stride STRIDE] [--workers WORKERS]
                                      [--fast] [--procs PROCS] [--conns CONNS]
                                      [--repeats REPEATS] [--json]
                                      volume
```

| Option | Default | Meaning |
| --- | --- | --- |
| `volume` | required | The level that holds `.zarray`: a folder or an http(s) address |
| `--rows FIRST END` | required | Chunk rows in which tiles start, `END` not included |
| `--cols FIRST END` | required | Chunk columns in which tiles start, `END` not included |
| `--layers FIRST END` | all layers | Layers to read, `END` not included |
| `--tile TILE` | `256` | Tile edge in pixels, a multiple of the chunk edge |
| `--stride STRIDE` | `128` | Pixels between tiles, a multiple of the chunk edge |
| `--workers WORKERS` | `32` | Threads: tiles at once for `naive_tiles`, chunks at once for `stream_tiles` |
| `--fast` | off | Also run `stream_tiles_fast`; http(s) addresses only, needs urllib3 |
| `--procs PROCS` | `4` | Processes of `stream_tiles_fast` |
| `--conns CONNS` | `16` | Connections of each of those processes |
| `--repeats REPEATS` | `3` | Timed runs of each reader, after the one run that compares the tiles; `0` for no timing |
| `--json` | off | Print the record as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `open_source(base, **kw)` | `HttpSource` or `LocalSource` | `FastTilesError` | By the look of `base`: `http://` or `https://`, else a folder |
| `LocalSource(root)` | a source | `FastTilesError` | `.grid`, `.stats` and `.get(cy, cx, z0, z1)`: a uint8 array, or None when the chunk is not stored |
| `HttpSource(base, timeout=60, tries=TRIES)` | a source | `FastTilesError` | The same over HTTP, one ranged request per chunk; `TRIES` is 8, with pauses of 0.2 to 2 s |
| `stream_tiles(src, rows, cols, layers=None, tile=256, stride=128, batch=64, workers=32, skip_empty=True, depth=4)` | yields `Batch` | `FastTilesError` | `rows` and `cols` are ranges of chunk numbers with step 1; tiles in row order; `skip_empty` leaves out tiles of which no chunk is stored |
| `naive_tiles(src, rows, cols, layers=None, tile=256, stride=128, batch=64, workers=1, skip_empty=True)` | yields `Batch` | `FastTilesError` | The reference reader: same tiles, same order, every tile with its own reads |
| `stream_tiles_fast(base, rows, cols, layers=None, tile=256, stride=128, batch=64, procs=4, conns=16, depth=16, skip_empty=True, stats=None, timeout=60, bands=False)` | yields `Batch`, or `Band` with `bands=True` | `FastTilesError` | http(s) only. Outside Linux it starts its processes afresh, so call it under `if __name__ == "__main__":` |
| `Batch(tiles, origins)` | a batch | Not applicable | `tiles` (n, layers, tile, tile) uint8; `origins` (n, 2) pixel y, x of the top left corners |
| `Band(rows, have, y0, x0)` | a band | Not applicable | One row of tiles as views into shared memory, without a copy, for cutting on a GPU. `.tiles(stride=128, skip_empty=True)` cuts copies. It expires when the next one is asked for |
| `ring_bytes(cols, layers, tile=256, chunk=128, depth=16)` | int | Not applicable | Shared memory `stream_tiles_fast` takes; `layers` is a count |
| `reuse_factor(tile=256, stride=128, ny=None, nx=None, chunk=128)` | float | `FastTilesError` | Chunk reads of the plain reader over those of the streaming one, for ny x nx tiles or a large grid |
| `parse_grid(text, where='the volume')` | `Grid` | `FastTilesError` | Reads a `.zarray` text and refuses volumes this reader cannot use |
| `Grid(layers, height, width, chunk, sep)` | a grid | Not applicable | Also `.rows`, `.cols` (chunk counts) and `.chunk_bytes` |
| `Stats()` | counters | Not applicable | `chunks` asked for, how many are `missing`, `bytes` read |
| `check(base, rows, cols, layers=None, tile=256, stride=128, workers=32, fast=False, procs=4, conns=16, repeats=3)` | dict | `FastTilesError` | The record `--json` prints |
| `FastTilesError()` | an exception | Not applicable | A `ValueError` |
| `main(argv=None)` | exit code | Not applicable | The command line |

## Inputs

One level of a zarr v2 array, layers x height x width: uint8, not compressed, no filters, C order, `fill_value` 0, square chunks that each hold every layer, separator `/` or `.`. Many surface volumes of the open data have this form; the reader checks `.zarray` and refuses the others. Give the level (`.../NAME.zarr/0`), not the top folder.

A chunk file that a broken download never wrote looks the same as one the volume does not store, and reads as zeros. The reader cannot tell them apart: compare `stats.missing` (`missing` in the check's record) with what you expect.

Rows and columns count chunks, not pixels: chunk column 3 starts at pixel 384. A tile that reaches past the volume's height or width is zero there, in every reader. The last row and column of chunks are stored whole; whatever their padding holds is set to 0.

## Outputs

`check` prints one line per reader and a verdict, or with `--json` one object:

| Field | Type | Meaning |
| --- | --- | --- |
| `volume`, `rows`, `cols`, `layers`, `tile`, `stride` | as given | What was read |
| `chunk` | int | Chunk edge in pixels |
| `tiles` | int | Tiles compared |
| `same` | bool | True when tiles were compared and every reader gave the same bytes in the same order |
| `readers` | object | Per reader: `chunk_reads`, `missing` (not stored) and `bytes` of one run, and `seconds`, a list, or null when nothing was compared, a reader was wrong or `--repeats` is 0 |

| Exit code | Meaning |
| --- | --- |
| `0` | The tiles are the same |
| `1` | A tile differs, or nothing is stored in the window |
| `2` | A wrong argument, or a volume or answer that cannot be used; one line on stderr |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `fasttiles: MESSAGE` on stderr, exit code 2 | One of the errors below | See its row |
| `BASE: no readable .zarray here (REASON)` | The folder is not a zarr level | Give the level folder, such as `NAME.zarr/0` |
| `BASE: the server has no .zarray here` | The address is not a zarr level | As above |
| `BASE: .zarray is not zarr v2 metadata (REASON)` | The file is empty, cut off or zarr v3 | Fetch it again, or use the zarr package |
| `BASE: this volume cannot be read here: REASON` | Compressed, not uint8, several chunks in depth and the like | Use the zarr package |
| `tile N and stride N must be multiples of the chunk edge N, and the tile no larger than the volume` | Tiles are cut on chunk edges | Choose multiples, such as 256 and 128 |
| `tile and stride must be multiples of the chunk edge, and stride at most tile` | The same, from `reuse_factor` | As above |
| `stride N must be a multiple of the chunk edge N` | The same, from `Band.tiles` | As above |
| `rows A to B step S: use a range inside 0 to N, step 1` | The window is empty, stepped or outside the volume | Choose chunk numbers inside it; `cols` has the same check |
| `layers A to B: the volume has 0 to N` | Layers outside the volume, or none | Choose layers inside it |
| `PATH: N bytes, a whole chunk has N: cut off or not this volume's` | A chunk file has the wrong length | Fetch the file again |
| `URL: no usable answer in 8 tries (REASON)` | The server kept failing, ignored the byte range, or holds a chunk of the wrong length | Read the reason; try later or with fewer connections |
| `BASE: stream_tiles_fast reads http(s) addresses; use stream_tiles for a folder` | A folder was given to the fast reader | Use `stream_tiles`; leave out `--fast` |
| `stream_tiles_fast needs urllib3: python3 -m pip install urllib3` | urllib3 is not installed | Install it |
| `the ring needs N bytes of shared memory and /dev/shm has N: use fewer cols, fewer layers or a smaller depth` | The rows held in shared memory do not fit | Read the segment in column strips, or lower `depth` |
| `this Band has expired: use it before asking for the next one` | A `Band` was kept past its turn | Cut or copy its tiles inside the loop |
| `READER: a timed run gave N tiles, not N` | The volume changed while `check` ran | Run it again on a volume that is not being written |

## How it works

1. `.zarray` is read and checked. A chunk is layers x C x C bytes in C order, so layers z0 to z1 are the bytes z0 * C * C to z1 * C * C.
2. For a tile of k = tile / C chunks a side, chunk rows are fetched `depth` ahead by a pool of threads. The last k rows are joined, and the tiles of that row are cut from them every stride / C chunks.
3. For ny x nx tiles with stride C the plain reader asks for ny * nx * k * k chunks and the streaming one for (ny + k - 1) * (nx + k - 1). For 256 pixel tiles every 128 pixels that tends to 4 to 1 on a large grid; it is 3.35 to 1 for the 8 x 16 tiles above.
4. Over HTTP every request names its byte range, and the answer's `Content-Range` must name the same range of a whole chunk. A failure is tried again up to 8 times. A 404 counts as not stored unless S3 names another reason than `NoSuchKey` (the rule of [s3retry](s3retry.md)).
5. `stream_tiles_fast` splits each chunk row over its processes. Each reads the bytes straight into a ring of `depth` + k + 1 chunk rows in shared memory.

## Cost and time

Measured 2026-12-25 with the command in [Quick start](#quick-start), on a shared 4-core cloud machine (Intel Xeon, 2.6 GHz) under other load (load average about 5), Python 3.13, numpy 2.5.3. Input: the made-up volume there, 273 MB, already in the file cache. 128 tiles of 62 layers, 32 threads for both readers, tiles compared byte for byte first.

| Reader | Chunk reads | Bytes | Seconds, five runs |
| --- | --- | --- | --- |
| `naive_tiles` | 512 | 520,093,696 | 0.58 to 0.77 |
| `stream_tiles` | 153 | 155,418,624 | 0.46 to 0.62 |

So the reads fall by 3.35 times, but from files already in memory the time falls only by about a fifth, since cutting the tiles costs both readers the same. How much time it saves over a network depends on the network; that is not measured here, nor is `stream_tiles_fast`.

Memory: `stream_tiles` holds up to tile / chunk + `depth` rows of chunks. `stream_tiles_fast` takes `ring_bytes(...)`: 62 layers of 600 columns with `depth` 16 need 11.6 GB, so read a wide segment in strips.

## For agents

- **Command:** `python3 -m kit.fasttiles check VOLUME.zarr/0 --rows A B --cols A B --json`; in code, `stream_tiles(open_source(BASE), range(A, B), range(A, B), layers=(A, B))`.
- **Parse:** `same`, `tiles`, and per reader `chunk_reads`, `bytes`, `seconds`.
- **Rerun:** Safe; it writes nothing. Over HTTP every run fetches the window again, (2 or 3) x (1 + `--repeats`) times in all.
- **Success:** Exit 0 and `same: true` with `tiles` above 0.
- **Not a pass:** Exit 1 with `tiles` 0 (nothing stored there); a speed from files in the cache taken for a speed over a network.
- **Go-ahead:** Nothing.
- **Never:** Read reserved or held-out segments with it; call the tiles ink or a reading.

## Tests

`python3 -m unittest tests.test_fasttiles -v`: 21 tests on made-up volumes. Every reader against the plain one and the array itself, several tile sizes and strides, chunks that are not stored, zeros past the volume's edge, both separators, each chunk read once; over HTTP on this machine: 503, a false 404, a short answer, a cut-off object and an ignored range stop each reader, and one that recovers does not; cut-off and empty files, volumes and windows it cannot read; the command's exit codes. The three tests of `stream_tiles_fast` alone skip without urllib3. Not covered: real scans, a real network, a proxy, macOS or Windows.

## History

- 2026-12-25: first public version (built on public `main` at `284f5ad2`).

## Related

- [scrollperf](scrollperf.md): random patches for training, from the same kind of store.
- [layers](layers.md): a surface volume to numbered layer TIFFs.
- [s3retry](s3retry.md): when S3's 404 does not mean that a key is missing.
- [gpurender](gpurender.md): resamples CT along a surface, the step before.
