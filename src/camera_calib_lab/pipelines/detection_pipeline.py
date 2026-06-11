from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry


PIPELINE = "detection"


def run_detection_on_session(
    session_path: Path,
    output_path: Path | None,
    detector_id: str = "",
    method_id: str = "",
) -> dict[str, Any]:
    load_builtin_plugins()
    session = read_capture_session(session_path)
    resolved_method_id = method_id
    if method_id:
        method = method_registry.get(method_id)
        if method.topology != session.topology:
            raise ValueError(f"{method_id} requires {method.topology} observations, but session is {session.topology}")
        if method.target_id != session.target.target_id:
            raise ValueError(f"{method_id} expects target {method.target_id}, but session uses {session.target.target_id}")
        if detector_id and detector_id != method.detector_id:
            raise ValueError(f"{method_id} uses detector {method.detector_id}, not {detector_id}")
        detector_id = method.detector_id
    detector_id = detector_id or detector_id_for_target(session.target.target_type)
    detector = detector_registry.get(detector_id)
    observations = detector.detect(session)
    output = output_path or session_path / "observations.json"
    write_json(output, observations.to_json_dict())
    return {
        "status": "ready" if observations.accepted_views() else "partial",
        "detector": detector_id,
        "method": resolved_method_id or None,
        "session": str(session_path),
        "output": str(output),
        "view_count": len(observations.views),
        "accepted_view_count": len(observations.accepted_views()),
        "image_size": list(observations.image_size),
    }


def detector_id_for_target(target_type: str) -> str:
    defaults = {
        "checkerboard": "checkerboard.opencv",
        "charuco": "charuco.opencv",
        "circle_grid": "circle_grid.opencv",
        "phase_screen": "phase.multifrequency_decode",
    }
    if target_type not in defaults:
        raise ValueError(f"no default detector for target type: {target_type}")
    return defaults[target_type]
