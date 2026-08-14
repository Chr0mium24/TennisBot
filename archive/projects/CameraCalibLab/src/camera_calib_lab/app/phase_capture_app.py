from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from camera_calib_lab.app.display_windows import (
    destroy_window,
    make_fullscreen,
    preview_display_size,
    resized_preview_frame,
    show_frame,
    wait_key,
)
from camera_calib_lab.app.keyboard import is_capture_key, is_quit_key
from camera_calib_lab.app.overlay import draw_status_overlay
from camera_calib_lab.capture.devices import FrameSource, OpenCVCameraSource
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.contracts.status import utc_now_iso
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.targets.phase.assets import write_phase_assets

FrameDisplay = Callable[[str, np.ndarray], None]
KeyReader = Callable[[int], int]
WindowCloser = Callable[[str], None]
WindowInitializer = Callable[[str], None]


@dataclass(frozen=True)
class PhaseCaptureApp:
    target: TargetSpec
    output_dir: Path
    image_size: tuple[int, int] = (1280, 720)
    screen_ppi: float = 0.0
    camera: CameraSpec | None = None
    device: str | int = 0
    view_count: int = 1
    frame_source: FrameSource | None = None
    frame_display: FrameDisplay = show_frame
    key_reader: KeyReader = wait_key
    window_initializer: WindowInitializer = make_fullscreen
    window_closer: WindowCloser = destroy_window
    display_window_name: str = "CameraCalibLab Phase Target"
    display_settle_ms: int = 1000
    camera_flush_frames: int = 4

    def run(self) -> dict[str, Any]:
        manifest = write_phase_assets(
            self.target,
            self.output_dir,
            image_size=self.image_size,
            screen_ppi=self.screen_ppi,
        )
        if self.camera is None:
            return {
                **manifest,
                "app": "phase_capture",
                "output_dir": str(self.output_dir),
            }
        return self.run_interactive_capture(manifest)

    def run_interactive_capture(self, phase_manifest: dict[str, Any]) -> dict[str, Any]:
        self.window_initializer(self.display_window_name)
        source = self.frame_source or OpenCVCameraSource(
            self.device,
            width_px=self.camera.width_px if self.camera else None,
            height_px=self.camera.height_px if self.camera else None,
            fps=self.camera.fps if self.camera else None,
        )
        frames: list[FrameSet] = []
        records: list[dict[str, Any]] = []
        status = "ready"
        try:
            for view_index in range(self.view_count):
                if not self.wait_for_capture(view_index, source):
                    status = "partial"
                    break
                frame_set, record = self.capture_phase_view(source, phase_manifest, view_index)
                frames.append(frame_set)
                records.append(record)
        finally:
            source.release()
            self.window_closer(self.display_window_name)
        return self.write_session(phase_manifest, frames, records, status)

    def wait_for_capture(self, view_index: int, source: FrameSource) -> bool:
        while True:
            preview = phase_camera_preview_frame(
                source.read(),
                [
                    f"phase target={self.target.target_id}",
                    f"view={view_index + 1:03d}/{self.view_count}  space=auto-capture xy sequence  q/esc=finish",
                ],
            )
            self.frame_display(self.display_window_name, preview)
            key = self.key_reader(30)
            if is_quit_key(key):
                return False
            if is_capture_key(key):
                return True

    def capture_phase_view(
        self,
        source: FrameSource,
        phase_manifest: dict[str, Any],
        view_index: int,
    ) -> tuple[FrameSet, dict[str, Any]]:
        if self.camera is None:
            raise ValueError("phase capture requires a camera")
        view_id = f"view{view_index + 1:03d}"
        view_dir = self.output_dir / self.camera.camera_id / view_id
        view_dir.mkdir(parents=True, exist_ok=True)
        captured_paths = []
        for frame_record in phase_manifest["frames"]:
            target_frame = self.read_phase_frame(frame_record)
            preview = draw_status_overlay(
                target_frame,
                [f"capturing {view_id}", f"phase frame={int(frame_record['index']):02d}"],
            )
            self.frame_display(self.display_window_name, preview)
            self.key_reader(self.display_settle_ms)
            self.flush_camera_buffer(source)
            captured = source.read()
            output_path = view_dir / f"phase_{int(frame_record['index']):02d}.png"
            if not cv2.imwrite(str(output_path), captured):
                raise RuntimeError(f"failed to write phase capture frame: {output_path}")
            captured_paths.append(output_path)
        metadata = {
            "view_id": view_id,
            "camera_id": self.camera.camera_id,
            "phase_frame_count": len(captured_paths),
            "phase_manifest": str(self.output_dir / "manifest.json"),
            "paths": [str(path) for path in captured_paths],
        }
        write_json(view_dir / "metadata.json", metadata)
        return (
            FrameSet(
                view_id=view_id,
                camera_id=self.camera.camera_id,
                frame_paths=tuple(captured_paths),
                frame_role="phase_sequence",
                metadata={"phase_manifest": str(self.output_dir / "manifest.json"), "interactive": True},
            ),
            metadata,
        )

    def flush_camera_buffer(self, source: FrameSource) -> None:
        for _index in range(max(0, int(self.camera_flush_frames))):
            source.read()

    def write_session(
        self,
        phase_manifest: dict[str, Any],
        frames: list[FrameSet],
        records: list[dict[str, Any]],
        status: str,
    ) -> dict[str, Any]:
        if self.camera is None:
            raise ValueError("phase capture requires a camera")
        session = CaptureSession(
            session_id=self.output_dir.name,
            topology="mono",
            target=self.target,
            camera=self.camera,
            frames=tuple(frames),
            source="real",
            metadata={"capture_backend": "opencv_phase_interactive", "phase_manifest": "manifest.json"},
        )
        capture_manifest = {
            "schema_version": 1,
            "created_at": utc_now_iso(),
            "status": status if frames else "partial",
            "app": "phase_capture",
            "session_root": str(self.output_dir),
            "target": self.target.to_json_dict(),
            "camera": self.camera.to_json_dict(),
            "topology": "mono",
            "frame_set_count": len(frames),
            "phase_frame_count": len(phase_manifest["frames"]),
            "phase_assets": "manifest.json",
            "session": "session.json",
            "frames": records,
        }
        write_json(self.output_dir / "session.json", session.to_json_dict())
        write_json(self.output_dir / "capture_manifest.json", capture_manifest)
        return capture_manifest

    def read_phase_frame(self, frame_record: dict[str, Any]) -> np.ndarray:
        path = self.output_dir / str(frame_record["path"])
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"unreadable phase target frame: {path}")
        return image


def phase_camera_preview_frame(frame: np.ndarray, status_lines: list[str]) -> np.ndarray:
    display_size = preview_display_size(frame.shape)
    preview = resized_preview_frame(frame, display_size)
    return draw_status_overlay(preview, status_lines)
