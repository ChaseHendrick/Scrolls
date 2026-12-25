<a id="ch-ethics"></a>

# Data, Licenses and Responsible Practice {#ch-ethics}

> **Chapter summary.** Challenge data is released under CC BY-NC 4.0 unless noted, and the legacy EduceLab-Scrolls scans are copyrighted by EduceLab and the University of Kentucky. A data agreement adds two promises: to cite the dataset, and not to make "any revelation of hidden text" public without written consent. For PHerc. Paris 4, scholarly publication also needs permission until 25 June 2027. The software is mostly under the MIT license; VC3D is under the GPL. Prize rules add open-source, open-data and reproducibility requirements, a ban on overlap between training and prediction, and an embargo on discoveries. This chapter sets out those terms as they read on 23 December 2026, the safeguards against machine "hallucination" of letters, the project's rules on AI-written code, and how this book handles images and data.

## Licenses of the data

From the data page [VC-Data]:

- "CC-BY-NC 4.0 (unless otherwise noted for specific assets)".
- "Scrolls 1-4 and Fragments 1-6 scanned at DLS before 2025 are from the EduceLab-Scrolls Dataset, copyrighted by EduceLab/The University of Kentucky. Permission to use the data linked herein according to the terms outlined above is granted to Vesuvius Challenge, with additional citation requirements listed in How to Cite."

Two citations exist: "Vesuvius Challenge - CT Scans of Herculaneum Papyri" for newer scans released by the challenge, and "EduceLab-Scrolls" for the legacy dataset. "If you are publishing or presenting results, make sure you cite the dataset that corresponds to the scans you used" [VC-Data]. For the legacy scans the page asks for the name "EduceLab-Scrolls" in the abstract, a reference to the 2023 paper [Parsons2023], and a sentence about the data source in the methods section [VC-Data].

CC BY-NC 4.0 allows sharing and adaptation with attribution, for non-commercial purposes [CC-BYNC4].

## The data agreement

The FAQ summarizes the publication conditions "specified in the Data Agreement" [VC-FAQ]:

- "Any publications and presentations must cite the dataset(s) used."
- "You won't publish any revelation of hidden text (or associated code) without the written approval of Vesuvius Challenge."

The FAQ adds that researchers and students are "very much" encouraged to publish within those conditions [VC-FAQ].

The agreement itself is an online form, and it goes further than the summary. On 23 December 2026 it read, in part [VC-DataAgreement]:

- "I agree not to disclose, publish, or otherwise make public - outside of the official Vesuvius Challenge Discord - any revelation of hidden text or related code without the express written consent of the Vesuvius Challenge and its Papyrology Team."
- "This restriction applies to full or partial transcriptions, translations, interpretations, ink label images, and any discussions or commentary related to textual revelations derived from data provided by the Vesuvius Challenge."
- "I will not redistribute the data without the written approval of Vesuvius Challenge."
- "If I am working in a team, every member will agree to these terms individually."

The form covers data "from the Vesuvius Challenge Data Server and Vesuvius Challenge Discord Server" [VC-DataAgreement]. It is stricter than the license on the data page: CC BY-NC 4.0 lets anyone share the material for non-commercial purposes, while the form asks for approval first. The README of the `vesuvius` library draws the line this way: all datasets are under CC BY-NC 4.0 "except Scrolls 1-4 and Fragments 1-6", which are bound by terms like those of the form [Villa-2026-12-23]. The form itself makes no such exception, so ask the team before you pass data on.

**PHerc. Paris 4 has an extra condition.** The Data Browser page of this scroll (Scroll 1) carries a notice that reserves scholarly publication, for one year from the release of the data, for the research teams designated by the challenge or by the institution that holds the scroll. Until 25 June 2027 other users "may examine, study, test, and analyze the data, but may not publish scholarly claims, transcriptions, translations, editions, interpretations, or formal analyses based on the data without permission". The date may not end the matter: by the notice's wording the data are free of the restriction once the year has expired "and the designated teams have published their analyses". The notice calls its terms "a modification of the CC BY-NC 4.0 license" [VC-DataBrowser].

Access to some data has required registration since 2023 ([Chapter 9](09-founding.md#ch-founding)). The open data bucket does not ask for any: it "is read anonymously", with "no AWS account needed" [VC-InkTutorial].

## Licenses of the software and models

| What | License | Source |
|---|---|---|
| `villa` repository | MIT | [Villa-2026-12-23] |
| VC3D (`villa/volume-cartographer`) | GNU GPL, version 3 | [Villa-2026-12-23] |
| *ink_9um*, *Hecate*, *stos*, *ink_canonical_2um*, *lasagna* | MIT | [HF-ScrollPrize] |
| *surface_m7_nnunet* | Apache 2.0 | [HF-ScrollPrize] |
| *winding_model_9um*, *lasagna-fiber*, *winding_surface_model* (all three versions) | none stated on their pages | [HF-ScrollPrize] |

A model can carry a freer license than the scans it was trained on, or a stricter one than the code beside it. The code of the winning PHerc. 211 entry is MIT, for example, and its model is CC BY-NC 4.0 [VC-PHerc211]. Check each part before you build on it. If you use the software in academic work, `villa` asks you to cite the 2026 paper on PHerc. 1667 [Angelotti2026a]; the spiral fitter also asks for its own paper [Henderson2026], and VC3D for EduceLab's original Volume Cartographer [Villa-2026-12-23].

## Prize rules that shape practice

From the prize rules, as they read on 23 December 2026 [VC-Prizes]:

| Rule | Text |
|---|---|
| Open source | "you have to make it open source under a permissive license, publicly on GitHub, to accept the prize" |
| Open training data | "Any dataset created or used to train ML models must be published publicly, under a CC-BY-NC 4.0 license" |
| Pseudo-label stages | "the datasets and checkpoints at every stage must be released under a CC-BY-NC 4.0 license" |
| Open experiments | "the full experiment-tracking run (e.g. Weights & Biases) must be shared publicly, for both training and inference" |
| Seeds | "random seeds must be fixed and reported, for both training and inference" |
| No overlap | "No overlap between training and prediction regions, for every learned stage of the pipeline: ink detection, surface prediction, fiber prediction or anything else" |
| Allowed inputs | any public resource "provided that use is permitted by that resource's own license or terms"; "Higher resolution scans of the submitted scroll volume, and data derived from them, cannot be used" |
| Embargo | "Do not make your discovery public until winning the prize is officially announced" |
| Discretion | prizes for near misses are "entirely at our discretion" |
| Co-publication | winners' results are verified, put "in a historical context", and co-published "in academic venues where applicable" |

These are the rules of the 2027 Grand Prize. The sections on First Letters and on the title of PHerc. Paris 4 repeat only some of them: open code after a win, no overlap, the embargo, and proof that the text is not hallucinated. They do not repeat the rules on seeds, experiment tracking or higher-resolution scans, and the title prize allows the 2.4 µm scans outright. Two more differences are worth knowing [VC-Prizes]:

- **The 3D Ink Detection Prize** (deadline 10 January 2027) wants "code, model weights and training data" public "under an open license by the deadline", not only after winning. Licenses such as CC BY-NC 4.0 are accepted there. It also sets aside the highest-z third of each evaluation scroll: no data from it "may be used for training in any form", and models trained on it are barred as teachers or starting points too, apart from two named exceptions ([Chapter 27](27-howto.md#ch-howto), Recipe 10).
- **First Letters**, a prize that closed on 24 December 2026 [VC-FirstLettersClosed], asked entrants to mark the rows of text, but "without obscuring the visible text". As in the other prizes that ask for images, the images themselves "should not contain manual annotations of characters or text".

On social media the FAQ encourages sharing progress, with one exception: in a prize that involves reading new text, "do not make your discovery public", meaning "entire words or passages", before the official announcement [VC-FAQ].

## Guarding against invented letters

A model with a large field of view can learn what letters look like and draw them where there is no ink. The rules say: "The larger your model's window size, the easier it is for it to invent plausible letterforms instead of recovering real ink. Large windows are fine, but you must demonstrate that the text is not hallucinated", for example with plausible text in areas the model never saw in training. Submissions must explain "False-positive mitigation" [VC-Prizes]. In 2024 the challenge discouraged windows larger than 0.5 x 0.5 mm ([Chapter 21](21-ink.md#ch-ink)) [VC-Prizes2024]. The FAQ says plainly that hallucination "is a risk for models that are trained on letterforms" [VC-FAQ].

The ink tutorial's safeguards for pseudo-labeling [VC-InkTutorial]:

- "The model only sees small local patches, smaller than a full letter, so it cannot learn to 'draw' plausible letterforms."
- "Labeling is conservative: only regions where strokes are clearly and repeatably visible get labeled."
- "Validation regions are held out."
- "Final readings are always reviewed by papyrologists. Machine output is never treated as a substitute for reading."

The judges "may also run your method, following your instructions, on held-out data with known ground truth" [VC-Prizes]. Readings are scored by papyrologists "who independently attribute a legibility score" [VC-Prizes].

The First Letters Prizes of autumn 2026 show what such checks look like in practice:

- **Ask models that never saw the scroll.** None of the four models averaged for PHerc. 343 was trained on that scroll [VC-PHerc343], nor was any of the three used on PHerc. 358 [VC-PHerc358].
- **Turn the input around.** On PHerc. 358 the lines of text disappeared when the CT layers were fed to the model in reverse order [VC-PHerc358].
- **Keep only what models agree on.** The PHerc. 306B image multiplies the outputs of two models, "meaning a pixel shows as ink only where both agree" [VC-PHerc306B].
- **Keep ink out of the geometry.** On PHerc. 358 the ink predictions "were never used to decide where the surface goes" [VC-PHerc358].
- **Read independently.** On PHerc. 358 the papyrologists worked independently of the winners' own reading, and preferred a different one at one point. They mark uncertain letters with a dot below [VC-PHerc358] [VC-PHerc211].

An ink map is the output of a model. It becomes a reading when papyrologists have read it, and even then with doubts marked letter by letter.

## AI assistance

The organizers support the use of language models as coding assistants: "we make broad use of them ourselves", says the contribution guide of the `villa` repository. It also sets limits [Villa-2026-12-23]:

- changes must come from "a human interacting with the codebase in an attempt to work on the scroll data";
- a change written by a model "must be accompanied by human-written commentary explaining why this PR is relevant or useful";
- its usefulness must be measured on real scroll data, and the contributor is expected to have reviewed the code;
- the team may close "fishing expeditions", such as asking a model to find bugs in the code with no use behind it.

## Cultural heritage

The scrolls are held by the Biblioteca Nazionale di Napoli and, for the Paris rolls, the Institut de France; Oxford's Bodleian Libraries hold rolls given in the nineteenth century, and some of the scanned pieces are in the Museo Archeologico Nazionale di Napoli ([Chapter 15](15-inventory.md#ch-inventory)). The challenge's methods are non-invasive: the scrolls are imaged by X-ray CT and are not opened ([Chapter 7](07-xray.md#ch-xray)). The physical history in [Chapter 3](03-unrolling.md#ch-unrolling) shows what earlier opening methods destroyed, which is the main argument for virtual unwrapping.

## How this book handles images and data

- **No scan renders.** The book reproduces no CT slices, surface renders or ink predictions from challenge data. Scrolls are described with numbers and with charts the editors drew from those numbers.
- **Photographs** are from Wikimedia Commons or other sources with a reuse license, each captioned with source and license (Appendix F).
- **Charts and diagrams** are the editors' own, drawn from the CSV files in `data/`, and licensed CC BY 4.0 as part of this book.
- **Quotations** from scrollprize.org and the Substack are short and attributed. *The book's own license for text is the editors' choice and should be confirmed before redistribution.*
- **Unverified statements** are written in italics and labeled.
