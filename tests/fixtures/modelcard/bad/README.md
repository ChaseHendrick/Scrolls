---
license: mit
library_name: pytorch
base_model: example-lab/toy-other
---

# Brokenreader: a made-up card with planted faults

No such model, scroll or scan exists. Intended use: [More Information Needed]

```json scroll-model-card
{
 "scroll_model_card": "0.1",
 "weights": [{"file": "brokenreader.bin", "sha256": "d41d8cd98f00b204e9800998ecf8427e"}],
 "base_models": [{"name": "example-lab/toy-base", "license": "cc-by-nc-sa-4.0"}],
 "training": {
  "volumes": [
   {"scroll": "Toy Scroll 9001", "scan_id": "19990101000000", "voxel_um": 0.0096},
   {"scroll": "Toy Scroll 9003", "scan_id": "19990103000000", "voxel_um": 2.4}
  ],
  "data_license": "cc-by-nc-4.0",
  "label_source": "unknown",
  "held_out": [{"scroll": "toy-scroll-9001"}]
 },
 "input": {
  "kind": "surface-volume",
  "shape": [1, 1, 17, 128, 128],
  "axes": "NCZYX",
  "layers": 21,
  "depth_order": "not-applicable",
  "dtype": "uint8",
  "value_range": [0, 65535],
  "normalisation": "divide by 255",
  "voxel_um": [7500, 9500]
 },
 "output": {"meaning": "FILL_IN", "is_a_reading": true},
 "known_failures": []
}
```
