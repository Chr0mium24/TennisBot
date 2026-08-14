from __future__ import annotations

from dataclasses import dataclass
import glob
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.math_utils import percentile, rms
from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.optimization.camera_calibration import (
    CALIBRATION_CRITERIA,
    calibration_stability_diagnostics,
    map_intrinsic_values,
)
from tennisbotcv.calibration.targets.phase_assets import load_manifest


@dataclass(frozen=True)
class RealPhaseMonoRunConfig:
    min_views: int
    validation_views: int
    cross_validation_folds: int
    allow_self_test_capture: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RealPhaseMonoDetectionSummary:
    valid_views: int
    requested_results: int
    rejected_results: int
    points_per_view: int

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RealPhaseMonoCalibrationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    run_config: RealPhaseMonoRunConfig
    detection: RealPhaseMonoDetectionSummary
    rejected: list[dict[str, Any]]
    failed_checks: list[str]
    recommended_actions: list[str]
    methods: dict[str, Any]
    reason: str | None = None
    image_size: dict[str, int] | None = None
    views: list[dict[str, Any]] | None = None

    def to_json_dict(self) -> dict[str, Any]:
        payload = json_ready(self)
        if payload.get("reason") is None:
            payload.pop("reason", None)
        if payload.get("image_size") is None:
            payload.pop("image_size", None)
        if payload.get("views") is None:
            payload.pop("views", None)
        return payload


def resolve_capture_results(capture_results: str, capture_root: Path) -> list[Path]:
    if capture_results:
        return [Path(path) for path in sorted(glob.glob(capture_results))]
    if not capture_root.exists():
        return []
    return sorted(capture_root.glob("*/result.json"))


def calibrate_real_phase_captures(
    manifest_path: Path,
    capture_paths: list[Path],
    min_views: int,
    validation_views: int,
    cross_validation_folds: int,
    allow_self_test_capture: bool,
) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    nominal_object_points = object_points_from_manifest(manifest)
    observations, rejected = load_observations(
        capture_paths=capture_paths,
        object_points=nominal_object_points,
        allow_self_test_capture=allow_self_test_capture,
    )
    valid_views = len(observations)
    accepted = valid_views >= min_views
    run_config = RealPhaseMonoRunConfig(
        min_views=int(min_views),
        validation_views=int(validation_views),
        cross_validation_folds=int(cross_validation_folds),
        allow_self_test_capture=bool(allow_self_test_capture),
    )
    detection = RealPhaseMonoDetectionSummary(
        valid_views=valid_views,
        requested_results=len(capture_paths),
        rejected_results=len(rejected),
        points_per_view=int(len(nominal_object_points)),
    )
    if not accepted:
        failed_checks = ["valid_views_at_least_min"]
        reason = f"valid_views={valid_views} < min_views={min_views}"
        return RealPhaseMonoCalibrationReport(
            created_at=utc_now_iso(),
            status=ArtifactStatus.BLOCKED,
            accepted=False,
            manifest_path=str(manifest_path),
            run_config=run_config,
            detection=detection,
            rejected=rejected,
            failed_checks=failed_checks,
            recommended_actions=real_mono_recommendations(failed_checks, rejected),
            methods={},
            reason=reason,
        ).to_json_dict()
    image_size = common_image_size(observations)
    if image_size is None:
        failed_checks = ["common_image_size"]
        return RealPhaseMonoCalibrationReport(
            created_at=utc_now_iso(),
            status=ArtifactStatus.BLOCKED,
            accepted=False,
            manifest_path=str(manifest_path),
            run_config=run_config,
            detection=detection,
            rejected=rejected,
            failed_checks=failed_checks,
            recommended_actions=real_mono_recommendations(failed_checks, rejected),
            methods={},
            reason="accepted capture views do not share one image size",
        ).to_json_dict()
    object_points = observations[0]["object_points"]
    image_points = [view["image_points"] for view in observations]
    method = evaluate_real_observations(
        object_points=object_points,
        image_points=image_points,
        image_size=image_size,
        validation_views=validation_views,
        cross_validation_folds=cross_validation_folds,
    )
    method["capture_decode"] = capture_decode_summary(observations)
    return RealPhaseMonoCalibrationReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY,
        accepted=True,
        manifest_path=str(manifest_path),
        run_config=run_config,
        detection=detection,
        rejected=rejected,
        failed_checks=[],
        recommended_actions=[],
        image_size={"width_px": int(image_size[0]), "height_px": int(image_size[1])},
        views=[view_summary(view) for view in observations],
        methods={"real_phase_capture_reprojection": method},
    ).to_json_dict()


def real_mono_recommendations(failed_checks: list[str], rejected: list[dict[str, Any]]) -> list[str]:
    actions: list[str] = []
    if "valid_views_at_least_min" in failed_checks:
        actions.append("Add more accepted real phase-capture views before mono calibration.")
        if rejected:
            actions.append("Inspect rejected capture result.json files and their failed_gate_checks/recommended_actions.")
    if "common_image_size" in failed_checks:
        actions.append("Recapture or separate views so all accepted mono views use one camera resolution.")
    if not actions and failed_checks:
        actions.append("Inspect rejected capture gates and rerun `calibration_cli.py calibrate mono-phase`.")
    return actions


def object_points_from_manifest(manifest: dict[str, Any]) -> np.ndarray:
    centers = np.asarray(manifest.get("geometry", {}).get("centers_px", []), dtype=np.float64)
    target = manifest.get("target", {})
    ppi = target.get("physical_size_from_ppi", {}).get("screen_ppi")
    scale = 25.4 / float(ppi) if ppi else 1.0
    object_points = np.zeros((len(centers), 3), dtype=np.float64)
    object_points[:, :2] = centers * scale
    return object_points


def load_observations(
    capture_paths: list[Path],
    object_points: np.ndarray,
    allow_self_test_capture: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    observations = []
    rejected = []
    for path in capture_paths:
        result = json.loads(path.read_text(encoding="utf-8"))
        reason = rejection_reason(result, allow_self_test_capture)
        if reason:
            rejected.append({"path": str(path), "reason": reason})
            continue
        try:
            image_points, selected_object_points = image_points_from_capture(result, object_points)
            image_size = image_size_from_capture(result)
        except (KeyError, ValueError, np.linalg.LinAlgError) as error:
            rejected.append({"path": str(path), "reason": str(error)})
            continue
        observations.append(
            {
                "path": str(path),
                "path_source": result.get("path_source"),
                "image_size": image_size,
                "image_points": image_points,
                "object_points": selected_object_points,
                "decode_rms_px": result.get("decode", {}).get("center_rms_px"),
                "decode_p95_px": result.get("decode", {}).get("center_p95_px"),
            }
        )
    return observations, rejected


def rejection_reason(result: dict[str, Any], allow_self_test_capture: bool) -> str:
    if not result.get("accepted"):
        return "capture gate was not accepted"
    if result.get("path_source") == "manifest_asset_frames" and not allow_self_test_capture:
        return "manifest asset self-test is not a real capture"
    if result.get("rectification", {}).get("source_corners_px") is None:
        return "missing source_corners_px"
    return ""


def image_points_from_capture(
    result: dict[str, Any],
    object_points: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    rectification = result["rectification"]
    source_corners = np.asarray(rectification["source_corners_px"], dtype=np.float64)
    target_corners = np.asarray(rectification["target_corners_px"], dtype=np.float64)
    target_to_source = np.linalg.inv(
        cv2.getPerspectiveTransform(
            source_corners.astype(np.float32),
            target_corners.astype(np.float32),
        )
    )
    target_points = []
    selected_object_points = []
    for sample in result.get("decode", {}).get("samples", []):
        estimate = sample.get("estimate_px")
        if estimate is None:
            continue
        index = int(sample["index"])
        target_points.append(estimate)
        selected_object_points.append(object_points[index])
    if len(target_points) < 6:
        raise ValueError("fewer than six decoded control points")
    image_points = cv2.perspectiveTransform(
        np.asarray(target_points, dtype=np.float64).reshape(-1, 1, 2),
        target_to_source,
    ).reshape(-1, 2)
    return image_points.astype(np.float64), np.asarray(selected_object_points, dtype=np.float64)


def image_size_from_capture(result: dict[str, Any]) -> tuple[int, int]:
    frames = result.get("original_frame_checks", {}).get("frames", [])
    existing = [frame for frame in frames if frame.get("exists")]
    if not existing:
        raise ValueError("missing original frame dimensions")
    return int(existing[0]["width_px"]), int(existing[0]["height_px"])


def common_image_size(observations: list[dict[str, Any]]) -> tuple[int, int] | None:
    sizes = {tuple(view["image_size"]) for view in observations}
    if len(sizes) != 1:
        return None
    return next(iter(sizes))


def evaluate_real_observations(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    validation_views: int,
    cross_validation_folds: int,
) -> dict[str, Any]:
    train_points, validation_points = split_validation_views(image_points, validation_views)
    camera_guess = cv2.initCameraMatrix2D(
        [object_points.astype(np.float32) for _ in train_points],
        [points.astype(np.float32) for points in train_points],
        image_size,
        0,
    )
    calibration = calibrate_points(object_points, train_points, image_size, camera_guess)
    rms_px, camera_matrix, dist_coeffs, rvecs, tvecs, std_intrinsics, _, per_view_errors = calibration
    train_reprojection = reprojection_errors_for_views(object_points, train_points, camera_matrix, dist_coeffs, rvecs, tvecs)
    stability = calibration_stability_diagnostics(
        object_points=object_points,
        image_points=train_points,
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        rvecs=rvecs,
        tvecs=tvecs,
    )
    per_view_list = [float(value) for value in np.asarray(per_view_errors, dtype=np.float64).reshape(-1)]
    return {
        "center_truth_rms_px": None,
        "center_truth_p95_px": None,
        "calibration": {
            "rms_px": float(rms_px),
            "computed_reprojection_rms_px": rms(train_reprojection),
            "computed_reprojection_p95_px": percentile(train_reprojection, 95),
            "fx_rel_error": None,
            "fy_rel_error": None,
            "cx_error_px": None,
            "cy_error_px": None,
            "opencv_std_intrinsics": map_intrinsic_values(std_intrinsics),
            "per_view_rms_px": per_view_list,
            "per_view_rms_max_px": max(per_view_list) if per_view_list else None,
            "per_view_rms_p95_px": percentile(per_view_list, 95),
            "stability": stability,
            "camera_matrix": camera_matrix.tolist(),
            "dist_coeffs": dist_coeffs.reshape(-1).tolist(),
            "train_views": len(train_points),
        },
        "validation": fixed_intrinsic_validation(object_points, validation_points, camera_matrix, dist_coeffs),
        "cross_validation": cross_validation_diagnostics(object_points, image_points, image_size, cross_validation_folds),
    }


def split_validation_views(
    image_points: list[np.ndarray],
    validation_views: int,
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    validation_count = max(0, min(int(validation_views), max(0, len(image_points) - 3)))
    if validation_count <= 0:
        return image_points, []
    split = len(image_points) - validation_count
    return image_points[:split], image_points[split:]


def calibrate_points(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    camera_matrix_guess: np.ndarray,
) -> tuple[Any, ...]:
    return cv2.calibrateCameraExtended(
        objectPoints=[object_points.astype(np.float32) for _ in image_points],
        imagePoints=[points.astype(np.float32) for points in image_points],
        imageSize=image_size,
        cameraMatrix=camera_matrix_guess.copy(),
        distCoeffs=np.zeros((5, 1), dtype=np.float64),
        flags=cv2.CALIB_USE_INTRINSIC_GUESS,
        criteria=CALIBRATION_CRITERIA,
    )


def reprojection_errors_for_views(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    rvecs: list[np.ndarray],
    tvecs: list[np.ndarray],
) -> list[float]:
    errors = []
    for observed, rvec, tvec in zip(image_points, rvecs, tvecs):
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        errors.extend(np.linalg.norm(projected.reshape(-1, 2) - observed, axis=1).tolist())
    return errors


def fixed_intrinsic_validation(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> dict[str, Any]:
    errors, failures = fixed_intrinsic_errors(object_points, image_points, camera_matrix, dist_coeffs)
    return {
        "views": len(image_points),
        "reprojection_rms_px": rms(errors),
        "reprojection_p95_px": percentile(errors, 95),
        "truth_projection_rms_px": None,
        "truth_projection_p95_px": None,
        "observation_truth_rms_px": None,
        "observation_truth_p95_px": None,
        "solvepnp_failures": int(failures),
    }


def fixed_intrinsic_errors(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> tuple[list[float], int]:
    errors = []
    failures = 0
    for observed in image_points:
        ok, rvec, tvec = cv2.solvePnP(
            object_points.astype(np.float32),
            observed.astype(np.float32),
            camera_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            failures += 1
            continue
        projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
        errors.extend(np.linalg.norm(projected.reshape(-1, 2) - observed, axis=1).tolist())
    return errors, failures


def cross_validation_diagnostics(
    object_points: np.ndarray,
    image_points: list[np.ndarray],
    image_size: tuple[int, int],
    folds: int,
) -> dict[str, Any]:
    view_count = len(image_points)
    fold_count = max(0, min(int(folds), view_count))
    if fold_count < 2 or view_count < 4:
        return {
            "folds_requested": int(folds),
            "folds_run": 0,
            "validation_views": 0,
            "reprojection_rms_px": None,
            "truth_projection_rms_px": None,
            "observation_truth_rms_px": None,
            "solvepnp_failures": 0,
            "folds": [],
        }
    all_errors = []
    failures = 0
    fold_rows = []
    validation_view_count = 0
    for fold_index in range(fold_count):
        validation_indices = [index for index in range(view_count) if index % fold_count == fold_index]
        train_indices = [index for index in range(view_count) if index not in validation_indices]
        if not validation_indices or len(train_indices) < 3:
            continue
        train_points = [image_points[index] for index in train_indices]
        validation_points = [image_points[index] for index in validation_indices]
        camera_guess = cv2.initCameraMatrix2D(
            [object_points.astype(np.float32) for _ in train_points],
            [points.astype(np.float32) for points in train_points],
            image_size,
            0,
        )
        calibration = calibrate_points(object_points, train_points, image_size, camera_guess)
        _, camera_matrix, dist_coeffs = calibration[:3]
        errors, fold_failures = fixed_intrinsic_errors(object_points, validation_points, camera_matrix, dist_coeffs)
        all_errors.extend(errors)
        failures += int(fold_failures)
        validation_view_count += len(validation_indices)
        fold_rows.append(
            {
                "fold": fold_index,
                "train_views": len(train_indices),
                "validation_views": len(validation_indices),
                "reprojection_rms_px": rms(errors),
                "solvepnp_failures": int(fold_failures),
            }
        )
    return {
        "folds_requested": int(folds),
        "folds_run": len(fold_rows),
        "validation_views": validation_view_count,
        "reprojection_rms_px": rms(all_errors),
        "reprojection_p95_px": percentile(all_errors, 95),
        "truth_projection_rms_px": None,
        "observation_truth_rms_px": None,
        "solvepnp_failures": int(failures),
        "folds": fold_rows,
    }


def capture_decode_summary(observations: list[dict[str, Any]]) -> dict[str, Any]:
    rms_values = [view.get("decode_rms_px") for view in observations if view.get("decode_rms_px") is not None]
    p95_values = [view.get("decode_p95_px") for view in observations if view.get("decode_p95_px") is not None]
    return {
        "view_decode_rms_median_px": float(np.median(rms_values)) if rms_values else None,
        "view_decode_rms_max_px": max(rms_values) if rms_values else None,
        "view_decode_p95_max_px": max(p95_values) if p95_values else None,
    }


def view_summary(view: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": view["path"],
        "path_source": view["path_source"],
        "image_size": list(view["image_size"]),
        "points": int(len(view["image_points"])),
        "decode_rms_px": view.get("decode_rms_px"),
        "decode_p95_px": view.get("decode_p95_px"),
    }


def write_summary(path: Path, report: dict[str, Any]) -> None:
    method = report.get("methods", {}).get("real_phase_capture_reprojection", {})
    calibration = method.get("calibration", {})
    validation = method.get("validation", {})
    cross_validation = method.get("cross_validation", {})
    lines = [
        "# Real Phase Capture Calibration",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- valid views: {report['detection']['valid_views']}/{report['detection']['requested_results']}",
        f"- points per view: {report['detection']['points_per_view']}",
        f"- calibration RMS: {format_optional(calibration.get('rms_px'))} px",
        f"- held-out reprojection RMS: {format_optional(validation.get('reprojection_rms_px'))} px",
        f"- CV reprojection RMS: {format_optional(cross_validation.get('reprojection_rms_px'))} px",
        "",
        "## Views",
        "",
        "| path | source | points | decode RMS | decode p95 |",
        "|---|---|---:|---:|---:|",
    ]
    for view in report.get("views", []):
        lines.append(
            "| "
            + " | ".join(
                [
                    view["path"],
                    str(view.get("path_source")),
                    str(view["points"]),
                    format_optional(view.get("decode_rms_px")),
                    format_optional(view.get("decode_p95_px")),
                ]
            )
            + " |"
        )
    if report.get("rejected"):
        lines.extend(["", "## Rejected", "", "| path | reason |", "|---|---|"])
        for item in report["rejected"]:
            lines.append(f"| {item['path']} | {item['reason']} |")
    if report.get("failed_checks"):
        lines.extend(["", "## Failed Checks", ""])
        lines.extend(f"- {item}" for item in report["failed_checks"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: this turns accepted real phase-capture gates into calibration, held-out, and cross-validation evidence."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
