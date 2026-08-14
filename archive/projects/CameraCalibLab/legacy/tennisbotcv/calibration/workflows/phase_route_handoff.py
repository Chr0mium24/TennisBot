from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso


DEFAULT_RUNS_ROOT = "runs/calibration_precision_rehearsal"
DEFAULT_MANIFEST = "runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json"


@dataclass(frozen=True)
class PhaseRouteHandoffStage:
    name: str
    path: str
    exists: bool
    status: str
    accepted: bool
    summary: dict[str, Any]
    failures: list[str]
    warnings: list[str]
    next_action: str
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


@dataclass(frozen=True)
class PhaseRouteHandoffReport:
    created_at: str
    status: ArtifactStatus
    runs_root: str
    session_dir: str
    next_stage: str
    stages: list[dict[str, Any]]
    operator_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def apply_session_dir_defaults(args: Any) -> Any:
    if args.session_dir and args.runs_root == DEFAULT_RUNS_ROOT:
        args.runs_root = str(Path(args.session_dir) / "runs")
    return args


def build_handoff_report(runs_root: Path, session_dir: str) -> dict[str, Any]:
    route_result = load_json(runs_root / "phase_capture_route_run" / "result.json")
    stages = [
        route_run_stage(runs_root, route_result, session_dir),
        optional_session_audit_stage(runs_root, route_result),
        optional_batch_build_stage(runs_root, route_result),
        preflight_stage(runs_root),
        batch_gate_stage("left_capture_batch_gate", runs_root / "phase_capture_sequences_left" / "result.json"),
        batch_gate_stage("right_capture_batch_gate", runs_root / "phase_capture_sequences_right" / "result.json"),
        mono_stage("left_real_phase_calibration", runs_root / "phase_capture_real_calibration_left" / "result.json"),
        mono_stage("right_real_phase_calibration", runs_root / "phase_capture_real_calibration_right" / "result.json"),
        stereo_stage(runs_root / "phase_capture_stereo_calibration" / "result.json"),
        scorecard_stage(runs_root / "route_scorecard" / "scorecard.json"),
        algorithm_matrix_stage(runs_root / "algorithm_route_matrix" / "matrix.json"),
        readiness_stage(runs_root / "route_readiness" / "readiness.json"),
        package_stage(runs_root / "phase_calibration_package" / "package.json"),
        package_verification_stage(runs_root / "phase_calibration_package" / "verification" / "result.json"),
    ]
    readiness = load_json(runs_root / "route_readiness" / "readiness.json")
    next_stage = first_blocking_stage(stages)
    accepted = readiness and readiness.get("status") == "ready" and next_stage == "none"
    actions = operator_actions(stages, readiness)
    return PhaseRouteHandoffReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        runs_root=str(runs_root),
        session_dir=session_dir,
        next_stage=next_stage,
        stages=stages,
        operator_actions=actions,
    ).to_json_dict()


def route_run_stage(runs_root: Path, result: dict[str, Any] | None, session_dir: str = "") -> dict[str, Any]:
    path = runs_root / "phase_capture_route_run" / "result.json"
    if result is None:
        return missing_stage(
            "route_run",
            path,
            route_run_missing_action(session_dir, runs_root),
        )
    steps = result.get("steps", [])
    failed = [step for step in steps if step.get("returncode") != 0]
    completed = int(result.get("completed_steps") or 0)
    return stage(
        name="route_run",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=result.get("status") == "ready",
        summary={
            "completed_steps": completed,
            "executed_steps": result.get("executed_steps", len(steps)),
            "planned_steps": result.get("planned_steps", len(steps)),
            "failed_steps": [
                {"name": item.get("name"), "returncode": item.get("returncode")}
                for item in failed
            ],
        },
        failures=[f"{item.get('name')} returncode={item.get('returncode')}" for item in failed],
        warnings=[],
        next_action="Open the failed step stdout/stderr in phase_capture_route_run/result.json, then rerun the route.",
    )


def route_run_missing_action(session_dir: str, runs_root: Path) -> str:
    if session_dir:
        manifest = capture_plan_manifest(Path(session_dir)) or DEFAULT_MANIFEST
        return (
            "Run the session route to create ordered evidence: "
            "uv run python scripts/calibration/calibration_cli.py route run "
            f"--session-dir {session_dir} --manifest {manifest}"
        )
    return (
        "Run `calibration_cli.py route run` to create ordered route execution evidence, "
        f"or pass --runs-root {runs_root} to inspect an existing route run."
    )


def capture_plan_manifest(session_dir: Path) -> str:
    plan_path = session_dir / "capture_plan.json"
    if not plan_path.exists():
        return ""
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(plan.get("manifest") or "")


def optional_session_audit_stage(runs_root: Path, route_result: dict[str, Any] | None) -> dict[str, Any]:
    if route_result is not None and not route_result.get("session_dir"):
        return not_required_stage(
            "session_capture_audit",
            runs_root / "phase_capture_session_audit" / "result.json",
            "route was not run from a `calibration_cli.py capture plan-session` session directory",
        )
    return session_audit_stage(runs_root)


def optional_batch_build_stage(runs_root: Path, route_result: dict[str, Any] | None) -> dict[str, Any]:
    if route_result is not None and not route_result.get("build_batches"):
        return not_required_stage(
            "build_capture_batches",
            runs_root / "phase_capture_batch_build" / "result.json",
            "route used existing batch manifests",
        )
    return batch_build_stage(runs_root)


def session_audit_stage(runs_root: Path) -> dict[str, Any]:
    path = runs_root / "phase_capture_session_audit" / "result.json"
    result = load_json(path)
    if result is None:
        return missing_stage(
            "session_capture_audit",
            path,
            "Run the route with --session-dir, or run `calibration_cli.py capture audit-session` on the capture session.",
        )
    return stage(
        name="session_capture_audit",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "paired_ready_views": result.get("paired_ready_count"),
            "left_ready_views": result.get("left", {}).get("ready_views"),
            "right_ready_views": result.get("right", {}).get("ready_views"),
            "remaining_pairs_needed": result.get("capture_progress", {}).get("remaining_pairs_needed"),
            "next_view_to_fix": (result.get("capture_progress", {}).get("next_view_to_fix") or {}).get("name"),
            "expected_files": result.get("expected_files", []),
        },
        failures=result.get("failures", []),
        warnings=result.get("warnings", []),
        next_action=(
            "Fill or replace not-ready left/right view folders, remove extra images, and fix unreadable, "
            "wrong-size, or low-dynamic-range frames before batch build."
        ),
        recommended_actions=result.get("recommended_actions", []),
    )


def batch_build_stage(runs_root: Path) -> dict[str, Any]:
    path = runs_root / "phase_capture_batch_build" / "result.json"
    result = load_json(path)
    if result is None:
        return missing_stage(
            "build_capture_batches",
            path,
            "Run `calibration_cli.py capture build-batches`, or `calibration_cli.py route run` with --build-batches/--session-dir.",
        )
    return stage(
        name="build_capture_batches",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "paired_ready_views": result.get("paired_ready_count"),
            "left_ready_views": result.get("left", {}).get("ready_views"),
            "left_discovered_views": result.get("left", {}).get("discovered_views"),
            "right_ready_views": result.get("right", {}).get("ready_views"),
            "right_discovered_views": result.get("right", {}).get("discovered_views"),
            "left_rejected_views": result.get("left", {}).get("rejected_views"),
            "right_rejected_views": result.get("right", {}).get("rejected_views"),
        },
        failures=result.get("failures", []),
        warnings=batch_build_warnings(result),
        next_action=(
            "Inspect each generated corner_overlay.png, correct bad four-corner proposals, and rerun batch build."
        ),
        recommended_actions=result.get("recommended_actions", []),
    )


def preflight_stage(runs_root: Path) -> dict[str, Any]:
    path = runs_root / "phase_capture_route_preflight" / "result.json"
    result = load_json(path)
    if result is None:
        return missing_stage(
            "paired_capture_preflight",
            path,
            "Run `calibration_cli.py route run --preflight-only` before full calibration.",
        )
    return stage(
        name="paired_capture_preflight",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "paired_ready_views": result.get("pairs", {}).get("paired_ready_count"),
            "left_views": len(result.get("left", {}).get("views", [])),
            "right_views": len(result.get("right", {}).get("views", [])),
            "common_image_size": result.get("image_size", {}).get("common_shape_px"),
            "coverage": coverage_summary(result.get("coverage", {})),
        },
        failures=format_items(result.get("failures", [])),
        warnings=format_items(result.get("warnings", [])),
        next_action=(
            "Fix pair-name, frame-count, image-size, or corner geometry failures; heed coverage warnings by adding more varied poses."
        ),
        recommended_actions=result.get("recommended_actions", []),
    )


def batch_gate_stage(name: str, path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            name,
            path,
            f"Run `calibration_cli.py capture validate-batch` for {name.split('_')[0]} camera views.",
        )
    rejected = [view for view in result.get("views", []) if not view.get("accepted")]
    return stage(
        name=name,
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "views": len(result.get("views", [])),
            "accepted_views": len(result.get("views", [])) - len(rejected),
            "rejected_views": len(rejected),
            "decode_rms_max_px": max_optional(view.get("decode_rms_px") for view in result.get("views", [])),
            "decode_p95_max_px": max_optional(view.get("decode_p95_px") for view in result.get("views", [])),
        },
        failures=[
            f"{view.get('name')}: {','.join(view.get('failed_checks', [])) or 'rejected'}"
            for view in rejected
        ],
        warnings=[warning for view in result.get("views", []) for warning in view.get("warnings", [])],
        next_action=(
            "For rejected views, inspect rectified_overlay.png and the failed phase gate checks, then recapture or correct corners."
        ),
        recommended_actions=batch_gate_recommended_actions(result),
    )


def mono_stage(name: str, path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            name,
            path,
            "Run `calibration_cli.py calibrate mono-phase` after the corresponding capture gate has ready views.",
        )
    method = result.get("methods", {}).get("real_phase_capture_reprojection", {})
    calibration = method.get("calibration", {})
    validation = method.get("validation", {})
    cross_validation = method.get("cross_validation", {})
    return stage(
        name=name,
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "valid_views": result.get("detection", {}).get("valid_views"),
            "requested_results": result.get("detection", {}).get("requested_results"),
            "rejected_results": result.get("detection", {}).get("rejected_results"),
            "calibration_rms_px": calibration.get("rms_px"),
            "heldout_rms_px": validation.get("reprojection_rms_px"),
            "cv_rms_px": cross_validation.get("reprojection_rms_px"),
        },
        failures=mono_failures(result),
        warnings=[],
        next_action=(
            "Add more accepted real phase views, reject weak views, then rerun mono calibration and readiness."
        ),
        recommended_actions=result.get("recommended_actions", []),
    )


def stereo_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "real_phase_stereo_calibration",
            path,
            "Run `calibration_cli.py calibrate stereo-phase` after both mono calibrations and paired capture gates are ready.",
        )
    method = result.get("methods", {}).get("real_phase_stereo_reprojection", {})
    calibration = method.get("calibration", {})
    validation = method.get("validation", {})
    cross_validation = method.get("cross_validation", {})
    return stage(
        name="real_phase_stereo_calibration",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "valid_pairs": result.get("detection", {}).get("valid_pairs"),
            "requested_pairs": result.get("detection", {}).get("requested_pairs"),
            "rejected_pairs": result.get("detection", {}).get("rejected_pairs"),
            "stereo_rms_px": calibration.get("rms_px"),
            "heldout_rms_px": validation.get("reprojection_rms_px"),
            "cv_rms_px": cross_validation.get("reprojection_rms_px"),
            "baseline": calibration.get("baseline"),
        },
        failures=stereo_failures(result),
        warnings=[],
        next_action="Add/fix paired left-right views and rerun stereo validation.",
        recommended_actions=result.get("recommended_actions", []),
    )


def scorecard_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "route_scorecard",
            path,
            "Run `calibration_cli.py route scorecard` after route evidence has been generated.",
        )
    open_coverage = [
        item.get("route_item")
        for item in result.get("route_coverage", [])
        if item.get("status") != "covered"
    ]
    missing = result.get("missing_sources", [])
    accepted = not missing
    return stage(
        name="route_scorecard",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=accepted,
        summary={
            "rows": len(result.get("rows", [])),
            "missing_sources": len(missing),
            "open_coverage": open_coverage,
        },
        failures=[f"{item.get('stage')}:{item.get('label')}" for item in missing],
        warnings=[f"open coverage: {item}" for item in open_coverage],
        next_action="Generate the missing experiment evidence, then rerun scorecard.",
        recommended_actions=result.get("recommended_actions", []),
    )


def algorithm_matrix_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "algorithm_route_matrix",
            path,
            "Run `calibration_cli.py route algorithm-matrix` after route scorecard generation.",
        )
    gaps = result.get("gaps", [])
    status_by_item = {
        item.get("route_item"): item.get("status")
        for item in result.get("matrix", [])
    }
    return stage(
        name="algorithm_route_matrix",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=result.get("status") == "ready",
        summary={
            "scorecard_rows": result.get("scorecard_rows"),
            "matrix_items": len(result.get("matrix", [])),
            "gaps": len(gaps),
            "status_by_item": status_by_item,
        },
        failures=[f"{item.get('route_item')}: {item.get('gap')}" for item in gaps],
        warnings=[],
        next_action="Generate the missing algorithm evidence, then rerun scorecard and algorithm matrix.",
        recommended_actions=result.get("recommended_actions", []),
    )


def readiness_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "route_readiness",
            path,
            "Run `calibration_cli.py route readiness` after scorecard generation.",
        )
    blockers = result.get("blockers", [])
    warnings = result.get("warnings", [])
    return stage(
        name="route_readiness",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=result.get("status") == "ready",
        summary={
            "blockers": len(blockers),
            "warnings": len(warnings),
            "open_closure_steps": len(open_closure_steps(result)),
            "limits": result.get("limits", {}),
        },
        failures=[f"{item.get('name')}: {item.get('evidence')}" for item in blockers],
        warnings=[f"{item.get('name')}: {item.get('evidence')}" for item in warnings],
        next_action="Follow readiness next_actions and rerun route_scorecard plus route_readiness.",
        recommended_actions=result.get("recommended_actions", []),
    )


def package_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "final_calibration_package",
            path,
            "Run `calibration_cli.py package export` after readiness passes.",
        )
    return stage(
        name="final_calibration_package",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "readiness": result.get("readiness", {}).get("status"),
            "left_views": result.get("quality", {}).get("left_mono", {}).get("valid_views"),
            "right_views": result.get("quality", {}).get("right_mono", {}).get("valid_views"),
            "stereo_pairs": result.get("quality", {}).get("stereo", {}).get("valid_pairs"),
            "baseline": result.get("stereo", {}).get("baseline"),
        },
        failures=result.get("failures", []),
        warnings=[],
        next_action="Fix package failures or rerun `calibration_cli.py package export`.",
        recommended_actions=result.get("recommended_actions", []),
    )


def package_verification_stage(path: Path) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return missing_stage(
            "final_package_verification",
            path,
            "Run `calibration_cli.py package verify` after final package export.",
        )
    artifact_failures = [
        f"{name}: {','.join(item.get('current_failures', []))}"
        for name, item in result.get("artifacts", {}).items()
        if not item.get("current_accepted")
    ]
    return stage(
        name="final_package_verification",
        path=path,
        status=str(result.get("status", "unknown")),
        accepted=bool(result.get("accepted")),
        summary={
            "package_status": result.get("package_status"),
            "readiness": result.get("readiness_status"),
            "artifacts": len(result.get("artifacts", {})),
        },
        failures=list(result.get("failures", [])) + artifact_failures,
        warnings=[],
        next_action="Fix missing or corrupted package artifacts, then rerun `calibration_cli.py package verify`.",
        recommended_actions=result.get("recommended_actions", []),
    )


def stage(
    name: str,
    path: Path,
    status: str,
    accepted: bool,
    summary: dict[str, Any],
    failures: list[Any],
    warnings: list[Any],
    next_action: str,
    recommended_actions: list[Any] | None = None,
) -> dict[str, Any]:
    return PhaseRouteHandoffStage(
        name=name,
        path=str(path),
        exists=True,
        status=status,
        accepted=bool(accepted),
        summary=summary,
        failures=format_items(failures),
        warnings=format_items(warnings),
        next_action=next_action,
        recommended_actions=format_items(recommended_actions or []),
    ).to_json_dict()


def missing_stage(name: str, path: Path, next_action: str) -> dict[str, Any]:
    return PhaseRouteHandoffStage(
        name=name,
        path=str(path),
        exists=False,
        status="missing",
        accepted=False,
        summary={},
        failures=[f"missing report: {path}"],
        warnings=[],
        next_action=next_action,
        recommended_actions=[],
    ).to_json_dict()


def not_required_stage(name: str, path: Path, reason: str) -> dict[str, Any]:
    return PhaseRouteHandoffStage(
        name=name,
        path=str(path),
        exists=path.exists(),
        status="not_required",
        accepted=True,
        summary={"reason": reason},
        failures=[],
        warnings=[],
        next_action="No action needed for this route mode.",
        recommended_actions=[],
    ).to_json_dict()


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def batch_build_warnings(result: dict[str, Any]) -> list[str]:
    warnings = []
    for side in ("left", "right"):
        for view in result.get(side, {}).get("views", []):
            view_warnings = view.get("warnings", [])
            if view_warnings:
                warnings.append(f"{side}/{view.get('name')}: " + "; ".join(map(str, view_warnings)))
            if not view.get("accepted", False):
                warnings.append(f"{side}/{view.get('name')} rejected: {view.get('reason')}")
    return warnings


def batch_gate_recommended_actions(result: dict[str, Any]) -> list[str]:
    actions = []
    for view in result.get("views", []):
        if view.get("accepted"):
            continue
        prefix = f"{view.get('name')}: "
        for action in view.get("recommended_actions", []):
            actions.append(prefix + str(action))
    return actions


def coverage_summary(coverage: dict[str, Any]) -> dict[str, Any]:
    if not coverage:
        return {}
    return {
        key: {
            "center_span_x": value.get("center_span_x"),
            "center_span_y": value.get("center_span_y"),
            "area_range_ratio": value.get("area_range_ratio"),
            "perspective_skew_max": value.get("perspective_skew_max"),
        }
        for key, value in coverage.items()
        if isinstance(value, dict)
    }


def mono_failures(result: dict[str, Any]) -> list[str]:
    failures = []
    if not result.get("accepted"):
        failures.append(str(result.get("reason") or "mono calibration rejected"))
    for item in result.get("rejected", []):
        failures.append(f"{item.get('path')}: {item.get('reason')}")
    return failures


def stereo_failures(result: dict[str, Any]) -> list[str]:
    failures = []
    if not result.get("accepted"):
        failures.append(str(result.get("reason") or "stereo calibration rejected"))
    for item in result.get("rejected", []):
        failures.append(f"{item.get('left_path')} / {item.get('right_path')}: {item.get('reason')}")
    return failures


def first_blocking_stage(stages: list[dict[str, Any]]) -> str:
    route_target = route_failed_step_name(stages)
    if route_target:
        return route_target
    for item in stages:
        if not item["accepted"]:
            return str(item["name"])
    return "none"


def operator_actions(stages: list[dict[str, Any]], readiness: dict[str, Any] | None) -> list[str]:
    actions = []
    route_target = route_failed_step_name(stages)
    first = stage_by_name(stages, route_target) if route_target else next((item for item in stages if not item["accepted"]), None)
    if first is not None:
        actions.append(f"{first['name']}: {first['next_action']}")
        actions.extend(
            f"{first['name']}: {action}"
            for action in first.get("recommended_actions", [])
        )
    if readiness:
        actions.extend(readiness.get("next_actions", []))
        actions.extend(closure_actions(readiness))
    seen = set()
    deduped = []
    for action in actions:
        if action in seen:
            continue
        seen.add(action)
        deduped.append(action)
    return deduped


def closure_actions(readiness: dict[str, Any]) -> list[str]:
    open_items = open_closure_steps(readiness)
    if not open_items:
        return []
    first = open_items[0]
    return [f"closure:{first.get('name')}: {first.get('command')}"]


def open_closure_steps(readiness: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in readiness.get("closure_plan", []) if item.get("status") != "closed"]


def route_failed_step_name(stages: list[dict[str, Any]]) -> str:
    if not stages or stages[0]["name"] != "route_run" or stages[0]["accepted"]:
        return ""
    failed = stages[0].get("summary", {}).get("failed_steps", [])
    if not failed:
        return ""
    return str(failed[0].get("name") or "")


def stage_by_name(stages: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    if not name:
        return None
    for item in stages:
        if item["name"] == name:
            return item
    return None


def max_optional(values: Any) -> float | None:
    filtered = [float(value) for value in values if value is not None]
    return max(filtered) if filtered else None


def format_items(items: list[Any]) -> list[str]:
    formatted = []
    for item in items:
        if isinstance(item, str):
            formatted.append(item)
        elif isinstance(item, dict):
            formatted.append(format_dict_item(item))
        else:
            formatted.append(str(item))
    return formatted


def format_dict_item(item: dict[str, Any]) -> str:
    for fields in (
        ("scope", "check", "message"),
        ("camera", "check", "message"),
        ("name", "evidence"),
        ("path", "reason"),
    ):
        values = [item.get(field) for field in fields if item.get(field) is not None]
        if values:
            return ": ".join(str(value) for value in values)
    return json.dumps(item, sort_keys=True)


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Capture Route Handoff",
        "",
        f"- status: {report['status']}",
        f"- next stage: {report['next_stage']}",
        f"- runs root: {report['runs_root']}",
        "",
        "## Operator Actions",
        "",
    ]
    if report["operator_actions"]:
        lines.extend(f"- {action}" for action in report["operator_actions"])
    else:
        lines.append("- No remaining route blockers were found.")
    lines.extend(
        [
            "",
            "## Stage Status",
            "",
            "| stage | exists | status | accepted | key summary | failures | warnings |",
            "|---|---:|---|---:|---|---:|---:|",
        ]
    )
    for item in report["stages"]:
        lines.append(
            "| "
            + " | ".join(
                [
                    item["name"],
                    str(item["exists"]),
                    item["status"],
                    str(item["accepted"]),
                    inline_summary(item["summary"]),
                    str(len(item["failures"])),
                    str(len(item["warnings"])),
                ]
            )
            + " |"
        )
    for item in report["stages"]:
        if not item["failures"] and not item["warnings"] and not item.get("recommended_actions"):
            continue
        lines.extend(["", f"## {item['name']}", ""])
        if item["failures"]:
            lines.append("Failures:")
            lines.extend(f"- {failure}" for failure in item["failures"][:20])
        if item["warnings"]:
            lines.append("Warnings:")
            lines.extend(f"- {warning}" for warning in item["warnings"][:20])
        if item.get("recommended_actions"):
            lines.append("Recommended actions:")
            lines.extend(f"- {action}" for action in item["recommended_actions"][:20])
    lines.append("")
    lines.append(
        "Interpretation: this handoff is an operator map over existing route artifacts; it does not replace the strict readiness gate."
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def inline_summary(summary: dict[str, Any]) -> str:
    if not summary:
        return ""
    parts = []
    for key, value in summary.items():
        if isinstance(value, (dict, list)):
            if value:
                parts.append(f"{key}={json.dumps(value, sort_keys=True)[:90]}")
        elif value is not None:
            parts.append(f"{key}={format_value(value)}")
    return "; ".join(parts[:5])


def format_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)
