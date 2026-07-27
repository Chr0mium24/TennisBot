# YOLO Small Tile Receptive Field Probe 20260727

## Question

Can we make the detector see a smaller local area and accept misses in the
surrounding image?

## Answer

Without changing YOLO architecture, the practical control is tile size:

- Smaller tiles make each YOLO inference see a smaller crop.
- The ball occupies more model-input pixels, which can improve recall for tiny
  distant balls.
- More tiles are needed to cover 4K frames, so processing is slower.
- Setting overlap to `0` accepts possible misses near tile borders and avoids
  extra duplicated border work.

The current `detect-video` tool always covers the full frame when `--tile` is
used. To truly ignore surrounding regions, a separate ROI/active-region option
would be needed.

## Test Video

Sparse-detection sample:

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv`

- Frames: `130`
- Source/output fps: `30`
- Source/output resolution: `3840x2160`

## Model

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

## Results

All rows used `conf=0.1`, CUDA device `0`, and preserved 4K output.

| mode | tile size | overlap | imgsz | avg detections/frame | elapsed | processing fps |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| full-frame, no tile | n/a | n/a | 1280 | 0.000 | 10.35s | 12.56 |
| full-frame, no tile | n/a | n/a | 1536 | 0.000 | 10.40s | 12.50 |
| default tile | 2048x1216 | 160 | 1280 | 0.023 | 14.09s | 9.23 |
| smaller tile | 1536x864 | 0 | 1280 | 0.062 | 20.11s | 6.46 |
| smaller tile | 1024x576 | 0 | 1280 | 0.331 | 27.72s | 4.69 |

Outputs:

- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_notile_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_notile_imgsz1536_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_tile1536x864_ov0_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_tile1024x576_ov0_yolo_boxes.mp4`

## Interpretation

The smaller tile test supports the idea: reducing the local crop from
`2048x1216` to `1024x576` increased detections/frame on this sparse clip from
`0.023` to `0.331`. The cost was lower processing speed, from about `9.2 fps`
to `4.7 fps`.

For offline review/export, `1024x576 overlap=0` is worth testing on more clips.
For realtime, it is probably too slow unless paired with ROI tracking or a
limited active region.
