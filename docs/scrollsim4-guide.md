# ScrollSim 4.0: a short guide

ScrollSim renders a synthetic rolled papyrus scroll as CT-like voxels, block by block, with exact truth for every voxel: which winding it belongs to, where it lies along and across the sheet, whether it sits in a pressed contact. Version 4.0 adds crushed and folded scrolls and simfarm, which turns the simulator into sharded training datasets. It is physics-based with exact labels; it is not yet indistinguishable from real CT, so a score on it says nothing about a real scroll. Synthetic data only.

The [notebook](notebooks/scrollsim4-quickstart.ipynb) runs every step below on a laptop CPU in about a minute.

## Install

```bash
git clone https://github.com/ChaseHendrick/Scrolls.git && cd Scrolls
python -m pip install -e ".[maps]"
```

## 1. Render a scroll

```bash
python -m kit.scrollsim2 make sim-round   --set 'shape=[64,384,384]' --workers 4
python -m kit.scrollsim2 make sim-crushed --preset crushed --set 'shape=[64,384,384]' --workers 4
python -m kit.scrollsim2 make sim-folded  --preset folded  --set 'shape=[64,384,384]' --workers 4 --truth contact,uvw
```

Each folder holds `ct.zarr` (an OME-Zarr pyramid), `truth/labels.zarr` (winding id + 1, 0 is air, at every level), `truth.json` (every parameter, the crush report, sheet ends) and, with `--truth`, `truth/contact.zarr` and `truth/uvw.zarr`. Any setting is a `--set KEY=VALUE`; [scrollsim2](tools/scrollsim2.md) lists them all.

- **Round** (the default): the roll squashed by an affine map, as before 4.0.
- **Crushed** (`flat` above 0 with `squash` 1; `--preset crushed` also adds a buckle): the hollow collapses onto a flat core and every winding wraps it as a stadium. The flattening alone, with no `buckle` or `overturn`, keeps each winding's length and each sheet's thickness exactly; the preset's buckle then bends sheets on purpose, so it keeps them only approximately.
- **Folded** (`--preset folded`): the flattened stack is sheared until sheets fold back over themselves, so a ray from the axis crosses one sheet several times.

## 2. Read the truth from Python

```python
from kit import scrollsim2 as s2
sc = s2.Scroll2(s2.params({"shape": [16, 384, 384], "seed": 11}, preset="crushed"))
ct, labels, air = sc.scan_block(8, 9, 0, 384, 0, 384)            # one slice: CT and winding labels
t = sc.truth_block(4, 8, 100, 228, 100, 228, kinds=("contact", "uvw"))
```

Every value is a function of the voxel's position only, so any crop of any scroll is exact, and two crops that overlap agree bit for bit.

## 3. Make a dataset

```bash
cat > spec.json <<'J'
{"name": "crushed-demo", "kind": "patches", "items": 100, "seed": 5,
 "set": {"shape": [64, 320, 320], "squash": 1.0, "flat": 0.37, "buckle": 6.0},
 "vary": {"pitch": {"uniform": [11, 16]}, "contact_share": {"uniform": [0.2, 0.6]}},
 "patch": {"size": 48, "per_item": 2, "truth": ["contact", "uvw"]}}
J
python -m kit simfarm plan spec.json ds
python -m kit simfarm run ds --workers 8            # or --shard I/N on a cluster; any order gives the same bytes
python -m kit simfarm verify ds && python -m kit simfarm index ds
```

`from kit.simfarm import Patches; ds = Patches("ds")` gives an indexable sequence of dicts of numpy arrays that a PyTorch DataLoader takes as is. [simfarm](tools/simfarm.md) has the full spec format, batch-job sharding and measured costs.

## 4. Check it yourself

`python -m unittest tests.test_scrollsim2_crush tests.test_simfarm` runs the checks behind these claims: the crushed map round trips within 1e-6 voxels, a winding keeps its length within 0.1 % and the rolled radius has gradient 1 within 1e-4 (sheet thickness kept), while buckles and folds break that (the control); labels equal a slower reference lookup; the faster renderer equals the reference bit for bit; a simfarm patch equals the same crop of a full render.

## Limits

- Not real CT. A realism judge still tells ScrollSim from real scans (see the realism section of [scrollsim2](tools/scrollsim2.md)); the presets are chosen by eye, not fitted to a scan.
- A model trained here needs a test on real labeled data before it says anything about a real scroll.
- The crushed and folded presets are one family of geometry; real crushed scrolls vary far more.
