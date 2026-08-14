from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SourceSpec:
    stage: str
    label: str
    path: str
    required: bool = True


DEFAULT_SOURCES = (
    SourceSpec("target_asset_gate", "phase_target_assets_smoke_validation", "phase_target_assets_smoke_validation/result.json"),
    SourceSpec("capture_sequence_gate", "phase_capture_sequence_smoke", "phase_capture_sequence_smoke/result.json"),
    SourceSpec("capture_degradation_gate", "phase_capture_degradation_gate_sweep", "phase_capture_degradation_gate_sweep/result.json"),
    SourceSpec("local_active_pattern", "phase_pattern_active_compare", "phase_pattern_active_compare/result.json"),
    SourceSpec("local_imaging_chain", "imaging_chain_sensitivity", "imaging_chain_sensitivity/result.json"),
    SourceSpec("pose_coverage", "pose_coverage_sensitivity", "pose_coverage_sensitivity/result.json"),
    SourceSpec("fullboard_candidate", "fullboard_simple", "phase_fullboard_prediction_candidates_simple_smoke/result.json"),
    SourceSpec("fullboard_candidate", "fullboard_elliptic", "phase_fullboard_prediction_candidates_elliptic_smoke/result.json"),
    SourceSpec("fullboard_candidate", "fullboard_motion", "phase_fullboard_prediction_candidates_motion_smoke/result.json"),
    SourceSpec("multiview_candidate", "multiview_simple", "phase_grid_reprojection_candidate_simple_smoke/result.json"),
    SourceSpec("multiview_candidate", "multiview_elliptic", "phase_grid_reprojection_candidate_elliptic_smoke/result.json"),
    SourceSpec("multiview_candidate", "multiview_motion", "phase_grid_reprojection_candidate_motion_smoke/result.json"),
    SourceSpec("multiview_validation", "multiview_elliptic_validation", "phase_grid_reprojection_candidate_elliptic_validation_smoke/result.json"),
    SourceSpec("multiview_cross_validation", "multiview_elliptic_cv", "phase_grid_reprojection_candidate_elliptic_cv_smoke/result.json"),
    SourceSpec("multiview_sweep", "phase_reprojection_validation_sweep", "phase_reprojection_validation_sweep/result.json"),
    SourceSpec("multiview_sweep", "phase_reprojection_motion_strength_sweep", "phase_reprojection_motion_strength_sweep/result.json"),
)

OPTIONAL_CAPTURE_SEQUENCE_PATTERNS = (
    "phase_capture_sequence_real*/result.json",
    "phase_capture_sequence_view*/result.json",
    "phase_capture_sequences/*/result.json",
    "phase_capture_sequences_*/*/result.json",
)

OPTIONAL_REAL_MULTIVIEW_PATTERNS = (
    "phase_capture_real_calibration*/result.json",
    "phase_capture_real_calibrations/*/result.json",
)

OPTIONAL_REAL_STEREO_PATTERNS = (
    "phase_capture_stereo_calibration*/result.json",
    "phase_capture_stereo_calibrations/*/result.json",
)


def build_scorecard(runs_root: Path, required_source_roots: list[Path] | None = None) -> dict[str, Any]:
    required_roots = dedupe_paths([runs_root] + [Path(root) for root in (required_source_roots or [])])
    rows: list[dict[str, Any]] = []
    missing_sources = []
    for spec in DEFAULT_SOURCES:
        source_path = first_existing_source(spec, required_roots)
        if source_path is None:
            missing_sources.append(
                {
                    "stage": spec.stage,
                    "label": spec.label,
                    "path": str(runs_root / spec.path),
                    "searched_paths": [str(root / spec.path) for root in required_roots],
                }
            )
            continue
        result = json.loads(source_path.read_text(encoding="utf-8"))
        rows.extend(extract_rows(spec, source_path, result))
    for spec in optional_source_specs(runs_root):
        source_path = runs_root / spec.path
        if not source_path.exists():
            continue
        result = json.loads(source_path.read_text(encoding="utf-8"))
        rows.extend(extract_rows(spec, source_path, result))
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready",
        "runs_root": str(runs_root),
        "required_source_roots": [str(root) for root in required_roots],
        "missing_sources": missing_sources,
        "rows": rows,
        "stage_summary": summarize_by_stage(rows),
        "route_coverage": route_coverage(rows),
    }
    report["recommended_actions"] = scorecard_recommended_actions(report)
    return report


def source_specs(runs_root: Path) -> list[SourceSpec]:
    return list(DEFAULT_SOURCES) + optional_source_specs(runs_root)


def optional_source_specs(runs_root: Path) -> list[SourceSpec]:
    specs: list[SourceSpec] = []
    seen: set[Any] = set()
    for pattern in OPTIONAL_CAPTURE_SEQUENCE_PATTERNS:
        for source_path in sorted(runs_root.glob(pattern)):
            resolved = source_path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            label = source_path.relative_to(runs_root).parent.as_posix().replace("/", "_")
            specs.append(
                SourceSpec(
                    stage="capture_sequence_gate",
                    label=label,
                    path=source_path.relative_to(runs_root).as_posix(),
                    required=False,
                )
            )
    for pattern in OPTIONAL_REAL_MULTIVIEW_PATTERNS:
        for source_path in sorted(runs_root.glob(pattern)):
            resolved = source_path.resolve()
            label = source_path.relative_to(runs_root).parent.as_posix().replace("/", "_")
            for stage in ("multiview_validation", "multiview_cross_validation"):
                key = (resolved, stage)
                if key in seen:
                    continue
                seen.add(key)
                specs.append(
                    SourceSpec(
                        stage=stage,
                        label=label,
                        path=source_path.relative_to(runs_root).as_posix(),
                        required=False,
                    )
                )
    for pattern in OPTIONAL_REAL_STEREO_PATTERNS:
        for source_path in sorted(runs_root.glob(pattern)):
            resolved = source_path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            label = source_path.relative_to(runs_root).parent.as_posix().replace("/", "_")
            specs.append(
                SourceSpec(
                    stage="stereo_validation",
                    label=label,
                    path=source_path.relative_to(runs_root).as_posix(),
                    required=False,
                )
            )
    return specs


def first_existing_source(spec: SourceSpec, roots: list[Path]) -> Path | None:
    for root in roots:
        path = root / spec.path
        if path.exists():
            return path
    return None


def dedupe_paths(paths: list[Path]) -> list[Path]:
    deduped = []
    seen = set()
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(path)
    return deduped


def extract_rows(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    if spec.stage in {"target_asset_gate", "capture_sequence_gate"}:
        return extract_phase_gate(spec, source_path, result)
    if spec.stage == "capture_degradation_gate":
        return extract_capture_degradation_gate(spec, source_path, result)
    if spec.stage == "local_active_pattern":
        return extract_local_active_pattern(spec, source_path, result)
    if spec.stage == "local_imaging_chain":
        return extract_local_imaging_chain(spec, source_path, result)
    if spec.stage == "pose_coverage":
        return extract_pose_coverage(spec, source_path, result)
    if spec.stage == "fullboard_candidate":
        return extract_fullboard_candidate(spec, source_path, result)
    if spec.stage in {"multiview_candidate", "multiview_validation", "multiview_cross_validation"}:
        return extract_multiview_candidate(spec, source_path, result)
    if spec.stage == "multiview_sweep":
        return extract_multiview_sweep(spec, source_path, result)
    if spec.stage == "stereo_validation":
        return extract_stereo_validation(spec, source_path, result)
    raise ValueError(spec.stage)


def base_row(spec: SourceSpec, source_path: Path, scenario: str, method: str) -> dict[str, Any]:
    return {
        "stage": spec.stage,
        "source": spec.label,
        "path": str(source_path),
        "scenario": scenario,
        "method": method,
        "center_rms_px": None,
        "center_p95_px": None,
        "calib_rms_px": None,
        "fx_std_px": None,
        "fx_error_pct": None,
        "grid_image_rms_px": None,
        "validation_reprojection_rms_px": None,
        "validation_truth_projection_rms_px": None,
        "cross_validation_reprojection_rms_px": None,
        "cross_validation_truth_projection_rms_px": None,
        "residual_rms": None,
        "selected_model": None,
        "selected_counts": None,
        "status": "ready",
        "notes": "",
    }


def extract_phase_gate(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    target = result.get("target", {})
    decode = result.get("decode", {})
    phase_contrast = result.get("phase_contrast_check", {})
    scenario = target.get("active_pattern", "unknown")
    if spec.stage == "capture_sequence_gate":
        scenario = f"{scenario}:{result.get('path_source', 'unknown')}"
    failed_checks = [
        name
        for name, passed in result.get("gate_checks", {}).items()
        if not passed
    ]
    row = base_row(spec, source_path, scenario, decode.get("method", "phase_gate"))
    row.update(
        {
            "center_rms_px": decode.get("center_rms_px"),
            "center_p95_px": decode.get("center_p95_px"),
            "residual_rms": result.get("mean_sequence_check", {}).get("mean_residual_rms_gray"),
            "status": "ready" if result.get("accepted") else "rejected",
            "notes": phase_gate_notes(failed_checks, phase_contrast),
        }
    )
    return [row]


def phase_gate_notes(failed_checks: list[str], phase_contrast: dict[str, Any]) -> str:
    prefix = "phase gate accepted" if not failed_checks else "failed: " + ",".join(failed_checks)
    contrast = phase_contrast.get("median_contrast_ratio")
    balance = phase_contrast.get("axis_balance_ratio")
    extras = []
    if contrast is not None:
        extras.append(f"contrast={contrast:.3f}")
    if balance is not None:
        extras.append(f"axis_balance={balance:.3f}")
    return prefix if not extras else prefix + "; " + "; ".join(extras)


def extract_capture_degradation_gate(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scenario in result.get("scenarios", []):
        row = base_row(spec, source_path, scenario["name"], "capture_degradation_gate")
        row.update(
            {
                "center_rms_px": scenario.get("decode_rms_px"),
                "center_p95_px": scenario.get("decode_p95_px"),
                "residual_rms": scenario.get("phase_contrast_ratio"),
                "status": "ready" if scenario.get("matched_expectation") else "rejected",
                "notes": "expected="
                + str(scenario.get("expected_accepted"))
                + "; observed="
                + str(scenario.get("observed_accepted"))
                + "; failed="
                + ",".join(scenario.get("failed_checks", [])),
            }
        )
        rows.append(row)
    return rows


def extract_local_active_pattern(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for condition in result.get("conditions", []):
        scenario = f"defocus={condition['condition']['defocus_radius_px']:.2f}px"
        for method, metrics in condition.get("methods", {}).items():
            row = base_row(spec, source_path, scenario, method)
            row.update(
                {
                    "center_rms_px": metrics.get("center_rms_px"),
                    "center_p95_px": metrics.get("center_p95_px"),
                    "status": "blocked" if metrics.get("failures", 0) else "ready",
                }
            )
            rows.append(row)
    return rows


def extract_local_imaging_chain(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scenario_result in result.get("scenarios", []):
        scenario = scenario_result["scenario"]["name"]
        for method, metrics in scenario_result.get("methods", {}).items():
            row = base_row(spec, source_path, scenario, method)
            row.update(
                {
                    "center_rms_px": metrics.get("center_rms_px"),
                    "center_p95_px": metrics.get("center_p95_px"),
                    "residual_rms": metrics.get("bias_norm_px"),
                    "status": "blocked" if metrics.get("failures", 0) else "ready",
                    "notes": scenario_result["scenario"].get("notes", ""),
                }
            )
            rows.append(row)
    return rows


def extract_pose_coverage(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scenario_result in result.get("results", []):
        scenario = scenario_result["scenario"]["name"]
        method = scenario_result["method"]
        calibration = method["calibration"]
        row = base_row(spec, source_path, scenario, "synthetic_projected_points")
        row.update(
            {
                "center_rms_px": method.get("center_truth_rms_px"),
                "calib_rms_px": calibration.get("rms_px"),
                "fx_std_px": calibration.get("opencv_std_intrinsics", {}).get("fx"),
                "fx_error_pct": optional_percent(calibration.get("fx_rel_error")),
                "residual_rms": calibration.get("stability", {}).get("normalized_condition_number"),
                "notes": "pose coverage only; no image rendering",
            }
        )
        rows.append(row)
    return rows


def extract_fullboard_candidate(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    selected = result.get("prediction_imaging", {}).get("name")
    scenario = result.get("observed_imaging", {}).get("name", "simple")
    fullboard = result["methods"]["fullboard_photometric"]
    grid_validation = result.get("optimization", {}).get("grid_validation", {}).get("fullboard_photometric", {})
    row = base_row(spec, source_path, scenario, "fullboard_photometric")
    row.update(
        {
            "center_rms_px": fullboard.get("center_rms_px"),
            "center_p95_px": fullboard.get("center_p95_px"),
            "grid_image_rms_px": grid_validation.get("image_rms_px"),
            "residual_rms": result.get("optimization", {}).get("final_residual_rms"),
            "selected_model": selected,
            "status": "ready"
            if result.get("optimization", {}).get("grid_consistency_gate", {}).get("accepted")
            else "rejected",
            "notes": result.get("prediction_imaging", {}).get("notes", ""),
        }
    )
    rows = [row]
    selection = result.get("optimization", {}).get("defocus_model_selection", {})
    for candidate in selection.get("candidates", []):
        candidate_row = base_row(spec, source_path, scenario, f"candidate:{candidate.get('model_name', 'unknown')}")
        candidate_row.update(
            {
                "center_rms_px": candidate.get("center_rms_px"),
                "grid_image_rms_px": candidate.get("grid_validation_image_rms_px"),
                "residual_rms": candidate.get("final_residual_rms"),
                "selected_model": candidate.get("model_name") if candidate.get("selected") else None,
                "status": "ready"
                if candidate.get("grid_consistency_gate", {}).get("accepted")
                else "rejected",
            }
        )
        rows.append(candidate_row)
    return rows


def extract_multiview_candidate(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    scenario = result.get("refinement", {}).get("observed_imaging", {}).get("name", "simple")
    result_row_status = "ready" if result.get("status", "ready") == "ready" and result.get("accepted", True) is not False else "blocked"
    rows = []
    selected_counts = {}
    rounds = result.get("refinement", {}).get("rounds", [])
    if rounds:
        selected_counts = rounds[-1].get("phase_photometric_fringe_candidate_reprojection", {}).get("selected_candidate_counts", {})
    for method_name, method in result.get("methods", {}).items():
        calibration = method.get("calibration", {})
        stability = calibration.get("stability", {})
        row = base_row(spec, source_path, scenario, method_name)
        row.update(
            {
                "center_rms_px": method.get("center_truth_rms_px"),
                "center_p95_px": method.get("center_truth_p95_px"),
                "calib_rms_px": calibration.get("rms_px"),
                "fx_std_px": calibration.get("opencv_std_intrinsics", {}).get("fx"),
                "fx_error_pct": optional_percent(calibration.get("fx_rel_error")),
                "validation_reprojection_rms_px": method.get("validation", {}).get("reprojection_rms_px"),
                "validation_truth_projection_rms_px": method.get("validation", {}).get("truth_projection_rms_px"),
                "cross_validation_reprojection_rms_px": method.get("cross_validation", {}).get("reprojection_rms_px"),
                "cross_validation_truth_projection_rms_px": method.get("cross_validation", {}).get("truth_projection_rms_px"),
                "residual_rms": stability.get("normalized_condition_number"),
                "selected_counts": selected_counts if method_name == "phase_photometric_fringe_candidate_reprojection" else None,
                "notes": "multiview target-reprojection recalibration",
                "status": result_row_status,
            }
        )
        rows.append(row)
    return rows


def extract_multiview_sweep(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    accepted_scenarios = {
        scenario
        for scenario, payload in result.get("acceptance", {}).get("scenarios", {}).items()
        if payload.get("accepted")
    }
    for raw in result.get("rows", []):
        scenario_status = "ready" if raw["scenario"] in accepted_scenarios else "partial"
        row = base_row(spec, source_path, raw["scenario"], raw["method"])
        row.update(
            {
                "center_rms_px": raw.get("center_rms_px"),
                "calib_rms_px": raw.get("calib_rms_px"),
                "fx_std_px": raw.get("fx_std_px"),
                "fx_error_pct": raw.get("fx_error_pct"),
                "cross_validation_reprojection_rms_px": raw.get("cv_reprojection_rms_px"),
                "cross_validation_truth_projection_rms_px": raw.get("cv_truth_projection_rms_px"),
                "selected_counts": raw.get("selected_counts"),
                "status": scenario_status,
                "notes": f"multi-seed/multi-scenario validation sweep; acceptance={scenario_status}",
            }
        )
        rows.append(row)
    return rows


def extract_stereo_validation(spec: SourceSpec, source_path: Path, result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    row_status = "ready" if result.get("status") == "ready" and result.get("accepted") else "blocked"
    for method_name, method in result.get("methods", {}).items():
        calibration = method.get("calibration", {})
        row = base_row(spec, source_path, "real_phase_stereo", method_name)
        row.update(
            {
                "calib_rms_px": calibration.get("rms_px"),
                "validation_reprojection_rms_px": method.get("validation", {}).get("reprojection_rms_px"),
                "cross_validation_reprojection_rms_px": method.get("cross_validation", {}).get("reprojection_rms_px"),
                "residual_rms": calibration.get("baseline"),
                "status": row_status,
                "notes": "real paired phase-capture stereo calibration and validation",
            }
        )
        rows.append(row)
    return rows


def optional_percent(value: float | None) -> float | None:
    return 100.0 * float(value) if value is not None else None


def summarize_by_stage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {}
    for stage in sorted({row["stage"] for row in rows}):
        stage_rows = [row for row in rows if row["stage"] == stage]
        metric = "calib_rms_px" if any(row.get("calib_rms_px") is not None for row in stage_rows) else "center_rms_px"
        ready = [
            row
            for row in stage_rows
            if row.get(metric) is not None
            and row.get("status") == "ready"
            and not is_reference_method(row["method"])
        ]
        best = min(ready, key=lambda row: row[metric]) if ready else None
        summary[stage] = {
            "rows": len(stage_rows),
            "best_metric": metric,
            "best": compact_row(best) if best else None,
        }
    return summary


def is_reference_method(method: str) -> bool:
    return method.startswith("oracle_") or method.startswith("coarse_")


def compact_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    keys = [
        "source",
        "scenario",
        "method",
        "center_rms_px",
        "calib_rms_px",
        "fx_std_px",
        "grid_image_rms_px",
        "validation_reprojection_rms_px",
        "selected_model",
        "selected_counts",
    ]
    return {key: row.get(key) for key in keys if row.get(key) is not None}


def route_coverage(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def has_stage(stage: str) -> bool:
        return any(row["stage"] == stage for row in rows)

    def has_ready_stage(stage: str) -> bool:
        return any(row["stage"] == stage and row.get("status") == "ready" for row in rows)

    def has_ready_real_multiview_stage(stage: str) -> bool:
        return any(
            row["stage"] == stage
            and row.get("status") == "ready"
            and str(row.get("source", "")).startswith("phase_capture_real")
            for row in rows
        )

    def has_ready_real_stereo_stage() -> bool:
        return any(row["stage"] == "stereo_validation" and row.get("status") == "ready" for row in rows)

    real_capture_ready = any(
        row["stage"] == "capture_sequence_gate"
        and row.get("status") == "ready"
        and ":manifest_asset_frames" not in str(row.get("scenario", ""))
        for row in rows
    )
    real_final_validation_ready = has_ready_real_multiview_stage("multiview_validation") and has_ready_real_multiview_stage(
        "multiview_cross_validation"
    )
    remaining_validation_status = "covered" if real_capture_ready and real_final_validation_ready else "open"
    if real_capture_ready and real_final_validation_ready:
        remaining_validation_evidence = "real camera capture sequence and real phase held-out/CV validation evidence are present"
    elif real_capture_ready:
        remaining_validation_evidence = "real camera capture is present; real phase held-out/CV validation remains open"
    else:
        remaining_validation_evidence = (
            "real camera capture and final validation remain open; motion blur is routed through capture rejection "
            "unless compensation CV later improves"
        )

    return [
        {
            "route_item": "PSF/ISP simulation upgrade",
            "status": "covered" if has_stage("local_imaging_chain") else "missing",
            "evidence": "imaging_chain_sensitivity plus fullboard/multiview candidate rows",
        },
        {
            "route_item": "Compare local/global photometric optimization",
            "status": "covered" if has_stage("local_active_pattern") and has_stage("fullboard_candidate") else "partial",
            "evidence": "local ROI phase methods and fullboard photometric homography rows",
        },
        {
            "route_item": "Compare defocus active patterns",
            "status": "covered" if has_stage("local_active_pattern") else "missing",
            "evidence": "phase_pattern_active_compare defocus rows",
        },
        {
            "route_item": "Combine photometric optimization with phase methods",
            "status": "covered" if has_stage("multiview_candidate") else "partial",
            "evidence": "multiview phase_photometric_fringe_candidate_reprojection rows",
        },
        {
            "route_item": "Gate active target assets and captures",
            "status": "covered"
            if has_stage("target_asset_gate") and has_stage("capture_sequence_gate") and has_stage("capture_degradation_gate")
            else "partial",
            "evidence": "phase target asset validator, captured sequence rectification/self-decode gate, and synthetic degraded-capture rejection gate",
        },
        {
            "route_item": "Remaining validation",
            "status": remaining_validation_status,
            "evidence": remaining_validation_evidence,
        },
        {
            "route_item": "Real stereo phase validation",
            "status": "covered" if has_ready_real_stereo_stage() else "open",
            "evidence": "paired left/right real phase capture stereo calibration and held-out/CV validation",
        },
    ]


def scorecard_recommended_actions(report: dict[str, Any]) -> list[str]:
    actions: list[str] = []
    for item in report.get("route_coverage", []):
        if item.get("status") == "covered":
            continue
        action = coverage_action(str(item.get("route_item", "")))
        if action:
            actions.append(action)
    for item in report.get("missing_sources", []):
        actions.append(
            f"Generate missing scorecard source {item.get('stage')}/{item.get('label')}: {item.get('path')}."
        )
    return dedupe_strings(actions)[:16]


def coverage_action(route_item: str) -> str:
    actions = {
        "PSF/ISP simulation upgrade": (
            "Run `calibration_cli.py experiment imaging-chain-sensitivity` plus fullboard/multiview candidate rehearsals to cover PSF/ISP evidence."
        ),
        "Compare local/global photometric optimization": (
            "Generate local active-pattern rows and fullboard photometric rows, then rerun `calibration_cli.py route scorecard`."
        ),
        "Compare defocus active patterns": (
            "Run `calibration_cli.py experiment phase-pattern` to compare circular, concentric, fringe, and photometric phase patterns."
        ),
        "Combine photometric optimization with phase methods": (
            "Run calibration_cli.py experiment phase-grid-reprojection with phase_photometric candidate reprojection evidence."
        ),
        "Gate active target assets and captures": (
            "Run `calibration_cli.py target validate-phase-assets` and `calibration_cli.py capture validate-sequence` on real/synthetic phase captures."
        ),
        "Remaining validation": (
            "Run the real phase capture route and real mono held-out/CV validation; synthetic rows do not close this gate."
        ),
        "Real stereo phase validation": (
            "Run `calibration_cli.py calibrate stereo-phase` on paired left/right real phase capture results."
        ),
    }
    return actions.get(route_item, "")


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
        "# Calibration Route Scorecard",
        "",
        f"- status: {report['status']}",
        f"- rows: {len(report['rows'])}",
        f"- missing sources: {len(report['missing_sources'])}",
        "",
        "## Route Coverage",
        "",
        "| item | status | evidence |",
        "|---|---|---|",
    ]
    for item in report["route_coverage"]:
        lines.append(
            "| "
            + " | ".join([item["route_item"], item["status"], item["evidence"]])
            + " |"
        )
    lines.extend(["", "## Best By Stage", "", "| stage | metric | source | scenario | method | value | extra |", "|---|---|---|---|---|---:|---|"])
    for stage, summary in report["stage_summary"].items():
        best = summary.get("best")
        if not best:
            continue
        metric = summary["best_metric"]
        value = best.get(metric)
        extra = []
        if best.get("fx_std_px") is not None:
            extra.append(f"fx_std={best['fx_std_px']:.6f}")
        if best.get("grid_image_rms_px") is not None:
            extra.append(f"grid={best['grid_image_rms_px']:.6f}")
        if best.get("validation_reprojection_rms_px") is not None:
            extra.append(f"val={best['validation_reprojection_rms_px']:.6f}")
        if best.get("cross_validation_reprojection_rms_px") is not None:
            extra.append(f"cv={best['cross_validation_reprojection_rms_px']:.6f}")
        if best.get("selected_model"):
            extra.append(f"selected={best['selected_model']}")
        if best.get("selected_counts"):
            extra.append("counts=" + ",".join(f"{key}:{value}" for key, value in sorted(best["selected_counts"].items())))
        lines.append(
            "| "
            + " | ".join(
                [
                    stage,
                    metric,
                    best["source"],
                    best["scenario"],
                    best["method"],
                    format_optional(value),
                    "; ".join(extra),
                ]
            )
            + " |"
        )
    lines.extend(["", "## Multiview Candidate Rows", "", "| source | scenario | method | center RMS | calib RMS | fx std | val reproj RMS | cv reproj RMS | selected counts |", "|---|---|---|---:|---:|---:|---:|---:|---|"])
    for row in report["rows"]:
        if row["stage"] not in {"multiview_candidate", "multiview_validation", "multiview_cross_validation", "multiview_sweep"} or "candidate" not in row["method"]:
            continue
        counts = row.get("selected_counts") or {}
        lines.append(
            "| "
            + " | ".join(
                [
                    row["source"],
                    row["scenario"],
                    row["method"],
                    format_optional(row.get("center_rms_px")),
                    format_optional(row.get("calib_rms_px")),
                    format_optional(row.get("fx_std_px")),
                    format_optional(row.get("validation_reprojection_rms_px")),
                    format_optional(row.get("cross_validation_reprojection_rms_px")),
                    ", ".join(f"{key}:{value}" for key, value in sorted(counts.items())),
                ]
            )
            + " |"
        )
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {item}" for item in report["recommended_actions"])
    lines.append("")
    lines.append(
        "Interpretation: this scorecard is a routing artifact. It summarizes existing rehearsal outputs; it does not rerun expensive simulations."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_optional(value: float | None) -> str:
    if value is None:
        return "nan"
    return f"{value:.6f}"
