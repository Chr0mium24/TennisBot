from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.diagnostics.scorecard import DEFAULT_SOURCES
from tennisbotcv.calibration.targets.phase_assets import load_manifest
from tennisbotcv.calibration.workflows.phase_route_runner import CALIBRATION_CLI


DEFAULT_IMAGE_SIZE = (1280, 720)
DEFAULT_CAMERA_MATRIX = np.asarray(
    [[1500.0, 0.0, 640.0], [0.0, 1500.0, 360.0], [0.0, 0.0, 1.0]],
    dtype=np.float64,
)
DEFAULT_STEREO_RVEC = np.asarray([0.002, -0.018, 0.001], dtype=np.float64)
DEFAULT_STEREO_TVEC = np.asarray([-28.0, 0.4, 1.2], dtype=np.float64)


def prepare_workspace(args: argparse.Namespace) -> tuple[Path, Path, bool]:
    if args.output:
        output_dir = Path(args.output)
        if output_dir.exists() and any(output_dir.iterdir()) and not args.allow_existing_output:
            raise FileExistsError(f"Output directory is not empty: {output_dir}")
        workspace_dir = output_dir / "workspace"
        return output_dir, workspace_dir, False
    workspace_dir = Path(tempfile.mkdtemp(prefix="phase_capture_route_fixture_"))
    return workspace_dir / "report", workspace_dir, True


def run_fixture(args: argparse.Namespace, output_dir: Path, workspace_dir: Path) -> dict[str, Any]:
    workspace_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = Path(args.manifest).resolve()
    baseline_runs_root = Path(args.baseline_runs_root).resolve()
    fixture_runs_root = workspace_dir / "runs"
    captures_root = workspace_dir / "captures"
    copy_baseline_sources(baseline_runs_root, fixture_runs_root)
    manifest = load_manifest(manifest_path)
    asset_frames = load_asset_frames(manifest_path, manifest)
    left_batch, right_batch, capture_report = write_synthetic_captures(
        manifest_path=manifest_path,
        manifest=manifest,
        asset_frames=asset_frames,
        captures_root=captures_root,
        view_count=args.views,
        image_size=(int(args.image_width), int(args.image_height)),
    )
    route_command = route_runner_command(
        runs_root=fixture_runs_root,
        manifest_path=manifest_path,
        captures_root=captures_root,
        left_batch=left_batch,
        right_batch=right_batch,
        batch_route=bool(args.batch_route),
    )
    completed = subprocess.run(route_command, capture_output=True, text=True, check=False)
    route_result = load_json(fixture_runs_root / "phase_capture_route_run" / "result.json")
    readiness = load_json(fixture_runs_root / "route_readiness" / "readiness.json")
    scorecard = load_json(fixture_runs_root / "route_scorecard" / "scorecard.json")
    algorithm_matrix = load_json(fixture_runs_root / "algorithm_route_matrix" / "matrix.json")
    package_path = fixture_runs_root / "phase_calibration_package" / "package.json"
    package = load_json(package_path)
    package_summary = summarize_calibration_package(package, package_path)
    status = (
        "ready"
        if completed.returncode == 0
        and (readiness or {}).get("status") == "ready"
        and package_summary["accepted"]
        else "blocked"
    )
    return {
        "status": status,
        "manifest": str(manifest_path),
        "baseline_runs_root": str(baseline_runs_root),
        "fixture_runs_root": str(fixture_runs_root),
        "captures_root": str(captures_root),
        "route_mode": "batch_manifest" if args.batch_route else "session_dir",
        "left_batch_manifest": str(left_batch),
        "right_batch_manifest": str(right_batch),
        "capture_fixture": capture_report,
        "route_command": route_command,
        "route_returncode": int(completed.returncode),
        "route_stdout": completed.stdout,
        "route_stderr": completed.stderr,
        "route_result": summarize_route_result(route_result),
        "readiness_status": (readiness or {}).get("status"),
        "readiness_blockers": len((readiness or {}).get("blockers", [])),
        "readiness_failed_gates": failed_gate_names(readiness),
        "algorithm_matrix_status": (algorithm_matrix or {}).get("status"),
        "algorithm_matrix_gaps": len((algorithm_matrix or {}).get("gaps", [])),
        "package_status": package_summary["status"],
        "package_accepted": package_summary["accepted"],
        "calibration_package": package_summary,
        "scorecard_rows": len((scorecard or {}).get("rows", [])),
        "output_dir": str(output_dir),
    }


def route_runner_command(
    runs_root: Path,
    manifest_path: Path,
    captures_root: Path,
    left_batch: Path,
    right_batch: Path,
    batch_route: bool,
) -> list[str]:
    command = [
        sys.executable,
        str(CALIBRATION_CLI),
        "route",
        "run",
        "--runs-root",
        str(runs_root),
        "--manifest",
        str(manifest_path),
    ]
    if batch_route:
        command.extend(
            [
                "--left-batch-manifest",
                str(left_batch),
                "--right-batch-manifest",
                str(right_batch),
            ]
        )
    else:
        command.extend(["--session-dir", str(captures_root)])
    return command


def copy_baseline_sources(source_root: Path, dest_root: Path) -> None:
    for spec in DEFAULT_SOURCES:
        source = source_root / spec.path
        if not source.exists():
            raise FileNotFoundError(f"Missing baseline source for fixture: {source}")
        dest = dest_root / spec.path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)


def load_asset_frames(manifest_path: Path, manifest: dict[str, Any]) -> list[np.ndarray]:
    frames = []
    for frame_record in manifest.get("frames", []):
        path = manifest_path.parent / str(frame_record.get("path", ""))
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            raise FileNotFoundError(f"Could not read phase asset frame: {path}")
        frames.append(frame)
    if not frames:
        raise ValueError("Manifest has no readable phase asset frames")
    return frames


def write_synthetic_captures(
    manifest_path: Path,
    manifest: dict[str, Any],
    asset_frames: list[np.ndarray],
    captures_root: Path,
    view_count: int,
    image_size: tuple[int, int],
) -> tuple[Path, Path, dict[str, Any]]:
    target_corners = np.asarray(manifest["geometry"]["corners_px"], dtype=np.float64)
    object_corners = target_points_to_object_points(target_corners, manifest)
    poses = board_poses(max(1, int(view_count)), object_corners)
    left_views = []
    right_views = []
    left_root = captures_root / "left"
    right_root = captures_root / "right"
    stereo_rotation, _ = cv2.Rodrigues(DEFAULT_STEREO_RVEC)
    for index, (rvec_left, tvec_left) in enumerate(poses):
        name = f"view{index + 1:03d}"
        left_corners = project_corners(object_corners, rvec_left, tvec_left)
        right_rvec, right_tvec = transform_pose_to_right_camera(
            rvec_left=rvec_left,
            tvec_left=tvec_left,
            stereo_rotation=stereo_rotation,
            stereo_translation=DEFAULT_STEREO_TVEC,
        )
        right_corners = project_corners(object_corners, right_rvec, right_tvec)
        require_visible(left_corners, image_size, f"left:{name}")
        require_visible(right_corners, image_size, f"right:{name}")
        left_frames = left_root / name
        right_frames = right_root / name
        write_warped_frames(asset_frames, target_corners, left_corners, left_frames, image_size)
        write_warped_frames(asset_frames, target_corners, right_corners, right_frames, image_size)
        left_views.append(view_manifest_row(name, left_frames, left_corners))
        right_views.append(view_manifest_row(name, right_frames, right_corners))
    left_batch = left_root / "phase_capture_batch.json"
    right_batch = right_root / "phase_capture_batch.json"
    write_batch(left_batch, manifest_path, left_views)
    write_batch(right_batch, manifest_path, right_views)
    return (
        left_batch,
        right_batch,
        {
            "views": len(poses),
            "image_size": {"width_px": int(image_size[0]), "height_px": int(image_size[1])},
            "camera_matrix": DEFAULT_CAMERA_MATRIX.tolist(),
            "stereo_rvec": DEFAULT_STEREO_RVEC.tolist(),
            "stereo_tvec": DEFAULT_STEREO_TVEC.tolist(),
        },
    )


def target_points_to_object_points(points: np.ndarray, manifest: dict[str, Any]) -> np.ndarray:
    target = manifest.get("target", {})
    ppi = target.get("physical_size_from_ppi", {}).get("screen_ppi")
    scale = 25.4 / float(ppi) if ppi else 1.0
    object_points = np.zeros((len(points), 3), dtype=np.float64)
    object_points[:, :2] = points * scale
    return object_points


def board_poses(view_count: int, object_corners: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    pose_specs = [
        ((-0.18, -0.09, 0.02), (-22.0, -12.0, 250.0)),
        ((0.16, -0.10, -0.03), (20.0, -10.0, 270.0)),
        ((-0.12, 0.15, 0.04), (-24.0, 16.0, 265.0)),
        ((0.13, 0.12, -0.04), (24.0, 14.0, 285.0)),
        ((-0.24, 0.04, 0.01), (-30.0, 4.0, 275.0)),
        ((0.22, 0.03, 0.04), (30.0, 2.0, 260.0)),
        ((-0.05, -0.22, -0.03), (-8.0, -20.0, 290.0)),
        ((0.06, 0.22, 0.02), (10.0, 20.0, 280.0)),
        ((-0.18, 0.18, -0.02), (-18.0, 20.0, 300.0)),
        ((0.18, -0.18, 0.03), (18.0, -18.0, 295.0)),
    ]
    center = np.mean(object_corners, axis=0).reshape(3, 1)
    poses = []
    for index in range(view_count):
        rvec_values, center_position = pose_specs[index % len(pose_specs)]
        rvec = np.asarray(rvec_values, dtype=np.float64).reshape(3, 1)
        rotation, _ = cv2.Rodrigues(rvec)
        desired_center = np.asarray(center_position, dtype=np.float64).reshape(3, 1)
        tvec = desired_center - rotation @ center
        poses.append((rvec, tvec))
    return poses


def project_corners(object_corners: np.ndarray, rvec: np.ndarray, tvec: np.ndarray) -> np.ndarray:
    projected, _ = cv2.projectPoints(
        object_corners.astype(np.float64),
        rvec,
        tvec,
        DEFAULT_CAMERA_MATRIX,
        np.zeros((5, 1), dtype=np.float64),
    )
    return projected.reshape(-1, 2)


def transform_pose_to_right_camera(
    rvec_left: np.ndarray,
    tvec_left: np.ndarray,
    stereo_rotation: np.ndarray,
    stereo_translation: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    board_rotation_left, _ = cv2.Rodrigues(rvec_left)
    board_rotation_right = stereo_rotation @ board_rotation_left
    tvec_right = stereo_rotation @ tvec_left.reshape(3, 1) + stereo_translation.reshape(3, 1)
    rvec_right, _ = cv2.Rodrigues(board_rotation_right)
    return rvec_right, tvec_right


def require_visible(corners: np.ndarray, image_size: tuple[int, int], label: str) -> None:
    width, height = image_size
    margin = 8.0
    if (
        float(np.min(corners[:, 0])) < margin
        or float(np.max(corners[:, 0])) > width - margin
        or float(np.min(corners[:, 1])) < margin
        or float(np.max(corners[:, 1])) > height - margin
    ):
        raise ValueError(f"Synthetic target is out of frame for {label}: {corners.tolist()}")


def write_warped_frames(
    asset_frames: list[np.ndarray],
    target_corners: np.ndarray,
    image_corners: np.ndarray,
    output_dir: Path,
    image_size: tuple[int, int],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    homography = cv2.getPerspectiveTransform(
        target_corners.astype(np.float32),
        image_corners.astype(np.float32),
    )
    for index, frame in enumerate(asset_frames):
        warped = cv2.warpPerspective(
            frame,
            homography,
            image_size,
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=20,
        )
        cv2.imwrite(str(output_dir / f"phase_{index:02d}.png"), warped)


def view_manifest_row(name: str, frames_dir: Path, corners: np.ndarray) -> dict[str, Any]:
    return {
        "name": name,
        "frames_dir": str(frames_dir),
        "image_corners": [[float(value) for value in pair] for pair in corners],
    }


def write_batch(path: Path, manifest_path: Path, views: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "target_manifest": str(manifest_path),
        "views": views,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def summarize_route_result(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {
        "status": result.get("status"),
        "completed_steps": result.get("completed_steps"),
        "step_count": len(result.get("steps", [])),
        "failed_steps": [
            {"name": step.get("name"), "returncode": step.get("returncode")}
            for step in result.get("steps", [])
            if step.get("returncode") != 0
        ],
    }


def failed_gate_names(readiness: dict[str, Any] | None) -> list[str]:
    if readiness is None:
        return []
    return [gate.get("name", "") for gate in readiness.get("blockers", [])]


def summarize_calibration_package(package: dict[str, Any] | None, package_path: Path) -> dict[str, Any]:
    if package is None:
        return {
            "status": "missing",
            "accepted": False,
            "artifacts": {},
            "validations": {},
            "failures": ["missing phase_calibration_package/package.json"],
        }
    artifacts = package.get("artifacts", {})
    artifact_keys = [
        "left_intrinsics",
        "right_intrinsics",
        "project_stereo_calibration",
        "opencv_stereo_yaml",
    ]
    validation_keys = [
        "left_intrinsics_validation",
        "right_intrinsics_validation",
        "project_stereo_calibration_validation",
        "opencv_stereo_yaml_validation",
    ]
    artifact_summary = {
        key: {
            "path": artifacts.get(key),
            "exists": bool(artifacts.get(key)) and resolve_package_artifact_path(package_path, artifacts[key]).exists(),
        }
        for key in artifact_keys
    }
    validation_summary = {
        key: {
            "status": artifacts.get(key, {}).get("status"),
            "accepted": bool(artifacts.get(key, {}).get("accepted")),
            "failures": artifacts.get(key, {}).get("failures", []),
        }
        for key in validation_keys
    }
    failures = list(package.get("failures", []))
    failures.extend(
        f"missing artifact: {key}"
        for key, value in artifact_summary.items()
        if not value["exists"]
    )
    failures.extend(
        f"artifact validation failed: {key}"
        for key, value in validation_summary.items()
        if not value["accepted"]
    )
    accepted = bool(package.get("accepted")) and not failures
    return {
        "status": "ready" if accepted else "blocked",
        "accepted": accepted,
        "package_status": package.get("status"),
        "artifacts": artifact_summary,
        "validations": validation_summary,
        "failures": failures,
    }


def resolve_package_artifact_path(package_path: Path, value: Any) -> Path:
    path = Path(str(value))
    package_dir = package_path.parent
    if path.is_absolute():
        candidates = [package_dir / path.name, path]
        fallback = package_dir / path.name
    else:
        candidates = [package_dir / path, package_dir / path.name, path]
        fallback = package_dir / path
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.exists():
            return candidate
    return fallback


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Route Fixture",
        "",
        f"- status: {report['status']}",
        f"- readiness: {report.get('readiness_status')}",
        f"- readiness blockers: {report.get('readiness_blockers')}",
        f"- package: {report.get('package_status')} accepted={report.get('package_accepted')}",
        f"- route mode: {report.get('route_mode')}",
        f"- route returncode: {report.get('route_returncode')}",
        f"- fixture runs root: {report.get('fixture_runs_root')}",
        f"- captures root: {report.get('captures_root')}",
        "",
        "## Failed Gates",
        "",
    ]
    failed = report.get("readiness_failed_gates") or []
    if failed:
        lines.extend(f"- {name}" for name in failed)
    else:
        lines.append("- None")
    package = report.get("calibration_package") or {}
    if package.get("artifacts"):
        lines.extend(
            [
                "",
                "## Package Artifacts",
                "",
                "| artifact | exists | path |",
                "|---|---:|---|",
            ]
        )
        for name, artifact in package["artifacts"].items():
            lines.append(f"| {name} | {artifact.get('exists')} | {artifact.get('path')} |")
    if package.get("validations"):
        lines.extend(
            [
                "",
                "## Package Validations",
                "",
                "| validation | status | accepted | failures |",
                "|---|---|---:|---|",
            ]
        )
        for name, validation in package["validations"].items():
            failures = ",".join(str(item) for item in validation.get("failures", []))
            lines.append(f"| {name} | {validation.get('status')} | {validation.get('accepted')} | {failures} |")
    lines.extend(
        [
            "",
            "Interpretation: this is a synthetic route fixture. It proves the route wiring can pass with generated two-camera phase captures; it is not real camera calibration evidence.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
