# YOLO All Labeled Continue Fine-Tune Plan 20260727

## Goal

Continue training from the all-labeled fine-tune checkpoint to see whether the
new negative-heavy dataset can still improve validation metrics without making
the detector too conservative.

## Starting Point

- Base run:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug`
- Starting checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/best.pt`
- Starting validation metrics:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.6490 | 0.7400 | 0.6700 | 0.2944 |

## Dataset

Use the exact same dataset and split as the all-labeled run:

- Data yaml:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/data.yaml`
- Train: 1382 images, 416 positive images, 966 empty negatives.
- Val: 322 images, 100 positive images, 222 empty negatives.

No relabeling or split changes in this experiment.

## Training

- Run root:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727`
- Epochs: 10 additional epochs from the previous `best.pt`.
- `imgsz=1536`
- Batch: `2`
- Workers: `0`
- CUDA device: `0`
- Optimizer: `AdamW`
- Learning rate: `lr0=0.00005`, `lrf=0.1`
- Warmup disabled: `warmup_epochs=0`, `warmup_bias_lr=0`.
- AMP: disabled.
- Heavy augmentation remains disabled:
  `mosaic=0`, `mixup=0`, `copy_paste=0`, `auto_augment=None`, HSV/geometric
  transforms, flips, and erasing set to `0`.

This is intentionally a low-learning-rate continuation rather than a full
restart, because the previous run was already close to plateau by epoch 10. The
default Ultralytics warmup is disabled for the official readout because a short
probe with default warmup dropped first-epoch validation to `mAP50-95=0.1600`,
which contradicted the low-learning-rate continuation goal.

## Evaluation

- Compare validation metrics against the previous all-labeled `best.pt`.
- Generate `20260723_132443` cam2/video2 readouts at both `conf=0.20` and
  `conf=0.10` using the new continuation checkpoint.
- Compare same-video average detections/frame against the previous all-labeled
  readouts:
  - `conf=0.20`: `0.313` detections/frame.
  - `conf=0.10`: `0.437` detections/frame.
