"""Vesuvius Radar Space (spaces/vesuvius-radar): scoring stays explainable, lookbacks and views filter as documented,
the API, feed and MCP server answer, and nothing private or secret is in the Space's files. Offline: no source is
fetched and the embedding model is not loaded."""

import datetime as dt
import email.utils
import importlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent / "spaces" / "vesuvius-radar"
NAMES = ("digest", "scanner", "app", "radar_mcp")


def _load():
    """Import the Space's modules under their own names without disturbing other Spaces' modules of the same names
    (another Space may also have a scanner.py or app.py): swap sys.modules in, import, swap the old ones back."""
    saved = {n: sys.modules.pop(n) for n in NAMES if n in sys.modules}
    sys.path.insert(0, str(HERE))
    os.environ["RADAR_DATA"] = tempfile.mkdtemp(prefix="vradar-test-")
    os.environ["RADAR_COLLECT"] = "0"
    os.environ["RADAR_SEMANTIC"] = "0"
    try:
        sc = importlib.import_module("scanner")
        try:
            ap = importlib.import_module("app")
        except ImportError:  # fastapi not installed: the scanner tests still run
            ap = None
        return sc, ap
    finally:
        sys.path.remove(str(HERE))
        for n in NAMES:
            sys.modules.pop(n, None)
        sys.modules.update(saved)


scanner, app = _load()
CFG = json.loads((HERE / "radar.json").read_text())


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def save_together(save):
    """Run save in two threads; the first to swap its file in waits a moment for the other to have written too."""
    second, count, replace = threading.Event(), [], Path.replace

    def slow_replace(p, dest):
        count.append(1)
        if len(count) == 2:
            second.set()
        second.wait(0.5)
        return replace(p, dest)
    with mock.patch.object(Path, "replace", slow_replace), ThreadPoolExecutor(2) as pool:
        for job in [pool.submit(save) for _ in range(2)]:
            job.result()


class ScorerTest(unittest.TestCase):
    def setUp(self):
        self.s = scanner.Scorer(CFG)

    def test_scroll_terms_rank_high_and_parts_sum(self):
        r = self.s.score("Virtual unwrapping of Herculaneum papyrus from micro-CT volumes")
        self.assertGreaterEqual(r["keyword"], 60)
        self.assertIn("Scroll work", r["topics"])
        self.assertEqual(r["keyword"], max(0, min(100, sum(p for _, p in r["parts"]))))

    def test_weak_terms_need_context(self):
        bare = self.s.score("A compression method for chat transcripts")["keyword"]
        ctx = self.s.score("A lossless compression method for 3D CT volumes")
        self.assertEqual(bare, 0)
        self.assertGreater(ctx["keyword"], 0)
        self.assertIn("Compression and storage", ctx["topics"])

    def test_short_terms_are_whole_words(self):
        r = self.s.score("We think about linking blinking pinks")
        self.assertNotIn("ink", r["matched"])

    def test_negative_terms_take_points_off(self):
        plain = self.s.score("Deformable image registration of 3D volumes")["keyword"]
        llm = self.s.score("Deformable image registration of 3D volumes with a large language model")
        self.assertLess(llm["keyword"], plain)
        self.assertTrue(any(l.startswith("off-topic") for l, _ in llm["parts"]))

    def test_meaning_alone_cannot_reach_high(self):
        blend = CFG["semantic"]["blend"]
        self.assertLess(round(blend * 100), CFG["bands"]["high"])
        items = [{"keyword": 0, "topics": [], "_text": "x"}]

        class FakeSem:
            ready = True

            def score_many(self, texts, progress=None, what="items"):
                return [{"semantic": 100, "sim": 0.9, "near": "Ink and imaging"} for _ in texts]
        scanner.finish(items, self.s, FakeSem())
        self.assertEqual(items[0]["band"], "medium")
        self.assertIn("Ink and imaging", items[0]["topics"])
        self.assertNotIn("_text", items[0])

    def test_long_unrelated_text_stays_below_high_unless_watched(self):
        class FarSem:
            ready = True

            def score_many(self, texts, progress=None, what="items"):
                return [{"semantic": 0, "sim": 0.65, "near": "Scroll work"} for _ in texts]
        stuffed = "Herculaneum papyri papyrology palimpsest cultural heritage greek latin epigraphy 3d volume " * 6
        spam = scanner.make_item(self.s, source="zenodo", kind="preprint", id="z", title="Ipotesi", url="",
                                 date="2026-10-29T00:00:00Z", text=stuffed)
        villa = scanner.make_item(self.s, source="github", kind="pr", id="v", title="villa #1", url="",
                                  date="2026-10-29T00:00:00Z", text=stuffed, base=30, base_label="ScrollPrize/villa")
        self.assertGreaterEqual(spam["keyword"], 60)
        scanner.finish([spam, villa], self.s, FarSem())
        self.assertEqual((spam["score"], spam["band"]), (59, "medium"))
        self.assertIn("capped", spam)
        self.assertEqual(villa["band"], "high")
        self.assertNotIn("_base", spam)

    def test_items_without_text_keep_keyword_score(self):
        items = [{"keyword": 25, "topics": ["Software releases"]}]
        scanner.finish(items, self.s, None)
        self.assertEqual(items[0]["score"], 25)

    def test_scoring_and_similarity_embed_the_same_text(self):
        it = scanner.make_item(self.s, source="arxiv", kind="paper", id="a", title="T", url="", date="2026-10-29T00:00:00Z",
                               text="word " * 400)
        self.assertEqual(it["_text"], scanner.embed_text(CFG, it["title"], it["summary"]))
        self.assertEqual(len(it["_text"]), CFG["semantic"]["embed_chars"])

    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "numpy is not installed")
    def test_learned_head_file_is_consistent(self):
        import numpy as np
        h = scanner.Head()
        self.assertTrue(h.ready)
        info = h.info
        self.assertEqual(info["meta_features"], scanner.META_FEATURES)
        width = len(scanner.META_FEATURES) + len(info["sources"]) + len(info["kinds"])
        for name in ("full", "meta"):
            self.assertEqual(len(info[name]["coef_meta"]), width)
            cx, cy = np.array(info[name]["cal_x"]), np.array(info[name]["cal_y"])
            self.assertTrue(np.all(np.diff(cx) > 0))  # np.interp needs increasing x; the mapping must be monotone
            self.assertTrue(np.all(np.diff(cy) >= 0) and cy.min() >= 0 and cy.max() <= 100)
        self.assertEqual(len(info["full"]["coef_emb"]), 384)
        ev = info["evaluation"]
        self.assertGreater(ev["full"]["spearman"], ev["rule_score"])  # held-out agreement beats the rule score
        self.assertEqual(sorted(info["sources"]), info["sources"])
        self.assertLessEqual(set(info["sources"]), set(scanner.SOURCES))

    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "numpy is not installed")
    def test_finish_with_learned_head(self):
        import numpy as np
        h = scanner.Head()
        stuffed = "Herculaneum papyri papyrology palimpsest cultural heritage greek latin epigraphy 3d volume " * 6
        villa = scanner.make_item(self.s, source="github", kind="pr", id="v", title="villa #1: VC3D object store",
                                  url="", date="2026-10-29T00:00:00Z", text="Volume Cartographer surfaces", base=30,
                                  base_label="ScrollPrize/villa", state="merged")
        spam = scanner.make_item(self.s, source="zenodo", kind="preprint", id="z", title="Ipotesi", url="",
                                 date="2026-10-29T00:00:00Z", text=stuffed)
        pkg = {"keyword": 25, "topics": [], "source": "pypi", "kind": "package"}

        class VecSem:
            ready = True

            def score_many(self, texts, progress=None, what="items"):
                return [{"semantic": 40, "sim": 0.74, "near": "Scroll work"} for _ in texts]

            def embed(self, texts):
                v = np.ones((len(texts), 384), "float32")
                return v / np.linalg.norm(v, axis=1, keepdims=True)
        scanner.finish([villa, spam, pkg], self.s, VecSem(), head=h)
        self.assertEqual((villa["learned"], spam["learned"], pkg["learned"]), ("full", "full", "meta"))
        for it in (villa, spam, pkg):
            self.assertTrue(0 <= it["score"] <= 100)
            self.assertEqual(it["band"], self.s.band(it["score"]))
            self.assertIn("rule", it)  # the keep gate stays the rule score
            self.assertNotIn("capped", it)
        self.assertEqual(pkg["rule"], 25)
        # Without head.json the rule score stays the final score.
        none = scanner.Head(Path(tempfile.mkdtemp()) / "missing.json")
        self.assertFalse(none.ready)
        items = [{"keyword": 25, "topics": []}]
        scanner.finish(items, self.s, None, head=none)
        self.assertEqual((items[0]["score"], items[0].get("learned")), (25, None))

    def test_scroll_floor_lifts_only_scroll_papers_and_never_lowers(self):
        cfg = self.s.cfg
        def item(**k):
            d = {"learned": "full", "score": 35, "rule": 100, "keyword": 100, "semantic": 100, "source": "arxiv",
                 "matched": ["herculaneum", "papyrus", "ink"]}
            d.update(k)
            return d
        paper = scanner.apply_scroll_floor(cfg, item())
        self.assertEqual((paper["score"], paper["learned_score"], paper["band"]), (68, 35, "high"))
        self.assertIn("lifted", paper)
        again = scanner.apply_scroll_floor(cfg, dict(paper))  # the Space applies it again to stored items at start
        self.assertEqual((again["score"], again["learned_score"]), (68, 35))
        for other in (item(source="github"), item(source="hf"),                   # the head judges these itself
                      item(matched=["papyri", "vesuvius", "papyrus"]),           # generic terms only
                      item(semantic=49),                                         # meaning does not agree
                      item(learned=None),                                        # no learned head: rule score shown
                      item(score=90, rule=60)):                                  # never lowers
            before = other["score"]
            out = scanner.apply_scroll_floor(cfg, other)
            self.assertEqual(out["score"], before)
            self.assertNotIn("lifted", out)
        self.assertTrue(set(cfg["scroll_floor"]["specific"]) <= set(cfg["core"]["terms"]))
        self.assertFalse({"papyrus", "papyri", "vesuvius"} & set(cfg["scroll_floor"]["specific"]))

    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "numpy is not installed")
    def test_vector_cache_survives_a_restart(self):
        import numpy as np
        sem = scanner.Semantic(CFG)
        sem.cache = {"k1": np.ones(384, "float32") / np.sqrt(384)}
        path = Path(tempfile.mkdtemp()) / "vectors.npz"
        sem.save_cache(path)
        again = scanner.Semantic(CFG)
        self.assertEqual(again.load_cache(path), 1)
        self.assertAlmostEqual(float(np.linalg.norm(again.cache["k1"])), 1.0, places=3)
        other = dict(CFG, semantic=dict(CFG["semantic"], model="another/model"))
        self.assertEqual(scanner.Semantic(other).load_cache(path), 0)  # vectors of another model are not reused


    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "numpy is not installed")
    def test_trimming_the_vector_cache_keeps_the_vectors_asked_for(self):
        import numpy as np
        sem = scanner.Semantic(CFG)
        sem._embed_raw = lambda texts: np.ones((len(texts), 384), "float32")
        old = np.full(384, 2, "float32")
        sem.cache = {sem.key("oldest"): old, **{f"k{i}": old for i in range(59_999)}}
        got = sem.embed(["oldest", "new"])           # the new text fills the cache, and "oldest" is the first to go
        self.assertEqual(got[:, 0].tolist(), [2.0, 1.0])
        self.assertLess(len(sem.cache), 60_000)

    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "numpy is not installed")
    def test_two_sources_finishing_together_both_save_the_vectors(self):
        import numpy as np
        sem = scanner.Semantic(CFG)
        sem.cache = {"k1": np.ones(384, "float32")}
        path = Path(tempfile.mkdtemp()) / "vectors.npz"
        save_together(lambda: sem.save_cache(path))
        self.assertEqual(scanner.Semantic(CFG).load_cache(path), 1)

    @unittest.skipIf(app is None, "fastapi not installed")
    def test_two_sources_finishing_together_both_save_the_store(self):
        save_together(app.save_store)
        self.assertIsNotNone(app._load(app.STORE_FILE))


class TextTest(unittest.TestCase):
    def test_clean_and_links(self):
        self.assertEqual(scanner.clean("<p>Caf\\'e &amp; <b>ink</b></p>"), "Cafe & ink")
        links = scanner.code_links("Code at https://github.com/org/repo. Paper at https://example.org/x")
        self.assertEqual(links, ["https://github.com/org/repo"])

    def test_a_scan_is_saved_as_utf8_whatever_the_system_encoding(self):
        out = Path(tempfile.mkdtemp()) / "scan.json"
        code = ("import sys, scanner\n"
                "row = {'state': 'ok', 'read': 1, 'kept': 1, 'ms': 1, 'notes': []}\n"
                "scanner.collect = lambda *a, **k: ([{'title': '\\u03c0\\u03ac\\u03c0\\u03c5\\u03c1\\u03bf\\u03c2', 'score': 1, 'date': ''}], row)\n"
                "sys.exit(scanner.main(['--sources', 'arxiv', '--out', sys.argv[1]]))")
        env = dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")   # an ASCII system encoding
        run = subprocess.run([sys.executable, "-c", code, str(out)], cwd=HERE, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))[0]["title"],
                         "\u03c0\u03ac\u03c0\u03c5\u03c1\u03bf\u03c2")

    def test_unsafe_urls_dropped(self):
        it = scanner.make_item(scanner.Scorer(CFG), source="blog", kind="post", id="x", title="t",
                               url="javascript:alert(1)", date="2026-10-29T00:00:00Z")
        self.assertEqual(it["url"], "")

    def test_config_matches_collectors(self):
        self.assertEqual(set(CFG["sources"]), set(scanner.SOURCES))
        self.assertEqual(set(scanner.COLLECTORS), set(scanner.SOURCES))
        for s in CFG["sources"].values():
            self.assertGreaterEqual(s["every_min"], 15)  # polite to every source

    def test_daily_paper_merges_into_arxiv_row(self):
        rows = [{"id": "arxiv:1", "kind": "paper", "url": "a"},
                {"id": "hfp:1", "kind": "daily-paper", "arxiv": "arxiv:1", "upvotes": 7, "url": "h"}]
        out = scanner.merge_daily_papers(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["upvotes"], 7)

    def test_said_keeps_the_words_of_a_comment(self):
        body = ("<!-- template -->\n> quoted earlier text\n## Update\nI tried **this** on [PHerc0332](https://x.org/a):\n"
                "```py\nprint(1)\n```\n![shot](https://x.org/s.png) ![two](https://x.org/t.png)\nWorks `well`.")
        self.assertEqual(scanner.said(body), "Update I tried this on PHerc0332: [code] [image] Works well.")
        long = scanner.said("word " * 300, 50)
        self.assertTrue(long.endswith("...") and len(long) <= 53)


T0 = dt.datetime(2026, 10, 30, 2, 13, tzinfo=dt.timezone.utc)


def ago_iso(minutes):
    return iso(T0 - dt.timedelta(minutes=minutes))


class GitHubActivityTest(unittest.TestCase):
    """The villa watch credits whoever made an item's latest update, says what it said, and keeps the opener; an
    update it cannot explain is not pinned on an older comment. GitHub is faked: no network."""

    U = "https://api.github.com/repos/ScrollPrize/villa"

    def fake(self):
        user = lambda n: {"login": n}  # noqa: E731
        issue = lambda n, mins_open, mins_upd, who, **kw: dict(  # noqa: E731
            number=n, title=f"Item {n}", body="Label generation methods for surface models", user=user(who),
            html_url=f"https://github.com/ScrollPrize/villa/issues/{n}", created_at=ago_iso(mins_open),
            updated_at=ago_iso(mins_upd), state="open", labels=[], comments=21, **kw)
        pr = lambda n, mins_open, mins_upd, who: dict(  # noqa: E731
            issue(n, mins_open, mins_upd, who), html_url=f"https://github.com/ScrollPrize/villa/pull/{n}", draft=False,
            merged_at=None)
        routes = {
            "/pulls?": [pr(2400, 600, 30, "opener-a"), pr(2401, 5, 5, "opener-b"), pr(2402, 900, 60, "opener-c")],
            "/issues?": [issue(193, 900000, 49, "bruniss"), issue(194, 9000, 300, "opener-d"),
                         {"number": 2400, "pull_request": {"url": "p"}, "updated_at": ago_iso(30)}],
            "/releases?": [],
            "/issues/comments?": [
                {"issue_url": f"{self.U}/issues/193", "user": user("commenter"), "created_at": ago_iso(49),
                 "updated_at": ago_iso(49), "html_url": "https://github.com/ScrollPrize/villa/issues/193#issuecomment-9",
                 "body": "> old text\nHere is a new label set from the PHerc1667 fibers."},
                {"issue_url": f"{self.U}/issues/194", "user": user("early"), "created_at": ago_iso(2000),
                 "updated_at": ago_iso(2000), "html_url": "u", "body": "an older comment"}],
            "/pulls/comments?": [],
            "/issues/events?": [{"event": "labeled", "actor": user("maint"), "created_at": ago_iso(48.5),
                                 "label": {"name": "data"}, "issue": {"number": 193, "html_url": "x"}},
                                {"event": "subscribed", "actor": user("noise"), "created_at": ago_iso(1),
                                 "issue": {"number": 194}}],
            "/pulls/2400/reviews?": [{"user": user("reviewer"), "state": "APPROVED", "body": "",
                                      "submitted_at": ago_iso(30), "html_url": "https://github.com/r"}],
            "/pulls/2400/commits?": [{"author": user("opener-a"), "html_url": "c",
                                      "commit": {"message": "first\n\nbody", "committer": {"date": ago_iso(400)}}}],
            "/pulls/2402/reviews?": [], "/pulls/2402/commits?": [],
        }
        calls = []

        def get(url):
            calls.append(url)
            for k in sorted(routes, key=len, reverse=True):
                if k in url.replace(self.U, ""):
                    return routes[k]
            raise AssertionError("unexpected call " + url)
        return get, calls

    def run_github(self, state):
        get, calls = self.fake()
        orig = scanner._gh_get
        scanner._gh_get = get
        self.addCleanup(setattr, scanner, "_gh_get", orig)
        sc = dict(CFG["sources"]["github"], queries=[])
        items, info = scanner.c_github(sc, {"scorer": scanner.Scorer(CFG), "since": T0 - dt.timedelta(hours=8),
                                            "progress": lambda m: None, "state": state})
        return {i["id"]: i for i in items}, info, calls

    def test_comment_author_and_words_credited_and_opener_kept(self):
        items, info, _ = self.run_github({})
        it = items["github:scrollprize/villa#193"]
        self.assertEqual(it["who"], "bruniss")  # still the opener
        a = it["activity"]
        self.assertEqual((a["what"], a["who"]), ("comment", "commenter"))  # the comment, not the later bare label
        self.assertEqual(a["text"], "Here is a new label set from the PHerc1667 fibers.")
        self.assertTrue(a["url"].endswith("#issuecomment-9"))
        self.assertEqual(a["also"], ["label added"])
        self.assertTrue(scanner.parse_time(a["date"]) < T0)

    def test_approval_found_by_lookup_and_remembered(self):
        state = {}
        items, _, calls = self.run_github(state)
        a = items["github:scrollprize/villa#2400"]["activity"]
        self.assertEqual((a["what"], a["who"]), ("approved", "reviewer"))
        self.assertNotIn("activity", items["github:scrollprize/villa#2401"])  # only opened
        self.assertNotIn("activity", items["github:scrollprize/villa#2402"])  # nothing explains it
        self.assertNotIn("activity", items["github:scrollprize/villa#194"])   # the old comment is not credited
        self.assertEqual(sum("/reviews?" in u for u in calls), 2)  # the lookup budget
        _, _, again = self.run_github(state)
        self.assertEqual(sum("/reviews?" in u or "/commits?" in u for u in again), 0)  # same updated time: remembered

    def test_cut_off_download_is_retried(self):
        import http.client
        import urllib.request
        tries = []

        class Resp:
            headers = {}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"ok": 1}'

        def urlopen(req, timeout=None):
            tries.append(req.full_url)
            if len(tries) == 1:
                raise http.client.IncompleteRead(b"x" * 10)
            return Resp()
        orig, sleep = urllib.request.urlopen, scanner.time.sleep
        urllib.request.urlopen, scanner.time.sleep = urlopen, lambda s: None
        self.addCleanup(setattr, urllib.request, "urlopen", orig)
        self.addCleanup(setattr, scanner.time, "sleep", sleep)
        self.assertEqual(scanner.Fetcher().json("https://api.github.com/x"), {"ok": 1})
        self.assertEqual(len(tries), 2)

    def test_villa_network_error_keeps_the_search_results(self):
        import http.client

        def get(url):
            if "/search/repositories" in url:
                return {"items": [{"full_name": "someone/vesuvius-tools", "html_url": "https://github.com/someone/vesuvius-tools",
                                   "pushed_at": ago_iso(10), "created_at": ago_iso(9000), "description": "Vesuvius Challenge segmentation tools",
                                   "owner": {"login": "someone"}, "topics": []}]}
            raise http.client.IncompleteRead(b"x")
        orig, sleep = scanner._gh_get, scanner.time.sleep
        scanner._gh_get, scanner.time.sleep = get, lambda s: None
        self.addCleanup(setattr, scanner, "_gh_get", orig)
        self.addCleanup(setattr, scanner.time, "sleep", sleep)
        sc = dict(CFG["sources"]["github"], queries=["vesuvius challenge"])
        items, info = scanner.c_github(sc, {"scorer": scanner.Scorer(CFG), "since": T0 - dt.timedelta(hours=8),
                                            "progress": lambda m: None, "state": {}})
        self.assertEqual([i["id"] for i in items], ["github:someone/vesuvius-tools"])
        self.assertIn("ScrollPrize/villa: network error (IncompleteRead)", info["notes"])

    def test_lookup_budget_and_partial_listing(self):
        state = {}
        sc_budget = CFG["sources"]["github"].get("pr_lookups")
        self.assertLessEqual(sc_budget, 3)  # logged out: 60 calls an hour for every listing together
        _, info, calls = self.run_github(state)
        self.assertLessEqual(len(calls), 6 + 2 * sc_budget)
        self.assertFalse(any("HTTP" in n for n in info["notes"]))


class NewsFeedTest(unittest.TestCase):
    """News searches go through the scorer, a story found by several searches is kept once (as the copy that links the
    article and has text), Bing's click counter is unwrapped to the article, Google's outlet suffix comes off the
    title, and a feed that fails is a note while the others still count. The blog's own posts keep their base. Feeds
    are faked: no network."""

    @staticmethod
    def rss(*items, ns=""):
        return f'<?xml version="1.0"?><rss version="2.0"{ns}><channel>' + "".join(items) + "</channel></rss>"

    @staticmethod
    def item(title, link, mins, extra=""):
        when = email.utils.format_datetime(T0 - dt.timedelta(minutes=mins))
        return f"<item><title>{title}</title><link>{link}</link><pubDate>{when}</pubDate>{extra}</item>"

    def run_blog(self, feeds, pages):
        def get(url, *a, **kw):
            body = pages[url]
            if isinstance(body, Exception):
                raise body
            return body.encode()
        if "get" not in vars(scanner.FETCH):
            self.addCleanup(delattr, scanner.FETCH, "get")
        scanner.FETCH.get = get  # an instance attribute shadows the method for this test
        items, info = scanner.c_blog({"feeds": feeds}, {"scorer": scanner.Scorer(CFG), "since": T0 - dt.timedelta(days=2),
                                                        "progress": lambda m: None})
        return items, info

    def test_searches_scored_deduplicated_and_unwrapped(self):
        bing_ns = ' xmlns:News="https://www.bing.com/news/search?q=x"'
        click = "http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fwww.example.org%2fscrolls&amp;mkt=en-us"
        pages = {
            "https://blog/feed": self.rss(self.item("Monthly update", "https://blog/p/october", 60)),
            "https://google/rss": self.rss(
                self.item("Scientists decipher charred Herculaneum scrolls - BBC", "https://news.google.com/rss/articles/A", 90,
                          '<source url="https://www.bbc.com">BBC</source>'),
                self.item("How ancient DNA is rewriting history - Quillette", "https://news.google.com/rss/articles/B", 95,
                          '<source url="https://quillette.com">Quillette</source>'),
                self.item("Old Herculaneum story - BBC", "https://news.google.com/rss/articles/C", 60 * 24 * 5)),
            "https://bing/rss": self.rss(
                self.item("Scientists decipher charred Herculaneum scrolls", click, 80, "<News:Source>Irish Examiner</News:Source>"),
                self.item("Virtual unwrapping reads a Herculaneum papyrus", click, 70,
                          "<News:Source>Irish Examiner</News:Source><description>X-ray CT of the scroll</description>"),
                ns=bing_ns),
            "https://hn/rss": urllib.error.HTTPError("https://hn/rss", 503, "busy", {}, None),
            "https://html/page": "<!doctype html><html><body>not a feed</body></html>",
        }
        feeds = [["Vesuvius Challenge", "https://blog/feed"],
                 {"name": "Google News", "url": "https://google/rss", "search": True},
                 {"name": "Bing News", "url": "https://bing/rss", "search": True},
                 {"name": "Hacker News", "url": "https://hn/rss", "search": True},
                 {"name": "Bing News", "url": "https://html/page", "search": True}]
        items, info = self.run_blog(feeds, pages)
        by = {i["title"]: i for i in items}
        self.assertEqual(by["Monthly update"]["kind"], "post")                       # the blog's own post keeps its base
        self.assertGreaterEqual(by["Monthly update"]["keyword"], CFG["keep_score"])
        story = by["Scientists decipher charred Herculaneum scrolls"]  # outlet suffix off, found once, Bing's direct link kept
        self.assertEqual((story["kind"], story["who"], story["feed"], story["url"]),
                         ("news", "Irish Examiner", "Bing News", "https://www.example.org/scrolls"))
        self.assertEqual(sum(i["title"] == story["title"] for i in items), 1)
        self.assertGreaterEqual(story["keyword"], CFG["keep_score"])
        self.assertLess(by["How ancient DNA is rewriting history"]["keyword"], CFG["keep_score"])   # scored, so dropped
        self.assertNotIn("Old Herculaneum story", by)                                # outside the window
        other = by["Virtual unwrapping reads a Herculaneum papyrus"]
        self.assertEqual((other["url"], other["who"]), ("https://www.example.org/scrolls", "Irish Examiner"))
        self.assertEqual(info["notes"], ["Hacker News: HTTP 503", "Bing News: skipped, the answer was not RSS"])

    def test_discussion_link_any_script_and_the_head_sees_news_as_its_own_source(self):
        pages = {"https://hn/rss": self.rss(
            self.item("Reading the Herculaneum scrolls with X-ray CT", "https://www.example.org/ct", 30,
                      "<comments>https://news.ycombinator.com/item?id=1</comments>"),
            self.item("赫库兰尼姆 卷轴 Herculaneum 2026", "https://www.example.org/zh1", 40),
            self.item("维苏威 卷轴 Herculaneum 2026", "https://www.example.org/zh2", 50))}
        items, _ = self.run_blog([{"name": "Hacker News", "url": "https://hn/rss", "search": True}], pages)
        story = next(i for i in items if i["url"] == "https://www.example.org/ct")
        self.assertEqual(story["discussion_url"], "https://news.ycombinator.com/item?id=1")
        self.assertNotIn("comments", story)                                     # a count on GitHub cards, never a link
        keys = {scanner.news_key("赫库兰尼姆 卷轴 Herculaneum 2026"), scanner.news_key("维苏威 卷轴 Herculaneum 2026")}
        self.assertEqual(len(keys), 2)                                          # two stories, not one "herculaneum 2026"
        sources, kinds = ["arxiv", "blog"], ["post", "news"]
        news = scanner.Head.features({"source": "blog", "kind": "news"}, sources, kinds)
        post = scanner.Head.features({"source": "blog", "kind": "post"}, sources, kinds)
        self.assertEqual((news[-4:-2], post[-4:-2]), ([0.0, 0.0], [0.0, 1.0]))  # the blog's weight is for its own posts

    def test_a_feed_this_host_cannot_resolve_is_a_known_gap_not_a_failing_source(self):
        # Hugging Face Spaces do not resolve www.youtube.com: urllib raises URLError(gaierror) on every check, which
        # marked News, blogs and videos partial ("not healthy") since 2.0.0. Only a feed marked dns_blocked_ok, and only
        # for a DNS failure, is let off; the same feed refused or timing out, or any other feed, still fails the check.
        import socket
        dns = urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))
        refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        yt = {"name": "YouTube", "kind": "video", "dns_blocked_ok": True, "url": "https://yt/feed"}
        _, info = self.run_blog([yt], {"https://yt/feed": dns})
        self.assertIn("not reachable from this host", info["notes"][0])
        self.assertFalse(scanner.notes_bad(info["notes"]))
        _, info = self.run_blog([yt], {"https://yt/feed": refused})
        self.assertEqual(info["notes"], ["YouTube: network error (URLError: [Errno 111] Connection refused)"])
        self.assertTrue(scanner.notes_bad(info["notes"]))
        _, info = self.run_blog([{"name": "Blog", "url": "https://b/feed"}], {"https://b/feed": dns})
        self.assertEqual(info["notes"], ["Blog: network error (URLError: host name did not resolve)"])
        self.assertTrue(scanner.notes_bad(info["notes"]))
        live = next(f for f in CFG["sources"]["blog"]["feeds"] if isinstance(f, dict) and "youtube.com" in f["url"])
        self.assertTrue(live.get("dns_blocked_ok"))
        self.assertTrue(all(not (isinstance(f, dict) and f.get("dns_blocked_ok")) for f in CFG["sources"]["blog"]["feeds"]
                            if f is not live))  # no other feed is let off

    def test_config_reads_news_searches_and_the_scrollprize_org(self):
        feeds = CFG["sources"]["blog"]["feeds"]
        self.assertEqual(feeds[0][0], "Vesuvius Challenge")
        names = {f["name"] for f in feeds[1:] if f.get("search")}
        self.assertEqual(names, {"Google News", "Bing News", "Hacker News"})
        self.assertIn("org:ScrollPrize", CFG["sources"]["github"]["queries"])


@unittest.skipIf(app is None, "fastapi is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        now = dt.datetime.now(dt.timezone.utc)
        sc = scanner.Scorer(CFG)

        def item(i, src, kind, title, mins, **kw):
            it = scanner.make_item(sc, source=src, kind=kind, id=f"{src}:{i}", title=title, url=f"https://example.org/{i}",
                                   date=iso(now - dt.timedelta(minutes=mins)), **kw)
            scanner.finish([it], sc, None)
            it["first_seen"] = iso(now - dt.timedelta(minutes=min(mins, 30)))
            return it
        items = [
            item(1, "arxiv", "paper", "Virtual unwrapping of Herculaneum scrolls from X-ray CT", 3,
                 text="Code at https://github.com/a/b"),
            item(2, "arxiv", "paper", "Ink detection in phase-contrast synchrotron tomography of papyrus", 600),
            item(3, "github", "repo", "someone/vesuvius-tools", 2000, text="Vesuvius Challenge segmentation tools"),
            item(4, "hf", "model", "someone/papyrus-ink-3d", 5000, text="ink detection model for herculaneum papyri"),
            item(5, "journals", "journal article", "Old article on Herculaneum papyri", 60 * 24 * 40),
        ]
        with app.LOCK:
            app.STORE["items"] = {i["id"]: i for i in items}
        cls.c = TestClient(app.app)
        cls.items = items

    def get(self, url, code=200):
        r = self.c.get(url)
        self.assertEqual(r.status_code, code, r.text)
        return r

    def test_lookbacks(self):
        self.assertEqual(self.get("/api/items?since=1m").json()["matched"], 0)
        self.assertEqual(self.get("/api/items?since=5m").json()["matched"], 1)
        self.assertEqual(self.get("/api/items?since=1d").json()["matched"], 2)  # 3 min and 10 h ago; 2000 min is past a day
        self.assertEqual(self.get("/api/items?since=30d").json()["matched"], 4)  # the 40-day item is outside
        self.assertEqual(self.get("/api/items?since=90d").json()["matched"], 4)  # capped at 30 days
        self.get("/api/items?since=yesterday", 400)
        self.get("/api/items?since=0m", 400)

    def test_found_by_radar(self):
        # by=found uses first_seen (at most 30 minutes ago here), so every item but the old one is inside 1h
        self.assertEqual(self.get("/api/items?since=1h&by=found").json()["matched"], 5 - 0)
        self.get("/api/items?by=later", 400)

    def test_views(self):
        r = self.get("/api/items?since=30d&view=research").json()
        self.assertTrue(all(i["source"] in ("arxiv", "journals") for i in r["items"]))
        r = self.get("/api/items?since=30d&view=builders").json()
        kinds = {i["kind"] for i in r["items"]}
        self.assertTrue({"repo", "model"} <= kinds)
        self.assertIn("arxiv:1", [i["id"] for i in r["items"]])  # a paper that links code
        self.get("/api/items?view=nobody", 400)
        blog = {"source": "blog", "topics": []}                  # the team view keeps the blog's posts, not press stories
        self.assertEqual((app.in_view({**blog, "kind": "post"}, "team"), app.in_view({**blog, "kind": "news"}, "team")),
                         (True, False))

    def test_filters_and_sort(self):
        # word search covers titles, summaries and topic names, so the X-ray CT paper (topic Ink and imaging) matches
        r = self.get("/api/items?since=30d&q=ink&sources=arxiv,hf").json()
        self.assertEqual({i["id"] for i in r["items"]}, {"arxiv:1", "arxiv:2", "hf:4"})
        r = self.get("/api/items?since=30d&q=synchrotron&sources=arxiv,hf").json()
        self.assertEqual({i["id"] for i in r["items"]}, {"arxiv:2"})
        r = self.get("/api/items?since=30d&sort=date").json()
        dates = [i["date"] for i in r["items"]]
        self.assertEqual(dates, sorted(dates, reverse=True))
        r = self.get("/api/items?since=30d&ids=github:3,hf:4").json()
        self.assertEqual(r["matched"], 2)
        r = self.get("/api/items?since=30d&has_code=true").json()
        self.assertEqual([i["id"] for i in r["items"]], ["arxiv:1"])

    def test_overview_briefing_counts(self):
        o = self.get("/api/overview?since=7d").json()
        self.assertEqual(o["items"], 4)
        self.assertEqual(sum(sum(b["n"].values()) for b in o["timeline"]["bins"]), 4)
        self.assertEqual(sum(o["score_hist"]), 4)
        self.assertEqual(self.get("/api/overview?since=15m").json()["timeline"]["bin_seconds"], 60)
        b = self.get("/api/briefing?since=30d&min_score=0").json()
        ids = [i["id"] for t in b["topics"].values() for i in t]
        self.assertEqual(len(ids), len(set(ids)))
        c = self.get("/api/counts").json()["lookbacks"]
        self.assertEqual((c["1m"], c["5m"], c["1d"], c["30d"]), (0, 1, 2, 4))

    def test_top_people_count_pieces_of_work(self):
        # Without the meaning model, one person's items from one source on one day are one piece of work, so many small
        # pull requests on one day do not outrank someone with two separate pieces.
        day = "2026-10-28T1"
        many = [{"who": "busy", "source": "github", "kind": "pr", "date": f"{day}{k % 10}:00:00Z", "score": 30} for k in range(9)]
        two = [{"who": "Builder", "source": "github", "kind": "repo", "date": "2026-10-27T10:00:00Z", "score": 80},
               {"who": "builder", "source": "hf", "kind": "model", "date": "2026-10-28T10:00:00Z", "score": 70}]
        rows = app.top_people(many + two + [{"who": "pkg", "source": "pypi", "kind": "package", "date": day + "0:00:00Z", "score": 90}])
        self.assertEqual([r["name"] for r in rows], ["Builder", "busy"])  # names merge across case; packages have no author
        self.assertEqual((rows[0]["works"], rows[0]["items"], rows[0]["value"]), (2, 2, 150))
        self.assertEqual((rows[1]["works"], rows[1]["items"], rows[1]["value"]), (1, 9, 30))
        o = self.get("/api/overview?since=30d").json()
        self.assertEqual(set(o["community"]), {"villa_merged", "new_scroll_repos"})
        self.assertEqual(list(o["top_people"]), [r["name"] for r in o["people"]])

    def test_builders_view_is_called_contributors(self):
        self.assertEqual(self.get("/api/views").json()["builders"]["label"], "Contributors")
        page = (HERE / "index.html").read_text()
        self.assertNotIn("competitor", page.lower())
        js = (HERE / "static" / "app.js").read_text()
        self.assertIn('sort: "date"', js)  # the page's list opens on Newest
        self.assertIn("PER = [10, 20, 50, 100]", js)

    def test_item_csv_feed_docs(self):
        it = self.get("/api/item?id=arxiv:1").json()
        self.assertEqual(it["similar"], [])  # no model in tests
        self.get("/api/item?id=nope", 404)
        csv_text = self.get("/api/export.csv?since=30d").text
        self.assertTrue(csv_text.startswith("score,band,keyword"))
        root = ET.fromstring(self.get("/feed.xml?since=30d&min_score=0").text)
        self.assertEqual(len(root.findall("channel/item")), 4)
        self.get("/openapi.json")
        for p in ("/", "/connect.json", "/connect.html", "/CONNECT.md", "/api/views", "/api/config", "/api/sources", "/healthz"):
            self.get(p)

    def test_one_person_under_several_accounts(self):
        # Chase Hendrick is ChaseHendrick on GitHub and SharpMeow on Hugging Face: one person in counts, names and search.
        now = dt.datetime.now(dt.timezone.utc)
        sc = scanner.Scorer(CFG)
        made = []
        for n, (src, kind, who) in enumerate((("github", "repo", "ChaseHendrick"), ("hf", "space", "SharpMeow"))):
            it = scanner.make_item(sc, source=src, kind=kind, id=f"{src}:chase{n}", title=f"{who}/herculaneum-tool-{n}",
                                   url=f"https://example.org/chase{n}", date=iso(now - dt.timedelta(minutes=4 + n)),
                                   text=f"Vesuvius Challenge scroll segmentation tool number {n}", who=who)
            scanner.finish([it], sc, None)
            it["first_seen"] = it["date"]
            made.append(it)
        with app.LOCK:
            app.STORE["items"].update({i["id"]: i for i in made})
        for i in made:
            self.addCleanup(app.STORE["items"].pop, i["id"])
        people = [r["name"] for r in self.get("/api/overview?since=1h").json()["people"]]
        self.assertIn("Chase Hendrick", people)
        self.assertFalse({"ChaseHendrick", "SharpMeow"} & set(people))
        got = self.get("/api/items?since=1h&q=chase+hendrick").json()["items"]
        self.assertEqual({(i["who"], i["who_name"]) for i in got},
                         {("ChaseHendrick", "Chase Hendrick"), ("SharpMeow", "Chase Hendrick")})
        self.assertEqual(self.get("/api/items?since=1h&q=sharpmeow").json()["matched"], 1)   # the account still finds it
        b = self.get("/api/briefing?since=1h&per_topic=10").json()
        self.assertEqual({i.get("who_name") for t in b["topics"].values() for i in t if i["id"].endswith(("chase0", "chase1"))},
                         {"Chase Hendrick"})

    def test_latest_update_reaches_search_csv_feed_and_mcp(self):
        now = dt.datetime.now(dt.timezone.utc)
        it = scanner.make_item(scanner.Scorer(CFG), source="github", kind="issue", id="github:scrollprize/villa#193",
                               title="ScrollPrize/villa #193: Methods for generating surface, fiber, or ink labels",
                               url="https://github.com/ScrollPrize/villa/issues/193", date=iso(now - dt.timedelta(minutes=9)),
                               text="Label generation methods", base=22, core_terms=False, who="bruniss",
                               activity={"what": "comment", "who": "commenter", "date": iso(now - dt.timedelta(minutes=9)),
                                         "text": "Here is a new label set.", "url": "https://github.com/c"})
        scanner.finish([it], scanner.Scorer(CFG), None)
        it["first_seen"] = it["date"]
        with app.LOCK:
            app.STORE["items"][it["id"]] = it
        self.addCleanup(app.STORE["items"].pop, it["id"])
        got = self.get("/api/items?since=1h&q=commenter").json()
        self.assertEqual(got["matched"], 1)
        self.assertEqual((got["items"][0]["who"], got["items"][0]["activity"]["who"]), ("bruniss", "commenter"))
        csv_text = self.get("/api/export.csv?since=1h&q=commenter").text
        self.assertIn("update_by", csv_text.splitlines()[0])
        self.assertIn("Here is a new label set.", csv_text)
        self.assertIn("Comment by commenter: Here is a new label set. Opened by bruniss.",
                      self.get("/feed.xml?since=1h&min_score=0").text)
        r = self.mcp({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                      "params": {"name": "search_items", "arguments": {"since": "1h", "query": "commenter", "min_score": 0}}})
        self.assertEqual(r["result"]["structuredContent"]["items"][0]["activity"]["who"], "commenter")

    def test_merge_keeps_first_seen(self):
        it = dict(self.items[0])
        saved = dict(app.STORE["items"][it["id"]])
        self.addCleanup(app.STORE["items"].__setitem__, it["id"], saved)  # other tests count this item by its date
        first = app.STORE["items"][it["id"]]["first_seen"]
        it["date"] = iso(dt.datetime.now(dt.timezone.utc))
        self.assertEqual(app.merge([it]), 0)
        self.assertEqual(app.STORE["items"][it["id"]]["first_seen"], first)
        self.assertTrue(app.STORE["items"][it["id"]]["updated"])

    def test_check_is_one_at_a_time_with_cooldown(self):
        app.CHECK.update(last=0.0, requested=None)
        self.assertEqual(self.c.post("/api/check").status_code, 200)
        self.assertEqual(self.c.post("/api/check").status_code, 409)
        app.CHECK["requested"] = None
        r = self.c.post("/api/check")
        self.assertEqual(r.status_code, 429)
        self.assertIn("retry_after", r.json())
        app.CHECK.update(last=0.0, requested=None)

    def mcp(self, body, code=200):
        r = self.c.post("/mcp", json=body)
        self.assertEqual(r.status_code, code, r.text)
        return r.json() if r.content else None

    def test_mcp(self):
        init = self.mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "vesuvius-radar")
        tools = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(len(tools), 11)
        call = lambda n, a: self.mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": n, "arguments": a}})["result"]  # noqa: E731
        r = call("search_items", {"since": "30d", "query": "ink", "min_score": 0})
        self.assertFalse(r["isError"])
        self.assertEqual(r["structuredContent"]["matched"], 3)
        self.assertTrue(call("search_items", {"since": "soon"})["isError"])
        self.assertTrue(call("get_item", {"item_id": "nope"})["isError"])
        self.assertFalse(call("briefing", {"since": "30d", "view": "team"})["isError"])
        wk = call("weekly_digest", {"week": "this", "markdown": True})
        self.assertFalse(wk["isError"])
        self.assertIn("# Vesuvius Radar: week", wk["structuredContent"]["markdown"])
        self.assertTrue(call("weekly_digest", {"week": "1999-W01"})["isError"])
        tp = call("top_picks", {"since": "30d"})["structuredContent"]["picks"]
        self.assertTrue(tp and all(p["page"].startswith(app.PUBLIC_URL + "/item?id=") for p in tp))
        self.assertNotIn("timeline", call("overview", {"since": "7d"})["structuredContent"])
        self.assertIsNone(self.mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}, 202))
        self.assertEqual(self.mcp({"jsonrpc": "2.0", "id": 4, "method": "nope"})["error"]["code"], -32601)
        self.assertEqual(self.mcp([{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(21)], 400)["error"]["code"], -32600)
        self.assertEqual(self.c.get("/mcp").status_code, 405)


class PageTest(unittest.TestCase):
    def test_saved_filters_survive_hugging_faces_own_parameters(self):
        js, css = (HERE / "static" / "app.js").read_text(), (HERE / "static" / "style.css").read_text()
        # Hugging Face opens the Space as ?__theme=system (and ?__sign=... when private). That once counted as a shared
        # link and reset every filter, the minimum score snapping back to 20; now only a filter parameter does.
        self.assertNotIn("if (![...p.keys()].length) return;", js)
        self.assertIn('.some((k) => p.has(k))) return;', js)
        self.assertIn("const f = Object.assign(defaults(), { min: S.f.min, noVilla: S.f.noVilla });", js)  # a link without
        # min keeps the saved one, and a link never turns the viewer's own Hide villa box on or off
        self.assertIn('if (f.noVilla) p.set("hide_villa", "true");', js)
        self.assertIn('opt("toggle", "noVilla"', js)                                  # the box, off by default
        self.assertIn("newOnly: false, noVilla: false });", js)
        self.assertIn('    p.set("min", f.min);', js)                                    # a shared link always names its minimum
        self.assertIn("${esc(clip(byline(i), 80))}", js)     # the person's name replaces the first author only, co-authors stay
        rule = re.search(r"#checkBtn \{([^}]*)\}", css).group(1)                     # Refresh wears a halo in every theme
        self.assertIn("box-shadow", rule)
        self.assertIn("var(--accent)", rule)
        page = (HERE / "index.html").read_text()
        self.assertIn("Match ideas, not words", page)
        self.assertNotIn(">By meaning<", page)

    def test_each_card_button_opens_its_own_panel_and_updates_name_their_author(self):
        js, css = (HERE / "static" / "app.js").read_text(), (HERE / "static" / "style.css").read_text()
        # "Why this score" and "More like this" once opened the same panel; each now has its own.
        self.assertIn('if (act === "why") {', js)
        self.assertIn('if (act === "like") {', js)
        self.assertNotIn('act === "why" || act === "like"', js)
        self.assertIn("data-similar", js)
        self.assertNotIn("data-sims", js)
        self.assertIn("${updateHTML(i)}", js)          # the update's author and words on the card
        self.assertIn('issue: "opened by"', js)        # the opener is named as the opener
        for cls in (".update-row", ".usaid"):
            self.assertIn(cls, css)


def head_theme(page, stored, search, parent=False):
    """Run a page's before-first-paint theme script in Node with this browser copy (localStorage) and URL; returns the
    dataset it leaves on <html>. parent: read the URL as the framing page's (a guide inside a Gradio Space)."""
    script = re.search(r"<script>\s*//[^\n]*Theme before first paint.*?</script>|<script>\s*// Follow the theme.*?</script>",
                       page, re.S).group(0)[len("<script>"):-len("</script>")]
    loc = json.dumps({"search": search})
    own = json.dumps({"search": ""}) if parent else loc   # a srcdoc frame's own URL (about:srcdoc) has no query
    js = ("const vm = require('vm'); const ds = {}; const ctx = { document: { documentElement: { dataset: ds } }, "
          f"localStorage: {{ getItem: () => {json.dumps(stored)} }}, URLSearchParams, location: {own}"
          + (f", parent: {{ location: {loc} }}" if parent else "") + " };"
          f" vm.runInNewContext({json.dumps(script)}, ctx); console.log(JSON.stringify(ds));")
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "runs the page's theme script in Node")
class ThemeTest(unittest.TestCase):
    """Chase asked on 31 Oct 2026 for the Spaces to remember the reader's theme. The choice saved in this browser
    comes first; with none (Safari forgets a framed page's storage after the session), the Space follows Hugging Face's
    own theme, which the Space page passes as ?__theme= and Hugging Face keeps with the account."""

    def setUp(self):
        self.page = (HERE / "index.html").read_text()

    def test_saved_choice_then_hugging_face_then_the_system(self):
        self.assertEqual(head_theme(self.page, "vesuvius", "?__theme=dark")["theme"], "vesuvius")
        self.assertEqual(head_theme(self.page, "light", "?__theme=dark")["theme"], "light")
        nothing = head_theme(self.page, None, "?__theme=dark")
        self.assertEqual((nothing["theme"], nothing["themeChoice"]), ("dark", "auto"))
        self.assertEqual(head_theme(self.page, "", "?__theme=light")["theme"], "light")      # Auto follows Hugging Face
        self.assertNotIn("theme", head_theme(self.page, None, "?__theme=system"))            # the control: the system
        self.assertNotIn("theme", head_theme(self.page, "nonsense", ""))

    def test_auto_and_the_buttons_use_the_choice_not_the_shown_theme(self):
        js = (HERE / "static" / "app.js").read_text()
        self.assertIn('const d = document.documentElement, show = choice === "auto" ? d.dataset.hfTheme : choice;', js)
        self.assertIn('applyTheme(document.documentElement.dataset.themeChoice || "auto");', js)
        self.assertNotIn('(document.documentElement.dataset.theme || "auto")', js)

    def test_the_guides_of_other_spaces_follow_the_space_page(self):
        spaces = HERE.parent
        lf = (spaces / "lasagna-fields" / "guide" / "index.html").read_text()
        self.assertEqual(head_theme(lf, "light", "?__theme=dark", parent=True)["theme"], "light")
        self.assertEqual(head_theme(lf, None, "?__theme=dark", parent=True)["theme"], "dark")
        self.assertEqual(head_theme(lf, None, "?__theme=system", parent=True), {})
        fc = (spaces / "fiber-checker" / "guide" / "index.html").read_text()
        self.assertEqual(head_theme(fc, None, "?__theme=dark", parent=True)["theme"], "dark")
        dv = (spaces / "dinovol-embeddings" / "index.html").read_text()   # a static Space: Hugging Face passes no theme
        self.assertEqual(head_theme(dv, "dark", "")["theme"], "dark")
        self.assertLess(dv.index("Theme before first paint"), dv.index("</head>"))


    def test_the_page_script_parses(self):
        r = subprocess.run(["node", "--check", str(HERE / "static" / "app.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class LicenseTest(unittest.TestCase):
    def test_unidentified_licenses_are_shown_in_words(self):
        # Chase, 31 Oct 2026: GitHub's NOASSERTION (a license file it cannot identify) read as a placeholder.
        js = (HERE / "static" / "app.js").read_text()
        self.assertIn('noassertion: ["Other license"', js)
        self.assertIn("i.license ? licenseTag(i.license)", js)
        self.assertNotIn("<span>${esc(i.license)}</span>", js)


class PublicSafetyTest(unittest.TestCase):
    """The Space is public: no key handling, no private links, no Discord, no internal marks."""

    FILES = [p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".png", ".jpg")]

    def test_no_secrets_or_private_material(self):
        # The repository's pre-push leak check covers private repository and storage names; this covers the rest.
        bad = [r"discord", r"HF_TOKEN", r"GITHUB_TOKEN", r"Authorization", r"\bours\b", r"own_accounts",
               r"hf_[A-Za-z0-9]{20,}", r"ghp_[A-Za-z0-9]{20,}", r"paris ?4", r"PHercParis", "\u2014", "\u2013"]
        for p in self.FILES:
            text = p.read_text(errors="replace")
            if p.name == "LICENSE":
                continue
            for pat in bad:
                self.assertIsNone(re.search(pat, text, re.I), f"{p.relative_to(HERE)} contains {pat}")

    def test_only_public_hosts_are_read(self):
        src = (HERE / "scanner.py").read_text()
        hosts = set(re.findall(r"https://([a-z0-9.-]+)/", src))
        self.assertLessEqual(hosts, {"rss.arxiv.org", "arxiv.org", "export.arxiv.org", "api.github.com", "huggingface.co",
                                     "pypi.org", "zenodo.org", "api.crossref.org", "doi.org", "api.openalex.org"})


class DigestTest(unittest.TestCase):
    """The weekly digest, top picks and item pages (digest.py) and their routes."""

    def setUp(self):
        self.d = importlib.import_module("digest") if "digest" in sys.modules else self._digest()

    @staticmethod
    def _digest():
        spec = importlib.util.spec_from_file_location("radar_digest", HERE / "digest.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def mk(self, i, kind, date, score, created=None, **kw):
        band = "high" if score >= 60 else "medium" if score >= 35 else "low"
        it = {"id": f"x:{i}", "source": "github" if kind in ("repo", "pr") else "arxiv", "kind": kind, "title": f"T{i}",
              "url": f"https://example.org/{i}", "date": date, "score": score, "band": band, "topics": ["Scroll work"]}
        if created:
            it["created"] = created
        it.update(kw)
        return it

    def test_weeks_parse_and_bound(self):
        d = self.d
        now = dt.datetime(2026, 11, 26, 18, tzinfo=dt.timezone.utc)  # a Thursday in 2026-W48
        self.assertEqual(d.week_name(d.parse_week("this", now)), "2026-W48")
        self.assertEqual(d.week_name(d.parse_week("last", now)), "2026-W47")
        self.assertEqual(d.parse_week("2026-W48", now), dt.datetime(2026, 11, 23, tzinfo=dt.timezone.utc))
        for bad in ("2026-W60", "next week", "W48"):
            with self.assertRaises(ValueError):
                d.parse_week(bad, now)

    def test_counts_use_creation_time_and_ignore_low_scores(self):
        d = self.d
        now = dt.datetime(2026, 11, 26, 18, tzinfo=dt.timezone.utc)
        items = [
            # opened last week, updated this week: active this week, new last week
            self.mk(1, "pr", "2026-11-24T10:00:00Z", 80, created="2026-11-18T10:00:00Z", state="merged"),
            self.mk(2, "repo", "2026-11-25T10:00:00Z", 70, created="2026-11-25T09:00:00Z"),
            self.mk(3, "paper", "2026-11-24T10:00:00Z", 10),  # low: counted in all items, not in the comparison
            self.mk(4, "paper", "2026-11-17T10:00:00Z", 50),
        ]
        w = d.week_digest(items, d.parse_week("this", now), now)
        self.assertEqual((w["totals"]["items"], w["totals"]["relevant"], w["totals"]["code"]), (2, 1, 1))
        self.assertEqual((w["last_week"]["relevant"], w["last_week"]["papers"]), (2, 1))
        self.assertEqual([i["id"] for i in w["top"]], ["x:1", "x:2", "x:3"])  # active this week, best first
        self.assertFalse(w["complete"])
        self.assertEqual(w["totals"]["villa_merged"], 0)  # merged this week, but opened last week: new last week
        md = d.week_markdown(w, "https://example.org")
        self.assertIn("**1** new items scored medium or high (down from 2)", md)
        self.assertNotIn("\u2014", md)

    def test_top_picks_one_per_kind_of_work(self):
        items = [self.mk(1, "paper", "2026-11-24T10:00:00Z", 70), self.mk(2, "paper", "2026-11-24T10:00:00Z", 90),
                 self.mk(3, "repo", "2026-11-24T10:00:00Z", 30), self.mk(4, "pr", "2026-11-24T10:00:00Z", 45)]
        picks = self.d.top_picks(items)
        self.assertEqual([(p["group"], p["id"]) for p in picks], [("paper", "x:2"), ("community", "x:4")])

    def test_item_page_escapes_and_has_link_preview(self):
        it = self.mk(1, "repo", "2026-11-24T10:00:00Z", 77, summary='<script>alert(1)</script> "quoted"')
        it["title"] = "A <b>bold</b> repo"
        page = self.d.item_page(it, [], site="Vesuvius Radar", base="https://r.example", labels={"github": "GitHub"},
                                image="https://r.example/static/og.jpg")
        self.assertNotIn("<script>alert", page)
        self.assertIn('property="og:title" content="A &lt;b&gt;bold&lt;/b&gt; repo"', page)
        self.assertIn('href="https://r.example/item?id=x%3A1"', page)
        self.assertIn("og:image", page)


@unittest.skipIf(app is None, "fastapi is not installed")
class DigestRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        now = dt.datetime.now(dt.timezone.utc)
        sc = scanner.Scorer(CFG)
        its = []
        for k, (title, mins) in enumerate([("Virtual unwrapping of Herculaneum scrolls from X-ray CT", 30),
                                           ("someone/vesuvius-ink-tools", 60 * 30)]):
            it = scanner.make_item(sc, source="github" if k else "arxiv", kind="repo" if k else "paper", id=f"r:{k}",
                                   title=title, url=f"https://example.org/{k}", date=iso(now - dt.timedelta(minutes=mins)),
                                   text="Vesuvius Challenge ink detection for herculaneum papyri")
            scanner.finish([it], sc, None)
            it["first_seen"] = it["date"]
            its.append(it)
        with app.LOCK:
            app.STORE["items"] = {i["id"]: i for i in its}
        cls.c = TestClient(app.app)

    def test_routes(self):
        c = self.c
        w = c.get("/api/week").json()
        self.assertEqual(w["week"], w["weeks"][0])
        self.assertEqual(c.get("/api/week?week=1999-W01").status_code, 400)
        self.assertEqual(c.get("/api/week?view=nobody").status_code, 400)
        self.assertTrue(c.get("/week.md?week=last").text.startswith("# Vesuvius Radar: week"))
        ET.fromstring(c.get("/week.xml").content)  # well-formed RSS
        self.assertIn("picks", c.get("/api/picks?since=30d").json())
        r = c.get("/item?id=r:0")
        self.assertEqual(r.status_code, 200)
        self.assertIn("og:title", r.text)
        self.assertEqual(c.get("/item?id=gone").status_code, 404)
        for old in ("/", "/api/items", "/api/overview", "/api/briefing", "/feed.xml", "/api/export.csv", "/CONNECT.md",
                    "/connect.json"):
            self.assertEqual(c.get(old).status_code, 200, old)  # every 1.x address still answers


class NewSourcesTest(unittest.TestCase):
    def test_openalex_abstract_and_rows(self):
        self.assertEqual(scanner.oa_abstract({"ink": [1], "Carbonized": [0], "detection": [2]}), "Carbonized ink detection")
        self.assertEqual(scanner.oa_abstract(None), "")
        sc = scanner.Scorer(CFG)
        work = {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1/ABC", "display_name": "Herculaneum papyri ink",
                "publication_date": "2026-11-20", "type": "article", "abstract_inverted_index": {"virtual": [0], "unwrapping": [1]},
                "authorships": [{"author": {"display_name": "A. Writer"}}], "primary_location": {"source": {"display_name": "J"}},
                "cited_by_count": 2}
        calls = []

        def fake(url, *a, **k):
            calls.append(url)
            if "doi%3A" in url or "filter=doi" in url:
                return {"results": [{"id": "https://openalex.org/W9"}]}
            return {"results": [work]}
        old, scanner.FETCH.json = scanner.FETCH.json, fake
        try:
            state = {}
            out, read, notes = scanner.openalex_works(sc, dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc),
                                                      {"queries": ["herculaneum papyri"], "cites": ["10.1/x"]}, state)
        finally:
            scanner.FETCH.json = old
        self.assertEqual(list(out), ["doi:10.1/abc"])
        row = out["doi:10.1/abc"]
        self.assertTrue(row["cites_field"])  # found by the citation lookup too
        self.assertEqual((row["source"], row["kind"], row["who"]), ("journals", "journal article", "A. Writer"))
        self.assertEqual(state["openalex_cites"], ["W9"])
        self.assertEqual((read, notes), (2, []))
        self.assertTrue(all(u.startswith("https://api.openalex.org/works?") for u in calls))

    def test_youtube_atom_feed(self):
        xml = (b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">'
               b'<entry><title>Office hours: 3D ink</title><link rel="alternate" href="https://www.youtube.com/watch?v=abc"/>'
               b'<published>2026-11-20T10:00:00+00:00</published><media:group><media:description>Ink on the scrolls'
               b'</media:description><media:community><media:statistics views="321"/></media:community></media:group>'
               b'</entry><entry><title>Old</title><link href="https://www.youtube.com/watch?v=old"/>'
               b'<published>2025-01-01T00:00:00+00:00</published></entry></feed>')
        root = ET.fromstring(xml)
        out = scanner.atom_entries(scanner.Scorer(CFG), root, {"kind": "video"}, "Vesuvius Challenge on YouTube",
                                   dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc))
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["kind"], out[0]["views"], out[0]["id"]), ("video", 321, "video:https://www.youtube.com/watch?v=abc"))
        self.assertGreaterEqual(out[0]["keyword"], 50)


class VillaWeightTest(unittest.TestCase):
    """Villa pull requests and issues rank lower (radar.json villa_weight) but stay listed; releases, new repositories
    and merged villa changes in the core areas keep their score."""

    def it(self, id, kind, score, title="", state=None):
        return {"id": id, "source": "github", "kind": kind, "score": score, "band": scanner.band(score, CFG), "url": "",
                "title": title, "summary": "", "state": state, "labels": []}

    def test_the_weight_is_a_named_parameter_below_one(self):
        self.assertLess(CFG["villa_weight"]["weight"], 1.0)
        self.assertIn("ScrollPrize/villa", CFG["villa_weight"]["repos"])

    def test_a_routine_villa_pr_does_not_outrank_a_new_community_tool_release_of_similar_relevance(self):
        for kind in ("pr", "issue"):
            villa = scanner.reweight(self.it("github:scrollprize/villa#900", kind, 70, "Fix CI config", "open"), CFG)
            rel = scanner.reweight(self.it("github:someone/new-tracer@v1.0", "release", 66, "new-tracer v1.0"), CFG)
            repo = scanner.reweight(self.it("github:someone/new-tool", "repo", 66, "someone/new-tool"), CFG)
            self.assertLess(villa["score"], rel["score"], kind)
            self.assertLess(villa["score"], repo["score"], kind)
            self.assertEqual((rel["score"], repo["score"], villa["score_base"]), (66, 66, 70))

    def test_merged_core_change_keeps_its_score_and_reweight_is_idempotent(self):
        core = self.it("github:scrollprize/villa#901", "pr", 72, "Faster tifxyz surface tracer", "merged")
        self.assertEqual(scanner.reweight(core, CFG)["score"], 72)
        other = scanner.reweight(self.it("github:scrollprize/villa#902", "pr", 72, "Faster tifxyz tracer", "open"), CFG)
        once = other["score"]
        self.assertLess(once, 72)
        self.assertEqual(scanner.reweight(other, CFG)["score"], once)

    def test_a_core_term_only_in_the_summary_does_not_exempt_a_merged_pr(self):
        it = self.it("github:scrollprize/villa#904", "pr", 80, "VC3D on macOS: build against Homebrew", "merged")
        it["summary"] = "Fixes the build so tifxyz segments open again."
        self.assertLess(scanner.reweight(it, CFG)["score"], 80)
        lab = self.it("github:scrollprize/villa#905", "pr", 80, "Speed up the reader", "merged")
        lab["labels"] = ["tifxyz"]
        self.assertEqual(scanner.reweight(lab, CFG)["score"], 80)

    def test_is_villa_names_only_villa_prs_and_issues(self):
        self.assertTrue(scanner.is_villa(self.it("github:scrollprize/villa#906", "pr", 50), CFG))
        self.assertTrue(scanner.is_villa(self.it("github:ScrollPrize/villa#907", "issue", 50), CFG))
        self.assertFalse(scanner.is_villa(self.it("github:scrollprize/villa@v1.2", "release", 50), CFG))
        self.assertFalse(scanner.is_villa(self.it("github:scrollprize/villa-tools#1", "pr", 50), CFG))
        self.assertFalse(scanner.is_villa(self.it("github:someone/tracer#3", "pr", 50), CFG))

    @unittest.skipIf(app is None, "fastapi not installed")
    def test_hide_villa_leaves_out_villa_prs_and_issues_everywhere_the_filters_reach(self):
        saved = dict(app.STORE["items"])
        self.addCleanup(lambda: (app.STORE["items"].clear(), app.STORE["items"].update(saved)))
        app.STORE["items"].clear()
        now = scanner.iso(scanner.utcnow())
        pr = dict(self.it("github:scrollprize/villa#910", "pr", 70, "Fix CI config", "open"), date=now)
        iss = dict(self.it("github:scrollprize/villa#911", "issue", 70, "Crash on load", "open"), date=now)
        rel = dict(self.it("github:scrollprize/villa@v3", "release", 70, "villa v3"), date=now)
        app.merge([pr, iss, rel])
        from fastapi.testclient import TestClient
        c = TestClient(app.app)
        ids = lambda q: {i["id"] for i in c.get("/api/items?since=1d" + q).json()["items"]}
        self.assertEqual(ids(""), {pr["id"], iss["id"], rel["id"]})              # default off: everything listed
        self.assertEqual(ids("&hide_villa=true"), {rel["id"]})                   # the release stays
        self.assertEqual(c.get("/api/counts?hide_villa=true").json()["lookbacks"]["1d"], 1)
        f = app.Filters("1d", hide_villa=True)
        self.assertEqual([i["id"] for i in app.query(f)], [rel["id"]])

    @unittest.skipIf(app is None, "fastapi not installed")
    def test_the_store_ranks_the_release_above_the_routine_villa_pr(self):
        saved = dict(app.STORE["items"])
        self.addCleanup(lambda: (app.STORE["items"].clear(), app.STORE["items"].update(saved)))
        now = scanner.iso(scanner.utcnow())
        a = dict(self.it("github:scrollprize/villa#903", "pr", 70, "Bump dependency", "open"), date=now)
        b = dict(self.it("github:someone/ink-tool@v2", "release", 64, "ink-tool v2"), date=now)
        app.merge([a, b])
        self.assertGreater(app.STORE["items"][b["id"]]["score"], app.STORE["items"][a["id"]]["score"])


if __name__ == "__main__":
    unittest.main()
