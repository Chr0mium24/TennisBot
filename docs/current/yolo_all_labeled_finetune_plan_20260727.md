# YOLO All Labeled Fine-Tune Plan 20260727

## Goal

Rebuild a YOLO training dataset from all currently existing labels in
`/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727` and run a fresh
fine-tune with the now larger negative sample pool.

## Source

- Images root:
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images`
- Labels root:
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/labels`
- Seed model:
  `/home/cr/Codes/TennisBot/artifacts/models/tennis_ball_yolo/model.pt`

Use the main repo model as the seed. Do not continue from the earlier
`20260723_132519/cam1`-only checkpoint or the targeted `neg10` checkpoint.

## Current Label Inventory

| item | count |
| --- | ---: |
| total images in extracted dataset | 22500 |
| existing label files | 1704 |
| labels with matching image | 1704 |
| positive label files | 516 |
| empty negative label files | 1188 |
| total boxes | 516 |
| invalid label lines | 0 |

Only images with existing label files are included. Empty `.txt` labels are used
as negative samples. Images without labels are excluded.

## Dataset

- Create a temporary self-contained YOLO dataset under:
  `tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727`
- Symlink images into `images/train` and `images/val`.
- Copy labels into `labels/train` and `labels/val`.
- Split deterministically within each `(session, camera, positive/empty)` group:
  validation when group ordinal `index % 5 == 4`.

This keeps the validation split close to the training distribution while
retaining both positive and empty samples in validation.

## Training

- Baseline validation: current seed model on the new validation split.
- Fine-tune: 10 epochs from the seed model.
- CUDA device: `0`
- `imgsz=1536`
- Batch: `2`
- Workers: `0`
- Seed: `42`
- Heavy augmentation disabled for this readout:
  `mosaic=0`, `mixup=0`, `copy_paste=0`, `auto_augment=None`, HSV/geometric
  transforms, flips, and erasing set to `0`.

## Evaluation

- Record baseline and fine-tuned validation precision/recall/mAP metrics.
- Export `20260723_132443` cam2/video2 at `conf=0.2` with the new checkpoint.
- Compare against the previous cam2/video2 `conf=0.2` runs:
  - 10-epoch `132519/cam1` checkpoint: `3.418` detections/frame.
  - Targeted `neg10` checkpoint: `2.725` detections/frame, but with worse
    validation metrics.
