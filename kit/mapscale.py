"""Put an ink map or a surface prediction on a named scale, or refuse it (numpy only).

Maps come stored three ways: uint8 on 0 to 255, uint16 on 0 to 65535, and float, usually probabilities in 0 to 1 but
sometimes 0 to 255 or logits. A fixed cut written for one of these (`>= 128`, `> 0.5`) keeps nothing or everything on
another, without an error.

Scales: "unit" (0 to 1), "u8" (0 to 255), "u16" (0 to 65535). With scale="auto" the scale is read from the stored
dtype: uint8 is u8, uint16 is u16, and a float map is unit only when every finite value lies in 0 to 1 (an overshoot up
to UNIT_SLACK, as after cubic resampling, is clipped). Any other float map (0 to 255, 0 to 65535, logits) and any other
dtype is refused under auto: the caller names its scale. A named scale is checked against the values too, so a 0 to 1
map named u8 is refused rather than read as nearly blank. A map with no finite value (empty, or all NaN) has no scale
to check and is always refused, and so is one that holds an infinite value.

  scale_of(a, scale="auto", name="map")         the scale, or MapScaleError
  to_unit(a, scale="auto", name="map")          float32 in 0 to 1 (NaN kept), and the scale it came from
  to_u8(a, scale="auto", name="map", nan=None)  uint8 on 0 to 255, round half up; NaN is refused, or becomes `nan`
  require(a, scale, name="map")                 None when a's values are on `scale`, else MapScaleError; for tools
                                                whose cuts are written on one scale (a `>= 128` on u8)
  same_scale(maps)                              the one scale every (name, array) pair is on, or MapScaleError; for
                                                tools that average, subtract or compare maps
"""

SCALES = ("auto", "unit", "u8", "u16")
TOP = {"unit": 1.0, "u8": 255.0, "u16": 65535.0}
UNIT_SLACK = 1e-3          # a float map up to 1.001 still reads as 0 to 1 (clipped); above it, name the scale
_DTYPE_SCALE = {"uint8": "u8", "uint16": "u16"}   # by kind and size, so a big-endian ">u2" TIFF counts too


class MapScaleError(ValueError):
    """A map whose scale cannot be read or does not match what was asked; the message says which and why."""


def _np():
    try:
        import numpy
    except ImportError as exc:
        raise MapScaleError("numpy is required for kit.mapscale: python -m pip install numpy") from exc
    return numpy


def _range(np, a):
    """(lowest, highest) value apart from NaN, or (None, None) when there is none."""
    v = np.asarray(a)
    if v.size == 0:
        return None, None
    if v.dtype.kind == "f":   # fmin and fmax skip NaN without copying a whole-segment map
        lo, hi = float(np.fmin.reduce(v, axis=None)), float(np.fmax.reduce(v, axis=None))
        return (None, None) if lo != lo else (lo, hi)
    return float(v.min()), float(v.max())


def scale_of(a, scale="auto", name="map"):
    """The scale a's values are on: `scale` itself once checked, or under auto the scale its dtype names."""
    np = _np()
    if scale not in SCALES:
        raise MapScaleError(f"{name}: scale must be one of {', '.join(SCALES)}, not {scale!r}")
    if isinstance(a, np.ma.MaskedArray):
        raise MapScaleError(f"{name}: a masked array would lose its mask here; fill it first")
    a = np.asarray(a)
    kind = a.dtype.kind
    dt = {("u", 1): "uint8", ("u", 2): "uint16"}.get((kind, a.dtype.itemsize), str(a.dtype))
    if kind not in "uif":
        raise MapScaleError(f"{name}: {dt} is not a map dtype (uint8, uint16 or float)")
    if a.size == 0:
        raise MapScaleError(f"{name}: the map is empty (shape {a.shape}); there is no value to place on a scale")
    if dt in _DTYPE_SCALE and scale in ("auto", _DTYPE_SCALE[dt]):
        return _DTYPE_SCALE[dt]       # every value of the dtype fits its scale: no pass over the data
    if dt in _DTYPE_SCALE:
        raise MapScaleError(f"{name}: a {dt} map is on {_DTYPE_SCALE[dt]}, not {scale}")
    lo, hi = _range(np, a)
    if lo is None:
        raise MapScaleError(f"{name}: every value is NaN; there is no value to place on a scale")
    if lo in (float("-inf"), float("inf")) or hi == float("inf"):
        raise MapScaleError(f"{name}: the map holds an infinite value")
    span = f"{dt} with values {lo:.6g} to {hi:.6g}"
    if scale == "auto":
        if kind == "f" and lo >= 0.0 and hi <= 1.0 + UNIT_SLACK:
            return "unit"
        raise MapScaleError(f"{name}: {span} has no scale its dtype names; only uint8 (0 to 255), "
                            "uint16 (0 to 65535) and float maps within 0 to 1 are read without one, so give "
                            "its scale (unit, u8 or u16)")
    top = TOP[scale]
    if lo < 0.0 or hi > top * (1.0 + UNIT_SLACK):
        raise MapScaleError(f"{name}: {span} does not fit {scale} (0 to {top:g})")
    if scale != "unit" and kind == "f" and 0.0 < hi <= 1.0 + UNIT_SLACK:
        raise MapScaleError(f"{name}: {span} looks like 0 to 1 probabilities, not {scale} "
                            f"(0 to {top:g}); a map that dim is blank on {scale}, so name it unit")
    return scale


def to_unit(a, scale="auto", name="map"):
    """(float32 map in 0 to 1, scale): divided by its scale's top and clipped; NaN stays NaN."""
    np = _np()
    s = scale_of(a, scale, name)
    out = np.asarray(a).astype(np.float32) / np.float32(TOP[s])
    return np.clip(out, 0.0, 1.0), s


def to_u8(a, scale="auto", name="map", nan=None):
    """(uint8 map on 0 to 255, scale): round half up. uint8 has no NaN, so a map with NaN is refused unless `nan`
    gives the whole number from 0 to 255 to write there."""
    np = _np()
    if nan is not None and (isinstance(nan, bool) or not isinstance(nan, (int, np.integer)) or not 0 <= nan <= 255):
        raise MapScaleError(f"{name}: nan is a whole number from 0 to 255, not {nan!r}")
    u, s = to_unit(a, scale, name)
    if np.asarray(a).dtype.kind == "u" and np.asarray(a).dtype.itemsize == 1:
        return np.array(a, dtype=np.uint8), s
    lost = np.isnan(u)
    if lost.any():
        if nan is None:
            raise MapScaleError(f"{name}: {int(lost.sum())} of {lost.size} values are NaN, which uint8 cannot hold; "
                                "pass nan=0 to write them as 0")
        u = np.where(lost, np.float32(0), u)
    out = np.floor(u * np.float32(255.0) + np.float32(0.5)).astype(np.uint8)
    if lost.any():
        out = np.where(lost, np.uint8(int(nan)), out)
    return out, s


def require(a, scale, name="map"):
    """None when a's values are on `scale` (its dtype agrees, its range fits and it is not a 0 to 1 map named u8
    or u16); else MapScaleError naming what it is."""
    if scale == "auto":
        raise MapScaleError("require needs a named scale: unit, u8 or u16")
    scale_of(a, scale, name)


def same_scale(maps):
    """The scale every map is on under auto, for tools that combine maps: [(name, array), ...] -> scale."""
    seen = {}
    for name, a in maps:
        seen.setdefault(scale_of(a, "auto", name), []).append(name)
    if not seen:
        raise MapScaleError("no maps were given to compare")
    if len(seen) > 1:
        parts = "; ".join(f"{s}: {', '.join(map(str, n))}" for s, n in sorted(seen.items()))
        raise MapScaleError(f"the maps are on different scales ({parts}); put them on one scale first (to_unit)")
    return next(iter(seen))
