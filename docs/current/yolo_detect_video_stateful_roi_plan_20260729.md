# YOLO Detect Video Stateful ROI Plan - 2026-07-29

## Goal

Add an optional `detect-video` mode that uses the previous accepted detection as the center of the next-frame ROI, then compare runtime and detection density against fixed tiled inference on several bright-court videos.

## Scope

- Keep existing `detect-video --tile` behavior unchanged.
- Add an explicit `--track-roi` switch for stateful ROI inference.
- Reuse `tennisbot_yolo.roi_tracking.StatefulRoiTracker` instead of introducing a separate tracker.
- Preserve `--active-y-margin-ratio` semantics by tracking inside the active vertical band and offsetting detections back to original frame coordinates.
- Report per-video frames, detection runs, detected-frame rate, average detections per frame, elapsed seconds, and stateful ROI mode counts.

## Validation

- Run focused Python tests through `uv`.
- Export short comparison videos for fixed tile and stateful ROI on multiple bright-court clips.
- Save the experiment result as a Markdown document before committing.
