# YOLO Default Fine-Tune 10e Promotion Result

Date: 2026-07-29

## Outcome

The default runtime model package now contains the all-labeled bright-data
checkpoint continued for 10 low-learning-rate epochs without warmup.

```text
artifacts/models/tennis_ball_yolo/model.pt
sha256: ef91cdce3c9688e64a9decfe36c1f829a4fbef98757e9f24dd162fdc7995fce2
bytes: 5500485
```

The hash exactly matches:

```text
tools/yolo/workspace/runs/
finetune_all_labeled_bright_continue_20260727/
continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/
weights/best.pt
```

All existing runtime commands use the promoted model automatically unless
`--model` overrides it.

## Suitability

- Training used all 1,704 labeled/empty images: 516 positive images and 1,188
  empty negatives.
- Training `imgsz=1536` matches runtime full-frame acquisition/search.
- The model loads and runs on the runtime `1024x576 @ imgsz=960` ROI path.
- Validation: precision `0.64648`, recall `0.75000`, mAP50 `0.69293`, and
  mAP50-95 `0.30523`.
- This is more representative of the current bright-camera environment than
  the old July 8 package or the `132519/cam1`-only 10-epoch checkpoint.

It is suitable as the current default, but promotion does not make false
stereo matches safe. Runtime stereo geometry, temporal tracking, and trajectory
gates remain required.

## Smoke Inference

Repository validation image:

```text
20260723_132519_cam1_frame_000196.jpg
3840x2160
```

CPU results:

| mode | input | imgsz | detections |
| --- | --- | ---: | ---: |
| full frame | 3840x2160 | 1536 | 2 |
| ground-truth-centered ROI | 1024x576 | 960 | 2 |

The ROI detections covered the labeled ball at confidence `0.3481` and
`0.0838`. The overlapping outputs reinforce that downstream filtering is still
necessary.

## Verification

```text
tennisbot-yolo package verify
verified

YOLO package/runtime tests: 32 passed
Vision Python tests: 17 passed
Vision runtime tests: 6 passed
```

The model package metadata, evaluation files, byte sizes, hashes, and manifest
were regenerated through the existing package tool.
