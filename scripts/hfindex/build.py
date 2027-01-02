#!/usr/bin/env python3
"""Build the table "what have we published for scan X" from public Hugging Face listings.

Every request is anonymous: no token is read or sent. A license the script does not know, a set with
no scan id, a scan with two voxel sizes or a listing that is not there stops the build with exit
code 2 and writes nothing. Standard library only. Page: docs/tools/hfindex.md.
"""
import argparse
import csv
import datetime
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

HUB = "https://huggingface.co"
LINES, ATLAS, DINOVOL = "vesuvius-center-lines", "vesuvius-segment-atlas", "dinovol-embeddings"
# one dataset per scan, told by the end of its name: (column, what it is)
SETS = {
    "-lasagna": ("field", "villa lasagna field"),
    "-lasagnetta": ("field", "Lasagnetta field"),
    "-afv-fibers": ("fibers", "AFV V2 fibers"),
    "-weft-fibers": ("fibers", "Weft fibers"),
}
COLUMNS = (("lines", "Center lines"), ("fibers", "Fibers"), ("field", "Sheet fields"),
           ("segments", "Segments measured"), ("embeddings", "Embeddings"))
LICENSES = {
    "cc-by-nc-4.0": "CC BY-NC 4.0",
    "cc by-nc 4.0": "CC BY-NC 4.0",
    "cc by-nc 4.0 (vesuvius challenge open data terms)": "CC BY-NC 4.0",
    "cc-by-4.0": "CC BY 4.0",
    "cc by 4.0": "CC BY 4.0",
    "mit": "MIT",
}
USUAL = "CC BY-NC 4.0"
MODEL = "Model output"
FIELDS = ("scroll", "scan", "voxel_um", "kind", "what", "count", "made_by", "size_bytes", "size_note", "license", "link")
SCAN = re.compile(r"(?<!\d)(\d{14})(?!\d)")
VOLUME = re.compile(r"(?<!\d)(\d{14})-(\d+(?:\.\d+)?)um")
SCROLL = re.compile(r"PHerc\w+")
BEGIN, END = "<!-- hfindex:begin -->", "<!-- hfindex:end -->"


class Stop(Exception):
    """The listings do not say enough; nothing is guessed."""


class Listings:
    """Reads a public URL, or its saved copy in `saved`. Offline, a missing copy stops the build."""

    def __init__(self, saved=None, offline=False):
        self.saved, self.offline = Path(saved) if saved else None, offline

    def text(self, url):
        copy = self.saved / quote(url, safe="") if self.saved else None
        if copy and copy.is_file():
            return copy.read_text(encoding="utf-8")
        if self.offline:
            raise Stop(f"no saved copy of {url}")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "hfindex"}), timeout=60) as r:
                body, more = r.read().decode("utf-8"), r.headers.get("Link") or ""
        except (urllib.error.URLError, OSError) as e:
            raise Stop(f"cannot read {url}: {e}") from e
        if 'rel="next"' in more:
            raise Stop(f"{url} has a second page, which this script does not read")
        if copy:
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(body, encoding="utf-8")
        return body

    def json(self, url):
        try:
            return json.loads(self.text(url))
        except ValueError as e:
            raise Stop(f"{url} is not JSON") from e


def license_name(raw, where):
    try:
        return LICENSES[str(raw).strip().lower()]
    except KeyError:
        raise Stop(f"{where}: unknown license {raw!r}") from None


def size_of(raw, where):
    if not isinstance(raw, int) or isinstance(raw, bool) or raw <= 0:
        raise Stop(f"{where}: no size")
    return raw


def card_scan(text, where):
    """The one scan a card is about: from its Scan line, else the one volume the card names."""
    line = next((l for l in text.splitlines() if re.match(r"- (\*\*)?Scan:", l)), "")
    for part in (line, text):
        ids = set(m[0] for m in VOLUME.findall(part)) or set(SCAN.findall(part) if part is line else ())
        if len(ids) == 1:
            return ids.pop(), dict(VOLUME.findall(part))
        if ids:
            break
    raise Stop(f"{where}: the card names {len(ids)} scans, not one" if ids else f"{where}: no scan id in the card")


class Table:
    def __init__(self, skip=()):
        self.rows, self.voxels = {}, {}
        self.skip, self.skipped = {s.lower() for s in skip}, set()

    def skips(self, name):
        """True when --skip names this set or scroll."""
        hit = {str(name).lower()} & self.skip
        self.skipped |= hit
        return bool(hit)

    def voxel(self, scan, um, where):
        um = float(um)
        if self.voxels.setdefault(scan, um) != um:
            raise Stop(f"{where}: scan {scan} is {um:g} um here and {self.voxels[scan]:g} um elsewhere")

    def add(self, scroll, scan, kind, what, license, link, *, size=None, note="", count=1, made_by=MODEL, where=""):
        if not SCAN.fullmatch(str(scan or "")):
            raise Stop(f"{where or link}: no scan id")
        if not SCROLL.fullmatch(str(scroll or "")):
            raise Stop(f"{where or link}: no scroll name ({scroll!r})")
        if self.skips(scroll):
            return
        key = (scroll, scan, kind, what, link)
        row = self.rows.setdefault(key, {"count": 0, "size": 0, "note": note, "license": set(), "made_by": set()})
        row["count"] += count
        row["size"] += size or 0
        row["license"].add(license)
        row["made_by"].add(made_by)

    def finish(self):
        scrolls, out = {}, []
        order = [k for k, _ in COLUMNS]
        for (scroll, scan, kind, what, link), r in sorted(
                self.rows.items(), key=lambda kv: (kv[0][0], kv[0][1], order.index(kv[0][2]), kv[0][3], kv[0][4])):
            if scrolls.setdefault(scan, scroll) != scroll:
                raise Stop(f"scan {scan} is listed under {scroll} and {scrolls[scan]}")
            if scan not in self.voxels:
                raise Stop(f"no voxel size for scan {scan} of {scroll}")
            out.append(dict(zip(FIELDS, (
                scroll, scan, f"{self.voxels[scan]:g}", kind, what, str(r["count"]), "; ".join(sorted(r["made_by"])),
                str(r["size"] or ""), r["note"], "; ".join(sorted(r["license"])), link))))
        return out


def read_sets(src, account, table, say):
    for d in src.json(f"{HUB}/api/datasets?author={account}&full=true&limit=500"):
        name = d["id"].split("/", 1)[1]
        if d.get("private") is not False:
            raise Stop(f"{name}: the listing does not say that it is public")
        end = next((e for e in SETS if name.endswith(e)), None)
        if name in (LINES, ATLAS):
            continue
        if end is None or table.skips(name) or table.skips(name.split("-")[0]):
            say(f"not in the table: {name}")
            continue
        page = f"{HUB}/datasets/{account}/{name}"
        card = src.text(f"{page}/resolve/main/README.md")
        title = re.search(r"^pretty_name: (\S+)", card, re.M)
        scan, sizes = card_scan(card, name)
        for s, um in sizes.items():
            table.voxel(s, um, name)
        size = size_of(src.json(f"{HUB}/api/datasets/{account}/{name}/treesize/main").get("size"), name)
        table.add(title and title[1], scan, *SETS[end], license_name((d.get("cardData") or {}).get("license"), name),
                  page, size=size, where=name)


def read_lines(src, account, table):
    page = f"{HUB}/datasets/{account}/{LINES}"
    index = src.json(f"{page}/resolve/main/index.json")
    tree = src.json(f"{HUB}/api/datasets/{account}/{LINES}/tree/main?recursive=true&limit=1000")
    sizes = {f["path"]: f["size"] for f in tree if f["type"] == "file"}
    people = {"person": "Made by a person", "model": MODEL}
    for f in index["files"] + index["other_scans"]:
        where = f"{LINES}/{f['file']}"
        if f.get("kind") not in people:
            raise Stop(f"{where}: unknown kind {f.get('kind')!r}")
        for s, um in VOLUME.findall(f.get("volume") or ""):
            if s != f["scan"]:
                raise Stop(f"{where}: scan {f['scan']} but volume {s}")
            table.voxel(s, um, where)
        table.add(f["scroll"], f["scan"], "lines", "center lines", license_name(f.get("licence"), where),
                  f"{page}/tree/main/{f['file'].rsplit('/', 1)[0]}", size=size_of(sizes.get(f["file"]), where),
                  made_by=people[f["kind"]], where=where)


def read_atlas(src, account, table):
    page = f"{HUB}/datasets/{account}/{ATLAS}"
    seen = set()
    for r in csv.DictReader(io.StringIO(src.text(f"{page}/resolve/main/atlas.csv"))):
        if not r["volume"]:  # the atlas does not know this mesh's scan
            continue
        where = f"{ATLAS}/{r['id']}"
        table.voxel(r["volume"], r["voxel_um"], where)
        key = (r["scroll"], r["volume"], r["segment"])
        table.add(r["scroll"], r["volume"], "segments", "segments measured", license_name(r["license"], where), page,
                  note="one table for all scans", count=int(key not in seen), made_by="Measurement", where=where)
        seen.add(key)


def read_embeddings(src, account, table):
    listed = {b["id"]: b for b in src.json(f"{HUB}/api/buckets/{account}")}
    if listed.get(f"{account}/{DINOVOL}", {}).get("private") is not False:
        raise Stop(f"bucket {DINOVOL} is not in the public listing")
    page = f"{HUB}/buckets/{account}/{DINOVOL}"
    card = src.text(f"{page}/resolve/README.md")
    scan, sizes = card_scan(card, DINOVOL)
    for s, um in sizes.items():
        table.voxel(s, um, DINOVOL)
    scroll = re.search(r"^- \*\*Scan:\*\* (\w+)", card, re.M)
    lic = re.search(r"^- \*\*License:\*\* ([^,]+),", card, re.M)
    size = re.search(r"^\| Everything \| (\d+) GB", card, re.M)
    table.add(scroll and scroll[1], scan, "embeddings", "dinovol embeddings", license_name(lic and lic[1], DINOVOL),
              f"{page}/tree/{scroll and scroll[1]}", size=size_of(size and int(size[1]) * 10 ** 9, DINOVOL), where=DINOVOL)


def build(src, account, skip=(), say=lambda s: None):
    table = Table(skip)
    read_sets(src, account, table, say)
    read_lines(src, account, table)
    read_atlas(src, account, table)
    read_embeddings(src, account, table)
    unused = sorted(table.skip - table.skipped)
    if unused:
        raise Stop(f"--skip matches no set or scroll: {', '.join(unused)}")
    return table.finish()


def human(size):
    for unit, step in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if size >= step:
            n = size / step
            return f"{n:,.0f} {unit}" if n >= 100 else f"{n:.1f} {unit}"
    return f"{size} B"


def cell(r):
    what = f"{r['count']} segments" if r["kind"] == "segments" else r["what"]
    if r["kind"] == "lines":
        what = f"{r['count']} lines"
    if r["count"] == "1":
        what = what.replace("segments", "segment").replace(" lines", " line")
    parts = [f"[{what}]({r['link']})"]
    if r["size_bytes"]:
        parts.append(human(int(r["size_bytes"])))
    if r["license"] != USUAL:
        parts.append(r["license"])
    if r["kind"] == "lines" and r["made_by"] != MODEL:
        parts.append("some made by people" if MODEL in r["made_by"] else "made by people")
    return ", ".join(parts)


def markdown(rows, date):
    scans = {}
    for r in rows:
        scans.setdefault((r["scroll"], r["scan"], r["voxel_um"]), {}).setdefault(r["kind"], []).append(cell(r))
    out = [BEGIN, f"Read from the public listings on {date}: {len(scans)} scans of {len({s[0] for s in scans})} scrolls.", "",
           "| Scroll | Scan | Voxel (um) | " + " | ".join(t for _, t in COLUMNS) + " |",
           "| --- | --- | ---: |" + " --- |" * len(COLUMNS)]
    for (scroll, scan, um), kinds in scans.items():
        out.append(f"| {scroll} | `{scan}` | {um} | " + " | ".join("<br>".join(kinds.get(k, [])) for k, _ in COLUMNS) + " |")
    return "\n".join(out + [END])


def main(argv=None):
    p = argparse.ArgumentParser(description="Build the per-scan table of an account's public geometry sets.")
    p.add_argument("--date", required=True, help="the day the listings were read, YYYY-MM-DD; written on the page")
    p.add_argument("--page", required=True, type=Path, help="Markdown page; the text between its hfindex marks is replaced")
    p.add_argument("--csv", required=True, type=Path, help="CSV to write, one row per scan and set")
    p.add_argument("--account", default="SharpMeow", help="Hugging Face account (default SharpMeow)")
    p.add_argument("--saved", type=Path, help="folder of saved listings: read from it first, and save there")
    p.add_argument("--offline", action="store_true", help="read only saved listings")
    p.add_argument("--skip", action="append", default=[], metavar="NAME", help="a set or a scroll to leave out (repeatable)")
    a = p.parse_args(argv)
    try:
        try:
            datetime.date.fromisoformat(a.date)
        except ValueError:
            raise Stop(f"--date {a.date} is not a date") from None
        page = a.page.read_text(encoding="utf-8") if a.page.is_file() else ""
        if page.count(BEGIN) != 1 or page.count(END) != 1 or page.index(BEGIN) > page.index(END):
            raise Stop(f"{a.page} needs the marks {BEGIN} and {END}, once each")
        rows = build(Listings(a.saved, a.offline), a.account, a.skip, lambda s: print(s, file=sys.stderr))
    except (Stop, KeyError, TypeError, ValueError) as e:
        print(f"hfindex: stopped, nothing written: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    text = io.StringIO()
    w = csv.DictWriter(text, FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    new = page[:page.index(BEGIN)] + markdown(rows, a.date) + page[page.index(END) + len(END):]
    for path, body in ((a.csv, text.getvalue()), (a.page, new)):
        part = path.with_name(path.name + ".part")
        part.write_text(body, encoding="utf-8")
        os.replace(part, path)
    print(f"hfindex: {len({r['scan'] for r in rows})} scans, {len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
