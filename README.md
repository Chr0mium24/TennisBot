# BallTrajectoryLab

BallTrajectoryLab is the standalone workspace for stereo trajectory reconstruction,
landing prediction, and trajectory report generation.

It was split out from `/home/cr/Codes/TennisBotCV` so the main project can stay
focused on runtime integration instead of offline evaluation workflows.

## Scope

- Stereo geometry evaluation helpers
- 3D projectile prediction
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

The initial seed copied these files from TennisBotCV:

- `packages/tennisbotcv/src/tennisbotcv/predictor_3d.py`
- `packages/tennisbotcv/src/tennisbotcv/stereo_types.py`
- `packages/tennisbotcv/src/tennisbotcv/types.py`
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
