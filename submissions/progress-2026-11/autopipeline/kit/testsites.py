"""One registry of held-out test sites: check a new test's sites against it before a freeze, then add them.

  python -m kit testsites check --scroll S [--segments ID ...] [--region FRAME:Z0-Z1,Y0-Y1,X0-X1] [--line L ...]
                                [--margin VOX] [--shares ID ...] [--json]
                                [--purpose claim|dev --method NAME --method-frozen REF
                                 [--log-reuse PATH]]
  python -m kit testsites add --id ID --scroll S [--segments ID ...] [--region ...] --line L [...] --why TEXT
                              --source PATH [--state reserved|no-train|spent] [--family F ...] [--draft]
                              [--allow-clash REASON] [--shares ID ... --share-reason TEXT] [--claims ID ...]
                              [--registry PATH]
                              [--dry-run] [--new-scroll]
  python -m kit testsites list [--scroll S] [--json]
  python -m kit testsites pool ID --why TEXT --source PATH [--registry PATH]
  python -m kit testsites audit [--today YYYY-MM-DD] [--soon DAYS] [--json]
  python -m kit testsites extents [--registry PATH] [--sealed PATH] [--json]

Why (27 Oct 2026, AGENTS.md rule 18): two threads nearly froze tests on the same PHerc0139 band, and every test on
that scan had been checked against the earlier ones by hand (the Amendment 16 preregistration of 22 Oct lists a dozen
bands read before it). Each test spends its sites, so one file lists them all and a new freeze checks it first.

The registry is a note of the source repository, the file kit trainsmart guard already reads before a training run, so
the training side and the test side of "spent tests stay spent" stay one list. An entry names a scroll and either
segments (or "*" for the whole scroll) or, new here, a region: a box in one scan's voxel frame,
{"frame": "20250728140407", "z": [3800, 3960], "y": [Y0, Y1], "x": [X0, X1]}, half-open, an axis left out meaning
all of it. A region entry may also list the segments it covers; then kit trainsmart guard refuses those segments in
training as before. Without them the guard refuses only whole-scroll training, since it cannot see regions; the
preregistration's split check (kit pitfalls, key split) covers the rest.

check compares the new test's sites with every entry of the same scroll whose state is reserved or spent (a no-train
entry may be scored, so it is listed only):
  overlap   both regions in one frame and their boxes meet within --margin voxels; or either is the whole scroll;
            or both name segments and share one; or a region entry lists a segment the other names
  unknown   regions in different frames, or a region against segments with no segment list to compare
A clash is an overlap that shares a line (or either line is "*"): exit 3. An overlap on other lines, and an unknown
that shares a line, is a warning to read; an unknown on other lines is listed (info). add runs the same check and writes the entry only when it passes, or with
--allow-clash REASON, which it records. A scroll is matched as kit trainsmart matches it (case, spaces, dots,
dashes and underscores ignored, and since 4 Nov 2026 its aliases mapped by trainsmart.canonical_scroll: Scroll1 to
Scroll5, Paris4, scan ids and PHerc numbers with or without leading zeros), in claim and dev mode alike.

Shared sites (28 Oct 2026). Two tests may score the same sites in one opening when an adopted amendment says so (the
best-two ink benchmark joins AutoPipeline's PHerc1447 opening). Such a use is not a clash: add --shares ID (repeatable)
names the reserved entries it shares, and --share-reason TEXT says why (required with --shares). The entry records
"shares" and "share_reason". check then reports an overlap between the two as "shared" (exit 0) in both directions,
by name only: a third test on those sites still clashes with both, and a spent entry is never shared (a spent test
stays spent). add refuses --shares naming an unknown entry, one of another scroll, a spent one, or one it does not
overlap. It also refuses unless --source is a file in this repository and --share-reason names an adopted
docs/prereg/ file (not a draft by name or by its "DRAFT, NOT BINDING" line) whose text names every shared entry by id
or source (share_reason_problems), so a third test cannot turn a clash into "shared" by claiming it.

Pooled sites (29 Oct 2026, Chase's card "Build it, re-seal lapsing holds"). A pooled entry is a reserved entry with
"pooled": true and no draft flag: sealed truth that no test has claimed yet, kept for a future test, so it has no
5-day clock (the 18 Oct rule binds drafts, and a pooled entry is never a draft). pool turns an existing reserved
entry into a pooled one, recording when and why. Like any reserved entry it refuses training and clashes with a new
test, unless that test names it with add --claims ID: then the overlap is "claimed" (exit 0), the new entry records
"claims" and the pooled entry records "claimed_by". The claiming entry carries its own draft and 5-day clock; a third
test that overlaps it still clashes with it.

Joint freezes (6 Nov 2026, hub ruling for the stopclf and fibervote combiner tests). One claim entry may serve two or more
preregistrations frozen together on the same sites: add --co-source PATH (repeatable) names the other preregistrations,
recorded as "co_sources". audit then counts the entry stale only when the freezes of its source and of every co-source
are all spent, and a live freeze of any of them holds it, so the entry is not marked spent while one of the joint
reads is still to come.

audit (29 Oct 2026) reads the registry, a note of the source repository and a note of the source repository and reports: drafts
past or within --soon days of the 5-day rule; reserved entries whose preregistration's freezes are all collected, none
live, and that record no "rerun_freeze" (a disclosed rerun's freeze id) that is live or not yet frozen (stale: mark
them spent); and each lane's unspent sealed sets against its floor (an entry counts for a lane when its
id starts with one of the lane's prefixes; pooled entries that share one of the lane's "pooled_lines" are listed
beside it as hosts where truth could be made, but do not count toward the floor). Exit 4 when any lane is below its
floor or any reserved entry is stale.

Unsealed allowance (Chase, about 16:40 UTC 11 Nov 2026: "1 sealed ink test and 1 unsealed may be fine";
a note of the source repository). A lane's spec may carry "unsealed_ok": N (default 0): up to N of its floor may be met by unsealed
sets, never more than min minus 1, so a lane with a floor always needs at least one unspent sealed set (unsealed_ok).
An unsealed set is a lane entry (by prefix) on the lane's line (unsealed_lines, else pooled_lines; review 2 of
PR #3844) that meets the entry-side conditions of the "dev, reused" rule below
(unsealed_reason): state spent; not draft or pooled; no "never_read" note; not on the never list (never_reason:
Paris 4, PHerc1451, PHerc1447's sealed held-out files, PHerc1299, PHerc0139's never-read windings or a PHerc0139
site naming no segments; PHerc0841 ag405 on the ink and letters lines, and every PHerc0841 site there as an
unsealed set: PHerc0841 is development data since 18 Nov 2026 but never an unsealed set; PHerc0139 w041 to w059 stay
on it on every line, the ink labels of w041 and w044 open only to the one method of their scoped release); for
PHerc0139, a region in the band's frame that
does not meet the 28 Oct 2026 band z 5248 to 5869 (segments alone cannot be compared with it); a well-formed
spent_by (check_spent_by) with a read on each of its lines and the lane's line; no live freeze or pending rerun
freeze holding it; no claim on a reserved entry; no clash or unknown with any reserved entry of the same scroll on
those lines, as check reads a new dev site there (PHerc0139 windows read inside names included); and every spent
entry it overlaps there meeting the same entry-side conditions. A given dev test still needs check
--purpose dev, which accepts only a method frozen before every recorded read there and none of the methods those
reads list, so a method frozen after the reads finds no reusable set there. No-train and reserved entries, and spent
entries without spent_by, never count. A result on an unsealed set is "dev, reused": it decides nothing alone, raises
no level, every arm is reported, and a winner confirms on unread data; any held-out claim rests on the sealed sets.
The ink lane is min 2 with unsealed_ok 1; the other lanes have none. audit prints such a lane as "1 sealed + 1
unsealed of 2 (up to 1 unsealed)", says when no unsealed set qualifies, and exits 4 while the lane is short.

Method-level spending (3 Nov 2026, Chase's answer "B: reuse with disclosure (Recommended)", a note of the source repository). For
new tests only, a spent site stays spent only for methods frozen after its read on the same line. A spent entry may
record its reads in "spent_by": [{"line": L, "methods": [the names of the methods read there, required],
"frozen_at": ISO timestamp and/or "freeze": a freeze id of a note of the source repository, optional "note"}]; whoever
marks a site spent fills spent_by, with its methods, in the same commit. Each read is dated by its freeze, earlier
than the read itself, so the rule errs strict. check --purpose dev --method NAME --method-frozen REF reports an
overlap with such an entry as "disclose" (exit 0, not a clash) only when all of these hold:
  NAME has at least six letters and digits and is not a common word (method_name_problem), and the method's
  freeze REF is a record committed on the default branch that lists it explicitly (4 Nov 2026): a freeze id of its
  a note of the source repository whose record's "methods" list holds NAME (compared by name_key; an id, note, spec or
  branch that mentions it does not count), a docs/prereg/ file with a "Methods: NAME, ..." line, or a commit only
  through such a freeze record citing it as its freezing commit (an unrelated commit and a bare timestamp are
  refused); the method is dated by the first-parent commit of the default branch since which that methods entry or
  line has stood there (a preregistration by the later of that and its last first-parent change), never by a
  record's freezing_commit or a side branch's commit date, and that is before every read on the shared lines (a
  date alone must fall on an earlier day), each read dated by the earlier of its frozen_at and its freeze;
  every shared line has a recorded read, and spent_by is well formed (check_spent_by);
  NAME (compared without case or punctuation) and the method's freeze ids, with every freeze of the same
  preregistration, are none of those reads' methods or freezes: that would be a rerun, which follows the 29 Oct
  rule, and a FAIL is never rerun;
  the entry is not draft or pooled, and no live freeze or pending rerun freeze holds it;
  neither site is on the never list: Paris 4, PHerc1451, PHerc1447, PHerc1299 (scroll aliases such as Scroll1,
  Paris4 and PHerc841 mapped first), PHerc0139 w030, w035, w039, w040 and w041 to w059 in any spelling (Chase's
  28 Oct 2026 boundary, confirmed 10 Nov 2026; w031 to w034 and w036 to w038 follow the registry; registry
  spellings and aliases, the organizers' alias table in a script of the source repository, unmapped pherc0139-wNNN and
  0139/wNNN_ forms, and any PHerc0139 name with no public w-number, a site naming no segments included, are
  refused; every w-number of a composite name is checked,
  its whole digit run read, so w0033 is no window; a bare w016, w017, w028 or w029, which may be the organizers'
  public w029, w030, w044 or w045, is ambiguous; characters outside ASCII after NFKC are refused; w041 to w059 stay
  on it on every line, the ink labels of w041 and w044 opening only to the one method of their scoped release,
  released_by), and PHerc0841 ag405 (AutoPipeline's held report surface, in every spelling, or a PHerc0841 site naming
  no segments) on the ink and letters lines; the rest of PHerc0841 is development data there since 18 Nov 2026;
  kit/data/site-reuse.jsonl logs the reuse for this entry, method, sites and lines.
--log-reuse PATH writes that row, last, once every other check has passed and no other clash remains; PATH must be a
file under docs/prereg/ or docs/logs/ committed on the default branch (not merely staged, never the registry or the
reuse log) whose text there names every reused entry and the method as whole words (the record that discloses the
reads and their count); a bad PATH is refused even when nothing is reusable. add writes the registry and then the
log row, each through a temporary file and a rename, and puts the registry back if the log cannot be written.
--scroll is refused when it holds a "/" or matches no known scroll after NFKC and canonical_scroll
(a note of the source repository, the never list or the registry; scroll_problem), in claim and dev mode; add --new-scroll
(which a script of the source repository and kit arrivalsplit emit for a scroll seen for the first time) accepts an unknown name
that is plain ASCII after NFKC, while a name canonical_scroll maps to a known scroll stays that scroll.

Third and fourth rechecks (4 Nov 2026, of 8acd3998 and f661131e). A commit is dated by the latest committer time
among it and all its ancestors (a monotone envelope), and a method is ordered before a read by ancestry, not time:
its dating commit must be an ancestor of the first first-parent commit holding the read, and no commit beside it
may hold the read, so a foxtrot merge (the default branch merged into a backdated side branch, then fast-forwarded)
keeps the site spent; a force-pushed rewrite of the branch is for branch protection to refuse. A method's identity
rests on its name. The rerun side counts a read whose methods text holds the name as a whole-word run inside longer
text ("arm-zulu1 (seed 3)"); --method, spent_by methods, freeze records' methods and preregistration Methods lines
are folded with NFKC and must be ASCII. A read whose frozen_at or freeze is later than now cannot date it. Each read
is read through its lineage on the default branch (GitView.read_history): the spent entries of any first-parent
version of a note of the source repository whose site meets it on a meeting line, whatever their id or spent_by now
say. It is dated no later than the lineage's first spend or any time the lineage listed, its methods are every
method the lineage listed, and a committed method dropped from the working spent_by keeps the site spent, as does a
read not recorded there. Such results
are "dev, reused": they decide nothing alone, raise no level, every arm is reported, a winner confirms on unread data, and a comparator that saw the site is flagged. Legacy entries without spent_by,
reserved, pooled, draft and no-train entries keep every refusal; --purpose claim (the default) is the rule above,
unchanged. add takes the same flags and records "purpose": "dev, reused", "method_frozen" and "reuses" on the new
entry. kit trainsmart guard --purpose dev applies the same rule to spent data offered as a test.

Decoy re-read (Chase, 7 Nov 2026; a note of the source repository). A spent place may count as confirmed by a new frozen read that
shows it blind among at least 20 decoys, the next-best places of the screen that picked it. check --purpose decoy
--decoys FILE turns a clash with a spent site into "disclose" when FILE (a committed decoy list: {"screens": {NAME:
{"places": [...], "decoys": [...]}}}) names at least MIN_DECOYS distinct decoys for every screen, none of them a
place tile; else the clash stays, with the reason. add records "purpose": "decoy re-read", "decoys" (the file) and
"reuses". The place and its decoys are spent after the read (the readout marks the entry spent).

Physical extents (13 Nov 2026). Names alone let a box pass: PHerc1447 gp1 traces at z 10,999 to 14,500 met the
reserved w058 and w060 although every name check passed, since a region against a segments-only entry is only an
"unknown" warning. A reserved entry that names segments may now carry "extent": the box its segments lie in, written
like a region ({frame, z, y, x}, half-open, an axis left out meaning all of it), with "extent_source" (the committed
record whose written figures give it; required) and "extent_partial" (true when only part of the box is known).
An entry whose segments lie far apart, or in more than one scan, carries "extents" instead: a list of such boxes that
together hold its segments, each compared on its own, so the space between them stays free (boxes_of).
a note of the source repository entries may carry the same keys; kit trainsmart load_reserved passes them on. It is
its own key, not a region, because a region entry is compared by boxes alone (a site naming w058 with a box elsewhere
would stand apart from it) and kit trainsmart guard reads regions with their own rule. relation() compares each box
of one side (region or extent) with each box of the other, beside the old rule, and keeps the stricter answer
(apart, unknown, unknown-frame, overlap), so an extent only adds overlaps and unknowns: a box that meets the extent
in its frame overlaps; a box in another frame is "unknown-frame", which check() reports as a clash for a reserved
entry on a shared line (an unknown never passes for a reserved set) and as a warning or info line otherwise. check
also lists, after the findings, each reserved entry on a shared line that has no region, no extent and is not the
whole scroll, and that the site does not already meet by name: "reserved entry has no physical extent: name-only
protection" (NAMEONLY lines; "name_only" in --json). It changes no exit code. extents lists every reserved and
no-train entry of both files, and each group of kit/data/sealed/heldout.json, with its kind (region, whole,
extent, partial or MISSING), its box and the extent's source. Extents are written only from figures already in a
committed record; computing one from a reserved segment's mesh would read the reserved set and needs the owner's yes.

Exit codes: 0 clean (warnings and disclosures allowed), 2 bad arguments or registry, 3 clash, 4 audit found a
problem. Standard library only.
"""

import argparse
from contextvars import ContextVar
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from . import trainsmart as ts

REGISTRY = ts.RESERVED
ROOT = ts.ROOT
PREREG_REF = re.compile(r"docs/prereg/[A-Za-z0-9._-]+\.md")
DRAFT_MARK = "DRAFT, NOT BINDING"
AXES = ("z", "y", "x")
RESERVED_BUFFER_VOX = 150   # the buffer a reserved entry declares in its text (Chase, 28 Oct 2026: "point lists with buffer")
_DECLARED_BUFFER = re.compile(r"150[- ]voxel\b[^.]{0,40}?\b(buffer|keep[- ]away)|\bbuffer\b[^.]{0,20}?150[- ]voxel", re.I)


def entry_buffer(e):
    """The voxels a check keeps from a reserved entry beyond --margin: its buffer_vox field, or 150 when its why or
    field notes declare a 150 voxel buffer or keep-away (hercuvit-ssl-p172, -upper and the like); 0 otherwise, so an
    entry whose dev windows were cut to abut it (the windpair carve-outs) is not widened after the fact."""
    if e.get("state") != "reserved":
        return 0
    if e.get("buffer_vox"):
        return int(e["buffer_vox"])
    text = " ".join(str(e.get(k) or "") for k in ("why", "field_notes"))
    return RESERVED_BUFFER_VOX if _DECLARED_BUFFER.search(text) else 0
REGION = re.compile(r"^(?P<frame>[^:]+):(?P<box>.+)$")
AXIS = re.compile(r"^\s*(\*|(-?\d+)\s*-\s*(-?\d+))\s*$")
EXIT_OK, EXIT_ARGS, EXIT_CLASH, EXIT_AUDIT, EXIT_NEVER = 0, 2, 3, 4, 5   # 5: a never-list refusal (18 Nov 2026)
FREEZES = ROOT / "docs" / "compute" / "freezes.json"
FLOORS = ROOT / "kit" / "data" / "lane-floors.json"
REUSE_LOG = ROOT / "kit" / "data" / "site-reuse.jsonl"


class SitesError(Exception):
    pass


def parse_region(text):
    """{"frame", "z", "y", "x"} from 'FRAME:Z0-Z1,Y0-Y1,X0-X1'; '*' for an axis means all of it (left out)."""
    m = REGION.match(str(text).strip())
    if not m:
        raise SitesError(f"region {text!r}: write FRAME:Z0-Z1,Y0-Y1,X0-X1 (an axis may be *)")
    parts = m.group("box").split(",")
    if len(parts) != 3:
        raise SitesError(f"region {text!r}: give three axes, z, y and x")
    region = {"frame": m.group("frame").strip()}
    for axis, part in zip(AXES, parts):
        a = AXIS.match(part)
        if not a:
            raise SitesError(f"region {text!r}: axis {axis} {part!r} is not LO-HI or *")
        if a.group(1) != "*":
            lo, hi = int(a.group(2)), int(a.group(3))
            if hi <= lo:
                raise SitesError(f"region {text!r}: axis {axis} must have LO < HI (half-open)")
            region[axis] = [lo, hi]
    return check_region(region)


def check_region(region, where="region"):
    if not isinstance(region, dict) or not str(region.get("frame", "")).strip():
        raise SitesError(f"{where}: a region needs a frame (the scan whose voxels its box counts)")
    for axis in AXES:
        if axis in region:
            v = region[axis]
            if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v) and v[0] < v[1]):
                raise SitesError(f"{where}: {axis} must be [LO, HI] integers with LO < HI")
    extra = set(region) - set(AXES) - {"frame"}
    if extra:
        raise SitesError(f"{where}: unknown keys {sorted(extra)}")
    return region


def show_region(region):
    return region["frame"] + ":" + ",".join("{}-{}".format(*region[a]) if a in region else "*" for a in AXES)


def _fold(s):
    """NFKC, then format characters (Cf: zero-width space and joiner, word joiner, soft hyphen) and combining marks
    (Mn) dropped, then casefold (11 Nov 2026), so a full-width, styled or zero-width-split spelling such as "ｗ０３１"
    or "w\u200b031" is the plain one."""
    t = unicodedata.normalize("NFKC", str(s))
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Mn"))
    return unicodedata.normalize("NFKC", t.casefold())


_LEAD = re.compile(r"[^0-9a-z]*w0*(\d+)(?!\d)")


def _lead(name):
    """The winding a name starts with, whatever tag or separator follows its whole digit run ("w031v2", "w031a",
    "w034layers", "w031+x", "w031#1", "w031_2026013019" and full-width "ｗ０３１" all start with w31), or None."""
    m = _LEAD.match(_fold(name))
    return f"w{int(m.group(1))}" if m else None


_ALIAS_KEYS = None
_KEY_DATED = re.compile(r"[^0-9a-z]\d+$")     # a key whose own last part is a digit run: w016_2025010815


def _alias_keys():
    """The organizers' PHerc0139 names (ALIASES_0139_KNOWN with a script of the source repository's table over it), as
    (letters and digits of the key, its public windows); read once. Every alias a registry entry lists holds one of
    these keys (the tests check it)."""
    return [(k, wins) for k, wins, _ in _alias_table()]


def _alias_table():
    """_alias_keys with a third field: True when the key's own last part is a digit run (w016_2025010815), so a
    further all-digit part after it is a tag, not the rest of another id."""
    global _ALIAS_KEYS
    if _ALIAS_KEYS is None:
        table = dict(ALIASES_0139_KNOWN)
        table.update(_a4_aliases())
        keys = []
        for key, public in table.items():
            nums = [int(x) for x in _NUMS.findall(str(public).lower())]
            wins = [f"w{n}" for n in (range(min(nums), max(nums) + 1) if nums else [])]
            if _alnum(key):
                keys.append((_alnum(key), wins, bool(_KEY_DATED.search(str(key).lower()))))
        _ALIAS_KEYS = keys
        _name_forms.cache_clear()
    return _ALIAS_KEYS


def _alias_read(name):
    """(the tokens of the folded name, the public windows of the alias keys it holds or None, the numbers of the
    tokens those keys cover, the public windows of the keys it holds loosely).

    A key is held when its letters and digits start at a token of the folded name (split at any character that is
    not a letter or digit) and run through whole tokens, ending either at the end of the name, before a token that
    is not all digits, or inside a token whose rest starts with a letter (a glued tag: w016_2025010815v2). A key
    followed by more digits names another id: pherc0139-w029_2025010827 is public w029's bucket id behind a scroll
    prefix, not the organizers' w029.

    A key is held loosely (review 2 of PR #3813, note N2) when it ends in its own digit run and a further all-digit
    token follows it (w016_2025010815_2026021913: a date tag), or when it starts inside a token right after a digit
    (w001w016_2025010815, 2w016_2025010815, pherc139w016_2025010815). A loosely held key only adds its public
    window: the name keeps every other form, its organizer number included, so the read only grows."""
    toks = [t for t in _ANY_SEP.split(_fold(name)) if t]
    hits, loose, covered = [], [], set()
    for k, wins, dated in _alias_table():
        for i, tok in enumerate(toks):
            for at in range(len(tok)):
                if at and (tok[at] != k[0] or not tok[at - 1].isdigit()):
                    continue
                joined, j = tok[at:], i + 1
                while j < len(toks) and len(joined) < len(k):
                    joined += toks[j]
                    j += 1
                if not joined.startswith(k):
                    continue
                rest = joined[len(k):]
                digits_next = not rest and j < len(toks) and toks[j].isdigit()
                ends = (rest and rest[0].isalpha()) or (not rest and not digits_next)
                if ends and not at:
                    hits.append(wins)
                    covered.update(range(i, j))
                elif ends or (digits_next and dated):
                    loose.append(wins)
    return (toks, sorted({w for wins in hits for w in wins}) if hits else None, covered,
            sorted({w for wins in loose for w in wins}))


def _alias_public(name):
    """None when a segment name holds no organizer alias key (_alias_read); else the public windows its alias keys
    name (every window from the lowest to the highest for "between w045 and w047")."""
    return _alias_read(name)[1]


def _glued(tok):
    """The windows glued after a digit run inside one token, as in w030w031 (both are read): never one glued after a
    letter ("segw031") or after 0139 ("pherc0139w031", an organizer number)."""
    return [f"w{int(m.group(1))}" for m in _W_ANY.finditer(tok)
            if m.start() and not tok[m.start() - 1].isalpha() and not tok[:m.start()].endswith("0139")]


@functools.lru_cache(maxsize=1 << 16)
def _name_forms(name, p0139):
    """The forms one segment name adds beside its old one (11 Nov 2026), as (names, token lists); memoized on
    (name, is PHerc0139), since relation asks for them up to five times an entry (review 2 of PR #3813, note N4).

    An ordinary name gives its folded form, that form split at any character that is not a letter or digit, the
    winding it starts with, and any window glued after a digit run (_glued). On PHerc0139 a loosely held alias key
    (_alias_read) adds its public window to these.

    A name that holds an organizer alias key (pherc0139-w016, w016_2025010815, tagged or not) gives no form from the
    tokens the key covers, since their number is the organizers', not the public one; on PHerc0139 it gives the
    public window its alias names instead (w016_2025010815v2 is public w029). Each token the key does not cover is
    still read (note N1): the window it starts with, unless it follows 0139 (an organizer number), and any window
    glued after a digit run. So w035v2-w016_2025010815 is w035 and public w029, and gluing an alias onto an odd
    spelling does not hide the window."""
    parts, public, covered, loose = _alias_read(name)
    names, toks = set(), []
    if public is not None:
        wins = (list(public) + loose) if p0139 else []
        for i, tok in enumerate(parts):
            if i in covered:
                continue
            m = _W_ANY.match(tok)
            if m and not "".join(parts[:i]).endswith("0139"):
                wins.append(f"w{int(m.group(1))}")
            wins += _glued(tok)
    else:
        names.add(ts.norm(_fold(name)))
        toks.append(tuple(_canon(t, wide=True) for t in parts))
        wins = [_lead(name)] if _lead(name) else []
        for tok in parts:
            wins += _glued(tok)
        wins += loose if p0139 else []
    for w in wins:
        names.add(w)
        toks.append((w,))
    return frozenset(names), tuple(toks)


def _wide_forms(entry):
    """For each listed segment, the forms added beside its old one (11 Nov 2026), as (name forms, token lists):
    _name_forms of each name."""
    names, toks = set(), []
    p0139 = canonical_scroll(entry.get("scroll", "")) == "pherc0139"
    for s in entry.get("segments") or []:
        n, t = _name_forms(str(s), p0139)
        names |= n
        toks += [list(x) for x in t]
    return names, toks


_W_ANY = re.compile(r"w0*(\d+)(?!\d)")


def _segments(entry, wide=True):
    """Each listed segment normalized (ts.norm), and with wide (the default) the forms _wide_forms adds beside it,
    so the wide match only ever grows (11 Nov 2026). add's shares and claims use the old match (wide=False), so an
    odd spelling can never widen what a site may share or claim."""
    segs = entry.get("segments")
    names = (segs or []) if entry.get("region") else (segs or ["*"])
    out = {ts.norm(s) for s in names}
    return out | _wide_forms(entry)[0] if wide else out


def _whole(entry, wide=True):
    return not entry.get("region") and "*" in _segments(entry, wide)


_SEP = re.compile(r"[\s._/:-]+")
_ANY_SEP = re.compile(r"[^0-9a-z]+")          # after _fold: every other character separates (11 Nov 2026)
_TAG = re.compile(r"(v\d+|\d+um|try\d+)")     # version, resolution and retry tags name no segment on their own


def _seg_tokens(entry, wide=True):
    """Each listed segment split at its separators, so a short id meets its long spelling; with wide (the default),
    also the token lists _wide_forms adds (11 Nov 2026). Lists are only added, never replaced, so the wide match only
    ever grows."""
    out = [[_canon(ts.norm(t)) for t in _SEP.split(str(s)) if t] for s in entry.get("segments") or []]
    return out + _wide_forms(entry)[1] if wide else out


_WID = re.compile(r"w0*(\d+)")
_WID_TAG = re.compile(r"w0*(\d+)[a-z][0-9a-z]*")    # a window glued to a tag: w031v2, w031a, w034layers


def _canon(token, wide=False):
    """A window id without zero padding ("w030" and "w30" are both "w30"; 4 Nov 2026 bug sweep: "w30" missed a
    spent "w030"); any other normalized token as it is. A glued alias such as "pherc0139w028" is left whole on
    purpose: the registry writes the organizers' w028 and w029 (public w044 and w045) that way so they never meet
    the bare tune windings w028 and w029 (report-0139-w041-w059's why). With wide (11 Nov 2026), a token that starts
    with a window and goes on with a letter ("w031v2", "w031a", "w034layers") is that window, so a glued tag cannot
    hide it."""
    m = _WID.fullmatch(token) or (wide and _WID_TAG.fullmatch(token))
    return f"w{int(m.group(1))}" if m else token


def _segs_meet(a, b, wide=True):
    """True when two entries list one segment, by name or by a short id that is one part of the other's long name
    ("46527" and "20260226000000-46527_2um_try2"), or by one window id however padded ("w30", "w030",
    "PHerc0139w030"), or by the winding a name starts with whatever tag or separator follows it ("w031v2", "w031+x",
    full-width "ｗ０３１" and "w031" all meet; 11 Nov 2026); tags such as v2 or 2um alone never match."""
    sa, sb = {_canon(x) for x in _segments(a, wide)}, {_canon(x) for x in _segments(b, wide)}
    if sa & sb:
        return True
    if wide:        # a store hold meets any store object or store file the other names (12 Nov 2026)
        for hold, other in ((a, b), (b, a)):
            if any(ts.store_hold_hit(hold, x) for x in other.get("segments") or []):
                return True
    ta, tb = _seg_tokens(a, wide), _seg_tokens(b, wide)
    for short, long_ in ((ta, tb), (tb, ta)):
        for toks in short:
            if len(toks) == 1 and not _TAG.fullmatch(toks[0]) and any(toks[0] in other for other in long_):
                return True
    return False


def boxes_meet(a, b, margin=0):
    """True when two regions of one frame meet, each grown by margin voxels on every side. A negative margin would
    shrink the boxes and hide an overlap, so it is refused."""
    if margin < 0:
        raise SitesError(f"--margin must not be negative (got {margin}): it would shrink the boxes")
    for axis in AXES:
        if axis in a and axis in b:
            (a0, a1), (b0, b1) = a[axis], b[axis]
            if a0 - margin >= b1 or b0 - margin >= a1:
                return False
    return True


RANK = {"apart": 0, "unknown": 1, "unknown-frame": 2, "overlap": 3}
UNKNOWN = ("unknown", "unknown-frame")      # the relations that say kit cannot tell; "unknown-frame" blocks a reserved
                                            # entry on a shared line (13 Nov 2026)
NAME_ONLY = "reserved entry has no physical extent: name-only protection"


def boxes_of(e):
    """The physical boxes an entry carries beside its region: its "extent", or each box of its "extents"."""
    one = [e["extent"]] if isinstance(e.get("extent"), dict) else []
    many = e.get("extents")
    return one + ([b for b in many if isinstance(b, dict)] if isinstance(many, list) else [])


def check_extent(e, where=None):
    """Problems with an entry's optional physical extent (13 Nov 2026): plain sentences. An extent is a box in one
    scan's voxels, written like a region, that holds the named segments; it needs extent_source, the committed record
    whose written figures give it, and extent_partial (optional, true or false) says the box is only known in part.
    "extents" (same day) is a list of such boxes that together hold the named segments, for an entry whose segments
    lie far apart or in more than one scan; an entry carries extent or extents, never both."""
    where = where or e.get("id", "?")
    out = []
    if "extent" not in e and "extents" not in e:
        for k in ("extent_source", "extent_partial"):
            if k in e:
                out.append(f"{where}: {k} without an extent")
        return out
    if "extent" in e and "extents" in e:
        out.append(f"{where}: give extent or extents, not both")
    if "extent" in e:
        try:
            check_region(e["extent"], f"{where} extent")
        except SitesError as exc:
            out.append(str(exc))
    if "extents" in e:
        if not (isinstance(e["extents"], list) and e["extents"]):
            out.append(f"{where}: extents must be a list of at least one box")
        else:
            for i, b in enumerate(e["extents"]):
                try:
                    check_region(b, f"{where} extents[{i}]")
                except SitesError as exc:
                    out.append(str(exc))
    src = e.get("extent_source")
    if not (isinstance(src, str) and src.strip()):
        out.append(f"{where}: an extent needs extent_source, the committed record whose written figures give it")
    if "extent_partial" in e and not isinstance(e["extent_partial"], bool):
        out.append(f"{where}: extent_partial must be true or false")
    return out


def _physical(new, entry, margin=0):
    """The relation physical extents add (13 Nov 2026), or None when neither side has an extent to compare: each box
    of one side (its region, its extent or each of its extents) against each box of the other, a region against a
    region left to relation's own rule. Boxes of one frame that meet give overlap; boxes in different frames give
    unknown-frame; the strictest pair wins."""
    na = ([("region", new["region"])] if new.get("region") else []) + [("extent", b) for b in boxes_of(new)]
    ea = ([("region", entry["region"])] if entry.get("region") else []) + [("extent", b) for b in boxes_of(entry)]
    out = None
    for ka, a in na:
        fa = ts.norm(a["frame"])
        for kb, b in ea:
            if ka == kb == "region":
                continue
            if fa != ts.norm(b["frame"]):
                r = "unknown-frame"
            else:
                r = "overlap" if boxes_meet(a, b, margin) else "apart"
            if out is None or RANK[r] > RANK[out]:
                out = r
                if r == "overlap":
                    return out
    return out


def relation(new, entry, margin=0, wide=True):
    """overlap, apart, unknown or unknown-frame, for the new site and one registry entry of the same scroll. wide (the
    default) matches names with the forms of 11 Nov 2026 (_wide_forms), which only adds overlaps; add's shares and
    claims pass wide=False, the old match, because there an overlap grants a use instead of refusing one.

    Physical extents (13 Nov 2026): when either side carries an "extent" (the box of its named segments, from a
    written record) and the other a region or an extent, the boxes are compared too (_physical), and the stricter
    answer stands (apart, unknown, unknown-frame, overlap in that order). So an extent only adds overlaps or
    unknowns, never removes one: a name match still overlaps whatever the boxes say, and boxes in different frames
    are unknown-frame, which check() treats as a clash for a reserved entry on a shared line."""
    base = _relation_names(new, entry, margin, wide)
    phys = _physical(new, entry, margin)
    return phys if phys is not None and RANK[phys] > RANK[base] else base


def _relation_names(new, entry, margin=0, wide=True):
    """relation() as it stood before physical extents: names, regions and whole-scroll entries only."""
    if _whole(new, wide) or _whole(entry, wide):
        return "overlap"
    rn, re_ = new.get("region"), entry.get("region")
    sn, se = _segments(new, wide), _segments(entry, wide)
    if rn and re_:
        if ts.norm(rn["frame"]) != ts.norm(re_["frame"]):   # one frame however spelled ("-L2", "_l2")
            return "overlap" if _segs_meet(new, entry, wide) else "unknown"
        return "overlap" if boxes_meet(rn, re_, margin) else "apart"
    if not rn and not re_:
        return "overlap" if _segs_meet(new, entry, wide) else "apart"
    listed = sn if rn else se            # the segments the region entry lists, if any
    if listed:
        return "overlap" if _segs_meet(new, entry, wide) else "apart"
    return "unknown"


def _lines_meet(a, b):
    a, b = set(a), set(b)
    return "*" in a or "*" in b or bool(a & b)


def _shared(new, entry):
    """The reason two sites share by name, when either lists the other in "shares" and the entry is not spent."""
    if entry.get("state") == "spent":
        return None
    if entry.get("id") in (new.get("shares") or []):
        return new.get("share_reason") or "shared by name"
    if new.get("id") and new["id"] in (entry.get("shares") or []):
        return entry.get("share_reason") or "shared by name"
    return None


# ---------------------------------------------------------------- method-level spending (3 Nov 2026)

PURPOSES = ("claim", "dev", "decoy")
MIN_DECOYS = 20                     # the 7 Nov 2026 decoy re-read rule: at least 20 decoys a screen
BASE_REF = "origin/grok/laneJ-title"   # the method side trusts only records committed on the default branch
NEVER_SCROLLS = {
    "phercparis4": "PHerc. Paris 4 is on the never list",
    "pherc1451": "PHerc1451 is on the never list (held pool)",
    "pherc1447": "PHerc1447 is on the never list (sealed held-out files)",
    "pherc1299": "PHerc1299 is on the never list except through its frozen test",
}
# The plain check (every check path, 18 Nov 2026) reads two of those narrower, as the decisions set them; the
# dev-reuse path (never_reason) keeps the whole scroll, as before:
#   - PHerc1447: only its sealed held-out files, the w058 and w060 ink labels (AutoPipeline's opening), on the ink line;
#     mesh and winding work there (Chase's 9 Nov 2026 exception, a note of the source repository '9 November 2026: spent PHerc1447
#     geometry development') passes the never list and meets the registry's own entries as before.
#   - Paris 4: all of it except the development band, z 8,000 to 9,024 in the L2 grid (9.6 um) of scan 20260411134726
#     (Chase, 22 Oct 2026, "Use as dev"; a note of the source repository '10 November 2026: landing reviewed work without a yes
#     each time; Paris 4 development band', item 2; a note of the source repository section 3). A site
#     passes only as a region in that frame inside the band, with no segment names (a name cannot be placed in it).
NEVER_1447_WINDOWS = frozenset({58, 60})
NEVER_1447_LINES = ("ink",)
PARIS4_DEV_BAND = {"frame": "20260411134726-L2", "z": [8000, 9025]}     # half-open: z 8,000 to 9,024
# A never window is lifted only by a decision of Chase's that releases it, recorded here by a reviewed change and
# then cited with --never-ok (review of PR #4847, 18 Nov 2026: a citation of the very section that keeps a window
# off must never lift it). Each release names the decision text the citation must quote ("decision": a cmsg_ id or a
# dated heading of a note of the source repository), its "scroll", "lines" and either "segments" or a "region"; it covers a site
# whose lines and segments lie inside it, or whose region lies inside its region in the same frame. A release may
# also name the one "test" it serves (the citation must then name that test id too) and the registry "ids" it may be
# recorded on (a site that carries an id, as add's does, must be one of them).
# Chase, 27 Nov 2026, 08:12:44 UTC, card cmsg_018oFcRQNfeVcVMprdo9vLRSPxy2gTjwKx3KSMqV2HGhwj, "Release it for this
# test" (a note of the source repository, '27 November 2026: PHerc0139 z 3000 to 4500 released from the never list for the band
# test'): only the region z 3000 to 4500 of frame 20250728140407, as a region site naming no segments, on the
# surface and tracing lines, for band0139-unroll-1118. The never windings, the 28 Oct band and every other site stay
# refused: a site naming any segment is not covered (the release has no "segments"), nor a region reaching outside
# z 3000 to 4500 or in another frame.
NEVER_RELEASES = (
    {"decision": "27 November 2026: PHerc0139 z 3000 to 4500 released from the never list for the band test",
     "scroll": "PHerc0139", "lines": ["surface", "tracing"],
     "region": {"frame": "20250728140407", "z": [3000, 4500]},
     "test": "band0139-unroll-1118", "ids": ["band0139-unroll-dev"]},
)
# PHerc0800 and PHerc0814 "stay off until their freezes" (a note of the source repository, '18 November 2026: swarms may use new
# data for development', listed as unchanged): their protection is the cross-scroll cohort's reserved registry
# entries (xscroll-bar-0800, xscroll-bar-0814-lo and -hi, ...), which clash on every path; a whole-scroll never entry
# here would also refuse that cohort's own disclosed dev steps (a test of the source repository), so they are not listed.
# PHerc0139's never list is the 28 Oct 2026 boundary in Chase's words, which he confirmed on 10 Nov 2026 over the
# broader "w030 to w059" applied from 4 Nov (a note of the source repository, "10 November 2026: PHerc0139 winding boundary is the
# 28 Oct wording"): never the ink holdout windings w030, w035, w039 and w040, and never the report windings w041 to
# w059, in every spelling. w031 to w034 and w036 to w038 are not on it: they fall through to the registry's ordinary
# checks, so an entry that reserves or spends them (voxel-exact-0139-unspent, shipsnap-0139, snap-0139-spent-sites,
# the sq-swarm-s1-confirm boxes) still clashes. The one slab of w041 to w059 Chase released on 10 Nov for the
# cross-scroll cohort is read once under that cohort's freeze, which carries its own reservation; it is not an
# exception here, so this list keeps refusing w041 to w059 for every dev reuse.
NEVER_0139 = frozenset({30, 35, 39, 40}) | frozenset(range(41, 60))
NEVER_0139_TEXT = "w030, w035, w039, w040 and w041 to w059"
NEVER_0841_LINES = ("ink", "letters")
# Chase, 18 Nov 2026 about 01:46 UTC ("Retire it to dev data", a note of the source repository): PHerc0841 is development data on the
# ink and letters lines, so a dev reuse of a spent PHerc0841 site is no longer refused here. Two parts stay: ag405,
# AutoPipeline's held report surface (13 Nov 2026 record: it "otherwise stays on the never list"), in every spelling,
# and a site naming no segments or "*", which covers it; and PHerc0841 never counts as an unsealed set toward a lane
# floor (unsealed_reason passes unsealed=True), since that decision opened dev reads, not lane gates.
def _is_ag405(name):
    """True when a segment name is PHerc0841 ag405 in any spelling: folded first (_fold: NFKC, format characters and
    marks dropped, casefold, so full-width and zero-width forms are plain), then split at every non-alphanumeric
    character as the relation check splits (_ANY_SEP), so ag405, ag_405, ag-405, "ag 405", AG405 and ag0405 match, as
    does any token holding its id 174252405; ag4050 and ag896 do not (S1 pin of PR #5264, 19 Nov 2026)."""
    toks = [t for t in _ANY_SEP.split(_fold(name)) if t]
    if any("174252405" in t or re.fullmatch(r"ag0*405", t) for t in toks):
        return True
    return any(a == "ag" and re.fullmatch(r"0*405", b) for a, b in zip(toks, toks[1:]))
# Chase, 18 Nov 2026 about 02:17 UTC, "Release PHerc0139 windings", narrowed at about 18:25 UTC to "Yes, w041+w044,
# labeled trained-on" (a note of the source repository, '18 November 2026: adaptive read confirmation narrowed to w041 and w044'):
# only the ink labels of w041 and w044, for one frozen recallswarm test, and only through the scoped release row
# that report-0139-w041-w059 carries (release_covers: method, lines, windows, one preregistration, one freeze);
# "the never lists and the 28 Oct band are unchanged". So NEVER_0139 keeps w041 to w059 on every line, and a read
# passes it only when released_by finds that row for the read's method (review of PR #4917, 18 Nov 2026: the
# earlier wide release of w041 to w059 on the ink and letters lines is withdrawn).
# Chase, 11 Nov 2026, "Allow without an override": a new reservation may name a never-read PHerc0139 window (add
# reports it as a warning); only a plain reservation that consumes nothing, with no --claims and no --shares.
RESERVE_OK_LISTS = ("NEVER_0139", "NEVER_BAND_0139")
SCAN_SCROLLS = ts.SCAN_SCROLLS
A4 = ROOT / "scripts" / "inkdiag" / "a4.py"         # ALIASES_0139, the organizers' PHerc0139 alias table
# The same table, used only beside a4.py's (which wins on any key both have), so a clone without scripts/ still maps
# the organizers' names; a4.py stays the source.
ALIASES_0139_KNOWN = {
    "pherc0139-w016": "w029", "w016_2025010815": "w029",
    "pherc0139-w017": "w030", "w017_2025010815": "w030",
    "pherc0139-w028": "w044", "w028_20260115221": "w044",
    "pherc0139-w029": "w045", "w029_202601261946": "w045",
    "pherc0139-w041": "w041", "pherc0139-w043": "w043",
    "w030_202601301912": "between w045 and w047",
}
# A bare w016, w017, w028 or w029 may be the organizers' number (public w029, w030, w044 and w045), so on the never
# list it is ambiguous and refused. kit trainsmart guard keeps reading a bare w028 or w029 as the public tune winding
# for training, where refusing it would only block tune data; a dev reuse is refused instead, which errs strict.
AMBIGUOUS_0139 = {16, 17, 28, 29}
_W_RUN = re.compile(r"w(\d+)")      # the whole digit run after w: w0033 and w0200033 are not w003
MIN_METHOD_KEY = 6                   # a method name has at least six letters and digits
METHOD_STOP = frozenset({             # common words that name no method
    "method", "methods", "freeze", "frozen", "freezes", "baseline", "default", "control", "controls", "surface",
    "tracing", "letters", "lasagna", "training", "testing", "reader", "readers", "detector", "segment", "segments",
    "scroll", "scrolls", "pipeline", "ensemble", "heldout", "reused", "prereg", "amendment", "unknown", "nothing",
    "staging", "models", "inkmodel", "inkdetection", "checkpoint", "version", "current", "latest", "original"})
_BARE_W = re.compile(r"w(\d{3})")
_NUMS = re.compile(r"w(\d{3})")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$")
_HEX = re.compile(r"^[0-9a-f]{7,64}$")
SPENT_BY_KEYS = {"line", "frozen_at", "freeze", "methods", "note"}


def name_key(s):
    """A method or freeze name compared without case or punctuation (M-fail and m_fail are one name), after NFKC
    (a full-width name meets its plain spelling)."""
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKC", str(s or "")).lower())


def _names_meet(a, b):
    """True when two sets of name keys share one, a commit prefix of 7 or more hex digits counting as its commit."""
    for x in a:
        for y in b:
            if x and y and (x == y or (len(x) >= 7 and len(y) >= 7 and _HEX.match(x) and _HEX.match(y)
                                       and (x.startswith(y) or y.startswith(x)))):
                return True
    return False


_READ_SCROLL_CATALOG = ContextVar("testsites_read_scroll_catalog", default=None)


def canonical_scroll(value):
    """Legacy aliases normally; captured catalog throughout an exact-read check."""
    catalog = _READ_SCROLL_CATALOG.get()
    if catalog is None:
        return ts.canonical_scroll(value)
    aliases, scans = catalog
    name = ts.norm(unicodedata.normalize("NFKC", str(value)))
    name = aliases.get(name, scans.get(name, name))
    match = ts._PHERC_NUM.fullmatch(name)
    return f"pherc{int(match.group(1)):04d}{match.group(2)}" if match else name


def _names_word(text, name):
    """True when text names name as a whole word: name's letters and digits (name_key) equal a run of whole tokens
    of text (letters and digits between any other characters) joined together, so arm-x, ARM_X and armx all name
    the method arm-x in 'freeze of ARM-X, try 1', and none names arm-x in 'farm-xl'."""
    key = name_key(name)
    if not key:
        return False
    plain = unicodedata.normalize("NFKC", str(text or ""))
    camel = _CAMEL.sub(" ", plain)                 # ArmZulu1Seed3 and ARMZulu1 also split at their case changes
    for form in {plain, camel}:
        toks = [t for t in re.split(r"[^0-9a-z]+", form.lower()) if t]
        for i, t in enumerate(toks):
            if not key.startswith(t):
                continue
            joined = ""
            for u in toks[i:]:
                joined += u
                if len(joined) >= len(key):
                    if joined == key:
                        return True
                    break
    return False


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _names_any(text, words):
    """True when text names any of words as a whole word (_names_word), or holds a token of 7 or more hex digits
    that is a prefix of a commit among them (or that a commit among them is a prefix of)."""
    if any(_names_word(text, w) for w in words):
        return True
    hexes = [name_key(w) for w in words if _HEX.match(name_key(w))]
    toks = [t for t in re.split(r"[^0-9a-z]+", unicodedata.normalize("NFKC", str(text or "")).lower()) if t]
    return any(len(t) >= 7 and _HEX.match(t) and (h.startswith(t) or t.startswith(h)) for t in toks for h in hexes)


def _a4_aliases():
    """ALIASES_0139 of a script of the source repository, read as a literal (the script is not imported); {} when absent."""
    import ast
    try:
        tree = ast.parse(A4.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "ALIASES_0139" for t in node.targets):
            try:
                return {str(k): str(v) for k, v in ast.literal_eval(node.value).items()}
            except (ValueError, TypeError):
                return {}
    return {}


def _entry_windings(e):
    nums = {int(m.group(1)) for s in e.get("segments") or [] if (m := _BARE_W.fullmatch(str(s).lower()))}
    for v in (e.get("aliases") or {}).values():
        nums |= {int(x) for x in _NUMS.findall(str(v).lower())}
    return nums


def _alnum(s):
    return re.sub(r"[^0-9a-z]", "", str(s).lower())


def _table_0139(entries):
    """The organizers' PHerc0139 names and their public windows: ALIASES_0139_KNOWN, a4.py's table over it, and every
    PHerc0139 registry entry's aliases."""
    table = dict(ALIASES_0139_KNOWN)
    table.update(_a4_aliases())
    for e in entries:
        if canonical_scroll(e.get("scroll", "")) == "pherc0139":
            table.update({str(k): str(v) for k, v in (e.get("aliases") or {}).items()})
    return table


def _reason_0139(seg, entries, never=None, positive=False):
    """Why one PHerc0139 segment name is on the never list, or None. The name is refused when it is a spelling
    listed by a registry entry whose windows all lie on the never list (NEVER_0139: w030, w035, w039, w040 and w041
    to w059), or when any w-number in it fails: each wNNN token (letters and digits only, so w016_2025010815-w033
    has two) is mapped through the organizers' alias table when an alias key in the name covers it, and refused when
    that alias is a public window on the never list or names no window;
    an uncovered one right after 0139 (pherc0139-wNNN, 0139/wNNN_) is an unmapped organizer name; any other is a
    bare public number, refused unless it is exactly three digits (the whole digit run is read, so w0033 is not
    w003), and refused when it is on the never list or ambiguous (w016, w017, w028 and w029, AMBIGUOUS_0139: the
    organizers' w017 is public w030). Characters outside ASCII after NFKC are refused. A name with no w-number and no alias (bucket and source-volume ids
    included) has no public window, so it is refused too. never is the window set to refuse (default NEVER_0139).
    positive (the
    plain check, 18 Nov 2026) refuses only a name shown to meet the list (a held spelling, an alias or number on it,
    an ambiguous bare number, a span over it); a name whose window cannot be read is left to name_problems,
    windows_0139 and the registry's clashes, as before."""
    unknown = (lambda msg: None) if positive else (lambda msg: msg)
    NEVER_0139 = globals()["NEVER_0139"] if never is None else frozenset(never)
    low = unicodedata.normalize("NFKC", str(seg)).lower()
    idx = [i for i, ch in enumerate(low) if ch.isascii() and ch.isalnum()]
    flat = "".join(low[i] for i in idx)
    if not flat:
        return unknown(f"PHerc0139 segment {seg!r} names no public window")
    if any(not ch.isascii() for ch in low):
        return unknown(f"PHerc0139 segment {seg!r} has characters outside ASCII, so its window cannot be read")
    held = [e["id"] for e in entries if canonical_scroll(e.get("scroll", "")) == "pherc0139"
            and _entry_windings(e) and _entry_windings(e) <= set(NEVER_0139)]    # every spelling it lists is never
    hits = ts.names_hit(seg, held, entries) if held else []
    if hits:
        return (f"PHerc0139 {seg} is on the never list: a spelling held by {', '.join(hits)}, whose windows lie in "
                f"{NEVER_0139_TEXT}")
    table = _table_0139(entries)
    spans, mapped, named = [], False, []     # alias matches, in positions of low; every public window named
    for key, public in table.items():
        k = _alnum(key)
        if not k:
            continue
        at = flat.find(k)
        while at >= 0:
            nums = [int(x) for x in _NUMS.findall(public.lower())]
            if any(x in NEVER_0139 for x in nums) or (not nums and not positive):
                return f"PHerc0139 {seg} carries the alias {key}, public {public}, on the never list"
            spans.append((idx[at], idx[at + len(k) - 1] + 1))
            mapped = True
            named += nums
            at = flat.find(k, at + 1)
    found = list(_W_RUN.finditer(low))
    for m in found:
        if any(a <= m.start() and m.end() <= b for a, b in spans):
            continue                                         # mapped by an alias that avoids the never list
        digits = m.group(1)
        if flat[:idx.index(m.start())].endswith("0139"):
            if positive:
                continue
            return f"PHerc0139 {seg}: {m.group(0)} after 0139 is an unmapped organizer name, so its window is unknown"
        if len(digits) != 3:
            if positive:
                continue
            return (f"PHerc0139 {seg}: {m.group(0)} is not a three-digit window number, so it cannot be shown to "
                    f"avoid {NEVER_0139_TEXT}")
        num = int(digits)
        if num in NEVER_0139:
            return f"PHerc0139 {NEVER_0139_TEXT} are on the never list (names {seg}, {m.group(0)})"
        if num in AMBIGUOUS_0139:
            return (f"PHerc0139 {seg}: a bare {m.group(0)} is ambiguous (the organizers' {m.group(0)} is another "
                    f"public window), so it cannot be shown to avoid {NEVER_0139_TEXT}")
        named.append(num)
    # The never list has gaps since 10 Nov 2026 (w031 to w034 and w036 to w038 are off it), so a name that names
    # several windows, such as w034-w036 or an alias "between wA and wB", may mean the range between them: every
    # window from its lowest to its highest must be off the list.
    inside = [n for n in range(min(named), max(named) + 1) if n in NEVER_0139] if len(set(named)) > 1 else []
    if inside:
        return (f"PHerc0139 {seg} names windows w{min(named):03d} to w{max(named):03d}, a span that holds "
                f"w{inside[0]:03d} of the never list ({NEVER_0139_TEXT})")
    if not found and not mapped:
        return unknown(f"PHerc0139 {seg} has no public w-number, so it cannot be shown to avoid {NEVER_0139_TEXT}")
    return None


@functools.lru_cache(maxsize=1)
def _aliases_known():
    """ALIASES_0139_KNOWN with a4.py's table over it, as (key, public) pairs; read once."""
    table = dict(ALIASES_0139_KNOWN)
    table.update(_a4_aliases())
    return tuple(table.items())


def windows_0139(seg, entries=()):
    """The public windows _reason_0139 reads in one PHerc0139 segment name, as plain window ids ("w035"), so check
    can test each of them as well as the name itself (11 Nov 2026, the claim gap of review 2 of PR #3813). It reads
    as _reason_0139 does: the name after NFKC, lowercase; every organizer alias key (ALIASES_0139_KNOWN, a4.py's
    table and the aliases of the PHerc0139 entries given) found anywhere in the name's letters and digits gives the
    public windows it names, from the lowest to the highest; every other w followed by digits gives that number, the
    whole digit run, wherever it stands: after letters (segw035), after 0139 (pherc0139w035v2, which may be an
    organizer number; a false clash only refuses), after a tag (2umw031) or beside an alias. A w-number an alias key
    covers is the organizers' and is not read as a public one, so pherc0139w028 is w044 only. A name that names
    several windows is read as every window from its lowest to its highest (three-digit numbers only), as the
    never rule reads a composite name once the list has gaps: w034-w036 holds w035."""
    low = unicodedata.normalize("NFKC", str(seg)).lower()
    idx = [i for i, ch in enumerate(low) if ch.isascii() and ch.isalnum()]
    flat = "".join(low[i] for i in idx)
    table = dict(_aliases_known())
    for e in entries:
        if canonical_scroll(e.get("scroll", "")) == "pherc0139":
            table.update({str(k): str(v) for k, v in (e.get("aliases") or {}).items()})
    spans, nums = [], set()
    for key, public in table.items():
        k = _alnum(key)
        at = flat.find(k) if k else -1
        while at >= 0:
            named = [int(x) for x in _NUMS.findall(public.lower())]
            nums |= set(range(min(named), max(named) + 1)) if named else set()
            spans.append((idx[at], idx[at + len(k) - 1] + 1))
            at = flat.find(k, at + 1)
    for m in _W_RUN.finditer(low):
        digits = m.group(1).lstrip("0") or "0"
        if len(digits) <= 9 and digits.isascii() and not any(a <= m.start() and m.end() <= b for a, b in spans):
            nums.add(int(digits))
    small = [n for n in nums if n < 1000]
    if len(small) > 1:                                   # w034-w036 names w035 too
        nums |= set(range(min(small), max(small) + 1))
    return [f"w{n:03d}" for n in sorted(nums)]


def name_problems(site):
    """Why a PHerc0139 site's segment names cannot be checked, as plain sentences: a name with characters outside
    ASCII after NFKC (a Cyrillic or Greek look-alike of w, a zero-width or blank character, a digit of another
    script), which _reason_0139 refuses for the same reason: its window cannot be read, so a held window could be
    reserved again under it (11 Nov 2026). A full-width name is ASCII after NFKC and passes. Other scrolls: none."""
    if canonical_scroll(site.get("scroll", "")) != "pherc0139":
        return []
    return [f"PHerc0139 segment {s!r} has characters outside ASCII after NFKC, so its window cannot be read: name "
            "the window in plain ASCII, such as w031"
            for s in site.get("segments") or [] if not unicodedata.normalize("NFKC", str(s)).lower().isascii()]


def known_scrolls(entries):
    """canonical_scroll of every scroll kit knows: a note of the source repository (its scans and aliases), the never
    list and the registry's entries."""
    aliases, scans = ts._scroll_catalog()
    names = list(scans.values()) + list(aliases.values()) + [e.get("scroll", "") for e in entries]
    return {canonical_scroll(x) for x in names if x} | set(NEVER_SCROLLS)


_NEW_SCROLL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]*")
NEVER_RULED = set(NEVER_SCROLLS) | {"pherc0139", "pherc0841"}    # scrolls with never-list rules (never_reason)


def scroll_problem(scroll, entries, new_scroll=False):
    """Why --scroll cannot be matched, or None: a "/" or "\\" (a segment goes in --segments), or a name that, after
    NFKC and canonical_scroll, is no known scroll (a typo or a look-alike letter would otherwise check clean). With
    new_scroll (add --new-scroll, which seal.py and kit arrivalsplit emit for a scroll seen for the first time) an
    unknown name is accepted when it is plain ASCII after NFKC (letters, digits, spaces, dots, dashes and
    underscores, no look-alike or invisible character); a name that canonical_scroll maps to a known scroll is that
    scroll, so it is still checked against its entries."""
    s = str(scroll or "")
    if "/" in s or "\\" in s:
        return f"--scroll {s!r}: give the scroll alone; segments go in --segments"
    if canonical_scroll(s) in known_scrolls(entries):
        return None
    if new_scroll:
        folded = unicodedata.normalize("NFKC", s).strip()
        if not folded or not folded.isascii() or not _NEW_SCROLL.fullmatch(folded):
            return (f"--scroll {s!r}: a new scroll's name must be plain ASCII letters, digits, spaces, dots, dashes "
                    "and underscores (after NFKC), so no look-alike or invisible character can split one scroll "
                    "into two")
        m = re.match(r"\D*?(\d+)(.*)$", folded)
        num = f"pherc{int(m.group(1)):04d}" if m and m.group(2).strip() and "herc" in folded.lower() else None
        if num in NEVER_RULED:          # PHerc0139x, PHerc 139a, PHerc1451-2: a never-ruled number with more after
            return (f"--scroll {s!r}: it extends the number of {num}, which has never-list rules, so a typo "
                    "would check clean; if it is a new piece of that scroll, register it by hand with a reason")
        return None
    return (f"--scroll {s!r} matches no known scroll (a note of the source repository or the registry); check the "
            "spelling, refresh a note of the source repository, or, to register a scroll seen for the first time, pass "
            "add --new-scroll")


# Scoped releases (18 Nov 2026). A reserved entry may carry "released": rows that let one named method read part of
# what it holds, each quoting Chase's decision: {"method", "lines", "windows" (PHerc0139 public windows such as
# "w041"), "prereg" (one docs/prereg/ path), "uses" (freezes of it allowed, default 1), "decision", "on"}. A release
# covers a new site only for a dev check of that method (resolve_method's name) dated by that preregistration or a
# freeze of it, while no freeze of it is collected and no more than "uses" exist (release_lapsed), on lines inside
# the row's lines ("*" never), when every segment the site names reads (windows_0139) as windows inside the row's
# windows and the site names no "*". Every other method, a rerun and a later freeze still meet the never list and
# the reservation. First use: PHerc0139 w041 and w044 for recallswarm-adaptive (a note of the source repository, "18 November 2026:
# PHerc0139 w041 to w059 released for the adaptive read's confirmation").
def release_rows(e):
    rows = e.get("released") or []
    return [r for r in rows if isinstance(r, dict)]


def release_covers(site, e, method, entries=()):
    """The release row of entry e that covers site for method, or None (see the note above)."""
    if not method or canonical_scroll(site.get("scroll", "")) != canonical_scroll(e.get("scroll", "")):
        return None
    name = method.get("name") if isinstance(method, dict) else method
    mk = name_key(name)
    if len(mk) < MIN_METHOD_KEY:
        return None
    lines = list(site.get("lines") or ["*"])
    segs = list(site.get("segments") or [])
    if not segs or "*" in segs or "*" in lines:
        return None
    for r in release_rows(e):
        if name_key(r.get("method")) != mk or release_lapsed(r, method):
            continue
        allowed = set(r.get("lines") or [])
        if "*" in allowed or not set(lines) <= allowed:
            continue
        wins = {str(w).lower() for w in r.get("windows") or []}
        if not wins:
            continue
        ok = True
        for sname in segs:
            got = set(windows_0139(sname, entries)) if canonical_scroll(site.get("scroll", "")) == "pherc0139" else set()
            if not got or not got <= wins:
                ok = False
                break
        if ok:
            return r
    return None


def release_lapsed(r, method):
    """True when release row r does not apply to method's freeze record: the row binds one preregistration ("prereg",
    a docs/prereg/ path) and a number of freezes of it ("uses", default 1). A method dated by another preregistration,
    a method with none (a bare name), a collected freeze of that preregistration, or more freezes of it than "uses"
    each lapse the release, so a rerun, a later freeze or dev tuning under the same method name meets the never list
    and the reservation again (review of PR #5075, 18 Nov 2026)."""
    want = str(r.get("prereg") or "").strip().lstrip("./")
    if not want or not isinstance(method, dict):
        return True
    if str(method.get("prereg") or "").strip().lstrip("./") != want:
        return True
    fs = [f for f in method.get("freezes") or () if isinstance(f, dict)]
    if any(f.get("state") != "live" for f in fs):
        return True
    try:
        uses = int(r.get("uses", 1))
    except (TypeError, ValueError):
        return True
    return len(fs) > uses


def release_methods(entries, prereg, freezes):
    """The methods a launch of preregistration prereg may read a scoped release under (kit launchgate): one per
    release row of a reserved entry that binds that preregistration, as resolve_method would give it ({"name",
    "prereg", "freezes": every freeze of it with its state}), so release_lapsed and release_covers apply unchanged."""
    want = str(prereg or "").strip().lstrip("./")
    mine = [{"id": f.get("id"), "state": f.get("state")} for f in freezes or ()
            if isinstance(f, dict) and str(f.get("prereg") or "").lstrip("./") == want]
    out = []
    for e in entries or ():
        if e.get("state") != "reserved":
            continue
        for r in release_rows(e):
            if want and str(r.get("prereg") or "").strip().lstrip("./") == want and r.get("method"):
                m = {"name": r["method"], "prereg": want, "freezes": mine}
                if m not in out:
                    out.append(m)
    return out


def released_by(site, entries, method):
    """(entry id, row) of the first reserved entry whose release covers site for method, or None."""
    for e in entries or ():
        if e.get("state") == "reserved":
            r = release_covers(site, e, method, entries)
            if r:
                return e.get("id"), r
    return None


def never_reason(site, entries=None, method=None, unsealed=False):
    """Why a site is on the never list (so no reuse rule ever applies to it), or None. Scroll names go through
    canonical_scroll. PHerc0139 is never when the site names no segments, lists "*" (the whole scroll) among them,
    or names any segment _reason_0139 refuses, or has a region meeting the 28 Oct band. PHerc0841 on the ink or letters
    line is development data since 18 Nov 2026, except ag405 (AutoPipeline's held report surface) and a site naming
    no segments or "*", which covers it; with unsealed=True (a lane floor's unsealed sets) every PHerc0841 site on
    those lines is refused, as before. method: a dev check's method; a PHerc0139 site a scoped release covers for it
    (released_by) is not refused for its windings."""
    hit = never_hit(site, entries, method=method, unsealed=unsealed)
    return hit["reason"] if hit else None


def never_hit(site, entries=None, plain=False, method=None, strict_names=False, unsealed=False):
    """The never-list hit of a site, or None: {"list", "decision", "reason"}. "list" names the list in this module
    (NEVER_SCROLLS[scroll], NEVER_0139, NEVER_BAND_0139 or NEVER_0841_LINES: ag405 on the ink and letters lines since
    18 Nov 2026) and "decision" the record that set it. plain (every check, 18 Nov 2026) reads PHerc1447 and Paris 4
    as narrowly as their decisions set them and refuses a PHerc0139 name only when it is shown to meet the list; a
    PHerc0139 site with no segments is refused on both paths (no record places the never windings, so a box cannot be
    shown to avoid them). method: see never_reason. strict_names (the read path, never_finding with reading=True;
    advisory review of PR #4917, 19 Nov 2026) keeps the PHerc1447 and Paris 4 narrowing but refuses a PHerc0139 name
    whose window cannot be read, as the dev path does: a site about to be read must be shown to avoid the list.
    unsealed: see never_reason (a lane floor's unsealed sets refuse every PHerc0841 site on the ink and letters lines)."""
    scroll = canonical_scroll(site.get("scroll", ""))
    if scroll == "pherc1447" and plain:
        why = _never_1447(site, entries)
        return {"list": "NEVER_SCROLLS[pherc1447]", "decision": NEVER_DECISION, "reason": why} if why else None
    if scroll == "phercparis4" and plain:
        why = _never_paris4(site)
        return {"list": "NEVER_SCROLLS[phercparis4]", "decision": NEVER_PARIS4_DECISION, "reason": why} if why else None
    if scroll in NEVER_SCROLLS:
        return {"list": f"NEVER_SCROLLS[{scroll}]", "decision": NEVER_DECISION, "reason": NEVER_SCROLLS[scroll]}
    why = _never_reason_rest(site, scroll, entries, plain and not strict_names, method, unsealed)
    if why is None:
        return None
    if scroll == "pherc0139":
        return {"list": "NEVER_BAND_0139" if "never-read band" in why else "NEVER_0139",
                "decision": NEVER_0139_DECISION, "reason": why}
    return {"list": "NEVER_0841_LINES", "decision": NEVER_0841_DECISION, "reason": why}


def _never_1447(site, entries=None):
    """Why a PHerc1447 site meets its sealed held-out files on the plain check, or None: the ink line (or "*") and a
    "*" segment, a name holding w058 or w060 (the whole digit run read, so w0580 is not w058), or a region that meets
    a box held for w058 or w060 (their reserved entries' extent, partial, so meeting it is enough) or lies in a frame
    none of those boxes is in, or any region when no such box is recorded (advisory review of PR #4917, 19 Nov
    2026: a region on the ink line passed and only a clash, which clash_ok lifts, stood in its way)."""
    if not _lines_meet(site.get("lines") or ["*"], list(NEVER_1447_LINES)):
        return None
    segs = list(site.get("segments") or [])
    if "*" in segs:
        return "PHerc1447's \"*\" holds its sealed held-out files, the w058 and w060 ink labels"
    for seg in segs:
        low = unicodedata.normalize("NFKC", str(seg)).lower()
        if any(len(m.group(1)) == 3 and int(m.group(1)) in NEVER_1447_WINDOWS for m in _W_RUN.finditer(low)):
            return f"PHerc1447 {seg} names w058 or w060, whose ink labels are sealed held-out files"
    reg = site.get("region")
    if reg:
        boxes = _boxes_1447_never(entries)
        if not boxes:
            return ("PHerc1447 region on the ink line, and no box of w058 or w060 is recorded, so it cannot be shown "
                    "to avoid their sealed ink labels")
        frame = str(reg.get("frame", "")).strip().lower()
        same = [b for b in boxes if str(b.get("frame", "")).strip().lower() == frame]
        if not same:
            return (f"PHerc1447 region in frame {reg.get('frame')!r} cannot be compared with the w058 and w060 boxes "
                    f"({show_boxes(boxes)}), so it cannot be shown to avoid their sealed ink labels")
        for b in same:
            if boxes_meet(reg, b):
                return (f"PHerc1447 {show_region(reg)} meets {show_region(b)}, a box held for w058 or w060, whose "
                        "ink labels are sealed held-out files")
    return None


def _boxes_1447_never(entries=None):
    """The boxes held for PHerc1447 w058 and w060: every held entry of that scroll whose segments name one of them
    (AutoPipeline's one-time set included, as ts.load_reserved reads it)."""
    entries = ts.load_reserved() if entries is None else entries
    out = []
    for e in entries:
        if e.get("state") not in HELD_STATES or canonical_scroll(e.get("scroll", "")) != "pherc1447":
            continue
        names = [unicodedata.normalize("NFKC", str(x)).lower() for x in e.get("segments") or []]
        if any(len(m.group(1)) == 3 and int(m.group(1)) in NEVER_1447_WINDOWS
               for n in names for m in _W_RUN.finditer(n)):
            out += boxes_of(e)
    return out


def _never_paris4(site):
    """Why a Paris 4 site lies outside its development band on the plain check, or None (inside the band)."""
    reg = site.get("region")
    segs = [x for x in site.get("segments") or []]
    band = PARIS4_DEV_BAND
    if reg and not segs and ts.norm(reg.get("frame", "")) == ts.norm(band["frame"]):
        z = reg.get("z")
        if z and band["z"][0] <= z[0] and z[1] <= band["z"][1]:
            return None
    return (f"PHerc. Paris 4 is on the never list outside its development band z {band['z'][0]} to "
            f"{band['z'][1] - 1} in frame {band['frame']} (a region there with no segment names passes)")


def _release_covers(r, site):
    """True when release r covers site: same scroll, every line inside r's lines, every segment inside r's segments
    (letters and digits, case folded) and the region, if any, inside r's region in the same frame."""
    if canonical_scroll(r.get("scroll", "")) != canonical_scroll(site.get("scroll", "")):
        return False
    lines, rl = list(site.get("lines") or ["*"]), list(r.get("lines") or [])
    if not lines or not ("*" in rl or ("*" not in lines and set(lines) <= set(rl))):
        return False
    segs, reg = list(site.get("segments") or []), site.get("region")
    if not segs and not reg:
        return False
    if segs and ("*" in segs or not {_alnum(x) for x in segs} <= {_alnum(x) for x in r.get("segments") or []}):
        return False
    if not reg:
        return True
    # a site naming both segments and a region is covered only when the release covers both (review of PR #4917:
    # a segment match alone lifted a region meeting the PHerc0139 band)
    rr = r.get("region")
    if not rr or ts.norm(reg.get("frame", "")) != ts.norm(rr.get("frame", "")):
        return False
    for ax in AXES:
        if ax in rr and (ax not in reg or reg[ax][0] < rr[ax][0] or reg[ax][1] > rr[ax][1]):
            return False
    return True


def _release_scoped(r, site, cite):
    """True when release r's optional test and id scope admit this site and citation: a release naming a "test" needs
    that test id in the citation as a whole token, and one naming "ids" needs a site that carries an id to be one of
    them (27 Nov 2026: the PHerc0139 band release serves one test only)."""
    test = str(r.get("test") or "").strip()
    if test and not re.search(r"(?<![A-Za-z0-9_-])" + re.escape(test) + r"(?![A-Za-z0-9_-])", str(cite)):
        return False
    ids = r.get("ids")
    if ids is not None and site.get("id") is not None and site.get("id") not in ids:
        return False
    return True


def release_problem(site, cite, releases=None):
    """Why --never-ok cite does not lift the never list for site, or None: a release in NEVER_RELEASES must quote
    its decision in cite and cover the site (_release_covers)."""
    releases = NEVER_RELEASES if releases is None else releases
    if any(str(r.get("decision") or "").strip() and str(r["decision"]) in str(cite) and _release_covers(r, site)
           and _release_scoped(r, site, cite) for r in releases):
        return None
    return ("no release in NEVER_RELEASES (kit/testsites.py) quotes that decision and covers this site: a never "
            "window is lifted only by a decision of Chase's that releases it, recorded there by a reviewed change")


_FRAME_LEVEL = re.compile(r"^(\d{14})(?:-l(\d+))?$")


def _band_problem(reg):
    """Why a PHerc0139 region meets the 28 Oct never-read band, or None. A region in the band's frame is compared
    directly; one at another level of the same scan ("SCAN-Ln") is scaled to level 0 by 2**n and widened outward by
    2**n voxels first (review of PR #4917: z 2650 to 2670 of L1 is inside the band); one in any other frame cannot be
    compared, so it is refused too (errs strict)."""
    band = NEVER_BAND_0139
    m, b = _FRAME_LEVEL.match(str(reg.get("frame", "")).strip().lower()), _FRAME_LEVEL.match(band["frame"].lower())
    if not m or m.group(1) != b.group(1):
        return (f"PHerc0139 region in frame {reg.get('frame')!r} cannot be compared with the 28 Oct never-read band "
                f"z {band['z'][0]} to {band['z'][1] - 1} (frame {band['frame']}), so it cannot be shown to avoid it")
    f = 2 ** int(m.group(2) or 0)
    box = {"frame": band["frame"]}
    for ax in AXES:
        if ax in reg:
            box[ax] = [reg[ax][0] * f - (f if f > 1 else 0), reg[ax][1] * f + (f if f > 1 else 0)]
    if boxes_meet(box, band):
        return (f"PHerc0139 {show_region(reg)} meets the 28 Oct never-read band z {band['z'][0]} to "
                f"{band['z'][1] - 1} (frame {band['frame']}), never read in any state")
    return None


def _never_reason_rest(site, scroll, entries, plain=False, method=None, unsealed=False):
    segs = [s for s in site.get("segments") or [] if s != "*"]
    if scroll == "pherc0139":
        reg = site.get("region")
        why = _band_problem(reg) if reg else None
        if why:
            return why
        # A "*" among the segments is the whole scroll, whatever else the list names (11 Nov 2026 leak review of
        # PR #3811: ["*", "w031"] was checked as if it named w031 alone).
        if "*" in (site.get("segments") or []):
            return f"PHerc0139 {NEVER_0139_TEXT} are on the never list, and this site's \"*\" is the whole scroll"
        if not segs:
            # a region alone cannot be shown to avoid the never windings: no record places them (kit testsites where
            # lists them UNKNOWN), so it is refused on every path (review of PR #4917, 18 Nov 2026: a box outside the
            # band that holds w035 passed the plain check). A reservation of it is still written (add, 11 Nov 2026).
            return (f"PHerc0139 {NEVER_0139_TEXT} are on the never list, and this site names no segments that avoid "
                    "them (no record places those windings, so a region alone cannot be shown to avoid them)")
        entries = ts.load_reserved() if entries is None else entries
        if method is not None and released_by(site, entries, method):
            return None                         # a scoped release for this method (see release_covers)
        for s in segs:
            why = _reason_0139(s, entries, positive=plain)
            if why:
                return why
    if scroll == "pherc0841" and any(_lines_meet(site.get("lines") or ["*"], [x]) for x in NEVER_0841_LINES):
        if unsealed:
            return ("PHerc0841 is development data on the ink and letters lines (18 Nov 2026), never an unsealed set "
                    "toward a lane floor")
        if not segs or "*" in (site.get("segments") or []):
            return ("PHerc0841 ag405 is AutoPipeline's held report surface (never list, ink and letters lines), and "
                    "this site names no segments that avoid it")
        hit = [x for x in segs if _is_ag405(x)]
        if hit:
            return (f"PHerc0841 ag405 ({', '.join(hit)}) is AutoPipeline's held report surface (never list, ink and "
                    "letters lines)")
    return None


NEVER_DECISION = ("a note of the source repository, 2026-11-03 row 'Method-level spending and dev reuse' (the never list: Paris 4, "
                  "PHerc1451, PHerc1447, PHerc1299 except its frozen test)")
NEVER_0841_DECISION = ("a note of the source repository, '18 November 2026: PHerc0841 retired to development data for ink and "
                       "letters' (ag405, AutoPipeline's held report surface, stays on the never list on the ink and "
                       "letters lines, as the 13 Nov 2026 record keeps it, and PHerc0841 is never an unsealed set "
                       "toward a lane floor)")
NEVER_PARIS4_DECISION = ("a note of the source repository, 2026-11-03 row 'Method-level spending and dev reuse' (Paris 4), and "
                         "'10 November 2026: landing reviewed work without a yes each time; Paris 4 development "
                         "band' item 2 (z 8,000 to 9,024 in the L2 grid of scan 20260411134726 is development data)")
NEVER_0139_DECISION = ("a note of the source repository, '10 November 2026: PHerc0139 winding boundary is the 28 Oct wording', the "
                       "28 Oct 2026 band, and '18 November 2026: adaptive read confirmation narrowed to w041 and "
                       "w044' (only w041 and w044 ink, for one frozen recallswarm test, through report-0139-w041-w059's "
                       "release row; the never lists unchanged)")
DECISIONS = ROOT / "docs" / "DECISIONS.md"
NEVER_GRANDFATHERED = ROOT / "kit" / "data" / "never-grandfathered.json"
_CMSG = re.compile(r"cmsg_[A-Za-z0-9]{20,}")
_DATED_HEADING = re.compile(r"^## (\d{1,2} (January|February|March|April|May|June|July|August|September|October|"
                            r"November|December) 20\d\d: .{8,})$")


def _scroll_named(text, scroll):
    """True when text names the canonical scroll: pherc0841 or pherc841, phercparis4 or paris4 (letters and digits
    only, case folded)."""
    flat = re.sub(r"[^a-z0-9]", "", str(text).lower())
    forms = {scroll, re.sub(r"^pherc0+", "pherc", scroll)}
    if scroll.startswith("pherc") and not scroll[5:].isdigit():
        forms.add(scroll[5:])
    return any(f and re.search(re.escape(f) + r"(?![0-9])", flat) for f in forms)


def never_ok_problem(text, scroll, decisions=None):
    """Why --never-ok TEXT does not lift the never list for scroll, or None. TEXT must cite Chase's answer in
    a note of the source repository: a cmsg_ id that the file holds, or a dated "## D Month YYYY: ..." heading of it quoted
    exactly, and the section (or table row) that holds the citation must name the scroll. A made-up id, a heading
    that is not there, or a decision about another scroll is refused."""
    text = str(text or "").strip()
    if not text:
        return "no --never-ok citation"
    if decisions is None:
        try:
            decisions = DECISIONS.read_text(encoding="utf-8")
        except OSError as exc:
            return f"cannot read a note of the source repository ({exc})"
    blocks, cur = [], []
    for line in decisions.splitlines():
        if line.startswith("## "):
            blocks.append("\n".join(cur))
            cur = [line]
        elif line.startswith("|"):
            blocks.append(line)       # a table row is its own record
        else:
            cur.append(line)
    blocks.append("\n".join(cur))
    cites = []
    for cid in _CMSG.findall(text):
        cites += [b for b in blocks if re.search(re.escape(cid) + r"(?![A-Za-z0-9])", b)]
    for b in blocks:
        m = _DATED_HEADING.match(b.splitlines()[0]) if b.startswith("## ") else None
        if m and m.group(1).strip() in text:
            cites.append(b)
    if not cites:
        return ("the citation names no cmsg_ id or dated heading that a note of the source repository holds, so it cannot show "
                "Chase's answer")
    if not any(_scroll_named(b, scroll) for b in cites):
        return f"the decision it cites does not name {scroll}, so it cannot lift that scroll's never list"
    return None


GRANDFATHER_SCOPE = ("scroll", "segments", "region", "extent", "extents", "lines", "source", "claims", "shares")


def grandfather_scope_sha(e):
    """SHA-256 of what an entry holds and for whom: its scroll, segments, region, extents, lines, source, claims and
    shares (GRANDFATHER_SCOPE; its state and notes may change). a note of the source repository pins it per id."""
    return hashlib.sha256(json.dumps({k: e.get(k) for k in GRANDFATHER_SCOPE}, sort_keys=True,
                                     ensure_ascii=True).encode()).hexdigest()


def _grandfathered(root=None):
    """{id: scope sha} of the registry entries that met the never list when the check reached every path (18 Nov
    2026): registered under the rules of their day and kept as frozen (a note of the source repository, read from
    root's checkout, the tree whose registry is checked). An entry earns the exemption only while its scope still
    matches the pinned one (review of PR #4917: an id alone let an amended entry inherit it). A missing or malformed
    file grandfathers nothing."""
    path = NEVER_GRANDFATHERED if root is None else Path(root) / NEVER_GRANDFATHERED.relative_to(ROOT)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        scopes = doc["scopes"]
        return {i: scopes[i] for i in doc["ids"] if isinstance(scopes.get(i), str)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def never_finding(new, entries=None, never_ok=None, seal=False, method=None, root=None, reading=False):
    """The never-list row for a new site, or None (18 Nov 2026: every check path, plain or dev, with or without
    --purpose). Level "never" is a refusal (check exits EXIT_NEVER, add writes nothing, kit launchgate refuses
    with no override). It is lifted, as an "info" row, only by:
      - never_ok (--never-ok TEXT, or the entry's recorded "never_ok") that never_ok_problem accepts and that quotes
        a release of NEVER_RELEASES covering the site (release_problem; review of PR #4847: a section that keeps a
        window off never lifts it);
      - a seal (seal=True, --seal, or an entry recording "sealed_on_arrival" or "arrival"): a reserved entry with no
        claims or shares that reads nothing; the test that claims it is checked itself;
      - a registered pooled entry (sealed, unclaimed), or a registered entry listed in NEVER_GRANDFATHERED whose
        scope still matches the pinned one (grandfather_scope_sha).
    reading (kit launchgate, an exact-read manifest: the site is about to be read) drops the seal and pool lifts:
    reading nothing is what earns them, so neither can authorize a read (review of PR #4917). On that path a
    PHerc0139 name whose window cannot be read is refused (strict_names), and no grandfathered entry is lifted on the
    28 Oct band (advisory review of PR #4917, 19 Nov 2026). method: a scoped
    PHerc0139 release for that method passes the windings (never_hit). root: the checkout whose
    a note of the source repository and a note of the source repository apply (default this one).
    PHerc0139: a segment on its never list (w030, w035, w039, w040, w041 to w059), a "*" among the segments, a
    region alone, or a region meeting the 28 Oct band (or not comparable with it) refuses."""
    entries = ts.load_reserved() if entries is None else entries
    hit = never_hit(new, entries, plain=True, method=method, strict_names=reading)
    if hit is None:
        return None
    head = f"never list {hit['list']}: {hit['reason']} (decision: {hit['decision']})"
    row = {"entry": None, "relation": "never", "list": hit["list"], "decision": hit["decision"]}
    listed = new.get("id") is not None and any(e.get("id") == new["id"] for e in entries)
    scroll = canonical_scroll(new.get("scroll", ""))
    cite = never_ok if never_ok is not None else new.get("never_ok")
    problem = None
    if str(cite or "").strip():
        if root is None:
            problem = never_ok_problem(cite, scroll)
        else:
            try:
                decisions = (Path(root) / DECISIONS.relative_to(ROOT)).read_text(encoding="utf-8")
            except OSError as exc:
                problem = f"cannot read a note of the source repository under {root} ({exc})"
            else:
                problem = never_ok_problem(cite, scroll, decisions)
        problem = problem or release_problem(new, cite)
    sealed = not reading and (seal or new.get("sealed_on_arrival") or new.get("arrival")) \
        and new.get("state") in (None, "reserved") and not new.get("claims") and not new.get("shares")
    if str(cite or "").strip() and problem is None:
        return dict(row, level="info", never_ok=str(cite).strip(),
                    message=head + f"; lifted for this read by --never-ok: {str(cite).strip()[:200]}")
    if sealed and problem is None:
        return dict(row, level="info", message=head + "; sealed unread on arrival: the test that claims it needs "
                                                      "--never-ok citing Chase's answer")
    if listed and problem is None:
        e = next(e for e in entries if e.get("id") == new["id"])
        if e.get("pooled") and not e.get("draft") and not reading:
            return dict(row, level="info", message=head + "; pooled (sealed, unclaimed): it reads nothing")
        pinned = _grandfathered(root).get(new["id"])
        band = reading and hit["list"] == "NEVER_BAND_0139"   # the 28 Oct band is refused in every state (11 Nov)
        if band and pinned is not None:
            head += "; the 28 Oct never-read band is refused in every state, so a grandfathered entry cannot read it"
        elif pinned is not None and pinned == grandfather_scope_sha(new) == grandfather_scope_sha(e):
            return dict(row, level="info", message=head + "; registered before the 18 Nov 2026 never-list check "
                                                          "(a note of the source repository), kept as frozen")
        elif pinned is not None:
            head += ("; its id is grandfathered but its scope changed since 18 Nov 2026 "
                     "(a note of the source repository pins it), so the exemption does not carry over")
    return dict(row, level="never", message=head + "; refused for every purpose" +
                (f": --never-ok refused ({problem})" if problem else "") +
                ". Only a decision of Chase's that releases this site lifts it: recorded in NEVER_RELEASES "
                "(kit/testsites.py) by a reviewed change, then cited with --never-ok")


def _GIT_ENV():
    """The environment for kit's git reads: replacement objects (git replace) are never followed."""
    return dict(os.environ, GIT_NO_REPLACE_OBJECTS="1")


def _git_time(sha, root=None):
    return GitView(root).commit_time(sha)


REGISTRY_REL = "a note of the source repository"     # the registry as the default branch holds it
FREEZES_REL = "a note of the source repository"         # the freeze records as the default branch holds them


class GitView:
    """Read-only git in this checkout, against the default branch (BASE_REF, read as refs/remotes/BASE_REF so a
    local branch of the same name is never read instead). The method side of the rule trusts only what is committed
    there; tests pass a stand-in with the same methods.

    Times. A committer sets a commit's time, so a commit is dated by the latest committer time among itself and all
    its ancestors (a monotone envelope over the whole graph, 4 Nov 2026). Order. Times alone cannot order a method
    and a read: a foxtrot merge (the default branch merged into a backdated side branch, which is then
    fast-forwarded, an ordinary push) moves the commit that recorded a read off the first-parent line. So a method
    counts as frozen before a read only when its dating commit is an ancestor of the first first-parent commit that
    holds the read and no commit beside it (neither its ancestor nor its descendant) holds the read (read_history).
    This trusts the history itself: a rewritten (force-pushed) default branch needs branch protection to be
    refused."""

    def __init__(self, root=None, base=BASE_REF):
        self.root, self.base = Path(root or ROOT), base
        self.ref = base if base.startswith("refs/") else f"refs/remotes/{base}"
        self._env, self._dag, self._blobs, self._parsed, self._index = None, None, {}, {}, {}
        self._fpl, self._side, self._raw = {}, {}, None

    def _git(self, *args, stdin=None):
        import subprocess
        try:
            r = subprocess.run(["git", *args], cwd=str(self.root), capture_output=True, timeout=120, env=_GIT_ENV(),
                               input=stdin.encode("utf-8") if stdin is not None else None)
        except (OSError, subprocess.SubprocessError):
            return 1, ""
        return r.returncode, r.stdout.decode("utf-8", errors="replace")

    def has_base(self):
        """True when the default branch's ref resolves in this clone."""
        return self._git("rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}")[0] == 0

    def missing_base(self):
        """A sentence naming the default branch when this clone lacks it, else None."""
        if self.has_base():
            return None
        remote, _, branch = self.base.partition("/")
        return (f"the default branch {self.base} is not in this clone (git fetch {remote} {branch or remote}), so "
                "nothing committed there can be read")

    def shallow_problem(self):
        """A sentence when this clone's history is cut off or rewritten in place, else None. A shallow clone (git
        clone --depth, as cloud sessions make) keeps a boundary commit's own committer time, so a backdated commit
        there would date a method early (B1 of the fifth recheck); a grafts file does the same. Replacement objects
        are never read (GIT_NO_REPLACE_OBJECTS). The rule errs strict: a clone git cannot answer for is refused."""
        rc, out = self._git("rev-parse", "--is-shallow-repository")
        if rc or out.strip() not in ("true", "false"):
            return "git cannot say whether this clone is shallow, so its history cannot date anything"
        if out.strip() == "true":
            return ("this clone is shallow (its history is cut off, so a backdated commit at the cut would date a "
                    "method early): run git fetch --unshallow first")
        rc, out = self._git("rev-parse", "--git-path", "info/grafts")
        g = Path(out.strip()) if rc == 0 and out.strip() else None
        if g is not None and not g.is_absolute():
            g = self.root / g
        if g is None or (g.is_file() and g.stat().st_size):
            return "this clone has a git grafts file (info/grafts), which rewrites its history; remove it first"
        return None

    def versions(self, path, parse):
        """[(sha, time, parse(text))] of path at each first-parent change (first_parent_log), each distinct version
        read and parsed once, a few at a time, so a large file's history stays in bounded memory."""
        rows = self.first_parent_log(path)
        blobs = self._batch([f"{s}:{path}" for s, _ in rows], check=True)
        done = {}
        todo = sorted({b for b in blobs if b})
        for i in range(0, len(todo), 8):
            for b, text in zip(todo[i:i + 8], self._batch(todo[i:i + 8])):
                done[b] = parse(text)
        return [(s, t, done[b] if b else parse(None)) for (s, t), b in zip(rows, blobs)]

    def first_holding(self, sha):
        """(sha, time) of the first commit on the base branch's first-parent line that contains commit sha, its
        time the earlier of that commit's own and its envelope's, or None when sha is not on the base branch."""
        full = self.full(sha)
        if not full or not self.is_ancestor(full):
            return None
        if getattr(self, "_fp", None) is None:
            rc, out = self._git("rev-list", "--first-parent", "--reverse", self.ref)
            self._fp = out.split() if rc == 0 else []
        lo, hi = 0, len(self._fp) - 1
        if hi < 0:
            return None
        while lo < hi:                   # containment is monotone along the first-parent line
            mid = (lo + hi) // 2
            if self.is_ancestor(full, self._fp[mid]):
                hi = mid
            else:
                lo = mid + 1
        c = self._fp[lo]
        env, raw = self.envelope().get(c), self.raw_time(c)
        return (c, min(x for x in (env, raw) if x is not None)) if (env or raw) else None

    def raw_time(self, sha):
        """The commit's own committer time if it is reachable from the base branch, else None."""
        if self._raw is None:
            self._raw = {s: t for s, t, _ in self._graph()}
        return self._raw.get(sha) if sha else None

    def full(self, sha):
        rc, out = self._git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
        return out.strip() if rc == 0 and out.strip() else None

    def commit_time(self, sha):
        rc, out = self._git("show", "-s", "--format=%cI", sha)
        return datetime.fromisoformat(out.strip().splitlines()[-1]) if rc == 0 and out.strip() else None

    def is_ancestor(self, sha, of=None):
        """True when sha is an ancestor of (or is) of, by default the base branch."""
        return self._git("merge-base", "--is-ancestor", sha, of or self.ref)[0] == 0

    def show(self, path):
        rc, out = self._git("show", f"{self.ref}:{path}")
        return out if rc == 0 else None

    def tracked(self, rel):
        return self._git("ls-files", "--error-unmatch", "--", str(rel))[0] == 0

    def _graph(self):
        """[(sha, committer time, parents)] of every commit reachable from the base branch, parents first."""
        if self._dag is None:
            rc, out = self._git("log", "--topo-order", "--reverse", "--format=%H %ct %P", self.ref)
            dag = []
            for line in out.splitlines() if rc == 0 else []:
                parts = line.split()
                if len(parts) >= 2 and re.fullmatch(r"[0-9a-f]{40}", parts[0]) and parts[1].lstrip("-").isdigit():
                    dag.append((parts[0], datetime.fromtimestamp(int(parts[1]), timezone.utc), parts[2:]))
            self._dag = dag
        return self._dag

    def envelope(self):
        """{sha: time} for every commit reachable from the base branch: the latest committer time among it and all
        its ancestors, so the times never go back along any line of history."""
        if self._env is None:
            env = {}
            for sha, t, parents in self._graph():
                env[sha] = max([t] + [env[p] for p in parents if p in env])
            self._env = env
        return self._env

    def first_parent_log(self, path, pattern=None):
        """[(sha, time)], oldest first, of the commits on the base branch's first-parent line whose change to path
        (a merge's against its first parent) adds or removes a line matching pattern (git -G), or any change when
        pattern is None. Each time is the envelope's (the latest committer time among the commit and its
        ancestors): a side branch's own dates, and a backdated commit, never date anything early."""
        key = (path, pattern)
        if key in self._fpl:
            return list(self._fpl[key])
        args = ["log", "--first-parent", "--diff-merges=first-parent", "--no-patch", "--reverse", "--format=%H %cI"]
        if pattern:
            args += ["-G", pattern]
        rc, out = self._git(*args, self.ref, "--", path)
        env, rows = self.envelope(), []
        for line in out.splitlines() if rc == 0 else []:
            m = re.fullmatch(r"([0-9a-f]{40}) (\S+)", line.strip())
            if m:
                t = datetime.fromisoformat(m.group(2))
                rows.append((m.group(1), max(t, env.get(m.group(1), t))))
        self._fpl[key] = rows
        return list(rows)

    def show_at(self, sha, path):
        rc, out = self._git("show", f"{sha}:{path}")
        return out if rc == 0 else None

    def _batch(self, names, check=False):
        """git cat-file --batch (or --batch-check) over names (rev:path or blob ids): [text or None] or, with
        check, [blob id or None]."""
        names = list(names)
        if not names:
            return []
        import subprocess
        try:
            r = subprocess.run(["git", "cat-file", "--batch-check" if check else "--batch"], cwd=str(self.root),
                               capture_output=True, timeout=600, env=_GIT_ENV(),
                               input="".join(f"{n}\n" for n in names).encode())
        except (OSError, subprocess.SubprocessError):
            return [None] * len(names)
        data, pos, out = r.stdout, 0, []
        for _ in names:
            nl = data.find(b"\n", pos)
            head = data[pos:nl].split() if nl >= 0 else []
            if len(head) != 3 or head[1] != b"blob":
                out.append(None)
                pos = nl + 1 if nl >= 0 else len(data)
                continue
            if check:
                out.append(head[0].decode())
                pos = nl + 1
                continue
            size = int(head[2])
            out.append(data[nl + 1:nl + 1 + size].decode("utf-8", errors="replace"))
            pos = nl + 1 + size + 1
        return out

    def show_many(self, shas, path):
        """[text or None] of path at each commit, read in one git cat-file --batch."""
        return self._batch([f"{s}:{path}" for s in shas])

    def _spent_at(self, shas, scroll):
        """{sha: the registry's spent entries of the scroll (canonical_scroll) at that commit, [] when it has no
        registry, or BROKEN when its registry cannot be read}. Each distinct version is parsed once."""
        shas = [s for s in shas if (s, scroll) not in self._index]
        need = [s for s in shas if s not in self._blobs]
        for i in range(0, len(need), 2000):
            part = need[i:i + 2000]
            self._blobs.update(zip(part, self._batch([f"{s}:{REGISTRY_REL}" for s in part], check=True)))
        todo = sorted({self._blobs[s] for s in shas if self._blobs[s]} - {b for b, sc in self._parsed if sc == scroll})
        for i in range(0, len(todo), 8):                   # eight versions at a time bound the memory
            for blob, text in zip(todo[i:i + 8], self._batch(todo[i:i + 8])):
                self._parsed[(blob, scroll)] = _spent_of(text, scroll)
        for s in shas:
            b = self._blobs[s]
            self._index[(s, scroll)] = self._parsed[(b, scroll)] if b else []
        return self._index

    def _beside(self, sha):
        """The commits reachable from the base branch that are neither ancestors nor descendants of sha (None when
        git cannot say)."""
        if sha not in self._side:
            rc1, a = self._git("rev-list", self.ref, f"^{sha}")
            rc2, b = self._git("rev-list", "--ancestry-path", f"{sha}..{self.ref}")
            self._side[sha] = None if rc1 or rc2 else set(a.split()) - set(b.split())
        return self._side[sha]

    def read_history(self, e, line, commits=()):
        """What the default branch has recorded of the read of entry e on line (B1 to B3 of the fourth recheck):
        {"ids": every spent entry id of e's scroll that any readable first-parent version held;
        "cap": (sha, time) of the first first-parent commit whose registry holds a spent entry of e's lineage on a
        line meeting line (_lineage: e's scroll and an overlapping site, so a renamed entry, a backfilled spent_by
        or a read moved to line '*' keeps the first spend), or None; "rows": [(entry id, row)] of every spent_by row
        those entries have listed in any first-parent version; "why": a reason the method's dating commits (commits)
        do not come before the read, or None}. A version that cannot be read before the cap leaves no cap, and one
        beside a dating commit counts as holding the read, so the rule errs strict."""
        scroll = canonical_scroll(e.get("scroll", ""))
        fp = self.first_parent_log(REGISTRY_REL)
        idx = self._spent_at([sha for sha, _ in fp], scroll)
        raw = {sha: t for sha, t, _ in self._graph()}
        cap, rows, broken, ids = None, [], False, set()
        for sha, t in fp:
            es = idx[(sha, scroll)]
            if es is BROKEN:
                broken = broken or cap is None
                continue
            ids |= {str(x.get("id")) for x in es}
            members = _lineage(e, line, es)
            if members and cap is None and not broken:
                cap = (sha, min(t, raw.get(sha, t)))
            rows += [(x.get("id"), r) for x in members for r in x.get("spent_by") or [] if isinstance(r, dict)]
        why = None
        if cap is not None:
            for c in commits:
                if c == cap[0] or not self.is_ancestor(c, cap[0]):
                    why = (f"the method's commit {c[:9]} is not an ancestor of {cap[0][:9]}, the first commit on "
                           f"{self.base}'s first-parent line that holds the read")
                    break
                beside = self._beside(c)
                if beside is None:
                    why = f"git cannot list the commits beside the method's commit {c[:9]}"
                    break
                bidx = self._spent_at(sorted(beside), scroll)
                hit = sorted(s for s in beside if bidx[(s, scroll)] is BROKEN or _lineage(e, line, bidx[(s, scroll)]))
                if hit:
                    why = (f"commit {hit[0][:9]} holds the read (or an unreadable registry) and does not contain the "
                           f"method's commit {c[:9]}: a read recorded on a line of history without the method, or "
                           "moved off the first-parent line by a merge, is never dated after it")
                    break
        return {"cap": cap, "rows": rows, "why": why, "ids": ids}


BROKEN = "broken"          # a registry version that cannot be read


def _spent_of(text, scroll):
    """The spent entries of one registry text whose scroll is scroll (canonical_scroll), [] for no text, or BROKEN."""
    if text is None:
        return []
    try:
        es = json.loads(text).get("entries", [])
    except (ValueError, AttributeError):
        return BROKEN
    if not isinstance(es, list):
        return BROKEN
    return [x for x in es if isinstance(x, dict) and x.get("state") == "spent"
            and canonical_scroll(str(x.get("scroll", ""))) == scroll]


def _lineage(e, line, spent_entries):
    """The spent entries (of e's scroll) whose site meets e's (overlap or cannot tell) and whose lines meet line:
    the entries whose reads date e's read on that line, whatever their spent_by says now; and every spent entry with
    e's id, whatever its site and lines (an entry respelled under its own id keeps its first spend, B2 of the fifth
    recheck)."""
    out = []
    for x in spent_entries:
        try:
            if _READ_SCROLL_CATALOG.get() is not None and (e.get("segments") or x.get("segments")):
                # Exact-read mode cannot use mutable name-alias tables to prove
                # historical sites apart. Retain every named candidate on this
                # line conservatively, including the same-ID history always.
                if x.get("id") == e.get("id") or _lines_meet(x.get("lines") or ["*"], [line]):
                    out.append(x)
                continue
            if x.get("id") == e.get("id") or (relation(e, x) != "apart"
                                              and _lines_meet(x.get("lines") or ["*"], [line])):
                out.append(x)
        except (KeyError, TypeError, AttributeError):
            out.append(x)                                   # a malformed old entry counts, so the rule errs strict
    return out


def _load_freezes(freezes=None):
    """The freeze records: `freezes` when given, else a note of the source repository. A missing file raises SitesError
    (review of PR #5152, 18 Nov 2026): with no records no live hold can be seen, so the check must not fail open."""
    if freezes is not None:
        return freezes
    if not FREEZES.is_file():
        raise SitesError(f"{FREEZES} is missing: no live freeze can be seen, so nothing is passed (fail closed)")
    return json.loads(FREEZES.read_text(encoding="utf-8")).get("freezes", [])


def _parse_iso(text):
    """An aware datetime (UTC when no zone) from an ISO date or timestamp that _ISO accepts; SitesError when it is
    not a real date or time (2026-13-45)."""
    try:
        when = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        raise SitesError(f"{text!r} is not a real date or time") from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def resolve_when(text, freezes=None, root=None, git_time=None):
    """When a read was frozen: {"label", "when" (aware datetime), "precise" (False for a date alone), "ids" (the
    freeze id and commit it names)}. text is an ISO timestamp (UTC when no zone), a YYYY-MM-DD date, a freeze id of
    a note of the source repository (its freezing commit's time, else its frozen_on date) or a git commit hash (its commit
    time). For spent_by reads only: a method's freeze goes through resolve_method. Raises SitesError when it cannot
    be resolved."""
    text = str(text or "").strip()
    git_time = git_time or _git_time
    if not text:
        raise SitesError("a freeze time is empty")
    if _ISO.match(text):
        return {"label": text, "when": _parse_iso(text), "precise": len(text) > 10, "ids": {text}}
    for f in _load_freezes(freezes):
        if f.get("id") == text:
            commit = str(f.get("freezing_commit") or "")
            when = git_time(commit, root) if commit else None
            ids = {text} | ({commit} if commit else set()) | ({f["prereg"]} if f.get("prereg") else set())
            if when is not None:
                return {"label": text, "when": when, "precise": True, "ids": ids}
            if f.get("frozen_on"):
                return {"label": text, "when": datetime.strptime(f["frozen_on"], "%Y-%m-%d").replace(
                    tzinfo=timezone.utc), "precise": False, "ids": ids}
            raise SitesError(f"freeze {text}: no commit time or frozen_on date to read")
    if _HEX.match(text.lower()):
        when = git_time(text, root)
        if when is None:
            raise SitesError(f"{text}: not a commit this clone can read")
        ids = {text}
        for f in _load_freezes(freezes):
            if str(f.get("freezing_commit") or "").startswith(text.lower()):
                ids |= {f.get("id"), f.get("freezing_commit")}
        return {"label": text, "when": when, "precise": True, "ids": ids}
    raise SitesError(f"{text!r}: give an ISO timestamp, a freeze id of a note of the source repository or a commit hash")


_METHODS_LINE = re.compile(r"^\s*(?:[-*+]\s+)?\**methods\**\s*:\**\s*(.+)$", re.I | re.M)


def method_name_problem(name):
    """Why a name cannot name a method under test, or None: it needs at least MIN_METHOD_KEY letters and digits
    and must not be a common word (METHOD_STOP), so 'ink' or 'freeze' never matches an unrelated record."""
    key = name_key(name)
    if not key:
        return "--purpose dev needs --method NAME (the method's name, matched against each read's methods)"
    if not _ascii(name):
        return (f"--method {name!r}: use ASCII letters, digits and punctuation only (after NFKC); a look-alike or "
                "invisible character would hide a rerun")
    if len(key) < MIN_METHOD_KEY:
        return (f"--method {name}: a method name needs at least six letters and digits, so it cannot match an "
                "unrelated record")
    if key in METHOD_STOP:
        return f"--method {name}: a common word names no method; use the method's own name"
    return None


def _ascii(text):
    """True when text is ASCII after NFKC (full-width forms fold; Cyrillic look-alikes and zero-width characters do
    not)."""
    return unicodedata.normalize("NFKC", str(text or "")).isascii()


def _methods_ascii(ms):
    """True unless a freeze record's methods list holds a string that is not ASCII after NFKC."""
    return not isinstance(ms, list) or all(_ascii(m) for m in ms if isinstance(m, str))


def _dated(m, now=None):
    """m, unless its time is later than now: then a future-dated commit on the default branch has lifted the
    envelope (every commit after it dates to it), and the method cannot be dated until that time passes."""
    now = now or datetime.now(timezone.utc)
    if m["when"].astimezone(timezone.utc) > now:
        raise SitesError(f"--method-frozen {m['label']}: it dates to {m['when'].isoformat()}, later than now: a "
                         "commit on the default branch carries a future committer date, which dates every later "
                         "commit to it; no dev reuse can be dated until then (ask for the commit to be found)")
    return m


def _freeze_has(f, name):
    """True when a freezes.json record lists the method in its methods field (a list), compared by name_key. No
    other field counts: an id, note, spec or branch that mentions a word names no method."""
    ms = f.get("methods")
    return isinstance(ms, list) and any(isinstance(m, str) and _ascii(m) and name_key(m) == name_key(name) for m in ms)


def prereg_methods(text):
    """The name keys a preregistration lists on its methods lines ('Methods: arm-a, arm-b', also as a list item or
    in bold), comma or semicolon separated."""
    out = set()
    for m in _METHODS_LINE.finditer(str(text or "")):
        out |= {name_key(x.strip(" `*'\"")) for x in re.split(r"[,;]", m.group(1))}
    return {k for k in out if k}


def _present_since(git, path, name, present):
    """(sha, time) of the first-parent commit on the base branch since which present(text of path) has held without
    a break, or None when it does not hold at the last such commit. Every first-parent change to path is read (not
    only those whose diff names the method), so a change elsewhere in the record that breaks it (its id moved, say)
    restarts the clock. name is kept for the callers' symmetry."""
    rows = git.first_parent_log(path)
    many = getattr(git, "show_many", None)
    texts = many([sha for sha, _ in rows], path) if many else [git.show_at(sha, path) for sha, _ in rows]
    since, was = None, False
    for (sha, when), text in zip(rows, texts):
        now = bool(present(text))
        if now and not was:
            since = (sha, when)
        was = now
    return since if was else None


def _record_has(fid, name):
    def present(text):
        try:
            recs = json.loads(text).get("freezes", []) if text else []
        except (ValueError, AttributeError):
            return False
        return any(isinstance(r, dict) and r.get("id") == fid and _freeze_has(r, name) for r in recs)
    return present


def _prereg_of(fs, freezes):
    """{"prereg", "freezes"} for a method dated by the given freezes: their one shared preregistration and every
    freeze of it (id and state), for release_lapsed; empty when they name none or several."""
    preregs = {str(f.get("prereg")).lstrip("./") for f in fs if f.get("prereg")}
    if len(preregs) != 1:
        return {}
    rel = preregs.pop()
    mine = [g for g in freezes if str(g.get("prereg") or "").lstrip("./") == rel]
    return {"prereg": rel, "freezes": [{"id": g.get("id"), "state": g.get("state")} for g in mine]}


def _freeze_ids(fs, freezes):
    """The ids, freezing commits and preregistrations of the given freezes and of every freeze that shares a
    preregistration with one of them: what a read must not name for the method to count as new."""
    preregs = {f.get("prereg") for f in fs if f.get("prereg")}
    group = list(fs) + [g for g in freezes if g.get("prereg") in preregs]
    ids = {x for g in group for x in (g.get("id"), g.get("freezing_commit"), g.get("prereg"))}
    return {str(i) for i in ids if i}


def _cites(f, full):
    c = str(f.get("freezing_commit") or "").lower()
    return len(c) >= 7 and (full.startswith(c) or c.startswith(full))


def resolve_method(text, name, git=None):
    """The method under test, from records committed on the default branch only, each listing the method by name:
    {"label", "name", "when", "precise", "ids", "kind"}. text is
      a freeze id of a note of the source repository whose record lists the method in its methods field (_freeze_has);
      a docs/prereg/ file whose methods line names it (prereg_methods); or
      a commit on the branch, only through freeze records that cite it as their freezing commit and list the method.
    The method is dated by the first-parent commit of the default branch since which that methods entry (or methods
    line) has stood there, never by a record's freezing_commit or a side branch's commit date, so a record added or
    edited after a read, citing an old commit, dates the method to the edit; a preregistration is dated by the later
    of that and its last first-parent change. A bare timestamp is refused, and so is a name shorter than six letters
    and digits or a common word (method_name_problem). ids hold the freeze ids, freezing commits and preregistrations
    behind the record, and every freeze of the same preregistration, for the rerun check."""
    git = git or GitView()
    branch = getattr(git, "base", BASE_REF)
    text, name = str(text or "").strip(), str(name or "").strip()
    why = method_name_problem(name)
    if why:
        raise SitesError(why)
    if not text:
        raise SitesError("--purpose dev needs --method-frozen (a freeze id or a committed docs/prereg/ file that "
                         "lists the method)")
    if _ISO.match(text):
        raise SitesError(f"--method-frozen {text}: a bare timestamp is not trusted; give a freeze id of "
                         "a note of the source repository or a committed docs/prereg/ file that lists the method")
    base = {"label": text, "name": name, "_git": git}
    missing = getattr(git, "missing_base", lambda: None)() or getattr(git, "shallow_problem", lambda: None)()
    if missing:
        raise SitesError(f"--method-frozen {text}: {missing}")
    fpath = FREEZES_REL
    raw = git.show(fpath)
    try:
        freezes = json.loads(raw).get("freezes", []) if raw else []
    except ValueError:
        freezes = []
    freezes = [f for f in freezes if isinstance(f, dict)]
    for f in freezes:
        if f.get("id") == text:
            if not _methods_ascii(f.get("methods")):
                raise SitesError(f"--method-frozen {text}: its freezes.json record lists a method name that is not "
                                 "ASCII after NFKC (a look-alike letter would hide a rerun); fix the record")
            if not _freeze_has(f, name):
                raise SitesError(f"--method-frozen {text}: its freezes.json record does not list the method {name} "
                                 "in its methods field, so it cannot date it")
            since = _present_since(git, fpath, name, _record_has(text, name))
            if since is None:
                raise SitesError(f"freeze {text}: no first-parent commit on {branch} shows its methods entry for "
                                 f"{name}")
            return _dated(dict(base, when=since[1], precise=True, ids=_freeze_ids([f], freezes) | {since[0]},
                               kind="freeze", commits=[since[0]], **_prereg_of([f], freezes)))
    if "/" in text or text.endswith(".md"):
        rel = text.lstrip("./")
        if not rel.startswith("docs/prereg/") or ".." in Path(rel).parts:
            raise SitesError(f"--method-frozen {text}: a path must be a docs/prereg/ file")
        body = git.show(rel)
        if body is None:
            raise SitesError(f"--method-frozen {text}: not committed on the default branch ({branch})")
        if not _ascii("\n".join(m.group(1) for m in _METHODS_LINE.finditer(body))):
            raise SitesError(f"--method-frozen {text}: its methods line holds a name that is not ASCII after NFKC (a "
                             "look-alike letter would hide a rerun); fix the file")
        if name_key(name) not in prereg_methods(body):
            raise SitesError(f"--method-frozen {text}: the file has no methods line naming {name} (write "
                             "'Methods: NAME' in it)")
        since = _present_since(git, rel, name, lambda t: name_key(name) in prereg_methods(t))
        changes = git.first_parent_log(rel)
        if since is None or not changes:
            raise SitesError(f"--method-frozen {text}: no first-parent commit on {branch} shows its methods line")
        when = max(since[1], changes[-1][1])
        mine = [f for f in freezes if f.get("prereg") == rel]
        return _dated(dict(base, when=when, precise=True,
                           ids={rel, since[0], changes[-1][0]} | _freeze_ids(mine, freezes), kind="prereg",
                           commits=sorted({since[0], changes[-1][0]}), prereg=rel,
                           freezes=[{"id": f.get("id"), "state": f.get("state")} for f in mine]))
    if _HEX.match(text.lower()):
        full = git.full(text)
        if full is None:
            raise SitesError(f"--method-frozen {text}: not a commit this clone can read")
        if not git.is_ancestor(full):
            raise SitesError(f"--method-frozen {text}: not a commit on the default branch ({branch})")
        cites = [f for f in freezes if _cites(f, full.lower()) and _freeze_has(f, name)]
        if any(not _methods_ascii(f.get("methods")) for f in freezes if _cites(f, full.lower())):
            raise SitesError(f"--method-frozen {text}: a freezes.json record citing it lists a method name that is "
                             "not ASCII after NFKC (a look-alike letter would hide a rerun); fix the record")
        dated = [(f, _present_since(git, fpath, name, _record_has(f.get("id"), name))) for f in cites]
        dated = [(f, d) for f, d in dated if d is not None]
        if not dated:
            raise SitesError(f"--method-frozen {text}: a bare commit counts only through a freeze record of "
                             f"a note of the source repository that cites it as its freezing commit and lists the method "
                             f"{name}; none does")
        when = max(d[1] for _, d in dated)             # the latest, so the rule errs strict
        return _dated(dict(base, when=when, precise=True,
                           ids={text, full} | _freeze_ids([f for f, _ in dated], freezes) | {d[0] for _, d in dated},
                           kind="commit", commits=sorted({d[0] for _, d in dated}),
                           **_prereg_of([f for f, _ in dated], freezes)))
    raise SitesError(f"--method-frozen {text!r}: give a freeze id of a note of the source repository or a committed "
                     "docs/prereg/ file that lists the method")


def frozen_before(a, b):
    """True when time a is surely earlier than time b. With a date alone on either side, a must fall on an earlier
    day: a same-day pair counts as not before, so the rule errs strict."""
    if a["precise"] and b["precise"]:
        return a["when"] < b["when"]
    return a["when"].astimezone(timezone.utc).date() < b["when"].astimezone(timezone.utc).date()


def check_spent_by(e):
    """Problems with an entry's spent_by list: plain sentences. Each read needs a valid line, frozen_at (an ISO date
    or timestamp) or freeze (a freeze id), and methods: the non-empty list of the methods read there."""
    sb, eid = e.get("spent_by"), e.get("id")
    if sb is None:
        return []
    if e.get("state") != "spent":
        return [f"{eid}: spent_by belongs on a spent entry"]
    if not isinstance(sb, list) or not sb:
        return [f"{eid}: spent_by must be a non-empty list of reads"]
    problems = []
    for i, r in enumerate(sb):
        if not isinstance(r, dict):
            problems.append(f"{eid}: spent_by[{i}] must be an object")
            continue
        if r.get("line") not in ts.LINES:
            problems.append(f"{eid}: spent_by[{i}] needs a line from {ts.LINES}")
        if not any(str(r.get(k) or "").strip() for k in ("frozen_at", "freeze")):
            problems.append(f"{eid}: spent_by[{i}] needs frozen_at (ISO timestamp) or freeze (a freeze id)")
        if r.get("frozen_at") and not _ISO.match(str(r["frozen_at"])):
            problems.append(f"{eid}: spent_by[{i}] frozen_at must be an ISO date or timestamp")
        elif r.get("frozen_at"):
            try:
                _parse_iso(r["frozen_at"])
            except SitesError:
                problems.append(f"{eid}: spent_by[{i}] frozen_at {r['frozen_at']!r} is not a real date or time")
        ms = r.get("methods")
        if not (isinstance(ms, list) and ms and all(isinstance(x, str) and name_key(x) for x in ms)):
            problems.append(f"{eid}: spent_by[{i}] needs methods, the non-empty list of the methods read there")
        elif not all(_ascii(x) for x in ms):
            problems.append(f"{eid}: spent_by[{i}] methods must be ASCII after NFKC (a look-alike letter would "
                            "hide a rerun)")
        extra = set(r) - SPENT_BY_KEYS
        if extra:
            problems.append(f"{eid}: spent_by[{i}] has unknown keys {sorted(extra)}")
    return problems


def _live_hold(e, freezes):
    """Why an entry is held by a live freeze (its preregistration has a live freeze, or it records a rerun freeze
    not yet spent), or None."""
    fz = _load_freezes(freezes)
    live = {f.get("prereg") for f in fz if f.get("state") == "live" and f.get("prereg")}
    if str(e.get("source", "")).split(" ")[0] in live:
        return "its preregistration has a live freeze"
    if any(str(c).split(" ")[0] in live for c in e.get("co_sources") or []):
        return "a co-source preregistration has a live freeze"
    if e.get("rerun_freeze") and {f.get("id"): f.get("state") for f in fz}.get(e["rerun_freeze"]) != "spent":
        return f"its rerun freeze {e['rerun_freeze']} is not spent"
    return None


def _read_ids(r, freezes):
    """What a read names, without git: its frozen_at and freeze, and that freeze's commit and preregistration."""
    ids = {str(r[k]) for k in ("frozen_at", "freeze") if str(r.get(k) or "").strip()}
    for f in _load_freezes(freezes):
        if r.get("freeze") and f.get("id") == r["freeze"]:
            ids |= {str(x) for x in (f.get("freezing_commit"), f.get("prereg")) if x}
    return ids


def _slim_freezes(text):
    """The records of one a note of the source repository text, cut to the fields that date or name a read: [] for no
    text, BROKEN when it cannot be read."""
    if text is None:
        return []
    try:
        fs = json.loads(text).get("freezes", [])
    except (ValueError, AttributeError):
        return BROKEN
    if not isinstance(fs, list):
        return BROKEN
    keep = ("id", "freezing_commit", "frozen_on", "prereg", "methods")
    return [{k: f.get(k) for k in keep} for f in fs if isinstance(f, dict)]


def _committed_freezes(git):
    """[(sha, time, records)] of every first-parent version of a note of the source repository on the default branch,
    oldest first (_slim_freezes), read once per git view."""
    got = getattr(git, "_kit_freezes", None)
    if got is None:
        fn = getattr(git, "versions", None)
        if fn:
            got = fn(FREEZES_REL, _slim_freezes)
        else:
            got = [(sha, t, _slim_freezes(git.show_at(sha, FREEZES_REL))) for sha, t in git.first_parent_log(FREEZES_REL)]
        try:
            git._kit_freezes = got
        except AttributeError:
            pass
    return got


def _commit_when(sha, git, root, git_time):
    """A commit's committer time: through git_time when given (tests), else the git view, else None."""
    if git_time is not None:
        return git_time(sha, root)
    try:
        return git.commit_time(sha)
    except (KeyError, AttributeError, ValueError, IndexError, TypeError):
        return None


def _read_when(text, freezes, root, git_time, git):
    """When a read's frozen_at or freeze (text) was frozen, from the default branch (B3 and B4 of the fifth recheck):
    {"label", "when", "precise", "ids", "methods"}. An ISO time is itself. A freeze id must be recorded in
    a note of the source repository on the default branch; it is dated by the earliest, over every first-parent version
    of its record, of its freezing commit's time (else its frozen_on date) and the time of the commit that holds
    that version, so neither an uncommitted edit nor a forward-dated freezing commit moves it later; a working-tree
    record can only add an earlier time. A commit hash is its commit time, or the earliest of the records citing it.
    ids hold the freeze ids, freezing commits and preregistrations; methods every methods entry those records (and
    the records sharing their preregistration) have listed, for the rerun check. Raises SitesError when it cannot be
    dated."""
    text = str(text or "").strip()
    if not text:
        raise SitesError("a freeze time is empty")
    if _ISO.match(text):
        return {"label": text, "when": _parse_iso(text), "precise": len(text) > 10, "ids": {text}, "methods": set()}
    branch = getattr(git, "base", BASE_REF)
    vers = _committed_freezes(git)
    if any(recs is BROKEN for _, _, recs in vers):
        raise SitesError(f"a version of {FREEZES_REL} on {branch} cannot be read, so no read's freeze can be dated")
    hexy = bool(_HEX.match(text.lower()))

    def names(f):
        return f.get("id") == text or (hexy and _cites(f, text.lower()))

    raw = getattr(git, "raw_time", lambda sha: None)
    committed = [(f, sha, t) for sha, t, recs in vers for f in recs if names(f)]
    wt = [f for f in _load_freezes(freezes) if isinstance(f, dict) and names(f)]
    cands = []

    def of_record(f):
        c = str(f.get("freezing_commit") or "")
        w = _commit_when(c, git, root, git_time) if c else None
        if w is not None:
            cands.append({"label": text, "when": w, "precise": True})
        elif f.get("frozen_on"):
            try:
                d = datetime.strptime(str(f["frozen_on"]), "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                return
            cands.append({"label": text, "when": d, "precise": False})

    for f, sha, t in committed:
        of_record(f)
        r = raw(sha)
        cands.append({"label": f"{text} (recorded in {sha[:9]})", "when": min(t, r) if r else t, "precise": True})
    for f in wt:
        of_record(f)
    held = getattr(git, "first_holding", lambda sha: None)(text) if hexy else None
    if held is not None:                 # a commit on the default branch: no later than the first commit holding it
        w = _commit_when(text, git, root, git_time)
        cands += [{"label": text, "when": w, "precise": True}] if w is not None else []
        cands.append({"label": f"{text} (on {branch} by {held[0][:9]})", "when": held[1], "precise": True})
    if not committed and held is None:
        raise SitesError(f"freeze {text} is not recorded in {FREEZES_REL} on {branch}" + (
            ", nor a commit on its first-parent history" if hexy else "") + ", so it cannot date a read")
    if not cands:
        raise SitesError(f"freeze {text}: no commit time or frozen_on date to read")
    recs = [f for f, _, _ in committed] + wt
    preregs = {f.get("prereg") for f in recs if f.get("prereg")}
    group = recs + [f for _, _, rs in vers for f in rs if f.get("prereg") in preregs] + \
        [f for f in _load_freezes(freezes) if isinstance(f, dict) and f.get("prereg") in preregs]
    ids = {text} | {str(x) for f in group for x in (f.get("id"), f.get("freezing_commit"), f.get("prereg")) if x}
    methods = {m for f in group if isinstance(f.get("methods"), list) for m in f["methods"] if isinstance(m, str)}
    t = min(cands, key=lambda x: (x["when"].astimezone(timezone.utc), x["precise"]))
    return dict(t, ids=ids, methods=methods)


def _read_time(r, freezes, root, git_time, cap=None, now=None, past=(), git=None):
    """When a read was frozen: the earliest of its frozen_at, its freeze's time (both must resolve, _read_when),
    cap (the first first-parent commit of the default branch that held a spent entry of its lineage,
    GitView.read_history) and the times of the committed rows past (every version of the read the default branch has
    held), so the rule errs strict; at a tie a date alone wins. A frozen_at or freeze later than now is refused: a read
    cannot be frozen in the future. A committed row whose time cannot be read is refused, not skipped (the fifth
    recheck): it may be the read's first date. Returns the time with ids and methods, everything the read names."""
    times = [_read_when(r[k], freezes, root, git_time, git) for k in ("frozen_at", "freeze")
             if str(r.get(k) or "").strip()]
    if not times:
        raise SitesError("the read has neither frozen_at nor freeze")
    now = now or datetime.now(timezone.utc)
    for x in times:
        if x["when"].astimezone(timezone.utc) > now:
            raise SitesError(f"its time {x['label']} is later than now, so it cannot date a read")
    for p in past:
        for k in ("frozen_at", "freeze"):
            if str(p.get(k) or "").strip():
                try:
                    x = _read_when(p[k], freezes, root, git_time, git)
                except SitesError as exc:
                    raise SitesError(f"a committed version of the read has {k} {p[k]}, which cannot be dated "
                                     f"({exc})") from None
                times.append(dict(x, label=f"{x['label']} (as committed earlier)"))
    ids = set().union(*(x["ids"] for x in times))
    methods = set().union(*(x["methods"] for x in times))
    if cap is not None:
        times.append({"label": f"first recorded in {cap[0][:9]}", "when": cap[1], "precise": True})
    t = min(times, key=lambda x: (x["when"].astimezone(timezone.utc), x["precise"]))
    return dict(t, ids=ids, methods=methods)


def _read_history(git, e, r, method):
    """GitView.read_history for read r of entry e, or None when the git view cannot say (then the site stays
    spent)."""
    fn = getattr(git, "read_history", None)
    return fn(e, r.get("line"), tuple(method.get("commits") or ())) if fn else None


def reuse_status(new, e, method, freezes=None, root=None, git_time=None, entries=None, git=None, now=None):
    """Whether a spent entry may be reused by a dev test of method (resolve_method's dict): (ok, reason, reads). ok
    only when the entry is spent, not draft or pooled, records a valid spent_by (check_spent_by finds nothing),
    neither it nor the new site is on the never list, no live freeze holds it, every shared line has a recorded
    read, the method was frozen before every read on those lines, and the method is none of the methods those reads
    list and none of their freezes (that is a rerun, which the 29 Oct rule governs, never a reuse). reads lists the
    reads on the shared lines, for the disclosure."""
    if e.get("state") != "spent":
        return False, f"{e['id']} is {e.get('state')}, not spent: only a spent site can be reused", []
    if e.get("draft") or e.get("pooled"):
        return False, f"{e['id']} is marked {'draft' if e.get('draft') else 'pooled'}: it is never reused", []
    if method is None or not name_key(method.get("name")):
        return False, "no named method freeze given (--method NAME --method-frozen REF): a dev reuse needs both", []
    for s in (new, e):
        why = never_reason(s, entries, method if s is new else None)
        if why:
            return False, why, []
    bad = check_spent_by(e)
    if bad:
        return False, f"{e['id']} has a malformed spent_by ({'; '.join(bad)}), so it stays spent", []
    hold = _live_hold(e, freezes)
    if hold:
        return False, f"{e['id']} is held: {hold}", []
    sb = e.get("spent_by")
    if not sb:
        return False, f"{e['id']} records no spent_by (a legacy or '*' entry stays spent for every method)", []
    nl, el = set(new.get("lines") or ["*"]), set(e.get("lines") or ["*"])
    if "*" in nl and "*" in el:
        shared = {"*"}
    elif "*" in nl:
        shared = el
    elif "*" in el:
        shared = nl
    else:
        shared = nl & el
    reads = [r for r in sb if r["line"] == "*" or r["line"] in shared or "*" in shared]
    for line in sorted(shared):
        if not any(r["line"] in (line, "*") for r in reads):
            return False, f"{e['id']} records no read on the {line} line, so it stays spent there", []
    git = git or method.get("_git") or GitView(root)
    cut = getattr(git, "shallow_problem", lambda: None)()
    if cut:
        return False, f"{e['id']}: {cut}, so the site stays spent", []
    if not method.get("commits"):
        return False, "the method names no dating commit on the default branch, so it cannot be ordered", []
    mine = {name_key(method["name"])} | {name_key(i) for i in method.get("ids") or ()} | {name_key(method["label"])}
    words = [method["name"], method["label"]] + sorted(str(i) for i in method.get("ids") or ())
    words += [Path(str(i)).stem for i in method.get("ids") or () if str(i).endswith(".md")
              and len(name_key(Path(str(i)).stem)) >= MIN_METHOD_KEY and name_key(Path(str(i)).stem) not in METHOD_STOP]
    mine_all = {m for x in sb for m in x["methods"]}
    working = {x.get("id") for x in (ts.load_reserved() if entries is None else entries)
               if isinstance(x, dict) and x.get("state") == "spent"}
    for r in reads:
        hist = _read_history(git, e, r, method)
        cap = hist["cap"] if hist else None
        past_all = hist["rows"] if hist else []
        gone = sorted(i for i in (hist or {}).get("ids") or () if i not in working)
        if gone:
            return False, (f"{e['id']}: the default branch has recorded {', '.join(gone)} as spent on this scroll, "
                           "and the working registry no longer holds it as spent (a spent entry is never removed "
                           "or renamed), so the site stays spent"), []
        past = [p for _, p in past_all if _lines_meet([str(p.get("line") or "*")], [r["line"]])]
        try:
            t = _read_time(r, freezes, root, git_time, cap, now, past, git)
        except SitesError as exc:
            t = None
            why = exc
        listed = list(r["methods"]) + [m for p in past for m in (p.get("methods") or []) if isinstance(m, str)]
        listed += sorted(t["methods"]) if t else []
        theirs = {name_key(x) for x in listed} | {name_key(i) for i in _read_ids(r, freezes)}
        for p in past:
            theirs |= {name_key(i) for i in _read_ids(p, freezes)}
        if t is not None:
            theirs |= {name_key(i) for i in t["ids"]}
        if _names_meet(mine, theirs) or any(_names_any(x, words) for x in listed):
            return False, (f"{e['id']} was read by this method ({method['name']}; read lists "
                           f"{', '.join(sorted(set(listed)))}, as committed or now, with its freeze records): a "
                           "rerun follows the 29 Oct 2026 rerun rule, and a FAIL is never rerun on the same sites"), []
        kept = {name_key(m) for m in mine_all}
        dropped = sorted({m for i, p in past_all if i == e.get("id") for m in (p.get("methods") or [])
                          if isinstance(m, str) and name_key(m) not in kept})
        if dropped:
            return False, (f"{e['id']}: the default branch's record of its reads lists {', '.join(dropped)}, which "
                           "its spent_by no longer lists, so the site stays spent"), []
        if t is None:
            return False, f"{e['id']}: cannot date a read ({why}), so the site stays spent", []
        if cap is None:
            return False, (f"{e['id']}: its read on the {r['line']} line is not recorded on the default branch "
                           f"({getattr(git, 'base', BASE_REF)}: no first-parent version of kit/data/"
                           "train-reserved.json holds this site spent on that line), so the site stays spent: commit "
                           "and merge the read first"), []
        if not frozen_before(method, t):
            return False, (f"the method was frozen at {method['label']}, not before the read of "
                           + " ".join(str(r[k]) for k in ("freeze", "frozen_at") if r.get(k))
                           + f" on the {r['line']} line (dated {t['label']}): the site stays spent for it"), []
        if hist.get("why"):
            return False, f"{e['id']}: {hist['why']}, so the site stays spent", []
    return True, "", reads


def _show_read(r):
    return (f"{r['line']} " + " ".join(str(r[k]) for k in ("freeze", "frozen_at") if r.get(k))
            + (f" (methods {', '.join(r.get('methods') or [])})" if r.get("methods") else ""))


def site_key(site):
    """What a reuse log row is keyed on besides the entry: the scroll, the segments or the region, and the lines."""
    where = show_region(site["region"]) if site.get("region") else \
        ",".join(sorted(ts.norm(s) for s in site.get("segments") or ["*"]))
    return [canonical_scroll(site.get("scroll", "")), where, sorted(site.get("lines") or ["*"])]


def load_reuse_log(path=None):
    """The rows of the reuse log, kit/data/site-reuse.jsonl; SitesError naming the line when one is not a JSON
    object."""
    p = Path(path) if path else REUSE_LOG
    if not p.is_file():
        return []
    rows = []
    for i, x in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not x.strip():
            continue
        try:
            r = json.loads(x)
        except ValueError as exc:
            raise SitesError(f"{p}: line {i} is not JSON ({exc}); fix the reuse log by hand") from None
        if not isinstance(r, dict):
            raise SitesError(f"{p}: line {i} is not a JSON object; fix the reuse log by hand")
        rows.append(r)
    return rows


def reuse_logged(rows, entry_id, method, site):
    """True when the reuse log records a dev reuse of this entry, by this method (name compared without case or
    punctuation, and the same freeze label), on these sites and lines (site_key)."""
    key = site_key(site)
    return any(r.get("entry") == entry_id and r.get("purpose") == "dev" and r.get("method_frozen") == method["label"]
               and name_key(r.get("method")) == name_key(method.get("name")) and r.get("site_key") == key
               for r in rows)


DISCLOSURE_DIRS = ("docs/prereg/", "docs/logs/")


def disclosure_problems(source, entry_ids, method_name=None, root=None, git=None):
    """What --log-reuse needs: a file under docs/prereg/ or docs/logs/ (the preregistration or record of the dev
    test, never the registry or the reuse log), committed on the default branch (not merely staged or on a working
    branch), whose text there names every reused entry by id, as a whole word, and the method (_names_word), so each
    earlier read is disclosed where the test is written down. With no entry ids it checks the path and the method
    alone."""
    root = Path(root) if root is not None else ROOT
    git = git or GitView(root)
    if not str(source or "").strip():
        return ["--log-reuse needs the record of the dev test"]
    p = Path(source)
    p = (p if p.is_absolute() else root / p).resolve()
    try:
        rel = p.relative_to(root.resolve()).as_posix()
    except ValueError:
        return [f"--log-reuse {source}: not inside this repository"]
    if not rel.startswith(DISCLOSURE_DIRS) or p.name in (REGISTRY.name, REUSE_LOG.name):
        return [f"--log-reuse {source}: the record must be a file under docs/prereg/ or docs/logs/ (not the registry "
                "or the reuse log)"]
    missing = getattr(git, "missing_base", lambda: None)()
    if missing:
        return [f"--log-reuse {source}: {missing}"]
    text = git.show(rel)
    if text is None:
        return [f"--log-reuse {source}: not committed on the default branch ({getattr(git, 'base', BASE_REF)}); "
                "commit and merge the record first"]
    problems = []
    missing = [x for x in entry_ids
               if not re.search(r"(?<![A-Za-z0-9_-])" + re.escape(x) + r"(?![A-Za-z0-9_-])", text)]
    if missing:
        problems.append(f"{source} does not name {', '.join(missing)}: disclose every reused entry and its reads there")
    if method_name is not None and not _names_word(text, method_name):
        problems.append(f"{source} does not name the method {method_name}")
    return problems


def reuse_rows(findings, site, method, source, now=None):
    """One reuse log row per reusable finding (not written)."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [{"logged_at": stamp, "purpose": "dev", "label": "dev, reused", "entry": f["entry"],
             "site_key": site_key(site), "method": method["name"], "method_frozen": method["label"],
             "method_kind": method.get("kind"), "reads": len(f["reads"]),
             "read_list": [_show_read(r) for r in f["reads"]], "source": source}
            for f in findings if f.get("reusable")]


def _write_atomic(path, data):
    """Write text or bytes to path through a temporary file in its folder and a rename, so a reader never sees half
    of it and a failure leaves the old file whole."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data.encode("utf-8") if isinstance(data, str) else data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def log_reuse(rows, path=None):
    """Add rows (reuse_rows) to the reuse log, kit/data/site-reuse.jsonl, in one atomic write; returns them."""
    p = Path(path) if path else REUSE_LOG
    if rows:
        old = p.read_text(encoding="utf-8") if p.is_file() else ""
        if old and not old.endswith("\n"):
            old += "\n"
        _write_atomic(p, old + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return rows


DEV_NOTE = ("dev, reused: these results count as development; they cannot decide anything alone, every arm is "
            "reported, a winning arm confirms on data nobody has read before any comparative claim, and a "
            "comparator that saw the site is flagged and supports no beats or generalizes claim")


def decoy_problems(doc):
    """Why a decoy list cannot back a decoy re-read (plain sentences; empty when it can)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("screens"), dict) or not doc["screens"]:
        return ["the decoy list needs a 'screens' map of screen name to its places and decoys"]
    out = []
    for name, sc in doc["screens"].items():
        places = {str(p.get("tile")) for p in (sc.get("places") or []) if isinstance(p, dict)}
        twins = {str(p.get("twin")) for p in (sc.get("places") or []) if isinstance(p, dict) and p.get("twin")}
        dec = [str(d.get("tile")) for d in (sc.get("decoys") or []) if isinstance(d, dict) and d.get("tile")]
        if not places:
            out.append(f"screen {name}: no place tile named")
        if len(set(dec)) != len(dec):
            out.append(f"screen {name}: a decoy is listed twice")
        if set(dec) & (places | twins):
            out.append(f"screen {name}: a place tile or its twin face is listed as a decoy")
        if len(set(dec)) < MIN_DECOYS:
            out.append(f"screen {name}: {len(set(dec))} decoys, the rule needs at least {MIN_DECOYS}")
    return out


def load_decoys(path):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SitesError(f"cannot read the decoy list {path}: {exc}") from None
    scrolls = sorted({canonical_scroll(str(x.get("scroll"))) for sc in ((doc.get("screens") or {}).values()
                                                                        if isinstance(doc, dict) else [])
                      for x in (sc.get("places") or []) + (sc.get("decoys") or [])
                      if isinstance(x, dict) and x.get("scroll")})
    return {"path": str(path), "doc": doc, "problems": decoy_problems(doc), "scrolls": scrolls,
            "n": {k: len(v.get("decoys") or []) for k, v in (doc.get("screens") or {}).items()}
            if isinstance(doc, dict) and isinstance(doc.get("screens"), dict) else {}}


def check(new, entries=None, margin=0, purpose="claim", method=None, reuse_log=None, freezes=None, root=None,
          git_time=None, git=None, now=None, decoys=None, never_ok=None, seal=False):
    """Legacy region check; exact-read evidence is accepted only by check_read_manifest. A never-list hit is a
    "never" row (never_finding) for every purpose."""
    return _check(new, entries, margin, purpose, method, reuse_log, freezes, root,
                  git_time, git, now, decoys, never_ok=never_ok, seal=seal)


def _check(new, entries=None, margin=0, purpose="claim", method=None, reuse_log=None, freezes=None, root=None,
           git_time=None, git=None, now=None, decoys=None, point_context=None, never_ok=None, seal=False):
    """Findings for a new site against the registry: [{level: clash|disclose|shared|claimed|warning|info, entry,
    relation, message}]. purpose "claim" (the default) is the rule of 27 Oct: every overlap of a reserved or spent
    site on a shared line clashes. purpose "dev" with a named method freeze (resolve_method's dict) turns a clash with a
    spent site into "disclose" when reuse_status allows it and the reuse log (reuse_log rows) records the reuse; a
    clash that only lacks the log row carries "reusable": True and its reads, for reuse_rows."""
    if purpose not in PURPOSES:
        raise SitesError(f"purpose must be one of {PURPOSES}")
    entries = ts.load_reserved() if entries is None else entries
    scroll = new["scroll"] if point_context is not None else canonical_scroll(new["scroll"])
    out = []
    if margin < 0:
        raise SitesError(f"--margin must not be negative (got {margin}): it would shrink the boxes")
    read, extra = new, []
    # 18 Nov 2026: the never list binds every purpose, not only a dev reuse; its row goes last
    nv = never_finding(new, entries, never_ok, seal, method=method if purpose == "dev" else None,
                       root=root) if point_context is None else None
    if scroll == "pherc0139":
        # 11 Nov 2026 (the claim gap of review 2 of PR #3813): a window an entry holds could be reserved again under
        # a spelling the name match cannot read (segw035, pherc0139w035v2, a Cyrillic w). So a new site's names must
        # be ASCII after NFKC, and every window _reason_0139 reads in a name is checked beside the name itself, for
        # every purpose. An entry already in the registry (its id is there) is rechecked as it always was.
        listed = new.get("id") is not None and any(e.get("id") == new["id"] for e in entries)
        if not listed:
            problems = name_problems(new)
            if problems:
                raise SitesError("; ".join(problems))
            segs = [x for x in new.get("segments") or [] if x != "*"]
            extra = sorted({w for x in segs for w in windows_0139(x, entries)})
            if extra:
                read = dict(new, segments=list(new.get("segments") or []) + extra)
    for e in entries:
        # an entry is never checked against itself (re-checking an existing entry by id); add() refuses an id that
        # any reserved entry already has, AutoPipeline ones included, so a reused id cannot hide a site
        entry_scroll = e.get("scroll") if point_context is not None else canonical_scroll(e.get("scroll", ""))
        if entry_scroll != scroll or e.get("id") == new.get("id"):
            continue
        # 13 Nov 2026: a reserved site keeps its declared buffer whatever --margin says (Chase, 28 Oct 2026: point
        # lists with a 150 voxel buffer); the W2L closure Draft (PR 4214) planned reads inside one by an agent ruling.
        em = max(margin, entry_buffer(e), point_context["margins"].get(e["id"], 0) if point_context else 0)
        # Exact-read callers have no segment/name claim. Name expansion cannot
        # add a shared name, and must not consult mutable alias source files.
        rel = relation(read, e, em, wide=point_context is None)
        if point_context is not None:
            if e["id"] in point_context["points"]:
                out.append(point_context["points"][e["id"]])
                continue
            rel = max([rel] + [relation(f, e, em, wide=False) for f in point_context["footprints"]], key=RANK.get)
            if (rel in ("unknown", "unknown-frame") or e.get("extent_partial")
                    or any(b.get("frame") != read["region"]["frame"] for b in [e.get("region"), *boxes_of(e)] if b)
                    or (e["state"] == "no-train" and rel != "apart")):
                out.append(dict(level="clash", entry=e["id"], relation=rel,
                                message="exact-read mode retains unresolved or no-train protection"))
                continue
        if rel == "apart":
            continue
        where = show_region(e["region"]) if e.get("region") else "segments " + ", ".join(e.get("segments") or ["*"])
        if boxes_of(e):
            where += (", physical extent " + show_boxes(boxes_of(e))
                      + (" (partial)" if e.get("extent_partial") else ""))
        text = f"{e['id']} ({e['state']}, lines {', '.join(e['lines'])}, {where}; {e['source']})"
        if extra and relation(new, e, em) != rel:       # met only through a window read inside a name
            text += f", through {', '.join(extra)} read in the site's names"
        if rel == "overlap" and _relation_names(read, e, margin, wide=point_context is None) != "overlap":
            src = str(e.get("extent_source") or new.get("extent_source") or "no source").split()[0]
            text += f", through its physical extent ({src})"
        frames = ("the site's box and the entry's physical extent are in different frames ("
                  + ", ".join(sorted({b["frame"] for b in [read.get("region"), e.get("region"), *boxes_of(read),
                                                           *boxes_of(e)] if b})) + ")")
        if e["state"] == "no-train":
            out.append({"level": "info", "entry": e["id"], "relation": rel,
                        "message": f"{rel} with {text}: no-train data may be scored"})
        elif rel == "unknown":
            out.append({"level": "warning" if _lines_meet(new["lines"], e["lines"]) else "info", "entry": e["id"],
                        "relation": rel, "message": f"cannot compare with {text}: different frames, or a region "
                                                    "against segments; check by hand"})
        elif rel == "unknown-frame" and not (e["state"] == "reserved" and _lines_meet(new["lines"], e["lines"])):
            out.append({"level": "warning" if _lines_meet(new["lines"], e["lines"]) else "info", "entry": e["id"],
                        "relation": rel, "message": f"cannot compare with {text}: {frames}; check by hand"})
        elif _lines_meet(new["lines"], e["lines"]) and e.get("pooled") and e["id"] in (new.get("claims") or []):
            out.append({"level": "claimed", "entry": e["id"], "relation": rel,
                        "message": f"claims pooled {text}"})
        elif _lines_meet(new["lines"], e["lines"]) and _shared(new, e):
            out.append({"level": "shared", "entry": e["id"], "relation": rel,
                        "message": f"shares {text} by name: {_shared(new, e)}"})
        elif (purpose == "dev" and e["state"] == "reserved" and method
              and release_covers(new, e, method, entries)):
            r = release_covers(new, e, method, entries)
            out.append({"level": "disclose", "entry": e["id"], "relation": rel, "released": r,
                        "message": f"released for {method.get('name')} on lines {', '.join(r.get('lines') or [])}, "
                                   f"windows {', '.join(r.get('windows') or [])}, from {text}: {r.get('decision')}; "
                                   "mark the windows spent for those lines after the read"})
        elif _lines_meet(new["lines"], e["lines"]):
            why = "a spent test stays spent" if e["state"] == "spent" else "another test holds it"
            row = {"level": "clash", "entry": e["id"], "relation": rel, "message": f"overlaps {text}: {why}"}
            if rel == "unknown-frame":      # only a reserved entry reaches here (13 Nov 2026)
                row["message"] = (f"cannot compare with reserved {text}: {frames}; an unknown never passes for a "
                                  "reserved set: give the site's box in the extent's frame, or ask the entry's owner")
            if purpose == "decoy" and e["state"] == "spent":
                if decoys is None:
                    row["message"] += "; no decoy re-read: --purpose decoy needs --decoys FILE"
                elif decoys["problems"]:
                    row["message"] += "; no decoy re-read: " + "; ".join(decoys["problems"])
                elif scroll not in decoys.get("scrolls", []):
                    row["message"] += f"; no decoy re-read: the decoy list names no place or decoy on {scroll}"
                else:
                    row = {"level": "disclose", "entry": e["id"], "relation": rel, "decoys": decoys["n"],
                           "message": f"reuses {text} as a decoy re-read (7 Nov 2026 rule): "
                                      + ", ".join(f"{k} {v} decoys" for k, v in decoys["n"].items())
                                      + f" ({decoys['path']}); disclose every earlier read; place and decoys are "
                                        "spent after it"}
            elif purpose == "dev" and e["state"] == "spent":
                ok, reason, reads = reuse_status(new, e, method, freezes, root, git_time, entries, git, now)
                if not ok:
                    row["message"] += f"; no dev reuse: {reason}"
                elif reuse_logged(reuse_log or [], e["id"], method, new):
                    row = {"level": "disclose", "entry": e["id"], "relation": rel, "reads": reads,
                           "message": f"reuses {text}: {len(reads)} earlier read(s) to disclose ("
                                      + "; ".join(_show_read(r) for r in reads) + "); " + DEV_NOTE}
                else:
                    row.update(reusable=True, reads=reads)
                    row["message"] += ("; a dev reuse is allowed once logged: pass --log-reuse PATH (the record "
                                       "that discloses its reads)")
            out.append(row)
        else:
            out.append({"level": "warning", "entry": e["id"], "relation": rel,
                        "message": f"overlaps {text} on other lines: say in the preregistration why it is fair"})
    return out + ([nv] if nv else [])


def check_read_manifest(new, *, requested, method_name, freeze_id, scope, disclosure_source=None,
                        margin=0, root=None, purpose="dev"):
    """Fresh trusted-default exact-read check; never a region or runtime read grant.

    purpose "dev" (default) applies the dev reuse rule to every spent entry. purpose "inputs" is for
    label-free input reads (CT, a field) that feed training or validation under a frozen read list: a
    spent entry's registry meaning already allows training on it and dev use, and such a read carries
    no truth, so a spent clash becomes "disclose" (still named in disclosure_source); reserved,
    no-train, unresolved-reserved and point protections are unchanged.

    No caller registry, resolved method, hash, capsule or GitView is accepted.
    The only path reads beyond trusted git metadata are existing reuse-log rows.
    """
    from kit import pointclearance as P, pointclearance_guard as G
    from scripts.meshrace.wnet import audit_plan

    def require(ok, message):
        if not ok:
            raise SitesError("read manifest: " + message)

    catalog_token = None
    try:
        require(type(new) is dict and set(new) <= {"scroll", "region", "lines"},
                "bounded region and explicit lines only; no names, claims or extents")
        require(new.get("scroll") == "PHerc0172" and type(new.get("lines")) is list
                and sorted(new["lines"]) == ["surface", "tracing"],
                "explicit PHerc0172 surface/tracing lines required")
        region = new.get("region")
        require(type(region) is dict and set(region) == {"frame", *AXES}
                and region["frame"] == P.FRAME, "complete exact-frame region required")
        for axis in AXES:
            pair = region[axis]
            require(type(pair) is list and len(pair) == 2 and all(type(v) is int for v in pair)
                    and pair[0] < pair[1], "bounded integer region required")
        require(type(margin) is int and margin >= 0, "nonnegative integer margin required")
        request = P._json(requested)
        P._keys(request, "schema method freeze_id scope reads")
        require(request["schema"] == "point-loader-request/1" and request["method"] == method_name
                and request["freeze_id"] == freeze_id and request["scope"] == scope,
                "request method/freeze/scope mismatch")
        live = GitView(root=root)
        require(not live.missing_base() and not live.shallow_problem(), "full trusted default required")
        snapshot = live.full(G.REF)
        require(type(snapshot) is str and re.fullmatch(r"[0-9a-f]{40}", snapshot), "default commit required")
        view = GitView(root=root)
        view.ref = snapshot
        registry_raw = G._blob(view, snapshot, REGISTRY_REL)
        entries = P._json(registry_raw)["entries"]
        ap_raw = G._blob(view, snapshot, "a note of the source repository")
        def check_local_registries():
            for relative, committed in ((REGISTRY_REL, registry_raw), ("a note of the source repository", ap_raw)):
                local = Path(view.root) / relative
                require(not local.is_symlink(), "local registry must be a regular matching file")
                with local.open("rb") as stream:
                    actual = stream.read(P.LIMIT + 1)
                require(actual == committed, "local registry differs from captured default: " + relative)

        check_local_registries()
        ap = P._json(ap_raw)
        require(type(ap) is list, "AutoPipeline registry list required")
        # Same transformation as trainsmart.load_reserved, from captured git bytes.
        entries += [dict(id=f"autopipe-{e['sample']}-{e['segment']}", scroll=e["sample"],
                         segments=[e["segment"]], lines=ts.ap_lines(e), state="reserved",
                         why=e.get("why", ""), source="a note of the source repository",
                         **{k: e[k] for k in ("extent", "extent_source", "extent_partial") if k in e}) for e in ap]
        ids = [e.get("id") for e in entries]
        require(all(type(i) is str and i for i in ids) and len(set(ids)) == len(ids), "unique effective registry identities required")
        catalog_raw = G._blob(view, snapshot, "a note of the source repository")
        catalog = P._json(catalog_raw)
        canonical = P.catalog_scrolls(catalog)
        aliases = {ts.norm(k): ts.norm(v) for k, v in catalog.get("aliases", {}).items()}
        aliases.update(ts.SCROLL_ALIASES)
        catalog_token = _READ_SCROLL_CATALOG.set((aliases, {str(k): ts.norm(v) for k, v in catalog["scans"].items()}))
        for e in entries:
            require(type(e.get("scroll")) is str and e["scroll"] in canonical,
                    "canonical effective registry scroll required")
            require(e.get("state") in ts.STATES and type(e.get("lines")) is list and e["lines"]
                    and all(line in ts.LINES for line in e["lines"]) and e.get("source"),
                    "valid effective registry state, lines and source required")
        # Preserve actual-default refusal before any artifact/projection access.
        known = {e["id"]: e for e in entries if e.get("id") in P.COUNTS}
        require(set(known) == set(P.COUNTS) and all(type(e.get("point_reservation")) is dict
                for e in known.values()), "trusted point definitions missing")
        for e in known.values():
            require(not any(k in e for k in ("segments", "extent", "extents", "extent_partial"))
                    and set(new["lines"]) <= set(e["lines"]), "point substitution has additional protection or line mismatch")
        method = resolve_method(freeze_id, method_name, git=view)
        freezes_raw = G._blob(view, snapshot, FREEZES_REL)
        freezes = P._json(freezes_raw)["freezes"]
        records = [f for f in freezes if f.get("id") == freeze_id]
        require(len(records) == 1, "unique frozen method required")
        freeze = records[0]
        # A scoped binding (point-clearance-binding/2) freezes only its scrolls' registry entries, so admission
        # below reads only those entries too: an entry on another scroll can neither admit nor refuse a read
        # (the whole-registry identity, scroll, state and line checks above still refuse, never admit).
        scoped = type(freeze["point_clearance"]) is dict and freeze["point_clearance"].get("schema") == G.SCOPED_SCHEMA
        if scoped:
            scope_scrolls = freeze["point_clearance"]["registry_scope"]["scrolls"]
            require(type(scope_scrolls) is list and new["scroll"] in scope_scrolls,
                    "read scroll outside the freeze's registry scope")
        ref = G._ref(freeze["point_clearance"]["artifacts"]["plan"])
        plan_raw = G._blob(view, snapshot, ref["path"])
        require(G._hash(plan_raw) == ref["sha256"], "plan digest mismatch")
        plan = P._json(plan_raw)
        scopes = [row for split in ("train", "validation") for row in plan.get(split, []) if row.get("id") == scope]
        require(len(scopes) == 1 and plan["scroll"] == new["scroll"]
                and audit_plan.region(scopes[0], plan["frame"]) == region,
                "declared region must equal full selected frozen plan region")
        require(live.full(G.REF) == snapshot, "default changed before loader")
        capsule = G.load(method=method_name, freeze_id=freeze_id, scope=scope, requested=requested, root=root)
        require(capsule["status"] == "validated_loader_capsule", "trusted loader blocked: " + str(capsule.get("blockers", [])))
        require(capsule["snapshot"] == snapshot and capsule["registry_sha256"] == G._hash(registry_raw)
                and capsule["freeze_registry_sha256"] == G._hash(freezes_raw)
                and capsule["request_sha256"] == G._hash(requested), "loader snapshot binding mismatch")
        diagnostic = capsule["diagnostic"]
        require(margin <= diagnostic["source_radius"], "requested margin exceeds frozen point margin")
        c_guard = P.trusted_c_guard(plan["exclusions"]["z_guard_C"]["z"])
        footprints = []
        for row in request["reads"]:
            box = P._read(row).footprint
            require(P.outside_c_guard(box, c_guard), "read footprint enters pinned C guard")
            footprints.append(dict(scroll=new["scroll"], lines=new["lines"],
                region=dict(frame=P.FRAME, **{a: [box.lo[i], box.hi[i]] for i, a in enumerate(AXES)})))
        points = {}
        for name in P.COUNTS:
            evidence = [f for f in diagnostic["findings"] if f["reservation"] == name]
            require(len(evidence) == 1 and evidence[0]["relation"] == "point-apart", "complete point-apart evidence required")
            points[name] = dict(level="info", entry=name, relation="point-apart",
                message="exact enumerated reads are point-apart; no region clearance",
                scope=scope, snapshot=snapshot, frame=P.FRAME, read_count=diagnostic["read_count"],
                manifest_sha256=G._hash(requested), closure_sha256=diagnostic["closure_sha256"],
                projection_sha256=diagnostic["projection_sha256"],
                membership_sha256=known[name]["point_reservation"]["membership_sha256"],
                effective_radius=diagnostic["conservative_radius"])
        reuse_text = view.show("kit/data/site-reuse.jsonl") or ""
        reuse_rows_ = [json.loads(line) for line in reuse_text.splitlines() if line.strip()]
        require(all(type(row) is dict for row in reuse_rows_), "committed reuse rows required")
        exclusion = plan["exclusions"]
        named = exclusion.get("no_train_boxes", []) + exclusion.get("reserved_boxes", [])
        margins = {name: exclusion.get("box_buffer_vox", 0) for name in named}
        require(purpose in ("dev", "inputs"), "purpose must be dev or inputs")
        admitted = [e for e in entries if e["scroll"] in scope_scrolls] if scoped else entries
        findings = _check(new, admitted, margin, "dev", method, reuse_rows_, freezes, root,
                          git=view, point_context=dict(points=points, footprints=footprints, margins=margins))
        # 18 Nov 2026 (review of PR #4917): _check leaves the never list out of a point-context read, so the read
        # itself and every footprint of it are checked here, as a read (no seal or pool lift)
        for site_ in [new] + footprints:
            nv = never_finding(site_, admitted, method=method, reading=True, root=root)
            if nv and nv["level"] == "never" and nv["message"] not in {f["message"] for f in findings}:
                findings.append(nv)
        if purpose == "inputs":
            state = {e["id"]: e.get("state") for e in entries}
            findings = [dict(f, level="disclose", purpose="inputs",
                             message="spent entry met by a label-free input read (spent data may be trained on "
                                     "or used as dev; no truth is read): " + str(f.get("message", "")))
                        if f.get("level") == "clash" and state.get(f.get("entry")) == "spent"
                        and f.get("entry") not in named else f for f in findings]
        reused = [f["entry"] for f in findings if f["level"] == "disclose"]
        if reused or disclosure_source is not None:
            problems = disclosure_problems(disclosure_source, reused, method_name, root=root, git=view)
            require(not problems, "; ".join(problems))
        check_local_registries()
        require(live.full(G.REF) == snapshot, "default changed during exact-read check")
        return dict(schema="testsites-exact-reads/1", ok=not any(f["level"] in ("clash", "never") for f in findings),
                    purpose=purpose,
                    authorized=False, region_clearance=False, scope_limit="exact immutable physical read closure only",
                    snapshot=snapshot, registry_sha256=G._hash(registry_raw),
                    autopipe_registry_sha256=G._hash(ap_raw), reuse_log_sha256=G._hash(reuse_text.encode()), method=method_name,
                    freeze_id=freeze_id, scope=scope, manifest_sha256=G._hash(requested),
                    closure_sha256=diagnostic["closure_sha256"], raw_artifacts=capsule["raw_artifacts"], findings=findings)
    except (P.ClearanceError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SitesError("read manifest refused: " + str(exc)) from exc
    finally:
        if catalog_token is not None:
            _READ_SCROLL_CATALOG.reset(catalog_token)


def has_extent(e):
    """True when an entry's site has a physical box: a region, an extent, or the whole scroll."""
    return bool(e.get("region") or boxes_of(e) or _whole(e))


def show_boxes(boxes):
    """One box as show_region writes it; several as their count and, per frame, the z span that holds them."""
    if len(boxes) == 1:
        return show_region(boxes[0])
    spans = {}
    for b in boxes:
        lo, hi = b["z"] if "z" in b else (None, None)
        s = spans.setdefault(b["frame"], [lo, hi, 0])
        s[2] += 1
        if "z" not in b or s[0] is None:
            s[0] = s[1] = None
        else:
            s[0], s[1] = min(s[0], lo), max(s[1], hi)
    return f"{len(boxes)} boxes (" + "; ".join(
        f"{f}: {n}, " + ("all z" if lo is None else f"z {lo} to {hi}") for f, (lo, hi, n) in sorted(spans.items())) + ")"


def name_only(new, entries=None):
    """The reserved entries (13 Nov 2026) of the new site's scroll, on a line it shares, that check() protects by name
    alone for this site: no region, no extent or extents, not the whole scroll, and not already an overlap by name. Each is a gap
    a box cannot close until its extent is written down: [{entry, segments, message}]."""
    entries = ts.load_reserved() if entries is None else entries
    scroll = canonical_scroll(new["scroll"])
    out = []
    for e in entries:
        if (e.get("state") != "reserved" or canonical_scroll(e.get("scroll", "")) != scroll
                or e.get("id") == new.get("id") or not _lines_meet(new.get("lines") or ["*"], e.get("lines") or ["*"])
                or has_extent(e)):
            continue
        if relation(new, e) == "overlap":
            continue
        segs = list(e.get("segments") or [])
        shown = ", ".join(segs[:3]) + (f" and {len(segs) - 3} more" if len(segs) > 3 else "")
        out.append({"entry": e["id"], "segments": segs,
                    "message": f"{e['id']} ({shown}; {e.get('source')}): {NAME_ONLY}"})
    return out


SEALED_1447 = ROOT / "kit" / "data" / "sealed" / "heldout.json"
HELD_STATES = ("reserved", "no-train")


def extents(entries=None, sealed=SEALED_1447, states=HELD_STATES):
    """One row per held entry (13 Nov 2026): every reserved and no-train entry of the registry (with AutoPipeline's
    one-time set from a note of the source repository, as kit trainsmart loads it), and each group of the sealed
    PHerc1447 file. kind: region (the site is a box), whole (the whole scroll), extent or partial (a written box of
    the named segments), MISSING (names only). A sealed group takes the extent of the reserved entry of the same
    segment, when one has it."""
    entries = ts.load_reserved() if entries is None else entries
    rows = []

    def row(e, file_):
        if e.get("region"):
            kind, box, src = "region", show_region(e["region"]), e.get("source")
        elif _whole(e):
            kind, box, src = "whole", "whole scroll", e.get("source")
        elif boxes_of(e):
            kind = "partial" if e.get("extent_partial") else "extent"
            box, src = show_boxes(boxes_of(e)), e.get("extent_source")
        else:
            kind, box, src = "MISSING", "MISSING", None
        return {"id": e.get("id"), "file": file_, "scroll": e.get("scroll"), "state": e.get("state"),
                "segments": list(e.get("segments") or []), "kind": kind, "extent": box, "extent_source": src}

    for e in entries:
        if e.get("state") not in states:
            continue
        ap = e.get("source") == "a note of the source repository"
        rows.append(row(e, "a note of the source repository" if ap else REGISTRY_REL))
    p = Path(sealed) if sealed else None
    if p and p.is_file():
        groups = sorted({f.get("group") for f in (json.loads(p.read_text()).get("files") or {}).values()
                         if f.get("group")})
        for g in groups:
            held = [e for e in entries if e.get("state") in states and canonical_scroll(e.get("scroll", ""))
                    == "pherc1447" and boxes_of(e) and g in (e.get("segments") or [])]
            r = row(held[0] if held else {"segments": [g]}, "kit/data/sealed/heldout.json")
            r.update(id=f"sealed-PHerc1447-{g}", scroll="PHerc1447", state="sealed", segments=[g])
            if held:
                r["extent_source"] = f"{r['extent_source']} (through {held[0]['id']})"
            rows.append(r)
    return rows


def build_site(scroll, segments=(), region=None, lines=("*",), **extra):
    site = {"scroll": scroll, "lines": list(lines) or ["*"]}
    if segments:
        site["segments"] = list(segments)
    if region:
        site["region"] = parse_region(region) if isinstance(region, str) else check_region(region)
    bad = [x for x in site["lines"] if x not in ts.LINES]
    if bad:
        raise SitesError(f"lines must be from {ts.LINES}, not {bad}")
    if not segments and not region:
        site["segments"] = ["*"]
    site.update({k: v for k, v in extra.items() if v not in (None, "", [], ())})
    return site


def share_problems(site, entries):
    """Why a site's "shares" list is not acceptable: each named entry must exist, be of the same scroll, not be
    spent and overlap the site; a reason is required. Plain sentences."""
    shares = site.get("shares") or []
    if not shares:
        return []
    problems = []
    if not str(site.get("share_reason") or "").strip():
        problems.append(f"{site.get('id', 'the site')}: --shares needs --share-reason (why the sites are shared)")
    by_id = {e.get("id"): e for e in entries}
    for sid in shares:
        e = by_id.get(sid)
        if e is None:
            problems.append(f"{site.get('id', 'the site')}: shares {sid!r}, which is not in the registry")
        elif canonical_scroll(e.get("scroll", "")) != canonical_scroll(site.get("scroll", "")):
            problems.append(f"{site.get('id', 'the site')}: shares {sid}, which is of another scroll")
        elif e.get("state") == "spent":
            problems.append(f"{site.get('id', 'the site')}: shares {sid}, which is spent; a spent test stays spent")
        elif relation(site, e, wide=False) != "overlap":    # the old name match: an odd spelling shares nothing
            problems.append(f"{site.get('id', 'the site')}: shares {sid}, which it does not overlap"
                            + _odd_note(site, e))
    return problems


def share_reason_problems(site, entries, root=None):
    """What add needs of a shared use beyond share_problems: --source is a file in this repository, and
    --share-reason names an adopted docs/prereg/ file (not a draft by name or text) that names every shared entry,
    by its id or its source. So no third test can turn a clash into "shared" by saying so."""
    root = Path(root) if root is not None else ROOT
    sid = site.get("id", "the site")
    problems = []
    src = str(site.get("source") or "").split()
    if not src or not (root / src[0]).is_file():
        problems.append(f"{sid}: --source {site.get('source')!r} is not a file in this repository")
    refs = PREREG_REF.findall(str(site.get("share_reason") or ""))
    if not refs:
        problems.append(f"{sid}: --share-reason must name the adopted docs/prereg/ file by which the sites are shared")
    by_id = {e.get("id"): e for e in entries}
    for ref in refs:
        p = root / ref
        if not p.is_file():
            problems.append(f"{sid}: --share-reason names {ref}, which is not a file in this repository")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if "-draft" in p.name.lower() or DRAFT_MARK in text:
            problems.append(f"{sid}: {ref} is a draft; only an adopted preregistration or amendment shares sites")
        missing = [x for x in site.get("shares") or []
                   if x not in text and str((by_id.get(x) or {}).get("source") or "\0") not in text]
        if missing:
            problems.append(f"{sid}: {ref} does not name {', '.join(missing)} (by id or source)")
    return problems


def validate_registry(entries):
    """Problems with region entries and shared-site entries (the rest kit trainsmart load_reserved checks): plain
    sentences."""
    problems, seen = [], set()
    for e in entries:
        if e.get("shares") is not None:
            if not (isinstance(e["shares"], list) and all(isinstance(x, str) for x in e["shares"])):
                problems.append(f"{e.get('id')}: shares must be a list of entry ids")
            else:
                problems += [p for p in share_problems(e, entries) if "which it does not overlap" not in p
                             and "is spent" not in p]   # a partner may be spent later; then it is simply a clash
        if e.get("pooled") and (e.get("state") != "reserved" or e.get("draft")):
            problems.append(f"{e.get('id')}: a pooled entry is reserved and never a draft")
        if "rerun_freeze" in e and not (isinstance(e["rerun_freeze"], str) and e["rerun_freeze"].strip()):
            problems.append(f"{e.get('id')}: rerun_freeze must be a freeze id")
        if "co_sources" in e and not (isinstance(e["co_sources"], list) and e["co_sources"]
                                      and all(isinstance(x, str) and x.strip() for x in e["co_sources"])):
            problems.append(f"{e.get('id')}: co_sources must be a non-empty list of preregistration paths")
        problems += check_spent_by(e)
        if e.get("id") in seen:
            problems.append(f"{e.get('id')}: the id is used twice")
        seen.add(e.get("id"))
        if "region" in e:
            try:
                check_region(e["region"], e.get("id", "?"))
            except SitesError as exc:
                problems.append(str(exc))
        problems += check_extent(e)
    return problems


def add(site, path=REGISTRY, allow_clash=None, margin=0, dry_run=False, today=None, purpose="claim", method=None,
        reuse_log=None, freezes=None, git_time=None, decoys=None, never_ok=None, seal=False):
    """Append the site to the registry after check; returns (findings, entry). Raises SitesError on a clash, and
    SitesError "never: ..." on a never-list hit (never_finding) that never_ok does not lift; --allow-clash never
    lifts it. A dev site whose overlaps are all disclosed reuses records "purpose": "dev, reused", the method freeze
    and "reuses" (each entry, its count of earlier reads, and a scoped release's terms with the windows read:
    _reuse_record). A lifted never list records "never_ok"; a seal records "sealed_on_arrival"."""
    for key in ("id", "why", "source", "state"):
        if not str(site.get(key, "")).strip():
            raise SitesError(f"an entry needs {key}")
    if site["state"] not in ts.STATES:
        raise SitesError(f"state must be one of {ts.STATES}")
    if seal and (site["state"] != "reserved" or site.get("claims") or site.get("shares")):
        raise SitesError("--seal is for a reserved entry sealed unread on arrival, with no --claims or --shares")
    p = Path(path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    entries = doc.setdefault("entries", [])
    reserved = ts.load_reserved(path)
    if any(e.get("id") == site["id"] for e in list(entries) + list(reserved)):   # file and AutoPipeline entries
        raise SitesError(f"{site['id']}: an entry with that id exists")
    problems = share_problems(site, reserved) + claim_problems(site, reserved)
    if site.get("shares") and not problems:
        problems = share_reason_problems(site, reserved)
    if problems:
        raise SitesError("; ".join(problems))
    findings = check(site, reserved, margin, purpose, method, reuse_log, freezes, git_time=git_time, decoys=decoys,
                     never_ok=never_ok, seal=seal)
    # Chase, 11 Nov 2026, on new reservations naming a PHerc0139 never-read window: "Allow without an override"
    # (a note of the source repository, '11 November 2026: a new reservation may name a PHerc0139 never-read window'). Reserving
    # reads nothing, so add writes a reserved PHerc0139 entry and reports the hit as a warning; check, kit freeze add
    # and kit launchgate (the reads) still refuse it (coordinator, 18 Nov 2026: his recorded answer wins).
    findings = [dict(f, level="warning", message=f["message"].replace(
                    "; refused for every purpose", "; reserving is allowed without an override (Chase, 11 Nov 2026); "
                    "every read of it is refused"))
                if f["level"] == "never" and f.get("list") in RESERVE_OK_LISTS and site["state"] == "reserved"
                and not site.get("claims") and not site.get("shares")    # a claim or share consumes: no downgrade
                else f for f in findings]
    nevers = [f for f in findings if f["level"] == "never"]
    if nevers:
        raise SitesError("never: " + "; ".join(f["message"] for f in nevers) + ". Nothing was written")
    lifted = [f for f in findings if f.get("relation") == "never" and f.get("never_ok")]
    clashes = [f for f in findings if f["level"] == "clash"]
    reuses = [f for f in findings if f["level"] == "disclose"]
    if clashes and not (allow_clash or "").strip():
        raise SitesError("clash: " + "; ".join(f["message"] for f in clashes)
                         + ". Pick other sites, or pass --allow-clash REASON")
    entry = {"id": site["id"], "scroll": site["scroll"]}
    for k in ("segments", "region", "lines", "families", "state", "draft"):
        if site.get(k) not in (None, [], False):
            entry[k] = site[k]
    entry["reserved_on"] = site.get("reserved_on") or (today or datetime.now(timezone.utc).date()).isoformat()
    entry["why"], entry["source"] = site["why"], site["source"]
    for k in ("arrival", "freeze_or_release_by"):     # kit freshtruth: where and when a sealed arrival came from
        if site.get(k):
            entry[k] = site[k]
    if site.get("co_sources"):
        entry["co_sources"] = [str(x).strip() for x in site["co_sources"]]
    if site.get("shares"):
        entry["shares"], entry["share_reason"] = list(site["shares"]), site["share_reason"].strip()
    if clashes:
        entry["clash_ok"] = allow_clash.strip()
    if lifted:
        entry["never_ok"] = lifted[0]["never_ok"]
    if seal:
        entry["sealed_on_arrival"] = True
    if reuses and purpose == "decoy":
        entry["purpose"] = "decoy re-read"
        entry["decoys"] = decoys["path"]
        entry["reuses"] = [{"entry": f["entry"]} for f in reuses]
    elif reuses:
        entry["purpose"] = "dev, reused"
        entry["method_frozen"] = method["label"]
        entry["reuses"] = [_reuse_record(f, site, method, entries) for f in reuses]
    if site.get("claims"):
        entry["claims"] = list(site["claims"])
    if not dry_run:
        for e in entries:
            if e.get("id") in (site.get("claims") or []):
                e.setdefault("claimed_by", []).append(site["id"])
        entries.append(entry)
        _write_atomic(p, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    return findings, entry


def _present(v):
    """True when v holds something: not None, not empty, not only spaces."""
    if isinstance(v, str):
        return bool(v.strip())
    return v is not None and bool(v) if hasattr(v, "__len__") else v is not None


def _reuse_record(f, site, method=None, entries=()):
    """One "reuses" row of a dev, reused entry: the count of earlier reads whenever the finding has them, and a scoped
    release (18 Nov 2026) with its method, windows, lines and decision plus `read`, the canonical public windows this
    site reads (windows_0139 of each segment it names, sorted). A finding with neither, a release missing one of those
    keys, a release of another method than the one frozen, or a read that is empty or leaves the release's windows is
    refused (SitesError), never written half complete. `read` sits inside `released` as this site's use of it; it is
    not one of the release's own terms."""
    import copy
    if "reads" not in f and "released" not in f:
        raise SitesError(f"{f.get('entry')}: a disclosed overlap with neither earlier reads nor a release")
    row = {"entry": f["entry"]}
    if "reads" in f:
        if not isinstance(f["reads"], (list, tuple)):
            raise SitesError(f"{f['entry']}: its earlier reads are {f['reads']!r}, not a list")
        row["reads"] = len(f["reads"])
    if "released" in f:
        r = f["released"] or {}
        gone = [k for k in ("method", "windows", "lines", "decision") if not _present(r.get(k))]
        if gone:
            raise SitesError(f"{f['entry']}: its release lacks {', '.join(gone)}")
        if method is not None:
            name = method.get("name") if isinstance(method, dict) else method
            if name_key(r["method"]) != name_key(name):
                raise SitesError(f"{f['entry']}: its release is for {r['method']}, not the frozen method {name}")
        wins = {str(w).lower() for w in r["windows"]}
        read = sorted({w for s in site.get("segments") or [] for w in windows_0139(s, entries)})
        if not read or not set(read) <= wins:
            raise SitesError(f"{f['entry']}: this site reads windows {', '.join(read) or 'none'}, not inside the "
                             f"release's {', '.join(sorted(wins))}")
        row["released"] = {k: copy.deepcopy(r[k]) for k in ("method", "windows", "lines", "decision")}
        row["released"]["read"] = read
    return row


def _odd_note(site, e):
    """A hint when a site meets e only through the forms of 11 Nov 2026 (a tagged, glued, full-width or alias
    spelling): shares and claims use the old match, so the lane names the segments as e does."""
    if relation(site, e) == "overlap" and relation(site, e, wide=False) != "overlap":
        return (" by the old name match: it meets it only through a tagged, glued, full-width or alias spelling, so "
                "name the segments as that entry does")
    return ""


def claim_problems(site, entries):
    """Why a site's "claims" list is not acceptable: each named entry must exist, be pooled, be of the same scroll
    and overlap the site on a shared line. Plain sentences."""
    problems, by_id, sid = [], {e.get("id"): e for e in entries}, site.get("id", "the site")
    for cid in site.get("claims") or []:
        e = by_id.get(cid)
        if e is None:
            problems.append(f"{sid}: claims {cid!r}, which is not in the registry")
        elif not e.get("pooled") or e.get("state") != "reserved":
            problems.append(f"{sid}: claims {cid}, which is not a pooled reserved entry")
        elif canonical_scroll(e.get("scroll", "")) != canonical_scroll(site.get("scroll", "")):
            problems.append(f"{sid}: claims {cid}, which is of another scroll")
        elif (relation(site, e, wide=False) != "overlap"        # the old name match: an odd spelling claims nothing
              or not _lines_meet(site.get("lines", ["*"]), e["lines"])):
            problems.append(f"{sid}: claims {cid}, which it does not overlap on a shared line" + _odd_note(site, e))
    return problems


def pool(entry_id, why, source, path=REGISTRY, today=None, dry_run=False):
    """Turn a reserved entry into a pooled one (no draft, no 5-day clock), recording when and why. Returns it."""
    if not str(why or "").strip() or not str(source or "").strip():
        raise SitesError("pool needs --why and --source")
    p = Path(path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    e = next((x for x in doc.get("entries", []) if x.get("id") == entry_id), None)
    if e is None:
        raise SitesError(f"{entry_id}: no such entry")
    if e.get("state") != "reserved":
        raise SitesError(f"{entry_id}: only a reserved entry can be pooled; it is {e.get('state')}")
    if e.get("pooled"):
        raise SitesError(f"{entry_id}: already pooled")
    e.pop("draft", None)
    e["pooled"] = True
    e["pooled_on"] = (today or datetime.now(timezone.utc).date()).isoformat()
    e["pooled_why"], e["pooled_source"] = why.strip(), source.strip()
    if not dry_run:
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return e


def _lane_holds(e, spec):
    return any(e["id"].startswith(x) for x in spec.get("prefixes", []))


def _lane_hosts(e, spec):
    return bool(e.get("pooled")) and bool(spec.get("pooled_lines")) and _lines_meet(spec["pooled_lines"], e["lines"])


# Chase's 28 Oct 2026 never-read band of PHerc0139 (the voxel-exact reserve z 5248 to 5869, half-open here), which
# stays refused in every registry state (a note of the source repository, 11 Nov 2026 about 13:55 UTC).
NEVER_BAND_0139 = {"frame": "20250728140407", "z": [5248, 5870]}


def unsealed_ok(spec, lane="lane"):
    """How many of a lane's floor an unsealed set may meet: the spec's "unsealed_ok" (default 0), never more than
    min minus 1, so a lane with a floor always needs at least one sealed set. A bad value raises SitesError."""
    n, floor = spec.get("unsealed_ok", 0), spec.get("min", 2)
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise SitesError(f"lane {lane}: unsealed_ok must be a whole number, 0 or more (got {n!r})")
    return max(0, min(n, floor - 1))


def unsealed_lines(spec, lane="lane"):
    """The line a lane's dev tests run on, where an unsealed set must stand (review 2 of PR #3844, B1): the spec's
    "unsealed_lines", or else its "pooled_lines" (the ink lane: ["ink"]). A lane with an unsealed_ok allowance and no
    such line, or a line outside the registry's lines, raises SitesError."""
    lines = spec.get("unsealed_lines") or spec.get("pooled_lines") or []
    if not isinstance(lines, list) or any(x not in ts.LINES for x in lines):
        raise SitesError(f"lane {lane}: unsealed_lines must be a list of lines from {ts.LINES} (got {lines!r})")
    if unsealed_ok(spec, lane) and not lines:
        raise SitesError(f"lane {lane}: unsealed_ok needs unsealed_lines or pooled_lines, the line its dev tests "
                         "run on")
    return list(lines)


def _unsealed_entry_reason(e, entries, freezes=None, lines=None):
    """The entry-side half of unsealed_reason: the entry's own state, lines, never list, band and spent_by, with no
    look at the other entries' sites. lines is the lane's line (unsealed_lines); None reads the entry's own lines."""
    eid = e.get("id")
    own = e.get("lines") or ["*"]
    lane = list(lines) if lines else own
    if not _lines_meet(lane, own):
        # review 2 of PR #3844, B1: a dev test of the lane runs on the lane's line, where this entry recorded no read
        return f"{eid} is on lines {', '.join(own)}, not the lane's line {', '.join(lane)}"
    if e.get("state") != "spent":
        return f"{eid} is {e.get('state')}, not spent"
    if e.get("draft") or e.get("pooled"):
        return f"{eid} is marked {'draft' if e.get('draft') else 'pooled'}"
    if e.get("never_read"):
        return f"{eid} records never_read"
    why = never_reason(e, entries, unsealed=True) or never_reason(dict(e, lines=lane), entries, unsealed=True)
    if why:
        return f"{eid}: {why}"
    if canonical_scroll(e.get("scroll", "")) == "pherc0139":
        # review of PR #3844, B2: a site with segments only cannot be compared with the band either (windings w031
        # to w038 can cross z 5248 to 5869), so a PHerc0139 entry needs a region in the band's frame, apart from it
        reg = e.get("region")
        if not reg:
            return (f"{eid}: it names no region, so it cannot be compared with the 28 Oct 2026 never-read band "
                    "z 5248 to 5869")
        if ts.norm(reg.get("frame", "")) != ts.norm(NEVER_BAND_0139["frame"]) or boxes_meet(reg, NEVER_BAND_0139):
            return f"{eid}: its region meets, or cannot be compared with, the 28 Oct 2026 never-read band z 5248 to 5869"
    sb = e.get("spent_by")
    if not sb:
        return f"{eid} records no spent_by, so it stays spent for every method"
    bad = check_spent_by(e)
    if bad:
        return f"{eid} has a malformed spent_by ({'; '.join(bad)})"
    for line in list(own) + [x for x in lane if x not in own]:     # its own lines and the lane's line (B1)
        if not any(r.get("line") in (line, "*") for r in sb):
            return f"{eid} records no read on the {line} line"
    hold = _live_hold(e, freezes)
    if hold:
        return f"{eid} is held: {hold}"
    return None


def unsealed_reason(e, entries, freezes=None, lines=None):
    """Why a registry entry is not an unsealed set for a lane floor's unsealed_ok allowance, or None when it is one.
    An unsealed set is a spent entry that meets the entry-side conditions of the "dev, reused" rule (reuse_status):
    spent, not draft or pooled, with no "never_read" note; its site is not on the never list (never_reason: Paris 4,
    PHerc1451, PHerc1447's sealed held-out files, PHerc1299, PHerc0139's never-read windings or a PHerc0139 site
    naming no segments, PHerc0841 on the ink and letters lines (unsealed=True)); a PHerc0139 entry has a region in
    the band's frame
    that does not meet the 28 Oct band (NEVER_BAND_0139), since segments alone cannot be compared with it; it records
    a well-formed spent_by (check_spent_by) with a read on each of its lines (a "*" line needs a "*" read); and no
    live freeze or pending rerun freeze holds it (_live_hold). Its site must also stand apart from the sealed truth
    (review of PR #3844, B1): it claims no reserved entry, its relation() with every reserved entry of the same scroll
    on a shared line (_lines_meet) is "apart" (an overlap would read held truth, and check refuses it even for --purpose dev; an unknown check
    only warns about and leaves to a check by hand, so the audit refuses it), and every spent entry it overlaps, or
    cannot be compared with, on a shared line meets these entry-side conditions too (review 3 of PR #3844, B2), or
    check --purpose dev would clash there. No-train, reserved and legacy spent entries without spent_by never
    count. The method side is not checked here: a given dev test still needs check --purpose dev, which accepts only
    a method frozen before every recorded read and none of the methods those reads list.

    lines is the lane's line (unsealed_lines; review 2 of PR #3844, B1), where the lane's dev tests run: the entry's
    lines must meet it, it needs a recorded read there, and its site is compared with the registry as check() compares
    a new dev site on that line (B2): a copy with a fresh id, its own lines plus the lane's line, and no claims or
    shares, so for
    PHerc0139 the windows windows_0139 reads inside its names count too. Any relation other than "apart" with a reserved
    entry on those lines refuses it, as does a spent entry it overlaps there, or cannot be compared with, that fails
    the entry-side conditions. None
    (direct calls) uses the entry's own lines."""
    why = _unsealed_entry_reason(e, entries, freezes, lines)
    if why:
        return why
    eid = e.get("id")
    own = e.get("lines") or ["*"]
    lane = own + [x for x in (lines or []) if x not in own]     # its own lines and the lane's line, never fewer
    claims = set(e.get("claims") or [])
    for x in entries:
        if x is not e and x.get("id") != eid and x.get("state") == "reserved" and x.get("id") in claims:
            return f"{eid} claims reserved {x['id']}, so it reads that held truth"
    dev = {k: v for k, v in e.items() if k not in ("claims", "shares", "share_reason")}
    dev.update(id=f"{eid}#unsealed-dev", lines=lane)
    others = [x for x in entries if x is not e and x.get("id") != eid]
    try:
        rows = check(dev, others)
    except SitesError as err:
        return f"{eid}: {err}"
    by_id = {x.get("id"): x for x in others}
    for row in rows:
        x = by_id.get(row["entry"])
        if x is None or not _lines_meet(lane, x.get("lines") or ["*"]):
            continue
        # review 3 of PR #3844, B2: decide by the relation, not the row's level. Anything but "apart" on a shared
        # line (an overlap, or an unknown that check only warns about) refuses against a reserved entry, and against
        # a spent entry a dev test cannot reuse; the audit has no person to check an unknown by hand
        if row["relation"] == "apart":
            continue
        word = "overlaps" if row["relation"] == "overlap" else "cannot be compared with"
        if x.get("state") == "reserved":
            return f"{eid} {word} reserved {x['id']} on a shared line, so a dev test there would read held truth"
        if x.get("state") == "spent":
            other = _unsealed_entry_reason(x, entries, freezes, lane)
            if other:
                return f"{eid} {word} spent {x['id']} on a shared line, which a dev test cannot reuse ({other})"
    return None


def audit(entries=None, freezes=None, floors=None, today=None, soon=2):
    """Registry health: {"drafts": [...], "stale": [...], "lanes": {lane: {...}}, "pooled": [...], "ok": bool}."""
    entries = ts.load_reserved() if entries is None else entries
    if freezes is None:
        freezes = json.loads(FREEZES.read_text(encoding="utf-8")).get("freezes", []) if FREEZES.is_file() else []
    if floors is None:
        floors = json.loads(FLOORS.read_text(encoding="utf-8")).get("lanes", {}) if FLOORS.is_file() else {}
    today = today or datetime.now(timezone.utc).date()
    drafts = []
    for e in entries:
        if e.get("draft") and e.get("reserved_on"):
            age = (today - datetime.strptime(e["reserved_on"], "%Y-%m-%d").date()).days
            if age > ts.DRAFT_DAYS - soon:
                drafts.append({"id": e["id"], "reserved_on": e["reserved_on"], "days": age,
                               "past": age > ts.DRAFT_DAYS})
    live_preregs = {f.get("prereg") for f in freezes if f.get("state") == "live" and f.get("prereg")}
    spent_preregs = {f.get("prereg") for f in freezes if f.get("state") == "spent" and f.get("prereg")} - live_preregs
    by_freeze = {f.get("id"): f.get("state") for f in freezes}

    def rerun_pending(e):          # a disclosed rerun, recorded on the entry, still to read the sites
        return bool(e.get("rerun_freeze")) and by_freeze.get(e["rerun_freeze"]) != "spent"

    def all_sources_spent(e):     # a joint entry (co_sources) is stale only when every joint read is spent
        srcs = [e.get("source", "")] + list(e.get("co_sources") or [])
        return all(str(x).split(" ")[0] in spent_preregs for x in srcs)

    stale = [{"id": e["id"], "source": e["source"]} for e in entries
             if e.get("state") == "reserved" and all_sources_spent(e) and not rerun_pending(e)]
    lanes, stale_ids = {}, {s["id"] for s in stale}
    for lane, spec in floors.items():
        live = [e for e in entries if e.get("state") == "reserved" and e["id"] not in stale_ids]
        held = [e["id"] for e in live if _lane_holds(e, spec)]
        hosts = [e["id"] for e in live if _lane_hosts(e, spec) and e["id"] not in held]
        allow = unsealed_ok(spec, lane)
        on = unsealed_lines(spec, lane)
        unsealed = [e["id"] for e in entries
                    if allow and _lane_holds(e, spec) and unsealed_reason(e, entries, freezes, on) is None]
        counted = unsealed[:allow]
        lanes[lane] = {"min": spec.get("min", 2), "held": held, "count": len(held), "pooled_hosts": hosts,
                       "unsealed_ok": allow, "unsealed": unsealed, "unsealed_counted": counted,
                       "below": len(held) + len(counted) < spec.get("min", 2)}
    pooled = [e["id"] for e in entries if e.get("pooled")]
    guard = contamination(entries)
    ok = not stale and not any(v["below"] for v in lanes.values()) and not guard["unclaimed_pooled"]
    return {"drafts": drafts, "stale": stale, "lanes": lanes, "pooled": pooled, "contamination": guard, "ok": ok}


def contamination(entries):
    """Where a live test may read pooled truth it has not claimed (Chase, 30 Oct 2026: "prevent contamination where
    its needed"). For every reserved entry that is not pooled: "unclaimed_pooled", a pooled entry it overlaps on a
    shared line without --claims; "by_hand", a pooled entry kit cannot compare it with (another frame, or a region
    against segments). Over all entries: "claim_overlaps", two entries that claim the same pooled entry and overlap
    each other on a shared line."""
    by_id = {e["id"]: e for e in entries}
    out = {"unclaimed_pooled": [], "by_hand": [], "claim_overlaps": []}
    for e in entries:
        if e.get("state") != "reserved" or e.get("pooled"):
            continue
        for f in check(e, entries):
            o = by_id.get(f["entry"]) or {}
            if not o.get("pooled") or f["level"] in ("claimed", "info"):
                continue
            row = {"entry": e["id"], "pooled": o["id"], "relation": f["relation"]}
            if f["relation"] in UNKNOWN and f["level"] != "clash":
                out["by_hand"].append(row)
            elif f["level"] == "clash":
                out["unclaimed_pooled"].append(row)
    claims = {}
    for e in entries:
        for c in e.get("claims") or []:
            claims.setdefault(c, []).append(e)
    for c, es in sorted(claims.items()):
        for i, a in enumerate(es):
            for b in es[i + 1:]:
                if _lines_meet(a["lines"], b["lines"]) and relation(a, b) not in ("apart",) + UNKNOWN:
                    out["claim_overlaps"].append({"pooled": c, "entries": [a["id"], b["id"]],
                                                  "states": [a["state"], b["state"]]})
    return out


def _say_findings(findings, as_json, extra=None):
    clash = [f for f in findings if f["level"] == "clash"]
    never = [f for f in findings if f["level"] == "never"]
    if as_json:
        print(json.dumps(dict({"ok": not clash and not never, "never": bool(never), "findings": findings},
                              **(extra or {})), indent=1))
    else:
        for f in findings:
            print(f"{f['level'].upper():8} {f['message']}")
        disc = [f for f in findings if f["level"] == "disclose"]
        if never:
            print(f"REFUSED: on the never list ({', '.join(sorted({f['list'] for f in never}))}); "
                  + (f"{len(clash)} clash(es) as well" if clash else "no clash, but the never list binds every "
                     "purpose"))
        elif clash:
            print(f"{len(clash)} clash(es)")
        elif disc and all("decoys" in f for f in disc):
            print(f"no clash, but {len(disc)} disclosed decoy re-read(s) of spent sites: not clean held-out data; "
                  "the place and its decoys are spent after the read")
        elif disc:
            print(f"no clash, but {len(disc)} disclosed dev reuse(s) of spent sites: not clean held-out data; "
                  + DEV_NOTE)
        else:
            print("clean: no clash with a reserved or spent site")
        if any(f["level"] == "shared" for f in findings):
            print("shared by name: not a clash (the sites are scored in one opening by an adopted amendment)")
    return EXIT_NEVER if never else EXIT_CLASH if clash else EXIT_OK


def add_arguments(p):
    sub = p.add_subparsers(dest="testsites_cmd", required=True)
    c = sub.add_parser("check", help="a new test's sites against every reserved and spent site of the scroll")
    c.add_argument("--read-manifest", help="exact point-loader-request/1 metadata file; check only")
    c.add_argument("--read-scope", help="exact frozen train/validation plan scope for --read-manifest")
    a = sub.add_parser("add", help="check, then write the sites into a note of the source repository")
    for s in (c, a):
        s.add_argument("--scroll", required=True, help="the scroll, such as PHerc0139")
        s.add_argument("--segments", nargs="+", default=[], help="segment or window ids (default: the whole scroll "
                       "when no --region is given)")
        s.add_argument("--region", help="FRAME:Z0-Z1,Y0-Y1,X0-X1 in that scan's voxels, half-open; an axis may be *")
        s.add_argument("--line", action="append", default=[], help="ink, lasagna, surface, tracing, letters or * "
                       "(repeatable; default *)")
        s.add_argument("--margin", type=int, default=0, help="voxels by which two boxes count as meeting (default 0)")
        s.add_argument("--registry", default=str(REGISTRY), help="the registry file (default "
                       "a note of the source repository)")
        s.add_argument("--json", action="store_true", help="print the findings as JSON")
        s.add_argument("--shares", action="append", default=[], help="a reserved entry id these sites share by "
                       "an adopted amendment (repeatable); its overlap is reported as shared, not a clash")
        s.add_argument("--claims", action="append", default=[], help="a pooled entry id this test claims "
                       "(repeatable); its overlap is reported as claimed, not a clash")
        s.add_argument("--purpose", choices=PURPOSES, default="claim", help="claim (default): every overlap of a "
                       "reserved or spent site on a shared line clashes; dev: a spent site may be reused, with its "
                       "reads disclosed, by a method frozen before them (3 Nov 2026); decoy: a spent place re-read blind among at "
                       "least 20 decoys from its screen (7 Nov 2026), with --decoys")
        s.add_argument("--decoys", metavar="FILE", help="with --purpose decoy (required): the committed decoy list, "
                       "{screens: {NAME: {places, decoys}}}, at least 20 decoys a screen")
        s.add_argument("--method-frozen", metavar="REF", help="with --purpose dev: the record that froze the method "
                       "under test, committed on the default branch and listing the method: a freeze id of "
                       "a note of the source repository whose methods field holds NAME, a docs/prereg/ file with a "
                       "'Methods: NAME' line, or a commit such a freeze record cites; dated by the first-parent "
                       "commit that added that entry")
        s.add_argument("--method", metavar="NAME", help="with --purpose dev (required): the method's name, at least "
                       "six letters and digits and not a common word, matched against each read's methods without "
                       "case or punctuation")
        s.add_argument("--log-reuse", metavar="PATH", help="with --purpose dev: log each allowed reuse in "
                       "kit/data/site-reuse.jsonl once every other check passes; PATH is the record of the dev test "
                       "under docs/prereg/ or docs/logs/, committed on the default branch, naming every reused entry "
                       "and the method")
        s.add_argument("--never-ok", metavar="CITATION", help="lift the never list (exit 5 without it) for this "
                       "one frozen read: Chase's answer, cited by a cmsg_ id or a dated '## D Month YYYY: ...' "
                       "heading of a note of the source repository whose section names the scroll; add records it as never_ok")
    a.add_argument("--seal", action="store_true", help="a reserved entry sealed unread on arrival (kit labelwatch, "
                   "kit arrivalsplit, kit freshtruth): on a never-list scroll it is written, since it reads "
                   "nothing; the test that claims it needs --never-ok; recorded as sealed_on_arrival")
    a.add_argument("--id", required=True, help="the entry's id")
    a.add_argument("--why", required=True, help="what test holds the sites")
    a.add_argument("--source", required=True, help="the preregistration or record that fixes them")
    a.add_argument("--co-source", action="append", default=[], help="another preregistration frozen together "
                   "with --source on the same sites (repeatable; a joint freeze): audit keeps the entry reserved "
                   "until every one of their freezes is spent")
    a.add_argument("--state", default="reserved", help="reserved (default), no-train or spent")
    a.add_argument("--family", action="append", default=[], help="trainer families the entry binds (repeatable)")
    a.add_argument("--draft", action="store_true", help="the preregistration is still a draft (5-day rule)")
    a.add_argument("--allow-clash", help="why the sites may overlap a reserved or spent site; recorded")
    a.add_argument("--share-reason", help="why the sites are shared with the --shares entries; recorded "
                   "(required with --shares)")
    a.add_argument("--dry-run", action="store_true", help="check and print the entry; write nothing")
    a.add_argument("--new-scroll", action="store_true", help="the scroll is seen for the first time (seal.py and "
                   "kit arrivalsplit emit it): accept a plain ASCII name that matches no known scroll; a name that "
                   "maps to a known scroll is still that scroll")
    wh = sub.add_parser("where", help="one scroll's reserve map in one frame: never windows, reserves, pooled "
                        "entries and live holds with their extents; UNKNOWN where none is known (kit/sitemap.py)")
    wh.add_argument("scroll", help="the scroll, such as PHerc0841")
    wh.add_argument("--frame", help="the frame to print in (default: the one most of the scroll's boxes use)")
    wh.add_argument("--registry", default=str(REGISTRY), help="the registry file")
    wh.add_argument("--json", action="store_true", help="print the map as JSON")
    ls = sub.add_parser("list", help="every registered site, or one scroll's")
    ls.add_argument("--scroll", help="only this scroll")
    ls.add_argument("--registry", default=str(REGISTRY), help="the registry file")
    ls.add_argument("--json", action="store_true", help="print the entries as JSON")
    po = sub.add_parser("pool", help="turn a reserved entry into a pooled one (sealed, unclaimed, no 5-day clock)")
    po.add_argument("id", help="the entry's id")
    po.add_argument("--why", required=True, help="why it is pooled")
    po.add_argument("--source", required=True, help="the decision or record that pools it")
    po.add_argument("--registry", default=str(REGISTRY), help="the registry file")
    po.add_argument("--dry-run", action="store_true", help="print the pooled entry; write nothing")
    ex = sub.add_parser("extents", help="every reserved entry with its physical extent or MISSING, and the "
                        "extent's source (13 Nov 2026)")
    ex.add_argument("--registry", default=str(REGISTRY), help="the registry file")
    ex.add_argument("--sealed", default=str(SEALED_1447), help="the sealed PHerc1447 file whose groups are listed "
                    "too (default kit/data/sealed/heldout.json)")
    ex.add_argument("--json", action="store_true", help="print the rows as JSON")
    au = sub.add_parser("audit", help="drafts near the 5-day rule, stale reserved entries, lane floors")
    au.add_argument("--registry", default=str(REGISTRY), help="the registry file")
    au.add_argument("--today", help="YYYY-MM-DD (default: today, UTC)")
    au.add_argument("--soon", type=int, default=2, help="also list drafts within this many days of the rule")
    au.add_argument("--json", action="store_true", help="print the report as JSON")
    return p


def run(args):
    try:
        if getattr(args, "read_manifest", None):
            from kit import pointclearance as P
            if args.purpose != "dev" or not args.method or not args.method_frozen or not args.read_scope:
                raise SitesError("read manifest needs --purpose dev, --method, --method-frozen and --read-scope")
            if str(args.registry) != str(REGISTRY) or args.decoys or args.shares or args.claims:
                raise SitesError("read manifest refuses registry overrides, decoys, shares and claims")
            site = build_site(args.scroll, args.segments, args.region, args.line or ["*"])
            with Path(args.read_manifest).open("rb") as stream:
                requested = stream.read(P.LIMIT + 1)
            report = check_read_manifest(site, requested=requested, method_name=args.method,
                freeze_id=args.method_frozen, scope=args.read_scope, disclosure_source=args.log_reuse, margin=args.margin)
            if args.json:
                print(json.dumps(report, indent=1))
            else:
                for f in report["findings"]:
                    print(f"{f['level'].upper()}: {f['message']}")
                print("Exact-read check only; no region clearance or runtime read authorization")
            if any(f["level"] == "never" for f in report["findings"]):
                return EXIT_NEVER
            return EXIT_OK if report["ok"] else EXIT_CLASH
        if getattr(args, "read_scope", None):
            raise SitesError("--read-scope requires --read-manifest")
        entries = ts.load_reserved(args.registry)
        problems = validate_registry(entries)
        if problems:
            raise SitesError("; ".join(problems))
        if getattr(args, "scroll", None) is not None:
            why = scroll_problem(args.scroll, entries, getattr(args, "new_scroll", False))
            if why:
                raise SitesError(why)
        if args.testsites_cmd == "where":
            from kit import sitemap
            return sitemap.run_where(args)
        if args.testsites_cmd == "list":
            want = canonical_scroll(args.scroll) if args.scroll else None
            es = [e for e in entries if want is None or canonical_scroll(e["scroll"]) == want]
            if args.json:
                print(json.dumps(es, indent=1))
            else:
                for e in es:
                    where = show_region(e["region"]) if e.get("region") else ", ".join(e.get("segments") or ["*"])
                    print(f"{e['state']:9} {e['scroll']:12} {where:40} {','.join(e['lines']):16} {e['id']}")
            return EXIT_OK
        if args.testsites_cmd == "extents":
            rows = extents(entries, args.sealed)
            counts = {}
            for r in rows:
                counts[r["kind"]] = counts.get(r["kind"], 0) + 1
            if args.json:
                print(json.dumps({"rows": rows, "counts": counts}, indent=1))
            else:
                for r in rows:
                    segs = ",".join(r["segments"])
                    print(f"{r['kind']:8} {r['state']:9} {str(r['scroll']):12} {r['id']}"
                          + (f" [{segs[:60]}]" if segs and r["kind"] != "region" else "")
                          + f": {r['extent']}" + (f" (source {str(r['extent_source']).split()[0]})" if r["extent_source"] else ""))
                print(", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
                      + f" of {len(rows)} held entries; MISSING means name-only protection")
            return EXIT_OK
        if args.testsites_cmd == "pool":
            e = pool(args.id, args.why, args.source, args.registry, dry_run=args.dry_run)
            print(("would pool " if args.dry_run else "pooled ") + json.dumps(e))
            return EXIT_OK
        if args.testsites_cmd == "audit":
            today = datetime.strptime(args.today, "%Y-%m-%d").date() if args.today else None
            rep_ = audit(entries, today=today, soon=args.soon)
            if args.json:
                print(json.dumps(rep_, indent=1))
            else:
                for d in rep_["drafts"]:
                    print(("past the 5-day rule: " if d["past"] else "near the 5-day rule: ")
                          + f"{d['id']} (reserved {d['reserved_on']}, {d['days']} days)")
                for s_ in rep_["stale"]:
                    print(f"stale: {s_['id']} is reserved but its freeze ({s_['source']}) is collected: mark it spent")
                for lane, v in rep_["lanes"].items():
                    n_un = len(v.get("unsealed_counted") or [])
                    count = (f"{v['count']} sealed + {n_un} unsealed of {v['min']} (up to {v['unsealed_ok']} "
                             "unsealed)" if v.get("unsealed_ok") else f"{v['count']} of {v['min']} sealed sets")
                    print(f"{'BELOW' if v['below'] else 'ok':5} {lane:22} {count}"
                          + (f": {', '.join(v['held'])}" if v["held"] else "")
                          + (f"; unsealed {', '.join(v['unsealed_counted'])}" if n_un else "")
                          + ("; no unsealed set qualifies" if v.get("unsealed_ok") and not v.get("unsealed")
                             else "")
                          + (f"; pooled hosts {', '.join(v['pooled_hosts'])}" if v["pooled_hosts"] else ""))
                print(f"pooled: {', '.join(rep_['pooled']) or 'none'}")
                g = rep_["contamination"]
                for r in g["unclaimed_pooled"]:
                    print(f"UNCLAIMED {r['entry']} overlaps pooled {r['pooled']} without --claims: claim it or move")
                for r in g["claim_overlaps"]:
                    print(f"claims    {' and '.join(r['entries'])} ({' and '.join(r['states'])}) both claim "
                          f"{r['pooled']} and overlap each other: check the test's own rule keeps them apart")
                for r in g["by_hand"]:
                    print(f"by hand   {r['entry']} against pooled {r['pooled']}: different frames, or a region "
                          "against segments")
            return EXIT_OK if rep_["ok"] else EXIT_AUDIT
        site = build_site(args.scroll, args.segments, args.region, args.line or ["*"], shares=args.shares or None,
                          share_reason=getattr(args, "share_reason", None), claims=args.claims or None)
        method = _reuse_method(args)
        rows = load_reuse_log() if method else []
        if args.purpose == "decoy" and not args.decoys:
            raise SitesError("--purpose decoy needs --decoys FILE")
        if args.decoys and args.purpose != "decoy":
            raise SitesError("--decoys goes with --purpose decoy")
        decoys = load_decoys(args.decoys) if args.decoys else None
        if args.testsites_cmd == "check":
            problems = [p for p in share_problems(dict(site, share_reason=site.get("share_reason") or "check"),
                                                  entries)] + claim_problems(site, entries)
            if problems:
                raise SitesError("; ".join(problems))
            pending = _pending_reuse(args, site, entries, method, rows)
            findings = check(site, entries, args.margin, args.purpose, method, rows + pending, decoys=decoys,
                             never_ok=getattr(args, "never_ok", None))
            if any(f["level"] == "never" for f in findings) and pending:
                pending = []                    # a never-list refusal logs no reuse
            if pending:
                log_reuse(pending)              # last: every other check has passed
            gaps = name_only(site, entries)
            code = _say_findings(findings, args.json, {"name_only": gaps} if args.json else None)
            if not args.json:
                for g in gaps:
                    print(f"NAMEONLY {g['message']}")
                if gaps:
                    print(f"{len(gaps)} reserved entr{'y' if len(gaps) == 1 else 'ies'} with no physical extent: "
                          "a box elsewhere in the scroll cannot be compared with them (kit testsites extents)")
            return code
        site.update(id=args.id, why=args.why, source=args.source, state=args.state, families=args.family or None,
                    draft=args.draft or None, co_sources=getattr(args, "co_source", None) or None)
        pending = _pending_reuse(args, site, ts.load_reserved(args.registry), method, rows)
        before = Path(args.registry).read_bytes() if pending and not args.dry_run else None
        findings, entry = add(site, args.registry, args.allow_clash, args.margin, args.dry_run,
                              purpose=args.purpose, method=method, reuse_log=rows + pending, decoys=decoys,
                              never_ok=getattr(args, "never_ok", None), seal=getattr(args, "seal", False))
        if before is not None:                  # after the entry is written; both or neither
            try:
                log_reuse(pending)
            except Exception as exc:
                _write_atomic(args.registry, before)
                raise SitesError(f"could not write the reuse log ({exc}); the new entry {site['id']} was rolled "
                                 "back, so the registry and the log still agree") from None
        code = _say_findings(findings, args.json, {"entry": entry, "written": not args.dry_run})
        if not args.json:
            print(("would add " if args.dry_run else "added ") + json.dumps(entry))
        return EXIT_OK if entry.get("clash_ok") else code
    except (SitesError, ts.TrainSmartError, OSError, ValueError) as exc:
        print(f"kit testsites: {exc}", file=sys.stderr)
        return (EXIT_NEVER if str(exc).startswith("never:") else EXIT_CLASH if str(exc).startswith("clash:")
                else EXIT_ARGS)


def _reuse_method(args):
    """The method from --purpose dev, --method and --method-frozen (resolve_method), or None for purpose claim."""
    if args.purpose != "dev":
        if args.method_frozen or args.method or args.log_reuse:
            raise SitesError("--method-frozen, --method and --log-reuse go with --purpose dev")
        return None
    return resolve_method(args.method_frozen, args.method)


def _pending_reuse(args, site, entries, method, rows):
    """The reuse log rows --log-reuse would write: none without it. Refused when the record fails disclosure_problems
    (checked even when nothing is reusable), and unless, with those rows, nothing else clashes."""
    if method is None or not args.log_reuse:
        return []
    problems = disclosure_problems(args.log_reuse, [], method["name"])      # a bogus PATH fails even when unused
    if problems:
        raise SitesError("; ".join(problems))
    found = check(site, entries, args.margin, "dev", method, rows)
    want = [f for f in found if f.get("reusable")]
    if not want:
        return []
    problems = disclosure_problems(args.log_reuse, [f["entry"] for f in want], method["name"])
    if problems:
        raise SitesError("; ".join(problems))
    pending = reuse_rows(want, site, method, args.log_reuse)
    left = [f for f in check(site, entries, args.margin, "dev", method, rows + pending) if f["level"] == "clash"]
    if left:
        raise SitesError("clash: " + "; ".join(f["message"] for f in left) + ". Nothing was logged: a reuse is "
                         "logged only when no other clash remains")
    return pending


def cmd_testsites(args):
    return run(args)


def main(argv=None):
    p = add_arguments(argparse.ArgumentParser(prog="python -m kit testsites", description=__doc__.split("\n")[0]))
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
