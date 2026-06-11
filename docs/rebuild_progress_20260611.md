# Rebuild Progress

Date: 2026-06-11

## Completed

- Initialized this directory as a git repository.
- Committed the cleaned seed baseline.
- Added root `uv` Python project metadata.
- Added the first `src/camera_calib_lab/` package structure.
- Added typed contracts for cameras, targets, sessions, observations, calibration results, experiment results, and runtime packages.
- Added internal registries for targets, detectors, solvers, methods, metrics, and simulators.
- Added initial built-in plugin ids for checkerboard, ChArUco, circle grid, and phase-screen workflows.
- Added default capture configs and first experiment definition files.
- Implemented the first real closed loop: synthetic mono observations -> OpenCV mono intrinsics solver -> standard experiment artifacts.

## Current State

The project now has the architectural structure needed to port real algorithms without preserving the old workflow-script architecture.

## Verification Results

Commands run on 2026-06-11:

```bash
uv sync
uv run pytest
uv run python -m py_compile $(rg --files -g '*.py' src tests)
uv run camera-calib-lab plugins list
uv run camera-calib-lab experiment run \
  --config experiments/definitions/synthetic_mono_smoke.yaml \
  --output runs/experiments/synthetic_mono_smoke
```

Results:

- `uv sync` completed successfully and generated the root `uv.lock`.
- `uv run pytest` passed: 8 tests.
- `py_compile` passed for all Python files under `src/` and `tests/`.
- `camera-calib-lab plugins list` reported built-in target, detector, solver, method, metric, and simulator ids.
- `synthetic_mono_smoke` wrote `config.yaml`, `manifest.json`, `result.json`, `summary.md`, and method artifacts.
- `synthetic_mono_smoke` status: `ready`.
- Primary metric: `validation_rms_px`.
- Current recommendation: `checkerboard.mono.opencv`.
- Current smoke RMS: `0.06601786012433561 px` for both checkerboard and ChArUco synthetic observation paths.
- `synthetic_stereo_smoke` wrote `config.yaml`, `manifest.json`, `result.json`, `summary.md`, and method artifacts.
- `synthetic_stereo_smoke` status: `ready`.
- Stereo primary metric: `rectification_y_p95_px`.
- Current stereo recommendation: `charuco.stereo.opencv`.
- Current stereo smoke RMS proxy: `0.08279818414547978 px` for both ChArUco and phase synthetic observation paths.
- `camera-calib-lab target generate --target charuco.board` generated a ChArUco PNG and metadata JSON.
- `charuco.opencv` now detects generated ChArUco images and emits an `ObservationSet`.
- `uv run pytest` passed after ChArUco target/detector work: 11 tests.
- `camera-calib-lab target generate --target checkerboard.board` generated a checkerboard PNG and metadata JSON.
- `checkerboard.opencv` now detects generated checkerboard images and emits an `ObservationSet`.
- `uv run pytest` passed after checkerboard target/detector work: 13 tests.
- `rendered_passive_mono_smoke` now generates warped checkerboard and ChArUco images, runs detector plugins, solves mono intrinsics, and writes the standard artifact contract.
- `rendered_passive_mono_smoke` status: `ready`.
- Rendered passive smoke detection success rate: `1.0` for checkerboard and ChArUco.
- Rendered passive smoke validation RMS: `2.4457252715925075 px` for checkerboard and `2.4751411412193693 px` for ChArUco.
- `uv run pytest` passed after rendered passive smoke work: 14 tests.
- Runtime package export now reads an experiment recommendation and writes `package.json`, `calibration.json`, `stereo.json` or `mono.json`, `verification.json`, and `summary.md`.
- `camera-calib-lab package export --run runs/experiments/synthetic_stereo_smoke --output calibration_packages/synthetic_stereo_smoke` completed with status `ready`.
- `camera-calib-lab package verify --package-dir calibration_packages/synthetic_stereo_smoke` accepted the exported package.
- `uv run pytest` passed after runtime package export work: 15 tests.
- Stereo solver now computes explicit bidirectional epipolar point-to-line RMS and rectified y-residual p95 instead of reusing stereo RMS as a proxy.
- Current synthetic stereo explicit metrics: `epipolar_rms_px=0.10753720974694299`, `rectification_y_p95_px=0.20814819335937484`, `stereo_rms_px=0.08279818414547978`.
- `rendered_passive_stereo_smoke` now generates paired warped checkerboard and ChArUco images, runs detector plugins for left/right images, solves stereo calibration, and writes the standard artifact contract.
- `rendered_passive_stereo_smoke` status: `ready`.
- Rendered passive stereo detection success rate: `1.0` for checkerboard and ChArUco.
- Rendered passive stereo checkerboard metrics: `accepted_pairs=8`, `stereo_rms_px=3.975342636584425`, `epipolar_rms_px=0.7761608607410508`, `rectification_y_p95_px=1.7857185363769525`, `baseline_m=0.21243554775649637`.
- Rendered passive stereo ChArUco metrics: `accepted_pairs=8`, `stereo_rms_px=2.9751005003820414`, `epipolar_rms_px=0.5864054852476189`, `rectification_y_p95_px=2.621224975585936`, `baseline_m=0.190600760343538`.
- Current rendered passive stereo recommendation: `checkerboard.stereo.opencv`.
- `uv run pytest` passed after rendered passive stereo smoke work: 16 tests.
- Documentation was pruned to keep only current architecture, experiment/protocol, simulation, and rebuild progress documents.
- Phase target generation is now behind the `phase.screen` target plugin and writes a reusable asset directory with `manifest.json`, `display.html`, `summary.md`, and ordered frame PNGs.
- `camera-calib-lab target generate --target phase.screen --output runs/phase_target_assets_smoke --width 640 --height 360` completed with status `ready`, 16 generated frames, and 24 control points.
- `phase.multifrequency_decode` is now a real detector plugin for generated multi-frequency XY phase sequences and emits a standard `ObservationSet`.
- `uv run pytest tests/integration/test_phase_target_and_detection.py` passed: 2 tests.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed after phase plugin work.
- `uv run pytest` passed after phase plugin work: 18 tests.
- `phase_decode_smoke` now runs generated phase assets through `phase.multifrequency_decode` and writes the standard experiment files plus phase observations.
- `phase_decode_smoke` status: `ready`.
- Current phase decode metrics: `detection_success_rate=1.0`, `decode_center_rms_px=0.20088790804125098`, `decode_p95_px=0.401147601029551`.
- `uv run pytest tests/integration/test_phase_decode_experiment.py` passed: 1 test.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed after phase experiment work.
- `uv run pytest` passed after phase experiment work: 19 tests.
- Rendered passive mono/stereo smokes now use a pinhole camera plane-projection renderer and write `*_render_ground_truth.json` artifacts with camera matrix, pose, and projected target quad metadata.
- Stereo solver now matches left/right points by shared observation ids, so ChArUco stereo calibration can handle different visible corner subsets per camera.
- Current camera-model rendered passive mono metrics: checkerboard `validation_rms_px=0.633867231150349`, ChArUco `validation_rms_px=0.9195887412705271`, both with `detection_success_rate=1.0`.
- Current camera-model rendered passive stereo metrics: checkerboard `rectification_y_p95_px=0.4879371643066406`, `epipolar_rms_px=0.6289941279319754`, `baseline_m=0.14842935097239676`; ChArUco `rectification_y_p95_px=0.8617698669433599`, `epipolar_rms_px=1.0662597374370342`, `baseline_m=0.15203939233999017`.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after camera-model rendered passive work: 19 tests.
- `phase_decode_smoke` now uses a warped homography capture model instead of generated-screen identity geometry.
- Warped phase manifests record `phase_reference_px` and `source_to_image_homography`; `phase.multifrequency_decode` decodes source phase coordinates and maps them back to image points for the `ObservationSet`.
- Current warped phase decode metrics: `detection_success_rate=1.0`, `decode_center_rms_px=0.37143941016085535`, `decode_p95_px=0.6174018746818767`.
- `uv run pytest tests/integration/test_phase_target_and_detection.py tests/integration/test_phase_decode_experiment.py` passed after warped phase work: 3 tests.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after warped phase work: 19 tests.
- Rendered passive experiment metrics now include camera-model ground-truth comparisons.
- Current mono ground-truth comparison: checkerboard `gt_focal_relative_error=0.14548557410521681`, `gt_principal_point_error_px=81.46523613594889`; ChArUco `gt_focal_relative_error=0.4826170903838114`, `gt_principal_point_error_px=63.28552216566016`.
- Current stereo ground-truth comparison: checkerboard `gt_baseline_error_m=0.028429350972396766`, `gt_baseline_relative_error=0.2369112581033064`; ChArUco `gt_baseline_error_m=0.032039392339990175`, `gt_baseline_relative_error=0.2669949361665848`.
- `uv run pytest tests/integration/test_rendered_passive_mono_experiment.py tests/integration/test_rendered_passive_stereo_experiment.py` passed after ground-truth comparison work: 2 tests.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after ground-truth comparison work: 19 tests.
- Local passive capture is now wired through `camera-calib-lab capture passive`.
- `camera-calib-lab capture passive --config configs/default_checkerboard_capture.yaml --output captures/local/checkerboard_session --views 2 --dry-run` completed with status `ready`, wrote `manifest.json`, `session.json`, `summary.md`, and two passive frame files.
- `uv run pytest tests/integration/test_capture_passive_cli.py` passed after capture CLI work: 1 test.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after capture CLI work: 20 tests.
- Captured passive sessions can now be audited and handed to detector plugins through `camera-calib-lab capture audit` and `camera-calib-lab capture detect`.
- The checkerboard dry-run capture now writes camera-sized target frames, so session camera metadata and audited image sizes stay consistent.
- `camera-calib-lab capture audit --session captures/local/checkerboard_session --output captures/local/checkerboard_session/audit.json` completed with status `ready`, `missing_frame_count=0`, and `unreadable_frame_count=0`.
- `camera-calib-lab capture detect --session captures/local/checkerboard_session --output captures/local/checkerboard_session/observations.json` completed with status `ready`, `view_count=2`, and `accepted_view_count=2`.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after capture audit/detect handoff work: 20 tests.
- Runtime package export now writes `calibration_opencv.yaml` alongside JSON artifacts.
- OpenCV YAML export includes mono camera matrices/distortion or stereo left/right intrinsics, distortion, rotation, translation, essential, and fundamental matrices where available.
- `camera-calib-lab package export --run runs/experiments/synthetic_stereo_smoke --output calibration_packages/synthetic_stereo_smoke` completed with `calibration_opencv.yaml` accepted by OpenCV FileStorage.
- `camera-calib-lab package verify --package-dir calibration_packages/synthetic_stereo_smoke --output calibration_packages/synthetic_stereo_smoke_verify` completed with `opencv_yaml.accepted=true`.
- `uv run pytest tests/integration/test_runtime_package_export.py` passed after OpenCV YAML package work: 1 test.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after OpenCV YAML package work: 20 tests.
- Added a TypeScript/Bun static review UI under `frontend/review`.
- The review UI loads CameraCalibLab JSON artifacts in the browser and renders experiment, package, verification, capture, observation, and calibration summaries with metric tables and raw JSON detail.
- `cd frontend/review && bun run build` completed successfully and generated the review app bundle.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest` passed after review UI work: 20 tests.
- Added Bun smoke tests for review artifact classification and summary facts.
- `cd frontend/review && bun test` passed: 2 tests.
- `cd frontend/review && bun run build` passed after review smoke coverage.
- Review UI capture manifests now render an image preview grid for frame paths such as `captures/local/.../image.png`.
- Review UI includes a local Bun static server so `/captures/...`, `/runs/...`, and the built UI can be served from the repository root.
- `cd frontend/review && bun test` passed after image preview work: 3 tests.
- `cd frontend/review && bun run build` passed after image preview work.
- `cd frontend/review && bun ./scripts/serve.ts` served `http://localhost:4173/frontend/review/dist/index.html` successfully during smoke verification.
- `circle_grid.board` now generates printable black-on-white circle-grid PNG targets and sidecar metadata through the target plugin layer.
- `circle_grid.opencv` now detects generated circle-grid frames with OpenCV `findCirclesGrid` and emits the standard `ObservationSet` contract.
- `camera-calib-lab target generate --target circle_grid.board --output runs/targets/circle_grid.png --spacing-px 72 --margin-px 72` completed and wrote an `864x648` target image.
- `uv run pytest tests/integration/test_circle_grid_target_and_detection.py -q` passed after circle-grid target/detector work: 2 tests.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` and `uv run pytest -q` passed after circle-grid target/detector work: 22 tests.
- Report modules now replace the remaining report placeholders with static experiment HTML review, ranking CSV/SVG, and detection overlay writers.
- Experiment runs now write `review.html`, `artifacts/ranking.csv`, and `artifacts/ranking.svg`, and expose generated files through both `result.json` artifacts and `manifest.json` reports.
- `uv run pytest tests/unit/test_reports.py tests/integration/test_synthetic_mono_experiment.py -q` passed after report module work: 4 tests.
- `camera-calib-lab experiment run --config experiments/definitions/synthetic_mono_smoke.yaml --output runs/experiments/synthetic_mono_smoke` returned populated calibration, observation, ranking, and HTML review artifact entries.
- Simulation imaging-chain support now applies configurable Gaussian blur, motion blur, exposure, gamma, sensor noise, JPEG compression, and screen-refraction distortion to rendered images.
- Simulation prediction support now produces readiness/failure-probability reports from experiment metrics and writes `prediction.json` for experiment runs.
- Current `synthetic_mono_smoke` prediction: `best_method=checkerboard.mono.opencv`, `overall_readiness_score=0.9876141174376506`, `overall_failure_probability=0.012385882562349404`.
- `uv run pytest tests/unit/test_simulation_prediction_and_imaging.py tests/integration/test_synthetic_mono_experiment.py -q` passed after simulation prediction/imaging work: 4 tests.
- Python app wrappers now expose the Bun review UI manifest/serve command and a phase-capture app workflow that writes standard phase assets.
- Refinement modules now provide OpenCV mono intrinsic refinement with an intrinsic guess and robust residual-ball outlier masking.
- The registered `synthetic.session` simulator now returns ready mono/stereo synthetic observations and ground truth instead of a placeholder blocked payload.
- `uv run pytest tests/unit/test_app_and_refinement.py tests/unit/test_simulation_prediction_and_imaging.py -q` passed after GUI/refinement/simulator work: 8 tests.
- Added `docs/completion_audit_20260611.md` as the current completion audit.
- Audit result: core architecture and synthetic/dataflow/package/report pieces are implemented, but the full rebuild goal remains active because local OpenCV/Qt-style capture GUI and hardware-backed real comparisons are not yet proven complete.
- Added first-class `calibrate run`, `compare mono`, and `compare stereo` CLI surfaces.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q` passed after calibrate/compare CLI work: 2 tests.
- `camera-calib-lab calibrate run --session captures/local/checkerboard_calibrate_smoke --output runs/calibrations/checkerboard_calibrate_smoke` completed with status `ready`.
- `camera-calib-lab compare mono --config experiments/definitions/synthetic_mono_smoke.yaml --output runs/experiments/compare_mono_smoke` completed with recommendation `checkerboard.mono.opencv`.
- `camera-calib-lab compare stereo --config experiments/definitions/synthetic_stereo_smoke.yaml --output runs/experiments/compare_stereo_smoke` completed with recommendation `charuco.stereo.opencv`.
- Updated completion audit: first-class compare/calibrate CLI surfaces are now achieved; remaining blockers are local desktop capture GUI scope and hardware-backed real-data comparison evidence.
- `PassiveCaptureApp` now has an injectable OpenCV preview/capture loop with space-to-capture, q/Esc-to-finish, frame quality overlay, detection point overlay after captured frames, metadata, and standard session writing.
- `PhaseCaptureApp` now has an injectable fullscreen phase display plus synchronized camera frame-sequence capture workflow that writes `session.json` and `capture_manifest.json`.
- `uv run pytest tests/unit/test_app_and_refinement.py -q` passed after interactive app workflow work: 6 tests.
- Added `docs/hardware_validation_protocol_20260611.md` with real USB camera/display commands, expected artifacts, and completion gates.
- Updated completion audit: local OpenCV-style capture GUI is now achieved for the MVP workflow; hardware-backed real-data comparison evidence remains the active blocker.
- `compare mono` now also accepts `--session`, runs compatible mono methods against an already captured session, and writes the standard experiment artifacts.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q` passed after session-backed compare work: 3 tests.
- `camera-calib-lab compare mono --session captures/local/checkerboard_compare_smoke --output runs/experiments/checkerboard_compare_smoke` completed with status `ready` and recommendation `checkerboard.mono.opencv`.
- Updated hardware validation protocol to use `compare mono --session captures/local/hardware_checkerboard_mono`.
- Added `hardware validate` CLI to verify saved real-camera protocol outputs and reject dry-run/synthetic capture evidence.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q` passed after hardware validation work: 6 tests.
- `camera-calib-lab hardware validate --capture captures/local/checkerboard_compare_smoke --calibration runs/calibrations/checkerboard_calibrate_smoke --comparison runs/experiments/checkerboard_compare_smoke --min-accepted-views 4 --output runs/experiments/checkerboard_compare_smoke/hardware_validation.json` correctly returned nonzero with `accepted=false` because the capture was dry-run/synthetic.
- Added `hardware probe` CLI for non-invasive preflight checks.
- `camera-calib-lab hardware probe --output runs/experiments/hardware_probe.json` completed with `accepted=true`, detecting `/dev/video0`, `/dev/video1`, and `DISPLAY=:0` without opening the camera or reading frames.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q` passed after hardware probe work: 9 tests.
- Added `hardware status` CLI to combine probe, validation checks, missing artifact paths, and next commands.
- `camera-calib-lab hardware status --output runs/experiments/hardware_status.json` completed non-invasively with `status=partial`: hardware probe is ready, required real hardware capture/calibration/comparison artifacts are still missing, and the report lists the exact next commands.
- Fixed hardware validation existence checks so missing JSON artifacts are reported as failed checks instead of empty payloads.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q` passed after hardware status work: 11 tests.
- Added CLI entry points for the OpenCV app workflows: `capture passive-gui` and `capture phase-gui`.
- `hardware status` now recommends `capture passive-gui` for the real hardware passive capture step.
- `uv run pytest tests/integration/test_capture_gui_cli.py tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q` passed after GUI capture CLI work: 13 tests.
- Added relaxed phase detector and method variants: `phase.multifrequency_decode.relaxed`, `phase.mono.reprojection.relaxed`, and `phase.stereo.reprojection.relaxed`.
- Added `experiments/definitions/phase_gate_compare.yaml` and updated method comparison docs/configs so strict and relaxed phase gates are separate comparable method variants.
- `uv run pytest tests/unit/test_registries.py tests/integration/test_phase_decode_experiment.py -q` passed after phase gate work: 5 tests.
- `camera-calib-lab compare mono --config experiments/definitions/phase_gate_compare.yaml --output runs/experiments/phase_gate_compare` completed with status `ready` and recommendation `phase.mono.reprojection.strict`.
- Hardware validation now includes the phase display/capture session and strict/relaxed phase comparison output in both `hardware status` next commands and `hardware validate --phase-comparison`.
- Updated the hardware validation protocol so the completion gate requires passive real-camera calibration/comparison and phase strict/relaxed comparison artifacts.
- `hardware status` and `hardware validate` now support `--markdown-output`, so real hardware status and final validation results can be saved as Markdown evidence alongside JSON.
- `uv run pytest -q` passed after hardware Markdown reporting work: 50 tests.
- `camera-calib-lab hardware status --output runs/experiments/hardware_status.json --markdown-output runs/experiments/hardware_status.md` wrote a Markdown status report with probe checks, validation failures, missing artifacts, and next commands.
- `hardware validate --markdown-output` is now covered by integration tests, and `hardware_validation_markdown` is covered by unit tests.
- Updated the method comparison protocol so local real phase strict/relaxed and passive method comparisons require review, prediction, ranking, and final hardware validation JSON/Markdown evidence.
- `uv run pytest -q` passed after final hardware Markdown coverage work: 51 tests.
- Final hardware validation Markdown now includes full pass/fail check evidence, so accepted real-camera runs remain auditable even when there are no failed checks.
- `uv run pytest -q` passed after accepted-evidence Markdown work: 52 tests.
- Hardware validation now checks the passive capture audit output, calibration `summary.md`, and comparison `artifacts/ranking.csv` / `artifacts/ranking.svg` files required by the hardware protocol.
- `camera-calib-lab hardware status --output runs/experiments/hardware_status.json --markdown-output runs/experiments/hardware_status.md` now reports missing audit, summary, and ranking artifacts and recommends a final `hardware validate --capture-audit ...` command.
- `uv run pytest -q` passed after hardware gate alignment work: 52 tests.
- Hardware validation now rejects calibration and comparison artifacts whose recorded session path does not match the expected passive or phase capture session.
- `uv run pytest -q` passed after hardware session-binding validation work: 53 tests.
- Hardware validation now rejects capture audit reports whose `session_id` does not match the passive capture `session.json`.
- `uv run pytest -q` passed after capture-audit session binding work: 54 tests.
- Hardware validation now checks phase capture source, phase capture root, minimum phase sequence view count, and complete frame count per phase sequence.
- `uv run pytest -q` passed after phase capture gate strengthening work: 55 tests.
- Hardware validation now requires phase hardware comparison results to include and rank both `phase.mono.reprojection.strict` and `phase.mono.reprojection.relaxed`.
- `uv run pytest -q` passed after phase comparison required-method validation work: 56 tests.
- Hardware validation now accepts `--probe-report` and verifies saved non-invasive hardware readiness evidence as part of the final gate.
- `uv run pytest -q` passed after saved probe report validation work: 57 tests.
- Added `hardware evidence` to turn a saved `hardware_validation.json` into a completion-audit Markdown evidence file. The command writes evidence for both pass and fail cases, but returns success only when `accepted=true`.
- Replaced the remaining stereo rectification placeholder module with the actual `rectification_y_residuals` helper used by the OpenCV stereo extrinsics solver.
- Tightened `hardware status` so completion remains `partial` until `hardware_validation.json`, `hardware_validation.md`, and `hardware_evidence.md` are saved, and the generated next commands include the final `hardware finalize` step.
- Tightened final-report validation again so `hardware status` rejects stale validation JSON, validation Markdown, or evidence Markdown that does not match the current artifacts.
- Added `hardware finalize` to write validation JSON/Markdown, evidence Markdown, and final status JSON/Markdown in one command; it returns success only when the final status accepts the current evidence.
- Aligned `hardware status` next commands so the recommended `hardware finalize` step reuses the caller's status JSON/Markdown output paths.
- Added full final-report pass/fail evidence to `hardware_status.md` so accepted final reports remain auditable, not just silent when no failures exist.
- Added a completion-audit snippet to `hardware_evidence.md` so accepted hardware runs provide a direct row update for `docs/completion_audit_20260611.md`.
- Added optional `hardware evidence --status` binding so the generated audit snippet stays incomplete when final status is not accepted, even if validation JSON alone is accepted.
- Updated final-report validation to accept status-bound evidence only when the bound final status JSON is accepted and contains the current validation result.
- Updated `hardware finalize` to run a two-pass final status check: accepted runs automatically rewrite status-bound evidence and verify it again, while failed runs keep unbound evidence.
- Fixed `hardware status` next commands to preserve custom `--min-accepted-views` and `--min-phase-views` thresholds when recommending `hardware finalize`.
- Added explicit `inputs` and `thresholds` metadata to `hardware_status.json` and surfaced both in `hardware_status.md` for final audit traceability.
- Added `hardware audit` to verify final status/evidence files are accepted and contain a status-bound audit-ready snippet before updating the completion audit.
- Added a gated completion-audit updater to `hardware audit`; accepted status-bound hardware evidence can rewrite the Real USB-camera audit row to Audit Ready, while rejected evidence refuses to write an updated audit.
- Updated `hardware status` next commands to include the final `hardware audit --completion-audit ...` step and to record audit output/completion-audit paths in status inputs.
- Tightened `hardware_evidence.md` generation so accepted validation without an accepted final status binding still keeps the completion-audit row Incomplete; only status-bound accepted evidence can emit an audit-ready snippet.
- Added matching audit-output and completion-audit path options to `hardware finalize`, and updated generated status commands so custom final audit paths survive the status -> finalize -> audit handoff.
- Updated `hardware finalize` to write `hardware_completion_audit.json`/`.md` directly and update the completion audit only when that final gate accepts the status-bound evidence.
- Added completion-audit update validation to the final hardware gate, so malformed or missing audit documents produce rejected gate JSON/Markdown instead of crashing or silently skipping the final update.
- Expanded `hardware_completion_audit.md` to include completion-audit input/output paths, update status, and update errors so the final gate is self-describing without opening JSON.
- Added a final completion-audit output write/readback check so unwritable audit destinations produce rejected gate JSON/Markdown instead of escaping as CLI errors.
- Added `hardware complete` as an artifact-only final bundle verifier that requires accepted status-bound evidence, accepted hardware completion-audit JSON/Markdown, and an updated completion audit document before reporting the rebuild hardware gate complete.
- Updated `hardware status` next commands to append `hardware complete` after the final audit command and to preserve custom completion-bundle output paths through the status -> finalize -> complete handoff.
- Tightened `hardware complete` so requested final bundle JSON/Markdown outputs are written, read back, and recorded as required checks.
- Tightened `hardware complete` so `hardware_completion_audit.md` must match the current `hardware_completion_audit.json` render instead of merely containing an accepted marker.
- Updated generated hardware evidence Markdown so incomplete real-camera gates point to the full `hardware finalize` -> `hardware audit` -> `hardware complete` chain.
- Tightened `hardware complete` so the updated completion audit must cite the current hardware status and evidence paths.
- Tightened generated completion-audit decisions so they state that goal completion depends on `hardware complete` accepting the final bundle.
- Tightened `hardware complete` output checks so final saved JSON/Markdown are read back and compared against the final returned bundle result.
- Aligned completion-audit and hardware protocol wording so status reporting, audit updating, and final completion bundle acceptance all describe the current `hardware finalize` -> `hardware audit` -> `hardware complete` gate chain.
- `uv run pytest -q` passed after final completion bundle verifier work: 72 tests.
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after final completion bundle verifier work.
- Renamed the status-bound `hardware_evidence.md` completion-audit snippet from `Achieved` to `Audit Ready`, so intermediate evidence no longer implies final completion before `hardware complete` accepts the final bundle.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after the audit-ready evidence marker change.
- Tightened `hardware audit` completion-audit updates so the Real USB-camera row becomes `Audit Ready` instead of `Achieved`; the final `hardware complete` bundle is now the only gate that can prove the hardware evidence chain complete.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after the audit-ready completion-audit update change.
- Tightened `hardware complete` so it rejects a completion audit whose Real USB-camera row was manually or prematurely marked `Achieved`; the row must still be `Audit Ready` when the final bundle verifier runs.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after the premature-`Achieved` completion-audit rejection change.
- Added integration coverage that reruns `hardware complete` against the same accepted status/evidence/audit inputs and verifies the saved completion bundle JSON/Markdown are reproduced exactly.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after the rerunnable `hardware complete` coverage.
- Added a final completion evidence section to `hardware_completion_bundle.md`, so accepted bundles explicitly state that they are the final hardware gate evidence and rejected bundles state they cannot be used for completion.
- `uv run pytest tests/unit/test_hardware_validation.py tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after the final completion evidence Markdown change.
- Clarified final hardware gate wording: `hardware complete` is artifact-only rather than read-only, because it verifies saved evidence without reopening cameras but still writes final bundle JSON/Markdown.
- Expanded `hardware audit --help` and `hardware complete --help` with artifact paths, audit-ready wording, and final bundle output descriptions so real hardware execution can follow the CLI without opening the protocol document first.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after hardware completion CLI help coverage.
- Added regression coverage for `hardware audit --help` so the Audit Ready completion-audit handoff remains visible in the CLI itself.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after hardware audit CLI help coverage; full Python suite is now 74 tests.
- Expanded `hardware status --help` and `hardware finalize --help` with default artifact paths, final command-chain descriptions, Audit Ready handoff wording, and final completion bundle output descriptions.
- Added regression coverage for `hardware status --help` and `hardware finalize --help`, so the full `status -> finalize -> audit -> complete` hardware evidence chain remains visible in the CLI itself.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after hardware status/finalize CLI help coverage; full Python suite is now 76 tests.
- Expanded `hardware probe --help`, `hardware validate --help`, and `hardware evidence --help` with non-invasive probe wording, dry-run/synthetic/stale/session-mismatch rejection, and status-bound evidence/Audit Ready handoff descriptions.
- Added regression coverage for `hardware probe --help`, `hardware validate --help`, and `hardware evidence --help`, so every hardware protocol command now has CLI help coverage for its role in the final evidence chain.
- `uv run pytest tests/integration/test_calibrate_compare_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, `uv run pytest -q`, `cd frontend/review && bun test`, and `cd frontend/review && bun run build` passed after complete hardware protocol CLI help coverage; full Python suite is now 79 tests.
- Verified `.gitignore` covers the hardware protocol output roots with `git check-ignore -v` for representative `captures/local/hardware_*`, `runs/experiments/hardware_*`, `runs/calibrations/hardware_*`, `calibration_packages/*`, and review UI `dist/` paths, and documented those ignored artifact roots in README.
- Synced the main rebuild architecture document with the current implemented tree: `FrameSet` is documented as living with `CaptureSession` in `contracts/session.py`, the diagnostics layer now lists the hardware validation module, and the detector plugin examples include both strict and relaxed phase decoder ids.
- Implemented the first-class `simulate session` CLI surface backed by the `synthetic.session` simulator registry; it writes `config.yaml`, `manifest.json`, `observations.json`, `ground_truth.json`, and `summary.md` for synthetic observation sessions.
- Added integration coverage for `camera-calib-lab simulate session` and top-level CLI help visibility; `uv run pytest tests/integration/test_simulate_cli.py -q` passed with 2 tests.
- Implemented the remaining documented simulation CLI surfaces: `simulate phase-pattern` and `simulate pose-coverage` run their versioned experiment configs through the experiment runner, while `simulate predict` writes `manifest.json`, `prediction.json`, and `summary.md` from a saved capture session and optional observations without inventing a calibration result.
- Expanded simulation CLI integration coverage to 5 tests; `uv run pytest tests/integration/test_simulate_cli.py -q` passed after the simulation command completion work.
- Implemented the top-level `detect run` CLI surface promised by the architecture tree; it reuses the same detector execution path as `capture detect`, can resolve a detector from `--method`, and writes standard `ObservationSet` JSON.
- Added regression coverage for `detect run` and top-level help visibility; the full Python suite is now 85 tests.
- Implemented `inspect review`, a CLI surface for the existing review app wrapper that prints the static TypeScript/Bun review UI manifest, artifact URL, and Bun serve command.
- Added integration coverage for top-level `inspect` visibility and `inspect review` manifest output; the full Python suite is now 87 tests.
- Implemented `target inspect`, which reports registered target defaults and reads generated passive target sidecars or phase target manifests so target generation has a matching inspection surface.
- Added integration coverage for inspecting checkerboard image metadata and phase target asset manifests; the full Python suite is now 89 tests.
- Moved target generation/inspection orchestration from the CLI into `pipelines/target_pipeline.py`, so `target generate` and `target inspect` now use the target pipeline layer promised by the architecture.
- Moved captured-session detection orchestration from the CLI into `pipelines/detection_pipeline.py`, so both `capture detect` and top-level `detect run` share the detection pipeline instead of duplicating registry/session logic in `cli.py`.
- Moved `calibrate run` orchestration from the CLI into `pipelines/calibration_pipeline.py`, including default method resolution, detector/solver execution, calibration artifact writing, manifest writing, and summary Markdown generation.
- Moved `package export` and `package verify` orchestration into `pipelines/package_pipeline.py`, leaving the CLI as a thin argument/output adapter for runtime package export and verification.
- Moved capture config parsing and passive capture orchestration into `pipelines/capture_pipeline.py`; `capture passive`, `capture passive-gui`, and `capture phase-gui` now share the same parsed capture request parts instead of duplicating config/session setup inside the CLI.
- Moved comparison orchestration into `pipelines/comparison_pipeline.py`; config-backed mono/stereo comparisons now wrap the experiment runner there, and session-backed mono comparison owns method compatibility checks, per-method artifacts, rankings, reports, prediction, manifest, and config writing outside the CLI.

- Moved hardware validation/probe/status/evidence/finalize/audit/complete orchestration into `pipelines/hardware_pipeline.py`; CLI hardware commands now adapt arguments and return codes while the pipeline owns final-gate data flow, evidence rendering, completion-audit updates, and completion-bundle readback checks.
- Moved capture GUI and capture audit orchestration into `pipelines/capture_pipeline.py`; `capture passive`, `capture passive-gui`, `capture phase-gui`, and `capture audit` now share the capture pipeline boundary instead of constructing app/session/audit flows directly in the CLI.
- Moved plugin registry inspection into `pipelines/plugin_pipeline.py`; `plugins list` now uses the plugin pipeline instead of importing every registry directly in the CLI.
- Moved `experiment run` into `pipelines/experiment_pipeline.py` and `inspect review` into `pipelines/inspect_pipeline.py`; the CLI now routes command handlers through pipeline modules instead of importing runner/app internals directly.
- Started replacing placeholder command modules with real command adapters: `commands/plugins.py` now owns `plugins list` argument registration and handler wiring while the CLI only attaches the command group.
- Replaced the placeholder `commands/target.py`, `commands/capture.py`, and `commands/detect.py` modules with real command adapters; the CLI now delegates those parser groups and handlers to command modules while they call the existing target, capture, and detection pipelines.
- Replaced the placeholder `commands/calibrate.py`, `commands/experiment.py`, `commands/inspect.py`, and `commands/package.py` modules with real command adapters; the CLI now delegates those parser groups and handlers to command modules while they call the calibration, experiment, inspect, and package pipelines.
- Replaced the placeholder `commands/compare.py` and `commands/simulate.py` modules with real command adapters; the CLI now delegates comparison and simulation parser groups and handlers to command modules while they call the comparison and simulation pipelines.
- Added `commands/hardware.py` as the hardware command adapter; the CLI now delegates the full hardware probe/status/validate/evidence/finalize/audit/complete parser group and handlers to the command module while it calls the hardware pipeline.
- Added `commands.configure_commands` as the single command-registration entry point; `cli.py` now only creates the root parser and asks the command adapter package to attach all command groups.
- Synced the architecture document's implemented tree with the current command adapter and pipeline files, including `commands/plugins.py`, `commands/hardware.py`, `pipelines/experiment_pipeline.py`, `pipelines/inspect_pipeline.py`, `pipelines/plugin_pipeline.py`, and `pipelines/hardware_pipeline.py`.
- Added AST architecture-boundary regression tests that keep `cli.py` as a thin command registry adapter, require command modules to route domain work through `pipelines/`, and verify every command module is registered by `commands.configure_commands`.
- `uv run pytest tests/unit/test_architecture_boundaries.py -q` passed after adding the architecture boundary guard: 3 tests.
- `uv run pytest tests/unit/test_architecture_boundaries.py tests/integration/test_cli_plugins.py tests/integration/test_calibrate_compare_cli.py tests/integration/test_simulate_cli.py -q`, `uv run python -m py_compile $(rg --files -g '*.py' src tests)`, and `uv run pytest -q` passed after the architecture-boundary guard; the full Python suite is now 92 tests.
- Expanded the architecture-boundary guard so mono/stereo method and solver plugins must live under topology directories, registered solver IDs must start with their topology, and registered method IDs/solver links must match their topology instead of relying on filename conventions.
- `uv run pytest tests/unit/test_architecture_boundaries.py tests/unit/test_registries.py tests/integration/test_cli_plugins.py tests/integration/test_calibrate_compare_cli.py -q` and `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed after the mono/stereo topology guard.
- `uv run pytest -q` passed after the mono/stereo topology guard; the full Python suite is now 94 tests.
- Expanded the architecture-boundary guard for the documented image data flow: methods must resolve to compatible target/detector/solver plugins, method plugin files must stay declarative instead of importing pipeline steps, and solver implementation files must not import image/capture/detection layers.
- `uv run pytest tests/unit/test_architecture_boundaries.py tests/unit/test_registries.py tests/integration/test_cli_plugins.py tests/integration/test_charuco_target_and_detection.py tests/integration/test_checkerboard_target_and_detection.py tests/integration/test_circle_grid_target_and_detection.py tests/integration/test_phase_target_and_detection.py tests/integration/test_calibrate_compare_cli.py -q` and `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed after the image data-flow guard.
- `uv run pytest -q` passed after the image data-flow guard; the full Python suite is now 97 tests.

## Next Implementation Slice

1. Execute the hardware validation protocol on real USB camera/display hardware, run the generated `hardware finalize` command, then run `hardware complete`; mark completion only after `hardware_validation.json`, `hardware_status.json`, `hardware_completion_audit.json`, and `hardware_completion_bundle.json` show `accepted=true`, and `hardware_evidence.md` shows `accepted: true` plus `final_status_accepted: true`.
