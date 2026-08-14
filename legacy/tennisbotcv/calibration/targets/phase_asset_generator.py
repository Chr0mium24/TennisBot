from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.models import utc_now_iso
from tennisbotcv.calibration.targets.phase_board import FullBoardRunConfig, render_board_phase_texture
from tennisbotcv.calibration.targets.phase_schema import (
    ACTIVE_PATTERNS,
    PhaseDisplaySpec,
    PhaseGeometrySpec,
    PhasePhysicalSizeSpec,
    PhaseTargetManifest,
    PhaseTargetSpec,
    frame_specs_for_target,
)


def generate_assets(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    run_config = FullBoardRunConfig(
        width=args.width,
        height=args.height,
        cols=args.cols,
        rows=args.rows,
        board_spacing_px=args.board_spacing,
        board_margin_px=args.board_margin,
        active_pattern=args.active_pattern,
        ring_pitch_px=args.ring_pitch,
        lowfreq_multiplier=args.lowfreq_multiplier,
        phase_steps=args.phase_steps,
        coarse_noise_px=0.0,
        seed=args.seed,
        residual_stride=1,
        residual_mode="intensity",
        phase_residual_weight=0.35,
        optimization_scales=(1.0,),
        fit_defocus_candidates_px=(),
        fit_imaging_candidates=(),
        observed_imaging_scenario="simple",
        grid_validation_patch_px=args.grid_validation_patch,
        grid_validation_max_image_rms_px=0.25,
    )
    texture_frames, centers, corners = render_board_phase_texture(run_config)
    frame_records = write_frames(
        frames_dir,
        texture_frames,
        frame_specs_for_target(args.active_pattern, args.phase_steps, args.ring_pitch, args.lowfreq_multiplier),
    )
    manifest = build_manifest(args, run_config, centers, corners, frame_records, texture_frames)
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_display_html(output_dir / "display.html", manifest)
    write_summary(output_dir / "summary.md", manifest)
    return manifest


def parse_args() -> argparse.Namespace:
    return parse_args_from(None)


def parse_args_from(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export active phase calibration target frames and display metadata."
    )
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/phase_target_assets")
    parser.add_argument("--width", type=int, default=640, help="Nominal camera/fullboard rehearsal width; stored as metadata.")
    parser.add_argument("--height", type=int, default=360, help="Nominal camera/fullboard rehearsal height; stored as metadata.")
    parser.add_argument("--cols", type=int, default=6)
    parser.add_argument("--rows", type=int, default=4)
    parser.add_argument("--board-spacing", type=float, default=70.0)
    parser.add_argument("--board-margin", type=float, default=58.0)
    parser.add_argument(
        "--active-pattern",
        choices=ACTIVE_PATTERNS,
        default="fringe_xy_multifrequency",
    )
    parser.add_argument("--ring-pitch", type=float, default=20.0)
    parser.add_argument("--lowfreq-multiplier", type=float, default=4.0)
    parser.add_argument("--phase-steps", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20260610)
    parser.add_argument("--grid-validation-patch", type=int, default=48)
    parser.add_argument("--screen-ppi", type=float, default=0.0)
    parser.add_argument("--frame-hold-ms", type=int, default=900)
    return parser.parse_args(argv)


def write_frames(
    frames_dir: Path,
    texture_frames: list[np.ndarray],
    frame_specs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if len(texture_frames) != len(frame_specs):
        raise ValueError(f"frame spec count {len(frame_specs)} != texture frame count {len(texture_frames)}")
    records = []
    for index, (frame, spec) in enumerate(zip(texture_frames, frame_specs)):
        filename = f"phase_{index:02d}.png"
        image = np.clip(np.round(frame * 255.0), 0, 255).astype(np.uint8)
        cv2.imwrite(str(frames_dir / filename), image)
        records.append(
            {
                "index": index,
                "path": f"frames/{filename}",
                "mean_intensity": float(np.mean(image)),
                "min_intensity": int(np.min(image)),
                "max_intensity": int(np.max(image)),
                **spec,
            }
        )
    return records


def build_manifest(
    args: argparse.Namespace,
    run_config: FullBoardRunConfig,
    centers: np.ndarray,
    corners: np.ndarray,
    frame_records: list[dict[str, Any]],
    texture_frames: list[np.ndarray],
) -> dict[str, Any]:
    texture_height, texture_width = texture_frames[0].shape[:2]
    physical_size = None
    if args.screen_ppi > 0.0:
        physical_size = PhasePhysicalSizeSpec(
            width_mm=float(texture_width / args.screen_ppi * 25.4),
            height_mm=float(texture_height / args.screen_ppi * 25.4),
            screen_ppi=float(args.screen_ppi),
        )
    manifest = PhaseTargetManifest(
        created_at=utc_now_iso(),
        status="ready",
        target=PhaseTargetSpec(
            active_pattern=run_config.active_pattern,
            cols=run_config.cols,
            rows=run_config.rows,
            control_points=int(len(centers)),
            texture_width_px=int(texture_width),
            texture_height_px=int(texture_height),
            board_spacing_px=float(run_config.board_spacing_px),
            board_margin_px=float(run_config.board_margin_px),
            ring_pitch_px=float(run_config.ring_pitch_px),
            high_ring_pitch_px=float(run_config.ring_pitch_px),
            low_frequency_multiplier=float(run_config.lowfreq_multiplier),
            low_ring_pitch_px=float(run_config.ring_pitch_px * run_config.lowfreq_multiplier),
            phase_steps=int(run_config.phase_steps),
            physical_size_from_ppi=physical_size,
        ),
        display=PhaseDisplaySpec(
            frame_hold_ms=int(args.frame_hold_ms),
            html="display.html",
            notes=[
                "Use fullscreen display with OS scaling disabled if possible.",
                "Disable browser/tool overlays before capture.",
                "Keep screen brightness and camera exposure fixed across all phase frames.",
            ],
        ),
        geometry=PhaseGeometrySpec(
            centers_px=centers.tolist(),
            corners_px=corners.tolist(),
        ),
        frames=frame_records,
        run_config=asdict(run_config),
    )
    return manifest.to_json_dict()


def write_display_html(path: Path, manifest: dict[str, Any]) -> None:
    frame_paths = [frame["path"] for frame in manifest["frames"]]
    hold_ms = int(manifest["display"]["frame_hold_ms"])
    html = f"""<!doctype html>
<html>
<head>
  <meta charset=\"utf-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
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
      image-rendering: auto;
      background: #000;
      display: block;
    }}
  </style>
</head>
<body>
  <img id=\"frame\" alt=\"\">
  <script>
    const frames = {json.dumps(frame_paths)};
    let index = 0;
    const holdMs = {hold_ms};
    const image = document.getElementById('frame');
    function show(next) {{
      index = (next + frames.length) % frames.length;
      image.src = frames[index] + '?t=' + index;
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
    physical = target.get("physical_size_from_ppi") or {}
    lines = [
        "# Phase Target Assets",
        "",
        f"- status: {manifest['status']}",
        f"- active pattern: {target['active_pattern']}",
        f"- grid: {target['cols']} x {target['rows']}",
        f"- frames: {len(manifest['frames'])}",
        f"- texture size: {target['texture_width_px']} x {target['texture_height_px']} px",
        f"- ring pitch: {target['ring_pitch_px']:.2f} px",
        f"- low-frequency pitch: {target.get('low_ring_pitch_px', target['ring_pitch_px']):.2f} px",
        f"- low-frequency multiplier: {target.get('low_frequency_multiplier', 1.0):.2f}",
        f"- board spacing: {target['board_spacing_px']:.2f} px",
        f"- display HTML: {manifest['display']['html']}",
    ]
    if physical:
        lines.extend(
            [
                f"- estimated physical width: {physical['width_mm']:.2f} mm",
                f"- estimated physical height: {physical['height_mm']:.2f} mm",
            ]
        )
    lines.extend(
        [
            "",
            "| frame | path | role | axis | pitch px | step | min | mean | max |",
            "|---:|---|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for frame in manifest["frames"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(frame["index"]),
                    frame["path"],
                    str(frame.get("frequency_role", "")),
                    str(frame.get("axis", "")),
                    f"{float(frame.get('pitch_px', target['ring_pitch_px'])):.2f}",
                    str(frame.get("phase_step", "")),
                    str(frame["min_intensity"]),
                    f"{frame['mean_intensity']:.2f}",
                    str(frame["max_intensity"]),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("Interpretation: these are display/export assets for active phase calibration capture; they are not calibration results.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
