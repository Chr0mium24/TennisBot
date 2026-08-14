from __future__ import annotations

from dataclasses import dataclass

from tennisbotcv.calibration.models import (
    ArtifactStatus,
    CalibrationArtifact,
    CharucoBoardSummary,
    CharucoMonoCalibrationReport,
    CharucoMonoDetectionSummary,
    CharucoMonoSource,
    CharucoStereoDetectionSummary,
    CharucoStereoIntrinsicsSource,
    CharucoStereoMetadata,
    RobustStereoBallMatchPreview,
    RobustStereoBallReport,
    RobustStereoBallScore,
    RobustStereoBallSettings,
    StereoExtrinsicsPayload,
    ValidationGateResult,
    json_ready,
)


@dataclass(frozen=True)
class ExamplePayload:
    status: ArtifactStatus
    values: tuple[int, int]


def test_calibration_artifact_serializes_status_for_json() -> None:
    artifact = CalibrationArtifact(schema_version=1, status=ArtifactStatus.READY)

    payload = artifact.to_json_dict()

    assert payload["schema_version"] == 1
    assert payload["status"] == "ready"
    assert payload["created_at"]


def test_validation_gate_result_and_nested_payload_are_json_ready() -> None:
    gate = ValidationGateResult(
        name="phase_grid",
        accepted=True,
        reason="within_limit",
        metrics={"nested": ExamplePayload(status=ArtifactStatus.PARTIAL, values=(1, 2))},
    )

    payload = json_ready(gate)

    assert payload["accepted"] is True
    assert payload["metrics"]["nested"] == {"status": "partial", "values": [1, 2]}


def test_robust_stereo_ball_report_serializes_legacy_shape() -> None:
    score = RobustStereoBallScore(
        source="seed",
        inliers=12,
        all_angle_rms_deg=0.2,
        inlier_angle_rms_deg=0.1,
        all_ray_distance_rms_m=0.003,
        inlier_ray_distance_rms_m=0.001,
        all_positive_depth_ratio=0.9,
        inlier_positive_depth_ratio=1.0,
    )
    report = RobustStereoBallReport(
        created_at="2026-06-11T00:00:00+00:00",
        method="random_subset_robust_ball_stereo_extrinsics",
        notes="typed schema",
        seed_calibration="seed.json",
        match_count=12,
        baseline_m=0.12,
        settings=RobustStereoBallSettings(
            iterations=30,
            subset_size=8,
            essential_threshold=0.005,
            inlier_angle_deg=1.0,
            min_inliers=8,
            refine_rounds=2,
            seed=7,
            right_frame_offset=0,
            auto_frame_offset_search_radius=0,
            max_pairs=0,
        ),
        seed_score=score,
        best_score=score,
        optimized_extrinsics=StereoExtrinsicsPayload(
            rotation=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
            translation=[[0.12], [0.0], [0.0]],
        ),
        seed_extrinsics=StereoExtrinsicsPayload(
            rotation=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
            translation=[[0.12], [0.0], [0.0]],
        ),
        matches_preview=[
            RobustStereoBallMatchPreview(
                frame_id=1,
                source="session:+0",
                left_xy=[100.0, 101.0],
                right_xy=[90.0, 101.0],
            )
        ],
    )

    payload = report.to_json_dict()

    assert payload["method"] == "random_subset_robust_ball_stereo_extrinsics"
    assert payload["settings"]["iterations"] == 30
    assert payload["best_score"]["inlier_ray_distance_rms_m"] == 0.001
    assert payload["optimized_extrinsics"]["translation"] == [[0.12], [0.0], [0.0]]
    assert payload["matches_preview"][0]["left_xy"] == [100.0, 101.0]


def test_charuco_mono_report_serializes_legacy_shape() -> None:
    report = CharucoMonoCalibrationReport(
        camera="cam1",
        model="charuco_mono_intrinsics",
        created_at="2026-06-11T00:00:00+00:00",
        source=CharucoMonoSource(
            ssh_path="pi:/captures",
            local_image_dir="captures/cam1",
            selection="manual",
        ),
        detection=CharucoMonoDetectionSummary(
            detect_width=1920,
            image_size=[1920, 1080],
            scale_x_to_image=2.0,
            scale_y_to_image=2.0,
            opencv_reprojection_error_px=0.12,
            reprojection_error_px=0.11,
        ),
        board=CharucoBoardSummary(
            squares_x=7,
            squares_y=5,
            dictionary="DICT_4X4_50",
            square_length_m=0.04,
            marker_length_m=0.03,
            measured_square_length_mm=40.0,
        ),
        image_size=[3840, 2160],
        image_count=5,
        valid_image_count=5,
        reprojection_error=0.22,
        camera_matrix=[[1000.0, 0.0, 500.0], [0.0, 1001.0, 400.0], [0.0, 0.0, 1.0]],
        camera_matrix_detection=[[500.0, 0.0, 250.0], [0.0, 500.5, 200.0], [0.0, 0.0, 1.0]],
        dist_coeffs=[[0.1, -0.01, 0.0, 0.0, 0.0]],
        per_image=[{"file": "view_001.png", "status": "used", "corners": 24}],
    )

    payload = report.to_json_dict()

    assert payload["model"] == "charuco_mono_intrinsics"
    assert payload["source"]["local_image_dir"] == "captures/cam1"
    assert payload["detection"]["scale_x_to_image"] == 2.0
    assert payload["board"]["marker_length_m"] == 0.03
    assert payload["camera_matrix"][0][0] == 1000.0
    assert payload["per_image"][0]["status"] == "used"


def test_charuco_stereo_metadata_serializes_intrinsics_source_shape() -> None:
    estimated = CharucoStereoMetadata(
        created_at="2026-06-11T00:00:00+00:00",
        left_dir="pairs/left",
        right_dir="pairs/right",
        intrinsics=CharucoStereoIntrinsicsSource(mode="estimated_from_stereo_pairs"),
        detection=CharucoStereoDetectionSummary(
            detect_width=0,
            image_size=[640, 480],
            scaled_to_image_size=True,
        ),
        valid_pair_count=4,
        pair_count=5,
        per_pair=[{"index": 1, "status": "used"}],
    ).to_json_dict()
    fixed = CharucoStereoIntrinsicsSource(
        mode="fixed",
        left_path="left.json",
        right_path="right.json",
    ).to_json_dict()

    assert estimated["intrinsics"] == {"mode": "estimated_from_stereo_pairs"}
    assert estimated["detection"]["scaled_to_image_size"] is True
    assert estimated["per_pair"][0]["status"] == "used"
    assert fixed == {"mode": "fixed", "left_path": "left.json", "right_path": "right.json"}
