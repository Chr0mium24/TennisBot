# Phase Photometric Audit Stage

Date: 2026-06-12

## Purpose

Phase capture now has a dedicated photometric audit stage. Its job is to catch
bad exposure before phase decoding and calibration results are interpreted as
geometry failures.

This is an architecture stage, not only a standalone helper.

```text
phase capture
  -> frame integrity check
  -> phase photometric audit
  -> phase detector
  -> observation artifact
  -> calibration solver
  -> validation/report
```

## CLI

Manual audit:

```bash
uv run camera-calib-lab capture audit-phase \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --output runs/experiments/.../phase_photometric_audit.json
```

The command returns non-zero when the audit status is not `ready`.

## Artifact

The artifact is a JSON payload with:

- per-frame brightness statistics,
- per-group stability statistics,
- aggregate gates,
- status,
- recommendations.

Core per-frame fields:

- `mean`
- `std`
- `p1`, `p5`, `p50`, `p95`, `p99`
- `black_clip_pct`
- `white_clip_pct`

Default gates:

- `white_clip_ok`: max white clipping at or above 252 must be <= 0.5%.
- `black_clip_ok`: max black clipping at or below 3 must be <= 1.0%.
- `group_mean_stability_ok`: per-group mean range must be <= 8 gray levels.
- `all_frames_readable`: every frame path must read successfully.

## Automatic Gate

For real `phase_screen` sessions:

- `capture detect` / `detect run` automatically writes a phase photometric audit
  next to the observations output.
- `calibrate run` automatically writes `phase_photometric_audit.json` in the
  calibration output directory.
- If the audit is not `ready`, the detect payload is downgraded to `partial`.
- If calibration itself is `ready` but the audit is not `ready`, the calibration
  manifest status is downgraded to `partial`.

The detector still runs so its diagnostics remain available. The audit prevents
bad exposure from being silently treated as a clean detection/calibration run.

## Current Hardware Example

For `captures/local/hardware_phase_session_1080p_view1`, the automatic audit
reports:

- `white_clip_max_pct`: 0.2199%
- `black_clip_max_pct`: 16.9299%
- failed gate: `black_clip_ok`
- status: `partial`

This means the latest capture avoided white clipping but became too dark.
