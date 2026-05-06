# Stereo Calibration Workflow

## Overview

This document covers the real-board stereo workflow after confirming that the device can capture both cameras locally from `/dev/video22` and `/dev/video31`.

The shortest path is:

1. Generate and print a ChArUco board
2. Record synchronized left/right video on the board itself
3. Extract paired frames from the recorded videos
4. Run stereo calibration
5. Run the stereo pipeline with the generated calibration JSON

## 1. Generate A Printable ChArUco Board

```bash
uv run python scripts/generate_charuco_board.py \
  --output data/calibration/charuco_board.png
```

Defaults are aligned with `scripts/calibrate_stereo_charuco.py`:

- `squares_x=7`
- `squares_y=5`
- `dictionary=DICT_4X4_50`
- `square_length=0.04m`
- `marker_length=0.03m`

After printing, mount the paper on a flat rigid surface. Avoid using soft paper directly by hand.

## 2. Record Stereo Video On The Board

If the current hardware still exports only one UVC stream over USB, do not record from the PC side. Record directly on the board:

```bash
bash scripts/record_board_stereo.sh /data/stereo/session_001
```

Override devices or capture parameters when needed:

```bash
LEFT_DEVICE=/dev/video22 \
RIGHT_DEVICE=/dev/video31 \
WIDTH=3840 HEIGHT=2160 FPS=30 DURATION=10 \
bash scripts/record_board_stereo.sh /data/stereo/session_001
```

Outputs:

- `left.mp4`
- `right.mp4`
- `session_meta.json`
- `left_gst.log`
- `right_gst.log`

## 3. Capture Good Calibration Footage

When recording the ChArUco board, move it through different poses:

- center, left, right, top, bottom of the frame
- near and far distances
- slight rotations around pitch, yaw, and roll
- partial views are acceptable, but keep enough corners visible

Practical guidance:

- collect at least 20 to 40 good paired views
- avoid motion blur
- avoid severe reflections
- keep the board flat
- do not keep all samples at one distance or one angle

## 4. Extract Paired Frames

```bash
uv run python scripts/extract_stereo_pairs.py \
  --left-video data/recordings/board_test_001/left.mp4 \
  --right-video data/recordings/board_test_001/right.mp4 \
  --output-dir data/calibration/board_charuco_pairs \
  --every-n 15 \
  --max-pairs 40
```

This produces:

- `data/calibration/board_charuco_pairs/left/`
- `data/calibration/board_charuco_pairs/right/`

## 5. Run Stereo Calibration

```bash
uv run python scripts/calibrate_stereo_charuco.py \
  --left-dir data/calibration/board_charuco_pairs/left \
  --right-dir data/calibration/board_charuco_pairs/right \
  --output data/calibration/board_stereo_charuco.json
```

The script prints:

- detected corners per pair
- valid pair count
- left mono reprojection error
- right mono reprojection error
- stereo reprojection error
- estimated baseline length

## 6. Run The Stereo Pipeline

Use the real-board experiment template:

```bash
uv run python scripts/run_stereo_pipeline.py \
  --config configs/experiments/stereo_board_test.yaml
```

The template expects:

- `data/recordings/board_test_001/left.mp4`
- `data/recordings/board_test_001/right.mp4`
- `data/calibration/board_stereo_charuco.json`

If your files live elsewhere, update the config paths first.

## Notes

- Board-side capture is required only because the current USB gadget setup exports one camera stream at a time.
- Stereo calibration for real footage should use a real calibration file from the physical camera pair. Do not reuse the synthetic calibration JSON for real recordings.
