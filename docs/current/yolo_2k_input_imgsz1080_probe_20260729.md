# YOLO 2K Input ImgSz1080 Probe 20260729

## Question

What happens if the input video is resized to `1920x1080` and YOLO is run with
`imgsz=1080`?

## Short Answer

It runs quickly, but on the sparse test clip it still produced no detections.
Ultralytics also rounded `imgsz=1080` up to `1088` because the model stride
requires a multiple of 32.

## Model

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

## Test Clip

Source:

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv`

Temporary 2K input:

`/tmp/tennisbot_20260723_132045_video2_1920x1080.mp4`

ffprobe:

- Resolution: `1920x1080`
- fps: `30`
- Frames: `133`
- Duration: `4.434s`

## Results

All rows used `conf=0.1`, CUDA device `0`, and no tiling.

| mode | input/output resolution | requested imgsz | effective imgsz | active y band | frames | avg detections/frame | elapsed | processing fps |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 2K full-frame | 1920x1080 -> 1920x1080 | 1080 | 1088 | full height | 133 | 0.000 | 3.93s | 33.84 |
| 2K middle-band full-frame | 1920x1080 -> 1920x1080 | 1080 | 1088 | middle 60% | 133 | 0.000 | 3.76s | 35.37 |

Outputs:

- `/tmp/tennisbot_20260723_132045_video2_1920x1080_full_imgsz1080_boxes.mp4`
- `/tmp/tennisbot_20260723_132045_video2_1920x1080_full_imgsz1080_mid60_boxes.mp4`

## Comparison

Previous reference on the same clip:

| mode | input/output resolution | imgsz | active y band | tile | avg detections/frame | processing fps |
| --- | --- | ---: | --- | --- | ---: | ---: |
| true 1K full-frame | 1024x576 -> 1024x576 | 1024 | full height | none | 0.000 | 45.24 |
| 2K full-frame | 1920x1080 -> 1920x1080 | 1088 effective | full height | none | 0.000 | 33.84 |
| 4K middle-band tiled | 3840x2160 -> 3840x2160 | 1024 | middle 60% | 1024x576 ov0 | 0.938 | 7.34 |

## Interpretation

The 2K path keeps more pixels than true 1K and remains much faster than 4K
tiled inference, but it still loses the ball on this sparse clip. The issue is
not only output/input resolution; it is whether the model sees the ball inside a
local crop.

For this clip, tile remains the key factor. The useful configuration is still:

```bash
--imgsz 1024 --tile --tile-width 1024 --tile-height 576 --tile-overlap 0 --active-y-margin-ratio 0.2
```

If realtime speed becomes the bottleneck, the next useful experiment is not
2K full-frame. It should be an ROI tracker or a narrower active band that keeps
local crops while reducing the number of tiles.
