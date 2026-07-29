# YOLO All Labeled Continue Fine-Tune Result 20260727

## Summary

Continued fine-tuning from the all-labeled bright 4K checkpoint for 10 more
epochs. The best checkpoint moved only slightly, but validation improved over
the previous all-labeled run while keeping recall at `0.75`.

- Best checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`
- Last checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/last.pt`
- Dataset:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/data.yaml`
- Training image size: `imgsz=1536`
- Batch: `2`
- Optimizer: `AdamW`
- Learning rate: `lr0=0.00005`, `lrf=0.1`
- Warmup disabled: `warmup_epochs=0`, `warmup_bias_lr=0`
- Heavy augmentation disabled: mosaic, mixup, copy-paste, auto-augment, HSV,
  geometric transforms, flips, and erasing set to off/zero.

## Starting Checkpoint

Previous all-labeled checkpoint:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/best.pt`

Previous validation readout:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.6490 | 0.7400 | 0.6700 | 0.2944 |

## Warmup Probe

An initial continuation probe with the Ultralytics default warmup was stopped
after it clearly moved in the wrong direction:

- Probe run:
  `continue_10epoch_imgsz1536_batch2_lr5e5_noaug`
- First completed epoch: `P=0.5508`, `R=0.6008`, `mAP50=0.5363`,
  `mAP50-95=0.1600`
- Action: interrupted and not used for model selection.

The official run disabled warmup to preserve the low-learning-rate continuation
behavior.

## Epoch Metrics

Official run:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug`

| epoch | precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0.64808 | 0.73000 | 0.65876 | 0.28728 |
| 2 | 0.64181 | 0.73000 | 0.68592 | 0.30515 |
| 3 | 0.66038 | 0.73889 | 0.68162 | 0.30136 |
| 4 | 0.65358 | 0.74000 | 0.70074 | 0.30320 |
| 5 | 0.64439 | 0.75000 | 0.70099 | 0.30393 |
| 6 | 0.64631 | 0.75000 | 0.69317 | 0.30524 |
| 7 | 0.64457 | 0.74357 | 0.70184 | 0.30313 |
| 8 | 0.64091 | 0.73179 | 0.69988 | 0.30034 |
| 9 | 0.64509 | 0.74000 | 0.69940 | 0.30243 |
| 10 | 0.64731 | 0.74000 | 0.69853 | 0.30366 |

Best CSV epoch by `mAP50-95` was epoch 6:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.64631 | 0.75000 | 0.69317 | 0.30524 |

Final validation of `best.pt` reported:

| precision | recall | mAP50 | mAP50-95 |
| ---: | ---: | ---: | ---: |
| 0.64648 | 0.75000 | 0.69293 | 0.30523 |

## Video Readouts

Video:

`/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2.mkv`

Readout command shape:

`uv run scripts/yolo.py detect-video ... --tile --cuda --device 0`

The detector used tiled inference with the script default tile `imgsz=1280`.
Output videos remain 4K.

| conf | output | frames | resolution | fps | avg detections/frame | elapsed |
| ---: | --- | ---: | --- | ---: | ---: | ---: |
| 0.20 | `/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2_all_labeled_continue_finetune_conf020_yolo_boxes.mp4` | 469 | 3840x2160 | 30 | 0.284 | 47.01s |
| 0.10 | `/home/cr/Desktop/recording/亮场/20260723_132443/20260723_132443_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4` | 469 | 3840x2160 | 30 | 0.422 | 46.41s |

Previous all-labeled readouts on the same video:

| conf | previous avg detections/frame | continued avg detections/frame | delta |
| ---: | ---: | ---: | ---: |
| 0.20 | 0.313 | 0.284 | -0.029 |
| 0.10 | 0.437 | 0.422 | -0.015 |

Spot check: extracted the conf `0.10` video around 8s and verified the output
frame stayed 4K with a visible detection box.

## Interpretation

This continuation is a small validation improvement, not a large model jump.
The negative-heavy dataset made the detector more conservative on the same
video: average detections/frame dropped slightly at both confidence thresholds.
That is expected when many empty frames are included, because the model learns
that ball-like highlights and background marks are usually negatives.

Use this checkpoint for side-by-side review, but do not blindly promote it until
the output videos are checked for missed true balls. If the catch pipeline needs
maximum recall, keep using lower confidence such as `conf=0.10`, add more
positive ball frames, or try a positive-biased sampling/weighting run rather
than adding more empty negatives.
