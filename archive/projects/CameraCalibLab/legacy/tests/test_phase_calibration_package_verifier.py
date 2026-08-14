from __future__ import annotations

import json
from pathlib import Path

from scripts.calibration import calibration_cli
from tennisbotcv.calibration.workflows import phase_package_export as exporter
from tennisbotcv.calibration.workflows import phase_package_verify as verifier


ARTIFACT_KEYS = {
    "left_intrinsics": "left_intrinsics.json",
    "right_intrinsics": "right_intrinsics.json",
    "project_stereo_calibration": "stereo_calibration.json",
    "opencv_stereo_yaml": "opencv_stereo.yml",
}


def test_package_verifier_resolves_copied_package_artifacts_by_basename(
    tmp_path: Path,
    monkeypatch,
) -> None:
    package_dir = tmp_path / "phase_calibration_package"
    package_dir.mkdir()
    for filename in ARTIFACT_KEYS.values():
        (package_dir / filename).write_text("artifact\n", encoding="utf-8")
    package_path = package_dir / "package.json"
    package_path.write_text(json.dumps(package_with_stale_absolute_paths(), indent=2), encoding="utf-8")

    validated_paths: list[Path] = []

    def accept_existing(path: Path, image_size: tuple[int, int]) -> dict:
        validated_paths.append(path)
        assert path.parent == package_dir
        assert path.exists()
        assert image_size == (1280, 720)
        return {"status": "ready", "accepted": True, "path": str(path), "failures": []}

    monkeypatch.setattr(verifier, "validate_mono_intrinsics", accept_existing)
    monkeypatch.setattr(verifier, "validate_project_stereo_calibration", accept_existing)
    monkeypatch.setattr(verifier, "validate_opencv_stereo_yaml", accept_existing)

    report = verifier.verify_package(package_path)

    assert report["accepted"] is True
    assert report["failures"] == []
    assert {path.name for path in validated_paths} == set(ARTIFACT_KEYS.values())
    for artifact in report["artifacts"].values():
        assert artifact["exists"] is True
        assert artifact["current_accepted"] is True


def test_package_exporter_removes_stale_artifacts_when_package_is_blocked(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    output_dir = tmp_path / "phase_calibration_package"
    output_dir.mkdir()
    for filename in ARTIFACT_KEYS.values():
        (output_dir / filename).write_text("stale artifact\n", encoding="utf-8")
    exit_code = calibration_cli.main(
        [
            "package",
            "export",
            "--runs-root",
            str(runs_root),
            "--output",
            str(output_dir),
            "--allow-failed-package",
        ]
    )
    package = json.loads((output_dir / "package.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert package["accepted"] is False
    assert package["status"] == "blocked"
    for key, filename in ARTIFACT_KEYS.items():
        assert package["artifacts"][key] is None
        assert not (output_dir / filename).exists()


def test_package_exporter_recommends_actions_for_blocked_route_inputs(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    write_json(
        runs_root / "route_readiness" / "readiness.json",
        {
            "status": "blocked",
            "blockers": [{"name": "real_capture_sequence_gate"}],
            "next_actions": ["Run real capture route."],
            "closure_plan": [
                {
                    "name": "run_real_phase_capture_route",
                    "status": "open",
                    "command": "uv run python scripts/calibration/calibration_cli.py route run",
                }
            ],
        },
    )
    write_json(
        runs_root / "phase_capture_real_calibration_left" / "result.json",
        {
            "status": "blocked",
            "accepted": False,
            "reason": "too few views",
            "recommended_actions": ["Add more accepted left views."],
        },
    )
    write_json(
        runs_root / "phase_capture_real_calibration_right" / "result.json",
        {"status": "ready", "accepted": True},
    )
    write_json(
        runs_root / "phase_capture_stereo_calibration" / "result.json",
        {"status": "blocked", "accepted": False, "recommended_actions": ["Fix paired view names."]},
    )

    report = exporter.build_package_report(runs_root, Path(""), Path(""), Path(""), Path(""))

    assert report["accepted"] is False
    assert "Resolve readiness blockers before package export: real_capture_sequence_gate." in report[
        "recommended_actions"
    ]
    assert "Run real capture route." in report["recommended_actions"]
    assert any("run_real_phase_capture_route" in action for action in report["recommended_actions"])
    assert "Fix rejected left mono calibration, then rerun `calibration_cli.py calibrate mono-phase` for the left camera." in report[
        "recommended_actions"
    ]
    assert "Add more accepted left views." in report["recommended_actions"]
    assert "Fix paired view names." in report["recommended_actions"]


def test_package_verifier_recommends_export_when_artifacts_are_missing(tmp_path: Path) -> None:
    package_dir = tmp_path / "phase_calibration_package"
    package_dir.mkdir()
    package_path = package_dir / "package.json"
    package_path.write_text(json.dumps(package_with_stale_absolute_paths(), indent=2), encoding="utf-8")

    report = verifier.verify_package(package_path)

    assert report["accepted"] is False
    assert any("Regenerate package artifacts" in action for action in report["recommended_actions"])
    assert any("package.json with its exported artifact files" in action for action in report["recommended_actions"])


def package_with_stale_absolute_paths() -> dict:
    artifacts = {
        key: f"/old/machine/session/phase_calibration_package/{filename}"
        for key, filename in ARTIFACT_KEYS.items()
    }
    for key in ARTIFACT_KEYS:
        artifacts[f"{key}_validation"] = {"status": "ready", "accepted": True, "failures": []}
    return {
        "version": 1,
        "status": "ready",
        "accepted": True,
        "readiness": {"status": "ready", "blockers": [], "warnings": []},
        "image_size": {"width_px": 1280, "height_px": 720},
        "artifacts": artifacts,
    }


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
