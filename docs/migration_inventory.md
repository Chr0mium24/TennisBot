# BallTrajectoryLab Migration Inventory

Date: 2026-06-11

## Copied From TennisBotCV

- Runtime prediction model: `packages/tennisbotcv/src/tennisbotcv/predictor_3d.py`
- Runtime state estimator: `packages/tennisbotcv/src/tennisbotcv/state_estimator_3d.py`
- Stereo calibration loader/rectifier: `packages/tennisbotcv/src/tennisbotcv/stereo_calib.py`
- Stereo dataset, fusion, geometry, and render helpers: `packages/tennisbotcv/src/tennisbotcv/stereo_datasets.py`, `stereo_fusion.py`, `stereo_geometry.py`, `stereo_render.py`
- Shared trajectory/state dataclasses: `packages/tennisbotcv/src/tennisbotcv/stereo_types.py`
- Detection dataclass dependency: `packages/tennisbotcv/src/tennisbotcv/types.py`
- Lightweight config/logging helpers: `packages/tennisbotcv/src/tennisbotcv/config.py`, `logging_utils.py`
- Stereo evaluation helpers: `scripts/eval/stereo_eval_geometry.py`
- HTML trajectory report generator: `scripts/eval/generate_trajectory_html.py`

## Import Adjustments

- `tennisbotcv.stereo_types` changed to `ball_trajectory_lab.stereo_types`
- `tennisbotcv.types` changed to `ball_trajectory_lab.types`
- Other `tennisbotcv.*` imports changed to `ball_trajectory_lab.*`

## Not Copied

- Detector training or label tooling
- Camera calibration tooling
- Board service code
- TennisWeb simulation frontend source

## Next Cleanup In TennisBotCV

- Replace direct trajectory source ownership with this package or exported artifacts.
- Keep only narrow runtime adapters in the integration repository.
