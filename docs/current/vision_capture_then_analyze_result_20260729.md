# Vision Capture-Then-Analyze Result

Date: 2026-07-29

## Implemented

- Added `scripts/vision-diagnostic.py capture-analyze`.
- Capture starts before model loading or inference and uses the existing
  ffmpeg/MJPEG stream-copy stereo recorder.
- After capture completes, the command analyzes every frame-index pair through
  the existing YOLO and stereo matcher.
- Analysis writes successful triangulated points, trajectory diagnostics,
  overlay video, aggregate summary, and full per-frame candidate diagnostics.
- Added `replay.ndjson` persistence to offline stereo replay so failed stereo
  frames retain epipolar, disparity, triangulation, depth, and candidate-cost
  rejection details.
- The diagnostic command does not start `target_manager` or publish
  `/target/raw`.

## Verification

```text
uv run --project packages/vision-python --extra test pytest packages/vision-python/tests -q
16 passed in 0.19s
```

```text
uv run scripts/vision-diagnostic.py capture-analyze \
  --duration 3 \
  --session dryrun_check \
  --no-overlay \
  --dry-run
```

The dry-run confirmed:

- capture command runs first with a three-second duration;
- recording uses parallel stereo capture, soft synchronization, no preview,
  and no inference;
- replay runs second with `stride=1` and frame-index pairing;
- no target manager or control target publication is included.

## Hardware Limitation

No live capture was run on this host because `/dev/video0` and `/dev/video2`
are not present. The command construction, orchestration, and replay
diagnostic persistence were verified with automated tests and dry-run.
