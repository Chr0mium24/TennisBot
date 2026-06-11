from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np


def write_opencv_calibration_yaml(calibration: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    storage = cv2.FileStorage(str(path), cv2.FILE_STORAGE_WRITE)
    if not storage.isOpened():
        raise RuntimeError(f"could not open OpenCV YAML for writing: {path}")
    try:
        storage.write("schema_version", 1)
        storage.write("topology", str(calibration.get("topology", "")))
        storage.write("method_id", str(calibration.get("method_id", "")))
        topology = calibration.get("topology")
        if topology == "mono":
            write_matrix(storage, "camera_matrix", calibration.get("camera_matrix"))
            write_vector(storage, "dist_coeffs", calibration.get("dist_coeffs"))
        elif topology == "stereo":
            diagnostics = calibration.get("diagnostics", {})
            write_matrix(storage, "left_camera_matrix", diagnostics.get("left_camera_matrix"))
            write_matrix(storage, "right_camera_matrix", diagnostics.get("right_camera_matrix"))
            write_vector(storage, "left_dist_coeffs", diagnostics.get("left_dist_coeffs"))
            write_vector(storage, "right_dist_coeffs", diagnostics.get("right_dist_coeffs"))
            write_matrix(storage, "rotation", calibration.get("rotation"))
            write_vector(storage, "translation", calibration.get("translation"))
            write_matrix(storage, "essential", diagnostics.get("essential"))
            write_matrix(storage, "fundamental", diagnostics.get("fundamental"))
        else:
            raise ValueError(f"unsupported calibration topology for OpenCV YAML: {topology}")
    finally:
        storage.release()


def verify_opencv_calibration_yaml(path: Path, topology: str | None) -> dict[str, Any]:
    if not path.exists():
        return {"accepted": False, "reason": "missing OpenCV YAML"}
    storage = cv2.FileStorage(str(path), cv2.FILE_STORAGE_READ)
    if not storage.isOpened():
        return {"accepted": False, "reason": "OpenCV FileStorage could not open YAML"}
    try:
        if topology == "mono":
            required = ["camera_matrix", "dist_coeffs"]
        elif topology == "stereo":
            required = ["left_camera_matrix", "right_camera_matrix", "rotation", "translation"]
        else:
            required = ["topology"]
        missing = [name for name in required if storage.getNode(name).empty()]
        return {"accepted": not missing, "missing_nodes": missing}
    finally:
        storage.release()


def write_matrix(storage: cv2.FileStorage, name: str, value: Any) -> None:
    if value is None:
        return
    storage.write(name, np.asarray(value, dtype=np.float64))


def write_vector(storage: cv2.FileStorage, name: str, value: Any) -> None:
    if value is None:
        return
    storage.write(name, np.asarray(value, dtype=np.float64).reshape(-1, 1))
