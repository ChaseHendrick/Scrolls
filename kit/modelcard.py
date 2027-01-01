"""Model card form for ink and surface models: license, training scans, input layout, how to run it; says what is
missing.

The card is an ordinary Hugging Face README.md. What the Hub already has a key for stays in the front matter (license,
base_model, library_name, pipeline_tag, datasets); what only a scroll model needs sits in one fenced JSON block whose
opening line is ```json scroll-model-card. Form and reasons: docs/standards/model-card.md.

Each finding is one line, KIND FIELD MESSAGE:

  MISSING      the field is absent or empty
  PLACEHOLDER  template text was left in
  UNKNOWN      the author wrote "unknown": an honest answer, and still a gap
  WRONG        the value cannot be right (a short sha256, a voxel size in millimeters, a misspelled key)
  CONFLICT     two statements in the card disagree (a training scroll also held out, a range the dtype cannot hold)
  CHECK        two statements may disagree and a person must look (a license against its sources); "explained" answers it
  NOTE         worth knowing; not a gap

    python -m kit.modelcard check PATH [--json]      PATH is a README.md or a folder that holds one
    python -m kit.modelcard template
    python -m kit.modelcard selftest

Exit codes: 0 complete, 1 gaps, 2 unreadable. It reads what a card says and cannot tell whether that is true. Not legal
advice. An ink map is model output, not a reading. Standard library only, no network.
"""
import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path, PurePosixPath

VERSION = "0.1"
SPEC = "docs/standards/model-card.md"
INFO = ["json", "scroll-model-card"]
GAPS = ("MISSING", "PLACEHOLDER", "UNKNOWN", "WRONG", "CONFLICT", "CHECK")
MAX_BYTES = 4_000_000

# License identifiers of the Hugging Face Hub, https://huggingface.co/docs/hub/repositories-licenses (1 Jan 2027).
LICENSES = frozenset("""
apache-2.0 mit openrail bigscience-openrail-m creativeml-openrail-m bigscience-bloom-rail-1.0 bigcode-openrail-m
afl-3.0 artistic-2.0 bsl-1.0 bsd bsd-2-clause bsd-3-clause bsd-3-clause-clear c-uda cc cc0-1.0 cc-by-2.0 cc-by-2.5
cc-by-3.0 cc-by-4.0 cc-by-sa-3.0 cc-by-sa-4.0 cc-by-nc-2.0 cc-by-nc-3.0 cc-by-nc-4.0 cc-by-nd-4.0 cc-by-nc-nd-3.0
cc-by-nc-nd-4.0 cc-by-nc-sa-2.0 cc-by-nc-sa-3.0 cc-by-nc-sa-4.0 cdla-sharing-1.0 cdla-permissive-1.0
cdla-permissive-2.0 wtfpl ecl-2.0 epl-1.0 epl-2.0 etalab-2.0 eupl-1.1 eupl-1.2 agpl-3.0 gfdl gpl gpl-2.0 gpl-3.0 lgpl
lgpl-2.1 lgpl-3.0 isc h-research intel-research lppl-1.3c ms-pl apple-ascl apple-amlr mpl-2.0 odc-by odbl openmdw-1.0
openmdw-1.1 openrail++ osl-3.0 postgresql ofl-1.1 ncsa unlicense zlib pddl lgpl-lr deepfloyd-if-license
fair-noncommercial-research-license llama2 llama3 llama3.1 llama3.2 llama3.3 llama4 grok2-community gemma
""".split())
_RESEARCH_ONLY = {"fair-noncommercial-research-license", "h-research", "intel-research", "apple-amlr",
                  "deepfloyd-if-license"}
_OWN_TERMS = ("llama", "gemma", "grok2", "openrail", "bigscience", "creativeml", "bigcode")
_SHARE_ALIKE = ("gpl", "agpl", "lgpl", "gfdl", "odbl", "cdla-sharing")

KINDS = ("surface-volume", "ct-volume", "other")
ORDERS = ("forward", "reversed", "test-both", "no-effect", "not-applicable")
DTYPES = {"uint8": (0, 255), "int8": (-128, 127), "uint16": (0, 65535), "int16": (-32768, 32767),
          "float16": None, "bfloat16": None, "float32": None, "float64": None}
VOXEL_UM = (0.3, 200.0)              # micrometers; outside it a voxel size is a wrong unit or a slip
VOXEL_TOLERANCE = 0.05               # a training voxel this close to the inference range counts as inside it
EXPLAINABLE = ("license", "voxel_um")

# The required fields, the one reason a user needs each, and where the front matter holds it.
REQUIRED = {
    "license": "what a user may do with the weights (front matter)",
    "scroll_model_card": "the version of this form",
    "weights": "which files the card is about",
    "weights[].file": "which file to load",
    "weights[].sha256": "shows that the file is the one described",
    "base_models": "what the model started from or learned from ([] when nothing)",
    "base_models[].name": "where the parent's own terms and training data can be read",
    "base_models[].license": "the parent's terms can limit this model",
    "training.volumes": "a score on a scroll it trained on is not a test",
    "training.volumes[].scroll": "a score on a scroll it trained on is not a test",
    "training.volumes[].scan_id": "one scroll has several scans, with different energy and voxel size",
    "training.volumes[].voxel_um": "the voxel size the model learned at",
    "training.data_license": "the terms of the scans and labels can limit the weights",
    "training.label_source": "labels made by another model are not independent truth",
    "training.held_out": "where a fair score can be measured ([] when nothing was held out)",
    "training.held_out[].scroll": "where a fair score can be measured",
    "input.kind": "rendered layers of a surface, or raw CT",
    "input.shape": "the array size the network takes",
    "input.axes": "which axis is depth",
    "input.layers": "how many layers of a surface volume it reads",
    "input.depth_order": "a wrong layer order can hide ink",
    "input.dtype": "the type of the stored values",
    "input.value_range": "the values it expects before normalization",
    "input.normalization": "a wrong divisor gives saturated maps that look like output",
    "input.voxel_um": "the voxel sizes it should be run at",
    "output.meaning": "what the numbers mean, and which way is ink or surface",
    "output.is_a_reading": "must be false: a map is model output, not a reading",
    "run": "one command that starts from the files named here",
    "known_failures": "where not to trust it",
}
_KEYS = {
    "": {"scroll_model_card", "weights", "base_models", "training", "input", "output", "run", "known_failures",
         "explained"},
    "weights[]": {"file", "sha256"},
    "base_models[]": {"name", "license"},
    "training": {"volumes", "data_license", "label_source", "held_out"},
    "training.volumes[]": {"scroll", "scan_id", "voxel_um", "part"},
    "training.held_out[]": {"scroll", "scan_id", "part"},
    "input": {"kind", "shape", "axes", "layers", "depth_order", "dtype", "value_range", "normalization", "voxel_um"},
    "output": {"meaning", "is_a_reading"},
    "explained": set(EXPLAINABLE),
}
_LEFTOVER = re.compile(r"FILL_IN|\[?More Information Needed\]?", re.I)
_LEFTOVER_ALONE = re.compile(r"(todo|tbd|fixme|xxx+|\.\.\.|\?+|-+|n/a|lorem ipsum.*)", re.I)
_UNKNOWN = re.compile(r"unknown\b|not known\W*$", re.I)
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")      # zero-width characters: not an answer
_SHA = re.compile(r"[0-9a-fA-F]{64}")
_EMPTY_SHA = hashlib.sha256(b"").hexdigest()
_NAMES = {"scroll1": "paris4", "scroll2": "paris3", "scroll3": "332", "scroll4": "1667", "scroll5": "172"}


class ModelCardError(ValueError):
    """The card cannot be read, so nothing is said about its content (exit 2)."""


# --- front matter: the small part of YAML a card needs; the rest is refused, never guessed -------------------------

_FM_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_.-]*):(?:\s+(.*))?$")
_FM_READ = ("license", "license_name", "license_link", "base_model", "library_name", "pipeline_tag", "datasets")


def _scalar(text, line):
    text = text.strip()
    if text[:1] in ("'", '"'):
        q = text[0]
        m = re.fullmatch(re.escape(q) + r"([^'\"\\]*)" + re.escape(q) + r"\s*(#.*)?", text)
        if not m:
            raise ModelCardError(f"front matter line {line}: this quoted value is outside what the checker reads")
        return m.group(1)
    text = re.split(r"(?:^|\s)#", text, maxsplit=1)[0].strip()
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text[0] in "&*!{}[]|>%@`," or ": " in text or text.endswith(":"):
        raise ModelCardError(f"front matter line {line}: {text[:40]!r} is outside what the checker reads; put plain "
                             "text, or quote it")
    if text.lower() in ("yes", "no", "true", "false", "on", "off"):
        raise ModelCardError(f"front matter line {line}: {text!r} is a yes/no value in YAML; quote it if it is a name")
    return text


def _value(first, rest, line):
    """The value of a key the checker reads: a scalar, [a, b], or a list of '- item' lines."""
    body = [(n, s) for n, s in rest if s.strip() and not s.lstrip().startswith("#")]
    head = (first or "").strip()
    if head.startswith("["):
        m = re.fullmatch(r"\[([^\[\]{}'\"]*)\]\s*(#.*)?", head)
        if not m or body:
            raise ModelCardError(f"front matter line {line}: write this list as plain [a, b] or as '- item' lines")
        return [_scalar(x, line) for x in m.group(1).split(",") if x.strip()]
    one = _scalar(head, line) if head else None
    if not body:
        return one
    if one is not None:
        raise ModelCardError(f"front matter line {body[0][0]}: a value that runs over several lines; put it on one")
    out = []
    for n, s in body:
        m = re.fullmatch(r"\s*-\s+(.*)", s)
        if not m:
            raise ModelCardError(f"front matter line {n}: expected '- item', got {s.strip()[:40]!r}")
        out.append(_scalar(m.group(1), n))
    return out


def front_matter(text):
    """({key: value}, [keys present but not read], body line number). ({}, [], 1) when the card has no front matter."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return {}, [], 1
    end = next((i for i, s in enumerate(lines[1:], 1) if s.rstrip() == "---"), None)
    if end is None:
        raise ModelCardError("front matter opens with --- on line 1 and never closes")
    found, order = {}, []
    key = None
    for n, s in enumerate(lines[1:end], 2):
        if "\t" in s:
            raise ModelCardError(f"front matter line {n}: a tab; YAML wants spaces")
        if not s.strip() or s.startswith("#"):
            continue
        if s[0] == " " or s.startswith("- ") or s.rstrip() == "-":
            if key is None:
                raise ModelCardError(f"front matter line {n}: {s.strip()[:40]!r} belongs to no key")
            found[key][2].append((n, s))
            continue
        m = _FM_KEY.fullmatch(s.rstrip())
        if not m:
            raise ModelCardError(f"front matter line {n}: expected 'key: value', got {s.strip()[:40]!r}")
        key = m.group(1)
        if key in found:
            raise ModelCardError(f"front matter line {n}: {key} is given twice")
        found[key] = (n, m.group(2), [])
        order.append(key)
    out = {k: _value(found[k][1], found[k][2], found[k][0]) for k in order if k in _FM_READ}
    return out, [k for k in order if k not in _FM_READ], end + 2


# --- the block ------------------------------------------------------------------------------------------------------

def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ModelCardError(f"the scroll-model-card block gives {k!r} twice")
        out[k] = v
    return out


def _constant(name):
    raise ModelCardError(f"the scroll-model-card block holds {name}, which is not JSON")


def _fences(text, first=1):
    """(info, body, first line, last line) of each fenced code block from line `first` on."""
    lines = text.split("\n")
    i = first - 1
    while i < len(lines):
        m = re.fullmatch(r" {0,3}(`{3,}|~{3,})([^`]*)", lines[i].rstrip())
        if not m:
            i += 1
            continue
        mark = m.group(1)
        close = re.compile(r" {0,3}" + re.escape(mark[0]) + "{%d,}" % len(mark))
        j = next((j for j in range(i + 1, len(lines)) if close.fullmatch(lines[j].rstrip())), None)
        if j is None:
            if m.group(2).split() == INFO:
                raise ModelCardError(f"line {i + 1}: the scroll-model-card block never closes")
            return
        yield m.group(2).split(), "\n".join(lines[i + 1:j]), i + 1, j + 1
        i = j + 1


def find_block(text, first=1):
    """(block or None, first line, last line, hint)."""
    got, hint = [], ""
    for info, body, a, b in _fences(text, first):
        if info == INFO:
            got.append((body, a, b))
        elif '"scroll_model_card"' in body:
            hint = f"; the fence on line {a} looks like it: open it with ```{' '.join(INFO)}"
    if not got:
        return None, 0, 0, hint
    if len(got) > 1:
        raise ModelCardError(f"two scroll-model-card blocks (lines {got[0][1]} and {got[1][1]}); keep one")
    body, a, b = got[0]
    try:
        block = json.loads(body, object_pairs_hook=_pairs, parse_constant=_constant)
    except ModelCardError:
        raise
    except json.JSONDecodeError as exc:
        raise ModelCardError(f"line {a + exc.lineno}: the scroll-model-card block is not JSON: {exc.msg}") from None
    except (ValueError, RecursionError) as exc:
        raise ModelCardError(f"line {a}: the scroll-model-card block cannot be read: {exc}") from None
    if not isinstance(block, dict):
        raise ModelCardError(f"line {a}: the scroll-model-card block must be a JSON object")
    return block, a, b, hint


# --- the rules -----------------------------------------------------------------------------------------------------

def license_id(text):
    """A license as its Hub identifier ('CC BY-NC 4.0' gives cc-by-nc-4.0), or None when it is not one."""
    low = re.sub(r"[\s_]+", "-", str(text).strip().lower())
    return low if low in LICENSES else None


def _limits(lid):
    """The limits a license sets that a more open license on the weights may not keep."""
    out = set()
    if "-nc" in lid or lid in _RESEARCH_ONLY:
        out.add("noncommercial")
    if "-nd" in lid:
        out.add("no derivatives")
    if "-sa-" in lid or lid.startswith(_SHARE_ALIKE):
        out.add("share alike")
    if lid.startswith(_OWN_TERMS) or lid == "cc":
        out.add("its own terms")
    return out


def scroll_key(name):
    """One spelling for a scroll: 'PHerc. Paris 4', 'PHercParis4' and 'Scroll 1' agree."""
    s = re.sub(r"[^a-z0-9]", "", str(name).lower())
    s = re.sub(r"^pherc", "", s)
    s = _NAMES.get(s, s)
    m = re.fullmatch(r"0*(\d+)(.*)", s)
    return m.group(1) + m.group(2) if m else s


def _finite(v):
    """Is v a number that a float can hold? An integer of hundreds of digits is not."""
    try:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except OverflowError:
        return False


def _bare(text):
    """Text without the spaces around it and without characters nobody can see."""
    return _INVISIBLE.sub("", text).strip()


def _say(text, file=None):
    """Print text; what the output's encoding cannot hold is written as an escape."""
    file = file or sys.stdout
    enc = getattr(file, "encoding", None) or "utf-8"
    print(text.encode(enc, "backslashreplace").decode(enc), file=file)


def voxel_problem(v):
    """None for a plausible voxel size in micrometers, else what is wrong with it."""
    if not _finite(v):
        return f"{repr(v)[:60]} is not a number of micrometers"
    if v <= 0:
        return f"{v} is not a voxel size"
    if VOXEL_UM[0] <= v <= VOXEL_UM[1]:
        return None
    for unit, um in (("millimeters", 1e3), ("meters", 1e6), ("nanometers", 1e-3)):
        if VOXEL_UM[0] <= v * um <= VOXEL_UM[1]:
            return f"{v} looks like {unit}; give micrometers ({v * um:g}?)"
    return f"{v} micrometers is outside {VOXEL_UM[0]:g} to {VOXEL_UM[1]:g}"


class _Report:
    def __init__(self):
        self.items = []
        self.explained = {}

    def add(self, kind, field, message):
        self.items.append({"kind": kind, "field": field, "message": message})

    def check(self, field, message):
        """A CHECK, or a NOTE when the card's "explained" answers it."""
        why = self.explained.get(field)
        if why:
            self.add("NOTE", field, f"{message}. The card explains: {why}")
        else:
            self.add("CHECK", field, message)


def _why(path):
    return REQUIRED.get(re.sub(r"\[\d+\]", "[]", path), "optional, and given without a value")


def _leaf(rep, path, holder, key, kinds, what):
    """holder[key] when it is a usable answer of one of `kinds`; else one finding and None."""
    v = holder.get(key)
    if v is None or (isinstance(v, str) and not _bare(v)):
        rep.add("MISSING", path, _why(path) + ("" if key not in holder or v is not None else
                                                '; null is no answer, write "unknown"'))
        return None
    if isinstance(v, str):
        if _LEFTOVER.search(v) or _LEFTOVER_ALONE.fullmatch(_bare(v)):
            rep.add("PLACEHOLDER", path, f"not filled in: {v[:60]!r}")
            return None
        if _UNKNOWN.match(_bare(v)):
            rep.add("UNKNOWN", path, f"the author does not know; a user needs it: {_why(path)}")
            return None
    if not isinstance(v, kinds) or (isinstance(v, bool) and bool not in (kinds if isinstance(kinds, tuple)
                                                                        else (kinds,))):
        rep.add("WRONG", path, f"expected {what}, got {json.dumps(v)[:60]}")
        return None
    return v


def _extra(rep, path, obj):
    for k in obj:
        if k not in _KEYS[re.sub(r"\[\d+\]", "[]", path)]:
            rep.add("WRONG", f"{path}.{k}".lstrip("."), "not a field of this form (a misspelling?)")


def _optional(rep, path, holder, key):
    """An optional text field: None when absent, a finding when it is there and is not text."""
    return _leaf(rep, f"{path}.{key}", holder, key, str, "text in quotes") if key in holder else None


def _rows(rep, path, holder, key, empty_ok):
    """The list of objects at holder[key], as [(path, object)], or None when there is no usable list."""
    rows = _leaf(rep, path, holder, key, list, "a list of objects")
    if rows is None:
        return None
    if not rows and not empty_ok:
        rep.add("MISSING", path, f"the list is empty: {_why(path)}")
        return None
    out = []
    for i, r in enumerate(rows):
        if isinstance(r, dict):
            _extra(rep, f"{path}[{i}]", r)
            out.append((f"{path}[{i}]", r))
        elif isinstance(r, str) and _LEFTOVER.search(r):
            rep.add("PLACEHOLDER", f"{path}[{i}]", f"not filled in: {r[:60]!r}")
        else:
            rep.add("WRONG", f"{path}[{i}]", f"expected an object, got {json.dumps(r)[:60]}")
    return out


def _section(rep, key, block):
    """A part of the block. An absent one is {}, so each of its fields is then named as missing."""
    if block.get(key) is None:
        return {}
    obj = _leaf(rep, key, block, key, dict, "an object")
    if obj is None:
        return None
    _extra(rep, key, obj)
    return obj


def _license(rep, path, text):
    """The Hub identifier of one stated license, or None after a finding ('other: NAME' is allowed and uncompared)."""
    if re.match(r"other\s*:\s*\S", text, re.I):
        rep.check("license", f"{path} is {text!r}: the checker cannot compare it, so read its terms")
        return None
    lid = license_id(text)
    if lid is None:
        rep.add("WRONG", path, f"{text[:60]!r} is not a Hugging Face license identifier; use one, or 'other: NAME'")
    return lid


def _check_license(rep, fm, sources):
    """The card's license, then each source license against it."""
    lic = fm.get("license")
    for v in lic if isinstance(lic, list) and lic else [lic]:
        v = _leaf(rep, "license", {} if v is None else {"license": v}, "license", str, "a license identifier")
        if v is None:
            continue
        if v.strip().lower() == "other":
            for k in ("license_name", "license_link"):
                if not fm.get(k):
                    rep.add("MISSING", k, "license: other needs a name and a link (front matter)")
            if sources:
                rep.check("license", "license is 'other': the checker cannot compare it with "
                          + ", ".join(f"{p} ({s})" for p, s in sources))
            continue
        lid = license_id(v)
        if lid is None or lid != v:
            rep.add("WRONG", "license", f"{v[:60]!r} is not a Hugging Face license identifier"
                    + (f"; write {lid}" if lid else ""))
            if lid is None:
                continue
        for path, src in sources:
            has = _limits(src)
            lost = sorted((has - _limits(lid)) | (has & {"no derivatives"})
                          | (has & {"share alike", "its own terms"} if src != lid else set()))
            if lost:
                rep.check("license", f"the card says {lid} and {path} says {src} ({', '.join(lost)}): check that the "
                          "weights may carry the card's license (not legal advice)")


def _check_weights(rep, block, folder):
    seen = {}
    for path, r in _rows(rep, "weights", block, "weights", False) or []:
        name = _leaf(rep, path + ".file", r, "file", str, "a file name")
        sha = _leaf(rep, path + ".sha256", r, "sha256", str, "64 hex digits")
        if name and (PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or "\\" in name):
            rep.add("WRONG", path + ".file", f"{name[:60]!r} is not a path inside the model folder")
            name = None
        if sha is None:
            continue
        sha = sha.strip().lower()
        if not _SHA.fullmatch(sha):
            rep.add("WRONG", path + ".sha256", f"a sha256 is 64 hex digits; this has {len(sha)} characters")
            continue
        if len(set(sha)) < 4 or sha == _EMPTY_SHA:
            rep.add("WRONG", path + ".sha256", "this is a dummy value or the hash of an empty file")
            continue
        if sha in seen and name != seen[sha]:
            rep.add("CONFLICT", path + ".sha256", f"the same sha256 as {seen[sha]}")
        seen[sha] = name
        if folder is not None and name:
            have = file_sha256(Path(folder) / name)
            if have is None:
                rep.add("NOTE", path + ".file", f"{name} is not in this folder, so its sha256 was not compared")
            elif have != sha:
                rep.add("CONFLICT", path + ".sha256", f"the file in this folder has sha256 {have}")


def file_sha256(path):
    """The sha256 of a file, or the one a Git LFS pointer names; None when there is no such file."""
    path = Path(path)
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        first = fh.read(1 << 20)
        if first.startswith(b"version https://git-lfs.github.com/spec/") and len(first) < 1024:
            m = re.search(rb"^oid sha256:([0-9a-f]{64})$", first, re.M)
            if m:
                return m.group(1).decode()
        while first:
            h.update(first)
            first = fh.read(1 << 20)
    return h.hexdigest()


def _check_bases(rep, block, fm):
    names, sources = [], []
    rows = _rows(rep, "base_models", block, "base_models", True)
    for path, r in rows or []:
        name = _leaf(rep, path + ".name", r, "name", str, "a model name")
        lic = _leaf(rep, path + ".license", r, "license", str, "a license identifier")
        names.append(name)
        if lic:
            lid = _license(rep, path + ".license", lic)
            if lid:
                sources.append((path + ".license", lid))
    front = fm.get("base_model")
    for f in front if isinstance(front, list) else [front]:
        if f and rows is not None and f not in names:
            rep.add("CONFLICT", "base_models", f"the front matter's base_model {f} is not in this list")
    return sources


def _check_training(rep, block):
    sources, sizes = [], []
    tr = _section(rep, "training", block)
    if tr is None:
        return sources, sizes
    train = []
    for path, r in _rows(rep, "training.volumes", tr, "volumes", False) or []:
        scroll = _leaf(rep, path + ".scroll", r, "scroll", str, "a scroll name")
        scan = _leaf(rep, path + ".scan_id", r, "scan_id", str, "the scan's id in quotes")
        vox = _leaf(rep, path + ".voxel_um", r, "voxel_um", (int, float), "a number of micrometers")
        bad = voxel_problem(vox) if vox is not None else None
        if bad:
            rep.add("WRONG", path + ".voxel_um", bad)
        elif vox is not None:
            sizes.append(vox)
        train.append((path, scroll, scan, _optional(rep, path, r, "part")))
    dl = tr.get("data_license")
    for v in dl if isinstance(dl, list) and dl else [dl]:
        v = _leaf(rep, "training.data_license", {} if v is None else {"data_license": v}, "data_license", str,
                  "a license identifier")
        lid = _license(rep, "training.data_license", v) if v else None
        if lid:
            sources.append(("training.data_license", lid))
    _leaf(rep, "training.label_source", tr, "label_source", str, "text")
    held = _rows(rep, "training.held_out", tr, "held_out", True)
    if held == [] and tr.get("held_out") == []:
        rep.add("NOTE", "training.held_out", "nothing was held out, so no score of this model is a test yet")
    for path, r in held or []:
        scroll = _leaf(rep, path + ".scroll", r, "scroll", str, "a scroll name")
        scan, part = _optional(rep, path, r, "scan_id"), _optional(rep, path, r, "part")
        if scroll:
            _overlap(rep, path, scroll, scan, part, train)
    return sources, sizes


def _overlap(rep, path, scroll, scan, part, train):
    for tpath, tscroll, tscan, tpart in train:
        if not tscroll:
            continue
        a, b = scroll_key(scroll), scroll_key(tscroll)
        if a == b:
            if part and tpart and part.strip().lower() != tpart.strip().lower():
                rep.add("NOTE", path, f"{scroll} is also a training scroll ({tpath}), another part of it: a test "
                        "there is not a test on an unseen scroll")
            else:
                rep.add("CONFLICT", path, f"{scroll} is held out and is also a training scroll ({tpath}); if different "
                        'parts were used, say which in "part" on both')
            return
        if scan and tscan and scan.strip() == tscan.strip():
            rep.add("CONFLICT", path, f"scan {tscan} is held out as {scroll} and trained on as {tscroll} ({tpath})")
            return
        pa, pb = re.fullmatch(r"(\d+)[a-z]?", a), re.fullmatch(r"(\d+)[a-z]?", b)
        if pa and pb and pa.group(1) == pb.group(1):
            rep.add("NOTE", path, f"{scroll} and the training scroll {tscroll} may be pieces of one scroll")
            return


def _check_input(rep, block, sizes):
    inp = _section(rep, "input", block)
    if inp is None:
        return
    kind = _leaf(rep, "input.kind", inp, "kind", str, "one of " + ", ".join(KINDS))
    if kind and kind not in KINDS:
        rep.add("WRONG", "input.kind", f"must be one of {', '.join(KINDS)}; got {kind!r}")
        kind = None
    shape = _leaf(rep, "input.shape", inp, "shape", list, "a list such as [1, 1, 17, 128, 128]")
    if shape is not None and not (shape and all(s == "any" or (isinstance(s, int) and not isinstance(s, bool) and s > 0)
                                                for s in shape)):
        left = any(isinstance(s, str) and _LEFTOVER.search(s) for s in shape)
        rep.add("PLACEHOLDER" if left else "WRONG", "input.shape",
                "not filled in" if left else 'each size is a positive whole number or "any"')
        shape = None
    axes = _leaf(rep, "input.axes", inp, "axes", str, "letters such as NCZYX")
    if axes and (not re.fullmatch(r"[NCTZYX]+", axes) or len(set(axes)) != len(axes)):
        rep.add("WRONG", "input.axes", f"use each of N C T Z Y X at most once, in array order (Z is depth); got {axes!r}")
        axes = None
    if axes and shape and len(axes) != len(shape):
        rep.add("CONFLICT", "input.axes", f"{axes} names {len(axes)} axes and input.shape has {len(shape)}")
    elif axes and shape and kind == "surface-volume" and "Z" not in axes:
        rep.add("CONFLICT", "input.axes", f"{axes} has no Z, and a surface volume has a depth axis")
    layers = None
    if kind == "surface-volume" or "layers" in inp or kind is None:
        layers = _leaf(rep, "input.layers", inp, "layers", (int, str), 'a whole number or "any"')
        if layers is not None and layers != "any" and not (isinstance(layers, int) and layers > 0):
            rep.add("WRONG", "input.layers", f'a positive whole number or "any"; got {layers!r}')
            layers = None
    if layers and axes and shape and len(axes) == len(shape) and "Z" in axes and shape[axes.index("Z")] != layers:
        rep.add("CONFLICT", "input.layers", f"layers is {layers} and the Z size in input.shape is "
                f"{shape[axes.index('Z')]}")
    order = _leaf(rep, "input.depth_order", inp, "depth_order", str, "one of " + ", ".join(ORDERS))
    if order and order not in ORDERS:
        rep.add("WRONG", "input.depth_order", f"must be one of {', '.join(ORDERS)}; got {order!r}")
    elif order == "not-applicable" and kind == "surface-volume":
        rep.add("CONFLICT", "input.depth_order", "a surface volume has a layer order; not-applicable is for raw CT")
    elif order in ("forward", "reversed", "test-both") and kind == "ct-volume":
        rep.add("CONFLICT", "input.depth_order", f"{order} is an order of surface layers, and input.kind is ct-volume")
    _check_range(rep, inp)
    _leaf(rep, "input.normalization", inp, "normalization", str, 'text, or "none"')
    _check_voxels(rep, inp, sizes)


def _pair(rep, path, inp, key, what):
    v = _leaf(rep, path, inp, key, list, what)
    if v is None:
        return None
    if any(isinstance(x, str) and _LEFTOVER.search(x) for x in v):
        rep.add("PLACEHOLDER", path, "not filled in")
        return None
    if len(v) != 2 or not all(map(_finite, v)):
        rep.add("WRONG", path, f"expected {what}, got {json.dumps(v)[:60]}")
        return None
    return v


def _check_range(rep, inp):
    dtype = _leaf(rep, "input.dtype", inp, "dtype", str, "one of " + ", ".join(DTYPES))
    if dtype and dtype not in DTYPES:
        rep.add("WRONG", "input.dtype", f"must be one of {', '.join(DTYPES)}; got {dtype!r}")
        dtype = None
    r = _pair(rep, "input.value_range", inp, "value_range", "[lowest, highest]")
    if r is None:
        return
    if r[0] >= r[1]:
        rep.add("WRONG", "input.value_range", f"lowest must be below highest; got {r}")
    elif dtype and DTYPES[dtype]:
        lo, hi = DTYPES[dtype]
        if r[0] < lo or r[1] > hi:
            rep.add("CONFLICT", "input.value_range", f"{dtype} holds {lo} to {hi}, not {r[0]} to {r[1]}")
        elif r[1] <= 1 or r[0] != int(r[0]) or r[1] != int(r[1]):
            rep.add("CONFLICT", "input.value_range", f"{r[0]} to {r[1]} in whole numbers ({dtype}) looks like the range "
                    "after normalization; give the range before it, or the dtype after it")


def _check_voxels(rep, inp, sizes):
    v = _pair(rep, "input.voxel_um", inp, "voxel_um", "[smallest, largest] in micrometers")
    if v is None:
        return
    bad = [b for b in map(voxel_problem, v) if b]
    if bad:
        rep.add("WRONG", "input.voxel_um", "; ".join(bad))
    elif v[0] > v[1]:
        rep.add("WRONG", "input.voxel_um", f"smallest must not exceed largest; got {v}")
    elif sizes and not any(v[0] * (1 - VOXEL_TOLERANCE) <= s <= v[1] * (1 + VOXEL_TOLERANCE) for s in sizes):
        rep.check("voxel_um", f"input.voxel_um {v[0]} to {v[1]} holds none of the training voxel sizes "
                  f"({min(sizes):g} to {max(sizes):g}); training.volumes gives the size the model read, after any "
                  "downsampling")


def _check_rest(rep, block):
    out = _section(rep, "output", block)
    if out is not None:
        _leaf(rep, "output.meaning", out, "meaning", str, "text")
        if _leaf(rep, "output.is_a_reading", out, "is_a_reading", bool, "false") is True:
            rep.add("WRONG", "output.is_a_reading", "must be false: a map is model output, not a reading")
    _leaf(rep, "run", block, "run", str, "one command")
    fails = _leaf(rep, "known_failures", block, "known_failures", list, "a list of sentences")
    if fails == []:
        rep.add("MISSING", "known_failures", 'the list is empty; write what fails, or "unknown"')
    for i, f in enumerate(fails or []):
        _leaf_item(rep, f"known_failures[{i}]", f)


def _leaf_item(rep, path, v):
    if not isinstance(v, str) or not _bare(v):
        rep.add("WRONG", path, "expected a sentence")
    elif _LEFTOVER.search(v) or _LEFTOVER_ALONE.fullmatch(_bare(v)):
        rep.add("PLACEHOLDER", path, f"not filled in: {v[:60]!r}")
    elif _UNKNOWN.match(_bare(v)):
        rep.add("UNKNOWN", path, "the author does not know; a user needs it: " + REQUIRED["known_failures"])


def check_text(text, folder=None):
    """The report of one card's text; `folder` is where its weights may be, to compare their sha256."""
    text = text.replace("\r\n", "\n")
    rep = _Report()
    fm, unread, first = front_matter(text)
    block, a, b, hint = find_block(text, first)
    if first == 1:
        rep.add("MISSING", "front matter", "the --- block at the top, where the Hub reads license")
    if block is None:
        rep.add("MISSING", "scroll-model-card", "the card has no such block, so its fields are missing too" + hint)
    found, block = block is not None, block or {}
    _extra(rep, "", block)
    exp = block.get("explained", {})
    if not isinstance(exp, dict) or any(not isinstance(v, str) or not _bare(v) or _LEFTOVER.search(v)
                                        or _LEFTOVER_ALONE.fullmatch(_bare(v)) or _UNKNOWN.match(_bare(v))
                                        for v in exp.values()):
        rep.add("WRONG", "explained", "an object of field and reason, each a sentence")
    else:
        _extra(rep, "explained", exp)
        rep.explained = exp
    ver = _leaf(rep, "scroll_model_card", block, "scroll_model_card", str, f'"{VERSION}"') if found else None
    if ver and ver != VERSION:
        rep.add("WRONG", "scroll_model_card", f"this checker reads version {VERSION}; the card says {ver!r}")
    sources = _check_bases(rep, block, fm)
    more, sizes = _check_training(rep, block)
    _check_license(rep, fm, sources + more)
    _check_weights(rep, block, folder)
    _check_input(rep, block, sizes)
    _check_rest(rep, block)
    for n, s in enumerate(text.split("\n"), 1):
        m = _LEFTOVER.search(s) if n >= first and not a <= n <= b else None
        if m:
            rep.add("PLACEHOLDER", f"line {n}", f"not filled in: {m.group(0)!r}")
    for k, why in (("library_name", "what loads the file"), ("pipeline_tag", "lets people filter for it")):
        v = fm.get(k)
        if isinstance(v, str) and _LEFTOVER.search(v):
            rep.add("PLACEHOLDER", k, f"not filled in: {v[:60]!r}")
        elif not v:
            rep.add("NOTE", k, f"optional front matter, not given ({why})")
    if unread:
        rep.add("NOTE", "front matter", "not read by this checker: " + ", ".join(unread))
    gaps = sum(i["kind"] in GAPS for i in rep.items)
    return {"ok": gaps == 0, "gaps": gaps, "items": rep.items}


def check(path):
    """The report of a README.md, or of the README.md in a folder."""
    path = Path(path)
    card = path / "README.md" if path.is_dir() else path
    if not card.is_file():
        raise ModelCardError(f"no model card at {card}")
    if card.stat().st_size > MAX_BYTES:
        raise ModelCardError(f"{card} is over {MAX_BYTES} bytes; this is not a model card")
    try:
        text = card.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ModelCardError(f"{card} is not UTF-8 text") from None
    return {"card": str(card), **check_text(text, card.parent)}


# --- the template and the self-test -------------------------------------------------------------------------------

_TEMPLATE = """---
license: FILL_IN              # a Hugging Face identifier, such as cc-by-nc-4.0
library_name: FILL_IN         # optional: what loads the file, such as pytorch
pipeline_tag: FILL_IN         # optional: such as image-segmentation
tags:
- vesuvius-challenge
---

# FILL_IN: the model's name

FILL_IN: two sentences on what it does and when to use it.

Its maps are model output, not a reading.

## Model card data

```json scroll-model-card
{
 "scroll_model_card": "0.1",
 "weights": [
  {"file": "FILL_IN", "sha256": "FILL_IN"}
 ],
 "base_models": [
  {"name": "FILL_IN", "license": "FILL_IN"}
 ],
 "training": {
  "volumes": [
   {"scroll": "FILL_IN", "scan_id": "FILL_IN", "voxel_um": "FILL_IN"}
  ],
  "data_license": "FILL_IN",
  "label_source": "FILL_IN",
  "held_out": [
   {"scroll": "FILL_IN"}
  ]
 },
 "input": {
  "kind": "FILL_IN",
  "shape": ["FILL_IN"],
  "axes": "FILL_IN",
  "layers": "FILL_IN",
  "depth_order": "FILL_IN",
  "dtype": "FILL_IN",
  "value_range": ["FILL_IN", "FILL_IN"],
  "normalization": "FILL_IN",
  "voxel_um": ["FILL_IN", "FILL_IN"]
 },
 "output": {
  "meaning": "FILL_IN",
  "is_a_reading": false
 },
 "run": "FILL_IN",
 "known_failures": ["FILL_IN"]
}
```
"""


def template():
    """The card to paste; every FILL_IN is refused until it is replaced."""
    return _TEMPLATE


def _example():
    """(front matter, block) of a made-up complete card. No such model, scroll or scan exists."""
    fm = {"license": "cc-by-nc-4.0", "library_name": "pytorch", "pipeline_tag": "image-segmentation"}
    block = {
        "scroll_model_card": VERSION,
        "weights": [{"file": "toy.pt", "sha256": hashlib.sha256(b"toy").hexdigest()}],
        "base_models": [{"name": "example/toy-base", "license": "mit"}],
        "training": {
            "volumes": [{"scroll": "Toy Scroll 9001", "scan_id": "19990101000000", "voxel_um": 8.0}],
            "data_license": "cc-by-nc-4.0", "label_source": "drawn by hand for this example",
            "held_out": [{"scroll": "Toy Scroll 9002"}]},
        "input": {"kind": "surface-volume", "shape": [1, 1, 17, 128, 128], "axes": "NCZYX", "layers": 17,
                  "depth_order": "forward", "dtype": "uint8", "value_range": [0, 255],
                  "normalization": "divide by 255", "voxel_um": [7.5, 9.5]},
        "output": {"meaning": "ink score per pixel, 0 to 1, higher is more ink-like", "is_a_reading": False},
        "run": "python toy.py --weights toy.pt --input LAYERS.zarr --out MAP.tif",
        "known_failures": ["Made up: fails on creased sheets."]}
    return fm, block


def render(fm, block):
    """A card's text from its front matter (plain strings) and block."""
    head = "".join(f"{k}: {v}\n" for k, v in fm.items())
    return f"---\n{head}---\n\n# Card\n\n```{' '.join(INFO)}\n{json.dumps(block, indent=1)}\n```\n"


def without(block, path):
    """A copy of a block with one required field removed from it (its first entry, for a field of a list)."""
    out = copy.deepcopy(block)
    at, parts = out, path.split(".")
    for p in parts[:-1]:
        at = at[p[:-2]][0] if p.endswith("[]") else at[p]
    del at[parts[-1]]
    return out


def _set(block, path, value):
    *parts, last = path.split(".")
    at = block
    for p in parts:
        at = at[int(p)] if p.isdigit() else at[p]
    at[int(last) if last.isdigit() else last] = value


FAULTS = (      # (name, front matter change, block path, value, the finding it must raise)
    ("open license over noncommercial data", {"license": "mit"}, None, None, ("CHECK", "license")),
    ("training scroll held out", {}, "training.held_out.0.scroll", "toy-scroll 9001", ("CONFLICT", "training.held_out[0]")),
    ("range outside the dtype", {}, "input.value_range", [0, 65535], ("CONFLICT", "input.value_range")),
    ("not filled in", {}, "output.meaning", "FILL_IN", ("PLACEHOLDER", "output.meaning")),
    ("short sha256", {}, "weights.0.sha256", "abc123", ("WRONG", "weights[0].sha256")),
    ("voxel size in millimeters", {}, "training.volumes.0.voxel_um", 0.008, ("WRONG", "training.volumes[0].voxel_um")),
    ("layers against shape", {}, "input.layers", 21, ("CONFLICT", "input.layers")),
    ("called a reading", {}, "output.is_a_reading", True, ("WRONG", "output.is_a_reading")),
    ("unknown answer", {}, "training.label_source", "unknown", ("UNKNOWN", "training.label_source")),
)


def selftest():
    """Problems of the checker itself, as strings: an empty list when it passes."""
    bad = []
    fm, block = _example()

    def has(f, b, want, name):
        got = [(i["kind"], i["field"]) for i in check_text(render(f, b))["items"]]
        if want not in got:
            bad.append(f"{name}: expected {want[0]} {want[1]}")
    if not check_text(render(fm, block))["ok"]:
        bad.append("the complete example is refused")
    if check_text(template())["ok"]:
        bad.append("the raw template passes")
    for path in REQUIRED:
        f, b = ({k: v for k, v in fm.items() if k != path}, block) if path == "license" else (fm, without(block, path))
        has(f, b, ("MISSING", path.replace("[]", "[0]")), f"{path} removed")
    for name, front, path, value, want in FAULTS:
        b = copy.deepcopy(block)
        if path:
            _set(b, path, value)
        has({**fm, **front}, b, want, name)
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.modelcard", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="say what a model card is missing")
    c.add_argument("path", help="a README.md, or a folder that holds one")
    c.add_argument("--json", action="store_true")
    sub.add_parser("template", help="print the form to paste")
    sub.add_parser("selftest", help="check that the checker catches what it should")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        print(template(), end="")
        return 0
    if a.cmd == "selftest":
        bad = selftest()
        for m in bad:
            print(f"FAIL {m}")
        print(f"modelcard selftest: {'FAIL' if bad else 'PASS'} ({len(REQUIRED)} removed fields, {len(FAULTS)} "
              "planted faults, the raw template)")
        return 1 if bad else 0
    try:
        rep = check(a.path)
    except (ModelCardError, OSError) as exc:
        if a.json:
            print(json.dumps({"card": a.path, "ok": False, "error": str(exc)}, indent=1))
        _say(f"kit modelcard: {exc}", sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        for i in rep["items"]:
            _say(f"{i['kind']:11} {i['field']}  {i['message']}")
        print(f"model card: {'COMPLETE' if rep['ok'] else 'GAPS'} ({rep['gaps']} gap(s); form {SPEC})")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
