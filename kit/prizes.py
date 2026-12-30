"""Dated snapshot of the open Vesuvius Challenge prizes.

The snapshot is a copy of https://scrollprize.org/prizes and villa's
``prizeEligibility.json`` on the date in its ``checked`` field. The live page wins
when they disagree. An eligible entry's ``volume`` is the scan the prize was announced on; ``other_volumes`` are later
reconstructions the page lists beside it.
"""

import json
from datetime import date, datetime
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
SNAPSHOT = DATA_DIR / "prizes-2026-12-30.json"
DATA_BROWSER = "https://scrollprize.org/data_browser/"


def load(path=SNAPSHOT):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def deadline_date(prize):
    return datetime.fromisoformat(prize["deadline"]).date()


def days_left(prize, today=None):
    today = today or date.today()
    return (deadline_date(prize) - today).days


def find(snapshot, prize_id):
    for prize in snapshot["prizes"]:
        if prize["id"] == prize_id:
            return prize
    raise KeyError(prize_id)


def closed(prize):
    """The ``closed`` record of a prize that takes no more entries (``date``, ``source``, ...), or None while it is open.

    A closed prize keeps its last eligible list. The public media rule reads those lists, so closing a prize never
    clears a scroll for public pictures.
    """
    return prize.get("closed") or None


def off_page(prize):
    """True once a closed prize has left the prize page (``closed.off_page`` holds the date it was first seen gone)."""
    return bool((closed(prize) or {}).get("off_page"))


def closed_note(prize):
    """One sentence saying that ``prize`` is closed and who said so, or "" while it is open."""
    shut = closed(prize)
    return f"The {prize['title']} Prize is closed ({shut['source']}) and takes no more entries." if shut else ""


def eligible_entry(snapshot, scroll, prize_id="first-letters-2027"):
    """Return the eligibility entry for ``scroll`` under ``prize_id``, or None. A closed prize keeps its last list."""
    wanted = normalize_scroll(scroll)
    for entry in find(snapshot, prize_id)["eligible"]:
        if normalize_scroll(entry["scroll"]) == wanted:
            return entry
    return None


def eligible_volume(snapshot, scroll, prize_id="first-letters-2027"):
    """Return the eligible volume id for ``scroll`` under ``prize_id``, or None."""
    entry = eligible_entry(snapshot, scroll, prize_id)
    return entry["volume"] if entry else None


def normalize_scroll(name):
    """Map 'PHerc. 826', 'pherc0826' and 'PHerc0826' to 'PHERC0826'."""
    text = name.upper().replace(" ", "").replace(".", "")
    if not text.startswith("PHERC"):
        return text
    rest = text[len("PHERC"):]
    digits = ""
    while rest and rest[0].isdigit():
        digits, rest = digits + rest[0], rest[1:]
    if digits:
        return "PHERC" + digits.zfill(4) + rest
    return "PHERC" + rest


def amount(prize):
    for key in ("total_usd", "total_usd_per_year"):
        if key in prize:
            suffix = "/yr" if key.endswith("per_year") else ""
            return f"${prize[key]:,}{suffix}"
    return "?"


def format_table(snapshot, today=None):
    rows = [f"Open prizes, snapshot checked {snapshot['checked']} ({snapshot['source']})", ""]
    for prize in snapshot["prizes"]:
        shut = closed(prize)
        if shut:
            rows.append(f"{prize['title']:<24} {'closed':>14}  {shut['date']}  takes no more entries")
            rows.append(f"    {closed_note(prize)}")
            if shut.get("awards"):
                won = [a["scroll"] for a in prize["awarded"]]
                rows += [f"    {shut['awards']}", f"    Awarded ({len(won)}): {', '.join(won)}"]
            names = ", ".join(e["scroll"] for e in prize["eligible"])
            rows += [f"    Last eligible list ({len(prize['eligible'])}), kept for the public media rule: {names}", ""]
            continue
        left = days_left(prize, today)
        when = f"{left} days left" if left >= 0 else f"deadline passed {-left} days ago; re-check"
        rows.append(f"{prize['title']:<24} {amount(prize):>14}  {prize['deadline'][:10]}  {when}")
        rows.append(f"    {prize['goal']}")
        if prize["eligible"] and prize["eligible"][0]["volume"] != "any":
            names = ", ".join(e["scroll"] for e in prize["eligible"])
            rows.append(f"    Eligible ({len(prize['eligible'])}): {names}")
            more = [e["scroll"] for e in prize["eligible"] if e.get("other_volumes")]
            if more:
                rows.append(f"    With a second volume on the page ({len(more)}): {', '.join(more)}")
        rows.append("")
    rows.append(snapshot["note"])
    return "\n".join(rows)
