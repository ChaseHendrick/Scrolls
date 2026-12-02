# Carbonization physics for synthetic CT (ScrollSim): sources and ranges, 2 Dec 2026

Code: `kit/scrollcarb.py`, a subclass of kit.scrollsim2's `Scroll2` that adds four opt-in carbonization effects, all
off by default (kit/scrollsim2.py is not edited, and with every effect off a scroll is scrollsim2's own, bit for bit).
Tool page: [`../tools/scrollcarb.md`](../tools/scrollcarb.md).

Everything here is synthetic. A score on the synthetic volumes is model output on synthetic data, never a reading.
This note gives the sources behind each effect and why each range is wide; it reports no realism measurement.

## 1. What ScrollSim already had

ScrollSim already has carbonization bubbles (`bubbles`), cracks (`cracks`), ply density variation (`ply_var`) and an
ink density contrast that may be negative (`ink_rho`). Their sources are on the [scrollsim2 page](../tools/scrollsim2.md)
(How it works, sheet physics).

## 2. Sources (each read on 2 Dec 2026 unless noted)

| Claim | Label | Source |
| --- | --- | --- |
| The deposits at the Villa dei Papiri were emplaced at 180 to 440 C; about 350 C on average where the deposit did not mix with water or walls, about 265 C where it did | Sourced fact | Giordano et al. 2018, Earth Planet. Sci. Lett., preprint at [hdl 2318/1690002](http://hdl.handle.net/2318/1690002) (abstract and results) |
| Their simulations cool the deposit by more than 100 C near building contacts within 3 hours and to under 200 C after 6 hours | Sourced fact | same |
| A review estimate of 400 to 900 C for the scrolls' carbonization (cited in the introduction, not measured there) | Sourced fact (secondary) | Seiler et al. 2026, PLoS One 21(9) e0353485, [PMC13581009](https://pmc.ncbi.nlm.nih.gov/articles/PMC13581009/) |
| A modern papyrus model scroll carbonized in a semi-sealed steel container with little oxygen "showed similar density to the Herculaneum papyri"; no number given; layers tightly packed and wavy, the scroll extremely brittle | Sourced fact | same |
| Unspiked carbon ink lines were not visible in their 2D lab X-ray (30 kV); lead-spiked lines were | Sourced fact | same |
| Carbonization "often causes these sheets to bubble or delaminate, increasing the number of apparent papyrus layers"; adjacent wraps "pressed tightly together"; scrolls "compressed and crumpled during their burial"; ink "on the order of 5-10 um" thick; "little to no visible ink contrast in X-ray" | Sourced fact | Parsons et al. 2023, EduceLab-Scrolls, [arXiv 2304.02084v4](https://arxiv.org/abs/2304.02084) (first 100,000 characters read) |
| Papyrology team Q&A summary: about 100 um sheet thickness; sheet layers unlikely to delaminate with carbonization; carbonization likely fuses multiple sheets | Community report | [scrollprize.org FAQ](https://scrollprize.org/faq) (summary by a community member of a Q&A) |
| Papyrus charred in a Dutch oven at 260 C and more for a few hours blisters and its layers can separate | Community report | same FAQ |
| Ink can sit as a thin layer on the surface and show as "crackle", "a texture like cracked mud, raised slightly above the papyrus" | Sourced fact (organizers' tutorial) | [scrollprize.org/tutorial5](https://scrollprize.org/tutorial5) |
| In compressed regions "the CT carries no intensity dip between contacting sheets" | Community report | [scrollprize.org/community_projects](https://scrollprize.org/community_projects), Jinho Jeong's surface geometry diagnostic |
| The ink-coated surface is smoother, with crack lines; ink 3 to 5 um plus 4 to 12 um absorbed | Sourced fact | Parker et al. 2019, [PLoS ONE 14(5) e0215775](https://doi.org/10.1371/journal.pone.0215775) (read 16 Nov 2026) |
| Wood heated by radiation shrinks 45 to 70 percent in volume, linearly 5 to 25 percent along the grain, 15 to 40 radially and 25 to 40 tangentially; carbonized wood loses 51 to 68 percent of its volume | Sourced fact, secondary only (search excerpts: Davidsson et al. as cited in a Southampton eprint, which returned 403; a US patent on carbonized wood); full texts not opened | [eprints.soton.ac.uk/147413](https://eprints.soton.ac.uk/147413/) |

Not published (searched 2 Dec 2026, none found): the thickness lost by papyrus on carbonization, any gradient of it
across a scroll, the density profile through a carbonized sheet (crust against core), porosity, the cell size of ink
crackle, and a measured CT density of carbon ink against carbonized papyrus. For each the code allows a wide range.

## 3. What the code models, and why each range is wide

| Effect (keys) | Basis | Range in the code |
| --- | --- | --- |
| Compaction with an outer-hotter gradient (`carb_thin`, `carb_grad`, `carb_mass`) | Compression is sourced (EduceLab); the papyrus shrink amount is not. Interpretation: papyrus is cellulose fibre like wood, whose across-grain shrink is 15 to 40 percent. Interpretation: a scroll of a few cm radius heats over hours (assuming a char diffusivity near 1e-7 m^2/s, not measured here), the same time scale on which the deposit cooled, so outer windings may have run hotter; no gradient is also possible, so `carb_grad` 0 is allowed | `carb_thin` 0 to 0.6; `carb_grad` 0 to 1; `carb_mass` 0 to 1 |
| Charred skin (`carb_crust`, `carb_skin_um`) | Untested idea. Interpretation: a 100 um sheet equilibrates in about 0.1 s under the same diffusivity assumption, so heat alone gives no crust; surface volatiles or oxidation might. Sign unknown, so both are allowed | `carb_crust` -0.9 to 1; `carb_skin_um` 0.5 to 60 |
| Fused contacts (`carb_fuse`, `carb_fuse_gap`) | Community reports: sheets fuse, no intensity dip between contacting sheets | `carb_fuse` 0 to 1; `carb_fuse_gap` above 0 to 8 voxels |
| Ink crackle (`carb_ink_crack`, `carb_ink_cell`, `carb_ink_crack_w`) | Sourced: crack lines in carbon ink (Parker et al.), crackle described in the organizers' tutorial; cell size not published | `carb_ink_crack` 0 to 1; `carb_ink_cell` 3 to 200 voxels; width 0.2 voxels to a quarter of the cell |
| Ink against substrate density | Sourced: same attenuation (EduceLab, Seiler et al.). Already modelled by scrollsim2's `ink_rho` (either sign), so nothing new is added | unchanged |

Geometry truth stays exact: compaction thins the thickness grid and pulls each winding in through the radius grid
(the parent's own grids), so labels, surfaces, the center line and ink truth read the same geometry (tests). The skin,
fusing and crackle change density only; labels, ink truth and the noink twin are unchanged.

## 4. Open questions

- None of the amplitudes is calibrated. A realism comparison against real CT, with real-against-real controls, would
  be needed before any of these settings is called more realistic than another.
- Scan effects (blur, noise, grey-value maps) are not part of this module; they belong to scrollsim2's scan model.
