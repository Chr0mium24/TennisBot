from __future__ import annotations

from pathlib import Path
from typing import Any

from camera_calib_lab.packaging.export import export_runtime_package
from camera_calib_lab.packaging.verify import verify_runtime_package


PIPELINE = "package"


def export_package_from_run(run_dir: Path, output_dir: Path) -> dict[str, Any]:
    return export_runtime_package(run_dir, output_dir).to_json_dict()


def verify_package_dir(package_dir: Path, output_dir: Path | None = None) -> dict[str, Any]:
    return verify_runtime_package(package_dir, output_dir)
