#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any

import cv2
import numpy as np

from tennisbotcv.calibration.simulation import camera_matrix_from_fov, make_camera_profile


def main() -> int:
    return run_discocal_integration(parse_args())


def run_discocal_integration(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    image_dir = Path(args.image_dir).resolve()
    if not image_dir.exists():
        raise FileNotFoundError(f"image_dir does not exist: {image_dir}")

    mono_bin = resolve_mono_binary(args)
    config_path = output_dir / "discocal_mono.yaml"
    stdout_path = output_dir / "discocal_stdout.log"
    stderr_path = output_dir / "discocal_stderr.log"

    config_text = make_discocal_config(args, image_dir)
    config_path.write_text(config_text, encoding="utf-8")

    command = [str(mono_bin), str(config_path.resolve())]
    started = time.time()
    completed = subprocess.run(
        command,
        cwd=str(mono_bin.parent),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=args.timeout_sec,
        check=False,
    )
    elapsed = time.time() - started
    stdout_path.write_text(completed.stdout, encoding="utf-8")
    stderr_path.write_text(completed.stderr, encoding="utf-8")

    result_dir = image_dir / "calibration_results"
    intrinsic_path = result_dir / "intrinsic_parameters.yaml"
    intrinsic = parse_simple_yaml(intrinsic_path) if completed.returncode == 0 and intrinsic_path.exists() else {}
    truth = make_truth_intrinsics(args, intrinsic, image_dir)
    errors = compare_to_truth(intrinsic, truth) if truth is not None and intrinsic else {}
    status = "ready" if completed.returncode == 0 and intrinsic else "blocked"
    if completed.returncode != 0:
        reason = f"DiscoCal exited with code {completed.returncode}"
    elif not intrinsic:
        reason = f"missing intrinsic result: {intrinsic_path}"
    else:
        reason = None

    result = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "reason": reason,
        "command": command,
        "elapsed_sec": elapsed,
        "discocal": {
            "root": str(resolve_discocal_root(args).resolve()),
            "git_head": git_head(resolve_discocal_root(args)),
            "mono_binary": str(mono_bin),
            "license_note": "External DiscoCal code is CC BY-NC-SA 4.0 and patent-protected; this repo only records a runner/config.",
        },
        "input": {
            "image_dir": str(image_dir),
            "cols": args.cols,
            "rows": args.rows,
            "spacing_m": args.spacing,
            "radius_m": args.radius,
            "asymmetric": args.asymmetric,
            "n_d": args.n_d,
        },
        "artifacts": {
            "config": str(config_path),
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
            "result_dir": str(result_dir),
            "intrinsic": str(intrinsic_path),
            "result_files": list_result_files(result_dir),
        },
        "intrinsic": intrinsic,
        "truth": truth,
        "errors": errors,
    }
    (output_dir / "discocal_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_summary(output_dir / "summary.md", result)

    print(f"status={status} saved={output_dir}")
    if reason:
        print(f"reason={reason}")
    return 0 if status == "ready" else 2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run an external DiscoCal mono calibration binary on rehearsal circle-grid images."
    )
    parser.add_argument("--image-dir", required=True, help="Directory containing circle-grid images.")
    parser.add_argument("--output", default="runs/calibration_precision_rehearsal/discocal_repro")
    parser.add_argument("--discocal-root", default=os.environ.get("DISCOCAL_ROOT", "/tmp/discocal"))
    parser.add_argument("--mono-bin", default=None, help="Optional explicit path to DiscoCal mono.out or run_mono.")
    parser.add_argument("--cols", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--spacing", type=float, default=0.042)
    parser.add_argument("--radius", type=float, default=0.012)
    parser.add_argument("--n-d", type=int, default=2)
    parser.add_argument("--asymmetric", action="store_true")
    parser.add_argument("--detection-mode", default="")
    parser.add_argument("--visualize", action="store_true")
    parser.add_argument("--evaluation", action="store_true")
    parser.add_argument("--save-pose", action="store_true")
    parser.add_argument("--save-rpe", action="store_true")
    parser.add_argument("--timeout-sec", type=float, default=900.0)
    parser.add_argument("--truth-profile", choices=["none", "wide", "tele"], default="none")
    parser.add_argument("--truth-width", type=int, default=0)
    parser.add_argument("--truth-height", type=int, default=0)
    return parser.parse_args()


def resolve_discocal_root(args: argparse.Namespace) -> Path:
    return Path(args.discocal_root).expanduser()


def resolve_mono_binary(args: argparse.Namespace) -> Path:
    if args.mono_bin:
        candidates = [Path(args.mono_bin).expanduser()]
    else:
        root = resolve_discocal_root(args)
        candidates = [
            root / "build" / "mono.out",
            root / "mono.out",
            root / "run_mono",
        ]
    for candidate in candidates:
        if candidate.exists() and os.access(candidate, os.X_OK):
            return candidate.resolve()
    joined = ", ".join(str(candidate) for candidate in candidates)
    raise FileNotFoundError(f"No executable DiscoCal mono binary found. Checked: {joined}")


def make_discocal_config(args: argparse.Namespace, image_dir: Path) -> str:
    return "\n".join(
        [
            "camera:",
            f'  img_dir: "{image_dir}"',
            f"  n_d: {args.n_d}",
            '  type: "circle"',
            f"  n_x: {args.cols}",
            f"  n_y: {args.rows}",
            f"  asymmetric: {str(args.asymmetric).lower()}",
            f'  detection_mode: "{args.detection_mode}"',
            f"  radius: {args.radius:.12g}",
            f"  distance: {args.spacing:.12g}",
            "options:",
            f"  visualize: {str(args.visualize).lower()}",
            f"  evaluation: {str(args.evaluation).lower()}",
            f"  save_pose: {str(args.save_pose).lower()}",
            f"  save_rpe: {str(args.save_rpe).lower()}",
            "",
        ]
    )


def parse_simple_yaml(path: Path) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = parse_scalar(value.strip())
    return values


def parse_scalar(value: str) -> Any:
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    lowered = value.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    try:
        if any(char in value for char in [".", "e", "E"]):
            return float(value)
        return int(value)
    except ValueError:
        return value


def make_truth_intrinsics(args: argparse.Namespace, intrinsic: dict[str, Any], image_dir: Path) -> dict[str, Any] | None:
    if args.truth_profile == "none":
        return None
    width = int(intrinsic.get("width") or args.truth_width)
    height = int(intrinsic.get("height") or args.truth_height)
    if width <= 0 or height <= 0:
        width, height = infer_image_size(image_dir)
    if width <= 0 or height <= 0:
        raise ValueError("--truth-width/--truth-height are required when DiscoCal output has no image size.")
    profile = make_camera_profile(args.truth_profile, width, height)
    camera_matrix = camera_matrix_from_fov(profile)
    return {
        "profile": args.truth_profile,
        "width": width,
        "height": height,
        "fx": float(camera_matrix[0, 0]),
        "fy": float(camera_matrix[1, 1]),
        "cx": float(camera_matrix[0, 2]),
        "cy": float(camera_matrix[1, 2]),
        "camera_matrix": camera_matrix.tolist(),
        "dist_coeffs": list(profile.dist_coeffs),
    }


def infer_image_size(image_dir: Path) -> tuple[int, int]:
    suffixes = {".bmp", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}
    for path in sorted(image_dir.iterdir()):
        if path.suffix.lower() not in suffixes:
            continue
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            continue
        return int(image.shape[1]), int(image.shape[0])
    return 0, 0


def compare_to_truth(intrinsic: dict[str, Any], truth: dict[str, Any]) -> dict[str, float]:
    errors: dict[str, float] = {}
    for key in ["fx", "fy", "cx", "cy"]:
        if key not in intrinsic or key not in truth:
            continue
        measured = float(intrinsic[key])
        expected = float(truth[key])
        errors[f"{key}_error_px"] = measured - expected
        if key in {"fx", "fy"} and expected != 0.0:
            errors[f"{key}_rel_error"] = (measured - expected) / expected
    if "reprojection_error" in intrinsic:
        errors["reprojection_error_px"] = float(intrinsic["reprojection_error"])
    return errors


def git_head(root: Path) -> str | None:
    if not (root / ".git").exists():
        return None
    completed = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def list_result_files(result_dir: Path) -> list[str]:
    if not result_dir.exists():
        return []
    return [str(path) for path in sorted(result_dir.iterdir()) if path.is_file()]


def write_summary(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# DiscoCal Reproduction",
        "",
        f"- status: {result['status']}",
        f"- image_dir: {result['input']['image_dir']}",
        f"- mono_binary: {result['discocal']['mono_binary']}",
        f"- git_head: {result['discocal']['git_head']}",
        f"- elapsed_sec: {result['elapsed_sec']:.3f}",
    ]
    if result["reason"]:
        lines.append(f"- reason: {result['reason']}")
    intrinsic = result["intrinsic"]
    if intrinsic:
        lines.extend(
            [
                "",
                "| metric | value |",
                "|---|---:|",
            ]
        )
        for key in ["fx", "fy", "cx", "cy", "skew", "d1", "d2", "d3", "d4", "reprojection_error"]:
            if key in intrinsic:
                lines.append(f"| {key} | {format_number(intrinsic[key])} |")
    errors = result["errors"]
    if errors:
        lines.extend(["", "| truth comparison | value |", "|---|---:|"])
        for key, value in errors.items():
            if key.endswith("_rel_error"):
                lines.append(f"| {key} | {100.0 * value:.6f}% |")
            else:
                lines.append(f"| {key} | {value:.9f} |")
    lines.extend(
        [
            "",
            "Note: DiscoCal is kept as an external dependency because its official code is CC BY-NC-SA 4.0 and patent-protected.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def format_number(value: Any) -> str:
    if isinstance(value, float):
        if not np.isfinite(value):
            return str(value)
        return f"{value:.12g}"
    return str(value)


if __name__ == "__main__":
    raise SystemExit(main())
