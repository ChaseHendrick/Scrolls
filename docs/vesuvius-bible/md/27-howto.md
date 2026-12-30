<a id="ch-howto"></a>

# How-Tos {#ch-howto}

> **Chapter summary.** Step-by-step recipes adapted from the official tutorials, checked against the live pages and the `villa` code on 23 December 2026: getting the code, viewing a scroll and growing a segment in VC3D, rendering a segment, training and running an ink model, searching an unread scroll for first letters with the shared 9 µm models, fitting the spiral, submitting to the prizes, and finding ink directly in the 3D scan. The First Letters Prize behind Recipe 7 closed on 24 December 2026; the recipe still works as a search for ink. The spiral recipe and parts of the installation recipes changed since the first edition (15 October 2026); the old spiral command no longer runs. Commands are quoted from the tutorials unless the text says otherwise; check the live pages before running them, because the tools change quickly. Nothing here requires private data.

All recipes assume Linux with an NVIDIA GPU and CUDA, as the ink tutorial does ("Windows users are advised to use WSL2") [VC-InkTutorial]. For this edition the editors read every step against the tutorials and the code of the `villa` main branch on 23 December 2026 [Villa-2026-12-23] and checked that the linked data and models are still there. They did not run the long jobs.

## Recipe 1. Get the code

```
git clone https://github.com/ScrollPrize/villa.git
bash villa/volume-cartographer/scripts/install_build_deps.sh minimal-build
cd villa/vesuvius
uv sync --extra models
uv run --extra models python -c "import torch; print(torch.__version__, '| cuda:', torch.cuda.is_available())"
```

`uv sync --extra models` "creates a virtual environment and installs the exact locked dependencies" [VC-InkTutorial]. The second line is not in the ink tutorial. It is needed on a fresh machine because the `models` extra now also builds three C++ packages of the repository from source, and `uv` does not install the system libraries for them. Those include CMake 3.28 or newer and the Qt6 development files, "even for headless use" [Villa-2026-12-23]. The script installs them on Ubuntu or Debian; it needs root or `sudo`, and it also switches the system's package sources to HTTPS. The code needs Python 3.14; `uv` downloads it when the system has another version. On Ubuntu 26.04, whose own Python is 3.14, install `python3-dev` as well [Villa-2026-12-23].

The `vesuvius` package also provides the data-access API shown in [Chapter 22](22-tools.md#ch-tools). The release on PyPI (0.2.x) is older than this code and "has a different API" [Villa-2026-12-23].

## Recipe 2. Install VC3D

Downloads for Mac, Windows and Linux are on the villa releases page [VC-VC3DTutorial].

| Platform | Method | Source |
|---|---|---|
| Mac with an Apple chip | .dmg file; drag the application into the Applications folder | [VC-VC3DTutorial] |
| Windows | installer .zip | [VC-VC3DTutorial] |
| Linux | .AppImage file; "needs no installation" and contains VC3D together with the `vc_*` command-line tools | [VC-VC3DTutorial] |
| Linux, from source | `villa/volume-cartographer/build_from_src_debian.sh` (Ubuntu 24.04 or Debian 13, or newer) | [VC-VC3DTutorial] [Villa-2026-12-23] |
| Any with Docker | `docker pull ghcr.io/scrollprize/villa/volume-cartographer:edge` | [VC-VC3DTutorial] |

On Linux the AppImage runs both the program and the tools:

```
chmod +x VC3D-*-linux-x86_64.AppImage
./VC3D-*-linux-x86_64.AppImage VC3D      # the GUI
./VC3D-*-linux-x86_64.AppImage list      # the bundled command-line tools
```

The host must provide graphics and font libraries, even when you only use the command-line tools [Villa-2026-12-23]. Without FUSE, for example in a container, put `APPIMAGE_EXTRACT_AND_RUN=1` in front of the command [VC-VC3DTutorial]. The source script now installs the program under `/usr/local`, so after it finishes you start VC3D by typing `VC3D` [Villa-2026-12-23]. The tutorial still describes the older way, `cd build/bin && ./VC3D`.

The Docker image is old. The tutorial says that the `edge` and `main` tags "currently carry the build of 2026-05-13", while the latest downloads on the releases page "are rebuilt from main" [VC-VC3DTutorial]. The `:stable` tag named in the first edition of this book was not in the image registry when the editors checked on 23 December 2026.

## Recipe 3. View a scroll and grow a first segment

Following the VC3D tutorial, which uses PHerc. 1447 [VC-VC3DTutorial]:

1. **File, Open Data Catalog...**, select PHerc1447, **Open Sample**.
2. Navigate: right click pans; `ctrl+click` or `R` moves the focus point, and the other planes align with it.
3. The recto surface predictions for PHerc. 1447 appear in the overlay selector; overlay them to see the sheets.
4. `ctrl+right click` on a point, then **Create Segment (GrowPatch)**. Choose the volume with "surface" in its name and set the iterations to 35. Wait for "Successful".
5. Open **Volume Package** and select the new segment.
6. **Segmentation, Enable Editing**; grow with keys `1` (left), `2` (up), `3` (down), `4` (right), `5` (all directions).
7. For hard regions, use **Line Annotation** from the `ctrl+right click` menu; the first time, VC3D asks to load the Lasagna normals.

Inspect for sheet switches as you grow ([Chapter 18](18-tracing.md#ch-tracing)).

The tutorial is dated 12 July 2026 and VC3D has moved on since. You will meet three differences [Villa-2026-12-23]:

- The menu entry of step 7 is now called **New line annotation**.
- **Open Sample** makes a project of your own for the scroll, a file such as `PHerc1447.vcobj`, and your surfaces and fibers are saved in it. Opening the sample again brings back your work. **Reset to Open Data Version** in a surface's menu undoes your changes to a published surface.
- The tutorial says that PHerc. 1447 has no public surfaces. It has some now: 18 segments were in the open data catalog on 23 December 2026 [VC-Catalog].

## Recipe 4. Render a segment to a surface volume

The ink tutorial renders segment w035 of PHerc. 0139 at the native 9.362 µm [VC-InkTutorial]:

```
aws s3 sync --no-sign-request \
  s3://vesuvius-challenge-open-data/PHerc0139/segments/20260317000000-w035_2026031718/mesh/20260317000000-on-20250728140407-9.362um.tifxyz/ \
  ink-dataset/pherc0139/w035/w035.tifxyz

vc_render_tifxyz \
  --volume s3://vesuvius-challenge-open-data/PHerc0139/volumes/20250728140407-9.362um-1.2m-113keV-masked.zarr/ \
  --segmentation ink-dataset/pherc0139/w035/w035.tifxyz \
  --zarr-output ink-dataset/pherc0139/w035/w035_9um.zarr \
  --scale 1 --group-idx 0 --num-slices 28 \
  --cache-gb 16 \
  --voxel-size 9.362 --voxel-unit micrometer \
  --flip-normals
```

"For w035 this takes about five minutes and writes a ~900 MB Zarr." The rendered volume is "28 slices of 5820x5240 at 9.362 µm", and "No ink is visible to the eye; that's the model's job." Inside VC3D, right-clicking a segment and choosing **Render** runs the same renderer [VC-InkTutorial]. Chunks are cached in `~/.VC3D/remote_cache`.

`vc_render_tifxyz` comes with VC3D. With the AppImage, put the name of the AppImage file in front of it: `./VC3D-*-linux-x86_64.AppImage vc_render_tifxyz ...` [Villa-2026-12-23]. The bucket is read anonymously, with "no AWS account needed" [VC-InkTutorial]. The finished surface volume of w035 is also published, in the segment's `surface-volumes/` folder, so you can skip the render and go straight to the model [VC-InkTutorial].

## Recipe 5. Train an ink model on one segment

1. Download one labeled segment (about 25 GB):

```
uvx --from huggingface_hub hf buckets sync \
  hf://buckets/scrollprize/datasets/ink/phercparis4/w00_20231016151002 \
  ./ink-dataset/phercparis4/w00_20231016151002
```

2. Create `configs/ink_tutorial.json`. Key settings from the tutorial: `"mode": "flat"`, `"model_type": "vesuvius_unet"`, `"z_projection_mode": "max"`, `"patch_size": [64, 256, 256]`, `"patch_overlap": 0.5`, `"patch_min_labeled_coverage": 0.05`, `"batch_size": 2`, `"num_iterations": 20000`, `"learning_rate": 0.01`, `"mixed_precision": "fp16"`, `"val_every": 500`, `"save_every": 1000`, and a `datasets` entry pointing `segments_path` at the folder of segments [VC-InkTutorial]. Copy the full file from the tutorial; these are not all of its settings.
3. Train:

```
uv run --extra models python -m vesuvius.ink_detection.training.train configs/ink_tutorial.json
```

The run "takes about an hour and a half on a single H100". Checkpoints `ckpt_001000.pth` and onward, plus `train_previews/`, appear in `out_dir` [VC-InkTutorial].

4. If out of memory: "reduce `batch_size` to 1, or reduce the `patch_size` to `[64, 128, 128]`". For two GPUs [VC-InkTutorial]:

```
uv run --extra models accelerate launch --num_processes 2 \
  --module vesuvius.ink_detection.training.train configs/ink_tutorial.json
```

## Recipe 6. Run inference

```
uv run --extra models python -m vesuvius.ink_detection.inference.infer \
  /path/to/ink-dataset/phercparis4/w00_20231016151002/w00_20231016151002.zarr \
  runs/ink_tutorial/ckpt_020000.pth \
  predictions/w00_20231016151002.tif \
  --overlap 0.5 --blend-mode hann \
  --batch-size 4
```

Expect "on the order of an hour on a single GPU for a full segment". For many segments, use folder mode: `--folder /path/to/ink-dataset/phercparis4 --checkpoint-path ...`, which writes each prediction into a `preds/` directory inside the segment [VC-InkTutorial]. The script picks CUDA first, then the graphics chip of an Apple computer, then the processor; `--device` overrides the choice [Villa-2026-12-23].

## Recipe 7. A first-letters search with the shared 9 µm models

This is "the first-letters workflow: take a segment of an unread scroll, render it, run the shared models, and look" [VC-InkTutorial]. It was written for the First Letters Prize, which paid $50,000 per scroll for 10 letters within a single 4 cm² area [VC-Prizes]. **That prize closed on 24 December 2026** [VC-FirstLettersClosed]. The steps are still a good way to learn the whole chain and to search for ink. For what can still be won, see [Chapter 14](14-ledger.md#ch-ledger).

1. Download a checkpoint:

```
uvx --from huggingface_hub hf download scrollprize/ink_9um \
  hybrid_3d2d-seed42/step-075000.pth --local-dir checkpoints/ink_9um
```

2. Render your segment at the scroll's native ~9 µm (Recipe 4), using the `.tifxyz` produced in VC3D.
3. Run flat inference with the 9 µm checkpoint, for example `--batch-size 32` on a large GPU, dropping "to 4 or 1 if you run out of memory".
4. Interpret carefully:
   - "The models are sensitive to depth offsets"; shift the window with `--layer-start` / `--layer-end`, or average nearby windows.
   - "The background doesn't sit at zero": with label smoothing 0.5, targets are 0.25 and 0.75, so rescale for display, for example `(p - 0.25) / 0.5` clipped to [0, 1].
   - Run both seeds, several steps, and `--direction both` when the surface orientation is unknown [VC-InkTutorial].
   - Look for reasons to doubt the result. The winners on PHerc. 358 ran three models, none of them trained on that scroll, and also fed them the CT layers in reverse order: the lines of text then disappeared [VC-PHerc358].
5. Before you trust a result, follow the prize rules on false-positive mitigation, which hold for any search: "The larger your model's window size, the easier it is for it to invent plausible letterforms instead of recovering real ink", and do not let training and prediction regions overlap [VC-Prizes]. Do not post new text or the code that revealed it: that needs the written approval of the challenge, with or without a prize [VC-FAQ].

Six First Letters Prizes were announced between 8 October and 17 December 2026 ([Chapter 13](13-2026.md#ch-2026)). Each of these winners published code, so the six can be followed as worked examples of this recipe. The last four prizes were announced on 28 December, and that post links the code of each winner [VC-SantaLetters]:

| Scroll | Ink models used | Code | Source |
|---|---|---|---|
| PHerc. 343 | average of ink_9um (both seeds), Hecate and the winner's own fine-tune on PHerc. 0139 | [pherc343-first-letters](https://github.com/Nieuwlaar/pherc343-first-letters) | [VC-PHerc343] |
| PHerc. 306B | product of TRACE v3B and a fine-tuned v8-in, so ink shows only where both agree | [pherc0306b-first-letters](https://github.com/SirProdigle/pherc0306b-first-letters) | [VC-PHerc306B] |
| PHerc. 211 | own 3D U-Net, trained on no scroll of the competition | [vesuvius-studio-multiscroll-cpt](https://github.com/priyankaranke/vesuvius-studio-multiscroll-cpt) | [VC-PHerc211] |
| PHerc. 846B | reader-v3, unchanged | [Pherc0846B_submission](https://github.com/brkzak/Pherc0846B_submission) | [VC-PHerc846] |
| PHerc. 846A | z-score ensemble of a fine-tuned reader-v3, a fine-tuned v8-in and an own model | [HercUeNet](https://github.com/jeff-j-chen/HercUeNet/) | [VC-PHerc846] |
| PHerc. 358 | own fine-tuned reader-v3, checked with reader-v3 and the PHerc. 211 model | [PHerc0358-first-letters](https://github.com/l-pommeret/PHerc0358-first-letters) | [VC-PHerc358] |

For PHerc. 343, 211 and 358 no model had been trained on the scroll it was used on. For PHerc. 306B and 846A, models were also fine-tuned on labels from other parts of the same scroll.

## Recipe 8. Fit the spiral

This recipe is new in this edition. The first edition gave the command `python fit_spiral.py --dataset ...`. The script now refuses that flag [VC-SpiralTutorial], and the August workflow post still shows it [VC-Workflow2026]. Today a fit takes two inputs: an *object store*, one `.vcobj` file with all the geometry, and a small *input manifest* that names everything else.

1. Get the code. `uv sync` compiles the C++ parts of the repository, so the system libraries of Recipe 1 come first. Python must be 3.14 or newer. Besides NVIDIA GPUs, the fit now also runs on Macs with an Apple chip [VC-SpiralTutorial].

```
git clone https://github.com/ScrollPrize/villa.git
bash villa/volume-cartographer/scripts/install_build_deps.sh minimal-build
cd villa/spiral-fitting
uv sync
```

2. Download the ready-made inputs for PHerc. Paris 4 (about 90 GB):

```
rclone copy :http: ./spiral_datasets/phercparis4 \
  --http-url https://dl.ash2txt.org/datasets/spiral_datasets/PHercParis4/ \
  --transfers 32 -P
```

3. Import the geometry into a store, once. The tool is `vc_object_ingest`. `uv sync` does not build it; build it with CMake from `villa/vc_object_store` and put it on your `PATH`. The spiral-fitting README gives the import commands. For the patches, winding annotations and outer shell they come down to this [Villa-2026-12-23]:

```
NS=$(python3 -c 'import uuid; print(uuid.uuid4())')   # once per dataset; keep the value
D=spiral_datasets/phercparis4
ingest="vc_object_ingest --db phercparis4.vcobj --author $USER --derive-uuids $NS --volume-uuid VOLUME"
patches=(); for p in $D/verified_patches/*/; do patches+=(--surface "$p"); done
$ingest --scale-factor 1 --renumber-point-ids "${patches[@]}" \
    --point-collections $D/abs_winding.json \
    --point-collections $D/relative_windings.json \
    --point-collections $D/same_windings.json
$ingest --scale-factor 1 --tag spiral-outer-shell --surface $D/outer_shell
```

`VOLUME` is the name of the scan that the coordinates belong to. Any stable name will do, but the manifest must use the same one. The README has further lines for fibers and tracks.

4. Write the manifest and save it as `spiral_datasets/phercparis4/spiral-inputs.json`. Paths in it are relative to the file itself [VC-SpiralTutorial]:

```
{
  "schema_version": 1,
  "volume_uuid": "<the --volume-uuid you ingested the store with>",
  "scroll": {
    "name": "PHercParis4",
    "voxel_size_um": 9.6,
    "spiral_outward_sense": "CW"
  },
  "umbilicus": {"path": "umbilicus.json"},
  "lasagna": {"manifest": "lasagna_inputs/<name>.lasagna.json"},
  "fiber_directions": "fiber_directions.npz",
  "winding_inference": "winding_inference"
}
```

Two things are easy to miss. First, the `scroll` block also needs the shape of the fit volume (`base_shape_zyx`), from which the fit works out the scale of the Lasagna fields, or that scale itself (`lasagna_scale`). Second, on 23 December 2026 the `lasagna_inputs/` folder of the download held only packed copies of the fields and no `.lasagna.json` file. The scroll's Lasagna prediction with its manifest is in the open data bucket, under `PHercParis4/representations/predictions/lasagna/` [VC-Catalog]; the manifest you name has to be a local file.

5. Fit a short stretch first:

```
FIT_SPIRAL_CONFIG_OVERRIDES='{"z_begin": 10500, "z_end": 11500, "optimizer_num_training_steps": 10000}' \
  .venv/bin/python fit_spiral.py --inputs spiral_datasets/phercparis4/spiral-inputs.json \
  --object-store phercparis4.vcobj --object-store-author "$USER"
```

Notes from the tutorial [VC-SpiralTutorial]:

- `uv sync` installs a torch version below 2.13. If you install by hand, keep it there; later versions "will require _significantly_ more vram".
- The default z range (4,000 to 17,000) "span[s] the whole written region of Scroll 1"; "Consider starting with a small range", and about 1,000 slices "is a good first run".
- A default fit runs "30,000 optimization steps", printing losses "every 200 steps". Multi-GPU: `torchrun --nproc-per-node=N fit_spiral.py --inputs ... --object-store ...`.
- A fit refuses to start when an input is missing that its settings need, and lists what is missing. By default it needs `winding_inference`; to fit without it, set `"dense_spacing_mode": "grad_mag"` or `"input_use_winding_inference": false`. Tracks are off until you set `"input_use_tracks": true`.
- Outputs go to `out/<run>/`: `checkpoint_fitted.ckpt`, `satisfied_fitted.json`, `satisfaction_metrics_fitted.json` and `meshes/mesh/`. The overlay PNGs are written only when `output_save_png_visualizations` is on.
- `runners/run_single.py` runs fit, ink render and scoring in one command; `render_ink.py` renders ink through a fitted mesh.
- Environment variables: `FIT_SPIRAL_OUT_DIR`, `FIT_SPIRAL_RUN_DIR`, `FIT_SPIRAL_RUN_TAG`, `FIT_SPIRAL_RESUME_PATH`, `FIT_SPIRAL_RESUME_STEP`, `WANDB_MODE`. The preprocessing cache defaults to `~/.cache/vc3d/spiral`.
- The same fit can run inside VC3D, in the **Spiral** workspace tab, where you can add patches, fibers and winding points while it runs.

**A shorter way in.** The team also published a complete worked example for PHerc. 332 (Scroll 3) in November and December 2026: a finished input store, the settings, the checkpoints of two runs, a runner script (`fr20/scripts/run_main.sh`) and the scoring tools. With it you can skip steps 3 and 4, but you still need the scroll's public Lasagna prediction from the open data bucket. The fit used `villa` commit 0bddf2757. It was made on a workstation graphics card with 12 GB of memory, of which it used up to 11.9 GB; its two stages took about 2 hours 10 minutes and 3 hours. The README is open about the limits: the scoring lines cover only about five windings and a third of the height, and the published runner has been replayed for scoring but not yet for a full fit. Since 5 December the team's own starting point for this scroll is the same fit with the track inputs switched off; the README says which setting to add [VC-Spiral332].

For 24 more scrolls and fragments the same server has ready-made tracks, but none of the other inputs. The tutorial section "Generating missing inputs" explains how to make tracks, patches, fiber directions and winding predictions yourself [VC-SpiralTutorial].

## Recipe 9. Submit a progress prize

From the prize rules [VC-Prizes]:

1. Release the work early, with documentation. It does not have to be open source when you submit, but you must open-source it under a permissive license to accept a prize, and work "released or open-sourced early" is favored.
2. Prefer community formats (OME-Zarr, tifxyz, meshes).
3. Show side-by-side comparisons with existing methods on real data, "not just on one cherry-picked region". For ink detection, show several scrolls; for unwrapping, show that the surface does not jump between sheets.
4. Bundle a month's small fixes into one submission. New methods, models and datasets each get their own.
5. Submissions "are evaluated monthly" through the submission form on the prizes page; the deadline current at the time of writing was "11:59pm Pacific, December 31st, 2026". The best submission of the month receives $20,000, "guaranteed every month"; other awards run from $250 to $20,000.
6. "We discourage standalone analytic, auditing or evaluation tools", say the rules, "and instead encourage work that directly advances unwrapping or ink detection".
7. Keep discoveries of hidden text private until the official announcement; the data agreement forbids publishing hidden text without approval [VC-DataAgreement].

If the work is a change to `villa` itself, its contribution guide asks for a motivation from real use and for before and after evidence on real scroll data: "Synthetic or toy examples are not accepted" [Villa-2026-12-23]. [Chapter 28](28-ethics.md#ch-ethics) quotes its rules on AI assistance.

## Recipe 10. Find ink directly in 3D

The recipes above need a surface before a model can look for ink. A model can also mark ink in the raw scan. In December 2026 this became a prize of its own: $150,000, with a deadline of 10 January 2027 at 11:59 pm Pacific [VC-Prizes]. The team's public baseline is *stos* ("scribble-to-scribe"), a 3D U-Net trained on six public scrolls at about 2.4 µm. A second public model, *gambiarra*, works at 4.8 µm and is specialized for PHerc. Paris 4 [VC-Ink3DPrize]. The commands below run *stos* from `villa/vesuvius` (Recipe 1); they are adapted from its model card [HF-Stos]:

```
uvx --from huggingface_hub hf download scrollprize/stos \
  stos-25.57m-linear-fs4.pt --local-dir checkpoints/stos

uv run --extra models python -m vesuvius.ink_detection.stos.infer \
  --checkpoint checkpoints/stos/stos-25.57m-linear-fs4.pt \
  --volume https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc1667/volumes/20251217075048-2.399um-0.2m-78keV-masked.zarr \
  --bbox 4000 4000 4000 4512 4512 4512 \
  --out pred.ome.zarr
```

This predicts ink in one small box of PHerc. 1667. With `--tifxyz /path/to/segment --out pred.tif` instead of `--bbox`, the same script writes the prediction on a segment as a flat image. The ink tutorial has a second route, "Native 3D", which trains your own 3D model from segment labels; its run "takes about ten hours on an H100 with the tutorial segment" [VC-InkTutorial].

What the prize asks for [VC-Prizes]:

- The model sees one crop of the scan at a time, "at most 2.5 mm on each side", and no segmentation or mesh. A file with the scroll's center line is allowed.
- One set of weights and settings for every scroll.
- It is judged on the highest-z third of each of the 13 Grand Prize volumes, scanned at 8 to 9 µm. No data from those thirds may be used for training in any form, and neither may a model that was trained on them. The page names two exceptions, neither of which carries information about ink: the team's DINOVOL checkpoints, and the parts of one named dataset of surface geometry that lie outside those thirds.
- The bar is at least ten consecutive letters, on one line or across two, in at least five of these regions. Among the entries that reach it, the one that recovers the most readable text wins.
- Code, weights and training data must be public by the deadline. Non-commercial licenses are fine.

*stos* works on 2.4 µm data and "doesn't natively handle the 9µm distribution" of the prize scans. None of its six training scrolls is a Grand Prize scroll, so the team allows it "as a starting point or a teacher", for example to make labels for a 9 µm model [VC-Ink3DPrize].

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `uv sync` stops while building a C++ package, or CMake cannot find `Qt6Config.cmake` | system libraries missing | run `install_build_deps.sh minimal-build` first (Recipe 1) [Villa-2026-12-23] |
| Docker reports that the `:stable` image is unknown | the tag is gone | use a download from the releases page, or the older `:edge` image [VC-VC3DTutorial] |
| CUDA out of memory in training | patch or batch too large | smaller `batch_size` or `patch_size` [VC-InkTutorial] |
| Prediction looks washed out | label-smoothing range | rescale `(p - 0.25) / 0.5` [VC-InkTutorial] |
| No response from a 9 µm checkpoint | depth offset or orientation | `--layer-start`/`--layer-end`, `--direction both`, other seeds and steps [VC-InkTutorial] |
| Hugging Face rate limits | anonymous downloads | free account and `HF_TOKEN` or `hf auth login` [VC-InkTutorial] |
| `fit_spiral.py` does not accept `--dataset` | instructions from before the object store | `--inputs` and `--object-store` (Recipe 8) [VC-SpiralTutorial] |
| Spiral fit refuses to start and lists missing inputs | a loss is on whose input the manifest does not name | name the input, or switch that input off [VC-SpiralTutorial] |
| Spiral fit runs out of GPU memory | torch 2.13 or later, or z range too large | pin torch below 2.13; fit about 1,000 slices first [VC-SpiralTutorial] |
| Validation accuracy stalls while loss drops | overfitting to labels | more segments, held-out validation regions [VC-InkTutorial] |
