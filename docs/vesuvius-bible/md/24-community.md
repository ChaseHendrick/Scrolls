<a id="ch-community"></a>

# Community and People {#ch-community}

> **Chapter summary.** The Vesuvius Challenge is a hybrid of open competition and in-house work: a Discord community, open-source progress prizes, a paid segmentation (annotation) team from 2023, an in-house research team from 2025, a papyrology team, and partners at libraries and synchrotrons. The organizers credit five things for the 2023 success: an inspiring goal, a solid starting point, blending competition with cooperation, hiring segmenters, and many small breakthroughs. In December 2026 the team is led by Paul Henderson (technical) and Federica Nicolardi (papyrology), and the public counts show a busy year: 128 awards in 2026, and commits to the shared code from 100 different names in the last ten weeks. This chapter describes the structure, the people named in public sources, and the community's working norms.

## How the community is organized

| Group | Role | Source |
|---|---|---|
| Organizers | Scroll Prize, Inc.; founders Nat Friedman, Daniel Gross, Brent Seales; led in December 2026 by Paul Henderson (technical lead) and Federica Nicolardi (papyrology lead) | [VC-GrandPrize] [VC-FAQ] [VC-Home] |
| EduceLab (University of Kentucky) | scanning, Volume Cartographer, ink-id, EduceLab-Scrolls dataset | [VC-GrandPrize] [VC-Data] |
| Segmentation (annotation) team | hired in early summer 2023 to trace papyrus and open-source segments; in early 2024 Ben Kyles, David Josey and Konrad Rosenberg; in December 2026 David Josey (lead), Kendra Brown and Laura Trojak | [VC-GrandPrize] [VC-Home] |
| Technical review team | reproduces submissions | [VC-GrandPrize] |
| Research and platform teams | hired from 2025; members forfeit prize eligibility; no open roles on 23 December 2026 | [VC-Hiring2025] [VC-Jobs] |
| Papyrology team | reviews readings independently and blind; led by Federica Nicolardi since 2025 | [VC-FirstTitle] [VC-HardParts] [VC-Home] |
| Contestants and contributors | Kaggle teams, progress-prize winners, tool builders | [VC-Winners] |
| Partners | Institut de France, Biblioteca Nazionale di Napoli, Bodleian Libraries, Diamond Light Source, ESRF, the Getty, Kaggle, AWS Open Data | [VC-GrandPrize] [VC-Scroll5] [VC-FirstScroll] [VC-WeAreCooking] |

## What the organizers say worked

After the 2023 Grand Prize, the organizers listed what they believed was important [VC-GrandPrize]:

1. **"An inspiring goal and a clear target."** The unusual goal "drew more press and donations early on" and "attracted an intrinsically motivated community".
2. **"A solid starting point."** Brent Seales's team "spent two decades making the first scroll scans, building Volume Cartographer, demonstrating the first success in virtual unwrapping, and proving that Herculaneum ink can be detected in CT".
3. **"Blending competition and cooperation."** A grand prize alone "would suffer from information 'hoarding'". Progress prizes "often in the $1,000-10,000 range" every two months, conditional on open-sourcing, helped with "leveling up" the entire community, let winners reinvest in equipment or time, and helped people form teams.
4. **"Hiring an in-house segmentation team."** The "(then somewhat controversial)" decision to pay labelers, because segment quality was hard to judge before ink detection worked, labeling is tedious with "a long learning curve", and prize feedback loops are slow. "We were not dogmatically attached to just being referees; we were willing to run out onto the field and kick the ball a little."
5. **"Maximizing surface area for breakthroughs."** "Even ideas and discoveries landing outside the critical path were still important, because a massive search space had to be exhausted."

At the start, "most of us estimated that we had a less than 30% probability of success within the year" [VC-GrandPrize].

## Size and activity

Systematic membership counts are not published in the sources consulted. Indicators:

| Indicator | Value | Date | Source |
|---|---|---|---|
| Discord members | more than 400 | first week, March 2023 | [VC-Launch] |
| Data registrations | more than 300 | first week, March 2023 | [VC-Launch] |
| Kaggle contestants with submissions | almost 100 | first week, March 2023 | [VC-Launch] |
| Kaggle ink competition | "hundreds of teams" | 2023 | [VC-GrandPrize] |
| Segmented area | almost 200 cm2; more than 600 cm2; more than 1,000 cm2 | May, August, October 2023 | [VC-SignsOfProgress] [VC-4thFragment] [VC-SegTooling2Winners] |
| Progress-prize submissions | 11 | March 2026 | [VC-WeAreCooking] |
| Progress-prize submissions | 58, of which 13 awarded | July 2026 | [VC-July2026] |
| First Letters submissions on one scroll | 25 for PHerc. 306B; 37 for PHerc. 211, from 15 contestants and teams | November 2026 | [VC-PHerc306B] [VC-PHerc211] |
| Different author names in the villa commit log | 82 in the twelve months to 15 October 2026; 100 in the ten weeks after it | 23 December 2026 | [Villa-2026-12-23] |
| Award entries in the winners list | 54, 92, 16, 128 | 2023, 2024, 2025, 2026 (to 23 December) | [VC-Winners] |

The author names were counted by the editors from the public commit log; two names in each count are programs, and one person can appear under two names. On 17 December 2026 the organizers wrote that submissions "have been pouring in over the past few weeks" and that they had "a mountain of submissions to review" [VC-PHerc358]. No count of all submissions since July 2026 has been published in the sources consulted.

![Two-panel chart: left, segmented area of Scroll 1 data in 2023 rising from about 200 to over 1,000 square centimeters; right, number of prize awards per year 2023 to 2026.](../figures/charts/community_growth.svg)
*Figure 24.1. Two public indicators of community activity: segmented area reported during 2023 (left) and number of awards per year in the winners list (right; 2026 to 23 December). Chart by the editors. Data: data/community_indicators.csv from [VC-SignsOfProgress], [VC-4thFragment], [VC-SegTooling2Winners] and [VC-Winners]. License: CC BY 4.0 (this book).*

## People named in public sources

The list below gives people with a documented public role, in the words of the sources. It is not complete and does not rank contributions.

### Founders and organizers

- **Nat Friedman:** co-founder, "instigator and main sponsor"; announced the 2027 Grand Prize [VC-GP2027]. The homepage also calls him director [VC-Home].
- **Daniel Gross:** co-founder [VC-GrandPrize].
- **W. Brent Seales:** co-founder; professor at the University of Kentucky whose EduceLab imaged the scrolls in 2019 [VC-FirstLetters] [VC-GrandPrize]; principal advisor in 2026 [VC-Home].
- **Paul Henderson:** technical lead [VC-Home]; author of the spiral-fitting method [Henderson2026] and an author of the late 2026 newsletters [VC-Ink3DPrize].
- **Federica Nicolardi:** papyrology lead [VC-Home]; see below.
- **Stephen Parsons:** Seales's former graduate student who showed ML ink detection on fragments; dissertation *Hard-Hearted Scrolls* [VC-FirstLetters] [VC-InkTutorial]; listed on the homepage under advisors and alumni, as project lead [VC-Home].
- **Giorgio Angelotti:** first author of the PHerc. 1667 paper [Angelotti2026a]; listed under advisors and alumni, as project and technical team lead [VC-Home].
- **Seth Parker (C. Seth Parker):** started Volume Cartographer in 2013 [VC-NewScans2023].
- **J. P. (Jan Paul) Posma:** listed under advisors and alumni, as project lead [VC-Home]; on the technical jury of the first open source prizes in March 2023 [VC-KaggleIncrease] and co-author of the PHerc. 1667 preprint [VC-OpenProblems2026]. He is the "JP" whom the launch newsletter names beside Stephen and Seth for the first Q&A [VC-Launch].

### Papyrologists quoted

- **Federica Nicolardi:** papyrology team lead; identified the Theophrastus quotation in PHerc. 172 [VC-Column172] [VC-HardParts].
- **Richard Janko:** commented on rolls without an umbilicus and on the 2023 text [VC-PapyrologyQA] [VC-GrandPrize].
- **Robert (Bob) Fowler:** quoted on the 2023 text [VC-GrandPrize].
- **Daniel Delattre**, **Maria Chiara Robustelli:** readings in PHerc. 172 [VC-Column172].
- **Marzia D'Angelo:** with Nicolardi, readings in PHerc. 846A [VC-PHerc846].

The papyrology team on the homepage in December 2026 is Marzia D'Angelo, Kilian Fleischer, Alessia Lavorante, Michael McOsker, Maria Chiara Robustelli, Claudio Vergara and Rossella Villa, led by Nicolardi. Delattre, Gianluca Del Mastro, Fowler, Janko and Tobias Reinhardt are advisors [VC-Home].

### Research team and co-authors (2026)

The PHerc. 1667 preprint lists G. Angelotti, S. Parsons, F. Nicolardi, Y. Nader, S. Johnson, D. Josey, P. Henderson, H. Schilling, J. Rudolph, F. McDonald, E. R. Dal Prá, P. Tafforeau, A. Mirone, C. S. Parker, J. P. Posma, B. Kyles, C. Vergara, A. Lavorante, R. Villa, M. C. Robustelli, M. D'Angelo, G. Del Mastro, M. McOsker, K. Fleischer, C. Chapman, N. Friedman and W. B. Seales [VC-OpenProblems2026] [Angelotti2026a]. Paul Tafforeau and Alessandro Mirone are also co-authors of the new-scan dataset citation [VC-Data].

The technical team on the homepage is smaller than this author list. In December 2026 it names Paul Henderson, Sean Johnson, Hendrik Schilling, Elian Rafael Dal Prá and Johannes Rudolph; Angelotti, Parsons, Posma, Youssef Nader, Ben Kyles, Julian Schilliger and Forrest McDonald appear under advisors and alumni [VC-Home]. Kyles and McDonald won awards for their own tools in October 2026 [VC-Winners].

### Prize winners

Grand Prize 2023: Youssef Nader, Luke Farritor, Julian Schilliger. First Ink: Casey Handmer. First Title: Marcel Roth and Micha Nowak. Every award is listed in Appendix B [VC-Winners].

First Letters winners since October 2026, each for 10 letters in a scroll where nothing had been read before [VC-Winners]:

| Scroll | Winners | Announced |
|---|---|---|
| PHerc. 343 | Erwin Nieuwlaar | 8 October 2026 [VC-PHerc343] |
| PHerc. 306B | Liam Warner and Nicola Bodill | 2 November 2026 [VC-PHerc306B] |
| PHerc. 211 | Priyank Aranke | 15 November 2026 [VC-PHerc211] |
| PHerc. 846A | Jeff Chen and David Chen, son and father | 24 November 2026 [VC-PHerc846] |
| PHerc. 846B | Brian Koenders | 24 November 2026 [VC-PHerc846] |
| PHerc. 358 | The Greek Library Team: Jules Deret, Thibault Wagret and Luc Pommeret | 17 December 2026 [VC-PHerc358] |
| PHerc. 125 | Urim and Thummim: Seth Andrew Stewart and family | 28 December 2026 [VC-SantaLetters] |
| PHerc. 257 | Priyank Aranke | 28 December 2026 [VC-SantaLetters] |
| PHerc. 1218 | Priyank Aranke | 28 December 2026 [VC-SantaLetters] |
| PHerc. 1545 | The Garden Variety: Otto Watson-Brown, Liam Warner and Nicola Bodill | 28 December 2026 [VC-SantaLetters] |

The First Letters Prize closed on 24 December 2026 [VC-FirstLettersClosed]. The table holds all ten prizes.

Two of these prizes went to teams that joined technical skill with knowledge of Greek. Nicola Bodill had drawn ink labels by hand for years, and two of the three members of the Greek Library Team teach ancient languages [VC-PHerc306B] [VC-PHerc358]. The newsletters also thank the contestants who came close.

## Working norms

The norms below are stated in prize rules and tutorials:

- **Open source to win.** Code must be released under a permissive license to accept a prize [VC-Prizes]. The 3D Ink Detection Prize is stricter in time and looser in license: code, weights and training data must be public by the deadline of 10 January 2027, and non-commercial licenses are fine [VC-Prizes].
- **Release early.** Progress prizes favor work "released or open-sourced early", that "actually get used", improves results "on real data", fixes bugs in tools people use, and is "well documented" [VC-Prizes].
- **Show it beside the alternative.** Since December 2026 the rules ask for side-by-side images against existing methods, "on diverse real data, not just on one cherry-picked region" [VC-Prizes].
- **Build, do not only audit.** The rules now say: "We discourage standalone analytic, auditing or evaluation tools, and instead encourage work that directly advances unwrapping or ink detection" [VC-Prizes]. The October version still favored analytic tools that gave "insightful, actionable" information.
- **Use community formats.** OME-Zarr or Zarr arrays, tifxyz quadmeshes, triangular meshes [VC-Prizes].
- **Bundle small fixes.** Several small PRs in a month go in one submission; new methods, models or datasets each get their own [VC-Prizes].
- **Embargo discoveries.** The rules say "you must not make your discovery public until the prize is officially announced" [VC-Prizes]; hidden text is not to be published without written approval [VC-FAQ].
- **Use the prize's own form.** Each prize has a submission form on the prize page [VC-Prizes]. In October 2026 the rules also required registration on Discord; that sentence is gone from the page of 23 December.

## AI in the work

Machine learning is central to the pipeline ([Chapters 17](17-surface.md#ch-surface) and [21](21-ink.md#ch-ink)). Since 2026 the team has also used autonomous agents: "a swarm of automated agents that perform research on ink detection model architectures and training", inspired by an open-source autoresearch project, which found a cross-scroll configuration that nearly doubled validation Dice on PHerc. 1667 [VC-WeAreCooking] [VC-OpenProblems2026]. VC3D has an "agent bridge" that received fixes in a 2026 progress round [VC-Winners].

Contributors use coding assistants too, and villa has rules for it. The project supports "the use of LLMs as coding assistants" and uses them itself, but a fix must "come as a result of a human interacting with the codebase in an attempt to work on the scroll data". A pull request written by a model needs human-written commentary and a test on real scroll data, and "fishing expeditions" for bugs may be closed [Villa-2026-12-23].

A broader comparison by the editors' research notes: undeciphered scripts such as Linear A lack a bilingual anchor, so statistical or AI methods "cannot confirm a reading"; the Herculaneum texts are in known languages, so the machine task is recovering ink and letters, not meaning. *This comparison rests on secondary search summaries and is marked unverified* [AIChallenges2026]. For texts that are already legible, two models propose restorations that experts then judge: Ithaca for Greek inscriptions, where historians working with the model restored damaged text more accurately (72 percent) than the model alone (62 percent) or historians alone (25 percent) [Assael2022], and Aeneas for Latin inscriptions, which also finds parallel texts [Assael2025].
