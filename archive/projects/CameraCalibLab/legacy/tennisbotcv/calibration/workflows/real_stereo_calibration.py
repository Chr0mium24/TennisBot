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
from tennisbotcv.calibration.targets.phase_assets import load_manifest
from tennisbotcv.calibration.workflows.real_mono_calibration import (
    image_size_from_capture,
    object_points_from_manifest,
    rejection_reason,
)


STEREO_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-8)


@dataclass(frozen=True)
class RealPhaseStereoRunConfig:
    min_pairs: int
    validation_pairs: int
    cross_validation_folds: int
    allow_self_test_capture: bool

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RealPhaseStereoDetectionSummary:
    valid_pairs: int
    requested_pairs: int
    rejected_pairs: int
    nominal_points: int

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class RealPhaseStereoCalibrationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    manifest_path: str
    run_config: RealPhaseStereoRunConfig
    detection: RealPhaseStereoDetectionSummary
    rejected: list[dict[str, Any]]
    failed_checks: list[str]
    recommended_actions: list[str]
    methods: dict[str, Any]
    reason: str | None = None
    image_size: dict[str, int] | None = None
    pairs: list[dict[str, Any]] | None = None

    def to_json_dict(self) -> dict[str, Any]:
        payload = json_ready(self)
        if payload.get("reason") is None:
            payload.pop("reason", None)
        if payload.get("image_size") is None:
            payload.pop("image_size", None)
        if payload.get("pairs") is None:
            payload.pop("pairs", None)
        return payload


def resolve_paired_results(
    left_root: Path,
    right_root: Path,
    left_results: str,
    right_results: str,
) -> tuple[list[Path], list[Path]]:
    left = result_map(left_root, left_results)
    right = result_map(right_root, right_results)
    keys = sorted(set(left) & set(right))
    return [left[key] for key in keys], [right[key] for key in keys]


def result_map(root: Path, pattern: str) -> dict[str, Path]:
    paths = [Path(path) for path in sorted(glob.glob(pattern))] if pattern else sorted(root.glob("*/result.json"))
    return {path.parent.name: path for path in paths}


def calibrate_stereo_phase_captures(
    manifest_path: Path,
    left_paths: list[Path],
    right_paths: list[Path],
    left_mono_path: Path | None,
    right_mono_path: Path | None,
    min_pairs: int,
    validation_pairs: int,
    cross_validation_folds: int,
    allow_self_test_capture: bool,
) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    nominal_object_points = object_points_from_manifest(manifest)
    pairs, rejected = load_stereo_pairs(
        left_paths=left_paths,
        right_paths=right_paths,
        object_points=nominal_object_points,
        allow_self_test_capture=allow_self_test_capture,
    )
    valid_pairs = len(pairs)
    accepted = valid_pairs >= min_pairs
    run_config = RealPhaseStereoRunConfig(
        min_pairs=int(min_pairs),
        validation_pairs=int(validation_pairs),
        cross_validation_folds=int(cross_validation_folds),
        allow_self_test_capture=bool(allow_self_test_capture),
    )
    detection = RealPhaseStereoDetectionSummary(
        valid_pairs=valid_pairs,
        requested_pairs=len(left_paths),
        rejected_pairs=len(rejected),
        nominal_points=int(len(nominal_object_points)),
    )
    if not accepted:
        failed_checks = ["valid_pairs_at_least_min"]
        return RealPhaseStereoCalibrationReport(
            created_at=utc_now_iso(),
            status=ArtifactStatus.BLOCKED,
            accepted=False,
            manifest_path=str(manifest_path),
            run_config=run_config,
            detection=detection,
            rejected=rejected,
            failed_checks=failed_checks,
            recommended_actions=stereo_recommendations(failed_checks, rejected),
            methods={},
            reason=f"valid_pairs={valid_pairs} < min_pairs={min_pairs}",
        ).to_json_dict()
    image_size = common_image_size(pairs)
    if image_size is None:
        failed_checks = ["common_image_size"]
        return RealPhaseStereoCalibrationReport(
            created_at=utc_now_iso(),
            status=ArtifactStatus.BLOCKED,
            accepted=False,
            manifest_path=str(manifest_path),
            run_config=run_config,
            detection=detection,
            rejected=rejected,
            failed_checks=failed_checks,
            recommended_actions=stereo_recommendations(failed_checks, rejected),
            methods={},
            reason="accepted stereo pairs do not share one image size",
        ).to_json_dict()
    mono = load_mono_calibrations(left_mono_path, right_mono_path)
    object_points = [pair["object_points"] for pair in pairs]
    left_points = [pair["left_points"] for pair in pairs]
    right_points = [pair["right_points"] for pair in pairs]
    method = evaluate_stereo_observations(
        object_points=object_points,
        left_points=left_points,
        right_points=right_points,
        image_size=image_size,
        mono=mono,
        validation_pairs=validation_pairs,
        cross_validation_folds=cross_validation_folds,
    )
    method["capture_decode"] = capture_decode_summary(pairs)
    return RealPhaseStereoCalibrationReport(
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
        pairs=[pair_summary(pair) for pair in pairs],
        methods={"real_phase_stereo_reprojection": method},
    ).to_json_dict()


def stereo_recommendations(failed_checks: list[str], rejected: list[dict[str, Any]]) -> list[str]:
    actions: list[str] = []
    if "valid_pairs_at_least_min" in failed_checks:
        actions.append("Add more same-name left/right accepted phase-capture pairs before stereo calibration.")
        if rejected:
            actions.append("Inspect rejected left/right pair reasons and the underlying capture gate failed checks.")
    if "common_image_size" in failed_checks:
        actions.append("Use one shared left/right capture resolution for every accepted stereo pair.")
    if not actions and failed_checks:
        actions.append("Inspect paired capture gates and rerun `calibration_cli.py calibrate stereo-phase`.")
    return actions


def load_stereo_pairs(
    left_paths: list[Path],
    right_paths: list[Path],
    object_points: np.ndarray,
    allow_self_test_capture: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pairs = []
    rejected = []
    for left_path, right_path in zip(left_paths, right_paths):
        left = json.loads(left_path.read_text(encoding="utf-8"))
        right = json.loads(right_path.read_text(encoding="utf-8"))
        left_reason = rejection_reason(left, allow_self_test_capture)
        right_reason = rejection_reason(right, allow_self_test_capture)
        if left_reason or right_reason:
            rejected.append({"left_path": str(left_path), "right_path": str(right_path), "reason": left_reason or right_reason})
            continue
        try:
            left_indexed = indexed_image_points_from_capture(left, object_points)
            right_indexed = indexed_image_points_from_capture(right, object_points)
            common = sorted(set(left_indexed) & set(right_indexed))
            if len(common) < 6:
                raise ValueError("fewer than six common decoded control points")
            left_size = image_size_from_capture(left)
            right_size = image_size_from_capture(right)
            if left_size != right_size:
                raise ValueError(f"left/right image size mismatch: {left_size} vs {right_size}")
        except (KeyError, ValueError, np.linalg.LinAlgError) as error:
            rejected.append({"left_path": str(left_path), "right_path": str(right_path), "reason": str(error)})
            continue
        pairs.append(
            {
                "name": left_path.parent.name,
                "left_path": str(left_path),
                "right_path": str(right_path),
                "image_size": left_size,
                "object_points": np.asarray([object_points[index] for index in common], dtype=np.float64),
                "left_points": np.asarray([left_indexed[index] for index in common], dtype=np.float64),
                "right_points": np.asarray([right_indexed[index] for index in common], dtype=np.float64),
                "left_decode_rms_px": left.get("decode", {}).get("center_rms_px"),
                "right_decode_rms_px": right.get("decode", {}).get("center_rms_px"),
            }
        )
    return pairs, rejected


def indexed_image_points_from_capture(result: dict[str, Any], object_points: np.ndarray) -> dict[int, np.ndarray]:
    rectification = result["rectification"]
    source_corners = np.asarray(rectification["source_corners_px"], dtype=np.float64)
    target_corners = np.asarray(rectification["target_corners_px"], dtype=np.float64)
    target_to_source = np.linalg.inv(
        cv2.getPerspectiveTransform(source_corners.astype(np.float32), target_corners.astype(np.float32))
    )
    indexed = {}
    for sample in result.get("decode", {}).get("samples", []):
        estimate = sample.get("estimate_px")
        if estimate is None:
            continue
        index = int(sample["index"])
        if index < 0 or index >= len(object_points):
            continue
        point = cv2.perspectiveTransform(
            np.asarray(estimate, dtype=np.float64).reshape(1, 1, 2),
            target_to_source,
        ).reshape(2)
        indexed[index] = point.astype(np.float64)
    return indexed


def common_image_size(pairs: list[dict[str, Any]]) -> tuple[int, int] | None:
    sizes = {tuple(pair["image_size"]) for pair in pairs}
    if len(sizes) != 1:
        return None
    return next(iter(sizes))


def load_mono_calibrations(left_path: Path | None, right_path: Path | None) -> dict[str, Any]:
    if left_path is None and right_path is None:
        return {"mode": "estimated"}
    if left_path is None or right_path is None:
        raise ValueError("left and right mono calibration paths must be provided together")
    left = mono_from_real_phase(left_path)
    right = mono_from_real_phase(right_path)
    return {"mode": "fixed", "left": left, "right": right, "left_path": str(left_path), "right_path": str(right_path)}


def mono_from_real_phase(path: Path) -> dict[str, np.ndarray]:
    result = json.loads(path.read_text(encoding="utf-8"))
    method = result.get("methods", {}).get("real_phase_capture_reprojection", {})
    calibration = method.get("calibration", {})
    return {
        "camera_matrix": np.asarray(calibration["camera_matrix"], dtype=np.float64),
        "dist_coeffs": np.asarray(calibration["dist_coeffs"], dtype=np.float64).reshape(-1, 1),
    }


def evaluate_stereo_observations(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    image_size: tuple[int, int],
    mono: dict[str, Any],
    validation_pairs: int,
    cross_validation_folds: int,
) -> dict[str, Any]:
    train_object, train_left, train_right, validation_object, validation_left, validation_right = split_validation_pairs(
        object_points, left_points, right_points, validation_pairs
    )
    calibration = stereo_calibrate(train_object, train_left, train_right, image_size, mono)
    stereo_rms, left_k, left_dist, right_k, right_dist, rotation, translation, essential, fundamental = calibration
    train_errors = stereo_validation_errors(
        train_object, train_left, train_right, left_k, left_dist, right_k, right_dist, rotation, translation
    )
    validation = stereo_validation_summary(
        validation_object, validation_left, validation_right, left_k, left_dist, right_k, right_dist, rotation, translation
    )
    cross_validation = stereo_cross_validation(
        object_points, left_points, right_points, image_size, mono, cross_validation_folds
    )
    return {
        "calibration": {
            "rms_px": float(stereo_rms),
            "train_reprojection_rms_px": rms(train_errors["combined"]),
            "train_left_reprojection_rms_px": rms(train_errors["left"]),
            "train_right_reprojection_rms_px": rms(train_errors["right"]),
            "baseline": float(np.linalg.norm(translation)),
            "intrinsics_mode": mono["mode"],
            "left_camera_matrix": left_k.tolist(),
            "left_dist_coeffs": left_dist.reshape(-1).tolist(),
            "right_camera_matrix": right_k.tolist(),
            "right_dist_coeffs": right_dist.reshape(-1).tolist(),
            "rotation": rotation.tolist(),
            "translation": translation.reshape(-1).tolist(),
            "essential": essential.tolist(),
            "fundamental": fundamental.tolist(),
            "train_pairs": len(train_object),
        },
        "validation": validation,
        "cross_validation": cross_validation,
    }


def split_validation_pairs(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    validation_pairs: int,
) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray], list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
    validation_count = max(0, min(int(validation_pairs), max(0, len(object_points) - 3)))
    if validation_count <= 0:
        return object_points, left_points, right_points, [], [], []
    split = len(object_points) - validation_count
    return (
        object_points[:split],
        left_points[:split],
        right_points[:split],
        object_points[split:],
        left_points[split:],
        right_points[split:],
    )


def stereo_calibrate(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    image_size: tuple[int, int],
    mono: dict[str, Any],
) -> tuple[Any, ...]:
    if mono["mode"] == "fixed":
        left_k = mono["left"]["camera_matrix"].copy()
        left_dist = mono["left"]["dist_coeffs"].copy()
        right_k = mono["right"]["camera_matrix"].copy()
        right_dist = mono["right"]["dist_coeffs"].copy()
        flags = cv2.CALIB_FIX_INTRINSIC
    else:
        left_k = cv2.initCameraMatrix2D(
            [points.astype(np.float32) for points in object_points],
            [points.astype(np.float32) for points in left_points],
            image_size,
            0,
        )
        right_k = cv2.initCameraMatrix2D(
            [points.astype(np.float32) for points in object_points],
            [points.astype(np.float32) for points in right_points],
            image_size,
            0,
        )
        left_dist = np.zeros((5, 1), dtype=np.float64)
        right_dist = np.zeros((5, 1), dtype=np.float64)
        flags = cv2.CALIB_USE_INTRINSIC_GUESS
    return cv2.stereoCalibrate(
        objectPoints=[points.astype(np.float32) for points in object_points],
        imagePoints1=[points.astype(np.float32) for points in left_points],
        imagePoints2=[points.astype(np.float32) for points in right_points],
        cameraMatrix1=left_k,
        distCoeffs1=left_dist,
        cameraMatrix2=right_k,
        distCoeffs2=right_dist,
        imageSize=image_size,
        flags=flags,
        criteria=STEREO_CRITERIA,
    )


def stereo_validation_summary(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    left_k: np.ndarray,
    left_dist: np.ndarray,
    right_k: np.ndarray,
    right_dist: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> dict[str, Any]:
    errors = stereo_validation_errors(
        object_points, left_points, right_points, left_k, left_dist, right_k, right_dist, rotation, translation
    )
    return {
        "pairs": len(object_points),
        "reprojection_rms_px": rms(errors["combined"]),
        "reprojection_p95_px": percentile(errors["combined"], 95),
        "left_reprojection_rms_px": rms(errors["left"]),
        "right_reprojection_rms_px": rms(errors["right"]),
        "solvepnp_failures": int(errors["failures"]),
    }


def stereo_validation_errors(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    left_k: np.ndarray,
    left_dist: np.ndarray,
    right_k: np.ndarray,
    right_dist: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> dict[str, Any]:
    left_errors: list[float] = []
    right_errors: list[float] = []
    failures = 0
    for obj, left, right in zip(object_points, left_points, right_points):
        ok, left_rvec, left_tvec = cv2.solvePnP(
            obj.astype(np.float32),
            left.astype(np.float32),
            left_k,
            left_dist,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            failures += 1
            continue
        projected_left, _ = cv2.projectPoints(obj, left_rvec, left_tvec, left_k, left_dist)
        left_errors.extend(np.linalg.norm(projected_left.reshape(-1, 2) - left, axis=1).tolist())
        left_rotation, _ = cv2.Rodrigues(left_rvec)
        right_rotation = rotation @ left_rotation
        right_translation = rotation @ left_tvec + translation
        right_rvec, _ = cv2.Rodrigues(right_rotation)
        projected_right, _ = cv2.projectPoints(obj, right_rvec, right_translation, right_k, right_dist)
        right_errors.extend(np.linalg.norm(projected_right.reshape(-1, 2) - right, axis=1).tolist())
    return {
        "left": left_errors,
        "right": right_errors,
        "combined": left_errors + right_errors,
        "failures": failures,
    }


def stereo_cross_validation(
    object_points: list[np.ndarray],
    left_points: list[np.ndarray],
    right_points: list[np.ndarray],
    image_size: tuple[int, int],
    mono: dict[str, Any],
    folds: int,
) -> dict[str, Any]:
    pair_count = len(object_points)
    fold_count = max(0, min(int(folds), pair_count))
    if fold_count < 2 or pair_count < 4:
        return {
            "folds_requested": int(folds),
            "folds_run": 0,
            "validation_pairs": 0,
            "reprojection_rms_px": None,
            "solvepnp_failures": 0,
            "folds": [],
        }
    all_errors: list[float] = []
    failures = 0
    fold_rows = []
    validation_pair_count = 0
    for fold_index in range(fold_count):
        validation_indices = [index for index in range(pair_count) if index % fold_count == fold_index]
        train_indices = [index for index in range(pair_count) if index not in validation_indices]
        if not validation_indices or len(train_indices) < 3:
            continue
        calibration = stereo_calibrate(
            [object_points[index] for index in train_indices],
            [left_points[index] for index in train_indices],
            [right_points[index] for index in train_indices],
            image_size,
            mono,
        )
        _, left_k, left_dist, right_k, right_dist, rotation, translation = calibration[:7]
        errors = stereo_validation_errors(
            [object_points[index] for index in validation_indices],
            [left_points[index] for index in validation_indices],
            [right_points[index] for index in validation_indices],
            left_k,
            left_dist,
            right_k,
            right_dist,
            rotation,
            translation,
        )
        all_errors.extend(errors["combined"])
        failures += int(errors["failures"])
        validation_pair_count += len(validation_indices)
        fold_rows.append(
            {
                "fold": fold_index,
                "train_pairs": len(train_indices),
                "validation_pairs": len(validation_indices),
                "reprojection_rms_px": rms(errors["combined"]),
                "solvepnp_failures": int(errors["failures"]),
            }
        )
    return {
        "folds_requested": int(folds),
        "folds_run": len(fold_rows),
        "validation_pairs": validation_pair_count,
        "reprojection_rms_px": rms(all_errors),
        "reprojection_p95_px": percentile(all_errors, 95),
        "solvepnp_failures": int(failures),
        "folds": fold_rows,
    }


def capture_decode_summary(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    left = [pair.get("left_decode_rms_px") for pair in pairs if pair.get("left_decode_rms_px") is not None]
    right = [pair.get("right_decode_rms_px") for pair in pairs if pair.get("right_decode_rms_px") is not None]
    return {
        "left_decode_rms_max_px": max(left) if left else None,
        "right_decode_rms_max_px": max(right) if right else None,
    }


def pair_summary(pair: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": pair["name"],
        "left_path": pair["left_path"],
        "right_path": pair["right_path"],
        "image_size": list(pair["image_size"]),
        "points": int(len(pair["object_points"])),
        "left_decode_rms_px": pair.get("left_decode_rms_px"),
        "right_decode_rms_px": pair.get("right_decode_rms_px"),
    }


def write_summary(path: Path, report: dict[str, Any]) -> None:
    method = report.get("methods", {}).get("real_phase_stereo_reprojection", {})
    calibration = method.get("calibration", {})
    validation = method.get("validation", {})
    cross_validation = method.get("cross_validation", {})
    lines = [
        "# Real Phase Stereo Calibration",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- valid pairs: {report['detection']['valid_pairs']}/{report['detection']['requested_pairs']}",
        f"- stereo RMS: {format_optional(calibration.get('rms_px'))} px",
        f"- validation RMS: {format_optional(validation.get('reprojection_rms_px'))} px",
        f"- CV RMS: {format_optional(cross_validation.get('reprojection_rms_px'))} px",
        f"- baseline: {format_optional(calibration.get('baseline'))}",
        "",
        "## Pairs",
        "",
        "| pair | points | left decode RMS | right decode RMS |",
        "|---|---:|---:|---:|",
    ]
    for pair in report.get("pairs", []):
        lines.append(
            "| "
            + " | ".join(
                [
                    pair["name"],
                    str(pair["points"]),
                    format_optional(pair.get("left_decode_rms_px")),
                    format_optional(pair.get("right_decode_rms_px")),
                ]
            )
            + " |"
        )
    if report.get("rejected"):
        lines.extend(["", "## Rejected", "", "| left | right | reason |", "|---|---|---|"])
        for item in report["rejected"]:
            lines.append(f"| {item['left_path']} | {item['right_path']} | {item['reason']} |")
    if report.get("failed_checks"):
        lines.extend(["", "## Failed Checks", ""])
        lines.extend(f"- {item}" for item in report["failed_checks"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: this turns paired accepted real phase-capture gates into stereo calibration and validation evidence."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    return f"{float(value):.6f}"
