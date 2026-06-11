from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def validate_hardware_artifacts(
    capture_dir: Path,
    calibration_dir: Path | None = None,
    comparison_dir: Path | None = None,
    phase_dir: Path | None = None,
    min_accepted_views: int = 10,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.extend(validate_capture_dir(capture_dir, min_accepted_views=min_accepted_views))
    if calibration_dir is not None:
        checks.extend(validate_calibration_dir(calibration_dir))
    if comparison_dir is not None:
        checks.extend(validate_comparison_dir(comparison_dir))
    if phase_dir is not None:
        checks.extend(validate_phase_dir(phase_dir))
    accepted = all(check["accepted"] for check in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "capture_dir": str(capture_dir),
        "calibration_dir": str(calibration_dir) if calibration_dir else None,
        "comparison_dir": str(comparison_dir) if comparison_dir else None,
        "phase_dir": str(phase_dir) if phase_dir else None,
        "checks": checks,
        "issue_count": sum(1 for check in checks if not check["accepted"]),
    }


def probe_hardware_environment(
    video_paths: list[Path] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    environment = os.environ if env is None else env
    paths = sorted(video_paths if video_paths is not None else Path("/dev").glob("video*"))
    video_devices = [str(path) for path in paths]
    display = environment.get("DISPLAY", "")
    wayland_display = environment.get("WAYLAND_DISPLAY", "")
    checks = [
        check("video device nodes exist", bool(video_devices), video_devices),
        check("display environment exists", bool(display or wayland_display), {"DISPLAY": display, "WAYLAND_DISPLAY": wayland_display}),
    ]
    accepted = all(item["accepted"] for item in checks)
    return {
        "schema_version": 1,
        "accepted": accepted,
        "status": "ready" if accepted else "partial",
        "video_devices": video_devices,
        "display": {"DISPLAY": display, "WAYLAND_DISPLAY": wayland_display},
        "checks": checks,
        "issue_count": sum(1 for item in checks if not item["accepted"]),
        "notes": [
            "probe is non-invasive: it does not open the camera or read frames",
            "run hardware validate after real capture/calibration/comparison artifacts are saved",
        ],
    }


def validate_capture_dir(capture_dir: Path, min_accepted_views: int) -> list[dict[str, Any]]:
    manifest = read_json(capture_dir / "manifest.json")
    session = read_json(capture_dir / "session.json")
    frame_count = int(manifest.get("frame_count", len(session.get("frames", [])) or 0))
    return [
        check("capture manifest exists", manifest is not None, str(capture_dir / "manifest.json")),
        check("capture session exists", session is not None, str(capture_dir / "session.json")),
        check("capture status is ready", manifest.get("status") == "ready", manifest.get("status")),
        check("capture is not dry-run", manifest.get("dry_run") is False, manifest.get("dry_run")),
        check("capture source is real", session.get("source") == "real", session.get("source")),
        check("capture has enough views", frame_count >= min_accepted_views, frame_count),
    ]


def validate_calibration_dir(calibration_dir: Path) -> list[dict[str, Any]]:
    manifest = read_json(calibration_dir / "manifest.json")
    calibration = read_json(calibration_dir / "calibration.json")
    metrics = calibration.get("metrics", {}) if isinstance(calibration.get("metrics", {}), dict) else {}
    return [
        check("calibration manifest exists", manifest is not None, str(calibration_dir / "manifest.json")),
        check("calibration result exists", calibration is not None, str(calibration_dir / "calibration.json")),
        check("calibration status is ready", calibration.get("status") == "ready", calibration.get("status")),
        check("validation_rms_px is recorded", metrics.get("validation_rms_px") is not None, metrics.get("validation_rms_px")),
    ]


def validate_comparison_dir(comparison_dir: Path) -> list[dict[str, Any]]:
    result = read_json(comparison_dir / "result.json")
    manifest = read_json(comparison_dir / "manifest.json")
    dataset = result.get("dataset", {}) if isinstance(result.get("dataset", {}), dict) else {}
    return [
        check("comparison result exists", result is not None, str(comparison_dir / "result.json")),
        check("comparison manifest exists", manifest is not None, str(comparison_dir / "manifest.json")),
        check("comparison status is ready", result.get("status") == "ready", result.get("status")),
        check("comparison has rankings", bool(result.get("rankings")), len(result.get("rankings", []))),
        check("comparison is session-backed", "session" in dataset, dataset.get("session")),
        check("comparison review exists", (comparison_dir / "review.html").exists(), str(comparison_dir / "review.html")),
        check("comparison prediction exists", (comparison_dir / "prediction.json").exists(), str(comparison_dir / "prediction.json")),
    ]


def validate_phase_dir(phase_dir: Path) -> list[dict[str, Any]]:
    capture_manifest = read_json(phase_dir / "capture_manifest.json")
    session = read_json(phase_dir / "session.json")
    frames = session.get("frames", []) if isinstance(session.get("frames", []), list) else []
    full_sequences = [
        frame
        for frame in frames
        if frame.get("frame_role") == "phase_sequence" and len(frame.get("frame_paths", [])) > 1
    ]
    return [
        check("phase capture manifest exists", capture_manifest is not None, str(phase_dir / "capture_manifest.json")),
        check("phase session exists", session is not None, str(phase_dir / "session.json")),
        check("phase capture status is ready", capture_manifest.get("status") == "ready", capture_manifest.get("status")),
        check("phase session has sequence frames", bool(full_sequences), len(full_sequences)),
    ]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def check(name: str, accepted: bool, evidence: Any) -> dict[str, Any]:
    return {"name": name, "accepted": bool(accepted), "evidence": evidence}
