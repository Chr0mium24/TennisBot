from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.package import RuntimePackage
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.packaging.opencv_yaml import verify_opencv_calibration_yaml, write_opencv_calibration_yaml

PACKAGE_SCHEMA_VERSION = 1


def export_runtime_package(run_dir: Path, output_dir: Path) -> RuntimePackage:
    result_path = run_dir / "result.json"
    if not result_path.exists():
        raise FileNotFoundError(f"missing experiment result: {result_path}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    method_id = result.get("recommendation")
    if not method_id:
        raise ValueError("experiment result has no recommendation to export")
    safe_id = str(method_id).replace(".", "_")
    calibration_path = run_dir / "artifacts" / f"{safe_id}_calibration.json"
    if not calibration_path.exists():
        raise FileNotFoundError(f"missing recommended calibration artifact: {calibration_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    calibration_payload = json.loads(calibration_path.read_text(encoding="utf-8"))
    exported_calibration = output_dir / "calibration.json"
    shutil.copyfile(calibration_path, exported_calibration)
    opencv_yaml = output_dir / "calibration_opencv.yaml"
    write_opencv_calibration_yaml(calibration_payload, opencv_yaml)
    package_payload: dict[str, Any] = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "package_id": output_dir.name,
        "source_run": str(run_dir),
        "method_id": method_id,
        "status": "ready",
        "topology": calibration_payload.get("topology"),
        "metrics": calibration_payload.get("metrics", {}),
        "files": ["calibration.json", "calibration_opencv.yaml", "package.json", "verification.json", "summary.md"],
    }
    if calibration_payload.get("topology") == "stereo":
        stereo_path = output_dir / "stereo.json"
        shutil.copyfile(calibration_path, stereo_path)
        package_payload["files"].append("stereo.json")
    elif calibration_payload.get("topology") == "mono":
        mono_path = output_dir / "mono.json"
        shutil.copyfile(calibration_path, mono_path)
        package_payload["files"].append("mono.json")

    write_json(output_dir / "package.json", package_payload)
    verification = verify_exported_payload(output_dir, package_payload)
    write_json(output_dir / "verification.json", verification)
    write_package_summary(output_dir / "summary.md", package_payload, verification)
    return RuntimePackage(
        package_id=output_dir.name,
        status=ArtifactStatus.READY if verification["accepted"] else ArtifactStatus.BLOCKED,
        source_run=run_dir,
        files=tuple(output_dir / name for name in package_payload["files"]),
        verification=verification,
    )


def verify_exported_payload(output_dir: Path, package_payload: dict[str, Any]) -> dict[str, Any]:
    generated_after_check = {"verification.json", "summary.md"}
    missing = [
        name
        for name in package_payload["files"]
        if name not in generated_after_check and not (output_dir / name).exists()
    ]
    opencv_yaml = verify_opencv_calibration_yaml(output_dir / "calibration_opencv.yaml", package_payload.get("topology"))
    return {
        "schema_version": 1,
        "accepted": not missing and bool(opencv_yaml["accepted"]),
        "missing_files": missing,
        "method_id": package_payload.get("method_id"),
        "topology": package_payload.get("topology"),
        "opencv_yaml": opencv_yaml,
    }


def write_package_summary(path: Path, package_payload: dict[str, Any], verification: dict[str, Any]) -> None:
    lines = [
        "# Runtime Calibration Package",
        "",
        f"- package: {package_payload['package_id']}",
        f"- status: {package_payload['status']}",
        f"- method: {package_payload['method_id']}",
        f"- topology: {package_payload.get('topology')}",
        f"- verified: {verification['accepted']}",
        "",
        "## Files",
        "",
    ]
    lines.extend(f"- {name}" for name in package_payload["files"])
    lines.extend(
        [
            "",
            "## Verification",
            "",
            f"- accepted: {verification['accepted']}",
            f"- missing_files: {verification.get('missing_files', [])}",
        ]
    )
    if "opencv_yaml" in verification:
        lines.append(f"- opencv_yaml_accepted: {verification['opencv_yaml'].get('accepted')}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
