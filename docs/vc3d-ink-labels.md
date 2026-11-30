# Paint ink labels in VC3D

This guide is for the **experimental ink-label branch**, `ChaseHendrick/villa` at `e3e13cc73c3882ce9e35398a9622ccd33140f646`. It describes the controls in that commit's [ink-label documentation](https://github.com/ChaseHendrick/villa/blob/e3e13cc73c3882ce9e35398a9622ccd33140f646/volume-cartographer/docs/ink_labels.md), checked 8 November 2026. A stock VC3D release or a different branch may not have them. The historical application was built on Apple Silicon and its ink-label regression tests passed. Automated actions in the real Qt offscreen app verified brush painting, undo/redo, erasing and saved masks reopening. This does not establish native mouse or macOS shortcut behavior.

## Compatibility with current villa

Checked 8 November 2026: villa main at [`2144fdd3`](https://github.com/ScrollPrize/villa/commit/2144fdd3f32133136159738a9a4d1c843374648a) and the 4 November `stable` release at [`f7756c75`](https://github.com/ScrollPrize/villa/commit/f7756c758c450880389ca0e48acc0d3a95b43099) do not contain this ink-label implementation. Updating to those versions will not add the Ink labels panel.

The annotation patch does not apply unchanged to that main revision. The [object-store hub rework](https://github.com/ScrollPrize/villa/pull/2462) changed shared window and overlay integration, and the branch still uses TIFF helpers removed from current main. A port needs build and save/reopen validation, including canvas alignment and hosted-store behavior. The newer [link_objects request](https://github.com/ScrollPrize/villa/pull/2479) adds object linking; it is not an ink-painting feature. Keep this tutorial tied to the pinned experimental build until that port is verified.

## Get the right application

You need the VC3D desktop application built with the ink-label changes. Installing the [headless agent package](tools/vc3d-agent.md) does not add these controls to an existing desktop app. Likewise, listing published labels with [labels](tools/labels.md) does not open or edit them.

For a packaged application, check the release's source revision before downloading it. Choose the package for your operating system and processor; a Linux AppImage is not a macOS app. On Apple Silicon, the [pinned macOS installation instructions](https://github.com/ChaseHendrick/villa/blob/e3e13cc73c3882ce9e35398a9622ccd33140f646/volume-cartographer/README.md#macos) describe the arm64 app bundle. A package being recent is not evidence that it includes the experimental label tools.

For a source build, use a separate checkout and build directory for the exact revision you intend to run. Follow its own [build helper](https://github.com/ChaseHendrick/villa/blob/e3e13cc73c3882ce9e35398a9622ccd33140f646/volume-cartographer/scripts/build_macos.sh): on macOS, `--install-deps` installs native Homebrew dependencies; without it, the helper reports missing packages. `--build-dir` selects a separate build directory and `--jobs` limits parallel compilation. Installing Python packages alone does not provide the Qt development SDK or the other C++ dependencies.

After launching, check **View > Ink Detection** for an **Ink labels** section. If it is absent, first check which executable and revision you launched. Changing brush shortcuts or reinstalling a Python wrapper will not add a missing feature to that executable.

## First session: make a small edit you can undo

Use public PHerc0139, segment `20260317000000-w035_2026031718` (w035), volume `20250728140407`, at 9.362 um. Select it through the Open Data Catalog and use the main segment workspace's flattened view. Data: Vesuvius Challenge, CC BY-NC 4.0. Published ink-label locations are listed by [labels](tools/labels.md); listing them does not import them into VC3D.

1. **Enter label mode.** Turn segmentation editing off, open **Ink labels**, and press **I** or choose **View > Ink label mode**. The status bar should show the label class, tool and radius. For a CT-only exercise, keep the ink prediction hidden.
2. **Paint a small ink stroke.** Select **W** for ink and the brush tool. Adjust the radius with **Ctrl+Mouse Wheel**, then left-drag a short practice stroke. Right-drag pans and the wheel zooms. **L** cycles brush, polygon and fill; check the displayed tool rather than assuming one press chooses the brush.
3. **Undo and redo.** Press **Ctrl+Z**, then **Ctrl+Shift+Z**. The stroke should disappear and return. These operations belong to label history, separate from segmentation history.
4. **Mark background deliberately.** Select **F** and paint a small background area. Unpainted means unknown, not background. With **Background keeps ink** checked, background painting preserves existing ink. Check that setting if you intend to replace mistaken ink with background.
5. **Correct or inspect.** **Z** toggles the eraser: it returns ink/background to unknown and clears validation. Use **F**, not the eraser, to mark background. **H** hides or shows labels without changing their values; **Space** controls the prediction underneath.
6. **Save and reopen.** In label mode, press **Ctrl+S** and wait for saving to finish. Read the output folder shown in the dock. After saving, switch away and return to the segment; check that the labels reopen at the same place. Switching segments ends undo history, even though unsaved labels are checkpointed.

Treat practice strokes as disposable edits. Do not infer new text from CT texture. Shortcut spelling follows the branch documentation; this guide does not establish macOS shortcut parity. Use the dock controls when a shortcut differs.

## Validation, imports and versions

**V** paints validation, an independent bit that may overlap ink or background. Select Polygon, click vertices and press **Enter** to fill; **Backspace** removes a vertex and **Esc** cancels. Validation is shown yellow, ink red and supervised background blue. Set validation regions according to your labeling plan.

In **Versions and import**, **Import...** reads an existing label image. It must match the segment's canvas. The branch offers nearest-neighbor resampling for scale 0.5 or 0.25 renders; it refuses an unrelated or rotated size. Do not force a differently oriented image into place. An import is one undo step.

**Save as new version** writes ink, supervision and validation together, including an empty validation mask when necessary. Use the version selector to return to a previous saved revision. This protects previous files; it does not carry undo history across segment switches.

## Know what you saved

| File ending | What it represents |
| --- | --- |
| `_inklabels.tif` | Ink pixels |
| `_supervision_mask.tif` | Pixels explicitly labeled ink or background |
| `_validation_mask.tif` | Validation region, when used |
| `_inklabels.json` | Canvas, geometry and file metadata |

A local project's label folder is `ink_labels/<segment folder name>/`. Catalog projects use VC3D's application-data location instead; use the folder displayed in the dock. Autosaves are recovery checkpoints, not the saved trainer TIFFs.

The TIFFs use uint8 values 0 and 255 and the canvas of `vc_render_tifxyz --scale 1`. Before training, convert them with `vesuvius.ink_detection.preprocessing.create_label_zarrs`, provide an aligned surface volume and validate the segment layout. **Copy dataset entry** copies configuration; it does not create the surface volume. Native 3D training also needs the segment geometry. Follow the [pinned training handoff](https://github.com/ChaseHendrick/villa/blob/e3e13cc73c3882ce9e35398a9622ccd33140f646/volume-cartographer/docs/ink_labels.md#versions-and-training) for commands and layout rather than guessing from the TIFF names.

## Troubleshooting

| What you see | What to do next |
| --- | --- |
| CMake cannot find `Qt6Config.cmake` | Install the native Qt development package for the build, or point `Qt6_DIR` at an existing development SDK. A runtime-only app bundle or Python package is not that SDK. |
| No Ink labels section | Verify the launched app's revision includes the ink-label changes. |
| Label mode refuses to start | Select a segment in the main workspace and turn segmentation editing off. |
| Background leaves ink unchanged | Check **Background keeps ink**. |
| Labels disappear after H | Press H again; visibility is separate from label values. |
| Labels are read-only | Another VC3D instance may own the store. Check the holder shown in the dock; do not delete its lock while it is editing. |
| Labels lock after a grid or scale change | Read the two canvas sizes. Transfer labels with the documented transfer tool or start empty labels in a new version; do not overwrite the old files to hide the mismatch. |
| Recovery is offered | Review the checkpoint, restore the intended work and save explicitly. |
| `doctor` passes, but painting still fails | [doctor](tools/doctor.md) checks workflow prerequisites, not the app revision, label controls or a save/reopen cycle. |

No application screenshots are embedded here. A useful recording must show the actual branch's window, the selected public input, painting, correction and a successful save/reopen. A data-layer animation alone cannot establish those actions.
