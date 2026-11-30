"""Two ink-map looks for synthetic letter crops, used by maplook_train.py to draw Hell-Char letters as ink-map
letters: to_mild_map (blurred, toned strokes on a light-fibred background) and to_blob_map (strokes broken into
round blobs on ink-bright speckle, the look of real ink-map letters).

Both take a clean stroke image (float, ink near 1, background near 0), a letter height in pixels and a numpy
Generator, and return a float32 image of the same shape with ink high. They use letterdata's gaussian, dilate and
smooth_noise. Extracted unchanged from the fine-tune code the PHerc. 1667 test used, so the self-label loop's
fine-tunes run from public code. Synthetic images only: nothing here reads scroll data.
"""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import letterdata as L  # noqa: E402


def to_mild_map(clean, h, rng):
    """A cleaner ink-map look than letterdata.to_map_domain: the ink model's blur and tone, light fibres and noise,
    no dropout or cracks. Clean isolated letters and real ink-map boxes read alike for the released reader (about 0.2
    error), while to_map_domain's boxes err near 0.6, so both looks are trained and scored."""
    H, W = clean.shape
    ink = L.gaussian(clean, rng.uniform(0.02, 0.1) * h)
    gain = rng.uniform(1.0, 5.0)
    p = rng.uniform(0.6, 1.0) * (1 - np.exp(-gain * ink)) / (1 - math.exp(-gain))
    bg = rng.uniform(0.0, 0.25) + rng.uniform(0.0, 0.06) * L.smooth_noise((H, W), rng.uniform(0.5, 3.0) * h, rng)
    img = p + bg + rng.uniform(0.0, 0.05) * rng.standard_normal((H, W)).astype(np.float32)
    return img.astype(np.float32)


def to_blob_map(clean, h, rng):
    """The look of real ink-map letters: strokes broken into round blobs of about a tenth of a letter height,
    thickened and saturated, on a background of ink-bright speckle that ranges from sparse to dense. Both
    to_mild_map and to_map_domain keep strokes continuous and the background darker than ink, which real boxes
    do not (their training boxes read about 0.2 to 0.3 error, the real ones about 0.55)."""
    H, W = clean.shape
    stroke = L.gaussian(clean, rng.uniform(0.02, 0.06) * h)
    if rng.random() < 0.5:
        stroke = L.dilate(stroke, rng.uniform(0.0, 0.05) * h)
    field = L.smooth_noise((H, W), rng.uniform(0.03, 0.08) * h, rng)
    q = np.quantile(field, rng.uniform(0.25, 0.7))
    keep = 1 / (1 + np.exp(-(field - q) / rng.uniform(0.1, 0.3)))
    ink = L.gaussian(stroke * keep, rng.uniform(0.02, 0.06) * h)
    gain = rng.uniform(2.0, 10.0)
    p = rng.uniform(0.6, 1.0) * (1 - np.exp(-gain * ink)) / (1 - math.exp(-gain))
    sp = L.smooth_noise((H, W), rng.uniform(0.04, 0.12) * h, rng)
    speck = np.clip(sp - rng.uniform(0.3, 3.0), 0, None)
    speck = rng.uniform(0.2, 1.0) * speck / max(float(speck.max()), 1e-6)
    bg = rng.uniform(0.0, 0.15) + rng.uniform(0.0, 0.05) * L.smooth_noise((H, W), rng.uniform(0.5, 3.0) * h, rng)
    img = np.maximum(p, speck) + bg + rng.uniform(0.0, 0.04) * rng.standard_normal((H, W)).astype(np.float32)
    return img.astype(np.float32)
