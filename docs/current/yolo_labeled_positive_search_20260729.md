# YOLO Labeled Positive Search 20260729

## Question

Can we search inside already labeled images to understand whether tiled
detections are real balls and what true labeled balls look like?

## Dataset

YOLO dataset:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727`

Data yaml:

`/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_all_labeled_bright_20260727/data.yaml`

## Positive Label Summary

- Positive boxes: `516`
- Positive images: `516`

Positive boxes by session/camera:

| session | camera | boxes |
| --- | --- | ---: |
| `20260721_162115` | `cam1` | 25 |
| `20260721_162115` | `cam2` | 28 |
| `20260721_172653` | `cam1` | 36 |
| `20260723_125221` | `cam1` | 1 |
| `20260723_130357` | `cam2` | 15 |
| `20260723_131433` | `cam1` | 98 |
| `20260723_131624` | `cam1` | 6 |
| `20260723_131624` | `cam2` | 6 |
| `20260723_132056` | `cam1` | 4 |
| `20260723_132056` | `cam2` | 5 |
| `20260723_132443` | `cam1` | 22 |
| `20260723_132519` | `cam1` | 270 |

Selected session label coverage:

| session | images | positive images | empty images |
| --- | ---: | ---: | ---: |
| `20260723_132045` | 11 | 0 | 11 |
| `20260723_132056` | 9 | 9 | 0 |
| `20260723_132124` | 58 | 0 | 58 |
| `20260723_132443` | 89 | 22 | 67 |

## Labeled Box Size Distribution

All measurements are in 3840x2160 pixel coordinates.

| field | min | p10 | p50 | p90 | max |
| --- | ---: | ---: | ---: | ---: | ---: |
| width | 3.95 | 5.87 | 8.31 | 21.60 | 162.50 |
| height | 3.95 | 5.89 | 8.36 | 21.82 | 124.84 |
| center x | 12.42 | 753.91 | 1601.00 | 2208.12 | 3726.90 |
| center y | 28.57 | 516.88 | 949.25 | 1154.96 | 1383.22 |

The labeled set does contain real balls in the `4px..6px` range.

## Contact Sheets

Generated for manual comparison:

- `/tmp/tennisbot_labeled_nearest_fp_crops.jpg`
  - Labeled positive crops nearest the fixed false positive at approximately
    `x=228`, `y=1059`.
- `/tmp/tennisbot_labeled_smallest_ball_crops.jpg`
  - Smallest labeled positive balls.
- `/tmp/tennisbot_labeled_near_6px_ball_crops.jpg`
  - Labeled positive balls closest to `6px` size.

## Comparison With Tile False Positive

The tiled false positive from `20260723_132045_video2` repeatedly appeared at:

- center: approximately `x=228`, `y=1059`
- size: approximately `6px x 6px`
- repeated count: `121` detections near the same bucket out of `122`

The nearest labeled real balls to that coordinate are from
`20260723_132519_cam1` frames `83..93`. They are visually real moving balls and
are much larger, usually around `20px..30px` wide in this part of the image.

The smallest labeled real balls are also `4px..6px`, but they appear in
different regions and across moving trajectories. The `132045` detection is a
static background feature, not a labeled ball.

## Interpretation

Searching the labeled images helps separate two facts:

1. Tiling can make `4px..6px` balls visible to the detector.
2. Tiling can also make `4px..6px` background highlights visible.

For `20260723_132045`, the current labels already treat the sampled frames as
empty negatives. The fixed point around `x=228`, `y=1059` should be used as a
hard negative or filtered temporally. Average detections/frame is not enough;
we need either ground-truth labels on the reviewed clip or a motion consistency
check to decide whether a detection is a real ball.
