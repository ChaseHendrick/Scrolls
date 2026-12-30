<a id="ch-ledger"></a>

# The Prize Ledger {#ch-ledger}

> **Chapter summary.** On 23 December 2026 the public winners list records 290 individual awards totaling **$2,287,250** in 39 rounds from April 2023 to December 2026. That is 57 awards and $328,750 more than on 15 October 2026. The 2023 Grand Prize ($850,000 including runners-up) accounts for 37 percent of the money; 254 progress and open-source awards account for $657,250. This chapter tabulates the rounds, years, categories and award sizes, lists the prizes that are still open, and explains how the ledger was compiled. The First Letters Prize closed on 24 December 2026; its last four winners were named on 28 December, after this count, so their $200,000 is not in these figures [VC-SantaLetters]. With it the winners page gives $2,487,250. The full award-by-award ledger is in Appendix B.

## How the ledger was compiled

The ledger was parsed from the challenge's winners page (scrollprize.org/winners, retrieved 15 October 2026 and read again in full on 23 December 2026), which lists each award with an amount, a title, the recipients and usually a link [VC-Winners]. Three August 2026 awards without links were added by hand from the same page: $1,000 to Domenico Russo, $1,000 to Mihajlo Nestorović and $250 to Armando Gaona de Stefani. The parsed August total then matched the $31,000 stated for that round. Three October 2026 awards also have no link: $500 for a Discord chat search, $250 for a spiral-fitter fix on the Mac and $250 for a fix to the Copy displacement tracer. On 23 December the 233 older awards were unchanged, apart from two dead GitHub links that the page had replaced with archive copies. The awards of all 39 rounds add up to the amounts in their headings, and the sum equals the $2,287,250 that the page itself states [VC-Winners]. Each award is dated by the month of the round heading on the winners page, which is usually the month of the work, not of the announcement. For example, the 2023 Grand Prize is dated December 2023 though announced on 5 February 2024, and the First Automated Segmentation awards are dated December 2024 though announced in January 2025 [VC-GrandPrize] [VC-FASP]. The First Letters Prize for PHerc. 306B stands under October 2026 but was announced on 2 November [VC-PHerc306B]. The progress awards for October and November 2026 were posted on 13 November and 14 December [Villa-PR2517] [Villa-PR3011].

Limitations:

- Prizes that were announced but **never awarded** are not in the ledger: the 2024 Grand Prize ($200,000), the 2024 first-letters prizes for Scrolls 2 to 4, the Read an Entire Scroll Prize and the Unwrapping at Scale Prize [VC-FASP] [VC-MultipleScrolls].
- **Confidential** prizes, such as the 10 x $250 private prizes of April 2023 and the 5 x $200 Private Progress Pics Prize of December 2023, are not published as winners and are excluded [VC-PrivatePrizes2023] [VC-ProgressPics].
- Team awards are recorded once per team, not divided among members.
- Amounts are nominal US dollars, not adjusted for inflation.

Data: data/prize_awards.csv (one row per award) and data/prize_rounds.csv (one row per round).

## By year

| Year | Awards | Total |
|---|---|---|
| 2023 | 54 | $1,159,000 |
| 2024 | 92 | $340,500 |
| 2025 | 16 | $88,000 |
| 2026 (to 23 December) | 128 | $699,750 |

*Table 14.1. Awards by year of round. Source: [VC-Winners].*

## By category

| Category | Awards | Total | Share |
|---|---|---|---|
| Grand Prize (2023 winner and three runners-up) | 4 | $850,000 | 37.2% |
| Progress and open-source prizes | 254 | $657,250 | 28.7% |
| Milestones (first letters, first ink, first title, autosegmentation) | 12 | $480,000 | 21.0% |
| Kaggle competitions (ink 2023, surface 2026) | 20 | $300,000 | 13.1% |

*Table 14.2. Awards by category. Shares are of $2,287,250. Source: [VC-Winners].*

![Bar chart of prize money by category: Grand Prize 850,000 dollars, progress prizes 657,250, milestones 480,000, Kaggle 300,000.](../figures/charts/prize_categories.svg)
*Figure 14.1. Prize money by category, April 2023 to December 2026. Chart by the editors, redrawn 23 December 2026. Data: data/prize_awards.csv from [VC-Winners]. License: CC BY 4.0 (this book).*

## By round

| Round month | Round | Total |
|---|---|---|
| 2023-04 | Open Source | $10,000 |
| 2023-06 | Segmentation Tooling | $45,000 |
| 2023-07 | Kaggle Ink Detection | $100,000 |
| 2023-09 | Ink Detection Followup | $12,000 |
| 2023-10 | First Letters & Ink | $60,000 |
| 2023-10 | Segmentation Tooling 2 | $45,000 |
| 2023-11 | Open Source | $25,000 |
| 2023-12 | Grand Prize 2023 | $850,000 |
| 2023-12 | Open Source | $12,000 |
| 2024-03 | Open Source | $42,500 |
| 2024-04 | Open Source | $35,000 |
| 2024-05 | Open Source | $29,000 |
| 2024-06 | Open Source | $12,500 |
| 2024-07 | Open Source | $11,000 |
| 2024-08 | Open Source | $41,000 |
| 2024-09 | Open Source | $48,500 |
| 2024-10 | Open Source | $18,500 |
| 2024-11 | Open Source | $29,000 |
| 2024-12 | First Automated Segmentation | $60,000 |
| 2024-12 | Open Source | $13,500 |
| 2025-02 | Open Source | $10,500 |
| 2025-04 | Open Source | $7,000 |
| 2025-05 | Open Source | $7,000 |
| 2025-05 | First Title Prize | $60,000 |
| 2025-06 | Open Source | $2,500 |
| 2025-07 | Open Source | $1,000 |
| 2026-03 | Kaggle Surface Detection | $200,000 |
| 2026-03 | Open Source | $1,000 |
| 2026-05 | Progress Prizes | $12,000 |
| 2026-06 | Progress Prizes | $3,000 |
| 2026-07 | Progress Prizes | $33,500 |
| 2026-08 | Progress Prizes | $31,000 |
| 2026-09 | Progress Prizes | $40,500 |
| 2026-10 | First Letters: PHerc. 343 | $50,000 |
| 2026-10 | First Letters: PHerc. 306B | $50,000 |
| 2026-10 | Progress Prizes | $40,750 |
| 2026-11 | First Letters: PHerc. 211, 846A and 846B | $150,000 |
| 2026-11 | Progress Prizes | $38,000 |
| 2026-12 | First Letters: PHerc. 358 | $50,000 |

*Table 14.3. Every round in the winners list. Source: [VC-Winners].*

![Bar chart of prize money per month from April 2023 to December 2026 on a logarithmic axis, with a cumulative line rising to about 2.29 million dollars.](../figures/charts/prizes_over_time.svg)
*Figure 14.2. Prize money per month (bars, log scale; rounds of the same month are added together) and cumulative total (line). Chart by the editors, redrawn 23 December 2026. Data: data/prize_rounds.csv from [VC-Winners]. License: CC BY 4.0 (this book).*

## Award sizes

| Amount | Number of awards |
|---|---|
| $250 | 35 |
| $500 | 31 |
| $1,000 | 87 |
| $1,500 | 4 |
| $2,000 | 2 |
| $2,500 | 50 |
| $3,000 | 6 |
| $5,000 | 24 |
| $8,000 | 1 |
| $10,000 | 20 |
| $15,000 | 2 |
| $20,000 | 10 |
| $25,000 | 1 |
| $30,000 | 3 |
| $40,000 | 2 |
| $50,000 | 9 |
| $60,000 | 2 |
| $700,000 | 1 |

*Table 14.4. Distribution of award sizes. The most common award is $1,000 (87 awards), followed by $2,500 (50), $250 (35) and $500 (31). Source: [VC-Winners].*

![Histogram of the number of awards at each amount from 250 dollars to 700,000 dollars, one bar per amount.](../figures/charts/award_sizes.svg)
*Figure 14.3. Number of awards at each amount. Chart by the editors, redrawn 23 December 2026. Data: data/prize_awards.csv. License: CC BY 4.0 (this book).*

## Frequent contributors

The table counts award entries that name a contributor. It measures how often a person's work was recognized, not money received, since team prizes are not divided.

| Contributor | Award entries naming them |
|---|---|
| Yao Hsiao | 16 |
| James Darby | 16 |
| Sean Johnson | 12 |
| Hendrik Schilling | 12 |
| William (Will) Stevens | 12 |
| Chuck (Khartes) | 9 |
| Dalufishe | 9 |
| Forrest McDonald | 9 |
| Santiago Pelufo | 8 |
| Johannes Rudolph | 8 |
| Youssef Nader | 6 |
| Ben Kyles | 6 |
| Luke Farritor | 5 |
| Julian Schilliger | 5 |
| Paulo Sergio Camillo | 5 |
| Leonel Wainer | 5 |
| Philip Allgaier | 4 |
| Giorgio Angelotti | 4 |
| Domenico Russo | 4 |

*Table 14.5. Contributors named in four or more award entries (simple matching of names and handles on the winners list; spelling variants may be missed). The first edition left out Dalufishe and counted Julian Schilliger once too few. Source: [VC-Winners].*

## Prizes still open

Five prizes or prize series are open on 24 December 2026. Conditions are in [Chapter 13](13-2026.md#ch-2026).

| Prize | Still to be won | Deadline (11:59pm Pacific) |
|---|---|---|
| 3D Ink Detection | $150,000 | 10 January 2027 |
| 2027 Grand Prize, four places | $1,000,000 | 25 June 2027 |
| Title of PHerc. Paris 4 | $50,000 | 25 June 2027 |
| Best Submission of the Month | $20,000 every month | next: 31 December 2026 |
| Other progress prizes | typically $250 to $20,000 each | next: 31 December 2026 |

*Table 14.6. Open prizes. Source: [VC-Prizes].*

**First Letters is closed.** The First Letters Prize closed on 24 December 2026, announced by the organizers [VC-FirstLettersClosed]. It paid $50,000 per scroll. All ten prizes are awarded: PHerc. 343, 306B, 211, 846A, 846B and 358, and since 28 December PHerc. 125, 257, 1218 and 1545 [VC-Winners] [VC-SantaLetters].

The page's headline pool, $2,290,000 on 23 December, is a different sum. The page's source file adds up $1,000,000 for the Grand Prize, $150,000 for 3D ink, $500,000 for First Letters, $50,000 for the title and $590,000 for a year of progress prizes [Villa-PrizesSource]. The $500,000 is the original ten First Letters Prizes. The first three rows of the table, without the monthly prizes, come to $1,200,000.

## Patterns

Read from the tables above:

1. **One large prize, many small ones.** A single award of $700,000 is 31 percent of all money; 209 of 290 awards are $2,500 or less.
2. **Three phases.** Large competitive prizes in 2023 ($1.16 million); steady monthly progress prizes in 2024 ($340,500); a quieter 2025 with a $60,000 title prize and few progress awards ($88,000) while an in-house research team was built [VC-Hiring2025]; and a 2026 revival with the $200,000 Kaggle surface competition, a guaranteed $20,000 monthly best-submission prize from July and six $50,000 First Letters Prizes from October to December ($699,750 to 23 December).
3. **Tool builders recur.** Contributors to segmentation and viewing tools (Khartes, Volume Cartographer and VC3D, the Segment Browser, ScrollFiesta) appear repeatedly across years. Three of the five best-submission prizes from July to November 2026 went to unwrapping pipelines, one to fiber extraction and one to a surface dataset; none went to an ink model.
4. **First letters came in a burst.** Before October 2026 the list has two prizes for first letters, both from October 2023 and $50,000 together; from October to December 2026 it has all ten of the 2026 prize, $500,000 together, four of them named on 28 December, after the count in this chapter [VC-SantaLetters]. The prize is closed [VC-FirstLettersClosed]. The $1,000 award of August 2026 titled "First Letters on PHerc. 0826" was a progress prize for a documented run of the workflow.
5. **Awards have caught up with the open money.** On 15 October 2026 the open pool on the prizes page was $2,140,000, more than everything awarded to that date. On 23 December the page showed $2,290,000 against $2,287,250 awarded. Without First Letters, which closed a day later, the pool is $1,790,000 [VC-Prizes] [VC-Winners] [VC-FirstLettersClosed].
