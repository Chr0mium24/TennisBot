# YOLO Hard Negative Fine-Tune 132443 Cam2 Neg10 Result 20260727

## Summary

The first 10 frames of `20260723_132443/cam2` were confirmed as no-ball frames
and used as hard negative samples in a temporary fine-tune dataset.

The targeted hard-negative run reduced `20260723_132443` cam2/video2 false
candidate density at `conf=0.2`, but it also reduced validation recall and mAP
on the unchanged `20260723_132519/cam1` validation split. Do not promote this
checkpoint as the main model.

## Dataset

Temporary dataset:

- `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_132519_cam1_plus_132443_cam2_neg10_20260727`

Construction:

- Base train split from:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_20260723_132519_cam1_20260727/train.txt`
- Base validation split unchanged from:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_20260723_132519_cam1_20260727/val.txt`
- Added hard negatives:
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images/bright/20260723_132443/cam2/20260723_132443_cam2_frame_000000.jpg`
  through `frame_000009.jpg`
- The hard negative labels were empty `.txt` files inside the temporary dataset.
  The source label directory was not modified.

| split item | count |
| --- | ---: |
| base train images | 245 |
| base train boxes | 217 |
| base train empty | 28 |
| added hard-negative train images | 10 |
| total train images | 255 |
| total train boxes | 217 |
| total train empty | 38 |
| validation images | 61 |
| validation boxes | 53 |
| validation empty | 8 |

## Training

Seed checkpoint:

- `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_20260723_132519_cam1_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/best.pt`

New checkpoint:

- `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_132519_cam1_plus_132443_cam2_neg10_20260727/train_5epoch_from_132519_10e_neg10_noaug/weights/best.pt`

Settings:

- Epochs: `5`
- CUDA device: `0`
- `imgsz=1536`
- Batch: `2`
- Workers: `0`
- `lr0=0.00005`
- Heavy augmentation disabled:
  `mosaic=0`, `mixup=0`, `copy_paste=0`, `auto_augment=None`, HSV/geometric
  transforms, flips, and erasing set to `0`.

## Validation Metrics

The validation split is unchanged from the earlier `20260723_132519/cam1`
fine-tune, so the numbers are directly comparable.

| run | precision | recall | mAP50 | mAP50-95 |
| --- | ---: | ---: | ---: | ---: |
| 10 epoch checkpoint before hard negatives | 0.5249 | 0.7170 | 0.5063 | 0.1750 |
| +10 cam2 hard negatives, 5 epoch best.pt | 0.4997 | 0.6226 | 0.4155 | 0.1407 |

The new hard-negative checkpoint reduces false candidates but hurts validation
recall and mAP. It is not suitable for promotion as-is.

## Cam2 Conf 0.2 Video Check

Input:

- `/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2.mkv`

Output:

- `/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2_finetune10e_neg10_conf020_yolo_boxes.mp4`

Output probe:

- Resolution: `3840x2160`
- FPS: `30/1`
- Frames: `469`
- Duration: `15.634s`
- Size: `75M`

Comparison at `conf=0.2`:

| model | avg detections/frame | t=8s sampled detections |
| --- | ---: | ---: |
| 10 epoch checkpoint before hard negatives | 3.418 | 6 |
| +10 cam2 hard negatives | 2.725 | 3 |

## Takeaways

- The first 10 no-ball cam2 frames are useful hard negatives; the direction is
  effective for reducing this session's false candidates.
- Ten negative frames are too few to stabilize the detector. The run suppressed
  some false candidates but also reduced recall on the unchanged validation set.
- The next better experiment should add a larger reviewed hard-negative pool,
  about 100-300 frames, and keep a separate holdout set from `132443/cam2` so
  the result does not overfit only the first frames.
- Consider training with a smaller LR or freezing part of the backbone if adding
  mostly negatives to an already sensitive checkpoint.
