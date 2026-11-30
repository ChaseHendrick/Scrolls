# vesuvius-radar: new papers, code, models and data for the Herculaneum scrolls, scored and searchable

A Hugging Face Space that collects new papers, code, models, data, posts and videos around the clock, scores each for relevance to reading the Herculaneum scrolls, and serves a page with a weekly digest, a JSON API, CSV, RSS and an MCP server.

| Field | Value |
| --- | --- |
| Id | `vesuvius-radar` |
| Status | Current |
| Kind | app |
| Area | Viewers and apps |
| Run | [huggingface.co/spaces/SharpMeow/vesuvius-radar](https://huggingface.co/spaces/SharpMeow/vesuvius-radar) (page); `https://sharpmeow-vesuvius-radar.hf.space/api/items?since=1d` (JSON); `/mcp` (MCP, Streamable HTTP); locally `uvicorn app:app --port 7860` in `spaces/vesuvius-radar`; `python scanner.py --days 3 --out scan.json` (one scan, no server); in the page, `window.vesuviusRadar` |
| Code | `spaces/vesuvius-radar/app.py`, `spaces/vesuvius-radar/scanner.py`, `spaces/vesuvius-radar/digest.py` (weekly digest, top picks, item pages), `spaces/vesuvius-radar/radar_mcp.py`, `spaces/vesuvius-radar/radar.json`, `spaces/vesuvius-radar/index.html`, `spaces/vesuvius-radar/static/app.js`, `spaces/vesuvius-radar/static/style.css`, `spaces/vesuvius-radar/connect.json` |
| Tests | `tests/test_vesuvius_radar.py` (scoring, lookbacks, views, filters, API, CSV, RSS, MCP, the vector cache, and that no key or private material is in the Space's files); `python -m kit spaceconnect check` checks its Connect panel |
| Needs | A browser, or any HTTP client. To run it yourself: Python 3.10+, `fastapi` 0.115.6, `uvicorn` 0.34.0, `fastembed` 0.9.1 and `numpy` (`requirements.txt`); the model BAAI/bge-small-en-v1.5 (MIT, about 130 MB) downloads on first use |
| Runs on | A free Hugging Face CPU Space (2 vCPU, 16 GB); no GPU and no GPU quota. The page and API answer at once; see Cost and time for the collector |
| Network | `rss.arxiv.org`, `arxiv.org`, `export.arxiv.org` (papers), `api.github.com` (repositories, ScrollPrize/villa), `huggingface.co` (models, datasets, Spaces, daily papers, the embedding model), `pypi.org`, `zenodo.org`, `api.crossref.org`, `api.openalex.org` (scholarly works and citations, since 2.0.0), `scrollprize.substack.com` (the Challenge blog), `www.youtube.com` (the Challenge's channel feed, since 2.0.0), `news.google.com`, `www.bing.com` and `hnrss.org` (news searches, since 30 Oct 2026); all read logged out |
| Writes | In the Space: `/data/radar` with persistent storage, else `/tmp/radar` (`store.json`, `vectors.npz`); `RADAR_DATA` moves it. `scanner.py --out` writes the file you name |
| Go-ahead | Not needed to use. Making the Space public was Chase's yes (29 Oct 2026); later redeploys from merged `main` fall under the standing yes (rule 8) |
| Released | Public on Hugging Face since 2026-10-29; README "Released tools" entry `vesuvius-radar` |
| License | Code Apache 2.0; item titles, summaries and links belong to their sources |
| Checked | 2026-11-27 against commit `47482f5` (version 2.1.0 scoring applied offline to the live store of 27 Nov, 888 items; 54 tests pass) |

## What it does

Work that could help read the scrolls appears in many places: arXiv, GitHub, Hugging Face, PyPI, Zenodo, journals, the Challenge's own blog and the news. Most of it never says "Herculaneum". The radar reads all of those sources on a schedule, keeps 30 days of items, and scores each from 0 to 100 so the few relevant ones rise to the top.

Each item gets two scores. The keyword score adds points for scroll terms (Vesuvius, Herculaneum, PHerc, papyrus, Volume Cartographer and similar) and for terms in eight topics (sheets and surfaces, ink and imaging, fibers and tracing, compression and storage, registration, 3D encoders, text and reading, speed and scale), and every item shows which terms gave which points. The meaning score comes from a small sentence-embedding model run on the Space's CPU, which compares the item with sentences that describe the work the scrolls need; it catches items that use none of the keywords. A small learned model sets the final score: a ridge regression on the item's embedding plus its keyword and meaning scores, source, kind and popularity, fitted to blind ratings of what 588 collected items are worth to scroll work and calibrated so each band holds about as many items as the ratings put there. A paper, article or news story that names the Herculaneum scrolls specifically and that the meaning model reads as scroll work keeps at least the mean of the learned score and the rule score (the scroll floor, since 2.1.0). Which items are kept is still decided by keywords and meaning (the higher of the keyword score and a blend of both).

The page shows the window you pick (1 minute to 30 days, default 1 day), by publish or update time or by when the radar first found the item, with charts (items over time by source, topics, the score histogram, sources, a topic by source grid and the top contributors, ranked by distinct pieces of work so many small related items count as one), a briefing of the strongest items per topic, and three reader views: researchers, the Challenge team, and contributors. The list opens on the newest items, 10 per page (10, 20, 50 or 100), with sources, topics, relevance and browser-only toggles in four dropdowns and the active filters shown as removable pills. Stars, hides and the last visit stay in your own browser.

A villa issue or pull request often comes back on the radar because someone commented on it, reviewed it or closed it, long after it was opened. Its card then says who made that latest update and what it said ("Comment by X, 50 min ago" with the comment's words and a link to it), and names the original author separately as "opened by". "Why this score" opens the score's breakdown and "More like this" opens the closest items in meaning; each button opens and closes its own panel.

A score is a triage aid. It says an item may be worth reading, not that it is useful or correct.

## When to use it

- Keeping up with new methods (segmentation, ink detection, fiber tracing, compression, 3D encoders) without reading every arXiv list.
- Seeing what the community shipped this week: villa pull requests, issues and releases, new repositories and Hugging Face uploads.
- Feeding an agent or a script: the MCP server and the JSON API take the same filters as the page.

Do not use it:

- As a literature review: it holds 30 days and reads titles, abstracts and descriptions only.
- For Discord or social media: it reads none of them.
- To judge a method: read the paper and its results.

## Quick start

```bash
curl -s "https://sharpmeow-vesuvius-radar.hf.space/api/items?since=7d&view=research&min_score=35&limit=5&compact=true"
```

It returns JSON with `matched` (items in the window that pass the filters), `items` (each with `score`, `band`, `title`, `url`, `source`, `topics`) and `window`. It worked when `matched` is a number and every item's `score` is at least 35.

From an agent, add the MCP server `https://sharpmeow-vesuvius-radar.hf.space/mcp` (Streamable HTTP, no key) and call `search_items` with `{"since": "7d", "view": "research"}`.

## Checks and controls

- Meaning score calibration (29 Oct 2026, Model output): on items the keyword score had labeled, the meaning score with the bge query prefix separated relevant from unrelated items with AUC 0.873, against 0.811 without the prefix. On 39 arXiv abstracts (4 on scroll imaging, 35 recent cs.CV), the score from the first 600 characters correlated 0.93 with the score from 1,500 characters at the same AUC (0.957), at about three times the speed, so the Space reads 600.
- Learned head (29 Oct 2026, Model output): two language-model raters scored all 588 items of a 30-day window from 0 to 100 for value to scroll work, without seeing the radar's score, and agreed at Spearman 0.95 (both are the same model family, so this is an upper bound on reliability). Against their mean, the keyword score alone ranked items at 0.73 and the old final score (keyword and meaning) at 0.70. The learned head reached 0.86 in nested 5-fold cross-validation (5 repeats; calibration fitted inside each training fold), 0.84 without the embedding. Its high band held 61 items with precision 0.60 and recall 0.55 against the ratings' 66 high items; the old score put 124 items in high at precision 0.39. The biggest corrections: ScrollPrize/villa pull requests and the Challenge blog rose (a merged object-store PR from 30 to 81, a prize announcement from 50 to 94), and empty repositories named after the Challenge and off-topic archaeology preprints fell. `train_head.py` refits it from a ratings file and prints the same figures; `head.json` stores them.
- Scroll floor (27 Nov 2026, Model output, [preregistration](../prereg/2026-11-27-radar-scroll-floor.md)): on the live store of 27 Nov (888 items, 30 days) the head, fitted on 29 Oct when few papers on the scrolls came out, gave "Complete virtual unwrapping and reading of a rolled Herculaneum papyrus" (arXiv) 47 and a Zenodo paper on training-free ink detection in Herculaneum papyri 35, below minor villa pull requests at 90; no arXiv item of 298 reached high. The floor (final = max(learned, (learned + rule) / 2) for arXiv, journal, Zenodo and blog or news items with a specific scroll term in `scroll_floor.specific` and a meaning score of 50 or more) moves 10 of the 888. A blind rater (one Sonnet model, shown title, source and the summary's start, no scores) rated those 10 and 150 random others. Spearman with the ratings rose from 0.874 to 0.883; on the 10 moved items the mean distance to the rating fell from 35.9 to 21.0 points (PASS by the preregistered rule); high-band precision went from 0.91 (23 items) to 0.89 (28), recall from 0.46 to 0.54. Control: the same rule with the generic terms (papyrus, papyri, vesuvius) moves 13 items and reaches Spearman 0.875 with precision 0.86, so the specific list is what keeps it precise. Limits: one rater, a store seen while designing the rule, 10 moved items. The moved papers still sit below their ratings (rated 80 to 99, now 50 to 74); refitting the head on fresh ratings that include such papers is the fuller fix.
- Without the learned head, meaning alone cannot reach the high band: a test feeds a perfect meaning score to an item with no keywords and requires medium.
- Every check of the collector reports its state per source (ok, partial or error) with its notes, on the Sources tab and at `/api/sources`; a rate limit or an error shows as partial, never as an empty ok.
- `tests/test_vesuvius_radar.py` fails if any file in the Space names a token variable, an authorization header, Discord, or a long dash, or if `scanner.py` reads a host outside the public list above.

Claim label: Model output (relevance scores, topics by meaning and similar items). Item titles, summaries, dates and links are Sourced facts from each source, read on the date shown.

## Commands and options

### The Space

[huggingface.co/spaces/SharpMeow/vesuvius-radar](https://huggingface.co/spaces/SharpMeow/vesuvius-radar): Radar (KPIs, charts, filters and the list, newest first, in pages of 10, 20, 50 or 100; each item opens "Why this score" and "More like this"), Briefing, Sources (each source's last and next check, with Check now), API and MCP (the Connect your tool panel), How it works. Themes: Auto, Light, Dark and Vesuvius. The page keeps the reader's theme under `vradar.theme` and sets it before the first paint; with none saved, Auto follows Hugging Face's own theme (the Space page passes `?__theme=light` or `dark` for a signed-in reader who picked one, which Hugging Face keeps with the account), else the system setting. That matters on Safari, which keeps a framed page's storage only for the session. A license GitHub cannot identify (`NOASSERTION`) shows as "Other license", a Hub card's `other` as "Other license" and `unknown` as "License unknown"; the raw value stays in the tooltip and the API. URL parameters mirror the API filters (`since`, `by`, `view`, `q`, `sources`, `topics`, `bands`, `min`, plus `sort` and `per` for the page), so a filtered page can be shared as a link. The browser keeps the filters (the minimum score among them) under `vradar.` keys in local storage. Only a link that names one of those parameters replaces them: Hugging Face opens the Space with parameters of its own (`?__theme=`, and `?__sign=` for a private Space), and those visits keep the saved filters. A link without `min` keeps the reader's saved minimum, and links the page makes always name `min`. The search box's "Match ideas, not words" switch (`by_meaning`) ranks every item in view by closeness in meaning to the words typed instead of requiring each word; it is greyed out while the box is empty. The Refresh button (Check now) wears a light accent halo in every theme.

### HTTP API

| Endpoint | Returns |
| --- | --- |
| `GET /api/items` | Items in the window, filtered; `sort` score, date or popularity; `limit` up to 500; `offset`; `compact` |
| `GET /api/item?id=ID` | One item with its score breakdown and the closest items in meaning |
| `GET /api/counts` | How many items each standard lookback holds, for the same filters |
| `GET /api/overview` | The counts behind the charts |
| `GET /api/briefing` | The strongest items per topic (`per_topic`, default 3; score 35 or more unless `min_score` is set) |
| `GET /api/picks` | Top picks: the best paper, code, data or model, and community item (score 40 or more) for the same filters |
| `GET /api/week` | One ISO week (`week`: `2026-W48`, `this` or `last`; `view`; `by`) against the week before: `totals` and `last_week` (new items scored medium or high, high, papers, code, data, villa merges, new repositories, contributors), `topics` with `change`, `top` (ten best active items) and `lists` |
| `GET /week.md`, `/week.xml` | One week as Markdown, ready to paste; the finished weeks as RSS, one entry each |
| `GET /item?id=ID` | One item as a standalone page with Open Graph tags, so a pasted link shows a preview; 404 once the item leaves the 30 days kept |
| `GET /api/sources` | Each source's state, last and next check, notes and recent runs |
| `POST /api/check` | Check every source now: 200, or 409 while a check runs, or 429 with `retry_after` within 300 s of the last |
| `GET /api/views`, `/api/config` | The reader views' rules; sources, keywords, weights and anchor sentences |
| `GET /api/export.csv`, `/feed.xml` | The window as CSV, or as RSS (default 7 days, score 60 or more) |
| `POST /mcp` | MCP over Streamable HTTP: `search_items`, `get_item`, `find_similar`, `weekly_digest`, `top_picks`, `briefing`, `overview`, `source_status`, `check_now`, `list_views`, `get_settings` |

| Filter | Default | Meaning |
| --- | --- | --- |
| `since` | `1d` | Lookback: a number with m, h, d or w (1m to 30d; longer is cut to 30 days), or an ISO time |
| `by` | `date` | `date` (published or last updated) or `found` (first seen by the radar) |
| `view` | `all` | `all`, `research`, `team` or `builders` |
| `q` | empty | Words that must all appear (title, summary, people, topics); with `by_meaning=true`, a phrase ranked by meaning |
| `sources`, `kinds`, `topics`, `bands`, `ids` | empty | Comma lists |
| `min_score` | `0` | 0 to 100 |
| `has_code` | `false` | Only items that link code |
| `hide_villa` | `false` | Leave out ScrollPrize/villa pull requests and issues (the page's Hide villa PRs and issues box, since 2.2.0) |

### `python scanner.py`

```
usage: scanner.py [-h] [--days DAYS] [--sources SOURCES] [--semantic] [--out OUT]
```

One check of the sources you name, without the server, run in `spaces/vesuvius-radar`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--days` | `1` | Read items from this many days back |
| `--sources` | every source | Comma list of arxiv, github, hf, pypi, zenodo, journals, blog |
| `--semantic` | off | Load the embedding model and add meaning scores |
| `--out` | `-` | `-` prints; otherwise write the items and each source's status as JSON to this file |

### `python train_head.py`

```
usage: train_head.py [-h] --items ITEMS --ratings RATINGS [--out OUT] [--models MODELS] [--calibration {quantile,isotonic}]
```

Refits `head.json` from collected items (as `/api/items` returns them) and a ratings file (item id to one or more raters' `{"value": 0..100}`). Needs scikit-learn, scipy and fastembed; the Space only needs numpy to apply the result. Prints the nested cross-validation figures it stores.

| Option | Default | Meaning |
| --- | --- | --- |
| `--items` | required | JSON list of items |
| `--ratings` | required | JSON object: item id to rating, or to several raters' ratings (averaged) |
| `--out` | `head.json` beside the script | Where to write the head |
| `--models` | the fastembed cache | Where the embedding model is kept |
| `--calibration` | `quantile` | `quantile`: bands hold as many items as the ratings put there; `isotonic`: scores are the expected rating (fewer, surer high items) |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `RADAR_COLLECT` | `1` | `0` turns the background collector off (the tests use it) |
| `RADAR_SEMANTIC` | `1` | `0` skips the embedding model: keyword scores only |
| `RADAR_DATA` | `/data/radar` if `/data` is writable, else `/tmp/radar` | Where the store and the vectors are kept |
| `RADAR_MODELS` | the fastembed cache | Where the embedding model is kept; the Dockerfile sets `/opt/models` and downloads the model at build time |

## Python API

The Space is the interface; these are the pieces of `scanner.py` that `app.py` uses, for anyone running their own copy.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `collect(source, since, cfg, scorer, sem, state, progress, head)` | `(items, status_row)` | Nothing: a failure becomes `state: error` with its note | One check of one source |
| `Scorer(cfg).score(text, base, base_label, core_terms)` | `{keyword, topics, matched, parts}` | Nothing | The keyword score and its breakdown |
| `Semantic(cfg).load()` | `True` when the model loaded | Nothing: the error is kept in `error` | Then `score_many(texts)`, `embed(texts)`, `embed_query(text)` |
| `Head(path)` | `ready` is `True` when `head.json` loaded | Nothing: a missing or unreadable file leaves `ready` False | Then `score(item, vec)`: the learned score, with or without the item's embedding |
| `finish(items, scorer, sem, head=None)` | the items, with `score`, `band`, `rule` and meaning fields | Nothing | Rule score (keywords and meaning) for the keep gate; with a head, the learned score as `score` and `learned` set to `full` or `meta` |

## Inputs

The public sources listed under Network, read logged out. `radar.json` holds every source's schedule and queries, the keywords, weights, bands and the anchor sentences of the meaning score; edit it to change what the radar reads and how it scores.

## Outputs

Each item: `id` (source and its own id), `source`, `kind`, `title`, `url`, `date` (UTC), `first_seen`, `summary` (up to 900 characters), `score` (0 to 100), `band` (high 60 or more, medium 35 or more, low), `keyword`, `semantic` and `sim` (when the model is on), `rule` (the keyword and meaning score that decides whether an item is kept), `learned` (`full` or `meta` when the learned head set the score), `topics`, `topics_by_meaning`, `matched` (terms), `parts` (the keyword breakdown as label and points), `who` (the author's account as the source gives it; for a GitHub issue or pull request, who opened it), `who_name` (the person's name, only when `who` is an account or nickname listed under `people` in `radar.json`), `activity` (a GitHub issue or pull request whose latest update came after its opening: `what` such as `comment`, `edited comment`, `review comment`, `review`, `approved`, `changes requested`, `closed`, `merged`, `label added` or `new commits`; `who` made it, with `who_name` as for the item; `date`; `text`, what it said as plain text up to 600 characters with quoted text, code and images left out; `url` of the comment or review; `also`, up to three other kinds of update in the same two minutes), and per kind `code`, `pdf`, `stars`, `downloads`, `likes`, `upvotes`, `license`, `version`.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `lookback must be above zero` | `since` was 0 or negative | Use a positive lookback such as `15m` |
| `lookback '...' is not like 15m, 6h, 1d or an ISO time` | `since` was not a number with m, h, d or w, nor an ISO time | Use `1m` to `30d` or an ISO time |
| `by must be date (published or updated) or found (first seen by the radar)` | Another value of `by` | Use `date` or `found` |
| `by must be date or found`, HTTP 400 on `/api/week`, `/week.md` or `/api/picks` | Another value of `by` | Use `date` or `found` |
| `week 2026-W40 is older than the 30 days the radar keeps` | `week=` named a week that ended before the store's window | Ask for `this`, `last` or a week inside the last 30 days |
| `week 2026-W52 has not started` | `week=` named a future week | Ask for `this`, `last` or a past week |
| `week 'X' is not like 2026-W48, this or last` | `week=` was not an ISO week name | Use `this`, `last` or a name like `2026-W48` |
| `week 'X' does not exist` | `week=` named a week number the year does not have, such as W53 in a 52-week year | Use a week the year has |
| GitHub `partial` with `network error (IncompleteRead)` | A villa listing was cut off three times in a row; the repository search results of the same check are still kept | Nothing: the next check reads it again |
| News and blogs `partial` with `skipped, the answer was not RSS` or `HTTP ...` | A news search answered with a web page or an error (Bing News sometimes does); the other feeds of the check are kept | Nothing: the next check reads it again |
| GitHub `partial` with `HTTP 403 (rate limited)` | GitHub allows few logged-out calls per hour from one address | Nothing: the next check catches up; unchanged listings come from the ETag cache |
| Journals `partial` with `OpenAlex ...: HTTP 429` | OpenAlex gives each address a daily budget of logged-out calls, and the Space shares its address with other Spaces; seen on the first check after the 2.0.0 deploy (26 Nov 2026) | Nothing: Crossref rows still come in, and OpenAlex is read again at the next check |
| News, blogs and videos note `Vesuvius Challenge on YouTube: not reachable from this host` | Hugging Face Spaces do not resolve `www.youtube.com` (a platform rule on outbound traffic, [forum thread](https://discuss.huggingface.co/t/dns-errors-with-youtube/163655)), so the feed never answers from the Space; from 2.0.0 to 2.1.0 this showed as `network error (URLError)` and kept the source `partial` on every check. Since 2.2.0 only this DNS failure of a feed marked `dns_blocked_ok` is let off | Nothing on the Space; run `python scanner.py` locally to read the videos. Any other failure of the feed (`network error (URLError: ...)` with its reason, or `HTTP ...`) still marks the source `partial` |
| `semantic` missing on items | The model has not loaded yet, or is off | Wait for the first check; keyword scores still apply |
| 429 from `/api/check` | A check started under 5 minutes ago | Wait `retry_after` seconds |
| A villa item shows "opened by" but no Latest update | Nothing the radar read explains its newest update: a push the commit dates do not match, a review on a pull request past the per-check lookup budget, or a comment older than the three pages of comments the first check reads | Nothing: the card never credits an older comment for a later change; the next check that sees an explaining update fills it in |

## How it works

1. A collector thread checks each source on its own schedule (`every_min` in `radar.json`: GitHub and Hugging Face 20 minutes, arXiv, PyPI and the blog 60, Zenodo 120, journals 180). Each check reads from 6 hours before the last good one; the first reads `backfill_days`.
2. For ScrollPrize/villa, the latest update of each issue and pull request comes from three repository-wide listings since the check's start time (issue and pull request comments, review comments, up to three pages of 100 each, and the newest 100 issue events), so their cost does not grow with the number of items. An update counts as the one that moved an item when it falls within 2 minutes of the item's updated time and after its opening (30 minutes for a pull request's newest commit, whose own time can sit before the push); a comment or review is preferred to a bare event in that window. A pull request those listings do not explain gets its reviews and newest commit read one by one, at most `pr_lookups` (2) per check, and the answer is remembered until the pull request changes again. The item's own text and score still come from the issue or pull request itself.
3. Each item is scored by keywords (`Scorer` in `scanner.py`): scroll terms add 45 plus 5 for each more (at most 15 more); in each topic a strong term counts on its own and a weak term counts half and only with a context term; negative terms take points off.
4. The meaning model (`Semantic`) embeds the title and the first 600 characters of the summary (`embed_chars`) and takes the cosine to the nearest anchor sentence; 0.70 maps to 0 and 0.80 to 100. The rule score is the higher of the keyword score and 0.55 meaning plus 0.45 keywords. A cosine of 0.76 or more adds that anchor's topic.
5. The learned head (`Head`, `head.json`) sets the shown score: ridge coefficients on the 384-number embedding and on eight metadata features (keyword and meaning scores, stars, likes and upvotes, new repository, links code, summary length, merged pull request) plus a one-hot of source and kind, then a monotone map to 0 to 100. Items with no embedding use the metadata-only head. The scroll floor (`scroll_floor` in `radar.json`, `apply_scroll_floor`) then raises, never lowers, an arXiv, journal, Zenodo or blog and news item that matched a specific scroll term and has a meaning score of 50 or more to the mean of the learned and rule scores; the head's own score stays in `learned_score` and `lifted` says why. The Space applies it again to stored items when it starts, so a change of the rule reaches old items too. Without `head.json` the rule score is shown.
6. The villa weight (`villa_weight` in `radar.json`, `reweight` in `scanner.py`): villa pull requests and issues are common and would look more important than they are, so their score is multiplied by `weight` (0.6) and the band recomputed. They stay listed, and `score_base` keeps the score before it. A merged villa pull request whose title or labels (not the summary) match `core_terms` (surface tracing, sheet seating and switches, ink detection, tifxyz, flattening) keeps `merged_core_weight` (1.0). Releases, new repositories, papers, datasets and models are never weighted. It runs on every item merged and on every stored item at start.
7. Items whose rule score is `keep_score` (12) or more are merged into the store, which keeps `first_seen` and drops items older than 30 days.
8. Every request filters the store, so changing the lookback is instant. One person can hold several accounts: `people` in `radar.json` maps each listed account or nickname to one name (Chase Hendrick for ChaseHendrick, SharpMeow and Sharpie), which Top contributors counts as one person, search matches and the page shows, with the account in a tooltip.

## Cost and time

Free: a CPU Space (cpu-basic), no paid compute. The first collection after a start (30 days of backfill, every item read by meaning) took about 4 minutes on the Space (29 Oct 2026, private preview): arXiv 226 s for 1,000 listings (136 kept), Hugging Face 211 s for 1,255 (223 kept), GitHub 116 s for 205 (158 kept), Zenodo 111 s, journals 43 s, PyPI and the blog under 2 s; 591 items in 30 days. Later checks embed only items they have not seen, and the vectors are kept beside the store. Since 30 Oct 2026 a GitHub check reads villa's comments, review comments and issue events too: 3 more logged-out calls on a quiet check and up to 9 on a busy one (with the two pull request lookups), still within GitHub's 60 logged-out calls an hour at the 20 minute schedule. The page and API answer in well under a second meanwhile. In a 4-core cloud container the same model read about 2.5 texts of 600 characters per second while other sources were running.

## For agents

- **Command:** `curl -s "https://sharpmeow-vesuvius-radar.hf.space/api/items?since=1d&min_score=35&compact=true"`, or the MCP tool `search_items`; for a week, `curl -s "https://sharpmeow-vesuvius-radar.hf.space/api/week?week=last"` or `weekly_digest`.
- **Parse:** `matched` and `items[].{score,band,title,url,source,topics}`; `/api/sources` for whether each source is current.
- **Rerun:** safe; reads only. `POST /api/check` starts a check for everyone, at most once in 5 minutes.
- **Success:** HTTP 200 and `matched` present.
- **Not a pass:** a source in state `partial` or `error` means its items may be missing; a high score is relevance, not quality.
- **Go-ahead:** Nothing.
- **Never:** present a score as a judgment of a paper, or copy item text without its source link.
- **Deploy:** upload `spaces/vesuvius-radar/` from merged `main` to the Space without deleting other files. The social card `static/og.jpg` and the Space thumbnail `static/og-vesuvius.jpg` live only on the Space (binaries stay out of Git, as with Unroll's `og.jpg`); they are screenshots of the page's own hero art at 1200 x 630, made with Playwright, and a redeploy leaves them in place.

## Tests

`python -m unittest tests.test_vesuvius_radar -v`. Covers the scorer and its breakdown, text cleaning and unsafe links, lookbacks from 1 minute to 30 days, the `found` window, views, filters and sorting, overview and briefing, CSV and RSS, merging, the check cooldown, the MCP server, the shared embedding text and the vector cache, the villa watch's latest-update credit against a faked GitHub (the commenter and what they said, the opener kept, an approval found by the bounded lookup and remembered, an old comment never credited for a newer update), the comment-to-text cleaning, the weekly digest (ISO weeks, counts by creation time, low scores kept out of the comparison, Markdown), top picks, the escaped item page and its 404, that every 1.x address still answers, the OpenAlex rows (abstracts, DOI keys, the citation lookup) and the YouTube Atom feed against fakes, and the public-safety scan of the Space's files. It does not fetch any source or load the model.

## History

- 2026-10-29: first version (1.0.0), built from `8491642`, tested in a private Space, then made public.
- 2026-10-30: version 1.1.0 ([PR #285](https://github.com/ChaseHendrick/Scrolls/pull/285)). Villa issue and pull request cards say who made the latest update and what it said, with the opener kept as "opened by" (a card for villa #193 credited only the issue's opener for a newer comment by someone else); "Why this score" and "More like this" open separate panels (they opened the same one); long titles wrap on phones. Items gain `activity`; CSV gains `update`, `update_by`, `update_said` and `update_url`; RSS and the briefing name the update.
- 2026-10-30: version 1.1.1 ([PR #287](https://github.com/ChaseHendrick/Scrolls/pull/287)). A cut-off download (`IncompleteRead`) is retried like a refused one, and a villa listing that still fails is a `partial` note that keeps the check's repository search results; the first check after the 1.1.0 redeploy had lost every GitHub item to one cut-off download.
- 2026-10-30: version 1.1.2 ([PR #303](https://github.com/ChaseHendrick/Scrolls/pull/303)). The minimum score no longer snaps back to 20: Hugging Face opens the Space as `?__theme=system`, which the page took for a shared link that reset every saved filter. Only filter parameters count as a link now, a link without `min` keeps the saved minimum, and the page's own links always name `min`. ChaseHendrick, SharpMeow and Sharpie count and show as one person, Chase Hendrick (`people` in `radar.json`; items gain `who_name`). The meaning switch is labeled "Match ideas, not words", explained in its tooltip and greyed out with an empty search box; the Refresh button wears a light halo in the light, dark and Vesuvius themes.
- 2026-10-30: version 1.2.0 ([PR #305](https://github.com/ChaseHendrick/Scrolls/pull/305)). More sources: the blog source became News and blogs, which also reads news searches (Google News for the Challenge and the Herculaneum scrolls, Bing News for "herculaneum scrolls" and "vesuvius challenge", Hacker News for both). Unlike the blog's own posts, a news story has no base points and goes through the scorer like any listing (kind `news`, `who` the outlet, `feed` the search); a story found by several searches is kept once, Bing's click-counter link is replaced by the article's, and a feed that fails is a note while the others count. GitHub also searches `org:ScrollPrize`, which finds the organizers' repositories the keyword searches missed. A first read from a cloud container on 30 Oct kept 10 of 17 listings from the last 30 days, the blog post included, in about 5 s.
- 2026-10-30: version 1.2.1 ([PR #306](https://github.com/ChaseHendrick/Scrolls/pull/306)). Fixes from a review of 1.2.0's news searches: a Hacker News story's discussion is a Discussion link (the card read "NaN comments", since `comments` is a count on GitHub cards; items gain `discussion_url`); the learned score treats a news story as a source of its own instead of giving it the weight it learned from the Challenge blog's own posts, which lifted press stories by about 16 raw points; the Challenge team view keeps the blog's posts but not news stories; a story found by several searches is kept as the copy that links the article itself and has a description (Google's links are redirects with no text); and stories in any script keep their own ids (titles in Chinese, for example, all became one).
- 2026-10-31: version 1.2.2 ([PR #310](https://github.com/ChaseHendrick/Scrolls/pull/310)). Chase asked for the license placeholder to read in words and for the Spaces to remember a reader's theme: GitHub's `NOASSERTION` shows as "Other license" (Hub `other` and `unknown` in words too, the raw value kept in the tooltip and the API), and with no saved theme the page follows Hugging Face's own theme (`?__theme=`) before the system, so the theme holds on Safari too, which forgets a framed page's storage after the session. The Auto button shows as chosen when it is the choice, whatever theme it shows.
- 2026-11-26: version 2.0.0 ([PR #387](https://github.com/ChaseHendrick/Scrolls/pull/387); deployed on Chase's yes). A This week tab: each ISO week against the week before, with counts of new items scored medium or high (by creation time, so a week's count does not drain as items get updated, and without arXiv's hundreds of low-scored papers), the topics that got busier or quieter, the ten best active items and lists of papers, code, data and models, villa merges, posts and videos; also as `/api/week`, `/week.md`, `/week.xml` and the MCP tool `weekly_digest`. Top picks above the charts (`/api/picks`, `top_picks`). Every item has its own page, `/item?id=`, with link-preview tags (Share page). Journals also read OpenAlex: works matching the scroll queries, and works citing three founding papers (Seales et al. 2016, Parker et al. 2019, Mocella et al. 2015), marked "cites the field"; a work Crossref also lists stays one row. News and blogs became News, blogs and videos and reads the Challenge's YouTube channel feed. A social card and a Space thumbnail (`static/og.jpg`, `static/og-vesuvius.jpg`, kept on the Space only); the Space card was rewritten. With the collector off, the page loads the saved vectors before warming them, as the collector does. A first OpenAlex and YouTube read from a cloud container on 26 Nov kept 3 OpenAlex works not in Crossref, one citing a founding paper, in about 8 s.
- 2026-11-27: version 2.1.0 (`47482f5`). Chase asked for a better scorer. The learned head ranked papers on the Herculaneum scrolls by their source (arXiv, journals, Zenodo), below minor villa pull requests; the scroll floor lifts them (preregistered and checked against blind ratings, see Checks and controls). "Why this score" says when a score was raised.
- 2026-11-30: version 2.2.0 ([PR #413](https://github.com/ChaseHendrick/Scrolls/pull/413)). A Hide villa PRs and issues box under More (off by default, saved with the viewer's filters in the browser and kept when a shared link opens; `hide_villa` in the API and MCP) leaves villa pull requests and issues out of the list, counts, charts and exports. News, blogs and videos had been `partial` (one source not healthy) on every check since 2.0.0: the Space cannot resolve `www.youtube.com`; the feed is now marked `dns_blocked_ok`, and network notes say why a fetch failed. A merged villa pull request is exempt from the villa weight by its title and labels only (folds in draft PR #406).

## Related

- [`docs/tools/README.md`](README.md): the other tools and Spaces.
- [`docs/logs/2026-10-07-literature.md`](../logs/2026-10-07-literature.md): the literature note, which the radar can feed.
