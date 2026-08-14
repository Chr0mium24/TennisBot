from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from camera_calib_lab.diagnostics.hardware_validation import (
    completion_audit_markdown,
    completion_audit_update_result,
    hardware_completion_bundle_markdown,
    hardware_evidence_markdown,
    hardware_status_markdown,
    hardware_status_report,
    hardware_validation_markdown,
    probe_hardware_environment,
    validate_completion_audit_evidence,
    validate_hardware_completion_bundle,
    validate_hardware_artifacts,
)
from camera_calib_lab.io.json_io import write_json


PIPELINE = "hardware"


@dataclass(frozen=True)
class HardwareEvidenceOutput:
    markdown: str
    accepted: bool


@dataclass(frozen=True)
class HardwareFinalizeOutput:
    status_result: dict[str, Any]
    audit_result: dict[str, Any]


def run_hardware_validate(
    *,
    probe_report_path: Path | None,
    capture_dir: Path,
    capture_audit_path: Path | None,
    calibration_dir: Path | None,
    comparison_dir: Path | None,
    phase_dir: Path | None,
    phase_comparison_dir: Path | None,
    min_accepted_views: int,
    min_phase_views: int,
    output_path: Path | None = None,
    markdown_output_path: Path | None = None,
) -> dict[str, Any]:
    result = validate_hardware_artifacts(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )
    if output_path is not None:
        write_json(output_path, result)
    if markdown_output_path is not None:
        write_text(markdown_output_path, hardware_validation_markdown(result))
    return result


def run_hardware_probe(output_path: Path | None = None) -> dict[str, Any]:
    result = probe_hardware_environment()
    if output_path is not None:
        write_json(output_path, result)
    return result


def run_hardware_status(
    *,
    probe_report_path: Path,
    capture_dir: Path,
    capture_audit_path: Path,
    calibration_dir: Path,
    comparison_dir: Path,
    phase_dir: Path,
    phase_comparison_dir: Path,
    validation_output: Path,
    evidence_output: Path,
    hardware_audit_output: Path,
    hardware_audit_markdown_output: Path,
    hardware_completion_output: Path,
    hardware_completion_markdown_output: Path,
    completion_audit_path: Path,
    completion_audit_output: Path,
    min_accepted_views: int,
    min_phase_views: int,
    output_path: Path | None = None,
    markdown_output_path: Path | None = None,
) -> dict[str, Any]:
    status_output = output_path or Path("runs/experiments/hardware_status.json")
    status_markdown_output = markdown_output_path or status_output.with_suffix(".md")
    result = hardware_status_report(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        validation_output=validation_output,
        evidence_output=evidence_output,
        status_output=status_output,
        status_markdown_output=status_markdown_output,
        hardware_audit_output=hardware_audit_output,
        hardware_audit_markdown_output=hardware_audit_markdown_output,
        hardware_completion_output=hardware_completion_output,
        hardware_completion_markdown_output=hardware_completion_markdown_output,
        completion_audit_path=completion_audit_path,
        completion_audit_output=completion_audit_output,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )
    if output_path is not None:
        write_json(output_path, result)
    if markdown_output_path is not None:
        write_text(markdown_output_path, hardware_status_markdown(result))
    return result


def render_hardware_evidence(
    *,
    validation_path: Path,
    status_path: Path | None = None,
    output_path: Path | None = None,
) -> HardwareEvidenceOutput:
    result = json.loads(validation_path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError(f"{validation_path} must contain a JSON object")
    status_result = json.loads(status_path.read_text(encoding="utf-8")) if status_path is not None else None
    if status_result is not None and not isinstance(status_result, dict):
        raise ValueError(f"{status_path} must contain a JSON object")
    markdown = hardware_evidence_markdown(
        result,
        validation_path=validation_path,
        status_result=status_result,
        status_path=status_path,
    )
    if output_path is not None:
        write_text(output_path, markdown)
    status_ok = True if status_result is None else status_result.get("accepted") is True
    return HardwareEvidenceOutput(markdown=markdown, accepted=result.get("accepted") is True and status_ok)


def run_hardware_finalize(
    *,
    probe_report_path: Path,
    capture_dir: Path,
    capture_audit_path: Path,
    calibration_dir: Path,
    comparison_dir: Path,
    phase_dir: Path,
    phase_comparison_dir: Path,
    validation_output: Path,
    evidence_output: Path,
    status_output: Path,
    status_markdown_output: Path,
    audit_output: Path,
    audit_markdown_output: Path,
    hardware_completion_output: Path,
    hardware_completion_markdown_output: Path,
    completion_audit_path: Path,
    completion_audit_output: Path,
    min_accepted_views: int,
    min_phase_views: int,
) -> HardwareFinalizeOutput:
    validation_result = validate_hardware_artifacts(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )
    write_json(validation_output, validation_result)
    write_text(validation_output.with_suffix(".md"), hardware_validation_markdown(validation_result))
    write_text(evidence_output, hardware_evidence_markdown(validation_result, validation_path=validation_output))
    status_result = _hardware_status_report_for_paths(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        validation_output=validation_output,
        evidence_output=evidence_output,
        status_output=status_output,
        status_markdown_output=status_markdown_output,
        audit_output=audit_output,
        audit_markdown_output=audit_markdown_output,
        hardware_completion_output=hardware_completion_output,
        hardware_completion_markdown_output=hardware_completion_markdown_output,
        completion_audit_path=completion_audit_path,
        completion_audit_output=completion_audit_output,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )
    write_json(status_output, status_result)
    if status_result["accepted"]:
        write_text(
            evidence_output,
            hardware_evidence_markdown(
                validation_result,
                validation_path=validation_output,
                status_result=status_result,
                status_path=status_output,
            ),
        )
        status_result = _hardware_status_report_for_paths(
            probe_report_path=probe_report_path,
            capture_dir=capture_dir,
            capture_audit_path=capture_audit_path,
            calibration_dir=calibration_dir,
            comparison_dir=comparison_dir,
            phase_dir=phase_dir,
            phase_comparison_dir=phase_comparison_dir,
            validation_output=validation_output,
            evidence_output=evidence_output,
            status_output=status_output,
            status_markdown_output=status_markdown_output,
            audit_output=audit_output,
            audit_markdown_output=audit_markdown_output,
            hardware_completion_output=hardware_completion_output,
            hardware_completion_markdown_output=hardware_completion_markdown_output,
            completion_audit_path=completion_audit_path,
            completion_audit_output=completion_audit_output,
            min_accepted_views=min_accepted_views,
            min_phase_views=min_phase_views,
        )
        write_json(status_output, status_result)
    write_text(status_markdown_output, hardware_status_markdown(status_result))
    audit_result = validate_completion_audit_evidence(status_output, evidence_output)
    audit_result, updated_audit = completion_audit_update_result(audit_result, completion_audit_path, completion_audit_output)
    if updated_audit is not None:
        audit_result = write_completion_audit_output(completion_audit_output, updated_audit, audit_result)
    write_json(audit_output, audit_result)
    write_text(audit_markdown_output, completion_audit_markdown(audit_result))
    return HardwareFinalizeOutput(status_result=status_result, audit_result=audit_result)


def run_hardware_audit(
    *,
    status_path: Path,
    evidence_path: Path,
    output_path: Path | None = None,
    markdown_output_path: Path | None = None,
    completion_audit_path: Path | None = None,
    completion_audit_output: Path | None = None,
) -> dict[str, Any]:
    result = validate_completion_audit_evidence(status_path, evidence_path)
    if completion_audit_path is not None:
        resolved_output = completion_audit_output or completion_audit_path
        result, updated_audit = completion_audit_update_result(result, completion_audit_path, resolved_output)
        if updated_audit is not None:
            result = write_completion_audit_output(resolved_output, updated_audit, result)
    if output_path is not None:
        write_json(output_path, result)
    if markdown_output_path is not None:
        write_text(markdown_output_path, completion_audit_markdown(result))
    return result


def run_hardware_complete(
    *,
    status_path: Path,
    evidence_path: Path,
    hardware_audit_path: Path,
    hardware_audit_markdown_path: Path,
    completion_audit_path: Path,
    output_path: Path | None = None,
    markdown_output_path: Path | None = None,
) -> dict[str, Any]:
    result = validate_hardware_completion_bundle(
        status_path=status_path,
        evidence_path=evidence_path,
        hardware_audit_path=hardware_audit_path,
        hardware_audit_markdown_path=hardware_audit_markdown_path,
        completion_audit_path=completion_audit_path,
    )
    return write_hardware_completion_bundle_outputs(
        result,
        output_path=output_path,
        markdown_output_path=markdown_output_path,
    )


def write_hardware_completion_bundle_outputs(
    result: dict[str, Any],
    output_path: Path | None,
    markdown_output_path: Path | None,
) -> dict[str, Any]:
    candidate = hardware_completion_bundle_output_result(
        result,
        output_path=output_path,
        json_check=completion_bundle_output_check("completion bundle json output written", output_path)
        if output_path is not None
        else None,
        markdown_output_path=markdown_output_path,
        markdown_check=completion_bundle_output_check("completion bundle markdown output written", markdown_output_path)
        if markdown_output_path is not None
        else None,
    )
    json_evidence: dict[str, Any] | None = None
    markdown_evidence: dict[str, Any] | None = None
    if output_path is not None:
        json_evidence = {"output": str(output_path)}
        try:
            write_json(output_path, candidate)
            json_evidence["final_readback_matches"] = json.loads(output_path.read_text(encoding="utf-8")) == candidate
        except (OSError, json.JSONDecodeError) as exc:
            json_evidence["final_readback_matches"] = False
            json_evidence["error"] = f"{output_path}: {exc}"
    if markdown_output_path is not None:
        markdown_evidence = {"output": str(markdown_output_path)}
        try:
            content = hardware_completion_bundle_markdown(candidate)
            write_text(markdown_output_path, content)
            markdown_evidence["final_readback_matches"] = markdown_output_path.read_text(encoding="utf-8") == content
        except OSError as exc:
            markdown_evidence["final_readback_matches"] = False
            markdown_evidence["error"] = f"{markdown_output_path}: {exc}"
    if (
        (json_evidence is None or json_evidence.get("final_readback_matches") is True)
        and (markdown_evidence is None or markdown_evidence.get("final_readback_matches") is True)
    ):
        return candidate
    final = hardware_completion_bundle_output_result(
        result,
        output_path=output_path,
        json_check=completion_bundle_output_check("completion bundle json output written", output_path, evidence=json_evidence)
        if output_path is not None
        else None,
        markdown_output_path=markdown_output_path,
        markdown_check=completion_bundle_output_check("completion bundle markdown output written", markdown_output_path, evidence=markdown_evidence)
        if markdown_output_path is not None
        else None,
    )
    if output_path is not None:
        try:
            write_json(output_path, final)
        except OSError:
            pass
    if markdown_output_path is not None:
        try:
            write_text(markdown_output_path, hardware_completion_bundle_markdown(final))
        except OSError:
            pass
    return final


def completion_bundle_output_check(
    name: str,
    path: Path | None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    check_evidence = evidence if evidence is not None else {"output": str(path), "final_readback_matches": True}
    return {"name": name, "accepted": check_evidence.get("final_readback_matches") is True, "evidence": check_evidence}


def hardware_completion_bundle_output_result(
    result: dict[str, Any],
    output_path: Path | None,
    json_check: dict[str, Any] | None,
    markdown_output_path: Path | None,
    markdown_check: dict[str, Any] | None,
) -> dict[str, Any]:
    updated = {**result, "checks": list(result.get("checks", []))}
    if output_path is not None:
        updated["completion_bundle_output"] = str(output_path)
        updated["checks"].append(
            json_check
            if json_check is not None
            else {
                "name": "completion bundle json output written",
                "accepted": True,
                "evidence": {"output": str(output_path), "final_readback_matches": True},
            }
        )
    if markdown_output_path is not None:
        updated["completion_bundle_markdown_output"] = str(markdown_output_path)
        updated["checks"].append(
            markdown_check
            if markdown_check is not None
            else {
                "name": "completion bundle markdown output written",
                "accepted": True,
                "evidence": {"output": str(markdown_output_path), "final_readback_matches": True},
            }
        )
    updated["issue_count"] = sum(1 for item in updated["checks"] if not item.get("accepted"))
    updated["accepted"] = updated["issue_count"] == 0
    updated["status"] = "ready" if updated["accepted"] else "partial"
    return updated


def write_completion_audit_output(path: Path, content: str, result: dict[str, Any]) -> dict[str, Any]:
    updated = {**result, "checks": list(result.get("checks", []))}
    try:
        write_text(path, content)
        saved_content = path.read_text(encoding="utf-8")
        accepted = saved_content == content
        evidence: dict[str, Any] = {"output": str(path)}
        if not accepted:
            evidence["error"] = "written content differs from rendered completion audit"
    except OSError as exc:
        accepted = False
        evidence = {"output": str(path), "error": f"{path}: {exc}"}
    updated["checks"].append({"name": "completion audit output written", "accepted": accepted, "evidence": evidence})
    if accepted:
        updated["completion_audit_output"] = str(path)
        updated["completion_audit_updated"] = True
    else:
        updated["accepted"] = False
        updated["status"] = "partial"
        updated["completion_audit_updated"] = False
        updated["completion_audit_error"] = str(evidence.get("error", "completion audit output write failed"))
    updated["issue_count"] = sum(1 for item in updated["checks"] if not item["accepted"])
    return updated


def _hardware_status_report_for_paths(
    *,
    probe_report_path: Path,
    capture_dir: Path,
    capture_audit_path: Path,
    calibration_dir: Path,
    comparison_dir: Path,
    phase_dir: Path,
    phase_comparison_dir: Path,
    validation_output: Path,
    evidence_output: Path,
    status_output: Path,
    status_markdown_output: Path,
    audit_output: Path,
    audit_markdown_output: Path,
    hardware_completion_output: Path,
    hardware_completion_markdown_output: Path,
    completion_audit_path: Path,
    completion_audit_output: Path,
    min_accepted_views: int,
    min_phase_views: int,
) -> dict[str, Any]:
    return hardware_status_report(
        probe_report_path=probe_report_path,
        capture_dir=capture_dir,
        capture_audit_path=capture_audit_path,
        calibration_dir=calibration_dir,
        comparison_dir=comparison_dir,
        phase_dir=phase_dir,
        phase_comparison_dir=phase_comparison_dir,
        validation_output=validation_output,
        evidence_output=evidence_output,
        status_output=status_output,
        status_markdown_output=status_markdown_output,
        hardware_audit_output=audit_output,
        hardware_audit_markdown_output=audit_markdown_output,
        hardware_completion_output=hardware_completion_output,
        hardware_completion_markdown_output=hardware_completion_markdown_output,
        completion_audit_path=completion_audit_path,
        completion_audit_output=completion_audit_output,
        min_accepted_views=min_accepted_views,
        min_phase_views=min_phase_views,
    )


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
