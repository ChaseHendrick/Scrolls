---
license: FILL_IN              # a Hugging Face identifier, such as cc-by-nc-4.0
library_name: FILL_IN         # optional: what loads the file, such as pytorch
pipeline_tag: FILL_IN         # optional: such as image-segmentation
tags:
- vesuvius-challenge
---

# FILL_IN: the model's name

FILL_IN: two sentences on what it does and when to use it.

Its maps are model output, not a reading.

## Model card data

```json scroll-model-card
{
 "scroll_model_card": "0.1",
 "weights": [
  {"file": "FILL_IN", "sha256": "FILL_IN"}
 ],
 "base_models": [
  {"name": "FILL_IN", "license": "FILL_IN"}
 ],
 "training": {
  "volumes": [
   {"scroll": "FILL_IN", "scan_id": "FILL_IN", "voxel_um": "FILL_IN"}
  ],
  "data_license": "FILL_IN",
  "label_source": "FILL_IN",
  "held_out": [
   {"scroll": "FILL_IN"}
  ]
 },
 "input": {
  "kind": "FILL_IN",
  "shape": ["FILL_IN"],
  "axes": "FILL_IN",
  "layers": "FILL_IN",
  "depth_order": "FILL_IN",
  "dtype": "FILL_IN",
  "value_range": ["FILL_IN", "FILL_IN"],
  "normalization": "FILL_IN",
  "voxel_um": ["FILL_IN", "FILL_IN"]
 },
 "output": {
  "meaning": "FILL_IN",
  "is_a_reading": false
 },
 "run": "FILL_IN",
 "known_failures": ["FILL_IN"]
}
```
