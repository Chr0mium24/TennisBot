from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from tennisbotcv.calibration.models import utc_now_iso


FULLBOARD_COLUMNS = [
    "experiment",
    "active_pattern",
    "pitch_px",
    "frame_policy",
    "residual_rms_before",
    "residual_rms_after",
    "center_rms_px",
    "center_p95_px",
    "center_max_px",
    "corner_rms_px",
    "grid_gate",
    "grid_image_rms_px",
]

PHASE_COLUMNS = [
    "defocus_px",
    "method",
    "center_rms_px",
    "center_p95_px",
    "center_max_px",
    "failure_rate",
]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Regenerate the calibration RMS summary from result JSON files.")
    parser.add_argument("--runs-root", default="runs/calibration_precision_rehearsal")
    parser.add_argument("--output", default="experiments/calibration_precision_rehearsal/RMS_EXPERIMENT_SUMMARY.md")
    parser.add_argument("--json-output", default="")
    return parser.parse_args(argv)


def generate_rms_summary(args: argparse.Namespace) -> int:
    runs_root = Path(args.runs_root)
    report = build_rms_summary(runs_root)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_markdown(report), encoding="utf-8")
    if args.json_output:
        json_output = Path(args.json_output)
        json_output.parent.mkdir(parents=True, exist_ok=True)
        json_output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"saved={output}")
    if args.json_output:
        print(f"saved_json={args.json_output}")
    print(f"sections={len(report['sections'])} missing={len(report['missing_sources'])}")
    return 0


def build_rms_summary(runs_root: Path) -> dict[str, Any]:
    sections = [
        fullboard_section(
            title="Full-Board Homography Residual Compare",
            source="current_fullboard_homography_compare/*/result.json",
            paths=sorted((runs_root / "current_fullboard_homography_compare").glob("*/result.json")),
            experiment_from_path=True,
        ),
        fullboard_section(
            title="Full-Board Active Pattern Compare",
            source="current_fullboard_pattern_compare/*/result.json",
            paths=sorted((runs_root / "current_fullboard_pattern_compare").glob("*/result.json")),
            experiment_from_path=True,
        ),
        phase_methods_section(
            title="Local ROI Phase Methods, Small Initialization Error",
            source="current_phase_method_compare/result.json",
            path=runs_root / "current_phase_method_compare" / "result.json",
            methods=[
                "phase_circular_grating",
                "phase_concentric_lowfreq",
                "phase_concentric_multifrequency",
                "phase_fringe_xy",
                "phase_photometric_grating",
                "phase_photometric_fringe_xy",
            ],
        ),
        phase_methods_section(
            title="Local ROI Multi-Frequency Fringe, Large Initialization Error",
            source="current_phase_fringe_multifrequency_compare_x4/result.json",
            path=runs_root / "current_phase_fringe_multifrequency_compare_x4" / "result.json",
            methods=[
                "phase_fringe_xy",
                "phase_fringe_xy_lowfreq",
                "phase_fringe_xy_multifrequency",
                "phase_photometric_fringe_xy",
                "phase_photometric_fringe_xy_multifrequency",
            ],
        ),
        fullboard_section(
            title="Full-Board Multi-Frequency Fringe",
            source="current_fullboard_multifrequency_fringe/result.json",
            paths=[runs_root / "current_fullboard_multifrequency_fringe" / "result.json"],
            experiment_from_path=False,
        ),
        fullboard_section(
            title="Full-Board Screen Refraction Sensitivity",
            source="current_fullboard_*screen_refraction_*/result.json",
            paths=sorted(runs_root.glob("current_fullboard_fringe_screen_refraction_*/result.json"))
            + sorted(runs_root.glob("current_fullboard_multifrequency_screen_refraction_*/result.json")),
            experiment_from_path=False,
            include_screen_refraction=True,
        ),
        target_asset_section(
            title="Multi-Frequency Target Asset Self-Test",
            source="example_multifrequency_fringe_xy_board_validation/result.json",
            path=runs_root / "example_multifrequency_fringe_xy_board_validation" / "result.json",
        ),
    ]
    missing = [item for section in sections for item in section.get("missing_sources", [])]
    return {
        "created_at": utc_now_iso(),
        "runs_root": str(runs_root),
        "sections": sections,
        "missing_sources": missing,
        "takeaways": build_takeaways(sections),
    }


def fullboard_section(
    *,
    title: str,
    source: str,
    paths: list[Path],
    experiment_from_path: bool,
    include_screen_refraction: bool = False,
) -> dict[str, Any]:
    rows = []
    missing = []
    for path in paths:
        payload = load_json(path)
        if payload is None:
            missing.append(str(path))
            continue
        row = fullboard_row(path, payload, experiment_from_path)
        if include_screen_refraction:
            observed = payload.get("observed_imaging", {})
            row["screen_refraction_scenario"] = observed.get("name", path.parent.name)
            row["screen_refraction_px"] = observed.get("screen_refraction_px", 0.0)
        rows.append(row)
    if not paths:
        missing.append(source)
    return {
        "kind": "fullboard",
        "title": title,
        "source": source,
        "columns": (
            [
                "active_pattern",
                "screen_refraction_scenario",
                "screen_refraction_px",
                "frame_policy",
                "residual_rms_after",
                "center_rms_px",
                "center_p95_px",
                "center_max_px",
                "corner_rms_px",
                "grid_gate",
                "grid_image_rms_px",
            ]
            if include_screen_refraction
            else FULLBOARD_COLUMNS
        ),
        "rows": rows,
        "missing_sources": missing,
    }


def fullboard_row(path: Path, payload: dict[str, Any], experiment_from_path: bool) -> dict[str, Any]:
    run_config = payload.get("run_config", {})
    optimization = payload.get("optimization", {})
    summary = payload.get("methods", {}).get("fullboard_photometric", {})
    grid = optimization.get("grid_validation", {}).get("fullboard_photometric", {})
    gate = optimization.get("grid_consistency_gate", {})
    frame_policy = optimization.get("frame_policy", {}).get("photometric_residual_frames", "all_frames")
    return {
        "experiment": path.parent.name if experiment_from_path else run_config.get("active_pattern", path.parent.name),
        "active_pattern": run_config.get("active_pattern", ""),
        "pitch_px": run_config.get("high_ring_pitch_px") or run_config.get("ring_pitch_px"),
        "frame_policy": frame_policy,
        "residual_rms_before": optimization.get("initial_residual_rms"),
        "residual_rms_after": optimization.get("final_residual_rms"),
        "center_rms_px": summary.get("center_rms_px"),
        "center_p95_px": summary.get("center_p95_px"),
        "center_max_px": summary.get("center_max_px"),
        "corner_rms_px": summary.get("corner_rms_px"),
        "grid_gate": "pass" if gate.get("accepted") else "fail",
        "grid_image_rms_px": grid.get("image_rms_px"),
        "path": str(path),
    }


def phase_methods_section(*, title: str, source: str, path: Path, methods: list[str]) -> dict[str, Any]:
    payload = load_json(path)
    rows = []
    missing = []
    if payload is None:
        missing.append(str(path))
    else:
        for condition in payload.get("conditions", []):
            defocus = condition.get("condition", {}).get("defocus_radius_px")
            for method in methods:
                metrics = condition.get("methods", {}).get(method)
                if metrics is None:
                    continue
                rows.append(
                    {
                        "defocus_px": defocus,
                        "method": method,
                        "center_rms_px": metrics.get("center_rms_px"),
                        "center_p95_px": metrics.get("center_p95_px"),
                        "center_max_px": metrics.get("center_max_px"),
                        "failure_rate": metrics.get("failure_rate"),
                    }
                )
    return {
        "kind": "phase_methods",
        "title": title,
        "source": source,
        "columns": PHASE_COLUMNS,
        "rows": rows,
        "missing_sources": missing,
    }


def target_asset_section(*, title: str, source: str, path: Path) -> dict[str, Any]:
    payload = load_json(path)
    missing = [] if payload is not None else [str(path)]
    rows = []
    if payload is not None:
        target = payload.get("target", {})
        decode = payload.get("decode", {})
        rows.append(
            {
                "active_pattern": target.get("active_pattern"),
                "phase_steps": target.get("phase_steps"),
                "high_pitch_px": target.get("high_ring_pitch_px") or target.get("ring_pitch_px"),
                "low_multiplier": target.get("low_frequency_multiplier"),
                "frames": expected_frame_count(target, payload),
                "decode_method": decode.get("method"),
                "decode_rms_px": decode.get("center_rms_px"),
                "decode_p95_px": decode.get("center_p95_px"),
                "accepted": payload.get("accepted"),
            }
        )
    return {
        "kind": "target_asset",
        "title": title,
        "source": source,
        "columns": [
            "active_pattern",
            "phase_steps",
            "high_pitch_px",
            "low_multiplier",
            "frames",
            "decode_method",
            "decode_rms_px",
            "decode_p95_px",
            "accepted",
        ],
        "rows": rows,
        "missing_sources": missing,
    }


def build_takeaways(sections: list[dict[str, Any]]) -> list[str]:
    takeaways = []
    local = find_section(sections, "Local ROI Phase Methods, Small Initialization Error")
    if local:
        best = min_numeric([row for row in local["rows"] if row.get("defocus_px") == 5.0], "center_rms_px")
        if best:
            takeaways.append(
                f"Best strong-defocus local ROI method: `{best['method']}` at {fmt(best['center_rms_px'])} px RMS."
            )
    multi = find_section(sections, "Local ROI Multi-Frequency Fringe, Large Initialization Error")
    if multi:
        best = min_numeric([row for row in multi["rows"] if row.get("defocus_px") == 5.0], "center_rms_px")
        if best:
            takeaways.append(
                f"Best large-jitter strong-defocus method: `{best['method']}` at {fmt(best['center_rms_px'])} px RMS."
            )
    pattern = find_section(sections, "Full-Board Active Pattern Compare")
    if pattern:
        best = min_numeric(pattern["rows"], "center_rms_px")
        if best:
            takeaways.append(
                f"Best full-board active-pattern row: `{best['experiment']}` at {fmt(best['center_rms_px'])} px center RMS."
            )
    refraction = find_section(sections, "Full-Board Screen Refraction Sensitivity")
    if refraction:
        simple_rows = [row for row in refraction["rows"] if row.get("screen_refraction_scenario") == "simple"]
        strong_rows = [row for row in refraction["rows"] if row.get("screen_refraction_scenario") == "screen_refraction_strong"]
        simple = min_numeric(simple_rows, "center_rms_px")
        strong = min_numeric(strong_rows, "center_rms_px")
        if simple and strong:
            takeaways.append(
                "Screen-refraction surrogate remains a geometry bottleneck: "
                f"best simple {fmt(simple['center_rms_px'])} px vs strong {fmt(strong['center_rms_px'])} px center RMS."
            )
    return takeaways


def expected_frame_count(target: dict[str, Any], payload: dict[str, Any]) -> int:
    phase_steps = int(target.get("phase_steps") or 0)
    active_pattern = str(target.get("active_pattern", ""))
    if active_pattern == "fringe_xy_multifrequency" and phase_steps > 0:
        return phase_steps * 4
    if active_pattern in {"fringe_xy", "circular"} and phase_steps > 0:
        return phase_steps * 2
    return len(payload.get("frame_checks", []))


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Calibration Precision RMS Experiment Summary",
        "",
        f"Generated from `{report['runs_root']}` on {report['created_at']}.",
        "",
        "Units are pixels unless noted. `p95` is the 95th percentile error.",
        "",
        "## Current Takeaways",
        "",
    ]
    if report["takeaways"]:
        lines.extend(f"- {item}" for item in report["takeaways"])
    else:
        lines.append("- No complete RMS sections were found.")
    if report["missing_sources"]:
        lines.extend(["", "## Missing Sources", ""])
        lines.extend(f"- `{item}`" for item in report["missing_sources"])
    for index, section in enumerate(report["sections"], 1):
        lines.extend(["", f"## {index}. {section['title']}", "", f"Source: `{section['source']}`", ""])
        if not section["rows"]:
            lines.append("_No rows found._")
            continue
        lines.extend(markdown_table(section["columns"], section["rows"]))
    lines.extend(
        [
            "",
            "## Route Implication",
            "",
            "Use this regenerated summary as a numerical index, then make route decisions with scorecard/readiness gates. "
            "Do not choose a method by one RMS column alone; check p95/max tails, grid consistency, and held-out validation.",
            "",
        ]
    )
    return "\n".join(lines)


def markdown_table(columns: list[str], rows: list[dict[str, Any]]) -> list[str]:
    labels = [column.replace("_", " ") for column in columns]
    lines = [
        "| " + " | ".join(labels) + " |",
        "| " + " | ".join("---:" if numeric_column(column, rows) else "---" for column in columns) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(format_cell(row.get(column)) for column in columns) + " |")
    return lines


def numeric_column(column: str, rows: list[dict[str, Any]]) -> bool:
    return any(isinstance(row.get(column), (int, float)) and not isinstance(row.get(column), bool) for row in rows)


def format_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return fmt(value)
    return str(value)


def fmt(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def find_section(sections: list[dict[str, Any]], title: str) -> dict[str, Any] | None:
    return next((section for section in sections if section.get("title") == title), None)


def min_numeric(rows: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    candidates = [row for row in rows if isinstance(row.get(key), (int, float))]
    if not candidates:
        return None
    return min(candidates, key=lambda row: float(row[key]))


def main(argv: list[str] | None = None) -> int:
    return generate_rms_summary(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
