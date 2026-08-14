from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from camera_calib_lab.contracts.phase_route import PhaseRouteHandoff, PhaseRouteReadiness, PhaseRouteScorecard
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.routes.phase_reprojection.fullboard import (
    PhaseFullBoardPhotometricConfig,
    run_phase_fullboard_photometric_route,
)
from camera_calib_lab.routes.phase_reprojection.route import (
    PhaseReprojectionRouteConfig,
    PhaseReprojectionSweepConfig,
    run_phase_reprojection_route,
    run_phase_reprojection_sweep,
)


@dataclass(frozen=True)
class PhaseRouteScorecardConfig:
    route_id: str = "phase_route_scorecard"
    route_config: PhaseReprojectionRouteConfig = field(default_factory=PhaseReprojectionRouteConfig)
    sweep_config: PhaseReprojectionSweepConfig = field(default_factory=PhaseReprojectionSweepConfig)
    fullboard_config: PhaseFullBoardPhotometricConfig = field(default_factory=PhaseFullBoardPhotometricConfig)
    max_multiview_validation_rms_px: float = 0.002
    max_sweep_validation_rms_px: float = 0.002
    max_fullboard_grid_rms_px: float = 0.5
    min_sweep_improvement_ratio: float = 0.95


@dataclass(frozen=True)
class PhaseRouteScorecardRun:
    scorecard: PhaseRouteScorecard
    readiness: PhaseRouteReadiness
    handoff: PhaseRouteHandoff
    stage_outputs: dict[str, Any]


def run_phase_route_scorecard(
    config: PhaseRouteScorecardConfig,
    method_ids: tuple[str, ...],
) -> PhaseRouteScorecardRun:
    multiview = {method_id: run_phase_reprojection_route(config.route_config, method_id) for method_id in method_ids}
    sweep = run_phase_reprojection_sweep(config.sweep_config, method_ids)
    fullboard = {method_id: run_phase_fullboard_photometric_route(config.fullboard_config, method_id) for method_id in method_ids}
    scorecard = build_phase_route_scorecard(
        route_id=config.route_id,
        multiview={method: run.route_result.to_json_dict() for method, run in multiview.items()},
        sweep=sweep,
        fullboard={method: result.to_json_dict() for method, result in fullboard.items()},
        config=config,
    )
    readiness = build_phase_route_readiness(scorecard)
    handoff = build_phase_route_handoff(scorecard, readiness)
    return PhaseRouteScorecardRun(
        scorecard=scorecard,
        readiness=readiness,
        handoff=handoff,
        stage_outputs={
            "multiview": {method: run.route_result.to_json_dict() for method, run in multiview.items()},
            "sweep": sweep,
            "fullboard": {method: result.to_json_dict() for method, result in fullboard.items()},
        },
    )


def build_phase_route_scorecard(
    route_id: str,
    multiview: dict[str, dict[str, Any]],
    sweep: dict[str, Any],
    fullboard: dict[str, dict[str, Any]],
    config: PhaseRouteScorecardConfig,
) -> PhaseRouteScorecard:
    recommended_method = "phase.mono.photometric_candidate_reprojection"
    multiview_metrics = multiview.get(recommended_method, {}).get("metrics", {})
    fullboard_metrics = fullboard.get(recommended_method, {}).get("metrics", {})
    sweep_summary = sweep.get("summary", {}).get(recommended_method, {})
    metrics = {
        "multiview_validation_rms_px": multiview_metrics.get("held_out_validation_rms_px"),
        "multiview_calibration_rms_px": multiview_metrics.get("calibration_rms_px"),
        "sweep_validation_rms_px": sweep_summary.get("validation_rms_px"),
        "sweep_calibration_rms_px": sweep_summary.get("calibration_rms_px"),
        "sweep_validation_rms_ratio": sweep.get("acceptance", {}).get("validation_rms_ratio"),
        "fullboard_grid_validation_image_rms_px": fullboard_metrics.get("grid_validation_image_rms_px"),
        "fullboard_residual_rms": fullboard_metrics.get("fullboard_residual_rms"),
        "route_readiness_score": None,
    }
    gates = [
        gate(
            "multiview_route_ready",
            bool(multiview.get(recommended_method, {}).get("accepted")),
            multiview.get(recommended_method, {}).get("status"),
            "ready",
            "multiview route result is accepted",
        ),
        gate(
            "multiview_validation_rms",
            threshold_accept(metrics["multiview_validation_rms_px"], config.max_multiview_validation_rms_px),
            metrics["multiview_validation_rms_px"],
            config.max_multiview_validation_rms_px,
            "held-out multiview validation RMS is within the P0 threshold",
        ),
        gate(
            "validation_sweep_ready",
            bool(sweep.get("accepted")),
            sweep.get("status"),
            "ready",
            "route validation sweep acceptance passed",
        ),
        gate(
            "validation_sweep_rms",
            threshold_accept(metrics["sweep_validation_rms_px"], config.max_sweep_validation_rms_px),
            metrics["sweep_validation_rms_px"],
            config.max_sweep_validation_rms_px,
            "sweep validation RMS is within the P0 threshold",
        ),
        gate(
            "validation_sweep_improvement",
            ratio_accept(metrics["sweep_validation_rms_ratio"], config.min_sweep_improvement_ratio),
            metrics["sweep_validation_rms_ratio"],
            config.min_sweep_improvement_ratio,
            "photometric route improves over strict baseline in validation sweep",
        ),
        gate(
            "fullboard_photometric_ready",
            bool(fullboard.get(recommended_method, {}).get("accepted")),
            fullboard.get(recommended_method, {}).get("status"),
            "ready",
            "full-board photometric route result is accepted",
        ),
        gate(
            "fullboard_grid_consistency",
            threshold_accept(metrics["fullboard_grid_validation_image_rms_px"], config.max_fullboard_grid_rms_px),
            metrics["fullboard_grid_validation_image_rms_px"],
            config.max_fullboard_grid_rms_px,
            "full-board grid consistency is within the P0 threshold",
        ),
        gate(
            "route_artifacts_complete",
            all((multiview, sweep, fullboard)),
            {"multiview": bool(multiview), "sweep": bool(sweep), "fullboard": bool(fullboard)},
            {"multiview": True, "sweep": True, "fullboard": True},
            "all P0 route stage artifacts are present",
        ),
    ]
    accepted_count = sum(1 for item in gates if item["accepted"])
    metrics["route_readiness_score"] = accepted_count / max(1, len(gates))
    accepted = accepted_count == len(gates)
    return PhaseRouteScorecard(
        scorecard_id=f"{route_id}:scorecard",
        route_id=route_id,
        status=ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL,
        accepted=accepted,
        recommended_method=recommended_method,
        metrics=metrics,
        stage_rows=tuple(stage_rows(multiview, sweep, fullboard)),
        gates=tuple(gates),
        artifacts=(
            artifact_ref("phase_route_multiview_results.json", "multiview route stage results"),
            artifact_ref("phase_reprojection_validation_sweep.json", "validation sweep stage result"),
            artifact_ref("phase_route_fullboard_results.json", "full-board photometric stage results"),
        ),
    )


def build_phase_route_readiness(scorecard: PhaseRouteScorecard) -> PhaseRouteReadiness:
    blockers = tuple(gate for gate in scorecard.gates if not gate["accepted"])
    next_actions = tuple(action_for_blocker(blocker["name"]) for blocker in blockers)
    accepted = not blockers
    return PhaseRouteReadiness(
        readiness_id=f"{scorecard.route_id}:readiness",
        route_id=scorecard.route_id,
        status=ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL,
        accepted=accepted,
        blockers=blockers,
        warnings=(),
        next_actions=next_actions,
    )


def build_phase_route_handoff(scorecard: PhaseRouteScorecard, readiness: PhaseRouteReadiness) -> PhaseRouteHandoff:
    accepted = scorecard.accepted and readiness.accepted
    if accepted:
        summary = "P0 phase reprojection route is ready for handoff with multiview, sweep, and full-board evidence."
    else:
        summary = "P0 phase reprojection route is not ready for handoff; see readiness blockers."
    return PhaseRouteHandoff(
        handoff_id=f"{scorecard.route_id}:handoff",
        route_id=scorecard.route_id,
        status=ArtifactStatus.READY if accepted else ArtifactStatus.PARTIAL,
        accepted=accepted,
        summary=summary,
        recommended_method=scorecard.recommended_method,
        required_artifacts=scorecard.artifacts,
        next_actions=readiness.next_actions,
    )


def phase_route_handoff_markdown(
    scorecard: PhaseRouteScorecard,
    readiness: PhaseRouteReadiness,
    handoff: PhaseRouteHandoff,
) -> str:
    lines = [
        f"# {handoff.route_id} Handoff",
        "",
        f"- status: {handoff.status}",
        f"- accepted: {handoff.accepted}",
        f"- recommended method: {handoff.recommended_method}",
        f"- readiness score: {scorecard.metrics.get('route_readiness_score')}",
        "",
        "## Summary",
        "",
        handoff.summary,
        "",
        "## Gates",
        "",
        "| gate | accepted | value | threshold |",
        "| --- | --- | ---: | ---: |",
    ]
    for item in scorecard.gates:
        lines.append(f"| {item['name']} | {item['accepted']} | {item.get('value')} | {item.get('threshold')} |")
    lines.extend(["", "## Next Actions", ""])
    if readiness.next_actions:
        lines.extend(f"- {action}" for action in readiness.next_actions)
    else:
        lines.append("- No P0 blockers remain.")
    lines.extend(["", "## Required Artifacts", ""])
    lines.extend(f"- `{artifact['path']}`: {artifact['description']}" for artifact in handoff.required_artifacts)
    lines.append("")
    return "\n".join(lines)


def stage_rows(
    multiview: dict[str, dict[str, Any]],
    sweep: dict[str, Any],
    fullboard: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for method, payload in sorted(multiview.items()):
        rows.append(
            {
                "stage": "multiview",
                "method": method,
                "accepted": bool(payload.get("accepted")),
                "status": payload.get("status"),
                "metrics": payload.get("metrics", {}),
            }
        )
    for method, payload in sorted(sweep.get("summary", {}).items()):
        rows.append(
            {
                "stage": "validation_sweep",
                "method": method,
                "accepted": int(payload.get("accepted_runs", 0)) == int(payload.get("runs", -1)),
                "status": sweep.get("status"),
                "metrics": payload,
            }
        )
    for method, payload in sorted(fullboard.items()):
        rows.append(
            {
                "stage": "fullboard",
                "method": method,
                "accepted": bool(payload.get("accepted")),
                "status": payload.get("status"),
                "metrics": payload.get("metrics", {}),
            }
        )
    return rows


def gate(name: str, accepted: bool, value: Any, threshold: Any, description: str) -> dict[str, Any]:
    return {
        "name": name,
        "accepted": bool(accepted),
        "value": value,
        "threshold": threshold,
        "description": description,
    }


def artifact_ref(path: str, description: str) -> dict[str, str]:
    return {"path": path, "description": description}


def threshold_accept(value: Any, threshold: float) -> bool:
    return value is not None and float(value) <= float(threshold)


def ratio_accept(value: Any, threshold: float) -> bool:
    return value is not None and float(value) <= float(threshold)


def action_for_blocker(name: str) -> str:
    actions = {
        "multiview_route_ready": "Rerun the multiview phase reprojection route and inspect rejected route gates.",
        "multiview_validation_rms": "Improve multiview ROI refinement or reduce held-out validation RMS.",
        "validation_sweep_ready": "Rerun the validation sweep and inspect failed acceptance checks.",
        "validation_sweep_rms": "Improve sweep robustness across imaging scenarios.",
        "validation_sweep_improvement": "Check strict-vs-photometric ranking and candidate model selection.",
        "fullboard_photometric_ready": "Rerun full-board photometric optimization and inspect geometry/grid gates.",
        "fullboard_grid_consistency": "Improve full-board grid consistency or tune the photometric homography stage.",
        "route_artifacts_complete": "Regenerate missing P0 route stage artifacts.",
    }
    return actions.get(name, f"Inspect failed gate: {name}.")
