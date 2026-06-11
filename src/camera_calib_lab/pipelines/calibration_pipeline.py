from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.capture.phase_quality import audit_phase_photometric_session, should_auto_phase_photometric_audit
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.solvers import solver_registry


PIPELINE = "calibration"


def run_calibration_session(
    session_path: Path,
    output_dir: Path | None = None,
    method_id: str = "",
) -> dict[str, Any]:
    load_builtin_plugins()
    session = read_capture_session(session_path)
    resolved_method_id = method_id or default_method_id_for_session(session.target.target_type, session.topology)
    method = method_registry.get(resolved_method_id)
    if method.topology != session.topology:
        raise ValueError(f"{resolved_method_id} requires {method.topology} observations, but session is {session.topology}")
    if method.target_id != session.target.target_id:
        raise ValueError(f"{resolved_method_id} expects target {method.target_id}, but session uses {session.target.target_id}")
    detector = detector_registry.get(method.detector_id)
    solver = solver_registry.get(method.solver_id)
    output = output_dir or Path("runs/calibrations") / f"{session.session_id}_{safe_id(resolved_method_id)}"
    output.mkdir(parents=True, exist_ok=True)
    phase_audit = None
    phase_audit_path = None
    if should_auto_phase_photometric_audit(session):
        phase_audit = audit_phase_photometric_session(session)
        phase_audit_path = output / "phase_photometric_audit.json"
        write_json(phase_audit_path, phase_audit)
    observations = detector.detect(session)
    calibration = solver.solve(observations)
    observations_path = output / "observations.json"
    calibration_path = output / "calibration.json"
    manifest_path = output / "manifest.json"
    summary_path = output / "summary.md"
    write_json(observations_path, observations.to_json_dict())
    write_json(calibration_path, calibration.to_json_dict())
    status = str(calibration.status)
    if status == "ready" and phase_audit is not None and phase_audit.get("status") != "ready":
        status = "partial"
    manifest = {
        "schema_version": 1,
        "status": status,
        "session": str(session_path),
        "method": resolved_method_id,
        "target": session.target.to_json_dict(),
        "detector": method.detector_id,
        "solver": method.solver_id,
        "artifacts": {
            "observations": str(observations_path),
            "calibration": str(calibration_path),
            "summary": str(summary_path),
        },
        "metrics": calibration.metrics,
    }
    if phase_audit is not None:
        manifest["artifacts"]["phase_photometric_audit"] = str(phase_audit_path)
        manifest["phase_photometric_audit"] = {
            "status": phase_audit.get("status"),
            "summary": phase_audit.get("summary", {}),
            "failed_gates": [gate for gate in phase_audit.get("gates", []) if not gate.get("accepted")],
        }
    write_json(manifest_path, manifest)
    summary_path.write_text(calibration_summary_markdown(manifest), encoding="utf-8")
    return manifest


def default_method_id_for_session(target_type: str, topology: str) -> str:
    defaults = {
        ("checkerboard", "mono"): "checkerboard.mono.opencv",
        ("checkerboard", "stereo"): "checkerboard.stereo.opencv",
        ("charuco", "mono"): "charuco.mono.opencv",
        ("charuco", "stereo"): "charuco.stereo.opencv",
        ("circle_grid", "mono"): "circle_grid.mono.opencv",
        ("phase_screen", "mono"): "phase.mono.reprojection.strict",
        ("phase_screen", "stereo"): "phase.stereo.reprojection.strict",
    }
    key = (target_type, topology)
    if key not in defaults:
        raise ValueError(f"no default method for target type {target_type} and topology {topology}")
    return defaults[key]


def safe_id(value: str) -> str:
    return value.replace(".", "_").replace(":", "_").replace("/", "_")


def calibration_summary_markdown(manifest: dict[str, object]) -> str:
    metrics = manifest.get("metrics", {})
    lines = [
        f"# Calibration {manifest['method']}",
        "",
        f"- status: {manifest['status']}",
        f"- session: {manifest['session']}",
        f"- detector: {manifest['detector']}",
        f"- solver: {manifest['solver']}",
        "",
        "## Metrics",
        "",
    ]
    if isinstance(metrics, dict):
        lines.extend(f"- {key}: {value}" for key, value in sorted(metrics.items()))
    phase_audit = manifest.get("phase_photometric_audit")
    if isinstance(phase_audit, dict):
        lines.extend(
            [
                "",
                "## Phase Photometric Audit",
                "",
                f"- status: {phase_audit.get('status')}",
            ]
        )
        failed_gates = phase_audit.get("failed_gates", [])
        if isinstance(failed_gates, list) and failed_gates:
            lines.append("- failed gates:")
            lines.extend(f"  - {gate.get('name')}: value={gate.get('value')}, threshold={gate.get('threshold')}" for gate in failed_gates)
    lines.append("")
    return "\n".join(lines)
