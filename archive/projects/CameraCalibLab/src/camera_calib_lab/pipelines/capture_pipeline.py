from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from camera_calib_lab.app.passive_capture_app import PassiveCaptureApp
from camera_calib_lab.app.phase_capture_app import PhaseCaptureApp
from camera_calib_lab.capture.audit import audit_capture_session
from camera_calib_lab.capture.phase_quality import audit_phase_photometric_session
from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, run_passive_capture
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.io.session_io import read_capture_session
from camera_calib_lab.io.yaml_io import read_yaml
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.targets.base import TargetPlugin


PIPELINE = "capture"


@dataclass(frozen=True)
class CaptureRequestParts:
    target: TargetPlugin
    camera: CameraSpec
    output: Path
    view_count: int
    device: str | int
    capture_config: dict[str, Any]

    def passive_request(self, dry_run: bool = False) -> PassiveCaptureRequest:
        return PassiveCaptureRequest(
            session_root=self.output,
            target=self.target.default_spec(),
            camera=self.camera,
            view_count=self.view_count,
            device=self.device,
            dry_run=dry_run,
        )


def run_passive_capture_from_config(
    config_path: Path,
    output_path: Path | None = None,
    view_count: int = 0,
    device: str | int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    parts = capture_request_parts_from_config(config_path, output_path, view_count, device)
    return run_passive_capture(parts.passive_request(dry_run=dry_run))


def run_passive_capture_gui_from_config(
    config_path: Path,
    output_path: Path | None = None,
    view_count: int = 0,
    device: str | int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    parts = capture_request_parts_from_config(config_path, output_path, view_count, device)
    return PassiveCaptureApp(
        request=parts.passive_request(dry_run=dry_run),
        detector_id=str(parts.capture_config.get("detector", "")),
    ).run()


def run_phase_capture_gui_from_config(
    config_path: Path,
    output_path: Path | None = None,
    view_count: int = 0,
    device: str | int | None = None,
    assets_only: bool = False,
) -> dict[str, Any]:
    parts = capture_request_parts_from_config(config_path, output_path, view_count, device)
    if parts.target.target_type != "phase_screen":
        raise ValueError(f"phase-gui requires a phase target, got {parts.target.target_type}")
    app = PhaseCaptureApp(
        target=parts.target.default_spec(),
        output_dir=parts.output,
        image_size=(parts.camera.width_px, parts.camera.height_px),
        screen_ppi=float(parts.capture_config.get("screen_ppi", 0.0)),
        camera=None if assets_only else parts.camera,
        device=parts.device,
        view_count=parts.view_count,
    )
    return app.run()


def audit_capture_session_path(session_path: Path, output_path: Path | None = None) -> dict[str, Any]:
    session = read_capture_session(session_path)
    result = audit_capture_session(session)
    if output_path is not None:
        write_json(output_path, result)
    return result


def audit_phase_photometric_session_path(session_path: Path, output_path: Path | None = None) -> dict[str, Any]:
    session = read_capture_session(session_path)
    result = audit_phase_photometric_session(session)
    if output_path is not None:
        write_json(output_path, result)
    return result


def capture_request_parts_from_config(
    config_path: Path,
    output_path: Path | None = None,
    view_count: int = 0,
    device: str | int | None = None,
) -> CaptureRequestParts:
    load_builtin_plugins()
    raw_config = read_yaml(config_path)
    capture_config = raw_config.get("capture", {})
    outputs = raw_config.get("outputs", {})
    if not isinstance(capture_config, dict) or not isinstance(outputs, dict):
        raise ValueError("capture config must contain mapping keys: capture and outputs")
    target_id = str(capture_config.get("target", "checkerboard.board"))
    target = target_registry.get(target_id)
    camera_config = capture_config.get("camera", {})
    if not isinstance(camera_config, dict):
        raise ValueError("capture.camera must be a mapping")
    camera = CameraSpec(
        camera_id=str(camera_config.get("camera_id", "cam1")),
        width_px=int(camera_config.get("width_px", 1280)),
        height_px=int(camera_config.get("height_px", 720)),
        fps=float(camera_config.get("fps", 30.0)),
    )
    output = output_path or Path(str(outputs.get("root", "captures/local/passive_session")))
    resolved_view_count = int(view_count or capture_config.get("view_count", 1))
    resolved_device = device if device not in {None, ""} else camera_config.get("device", 0)
    return CaptureRequestParts(
        target=target,
        camera=camera,
        output=output,
        view_count=resolved_view_count,
        device=resolved_device,
        capture_config=capture_config,
    )
