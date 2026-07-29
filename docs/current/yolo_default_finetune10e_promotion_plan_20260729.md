# YOLO Default Fine-Tune 10e Promotion Plan

Date: 2026-07-29

## Goal

Promote the all-labeled bright-data checkpoint that was fine-tuned for 10
epochs and then continued for 10 low-learning-rate epochs without warmup to the
default runtime model package.

## Source

```text
tools/yolo/workspace/runs/
finetune_all_labeled_bright_continue_20260727/
continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/
weights/best.pt
```

This is preferred over the `132519/cam1`-only 10-epoch checkpoint because it
uses all current labels and 1,188 empty negative images.

## Compatibility

- Architecture and parameter count match the current packaged model.
- Training `imgsz=1536` matches runtime full-frame/search inference.
- Runtime ROI inference remains `1024x576 @ imgsz=960`; it is supported by the
  same Ultralytics detector, although ROI false-lock behavior remains a
  runtime risk.
- Class id remains `0` (`tennis_ball`).

## Changes

- Rebuild `artifacts/models/tennis_ball_yolo` with the selected `best.pt`.
- Update package metadata, hashes, byte sizes, evaluation files, and manifest.
- Keep runtime paths unchanged so all existing launch commands use the
  promoted checkpoint automatically.

## Verification

- Verify the generated model package.
- Load the promoted checkpoint with Ultralytics and inspect architecture and
  training metadata.
- Run inference on a repository sample image at runtime search and ROI sizes.
- Run YOLO package/runtime tests and vision runtime tests.
