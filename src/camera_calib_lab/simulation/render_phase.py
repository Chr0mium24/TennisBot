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
from camera_calib_lab.detection.phase.photometric import CandidateImagingModel, apply_candidate_psf
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.targets.phase.assets import phase_object_points, write_display_html, write_summary
from camera_calib_lab.targets.phase.render import phase_control_centers, render_phase_frames


@dataclass(frozen=True)
class RenderedPhaseView:
    view_id: str
    phase_manifest_path: Path
    frame_paths: tuple[Path, ...]
    pose_rvec: tuple[float, float, float]
    pose_tvec_m: tuple[float, float, float]
    projected_quad_px: tuple[tuple[float, float], ...]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "view_id": self.view_id,
            "phase_manifest_path": str(self.phase_manifest_path),
            "frame_paths": [str(path) for path in self.frame_paths],
            "pose_rvec": list(self.pose_rvec),
            "pose_tvec_m": list(self.pose_tvec_m),
            "projected_quad_px": [list(point) for point in self.projected_quad_px],
        }


def write_warped_phase_assets(
    spec: TargetSpec,
    output_dir: Path,
    source_size: tuple[int, int] = (640, 360),
    image_size: tuple[int, int] = (640, 360),
    screen_ppi: float = 0.0,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    source_frames, source_records = render_phase_frames(spec, image_size=source_size)
    source_quad = image_quad(source_size)
    destination_quad = warped_camera_quad(image_size)
    homography = cv2.getPerspectiveTransform(source_quad, destination_quad)
    source_centers = phase_control_centers(spec, image_size=source_size)
    image_centers = cv2.perspectiveTransform(source_centers.reshape(-1, 1, 2).astype(np.float32), homography).reshape(-1, 2)
    object_points = phase_object_points(source_centers, screen_ppi=screen_ppi)
    frame_records = []
    for index, (frame, record) in enumerate(zip(source_frames, source_records)):
        warped = cv2.warpPerspective(frame, homography, image_size, flags=cv2.INTER_LINEAR, borderValue=0)
        path = frames_dir / f"phase_{index:02d}.png"
        if not cv2.imwrite(str(path), warped):
            raise RuntimeError(f"failed to write warped phase frame: {path}")
        frame_records.append(
            {
                **record,
                "path": f"frames/phase_{index:02d}.png",
                "min_intensity": int(np.min(warped)),
                "mean_intensity": float(np.mean(warped)),
                "max_intensity": int(np.max(warped)),
            }
        )
    manifest = {
        "created_at": utc_now_iso(),
        "status": "ready",
        "render_model": "homography_warped_phase_capture",
        "target": spec.to_json_dict(),
        "source_size_px": [int(source_size[0]), int(source_size[1])],
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "screen_ppi": float(screen_ppi),
        "display": {
            "html": "display.html",
            "frame_hold_ms": int(spec.parameters.get("frame_hold_ms", 900)),
        },
        "geometry": {
            "centers_px": [[float(x), float(y)] for x, y in image_centers.tolist()],
            "phase_reference_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
            "object_points": [[float(x), float(y), 0.0] for x, y in object_points.tolist()],
            "source_quad_px": [[float(x), float(y)] for x, y in source_quad.tolist()],
            "image_quad_px": [[float(x), float(y)] for x, y in destination_quad.tolist()],
            "source_to_image_homography": [[float(value) for value in row] for row in homography.tolist()],
        },
        "frames": frame_records,
    }
    (output_dir / "manifest.json").write_text(json_dumps(manifest), encoding="utf-8")
    write_display_html(output_dir / "display.html", manifest)
    write_summary(output_dir / "summary.md", manifest)
    return manifest


def render_camera_model_phase_session(
    spec: TargetSpec,
    output_dir: Path,
    view_count: int = 6,
    source_size: tuple[int, int] = (640, 360),
    image_size: tuple[int, int] = (960, 540),
    screen_width_m: float = 0.42,
    camera_id: str = "cam1",
    imaging: CandidateImagingModel | None = None,
    noise_sigma: float = 0.0,
    seed: int = 20260612,
    manifest_geometry_mode: str = "exact",
    temporal_blend: float = 0.0,
    frame_shift_per_index_px: tuple[float, float] = (0.0, 0.0),
    moire_contrast: float = 0.0,
    moire_period_px: tuple[float, float] = (18.0, 18.0),
    vertical_band_contrast: float = 0.0,
    vertical_band_period_px: float = 96.0,
    stale_frame_interval: int = 0,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    source_frames, source_records = render_phase_frames(spec, image_size=source_size)
    source_centers = phase_control_centers(spec, image_size=source_size)
    object_points = phase_screen_object_points_m(source_centers, source_size, screen_width_m)
    source_quad = image_quad(source_size)
    screen_quad_m = phase_screen_corners_m(source_size, screen_width_m)
    camera_matrix = phase_camera_matrix(image_size)
    distortion = np.zeros((5, 1), dtype=np.float64)
    rng = np.random.default_rng(seed)
    views: list[RenderedPhaseView] = []
    frame_sets: list[FrameSet] = []
    frame_records: list[dict[str, Any]] = []
    for index in range(int(view_count)):
        view_id = f"view{index + 1:03d}"
        view_dir = output_dir / camera_id / view_id
        view_dir.mkdir(parents=True, exist_ok=True)
        rvec, tvec = phase_target_pose(index, view_count)
        image_quad_px = project_phase_screen_quad(screen_quad_m, rvec, tvec, camera_matrix, distortion)
        homography = cv2.getPerspectiveTransform(source_quad, image_quad_px.astype(np.float32))
        image_centers = cv2.perspectiveTransform(
            source_centers.reshape(-1, 1, 2).astype(np.float32),
            homography,
        ).reshape(-1, 2)
        captured_paths = []
        view_frame_records = []
        previous_warped: np.ndarray | None = None
        for frame_index, (source_frame, source_record) in enumerate(zip(source_frames, source_records)):
            warped = cv2.warpPerspective(source_frame, homography, image_size, flags=cv2.INTER_LINEAR, borderValue=0)
            warped = apply_phase_frame_anomalies(
                warped,
                previous_frame=previous_warped,
                frame_index=frame_index,
                temporal_blend=temporal_blend,
                frame_shift_per_index_px=frame_shift_per_index_px,
                moire_contrast=moire_contrast,
                moire_period_px=moire_period_px,
                vertical_band_contrast=vertical_band_contrast,
                vertical_band_period_px=vertical_band_period_px,
                stale_frame_interval=stale_frame_interval,
            )
            previous_warped = warped.copy()
            rendered = apply_phase_imaging(warped, imaging=imaging, noise_sigma=noise_sigma, rng=rng)
            path = view_dir / f"phase_{frame_index:02d}.png"
            if not cv2.imwrite(str(path), rendered):
                raise RuntimeError(f"failed to write rendered phase frame: {path}")
            captured_paths.append(path)
            view_frame_records.append(
                {
                    **source_record,
                    "path": str(path),
                    "min_intensity": int(np.min(rendered)),
                    "mean_intensity": float(np.mean(rendered)),
                    "max_intensity": int(np.max(rendered)),
                }
            )
        manifest = rendered_view_manifest(
            spec=spec,
            source_size=source_size,
            image_size=image_size,
            source_centers=source_centers,
            image_centers=image_centers,
            object_points=object_points,
            source_quad=source_quad,
            image_quad_px=image_quad_px,
            homography=homography,
            frame_records=view_frame_records,
            geometry_mode=manifest_geometry_mode,
            render_metadata={
                "render_model": "camera_model_phase_capture",
                "pose_rvec": [float(value) for value in rvec.reshape(-1).tolist()],
                "pose_tvec_m": [float(value) for value in tvec.reshape(-1).tolist()],
                "screen_width_m": float(screen_width_m),
                "camera_matrix": [[float(value) for value in row] for row in camera_matrix.tolist()],
                "dist_coeffs": [float(value) for value in distortion.reshape(-1).tolist()],
                "imaging": None if imaging is None else imaging.__dict__,
                "noise_sigma": float(noise_sigma),
                "manifest_geometry_mode": str(manifest_geometry_mode),
                "temporal_blend": float(temporal_blend),
                "frame_shift_per_index_px": [float(frame_shift_per_index_px[0]), float(frame_shift_per_index_px[1])],
                "moire_contrast": float(moire_contrast),
                "moire_period_px": [float(moire_period_px[0]), float(moire_period_px[1])],
                "vertical_band_contrast": float(vertical_band_contrast),
                "vertical_band_period_px": float(vertical_band_period_px),
                "stale_frame_interval": int(stale_frame_interval),
            },
        )
        manifest_path = view_dir / "manifest.json"
        write_json(manifest_path, manifest)
        write_summary(view_dir / "summary.md", manifest)
        frame_set = FrameSet(
            view_id=view_id,
            camera_id=camera_id,
            frame_paths=tuple(captured_paths),
            frame_role="phase_sequence",
            metadata={"phase_manifest": str(manifest_path), "rendered": True},
        )
        frame_sets.append(frame_set)
        frame_records.append(
            {
                "view_id": view_id,
                "camera_id": camera_id,
                "phase_frame_count": len(captured_paths),
                "phase_manifest": str(manifest_path),
                "paths": [str(path) for path in captured_paths],
            }
        )
        views.append(
            RenderedPhaseView(
                view_id=view_id,
                phase_manifest_path=manifest_path,
                frame_paths=tuple(captured_paths),
                pose_rvec=tuple(float(value) for value in rvec.reshape(-1).tolist()),
                pose_tvec_m=tuple(float(value) for value in tvec.reshape(-1).tolist()),
                projected_quad_px=tuple((float(x), float(y)) for x, y in image_quad_px.tolist()),
            )
        )
    session = CaptureSession(
        session_id=output_dir.name,
        topology="mono",
        target=spec,
        camera=CameraSpec(camera_id=camera_id, width_px=int(image_size[0]), height_px=int(image_size[1]), fps=30.0),
        frames=tuple(frame_sets),
        source="synthetic",
        metadata={"render_model": "camera_model_phase_capture"},
    )
    write_json(output_dir / "session.json", session.to_json_dict())
    capture_manifest = {
        "schema_version": 1,
        "created_at": utc_now_iso(),
        "status": "ready" if frame_sets else "partial",
        "app": "phase_camera_model_simulator",
        "session_root": str(output_dir),
        "target": spec.to_json_dict(),
        "camera": session.camera.to_json_dict() if session.camera else None,
        "topology": "mono",
        "frame_set_count": len(frame_sets),
        "phase_frame_count": len(source_frames),
        "session": "session.json",
        "frames": frame_records,
    }
    write_json(output_dir / "capture_manifest.json", capture_manifest)
    ground_truth = {
        "schema_version": 1,
        "render_model": "camera_model_phase_capture",
        "source_size_px": [int(source_size[0]), int(source_size[1])],
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "screen_width_m": float(screen_width_m),
        "manifest_geometry_mode": str(manifest_geometry_mode),
        "temporal_blend": float(temporal_blend),
        "frame_shift_per_index_px": [float(frame_shift_per_index_px[0]), float(frame_shift_per_index_px[1])],
        "moire_contrast": float(moire_contrast),
        "moire_period_px": [float(moire_period_px[0]), float(moire_period_px[1])],
        "vertical_band_contrast": float(vertical_band_contrast),
        "vertical_band_period_px": float(vertical_band_period_px),
        "stale_frame_interval": int(stale_frame_interval),
        "camera_matrix": [[float(value) for value in row] for row in camera_matrix.tolist()],
        "dist_coeffs": [float(value) for value in distortion.reshape(-1).tolist()],
        "views": [view.to_json_dict() for view in views],
    }
    write_json(output_dir / "render_ground_truth.json", ground_truth)
    return {
        "capture_manifest": capture_manifest,
        "session": session,
        "ground_truth": ground_truth,
    }


def image_quad(image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    return np.asarray(
        [
            [0.0, 0.0],
            [width - 1.0, 0.0],
            [width - 1.0, height - 1.0],
            [0.0, height - 1.0],
        ],
        dtype=np.float32,
    )


def phase_screen_corners_m(source_size: tuple[int, int], screen_width_m: float) -> np.ndarray:
    source_width, source_height = source_size
    screen_height_m = float(screen_width_m) * float(source_height) / float(source_width)
    return np.asarray(
        [
            [-screen_width_m / 2.0, -screen_height_m / 2.0, 0.0],
            [screen_width_m / 2.0, -screen_height_m / 2.0, 0.0],
            [screen_width_m / 2.0, screen_height_m / 2.0, 0.0],
            [-screen_width_m / 2.0, screen_height_m / 2.0, 0.0],
        ],
        dtype=np.float64,
    )


def phase_screen_object_points_m(centers_px: np.ndarray, source_size: tuple[int, int], screen_width_m: float) -> np.ndarray:
    source_width, source_height = source_size
    screen_height_m = float(screen_width_m) * float(source_height) / float(source_width)
    x = (centers_px[:, 0] / float(source_width - 1) - 0.5) * float(screen_width_m)
    y = (centers_px[:, 1] / float(source_height - 1) - 0.5) * float(screen_height_m)
    return np.column_stack([x, y]).astype(np.float64)


def phase_camera_matrix(image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    focal = 0.92 * max(width, height)
    return np.asarray(
        [
            [focal, 0.0, width / 2.0],
            [0.0, focal, height / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def phase_target_pose(index: int, count: int) -> tuple[np.ndarray, np.ndarray]:
    phase = index / max(1, count - 1)
    yaw = np.deg2rad(-20.0 + 40.0 * phase)
    pitch = np.deg2rad(10.0 * np.sin(index * 1.2))
    roll = np.deg2rad(-4.0 + 8.0 * phase)
    tx = -0.055 + 0.11 * phase
    ty = 0.028 * np.cos(index * 0.9)
    tz = 0.78 + 0.045 * np.sin(index * 0.7)
    return (
        np.asarray([pitch, yaw, roll], dtype=np.float64).reshape(3, 1),
        np.asarray([tx, ty, tz], dtype=np.float64).reshape(3, 1),
    )


def project_phase_screen_quad(
    screen_quad_m: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    distortion: np.ndarray,
) -> np.ndarray:
    projected, _ = cv2.projectPoints(screen_quad_m, rvec, tvec, camera_matrix, distortion)
    return projected.reshape(-1, 2).astype(np.float32)


def apply_phase_imaging(
    image: np.ndarray,
    imaging: CandidateImagingModel | None,
    noise_sigma: float,
    rng: np.random.Generator,
) -> np.ndarray:
    linear = image.astype(np.float64) / 255.0
    if imaging is not None:
        linear = apply_candidate_psf(linear, imaging)
        linear = np.clip(linear * float(imaging.exposure) + float(imaging.black_level), 0.0, 1.0)
        encoded = np.power(linear, 1.0 / max(float(imaging.gamma), 1e-9))
    else:
        encoded = linear
    if noise_sigma > 0.0:
        encoded = encoded + rng.normal(0.0, float(noise_sigma) / 255.0, size=encoded.shape)
    return np.clip(np.round(np.clip(encoded, 0.0, 1.0) * 255.0), 0, 255).astype(np.uint8)


def apply_phase_frame_anomalies(
    image: np.ndarray,
    previous_frame: np.ndarray | None,
    frame_index: int,
    temporal_blend: float,
    frame_shift_per_index_px: tuple[float, float],
    moire_contrast: float,
    moire_period_px: tuple[float, float],
    vertical_band_contrast: float,
    vertical_band_period_px: float,
    stale_frame_interval: int,
) -> np.ndarray:
    result = image
    if previous_frame is not None and stale_frame_interval > 0 and frame_index % int(stale_frame_interval) == int(stale_frame_interval) - 1:
        result = previous_frame.copy()
    dx = float(frame_shift_per_index_px[0]) * float(frame_index)
    dy = float(frame_shift_per_index_px[1]) * float(frame_index)
    if abs(dx) > 1e-9 or abs(dy) > 1e-9:
        matrix = np.asarray([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float64)
        result = cv2.warpAffine(result, matrix, (result.shape[1], result.shape[0]), flags=cv2.INTER_LINEAR, borderValue=0)
    blend = float(np.clip(temporal_blend, 0.0, 1.0))
    if previous_frame is not None and blend > 0.0:
        result = cv2.addWeighted(result, 1.0 - blend, previous_frame, blend, 0.0)
    if moire_contrast > 0.0 or vertical_band_contrast > 0.0:
        result = apply_moire_and_banding(
            result,
            moire_contrast=float(moire_contrast),
            moire_period_px=moire_period_px,
            vertical_band_contrast=float(vertical_band_contrast),
            vertical_band_period_px=float(vertical_band_period_px),
        )
    return result


def apply_moire_and_banding(
    image: np.ndarray,
    moire_contrast: float,
    moire_period_px: tuple[float, float],
    vertical_band_contrast: float,
    vertical_band_period_px: float,
) -> np.ndarray:
    y, x = np.mgrid[0 : image.shape[0], 0 : image.shape[1]].astype(np.float64)
    result = image.astype(np.float64)
    if moire_contrast > 0.0:
        period_x = max(float(moire_period_px[0]), 1.0)
        period_y = max(float(moire_period_px[1]), 1.0)
        lattice = np.sin(2.0 * np.pi * x / period_x) * np.sin(2.0 * np.pi * y / period_y)
        result = result + 255.0 * float(moire_contrast) * lattice
    if vertical_band_contrast > 0.0:
        band = np.sin(2.0 * np.pi * x / max(float(vertical_band_period_px), 1.0))
        result = result * (1.0 + float(vertical_band_contrast) * band)
    return np.clip(np.round(result), 0, 255).astype(np.uint8)


def rendered_view_manifest(
    spec: TargetSpec,
    source_size: tuple[int, int],
    image_size: tuple[int, int],
    source_centers: np.ndarray,
    image_centers: np.ndarray,
    object_points: np.ndarray,
    source_quad: np.ndarray,
    image_quad_px: np.ndarray,
    homography: np.ndarray,
    frame_records: list[dict[str, Any]],
    geometry_mode: str,
    render_metadata: dict[str, Any],
) -> dict[str, Any]:
    geometry = {
        "centers_px": [[float(x), float(y)] for x, y in image_centers.tolist()],
        "phase_reference_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
        "object_points": [[float(x), float(y), 0.0] for x, y in object_points.tolist()],
        "source_quad_px": [[float(x), float(y)] for x, y in source_quad.tolist()],
        "image_quad_px": [[float(x), float(y)] for x, y in image_quad_px.tolist()],
        "source_to_image_homography": [[float(value) for value in row] for row in homography.tolist()],
    }
    if geometry_mode == "inferred":
        geometry = {
            "centers_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
            "phase_reference_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
            "object_points": [[float(x), float(y), 0.0] for x, y in object_points.tolist()],
            "source_quad_px": [[float(x), float(y)] for x, y in source_quad.tolist()],
            "render_truth_image_quad_px": [[float(x), float(y)] for x, y in image_quad_px.tolist()],
            "render_truth_source_to_image_homography": [[float(value) for value in row] for row in homography.tolist()],
        }
    elif geometry_mode != "exact":
        raise ValueError(f"unsupported phase manifest geometry mode: {geometry_mode}")
    return {
        "created_at": utc_now_iso(),
        "status": "ready",
        **render_metadata,
        "target": spec.to_json_dict(),
        "source_size_px": [int(source_size[0]), int(source_size[1])],
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "screen_ppi": 0.0,
        "display": {
            "html": "display.html",
            "frame_hold_ms": int(spec.parameters.get("frame_hold_ms", 900)),
        },
        "geometry": geometry,
        "frames": frame_records,
    }


def warped_camera_quad(image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    margin_x = 0.11 * width
    margin_y = 0.12 * height
    return np.asarray(
        [
            [margin_x + 18.0, margin_y],
            [width - margin_x - 10.0, margin_y + 12.0],
            [width - margin_x + 18.0, height - margin_y - 6.0],
            [margin_x - 16.0, height - margin_y - 20.0],
        ],
        dtype=np.float32,
    )


def json_dumps(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, indent=2, sort_keys=True) + "\n"
