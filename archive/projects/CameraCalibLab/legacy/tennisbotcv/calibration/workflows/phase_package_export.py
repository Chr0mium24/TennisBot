from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np


from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.stereo_calib import StereoCalibration, create_stereo_calibration


@dataclass(frozen=True)
class PhasePackageSources:
    left_mono: str
    right_mono: str
    stereo: str
    readiness: str

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseCalibrationPackageReport:
    version: int
    created_at: str
    status: ArtifactStatus
    accepted: bool
    runs_root: str
    sources: PhasePackageSources
    readiness: dict[str, Any]
    image_size: dict[str, Any]
    cameras: dict[str, Any]
    stereo: dict[str, Any]
    quality: dict[str, Any]
    failures: list[str]
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhasePackageArtifactValidation:
    status: ArtifactStatus
    accepted: bool
    path: str
    failures: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def build_package_report(
    runs_root: Path,
    left_mono_path: Path,
    right_mono_path: Path,
    stereo_path: Path,
    readiness_path: Path,
) -> dict[str, Any]:
    left_mono_path = default_path(left_mono_path, runs_root / "phase_capture_real_calibration_left" / "result.json")
    right_mono_path = default_path(right_mono_path, runs_root / "phase_capture_real_calibration_right" / "result.json")
    stereo_path = default_path(stereo_path, runs_root / "phase_capture_stereo_calibration" / "result.json")
    readiness_path = default_path(readiness_path, runs_root / "route_readiness" / "readiness.json")
    failures: list[str] = []
    readiness = load_json(readiness_path, failures, "readiness")
    left = load_json(left_mono_path, failures, "left mono calibration")
    right = load_json(right_mono_path, failures, "right mono calibration")
    stereo = load_json(stereo_path, failures, "stereo calibration")
    failures.extend(acceptance_failures(readiness, left, right, stereo))
    package = package_payload(
        runs_root=runs_root,
        left_mono_path=left_mono_path,
        right_mono_path=right_mono_path,
        stereo_path=stereo_path,
        readiness_path=readiness_path,
        readiness=readiness,
        left=left,
        right=right,
        stereo=stereo,
        failures=failures,
    )
    return package


def default_path(value: Path, fallback: Path) -> Path:
    return fallback if str(value) in {"", "."} else value


def package_artifact_reference(path: Path, package_dir: Path) -> str:
    try:
        return path.resolve().relative_to(package_dir.resolve()).as_posix()
    except ValueError:
        return str(path)


def load_json(path: Path, failures: list[str], label: str) -> dict[str, Any] | None:
    if not path.exists():
        failures.append(f"missing {label}: {path}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        failures.append(f"invalid {label} JSON: {path}: {error}")
        return None


def acceptance_failures(
    readiness: dict[str, Any] | None,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
) -> list[str]:
    failures = []
    if readiness is not None and readiness.get("status") != "ready":
        blockers = [item.get("name", "") for item in readiness.get("blockers", [])]
        failures.append("readiness is not ready: " + ", ".join(blockers))
    for label, result in (("left mono", left), ("right mono", right), ("stereo", stereo)):
        if result is not None and not result.get("accepted"):
            failures.append(f"{label} calibration is not accepted: {result.get('reason') or result.get('status')}")
    return failures


def package_payload(
    runs_root: Path,
    left_mono_path: Path,
    right_mono_path: Path,
    stereo_path: Path,
    readiness_path: Path,
    readiness: dict[str, Any] | None,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
    failures: list[str],
) -> dict[str, Any]:
    left_method = method(left, "real_phase_capture_reprojection")
    right_method = method(right, "real_phase_capture_reprojection")
    stereo_method = method(stereo, "real_phase_stereo_reprojection")
    left_cal = left_method.get("calibration", {})
    right_cal = right_method.get("calibration", {})
    stereo_cal = stereo_method.get("calibration", {})
    consistency_failures = consistency_checks(left, right, stereo, left_cal, right_cal, stereo_cal)
    failures.extend(consistency_failures)
    accepted = not failures
    return PhaseCalibrationPackageReport(
        version=1,
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        runs_root=str(runs_root),
        sources=PhasePackageSources(
            left_mono=str(left_mono_path),
            right_mono=str(right_mono_path),
            stereo=str(stereo_path),
            readiness=str(readiness_path),
        ),
        readiness=readiness_summary(readiness),
        image_size=image_size_summary(left, right, stereo),
        cameras={
            "left": camera_package(left, left_cal),
            "right": camera_package(right, right_cal),
        },
        stereo=stereo_package(stereo, stereo_cal, stereo_method),
        quality=quality_summary(left, right, stereo, left_method, right_method, stereo_method),
        failures=failures,
        recommended_actions=package_recommended_actions(readiness, left, right, stereo, failures),
    ).to_json_dict()


def method(result: dict[str, Any] | None, name: str) -> dict[str, Any]:
    if result is None:
        return {}
    return result.get("methods", {}).get(name, {})


def consistency_checks(
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
    left_cal: dict[str, Any],
    right_cal: dict[str, Any],
    stereo_cal: dict[str, Any],
) -> list[str]:
    failures = []
    for label, calibration in (("left", left_cal), ("right", right_cal)):
        if not calibration.get("camera_matrix"):
            failures.append(f"{label} camera_matrix missing")
        if not calibration.get("dist_coeffs"):
            failures.append(f"{label} dist_coeffs missing")
    for key in ("rotation", "translation", "baseline"):
        if stereo_cal.get(key) is None:
            failures.append(f"stereo {key} missing")
    image_sizes = [item.get("image_size") for item in (left, right, stereo) if item and item.get("image_size")]
    normalized = [json.dumps(size, sort_keys=True) for size in image_sizes]
    if len(set(normalized)) > 1:
        failures.append("left/right/stereo image sizes disagree")
    return failures


def readiness_summary(readiness: dict[str, Any] | None) -> dict[str, Any]:
    if readiness is None:
        return {"status": "missing", "blockers": [], "warnings": []}
    return {
        "status": readiness.get("status"),
        "blockers": [item.get("name") for item in readiness.get("blockers", [])],
        "warnings": [item.get("name") for item in readiness.get("warnings", [])],
        "limits": readiness.get("limits", {}),
    }


def image_size_summary(
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
) -> dict[str, Any]:
    for result in (stereo, left, right):
        if result and result.get("image_size"):
            return result["image_size"]
    return {}


def camera_package(result: dict[str, Any] | None, calibration: dict[str, Any]) -> dict[str, Any]:
    method_payload = method(result, "real_phase_capture_reprojection")
    validation = method_payload.get("validation", {})
    cross_validation = method_payload.get("cross_validation", {})
    capture_decode = method_payload.get("capture_decode", {})
    return {
        "image_size": (result or {}).get("image_size", {}),
        "camera_matrix": calibration.get("camera_matrix"),
        "dist_coeffs": calibration.get("dist_coeffs"),
        "rms_px": calibration.get("rms_px"),
        "computed_reprojection_rms_px": calibration.get("computed_reprojection_rms_px"),
        "heldout_reprojection_rms_px": validation.get("reprojection_rms_px"),
        "cross_validation_reprojection_rms_px": cross_validation.get("reprojection_rms_px"),
        "valid_views": (result or {}).get("detection", {}).get("valid_views"),
        "points_per_view": (result or {}).get("detection", {}).get("points_per_view"),
        "decode_rms_max_px": capture_decode.get("view_decode_rms_max_px"),
        "decode_p95_max_px": capture_decode.get("view_decode_p95_max_px"),
    }


def stereo_package(
    result: dict[str, Any] | None,
    calibration: dict[str, Any],
    method_payload: dict[str, Any],
) -> dict[str, Any]:
    validation = method_payload.get("validation", {})
    cross_validation = method_payload.get("cross_validation", {})
    capture_decode = method_payload.get("capture_decode", {})
    return {
        "image_size": (result or {}).get("image_size", {}),
        "rotation_left_to_right": calibration.get("rotation"),
        "translation_left_to_right": calibration.get("translation"),
        "baseline": calibration.get("baseline"),
        "essential": calibration.get("essential"),
        "fundamental": calibration.get("fundamental"),
        "intrinsics_mode": calibration.get("intrinsics_mode"),
        "rms_px": calibration.get("rms_px"),
        "train_reprojection_rms_px": calibration.get("train_reprojection_rms_px"),
        "heldout_reprojection_rms_px": validation.get("reprojection_rms_px"),
        "cross_validation_reprojection_rms_px": cross_validation.get("reprojection_rms_px"),
        "valid_pairs": (result or {}).get("detection", {}).get("valid_pairs"),
        "left_decode_rms_max_px": capture_decode.get("left_decode_rms_max_px"),
        "right_decode_rms_max_px": capture_decode.get("right_decode_rms_max_px"),
    }


def quality_summary(
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
    left_method: dict[str, Any],
    right_method: dict[str, Any],
    stereo_method: dict[str, Any],
) -> dict[str, Any]:
    return {
        "left_mono": mono_quality(left, left_method),
        "right_mono": mono_quality(right, right_method),
        "stereo": stereo_quality(stereo, stereo_method),
    }


def mono_quality(result: dict[str, Any] | None, method_payload: dict[str, Any]) -> dict[str, Any]:
    calibration = method_payload.get("calibration", {})
    validation = method_payload.get("validation", {})
    cross_validation = method_payload.get("cross_validation", {})
    return {
        "accepted": bool((result or {}).get("accepted")),
        "valid_views": (result or {}).get("detection", {}).get("valid_views"),
        "rejected_results": (result or {}).get("detection", {}).get("rejected_results"),
        "calibration_rms_px": calibration.get("rms_px"),
        "heldout_rms_px": validation.get("reprojection_rms_px"),
        "cv_rms_px": cross_validation.get("reprojection_rms_px"),
        "per_view_rms_max_px": calibration.get("per_view_rms_max_px"),
        "fx_std_px": calibration.get("opencv_std_intrinsics", {}).get("fx"),
        "fy_std_px": calibration.get("opencv_std_intrinsics", {}).get("fy"),
    }


def stereo_quality(result: dict[str, Any] | None, method_payload: dict[str, Any]) -> dict[str, Any]:
    calibration = method_payload.get("calibration", {})
    validation = method_payload.get("validation", {})
    cross_validation = method_payload.get("cross_validation", {})
    return {
        "accepted": bool((result or {}).get("accepted")),
        "valid_pairs": (result or {}).get("detection", {}).get("valid_pairs"),
        "rejected_pairs": (result or {}).get("detection", {}).get("rejected_pairs"),
        "stereo_rms_px": calibration.get("rms_px"),
        "heldout_rms_px": validation.get("reprojection_rms_px"),
        "cv_rms_px": cross_validation.get("reprojection_rms_px"),
        "baseline": calibration.get("baseline"),
        "intrinsics_mode": calibration.get("intrinsics_mode"),
    }


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Calibration Package",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- readiness: {report['readiness']['status']}",
        f"- image size: {format_image_size(report['image_size'])}",
        f"- left intrinsics: {report.get('artifacts', {}).get('left_intrinsics') or 'not exported'}",
        f"- right intrinsics: {report.get('artifacts', {}).get('right_intrinsics') or 'not exported'}",
        f"- project stereo calibration: {report.get('artifacts', {}).get('project_stereo_calibration') or 'not exported'}",
        f"- OpenCV stereo YAML: {report.get('artifacts', {}).get('opencv_stereo_yaml') or 'not exported'}",
        "",
        "## Cameras",
        "",
        "| camera | views | RMS | held-out RMS | CV RMS | decode RMS max |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for side in ("left", "right"):
        camera = report["cameras"][side]
        lines.append(
            "| "
            + " | ".join(
                [
                    side,
                    format_optional(camera.get("valid_views")),
                    format_optional(camera.get("rms_px")),
                    format_optional(camera.get("heldout_reprojection_rms_px")),
                    format_optional(camera.get("cross_validation_reprojection_rms_px")),
                    format_optional(camera.get("decode_rms_max_px")),
                ]
            )
            + " |"
        )
    stereo = report["stereo"]
    lines.extend(
        [
            "",
            "## Stereo",
            "",
            f"- valid pairs: {format_optional(stereo.get('valid_pairs'))}",
            f"- RMS: {format_optional(stereo.get('rms_px'))} px",
            f"- held-out RMS: {format_optional(stereo.get('heldout_reprojection_rms_px'))} px",
            f"- CV RMS: {format_optional(stereo.get('cross_validation_reprojection_rms_px'))} px",
            f"- baseline: {format_optional(stereo.get('baseline'))}",
        ]
    )
    if report["failures"]:
        lines.extend(["", "## Failures", ""])
        lines.extend(f"- {failure}" for failure in report["failures"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {action}" for action in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: package.json is the route's final calibration artifact. It should only be consumed when accepted is true."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_mono_intrinsics(path: Path, report: dict[str, Any], side: str) -> dict[str, Any]:
    camera = report["cameras"][side]
    payload = {
        "image_size": image_size_list(report),
        "camera_matrix": camera["camera_matrix"],
        "dist_coeffs": camera["dist_coeffs"],
        "reprojection_error": camera["rms_px"],
        "phase_calibration_package": {
            "created_at": report["created_at"],
            "side": side,
            "sources": report["sources"],
            "readiness": report["readiness"],
            "quality": report["quality"][f"{side}_mono"],
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return validate_mono_intrinsics(path, tuple(payload["image_size"]))


def validate_mono_intrinsics(path: Path, image_size: tuple[int, int]) -> dict[str, Any]:
    failures = []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        loaded_size = tuple(int(value) for value in payload["image_size"])
        camera_matrix = np.asarray(payload["camera_matrix"], dtype=np.float64)
        dist_coeffs = np.asarray(payload["dist_coeffs"], dtype=np.float64)
        reprojection_error = float(payload.get("reprojection_error", 0.0))
        if loaded_size != image_size:
            failures.append(f"image_size mismatch: {loaded_size} != {image_size}")
        if camera_matrix.shape != (3, 3):
            failures.append(f"camera_matrix shape {camera_matrix.shape} != (3, 3)")
        if dist_coeffs.size < 4:
            failures.append(f"dist_coeffs has too few values: {dist_coeffs.size}")
        if not np.all(np.isfinite(camera_matrix)):
            failures.append("camera_matrix contains non-finite values")
        if not np.all(np.isfinite(dist_coeffs)):
            failures.append("dist_coeffs contains non-finite values")
        if not np.isfinite(reprojection_error):
            failures.append("reprojection_error is not finite")
    except Exception as error:  # pragma: no cover - defensive final-artifact diagnostics
        failures.append(str(error))
    accepted = not failures
    return artifact_validation(path, failures)


def write_project_stereo_calibration(path: Path, report: dict[str, Any]) -> dict[str, Any]:
    calibration = stereo_calibration_from_report(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    calibration.save(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["phase_calibration_package"] = {
        "created_at": report["created_at"],
        "sources": report["sources"],
        "readiness": report["readiness"],
        "quality": report["quality"],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return validate_project_stereo_calibration(path, calibration.image_size)


def write_opencv_stereo_yaml(path: Path, report: dict[str, Any]) -> dict[str, Any]:
    calibration = stereo_calibration_from_report(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    storage = cv2.FileStorage(str(path), cv2.FILE_STORAGE_WRITE)
    if not storage.isOpened():
        return artifact_validation(path, ["could not open FileStorage for writing"])
    width, height = calibration.image_size
    storage.write("image_width", int(width))
    storage.write("image_height", int(height))
    storage.write("K1", calibration.camera_matrix_left)
    storage.write("D1", calibration.dist_coeffs_left.reshape(1, -1))
    storage.write("K2", calibration.camera_matrix_right)
    storage.write("D2", calibration.dist_coeffs_right.reshape(1, -1))
    storage.write("R", calibration.rotation)
    storage.write("T", calibration.translation.reshape(3, 1))
    storage.write("E", calibration.essential)
    storage.write("F", calibration.fundamental)
    storage.write("R1", calibration.rectify_left)
    storage.write("R2", calibration.rectify_right)
    storage.write("P1", calibration.projection_left)
    storage.write("P2", calibration.projection_right)
    storage.write("Q", calibration.disparity_to_depth)
    storage.write("reprojection_error_left", float(calibration.reprojection_error_left))
    storage.write("reprojection_error_right", float(calibration.reprojection_error_right))
    storage.write("stereo_error", float(calibration.stereo_error))
    storage.release()
    return validate_opencv_stereo_yaml(path, calibration.image_size)


def stereo_calibration_from_report(report: dict[str, Any]) -> StereoCalibration:
    image_size = tuple(image_size_list(report))
    left = report["cameras"]["left"]
    right = report["cameras"]["right"]
    stereo = report["stereo"]
    return create_stereo_calibration(
        image_size=image_size,
        camera_matrix_left=np.asarray(left["camera_matrix"], dtype=np.float64),
        dist_coeffs_left=np.asarray(left["dist_coeffs"], dtype=np.float64),
        camera_matrix_right=np.asarray(right["camera_matrix"], dtype=np.float64),
        dist_coeffs_right=np.asarray(right["dist_coeffs"], dtype=np.float64),
        rotation=np.asarray(stereo["rotation_left_to_right"], dtype=np.float64),
        translation=np.asarray(stereo["translation_left_to_right"], dtype=np.float64).reshape(3, 1),
        essential=np.asarray(stereo["essential"], dtype=np.float64),
        fundamental=np.asarray(stereo["fundamental"], dtype=np.float64),
        reprojection_error_left=float(left["rms_px"]),
        reprojection_error_right=float(right["rms_px"]),
        stereo_error=float(stereo["rms_px"]),
    )


def image_size_list(report: dict[str, Any]) -> list[int]:
    return [
        int(report["image_size"]["width_px"]),
        int(report["image_size"]["height_px"]),
    ]


def artifact_failures(validations: dict[str, dict[str, Any]]) -> list[str]:
    failures = []
    for name, validation in validations.items():
        if validation.get("accepted"):
            continue
        for failure in validation.get("failures", []):
            failures.append(f"{name}: {failure}")
    return failures


def package_recommended_actions(
    readiness: dict[str, Any] | None,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    stereo: dict[str, Any] | None,
    failures: list[str],
) -> list[str]:
    actions: list[str] = []
    if readiness is None:
        actions.append("Generate route_readiness/readiness.json before exporting the final package.")
    elif readiness.get("status") != "ready":
        blockers = [str(item.get("name")) for item in readiness.get("blockers", []) if item.get("name")]
        if blockers:
            actions.append("Resolve readiness blockers before package export: " + ", ".join(blockers) + ".")
        actions.extend(str(item) for item in readiness.get("next_actions", []))
        open_steps = [item for item in readiness.get("closure_plan", []) if item.get("status") != "closed"]
        if open_steps:
            first = open_steps[0]
            command = first.get("command")
            if command:
                actions.append(f"Run readiness closure step {first.get('name')}: {command}")
    for label, result, command in (
        ("left mono", left, "`calibration_cli.py calibrate mono-phase` for the left camera"),
        ("right mono", right, "`calibration_cli.py calibrate mono-phase` for the right camera"),
        ("stereo", stereo, "`calibration_cli.py calibrate stereo-phase`"),
    ):
        if result is None:
            actions.append(f"Generate the missing {label} calibration result before package export.")
        elif not result.get("accepted"):
            actions.append(f"Fix rejected {label} calibration, then rerun {command}.")
            actions.extend(str(item) for item in result.get("recommended_actions", []))
    if any("image sizes disagree" in failure for failure in failures):
        actions.append("Use one common image size for left, right, and stereo captures, then rerun the real route.")
    if any("camera_matrix missing" in failure or "dist_coeffs missing" in failure for failure in failures):
        actions.append("Rerun mono calibration until each camera package contains camera_matrix and dist_coeffs.")
    if any(failure.startswith("stereo ") and "missing" in failure for failure in failures):
        actions.append("Rerun stereo calibration until rotation, translation, and baseline are exported.")
    return dedupe_strings(actions)


def artifact_recommended_actions(validations: dict[str, dict[str, Any]]) -> list[str]:
    failed = [name for name, validation in validations.items() if not validation.get("accepted")]
    if not failed:
        return []
    actions = [
        "Regenerate the final package so package.json and calibration artifacts are written and validated together."
    ]
    if any("FileStorage" in failure for validation in validations.values() for failure in validation.get("failures", [])):
        actions.append("Check OpenCV YAML write permissions and rerun `calibration_cli.py package export`.")
    if any("image_size mismatch" in failure for validation in validations.values() for failure in validation.get("failures", [])):
        actions.append("Fix image-size consistency in mono/stereo results, then rerun package export.")
    return dedupe_strings(actions)


def dedupe_strings(items: list[Any]) -> list[str]:
    deduped = []
    seen = set()
    for item in items:
        text = str(item)
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


def unlink_artifacts(*paths: Path) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def validate_project_stereo_calibration(path: Path, image_size: tuple[int, int]) -> dict[str, Any]:
    failures = []
    try:
        calibration = StereoCalibration.load(path)
        if calibration.image_size != image_size:
            failures.append(f"image_size mismatch: {calibration.image_size} != {image_size}")
        width, height = calibration.image_size
        if calibration.rectify_left.shape != (3, 3) or calibration.rectify_right.shape != (3, 3):
            failures.append("rectification matrices are not 3x3")
        if calibration.projection_left.shape != (3, 4) or calibration.projection_right.shape != (3, 4):
            failures.append("projection matrices are not 3x4")
        maps = calibration.build_rectify_maps()
        expected_map_shape = (height, width)
        for index, item in enumerate(maps):
            if item.shape != expected_map_shape:
                failures.append(f"rectify map {index} shape {item.shape} != {expected_map_shape}")
    except Exception as error:  # pragma: no cover - defensive final-artifact diagnostics
        failures.append(str(error))
    accepted = not failures
    return artifact_validation(path, failures)


def validate_opencv_stereo_yaml(path: Path, image_size: tuple[int, int]) -> dict[str, Any]:
    failures = []
    storage = cv2.FileStorage(str(path), cv2.FILE_STORAGE_READ)
    try:
        if not storage.isOpened():
            failures.append("could not open FileStorage for reading")
        else:
            width = int(round(storage.getNode("image_width").real()))
            height = int(round(storage.getNode("image_height").real()))
            if (width, height) != image_size:
                failures.append(f"image size mismatch: {(width, height)} != {image_size}")
            expected_shapes = {
                "K1": (3, 3),
                "D1": (1, -1),
                "K2": (3, 3),
                "D2": (1, -1),
                "R": (3, 3),
                "T": (3, 1),
                "E": (3, 3),
                "F": (3, 3),
                "R1": (3, 3),
                "R2": (3, 3),
                "P1": (3, 4),
                "P2": (3, 4),
                "Q": (4, 4),
            }
            for key, shape in expected_shapes.items():
                matrix = storage.getNode(key).mat()
                if matrix is None:
                    failures.append(f"{key} missing")
                    continue
                if shape[1] == -1:
                    if matrix.ndim != 2 or matrix.shape[0] != shape[0] or matrix.shape[1] < 4:
                        failures.append(f"{key} shape {matrix.shape} invalid")
                elif matrix.shape != shape:
                    failures.append(f"{key} shape {matrix.shape} != {shape}")
                if not np.all(np.isfinite(matrix)):
                    failures.append(f"{key} contains non-finite values")
    except Exception as error:  # pragma: no cover - defensive final-artifact diagnostics
        failures.append(str(error))
    finally:
        storage.release()
    accepted = not failures
    return artifact_validation(path, failures)


def artifact_validation(path: Path, failures: list[str]) -> dict[str, Any]:
    accepted = not failures
    return PhasePackageArtifactValidation(
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        path=str(path),
        failures=failures,
    ).to_json_dict()


def format_image_size(value: dict[str, Any]) -> str:
    if not value:
        return "unknown"
    return f"{value.get('width_px')} x {value.get('height_px')} px"


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    if isinstance(value, int):
        return str(value)
    return f"{float(value):.6f}"
