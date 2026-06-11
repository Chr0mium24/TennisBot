from __future__ import annotations

import json
from pathlib import Path

from camera_calib_lab.io.json_io import write_json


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
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output_dir / "verification.json", result)
    return result
