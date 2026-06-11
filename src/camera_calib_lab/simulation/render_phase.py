from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.status import utc_now_iso
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.phase.assets import phase_object_points, write_display_html, write_summary
from camera_calib_lab.targets.phase.render import phase_control_centers, render_phase_frames


def write_warped_phase_assets(
    spec: TargetSpec,
    output_dir: Path,
    source_size: tuple[int, int] = (640, 360),
    image_size: tuple[int, int] = (640, 360),
    screen_ppi: float = 0.0,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    source_frames, source_records = render_phase_frames(spec, image_size=source_size)
    source_quad = image_quad(source_size)
    destination_quad = warped_camera_quad(image_size)
    homography = cv2.getPerspectiveTransform(source_quad, destination_quad)
    source_centers = phase_control_centers(spec, image_size=source_size)
    image_centers = cv2.perspectiveTransform(source_centers.reshape(-1, 1, 2).astype(np.float32), homography).reshape(-1, 2)
    object_points = phase_object_points(source_centers, screen_ppi=screen_ppi)
    frame_records = []
    for index, (frame, record) in enumerate(zip(source_frames, source_records)):
        warped = cv2.warpPerspective(frame, homography, image_size, flags=cv2.INTER_LINEAR, borderValue=0)
        path = frames_dir / f"phase_{index:02d}.png"
        if not cv2.imwrite(str(path), warped):
            raise RuntimeError(f"failed to write warped phase frame: {path}")
        frame_records.append(
            {
                **record,
                "path": f"frames/phase_{index:02d}.png",
                "min_intensity": int(np.min(warped)),
                "mean_intensity": float(np.mean(warped)),
                "max_intensity": int(np.max(warped)),
            }
        )
    manifest = {
        "created_at": utc_now_iso(),
        "status": "ready",
        "render_model": "homography_warped_phase_capture",
        "target": spec.to_json_dict(),
        "source_size_px": [int(source_size[0]), int(source_size[1])],
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "screen_ppi": float(screen_ppi),
        "display": {
            "html": "display.html",
            "frame_hold_ms": int(spec.parameters.get("frame_hold_ms", 900)),
        },
        "geometry": {
            "centers_px": [[float(x), float(y)] for x, y in image_centers.tolist()],
            "phase_reference_px": [[float(x), float(y)] for x, y in source_centers.tolist()],
            "object_points": [[float(x), float(y), 0.0] for x, y in object_points.tolist()],
            "source_quad_px": [[float(x), float(y)] for x, y in source_quad.tolist()],
            "image_quad_px": [[float(x), float(y)] for x, y in destination_quad.tolist()],
            "source_to_image_homography": [[float(value) for value in row] for row in homography.tolist()],
        },
        "frames": frame_records,
    }
    (output_dir / "manifest.json").write_text(json_dumps(manifest), encoding="utf-8")
    write_display_html(output_dir / "display.html", manifest)
    write_summary(output_dir / "summary.md", manifest)
    return manifest


def image_quad(image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    return np.asarray(
        [
            [0.0, 0.0],
            [width - 1.0, 0.0],
            [width - 1.0, height - 1.0],
            [0.0, height - 1.0],
        ],
        dtype=np.float32,
    )


def warped_camera_quad(image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    margin_x = 0.11 * width
    margin_y = 0.12 * height
    return np.asarray(
        [
            [margin_x + 18.0, margin_y],
            [width - margin_x - 10.0, margin_y + 12.0],
            [width - margin_x + 18.0, height - margin_y - 6.0],
            [margin_x - 16.0, height - margin_y - 20.0],
        ],
        dtype=np.float32,
    )


def json_dumps(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, indent=2, sort_keys=True) + "\n"
