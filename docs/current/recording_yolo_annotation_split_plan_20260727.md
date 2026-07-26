# Recording YOLO Annotation Split Plan 20260727

## Goal

Prepare the bright-condition recordings under `/home/cr/Desktop/recording` for
YOLO ball annotation and start the `tools/yolo` annotation backend against the
prepared image and label roots.

## Source

- Recording root: `/home/cr/Desktop/recording/亮场`
- Expected recording layout: condition/session directories containing stereo
  `.mkv` files plus `session.json`, `frames.ndjson`, and `pairs.ndjson`.
- Extract every readable bright-condition `.mkv`; skip only invalid or empty
  videos that `ffmpeg` cannot decode.

## Output

- Dataset root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727`
- Images root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images`
- Labels root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/labels`
- Split files: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/splits`
- Metadata: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/manifest.jsonl`

## Extraction Strategy

- Use `ffmpeg` to extract every decoded frame from each bright-condition camera
  stream.
- The recordings are MJPEG streams, so copy each frame to JPEG without
  re-encoding.
- Keep extracted frames at the source 4K resolution. The annotation UI can scale
  frames down for display without changing the dataset image resolution.
- Keep source grouping in relative paths:
  `<condition>/<session>/<camera>/<session>_<camera>_frame_<index>.jpg`.
  Source condition name is normalized to `bright` in the dataset paths.
- Create empty matching label directories; the annotator will write YOLO `.txt`
  files on demand.

## Split Strategy

- Build train/val split lists from extracted image paths.
- Keep all images from a session in the same split to avoid session leakage.
- Use a deterministic sorted session split with roughly 80% train and 20% val
  within each condition.

## Backend

Start the annotator with:

```bash
uv run scripts/yolo.py annotate \
  --images-root /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images \
  --labels-root /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/labels \
  --excluded-file /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/excluded_images.txt
```
