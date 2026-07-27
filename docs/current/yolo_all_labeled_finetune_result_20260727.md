# YOLO All Labeled Fine-Tune Result 20260727

## Summary

Fresh fine-tune completed from the current production seed model using every
currently existing label in the bright 4K all-frame extraction. Empty label files
were included as negative samples.

## Dataset

- Source root:
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727`
- Run root:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727`
- Data yaml:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/data.yaml`
- Split rule:
  within each `(domain, session, camera, positive/empty)` sorted group, validation
  when ordinal `index % 5 == 4`.

| split | images | positive images | empty negatives | boxes |
| --- | ---: | ---: | ---: | ---: |
| train | 1382 | 416 | 966 | 416 |
| val | 322 | 100 | 222 | 100 |
| total | 1704 | 516 | 1188 | 516 |

## Seed Baseline

Seed model:
`/home/cr/Codes/TennisBot/artifacts/models/tennis_ball_yolo/model.pt`

Validation on the new split at `imgsz=1536`, `batch=2`, CUDA device `0`:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.0443 | 0.1600 | 0.0085 | 0.0020 |

## Fine-Tune

- Seed model:
  `/home/cr/Codes/TennisBot/artifacts/models/tennis_ball_yolo/model.pt`
- Save dir:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug`
- Best checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/best.pt`
- Last checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/last.pt`
- Epochs: `10`
- Image size: `1536`
- Batch: `2`
- Optimizer: `AdamW`
- Learning rate: `lr0=0.0002`, `lrf=0.1`
- AMP: disabled
- Heavy augmentation: disabled (`mosaic`, `mixup`, `copy_paste`,
  `auto_augment`, HSV/geometric transforms, flips, and erasing set to zero/none).

Per-epoch validation metrics from `results.csv`:

| epoch | precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0.2615 | 0.3200 | 0.1431 | 0.0282 |
| 2 | 0.4788 | 0.6400 | 0.4199 | 0.1360 |
| 3 | 0.5329 | 0.6400 | 0.5023 | 0.2124 |
| 4 | 0.6010 | 0.6628 | 0.5636 | 0.2403 |
| 5 | 0.6157 | 0.6900 | 0.5794 | 0.2537 |
| 6 | 0.6362 | 0.7100 | 0.5960 | 0.2674 |
| 7 | 0.6629 | 0.7200 | 0.6248 | 0.2725 |
| 8 | 0.6544 | 0.7100 | 0.6506 | 0.2813 |
| 9 | 0.6577 | 0.7301 | 0.6629 | 0.2927 |
| 10 | 0.6467 | 0.7300 | 0.6691 | 0.2932 |

`best.pt` final validation pass:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.6490 | 0.7400 | 0.6700 | 0.2944 |

Best epoch by `mAP50-95` in `results.csv` was epoch 10.

## Video Readout

Test video:
`/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2.mkv`

### Confidence 0.20

Output video:
`/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2_all_labeled_finetune_conf020_yolo_boxes.mp4`

Inference config:

- Model: all-labeled fine-tune `best.pt`
- Confidence: `0.2`
- Tiled inference: enabled
- CUDA device: `0`

Output stats:

| item | value |
| --- | ---: |
| frames | 469 |
| detection runs | 469 |
| average detections/frame | 0.313 |
| elapsed seconds | 45.10 |
| output width | 3840 |
| output height | 2160 |
| output fps | 30 |
| output duration seconds | 15.634 |
| output size bytes | 77049047 |

Spot check frame at 8 seconds rendered correctly at 4K with detection overlay.
That frame still contains one visible low-confidence false positive, but the
overall box rate is much lower than the previous checkpoints on this same cam2
video.

### Confidence 0.10

Output video:
`/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2_all_labeled_finetune_conf010_yolo_boxes.mp4`

Inference config:

- Model: all-labeled fine-tune `best.pt`
- Confidence: `0.1`
- Tiled inference: enabled
- CUDA device: `0`

Output stats:

| item | value |
| --- | ---: |
| frames | 469 |
| detection runs | 469 |
| average detections/frame | 0.437 |
| elapsed seconds | 45.12 |
| output width | 3840 |
| output height | 2160 |
| output fps | 30 |
| output duration seconds | 15.634 |
| output size bytes | 77153756 |

Spot check frame at 8 seconds rendered correctly at 4K with detection overlay.
The sampled frame still showed one detection box. Lowering confidence from
`0.20` to `0.10` increased the same-video average box rate from `0.313` to
`0.437` detections/frame.

## Comparison

Previous same-video `conf=0.2` readouts:

| model | average detections/frame | note |
| --- | ---: | --- |
| `132519/cam1` 10-epoch checkpoint | 3.418 | higher false-positive box rate on cam2 |
| targeted `neg10` checkpoint | 2.725 | reduced boxes but worse validation metrics |
| all-labeled checkpoint from this run, `conf=0.20` | 0.313 | best validation and lowest same-video box rate so far |
| all-labeled checkpoint from this run, `conf=0.10` | 0.437 | slightly more permissive readout with still-low same-video box rate |

The new all-labeled fine-tune is the strongest readout so far for this dataset
state. It should still be reviewed on positive flight clips before replacing the
production model because the same-video cam2 output is now much more
conservative.
