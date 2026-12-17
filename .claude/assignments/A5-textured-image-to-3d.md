# A5: Textured image-to-3D (run on Opus)

Read `remaining-tasks.md` in this folder first; its rules apply. Then read `../memory/MEMORY.md` and `../memory/current-state.md`.

## Objective

Image-to-3D output with UVs, materials and texture, visible in the app viewer.

## Decided

- GPU service: **Kaggle (free)**, chosen by the user on 2026-12-17. Do not use fal.ai or other paid services.

## Context, checked 2026-12-17

- Shape-only image-to-3D exists: `python/studio_agent/kaggle_backend.py`, notebook source in `python/kaggle/hunyuan3d_shape/`,
  private kernel `robinlab/hunyuan3d-shape`. Output so far has 0 UV layers, 0 materials, 0 images (774,744 polygons).
- Kaggle auth works. `KAGGLE_API_TOKEN` holds a legacy 32-hex key, which the CLI accepts only as `KAGGLE_KEY`
  (the mapping is in `kaggle_backend.py`). Running the raw CLI without that mapping prints "Authentication required";
  that does not mean the key is bad. Never print the key.
- Listing own kernels with the mapped key succeeded; `robinlab/hunyuan3d-shape` last ran 2026-12-17 13:34 UTC.
- Hunyuan3D-2 README: about 16 GB VRAM for shape + texture. Verify it fits the GPU Kaggle gives, and check the model licence.
- The live viewer draws `scene.json` with base colours only, so showing a texture needs exporter and viewer work too.
- Mesh reduction already exists (A3); decimating before texturing may help.

## Constraints

- The app asks for consent before uploading an image; keep that. Ask the user before uploading any of their images yourself.
- Kaggle GPU time has a weekly quota; keep real runs few.
- Keep the shape-only path working.

## Dependencies

A3 (done). No other session should edit `python/` or `src/` while this runs.

## Deliverables and completion criteria

- Code and tests; Python suite passes (baseline 116 OK), ctest passes (baseline 4/4).
- One real Kaggle run yields a model that Blender reports as having UVs, a material and a texture image.
- That model is shown textured in the app viewer.
- Final report: changed files, real results, anything unverified, and the update for `current-state.md`.
