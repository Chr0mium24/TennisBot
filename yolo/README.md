# Tennis Ball YOLO Workspace

This folder is the self-contained tennis-ball YOLO workflow.

## Layout

```text
yolo/
  annotator/
    index.html
	  dataset/
	    images/
	      cam1/
	      cam2/
	    labels/
	      cam1/
	      cam2/
	    splits/
	    frame_manifest.csv
	  dataset_configs/
	    current_plus_low_bitrate_backup/
	  exports/
	  runs/
	  scripts/
  tennis_ball.yaml
```

`dataset/labels` is the part worth tracking. Images, splits, exports, and training outputs are generated locally and ignored.

Each label file is YOLO detect format:

```text
0 x_center y_center width height
```

The class id `0` is `tennis_ball`.

## Extract Frames

From the repository root:

```bash
uv run python yolo/scripts/extract_frames.py
```

By default this extracts every frame from `data/raw/stereo_sessions/mp4/*.mp4` into `yolo/dataset/images/cam1` and `yolo/dataset/images/cam2`.

## Resize Images

The source frames are 3840x2160. For this small tennis-ball dataset, 1920x1080 is a safer storage/training compromise than 1280 because the ball is still usually around 10 pixels wide.

```bash
uv run python yolo/scripts/resize_images.py
```

YOLO labels do not need changes after resizing because the box coordinates are normalized.

## Annotate

Use the local backend from the repository root:

```bash
uv run python yolo/scripts/serve_annotator.py
```

Then open `http://127.0.0.1:8765`. The backend reads images from `yolo/dataset/images` and writes labels under `yolo/dataset/labels` with atomic saves.

The static fallback still works: open `web/yolo-annotator/index.html` in Chrome or Edge, choose `yolo/dataset/images` as the image directory, then choose `yolo/dataset/labels` as the label directory.

In backend mode, the left list groups frames by source video. Each row shows total labeled progress, plus `cam1` and `cam2` progress. Selecting a camera loads the first frame from that video/camera group.

Draw one box around the ball. A new drawn box is saved automatically and the tool advances to the next image. If there is no ball, press `D` to save an empty negative label and go next. Existing boxes can be adjusted by dragging the corner handles, and the updated label is saved when the drag ends.

Use the mouse wheel or `+`/`-` to zoom, and `0` to fit the image. The zoom and pan view is kept when moving to the previous or next image. Pan with `Space` + left drag, middle drag, or right drag.

## Train

After labeling the first 700 `cam1` frames:

```bash
./yolo/scripts/train_yolo26n_cam1_700.sh
```

The script uses `uv run`, creates `yolo/dataset/splits/cam1_first700/{train,val}.txt`, includes empty negative labels, and trains `yolo26n.pt` on CUDA device `0`. For a temporary run with fewer than 700 saved labels:

```bash
./yolo/scripts/train_yolo26n_cam1_700.sh --allow-fewer
```

Training outputs go to `yolo/runs/training/`.

## Current + Low-Bitrate Backup Dataset

The low-bitrate backup labels live under `yolo/dataset_backup_20260528_002512/labels` and are tracked by git. Backup images remain local and ignored.

Rebuild the merged train/val manifests:

```bash
uv run python yolo/scripts/build_current_backup_dataset.py
```

This writes `yolo/dataset_configs/current_plus_low_bitrate_backup/data.yaml`, `train.txt`, `val.txt`, `manifest.csv`, and `metadata.json`. The split is session-level, so adjacent frames from the same source video do not land in both train and validation.

Build camera-specific manifests for separate models:

```bash
uv run python yolo/scripts/build_current_backup_dataset.py --camera cam1
uv run python yolo/scripts/build_current_backup_dataset.py --camera cam2
```

Train YOLOv8n on the merged dataset:

```bash
./yolo/scripts/train_yolov8n_current_backup.sh
```

Train separate YOLOv8n models per camera:

```bash
./yolo/scripts/train_yolov8n_current_backup_cam1.sh
./yolo/scripts/train_yolov8n_current_backup_cam2.sh
```

## RK3576 RKNN Post-Training Quantization

RK3576 NPU deployment needs an RKNN model. The `.pt` model used by
Ultralytics can run through Python/CPU on the board, but it is not an NPU
model until it is exported to ONNX and converted with RKNN-Toolkit2.

Generate an INT8/w8a8 post-training-quantized RKNN model from the trained
YOLO weights:

```bash
uv run --with rknn-toolkit2 --with torchvision==0.19.0 --with onnx==1.17.0 \
  python yolo/scripts/export_yolov8n_rknn_ptq.py \
  --model yolo/models/yolo/best.pt \
  --target-platform rk3576 \
  --calibration-count 200
```

For the camera-specific training outputs:

```bash
uv run --with rknn-toolkit2 --with torchvision==0.19.0 --with onnx==1.17.0 \
  python yolo/scripts/export_yolov8n_rknn_ptq.py \
  --model yolo/runs/training/yolov8n_current_plus_low_bitrate_backup_cam1/weights/best.pt \
  --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup_cam1/data.yaml \
  --output-dir yolo/runs/rknn_ptq/cam1

uv run --with rknn-toolkit2 --with torchvision==0.19.0 --with onnx==1.17.0 \
  python yolo/scripts/export_yolov8n_rknn_ptq.py \
  --model yolo/runs/training/yolov8n_current_plus_low_bitrate_backup_cam2/weights/best.pt \
  --data-yaml yolo/dataset_configs/current_plus_low_bitrate_backup_cam2/data.yaml \
  --output-dir yolo/runs/rknn_ptq/cam2
```

The script writes the ONNX model, RKNN model, calibration image list, and a
manifest under `yolo/runs/rknn_ptq/`, which is ignored by git.
`onnx==1.17.0` keeps compatibility with RKNN-Toolkit2 2.3.2 ONNX import, and
`torchvision==0.19.0` matches the Torch version pulled by RKNN-Toolkit2.

## Brightness / Contrast Augmentation

Create a separate augmented dataset from the first 700 labeled `cam1` samples:

```bash
uv run python yolo/scripts/augment_brightness_contrast.py
```

By default this writes `yolo/runs/brightness_contrast_first700`, keeps validation images unaugmented, and creates `data.yaml` for Ultralytics training. The four default variants are darker, brighter, lower contrast, and higher contrast.

Custom variants use `name:contrast_alpha:brightness_beta`:

```bash
uv run python yolo/scripts/augment_brightness_contrast.py \
  --variants dark:0.95:-35,bright:1.05:35,high_contrast:1.2:0
```

## Move To A CUDA 12.8 Machine

Create a portable ZIP:

```bash
uv run python yolo/scripts/make_yolo_zip.py
```

To package only the first 700 labeled `cam1` samples:

```bash
uv run python yolo/scripts/make_yolo_zip.py --camera cam1 --limit 700
```

Bundles are written to `yolo/exports/`. On the other machine, unzip it, run `./yolo/scripts/setup_cu128_env.sh`, then train with:

```bash
./yolo/scripts/train_cu128.sh --allow-fewer
```

See `yolo/TRAIN_ON_CU128.md` for the full flow.
