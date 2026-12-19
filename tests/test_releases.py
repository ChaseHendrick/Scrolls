"""kit/releases.py: the release list and the README section written from it.

The same file runs in both repositories; the repository check below applies wherever docs/releases.json exists.
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from kit import releases as r

ROOT = Path(__file__).resolve().parent.parent


def entry(**over):
    e = {"id": "demo-tool", "title": "Demo tool", "released": "2026-10-14",
         "summary": "Does one thing on public data (Model output). Not a reading.",
         "commands": ["python -m pip install numpy", "python demo.py --help   # a comment"],
         "details": "Guide: [`docs/demo.md`](docs/demo.md).", "where": "main"}
    e.update(over)
    return {k: v for k, v in e.items() if v is not None}


IMAGE = {"src": "docs/assets/demo/demo-hero.webp", "alt": "Concept illustration of a copper thread through a stack of discs.",
         "caption": "Concept illustration. [Notes](docs/assets/README.md)."}
PACKAGE = {"branch": "submission/progress-2026-10", "commit": "faada83287d39bbd4c7fd88c7ab0e75f3f1ff284",
           "path": "submissions/progress-2026-10"}
README = "# Title\n\nIntro.\n\n## Released tools\n\n" + r.START + "\nold text\n" + r.END + "\n\n## After\n\nKept.\n"


def tool(**over):
    t = {"id": "demo-cmd", "name": "Demo command", "released": "2026-10-14", "version": "weights `demo-v1`",
         "summary": "Scores one thing (Model output). Not a reading.", "command": "python -m kit prizes --json",
         "page": "docs/tools/demo.md", "evidence": "[evidence](docs/demo.md)"}
    t.update(over)
    return {k: v for k, v in t.items() if v is not None}


def group(*tools, **over):
    tools = list(tools) or [tool(), tool(id="other-cmd", name="Other command", released="2026-10-16", version=None,
                                      evidence=None, page="docs/tools/other.md")]
    fields = dict(id="demo-kit", title="Demo kit", released=max(t["released"] for t in tools), commands=["pip install x"],
                  details=None, tools=tools)
    fields.update(over)
    return entry(**fields)


class ValidateTest(unittest.TestCase):
    def test_good_entries_pass(self):
        r.validate(entry())
        r.validate(entry(commands=None, details=None))
        r.validate(entry(where=PACKAGE, details=None))
        r.validate(entry(where=PACKAGE, details="Guide: [README](https://github.com/ChaseHendrick/Scrolls/blob/"
                                                 "faada83287d39bbd4c7fd88c7ab0e75f3f1ff284/README.md)."))
        r.validate(entry(commands=["python -m kit prizes"], summary="Under 5 minutes, see <https://example.org>."))
        r.validate(entry(summary="AUC 0.94 < 0.95 and x<3; see [guide](docs/a.md#b), [site](https://a.b) and [top](#x)."))
        r.validate(entry(commands=["python x.py > out.txt <in.txt", "echo '<b>'"]))
        r.validate(entry(summary="x" * 1700))

    def test_bad_entries_fail(self):
        bad = [entry(id="Demo"), entry(id="-x"), entry(id="a" * 64), entry(title=""), entry(title="a\nb"),
               entry(title="x" * 81), entry(summary="x" * 1701), entry(summary="two\n\nparagraphs"), entry(summary=7), entry(released="14 Oct 2026"),
               entry(released="2026-02-30"), entry(commands="python x"), entry(commands=["a\nb"]),
               entry(commands=["```"]), entry(commands=[""]), entry(commands=["x"] * 13), entry(details="a\nb"),
               entry(summary="a" + chr(0x2014) + "b"), entry(details="en" + chr(0x2013) + "dash"),
               entry(commands=["x " + chr(0x2014)]), entry(summary="hides <!-- releases:end --> a marker"),
               entry(where="develop"), entry(where=dict(PACKAGE, commit="faada83")),
               entry(where=dict(PACKAGE, path="../x")), entry(where=dict(PACKAGE, path="/abs")),
               entry(where=dict(PACKAGE, branch="main")), entry(where=dict(PACKAGE, branch="-x")),
               entry(where=dict(PACKAGE, branch="a..b")), entry(where=dict(PACKAGE, extra=1)),
               entry(unknown="field"), {k: v for k, v in entry().items() if k != "summary"}, ["not", "an", "object"],
               entry(summary="~~~ approximate"), entry(summary="``` x"), entry(summary="<pre> shows the layout"),
               entry(summary="<?xml version"), entry(summary="    indented code"), entry(details="\tTabbed"),
               entry(details="<details> more"),
               entry(where=PACKAGE, commands=["cd pkg && python -m kit " + "autopipeline defaults"]),
               entry(where=PACKAGE, details="Then run python3 -m kit " + "demo."),
               entry(where=PACKAGE, details="Guide: [README](README.md)."), entry(where=PACKAGE, summary="See [x](http://a.b)."),
               entry(title="X tool <img src=x onerror=alert(1)>"),
               entry(summary="A sentence. <details><summary>Show more</summary> And the rest"),
               entry(summary="Read <a href=\"https://evil.example\">the docs"), entry(details="See </details> here"),
               entry(details="See [docs](javascript:alert(document.domain))."), entry(details="See [docs]( JavaScript:x)."),
               entry(summary="See [x](http://a.b)."), entry(summary="See [x](//evil.example/a)."),
               entry(summary="See ![x](data:image/png;base64,AA)."), entry(summary="Open <javascript:alert(1)>."),
               entry(summary="[x]: javascript:alert(1)"), entry(details="Embed <iframe src=https://evil.example>")]
        for e in bad:
            with self.subTest(entry=e), self.assertRaises(r.ReleaseListError):
                r.validate(e)

    def test_image_field(self):
        r.validate(entry(image=IMAGE))
        r.validate(entry(image=dict(IMAGE, src="https://huggingface.co/spaces/a/b/resolve/main/og.png")))
        r.validate(entry(image=dict(IMAGE, caption="Synthetic demo (stand-in tools, no scan data).")))
        r.validate(entry(image=dict(IMAGE, alt="A model's map (not a reading) beside its control")))
        r.validate(entry(where=PACKAGE, details=None, image=dict(IMAGE, caption="Model output, not a reading.")))
        bad = [IMAGE["src"], dict(IMAGE, extra=1), {k: v for k, v in IMAGE.items() if k != "caption"},
               dict(IMAGE, src="docs/other/x.webp"), dict(IMAGE, src="docs/assets/../README.md"),
               dict(IMAGE, src="docs/assets/a/../../x.png"), dict(IMAGE, src="docs/assets/x.svg"),
               dict(IMAGE, src="docs/assets/x.mp4"), dict(IMAGE, src="http://a.b/x.png"), dict(IMAGE, src="//a.b/x.png"),
               dict(IMAGE, src="javascript:alert(1).png"), dict(IMAGE, src="docs/assets/a b.png"),
               dict(IMAGE, src="docs/assets/x.png)"), dict(IMAGE, alt=""), dict(IMAGE, alt="a]b"), dict(IMAGE, alt="*x*"),
               dict(IMAGE, alt="x" * 301), dict(IMAGE, alt="a\nb"), dict(IMAGE, alt="<img src=x onerror=alert(1)>"),
               dict(IMAGE, caption="A copper thread."), dict(IMAGE, caption="concept illustration."),
               dict(IMAGE, caption="Concept illustration *bold*"), dict(IMAGE, caption=" Concept illustration."),
               dict(IMAGE, caption="Concept illustration" + chr(0x2014) + "x"),
               dict(IMAGE, caption="Concept illustration. <details>"), dict(IMAGE, caption="Concept illustration\nx"),
               dict(IMAGE, caption="Concept illustration. [x](javascript:alert(1))"), dict(IMAGE, caption=7)]
        for image in bad:
            with self.subTest(image=image), self.assertRaises(r.ReleaseListError):
                r.validate(entry(image=image))
        with self.assertRaises(r.ReleaseListError):   # a package's caption links are full URLs at its commit
            r.validate(entry(where=PACKAGE, details=None, image=IMAGE))

    def test_list_rejects_duplicates_and_wrong_shape(self):
        for registry in ({"schema_version": 1, "releases": [entry(), entry()]},
                         {"schema_version": 2, "releases": []}, {"releases": []},
                         {"schema_version": 1, "releases": {}}, {"schema_version": 1, "releases": [], "x": 1}):
            with self.subTest(registry=registry), self.assertRaises(r.ReleaseListError):
                r.validate_list(registry)

    def test_pins_name_listed_entries_once(self):
        r.validate_list({"schema_version": 1, "pinned": ["demo-tool"], "releases": [entry()]})
        r.validate_list({"schema_version": 1, "pinned": [], "releases": [entry()]})
        for pinned in (["other"], ["demo-tool", "demo-tool"], "demo-tool", [["demo-tool"]], [7], None):
            with self.subTest(pinned=pinned), self.assertRaises(r.ReleaseListError):
                r.validate_list({"schema_version": 1, "pinned": pinned, "releases": [entry()]})


class RenderTest(unittest.TestCase):
    def test_main_entry(self):
        text = "\n".join(r.render_entry(entry()))
        self.assertEqual(text, "### Demo tool\n\nReleased 14 October 2026.\n\nDoes one thing on public data (Model output). "
                               "Not a reading.\n\n```bash\npython -m pip install numpy\npython demo.py --help   # a comment\n"
                               "```\n\nGuide: [`docs/demo.md`](docs/demo.md).")

    def test_package_entry_links_its_commit(self):
        text = "\n".join(r.render_entry(entry(where=PACKAGE, commands=None, details=None)))
        self.assertIn("Released 14 October 2026 as a reviewed package on branch `submission/progress-2026-10`: "
                      "[`submissions/progress-2026-10/` at commit `faada83`](https://github.com/ChaseHendrick/Scrolls/tree/"
                      "faada83287d39bbd4c7fd88c7ab0e75f3f1ff284/submissions/progress-2026-10).", text)
        self.assertNotIn("```", text)

    def test_image_goes_under_the_title_with_its_caption(self):
        text = "\n".join(r.render_entry(entry(image=IMAGE, commands=None, details=None)))
        self.assertEqual(text, "### Demo tool\n\n![Concept illustration of a copper thread through a stack of discs.]"
                               "(docs/assets/demo/demo-hero.webp)\n\n*Concept illustration. [Notes](docs/assets/README.md).*"
                               "\n\nReleased 14 October 2026.\n\nDoes one thing on public data (Model output). Not a reading.")
        self.assertNotIn("![", "\n".join(r.render_entry(entry())))

    def test_newest_first_and_later_entry_first_on_the_same_day(self):
        registry = {"schema_version": 1, "releases": [entry(id="old", released="2026-09-01"), entry(id="a"),
                                                      entry(id="b"), entry(id="mid", released="2026-10-01")]}
        self.assertEqual([e["id"] for e in r.ordered(registry["releases"])], ["b", "a", "mid", "old"])

    def test_pinned_entries_come_first_in_the_table(self):
        releases = [entry(id="old", title="Old", released="2026-09-01"), entry(id="a", title="A"),
                    entry(id="b", title="B"), entry(id="mid", title="Mid", released="2026-10-01")]
        self.assertEqual([e["id"] for e in r.ordered(releases, ["old"])], ["old", "b", "a", "mid"])
        self.assertEqual([e["id"] for e in r.ordered(releases, ["mid", "a"])], ["mid", "a", "b", "old"])
        lines = r.render({"schema_version": 1, "pinned": ["old"], "releases": releases}).split("\n")
        self.assertEqual(lines[1], r.INTRO)
        self.assertEqual([x.split(" | ")[0] for x in lines if x.startswith("| ") and "---" not in x],
                         ["| Tool", "| Old", "| B", "| A", "| Mid"])
        self.assertEqual(r.intro({"schema_version": 1, "pinned": ["mid", "a"], "releases": releases}), r.INTRO)

    def test_render_is_wrapped_in_the_markers(self):
        block = r.render({"schema_version": 1, "releases": [entry()]})
        lines = block.split("\n")
        self.assertEqual((lines[0], lines[1], lines[-1]), (r.START, r.INTRO, r.END))
        self.assertEqual(r.render({"schema_version": 1, "releases": []}), r.START + "\n" + r.INTRO + "\n" + r.END)


class ApplyTest(unittest.TestCase):
    def test_apply_rewrites_only_the_section(self):
        registry = {"schema_version": 1, "releases": [entry()]}
        out = r.apply(README, registry)
        self.assertTrue(out.startswith("# Title\n\nIntro.\n\n## Released tools\n\n" + r.START + "\n"))
        self.assertTrue(out.endswith(r.END + "\n\n## After\n\nKept.\n"))
        self.assertNotIn("old text", out)
        self.assertIn("| Demo tool | Does one thing on public data (Model output). |", out)
        self.assertEqual(r.apply(out, registry), out)

    def test_apply_needs_one_pair_of_markers_in_order(self):
        registry = {"schema_version": 1, "releases": []}
        for text in ("no markers", r.START + "\n", r.END + "\n", r.END + "\n" + r.START + "\n",
                     README + README):
            with self.subTest(text=text), self.assertRaises(r.ReleaseListError):
                r.apply(text, registry)

    def test_upsert_adds_then_replaces(self):
        registry = {"schema_version": 1, "releases": [entry(id="first")]}
        registry2, action = r.upsert(registry, entry())
        self.assertEqual((action, [e["id"] for e in registry2["releases"]]), ("added", ["first", "demo-tool"]))
        registry3, action = r.upsert(registry2, entry(title="Demo tool 2"))
        self.assertEqual((action, [e["title"] for e in registry3["releases"]]), ("replaced", ["Demo tool", "Demo tool 2"]))
        self.assertEqual(len(registry["releases"]), 1, "the input list is not changed")

    def test_a_pin_belongs_to_the_list_and_survives_a_new_version(self):
        registry = r.pin({"schema_version": 1, "releases": [entry(id="first"), entry()]}, "demo-tool")
        self.assertEqual(r.dumps(registry).split("\n")[1:3], ['  "schema_version": 1,', '  "pinned": ['])
        registry2, action = r.upsert(registry, entry(title="Demo tool 2"))
        self.assertEqual((action, registry2["pinned"]), ("replaced", ["demo-tool"]))
        registry3, _ = r.upsert(registry2, entry(id="newer", released="2026-10-15"))
        self.assertEqual([e["id"] for e in r.ordered(registry3["releases"], registry3["pinned"])],
                         ["demo-tool", "newer", "first"])
        self.assertNotIn("pinned", r.pin(registry3, "demo-tool", on=False))
        self.assertNotIn('"pinned"', r.dumps({"schema_version": 1, "pinned": [], "releases": []}))
        with self.assertRaises(r.ReleaseListError):
            r.pin(registry3, "missing")

    def test_updated_gives_both_files(self):
        registry_text = r.dumps({"schema_version": 1, "releases": []})
        new_registry, new_readme, action = r.updated(registry_text, README, entry(where=PACKAGE, details=None))
        self.assertEqual(action, "added")
        self.assertEqual(json.loads(new_registry)["releases"][0]["where"], PACKAGE)
        self.assertEqual(new_readme, r.apply(README, json.loads(new_registry)))
        self.assertEqual(new_registry, r.dumps(json.loads(new_registry)))


class GroupTest(unittest.TestCase):
    """A grouped entry (Chase, 20 October 2026): command-line tools share one entry, one line each."""

    def test_good_group_passes_and_renders_one_line_per_tool(self):
        lines = r.render_entry(r.validate(group()))
        self.assertEqual(lines[2], "Its tools were released from 14 October 2026 to 16 October 2026; each line gives its "
                                   "tool's date.")
        self.assertIn("- **Demo command** (weights `demo-v1`, released 14 October 2026). Scores one thing (Model output). "
                      "Not a reading. Run `python -m kit prizes --json`; [tool page](docs/tools/demo.md), "
                      "[evidence](docs/demo.md).", lines)
        self.assertIn("- **Other command** (released 16 October 2026). Scores one thing (Model output). Not a reading. "
                      "Run `python -m kit prizes --json`; [tool page](docs/tools/other.md).", lines)
        self.assertLess(lines.index("```"), lines.index(next(x for x in lines if x.startswith("- **Demo"))),
                        "the shared install comes before the tool lines")
        one_day = r.render_entry(group(tool()))
        self.assertIn("Released 14 October 2026.", one_day)

    def test_bad_groups_fail(self):
        bad = [group(released="2026-10-15"), group(tool(), tool()), group(tool(id="demo-kit")),
               group(where=PACKAGE), entry(tools=[]), entry(tools="demo-cmd"), entry(tools=["demo-cmd"]),
               entry(tools=[tool(id=f"cmd-{i}") for i in range(r.MAX_TOOLS + 1)]), group(tool(page="docs/demo.md")), group(tool(page="docs/tools/../x.md")),
               group(tool(command="run `x`")), group(tool(name="**Bold**")), group(tool(extra=1)),
               group(tool(summary=None)), group(tool(command=None)), group(tool(page=None)), group(tool(id="Demo")),
               group(tool(released="2026-02-30"), tool(id="other-cmd", released="2026-10-16")), group(tool(summary="a\nb")), group(tool(summary=" lead")),
               group(tool(summary="x" * 801)), group(tool(evidence="[x](javascript:alert(1))")),
               group(tool(version="a" + chr(0x2014) + "b")), group(tool(summary="<details> hidden"))]
        for e in bad:
            with self.subTest(entry=e), self.assertRaises(r.ReleaseListError):
                r.validate(e)

    def test_a_group_holds_up_to_max_tools(self):
        g = group(*[tool(id=f"cmd-{i}") for i in range(r.MAX_TOOLS)])
        self.assertEqual(len(r.validate(g)["tools"]), r.MAX_TOOLS)

    def test_tool_ids_stay_unique_and_resolvable(self):
        registry = {"schema_version": 1, "pinned": ["demo-kit"], "releases": [entry(id="first"), group()]}
        r.validate_list(registry)
        self.assertEqual([x["id"] for x in r.find(registry, "first") if x], ["first"])
        found, t = r.find(registry, "demo-cmd")
        self.assertEqual((found["id"], t["name"]), ("demo-kit", "Demo command"))
        with self.assertRaises(r.ReleaseListError):
            r.find(registry, "missing")
        for clash in ({"schema_version": 1, "releases": [entry(id="demo-cmd"), group()]},
                      {"schema_version": 1, "releases": [group(), entry(id="demo-cmd")]},
                      {"schema_version": 1, "releases": [group(), dict(group(), id="demo-kit-2")]}):
            with self.subTest(clash=[e["id"] for e in clash["releases"]]), self.assertRaises(r.ReleaseListError):
                r.validate_list(clash)

    def test_add_and_pin_refuse_a_tool_id_and_point_to_its_entry(self):
        registry = {"schema_version": 1, "releases": [group()]}
        with self.assertRaisesRegex(r.ReleaseListError, "a tool in the demo-kit entry"):
            r.upsert(registry, entry(id="demo-cmd"))
        with self.assertRaisesRegex(r.ReleaseListError, "a tool in the demo-kit entry"):
            r.pin(registry, "demo-cmd")
        replaced, action = r.upsert(registry, group(tool(), tool(id="new-cmd", released="2026-10-20")))
        self.assertEqual((action, [t["id"] for t in replaced["releases"][0]["tools"]]), ("replaced", ["demo-cmd", "new-cmd"]))
        with self.assertRaises(r.ReleaseListError):   # an old entry and a group that now holds it as a tool
            r.upsert({"schema_version": 1, "releases": [entry(id="demo-cmd")]}, group())


class IndexTest(unittest.TestCase):
    """The README's compact index (Chase, 25 October 2026): one row per item, its name linked to its guide, kit tools
    in fold-out tables by area."""

    def test_line_page_and_area_are_checked(self):
        r.validate(entry(line="Does one thing.", page="docs/tools/demo.md", area="Viewers and apps"))
        r.validate(group(tool(line="Scores one thing.", area="Scoring and controls")))
        bad = [entry(line=""), entry(line=" Leading space."), entry(line="a" * (r.LINE_LIMIT + 1)),
               entry(line="Two\nlines."), entry(line="A " + chr(0x2014) + " dash."), entry(line="<b>bold</b>"),
               entry(page="docs/demo.md"), entry(page="docs/tools/../x.md"), entry(area="Misc"),
               entry(where=PACKAGE, line="See [guide](docs/a.md)."), entry(where=PACKAGE, line="Run python -m kit prizes."),
               group(tool(area="Misc")), group(tool(line="```bash"))]
        for e in bad:
            with self.subTest(e=e), self.assertRaises(r.ReleaseListError):
                r.validate(e)

    def test_line_falls_back_to_the_summary_first_sentence(self):
        self.assertEqual(r.line(entry()), "Does one thing on public data (Model output).")
        self.assertEqual(r.line(entry(line="Short.")), "Short.")
        self.assertEqual(r.line(entry(summary="No full stop")), "No full stop")
        self.assertEqual(r.line(tool(summary="Reads v1.2 files. Then more.")), "Reads v1.2 files.")

    def test_names_link_to_the_page_or_the_package(self):
        self.assertEqual(r.link(entry(page="docs/tools/demo.md")), "docs/tools/demo.md")
        self.assertEqual(r.link(entry(), "main"), None)
        self.assertEqual(r.link(entry(), PACKAGE), "https://github.com/ChaseHendrick/Scrolls/tree/"
                                                    "faada83287d39bbd4c7fd88c7ab0e75f3f1ff284/submissions/progress-2026-10")
        text = r.render({"schema_version": 1, "releases": [
            entry(page="docs/tools/demo.md", line="One | two."), entry(id="pkg", title="Pkg", where=PACKAGE, details=None)]})
        self.assertIn("| [Demo tool](docs/tools/demo.md) | One \\| two. |", text)
        self.assertIn("| [Pkg](https://github.com/ChaseHendrick/Scrolls/tree/faada83287d39bbd4c7fd88c7ab0e75f3f1ff284/"
                      "submissions/progress-2026-10) |", text)
        self.assertNotIn("```", text, "commands stay on the tool page")
        self.assertNotIn("Released 14 October", text)

    def test_group_tools_are_counted_by_area_and_listed_on_their_page(self):
        # 19 December 2026: the README keeps one short table for a grouped entry, each area with its tool count and a
        # link to its part of docs/releases.md, which lists every tool, one row each.
        g = group(tool(id="b", name="beta", area="Scoring and controls"), tool(id="a", name="Alpha", area="Scoring and controls"),
                  tool(id="z", name="Zed", area="Pipeline and agents"), tool(id="o", name="Odd"),
                  page="docs/tools/cli.md", line="Tools that run from a clone.")
        registry = {"schema_version": 1, "releases": [g, entry()]}
        lines = r.render(registry).split("\n")
        self.assertEqual([x for x in lines if x.startswith("| [") and "docs/releases.md#" in x],
                         ["| [Pipeline and agents](docs/releases.md#pipeline-and-agents) | 1 |",
                          "| [Scoring and controls](docs/releases.md#scoring-and-controls) | 2 |",
                          "| [Other](docs/releases.md#other) | 1 |"])
        self.assertIn("Tools that run from a clone. [Guide](docs/tools/cli.md). Every tool, one line each, is on "
                      "[docs/releases.md](docs/releases.md); each area below opens its part of that page.", lines)
        self.assertLess(lines.index("### " + r.STANDALONE), lines.index("### Demo kit"))
        self.assertNotIn("<details>", lines)
        self.assertFalse([x for x in lines if "tools/demo.md" in x], "the tools are listed on the page, not the README")
        page = r.render_page(registry).split("\n")
        self.assertEqual(page[0], "# " + r.PAGE_TITLE)
        self.assertIn(r.PAGE_NOTE, page)
        self.assertIn("Tools that run from a clone. [Guide](tools/cli.md).", page)
        self.assertEqual([x for x in page if x.startswith("### ")],
                         ["### Pipeline and agents", "### Scoring and controls", "### Other"])
        rows = [x.split(" | ")[0] for x in page if x.startswith("| [")]
        self.assertEqual(rows, ["| [Zed](tools/demo.md)", "| [Alpha](tools/demo.md)",
                                "| [beta](tools/demo.md)", "| [Odd](tools/demo.md)"])
        self.assertIn("| [Zed](tools/demo.md) | Scores one thing (Model output). |", page)
        self.assertEqual(r.area_groups([]), [])

    def test_page_anchors_follow_github_numbering(self):
        # Two grouped entries share area names: GitHub gives the repeated headings -1, and the README links them so.
        g1 = group(tool(id="z", name="Zed", area="Pipeline and agents"), id="kit-one", title="Kit one")
        g2 = group(tool(id="y", name="Why", area="Pipeline and agents"), id="kit-two", title="Kit two",
                   released="2026-10-14")
        text = r.render({"schema_version": 1, "releases": [g1, g2]})
        self.assertIn("| [Pipeline and agents](docs/releases.md#pipeline-and-agents) | 1 |", text)
        self.assertIn("| [Pipeline and agents](docs/releases.md#pipeline-and-agents-1) | 1 |", text)
        self.assertEqual(r.render_group(g1), r.render_group(g1, r._page_sections(
            {"schema_version": 1, "releases": [g1]})[0][1]))

    def test_check_needs_an_entry_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry = {"schema_version": 1, "releases": [entry(page="docs/tools/demo.md")]}
            (root / "releases.json").write_text(r.dumps(registry))
            (root / "README.md").write_text(r.apply(README, registry))
            self.assertIn("docs/tools/demo.md", " ".join(r.check(root / "releases.json", root / "README.md")))
            (root / "docs" / "tools").mkdir(parents=True)
            (root / "docs" / "tools" / "demo.md").write_text("# demo\n")
            self.assertEqual(r.check(root / "releases.json", root / "README.md"), [])


class CommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.registry, self.readme = self.dir / "releases.json", self.dir / "README.md"
        self.registry.write_text(r.dumps({"schema_version": 1, "releases": []}))
        self.readme.write_text(README)

    def call(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = r.main(["--list", str(self.registry), "--readme", str(self.readme), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_no_list_points_to_a_clone(self):
        """An installed package has no docs/: the command says it needs a clone, not a bare file error."""
        self.registry = self.dir / "docs" / "releases.json"
        for action in ("check", "render", "list"):
            code, _, err = self.call(action)
            self.assertEqual(code, 2, action)
            self.assertIn("run it from a clone", err)
        self.assertEqual(self.readme.read_text(), README)

    def test_check_render_add_list(self):
        self.assertEqual(self.call("check")[0], 1)
        self.assertEqual(self.call("render")[0], 0)
        self.assertEqual(self.call("check")[0], 0)
        f = self.dir / "entry.json"
        f.write_text(json.dumps(entry()))
        code, out, _ = self.call("add", str(f))
        self.assertEqual((code, json.loads(out)["action"]), (0, "added"))
        self.assertEqual(self.call("check")[0], 0)
        self.assertIn("| Demo tool |", self.readme.read_text())
        f.write_text(json.dumps(entry(title="Renamed")))
        code, out, _ = self.call("add", str(f))
        self.assertEqual((code, json.loads(out)["action"]), (0, "replaced"))
        self.assertIn("| Renamed |", self.readme.read_text())
        self.assertNotIn("| Demo tool |", self.readme.read_text())
        self.assertIn("demo-tool", self.call("list")[1])

    def test_pin_and_unpin(self):
        self.call("render")
        f = self.dir / "entry.json"
        for e in (entry(id="first", title="First", released="2026-10-01"), entry()):
            f.write_text(json.dumps(e))
            self.call("add", str(f))
        self.assertEqual(self.call("pin", "first")[0], 0)
        text = self.readme.read_text()
        self.assertLess(text.index("| First |"), text.index("| Demo tool |"))
        self.assertEqual(self.call("check")[0], 0)
        self.assertEqual(self.call("list")[1].split("\n")[0], "2026-10-01  first                    First  (pinned)")
        before = (self.registry.read_text(), self.readme.read_text())
        code, _, err = self.call("pin", "missing")
        self.assertEqual((code, before), (2, (self.registry.read_text(), self.readme.read_text())))
        self.assertIn("no entry with that id", err)
        self.assertEqual(self.call("unpin", "first")[0], 0)
        text = self.readme.read_text()
        self.assertIn(r.INTRO, text)
        self.assertLess(text.index("| Demo tool |"), text.index("| First |"))
        self.assertNotIn("pinned", self.registry.read_text())

    def test_hand_edits_are_caught(self):
        self.call("render")
        self.readme.write_text(self.readme.read_text().replace(r.INTRO, r.INTRO + " Edited by hand."))
        code, _, err = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("python -m kit releases render", err)
        self.call("render")
        self.registry.write_text(json.dumps({"schema_version": 1, "releases": []}))   # valid but not written by dumps
        self.assertEqual(self.call("check")[0], 1)

    def test_check_fails_when_a_picture_is_missing(self):
        self.call("render")
        f = self.dir / "entry.json"
        f.write_text(json.dumps(entry(image=IMAGE)))
        self.assertEqual(self.call("add", str(f))[0], 0)
        self.assertNotIn("![", self.readme.read_text(), "the README's table shows no pictures; the tool page does")
        code, _, err = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("docs/assets/demo/demo-hero.webp", err)
        picture = self.dir / "docs" / "assets" / "demo" / "demo-hero.webp"
        picture.parent.mkdir(parents=True)
        picture.write_bytes(b"RIFF")
        self.assertEqual(self.call("check")[0], 0)
        f.write_text(json.dumps(entry(image=dict(IMAGE, src="https://example.org/x.webp"))))
        self.call("add", str(f))
        picture.unlink()
        self.assertEqual(self.call("check")[0], 0, "an https:// picture is not looked for in the tree")

    def test_bad_entry_changes_nothing(self):
        self.call("render")
        before = (self.registry.read_text(), self.readme.read_text())
        f = self.dir / "entry.json"
        f.write_text(json.dumps(entry(summary="a" + chr(0x2014) + "b")))
        code, _, err = self.call("add", str(f))
        self.assertEqual(code, 2)
        self.assertIn("long dash", err)
        self.assertEqual(before, (self.registry.read_text(), self.readme.read_text()))

    def test_group_lists_its_tools_and_check_needs_their_pages(self):
        self.call("render")
        f = self.dir / "entry.json"
        f.write_text(json.dumps(group()))
        self.assertEqual(self.call("add", str(f))[0], 0)
        out = self.call("list")[1].split("\n")
        self.assertEqual(out[:3], ["2026-10-16  demo-kit                 Demo kit",
                                   "2026-10-14    demo-cmd               Demo command  (in demo-kit)",
                                   "2026-10-16    other-cmd              Other command  (in demo-kit)"])
        code, _, err = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("docs/tools/demo.md, docs/tools/other.md", err)
        for name in ("demo", "other"):
            page = self.dir / "docs" / "tools" / f"{name}.md"
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text("# page\n")
        self.assertEqual(self.call("check")[0], 0)
        f.write_text(json.dumps(entry(id="demo-cmd")))
        code, _, err = self.call("add", str(f))
        self.assertEqual(code, 2)
        self.assertIn("a tool in the demo-kit entry", err)

    def test_the_page_is_written_and_checked_like_the_section(self):
        self.call("render")
        page = self.dir / "docs" / "releases.md"
        self.assertFalse(page.exists(), "a list with no grouped entry needs no page")
        f = self.dir / "entry.json"
        f.write_text(json.dumps(group()))
        self.assertEqual(self.call("add", str(f))[0], 0)
        for name in ("demo", "other"):
            (self.dir / "docs" / "tools" / f"{name}.md").parent.mkdir(parents=True, exist_ok=True)
            (self.dir / "docs" / "tools" / f"{name}.md").write_text("# page\n")
        self.assertEqual(self.call("check")[0], 0)
        self.assertIn("| [Demo command](tools/demo.md) |", page.read_text())
        page.write_text(page.read_text().replace("Demo command", "Hand-edited command"))
        code, _, err = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("releases.md is not what", err)
        page.unlink()
        code, _, err = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("releases.md is missing", err)
        self.assertEqual(self.call("render")[0], 0)
        self.assertEqual(self.call("check")[0], 0)
        other = self.dir / "elsewhere.md"
        code, _, err = self.call_with_page(other, "check")
        self.assertEqual(code, 1)
        self.assertEqual(self.call_with_page(other, "render")[0], 0)
        self.assertEqual(other.read_text(), page.read_text())

    def call_with_page(self, page, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = r.main(["--list", str(self.registry), "--readme", str(self.readme), "--page", str(page), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_kit_command_is_registered(self):
        from kit import cli
        args = cli.build_parser().parse_args(["releases", "--list", str(self.registry), "--readme", str(self.readme), "check"])
        self.assertIs(args.func, r.run)


class RepositoryTest(unittest.TestCase):
    def test_readme_section_matches_the_list(self):
        if not (ROOT / "docs" / "releases.json").is_file():
            self.skipTest("this repository keeps no release list")
        self.assertEqual(r.check(ROOT / "docs" / "releases.json", ROOT / "README.md"), [])

    def test_repository_check_fails_on_a_stale_page(self):
        # The control: a page that no longer matches the list fails the same check.
        if not (ROOT / "docs" / "releases.json").is_file():
            self.skipTest("this repository keeps no release list")
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "releases.md"
            page.write_text((ROOT / r.PAGE).read_text(encoding="utf-8").replace("| [", "| [Edited ", 1))
            problems = r.check(ROOT / "docs" / "releases.json", ROOT / "README.md", page)
            self.assertEqual(len(problems), 1)
            self.assertIn("is not what", problems[0])

    def test_every_item_has_a_page_a_short_line_and_its_pages_area(self):
        # The README's index stays short and every name opens a guide (Chase, 25 October 2026); an item's area is
        # the Area field of its tool page, so the README and docs/tools/README.md group tools the same way.
        if not (ROOT / "docs" / "releases.json").is_file():
            self.skipTest("this repository keeps no release list")
        registry = json.loads((ROOT / "docs" / "releases.json").read_text(encoding="utf-8"))
        items = [item for e in registry["releases"] for item in (e, *e.get("tools", []))]
        self.assertTrue(items)
        for item in items:
            with self.subTest(item=item["id"]):
                self.assertIn("page", item)
                self.assertIn("area", item)
                page = (ROOT / item["page"]).read_text(encoding="utf-8")
                self.assertIn(f"\n| Area | {item['area']} |\n", page)
                self.assertLessEqual(len(r.line(item)), r.LINE_LIMIT)


if __name__ == "__main__":
    unittest.main()
