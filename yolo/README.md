# Tennis Ball YOLO Dataset

This folder stores the tennis-ball bounding-box dataset.

## Layout

```text
yolo/
  images/
    cam1/
    cam2/
  labels/
    cam1/
    cam2/
  annotator.html
  tennis_ball.yaml
```

Each label file is YOLO detect format:

```text
0 x_center y_center width height
```

The class id `0` is `tennis_ball`.

## Extract Frames

From the repository root:

```bash
uv run python yolo/extract_frames.py
```

By default this extracts every frame from `recordings_mp4/*.mp4` into
`yolo/images/cam1` and `yolo/images/cam2`.

## Resize Images

To keep the dataset smaller while preserving YOLO labels, resize the images to
`1920x1080`:

```bash
uv run python yolo/resize_images.py
```

The labels do not need changes because YOLO bbox coordinates are normalized.

## Resize Images

The source frames are 3840x2160. For this small tennis-ball dataset,
1920x1080 is a safer storage/training compromise than 1280 because the ball is
still usually around 10 pixels wide.

```bash
uv run python yolo/resize_images.py
```

YOLO labels do not need changes after resizing because the box coordinates are
normalized.

## Annotate

Open `yolo/annotator.html` in Chrome or Edge, choose `yolo/images` as the image
directory, then choose `yolo/labels` as the label directory.

Draw one box around the ball. A new drawn box is saved automatically and the
tool advances to the next image. If there is no ball, press `D` to save an
empty negative label and go next. Existing boxes can be adjusted by dragging the
corner handles.

Use the mouse wheel or `+`/`-` to zoom, and `0` to fit the image. The zoom and
pan view is kept when moving to the previous or next image. Pan with
`Space` + left drag, middle drag, or right drag.

## Train

After labeling the first 700 `cam1` frames:

```bash
./yolo/train_yolo26n_cam1_700.sh
```

The script uses `uv run`, creates `yolo/splits/cam1_first700/{train,val}.txt`,
includes empty negative labels, and trains `yolo26n.pt` on CUDA device `0`.
For a temporary run with fewer than 700 saved labels:

```bash
./yolo/train_yolo26n_cam1_700.sh --allow-fewer
```

## Brightness / Contrast Augmentation

Create a separate augmented dataset from the first 700 labeled `cam1` samples:

```bash
uv run python yolo/augment_brightness_contrast.py
```

By default this writes `yolo_aug/brightness_contrast_first700`, keeps validation
images unaugmented, and creates `data.yaml` for Ultralytics training. The four
default variants are darker, brighter, lower contrast, and higher contrast.

Custom variants use `name:contrast_alpha:brightness_beta`:

```bash
uv run python yolo/augment_brightness_contrast.py \
  --variants dark:0.95:-35,bright:1.05:35,high_contrast:1.2:0
```

## Move To A CUDA 12.8 Machine

Create a portable ZIP:

```bash
uv run python yolo/make_yolo_zip.py
```

To package only the first 700 labeled `cam1` samples:

```bash
uv run python yolo/make_yolo_zip.py --camera cam1 --limit 700
```

On the other machine, unzip it, run `./yolo/setup_cu128_env.sh`, then train with:

```bash
./yolo/train_cu128.sh --allow-fewer
```

See `yolo/TRAIN_ON_CU128.md` for the full flow.
