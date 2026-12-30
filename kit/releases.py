"""The list of released tools, and the page made from it.

docs/releases.json lists this project's released tools and packages, including curated private-to-public releases,
since the list began on 14 October 2026, and docs/releases.md, the "Released tools" page, between the two marker lines
below, is written from it as a compact index: one table row per standalone entry (pinned first, then newest first),
each name linking to its guide, and each grouped entry's tools in fold-out tables by area (Chase, 25 October 2026: the
README was too long). The section moved from README.md to its own page on 20 December 2026 (Chase: make the README
more concise and easier to read for other people); the README keeps a short hand-written "Most used" table and links
the page. Links in the section are written relative to the page's folder.

The README also has a section "Everything released" (Chase, 30 December 2026: dropdowns with links and basic
descriptions of all released things): one closed fold-out table per kind, written between its own marker lines from
docs/readme-releases.json, in plain words for newcomers. Its rows cover the pages of docs/releases.json and what is not
on that list, such as guides, data sets and pull requests merged into villa. render writes it too, and check fails when
it is out of date, links a missing file, or lacks a released page.

  python -m kit releases add ENTRY.json   add one entry, or replace the entry with its id, then rewrite the page
  python -m kit releases render           rewrite the page's section from the list, and the README's dropdowns
  python -m kit releases check            exit 1 when a section and its list disagree (a unit test runs this)
  python -m kit releases inventory        print every released entry and grouped tool as a compact table
  python -m kit releases pin ID           show that entry first, above newer ones, until unpinned; unpin ID undoes it

An entry: {"id": "letter-reader", "title": "Greek letter reader", "released": "2026-10-14",
           "summary": "One paragraph: what it does, the measured result with its claim label, the main limit.",
           "commands": ["python -m pip install numpy", "..."],          (optional; shown as a bash block)
           "details": "One line of links, such as the guide.",           (optional)
           "image": {"src": "docs/assets/letter-reader/reader-hero.webp",  (optional; shown under the title)
                     "alt": "What the picture shows, for screen readers.",
                     "caption": "Synthetic demo. What it is and where it came from."},
           "line": "One short sentence for the page's table.",         (optional; else the summary's first sentence)
           "page": "docs/tools/letterread.md",                        (optional; the page links the name to it)
           "area": "Letters and titles",                              (optional; one of AREAS)
           "where": "main"}
"where" is "main" for files merged here, or {"branch": B, "commit": C, "path": P} for a reviewed package that lives on
its own branch (the Progress Prize exporter's submission/<submission_id> branches), which the section links at that
commit.

A grouped entry adds "tools": one line each for command-line tools that share one entry (Chase's decision of
20 October 2026), the "Scrolls kit" entry. Each tool keeps its own id, date, version and links:
  "tools": [{"id": "strokenet", "name": "StrokeNet text-likeness score", "released": "2026-10-14",
             "version": "weights `strokenet-paris4-v1`",                     (optional)
             "summary": "One or two sentences: what it does, its result with its claim label, its main limit.",
             "command": "python -m kit strokenet MAP.tif --pixel-mm 0.0024 --json",
             "page": "docs/tools/strokenet.md",
             "evidence": "[model card](docs/strokenet.md)",                 (optional)
             "line": "Scores how much an ink map looks like lines of text.",  (optional, as for an entry)
             "area": "Scoring and controls"}]                               (optional; a tool without one is under Other)
A grouped entry is on main, its "released" is its newest tool's date, and a tool's id is unique across entries and
tools, so the id of an entry that became a tool still names it: find() resolves either kind, and add, pin and unpin
refuse a tool's id with the entry to edit instead. check() fails when a tool's page is missing.

The list's optional "pinned" holds entry ids shown first, in that order, above the newest (Chase, 14 October 2026:
keep AutoPipeline on top, where people see it). A pin belongs to the list, not the entry, so a new version that replaces
a pinned entry stays pinned.

The page shows each standalone entry as a table row and each tool as a row of its area's fold-out table: the name,
linked to "page" (else to a package's folder at its commit), and "line", or the summary's first sentence when an item
has no line. The full summary, commands, details and picture stay in the list and are what render_entry() gives, which
the private exporter shows for review; the tool page carries the full guide.

An entry's optional "image" is its hero picture: render_entry() shows it under the title, with its caption in italics
below, and the tool page shows it too. The caption starts with one of the media labels in LABELS (Chase, 18 October 2026:
every released tool gets a hero image, and each picture says what it is). Its src is a path under docs/assets/ on main,
which also serves package entries, or a full https:// URL. check() fails when a docs/assets/ picture or a linked page
is missing.

The private repository's submission exporter carries an identical copy of this module and writes the entry of each
package it releases with it, so keep the two copies the same. Standard library only.
"""

import argparse
import json
import posixpath
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "docs" / "releases.json"
PAGE = ROOT / "docs" / "releases.md"
README = PAGE            # the old name: the section lived in README.md until 20 December 2026
FRONT = "README.md"      # the front page, whose "Everything released" section is written from FRONT_LIST
FRONT_LIST = "docs/readme-releases.json"
TOOL_INDEX = "docs/tools/index.json"
REPO_URL = "https://github.com/ChaseHendrick/Scrolls"
START = ("<!-- releases:start (generated from docs/releases.json by python -m kit releases render; "
         "edit that list, not this section) -->")
END = "<!-- releases:end -->"
FRONT_START = ("<!-- everything-released:start (generated from docs/readme-releases.json by python -m kit releases "
               "render; edit that list, not this section) -->")
FRONT_END = "<!-- everything-released:end -->"
FRONT_WORDS = 14         # a row's description is short and plain (Chase, 30 December 2026)
INTRO = ("Every released tool, one line each; each name opens its guide. Generated from "
         "[`docs/releases.json`](docs/releases.json).")
FIELDS = {"id", "title", "released", "summary", "commands", "details", "image", "tools", "where", "line", "page", "area"}
REQUIRED = ("id", "title", "released", "summary", "where")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
LONG_DASHES = (chr(0x2014), chr(0x2013))
# Summary and details start their own Markdown paragraph. A code fence, an HTML block or an indented code block opened
# there would run on past the end marker and swallow the rest of the page, so a value may not start with one.
BLOCK_OPENER = re.compile(r"\s|```|~~~|<")
# A package keeps its own kit; public tests check every "python -m kit X" in README.md against this repository's kit.
KIT_COMMAND = re.compile(r"python3? -m kit ")
# A package's files are not on main, so a relative link in its entry would point at the wrong tree.
RELATIVE_LINK = re.compile(r"\]\((?!https://)")
# Inline raw HTML anywhere in a title, summary or details (an unclosed <details> or <a href> hides or relinks the rest of
# the page), and link targets other than https:// or a relative path (javascript:, http:, //host), are refused.
INLINE_HTML = re.compile(r"<\s*[A-Za-z/!?]")
HTTPS_AUTOLINK = re.compile(r"<https://[^\s<>]*>")
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]*)|^\s{0,3}\[[^\]]*\]:\s*<?(\S*)")
URL_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//|\\")
# A picture: a file under docs/assets/ on main, or a full https:// URL, ending in a format GitHub shows inline.
IMAGE_FIELDS = {"src", "alt", "caption"}
IMAGE_SRC = re.compile(r"(?:docs/assets/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*|https://[A-Za-z0-9.-]+/[A-Za-z0-9_.~%/+-]+)"
                       r"\.(?:webp|png|jpg|jpeg|gif)")
# Every picture says what it is (docs/assets/README.md); a caption starts with one of these.
LABELS = ("Concept illustration", "Real data render", "Model output", "Synthetic demo")
# The areas of the tool pages (docs/tools/*.md, the Area field), in the order the page shows them.
AREAS = ("Pipeline and agents", "Viewers and apps", "Surfaces and tracing", "Ink maps and models", "Scoring and controls",
         "Letters and titles", "Data and downloads", "Training", "Planning and prizes", "Compute and cost",
         "Records and provenance", "Releases and repository")
OTHER = "Other"
STANDALONE = "Apps, packages and datasets"
LINE_LIMIT = 160
# A grouped entry's tools: one row each in the section.
TOOL_FIELDS = {"id", "name", "released", "version", "summary", "command", "page", "evidence", "line", "area"}
TOOL_REQUIRED = ("id", "name", "released", "summary", "command", "page")
TOOL_PAGE = re.compile(r"docs/tools/[a-z0-9][a-z0-9-]*\.md")
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
MAX_TOOLS = 192         # bounded room for the complete public kit inventory


class ReleaseListError(ValueError):
    pass


def _text(entry, key, limit, required=True):
    value = entry.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ReleaseListError(f"{entry.get('id', '?')}: {key} must be a non-empty string")
    if len(value) > limit:
        raise ReleaseListError(f"{entry.get('id', '?')}: {key} is longer than {limit} characters")
    if "\n" in value or "\r" in value:
        raise ReleaseListError(f"{entry.get('id', '?')}: {key} must be one line or one paragraph")
    _plain(entry, key, value)
    return value


def _plain(entry, key, value):
    if "<!--" in value or "-->" in value:
        raise ReleaseListError(f"{entry.get('id', '?')}: {key} may not hold an HTML comment")
    for ch in LONG_DASHES:
        if ch in value:
            raise ReleaseListError(f"{entry.get('id', '?')}: {key} has a long dash (house style: none)")
    if key == "commands":   # shown inside a bash code block, where Markdown and HTML are plain text
        return
    if INLINE_HTML.search(HTTPS_AUTOLINK.sub("", value)):
        raise ReleaseListError(f"{entry.get('id', '?')}: {key} may not hold raw HTML")
    for m in LINK_TARGET.finditer(value):
        target = m[1] if m[1] is not None else m[2]
        if not target.startswith("https://") and URL_SCHEME.match(target):
            raise ReleaseListError(f"{entry.get('id', '?')}: {key} links must be https:// or relative, not {target[:40]!r}")


def _image(entry):
    image = entry["image"]
    name = entry.get("id", "?")
    if not isinstance(image, dict) or set(image) != IMAGE_FIELDS:
        raise ReleaseListError(f"{name}: image is {{src, alt, caption}}")
    src = image["src"]
    if not isinstance(src, str) or not IMAGE_SRC.fullmatch(src) or ".." in src.split("/"):
        raise ReleaseListError(f"{name}: image.src is a docs/assets/ path or an https:// URL ending in .webp, .png, "
                               ".jpg, .jpeg or .gif")
    for key, limit in (("alt", 300), ("caption", 500)):
        value = image[key]
        if not isinstance(value, str) or not value.strip() or len(value) > limit or "\n" in value or "\r" in value:
            raise ReleaseListError(f"{name}: image.{key} must be one line of at most {limit} characters")
        _plain(entry, f"image.{key}", value)
    if any(ch in image["alt"] for ch in "[]*`"):
        raise ReleaseListError(f"{name}: image.alt is plain text, without square brackets, asterisks or backticks")
    if "*" in image["caption"] or image["caption"] != image["caption"].strip():
        raise ReleaseListError(f"{name}: image.caption has no asterisks and no leading or trailing space")
    if not image["caption"].startswith(LABELS):
        raise ReleaseListError(f"{name}: image.caption starts with its label, one of {', '.join(LABELS)}")
    if entry.get("where", "main") != "main" and RELATIVE_LINK.search(image["caption"]):
        raise ReleaseListError(f"{name}: a package's links are full https:// URLs at its commit")


def _index_fields(item, label, package=False):
    """Check an entry's or a tool's optional line, page and area: what the page's tables show."""
    line = _text(dict(item, id=label), "line", LINE_LIMIT, required=False)
    if line is not None:
        if line != line.strip() or BLOCK_OPENER.match(line):
            raise ReleaseListError(f"{label}: line may not start or end with a space or start with a code fence or tag")
        if package and RELATIVE_LINK.search(line):
            raise ReleaseListError(f"{label}: a package's links are full https:// URLs at its commit")
    if "page" in item and (not isinstance(item["page"], str) or not TOOL_PAGE.fullmatch(item["page"])):
        raise ReleaseListError(f"{label}: page is a tool page, docs/tools/NAME.md")
    if "area" in item and item["area"] not in AREAS:
        raise ReleaseListError(f"{label}: area is one of the tool pages' areas: {', '.join(AREAS)}")


def _date(name, key, value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise ReleaseListError(f"{name}: {key} must be a date, YYYY-MM-DD") from None


def _tools(entry):
    """Check a grouped entry's tools list."""
    name = entry["id"]
    tools = entry["tools"]
    if not isinstance(tools, list) or not 1 <= len(tools) <= MAX_TOOLS:
        raise ReleaseListError(f"{name}: tools must be a list of 1 to {MAX_TOOLS} tools")
    if entry["where"] != "main":
        raise ReleaseListError(f"{name}: an entry with tools lists tools merged here; its where is \"main\"")
    seen = set()
    for tool in tools:
        if not isinstance(tool, dict):
            raise ReleaseListError(f"{name}: each tool is a JSON object")
        unknown = set(tool) - TOOL_FIELDS
        if unknown:
            raise ReleaseListError(f"{name}: tool {tool.get('id', '?')}: unknown fields {sorted(unknown)}")
        missing = [k for k in TOOL_REQUIRED if k not in tool]
        if missing:
            raise ReleaseListError(f"{name}: tool {tool.get('id', '?')}: missing {missing}")
        tid = tool["id"]
        if not isinstance(tid, str) or not ID.fullmatch(tid):
            raise ReleaseListError(f"{name}: tool id {tid!r} must be lowercase letters, digits and hyphens")
        if tid == name or tid in seen:
            raise ReleaseListError(f"{name}: tool {tid}: listed twice")
        seen.add(tid)
        label = {"id": f"{name}: tool {tid}"}
        for key, limit in (("name", 80), ("version", 120), ("summary", 800), ("command", 300), ("evidence", 400)):
            value = _text(dict(tool, **label), key, limit, required=key in TOOL_REQUIRED)
            if value is not None and value != value.strip():
                raise ReleaseListError(f"{name}: tool {tid}: {key} has a leading or trailing space")
        if "*" in tool["name"]:
            raise ReleaseListError(f"{name}: tool {tid}: name has no asterisks (it is shown in bold)")
        if "`" in tool["command"]:
            raise ReleaseListError(f"{name}: tool {tid}: command has no backticks (it is shown as inline code)")
        _date(f"{name}: tool {tid}", "released", tool["released"])
        _index_fields(tool, f"{name}: tool {tid}")
    newest = max(t["released"] for t in tools)
    if entry["released"] != newest:
        raise ReleaseListError(f"{name}: released is its newest tool's date, {newest}")


def validate(entry):
    """Return the entry if it is well formed, else raise ReleaseListError naming the field."""
    if not isinstance(entry, dict):
        raise ReleaseListError("an entry must be a JSON object")
    unknown = set(entry) - FIELDS
    if unknown:
        raise ReleaseListError(f"{entry.get('id', '?')}: unknown fields {sorted(unknown)}")
    missing = [k for k in REQUIRED if k not in entry]
    if missing:
        raise ReleaseListError(f"{entry.get('id', '?')}: missing {missing}")
    if not isinstance(entry["id"], str) or not ID.fullmatch(entry["id"]):
        raise ReleaseListError(f"id {entry['id']!r} must be lowercase letters, digits and hyphens")
    _text(entry, "title", 80)
    for key, limit in (("summary", 1700), ("details", 500)):
        value = _text(entry, key, limit, required=key == "summary")
        if value is not None and BLOCK_OPENER.match(value):
            raise ReleaseListError(f"{entry['id']}: {key} may not start with a space, a code fence or an HTML tag")
    _date(entry["id"], "released", entry["released"])
    _index_fields(entry, entry["id"], package=entry.get("where", "main") != "main")
    if "image" in entry:
        _image(entry)
    commands = entry.get("commands", [])
    if not isinstance(commands, list) or len(commands) > 12:
        raise ReleaseListError(f"{entry['id']}: commands must be a list of at most 12 lines")
    for line in commands:
        if not isinstance(line, str) or not line.strip() or "\n" in line or "\r" in line or "```" in line:
            raise ReleaseListError(f"{entry['id']}: each command is one non-empty line with no code fence")
        if len(line) > 300:
            raise ReleaseListError(f"{entry['id']}: a command is longer than 300 characters")
        _plain(entry, "commands", line)
    where = entry["where"]
    if where != "main":
        if not isinstance(where, dict) or set(where) != {"branch", "commit", "path"}:
            raise ReleaseListError(f"{entry['id']}: where is \"main\" or {{branch, commit, path}}")
        if not isinstance(where["branch"], str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,99}", where["branch"]) \
                or ".." in where["branch"] or where["branch"] == "main":
            raise ReleaseListError(f"{entry['id']}: where.branch is not a plain branch name")
        if not isinstance(where["commit"], str) or not re.fullmatch(r"[0-9a-f]{40}", where["commit"]):
            raise ReleaseListError(f"{entry['id']}: where.commit must be a full 40-character commit")
        path = where["path"]
        if not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", path) \
                or any(part in (".", "..") for part in path.split("/")):
            raise ReleaseListError(f"{entry['id']}: where.path must be a simple relative path")
        if any(KIT_COMMAND.search(text) for text in [entry["summary"], entry.get("details") or "",
                                                     entry.get("line") or "", *commands]):
            raise ReleaseListError(f"{entry['id']}: a package's commands run its own files (python scripts/...), never "
                                   "\"python -m kit\", which the README checks against this repository's kit")
        if any(RELATIVE_LINK.search(text) for text in (entry["summary"], entry.get("details") or "")):
            raise ReleaseListError(f"{entry['id']}: a package's links are full https:// URLs at its commit")
    if "tools" in entry:
        _tools(entry)
    return entry


def validate_list(registry):
    if not isinstance(registry, dict) or registry.get("schema_version") != 1 \
            or set(registry) - {"pinned"} != {"schema_version", "releases"}:
        raise ReleaseListError("the list is {\"schema_version\": 1, \"pinned\": [ids, optional], \"releases\": [...]}")
    entries = registry["releases"]
    if not isinstance(entries, list):
        raise ReleaseListError("releases must be a list")
    seen, tool_ids = set(), set()
    for entry in entries:
        validate(entry)
        if entry["id"] in seen or entry["id"] in tool_ids:
            raise ReleaseListError(f"{entry['id']}: listed twice")
        seen.add(entry["id"])
        for tool in entry.get("tools", []):
            if tool["id"] in seen or tool["id"] in tool_ids:
                raise ReleaseListError(f"{tool['id']}: listed twice")
            tool_ids.add(tool["id"])
    pinned = registry.get("pinned", [])
    if not isinstance(pinned, list) or not all(isinstance(i, str) and i in seen for i in pinned) \
            or len(set(pinned)) != len(pinned):
        raise ReleaseListError("pinned must list ids of entries in the list, each once")
    return registry


def dumps(registry):
    """The list as written to docs/releases.json (both copies of this module write it the same way)."""
    validate_list(registry)
    written = {"schema_version": 1, **({"pinned": registry["pinned"]} if registry.get("pinned") else {}),
               "releases": registry["releases"]}
    return json.dumps(written, indent=2, ensure_ascii=False) + "\n"


def _with(registry, entries):
    """A new list holding entries, with registry's pins kept."""
    pinned = list(registry.get("pinned", []))
    return {"schema_version": 1, **({"pinned": pinned} if pinned else {}), "releases": entries}


def find(registry, some_id):
    """(entry, tool) for an id: (the entry, None) for an entry's id, (its grouped entry, the tool) for a tool's id, such
    as an entry that became a line of the Scrolls kit entry. Raises ReleaseListError for an unknown id."""
    for entry in validate_list(registry)["releases"]:
        if entry["id"] == some_id:
            return entry, None
        for tool in entry.get("tools", []):
            if tool["id"] == some_id:
                return entry, tool
    raise ReleaseListError(f"{some_id}: no entry or tool with that id")


def _not_a_tool(registry, some_id, what):
    for entry in registry["releases"]:
        if any(t["id"] == some_id for t in entry.get("tools", [])):
            raise ReleaseListError(f"{some_id}: a tool in the {entry['id']} entry, not an entry of its own; {what}")


def upsert(registry, entry):
    """A new list with entry added at the end, or in place of the entry with its id (keeping its pin); and "added" or
    "replaced"."""
    validate(entry)
    entries = [dict(e) for e in validate_list(registry)["releases"]]
    _not_a_tool(registry, entry["id"], "change its line in that entry's tools and add the whole entry")
    for i, old in enumerate(entries):
        if old["id"] == entry["id"]:
            entries[i] = dict(entry)
            return validate_list(_with(registry, entries)), "replaced"
    return validate_list(_with(registry, entries + [dict(entry)])), "added"


def pin(registry, entry_id, on=True):
    """A new list with entry_id pinned after any earlier pins, or unpinned."""
    registry = validate_list(registry)
    _not_a_tool(registry, entry_id, "pin or unpin that entry")
    if entry_id not in {e["id"] for e in registry["releases"]}:
        raise ReleaseListError(f"{entry_id}: no entry with that id")
    pinned = [i for i in registry.get("pinned", []) if i != entry_id] + ([entry_id] if on else [])
    return validate_list(_with({"pinned": pinned}, [dict(e) for e in registry["releases"]]))


def _day(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def render_tool(tool):
    """One tool of a grouped entry, as one markdown list line."""
    label = f"released {_day(tool['released'])}"
    if tool.get("version"):
        label = f"{tool['version']}, {label}"
    line = (f"- **{tool['name']}** ({label}). {tool['summary']} Run `{tool['command']}`; "
            f"[tool page]({tool['page']})")
    return line + (f", {tool['evidence']}." if tool.get("evidence") else ".")


def render_entry(entry):
    """One entry's part of the section, as markdown lines."""
    validate(entry)
    where = entry["where"]
    first = min((t["released"] for t in entry.get("tools", [])), default=entry["released"])
    if entry.get("tools") and first != entry["released"]:
        when = (f"Its tools were released from {_day(first)} to {_day(entry['released'])}; each line gives its tool's "
                "date.")
    elif where == "main":
        when = f"Released {_day(entry['released'])}."
    else:
        url = f"{REPO_URL}/tree/{where['commit']}/{where['path']}"
        when = (f"Released {_day(entry['released'])} as a reviewed package on branch `{where['branch']}`: "
                f"[`{where['path']}/` at commit `{where['commit'][:7]}`]({url}).")
    lines = [f"### {entry['title']}", ""]
    if entry.get("image"):
        image = entry["image"]
        lines += [f"![{image['alt']}]({image['src']})", "", f"*{image['caption']}*", ""]
    lines += [when, "", entry["summary"]]
    if entry.get("commands"):
        lines += ["", "```bash", *entry["commands"], "```"]
    if entry.get("tools"):
        lines += [""] + [render_tool(t) for t in entry["tools"]]
    if entry.get("details"):
        lines += ["", entry["details"]]
    return lines


def ordered(entries, pinned=()):
    """Pinned entries first, in pin order; then newest first, and on the same day the entry added to the list later."""
    by_id = {e["id"]: e for e in entries}
    rest = [e for e in entries if e["id"] not in pinned]
    return [by_id[i] for i in pinned] + [e for _, _, e in sorted(((e["released"], i, e) for i, e in enumerate(rest)),
                                                                key=lambda t: t[:2], reverse=True)]


def intro(registry):
    """The section's first line. Pinned entries show their place by coming first in the table, so it is the same for
    every list."""
    validate_list(registry)
    return INTRO


def _heading_anchor(title):
    # GitHub heading anchors remove punctuation and replace spaces with hyphens.
    return re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


def relink(target, folder="."):
    """A repository-relative link target as seen from a page in folder (relative to the repository root); full URLs
    and anchors are kept."""
    if not target or folder in ("", ".") or "://" in target or target.startswith("#"):
        return target
    return posixpath.relpath(target, folder)


def link(item, where="main", folder="."):
    """Where an entry's or a tool's name links: its tool page, else a package's folder at its commit, else None."""
    if item.get("page"):
        return relink(item["page"], folder)
    if isinstance(where, dict):
        return f"{REPO_URL}/tree/{where['commit']}/{where['path']}"
    return None


def line(item):
    """An entry's or a tool's one line for the page's tables: its line, else its summary's first sentence."""
    if item.get("line"):
        return item["line"]
    m = re.match(r"(.+?[.!?])(?=\s+[A-Z(\[`*]|$)", item["summary"])
    return m.group(1) if m else item["summary"]


def _cell(text):
    return text.replace("|", "\\|")


def _row(name, target, text):
    name = _cell(name)
    return f"| {f'[{name}]({target})' if target else name} | {_cell(text)} |"


def area_groups(tools):
    """[(area, tools)] in AREAS order, then Other for tools without an area; tools sorted by name in each."""
    by_area = {}
    for tool in tools:
        by_area.setdefault(tool.get("area", OTHER), []).append(tool)
    return [(a, sorted(by_area[a], key=lambda t: t["name"].casefold())) for a in (*AREAS, OTHER) if a in by_area]


def inventory(registry):
    """Every released entry and grouped tool, with public links and stable ids."""
    registry = validate_list(registry)
    items = []
    for entry in ordered(registry["releases"], registry.get("pinned", [])):
        if entry.get("page"):
            url = f"{REPO_URL}/blob/main/{entry['page']}"
        else:
            url = f"{REPO_URL}/blob/main/docs/releases.md#{_heading_anchor(entry['title'])}"
        items.append({"id": entry["id"], "name": entry["title"], "url": url})
        for tool in entry.get("tools", []):
            items.append({"id": tool["id"], "name": tool["name"],
                          "url": f"{REPO_URL}/blob/main/{tool['page']}"})
    return items


def render_inventory(items):
    """A compact Markdown table of inventory items; links always name public Scrolls."""
    lines = ["| Released tool | Guide |", "| --- | --- |"]
    for item in items:
        name = item["name"].replace("|", "\\|")
        lines.append(f"| {name} | [Open]({item['url']}) |")
    return "\n".join(lines)


def render_group(entry, folder="."):
    """A grouped entry's part of the section: its heading and line, then one fold-out table per area."""
    target = link(entry, folder=folder)
    lines = [f"### {entry['title']}", "",
             line(entry) + (f" [Guide]({target})." if target else "") + " Open an area to see its tools."]
    for area, tools in area_groups(entry["tools"]):
        lines += ["", "<details>", f"<summary><b>{area}</b> ({len(tools)})</summary>", "",
                  "| Tool | What it does |", "| --- | --- |"]
        lines += [_row(t["name"], relink(t["page"], folder), line(t)) for t in tools]
        lines += ["", "</details>"]
    return lines


def render(registry, folder="."):
    """The whole generated section, marker lines included, its links relative to folder (the page's folder relative to
    the repository root: "docs" for docs/releases.md)."""
    registry = validate_list(registry)
    lines = [START, intro(registry).replace("](docs/releases.json)", f"]({relink('docs/releases.json', folder)})")]
    entries = ordered(registry["releases"], registry.get("pinned", []))
    standalone = [e for e in entries if not e.get("tools")]
    if standalone:
        lines += ["", f"### {STANDALONE}", "", "| Tool | What it does |", "| --- | --- |"]
        lines += [_row(e["title"], link(e, e["where"], folder), line(e)) for e in standalone]
    for entry in entries:
        if entry.get("tools"):
            lines += [""] + render_group(entry, folder)
    return "\n".join(lines + [END])


def _span(readme, name="releases"):
    lines = readme.split("\n")
    starts = [i for i, line in enumerate(lines) if line.startswith(f"<!-- {name}:start")]
    ends = [i for i, line in enumerate(lines) if line.strip() == f"<!-- {name}:end -->"]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise ReleaseListError(f"the page needs exactly one {name}:start line followed by one {name}:end line")
    return lines, starts[0], ends[0]


def apply(readme, registry, folder="."):
    """The page's text with its generated section rewritten from the list; everything outside the markers kept."""
    lines, start, end = _span(readme)
    return "\n".join(lines[:start] + render(registry, folder).split("\n") + lines[end + 1:])


def updated(registry_text, readme_text, entry, folder="."):
    """(new docs/releases.json text, new page text, "added" or "replaced") with entry in the list."""
    registry, action = upsert(json.loads(registry_text), entry)
    return dumps(registry), apply(readme_text, registry, folder), action


def place(page_path):
    """(repository root, the page's folder relative to it): this repository's root when the page is in it, else the
    page's own folder (a page written outside the repository, as the tests do, links from where it is)."""
    page = Path(page_path).resolve()
    if ROOT in page.parents:
        return ROOT, page.parent.relative_to(ROOT).as_posix()
    return page.parent, "."


def check(registry_path=REGISTRY, readme_path=PAGE):
    """Problems, as a list of strings; empty when the page's section matches the list."""
    try:
        registry = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        readme = Path(readme_path).read_text(encoding="utf-8")
        root, folder = place(readme_path)
        if apply(readme, registry, folder) != readme:
            return [f"{readme_path}'s releases section is not what {registry_path} gives; "
                    "run python -m kit releases render"]
        if Path(registry_path).read_text(encoding="utf-8") != dumps(registry):
            return [f"{registry_path} is not in its written form; run python -m kit releases render"]
        missing = [e["image"]["src"] for e in registry["releases"] if e.get("image")
                   and not e["image"]["src"].startswith("https://")
                   and not (root / e["image"]["src"]).is_file()]
        if missing:
            return [f"{registry_path} shows pictures that are not in the tree: {', '.join(missing)}"]
        pages = [item["page"] for e in registry["releases"] for item in (e, *e.get("tools", []))
                 if item.get("page") and not (root / item["page"]).is_file()]
        if pages:
            return [f"{registry_path} links tool pages that are not in the tree: {', '.join(pages)}"]
    except (OSError, ValueError) as exc:
        return [str(exc)]
    return []


def write(registry_path, readme_path, registry):
    readme = Path(readme_path).read_text(encoding="utf-8")
    new_readme = apply(readme, registry, place(readme_path)[1])
    Path(registry_path).write_text(dumps(registry), encoding="utf-8")
    Path(readme_path).write_text(new_readme, encoding="utf-8")


def validate_front(data):
    """Return the README's list (docs/readme-releases.json) if it is well formed, else raise ReleaseListError naming the
    row: {"schema_version": 1, "intro": TEXT, "groups": [{"title": TEXT, "items": [ROW, ...]}, ...], "left_out": [{"page":
    a released tool page, "why": TEXT}, ...]}. A ROW is {"name", "link", "text"} and optionally "page" (its tool page, when
    the link is something else) and "noncommercial": true."""
    if not isinstance(data, dict) or set(data) != {"schema_version", "intro", "groups", "left_out"} \
            or data["schema_version"] != 1:
        raise ReleaseListError(f"{FRONT_LIST} is {{\"schema_version\": 1, \"intro\", \"groups\", \"left_out\"}}")
    _text({"id": FRONT_LIST, **data}, "intro", 200)
    seen = set()
    for group in data["groups"]:
        _text({"id": FRONT_LIST, **group}, "title", 80)
        if set(group) != {"title", "items"} or not group["items"]:
            raise ReleaseListError(f"{FRONT_LIST}: {group['title']}: a group is a title and at least one item")
        for item in group["items"]:
            name = str(item.get("name"))
            row = {**item, "id": f"{FRONT_LIST}: {name}"}
            if set(item) - {"name", "link", "text", "page", "noncommercial"}:
                raise ReleaseListError(f"{row['id']}: a row has name, link, text, page and noncommercial only")
            for key, limit in (("name", 80), ("link", 200), ("text", LINE_LIMIT)):
                _text(row, key, limit)
            if len(item["text"].split()) > FRONT_WORDS or not item["text"].endswith("."):
                raise ReleaseListError(f"{row['id']}: text is at most {FRONT_WORDS} words and ends with a period")
            if URL_SCHEME.match(item["link"]) and not item["link"].startswith("https://"):
                raise ReleaseListError(f"{row['id']}: link is an https:// URL or a path in this repository")
            if "page" in item and not TOOL_PAGE.fullmatch(str(item["page"])):
                raise ReleaseListError(f"{row['id']}: page is a tool page, docs/tools/NAME.md")
            for key in (name.casefold(), item["link"]):
                if key in seen:
                    raise ReleaseListError(f"{row['id']}: listed twice ({key})")
                seen.add(key)
    for gone in data["left_out"]:
        if set(gone) != {"page", "why"}:
            raise ReleaseListError(f"{FRONT_LIST}: left_out is a list of {{page, why}}")
        _text({"id": FRONT_LIST, **gone}, "why", 200)
    return data


def _front_pages(item):
    return [target for target in (item["link"], item.get("page")) if target and not target.startswith("https://")]


def render_front(data, status):
    """The README's whole "Everything released" section, marker lines included: one closed fold-out table per group. status
    is {tool page: its Status field}; a row whose page says Experimental says so."""
    lines = [FRONT_START, validate_front(data)["intro"]]
    for group in data["groups"]:
        lines += ["", "<details>", f"<summary><b>{group['title']}</b> ({len(group['items'])})</summary>", "",
                  "| Name | What it is |", "| --- | --- |"]
        for item in group["items"]:
            text = item["text"]
            if any(status.get(p) == "Experimental" for p in _front_pages(item)):
                text += " *Still experimental.*"
            if item.get("noncommercial"):
                text += " *Non-commercial license.*"
            if item.get("page"):
                text += f" [Tool page]({item['page']})"
            lines.append(_row(item["name"], item["link"], text))
        lines += ["", "</details>"]
    return "\n".join(lines + ["", FRONT_END])


def apply_front(readme, data, status):
    """The README's text with its "Everything released" section rewritten from its list; everything else is kept."""
    lines, start, end = _span(readme, "everything-released")
    return "\n".join(lines[:start] + render_front(data, status).split("\n") + lines[end + 1:])


def _front_files(root):
    data, index = (json.loads((Path(root) / f).read_text(encoding="utf-8")) for f in (FRONT_LIST, TOOL_INDEX))
    return data, {t["page"]: t["status"] for t in index["tools"]}, (Path(root) / FRONT).read_text(encoding="utf-8")


def check_front(root=ROOT):
    """Problems with the README's "Everything released" section, as a list of strings: it is not what its list gives, it
    links a file that is not in the tree, it lists a retired tool, or it lacks a page of docs/releases.json that left_out
    does not name with a reason."""
    try:
        data, status, readme = _front_files(root)
        registry = json.loads((Path(root) / "docs" / "releases.json").read_text(encoding="utf-8"))
        problems = []
        if apply_front(readme, data, status) != readme:
            problems.append(f"{FRONT}'s Everything released section is not what {FRONT_LIST} gives; "
                            "run python -m kit releases render")
        shown = {p for group in data["groups"] for item in group["items"] for p in _front_pages(item)}
        gone = {g["page"] for g in data["left_out"]}
        released = {item["page"] for e in registry["releases"] for item in (e, *e.get("tools", [])) if item.get("page")}
        for page in sorted(shown):
            if not (Path(root) / page.split("#")[0]).is_file():
                problems.append(f"{FRONT_LIST} links a file that is not in the tree: {page}")
            if status.get(page) == "Retired":
                problems.append(f"{FRONT_LIST} lists a retired tool: {page}")
        for page in sorted(released - shown - gone):
            problems.append(f"{FRONT_LIST} lacks the released page {page}: add a row, or name it in left_out with the reason")
        for page in sorted(gone - (released - shown)):
            problems.append(f"{FRONT_LIST} leaves out {page}, which has a row or is not a released page")
        return problems
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [f"{FRONT_LIST}: {exc}"]


def write_front(root=ROOT):
    """Rewrite the README's "Everything released" section from its list."""
    data, status, readme = _front_files(root)
    (Path(root) / FRONT).write_text(apply_front(readme, data, status), encoding="utf-8")


def add_arguments(p):
    p.add_argument("--list", dest="registry", default=str(REGISTRY), help="the release list (default docs/releases.json)")
    p.add_argument("--page", "--readme", dest="readme", metavar="PAGE", default=str(PAGE),
                   help="the page to rewrite (default docs/releases.md; --readme is its old name)")
    actions = p.add_subparsers(dest="action", required=True)
    a = actions.add_parser("add", help="add an entry from a JSON file (- for stdin), or replace the one with its id")
    a.add_argument("entry")
    actions.add_parser("render", help="rewrite the releases page's section from the list, and the README's dropdowns")
    actions.add_parser("check", help="exit 1 when the releases page's section or the README's dropdowns are out of date")
    inv = actions.add_parser("inventory", help="print the compact released-tool inventory")
    inv.add_argument("--json", action="store_true", help="print inventory records as JSON instead of Markdown")
    actions.add_parser("list", help="one line per release, in the section's order")
    for name, text in (("pin", "show this entry first, above newer ones"), ("unpin", "stop showing this entry first")):
        actions.add_parser(name, help=text).add_argument("id")


CLONE_HINT = ("it reads the repository's docs/releases.json and docs/releases.md, which an installed package does not have: "
              "run it from a clone (git clone https://github.com/ChaseHendrick/Scrolls), or give --list and --page")


def run(args):
    if not Path(args.registry).is_file():
        print(f"releases: no release list at {args.registry}; {CLONE_HINT}", file=sys.stderr)
        return 2
    # The README's dropdowns belong to this repository's own list and page, not to files named with --list or --page.
    own = Path(args.registry).resolve() == REGISTRY and Path(args.readme).resolve() == PAGE
    try:
        if args.action == "check":
            problems = check(args.registry, args.readme) + (check_front() if own else [])
            for problem in problems:
                print(problem, file=sys.stderr)
            return 1 if problems else 0
        registry = json.loads(Path(args.registry).read_text(encoding="utf-8"))
        if args.action == "inventory":
            items = inventory(registry)
            print(json.dumps(items, ensure_ascii=False, indent=2) if args.json else render_inventory(items))
            return 0
        if args.action == "list":
            pinned = validate_list(registry).get("pinned", [])
            for e in ordered(registry["releases"], pinned):
                print(f"{e['released']}  {e['id']:<24} {e['title']}" + ("  (pinned)" if e["id"] in pinned else ""))
                for t in e.get("tools", []):
                    print(f"{t['released']}    {t['id']:<22} {t['name']}  (in {e['id']})")
            return 0
        if args.action in ("pin", "unpin"):
            registry = pin(registry, args.id, on=args.action == "pin")
        if args.action == "add":
            raw = sys.stdin.read() if args.entry == "-" else Path(args.entry).read_text(encoding="utf-8")
            registry, action = upsert(registry, json.loads(raw))
            entry_id = json.loads(raw)["id"]
        write(args.registry, args.readme, registry)
        if own:
            write_front()
            for problem in check_front():       # such as a new release that has no row in the README yet
                print(problem, file=sys.stderr)
        out = {"releases": len(registry["releases"]), "readme": args.readme}
        if args.action == "add":
            out.update(id=entry_id, action=action)
        print(json.dumps(out))
        return 0
    except (OSError, ValueError) as exc:
        print(f"releases: {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit releases", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
