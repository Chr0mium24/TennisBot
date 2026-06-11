from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from camera_calib_lab.contracts.experiment import ExperimentResult
from camera_calib_lab.contracts.observations import ObservationSet, ObservationView
from camera_calib_lab.contracts.status import ArtifactStatus
from camera_calib_lab.reports.html_review import experiment_review_html
from camera_calib_lab.reports.overlays import write_observation_overlays
from camera_calib_lab.reports.plots import ranking_svg


def test_experiment_review_html_renders_rankings() -> None:
    result = sample_result()

    html = experiment_review_html(result)

    assert "<!doctype html>" in html
    assert "checkerboard.mono.opencv" in html
    assert "validation_rms_px" in html


def test_ranking_svg_renders_bar_chart() -> None:
    result = sample_result()

    svg = ranking_svg(result)

    assert svg.startswith("<svg")
    assert "Ranking by validation_rms_px" in svg
    assert "checkerboard.mono.opencv" in svg


def test_observation_overlay_writes_detected_points(tmp_path: Path) -> None:
    image_path = tmp_path / "frame.png"
    cv2.imwrite(str(image_path), np.full((80, 120, 3), 255, dtype=np.uint8))
    observations = ObservationSet(
        observation_id="obs001",
        target_type="checkerboard",
        topology="mono",
        image_size=(120, 80),
        views=(
            ObservationView(
                view_id="view001",
                camera_id="cam1",
                frame_paths=(image_path,),
                object_points=((0.0, 0.0, 0.0),),
                image_points=((32.0, 24.0),),
            ),
        ),
    )

    artifacts = write_observation_overlays(observations, tmp_path / "overlays")

    assert artifacts[0]["point_count"] == 1
    assert Path(artifacts[0]["path"]).exists()
    assert cv2.imread(artifacts[0]["path"], cv2.IMREAD_COLOR) is not None


def sample_result() -> ExperimentResult:
    return ExperimentResult(
        experiment_id="unit_report",
        run_id="unit_report",
        status=ArtifactStatus.READY,
        dataset={"source": "synthetic", "topology": "mono"},
        methods=("checkerboard.mono.opencv",),
        metrics={
            "method_rows": [
                {
                    "method": "checkerboard.mono.opencv",
                    "status": "ready",
                    "metrics": {"validation_rms_px": 0.4},
                }
            ]
        },
        rankings=(
            {
                "rank": 1,
                "method": "checkerboard.mono.opencv",
                "primary_metric": "validation_rms_px",
                "score": 0.4,
            },
        ),
        recommendation="checkerboard.mono.opencv",
    )
