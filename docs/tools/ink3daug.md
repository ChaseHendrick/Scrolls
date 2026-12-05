# ink3daug: CT domain randomization for synthetic 3D crops

Gives each synthetic 3D crop a random draw of scanner effects (blur, resolution change, noise, gain field, contrast and histogram, quantization, a phase-retrieval mismatch) at fixed voxels, labels unchanged, from wide hand-set ranges that are not fitted to any scan.

| Field | Value |
| --- | --- |
| Id | `ink3daug` |
| Status | Experimental |
| Kind | kit module |
| Area | Training |
| Run | `python -m kit ink3daug`; `from kit import ink3daug`; `python -m kit.ink3daug show`, `python -m kit.ink3daug draw`, `python -m kit.ink3daug shard` |
| Code | `kit/ink3daug.py` |
| Tests | `tests/test_ink3daug.py` |
| Needs | Python 3.10 or newer, numpy, scipy; torch for `apply_torch` |
| Runs on | CPU or GPU. numpy `apply` on a 256^3 uint8 crop with every family on: about 4 s on one core (7.9 s for a crop and its twin; cloud container, 2 Dec 2026); `apply_torch` 4.3 s on CPU for the same crop |
| Network | None |
| Writes | `shard SRC DST`: a new shard folder (crops and `manifest.json`); nothing else |
| Go-ahead | Not needed |
| Released | 2026-12-04, with ScrollSim 4 |
| Checked | 2026-12-04 against commit `99fe291` |

## What it does

Synthetic CT crops ([ink3dsynth](ink3dsynth.md), its hard-case crops, [scrollsim2](scrollsim2.md) volumes) are easy to tell from real CT, so a model trained on them can learn cues only the simulator has. Domain randomization widens the synthetic look: each crop gets its own draw of scanner effects, so no single look is reliable, while the targets stay exact.

In scan order: an optional phase-retrieval mismatch (a Paganin filter run with the wrong delta/beta: bright edge rims or extra blur, off by default), an anisotropic Gaussian blur (point spread), a resolution change (anti-alias blur, linear resample down by a factor 1 to about 2.5 and back up to the same grid), white and correlated noise (optionally concentric ring noise), a slow multiplicative gain field, a rank-preserving histogram map toward a reference row (off unless you give a reference), a per-crop window, gamma, and quantization to a random number of grey levels. Each family is on with its own probability; every family draws its values whether on or not, so changing one probability does not shift the others' draws.

Label preserving: every operation is a grey-value change at fixed voxel positions (blurs and the resample are centred, same shape in and out), so sheet, ink, recto-side and normal targets never move. One draw (`draw`) is a JSON-able dict that fixes every random choice, the noise realisations included, so the same draw on a crop and its no-ink twin (`apply_pair`) keeps the pair: the two differ only where the ink was, up to the shared monotone grey maps.

The shipped ranges (`BASE`) are wide and set by hand; they are not tuned against any scan. Pass your own with `config(over)` or `--config`. The optional reference for histogram mapping holds quantiles of label-free CT boxes that you supply (grey values only); keep them out of any prize-reserved region ([ink3dreserve](ink3dreserve.md)).

It is a training augmentation. Nothing here shows that training with it helps a model on real CT.

## When to use it

- Training a 3D model on synthetic shards: randomize a shard (`shard`) or call `apply_torch` in a trainer.
- Making a randomized copy of a shard for another trainer.

Do not use it:

- To make a crop look like one particular scan: it randomizes, it does not match.
- On real CT for inference or scoring: it is a training augmentation only.
- As evidence that synthetic training helps on real CT.

## Quick start

```bash
python -m kit.ink3daug show                 # the default ranges, one line per family
python -m kit.ink3daug draw --seed 0 -n 2   # two draws as JSON
python -m kit.ink3daug shard SHARD OUT --seed 0
python -m kit.ink3dsynth check OUT
```

`SHARD` is an ink3dsynth shard folder; `OUT` a new folder. `check` must print ok: every crop is rewritten with a new sha256 recorded in the manifest, labels byte-identical.

## Checks and controls

- Tested (`tests/test_ink3daug.py`): label positions kept, centred blur and resample, twin pairing, noise level, the rank-preserving histogram map toward the reference, numpy against torch agreement, the shard round trip, seeded draws, the phase family's rims and blur and its own random stream, and the shipped default equal to the documented `BASE`.

Cross-scroll validation: not applicable (a training augmentation, synthetic data).

Claim label: Untested idea (that the randomization helps a model on real CT).

## Commands and options

### `python -m kit ink3daug`

```text
usage: python -m kit ink3daug [-h] ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `cmd` | none | a subcommand of `python -m kit.ink3daug` and its options (below) |

### `python -m kit.ink3daug show`

Prints the ranges, one line per family.

| Option | Default | Meaning |
| --- | --- | --- |
| `--base` | off | BASE alone (the default anyway; kept for scripts that pass it) |
| `--config` | none | A JSON of range overrides (also for `draw` and `shard`) |
| `--json` | off | Print JSON |

### `python -m kit.ink3daug draw`

| Option | Default | Meaning |
| --- | --- | --- |
| `--seed` | 0 | Draw seed (also the shard seed for `shard`) |
| `-n` | 3 | Number of draws printed |

### `python -m kit.ink3daug shard SRC DST`

Randomizes every crop's `ct` and its `ct_noink` twin (same draw) into the new folder DST; labels and other arrays copied unchanged.

| Option | Default | Meaning |
| --- | --- | --- |
| `src` | required | An ink3dsynth shard folder |
| `dst` | required | A new folder |
| `--ref` | none | Reference `.npz` (label-free CT quantiles you built with `save_reference`) for histogram mapping |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `config(over=None, base=None)` | ranges dict | `AugError` on an unknown key or a bad range | BASE updated by OVER (dict or JSON path) |
| `phase_response(np, shape, c, r)` | float32 array, the rfftn grid of SHAPE | nothing | The phase family's filter H(k) = (1 + r c k^2) / (1 + c k^2) |
| `draw(rng, cfg=None, n_ref=0)` | draw dict (JSON) | | Every family draws its values whether on or not |
| `identity()` | draw dict | | Every family off |
| `reference(volumes, n=256, size=64, seed=0, step=1, source=None)` | `{"q": (N, 65), "source"}` | `AugError` when no box has contrast | Grey values only |
| `save_reference(ref, path, source)`, `load_reference(path)` | none, ref dict | `AugError` when SOURCE is not a non-empty dict | `.npz` with the source record |
| `apply(vol, p, ref=None, scale=None)` | array, same dtype and shape | `AugError` for a non-3D input | uint8 rounds and clips |
| `apply_pair(ct, twin, p, ref=None)` | (ct2, twin2) | | Same scale, noise and histogram map on both |
| `apply_torch(x, p, ref=None, scale=None, lut=None, return_state=False)` | float tensor | | On X's device; noise from a torch generator seeded by the draw |
| `augment_shard(src, dst, cfg=None, ref=None, seed=0, progress=print)` | manifest dict | `AugError` when DST is SRC | Keeps `source_sha256` per crop |
| `summary(cfg)` | list of str | | One line per family |

## Inputs

3D grey-value volumes (any dtype; ink3dsynth crops are up to 256^3 uint8, z y x). An optional reference from label-free CT boxes you choose: never labels, never a prize-reserved region.

## Outputs

`apply` returns the same shape and dtype. `shard` writes the crops and a manifest whose rows carry each crop's new `sha256`, its `source_sha256` and its draw (`domainrand`), plus a top-level `domainrand` block (ranges, seed, source shard, reference source).

| Exit code | Meaning |
| --- | --- |
| `0` | Done |
| `1` | A Python error (traceback) |
| `2` | A usage error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `ink3daug: phase_c and phase_r are positive` | A phase range starts at 0 or below | Give positive `phase_c` and `phase_r` ranges |
| `ink3daug: res factors are at least 1` | A resolution range below 1 would upsample first | Keep `res` at 1 or more |
| `ink3daug: no reference box with contrast` | Every reference box was flat (air) | Use boxes inside the scroll |
| `ink3daug: a 3D volume is needed` | A 2D or 4D array | Pass one 3D crop |
| `ink3daug: DST must differ from SRC` | The shard option never overwrites its source | Name a new folder |
| `ink3daug: unknown key` | A typo in a ranges JSON | Use the keys of `show --json` |
| `ink3daug: p_KEY must be a probability` | A `p_*` outside 0 to 1 | Fix the JSON |
| `ink3daug: KEY must be [low, high]` | A range not a pair, or low above high | Fix the JSON |
| `ink3daug: a reference needs a source dict naming the boxes it was cut from` | `save_reference` without a source record | Pass a dict with scroll, volume and box |

## How it works

1. Scale: the crop's own 1st and 99th percentiles define a unit range (the twin uses the crop's).
2. Phase (off by default; `p_phase`, `phase_c`, `phase_r`): H(k) = (1 + r c k^2) / (1 + c k^2) by FFT on an edge-padded crop (pad 3 sqrt(c) + 2). r above 1 leaves the edge rims of under-retrieval, r below 1 the extra blur of over-retrieval; H(0) = 1 keeps the mean. Its on flag and values come from a generator of the draw's own seed (`[seed, 4401]`), so turning it on shifts no other family's draws.
3. Field operations in unit range: blur (sigma_xy, sigma_z), resample (factor F, anti-alias sigma sqrt(F^2 - 1) / 2, linear down and up with half-pixel centres), noise (white sd, correlated sd and grain sigma), ring noise, gain field (tanh of a 4^3 random grid, linearly upsampled).
4. Grey operations: histogram map (65 quantiles, blend H toward a reference row, linear past both ends), window [a, b], gamma, quantization to L levels; back to the crop's scale and dtype.

Method sources: domain randomization for synthetic training images (Tobin et al. 2017, https://arxiv.org/abs/1703.06907; SynthSeg, Billot et al. 2023, https://arxiv.org/abs/2107.09559).

## Cost and time

See the Runs on row: seconds per 256^3 crop on one CPU core; a GPU through `apply_torch` is faster (not measured).

## For agents

- **Command:** `python -m kit.ink3daug shard SRC DST --seed S`, then `python -m kit.ink3dsynth check DST`.
- **Parse:** DST's `manifest.json`: per crop `domainrand` (the draw) and `source_sha256`.
- **Rerun:** deterministic for the same seed and ranges; DST must be a new folder.
- **Success:** exit 0 and `check` ok.
- **Not a pass:** a randomized crop that looks more like real CT says nothing about ink; only a test on real labels can.
- **Go-ahead:** none.
- **Never:** build a reference from labels or a prize-reserved region; call a synthetic score evidence about ink.

## Tests

`python -m unittest tests.test_ink3daug -v`: config refusals, the shipped default, seeded draws, identity, label positions kept, centred blur and resample, twin pairing, noise level, histogram map toward the reference and rank preserving, the reference round trip and its source record, numpy against torch (with torch), the shard round trip, and the phase family.

## History

- 2026-12-04: released publicly with ScrollSim 4 (`99fe291` plus this change), with untuned hand-set default ranges (BASE) and the phase family off by default.

## Related

- [ink3dsynth](ink3dsynth.md): the crops it randomizes.
- [ink3dreserve](ink3dreserve.md): the prize's reserved regions.
- [simcritic](simcritic.md): realism critics for simulated CT.
