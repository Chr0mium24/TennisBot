# BallTrajectoryLab

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

BallTrajectoryLab is the standalone workspace for stereo trajectory reconstruction,
landing prediction, and trajectory report generation.

It was split out from `/home/cr/Codes/TennisBotCV` so the main project can stay
focused on runtime integration instead of offline evaluation workflows.

## Scope

- Stereo geometry evaluation helpers
- 3D projectile prediction
- Runtime stereo calibration loading and rectification helpers
- Stereo frame datasets, pairing/fusion, and overlay rendering
- Ball state and prediction data models
- Interactive HTML trajectory report generation
- Future filter/model comparison experiments

Out of scope:

- Camera calibration capture or solving
- Detector labeling or training
- Board camera service management
- Browser/ROS simulation source code

## Development

Use `uv`:

```bash
uv sync
uv run python -c "from ball_trajectory_lab import ProjectilePredictor3D; print(ProjectilePredictor3D)"
```

Generate an HTML report:

```bash
uv run python scripts/generate_trajectory_html.py \
  --trajectory-csv path/to/trajectory.csv \
  --output path/to/report.html
```

## Migrated Sources

The initial standalone split copied these files from TennisBotCV:

- `packages/tennisbotcv/src/tennisbotcv/predictor_3d.py`
- `packages/tennisbotcv/src/tennisbotcv/state_estimator_3d.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_calib.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_datasets.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_fusion.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_geometry.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_render.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_types.py`
- `packages/tennisbotcv/src/tennisbotcv/types.py`
- `packages/tennisbotcv/src/tennisbotcv/config.py`
- `packages/tennisbotcv/src/tennisbotcv/logging_utils.py`
- `scripts/eval/stereo_eval_geometry.py`
- `scripts/eval/generate_trajectory_html.py`

## Artifact Contract

Future trajectory report packages should contain:

- `manifest.json`
- `README.md`
- input detection/geometry summaries
- generated report files
- validation metrics
- reproduction commands
