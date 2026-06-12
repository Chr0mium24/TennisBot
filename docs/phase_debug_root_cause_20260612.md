# Phase Debug Root-Cause Pass

Date: 2026-06-12

## What Was Added

New detector diagnostics:

- `ObservationView.quality.control_point_diagnostics`
- Per-point expected image coordinate, coarse decoded image coordinate, source phase coordinate, image error, phase-reference error.
- Per-point photometric status:
  - `accepted`
  - `residual_reject`
  - `shift_reject`
  - `estimate_failed`

New debug CLI:

```bash
uv run camera-calib-lab detect phase-debug \
  --session <capture-session-dir> \
  --method phase.mono.photometric_candidate_reprojection \
  --output <debug-output-dir>
```

It writes:

- `observations.json`
- `phase_debug.json`
- `phase_photometric_audit.json` for real phase sessions
- `<camera>_<view>_overlay.png`
- `<camera>_<view>_delta.png`

New rendered phase simulator anomalies:

- `manifest_geometry_mode: inferred`
- `temporal_blend`
- `frame_shift_per_index_px`
- `moire_contrast`
- `moire_period_px`
- `vertical_band_contrast`
- `vertical_band_period_px`
- `stale_frame_interval`

## Hardware Debug Commands

Single 1080p view:

```bash
uv run camera-calib-lab detect phase-debug \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --method phase.mono.photometric_candidate_reprojection \
  --output runs/debug/hardware_phase_session_1080p_view1_photometric
```

Three-view hardware session:

```bash
uv run camera-calib-lab detect phase-debug \
  --session captures/local/hardware_phase_session \
  --method phase.mono.photometric_candidate_reprojection \
  --output runs/debug/hardware_phase_session_photometric
```

Important overlays:

- `runs/debug/hardware_phase_session_1080p_view1_photometric/cam1_view001_overlay.png`
- `runs/debug/hardware_phase_session_1080p_view1_photometric/cam1_view001_delta.png`
- `runs/debug/hardware_phase_session_photometric/cam1_view001_overlay.png`
- `runs/debug/hardware_phase_session_photometric/cam1_view002_overlay.png`
- `runs/debug/hardware_phase_session_photometric/cam1_view003_overlay.png`

## Hardware Findings

### Single 1080p View

Source: `runs/debug/hardware_phase_session_1080p_view1_photometric/observations.json`

- Accepted views: `0 / 1`
- Strict coarse mean image error: `31.495556 px`
- Strict coarse max image error: `48.908313 px`
- Strict gate: `48.000000 px`
- Photometric accepted points: `0 / 24`
- Photometric point statuses:
  - `residual_reject`: `23`
  - `shift_reject`: `1`
- Photometric residual summary:
  - min: `0.119128`
  - max: `0.293346`
  - average: `0.228932`
  - threshold: `0.120000`
  - points over threshold: `23 / 24`

The overlay shows the inferred screen quad is roughly on the visible screen, but coarse decoded points are systematically displaced from expected control points. The delta image shows strong screen/camera texture and vertical banding over the phase pattern.

### Three-View Hardware Session

Source: `runs/debug/hardware_phase_session_photometric/observations.json`

| View | Accepted refined points | Rejected points | Used refined points | Rejection reason |
|---|---:|---:|---:|---|
| `view001` | 1 | 23 | 1 | Need at least 6 accepted refinement points. |
| `view002` | 1 | 23 | 1 | Need at least 6 accepted refinement points. |
| `view003` | 2 | 22 | 1 | Need at least 6 accepted refinement points. |

Photometric residual summary across all three views:

- min: `0.034449`
- max: `0.296656`
- average: `0.214805`
- threshold: `0.120000`
- points over threshold: `68 / 72`

This pins the failure location: the hardware data is failing inside the detector at the per-control-point phase-sequence model, before `calibrateCamera`.

## Simulator Validation

### Inferred Geometry + Temporal Blend

Config: `experiments/definitions/rendered_phase_anomaly_debug.yaml`

Result: `runs/experiments/rendered_phase_anomaly_debug/result.json`

- Strict accepted views: `0 / 6`
- ROI-refined accepted views: `0 / 6`
- Coarse max errors are about `1.9-2.9 px`, above the synthetic `1.0 px` gate.
- Photometric points still pass the local residual model.

Read: temporal blend can reproduce strict gate failure, but not the hardware residual rejection.

### Moire + Vertical Banding

Config: `experiments/definitions/rendered_phase_moire_debug.yaml`

Result: `runs/experiments/rendered_phase_moire_debug/result.json`

- Strict accepted views: `3 / 6`
- ROI-refined accepted views: `3 / 6`
- Strict RMS on accepted views: `0.414456 px`
- ROI-refined RMS on accepted views: `0.375760 px`
- Photometric residual average: `0.018190`
- Points over residual threshold: `0 / 144`

Read: static moire/banding degrades decoding and view acceptance, but by itself does not reproduce the hardware residual rejection.

### Stale Frame Sequence

Config: `experiments/definitions/rendered_phase_stale_frame_debug.yaml`

Result: `runs/experiments/rendered_phase_stale_frame_debug/result.json`

- Strict accepted views: `0 / 6`
- ROI-refined accepted views: `0 / 6`
- Coarse mean image error: about `21.9-24.4 px`
- Coarse max image error: about `32.0-39.7 px`
- Photometric residual average: `0.017696`
- Points over residual threshold: `0 / 144`

Read: stale/repeated phase frames reproduce the large coarse decode error scale, but not the hardware residual rejection.

## Root-Cause Read

The measurable failure is not in OpenCV calibration. It is earlier:

```text
captured phase frames
-> inferred screen homography
-> coarse phase decode
-> source-space ROI phase residual check
-> rejected before calibration
```

The old hardware captures fail because the local phase sequence at most control points does not match the detector's expected 4-step high-frequency sinusoid:

- `23 / 24` points reject in the 1080p single-view capture.
- `68 / 72` points reject in the 3-view capture.
- Residuals are roughly `0.21-0.23` on average, above the current `0.12` gate.

The simulator checks rule out two single-factor explanations:

- Static moire/banding alone does not reproduce the high residual.
- Stale/repeated frames alone reproduces large coarse decode error but still leaves low local residual.

The most likely combined cause is that the hardware phase frames are contaminated relative to the ideal phase model: display/capture timing, local screen-camera texture, and possibly frame-transition artifacts together make the per-point 4-step ROI sequence non-sinusoidal. The next validation step should capture a fresh session with the debug overlay enabled immediately after capture, and inspect whether residuals drop when:

1. The on-screen debug text/cursor is removed from the displayed capture region.
2. Frame hold is increased further.
3. Camera exposure/focus/brightness are locked and reduced.
4. The screen is framed with less black background and less border skew.
5. The detector records raw per-point phase sample vectors for the worst rejected points.
