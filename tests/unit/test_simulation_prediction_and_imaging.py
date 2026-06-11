from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.simulation.imaging_chain import ImagingChainConfig, apply_imaging_chain, write_degraded_image
from camera_calib_lab.simulation.prediction import prediction_report_from_result
from camera_calib_lab.simulation.synthetic_session import SyntheticSessionSimulator


def test_imaging_chain_degrades_uint8_image(tmp_path: Path) -> None:
    image = np.full((64, 96), 180, dtype=np.uint8)
    image[:, 32:64] = 40
    config = ImagingChainConfig(
        gaussian_blur_px=1.2,
        motion_blur_px=5,
        exposure_scale=0.85,
        gamma=1.1,
        sensor_noise_std=2.0,
        jpeg_quality=80,
        screen_refraction_px=0.6,
    )

    degraded = apply_imaging_chain(image, config, seed=7)

    assert degraded.shape == image.shape
    assert degraded.dtype == np.uint8
    assert not np.array_equal(degraded, image)


def test_write_degraded_image_records_manifest_payload(tmp_path: Path) -> None:
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "degraded.png"
    cv2.imwrite(str(input_path), np.full((32, 48), 127, dtype=np.uint8))

    manifest = write_degraded_image(input_path, output_path, ImagingChainConfig(sensor_noise_std=1.0), seed=3)

    assert output_path.exists()
    assert manifest["kind"] == "degraded_image"
    assert manifest["imaging_chain"]["sensor_noise_std"] == 1.0


def test_prediction_report_scores_experiment_methods() -> None:
    result = ExperimentResult(
        experiment_id="prediction_unit",
        run_id="prediction_unit",
        status=ArtifactStatus.READY,
        dataset={"source": "synthetic", "topology": "mono"},
        methods=("checkerboard.mono.opencv",),
        metrics={
            "method_rows": [
                {
                    "method": "checkerboard.mono.opencv",
                    "status": "ready",
                    "metrics": {
                        "accepted_views": 8,
                        "point_count": 240,
                        "detection_success_rate": 1.0,
                        "validation_rms_px": 0.2,
                    },
                }
            ]
        },
    )

    report = prediction_report_from_result(result)

    assert report["best_method"] == "checkerboard.mono.opencv"
    assert report["overall_readiness_score"] > 0.8
    assert report["overall_failure_probability"] < 0.2


def test_synthetic_session_simulator_returns_observations() -> None:
    payload = SyntheticSessionSimulator().simulate(
        {
            "topology": "mono",
            "target_type": "checkerboard",
            "image_size": (320, 240),
            "view_count": 4,
        }
    )

    assert payload["status"] == "ready"
    assert payload["observations"]["topology"] == "mono"
    assert len(payload["observations"]["views"]) == 4
    assert payload["ground_truth"]["image_size"] == [320, 240]
