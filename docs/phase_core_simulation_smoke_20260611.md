# Phase Core And Simulation Smoke Test

Date: 2026-06-11

## Goal

Check whether the current core phase method and synthetic calibration simulations still run end to end.

## Test Commands

```bash
uv run pytest \
  tests/test_calibration_phase_decode.py \
  tests/test_phase_pattern_rehearsal.py \
  tests/test_phase_target_schema.py \
  tests/test_phase_multifrequency_assets.py \
  tests/test_phase_capture_sequence_validator.py \
  tests/test_calibration_imaging.py

uv run pytest \
  tests/test_phase_capture_route_runner.py \
  tests/test_phase_capture_route_preflight.py \
  tests/test_phase_capture_real_calibration.py \
  tests/test_phase_capture_stereo_calibration.py \
  tests/test_phase_calibration_package_verifier.py

uv run pytest \
  tests/test_calibration_cli.py::test_calibration_cli_runs_phase_pattern_smoke \
  tests/test_calibration_cli.py::test_calibration_cli_runs_phase_grid_reprojection_smoke \
  tests/test_calibration_cli.py::test_calibration_cli_runs_phase_fullboard_photometric_smoke \
  tests/test_calibration_cli.py::test_calibration_cli_runs_phase_reprojection_validation_sweep_smoke
```

```bash
uv run python scripts/calibration/calibration_cli.py experiment phase-pattern \
  --output runs/local_phase_core_smoke_20260611/phase_pattern \
  --defocus-radii 0 \
  --repeats 1 \
  --no-images

uv run python scripts/calibration/calibration_cli.py experiment phase-grid-reprojection \
  --output runs/local_phase_core_smoke_20260611/phase_grid \
  --width 480 \
  --height 270 \
  --cols 4 \
  --rows 3 \
  --num-views 3 \
  --refine-rounds 0 \
  --no-shot-noise

uv run python scripts/calibration/calibration_cli.py experiment phase-reprojection-validation-sweep \
  --output runs/local_phase_core_smoke_20260611/phase_validation_sweep \
  --width 480 \
  --height 270 \
  --cols 4 \
  --rows 3 \
  --num-views 3 \
  --repeats 1 \
  --scenarios simple \
  --cross-validation-folds 0 \
  --refine-rounds 0 \
  --no-shot-noise

uv run python scripts/calibration/calibration_cli.py experiment phase-fullboard-photometric \
  --output runs/local_phase_core_smoke_20260611/phase_fullboard \
  --width 320 \
  --height 180 \
  --cols 4 \
  --rows 3 \
  --board-spacing 55 \
  --board-margin 45 \
  --no-images \
  --no-shot-noise \
  --optimization-scales 0.5 \
  --residual-stride 8 \
  --grid-validation-patch 32

uv run python scripts/calibration/calibration_cli.py route fixture \
  --manifest runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json \
  --output runs/local_phase_core_smoke_20260611/route_fixture \
  --views 8 \
  --image-width 1280 \
  --image-height 720 \
  --allow-existing-output
```

## Results

| Check | Result |
|---|---|
| Core phase/render/schema/imaging pytest group | 13 passed |
| Route/preflight/real mono/stereo/package pytest group | 14 passed |
| CLI phase simulation pytest smoke group | 4 passed |
| `phase-pattern` CLI | ready |
| `phase-grid-reprojection` CLI | ready |
| `phase-reprojection-validation-sweep` CLI | partial |
| `phase-fullboard-photometric` CLI | ready |
| `route fixture` CLI | ready, readiness ready |

## Key Metrics

`phase-pattern` local ROI smoke:

- `phase_circular_grating` center RMS: `0.000737 px`
- `phase_concentric_lowfreq` center RMS: `0.000722 px`
- `phase_fringe_xy` center RMS: `0.001147 px`
- all listed phase methods had `0` failures in this one-repeat smoke.

`phase-grid-reprojection` smoke:

- status: `ready`
- views: `3`
- points per view: `12`
- oracle calibration RMS: `0.000006 px`
- coarse / phase method calibration RMS: `0.082148 px`

`phase-fullboard-photometric` smoke:

- status: `ready`
- photometric residual RMS improved from `0.036953` to `0.025879`
- center RMS improved from `1.948809 px` to `0.594727 px`
- geometry gate passed
- independent phase grid consistency gate failed in this small smoke because board RMS remained above the absolute gate.

`phase-reprojection-validation-sweep` smoke:

- status: `partial`
- the command completed, but the scenario was not accepted because the candidate method did not improve over baseline in this tiny 3-view, 1-repeat smoke.
- calib RMS ratio: `1.000000`
- fx std ratio: `1.000000`

`route fixture`:

- status: `ready`
- readiness: `ready`
- route return code: `0`
- package: `ready accepted=True`
- package artifacts exist: `left_intrinsics.json`, `right_intrinsics.json`, `stereo_calibration.json`, `opencv_stereo.yml`

## Notes

The first route fixture attempt at `480x270`, and then `960x540`, failed before route execution because a synthetic target pose was out of frame. Re-running at `1280x720` passed. That is a fixture sizing/visibility constraint, not a phase decoder or calibration solver crash.

## Conclusion

The current core phase methods and synthetic simulation routes can run. The strongest end-to-end signal is the `route fixture` result: generated two-camera phase captures passed through route execution, readiness, packaging, and package verification. The `phase-reprojection-validation-sweep` remains a partial diagnostic in the minimal smoke configuration because it did not show candidate improvement over baseline.
