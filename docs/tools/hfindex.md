# hfindex: list what is published for each scan

`python scripts/hfindex/build.py` reads the public Hugging Face listings of one account and writes one table, a row per scan, with links, sizes and licenses of its center lines, fibers, sheet fields, segment numbers and embeddings.

| Field | Value |
| --- | --- |
| Id | `hfindex` |
| Status | Current |
| Kind | script folder |
| Area | Releases and repository |
| Run | `python scripts/hfindex/build.py` |
| Code | `scripts/hfindex/` |
| Tests | `tests/test_hfindex.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Any machine, about 1 s from saved listings (measured 2027-01-01, cloud container) |
| Network | `huggingface.co`, anonymous reads of public listings, cards and index files. None with `--offline` |
| Writes | The `--csv` file, the part of the `--page` file between its two marks, and copies of the listings in `--saved` |
| Go-ahead | Not needed: it reads public pages and posts nothing |
| Released | Public `main` from the change that adds it (January 2027) |
| Guide | [What we have published for each scan](../data/per-scan.md), the page it builds |
| Checked | 2027-01-01 against commit `5a03ead` plus this change |

## What it does

Our public sets are spread over many Hugging Face datasets and buckets. The question "what have you published for scan X" needed a search. This script answers it with one table.

It reads the account's public dataset list, the cards, the index of the [center lines](umbilici.md), the table of the [Segment Atlas](atlas.md) and the card of the [embeddings](dinovol-embeddings.md). It puts every set under its scan, by the 14-digit volume id of the open data.

It never guesses. A license it does not know, a set with no scan id, or a scan with two voxel sizes stops the build and nothing is written. It does not open the data itself. The sets it lists are mostly Model output, not a reading.

## When to use it

- After a set is published, changed or removed, to rebuild [`docs/data/per-scan.md`](../data/per-scan.md).

Do not use it:

- To see everything public for a scroll, other people's work included: use [find](find.md).
- To download a center line: use [centerline](centerline.md).

## Quick start

```bash
python scripts/hfindex/build.py --date YYYY-MM-DD --page docs/data/per-scan.md --csv docs/data/per-scan.csv --saved FOLDER
```

- `YYYY-MM-DD`: the day you read the listings.
- `FOLDER`: an empty folder outside the repository. The listings are saved there, so a second run needs no network.

It ends with a line of this form:

```
hfindex: N scans, M rows
```

It worked when it prints such a line and exits with 0.

## Checks and controls

The tests build the table from a made-up account and then break it: an unknown license, a card with no scan id, a card with two scans, two voxel sizes for one scan, a set not marked public, a missing listing and a `--skip` that matches nothing. Each must stop the build and leave both files as they were. Another test compares the committed page with the committed CSV.

Sizes and links are as the listings and cards state them. The script does not check that the data is complete or right, and the table is not complete: a scan or a set missing from it may still exist.

Claim label: Sourced fact, for what the listings say on the date given. The sets themselves carry their own labels.

## Commands and options

### `python scripts/hfindex/build.py`

```
usage: build.py [-h] --date DATE --page PAGE --csv CSV [--account ACCOUNT]
                [--saved SAVED] [--offline] [--skip NAME]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--date` | required | The day the listings were read, `YYYY-MM-DD`. It is written on the page |
| `--page` | required | The Markdown page. Only the text between `<!-- hfindex:begin -->` and `<!-- hfindex:end -->` is replaced |
| `--csv` | required | The CSV to write, one row per scan and set |
| `--account` | `SharpMeow` | The Hugging Face account |
| `--saved` | none | A folder of saved listings. It is read first, and new listings are saved there |
| `--offline` | off | Read only saved listings |
| `--skip` | none | The name of a set or a scroll to leave out; repeat it for more. Case does not matter. Its set cards are not read |

## Inputs

Public addresses on `huggingface.co`, read without a token:

- `api/datasets?author=ACCOUNT`, and each listed set's `README.md` and `treesize`. A set is used when its name ends in `-lasagna`, `-lasagnetta`, `-afv-fibers` or `-weft-fibers`.
- `index.json` and the file tree of `vesuvius-center-lines`, and `atlas.csv` of `vesuvius-segment-atlas`.
- `api/buckets/ACCOUNT` and the card of `dinovol-embeddings`.

Saved copies are named by their address, percent-encoded.

## Outputs

One closing line on stdout. On stderr, `not in the table: NAME` for each dataset it does not use. The CSV has these columns:

| Field | Type | Meaning |
| --- | --- | --- |
| `scroll` | text | Scroll name |
| `scan` | text | The 14-digit volume id |
| `voxel_um` | number | Full-resolution voxel size in micrometers |
| `kind` | text | `lines`, `fibers`, `field`, `segments` or `embeddings` |
| `what` | text | What the set is |
| `count` | integer | How many lines or segments; 1 for other kinds |
| `made_by` | text | `Model output`, `Made by a person`, `Measurement`, or two of them |
| `size_bytes` | integer | Size for this scan; empty when the set is not split by scan. The size of the embeddings is the rounded one on their card |
| `size_note` | text | Why there is no size |
| `license` | text | License names, joined by `; ` |
| `link` | URL | The set, or this scan's folder in it |

| Exit code | Meaning |
| --- | --- |
| `0` | Both files were written |
| `2` | The build stopped and wrote neither file, or an argument is wrong |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `...: the card names...scans, not one` | The card names several scans and has no Scan line | Add a line `- Scan:` with the one volume |
| `...: no size` | The listing gives no size for the set or file | Read the address again later; if it stays, fix the set |
| `bucket...is not in the public listing` | The bucket is gone or not public | Check the account |
| `--skip matches no set or scroll:...` | The name is misspelled or no longer listed | Correct it or drop it |
| `hfindex: stopped, nothing written:...:...` | Any of the cases below, or a listing with a missing field | Read the rest of the line |
| `no saved copy of...` | `--offline` and the address was never saved | Run without `--offline` |
| `...has a second page, which this script does not read` | The listing is longer than one answer | Teach the script to read pages |
| `...: unknown license...` | The license is not in `LICENSES` | Read the license, then add it |
| `...: scan...is...um here and...um elsewhere` | Two sources give one scan two voxel sizes | Find the wrong one and fix it there |
| `...: no scan id` | The card or row names no volume id | Fix the card |
| `...: no scroll name (...)` | The card has no `pretty_name` that starts with a scroll name | Fix the card |
| `...: the listing does not say that it is public` | The listing holds a set that is not public | Read it without a token |
| `...: unknown kind...` | A center line is neither `person` nor `model` | Fix the index, or update the script |
| `...needs the marks...and..., once each` | The page lacks the two marks | Put them in, once each |
| `cannot read...:...` | No network, a refusal, or too many requests | Wait a few minutes and run again with the same `--saved` folder |
| `...is not JSON` | The saved or fetched text is an error page | Delete that saved file and run again |
| `scan...is listed under...and...` | Two sources give one scan two scrolls | Find the wrong one and fix it there |
| `no voxel size for scan...of...` | No source states the voxel size of the scan | Name the volume with its size in the card |
| `...: scan...but volume...` | A center line names two scans | Fix the index |
| `--date...is not a date` | `--date` is not `YYYY-MM-DD` | Write the date in that form |

## How it works

1. List the account's public datasets and keep the per-scan kinds (`SETS`).
2. Read the scan id from the card's Scan line, or from the one volume the card names.
3. Add the center lines, the segments of the atlas and the embeddings. Atlas meshes with no known scan are not counted.
4. Turn each license into one of the names in `LICENSES`. Check that every scan has one scroll and one voxel size.
5. Sort by scroll and scan, then write the CSV and the table.

## Cost and time

About 1 s from saved listings (2027-01-01, cloud container). Reading them fresh is about 90 small requests. Hugging Face limits anonymous requests, so a fresh read can stop part way; run it again with the same `--saved` folder after a few minutes.

## For agents

- **Command:** `python scripts/hfindex/build.py --date YYYY-MM-DD --page docs/data/per-scan.md --csv docs/data/per-scan.csv --saved FOLDER`
- **Parse:** the CSV, one row per scan and set; filter on `scan`.
- **Rerun:** safe. It replaces the CSV and the marked part of the page. Use a new `FOLDER` to read the listings again.
- **Success:** exit code 0 and the line `hfindex: N scans, M rows`.
- **Not a pass:** an old `--saved` folder with a new `--date`: the page would carry a wrong date.
- **Go-ahead:** Nothing.
- **Never:** add a scan by hand, or read a listing that needs a token.

## Tests

`python -m unittest tests.test_hfindex`. It uses made-up listings and no network. It does not check that Hugging Face still answers in the same form.

## History

- 2027-01-01: first version (after `5a03ead`).

## Related

- [find](find.md): everything public for one scroll, from everyone.
- [umbilici](umbilici.md), [atlas](atlas.md), [lasagnetta](lasagnetta.md): the sets and tools behind the columns.
