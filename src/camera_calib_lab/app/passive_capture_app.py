from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from camera_calib_lab.app.display_windows import (
    destroy_window,
    preview_display_size,
    resized_preview_frame,
    show_preview_frame,
    wait_key,
)
from camera_calib_lab.app.keyboard import is_capture_key, is_quit_key
from camera_calib_lab.app.overlay import draw_detection_points, draw_status_overlay
from camera_calib_lab.capture.devices import FrameSource, OpenCVCameraSource
from camera_calib_lab.capture.frame_quality import exposure_is_usable
from camera_calib_lab.capture.passive_session import PASSIVE_IMAGE_NAME, PassiveCaptureRequest, run_passive_capture, write_summary
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.contracts.status import utc_now_iso
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.registries.detectors import detector_registry
from camera_calib_lab.registries.loader import load_builtin_plugins

FrameDisplay = Callable[[str, np.ndarray], None]
KeyReader = Callable[[int], int]
WindowCloser = Callable[[str], None]


@dataclass(frozen=True)
class PassiveCaptureApp:
    request: PassiveCaptureRequest
    detector_id: str = ""
    frame_source: FrameSource | None = None
    frame_display: FrameDisplay = show_preview_frame
    key_reader: KeyReader = wait_key
    window_closer: WindowCloser = destroy_window
    window_name: str = "CameraCalibLab Passive Capture"

    def run(self) -> dict[str, Any]:
        if self.request.dry_run and self.frame_source is None:
            return run_passive_capture(self.request)
        return self.run_interactive()

    def run_interactive(self) -> dict[str, Any]:
        load_builtin_plugins()
        source = self.frame_source or OpenCVCameraSource(
            self.request.device,
            width_px=self.request.camera.width_px,
            height_px=self.request.camera.height_px,
            fps=self.request.camera.fps,
        )
        frames: list[FrameSet] = []
        frame_records: list[dict[str, Any]] = []
        last_points: tuple[tuple[float, float], ...] = ()
        status = "ready"
        try:
            while len(frames) < self.request.view_count:
                frame = source.read()
                mean_gray = mean_gray_value(frame)
                exposure_ok = exposure_is_usable(mean_gray)
                preview = passive_preview_frame(
                    frame,
                    last_points,
                    [
                        f"target={self.request.target.target_id}",
                        f"view={len(frames) + 1:03d}/{self.request.view_count}  space=capture  q/esc=finish",
                        f"mean_gray={mean_gray:.1f} exposure={'ok' if exposure_ok else 'check'}",
                    ],
                )
                self.frame_display(self.window_name, preview)
                key = self.key_reader(30)
                if is_quit_key(key):
                    status = "partial"
                    break
                if is_capture_key(key):
                    frame_set, record, last_points = self.capture_frame(frame, len(frames), mean_gray, exposure_ok)
                    frames.append(frame_set)
                    frame_records.append(record)
        finally:
            source.release()
            self.window_closer(self.window_name)
        return self.write_session(frames, frame_records, status)

    def capture_frame(
        self,
        frame: np.ndarray,
        index: int,
        mean_gray: float,
        exposure_ok: bool,
    ) -> tuple[FrameSet, dict[str, Any], tuple[tuple[float, float], ...]]:
        view_id = f"view{index + 1:03d}"
        view_dir = self.request.session_root / self.request.camera.camera_id / view_id
        view_dir.mkdir(parents=True, exist_ok=True)
        frame_path = view_dir / PASSIVE_IMAGE_NAME
        if not cv2.imwrite(str(frame_path), frame):
            raise RuntimeError(f"failed to write captured frame: {frame_path}")
        frame_set = FrameSet(
            view_id=view_id,
            camera_id=self.request.camera.camera_id,
            frame_paths=(frame_path,),
            frame_role="passive",
            metadata={"mean_gray": float(mean_gray), "exposure_usable": bool(exposure_ok), "interactive": True},
        )
        points = self.detect_preview_points(frame_set)
        record = {
            "view_id": view_id,
            "camera_id": self.request.camera.camera_id,
            "paths": [str(frame_path)],
            "frame_role": "passive",
            "quality": {"mean_gray": float(mean_gray), "exposure_usable": bool(exposure_ok)},
            "detected_point_count": len(points),
        }
        write_json(view_dir / "metadata.json", record)
        return frame_set, record, points

    def detect_preview_points(self, frame_set: FrameSet) -> tuple[tuple[float, float], ...]:
        detector_id = self.detector_id or default_detector_for_target(self.request.target.target_type)
        detector = detector_registry.get(detector_id)
        session = CaptureSession(
            session_id=f"{self.request.session_root.name}:preview:{frame_set.view_id}",
            topology="mono",
            target=self.request.target,
            camera=self.request.camera,
            frames=(frame_set,),
            source="real",
        )
        observations = detector.detect(session)
        if not observations.views or not observations.views[0].accepted:
            return ()
        return observations.views[0].image_points

    def write_session(self, frames: list[FrameSet], frame_records: list[dict[str, Any]], status: str) -> dict[str, Any]:
        self.request.session_root.mkdir(parents=True, exist_ok=True)
        session = CaptureSession(
            session_id=self.request.session_root.name,
            topology="mono",
            target=self.request.target,
            camera=self.request.camera,
            frames=tuple(frames),
            source="real",
            metadata={"capture_backend": "opencv_interactive", "device": str(self.request.device)},
        )
        manifest = {
            "schema_version": 1,
            "created_at": utc_now_iso(),
            "status": status if frames else "partial",
            "session_root": str(self.request.session_root),
            "target": self.request.target.to_json_dict(),
            "camera": self.request.camera.to_json_dict(),
            "topology": "mono",
            "frame_count": len(frames),
            "dry_run": False,
            "interactive": True,
            "session": "session.json",
            "frames": frame_records,
        }
        write_json(self.request.session_root / "session.json", session.to_json_dict())
        write_json(self.request.session_root / "manifest.json", manifest)
        write_summary(self.request.session_root / "summary.md", manifest)
        return manifest


def mean_gray_value(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return float(np.mean(gray))


def passive_preview_frame(
    frame: np.ndarray,
    points: tuple[tuple[float, float], ...],
    status_lines: list[str],
) -> np.ndarray:
    display_size = preview_display_size(frame.shape)
    preview = resized_preview_frame(frame, display_size)
    display_points = scaled_points(points, frame.shape, display_size)
    if display_points:
        preview = draw_detection_points(preview, display_points)
    return draw_status_overlay(preview, status_lines)


def scaled_points(
    points: tuple[tuple[float, float], ...],
    frame_shape: tuple[int, ...],
    display_size: tuple[int, int],
) -> tuple[tuple[float, float], ...]:
    if not points:
        return ()
    source_height, source_width = int(frame_shape[0]), int(frame_shape[1])
    display_width, display_height = display_size
    scale_x = display_width / source_width
    scale_y = display_height / source_height
    return tuple((float(x) * scale_x, float(y) * scale_y) for x, y in points)


def default_detector_for_target(target_type: str) -> str:
    defaults = {
        "checkerboard": "checkerboard.opencv",
        "charuco": "charuco.opencv",
        "circle_grid": "circle_grid.opencv",
    }
    if target_type not in defaults:
        raise ValueError(f"no passive preview detector for target type: {target_type}")
    return defaults[target_type]
