# Local Phase Calibration Run

Date: 2026-06-11

## Input Data

- Capture root: `/tmp/tennisbot_phase_capture/phase/left/view001`
- Session staging root: `/tmp/tennisbot_phase_session_current`
- Manifest: `runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json`
- Captured frames: 8 JPG files, `phase_00.jpg` through `phase_07.jpg`
- Captured image size: `3840x2160`

## Commands

```bash
uv run python scripts/calibration/calibration_cli.py capture audit-session \
  --session-dir /tmp/tennisbot_phase_session_current \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --output runs/local_phase_capture_20260611/session_audit \
  --min-views 1 \
  --min-pairs 1 \
  --allow-failed-gate

uv run python scripts/calibration/calibration_cli.py capture propose-corners \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --frames-dir /tmp/tennisbot_phase_session_current/left/view001 \
  --output runs/local_phase_capture_20260611/left_view001_corners \
  --allow-failed-gate

uv run python scripts/calibration/calibration_cli.py capture validate-sequence \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --frames-dir /tmp/tennisbot_phase_session_current/left/view001 \
  --image-corners '443.864,304.252;3587.167,355.443;3343.988,2093.310;394.126,2113.195' \
  --output runs/local_phase_capture_20260611/left_view001_sequence \
  --allow-failed-gate

uv run python scripts/calibration/calibration_cli.py capture validate-sequence \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --frames-dir /tmp/tennisbot_phase_session_current/left/view001 \
  --image-corners '443.864,304.252;3587.167,355.443;3343.988,2093.310;394.126,2113.195' \
  --output runs/local_phase_capture_20260611/left_view001_sequence_relaxed \
  --max-decode-rms 10 \
  --max-decode-p95 15 \
  --allow-failed-gate

uv run python scripts/calibration/calibration_cli.py calibrate mono-phase \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --capture-results 'runs/local_phase_capture_20260611/left_view001_sequence_relaxed/result.json' \
  --output runs/local_phase_capture_20260611/left_mono_single_view_relaxed \
  --min-views 1 \
  --validation-views 0 \
  --cross-validation-folds 0 \
  --allow-failed-gate
```

## Results

| Step | Status | Key Result |
|---|---|---|
| Session audit | blocked | left ready views = 1, right ready views = 0, paired ready views = 0 |
| Corner proposal | ready | `443.864,304.252;3587.167,355.443;3343.988,2093.310;394.126,2113.195` |
| Strict sequence gate | blocked | decode RMS = 7.545642 px, decode p95 = 12.224247 px |
| Relaxed sequence gate | ready | accepted only after relaxing decode limits to 10 / 15 px |
| Relaxed single-view mono solve | ready | calibration RMS = 41.664307 px |

The strict sequence gate failed:

- `decode_rms_within_limit`
- `decode_p95_within_limit`

The final diagnostic mono result is not usable as a real camera calibration:

- only one left-camera view was captured;
- no right-camera view was captured, so stereo calibration cannot run;
- strict phase decode error is far above the production gate;
- single-view relaxed mono RMS is `41.664307 px`;
- solved intrinsics/distortion are unstable and physically implausible.

## Output Artifacts

- `runs/local_phase_capture_20260611/session_audit/summary.md`
- `runs/local_phase_capture_20260611/left_view001_corners/summary.md`
- `runs/local_phase_capture_20260611/left_view001_corners/corner_overlay.png`
- `runs/local_phase_capture_20260611/left_view001_sequence/summary.md`
- `runs/local_phase_capture_20260611/left_view001_sequence/rectified_overlay.png`
- `runs/local_phase_capture_20260611/left_view001_sequence_relaxed/summary.md`
- `runs/local_phase_capture_20260611/left_mono_single_view_relaxed/summary.md`

## Next Capture Needed

For a real calibration run, capture at least 6 paired left/right ready views, preferably the 12-view plan from `captures/phase_sessions/session001/README.md`.
For the local one-camera setup, capture at least 6 to 12 different `left/viewXXX` poses before attempting mono calibration, and keep each strict sequence gate below the default decode limits.
