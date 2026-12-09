# Literature check for ScrollSim's CT physics (5 December 2026)

Background for two optional ScrollSim physics models: projection-domain CT ([scrollproj](../tools/scrollproj.md)) and carbonization ([carbon](../tools/carbon.md)). Written on 5 Dec 2026 from web sources read that day. Labels: **Sourced fact** means the page or source file was read that day (URL given); **unverified** means seen only in a search snippet, a secondary summary, or from memory.

## 1. Projection-domain CT simulation of propagation-based phase contrast

### Prior work

| Work | What it does | Label |
| --- | --- | --- |
| syris: Faragó, Mikulík, Ershov, Vogelgesang, Hänschke, Baumbach, J. Synchrotron Rad. 24, 1283 to 1295 (2017), https://doi.org/10.1107/S1600577517012255, code https://github.com/ufo-kit/syris (LGPL-3.0) | Source to sample to detector wavefield simulation on OpenCL: X-ray sources, samples with complex refractive index, motion, angular-spectrum free-space propagation, indirect detector (scintillator plus camera), time-resolved radiography, tomography and laminography. Validated against KIT synchrotron data. This is the closest general tool to our projection pipeline | Sourced fact (README read; paper page returned 403, abstract via search) |
| XCIST: Wu, FitzGerald, Zhang, Segars, Yu, Xu, De Man, Phys. Med. Biol. 67(19) (2022), https://doi.org/10.1088/1361-6560/ac9174, PyPI `gecatsim` | Medical CT simulator (CatSim): phantoms, polychromatic spectra, detector, noise, reconstruction. Absorption, fan/cone beam, not synchrotron phase contrast | unverified (abstract via search) |
| TIGRE: Biguri et al., Biomed. Phys. Eng. Express 2, 055010 (2016), https://www.doi.org/10.1088/2057-1976/2/5/055010; TIGRE v3 arXiv 2412.10129 | GPU forward and back projectors, FDK and iterative reconstruction. No wave optics | unverified (search) |
| ASTRA Toolbox: van Aarle et al. (2016) | GPU projectors and reconstruction, used e.g. by the 2026 model-scroll paper below | unverified (memory and secondary mention) |
| gVirtualXray (gVXR): Vidal et al., https://dx.doi.org/10.2312/cgvc.20171279; NIM B 2025 overview | Beer-Lambert ray casting on triangle meshes on GPU, Geant4 validated; a 2023 paper lists detector, Poisson noise and phase contrast among features, implementation not confirmed | unverified |
| CONRAD: Maier et al., Med. Phys. (2013), https://pmc.ncbi.nlm.nih.gov/articles/PMC3820625 | Java cone-beam projection and reconstruction platform | unverified (search) |
| TomoTwin: https://tomotwin.readthedocs.io/, https://github.com/aniketkt/TomoTwin | "A simple digital twin for synchrotron tomography": grayscale datasets from labeled volumes with noise and in-line phase contrast depending on detector and energy, for training denoising and segmentation | Sourced fact (docs page read; authors and paper not named there) |
| XPCIpy (2025), GAMOS wave-optics plus Monte Carlo, Wigner photon-by-photon method (arXiv 2403.05684) | Other propagation-based phase contrast simulators | unverified |
| Learning-based phase retrieval with virtual phantoms, arXiv 2211.01372 (2022) | Simulated PB-XPC training pairs (laboratory source) | unverified |
| Seiler, LaManna, McOsker, Kreimer, Daugherty, Dopke, PLoS ONE 21(9):e0353485 (2026), https://pmc.ncbi.nlm.nih.gov/articles/PMC13581009/ | Physical model carbonized papyrus scroll with leaded ink, scanned at NIST; ASTRA reconstruction. No CT simulation (only a SpekPy spectrum) | Sourced fact |
| Parker, Parsons, Bandy, Chapman, Coppens, Seales, PLoS ONE 14(5):e0215775 (2019), https://pmc.ncbi.nlm.nih.gov/articles/PMC6505748/ (note: PLoS ONE, not Science Advances) | Physical carbon-ink phantom scroll, micro-CT, 3D CNN ink detection. No CT simulation | Sourced fact |
| Bukreeva et al., Sci. Rep. 6:27227 (2016), https://pmc.ncbi.nlm.nih.gov/articles/PMC4893689/ | ID17 XPCT of PHerc. 375 and 495; a carbonized papyrus phantom; no simulation | Sourced fact |
| Stabile et al., Sci. Rep. 11 (2021), https://pmc.ncbi.nlm.nih.gov/articles/PMC7813886/ | Pipeline for fragments; no simulation or phantom; cites Gibson et al. "synthetic phantoms of papyri" for comparing imaging techniques | Sourced fact (Gibson not read: unverified) |
| `scrollphantom`, https://github.com/matt3214/scrollphantom | Snippet: generates synthetic Herculaneum scroll phantoms (deformed meshes, CT-like voxel volumes) with voxel ground truth for winding, ink and papyrus, in Vesuvius open-data format. Repo returned 404 on 5 Dec 2026 | unverified |

### Parameters

| Parameter | Value | Unit | Source | Label |
| --- | --- | --- | --- | --- |
| BM18 production config, full scrolls | 2.4 voxel, 0.22 m propagation, 78 keV mean detected energy | µm, m, keV | Angelotti et al., arXiv 2606.29085 v2 (23 Nov 2026), Methods "Scan protocol", TeX source `sections/05-methods.tex` | Sourced fact |
| BM18 source and filters | polychromatic, 1.1 T side pole of tripole wiggler; PHerc. 1667 and 139: 2.5 mm sapphire + 0.20 mm Ag; PHerc. Paris. 4: 20 mm sapphire + 0.10 mm Au; windows 1.4 mm diamond, 1 mm Al | | same, Methods "Scanning" | Sourced fact |
| Scintillator | GAGG:Ce single crystal, 50 µm, front reflective coating; Gd K-edge 50.4 keV | | same | Sourced fact |
| Optics and camera | tandem Zeiss Otus 100 mm f/1.4 + Nikon 200 mm f/2, NA 0.35; PCO edge bi-10 sCMOS, 4.6 µm pixel, 85 % QE | | same | Sourced fact |
| Detector resolution (PSF proxy) | calculated diffraction limit 2.72 µm at 2.4 µm pixel | µm | same | Sourced fact |
| Geometry | helical, up to four lateral offset positions (annular), half-acquisition style; mosaics at 1.1 µm | | same | Sourced fact |
| Per-scan recon (Ext. Data Table 1) | most BM18 scrolls: 77 to 78 keV, 2.399 to 2.403 µm, 0.22 m, δ/β 1000, unsharp coeff 4, σ 1.2 px; PHerc. 500P2: 111 keV, 2.215 µm, 0.40 m; PHerc. 9B: 0.35 m; PHerc. 1667 slab: 59 keV, 1.129 µm, δ/β 500; ID11 500P2: 65 keV, 0.55 µm, 0.07 m, δ/β 20 | | same, `sections/08-extended-data.tex` tab:ed1 | Sourced fact |
| Reconstruction chain | dark, flat, hot pixel, distortion map; single-distance Paganin; unsharp; clip to [1e-6, 10]; log; GHBP in a nabu fork (Night Rail) | | same, Methods "Tomographic reconstruction" | Sourced fact |
| Number of projections | example PHerc0343P scan 20250510090703: helical, 8,000 per 360°, 2528 x 1200 px at 8.64 µm, 116 keV, 1.2 m, 401 flats, 400 darks | | public scan metadata as recorded in `docs/logs/2026-10-07-reconstruction-tests.md` line 60 (repo, not re-fetched) | Sourced fact (repo record) |
| Photon flux, exposure per projection at BM18 | not found in any source read | | | gap |
| BM18 beamline | about 220 m long, 1.56 T tripole wiggler (design), 40 to 280 keV polychromatic, beam up to about 35 cm, pixel 0.65 to 120 µm | | ESRF BM18 beamline page on esrf.fr (Users and Science, Experiments, BM18), MEDSI 2020/2023 papers | unverified (snippet; note the 1.56 T vs 1.1 T side-pole difference) |
| ID17 Herculaneum scans (2016) | 73 keV mono, about 10 m distance, 47 µm pixel, about 2,000 projections over 180°, 0.05 s exposure, FReLoN 2k | | Bukreeva 2016, Methods | Sourced fact |
| ID17 PHerc. 1103 (2021) | 80 keV, 10 m, 47 µm, Paganin, FBP | | Stabile 2021 | Sourced fact |
| Diamond I12 scans | PHerc. 172: 7.91 µm, 53 keV | | https://scrollprize.org/data_scrolls | unverified (snippet) |
| nabu Paganin filter | `1 / (1 + δ/β · λ · D · π · |f|²)`, f from `fftfreq` in cycles per µm, D and λ in µm, λ = 1.23984e-3 / E[keV] µm; applied to flat-fielded intensity; default padding "edge" | | nabu 2026.1.3 wheel, `nabu/preproc/phase.py` (compute_filter, lines 236 to 246) | Sourced fact |
| nabu unsharp | default method "gaussian": `out = (1 + c) * img - c * gaussian_σ(img)`; σ in pixels; "log": `img + c * blur`; "imagej": `(img - c * blur) / (1 - c)` | | `nabu/processing/unsharp.py`; default in `nabu/pipeline/fullfield/nabu_config.py` | Sourced fact |
| nabu order | flatfield, double flatfield, CCD corrections, phase retrieval, unsharp, log. So the unsharp acts on the Paganin-filtered **intensity**, before `-log` | | `nabu/pipeline/fullfield/chunked.py` `_process_chunk` lines 1064 to 1071 | Sourced fact |
| NIST model scroll CT | 30 kV, 1.3 mA, 18 µm pixel, 1001 projections over 360°, 5 s each, 20 µm Gd2O2S scintillator | | Seiler 2026 §2.5 | Sourced fact |

### What would and would not be new

Not new: wave-optical forward projection with angular-spectrum or Fresnel propagation, scintillator plus camera detector models and tomography of simulated samples (syris, 2017); in-line phase contrast digital twins for synchrotron training data (TomoTwin); projectors, Poisson noise and FBP (ASTRA, TIGRE, XCIST, CONRAD); Paganin plus unsharp plus log as a chain (nabu itself); physical carbonized papyrus phantoms with known text (Parker 2019, Bukreeva 2016, Seiler 2026); and, if the snippet is right, synthetic scroll phantoms with CT-like volumes and winding and ink truth (scrollphantom). Plausibly new, pending a check of scrollphantom's code: a projection-domain simulator calibrated to the actual BM18 Herculaneum protocol (polychromatic 78 keV spectrum through the named filters, 50 µm GAGG response, 2.72 µm optics limit, helical annular offsets, 0.22 m propagation) and reconstructed with nabu's exact Paganin plus unsharp convention, applied to simulated carbonized papyrus. The novelty is in the combination and the calibration to these scans, not in any single stage. Gap: no source read gives BM18 flux or exposure time, so noise level must be calibrated from the data (for example flat-field statistics) rather than cited.

## 3. Carbonization at 300 to 400 °C

### Prior work

Pensa, Giordano, Corrado, Petrone, Sci. Rep. 13:5622 (2023), https://pmc.ncbi.nlm.nih.gov/articles/PMC10079856/ (charcoal reflectance thermometry at Herculaneum): Sourced fact. Janko, "The Herculaneum Library: some recent developments" (date not on the PDF), https://ancphil.lsa.umich.edu/-/downloads/papyri/JankoRecentDevelopments.pdf: Sourced fact (text extracted). Wang, Eljamal, Yokoyama, Nomura, Minami, Kawamoto, Biochar 8:144 (2026), doi 10.1007/s42773-026-00661-5, and the 2024 Wood Sci. Technol. TGA dimensional study (doi 10.1007/s00226-024-01560-3): unverified (paywall; press release and snippets only). Seiler 2026 and Bukreeva 2016 carbonized papyrus phantoms: Sourced fact (no shrinkage numbers given). Caruso et al. papers were not found.

### Parameters

| Parameter | Value | Unit | Source | Label |
| --- | --- | --- | --- | --- |
| Herculaneum first surge S1 | 495 to 555 (minimum, short-lived) | °C | Pensa 2023, Abstract and Results | Sourced fact |
| Later PDCs that buried the town | 390 to 465 and 315 to 350 | °C | Pensa 2023, Abstract, Discussion | Sourced fact |
| S1 after seawater interaction near shore | about 350 to 400; Fornici 325 to 350 | °C | Pensa 2023, Fig. 3 caption, Discussion | Sourced fact |
| Heating duration | unknown; values are minimums; full equilibrium carbonization needs at least 24 h in lab tests on 2 x 5 cm wood | | Pensa 2023 | Sourced fact |
| Earlier proxies | about 350 to 400 average; paleomagnetics: not above 400 at emplacement | °C | snippet of Pensa 2023 citing earlier work | unverified |
| Carbonization temperature quoted for the papyri | 300 to 320 | °C | Janko | Sourced fact (as a statement, no measurement given) |
| Alternative range | 400 to 900 | °C | Seiler 2026, Introduction | Sourced fact (as a statement) |
| Modern papyrus rolls carbonized in an oven | lose 30 % of their bulk (Capasso, oral report) | % | Janko | Sourced fact (secondhand anecdote) |
| Wood shrinkage ordering | tangential > radial > longitudinal; anisotropy fades above about 400 °C | | 2024 Wood Sci. Technol. (snippet) | unverified |
| Birch heat treatment by 573 K | 45 % of total T, 58 % of total R, only 19 % of total L shrinkage done | | snippet | unverified |
| Large biomass pyrolysis shrinkage | L 5 to 25 %, R 15 to 40 %, T 25 to 40 % | % | FPL data cited in snippet | unverified |
| Mechanism | radial shrinkage tracks hemicellulose breakdown, longitudinal tracks cellulose degradation | | Kawamoto group 2026 (press release) | unverified |
| Cellulose and paper main mass loss | 300 to 400 °C window (major loss 300 to 350 °C) | °C | snippets | unverified |
| Carbonized papyrus elemental makeup | C about 77 wt % (by difference, includes H and O), Si 8.3 to 8.8, Na, Al, P, S, Cl, Pb traces | wt % | Tack 2016, Table 1 | Sourced fact |
| Bubbling and delamination | carbonization often makes sheets bubble or delaminate, raising apparent layer count | | snippet (paper not identified) | unverified |
| Phantom deformation | CO2 flow during phantom carbonization produced deformations like the real scrolls | | Bukreeva 2016 | Sourced fact |

### What would and would not be new

Not new: temperature estimates for Herculaneum (Pensa 2023, earlier paleomagnetic and reflectance work), the anisotropic shrinkage of lignocellulose during carbonization (wood literature), and physical carbonized papyrus replicas (Bukreeva 2016, Seiler 2026, the "campfire scroll"). No source read gives measured direction-resolved shrinkage, mass loss or density change for papyrus at 300 to 400 °C; the only papyrus figure is the secondhand 30 % bulk loss. So a simulator must borrow wood or cellulose values and say so. A parameterized carbonization model for papyrus (fibre-direction shrinkage, gas void nucleation between layers, cracking) validated against CT of real scrolls would be new as a model, but its inputs would be untested assumptions until someone measures papyrus.

## Sources not reachable this session

Nature article pages (login redirect), IUCr paper page (403), Springer Wood Sci. Technol. (login), Met Museum essay (429), Scora PDF (403), scrollphantom repo (404). Values from these are marked unverified.
