from __future__ import annotations

from pathlib import Path

import numpy as np

from camera_calib_lab.app.phase_capture_app import PhaseCaptureApp
from camera_calib_lab.app.review_app import review_app_manifest
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.simulation.synthetic_session import synthetic_mono_observations
from camera_calib_lab.solvers.refinement.bundle_adjustment import refine_mono_intrinsics
from camera_calib_lab.solvers.refinement.robust_ball import robust_inlier_mask


def test_review_app_manifest_describes_bun_ui() -> None:
    manifest = review_app_manifest(Path("."), artifact_path=Path("runs/experiments/smoke/result.json"), port=4199)

    assert manifest["kind"] == "review_app"
    assert manifest["url"].startswith("http://127.0.0.1:4199/frontend/review/dist/index.html")
    assert manifest["serve_command"][:2] == ["bun", "./scripts/serve.ts"]


def test_phase_capture_app_writes_phase_assets(tmp_path: Path) -> None:
    load_builtin_plugins()
    target = target_registry.get("phase.screen").default_spec()

    manifest = PhaseCaptureApp(target=target, output_dir=tmp_path / "phase", image_size=(160, 90)).run()

    assert manifest["app"] == "phase_capture"
    assert manifest["status"] == "ready"
    assert (tmp_path / "phase" / "manifest.json").exists()
    assert (tmp_path / "phase" / "display.html").exists()


def test_robust_inlier_mask_rejects_large_residual() -> None:
    residuals = np.asarray([[0.1, 0.0], [0.2, 0.1], [25.0, 0.0]], dtype=np.float64)

    mask, report = robust_inlier_mask(residuals, threshold_px=1.0)

    assert mask.tolist() == [True, True, False]
    assert report.outlier_count == 1


def test_refine_mono_intrinsics_returns_ready_result() -> None:
    observations, ground_truth = synthetic_mono_observations(
        observation_id="refinement_unit",
        target_type="checkerboard",
        noise_px=0.02,
    )

    result = refine_mono_intrinsics(observations, ground_truth["camera_matrix"], ground_truth["dist_coeffs"])

    assert result.status == ArtifactStatus.READY
    assert result.camera_matrix is not None
    assert result.metrics["accepted_views"] == 8
