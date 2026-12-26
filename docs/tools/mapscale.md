# mapscale: name an ink map's scale, or refuse it

`kit.mapscale` says whether an ink map or a surface prediction is stored on 0 to 1, 0 to 255 or 0 to 65535, and refuses to guess when the file does not say. It also converts maps to 0 to 1 or uint8.

| Field | Value |
| --- | --- |
| Id | `mapscale` |
| Status | Current |
| Kind | kit module |
| Area | Ink maps and models |
| Run | `from kit import mapscale` |
| Code | `kit/mapscale.py` |
| Tests | `tests/test_mapscale.py` |
| Needs | Python 3.10 or newer, numpy |
| Runs on | Any CPU |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-26 |
| Checked | 2026-12-25 against commit `284f5ad2`, an earlier public `main`; the tool itself came after that commit |

## What it does

Maps come stored in three ways: uint8 from 0 to 255, uint16 from 0 to 65535, and float, usually from 0 to 1. A cut written for one of them, such as `map >= 128`, keeps nothing or everything on another, and no error says so.

`kit.mapscale` names the scale of a map:

| Scale | Range | Read from the file when |
| --- | --- | --- |
| `u8` | 0 to 255 | the array is uint8 |
| `u16` | 0 to 65535 | the array is uint16 |
| `unit` | 0 to 1 | the array is float and every value lies in 0 to 1 |

Any other array is refused until you name its scale. A scale you name is checked against the values too, so a 0 to 1 map called `u8` is refused instead of being read as nearly blank. An empty map, a map of NaN only and a map with an infinite value are always refused.

It does not judge whether a map is good, and it does not rescale a dim map to fill its range.

[predaudit](predaudit.md) uses it to refuse a prediction that is not uint8.

## When to use it

- Before a fixed cut on a map that you did not write yourself.
- Before you average, subtract or compare maps from different models or files.
- To write a float map as uint8 with one fixed rounding rule.

Do not use it to normalize contrast: it divides by the top of the scale and nothing else.

## Quick start

```bash
python - <<'PY'
import numpy as np
from kit import mapscale
m = np.array([[0.1, 0.8]], np.float32)
print(*mapscale.to_u8(m))
try:
    mapscale.require(m, "u8", "MAP.npy")
except mapscale.MapScaleError as exc:
    print(exc)
PY
```

It prints:

```
[[ 26 204]] unit
MAP.npy: float32 with values 0.1 to 0.8 looks like 0 to 1 probabilities, not u8 (0 to 255); a map that dim is blank on u8, so name it unit
```

It worked when the first line ends in the scale you expect for your map.

## Checks and controls

The tests hand it maps with a known scale and the usual mistakes: a float map from 0 to 255 without a name, logits, a 0 to 1 map called `u8`, an int32 map, an empty map, a map of NaN only, an infinite value, and maps on different scales in one comparison. Each is refused.

**What it cannot see:** a uint8 array that holds only 0 and 1 is read as `u8`, so as 0 and 1/255. Mark a mask as a mask in the tool you use. A float map from 0 to 255 whose values all happen to be 1 or lower looks like `unit`.

It was not tried on real scroll data for this release.

Claim label: Model output (it describes how a map is stored, not what the map shows).

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `MapScaleError()` | An exception | Nothing | A `ValueError`; the message names the map and the reason |
| `scale_of(a, scale='auto', name='map')` | `unit`, `u8` or `u16` | `MapScaleError` | With `scale` other than `auto`, checks that the values fit the scale you name |
| `to_unit(a, scale='auto', name='map')` | (float32 map, scale) | `MapScaleError` | Divides by 1, 255 or 65535 and clips to 0 to 1. NaN stays NaN |
| `to_u8(a, scale='auto', name='map', nan=None)` | (new uint8 map, scale) | `MapScaleError` | Rounds half up. A map with NaN is refused unless `nan` gives the value to write there |
| `require(a, scale, name='map')` | None | `MapScaleError` | For a tool whose cuts are written on one scale |
| `same_scale(maps)` | The one scale | `MapScaleError` | `maps` is a list of (name, array). Maps on different scales, and an empty list, are refused |

## Inputs

A numpy array of any shape: uint8, uint16, another integer type or float. `name` is used in the messages only.

## Outputs

No files and no command line. The functions return:

| Field | Type | Meaning |
| --- | --- | --- |
| scale | str | `unit`, `u8` or `u16` |
| map of `to_unit` | float32 array | 0 to 1, NaN kept |
| map of `to_u8` | uint8 array | 0 to 255, always a new array |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `...: scale must be one of..., not...` | A name that is not a scale | Use `auto`, `unit`, `u8` or `u16` |
| `...: a masked array would lose its mask here; fill it first` | A numpy masked array; its hidden values would count | Call `.filled(VALUE)` first |
| `...:...is not a map dtype (uint8, uint16 or float)` | A bool, complex, text or object array | Convert it; for a mask, use it as a mask |
| `...: the map is empty (shape...); there is no value to place on a scale` | No value at all | Check how the map was cut or read |
| `...: a...map is on..., not...` | You named another scale than the array's type has | Leave out `scale`, or name the right one |
| `...: every value is NaN; there is no value to place on a scale` | There is nothing to measure | Check the map |
| `...: the map holds an infinite value` | The model or a division wrote inf | Find the cause; do not clip it away |
| `...:...has no scale its dtype names; only uint8 (0 to 255), uint16 (0 to 65535) and float maps within 0 to 1 are read without one, so give its scale (unit, u8 or u16)` | A float map beyond 0 to 1, or an int32 map, for example | Name the scale if you know it. Logits need a sigmoid first |
| `...:...does not fit...(0 to...)` | Values beyond the scale you named, or below 0 | Name the right scale |
| `...:...looks like 0 to 1 probabilities, not...(0 to...); a map that dim is blank on..., so name it unit` | A 0 to 1 map called `u8` or `u16` | Name it `unit` |
| `...: nan is a whole number from 0 to 255, not...` | `nan` is not a uint8 value | Give 0 to 255 |
| `require needs a named scale: unit, u8 or u16` | `require` was called with `auto` | Name the scale your cut is written on |
| `no maps were given to compare` | An empty list | Check what filled the list |
| `the maps are on different scales (...); put them on one scale first (to_unit)` | The maps cannot be combined as they are | Convert each with `to_unit` |
| `numpy is required for kit.mapscale: python -m pip install numpy` | numpy is not installed | `python -m pip install numpy` |
| `...:...of...values are NaN, which uint8 cannot hold; pass nan=0 to write them as 0` | uint8 cannot hold NaN | Pass the value to write there, such as `nan=0` |

## How it works

A uint8 or uint16 array needs no look at its values, because every value fits. For other types it takes the lowest and highest value, leaving out NaN. A float map may run up to about 1.001 (`UNIT_SLACK`) and still count as 0 to 1, because resampling can overshoot; the excess is clipped.

## Cost and time

Reading the scale of a float32 map of 10,000 x 10,000 random values took 0.07 s and writing it as uint8 0.9 s on a cloud container with 4 CPU cores (Linux), 2026-12-25.

## For agents

- **Command:** none; import it.
- **Parse:** the returned scale, or the message of `MapScaleError`.
- **Rerun:** safe; it changes neither its input nor any file.
- **Success:** a returned scale.
- **Not a pass:** a scale says nothing about the quality of the map.
- **Go-ahead:** not needed.
- **Never:** catch `MapScaleError` and fall back to a guess.

## Tests

```bash
python -m unittest tests.test_mapscale -v
```

12 tests on small made-up arrays, two of which check that [cubescore](cubescore.md) and [predaudit](predaudit.md) refuse a map on the wrong scale.

## History

- 2026-12-26: first version on public `main` (added after `284f5ad2`).

## Related

- [cubescore](cubescore.md): scores surface predictions; it scales uint8 and uint16 maps itself and refuses values outside 0 to 1 in any other type without a scale.
- [predaudit](predaudit.md): checks a surface prediction without labels.
- [auc](auc.md): scores an ink map against labels.
