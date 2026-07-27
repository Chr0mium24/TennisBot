# YOLO Detect Video Active Y Band Result 20260727

## Summary

Implemented `detect-video --active-y-margin-ratio`. It crops the input frame for
inference while preserving original output video geometry. With
`--active-y-margin-ratio 0.2`, detection runs only on the middle 60% of the
frame height and ignores the top/bottom 20%.

## Code Changes

- `tools/yolo/src/tennisbot_yolo/detect_video.py`
  - Added CLI flag `--active-y-margin-ratio`.
  - Validates the value is in `[0, 0.5)`.
  - Computes active y bounds once from the source frame height.
  - Crops frames to the active y band before YOLO inference.
  - Offsets detection boxes back to original frame coordinates before drawing.
- `tools/yolo/tests/test_package_runtime.py`
  - Added dry-run coverage for the new CLI option.
  - Added helper coverage for `active_y_bounds` and `offset_detections`.

## Usage

For the requested behavior on 4K video:

```bash
uv run scripts/yolo.py detect-video <input.mkv> \
  --model /home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt \
  --conf 0.1 \
  --tile \
  --tile-width 1024 \
  --tile-height 576 \
  --tile-overlap 0 \
  --active-y-margin-ratio 0.2 \
  --cuda \
  --device 0 \
  --overwrite \
  --output <output.mp4>
```

For 3840x2160 frames, `--active-y-margin-ratio 0.2` means:

- ignored top rows: `0..431`
- active detection rows: `432..1727`
- ignored bottom rows: `1728..2159`
- horizontal range: full `0..3839`

## Sparse Clip Probe

Video:

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv`

Model:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

| mode | active y margin | tile | avg detections/frame | elapsed | processing fps |
| --- | ---: | --- | ---: | ---: | ---: |
| full-frame, no tile | 0.0 | n/a | 0.000 | 10.35s | 12.56 |
| default tile | 0.0 | 2048x1216 ov160 | 0.023 | 14.09s | 9.23 |
| small tile | 0.0 | 1024x576 ov0 | 0.331 | 27.72s | 4.69 |
| active middle band + small tile | 0.2 | 1024x576 ov0 | 0.915 | 22.79s | 5.70 |

Output:

`/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_tile1024x576_ov0_mid60_yolo_boxes.mp4`

ffprobe:

- Resolution: `3840x2160`
- fps: `30`
- Frames: `130`
- Duration: `4.334s`

## Tests

Targeted pytest passed:

```text
uv run --project tools/yolo pytest tools/yolo/tests/test_package_runtime.py -q
23 passed in 7.09s
```

## Interpretation

The active middle-band crop is useful for offline review/export. On the sparse
clip it increased detections/frame while also being faster than full-height
`1024x576` tiling because fewer vertical tiles are processed.

This still does not change the YOLO architecture. It reduces the inference
context by cropping the frame before detection, which is the pragmatic way to
get a smaller effective field of view while accepting misses in the ignored
top/bottom regions.
