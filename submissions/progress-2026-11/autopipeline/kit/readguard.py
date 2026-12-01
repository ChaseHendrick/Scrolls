"""Launch read guard: refuse a launch whose command names a never-read winding or a reserved set it has no claim on.

  python3 -m kit readguard check [--frozen ID] [--line LINE] [--json] -- COMMAND...

Why (13 Nov 2026). The ink preview's Mac check read PHerc0139 w035 on 7 Nov (a note of the source repository,
"Mac check passed 7 Nov (w035, ...)"), a winding on the never-read list since Chase's 28 Oct 2026 rule, and no tool
said so: the never-read and reserved guards (kit.trainsmart, kit.cohortwin.guard, kit.fetch.refuse_never_read) run
only where a script calls them, and a launcher never did. The coordinator asked for the guard to be mandatory in job
scripts. This module is that check at the launchers, so no script has to remember it:

- kit.hfgate.gate (every Hugging Face launch through kit hfjobs, kit hfbatch, kit hfsweep and lane scripts, which
  a test of the source repository holds to it) scans the Job's command, and gate_argv the whole hf launch argv,
  environment flags included;
- `kit run local` (localcost.run) and `kit maclight run` scan the command before it starts.

What it refuses, on the command's tokens (each also split at '=', ',', ':' and ';', and into path components):
1. never read, in every case: one of the 19 PHerc0139 w041 to w059 ids in any spelling kit.cohortwin knows
   (has_never_read_id); a distinctive alias of w030, w035, w039 or w040 from the registry's never entries
   (kit.trainsmart.never_entries_0139, e.g. 20260317000000-w035_2026031718 or pherc0139-w035); or a bare winding
   wNNN on that list when another token names PHerc0139 (kit.cohortwin.names_0139). A freeze does not unlock them.
2. reserved: a distinctive segment alias (14-digit scan stamp, or 12 characters or more with a digit) of a registry
   entry in state reserved, unless the launch's freeze (--frozen, KIT_FREEZE) is the entry's id or is listed in its
   claims, claimed_by or frozen fields, or the launch declares a line (--line, KIT_READ_LINE) the entry does not bind.
   Region-only entries (a box in a scan frame) cannot be seen in a command and are left to kit testsites.
3. whole-scroll reads (25 Nov 2026): a command that names a scroll, directly or inside a JSON file it names (a fetch
   plan), and gives no z range, segment or box, reads the whole z extent, so it touches every never row of that
   scroll for every line ("lines *"), including rows of UNKNOWN extent (treated as overlapping everything) and Paris
   4's everything-outside-its-band. Why: the history screens' whole-z coarse fetch of 38 rolls passed this guard
   while its plan.json held PHerc0139 and PHercParis4 (a note of the source repository). A scoped command is
   left to kit testsites.

A pattern check, not a proof: a path the command builds at run time is not seen. It adds to, never replaces, the
guards inside the readers. Standard library only.
"""
import argparse
import json
import os
import re
import sys

ENV_LINE = "KIT_READ_LINE"
SPLIT = re.compile(r"[=,:;\s]+")
DISTINCT = re.compile(r"\d{14}")
_BARE = re.compile(r"w0?(\d{2,3})")


class ReadRefused(ValueError):
    """A launch whose command names data it may not read."""


def _key(s):
    from .cohortwin import name_key
    return name_key(s)


def tokens(argv):
    """Every token of argv, its parts at = , : ; and its path components, lower case, without duplicates."""
    out, seen = [], set()
    for a in argv or []:
        s = str(a)
        for part in [s] + SPLIT.split(s):
            for piece in [part] + [c for c in re.split(r"[/\\]+", part) if c]:
                p = piece.strip().strip("'\"").lower()
                if p and p not in seen:
                    seen.add(p)
                    out.append(p)
    return out


def _distinct(alias):
    a = str(alias)
    return bool(DISTINCT.search(a)) or (len(a) >= 12 and any(ch.isdigit() for ch in a))


def _entries(entries):
    if entries is not None:
        return entries
    from .trainsmart import load_reserved
    return load_reserved()


def never_hits(argv, entries=None):
    """[(token, why)] for never-read names in argv."""
    from . import cohortwin, trainsmart
    toks = tokens(argv)
    entries = _entries(entries)
    aliases = {_key(a) for e in trainsmart.never_entries_0139(entries) for a in e.get("segments") or []
               if _distinct(a)}
    aliases.discard("")
    on_0139 = any(cohortwin.names_0139(t) for t in toks)
    out = []
    for t in toks:
        k = _key(t)
        if not k:
            continue
        if cohortwin.has_never_read_id(t):
            out.append((t, "a PHerc0139 w041 to w059 id"))
        elif any(a in k for a in aliases if len(a) >= 14) or k in aliases:
            out.append((t, f"an alias of PHerc0139 {trainsmart.NEVER_READ_0139_TEXT}"))
        elif on_0139:
            m = _BARE.fullmatch(t)
            if m and int(m.group(1)) in trainsmart.NEVER_READ_0139:
                out.append((t, "a never-read PHerc0139 winding (the command names PHerc0139)"))
    return out


def _claims(e):
    got = {e.get("id")}
    for f in ("claims", "claimed_by", "frozen"):
        v = e.get(f)
        got.update(v if isinstance(v, list) else [v] if v else [])
    return {str(x) for x in got if x}


def reserved_hits(argv, frozen=None, line=None, entries=None):
    """[(token, entry id)] for reserved segment aliases in argv the launch has no claim on."""
    from . import trainsmart
    entries = _entries(entries)
    never = {id(e) for e in trainsmart.never_entries_0139(entries)}
    keys = {_key(t): t for t in tokens(argv)}
    keys.pop("", None)
    out = []
    for e in entries:
        if e.get("state") != "reserved" or id(e) in never or not e.get("segments"):
            continue
        if frozen and str(frozen) in _claims(e):
            continue
        lines = e.get("lines") or ["*"]
        if line and "*" not in lines and line not in lines:
            continue
        for a in e["segments"]:
            ak = _key(a)
            if not _distinct(a) or not ak:
                continue
            hit = next((t for k, t in keys.items() if k == ak or (len(ak) >= 14 and ak in k)), None)
            if hit:
                out.append((hit, e.get("id", "?")))
                break
    return out


SCROLL = re.compile(r"pherc[a-z0-9]+")
SCOPED = re.compile(r"--?(z|zr|zrange|z-range|z0|z1|zmin|zmax|zlo|zhi|box|bbox|crop|segment|segments|seg|segs|window)"
                    r"(=.*)?")
MAX_JSON = 20 * 1024 * 1024


def _json_strings(path):
    """Every string (keys and values) in a JSON file named on the command line; [] when it is not one."""
    try:
        if not path.lower().endswith(".json") or not os.path.isfile(path) or os.path.getsize(path) > MAX_JSON:
            return []
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    out, stack = [], [data]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            out.extend(str(k) for k in x)
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
        elif isinstance(x, str):
            out.append(x)
    return out


def scrolls_named(argv):
    """Canonical-looking scroll names (lower case, pherc...) in argv and in JSON files it names."""
    found = set()
    for a in argv or []:
        for t in tokens([a]) + tokens(_json_strings(str(a))):
            found.update(SCROLL.findall(t))
    return sorted(found)


def scoped(argv):
    """True when the command names a z range, box, crop, segment or window (then kit testsites decides)."""
    return any(SCOPED.fullmatch(str(a).strip().lower()) for a in argv or [])


def _wide_never(scroll, line=None, maps=None):
    """Never rows of a scroll that a whole-z read touches for this line: [(row id, why)]."""
    if maps is not None:
        m = maps.get(scroll)
    else:
        from . import sitemap
        try:
            m = sitemap.where(scroll)
        except Exception:                       # an unknown scroll name, or no registry: nothing to say here
            return []
    out = []
    for r in (m or {}).get("rows") or []:
        if r.get("kind") != "never":
            continue
        lines = r.get("lines") or ["*"]
        if "*" not in lines and (line is None or line not in lines):
            continue
        why = ("UNKNOWN extent, treated as overlapping everything" if r.get("unknown")
               else "everything outside its band" if r.get("whole_except")
               else "the whole scroll" if r.get("whole") else "a box inside the scan")
        out.append((r.get("id", "?"), why))
    return out


def whole_hits(argv, line=None, maps=None):
    """[(scroll, row id, why)] for never rows an unscoped command naming a scroll would touch."""
    if scoped(argv):
        return []
    return [(s, rid, why) for s in scrolls_named(argv) for rid, why in _wide_never(s, line, maps)]


def check(argv, frozen=None, line=None, entries=None, use_env=True, what="launch", maps=None):
    """Raise ReadRefused when argv names never-read data, or reserved data without a claim; return [] otherwise."""
    if use_env:
        frozen = frozen or (os.environ.get("KIT_FREEZE") or "").strip() or None
        line = line or (os.environ.get(ENV_LINE) or "").strip() or None
    entries = _entries(entries)
    bad = [f"{t!r} is {why}: never read (Chase's 28 Oct 2026 rule; 12 Nov for w041 to w059), and no freeze "
           "unlocks it" for t, why in never_hits(argv, entries)]
    bad += [f"{t!r} names reserved set {eid}: a {what} reads it only under a freeze that claims it (--frozen, "
            f"KIT_FREEZE) or for a line the entry does not bind (--line, {ENV_LINE})"
            for t, eid in reserved_hits(argv, frozen, line, entries)]
    hits = whole_hits(argv, line, maps)
    if hits:
        rows = sorted({f"{s} {rid} ({why})" for s, rid, why in hits})
        bad.append("a whole-scroll read (no z range, box or segment in the command) of a scroll with never rows: "
                   + ", ".join(rows[:4]) + (f" and {len(rows) - 4} more" if len(rows) > 4 else "")
                   + "; leave the scroll out of the plan, or scope the read and run kit testsites check")
    if bad:
        raise ReadRefused(f"kit readguard: {what} refused: " + "; ".join(bad[:5])
                          + (f"; and {len(bad) - 5} more" if len(bad) > 5 else ""))
    return []


def add_arguments(p):
    sub = p.add_subparsers(dest="readguard_cmd", required=True)
    c = sub.add_parser("check", help="check a command before it runs; exit 1 when refused")
    c.add_argument("--frozen", help="the live freeze this run is the test of (KIT_FREEZE)")
    c.add_argument("--line", help=f"the line the run works on: ink, lasagna, surface, tracing, letters ({ENV_LINE})")
    c.add_argument("--json", action="store_true")
    c.add_argument("cmd", nargs=argparse.REMAINDER, help="-- then the command")


def run(a, say=print):
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    try:
        check(cmd, a.frozen, a.line)
    except ReadRefused as exc:
        say(json.dumps({"ok": False, "why": str(exc)}) if a.json else str(exc))
        return 1
    say(json.dumps({"ok": True}) if a.json else "kit readguard: ok, the command names no never-read or unclaimed "
        "reserved data")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit readguard", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
