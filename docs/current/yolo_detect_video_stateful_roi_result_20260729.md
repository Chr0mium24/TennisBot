# YOLO Detect Video Stateful ROI Result - 2026-07-29

## Change

Added an opt-in `detect-video --track-roi` mode.

- SEARCH mode uses the existing full-frame/fixed-tile detector.
- Once a detection is accepted, LOCKED mode crops the next frame around the tracker center and runs one ROI YOLO pass.
- Misses or near-edge detections expand the ROI; repeated misses return to SEARCH.
- `--active-y-margin-ratio` is still applied before tracking, and detections are offset back to original 4K coordinates.

## Test Setup

- Model: `tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`
- Device: `cpu`
- Confidence: `0.1`
- Tile/search profile: `1024x576`, overlap `0`, `imgsz=1024`
- Active vertical band: `--active-y-margin-ratio 0.2`
- ROI profile: `1024x576`, expanded `1280x720`, `roi-imgsz=1024`

`detected_frame_rate` means frames with at least one box divided by total frames. It is not ground-truth recall; it includes false positives.

## Results

| video | frames | mode | elapsed_s | effective_fps | detected_frame_rate | avg_detections/frame | search_frames | roi_frames | expanded_frames |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `20260723_132045_video2` | 130 | fixed tile | 140.17 | 0.93 | 0.931 | 0.938 | - | - | - |
| `20260723_132045_video2` | 130 | track ROI | 24.13 | 5.39 | 0.700 | 1.008 | 5 | 125 | 104 |
| `20260723_132056_video2` | 90 | fixed tile | 95.90 | 0.94 | 0.911 | 1.133 | - | - | - |
| `20260723_132056_video2` | 90 | track ROI | 19.05 | 4.72 | 0.667 | 0.867 | 6 | 84 | 48 |
| `20260723_132443_video2` | 90 | fixed tile | 95.79 | 0.94 | 0.244 | 0.256 | - | - | - |
| `20260723_132443_video2` | 90 | track ROI | 62.19 | 1.45 | 0.144 | 0.144 | 52 | 38 | 27 |

## Output Videos

Directory:

`tools/yolo/workspace/runs/detect_video_stateful_roi_20260729/videos/`

- `20260723_132045_video2_tile1024_conf010.mp4`
- `20260723_132045_video2_trackroi1024_conf010.mp4`
- `20260723_132056_video2_tile1024_conf010_f90.mp4`
- `20260723_132056_video2_trackroi1024_conf010_f90.mp4`
- `20260723_132443_video2_tile1024_conf010_f90.mp4`
- `20260723_132443_video2_trackroi1024_conf010_f90.mp4`

## Takeaways

- Stateful ROI gives a clear CPU runtime win when it can stay locked: about `5.8x` on `132045` and `5.0x` on `132056`.
- When lock is unstable, the command spends many frames in SEARCH and speedup collapses: `132443` only improved from `0.94 fps` to `1.45 fps`.
- `132045` is known to contain a fixed false positive near the court line, so its high detected-frame rate should not be read as true-ball recall.
- This runtime path is useful, but it needs stronger lock validation or a better search/acquire stage before it can be considered reliable for CPU-only 30 FPS.

## Verification

`uv run --project tools/yolo pytest tools/yolo/tests/test_package_runtime.py tools/yolo/tests/test_roi_tracking.py -q`

Result: `32 passed in 8.30s`.
