# Hardware Validation Protocol

Date: 2026-06-11

## Purpose

This protocol records the real-camera evidence still needed before declaring the rebuild fully complete.

The automated suite proves the contract architecture, synthetic experiments, dry-run capture, detection, calibration, comparison, packaging, reports, and review UI. It does not prove behavior on an actual USB camera, monitor, lighting setup, or physical printed target.

## Required Equipment

- One local USB camera supported by OpenCV.
- Printed checkerboard or ChArUco target.
- Ordinary monitor/display for phase target validation.
- Stable lighting and enough working distance to capture tilted and edge-of-frame views.

Before capture, run the non-invasive environment probe:

```bash
uv run camera-calib-lab hardware probe \
  --output runs/experiments/hardware_probe.json
```

The probe checks video device nodes and display environment only. It does not open the camera or read frames.

To see the current validation state and exact next commands, run:

```bash
uv run camera-calib-lab hardware status \
  --hardware-audit-output runs/experiments/hardware_completion_audit.json \
  --hardware-audit-markdown-output runs/experiments/hardware_completion_audit.md \
  --hardware-completion-output runs/experiments/hardware_completion_bundle.json \
  --hardware-completion-markdown-output runs/experiments/hardware_completion_bundle.md \
  --completion-audit docs/completion_audit_20260611.md \
  --completion-audit-output docs/completion_audit_20260611.md \
  --output runs/experiments/hardware_status.json \
  --markdown-output runs/experiments/hardware_status.md
```

The status report remains `partial` until the final validation JSON, validation Markdown, and evidence Markdown have all been saved and match the current hardware artifacts.
Its generated `hardware finalize` command reuses the status JSON/Markdown, hardware-audit, and completion-audit output paths so the final reports stay in one evidence bundle.
`hardware finalize` writes the completion-audit gate JSON/Markdown itself, verifies the completion audit document can be safely updated, and accepted runs update this rebuild audit to an audit-ready state through the same gate.
The generated final `hardware audit` command remains available as an explicit rerun of the same gate.
`hardware complete` is an artifact-only final bundle verifier: it does not reopen cameras or regenerate captures, but it verifies the accepted status-bound evidence, the accepted hardware completion-audit JSON/Markdown, the updated completion audit document, and its own saved bundle JSON/Markdown before the active rebuild goal is marked complete.
If `hardware status` is run with custom accepted-view thresholds, the generated `hardware finalize` command preserves those thresholds.
The status JSON and Markdown record the exact input paths, audit output paths, completion-bundle output paths, completion-audit paths, and thresholds used for the final gate.

## Passive Mono Validation

```bash
uv run camera-calib-lab target generate \
  --target checkerboard.board \
  --output runs/targets/hardware_checkerboard.png \
  --square-px 90 \
  --margin-px 60

uv run camera-calib-lab capture passive-gui \
  --config configs/default_checkerboard_capture.yaml \
  --output captures/local/hardware_checkerboard_mono \
  --views 12 \
  --device 0

uv run camera-calib-lab capture audit \
  --session captures/local/hardware_checkerboard_mono \
  --output runs/experiments/hardware_checkerboard_mono_audit.json

uv run camera-calib-lab calibrate run \
  --session captures/local/hardware_checkerboard_mono \
  --method checkerboard.mono.opencv \
  --output runs/calibrations/hardware_checkerboard_mono
```

Acceptance evidence:

- `audit.json` status is `ready`.
- At least 10 accepted views.
- `calibration.json` status is `ready`.
- `validation_rms_px` is recorded.
- `summary.md` and `manifest.json` are saved.

## Passive Method Comparison

```bash
uv run camera-calib-lab compare mono \
  --session captures/local/hardware_checkerboard_mono \
  --output runs/experiments/hardware_mono_method_compare
```

Acceptance evidence:

- `result.json` contains rankings and caveats.
- `review.html`, `prediction.json`, `artifacts/ranking.csv`, and `artifacts/ranking.svg` exist.
- The recommendation is based on real captured views, not dry-run or synthetic fixtures.

## Phase Display Validation

```bash
uv run camera-calib-lab capture phase-gui \
  --config configs/default_phase_capture.yaml \
  --output captures/local/hardware_phase_session \
  --views 3 \
  --device 0
```

The phase GUI writes the `phase.screen` target assets, which default to a multi-frequency XY fringe sequence (`fringe_xy_multifrequency`).
For each requested view, it first shows a live camera preview so the camera/screen pose can be adjusted; pressing Space then switches to the generated XY phase frames, displays each phase frame fullscreen, waits briefly for the display to refresh, and captures the full synchronized camera frame sequence automatically.
Here `--views` means the number of camera/screen poses to capture, not the number of phase images; each view contains the complete generated phase sequence.
Each generated phase frame is held for 1 second and the camera buffer is flushed before saving the frame, so a 16-frame XY phase sequence takes a little over 16 seconds per view.
If `phase_00.png` shows the live preview recursively instead of a fringe pattern, discard that run and recapture with the current phase GUI.

Audit the saved sequence and optionally write strict detector observations before the comparison:

```bash
uv run camera-calib-lab capture audit \
  --session captures/local/hardware_phase_session \
  --output runs/experiments/hardware_phase_session_audit.json

uv run camera-calib-lab capture detect \
  --session captures/local/hardware_phase_session \
  --detector phase.multifrequency_decode \
  --output runs/experiments/hardware_phase_observations.json
```

The real-camera phase detector infers the screen-to-image homography from the active fringe sequence when the manifest does not already provide one. For real captured sessions with an inferred homography, strict and relaxed phase gates are scaled to the captured image size so the gate measures decode quality under real monitor/camera perspective rather than assuming synthetic source and camera pixels are identical.

Then compare strict and relaxed phase gates against the captured phase session:

```bash
uv run camera-calib-lab compare mono \
  --session captures/local/hardware_phase_session \
  --methods phase.mono.reprojection.strict,phase.mono.reprojection.relaxed \
  --output runs/experiments/hardware_phase_gate_compare
```

Acceptance evidence:

- `capture_manifest.json` status is `ready`.
- `session.json` contains `frame_role=phase_sequence`.
- Each accepted view contains the full phase frame count.
- At least 3 captured phase sequence views are saved.
- `phase.multifrequency_decode` can produce an `ObservationSet` with accepted views.
- `hardware_phase_gate_compare/result.json` contains and ranks both strict and relaxed phase methods.
- `hardware_phase_gate_compare/review.html` and `prediction.json` exist.
- Calibration and comparison metrics record accepted view count, point count, `validation_rms_px`, and per-view RMS so the evidence can distinguish a working capture chain from a high-quality final calibration.

## Completion Gate

The rebuild can be considered hardware-validated only after the command outputs above are saved in the repo-local ignored artifact roots:

- `captures/local/hardware_*`
- `runs/calibrations/hardware_*`
- `runs/experiments/hardware_*`

Then run the finalizer, which writes validation JSON/Markdown, writes evidence Markdown, runs `hardware status`, and, when status is accepted, rewrites status-bound evidence before a second status check. It then writes `hardware_completion_audit.json`/`.md` and updates the completion audit only if that final gate is accepted:

```bash
uv run camera-calib-lab hardware finalize \
  --probe-report runs/experiments/hardware_probe.json \
  --capture captures/local/hardware_checkerboard_mono \
  --capture-audit runs/experiments/hardware_checkerboard_mono_audit.json \
  --calibration runs/calibrations/hardware_checkerboard_mono \
  --comparison runs/experiments/hardware_mono_method_compare \
  --phase captures/local/hardware_phase_session \
  --phase-comparison runs/experiments/hardware_phase_gate_compare \
  --validation-output runs/experiments/hardware_validation.json \
  --evidence-output runs/experiments/hardware_evidence.md \
  --status-output runs/experiments/hardware_status.json \
  --status-markdown-output runs/experiments/hardware_status.md \
  --hardware-audit-output runs/experiments/hardware_completion_audit.json \
  --hardware-audit-markdown-output runs/experiments/hardware_completion_audit.md \
  --hardware-completion-output runs/experiments/hardware_completion_bundle.json \
  --hardware-completion-markdown-output runs/experiments/hardware_completion_bundle.md \
  --completion-audit docs/completion_audit_20260611.md \
  --completion-audit-output docs/completion_audit_20260611.md
```

Then run the artifact-only completion bundle verifier, which writes and verifies the final bundle JSON/Markdown:

```bash
uv run camera-calib-lab hardware complete \
  --status runs/experiments/hardware_status.json \
  --evidence runs/experiments/hardware_evidence.md \
  --hardware-audit runs/experiments/hardware_completion_audit.json \
  --hardware-audit-markdown runs/experiments/hardware_completion_audit.md \
  --completion-audit docs/completion_audit_20260611.md \
  --output runs/experiments/hardware_completion_bundle.json \
  --markdown-output runs/experiments/hardware_completion_bundle.md
```

Acceptance evidence:

- `hardware_validation.json` has `accepted=true`.
- `hardware_validation.md` summarizes the saved inputs, failed checks, and full check evidence.
- `hardware_evidence.md` has `accepted: true`, `final_status_accepted: true`, no failed checks, an accepted-check evidence list, and a status-bound completion-audit snippet suitable for the final `hardware audit` gate.
- `hardware_status.md` reports no final-report failures and includes full final-report pass/fail evidence, proving the saved JSON/Markdown evidence is current rather than stale.
- `hardware status` accepts status-bound evidence only when the bound status JSON is `accepted=true` and matches the current validation result.
- `hardware_completion_audit.json` has `accepted=true`, records passed `completion audit updated` and `completion audit output written` checks, and `hardware_completion_audit.md` contains the final pass/fail evidence plus the completion-audit input/output paths and update status; this gate updates the completion audit to `Audit Ready`, not final `Achieved`.
- `hardware_completion_bundle.json` has `accepted=true`, records passed `hardware completion audit markdown matches json`, `completion audit marks real USB row audit-ready`, `completion audit does not pre-mark real USB row achieved`, `completion audit cites current status path`, `completion audit cites current evidence path`, `completion audit decision requires hardware complete`, `completion bundle json output written`, and `completion bundle markdown output written` checks, and proves the status/evidence gate, hardware completion-audit gate, audit-ready completion audit document, and final bundle files agree.
- `hardware_completion_bundle.md` contains a final completion evidence section that states whether the bundle can be used as the final hardware gate evidence.
- `uv run camera-calib-lab hardware audit --status runs/experiments/hardware_status.json --evidence runs/experiments/hardware_evidence.md --output runs/experiments/hardware_completion_audit.json --markdown-output runs/experiments/hardware_completion_audit.md --completion-audit docs/completion_audit_20260611.md --completion-audit-output docs/completion_audit_20260611.md` can be rerun and returns success only after the final status-bound evidence is accepted.
- The probe checks prove saved hardware readiness evidence exists, with video devices and display environment recorded.
- The capture checks prove `dry_run=false` and `source=real`.
- The capture audit checks prove captured frames are present, readable, and belong to the passive capture session.
- The calibration checks prove `calibration.json`, `manifest.json`, and `summary.md` exist and belong to the passive capture session.
- The comparison checks prove rankings, review, prediction, `artifacts/ranking.csv`, and `artifacts/ranking.svg` exist and belong to the expected capture session.
- The phase checks prove real synchronized sequence capture, enough complete phase views, and strict/relaxed phase comparison artifacts and rankings exist.

The completion audit should only be updated by the gated `hardware audit --completion-audit ...` command, and final completion should only be claimed after `hardware complete` accepts the saved bundle with exact command outputs, statuses, accepted view counts, and key metrics available in the evidence artifacts.
The same `hardware complete` command should also be rerunnable against the saved status, evidence, hardware-audit, and completion-audit files; a valid rerun rewrites the same completion bundle JSON/Markdown content.
