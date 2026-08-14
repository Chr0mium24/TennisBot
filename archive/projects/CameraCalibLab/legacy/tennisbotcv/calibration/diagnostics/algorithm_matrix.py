from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from tennisbotcv.calibration.diagnostics import scorecard as scorecard_module


METRIC_PRIORITY = (
    "cross_validation_reprojection_rms_px",
    "validation_reprojection_rms_px",
    "calib_rms_px",
    "center_rms_px",
    "grid_image_rms_px",
)


def load_or_build_scorecard(
    scorecard_path: Path,
    runs_root: Path,
    required_source_roots: list[Path] | None = None,
) -> dict[str, Any]:
    if scorecard_path.exists():
        return json.loads(scorecard_path.read_text(encoding="utf-8"))
    return scorecard_module.build_scorecard(runs_root, required_source_roots=required_source_roots)


def build_algorithm_matrix(scorecard: dict[str, Any]) -> dict[str, Any]:
    rows = list(scorecard.get("rows", []))
    matrix = [
        psf_isp_lane(rows),
        local_global_photometric_lane(rows),
        active_pattern_lane(rows),
        phase_photometric_fusion_lane(rows),
    ]
    gaps = [
        {"route_item": item["route_item"], "gap": gap}
        for item in matrix
        for gap in item.get("gaps", [])
    ]
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready" if not gaps else "partial",
        "scorecard_created_at": scorecard.get("created_at"),
        "scorecard_rows": len(rows),
        "matrix": matrix,
        "gaps": gaps,
    }
    report["recommended_actions"] = algorithm_recommended_actions(report)
    return report


def psf_isp_lane(rows: list[dict[str, Any]]) -> dict[str, Any]:
    lane_rows = ready_rows(
        rows,
        stages={"local_imaging_chain", "fullboard_candidate", "multiview_candidate", "multiview_sweep"},
    )
    scenarios = unique(row.get("scenario") for row in lane_rows)
    methods = unique(row.get("method") for row in lane_rows)
    has_local_psf = any(row.get("stage") == "local_imaging_chain" for row in lane_rows)
    has_model_selection = any(row.get("selected_model") or row.get("selected_counts") for row in lane_rows)
    has_mismatch_scenario = any(
        token in str(row.get("scenario", ""))
        for row in lane_rows
        for token in ("elliptic", "motion", "gamma", "low_light", "isp")
    )
    gaps = []
    if not has_local_psf:
        gaps.append("missing local_imaging_chain PSF/ISP sensitivity rows")
    if len(scenarios) < 3:
        gaps.append("fewer than three PSF/ISP scenarios are represented")
    if not has_model_selection:
        gaps.append("missing fullboard or multiview PSF/ISP candidate-selection evidence")
    if not has_mismatch_scenario:
        gaps.append("missing mismatched PSF/ISP scenarios such as elliptic, motion, gamma, or ISP")
    return lane(
        route_item="PSF/ISP simulation upgrade",
        required_evidence=[
            "local imaging-chain sensitivity",
            "mismatched PSF/ISP scenarios",
            "fullboard or multiview nuisance-model candidate selection",
        ],
        rows=lane_rows,
        scenarios=scenarios,
        methods=methods,
        gaps=gaps,
        groups=group_summaries(lane_rows, group_field="stage"),
    )


def local_global_photometric_lane(rows: list[dict[str, Any]]) -> dict[str, Any]:
    lane_rows = ready_rows(
        rows,
        stages={
            "local_active_pattern",
            "fullboard_candidate",
            "multiview_candidate",
            "multiview_validation",
            "multiview_cross_validation",
            "multiview_sweep",
        },
    )
    local_rows = [row for row in lane_rows if row.get("stage") == "local_active_pattern"]
    fullboard_rows = [row for row in lane_rows if row.get("stage") == "fullboard_candidate"]
    multiview_rows = [
        row
        for row in lane_rows
        if row.get("stage")
        in {"multiview_candidate", "multiview_validation", "multiview_cross_validation", "multiview_sweep"}
    ]
    photometric_rows = [row for row in lane_rows if "photometric" in str(row.get("method", ""))]
    gaps = []
    if not local_rows:
        gaps.append("missing local ROI active-pattern rows")
    if not fullboard_rows:
        gaps.append("missing fullboard photometric rows")
    if not multiview_rows:
        gaps.append("missing multiview target-reprojection rows")
    if not photometric_rows:
        gaps.append("missing photometric methods")
    return lane(
        route_item="Compare local/global photometric optimization",
        required_evidence=[
            "local ROI phase/photometric center extraction",
            "fullboard photometric homography refinement",
            "multiview target-reprojection calibration loop",
        ],
        rows=lane_rows,
        scenarios=unique(row.get("scenario") for row in lane_rows),
        methods=unique(row.get("method") for row in lane_rows),
        gaps=gaps,
        groups=[
            group_summary("local_roi", local_rows),
            group_summary("fullboard", fullboard_rows),
            group_summary("multiview", multiview_rows),
        ],
    )


def active_pattern_lane(rows: list[dict[str, Any]]) -> dict[str, Any]:
    lane_rows = ready_rows(rows, stages={"local_active_pattern"})
    methods = unique(row.get("method") for row in lane_rows)
    method_blob = " ".join(methods)
    scenarios = unique(row.get("scenario") for row in lane_rows)
    gaps = []
    if "phase_circular_grating" not in method_blob:
        gaps.append("missing phase-shifting circular grating")
    if "phase_concentric" not in method_blob:
        gaps.append("missing concentric or multi-frequency circular phase pattern")
    if "phase_fringe_xy" not in method_blob:
        gaps.append("missing phase-shifting XY fringe pattern")
    if "photometric" not in method_blob:
        gaps.append("missing local photometric phase refinement")
    if len(scenarios) < 2:
        gaps.append("active-pattern comparison does not span multiple defocus conditions")
    return lane(
        route_item="Compare defocus active patterns",
        required_evidence=[
            "phase-shifting circular grating",
            "concentric circle phase pattern",
            "phase-shifting fringe pattern",
            "defocus sweep",
        ],
        rows=lane_rows,
        scenarios=scenarios,
        methods=methods,
        gaps=gaps,
        groups=group_summaries(lane_rows, group_field="method"),
    )


def phase_photometric_fusion_lane(rows: list[dict[str, Any]]) -> dict[str, Any]:
    lane_rows = ready_rows(
        rows,
        stages={"multiview_candidate", "multiview_validation", "multiview_cross_validation", "multiview_sweep"},
    )
    fusion_rows = [row for row in lane_rows if "phase_photometric" in str(row.get("method", ""))]
    candidate_rows = [
        row
        for row in fusion_rows
        if "candidate" in str(row.get("method", "")) or row.get("selected_counts")
    ]
    validated_rows = [
        row
        for row in fusion_rows
        if row.get("validation_reprojection_rms_px") is not None
        or row.get("cross_validation_reprojection_rms_px") is not None
        or row.get("stage") == "multiview_sweep"
    ]
    gaps = []
    if not fusion_rows:
        gaps.append("missing phase+photometric multiview rows")
    if not candidate_rows:
        gaps.append("missing nuisance-model candidate selection in phase+photometric fusion")
    if not validated_rows:
        gaps.append("missing held-out, cross-validation, or sweep evidence for fusion")
    return lane(
        route_item="Combine photometric optimization with phase methods",
        required_evidence=[
            "phase decode seeded photometric refinement",
            "PSF/ISP candidate selection",
            "multiview recalibration validation or sweep",
        ],
        rows=fusion_rows,
        scenarios=unique(row.get("scenario") for row in fusion_rows),
        methods=unique(row.get("method") for row in fusion_rows),
        gaps=gaps,
        groups=group_summaries(fusion_rows, group_field="stage"),
    )


def lane(
    route_item: str,
    required_evidence: list[str],
    rows: list[dict[str, Any]],
    scenarios: list[str],
    methods: list[str],
    gaps: list[str],
    groups: list[dict[str, Any]],
) -> dict[str, Any]:
    evaluable_rows = non_reference_rows(rows)
    metric = metric_for_rows(evaluable_rows)
    best = best_row(evaluable_rows, metric)
    worst = worst_row(evaluable_rows, metric)
    return {
        "route_item": route_item,
        "status": "ready" if not gaps else ("missing" if not rows else "partial"),
        "required_evidence": required_evidence,
        "evidence_rows": len(rows),
        "reference_rows": len(rows) - len(evaluable_rows),
        "scenario_count": len(scenarios),
        "method_count": len(methods),
        "scenarios": scenarios,
        "methods": methods,
        "best_metric": metric,
        "best": compact_row(best, metric),
        "worst_ready": compact_row(worst, metric),
        "groups": groups,
        "gaps": gaps,
    }


def ready_rows(rows: list[dict[str, Any]], stages: set[str]) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if row.get("stage") in stages and row.get("status", "ready") == "ready"
    ]


def metric_for_rows(rows: list[dict[str, Any]]) -> str | None:
    for metric in METRIC_PRIORITY:
        if any(is_number(row.get(metric)) for row in rows):
            return metric
    return None


def best_row(rows: list[dict[str, Any]], metric: str | None) -> dict[str, Any] | None:
    if metric is None:
        return None
    candidates = [row for row in rows if is_number(row.get(metric))]
    return min(candidates, key=lambda row: float(row[metric])) if candidates else None


def worst_row(rows: list[dict[str, Any]], metric: str | None) -> dict[str, Any] | None:
    if metric is None:
        return None
    candidates = [row for row in rows if is_number(row.get(metric))]
    return max(candidates, key=lambda row: float(row[metric])) if candidates else None


def group_summaries(rows: list[dict[str, Any]], group_field: str) -> list[dict[str, Any]]:
    groups = []
    for value in unique(row.get(group_field) for row in rows):
        groups.append(group_summary(value, [row for row in rows if str(row.get(group_field)) == value]))
    return groups


def group_summary(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    evaluable_rows = non_reference_rows(rows)
    metric = metric_for_rows(evaluable_rows)
    best = best_row(evaluable_rows, metric)
    return {
        "name": name,
        "rows": len(rows),
        "reference_rows": len(rows) - len(evaluable_rows),
        "metric": metric,
        "best": compact_row(best, metric),
    }


def compact_row(row: dict[str, Any] | None, metric: str | None) -> dict[str, Any] | None:
    if row is None or metric is None:
        return None
    return {
        "stage": row.get("stage"),
        "source": row.get("source"),
        "scenario": row.get("scenario"),
        "method": row.get("method"),
        "metric": metric,
        "value": row.get(metric),
        "selected_model": row.get("selected_model"),
        "selected_counts": row.get("selected_counts"),
    }


def non_reference_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if not is_reference_method(str(row.get("method", "")))]


def is_reference_method(method: str) -> bool:
    return method.startswith("oracle_") or method.startswith("coarse_")


def unique(values: Any) -> list[str]:
    return sorted({str(value) for value in values if value not in (None, "")})


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and value == value


def algorithm_recommended_actions(report: dict[str, Any]) -> list[str]:
    actions = []
    for item in report.get("gaps", []):
        route_item = str(item.get("route_item", ""))
        gap = str(item.get("gap", ""))
        actions.append(algorithm_gap_action(route_item, gap))
    return dedupe_strings(actions)[:12]


def algorithm_gap_action(route_item: str, gap: str) -> str:
    if route_item == "PSF/ISP simulation upgrade":
        return "Add PSF/ISP evidence by rerunning `calibration_cli.py experiment imaging-chain-sensitivity` and fullboard/multiview candidate rehearsals."
    if route_item == "Compare local/global photometric optimization":
        return (
            "Add local/fullboard/multiview photometric evidence, then rerun `calibration_cli.py route scorecard` and `calibration_cli.py route algorithm-matrix`."
        )
    if route_item == "Compare defocus active patterns":
        return "Run `calibration_cli.py experiment phase-pattern` with circular, concentric, fringe, and photometric phase methods across defocus."
    if route_item == "Combine photometric optimization with phase methods":
        return "Add phase_photometric multiview candidate-selection and validation rows from calibration_cli.py experiment phase-grid-reprojection."
    return f"Generate missing algorithm evidence for {route_item}: {gap}."


def dedupe_strings(items: list[Any]) -> list[str]:
    deduped = []
    seen = set()
    for item in items:
        text = str(item)
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Calibration Algorithm Matrix",
        "",
        f"- status: {report['status']}",
        f"- scorecard rows: {report['scorecard_rows']}",
        f"- gaps: {len(report['gaps'])}",
        "",
        "| route item | status | rows | scenarios | methods | best metric | best value | gaps |",
        "|---|---|---:|---:|---:|---|---:|---|",
    ]
    for item in report["matrix"]:
        best = item.get("best") or {}
        lines.append(
            "| "
            + " | ".join(
                [
                    item["route_item"],
                    item["status"],
                    str(item["evidence_rows"]),
                    str(item["scenario_count"]),
                    str(item["method_count"]),
                    str(item.get("best_metric") or ""),
                    format_optional(best.get("value")),
                    "; ".join(item.get("gaps", [])),
                ]
            )
            + " |"
        )
    lines.extend(["", "## Groups", ""])
    for item in report["matrix"]:
        lines.extend([f"### {item['route_item']}", ""])
        lines.append("| group | rows | metric | best source | best scenario | best method | value |")
        lines.append("|---|---:|---|---|---|---|---:|")
        for group in item.get("groups", []):
            best = group.get("best") or {}
            lines.append(
                "| "
                + " | ".join(
                    [
                        group["name"],
                        str(group["rows"]),
                        str(group.get("metric") or ""),
                        str(best.get("source") or ""),
                        str(best.get("scenario") or ""),
                        str(best.get("method") or ""),
                        format_optional(best.get("value")),
                    ]
                )
                + " |"
            )
        lines.append("")
    if report.get("recommended_actions"):
        lines.extend(["## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
        lines.append("")
    lines.append(
        "Interpretation: this matrix is algorithm evidence extracted from the route scorecard; it does not rerun simulations."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: Any) -> str:
    if value is None:
        return "nan"
    if isinstance(value, (int, float)):
        return f"{float(value):.6f}"
    return str(value)
