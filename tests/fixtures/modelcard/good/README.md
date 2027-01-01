---
license: cc-by-nc-4.0
library_name: pytorch
pipeline_tag: image-segmentation
base_model:
- example-lab/toy-base
tags:
- vesuvius-challenge
model-index:
- name: toyreader
  results:
  - task: {type: image-segmentation}
---

# Toyreader: a made-up ink model for the tests

No such model, scroll or scan exists. Its maps are model output, not a reading.

```json scroll-model-card
{
 "scroll_model_card": "0.1",
 "weights": [{"file": "toyreader.bin", "sha256": "bd0b9557e8cfb1bd78676f3ce9e699bae295cd2579d7162277aa1369ee7d92fe"}],
 "base_models": [{"name": "example-lab/toy-base", "license": "MIT"}],
 "training": {
  "volumes": [
   {"scroll": "Toy Scroll 9001", "scan_id": "19990101000000", "voxel_um": 8.0},
   {"scroll": "Toy Scroll 9003", "scan_id": "19990103000000", "voxel_um": 9.6, "part": "segments a to d"}
  ],
  "data_license": "CC BY-NC 4.0",
  "label_source": "ink drawn by hand on photographs, made up for this test",
  "held_out": [
   {"scroll": "Toy Scroll 9002", "scan_id": "19990102000000"},
   {"scroll": "Toy Scroll 9003", "part": "segment e"}
  ]
 },
 "input": {
  "kind": "surface-volume",
  "shape": ["any", 1, 17, 128, 128],
  "axes": "NCZYX",
  "layers": 17,
  "depth_order": "forward",
  "dtype": "uint8",
  "value_range": [0, 200],
  "normalization": "clip to 200, then divide by 200",
  "voxel_um": [7.5, 10]
 },
 "output": {"meaning": "ink score for each pixel, 0 to 1, higher is more ink-like", "is_a_reading": false},
 "run": "python toyreader.py --weights toyreader.bin --input LAYERS.zarr --out MAP.tif",
 "known_failures": ["Made up: fails where the sheet is creased."]
}
```
