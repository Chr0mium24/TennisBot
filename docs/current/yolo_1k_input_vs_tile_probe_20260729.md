# YOLO 1K Input vs Tile Probe 20260729

## Question

Can we use a 1K input image and run inference at the original 1K size instead
of tiled 4K inference? Is tile the key factor?

## Short Answer

1K input can run, but on the sparse test clip it produced no detections. Tile is
the important factor because it preserves local ball size before YOLO resizing.

## Model

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

## Test Clip

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv`

This is the short sparse-detection clip used in the previous tile experiments.

## Results

| mode | source/output resolution | YOLO imgsz | active y band | tile | frames | avg detections/frame | elapsed | processing fps |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| 4K full-frame inference | 3840x2160 -> 3840x2160 | 1024 | full height | none | 130 | 0.000 | 11.06s | 11.75 |
| 4K middle-band full-frame inference | 3840x2160 -> 3840x2160 | 1024 | middle 60% | none | 130 | 0.000 | 11.06s | 11.75 |
| true 1K input, original-size inference | 1024x576 -> 1024x576 | 1024 | full height | none | 133 | 0.000 | 2.94s | 45.24 |
| 4K output, middle-band tiled inference | 3840x2160 -> 3840x2160 | 1024 | middle 60% | 1024x576 ov0 | 130 | 0.938 | 17.72s | 7.34 |

## Outputs

- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_full_imgsz1024_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_full_imgsz1024_mid60_yolo_boxes.mp4`
- `/tmp/tennisbot_20260723_132045_video2_1024w_full_imgsz1024_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_imgsz1024_tile1024x576_ov0_mid60_yolo_boxes.mp4`

## Interpretation

The 1K input path is computationally cheap, but it loses the ball. Running YOLO
at `imgsz=1024` on a whole frame is effectively asking the model to detect a
tiny distant ball after the entire scene has been compressed into a 1K-wide
image.

Tiling is the key lever here. A `1024x576` tile keeps the same 1K model input
size, but the model sees a local crop rather than the whole court. The tennis
ball occupies more input pixels, so recall improves even though processing is
slower.

For this class of clips, prefer:

```bash
--imgsz 1024 --tile --tile-width 1024 --tile-height 576 --tile-overlap 0 --active-y-margin-ratio 0.2
```

instead of a true 1K full-frame input.
