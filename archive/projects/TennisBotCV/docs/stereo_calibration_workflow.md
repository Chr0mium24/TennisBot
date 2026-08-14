# Stereo Calibration Workflow

This is the retained calibration workflow for the YOLO stereo pipeline.

## 1. Generate A Printable ChArUco Board

```bash
uv run python scripts/calibration/generate_charuco_board.py \
  --output data/calibration/charuco_board.png
```

Default board parameters:

- `squares_x=7`
- `squares_y=5`
- `dictionary=DICT_4X4_50`
- `square_length=0.04m`
- `marker_length=0.03m`

Mount the printed board on a flat rigid surface.

## 2. Record Stereo Calibration Video

On the RK board:

```bash
bash board/scripts/record_board_stereo.sh /data/stereo/session_001
```

Override devices and capture parameters when needed:

```bash
LEFT_DEVICE=/dev/video22 \
RIGHT_DEVICE=/dev/video31 \
WIDTH=3840 HEIGHT=2160 FPS=30 DURATION=10 \
bash board/scripts/record_board_stereo.sh /data/stereo/session_001
```

Outputs:

- `left.mp4`
- `right.mp4`
- `session_meta.json`
- `left_gst.log`
- `right_gst.log`

## 3. Capture Good Calibration Footage

Move the board through varied poses:

- center, left, right, top, and bottom of frame
- near and far distances
- pitch, yaw, and roll variation
- enough visible ChArUco corners in each selected frame

Practical target: 20 to 40 good paired views.

## 4. Extract Paired Frames

```bash
uv run python scripts/calibration/extract_stereo_pairs.py \
  --left-video data/raw/stereo_sessions/session_001/left.mp4 \
  --right-video data/raw/stereo_sessions/session_001/right.mp4 \
  --output-dir data/calibration/session_001_charuco_pairs \
  --every-n 15 \
  --max-pairs 40
```

## 5. Review Pairs

```bash
uv run python scripts/calibration/review_charuco_pairs.py \
  --pairs-dir data/calibration/session_001_charuco_pairs
```

## 6. Run Stereo Calibration

```bash
uv run python scripts/calibration/calibrate_stereo_charuco.py \
  --left-dir data/calibration/session_001_charuco_pairs/left \
  --right-dir data/calibration/session_001_charuco_pairs/right \
  --output data/calibration/stereo_session_001.json
```

The script prints detected corners, valid pair count, left/right mono reprojection error, stereo reprojection error, and estimated baseline length.
It calibrates each camera first, undistorts the matched ChArUco image points with the mono calibration, then estimates the stereo extrinsics from those corrected points with fixed intrinsics.

## 7. Use The Calibration

Edit:

```text
yolo/configs/experiments/stereo_video_pair.yaml
```

Set:

- `input.left_path`
- `input.right_path`
- `stereo.calibration_path`
- `pipeline.detector.model_path`

Run:

```bash
uv run python scripts/pipeline/run_stereo_pipeline.py \
  --config yolo/configs/experiments/stereo_video_pair.yaml
```
