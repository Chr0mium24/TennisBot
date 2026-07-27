# YOLO Detect Video Active Y Band Plan 20260727

## Goal

Add a `detect-video` option that keeps the full horizontal field of view but
skips inference in the top and bottom margins. The immediate target is:

- Horizontal: full width.
- Vertical: detect only the middle 60%.
- Top 20% and bottom 20%: no detection.

This is intended for 4K tennis-ball review where distant balls are usually in
the playable middle band and surrounding high/low regions can be ignored.

## Implementation

Add `--active-y-margin-ratio` to `detect-video`.

- Default: `0.0`, preserving existing behavior.
- Example: `--active-y-margin-ratio 0.2`.
- Valid range: `[0, 0.5)`.
- For 3840x2160 and `0.2`, inference uses rows `432..1728`.
- The frame is cropped only for inference.
- Detection boxes are offset back to original 4K coordinates before drawing.
- Output video resolution and fps stay unchanged.

This applies to both full-frame and tiled inference, because the active band is
cropped before passing the frame to `YoloDetector`.

## Validation

- Add package/runtime tests for dry-run output and y-bound/offset helpers.
- Run targeted pytest:
  `uv run --project tools/yolo pytest tools/yolo/tests/test_package_runtime.py -q`
- Run a real sparse-video probe:
  `20260723_132045_video2.mkv`
  with `--tile --tile-width 1024 --tile-height 576 --tile-overlap 0
  --active-y-margin-ratio 0.2 --conf 0.1`.
