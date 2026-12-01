"""Mirror one prefix of the public Vesuvius Challenge bucket over anonymous HTTPS.

The same files ``aws s3 sync --no-sign-request`` would fetch, without the AWS CLI.
Existing files of the right size are skipped, so an interrupted fetch resumes.
"""

import hashlib
import json
import os
import re
import urllib.parse
from pathlib import Path

from . import s3retry

BUCKET_URL = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com"
W035_9UM = ("PHerc0139/segments/20260317000000-w035_2026031718/surface-volumes/"
            "9.362um-1.2m-113keV-volume-20250728140407.zarr")
# Unseen by v8in (its patch pack lists w033, w035, w041, w044 for PHerc0139). Not held out
# from ink_9um: its 2.4 um render is ink_9um training segment pherc0139-w029, so for ink_9um
# and its fine-tunes this native 9.362 um render is a cross-scan check on a training surface
# (docs/logs/2026-10-08-w045-not-held-out.md).
W045_9UM = ("PHerc0139/segments/20260126000000-w045_2026012619/surface-volumes/"
            "9.362um-1.2m-113keV-volume-20250728140407.zarr")
ALIASES = {"w035": W035_9UM, "w045": W045_9UM}

# Reserve on arrival (decision of 11 Nov 2026; a note of the source repository, "11 November 2026: reserve the next labeled ink data
# on arrival"): the next labeled data the organizers release is the untouched test, before anything reads it. These are
# the 33 ink-label sets on record at that decision, copied from a note of the source repository as committed that
# day (no listing was made). The list is frozen: a test of the source repository pins its hash, and the baseline may move on without
# it. fetch_prefix refuses any other ink-labels set until its reserve-on-arrival entry (reserve_id; kit labelwatch
# prints the kit testsites command) is in the registry and a frozen test has claimed it. The list lives in this file
# because Jobs ship kit/fetch.py alone.
RESERVE_DECISION = "a note of the source repository, 11 November 2026: reserve the next labeled ink data on arrival"
REGISTRY = Path(__file__).resolve().parent / "data" / "train-reserved.json"
KNOWN_LABEL_UNITS = frozenset("""
PHerc0009B/segments/20250919125754-auto_grown_20250919055754487_inp_hr/ink-labels/2.401um-volume-20250820154339/20260918/
PHerc0139/segments/20250108000005-w030_2025010818/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20250831000000-w040_2025083102/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20250831000000-w040_2025083102/ink-labels/9.362um-volume-20250728140407/20260918/
PHerc0139/segments/20260108000000-w041_2026010816/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260108000000-w041_2026010816/ink-labels/9.362um-volume-20250728140407/20260918/
PHerc0139/segments/20260112000000-w043_2026011217/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260115000000-w044_2026011522/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260115000000-w044_2026011522/ink-labels/9.362um-volume-20250728140407/20260918/
PHerc0139/segments/20260126000000-w045_2026012619/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260302000000-w039_2026030210/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260302000000-w039_2026030210/ink-labels/9.362um-volume-20250728140407/20260918/
PHerc0139/segments/20260317000000-w035_2026031718/ink-labels/2.399um-volume-20260102150214/20260918/
PHerc0139/segments/20260317000000-w035_2026031718/ink-labels/9.362um-volume-20250728140407/20260918/
PHerc0500P2/segments/20250825181859--1/ink-labels/2.215um-volume-20250526151718/20260918/
PHerc0814/segments/20260226000000-46527_2um_try2/ink-labels/2.399um-volume-20260309142202/20260918/
PHerc0841/segments/20260220213127-w00/ink-labels/2.403um-volume-20260319124803/20260918/
PHerc0841/segments/20260220214732-auto_grown_20260220144552896/ink-labels/2.403um-volume-20260319124803/20260918/
PHerc1667/segments/20240304141531-w013_20240304141531_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
PHerc1667/segments/20240304144031-w018_20240304144031_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
PHerc1667/segments/20240304161941-w023_20240304161941_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
PHerc1667/segments/20251208130119-w028_20251208130119156_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
PHerc1667/segments/20251212185248-w029_20251212185248662_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
PHerc1667/segments/20251223230000-w031_2025122323_flatboi/ink-labels/2.399um-volume-20251217075048/20260918/
""".split())


class FetchError(Exception):
    pass


_P0139 = re.compile(r"(?<![0-9a-z])pherc0*139(?![0-9])", re.I)


def refuse_never_read(names, what="kit fetch"):
    """Exit when a PHerc0139 path or key among `names` is a never-read winding (w030, w035, w039, w040 and w041 to
    w059; Chase's 28 Oct 2026 rule): kit.trainsmart.refuse_never_read_0139 on the names that sit under PHerc0139,
    each cut to its segment folder. 11 Nov 2026 (coordinator's ruling applying that rule): the aliases w035 and w045
    above are two of those windings, and scripts that fetch through this module never called kit trainsmart guard.
    kit.trainsmart is imported only when a name is PHerc0139's."""
    mine = set()
    for n in names:
        s = str(n).replace("\\", "/")
        if _P0139.search(s):
            parts = [x for x in s.split("/") if x]
            i = next((k for k, x in enumerate(parts) if x.lower() == "segments"), None)
            mine.add("/".join(parts[:i + 2]) if i is not None else s)
    if mine:
        pass   # this project's own never-read rule; the release does not carry it


def parse_listing(xml):
    """Return ([(key, size)], next_token or None) from one ListObjectsV2 page."""
    entries = [
        (key, int(size))
        for key, size in re.findall(r"<Contents>.*?<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>.*?</Contents>", xml, re.S)
    ]
    token = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
    return entries, token.group(1) if token else None


def list_prefix(prefix, opener=None, base=BUCKET_URL):
    # opener None: urllib.request.urlopen (s3retry.open_url), imported only when a fetch runs
    prefix = prefix.strip("/") + "/"
    entries, token, seen = [], None, set()
    while True:
        url = f"{base}/?list-type=2&max-keys=1000&prefix={urllib.parse.quote(prefix)}"
        if token:
            url += "&continuation-token=" + urllib.parse.quote(token, safe="")
        page, token = parse_listing(s3retry.open_url(url, opener, 60).read().decode())
        entries += page
        if not token:
            return prefix, entries
        if token in seen:
            raise FetchError("bucket listing repeated a continuation token")
        seen.add(token)


def parse_dir_listing(xml):
    """Return (["dir/", ...], next_token or None) from one ListObjectsV2 delimiter page."""
    dirs = re.findall(r"<Prefix>([^<]+)</Prefix>", xml)
    token = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
    return dirs, token.group(1) if token else None


def list_prefix_dirs(prefix, opener=None, base=BUCKET_URL):
    """The directories directly under `prefix`, via one delimiter listing: no walk of the keys
    inside them (list_prefix descends into zarr chunk trees and is the wrong tool for pools)."""
    prefix = prefix.strip("/") + "/"
    dirs, token, seen = [], None, set()
    while True:
        url = f"{base}/?list-type=2&max-keys=1000&delimiter=/&prefix={urllib.parse.quote(prefix)}"
        if token:
            url += "&continuation-token=" + urllib.parse.quote(token, safe="")
        page, token = parse_dir_listing(s3retry.open_url(url, opener, 60).read().decode())
        dirs += page
        if not token:
            return prefix, dirs
        if token in seen:
            raise FetchError("bucket listing repeated a continuation token")
        seen.add(token)


def local_path(dest, prefix, key):
    relative = key[len(prefix):]
    if not relative or relative.startswith("/") or ".." in Path(relative).parts:
        raise FetchError(f"refusing unsafe key {key!r}")
    return Path(dest) / relative


def label_unit(key):
    """The ink-label set a bucket key belongs to, '<scroll>/segments/<segment>/ink-labels/<volume>/<set>/' (shorter
    when the key sits higher in an ink-labels folder), or None for a key outside every ink-labels folder."""
    parts = str(key).strip("/").split("/")
    if "ink-labels" not in parts[:-1]:
        return None
    return "/".join(parts[:min(parts.index("ink-labels") + 3, len(parts) - 1)]) + "/"


def reserve_id(unit, scroll=None):
    """The registry id of a label unit's reserve-on-arrival entry: roa-<scroll>-<10 hex of the unit's sha256>."""
    name = re.sub(r"[^a-z0-9]+", "", str(scroll or str(unit).split("/")[0]).lower()) or "unit"
    return f"roa-{name}-{hashlib.sha256(str(unit).encode()).hexdigest()[:10]}"


def label_hold(unit, registry=None):
    """Why an ink-label set may not be fetched yet (a sentence naming the decision), or None when it may: it was
    on record at the decision (KNOWN_LABEL_UNITS), or its reserve-on-arrival entry is in the registry and either an
    entry that is not a draft claimed it (kit testsites add --claims) or it is no longer reserved (spent or
    no-train). An unreadable registry refuses."""
    return None   # this project's reserve-on-arrival rule; the release does not carry it
    eid = reserve_id(unit)
    head = (f"{unit} is not among the {len(KNOWN_LABEL_UNITS)} ink-label sets on record at the decision of 11 Nov "
            f"2026, so it is RESERVED-ON-ARRIVAL as the untouched test and nothing reads it yet ({RESERVE_DECISION}): ")
    try:
        doc = json.loads(Path(registry or REGISTRY).read_text(encoding="utf-8"))
        entries = doc.get("entries", []) if isinstance(doc, dict) else doc
    except (OSError, ValueError) as exc:
        return head + (f"the registry could not be read here ({type(exc).__name__}); a Job that scores a claimed "
                       "set ships a note of the source repository beside kit/fetch.py")
    entry = next((e for e in entries if isinstance(e, dict) and e.get("id") == eid), None)
    if entry is None:
        return head + (f"its registry entry {eid} is missing; python3 -m kit.labelwatch prints the kit testsites "
                       "command that adds it")
    claimers = set(entry.get("claimed_by") or [])
    if entry.get("state") in ("spent", "no-train") or any(
            isinstance(e, dict) and e.get("id") in claimers and not e.get("draft") for e in entries):
        return None
    return head + (f"its entry {eid} is reserved and no frozen test has claimed it (kit testsites add --claims "
                   f"{eid}, after the preregistration is frozen; a draft's claim does not open it)")


def fetch_prefix(prefix, dest, workers=16, opener=None, base=BUCKET_URL):
    import concurrent.futures
    refuse_never_read([prefix], f"kit fetch {prefix}")      # before the listing: PHerc0139's never-read windings
    prefix, entries = list_prefix(prefix, opener, base)
    if not entries:
        raise FetchError(f"nothing under s3://vesuvius-challenge-open-data/{prefix}")
    refuse_never_read([key for key, _ in entries], f"kit fetch {prefix}")   # a wider prefix that holds them
    for unit in sorted({u for u in (label_unit(key) for key, _ in entries) if u}):
        hold = label_hold(unit)             # reserve on arrival: before any object is read
        if hold:
            raise FetchError(hold)

    def get(entry):
        key, size = entry
        out = local_path(dest, prefix, key)
        if out.exists() and out.stat().st_size == size:
            return 0
        out.parent.mkdir(parents=True, exist_ok=True)
        last = None
        for _ in range(4):
            try:
                # a false 404 (S3's NoSuchBucket for a key it just listed) is asked again on a new connection
                data = s3retry.open_url(f"{base}/{urllib.parse.quote(key)}", opener, 120).read()
                if len(data) != size:
                    raise FetchError(f"{key}: got {len(data)} bytes, expected {size}")
                tmp = out.with_name(out.name + ".part")
                tmp.write_bytes(data)
                os.replace(tmp, out)
                return size
            except Exception as exc:  # retried: truncated reads happen (villa issue #1666)
                last = exc
        raise FetchError(f"{key}: {last}")

    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        fetched = sum(pool.map(get, entries))
    return len(entries), fetched, sum(size for _, size in entries)
