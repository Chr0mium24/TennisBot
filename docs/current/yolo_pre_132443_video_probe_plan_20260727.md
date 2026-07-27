# YOLO Pre-132443 Video Probe Plan 20260727

## Goal

Probe several bright-court videos before `20260723_132443` because the latest
continuation checkpoint appears to miss too many true balls on review.

## Model

Use the latest continuation best checkpoint:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

## Video Sample

Use four nearby earlier bright-court `video2` recordings:

| video | duration | resolution | fps |
| --- | ---: | --- | ---: |
| `/home/cr/Desktop/recording/亮场/20260723_132124/20260723_132124_video2.mkv` | 19.668s | 3840x2160 | 30 |
| `/home/cr/Desktop/recording/亮场/20260723_132056/20260723_132056_video2.mkv` | 11.696s | 3840x2160 | 30 |
| `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2.mkv` | 4.667s | 3840x2160 | 30 |
| `/home/cr/Desktop/recording/亮场/20260723_131745/20260723_131745_video2.mkv` | 19.965s | 3840x2160 | 30 |

## Detection

- Command: `uv run scripts/yolo.py detect-video`
- `--conf 0.1`
- `--tile`
- `--cuda --device 0`
- `--overwrite`
- Preserve 4K output video resolution.

## Evaluation

Record for each output:

- Frame count.
- Average detections per frame.
- Output video resolution and fps via `ffprobe`.
- A short qualitative note from spot-check frames if needed.

If detections remain sparse, compare against the previous all-labeled checkpoint
or try a lower-confidence/pro-positive run next.
