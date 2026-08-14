from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from camera_calib_lab.app.display_windows import preview_display_size, resized_preview_frame
from camera_calib_lab.app.passive_capture_app import PassiveCaptureApp, passive_preview_frame, scaled_points
from camera_calib_lab.app.phase_capture_app import PhaseCaptureApp, phase_camera_preview_frame
from camera_calib_lab.app.review_app import review_app_manifest
from camera_calib_lab.capture.passive_session import PassiveCaptureRequest, dry_run_target_frame
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.simulation.synthetic_session import synthetic_mono_observations
from camera_calib_lab.solvers.refinement.bundle_adjustment import refine_mono_intrinsics
from camera_calib_lab.solvers.refinement.robust_ball import robust_inlier_mask


def test_review_app_manifest_describes_bun_ui() -> None:
    manifest = review_app_manifest(Path("."), artifact_path=Path("runs/experiments/smoke/result.json"), port=4199)

    assert manifest["kind"] == "review_app"
    assert manifest["url"].startswith("http://127.0.0.1:4199/frontend/review/dist/index.html")
    assert manifest["serve_command"][:2] == ["bun", "./scripts/serve.ts"]


def test_phase_capture_app_writes_phase_assets(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("phase.screen").default_spec()

    manifest = PhaseCaptureApp(target=target, output_dir=tmp_path / "phase", image_size=(160, 90)).run()

    assert manifest["app"] == "phase_capture"
    assert manifest["status"] == "ready"
    assert (tmp_path / "phase" / "manifest.json").exists()
    assert (tmp_path / "phase" / "display.html").exists()


def test_passive_capture_app_interactive_loop_writes_session(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("checkerboard.board").default_spec()
    camera = CameraSpec(camera_id="cam1", width_px=640, height_px=480)
    request = PassiveCaptureRequest(
        session_root=tmp_path / "passive_session",
        target=target,
        camera=camera,
        view_count=1,
        dry_run=False,
    )
    frame = dry_run_target_frame(PassiveCaptureRequest(**{**request.__dict__, "dry_run": True}))

    manifest = PassiveCaptureApp(
        request=request,
        frame_source=FakeFrameSource([frame]),
        frame_display=noop_display,
        key_reader=KeySequence([32]),
        window_closer=noop_window,
    ).run()

    assert manifest["status"] == "ready"
    assert manifest["interactive"] is True
    assert manifest["frames"][0]["detected_point_count"] == 54
    assert (tmp_path / "passive_session" / "session.json").exists()
    metadata = json.loads((tmp_path / "passive_session" / "cam1" / "view001" / "metadata.json").read_text())
    assert metadata["quality"]["exposure_usable"] is True


def test_phase_capture_app_interactive_loop_writes_phase_session(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("phase.screen").default_spec()
    camera = CameraSpec(camera_id="cam1", width_px=160, height_px=90)
    fake_frames = [np.full((90, 160, 3), 90 + index, dtype=np.uint8) for index in range(120)]

    key_reader = KeySequence([32])
    manifest = PhaseCaptureApp(
        target=target,
        output_dir=tmp_path / "phase_session",
        image_size=(160, 90),
        camera=camera,
        view_count=1,
        frame_source=FakeFrameSource(fake_frames),
        frame_display=noop_display,
        key_reader=key_reader,
        window_initializer=noop_window,
        window_closer=noop_window,
    ).run()

    assert manifest["status"] == "ready"
    assert manifest["frame_set_count"] == 1
    assert key_reader.call_count == manifest["phase_frame_count"] + 1
    assert key_reader.delays.count(1000) == manifest["phase_frame_count"]
    assert fake_frames[0].mean() == 90.0
    assert cv2.imread(str(tmp_path / "phase_session" / "cam1" / "view001" / "phase_00.png")).mean() == 95.0
    assert fake_frames[0].mean() != cv2.imread(str(tmp_path / "phase_session" / "cam1" / "view001" / "phase_00.png")).mean()
    assert (tmp_path / "phase_session" / "session.json").exists()


def test_phase_camera_preview_uses_live_camera_frame_before_sequence_capture() -> None:
    frame = np.full((2160, 3840, 3), 90, dtype=np.uint8)

    preview = phase_camera_preview_frame(frame, ["space=auto-capture xy sequence"])

    assert preview.shape == (720, 1280, 3)
    assert preview[200, 200].mean() == 90.0


def test_passive_preview_scales_large_camera_frames_to_resizable_window_size() -> None:
    assert preview_display_size((2160, 3840, 3)) == (1280, 720)
    assert preview_display_size((480, 640, 3)) == (640, 480)


def test_passive_preview_resizes_display_frame_without_changing_saved_frame_contract() -> None:
    frame = np.zeros((2160, 3840, 3), dtype=np.uint8)

    preview = resized_preview_frame(frame, (1280, 720))

    assert preview.shape == (720, 1280, 3)
    assert frame.shape == (2160, 3840, 3)


def test_passive_preview_draws_scaled_points_on_the_display_frame() -> None:
    frame = np.zeros((2160, 3840, 3), dtype=np.uint8)

    preview = passive_preview_frame(frame, ((1920.0, 1080.0),), ["preview"])

    assert preview.shape == (720, 1280, 3)
    assert scaled_points(((1920.0, 1080.0),), frame.shape, (1280, 720)) == ((640.0, 360.0),)
    assert preview[360, 640].any()


def test_robust_inlier_mask_rejects_large_residual() -> None:
    residuals = np.asarray([[0.1, 0.0], [0.2, 0.1], [25.0, 0.0]], dtype=np.float64)

    mask, report = robust_inlier_mask(residuals, threshold_px=1.0)

    assert mask.tolist() == [True, True, False]
    assert report.outlier_count == 1


def test_refine_mono_intrinsics_returns_ready_result() -> None:
    observations, ground_truth = synthetic_mono_observations(
        observation_id="refinement_unit",
        target_type="checkerboard",
        noise_px=0.02,
    )

    result = refine_mono_intrinsics(observations, ground_truth["camera_matrix"], ground_truth["dist_coeffs"])

    assert result.status == ArtifactStatus.READY
    assert result.camera_matrix is not None
    assert result.metrics["accepted_views"] == 8


class FakeFrameSource:
    def __init__(self, frames: list[np.ndarray]) -> None:
        self.frames = frames
        self.index = 0
        self.released = False

    def read(self) -> np.ndarray:
        frame = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return frame.copy()

    def release(self) -> None:
        self.released = True


class KeySequence:
    def __init__(self, keys: list[int]) -> None:
        self.keys = keys
        self.call_count = 0
        self.delays: list[int] = []

    def __call__(self, delay_ms: int) -> int:
        self.call_count += 1
        self.delays.append(delay_ms)
        if self.keys:
            return self.keys.pop(0)
        return -1


def noop_display(_window_name: str, _frame: np.ndarray) -> None:
    return None


def noop_window(_window_name: str) -> None:
    return None
