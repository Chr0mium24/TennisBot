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
- Methods: `phase.mono.reprojection.strict`, `phase.mono.photometric_candidate_reprojection`
- Accepted views: `6 / 6`
- Detection success rate: `1.0`
- Strict decode center RMS: `0.368313 px`
- Strict calibration / validation RMS: `0.358707 px`
- Source-space ROI photometric decode center RMS: `0.282862 px`
- Source-space ROI photometric calibration / validation RMS: `0.318635 px`
- Source-space ROI photometric max per-view RMS: `0.371286 px`
- Source-space ROI photometric focal relative error against simulator truth: `0.008096`

## Architecture Conclusion

The real/rendered route now includes a source-space ROI refinement detector, but it is still not the same algorithmic path as the high-precision synthetic route.

Current strict real/rendered route:

```text
phase frames
-> phase photometric audit gate for hardware sessions
-> multifrequency full-image decode
-> phase control-point observations
-> mono.opencv_intrinsics
-> calibration result
```

Current ROI-refined real/rendered route:

```text
phase frames
-> phase photometric audit gate for hardware sessions
-> multifrequency full-image decode as coarse seed
-> rectify high-frequency phase frames back to source/screen coordinates
-> per-control-point source-space ROI phase refinement
-> per-point geometry safety gate with coarse fallback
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

The source-space ROI stage is now connected to the real detector path and improves the rendered camera-session baseline from `0.358707 px` to `0.318635 px`. It does not yet reproduce the `.001 px` synthetic photometric route because the synthetic route optimizes a local candidate model that is not identical to a global full-screen phase target.

The next clean target route is:

```text
phase frames
-> audit gate
-> coarse full-image phase decode as seed
-> per-control-point ROI photometric/camera model refinement
-> per-point residual gate
-> mono.opencv_intrinsics
```

This simulator provides the test harness for that migration because it can now render camera-level phase sessions and expose the current full-image decode error before and after the ROI refinement is connected.
