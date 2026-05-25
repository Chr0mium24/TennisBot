# TennisBotCV

TennisBotCV is focused on one practical path:

```text
YOLO tennis-ball detection -> stereo pairing -> triangulation -> 3D trajectory prediction
```

DA3-related models and reports have been removed. Historical run outputs and local capture data live outside the tracked source tree under ignored folders.

## Layout

```text
src/                         core Python package
scripts/                     stereo, calibration, data, eval, and hardware CLIs
configs/                     experiment configs
docs/                        workflow notes
data/raw/                    local recordings and packages, ignored by Git
models/                      local model weights, ignored by Git
runs/                        local pipeline/eval outputs, ignored by Git
hardware/                    board and camera helper files
third_party/                 external project checkouts, ignored by Git
yolo/                        self-contained YOLO dataset and training workspace
```

## YOLO Dataset Tools

The `yolo/` folder keeps the labeling, packaging, training, and brightness/contrast augmentation workflow together.

Package the first 700 labeled `cam1` samples:

```bash
uv run python yolo/scripts/make_yolo_zip.py --camera cam1 --limit 700
```

Generate brightness/contrast augmented data without modifying the original dataset:

```bash
uv run python yolo/scripts/augment_brightness_contrast.py
```

Train on a CUDA machine:

```bash
./yolo/scripts/train_cu128.sh --allow-fewer
```

## Stereo Calibration

Generate a ChArUco board:

```bash
uv run python scripts/calibration/generate_charuco_board.py \
  --output data/calibration/charuco_board.png
```

Extract paired calibration frames:

```bash
uv run python scripts/calibration/extract_stereo_pairs.py \
  --left-video data/raw/stereo_sessions/session_001/left.mp4 \
  --right-video data/raw/stereo_sessions/session_001/right.mp4 \
  --output-dir data/calibration/session_001_charuco_pairs \
  --every-n 15 \
  --max-pairs 40
```

Review pairs when needed:

```bash
uv run python scripts/calibration/review_charuco_pairs.py \
  --pairs-dir data/calibration/session_001_charuco_pairs
```

Calibrate:

```bash
uv run python scripts/calibration/calibrate_stereo_charuco.py \
  --left-dir data/calibration/session_001_charuco_pairs/left \
  --right-dir data/calibration/session_001_charuco_pairs/right \
  --output data/calibration/stereo_session_001.json
```

More detail is in [docs/stereo_calibration_workflow.md](/home/cr/Codes/TennisBotCV/docs/stereo_calibration_workflow.md).

## Recording Tools

Record from two local devices:

```bash
uv run python scripts/data/record_stereo_video.py \
  --left-device /dev/video0 \
  --right-device /dev/video1 \
  --fps 30 \
  --width 1920 \
  --height 1080 \
  --duration 10 \
  --output-dir data/raw/stereo_sessions/session_001
```

On the RK board, use the board-side capture script:

```bash
bash scripts/data/record_board_stereo.sh /data/stereo/session_001
```

## Board Web Control

The RK board web control service has been restored under `src/tennisbotcv/board_web/`.
It provides low-bandwidth live preview, start/stop recording, snapshots, recording
download, MP4 conversion, and batch ZIP download. The board-side service helper is:

```bash
sh scripts/hardware/board_web_svc.sh status
sh scripts/hardware/board_web_svc.sh start
```

## Run Stereo YOLO Pipeline

Edit [configs/experiments/stereo_video_pair.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/stereo_video_pair.yaml) with the left/right video paths, calibration path, and YOLO model path.

```bash
uv run python scripts/pipeline/run_stereo_pipeline.py \
  --config configs/experiments/stereo_video_pair.yaml
```

Outputs are written under `runs/<run_id>/`:

- `events.jsonl`
- `metrics.csv`
- `debug_video.mp4` when enabled

## YOLO Label Trajectory Evaluation

For manually checked YOLO label folders, triangulate label centers and fit the current ballistic trajectory model:

```bash
uv run python scripts/eval/stereo_yolo_labels_trajectory.py \
  --left-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam1.mp4 \
  --right-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam2.mp4 \
  --calibration data/calibration/current_stereo_charuco_20260525_021047_16pairs.json \
  --left-labels yolo/dataset/labels/cam1 \
  --right-labels yolo/dataset/labels/cam2 \
  --output-dir runs/stereo_094552_yolo_labels_trajectory
```

Generate an interactive HTML view:

```bash
uv run python scripts/eval/generate_trajectory_html.py \
  --input runs/stereo_094552_yolo_labels_trajectory/trajectory_yolo_labels_main.csv \
  --fit runs/stereo_094552_yolo_labels_trajectory/trajectory_yolo_labels_main_ballistic_fit.csv \
  --output runs/stereo_094552_yolo_labels_trajectory/trajectory_3d_interactive.html
```
