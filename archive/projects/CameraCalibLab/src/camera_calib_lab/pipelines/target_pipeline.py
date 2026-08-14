from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.targets.charuco import write_charuco_board_image
from camera_calib_lab.targets.checkerboard import write_checkerboard_image
from camera_calib_lab.targets.circle_grid import write_circle_grid_image
from camera_calib_lab.targets.phase.assets import write_phase_assets


PIPELINE = "target"


def generate_target_artifact(
    target_id: str,
    output_path: Path,
    width: int = 1600,
    height: int = 1100,
    margin_px: int = 40,
    square_px: int = 80,
    spacing_px: int = 72,
    screen_ppi: float = 0.0,
) -> dict[str, Any]:
    load_builtin_plugins()
    target = target_registry.get(target_id)
    spec = target.default_spec()
    target_spec = TargetSpec(
        target_id=spec.target_id,
        target_type=spec.target_type,
        parameters=spec.parameters,
        physical_units=spec.physical_units,
    )
    if spec.target_type == "charuco":
        return write_charuco_board_image(
            target_spec,
            output_path,
            image_size=(int(width), int(height)),
            margin_px=int(margin_px),
        )
    if spec.target_type == "checkerboard":
        return write_checkerboard_image(
            target_spec,
            output_path,
            square_px=int(square_px),
            margin_px=int(margin_px),
        )
    if spec.target_type == "circle_grid":
        return write_circle_grid_image(
            target_spec,
            output_path,
            spacing_px=int(spacing_px),
            margin_px=int(margin_px),
        )
    if spec.target_type == "phase_screen":
        return write_phase_assets(
            target_spec,
            output_path,
            image_size=(int(width), int(height)),
            screen_ppi=float(screen_ppi),
        )
    raise ValueError("target generate supports charuco.board, checkerboard.board, circle_grid.board, and phase.screen")


def inspect_target(
    target_id: str = "",
    artifact_path: Path | None = None,
) -> dict[str, Any]:
    if not target_id and artifact_path is None:
        raise ValueError("target inspect requires --target, --path, or both")
    load_builtin_plugins()
    payload: dict[str, Any] = {"status": "ready"}
    if target_id:
        target = target_registry.get(target_id)
        payload["registered_target"] = {
            "id": target.id,
            "name": target.name,
            "target_type": target.target_type,
            "default_spec": target.default_spec().to_json_dict(),
        }
    if artifact_path is not None:
        payload["artifact"] = inspect_target_artifact(artifact_path)
    return payload


def inspect_target_artifact(path: Path) -> dict[str, Any]:
    metadata_path = target_metadata_path(path)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{metadata_path} must contain a JSON object")
    target = payload.get("target", {})
    return {
        "path": str(path),
        "metadata_path": str(metadata_path),
        "kind": "phase_assets" if path.is_dir() else "target_image",
        "status": str(payload.get("status", "ready")),
        "target_id": target.get("target_id") if isinstance(target, dict) else None,
        "target_type": target.get("target_type") if isinstance(target, dict) else None,
        "image_size_px": payload.get("image_size_px"),
        "frame_count": len(payload.get("frames", [])) if isinstance(payload.get("frames", []), list) else 0,
        "metadata": payload,
    }


def target_metadata_path(path: Path) -> Path:
    if path.is_dir():
        candidate = path / "manifest.json"
    elif path.suffix == ".json":
        candidate = path
    else:
        candidate = path.with_suffix(path.suffix + ".json")
    if not candidate.exists():
        raise FileNotFoundError(f"target metadata not found: {candidate}")
    return candidate
