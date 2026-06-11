from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, run_passive_capture
from camera_calib_lab.contracts.camera import CameraSpec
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
