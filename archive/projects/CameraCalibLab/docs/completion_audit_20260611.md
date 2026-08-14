# CameraCalibLab Rebuild Completion Audit

Date: 2026-06-11

## Verdict

The rebuild is substantially implemented, but the full objective is not yet proven complete.

The core contract-first architecture, plugin registries, target/detector/solver/method split, synthetic experiments, report artifacts, review UI, capture audit/detect handoff, runtime package export, CLI/config validation, and architecture-boundary guards are implemented and covered by automated smoke tests.

The remaining blockers for calling the rebuild complete are:

1. The method-comparison protocol requires local real-data comparisons before migration completion. Current tests cover synthetic, dry-run local capture paths, and injectable OpenCV app loops, but not real USB camera datasets.

## Current Evidence

- Current evidence is based on the worktree state at this audit update.
- `uv run camera-calib-lab plugins list` reports:
  - targets: `charuco.board`, `checkerboard.board`, `circle_grid.board`, `phase.screen`
  - detectors: `charuco.opencv`, `checkerboard.opencv`, `circle_grid.opencv`, `phase.multifrequency_decode`, `phase.multifrequency_decode.relaxed`
  - solvers: `mono.opencv_intrinsics`, `stereo.opencv_extrinsics`
  - methods: passive mono/stereo, circle-grid mono, phase mono/stereo method IDs, and `phase.mono.photometric_candidate_reprojection`
  - simulator: `synthetic.session`
- `uv run python -m py_compile $(rg --files -g '*.py' src tests)` passed.
- `uv run pytest -q` passed: 185 tests.
- `cd frontend/review && bun test` passed: 3 Bun tests.
- `cd frontend/review && bun run build` passed and wrote the browser bundle to `frontend/review/dist`.
- `camera-calib-lab hardware probe --output runs/experiments/hardware_probe.json` passed non-invasively with `/dev/video0`, `/dev/video1`, and `DISPLAY=:0`.
- `camera-calib-lab hardware status --hardware-audit-output runs/experiments/hardware_completion_audit.json --hardware-audit-markdown-output runs/experiments/hardware_completion_audit.md --hardware-completion-output runs/experiments/hardware_completion_bundle.json --hardware-completion-markdown-output runs/experiments/hardware_completion_bundle.md --completion-audit docs/completion_audit_20260611.md --completion-audit-output docs/completion_audit_20260611.md --output runs/experiments/hardware_status.json --markdown-output runs/experiments/hardware_status.md` passed non-invasively with `status=partial`, wrote JSON/Markdown reports, and reported the exact missing passive, phase, validation, evidence, finalizer, completion-audit, and final completion-bundle gate commands.
- A 3-view real `captures/local/hardware_phase_session` phase capture was audited with status `ready`; strict and relaxed phase detection both accepted 3/3 views, `phase.mono.reprojection.strict` calibration completed with 3 accepted views and 72 points, and the strict/relaxed phase comparison completed with `detection_success_rate=1.0` and `validation_rms_px=28.928188053365783`.
- `camera-calib-lab experiment run --config experiments/definitions/phase_photometric_precision.yaml --output runs/experiments/phase_photometric_precision` completed with status `ready`; the defocus-aware `phase.mono.photometric_candidate_reprojection` method selected the `elliptic:3.5` PSF/ISP candidate for all 8 ROI samples and reduced `roi_center_rms_px` from `0.031433270965080855` to `0.0008150689931375237`.
- `tests/unit/test_architecture_boundaries.py` now guards the CLI/command/pipeline boundary, mono/stereo topology folders and IDs, method target/detector/solver composition, solver data-flow direction, GUI capture/review scope, runtime isolation from legacy reference code, and `src`-only package discovery.
- `tests/integration/test_experiment_artifact_contract.py` now guards the standard experiment output contract across synthetic mono/stereo, rendered passive mono/stereo, and phase decode runs.
- `tests/integration/test_runtime_package_export.py` now guards mono and stereo runtime package export/verify contracts.
- `tests/integration/test_cli_surface_contract.py` now guards the documented top-level CLI groups, key subcommands, config/artifact path flags, and hardware protocol command/flag availability against `docs/hardware_validation_protocol_20260611.md`.
- `tests/unit/test_experiment_config.py` now guards experiment config validation for required string fields, non-empty method ids, and mapping-shaped `dataset`/`metrics`/`outputs`.
- `tests/integration/test_experiment_definition_contract.py` and `tests/integration/test_capture_config_contract.py` now guard checked-in experiment and default capture YAML definitions against unregistered plugin ids, invalid topologies, invalid output roots, and incompatible target/detector/method links.
- Placeholder keyword scan across source and tests found no `TODO`, placeholder, stub, or not-implemented runtime markers; the only `pass` hits are exception fallbacks in `hardware_pipeline.py`.

## Requirement Audit

| Requirement | Evidence | Status |
|---|---|---|
| Standalone uv Python project | `pyproject.toml`, `uv run` commands, package script `camera-calib-lab`, and architecture-boundary tests proving `src`-only package discovery with no runtime imports from `legacy/` or `project_context/` | Achieved |
| TypeScript/Bun frontend project | `frontend/review/package.json`, `bun test`, `bun run build`, `inspect review` manifest CLI | Achieved for review UI |
| Contract-first artifacts | `contracts/` dataclasses and JSON serialization; tests in `tests/unit/test_contracts.py` | Achieved |
| Plugin registry model | `registries/`, built-in loader, `plugins list` command, strict/relaxed phase method variants, architecture-boundary tests for command registration and plugin topology | Achieved |
| Targets separated from detection/solving | `targets/{checkerboard,charuco,circle_grid,phase}`, target generation/inspection CLI, and detector modules | Achieved |
| Detectors produce `ObservationSet` before solving | checkerboard, ChArUco, circle grid, and phase detector tests and experiments; method data-flow boundary test verifies target/detector compatibility before solver selection | Achieved |
| Solvers consume observations, not images | mono/stereo solver modules consume `ObservationSet`; experiment runner writes observations before calibration; architecture-boundary test rejects solver imports from capture/detection/image layers | Achieved |
| Mono and stereo topology split | `solvers/mono/opencv_intrinsics.py`, `solvers/stereo/opencv_extrinsics.py`, `methods/mono`, `methods/stereo`, and topology guard tests for folders, IDs, and solver links | Achieved |
| Circle grid plugin no longer filename-only | `circle_grid.board`, `circle_grid.opencv`, `circle_grid.mono.opencv`, integration tests | Achieved |
| Passive rendered synthetic experiments | rendered mono/stereo configs and integration tests | Achieved |
| Phase target and decode path | `phase.screen`, generated assets, warped phase decode experiment, real phase-sequence homography inference for captured monitor perspective, and defocus-aware fringe photometric candidate refinement for local ROI precision | Achieved |
| Phase strict and relaxed gate variants | `phase.mono.reprojection.strict`, `phase.mono.reprojection.relaxed`, `phase.stereo.reprojection.strict`, `phase.stereo.reprojection.relaxed`, `phase_gate_compare` smoke, and phase hardware comparison gate in `hardware validate --phase-comparison` | Achieved |
| First-class simulation CLI surface | `simulate session` writes synthetic session config, observations, ground truth, manifest, and summary artifacts through the simulator registry; `simulate phase-pattern` and `simulate pose-coverage` run the corresponding simulation experiment configs; `simulate predict` writes readiness prediction artifacts from a saved session without inventing calibration results | Achieved |
| Stable config-first CLI surface | CLI surface contract tests cover documented top-level command groups, key subcommands, config/session/artifact path flags, and the final hardware protocol command/flag surface; experiment config validation rejects malformed config shapes with clear `ValueError`s; checked-in experiment and default capture YAML definitions are validated against registered plugins and topology/output contracts | Achieved |
| Imaging-chain simulation layer | `simulation/imaging_chain.py`, unit tests | Achieved |
| Prediction report layer | `simulation/prediction.py`, `prediction.json`, unit/integration tests | Achieved |
| Reports and review artifacts | `summary.md` with artifact table, `review.html`, `prediction.json`, `ranking.csv`, `ranking.svg`, overlay writer, cross-run experiment artifact contract tests | Achieved |
| Runtime package export and verify | package export/verify code, mono/stereo package contract tests, OpenCV YAML output, package `summary.md` verification section | Achieved |
| Local capture audit/detect handoff | `capture passive`, `capture audit`, `capture detect`, top-level `detect run`, and integration tests | Achieved for dry-run/local layout |
| First-class calibrate/compare CLI surfaces | `calibrate run`, `compare mono`, `compare stereo`, session-backed `compare mono --session`, integration tests and smoke commands | Achieved |
| Local OpenCV/Qt-style capture GUI | `capture passive-gui` and `capture phase-gui` expose OpenCV preview/display workflows; passive camera preview requests MJPG/FPS capture settings, opens as a capped resizable window, draws overlays on the resized preview frame, and keeps captured frames saved at source resolution; tests cover dry-run/assets-only CLI paths, injected app loops, preview scaling behavior, and OpenCV camera setting requests; architecture-boundary test keeps `app/` limited to capture/review and out of solvers/methods/experiments/pipelines | Achieved for MVP workflow |
| Real USB camera method comparisons | `hardware probe` confirms a likely-capable environment and `hardware probe --help` documents that it is non-invasive; `hardware status` reports missing passive, phase, validation, and evidence artifacts, rejects stale final validation/evidence reports, and includes the final `hardware audit --completion-audit ...` plus `hardware complete` gate commands; `tests/integration/test_cli_surface_contract.py` proves the hardware protocol document names live CLI command paths from `hardware probe` through `hardware complete` and that each final-chain command still exposes the required status/evidence/output flags; every hardware protocol command help path from `probe` through `complete` documents its final-chain role, including real-artifact rejection, status-bound evidence, Audit Ready handoff, artifact-only final bundle verification, and output paths; `hardware validate` can verify saved passive/phase protocol outputs including saved probe report, capture audit session binding, phase real-source/complete-view checks, required strict/relaxed phase rankings, calibration summary, ranking CSV/SVG, review, prediction, calibration/comparison session binding, JSON/Markdown evidence, and dry-run rejection; `hardware evidence` keeps the completion-audit row incomplete unless the evidence is bound to an accepted final status; `hardware finalize` writes validation/evidence/status reports, writes the hardware completion-audit gate JSON/Markdown, and returns success only after that gate accepts the current status-bound evidence and safely updates this audit; `hardware audit --completion-audit ...` can rerun the same gate and refuses to update this audit unless the final status-bound evidence and audit update are accepted; `hardware complete` verifies status/evidence, hardware completion-audit JSON/Markdown freshness, current status/evidence citations, required final-bundle wording in the updated completion audit document, its own JSON/Markdown output write checks, premature-`Achieved` rejection, rerunnable bundle output, and final completion evidence text in `hardware_completion_bundle.md`; a real 3-view phase capture/detect/calibrate/compare smoke is saved locally, but no accepted full passive-plus-phase final hardware bundle is saved yet | Incomplete |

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

- `target generate --target checkerboard.board|charuco.board|circle_grid.board|phase.screen` writes target assets, and `target inspect` reads generated sidecars/manifests or registered target defaults.
- `capture passive --dry-run` writes standard capture session files.
- `capture audit` validates captured sessions.
- `capture detect` runs the configured detector and writes observations.
- `compare mono --session` consumes an already captured mono session and writes ranking/report/prediction artifacts.
- `experiment run` writes config, manifest, result, summary with artifact table, prediction, review HTML, rankings, observations, calibration artifacts, and ground-truth comparison metrics for synthetic runs.
- `package export` writes JSON package artifacts, topology-specific runtime JSON, `calibration_opencv.yaml`, verification JSON, and summary Markdown with verification status.
- CLI parser tests guard the documented command groups and config/artifact path flags so the user-facing surface stays stable while command adapters and pipelines evolve.

## Completion Decision

Do not mark the active rebuild goal complete yet.

The next implementation work should focus on:

1. Execute `docs/hardware_validation_protocol_20260611.md` on a real USB camera/display setup using `capture passive-gui` and/or `capture phase-gui`.
2. Run `camera-calib-lab hardware finalize --probe-report ... --phase ... --phase-comparison ... --hardware-audit-output ... --hardware-audit-markdown-output ... --hardware-completion-output ... --hardware-completion-markdown-output ... --completion-audit docs/completion_audit_20260611.md --completion-audit-output docs/completion_audit_20260611.md`.
3. Rerun `camera-calib-lab hardware audit --status runs/experiments/hardware_status.json --evidence runs/experiments/hardware_evidence.md --output runs/experiments/hardware_completion_audit.json --markdown-output runs/experiments/hardware_completion_audit.md --completion-audit docs/completion_audit_20260611.md --completion-audit-output docs/completion_audit_20260611.md` only if the final gate needs to be regenerated.
4. Run `camera-calib-lab hardware complete --status runs/experiments/hardware_status.json --evidence runs/experiments/hardware_evidence.md --hardware-audit runs/experiments/hardware_completion_audit.json --hardware-audit-markdown runs/experiments/hardware_completion_audit.md --completion-audit docs/completion_audit_20260611.md --output runs/experiments/hardware_completion_bundle.json --markdown-output runs/experiments/hardware_completion_bundle.md`.
5. Keep this audit incomplete until the gated hardware chain has run: `hardware_validation.json`, `hardware_status.json`, `hardware_completion_audit.json`, and `hardware_completion_bundle.json` must show `accepted=true`, and `hardware_evidence.md` must show `accepted: true` plus `final_status_accepted: true`.
