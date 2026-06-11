# Rendered Phase Simulator

Date: 2026-06-12

## Why This Was Added

The old phase synthetic path only generated phase target images or a single homography-warped asset set. That was enough for detector smoke tests, but it did not match the checkerboard simulator shape because it skipped a camera-level multi-view capture session.

The new simulator adds a full mono phase capture route:

1. Generate XY multi-frequency phase source frames.
2. Define a physical screen plane in meters.
3. Project the screen through a pinhole camera for each view.
4. Warp every phase frame into the camera image.
5. Optionally apply PSF, exposure, gamma, black level, and noise.
6. Write a normal `CaptureSession` with per-view `phase_00.png` to `phase_15.png`.
7. Run the same detector and mono solver path used by real phase captures.

## New Experiment Source

`synthetic_rendered_phase` is now supported by the experiment runner for mono phase methods.

Definition:

- `experiments/definitions/rendered_phase_mono_smoke.yaml`

Main artifacts:

- `runs/experiments/rendered_phase_mono_smoke/artifacts/rendered_phase_sessions/phase_mono_reprojection_strict/session.json`
- `runs/experiments/rendered_phase_mono_smoke/artifacts/rendered_phase_sessions/phase_mono_reprojection_strict/capture_manifest.json`
- `runs/experiments/rendered_phase_mono_smoke/artifacts/rendered_phase_sessions/phase_mono_reprojection_strict/render_ground_truth.json`
- `runs/experiments/rendered_phase_mono_smoke/artifacts/rendered_phase_sessions/phase_mono_reprojection_strict/cam1/view001/phase_00.png`
- `runs/experiments/rendered_phase_mono_smoke/artifacts/phase_mono_reprojection_strict_observations.json`
- `runs/experiments/rendered_phase_mono_smoke/artifacts/phase_mono_reprojection_strict_calibration.json`

## Result

Command:

```bash
uv run camera-calib-lab experiment run \
  --config experiments/definitions/rendered_phase_mono_smoke.yaml \
  --output runs/experiments/rendered_phase_mono_smoke
```

Result:

- Status: `ready`
- Method: `phase.mono.reprojection.strict`
- Accepted views: `6 / 6`
- Detection success rate: `1.0`
- Decode center RMS: `0.368313 px`
- Calibration / validation RMS: `0.358707 px`
- Max per-view RMS: `0.403188 px`
- Focal relative error against simulator truth: `0.007940`

## Architecture Conclusion

The real route is now easier to compare with the high-precision synthetic route, but it is still not the same algorithmic path.

Current real/rendered route:

```text
phase frames
-> phase photometric audit gate for hardware sessions
-> multifrequency full-image decode
-> phase control-point observations
-> mono.opencv_intrinsics
-> calibration result
```

High-precision `.001 RMS` route:

```text
synthetic local ROI patches
-> defocus/gamma/exposure candidate rendering
-> photometric candidate refinement
-> refined control-point observations
-> solver validation
```

Changing the real route to use the `.001 RMS` photometric refinement is the better direction, but it should be done as a detector refinement stage, not by replacing the whole capture/session architecture. The clean target route is:

```text
phase frames
-> audit gate
-> coarse full-image phase decode as seed
-> per-control-point ROI photometric refinement
-> per-point residual gate
-> mono.opencv_intrinsics
```

This simulator provides the missing test harness for that migration because it can now render camera-level phase sessions and expose the current full-image decode error before and after the ROI refinement is connected.
