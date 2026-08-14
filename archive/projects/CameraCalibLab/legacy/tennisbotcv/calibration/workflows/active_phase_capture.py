from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from tennisbotcv.calibration.models import json_ready, utc_now_iso


DEFAULT_SESSION_ROOT = "captures/phase_sessions"
DEFAULT_MANIFEST = "runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json"
DEFAULT_MIN_CENTER_SPAN_X = 0.12
DEFAULT_MIN_CENTER_SPAN_Y = 0.10
DEFAULT_MIN_AREA_RANGE_RATIO = 1.15


@dataclass(frozen=True)
class PhaseSessionPlanConfig:
    manifest: str = DEFAULT_MANIFEST
    views: int = 12


@dataclass(frozen=True)
class PhaseSessionPlanReport:
    created_at: str
    session_dir: str
    manifest: str
    target: dict[str, Any]
    left_root: str
    right_root: str
    views: list[dict[str, Any]]
    coverage_guidance: dict[str, Any]
    commands: dict[str, str]
    checklist: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


VIEW_TEMPLATES = [
    {
        "name": "view001",
        "pose": "center_near",
        "instruction": "center target, nearer distance, mild pitch down",
        "target_center_norm": [0.50, 0.50],
        "target_area_fraction": 0.22,
        "coverage_role": "large-scale center anchor",
    },
    {
        "name": "view002",
        "pose": "center_far",
        "instruction": "center target, farther distance, mild pitch up",
        "target_center_norm": [0.50, 0.50],
        "target_area_fraction": 0.10,
        "coverage_role": "small-scale center anchor",
    },
    {
        "name": "view003",
        "pose": "left_high",
        "instruction": "target toward image left and upper third",
        "target_center_norm": [0.30, 0.28],
        "target_area_fraction": 0.15,
        "coverage_role": "left/top center coverage",
    },
    {
        "name": "view004",
        "pose": "right_low",
        "instruction": "target toward image right and lower third",
        "target_center_norm": [0.70, 0.72],
        "target_area_fraction": 0.15,
        "coverage_role": "right/bottom center coverage",
    },
    {
        "name": "view005",
        "pose": "left_low",
        "instruction": "target toward image left and lower third",
        "target_center_norm": [0.30, 0.72],
        "target_area_fraction": 0.16,
        "coverage_role": "left/bottom center coverage",
    },
    {
        "name": "view006",
        "pose": "right_high",
        "instruction": "target toward image right and upper third",
        "target_center_norm": [0.70, 0.28],
        "target_area_fraction": 0.16,
        "coverage_role": "right/top center coverage",
    },
    {
        "name": "view007",
        "pose": "wide_tilt_left",
        "instruction": "larger yaw/perspective, target still fully visible",
        "target_center_norm": [0.42, 0.48],
        "target_area_fraction": 0.18,
        "coverage_role": "left yaw/perspective coverage",
    },
    {
        "name": "view008",
        "pose": "wide_tilt_right",
        "instruction": "opposite yaw/perspective, target still fully visible",
        "target_center_norm": [0.58, 0.52],
        "target_area_fraction": 0.18,
        "coverage_role": "right yaw/perspective coverage",
    },
    {
        "name": "view009",
        "pose": "top_edge",
        "instruction": "target near top edge without clipping",
        "target_center_norm": [0.50, 0.22],
        "target_area_fraction": 0.14,
        "coverage_role": "top-edge coverage",
    },
    {
        "name": "view010",
        "pose": "bottom_edge",
        "instruction": "target near bottom edge without clipping",
        "target_center_norm": [0.50, 0.78],
        "target_area_fraction": 0.14,
        "coverage_role": "bottom-edge coverage",
    },
    {
        "name": "view011",
        "pose": "small_scale",
        "instruction": "smaller target scale for distance variation",
        "target_center_norm": [0.38, 0.50],
        "target_area_fraction": 0.08,
        "coverage_role": "minimum target area anchor",
    },
    {
        "name": "view012",
        "pose": "large_scale",
        "instruction": "larger target scale without clipping or blur",
        "target_center_norm": [0.62, 0.50],
        "target_area_fraction": 0.24,
        "coverage_role": "maximum target area anchor",
    },
]


def resolve_session_dir(output: str = "", session_root: str = DEFAULT_SESSION_ROOT, session_name: str = "") -> Path:
    if output:
        return Path(output)
    resolved_session_name = session_name or "phase_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    return Path(session_root) / resolved_session_name


def build_session_plan(config: PhaseSessionPlanConfig, session_dir: Path) -> dict[str, Any]:
    manifest_info = read_manifest_info(Path(config.manifest))
    views = view_plan(max(1, int(config.views)), manifest_info)
    left_root = session_dir / "left"
    right_root = session_dir / "right"
    commands = route_commands(
        manifest=config.manifest,
        session_dir=session_dir,
    )
    return PhaseSessionPlanReport(
        created_at=utc_now_iso(),
        session_dir=str(session_dir),
        manifest=config.manifest,
        target=manifest_info,
        left_root=str(left_root),
        right_root=str(right_root),
        views=views,
        coverage_guidance=coverage_guidance(views),
        commands=commands,
        checklist=checklist(),
    ).to_json_dict()


def read_manifest_info(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "manifest_exists": False,
            "frame_files": [],
            "expected_files": "phase_00.png ... phase_XX.png",
            "frame_count": None,
            "active_pattern": None,
            "display_html": None,
            "physical_size_mm": None,
            "warning": f"manifest not found: {path}",
        }
    manifest = json.loads(path.read_text(encoding="utf-8"))
    frame_files = [Path(str(frame.get("path", ""))).name for frame in manifest.get("frames", [])]
    target = manifest.get("target", {})
    physical = target.get("physical_size_from_ppi", {})
    physical_size = None
    if physical.get("width_mm") is not None and physical.get("height_mm") is not None:
        physical_size = {
            "width_mm": float(physical["width_mm"]),
            "height_mm": float(physical["height_mm"]),
            "screen_ppi": physical.get("screen_ppi"),
        }
    return {
        "manifest_exists": True,
        "frame_files": frame_files,
        "expected_files": expected_files_text(frame_files),
        "frame_count": len(frame_files),
        "active_pattern": target.get("active_pattern"),
        "control_points": target.get("control_points"),
        "texture_size_px": [target.get("texture_width_px"), target.get("texture_height_px")],
        "display_html": manifest.get("display", {}).get("html"),
        "frame_hold_ms": manifest.get("display", {}).get("frame_hold_ms"),
        "physical_size_mm": physical_size,
    }


def expected_files_text(frame_files: list[str]) -> str:
    if not frame_files:
        return "no frame files listed in manifest"
    if len(frame_files) <= 6:
        return ", ".join(frame_files)
    return ", ".join(frame_files[:3]) + " ... " + ", ".join(frame_files[-2:])


def view_plan(count: int, manifest_info: dict[str, Any]) -> list[dict[str, Any]]:
    views = []
    for index in range(count):
        template = VIEW_TEMPLATES[index % len(VIEW_TEMPLATES)]
        name = str(template["name"])
        pose = str(template["pose"])
        instruction = str(template["instruction"])
        if index >= len(VIEW_TEMPLATES):
            name = f"view{index + 1:03d}"
            pose = f"repeat_varied_{index + 1:03d}"
            instruction = "repeat a varied position, changing target center, scale, and tilt from prior views"
        target_center = [float(value) for value in template["target_center_norm"]]
        target_area = float(template["target_area_fraction"])
        views.append(
            {
                "name": name,
                "pose": pose,
                "instruction": instruction,
                "coverage_role": template["coverage_role"],
                "target_center_norm": target_center,
                "target_area_fraction": target_area,
                "target_tolerance": {
                    "center_norm": 0.08,
                    "area_fraction": 0.05,
                    "note": "Approximate operator target; keep the full active target visible and sharp.",
                },
                "left_dir": f"left/{name}",
                "right_dir": f"right/{name}",
                "expected_files": manifest_info["expected_files"],
                "expected_frame_count": manifest_info["frame_count"],
            }
        )
    return views


def coverage_guidance(views: list[dict[str, Any]]) -> dict[str, Any]:
    centers = [view["target_center_norm"] for view in views]
    areas = [float(view["target_area_fraction"]) for view in views]
    center_span = [
        max(center[0] for center in centers) - min(center[0] for center in centers),
        max(center[1] for center in centers) - min(center[1] for center in centers),
    ]
    area_range_ratio = max(areas) / min(areas) if areas and min(areas) > 0 else None
    return {
        "meaning": "center_norm uses image coordinates normalized to [0, 1]; area_fraction is target quadrilateral area divided by image area.",
        "planned_center_span_norm": center_span,
        "planned_area_range_ratio": area_range_ratio,
        "preflight_min_center_span_x": DEFAULT_MIN_CENTER_SPAN_X,
        "preflight_min_center_span_y": DEFAULT_MIN_CENTER_SPAN_Y,
        "preflight_min_area_range_ratio": DEFAULT_MIN_AREA_RANGE_RATIO,
        "operator_goal": "Make real image_corners roughly match the per-view targets before expecting preflight coverage to pass.",
    }


def route_commands(manifest: str, session_dir: Path) -> dict[str, str]:
    common = (
        "uv run python scripts/calibration/calibration_cli.py route run "
        f"--session-dir {quote(str(session_dir))} --manifest {quote(manifest)}"
    )
    return {
        "preflight": common + " --preflight-only",
        "full_route": common,
        "dry_run": common + " --dry-run",
    }


def checklist() -> list[str]:
    return [
        "Use the same phase target manifest/display for every view.",
        "Name captured files exactly as the manifest frame files, or at least keep lexicographic order identical.",
        "Fix focus, exposure, gain, white balance, screen brightness, and browser zoom before capture.",
        "Capture left and right cameras for the same view name before moving the target if possible.",
        "Keep the whole active target visible; avoid clipping, glare, severe moire, and motion blur.",
        "Match the per-view target center/area hints; they are chosen to satisfy the route preflight coverage gate.",
        "Vary center position, distance/scale, and perspective tilt across views.",
        "After capture, run the preflight command; it audits frame presence before building batches.",
        "Inspect every generated corner_overlay.png before running the full route.",
    ]


def write_session(session_dir: Path, report: dict[str, Any]) -> None:
    session_dir.mkdir(parents=True, exist_ok=True)
    for view in report["views"]:
        (session_dir / view["left_dir"]).mkdir(parents=True, exist_ok=True)
        (session_dir / view["right_dir"]).mkdir(parents=True, exist_ok=True)
        write_view_readme(session_dir / view["left_dir"] / "README.md", "left", view)
        write_view_readme(session_dir / view["right_dir"] / "README.md", "right", view)
    (session_dir / "capture_plan.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_summary(session_dir / "README.md", report)
    write_commands(session_dir / "commands.sh", report["commands"])


def write_view_readme(path: Path, camera: str, view: dict[str, Any]) -> None:
    lines = [
        f"# {camera} {view['name']}",
        "",
        f"- pose: {view['pose']}",
        f"- instruction: {view['instruction']}",
        f"- coverage role: {view['coverage_role']}",
        f"- target center norm: {format_pair(view['target_center_norm'])}",
        f"- target area fraction: {view['target_area_fraction']:.2f}",
        f"- tolerance: center +/-{view['target_tolerance']['center_norm']:.2f}, area +/-{view['target_tolerance']['area_fraction']:.2f}",
        f"- expected files: {view['expected_files']}",
        f"- expected frame count: {view['expected_frame_count']}",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Session",
        "",
        f"- manifest: {report['manifest']}",
        f"- active pattern: {report['target'].get('active_pattern')}",
        f"- frame count: {report['target'].get('frame_count')}",
        f"- expected files: {report['target'].get('expected_files')}",
        f"- display html: {report['target'].get('display_html')}",
        f"- physical size: {format_physical_size(report['target'].get('physical_size_mm'))}",
        f"- left root: {report['left_root']}",
        f"- right root: {report['right_root']}",
        f"- views: {len(report['views'])}",
        f"- planned center span: {format_pair(report['coverage_guidance']['planned_center_span_norm'])}",
        f"- planned area range ratio: {report['coverage_guidance']['planned_area_range_ratio']:.2f}",
        "",
        "## Checklist",
        "",
    ]
    lines.extend(f"- {item}" for item in report["checklist"])
    lines.extend(
        [
            "",
            "## Commands",
            "",
            "```bash",
            report["commands"]["preflight"],
            report["commands"]["full_route"],
            "```",
            "",
            "## Coverage Targets",
            "",
            "center_norm is the approximate target center in the captured image: 0 means left/top and 1 means right/bottom.",
            "area_fraction is the approximate visible target area divided by the image area.",
            "",
            "| metric | planned | preflight minimum |",
            "|---|---:|---:|",
            f"| center x span | {report['coverage_guidance']['planned_center_span_norm'][0]:.2f} | {report['coverage_guidance']['preflight_min_center_span_x']:.2f} |",
            f"| center y span | {report['coverage_guidance']['planned_center_span_norm'][1]:.2f} | {report['coverage_guidance']['preflight_min_center_span_y']:.2f} |",
            f"| area range ratio | {report['coverage_guidance']['planned_area_range_ratio']:.2f} | {report['coverage_guidance']['preflight_min_area_range_ratio']:.2f} |",
            "",
            "## Target Frames",
            "",
        ]
    )
    for file_name in report["target"].get("frame_files", []):
        lines.append(f"- {file_name}")
    lines.extend(
        [
            "",
            "## View Plan",
            "",
            "| view | pose | target center | area frac | role | instruction |",
            "|---|---|---:|---:|---|---|",
        ]
    )
    for view in report["views"]:
        lines.append(
            f"| {view['name']} | {view['pose']} | {format_pair(view['target_center_norm'])} | "
            f"{view['target_area_fraction']:.2f} | {view['coverage_role']} | {view['instruction']} |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def format_pair(values: list[float]) -> str:
    return f"({values[0]:.2f}, {values[1]:.2f})"


def format_physical_size(value: dict[str, Any] | None) -> str:
    if not value:
        return "unknown"
    ppi = value.get("screen_ppi")
    suffix = f" at {ppi} PPI" if ppi is not None else ""
    return f"{value['width_mm']:.2f} x {value['height_mm']:.2f} mm{suffix}"


def write_commands(path: Path, commands: dict[str, str]) -> None:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        "# Run after phase frames have been captured into left/right view folders.",
        commands["dry_run"],
        commands["preflight"],
        commands["full_route"],
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    path.chmod(0o755)


def quote(value: str) -> str:
    if not value:
        return "''"
    safe = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:-")
    if all(character in safe for character in value):
        return value
    return "'" + value.replace("'", "'\"'\"'") + "'"
