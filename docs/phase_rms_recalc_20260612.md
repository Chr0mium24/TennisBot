# Phase RMS Recalculation

Date: 2026-06-12

## Commands

Rendered simulator:

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/rendered_phase_mono_smoke.yaml \
  --output runs/experiments/rendered_phase_mono_smoke_recalc
```

Hardware 1080p single view:

```bash
uv run camera-calib-lab detect run \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --method phase.mono.photometric_candidate_reprojection \
  --output runs/hardware/hardware_phase_session_1080p_view1_photometric_recalc/observations.json

uv run camera-calib-lab calibrate run \
  --session captures/local/hardware_phase_session_1080p_view1 \
  --method phase.mono.photometric_candidate_reprojection \
  --output runs/hardware/hardware_phase_session_1080p_view1_photometric_recalc/calibration
```

Hardware 3-view session:

```bash
uv run camera-calib-lab compare mono \
  --session captures/local/hardware_phase_session \
  --methods phase.mono.reprojection.strict,phase.mono.reprojection.relaxed,phase.mono.photometric_candidate_reprojection \
  --output runs/hardware/hardware_phase_session_phase_recalc
```

## Rendered Phase Simulator Result

Source: `runs/experiments/rendered_phase_mono_smoke_recalc/result.json`

| Method | Status | Accepted views | Calibration / validation RMS | Decode RMS | Notes |
|---|---|---:|---:|---:|---|
| `phase.mono.reprojection.strict` | ready | 6 | `0.358707 px` | `0.368313 px` | Full-image phase decode. |
| `phase.mono.photometric_candidate_reprojection` | ready | 6 | `0.318635 px` | `0.282862 px` | Source-space ROI refinement with coarse fallback. |

The new real-path ROI refinement improves the rendered camera-session calibration RMS by about `11.17%`.

## Hardware 1080p Single-View Result

Session: `captures/local/hardware_phase_session_1080p_view1`

This capture has only one view, so mono camera calibration RMS cannot be computed. `mono.opencv_intrinsics` requires at least 3 accepted views.

Strict detector:

- Accepted views: `0 / 1`
- Mean decode error: `31.495556 px`
- Max decode error: `48.908313 px`
- Gate: `48.000000 px`
- Rejection: `phase decode max error 48.908px exceeds gate 48.000px`

Relaxed detector:

- Accepted views: `1 / 1`
- Mean decode error: `31.495556 px`
- Max decode error: `48.908313 px`
- Gate: `96.000000 px`
- Calibration RMS: not available because there is only one view.

ROI-refined detector:

- Accepted views: `0 / 1`
- Accepted/refined points: `0 / 24`
- Calibration RMS: not available.
- Rejection: `photometric refinement accepted 0 points, need 6`

Photometric audit:

- Status: `partial`
- Failed gate: `black_clip_ok`
- `black_clip_max_pct = 16.929929`
- `white_clip_max_pct = 0.219859`

## Hardware 3-View Result

Session: `captures/local/hardware_phase_session`

Source: `runs/hardware/hardware_phase_session_phase_recalc/result.json`

| Method | Status | Accepted views | Calibration / validation RMS | Point count |
|---|---|---:|---:|---:|
| `phase.mono.reprojection.strict` | ready | 3 | `28.928188 px` | 72 |
| `phase.mono.reprojection.relaxed` | ready | 3 | `28.928188 px` | 72 |
| `phase.mono.photometric_candidate_reprojection` | blocked | 0 | null | 0 |

ROI-refined detector rejection details:

| View | Accepted refined points | Rejected points | Residual RMS | Used refined points | Reason |
|---|---:|---:|---:|---:|---|
| `view001` | 1 | 23 | `0.095637` | 1 | Need at least 6 accepted refinement points. |
| `view002` | 1 | 23 | `0.034449` | 1 | Need at least 6 accepted refinement points. |
| `view003` | 2 | 22 | `0.088315` | 1 | Need at least 6 accepted refinement points. |

## Read

The recalculation gives two different answers:

1. On the rendered phase simulator, the real-path ROI refinement is connected and improves RMS from `0.358707 px` to `0.318635 px`.
2. On the existing hardware captures, the old data is not good enough for the ROI-refined detector:
   - the single 1080p view cannot produce calibration RMS because it has only one view;
   - the 3-view session still calibrates at `28.928188 px` with strict/relaxed decode;
   - the ROI-refined detector blocks because too few points pass the per-point gate.

The current hardware RMS to trust for the old 3-view capture is therefore still `28.928188 px`, not a refined RMS. New hardware capture or a more tolerant real-image ROI model is needed before the real path can demonstrate the simulator improvement.
