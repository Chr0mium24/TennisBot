# YOLO Tile Detection Truth Check 20260729

## Question

Are the detections recovered by `1024x576` tiled inference on
`20260723_132045_video2` real tennis balls?

## Short Answer

No, not on this clip. The recovered detections are mostly a fixed background
false positive, not a moving ball.

## Configuration

Video:

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv`

Model:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

Detection config:

```bash
--conf 0.1 \
--imgsz 1024 \
--tile \
--tile-width 1024 \
--tile-height 576 \
--tile-overlap 0 \
--active-y-margin-ratio 0.2
```

## Result

Detection count summary:

- Frames: `130`
- Detections: `122`
- Detection center x range: `27.5..228.0`
- Detection center y range: `1058.7..1073.8`
- Confidence range: `0.106..0.628`

Coordinate buckets:

| center bucket | count |
| --- | ---: |
| `(220, 1060)` | 121 |
| `(20, 1080)` | 1 |

The top detections all repeatedly target the same fixed visual feature around
`x=228`, `y=1059`. A crop sheet was generated at:

`/tmp/tennisbot_132045_tile1024_mid60_detection_crops.jpg`

Manual review of that crop sheet shows a static background highlight/line
feature, not a moving tennis ball.

## Interpretation

The previous `0.938` detections/frame number for this clip is not evidence that
the model recovered the ball. It is mostly one stable false positive repeated
across frames.

Tiling still matters for real balls because it preserves local ball pixels:

- Full 4K frame to `imgsz=1024` compresses width by about `3.75x`.
- Full 2K frame to effective `imgsz=1088` compresses width by about `1.76x`.
- A `1024x576` tile at `imgsz=1024` keeps local horizontal scale close to
  original.

However, tiling also makes small background highlights easier for the model to
see. This clip needs hard-negative labeling or temporal/static filtering before
using average detections/frame as a recall proxy.

## Next Step

For video review, reject detections that remain nearly fixed at the same image
coordinate across many frames. A real ball in these clips should move; a stable
pixel-coordinate detection is likely a background false positive.
