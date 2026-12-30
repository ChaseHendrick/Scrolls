# Open prizes

**Snapshot checked 2026-12-30** from the [scrollprize.org/prizes](https://scrollprize.org/prizes) page body (not the homepage card) and its source [`34_prizes.md`](https://github.com/ScrollPrize/villa/blob/521da2e0150349d3cbff46c549b5cec9ed479a37/scrollprize.org/docs/34_prizes.md) and [`prizeEligibility.json`](https://github.com/ScrollPrize/villa/blob/521da2e0150349d3cbff46c549b5cec9ed479a37/scrollprize.org/src/data/prizeEligibility.json) at villa commit `521da2e01503` (read 30 Dec 2026). Machine-readable copy: [`../kit/data/prizes-2026-12-30.json`](../kit/data/prizes-2026-12-30.json), whose amounts, deadlines and volumes `python -m kit.prizewatch` found on the live page on 30 Dec 2026. Earlier snapshots are kept: [`prizes-2026-12-25.json`](../kit/data/prizes-2026-12-25.json) (the same open prizes, with six First Letters awards), [`prizes-2026-12-24.json`](../kit/data/prizes-2026-12-24.json) (one volume a scroll, First Letters closed but still on the page), [`prizes-2026-12-22.json`](../kit/data/prizes-2026-12-22.json) (the same amounts, deadlines and volumes, with First Letters open), [`prizes-2026-12-06.json`](../kit/data/prizes-2026-12-06.json) (17 First Letters volumes including PHerc0358, a maximum of 5 more scrolls, $250,000), [`prizes-2026-11-11.json`](../kit/data/prizes-2026-11-11.json) (20 First Letters volumes, a maximum of 8 more scrolls, $400,000, no 3D prize, Progress deadline 30 Nov 2026), [`prizes-2026-11-03.json`](../kit/data/prizes-2026-11-03.json) (the same, with the Grand Prize by email and a Progress deadline of 31 Oct 2026), [`prizes-2026-10-11.json`](../kit/data/prizes-2026-10-11.json) (a maximum of 9, $450,000, 21 volumes including PHerc0306B) and [`prizes-2026-10-06.json`](../kit/data/prizes-2026-10-06.json) (a maximum of 10, $500,000, 22 volumes including PHerc0343). The live page wins on any disagreement. Eligible lists change: PHerc. 1447 left First Letters on 24 Sep 2026 when the team found text in it ([villa #1887](https://github.com/ScrollPrize/villa/pull/1887)), and each First Letters award takes its scroll off the list.

Change on 28 Dec 2026, read on 30 Dec:

- **All ten First Letters prizes are awarded.** The organizers named the last four winners ([post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters), [winners page](https://scrollprize.org/winners), [villa #3201](https://github.com/ScrollPrize/villa/pull/3201)), $50,000 for each scroll: PHerc. 125, PHerc. 257, PHerc. 1218 and PHerc. 1545. All four stay Grand Prize scrolls. See [its section](#first-letters).
- **The open prizes are unchanged:** the 2027 Grand Prize, the 3D Ink Detection Prize, the PHerc. Paris 4 title and the monthly Progress Prizes.

Changes on 25 Dec 2026, read on the page:

- **A second volume for ten Grand Prize scrolls**, reconstructed on 23 December 2026: PHerc0125, 0191, 0211, 0257, 0268, 0358, 0813, 1203, 1218 and 1447. The ids are in the snapshot (`other_volumes`).
- **3D Ink Detection Prize, which volume counts.** A method may use any volume listed for a scroll. Evaluation is on the highest-z third of the original volume, the one listed first. The same physical region is reserved in every reconstruction, even where its z coordinates differ. See [its section](#3d-ink-detection-prize).
- **First Letters is off the page**, closed since 24 December. Its old rules are on an [archive page](https://scrollprize.org/2027_first_letters) ([villa #3133](https://github.com/ScrollPrize/villa/pull/3133)).
- **Discord:** the page read on 26 December no longer says that you must be registered there.

Change on 24 Dec 2026:

- **First Letters is closed.** The organizers announced on 24 December 2026 that the First Letters Prize is over. Six awards were public that day. The other prizes are unchanged. See [its section](#first-letters).

Changes from 6 Dec to 22 Dec 2026:

- **A sixth First Letters award.** PHerc. 358 to the Greek Library Team, Jules Deret, Thibault Wagret and Luc Pommeret ([post](https://scrollprize.substack.com/p/first-letters-discovered-in-pherc), 17 Dec 2026). First Letters now offers a maximum of 4 more scrolls, up to $200,000, on 16 volumes. PHerc0358 stays a Grand Prize scroll.
- **3D Ink Detection Prize rules.** The page now allows an umbilicus file as an extra input and the ATLAS-15k dataset outside the evaluation regions, applies the 2.5 mm limit to inference only, and names popular models that are allowed. See [its section](#3d-ink-detection-prize).

Changes from 11 Nov to 6 Dec 2026:

- **Three more First Letters awards.** PHerc. 211 to Priyank Aranke ([post](https://scrollprize.substack.com/p/first-letters-emerge-from-pherc-211), 15 Nov 2026; [villa #2596](https://github.com/ScrollPrize/villa/pull/2596), 17 Nov 2026), and both halves of PHerc. 846, 846A to Jeff Chen and David Chen and 846B to Brian Koenders ([post](https://scrollprize.substack.com/p/both-halves-of-pherc-846-give-up), [villa #2675](https://github.com/ScrollPrize/villa/pull/2675), 24 Nov 2026). First Letters then offered a maximum of 5 more scrolls, up to $250,000, on 17 volumes.
- **A new 3D Ink Detection Prize**, $150,000, due 10 Jan 2027 ([villa #2830](https://github.com/ScrollPrize/villa/pull/2830), 1 Dec 2026; [#2836](https://github.com/ScrollPrize/villa/pull/2836) and [#2857](https://github.com/ScrollPrize/villa/pull/2857) clarified it on 2 and 3 Dec). See [its section](#3d-ink-detection-prize) below.
- **Progress Prizes:** the next deadline is 11:59pm Pacific on 31 Dec 2026, with a new December form ([villa #2858](https://github.com/ScrollPrize/villa/pull/2858), 3 Dec 2026).

The Grand Prize and the PHerc. Paris 4 title are unchanged. On 6 Dec 2026 the page's frontmatter, which feeds the homepage card, still said First Letters "Max 10 scrolls"; the body text, which sets the terms, says 5 more.

Label: **Sourced fact** (see [`NOVELTY.md`](NOVELTY.md)). The closing of First Letters rests on the organizers' announcement of 24 December 2026 and on the prize's [submission form](https://forms.gle/TM5ao8GwC2mDrdLk9), which was closed when read that day; the prize page has not named the prize since 25 December. That all ten are awarded is the organizers' own statement: "all 10 First Letters prizes have been won" on the [archive page](https://scrollprize.org/2027_first_letters), and "With these four, every First Letters Prize has now been awarded" in the [post of 28 December](https://scrollprize.substack.com/p/santa-brought-letters-first-letters), both read 30 December 2026.

## Summary

| Prize | Money | Deadline (11:59pm Pacific) | Submit |
| --- | --- | --- | --- |
| 2027 Grand Prize | $1,000,000: 1st $800k, 2nd $100k, 3rd $50k, 4th $50k | 25 Jun 2027 | [form](https://forms.gle/wvNK7DkNKuRKjHJdA), with a download link (not email since 10 Nov 2026) |
| 3D Ink Detection | $150,000 for the best method | 10 Jan 2027 | [form](https://docs.google.com/forms/d/e/1FAIpQLSfrtktdthBIsrDoNmh5yY64Fu0MLX1EgkDoOph2WaaYP9v2hA/viewform) |
| First Letters | $50,000 per scroll; all ten prizes are awarded, the last four on 28 Dec 2026 | closed, announced by the organizers on 24 Dec 2026 | closed |
| PHerc. Paris 4 title | $50,000 | 25 Jun 2027 | [form](https://forms.gle/4zeVPPBtNdSCAQa88) |
| Progress Prizes | $20,000 best of month guaranteed; others $20k, $10k, $5k, $2,500, $1,000, $500, $250; about $590k per year | monthly, several entries a month allowed; next 31 Dec 2026 | [December form](https://docs.google.com/forms/d/e/1FAIpQLSf79zOCx905RYLP0LnlKZpOrlQfCu1oI7hApFwiQAPDJSwiew/viewform) |

## 2027 Grand Prize

Fully unroll and make readable one of 13 scans: PHerc0125, 0191, 0211, 0257, 0268, 0358, 0800, 0813, 0826, 1203, 1218, 1447, 1545. Ten of them list a second volume since 25 December 2026 (see the changes above).

Key conditions (paraphrased; read the original):

- 100% of the recto surface unrolled (disconnected outer patches under 10% may be skipped), as tifxyz meshes with a low-distortion flattening, at most one mesh per column.
- At least 70% of each counted column's preserved characters legible letter by letter, without papyrological interpolation.
- No overlap between training and prediction regions.
- Pipeline integrated in [VC3D](https://github.com/ScrollPrize/villa/tree/main/volume-cartographer), fully automated with at most 8 documented hours of human input.
- Training datasets published under CC BY-NC 4.0, including every pseudo-labeling stage; seeds fixed and reported; experiment tracking (for example Weights & Biases) public.
- Docker image to reproduce; false-positive mitigation; held-out validation on public ground truth.
- No public disclosure before the official announcement.

The organizers suggest a team: one person on whole-scroll segmentation (start with the [spiral fitting tutorial](https://scrollprize.org/tutorial_spiral)), one on ink detection.

## 3D Ink Detection Prize

$150,000 for the best method that detects ink directly in the 3D CT volume, without a segmentation. Key conditions (paraphrased from the [page](https://scrollprize.org/prizes#3d-ink-detection-prize), read 26 Dec 2026; read the original):

- At inference the method takes one crop of at most 2.5 mm per side (256^3 voxels at 9 µm is fine) and predicts ink in it, using only that crop: no segmentation, mesh or outside information, except an umbilicus file (the scroll center on each z slice), which is allowed as an extra input. Training may use larger patches. Intermediate predictions (surfaces, fibers) from the same crop are allowed, and so is simple blending of overlapping crops.
- The same weights and settings run on every evaluation scroll; no per-scroll tuning. Since #2857 a method may combine several models or non-learned steps.
- A method may use any volume listed for a scroll. Evaluation is on the highest-z third of each original 8 to 9 µm Grand Prize volume (listed first). In another reconstruction, use the same physical region, even if its z coordinates differ. No data from those regions, in any scan or reconstruction at any resolution, may be used for training in any form, nor any model trained on them; the exceptions are the DINOVOL checkpoints released on Hugging Face (#2836) and the [ATLAS-15k dataset](https://huggingface.co/datasets/Qualzz20/ATLAS-15k) (revision `fabd0c5`), only its patches outside those regions.
- The page names [reader-v3](https://github.com/DomRusso2/reader-v3), [reader-v4](https://github.com/DomRusso2/reader-v4), [ink_9um](https://huggingface.co/scrollprize/ink_9um) and the [m7 surface model](https://huggingface.co/scrollprize/surface_m7_nnunet) as allowed, and weights pretrained on non-scroll data too.
- A winning method is expected to show legible text in at least 5 reserved regions, each with at least ten consecutive letters on one line or across two lines. Among those, the most readable text wins; ink well localized to one sheet is strongly favored.
- Submit code, weights, an inference script for a volume or z range, instructions, a write-up and every training region with coordinates. Code, weights and training data must be public under an open license by the deadline; non-commercial licenses such as CC BY-NC 4.0 are fine.

## First Letters

**Closed.** The organizers announced on 24 December 2026 that this prize is over. The prize's [submission form](https://forms.gle/TM5ao8GwC2mDrdLk9) was closed when read on 24 December 2026; it says "All ten prizes are now won, so submissions are closed." (read again 30 December 2026).

All ten prizes are awarded, $50,000 each. Dates are those of the announcement posts, in UTC; names and amounts are from the [winners page](https://scrollprize.org/winners), read 30 December 2026.

| Scroll | Announced | Winner | Post |
| --- | --- | --- | --- |
| PHerc. 343 | 8 Oct 2026 | Erwin Nieuwlaar | [post](https://scrollprize.substack.com/p/50k-first-letters-prize-awarded-for) |
| PHerc. 306B | 2 Nov 2026 | Liam Warner and Nicola Bodill | [post](https://scrollprize.substack.com/p/writing-seen-in-pherc-306b-for-the) |
| PHerc. 211 | 15 Nov 2026 | Priyank Aranke | [post](https://scrollprize.substack.com/p/first-letters-emerge-from-pherc-211) |
| PHerc. 846A | 24 Nov 2026 | Jeff Chen and David Chen | [post](https://scrollprize.substack.com/p/both-halves-of-pherc-846-give-up) |
| PHerc. 846B | 24 Nov 2026 | Brian Koenders | [post](https://scrollprize.substack.com/p/both-halves-of-pherc-846-give-up) |
| PHerc. 358 | 17 Dec 2026 | The Greek Library Team (Jules Deret, Thibault Wagret and Luc Pommeret) | [post](https://scrollprize.substack.com/p/first-letters-discovered-in-pherc) |
| PHerc. 125 | 28 Dec 2026 | Urim and Thummim (Seth Andrew Stewart and family) | [post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters) |
| PHerc. 257 | 28 Dec 2026 | Priyank Aranke | [post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters) |
| PHerc. 1218 | 28 Dec 2026 | Priyank Aranke | [post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters) |
| PHerc. 1545 | 28 Dec 2026 | The Garden Variety (Otto Watson-Brown, Liam Warner and Nicola Bodill) | [post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters) |

The rest of this section is kept as a record. The task was ten letters, all legible, within one 4 cm² area of an eligible scroll. The table below is the last eligible list the page showed, 16 volumes; it still holds the last four awarded scrolls, PHerc0125, 0257, 1218 and 1545. Those scrolls still count as prize-eligible under [the public media rule](media/README.md#the-prize-eligible-scrolls).

On 8 October 2026 the $50,000 First Letters prize for PHerc 343 was awarded to Erwin Nieuwlaar ([official post](https://scrollprize.substack.com/p/50k-first-letters-prize-awarded-for), [@scrollprize](https://x.com/scrollprize/status/2108285044133663084)). That is why PHerc0343 is no longer eligible. The 6 October snapshot listed 22 volumes and a maximum of 10 scrolls ($500,000), and it included PHerc0343 (volume 20250521140437, 8.64 µm).

On 2 November 2026 the organizers announced a $50,000 First Letters prize for PHerc. 306B to Liam Warner and Nicola Bodill ([official post](https://scrollprize.substack.com/p/writing-seen-in-pherc-306b-for-the), [winners page](https://scrollprize.org/winners), [villa #2431](https://github.com/ScrollPrize/villa/pull/2431)). That is why PHerc0306B is no longer eligible. The 11 October snapshot listed 21 volumes and a maximum of 9 scrolls ($450,000), and it included PHerc0306B (volume 20250521133212, 8.64 µm).

On 15 November 2026 the PHerc. 211 prize went to Priyank Aranke, and on 24 November 2026 both halves of PHerc. 846 were awarded: 846A to Jeff Chen and David Chen, 846B to Brian Koenders (sources in the change list above). That is why PHerc0211, PHerc0846A and PHerc0846B are no longer eligible. PHerc0211 is still a Grand Prize scroll.

On 17 December 2026 the PHerc. 358 prize went to the Greek Library Team ([official post](https://scrollprize.substack.com/p/first-letters-discovered-in-pherc)). That is why PHerc0358 is no longer eligible here. It is still a Grand Prize scroll.

| Scroll | Volume | Voxel (µm) |
| --- | --- | --- |
| PHerc0125 | 20250821151825 | 9.362 |
| PHerc0175A | 20250521115057 | 8.64 |
| PHerc0175B | 20250521125822 | 8.64 |
| PHerc0191 | 20250821151635 | 9.362 |
| PHerc0257 | 20250821151750 | 9.362 |
| PHerc0268 | 20251110183117 | 8.64 |
| PHerc0483A | 20250521140913 | 8.64 |
| PHerc0483B | 20251124083638 | 8.64 |
| PHerc0490A | 20250521151210 | 8.64 |
| PHerc0490B | 20250521151215 | 8.64 |
| PHerc0800 | 20250521135224 | 8.64 |
| PHerc0813 | 20250821151723 | 9.362 |
| PHerc0826 | 20250821151701 | 9.362 |
| PHerc1203 | 20250820131727 | 9.362 |
| PHerc1218 | 20250521120456 | 8.64 |
| PHerc1545 | 20250821151648 | 9.362 |

Voxel sizes come from the volume names in `s3://vesuvius-challenge-open-data/<scroll>/volumes/`, listed on 2026-10-06 and carried forward for volume ids the 11 Oct page still lists.

A submission had to contain: the tifxyz mesh(es) with flattening; one programmatically generated image with no manual annotation of characters, a 1 cm scale bar and letter sizes in pixels and mm; rows annotated without covering the letters (a baseline or box), ideally over a fiber-visible render; methodology and a way to reproduce it; false-positive mitigation (large model windows can invent letterforms; show it is not hallucinated, for example on a region the model was not trained on); held-out validation on public ground truth. No public disclosure before the announcement.

Organizers' notes, from while the prize was open: existing ink models may or may not work on these scrolls; sometimes ink is visible directly in the render with no model; a little visible ink is a foothold for fine-tuning and iterative labeling. Their step-by-step guide: ["From CT Scan to Ancient Text: A First Letters Prize Workflow"](https://scrollprize.substack.com/p/from-ct-scan-to-ancient-text-a-first).

## PHerc. Paris 4 title

$50,000 for an image of the title of Scroll 1 that the papyrologists can read, from any of its scans including the 2.4 µm volumes. Substantial Epicurean prose has been read from this scroll, but its author and title are unknown. The expected title region has shown no ink so far; the top rows are physically missing, and the ink may differ. Submissions stay open until won.

## Progress Prizes

Open-ended monthly awards for open-source contributions. The organizers favor work that is released early, actually used, measured on real data (their public [ink](https://scrollprize.org/data_datasets#ink-labels-2026-07) and [surface](https://scrollprize.org/data_datasets#surface-labels-2026-07) label sets), fixes bugs in tools people use, and is well documented. Sourced fact (read 2026-11-11, since [#2450](https://github.com/ScrollPrize/villa/pull/2450)): "We discourage standalone analytic, auditing or evaluation tools, and instead encourage work that directly advances unwrapping or ink detection." and "Fixes for issues that are theoretically wrong but rarely or never cause problems in practice are unlikely to be awarded." Anything that eases an [open problem](https://scrollprize.org/2026_open_problems) qualifies. Idea lists: [help wanted](https://github.com/ScrollPrize/villa/issues?q=is%3Aissue%20state%3Aopen%20label%3A%22help%20wanted%22), [VC3D](https://github.com/ScrollPrize/villa/issues?q=is%3Aissue%20state%3Aopen%20label%3AVC3D), [good first issue](https://github.com/ScrollPrize/villa/issues?q=is%3Aissue%20state%3Aopen%20label%3A%22good%20first%20issue%22).

**The December deadline is 11:59pm Pacific on 31 December 2026.** The page says: "The next deadline is 11:59pm Pacific, December 31st, 2026!" (read 2026-12-22; Sourced fact). Since [villa #2492](https://github.com/ScrollPrize/villa/pull/2492) (9 Nov 2026) a person closes each month's form and opens the next one by hand after the deadline, so the December form may appear some hours or days into December, and a form that still takes answers after the deadline is not an extension ([rollover notes](https://github.com/ScrollPrize/villa/blob/f0e441016900cb946bc3861025eca3a7cc2aae19/scrollprize.org/scripts/progress-prizes/README.md); Sourced fact).

**Several entries a month are allowed.** The prize page says: "Submissions are evaluated monthly, and multiple submissions/awards per month are permitted" ([prizes](https://scrollprize.org/prizes#progress-prizes), read 2026-10-13; Sourced fact). Separate contributions can each be entered in the same month, and one entrant can win more than one award.

Formal requirements: address a specific challenge on scroll data with a demonstration; documentation and usage examples; standard formats (OME-Zarr or Zarr, tifxyz, triangular meshes).

## Terms that apply to everything

Awards are at the sole discretion of Scroll Prize, Inc. You must open-source a winning method under a permissive license to accept the prize (not at submission time). Winners provide payment information within 30 days. Teams: the leader submits and splits the money.

## Questions people ask, answered in the page's words

Read **24 October 2026** from [scrollprize.org/prizes](https://scrollprize.org/prizes). Each answer is a short quote from that page, with the section it is under. Where the page does not answer, the row says "Not stated; ask the organizers" (on the [Discord](https://discord.gg/V4fJhvtaQn) or by email). Label: **Sourced fact** for the quotes; the few notes marked *Note* are **Interpretation**. This section does not change the summary snapshot above, which the daily prize routine checks. First Letters closed on 24 December 2026 and all ten of its prizes are awarded; its rows are kept as quotes of its rules, several of which the Title and Grand Prize sections share.

| Question | The page says | Section |
| --- | --- | --- |
| How is legibility judged? | "Verify that at least 70% of each counted column's preserved characters are legible. Legible characters only count as legible when identified on a letter-by-letter basis without papyrological interpolation." and "Each submitted column is distributed to one or more papyrologists, who independently attribute a legibility score to it; a column counts toward the legibility thresholds above only once it is scored as legible." | 2027 Grand Prize |
| What counts toward the human hours? | "The unrolling pipeline should be fully automated; up to 8 documented hours of human annotation / input are tolerated." and "Unlimited time, compute, and manual effort may be spent creating generic ML datasets to train ML models." Which tasks count as annotation or input beyond that: Not stated; ask the organizers. | 2027 Grand Prize |
| Does a mesh need a flattening, and how flat? | "Each tifxyz must already include a low-distortion isometric 2D parametrization (flattening)." (Grand Prize); "already including a low-distortion isometric 2D parametrization (flattening)" (First Letters, Title). A numeric distortion limit: Not stated; ask the organizers. *Note:* `kit tifxyz stretch` reports distortion percentiles, which are a way to show it, not an official test. | All three milestone prizes |
| How many meshes, and how named? | "At most one mesh per full column of text (plus its margins) will be accepted; smaller meshes are not considered valid unless they localize regions where the papyrus is broken, or detached patches. Name each mesh with a sequential column number (e.g. column_01.tifxyz, column_02.tifxyz, ...) following the order of the windings" | 2027 Grand Prize |
| How are images named? | "Name each image after the tifxyz mesh (from the same package) used to generate it" | All three milestone prizes |
| Can the image carry annotations? | "Images must be generated programmatically from the reconstructed CT scan volume and the mesh(es) submitted in the same package, and should not contain manual annotations of characters or text. This includes annotations that were then used as training data and memorized by a machine learning ink model." Rows may be marked: "drawing a horizontal baseline through each row or a rectangle around it, rather than overwriting the letters themselves." | First Letters |
| What sizes must be shown? | "Include a scale bar showing the size of 1 cm on the submission image, and the pixel and millimeter dimensions of a few representative letters." The shape of the 4 cm² area (square or any outline): Not stated; ask the organizers. | First Letters, Title |
| Does text without clear rows fail? | "Misaligned text or text without clear rows does not immediately disqualify a submission, but it does make it less likely that you found valid text." | First Letters |
| Can I train where I predict? | "No overlap between training and prediction regions." (Grand Prize); "Do not include overlap between training and prediction regions" (First Letters, Title) | All three milestone prizes |
| Can I use other people's segments, models or data? | "You may use any information or resource that is publicly available (published scholarship, other scrolls' data, segments, or models, third-party pretrained models, etc.), provided that use is permitted by that resource's own license or terms. Data derived from higher resolution scans of the submitted scroll volume cannot be used." The First Letters and Title sections do not repeat this: Not stated for them; ask the organizers. | 2027 Grand Prize |
| Under what license must datasets go out? | "Any dataset created or used to train ML models must be published publicly, under a CC-BY-NC 4.0 license." | 2027 Grand Prize |
| Must my code be open when I submit? | "It does not have to be open source at the time of submission, but you have to make it open source under a permissive license to accept the prize." | Terms and Conditions |
| Can I post my result before it is judged? | "Do not make your discovery public until winning the prize is officially announced." and, for First Letters, "As with the Grand Prize, you must not make your discovery public until the prize is officially announced." | Grand Prize, First Letters, Title |
| Must I be on the Discord? | "To qualify, you must have registered on the Vesuvius Challenge Discord at the time of the submission." (24 October; the page read on 26 December 2026 no longer says it.) The First Letters and Title sections do not repeat it: Not stated for them; ask the organizers. | 2027 Grand Prize |
| Two teams qualify: who wins? | "In case there are multiple teams that submit qualifying results, the team that submitted first will win (independent of how long our assessment takes)." | 2027 Grand Prize |
| How long until I hear back? | "We will acknowledge having received your submission within a week." | 2027 Grand Prize |
| One Progress Prize form or many? | "If you make multiple small contributions in a month, for example improvements to tooling, please bundle them into a single submission. More substantial contributions (new methods, models or datasets) should each be submitted separately, unless they are closely coupled." (read 2026-11-11; [#2450](https://github.com/ScrollPrize/villa/pull/2450) replaced the earlier example, several bugfix PRs on the villa monorepo) | Progress Prizes |
| When is the next Progress Prize deadline? | "The next deadline is 11:59pm Pacific, December 31st, 2026!" (read 6 Dec 2026; on 11 Nov it said November 30th) | Progress Prizes |
| What gets favored for a Progress Prize? | "Are released or open-sourced early." "Actually get used." "Improve results quantitatively and/or qualitatively on real data." "Are well documented." (four of the page's five points, read 2026-11-11) | Progress Prizes |

`python -m kit submitcheck FOLDER` ([page](tools/submitcheck.md)) checks a folder against the file-level lines above (mesh format and naming, flattening present, image names, the 1 cm scale bar note) and quotes each line it applies.
