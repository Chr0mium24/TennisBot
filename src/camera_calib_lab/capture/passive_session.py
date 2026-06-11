from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.contracts.status import utc_now_iso
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.targets.charuco import generate_charuco_image
from camera_calib_lab.targets.checkerboard import generate_checkerboard_image

PASSIVE_IMAGE_NAME = "image.png"


@dataclass(frozen=True)
class PassiveCaptureRequest:
    session_root: Path
    target: TargetSpec
    camera: CameraSpec
    view_count: int
    device: str | int = 0
    dry_run: bool = False


def run_passive_capture(request: PassiveCaptureRequest) -> dict[str, Any]:
    request.session_root.mkdir(parents=True, exist_ok=True)
    frames = []
    provider = dry_run_frame if request.dry_run else opencv_frame
    for index in range(request.view_count):
        view_id = f"view{index + 1:03d}"
        view_dir = request.session_root / request.camera.camera_id / view_id
        view_dir.mkdir(parents=True, exist_ok=True)
        path = view_dir / PASSIVE_IMAGE_NAME
        frame = provider(request, index)
        if not cv2.imwrite(str(path), frame):
            raise RuntimeError(f"failed to write captured frame: {path}")
        frames.append(
            FrameSet(
                view_id=view_id,
                camera_id=request.camera.camera_id,
                frame_paths=(path,),
                frame_role="passive",
                metadata={"dry_run": request.dry_run},
            )
        )
    session = CaptureSession(
        session_id=request.session_root.name,
        topology="mono",
        target=request.target,
        camera=request.camera,
        frames=tuple(frames),
        source="synthetic" if request.dry_run else "real",
        metadata={"capture_backend": "dry_run" if request.dry_run else "opencv", "device": str(request.device)},
    )
    manifest = {
        "schema_version": 1,
        "created_at": utc_now_iso(),
        "status": "ready",
        "session_root": str(request.session_root),
        "target": request.target.to_json_dict(),
        "camera": request.camera.to_json_dict(),
        "topology": "mono",
        "frame_count": len(frames),
        "dry_run": request.dry_run,
        "session": "session.json",
        "frames": [
            {
                "view_id": frame.view_id,
                "camera_id": frame.camera_id,
                "paths": [str(path) for path in frame.frame_paths],
                "frame_role": frame.frame_role,
            }
            for frame in frames
        ],
    }
    write_json(request.session_root / "session.json", session.to_json_dict())
    write_json(request.session_root / "manifest.json", manifest)
    write_summary(request.session_root / "summary.md", manifest)
    return manifest


def dry_run_frame(request: PassiveCaptureRequest, index: int) -> np.ndarray:
    if request.target.target_type in {"checkerboard", "charuco"}:
        return dry_run_target_frame(request)
    image = np.full((request.camera.height_px, request.camera.width_px, 3), 235, dtype=np.uint8)
    inset = 40 + 4 * (index % 5)
    cv2.rectangle(
        image,
        (inset, inset),
        (request.camera.width_px - inset, request.camera.height_px - inset),
        (35, 35, 35),
        thickness=3,
    )
    cv2.putText(
        image,
        f"{request.target.target_id} {index + 1:03d}",
        (max(12, inset), max(48, request.camera.height_px // 2)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (20, 20, 20),
        thickness=2,
        lineType=cv2.LINE_AA,
    )
    return image


def dry_run_target_frame(request: PassiveCaptureRequest) -> np.ndarray:
    margin = max(24, min(request.camera.width_px, request.camera.height_px) // 18)
    if request.target.target_type == "checkerboard":
        square_px = max(24, min((request.camera.width_px - 2 * margin) // 10, (request.camera.height_px - 2 * margin) // 7))
        gray = generate_checkerboard_image(request.target, square_px=square_px, margin_px=margin)
        canvas = np.full((request.camera.height_px, request.camera.width_px), 255, dtype=np.uint8)
        y0 = max(0, (request.camera.height_px - gray.shape[0]) // 2)
        x0 = max(0, (request.camera.width_px - gray.shape[1]) // 2)
        canvas[y0 : y0 + gray.shape[0], x0 : x0 + gray.shape[1]] = gray
        gray = canvas
    else:
        gray = generate_charuco_image(
            request.target,
            image_size=(request.camera.width_px, request.camera.height_px),
            margin_px=margin,
        )
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def opencv_frame(request: PassiveCaptureRequest, _index: int) -> np.ndarray:
    device: int | str = int(request.device) if str(request.device).isdigit() else request.device
    capture = cv2.VideoCapture(device)
    try:
        if not capture.isOpened():
            raise RuntimeError(f"could not open camera device: {request.device}")
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, request.camera.width_px)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, request.camera.height_px)
        ok, frame = capture.read()
        if not ok or frame is None:
            raise RuntimeError(f"could not read frame from camera device: {request.device}")
        return frame
    finally:
        capture.release()


def write_summary(path: Path, manifest: dict[str, Any]) -> None:
    lines = [
        "# Passive Capture Session",
        "",
        f"- status: {manifest['status']}",
        f"- target: {manifest['target']['target_id']}",
        f"- camera: {manifest['camera']['camera_id']}",
        f"- image size: {manifest['camera']['width_px']} x {manifest['camera']['height_px']} px",
        f"- frames: {manifest['frame_count']}",
        f"- dry run: {manifest['dry_run']}",
        "",
        "| view | camera | frame |",
        "|---|---|---|",
    ]
    for frame in manifest["frames"]:
        lines.append(f"| {frame['view_id']} | {frame['camera_id']} | {frame['paths'][0]} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
