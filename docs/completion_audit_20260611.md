# CameraCalibLab Rebuild Completion Audit

Date: 2026-06-11

## Verdict

The rebuild is substantially implemented, but the full objective is not yet proven complete.

The core contract-first architecture, plugin registries, target/detector/solver/method split, synthetic experiments, report artifacts, review UI, capture audit/detect handoff, and runtime package export are implemented and covered by automated smoke tests.

The remaining blockers for calling the rebuild complete are:

1. The architecture document calls for local OpenCV/Qt-style capture GUI workflows. Current Python app modules are workflow wrappers, and the review surface is a Bun browser UI, not a local desktop capture GUI with live preview, keyboard capture, fullscreen target coordination, and review annotations.
2. The method-comparison protocol requires local real-data comparisons before migration completion. Current tests cover synthetic and dry-run local capture paths, but not real USB camera datasets.
3. The CLI examples in the architecture include `detect run`, `calibrate run`, and `compare mono/stereo` surfaces. The current CLI supports target generation, passive capture, capture audit/detect, experiments, and package export/verify, but the named compare/calibrate surfaces are not yet first-class commands.

## Current Evidence

- Current HEAD during audit: `e6ad1d6`.
- `uv run camera-calib-lab plugins list` reports:
  - targets: `charuco.board`, `checkerboard.board`, `circle_grid.board`, `phase.screen`
  - detectors: `charuco.opencv`, `checkerboard.opencv`, `circle_grid.opencv`, `phase.multifrequency_decode`
  - solvers: `mono.opencv_intrinsics`, `stereo.opencv_extrinsics`
  - methods: passive mono/stereo, circle-grid mono, and phase mono/stereo method IDs
  - simulator: `synthetic.session`
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed.
- `uv run pytest -q` passed: 33 tests.
- `cd frontend/review && bun test && bun run build` passed: 3 Bun tests and browser bundle build.
- `rg -n "not_ported|NotImplemented|TODO|pass$|skeleton|not implemented" src docs README.md frontend/review` produced no matches after the GUI/refinement cleanup.

## Requirement Audit

| Requirement | Evidence | Status |
|---|---|---|
| Standalone uv Python project | `pyproject.toml`, `uv run` commands, package script `camera-calib-lab` | Achieved |
| TypeScript/Bun frontend project | `frontend/review/package.json`, `bun test`, `bun run build` | Achieved for review UI |
| Contract-first artifacts | `contracts/` dataclasses and JSON serialization; tests in `tests/unit/test_contracts.py` | Achieved |
| Plugin registry model | `registries/`, built-in loader, `plugins list` command | Achieved |
| Targets separated from detection/solving | `targets/{checkerboard,charuco,circle_grid,phase}` and detector modules | Achieved |
| Detectors produce `ObservationSet` before solving | checkerboard, ChArUco, circle grid, and phase detector tests and experiments | Achieved |
| Solvers consume observations, not images | mono/stereo solver modules consume `ObservationSet`; experiment runner writes observations before calibration | Achieved |
| Mono and stereo topology split | `solvers/mono/opencv_intrinsics.py`, `solvers/stereo/opencv_extrinsics.py`, `methods/mono`, `methods/stereo` | Achieved |
| Circle grid plugin no longer filename-only | `circle_grid.board`, `circle_grid.opencv`, `circle_grid.mono.opencv`, integration tests | Achieved |
| Passive rendered synthetic experiments | rendered mono/stereo configs and integration tests | Achieved |
| Phase target and decode path | `phase.screen`, generated assets, warped phase decode experiment | Achieved |
| Imaging-chain simulation layer | `simulation/imaging_chain.py`, unit tests | Achieved |
| Prediction report layer | `simulation/prediction.py`, `prediction.json`, unit/integration tests | Achieved |
| Reports and review artifacts | `summary.md`, `review.html`, `ranking.csv`, `ranking.svg`, overlay writer, tests | Achieved |
| Runtime package export and verify | package export/verify code and integration test, OpenCV YAML output | Achieved |
| Local capture audit/detect handoff | `capture passive`, `capture audit`, `capture detect`, integration test | Achieved for dry-run/local layout |
| Local OpenCV/Qt-style capture GUI | Python app wrappers exist, but no live desktop preview/fullscreen synchronized capture UI | Incomplete |
| Real USB camera method comparisons | No hardware-backed real dataset evidence in this repo | Incomplete |
| Named compare/calibrate CLI surfaces | Config files and experiment runner exist, but example `compare`/`calibrate` commands are not first-class CLI paths | Partial |

## Image Data Flow Verification

Implemented flow:

```text
target generator or camera/simulation frames
  -> CaptureSession / generated experiment session
  -> capture audit or detector plugin
  -> ObservationSet
  -> mono/stereo solver
  -> metrics/ranking/prediction
  -> summary, HTML review, package export
```

Concrete examples:

- `target generate --target checkerboard.board|charuco.board|circle_grid.board|phase.screen` writes target assets.
- `capture passive --dry-run` writes standard capture session files.
- `capture audit` validates captured sessions.
- `capture detect` runs the configured detector and writes observations.
- `experiment run` writes config, manifest, result, summary, prediction, review HTML, rankings, observations, calibration artifacts, and ground-truth comparison metrics for synthetic runs.
- `package export` writes JSON package artifacts and `calibration_opencv.yaml`.

## Completion Decision

Do not mark the active rebuild goal complete yet.

The next implementation work should focus on one of:

1. Add first-class `calibrate` and `compare` CLI commands that wrap the existing experiment/method infrastructure.
2. Implement the local desktop capture GUI requirement or explicitly revise the architecture document if the Bun review UI is now the intended GUI scope.
3. Add real-data comparison fixtures or a documented hardware validation protocol with saved results.
