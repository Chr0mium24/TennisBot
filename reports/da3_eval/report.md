# Depth Anything 3 (DA3) Evaluation Report

**Total detection records:** 13

## Summary Statistics

| Metric | Value |
|--------|-------|
| Depth min / max | 11.95 / 19.81 |
| Depth mean ± std | 14.98 ± 2.21 |
| Mean confidence | 0.165 |

## Per-Frame Detections

| Frame | Timestamp | Detections | Avg Depth |
|-------|-----------|------------|-----------|
| 3 | 0.050 | 1 | 14.88 |
| 4 | 0.067 | 1 | 14.82 |
| 5 | 0.083 | 1 | 15.21 |
| 60 | 1.000 | 1 | 19.81 |
| 64 | 1.067 | 1 | 18.89 |
| 68 | 1.133 | 1 | 13.53 |
| 69 | 1.150 | 1 | 15.65 |
| 70 | 1.167 | 1 | 15.84 |
| 71 | 1.183 | 1 | 15.23 |
| 77 | 1.283 | 1 | 11.95 |
| 78 | 1.300 | 2 | 12.75 |
| 79 | 1.317 | 1 | 13.40 |

## Interpretation Notes

- **World coordinates are DISABLED** for this run because the ball trajectory falls outside the calibrated quadrilateral.  Only pixel coordinates and depth values are reported.

- **Z (height)** is taken directly from the DA3 metric depth map. It represents the *camera-to-ball Euclidean distance*, not the pure vertical height above ground.  For pixels near the image centre this is a reasonable approximation; near the horizon it over-estimates height.

- **Depth map resolution** is roughly ¼ of the source frame.  A tennis ball occupies only 1–2 depth pixels, so depth values are noisy.  We mitigate this by aggregating depth inside the YOLO bounding box ``median``.

- **Camera intrinsics** are *approximated* from the 4-point court homography via ``cv2.decomposeHomographyMat``.  They are sufficient for a feasibility study but should be refined with a full camera calibration (e.g. checkerboard or multi-frame SfM) for production use.
