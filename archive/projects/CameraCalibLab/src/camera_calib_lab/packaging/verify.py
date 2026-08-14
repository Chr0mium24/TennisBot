from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.io.json_io import write_json
from camera_calib_lab.packaging.opencv_yaml import verify_opencv_calibration_yaml


def package_has_required_files(files: set[str], required: set[str]) -> bool:
    return required.issubset(files)


def verify_runtime_package(package_dir: Path, output_dir: Path | None = None) -> dict[str, object]:
    package_path = package_dir / "package.json"
    if not package_path.exists():
        result = {"schema_version": 1, "accepted": False, "missing_files": ["package.json"]}
    else:
        payload = json.loads(package_path.read_text(encoding="utf-8"))
        required = set(payload.get("files", []))
        existing = {path.name for path in package_dir.iterdir() if path.is_file()}
        missing = sorted(required - existing)
        result = {
            "schema_version": 1,
            "accepted": not missing,
            "missing_files": missing,
            "method_id": payload.get("method_id"),
            "topology": payload.get("topology"),
        }
        if "calibration_opencv.yaml" in required:
            opencv_yaml = verify_opencv_calibration_yaml(package_dir / "calibration_opencv.yaml", payload.get("topology"))
            result["opencv_yaml"] = opencv_yaml
            result["accepted"] = bool(result["accepted"] and opencv_yaml["accepted"])
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output_dir / "verification.json", result)
    return result
