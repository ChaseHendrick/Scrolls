<a id="ch-faq"></a>

# Frequently Asked Questions {#ch-faq}

> **Chapter summary.** Almost 2,000 years ago, a volcano turned a library into charcoal. Today people read parts of it without opening the scrolls. Here are short answers for new readers, checked on 23 December 2026; the prizes were checked again on 30 December. This is not the official FAQ of the Vesuvius Challenge.

## Start here

**What are the Herculaneum scrolls?**
They are books on rolls of papyrus, a kind of paper made from a plant. In the year 79 the volcano Vesuvius buried the town of Herculaneum in Italy. The heat charred the rolls but did not burn them to ash. Then mud sealed them off from the air, so they did not rot. Workers dug them out of a large Roman house, the Villa of the Papyri, between 1752 and 1754. They found about 1,800 pieces, from perhaps 800 books ([Herculaneum Society](https://www.herculaneum.ox.ac.uk/index.php/papyri/), [Chapter 2](02-villa.md#ch-villa)).

**Why can't we just open them?**
They break. In the 1750s, people cut rolls in half and scraped them away layer by layer. In 1756 Antonio Piaggio built a machine that pulled rolls open with silk threads. The first roll took about four years. Many texts were read this way, but every method destroyed part of the roll ([Chapter 3](03-unrolling.md#ch-unrolling)).

**How can a computer read a roll that stays closed?**
It takes three steps, and then people do the reading ([Chapter 16](16-pipeline.md#ch-pipeline)).

1. **Scan.** Strong X-rays make a 3D picture of the whole roll, inside and out.
2. **Unwrap.** A program follows the rolled-up sheet through that picture and lays it flat on a screen. People still have to help it.
3. **Find the ink.** Another program marks where it thinks there is ink. The result is called an ink map. It is a guess, not a reading.

Papyrologists, the experts on ancient papyrus, then decide which letters are really there and what they say.

**Who is doing this?**
Mainly the [Vesuvius Challenge](https://scrollprize.org/), a public project that gives prizes to people who help. This page belongs to [Scrolls](https://github.com/ChaseHendrick/Scrolls), a separate project that makes free tools. That project did not make any of the readings below.

**What has been read so far?**
All that is left of one scroll, and parts of others. Hundreds are still closed ([Chapter 2](02-villa.md#ch-villa)). These are the main steps, each with the date it was announced. "PHerc." with a number is a scroll's catalog name. A column is a block of text, a bit like a page in a book.

- **October 2023:** the first word, "purple", in PHerc. Paris 4, also called Scroll 1. Luke Farritor, a 21 year old student, found it. Another contestant, Casey Handmer, had first noticed cracked ink after hours of looking at the scans ([source](https://scrollprize.org/firstletters)).
- **February 2024:** 15 columns of the same scroll, about 5 percent of it ([source](https://scrollprize.org/grandprize)). In June 2026 the team unwrapped about 140 columns of it on a computer, but unwrapped does not mean read ([source](https://scrollprize.substack.com/p/a-new-1m-grand-prize-for-2027)).
- **May 2025:** the first title found inside a closed scroll. PHerc. 172 is *On Vices* by the philosopher Philodemus ([source](https://scrollprize.substack.com/p/60000-first-title-prize-awarded)).
- **June 2026:** all that is left of PHerc. 1667. Its outer layers were lost when people tried to open it by hand. About 1.4 meters remained, with the lower parts of about 22 columns, and gaps. On the same day came the title of PHerc. 139: *On Gods*, Book 8, also by Philodemus ([source](https://scrollprize.org/firstscroll)).
- **October to December 2026:** the first few letters or words from nine more scrolls: PHerc. 343, 306B, 211, 846, 358, 125, 257, 1218 and 1545. Prize winners found them, and experts checked them. Some letters are still uncertain ([source](https://scrollprize.org/winners)).

**What do the scrolls say?**
Mostly Greek philosophy, and a little Latin. Most known texts are by Philodemus. He followed Epicurus, who taught that the goal of life is calm pleasure ([Chapter 2](02-villa.md#ch-villa)). PHerc. 1667 is different: the evidence points to the Stoics, a rival school. Here are three lines, as the challenge translates them:

- About food, from Scroll 1: "we do not right away believe things that are scarce to be absolutely more pleasant than those which are abundant" ([source](https://scrollprize.org/grandprize)).
- About how to live, from PHerc. 1667: "we will inquire into something, but we will not grasp it, if in some way we depart from ourselves and from our own nature" ([source](https://scrollprize.org/firstscroll)).
- From PHerc. 306B, a likely reading: "that which is in itself desirable" ([source](https://scrollprize.org/winners)).

To read more, open a scroll's page in the [Data Browser](https://scrollprize.org/data_browser). For scrolls that were opened by hand, the [official FAQ](https://scrollprize.org/faq) lists books in English.

**Can I see one?**
Yes, in your web browser, with nothing to install. The official [Data Browser](https://scrollprize.org/data_browser) has a page for each scanned scroll, with any text found so far. [Unroll](https://huggingface.co/spaces/SharpMeow/unroll), a free viewer by the makers of this page, shows scrolls in 3D. The bright marks in its ink layers are a program's guess, not words. Most of the real scrolls are in the [National Library in Naples](https://cultura.gov.it/ente/biblioteca-nazionale-di-napoli-vittorio-emanuele-iii), Italy (page in Italian). We do not know if any are on show, so ask the library before you travel.

**Can I help tonight?**
Yes, and you do not need to know Greek. The challenge's [Get Started page](https://scrollprize.org/get_started) has two small exercises with real scan data. In one you paint the ink you can see, and a small program learns from your marks. In the other you follow one sheet of papyrus through a scan. A computer with a mouse works best. The page also links to a Discord chat where you can ask anything. To try something on your own computer, follow our [beginner's guide](https://github.com/ChaseHendrick/Scrolls/blob/main/docs/start-here.md).

## More about the scrolls

**Whose library was it, and is there more of it?**
Nobody knows for certain whose it was. The usual guess is the family of Piso, the father-in-law of Julius Caesar. Piso supported Philodemus. Part of the villa has not been dug out, but nobody has shown that more books are there. Italy decides whether to dig ([Herculaneum Society](https://www.herculaneum.ox.ac.uk/index.php/papyri/), [Chapter 2](02-villa.md#ch-villa)).

**Why is the ink so hard to see?**
The ink is mostly soot, which is carbon. The charred papyrus is carbon too, so in most X-ray scans the two look almost the same. Some ink cracked as it dried. That pattern, called "crackle", led to the first word. Some ink contains a little lead, a metal that may make it easier to see ([Chapter 5](05-inks.md#ch-inks)). In June 2026 the challenge announced that a sharper scan of PHerc. Paris 4 shows the ink directly ([source](https://scrollprize.org/firstscroll)).

**How do we know the letters are real?**
Several checks agree. For the 15 columns of Scroll 1 they were:

- The programs did not work with Greek letters or words. They only marked tiny spots of ink, and writing appeared when the spots were put together.
- The judges ran the winning code again. Other teams' programs gave very similar pictures of the same place.
- Each expert read the pictures alone ([source for these three](https://scrollprize.org/grandprize)).
- The sharper scan announced in June 2026 shows the same text ([source](https://scrollprize.org/firstscroll)).

Programs can still invent shapes that look like letters. So the [prize rules](https://scrollprize.org/prizes) ask teams to show that their text is not invented. This project claims no letters of its own.

**When will they all be read?**
Nobody knows. No program can yet follow the sheet through a whole scroll correctly on its own. An ink program that works on one scroll may fail on the next. And when no ink shows up, nobody can always tell whether there is none or the program missed it ([Open Problems page, 14 October 2026](https://scrollprize.org/2026_open_problems), [Chapter 26](26-open-problems.md#ch-open-problems)).

## The challenge and its prizes

Everything in this part is as of 24 December 2026, except the prizes and the total awarded, which were read again on 30 December 2026.

**Who runs the Vesuvius Challenge?**
A non-profit, Scroll Prize, Inc., paid for by donors. Brent Seales, a professor who had long worked on closed scrolls, started the challenge on 15 March 2023 with Nat Friedman and Daniel Gross, two technology entrepreneurs ([Chapter 9](09-founding.md#ch-founding)). The challenge has its own research team, which shares its work and cannot win prizes ([official FAQ](https://scrollprize.org/faq)).

**What can I win?**
Read the [official rules](https://scrollprize.org/prizes) before you start, because they can change. Each prize closes at 11:59 pm on the West Coast of the United States, when it is already the next day in Europe.

- **Progress Prizes: usually $250 to $20,000 each, every month.** Share something useful that everyone can use for free. The next round closes on 31 December 2026.
- **3D Ink Detection Prize: $150,000, until 10 January 2027.** Build the best program that finds ink directly in the 3D scan.
- **Title of Scroll 1: $50,000, until 25 June 2027.** Find the title of PHerc. Paris 4.
- **2027 Grand Prize: $1,000,000 in all, until 25 June 2027.** Unwrap one of 13 listed scrolls on a computer and make it readable, with at most 8 hours of human work. First place gets $800,000.

**First Letters is closed.** This prize paid $50,000 per scroll for the first 10 letters that experts could read. It closed on 24 December 2026, announced by the organizers. All ten prizes are now awarded: PHerc. 343, 306B, 211, 846A, 846B, 358, 125, 257, 1218 and 1545. The winners of the last four were named on 28 December 2026 ([source](https://scrollprize.substack.com/p/santa-brought-letters-first-letters), [winners page](https://scrollprize.org/winners)).

**Can anyone enter?**
Yes, if the challenge can legally pay you. United States sanctions rule out some people. You may have to pay tax on a prize ([official FAQ](https://scrollprize.org/faq)). We found no age limit in the rules or the FAQ. If you are under 18, ask the team before you start.

**How much has been awarded, and what was the biggest prize?**
$2,487,250 since 2023 ([winners page](https://scrollprize.org/winners)). The biggest was the 2023 Grand Prize of $700,000. Youssef Nader, Luke Farritor and Julian Schilliger shared it for the 15 columns from Scroll 1 ([source](https://scrollprize.org/grandprize)). [Appendix B](32-appendix-b-ledger.md#app-ledger) lists every award named up to 24 December 2026.

**Do I have to share my work?**
Only if you want to accept a prize. Then you must make your method open source, so that anyone can use it and check it. For most prizes you can wait until you have won. For the 3D Ink Detection Prize, your code, trained models and training data must be public by the deadline ([official rules](https://scrollprize.org/prizes)).

**May I post what I find?**
Progress, tools and methods: yes. If you publish, name the data you used. New text from inside a scroll, or the code that revealed it: no, not without the challenge's written approval. If you want a prize for new text, wait until the prize is announced ([official FAQ](https://scrollprize.org/faq), [Chapter 28](28-ethics.md#ch-ethics)).

## For builders

**Where are the scans, and may I use them?**
They are free to download, with no account, and a program can load just the small blocks you look at. Start with the [Data Browser](https://scrollprize.org/data_browser) or the [full list of files](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/index.html). You may use most of them if you give credit and do not use them commercially (license CC BY-NC 4.0). Some older scans belong to EduceLab at the University of Kentucky and have extra rules ([data page](https://scrollprize.org/data)). All scans together are more than 800 terabytes before compression, enough to fill 1,600 laptops of 500 gigabytes ([Chapter 25](25-compute.md#ch-compute)).

**What tools and files are there?**
VC3D is the main free program for looking at scans and following sheets ([tutorial](https://scrollprize.org/tutorial_VC3D)). Scans are OME-Zarr files, and traced sheets are tifxyz files or 3D models ([Chapter 23](23-formats.md#ch-formats)). Trained models are on [Hugging Face](https://huggingface.co/scrollprize). To train your own ink program, the [official tutorial](https://scrollprize.org/tutorial5) expects an NVIDIA graphics card. The [glossary](31-appendix-a-glossary.md#app-glossary) explains words such as voxel, segmentation and spiral fitting.

## About this book

**Is this book official?**
No. It is an independent book made from public sources. The Vesuvius Challenge, EduceLab and the libraries named here have not endorsed it. The longer chapters name a source for each fact. Chapters can have different dates, so where two numbers differ, trust the newer one ([About This Book](00-preface.md#ch-preface)).

Next, read [the story of the villa and its library](02-villa.md#ch-villa).
