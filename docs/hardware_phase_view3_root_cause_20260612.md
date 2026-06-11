# Hardware Phase View003 Root Cause Notes

Date: 2026-06-12

## Scope

This note records the root-cause check for the real USB phase capture at
`captures/local/hardware_phase_session`, especially `cam1/view003`.

The question was why the real hardware calibration produced a large RMS, whether
the issue can be reproduced in simulation, how to optimize toward 0.1 px, and
whether a 1080p screen matters.

## Inputs

- Session: `captures/local/hardware_phase_session`
- Manifest views: `view001`, `view002`, `view003`
- Captured view folders present on disk: `view001` through `view006`
- Effective manifest frame set count: 3
- Phase frames per view: 16
- Captured image size: 3840 x 2160
- Phase asset size: 3840 x 2160
- Target grid: 6 x 4, 24 control points
- Phase pattern: `fringe_xy_multifrequency`
- High pitch: 28 px
- Low frequency multiplier: 4

## Commands

```bash
uv run camera-calib-lab capture detect \
  --session captures/local/hardware_phase_session \
  --detector phase.multifrequency_decode \
  --output runs/experiments/hardware_phase_view003/strict_observations.json

uv run camera-calib-lab calibrate run \
  --session captures/local/hardware_phase_session \
  --method phase.mono.reprojection.strict \
  --output runs/experiments/hardware_phase_view003/strict_calibration.json

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_pattern_sweep.yaml \
  --output runs/experiments/hardware_phase_root_cause/phase_pattern_sweep.json

uv run camera-calib-lab experiment run \
  --config experiments/definitions/phase_photometric_precision.yaml \
  --output runs/experiments/hardware_phase_root_cause/phase_photometric_precision.json
```

## Observed Hardware Result

`view003` is readable and accepted by the strict detector.

- `view003` detected points: 24 / 24
- `view003 mean_decode_error_px`: 35.6458
- `view003 mean_phase_reference_error_px`: 46.3134
- `view003 max_phase_reference_error_px`: 68.2094

Full three-view calibration also runs to completion.

- Accepted views: 3
- Point count: 72
- Calibration RMS: 28.9282 px
- Per-view RMS:
  - `view001`: 31.7927 px
  - `view002`: 29.5002 px
  - `view003`: 25.0894 px

## Root-Cause Checks

### Per-View Homography Residual

Each view was fit with an independent homography from target object coordinates
to detected image points.

- `view001 homography_rms`: 35.2750 px
- `view002 homography_rms`: 31.6888 px
- `view003 homography_rms`: 32.8454 px

This means the large RMS is already present before camera intrinsics solving.
The primary issue is detection/phase localization quality, not OpenCV
`calibrateCamera`.

### Phase Error Decomposition

The phase decoder error in source-coordinate pixels is large for all views.

- `view001 phase_err_rms`: 47.1463 source px
- `view002 phase_err_rms`: 50.8093 source px
- `view003 phase_err_rms`: 48.0106 source px

This is consistent with a systematic phase measurement/localization problem
rather than a single bad view.

### Brightness and Clipping

The captured frames show white-end clipping.

- White clipping near 252-255 is typically about 3% to 8% of all pixels.
- Black clipping is near 0%.

The four-step phase estimator assumes stable intensity response across phase
steps. White clipping, auto exposure, screen/camera gamma, and focus blur can all
bias wrapped phase estimation. The current real detector does not yet model this
photometrically.

### Detector Architecture Gap

The current real detector uses a one-shot flow:

1. Infer active screen quadrilateral from the phase sequence.
2. Project ideal source control centers into the camera image with that
   quadrilateral homography.
3. Sample local phase around each predicted point.
4. Map the decoded source-coordinate correction back through the same coarse
   homography.

This is not the same as the high-precision P0/P1 synthetic route. The high
precision route validates local ROI phase/photometric candidate fitting and
multiview validation, while the current real detector still depends heavily on a
coarse active-screen quadrilateral and a one-shot correction.

As a control, using only the inferred quadrilateral centers gives:

- Per-view constructed homography RMS: effectively 0 px
- Three-view calibration RMS: 0.6447 px

Adding the current phase decode points worsens the three-view calibration RMS to
28.9282 px, so the current phase correction is the main regression source on
this hardware session.

## Simulation Results

Existing synthetic baselines still pass the 0.1 px target.

### Phase Pattern Sweep

- Method: `phase.mono.reprojection.strict`
- Synthetic calibration RMS: 0.0660 px
- Caveat: this experiment bypasses real image rendering and detector plugins.

### Photometric Precision

- `phase.mono.reprojection.strict roi_center_rms_px`: 0.0314 px
- `phase.mono.photometric_candidate_reprojection roi_center_rms_px`: 0.000815 px
- Caveat: this validates local ROI photometric refinement, not the current full
  real-capture detector path.

### Ideal Display Scaling Check

A local simulation decoded ideal generated phase frames at multiple display
sizes.

- 3840 x 2160 asset: 2.66 source px RMS
- Ideal downscale to 1920 x 1080: 1.83 source px RMS
- Ideal downscale to 1280 x 720: 1.95 source px RMS

This is much smaller than the real hardware phase error of 47-51 source px.
Therefore a 1080p screen can reduce sampling margin, but it is not sufficient by
itself to explain the current 28.9 px calibration RMS.

### Native 1080p Asset Check

Directly generating native 1920 x 1080 phase assets is better than showing a 4K
asset scaled down to 1080p.

With the current full detector path, including active-quad inference:

- Native 1920 x 1080, pitch 28 px, margin 72 px: 0.9322 source px RMS
- Native 1920 x 1080, pitch 18 px, margin 72 px: 0.9297 source px RMS
- Native 1920 x 1080, pitch 14 px, margin 36 px: 0.9330 source px RMS
- Native 3840 x 2160, pitch 28 px, margin 72 px: 2.6621 source px RMS

With manifest geometry used directly, skipping active-quad inference:

- Native 1920 x 1080, pitch 28 px, margin 72 px: 0.2569 source px RMS
- Native 1920 x 1080, pitch 18 px, margin 72 px: 0.2592 source px RMS
- Native 1920 x 1080, pitch 14 px, margin 36 px: 0.2595 source px RMS
- Native 3840 x 2160, pitch 28 px, margin 72 px: 0.2564 source px RMS

This separates two effects:

- Native 1080p assets are preferable for a 1080p screen.
- The current ideal-detector floor is still dominated by active-quad inference
  and local sampling, not by the phase pattern resolution alone.

## Current Diagnosis

The most likely causes are, in order:

1. Real detector mismatch: the production hardware path still uses coarse
   screen-quad inference plus one-shot phase correction, not the high-precision
   photometric/ROI route validated in P0/P1.
2. Capture/display response problems: white clipping, possible auto exposure,
   display gamma, focus blur, and display scaling all bias phase estimation.
3. Display geometry uncertainty: the 4K phase asset is displayed on a likely
   1080p screen, but the manifest does not record the actual fullscreen display
   size, scaling mode, or monitor geometry.
4. Dataset size: only 3 valid manifest views are available. This is enough to
   run OpenCV mono calibration but weak for stable validation and outlier
   diagnosis.

## Optimization Plan Toward 0.1 px

P0 for real hardware:

- Add a hardware phase diagnostic that reports active quad, clipping,
  per-frame mean/std, phase-reference RMS, per-axis phase RMS, and per-view
  homography RMS.
- Record actual display size and scaling mode in the phase manifest.
- Add a capture mode that generates phase assets at the physical monitor
  resolution, for example 1920 x 1080 for a 1080p display.
- Lock camera exposure, gain, focus, white balance, and gamma if the device
  supports it.
- Reduce screen brightness or camera exposure until no frame has white clipping.
- Increase valid views from 3 to at least 8-12 with wider pose coverage.

P1 for real hardware:

- Replace the one-shot real detector with the P0/P1 route behavior:
  coarse quadrilateral/pose only seeds the search, then each control point is
  locally refined by ROI phase fitting.
- Enable photometric candidate fitting for real captured ROIs.
- Add robust per-point rejection and per-view residual gates before
  `calibrateCamera`.
- Add full-board dense phase residual validation, not only 24 sparse points.

Expected path:

- Clean capture settings and correct display resolution should plausibly move
  hardware RMS from 28.9 px into sub-pixel territory.
- Getting to 0.1 px likely requires the real detector to use ROI/photometric
  refinement, not only the current coarse quadrilateral one-shot decode.
