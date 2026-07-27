# YOLO Pre-132443 Video Probe Result 20260727

## Summary

Probed several bright-court `video2` recordings immediately before
`20260723_132443` with the latest continuation checkpoint. All main readouts
used tiled inference at `conf=0.1`; output videos stayed 4K at 30fps.

The short `20260723_132045_video2` sample is a clear sparse-detection case:
tiled inference produced only `0.023` detections/frame, while full-frame
non-tiled inference produced `0.000` detections/frame even at `imgsz=1536`.

## Model

Continuation checkpoint:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_continue_20260727/continue_10epoch_imgsz1536_batch2_lr5e5_nowarmup_noaug/weights/best.pt`

## Tiled Readouts

Command shape:

`uv run scripts/yolo.py detect-video <video> --model <best.pt> --conf 0.1 --tile --cuda --device 0 --overwrite`

Current tiled defaults from `detect-video`:

- `imgsz=1280`
- `tile_width=2048`
- `tile_height=1216`
- `tile_overlap=160`

For a 3840x2160 frame this creates a 2x2 tile grid. The written output remains
the original video resolution; tiling only changes how inference sees the
frame.

| video | frames | video fps | output resolution | avg detections/frame | elapsed | processing fps |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| `20260723_132124_video2` | 580 | 30 | 3840x2160 | 0.450 | 57.76s | 10.04 |
| `20260723_132056_video2` | 341 | 30 | 3840x2160 | 0.387 | 34.29s | 9.94 |
| `20260723_132045_video2` | 130 | 30 | 3840x2160 | 0.023 | 14.09s | 9.23 |
| `20260723_131745_video2` | 589 | 30 | 3840x2160 | 1.261 | 59.34s | 9.93 |

Outputs:

- `/home/cr/Desktop/recording/亮场/20260723_132124/20260723_132124_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132056/20260723_132056_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_132045/20260723_132045_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4`
- `/home/cr/Desktop/recording/亮场/20260723_131745/20260723_131745_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4`

## No-Tile Check

Used the same checkpoint and same `conf=0.1` on the shortest sparse-detection
sample:

| mode | imgsz | frames | avg detections/frame | elapsed | processing fps | output |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| tiled | 1280 | 130 | 0.023 | 14.09s | 9.23 | `20260723_132045_video2_all_labeled_continue_finetune_conf010_yolo_boxes.mp4` |
| full-frame no tile | 1280 | 130 | 0.000 | 10.35s | 12.56 | `20260723_132045_video2_all_labeled_continue_finetune_conf010_notile_yolo_boxes.mp4` |
| full-frame no tile | 1536 | 130 | 0.000 | 10.40s | 12.50 | `20260723_132045_video2_all_labeled_continue_finetune_conf010_notile_imgsz1536_yolo_boxes.mp4` |

## Previous Checkpoint Spot Comparison

The previous all-labeled checkpoint was also run at `conf=0.1` on three of the
same videos during the interrupted comparison:

| video | previous avg detections/frame | continuation avg detections/frame |
| --- | ---: | ---: |
| `20260723_132056_video2` | 0.422 | 0.387 |
| `20260723_132045_video2` | 0.031 | 0.023 |
| `20260723_131745_video2` | 1.309 | 1.261 |

The previous checkpoint is slightly less conservative on these captured rows.
That matches the earlier `20260723_132443` readout, where continuation also
reduced detections/frame slightly.

## Interpretation

Use tiled inference for these 4K tennis-ball videos. Without tiling, YOLO sees
the whole 3840x2160 frame squeezed into one model input. Small or distant balls
lose too much apparent size, so recall gets worse. Tiling is slower because it
runs four crops per frame, but it preserves more ball pixels and is currently
the safer default for review/export.

If recall is the priority, the next experiment should not be no-tile. Better
options are:

- compare against the previous all-labeled checkpoint on more clips,
- run `conf=0.05` tiled for review,
- train a positive-biased continuation instead of adding more empty negatives,
- add more labeled positive frames from the sparse-detection clips.
