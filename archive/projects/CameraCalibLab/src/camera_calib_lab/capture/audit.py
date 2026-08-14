from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2

from camera_calib_lab.contracts.session import CaptureSession


def audit_capture_session(session: CaptureSession) -> dict[str, Any]:
    frames = []
    missing = 0
    unreadable = 0
    for frame_set in session.frames:
        frame_records = []
        for path in frame_set.frame_paths:
            exists = Path(path).exists()
            readable = False
            image_size = None
            if exists:
                image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                readable = image is not None
                if readable:
                    image_size = [int(image.shape[1]), int(image.shape[0])]
                else:
                    unreadable += 1
            else:
                missing += 1
            frame_records.append(
                {
                    "path": str(path),
                    "exists": exists,
                    "readable": readable,
                    "image_size": image_size,
                }
            )
        frames.append(
            {
                "view_id": frame_set.view_id,
                "camera_id": frame_set.camera_id,
                "frame_role": frame_set.frame_role,
                "frames": frame_records,
            }
        )
    status = "ready" if missing == 0 and unreadable == 0 and frames else "partial"
    return {
        "schema_version": 1,
        "status": status,
        "session_id": session.session_id,
        "topology": session.topology,
        "target": session.target.to_json_dict(),
        "frame_set_count": len(session.frames),
        "missing_frame_count": missing,
        "unreadable_frame_count": unreadable,
        "frames": frames,
    }


def missing_frames(expected: list[str], existing: set[str]) -> list[str]:
    return [name for name in expected if name not in existing]
