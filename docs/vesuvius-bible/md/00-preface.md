<a id="ch-preface"></a>

# About This Book {#ch-preface}

*The Vesuvius Challenge Bible* is a reference for anyone working on reading the Herculaneum scrolls: the history of the rolls, the physics of imaging them, the record of the Vesuvius Challenge from 2023 to December 2026, every scroll and fragment in the public catalog, the full virtual unwrapping pipeline, the tools and formats, and the open problems. It is written for two kinds of reader: people, who will mostly read it as a PDF, and AI agents, which can read the same text as Markdown with machine-readable data alongside.

Edition date: 24 December 2026. The first edition was dated 15 October 2026.

## How the book is sourced

- **Every fact carries a citation key** in square brackets, such as [VC-OpenProblems2026] or [Tack2016]. Keys resolve in Appendix G, which gives the title and URL. Chapter 30, and many sentences in Chapter 26, link their sources directly instead. Pages on scrollprize.org and the challenge newsletter were read on 15 October 2026 for the first edition; for this one, the pages behind facts that can change were checked again on 23 December 2026, except for a few that could not be opened that day. The prizes, the winners, the newsletter and the list of scan volumes were read once more on 24 December.
- **Quotations are exact** and in quotation marks. Where the source used a dash, the quotation may replace it with a comma or colon; no words are changed.
- **Unverified statements are in italics** and marked as unverified. They include numbers known only from a summary or abstract, and the editors' own arithmetic.
- **No readings are claimed.** Greek text quoted from the scrolls is quoted as published by the challenge and its papyrologists.
- **Numbers in charts** come from the CSV and JSON files in `data/`, each with its source.

## Images

Photographs come from Wikimedia Commons and other sources whose licenses allow reuse; each caption gives the source and license, and Appendix F lists them all. **The book reproduces no CT scan data, renders or ink predictions** from the Vesuvius Challenge or EduceLab datasets, out of respect for the data terms ([Chapter 28](28-ethics.md#ch-ethics)). Scans are described with numbers and with charts and diagrams drawn by the editors.

## How to read it

| If you want to | Start with |
|---|---|
| get a first overview, with no background | Chapter 30 (FAQ) |
| understand why the scrolls matter | Chapters 1 to 3 |
| learn the material and the physics | Chapters 4 to 8 |
| know the history of the challenge and its prizes | Chapters 9 to 14 |
| find data about a particular scroll | Chapter 15 and Appendix C |
| understand or improve the pipeline | Chapters 16 to 23 |
| start contributing | Chapters 26 and 27 |
| look something up | Appendix A (glossary), the index, and Chapter 30 (FAQ) |

## For AI agents

The Markdown edition has one file per chapter in `md/`, the whole book in one file as `bible.md`, a map in `llms.txt`, and every chart's data in `data/`. Chapter anchors have the form `#ch-name`; citation keys are stable across editions. The bibliography is also available as `data/bibliography.json`.

## Status

This is an independent compilation. Chase Hendrick, the owner of the repository that hosts this book, also appears in it, in the award list and as an author of some of the tools and changes it describes. The book is not published or endorsed by the Vesuvius Challenge, Scroll Prize, Inc., EduceLab, or any library or facility named in it. Corrections are welcome; the sources cited are authoritative where they differ from this book.

| Edition or update | What changed |
|---|---|
| 15 October 2026 | first edition |
| 7 November 2026 | Chapter 8 (16-bit reconstructions on the ESRF portal) |
| 23 December 2026 | facts that can change checked again against their sources; results and prizes from mid-October to December 2026 added; Chapters 26 (open problems) and 30 (FAQ) rewritten |
| 24 December 2026 | the First Letters Prize is closed (Chapters 13, 14, 15, 26, 27 and 30, and wherever its terms are named); 19 new volumes in the open data (Chapters 8, 15, 23 and 25, Appendix C); a correction, three checks and a converter from the Scrolls project (Chapters 17, 21 and 26) |
| 30 December 2026 | all ten First Letters Prizes are awarded; the last four winners were named on 28 December (Chapters 2, 6, 7, 9, 13 to 16, 18, 21, 22, 24, 26, 27, 29 and 30, Appendices A, B, E and G). The counts and charts of Chapters 14 and 25 stay as read on 23 December |
