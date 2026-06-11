from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


from tennisbotcv.calibration.models import ArtifactStatus, json_ready, utc_now_iso
from tennisbotcv.calibration.workflows.phase_package_export import (
    validate_mono_intrinsics,
    validate_opencv_stereo_yaml,
    validate_project_stereo_calibration,
)


@dataclass(frozen=True)
class PhasePackageVerificationReport:
    created_at: str
    status: ArtifactStatus
    accepted: bool
    package_path: str
    package_status: str | None
    package_accepted: bool
    readiness_status: str | None
    image_size: list[int] | None
    artifacts: dict[str, Any]
    failures: list[str]
    recommended_actions: list[str]

    def to_json_dict(self) -> dict[str, Any]:
        return json_ready(self)


def resolve_package_path(args: Any) -> Path:
    if args.package:
        return Path(args.package)
    return Path(args.package_dir) / "package.json"


def verify_package(package_path: Path) -> dict[str, Any]:
    failures: list[str] = []
    package = load_package(package_path, failures)
    image_size = package_image_size(package, failures)
    readiness = (package or {}).get("readiness", {})
    package_accepted = bool((package or {}).get("accepted"))
    if not package_accepted:
        failures.append(f"package accepted is false; status={(package or {}).get('status')}")
    if readiness.get("status") != "ready":
        failures.append(f"readiness status is not ready: {readiness.get('status')}")
    artifact_report = artifact_validations(package_path, package, image_size, failures)
    accepted = not failures
    recommended_actions = verifier_recommended_actions(package_path, package, failures, artifact_report)
    return PhasePackageVerificationReport(
        created_at=utc_now_iso(),
        status=ArtifactStatus.READY if accepted else ArtifactStatus.BLOCKED,
        accepted=accepted,
        package_path=str(package_path),
        package_status=(package or {}).get("status"),
        package_accepted=package_accepted,
        readiness_status=readiness.get("status"),
        image_size=list(image_size) if image_size else None,
        artifacts=artifact_report,
        failures=failures,
        recommended_actions=recommended_actions,
    ).to_json_dict()


def load_package(path: Path, failures: list[str]) -> dict[str, Any] | None:
    if not path.exists():
        failures.append(f"missing package: {path}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        failures.append(f"invalid package JSON: {error}")
        return None


def package_image_size(package: dict[str, Any] | None, failures: list[str]) -> tuple[int, int] | None:
    image_size = (package or {}).get("image_size", {})
    try:
        return int(image_size["width_px"]), int(image_size["height_px"])
    except (KeyError, TypeError, ValueError) as error:
        failures.append(f"invalid package image_size: {error}")
        return None


def artifact_validations(
    package_path: Path,
    package: dict[str, Any] | None,
    image_size: tuple[int, int] | None,
    failures: list[str],
) -> dict[str, Any]:
    artifacts = (package or {}).get("artifacts", {})
    specs = [
        ("left_intrinsics", "left_intrinsics_validation", lambda path: validate_mono_intrinsics(path, image_size)),
        ("right_intrinsics", "right_intrinsics_validation", lambda path: validate_mono_intrinsics(path, image_size)),
        (
            "project_stereo_calibration",
            "project_stereo_calibration_validation",
            lambda path: validate_project_stereo_calibration(path, image_size),
        ),
        ("opencv_stereo_yaml", "opencv_stereo_yaml_validation", lambda path: validate_opencv_stereo_yaml(path, image_size)),
    ]
    report: dict[str, Any] = {}
    for artifact_key, embedded_key, validator in specs:
        artifact_path = resolve_artifact_path(package_path, artifacts.get(artifact_key))
        embedded = artifacts.get(embedded_key, {})
        if artifact_path is None:
            validation = {"status": "blocked", "accepted": False, "failures": ["artifact path is missing"]}
        elif image_size is None:
            validation = {"status": "blocked", "accepted": False, "path": str(artifact_path), "failures": ["package image_size invalid"]}
        elif not artifact_path.exists():
            validation = {"status": "blocked", "accepted": False, "path": str(artifact_path), "failures": ["artifact file is missing"]}
        else:
            validation = validator(artifact_path)
        embedded_accepted = bool(embedded.get("accepted"))
        current_accepted = bool(validation.get("accepted"))
        if not current_accepted:
            failures.append(f"{artifact_key} validation failed: {', '.join(validation.get('failures', []))}")
        if embedded and embedded_accepted != current_accepted:
            failures.append(f"{artifact_key} embedded validation accepted={embedded_accepted} disagrees with current={current_accepted}")
        report[artifact_key] = {
            "path": None if artifact_path is None else str(artifact_path),
            "exists": bool(artifact_path and artifact_path.exists()),
            "embedded_status": embedded.get("status"),
            "embedded_accepted": embedded.get("accepted"),
            "current_status": validation.get("status"),
            "current_accepted": current_accepted,
            "current_failures": validation.get("failures", []),
        }
    return report


def resolve_artifact_path(package_path: Path, value: Any) -> Path | None:
    if value in {None, ""}:
        return None
    path = Path(str(value))
    package_dir = package_path.parent
    if path.is_absolute():
        candidates = [package_dir / path.name, path]
        fallback = package_dir / path.name
    else:
        candidates = [package_dir / path, package_dir / path.name, path]
        fallback = package_dir / path
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.exists():
            return candidate
    return fallback


def verifier_recommended_actions(
    package_path: Path,
    package: dict[str, Any] | None,
    failures: list[str],
    artifact_report: dict[str, Any],
) -> list[str]:
    actions: list[str] = []
    if package is None:
        actions.append("Run `calibration_cli.py package export` after route readiness is ready.")
        return actions
    actions.extend(str(item) for item in package.get("recommended_actions", []))
    if any(failure.startswith("invalid package JSON") for failure in failures):
        actions.append("Recreate package.json by rerunning `calibration_cli.py package export`.")
    if any(failure.startswith("invalid package image_size") for failure in failures):
        actions.append("Fix image-size consistency in mono/stereo results, then rerun package export.")
    if any(failure.startswith("package accepted is false") for failure in failures):
        actions.append("Resolve package exporter failures, then regenerate the final package.")
    if any(failure.startswith("readiness status is not ready") for failure in failures):
        actions.append("Rerun `calibration_cli.py route scorecard` and `calibration_cli.py route readiness` until readiness is ready.")
    failed_artifacts = [name for name, artifact in artifact_report.items() if not artifact.get("current_accepted")]
    if failed_artifacts:
        actions.append(
            "Regenerate package artifacts with `calibration_cli.py package export`: "
            + ", ".join(failed_artifacts)
            + "."
        )
    if any(not artifact.get("exists") for artifact in artifact_report.values()):
        actions.append("Keep package.json with its exported artifact files, or rerun verifier against the package directory.")
    if any(
        bool(artifact.get("embedded_accepted")) != bool(artifact.get("current_accepted"))
        for artifact in artifact_report.values()
        if artifact.get("embedded_accepted") is not None
    ):
        actions.append("Regenerate package.json so embedded artifact validations match the current artifact files.")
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


def write_summary(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Phase Calibration Package Verification",
        "",
        f"- status: {report['status']}",
        f"- accepted: {report['accepted']}",
        f"- package: {report['package_path']}",
        f"- package status: {report.get('package_status')}",
        f"- readiness: {report.get('readiness_status')}",
        "",
        "## Artifacts",
        "",
        "| artifact | exists | embedded | current | failures |",
        "|---|---:|---|---|---|",
    ]
    for name, artifact in report["artifacts"].items():
        failures = ",".join(str(item) for item in artifact.get("current_failures", []))
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    str(artifact.get("exists")),
                    f"{artifact.get('embedded_status')}:{artifact.get('embedded_accepted')}",
                    f"{artifact.get('current_status')}:{artifact.get('current_accepted')}",
                    failures,
                ]
            )
            + " |"
        )
    if report["failures"]:
        lines.extend(["", "## Failures", ""])
        lines.extend(f"- {failure}" for failure in report["failures"])
    if report.get("recommended_actions"):
        lines.extend(["", "## Recommended Actions", ""])
        lines.extend(f"- {action}" for action in report["recommended_actions"])
    lines.append("")
    lines.append("Interpretation: this verifier checks package.json plus downstream calibration artifacts without rerunning calibration.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
