from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from camera_calib_lab.contracts.status import utc_now_iso
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.targets.phase.render import phase_control_centers, render_phase_frames


@dataclass(frozen=True)
class PhaseAssetManifest:
    path: Path
    frame_count: int


def write_phase_assets(
    spec: TargetSpec,
    output_dir: Path,
    image_size: tuple[int, int] = (1280, 720),
    screen_ppi: float = 0.0,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    frames, frame_records = render_phase_frames(spec, image_size=image_size)
    for index, frame in enumerate(frames):
        path = frames_dir / f"phase_{index:02d}.png"
        if not cv2.imwrite(str(path), frame):
            raise RuntimeError(f"failed to write phase frame: {path}")
    centers = phase_control_centers(spec, image_size=image_size)
    object_points = phase_object_points(centers, screen_ppi=screen_ppi)
    manifest = {
        "created_at": utc_now_iso(),
        "status": "ready",
        "target": spec.to_json_dict(),
        "image_size_px": [int(image_size[0]), int(image_size[1])],
        "screen_ppi": float(screen_ppi),
        "display": {
            "html": "display.html",
            "frame_hold_ms": int(spec.parameters.get("frame_hold_ms", 900)),
        },
        "geometry": {
            "centers_px": [[float(x), float(y)] for x, y in centers.tolist()],
            "object_points": [[float(x), float(y), 0.0] for x, y in object_points.tolist()],
        },
        "frames": frame_records,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_display_html(output_dir / "display.html", manifest)
    write_summary(output_dir / "summary.md", manifest)
    return manifest


def phase_object_points(centers_px: np.ndarray, screen_ppi: float = 0.0) -> np.ndarray:
    if screen_ppi <= 0.0:
        return centers_px
    mm_per_px = 25.4 / float(screen_ppi)
    return centers_px * mm_per_px / 1000.0


def write_display_html(path: Path, manifest: dict[str, Any]) -> None:
    frame_paths = [frame["path"] for frame in manifest["frames"]]
    hold_ms = int(manifest["display"]["frame_hold_ms"])
    html = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Phase Target</title>
  <style>
    html, body {{
      width: 100%;
      height: 100%;
      margin: 0;
      background: #000;
      overflow: hidden;
    }}
    img {{
      width: 100vw;
      height: 100vh;
      object-fit: contain;
      display: block;
      background: #000;
    }}
  </style>
</head>
<body>
  <img id="frame" alt="">
  <script>
    const frames = {json.dumps(frame_paths)};
    const holdMs = {hold_ms};
    let index = 0;
    const image = document.getElementById('frame');
    function show(next) {{
      index = (next + frames.length) % frames.length;
      image.src = frames[index];
    }}
    show(0);
    setInterval(() => show(index + 1), holdMs);
    document.addEventListener('keydown', event => {{
      if (event.key === 'ArrowRight' || event.key === ' ') show(index + 1);
      if (event.key === 'ArrowLeft') show(index - 1);
      if (event.key === 'f') document.documentElement.requestFullscreen?.();
    }});
  </script>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")


def write_summary(path: Path, manifest: dict[str, Any]) -> None:
    target = manifest["target"]
    params = target["parameters"]
    lines = [
        "# Phase Target Assets",
        "",
        f"- status: {manifest['status']}",
        f"- target: {target['target_id']}",
        f"- active pattern: {params['active_pattern']}",
        f"- grid: {params['cols']} x {params['rows']}",
        f"- frames: {len(manifest['frames'])}",
        f"- image size: {manifest['image_size_px'][0]} x {manifest['image_size_px'][1]} px",
        f"- display HTML: {manifest['display']['html']}",
        "",
        "| frame | path | role | axis | pitch px | step | min | mean | max |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for frame in manifest["frames"]:
        lines.append(
            f"| {frame['index']} | {frame['path']} | {frame['frequency_role']} | {frame['axis']} | "
            f"{float(frame['pitch_px']):.3f} | {frame['phase_step']} | {frame['min_intensity']} | "
            f"{float(frame['mean_intensity']):.3f} | {frame['max_intensity']} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
