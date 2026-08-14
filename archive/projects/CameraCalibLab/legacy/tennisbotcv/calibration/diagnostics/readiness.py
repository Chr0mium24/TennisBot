from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


def build_readiness_report(
    runs_root: Path,
    scorecard_path: Path,
    allow_self_test_capture: bool,
    max_validation_rms_px: float,
    max_cv_rms_px: float,
    max_stereo_rms_px: float,
    required_source_roots: list[Path] | None = None,
) -> dict[str, Any]:
    required_roots = dedupe_paths([runs_root] + [Path(root) for root in (required_source_roots or [])])
    scorecard = load_json(scorecard_path)
    gates: list[dict[str, Any]] = []
    gates.append(scorecard_gate(scorecard_path, scorecard))
    gates.extend(route_coverage_gates(scorecard))
    gates.append(stage_ready_gate(scorecard, "target_asset_gate", "target_asset_gate_ready"))
    gates.append(capture_gate(scorecard, allow_self_test_capture))
    degradation_path = first_existing_path(required_roots, "phase_capture_degradation_gate_sweep/result.json")
    degradation_result = load_json(degradation_path)
    gates.append(capture_degradation_gate(degradation_path, degradation_result))
    motion_policy = motion_blur_rejection_policy_gate(degradation_result)
    gates.append(motion_policy)
    gates.append(validation_gate(scorecard, max_validation_rms_px))
    gates.append(cross_validation_gate(scorecard, max_cv_rms_px))
    gates.append(stereo_validation_gate(scorecard, max_stereo_rms_px))
    gates.append(
        sweep_acceptance_gate(
            first_existing_path(required_roots, "phase_reprojection_validation_sweep/result.json"),
            motion_rejection_policy_ready=motion_policy["status"] == "pass",
        )
    )
    gates.append(
        motion_sweep_gate(
            first_existing_path(required_roots, "phase_reprojection_motion_strength_sweep/result.json"),
            motion_rejection_policy_ready=motion_policy["status"] == "pass",
        )
    )
    gates.append(pose_coverage_gate(scorecard))
    blockers = [gate for gate in gates if gate["severity"] == "blocker" and gate["status"] != "pass"]
    warnings = [gate for gate in gates if gate["severity"] == "warning" and gate["status"] != "pass"]
    next_action_items = next_actions(blockers, warnings)
    closure_items = closure_plan(
        runs_root=runs_root,
        scorecard_path=scorecard_path,
        scorecard=scorecard,
        gates=gates,
        required_source_roots=required_roots,
        max_validation_rms_px=max_validation_rms_px,
        max_cv_rms_px=max_cv_rms_px,
        max_stereo_rms_px=max_stereo_rms_px,
    )
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready" if not blockers else "blocked",
        "runs_root": str(runs_root),
        "required_source_roots": [str(root) for root in required_roots],
        "scorecard_path": str(scorecard_path),
        "limits": {
            "allow_self_test_capture": bool(allow_self_test_capture),
            "max_validation_rms_px": float(max_validation_rms_px),
            "max_cv_rms_px": float(max_cv_rms_px),
            "max_stereo_rms_px": float(max_stereo_rms_px),
        },
        "gates": gates,
        "blockers": blockers,
        "warnings": warnings,
        "next_actions": next_action_items,
        "closure_plan": closure_items,
    }
    report["recommended_actions"] = readiness_recommended_actions(next_action_items, closure_items)
    return report


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def first_existing_path(roots: list[Path], relative_path: str) -> Path:
    candidates = [root / relative_path for root in roots]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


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


def required_source_root_args(runs_root: Path, required_source_roots: list[Path]) -> str:
    args = []
    for root in required_source_roots:
        if root == runs_root:
            continue
        args.append(f"--required-source-root {root}")
    return " ".join(args)


def gate(
    name: str,
    status: str,
    severity: str,
    evidence: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "severity": severity,
        "evidence": evidence,
        "details": details or {},
    }


def scorecard_gate(scorecard_path: Path, scorecard: dict[str, Any] | None) -> dict[str, Any]:
    if scorecard is None:
        return gate("scorecard_exists", "fail", "blocker", f"missing scorecard: {scorecard_path}")
    missing = scorecard.get("missing_sources", [])
    if missing:
        return gate(
            "scorecard_sources_complete",
            "fail",
            "blocker",
            f"scorecard has {len(missing)} missing sources",
            {"missing_sources": missing},
        )
    return gate("scorecard_sources_complete", "pass", "blocker", "scorecard exists and has no missing sources")


def route_coverage_gates(scorecard: dict[str, Any] | None) -> list[dict[str, Any]]:
    if scorecard is None:
        return [gate("route_coverage", "fail", "blocker", "scorecard unavailable")]
    gates = []
    for item in scorecard.get("route_coverage", []):
        name = "coverage_" + slug(item["route_item"])
        if item["route_item"] == "Remaining validation":
            status = "pass" if item["status"] != "open" else "fail"
            gates.append(gate(name, status, "blocker", item["evidence"], item))
        else:
            status = "pass" if item["status"] == "covered" else "fail"
            gates.append(gate(name, status, "blocker", item["evidence"], item))
    return gates


def stage_ready_gate(scorecard: dict[str, Any] | None, stage: str, name: str) -> dict[str, Any]:
    rows = rows_for_stage(scorecard, stage)
    ready = [row for row in rows if row.get("status") == "ready"]
    if ready:
        best = ready[0]
        return gate(name, "pass", "blocker", f"{stage} has ready row: {best.get('source')}", best)
    return gate(name, "fail", "blocker", f"{stage} has no ready rows", {"rows": rows})


def capture_gate(scorecard: dict[str, Any] | None, allow_self_test_capture: bool) -> dict[str, Any]:
    rows = rows_for_stage(scorecard, "capture_sequence_gate")
    ready = [row for row in rows if row.get("status") == "ready"]
    if not ready:
        return gate("real_capture_sequence_gate", "fail", "blocker", "no ready capture sequence gate rows", {"rows": rows})
    ready_details = [capture_row_details(row) for row in ready]
    real_ready = [item for item in ready_details if item["path_source"] != "manifest_asset_frames"]
    details = real_ready[0] if real_ready else ready_details[0]
    path_source = details["path_source"]
    if path_source == "manifest_asset_frames" and not allow_self_test_capture:
        return gate(
            "real_capture_sequence_gate",
            "fail",
            "blocker",
            "capture gate only used manifest asset self-test; real camera capture sequence is still missing",
            details,
        )
    return gate("real_capture_sequence_gate", "pass", "blocker", f"capture sequence gate accepted from {path_source}", details)


def capture_row_details(row: dict[str, Any]) -> dict[str, Any]:
    result = load_json(Path(row["path"]))
    path_source = (result or {}).get("path_source", "")
    contrast = (result or {}).get("phase_contrast_check", {}).get("median_contrast_ratio")
    balance = (result or {}).get("phase_contrast_check", {}).get("axis_balance_ratio")
    return {
        "row": row,
        "path_source": path_source,
        "phase_contrast_ratio": contrast,
        "axis_balance_ratio": balance,
    }


def capture_degradation_gate(path: Path, result: dict[str, Any] | None = None) -> dict[str, Any]:
    if result is None:
        result = load_json(path)
    if result is None:
        return gate("capture_degradation_rejection_gate", "fail", "blocker", f"missing degraded capture gate sweep: {path}")
    if result.get("accepted"):
        rejected = [
            row["name"]
            for row in result.get("scenarios", [])
            if not row.get("expected_accepted") and not row.get("observed_accepted")
        ]
        return gate(
            "capture_degradation_rejection_gate",
            "pass",
            "blocker",
            "synthetic degraded capture sequences were rejected as expected: " + ", ".join(rejected),
            result,
        )
    failures = [
        row["name"]
        for row in result.get("scenarios", [])
        if not row.get("matched_expectation")
    ]
    return gate(
        "capture_degradation_rejection_gate",
        "fail",
        "blocker",
        "capture degradation gate did not match expectations: " + ", ".join(failures),
        result,
    )


def motion_blur_rejection_policy_gate(result: dict[str, Any] | None) -> dict[str, Any]:
    required = {
        "motion_x_5",
        "motion_y_5",
        "motion_x_8",
        "motion_y_8",
        "motion_x_12",
        "motion_y_12",
        "motion_x_31",
        "motion_y_31",
    }
    if result is None:
        return gate(
            "motion_blur_rejection_policy",
            "fail",
            "blocker",
            "motion rejection policy has no degraded capture sweep evidence",
        )
    rows = {row.get("name"): row for row in result.get("scenarios", [])}
    missing = sorted(name for name in required if name not in rows)
    not_rejected = sorted(
        name
        for name in required
        if name in rows and (rows[name].get("observed_accepted") or not rows[name].get("matched_expectation"))
    )
    if missing or not_rejected:
        return gate(
            "motion_blur_rejection_policy",
            "fail",
            "blocker",
            "motion blur rejection policy is not proven by the degraded capture sweep",
            {"missing": missing, "not_rejected": not_rejected, "required": sorted(required)},
        )
    return gate(
        "motion_blur_rejection_policy",
        "pass",
        "blocker",
        "motion-blurred phase captures are handled by rejection at the capture gate, not by accepting compensation",
        {"rejected_motion_scenarios": sorted(required)},
    )


def validation_gate(scorecard: dict[str, Any] | None, max_validation_rms_px: float) -> dict[str, Any]:
    rows = [
        row
        for row in rows_for_stage(scorecard, "multiview_validation")
        if row.get("status") == "ready"
        and row.get("validation_reprojection_rms_px") is not None
        and is_real_phase_validation_row(row)
    ]
    if not rows:
        return gate(
            "real_heldout_validation_gate",
            "fail",
            "blocker",
            "no ready real held-out validation row from `calibration_cli.py calibrate mono-phase`",
        )
    best = min(rows, key=lambda row: float(row["validation_reprojection_rms_px"]))
    value = float(best["validation_reprojection_rms_px"])
    status = "pass" if value <= max_validation_rms_px else "fail"
    return gate(
        "real_heldout_validation_gate",
        status,
        "blocker",
        f"best real held-out validation RMS={value:.6f}px, limit={max_validation_rms_px:.6f}px",
        best,
    )


def cross_validation_gate(scorecard: dict[str, Any] | None, max_cv_rms_px: float) -> dict[str, Any]:
    rows = [
        row
        for row in rows_for_stage(scorecard, "multiview_cross_validation")
        if row.get("status") == "ready"
        and row.get("cross_validation_reprojection_rms_px") is not None
        and is_real_phase_validation_row(row)
    ]
    if not rows:
        return gate(
            "real_cross_validation_gate",
            "fail",
            "blocker",
            "no ready real cross-validation row from `calibration_cli.py calibrate mono-phase`",
        )
    best = min(rows, key=lambda row: float(row["cross_validation_reprojection_rms_px"]))
    value = float(best["cross_validation_reprojection_rms_px"])
    status = "pass" if value <= max_cv_rms_px else "fail"
    return gate(
        "real_cross_validation_gate",
        status,
        "blocker",
        f"best real cross-validation RMS={value:.6f}px, limit={max_cv_rms_px:.6f}px",
        best,
    )


def stereo_validation_gate(scorecard: dict[str, Any] | None, max_stereo_rms_px: float) -> dict[str, Any]:
    rows = [
        row
        for row in rows_for_stage(scorecard, "stereo_validation")
        if row.get("status") == "ready"
        and row.get("validation_reprojection_rms_px") is not None
        and row.get("cross_validation_reprojection_rms_px") is not None
    ]
    if not rows:
        return gate(
            "real_stereo_validation_gate",
            "fail",
            "blocker",
            "no ready real stereo validation row from `calibration_cli.py calibrate stereo-phase`",
        )
    best = min(rows, key=lambda row: float(row["validation_reprojection_rms_px"]))
    validation_value = float(best["validation_reprojection_rms_px"])
    cv_value = float(best["cross_validation_reprojection_rms_px"])
    status = "pass" if validation_value <= max_stereo_rms_px and cv_value <= max_stereo_rms_px else "fail"
    return gate(
        "real_stereo_validation_gate",
        status,
        "blocker",
        f"best real stereo validation RMS={validation_value:.6f}px, CV RMS={cv_value:.6f}px, limit={max_stereo_rms_px:.6f}px",
        best,
    )


def sweep_acceptance_gate(path: Path, motion_rejection_policy_ready: bool) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return gate("multi_scenario_sweep_gate", "fail", "blocker", f"missing sweep result: {path}")
    acceptance = result.get("acceptance", {})
    if acceptance.get("accepted"):
        return gate("multi_scenario_sweep_gate", "pass", "blocker", "all multi-scenario sweep gates accepted", acceptance)
    failed = failed_scenarios(acceptance)
    non_motion_failed = [scenario for scenario in failed if not is_motion_scenario(scenario)]
    if motion_rejection_policy_ready and failed and not non_motion_failed:
        return gate(
            "multi_scenario_sweep_gate",
            "pass",
            "blocker",
            "non-motion sweep scenarios accepted; motion scenario is covered by capture rejection policy: "
            + ", ".join(failed),
            acceptance,
        )
    return gate(
        "multi_scenario_sweep_gate",
        "fail",
        "blocker",
        "one or more multi-scenario sweep gates failed: " + ", ".join(failed),
        acceptance,
    )


def motion_sweep_gate(path: Path, motion_rejection_policy_ready: bool) -> dict[str, Any]:
    result = load_json(path)
    if result is None:
        return gate("motion_strength_sweep_gate", "fail", "blocker", f"missing motion sweep result: {path}")
    acceptance = result.get("acceptance", {})
    if acceptance.get("accepted"):
        return gate("motion_strength_sweep_gate", "pass", "blocker", "motion strength sweep accepted", acceptance)
    if motion_rejection_policy_ready:
        return gate(
            "motion_strength_sweep_gate",
            "pass",
            "blocker",
            "motion compensation sweep remains diagnostic because motion-blurred captures are rejected before calibration",
            acceptance,
        )
    return gate(
        "motion_strength_sweep_gate",
        "fail",
        "blocker",
        "motion candidate scan still fails strict CV gate",
        acceptance,
    )


def pose_coverage_gate(scorecard: dict[str, Any] | None) -> dict[str, Any]:
    rows = [row for row in rows_for_stage(scorecard, "pose_coverage") if row.get("status") == "ready"]
    if not rows:
        return gate("pose_coverage_gate", "fail", "blocker", "no pose coverage evidence")
    best = min(rows, key=lambda row: float(row.get("fx_std_px") or 1e18))
    return gate("pose_coverage_gate", "pass", "warning", "pose coverage sensitivity has ready rows", best)


def rows_for_stage(scorecard: dict[str, Any] | None, stage: str) -> list[dict[str, Any]]:
    if scorecard is None:
        return []
    return [row for row in scorecard.get("rows", []) if row.get("stage") == stage]


def is_real_phase_validation_row(row: dict[str, Any]) -> bool:
    return str(row.get("source", "")).startswith("phase_capture_real")


def failed_scenarios(acceptance: dict[str, Any]) -> list[str]:
    return [
        scenario
        for scenario, payload in acceptance.get("scenarios", {}).items()
        if not payload.get("accepted")
    ]


def is_motion_scenario(scenario: str) -> bool:
    return "motion" in scenario


def next_actions(blockers: list[dict[str, Any]], warnings: list[dict[str, Any]]) -> list[str]:
    actions = []
    names = {item["name"] for item in blockers}
    if "real_capture_sequence_gate" in names:
        actions.append("Run `calibration_cli.py capture validate-sequence` on real camera-captured phase frames, not only manifest asset frames.")
    if "capture_degradation_rejection_gate" in names:
        actions.append("Fix `calibration_cli.py capture degradation-sweep` or capture thresholds so known low-contrast/motion/clipped sequences are rejected.")
    if "motion_blur_rejection_policy" in names:
        actions.append("Prove motion-blurred phase captures are rejected by the degraded capture sweep before treating motion compensation as diagnostic.")
    if "multi_scenario_sweep_gate" in names or "motion_strength_sweep_gate" in names:
        actions.append("Do not accept motion-blurred calibration views yet; reject them via capture contrast gate or improve the motion exposure/rolling-shutter model and rerun CV.")
    if "real_heldout_validation_gate" in names or "real_cross_validation_gate" in names:
        actions.append("Generate real phase held-out/CV evidence with `calibration_cli.py calibrate mono-phase`; synthetic validation rows do not satisfy readiness.")
    elif "coverage_Remaining_validation" in names:
        actions.append("Run `calibration_cli.py calibrate mono-phase` after real capture gates, then rerun scorecard/readiness to close real held-out/CV validation.")
    if "real_stereo_validation_gate" in names or "coverage_Real_stereo_phase_validation" in names:
        actions.append("Run `calibration_cli.py calibrate stereo-phase` on paired left/right phase capture gates to close stereo validation.")
    if warnings:
        actions.append("Review warning gates before final capture, especially pose coverage and parameter variance.")
    return actions


def readiness_recommended_actions(next_action_items: list[str], closure_items: list[dict[str, Any]]) -> list[str]:
    actions: list[str] = list(next_action_items)
    open_items = [item for item in closure_items if item.get("status") != "closed"]
    if open_items:
        first = open_items[0]
        command = first.get("command")
        if command:
            actions.append(f"closure:{first.get('name')}: {command}")
    return dedupe_strings(actions)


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


def closure_plan(
    runs_root: Path,
    scorecard_path: Path,
    scorecard: dict[str, Any] | None,
    gates: list[dict[str, Any]],
    max_validation_rms_px: float,
    max_cv_rms_px: float,
    max_stereo_rms_px: float,
    required_source_roots: list[Path] | None = None,
    session_dir: Path | None = None,
) -> list[dict[str, Any]]:
    gate_by_name = {item["name"]: item for item in gates}
    session_dir = session_dir or Path("captures/phase_sessions/session001")
    manifest = target_asset_manifest_path(scorecard)
    session_ready = capture_session_prepared(session_dir)
    route_runs_root = session_dir / "runs"
    route_scorecard_path = route_runs_root / "route_scorecard" / "scorecard.json"
    required_source_args = required_source_root_args(route_runs_root, required_source_roots or [runs_root])
    return [
        closure_item(
            name="plan_or_prepare_real_capture_session",
            status="closed" if gate_passed(gate_by_name, "real_capture_sequence_gate") or session_ready else "open",
            closes=["real_capture_sequence_gate"],
            required_artifacts=[
                str(session_dir / "capture_plan.json"),
                str(session_dir / "left" / "view001"),
                str(session_dir / "right" / "view001"),
            ],
            command=(
                "uv run python scripts/calibration/calibration_cli.py capture plan-session "
                f"--output {session_dir} --manifest {manifest} --views 12"
            ),
            evidence=(
                f"capture session prepared: {session_dir}"
                if session_ready
                else gate_evidence(gate_by_name, "real_capture_sequence_gate")
            ),
        ),
        closure_item(
            name="run_real_phase_capture_route",
            status="closed"
            if gate_passed(gate_by_name, "real_capture_sequence_gate")
            and gate_passed(gate_by_name, "real_heldout_validation_gate")
            and gate_passed(gate_by_name, "real_cross_validation_gate")
            and gate_passed(gate_by_name, "real_stereo_validation_gate")
            else "open",
            closes=[
                "real_capture_sequence_gate",
                "real_heldout_validation_gate",
                "real_cross_validation_gate",
                "real_stereo_validation_gate",
                "coverage_Remaining_validation",
                "coverage_Real_stereo_phase_validation",
            ],
            required_artifacts=[
                str(route_runs_root / "phase_capture_sequences_left" / "result.json"),
                str(route_runs_root / "phase_capture_sequences_right" / "result.json"),
                str(route_runs_root / "phase_capture_real_calibration_left" / "result.json"),
                str(route_runs_root / "phase_capture_real_calibration_right" / "result.json"),
                str(route_runs_root / "phase_capture_stereo_calibration" / "result.json"),
            ],
            command=(
                "uv run python scripts/calibration/calibration_cli.py route run "
                f"--session-dir {session_dir} --manifest {manifest}"
            ),
            evidence=combined_evidence(
                gate_by_name,
                [
                    "real_capture_sequence_gate",
                    "real_heldout_validation_gate",
                    "real_cross_validation_gate",
                    "real_stereo_validation_gate",
                ],
            ),
        ),
        closure_item(
            name="refresh_scorecard_and_readiness",
            status="closed"
            if gate_passed(gate_by_name, "coverage_Remaining_validation")
            and gate_passed(gate_by_name, "coverage_Real_stereo_phase_validation")
            else "open",
            closes=["coverage_Remaining_validation", "coverage_Real_stereo_phase_validation"],
            required_artifacts=[
                str(route_scorecard_path),
                str(route_runs_root / "algorithm_route_matrix" / "matrix.json"),
                str(route_runs_root / "route_readiness" / "readiness.json"),
            ],
            command=(
                "uv run python scripts/calibration/calibration_cli.py route scorecard "
                f"--runs-root {route_runs_root} --output {route_runs_root / 'route_scorecard'} "
                f"{required_source_args} && "
                "uv run python scripts/calibration/calibration_cli.py route algorithm-matrix "
                f"--runs-root {route_runs_root} --scorecard {route_scorecard_path} "
                f"--output {route_runs_root / 'algorithm_route_matrix'} {required_source_args} && "
                "uv run python scripts/calibration/calibration_cli.py route readiness "
                f"--runs-root {route_runs_root} --scorecard {route_scorecard_path} "
                f"{required_source_args} "
                f"--output {route_runs_root / 'route_readiness'} --max-validation-rms {max_validation_rms_px:g} "
                f"--max-cv-rms {max_cv_rms_px:g} --max-stereo-rms {max_stereo_rms_px:g}"
            ),
            evidence=combined_evidence(
                gate_by_name,
                ["coverage_Remaining_validation", "coverage_Real_stereo_phase_validation"],
            ),
        ),
        closure_item(
            name="export_final_calibration_package",
            status="closed" if all_required_gates_passed(gate_by_name) else "open",
            closes=["final_calibration_package", "final_package_verification"],
            required_artifacts=[
                str(route_runs_root / "phase_calibration_package" / "package.json"),
                str(route_runs_root / "phase_calibration_package" / "stereo_calibration.json"),
                str(route_runs_root / "phase_calibration_package" / "verification" / "result.json"),
            ],
            command=(
                "uv run python scripts/calibration/calibration_cli.py package export "
                f"--runs-root {route_runs_root} --output {route_runs_root / 'phase_calibration_package'} && "
                "uv run python scripts/calibration/calibration_cli.py package verify "
                f"--package-dir {route_runs_root / 'phase_calibration_package'} "
                f"--output {route_runs_root / 'phase_calibration_package' / 'verification'}"
            ),
            evidence="all readiness blocker gates pass" if all_required_gates_passed(gate_by_name) else "readiness blockers remain",
        ),
    ]


def capture_session_prepared(session_dir: Path) -> bool:
    plan_path = session_dir / "capture_plan.json"
    if not plan_path.exists():
        return False
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    views = plan.get("views", [])
    if not views:
        return False
    for view in views:
        left_dir = view.get("left_dir")
        right_dir = view.get("right_dir")
        if not left_dir or not right_dir:
            return False
        if not (session_dir / str(left_dir)).is_dir():
            return False
        if not (session_dir / str(right_dir)).is_dir():
            return False
    return True


def closure_item(
    name: str,
    status: str,
    closes: list[str],
    required_artifacts: list[str],
    command: str,
    evidence: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "closes": closes,
        "required_artifacts": required_artifacts,
        "command": command,
        "evidence": evidence,
    }


def gate_passed(gate_by_name: dict[str, dict[str, Any]], name: str) -> bool:
    return gate_by_name.get(name, {}).get("status") == "pass"


def gate_evidence(gate_by_name: dict[str, dict[str, Any]], name: str) -> str:
    gate_payload = gate_by_name.get(name)
    if not gate_payload:
        return f"{name} not evaluated"
    return str(gate_payload.get("evidence", ""))


def combined_evidence(gate_by_name: dict[str, dict[str, Any]], names: list[str]) -> str:
    return "; ".join(f"{name}: {gate_evidence(gate_by_name, name)}" for name in names)


def all_required_gates_passed(gate_by_name: dict[str, dict[str, Any]]) -> bool:
    return all(
        item.get("severity") != "blocker" or item.get("status") == "pass"
        for item in gate_by_name.values()
    )


def target_asset_manifest_path(scorecard: dict[str, Any] | None) -> Path:
    default = Path("runs/calibration_precision_rehearsal/phase_target_assets_smoke/manifest.json")
    for row in rows_for_stage(scorecard, "target_asset_gate"):
        result_path = row.get("path")
        if not result_path:
            continue
        result = load_json(Path(result_path))
        manifest_path = (result or {}).get("manifest_path")
        if manifest_path:
            return Path(manifest_path)
    return default


def slug(value: str) -> str:
    return "".join(character if character.isalnum() else "_" for character in value).strip("_")


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Calibration Route Readiness",
        "",
        f"- status: {report['status']}",
        f"- blockers: {len(report['blockers'])}",
        f"- warnings: {len(report['warnings'])}",
        "",
        "## Gates",
        "",
        "| gate | status | severity | evidence |",
        "|---|---|---|---|",
    ]
    for item in report["gates"]:
        lines.append(
            "| "
            + " | ".join([item["name"], item["status"], item["severity"], item["evidence"]])
            + " |"
        )
    lines.extend(["", "## Next Actions", ""])
    if report["next_actions"]:
        for action in report["next_actions"]:
            lines.append(f"- {action}")
    else:
        lines.append("- No readiness blockers remain.")
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {action}" for action in report["recommended_actions"])
    lines.extend(
        [
            "",
            "## Closure Plan",
            "",
            "| step | status | closes | required artifacts | command |",
            "|---|---|---|---|---|",
        ]
    )
    for item in report.get("closure_plan", []):
        lines.append(
            "| "
            + " | ".join(
                [
                    item["name"],
                    item["status"],
                    ", ".join(item["closes"]),
                    "<br>".join(item["required_artifacts"]),
                    item["command"],
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("Interpretation: readiness is stricter than the route scorecard; smoke-test coverage alone does not make the real calibration route complete.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
