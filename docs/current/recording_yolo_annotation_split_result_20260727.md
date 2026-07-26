# Recording YOLO Annotation Split Result 20260727

## Summary

Prepared the bright-condition recordings from `/home/cr/Desktop/recording/亮场`
as a 4K all-frame YOLO annotation dataset and started the `tools/yolo`
annotation backend.

## Dataset

- Dataset root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727`
- Images root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images`
- Labels root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/labels`
- Split root: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/splits`
- Manifest: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/manifest.jsonl`
- Dataset config: `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/data.yaml`

## Extraction

- Source condition: `亮场` only.
- Extraction stride: `1`, every decoded video frame.
- Resolution: source 4K, verified as `3840x2160`.
- Codec handling: MJPEG frames copied to JPEG without re-encoding.

## Counts

| item | count |
| --- | ---: |
| sessions seen | 25 |
| videos processed | 46 |
| videos failed/skipped | 4 |
| images written | 22500 |
| train images | 17681 |
| val images | 4819 |

The annotator API reports 23 video/session groups because two bright sessions
had no usable frames after extraction failed.

## Skipped Videos

The following source videos are invalid/corrupt and were skipped by `ffmpeg`:

- `/home/cr/Desktop/recording/亮场/20260721_165251/20260721_165251_video0.mkv`
- `/home/cr/Desktop/recording/亮场/20260721_165251/20260721_165251_video2.mkv`
- `/home/cr/Desktop/recording/亮场/20260721_165724/20260721_165724_video0.mkv`
- `/home/cr/Desktop/recording/亮场/20260721_165724/20260721_165724_video2.mkv`

Both skipped sessions have empty `frames.ndjson`/`pairs.ndjson` or invalid
Matroska payloads, so they contributed zero annotation images.

## Backend

Started with:

```bash
uv run scripts/yolo.py annotate \
  --images-root /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images \
  --labels-root /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/labels \
  --excluded-file /home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/excluded_images.txt \
  --host 127.0.0.1 \
  --port 8765
```

Verification:

- `GET /` returned HTTP `200`.
- `GET /api/health` returned the new image, label, and excluded-file paths.
- `GET /api/images` returned `22500` images.
- `GET /api/videos` returned `23` session groups.
- Listening process: `tennisbot-yolo` on `127.0.0.1:8765`.

Open:

```text
http://127.0.0.1:8765
```
