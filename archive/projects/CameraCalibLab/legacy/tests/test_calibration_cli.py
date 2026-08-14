from __future__ import annotations

import json
from pathlib import Path
import shutil

import cv2
import numpy as np

from scripts.calibration import calibration_cli


def test_calibration_cli_generates_and_validates_phase_assets(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_assets"
    validation_dir = tmp_path / "phase_asset_validation"
    degradation_dir = tmp_path / "phase_degradation_sweep"

    generate_code = calibration_cli.main(
        [
            "target",
            "generate-phase",
            "--output",
            str(output_dir),
            "--width",
            "240",
            "--height",
            "180",
            "--cols",
            "3",
            "--rows",
            "2",
            "--board-spacing",
            "50",
            "--board-margin",
            "55",
        ]
    )
    validate_code = calibration_cli.main(
        [
            "target",
            "validate-phase-assets",
            "--manifest",
            str(output_dir / "manifest.json"),
            "--output",
            str(validation_dir),
        ]
    )
    degradation_code = calibration_cli.main(
        [
            "capture",
            "degradation-sweep",
            "--manifest",
            str(output_dir / "manifest.json"),
            "--output",
            str(degradation_dir),
        ]
    )

    assert generate_code == 0
    assert validate_code == 0
    assert degradation_code == 0
    assert (output_dir / "manifest.json").exists()
    assert (validation_dir / "result.json").exists()
    assert (degradation_dir / "result.json").exists()


def test_calibration_cli_generates_charuco_board(tmp_path: Path) -> None:
    output_path = tmp_path / "charuco_board.png"

    exit_code = calibration_cli.main(
        [
            "target",
            "generate-charuco",
            "--output",
            str(output_path),
            "--squares-x",
            "4",
            "--squares-y",
            "3",
            "--square-length",
            "0.02",
            "--marker-length",
            "0.014",
            "--dpi",
            "120",
        ]
    )

    assert exit_code == 0
    assert output_path.exists()
    metadata_path = output_path.with_suffix(".png.json")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["grid"] == [4, 3]
    assert metadata["dictionary"] == "DICT_4X4_50"
    assert metadata["image_size_px"][0] > 0


def test_calibration_cli_extracts_stereo_pairs(tmp_path: Path) -> None:
    left_video = tmp_path / "left.avi"
    right_video = tmp_path / "right.avi"
    _write_tiny_video(left_video, base_value=40)
    _write_tiny_video(right_video, base_value=120)
    output_dir = tmp_path / "pairs"

    exit_code = calibration_cli.main(
        [
            "capture",
            "extract-stereo-pairs",
            "--left-video",
            str(left_video),
            "--right-video",
            str(right_video),
            "--output-dir",
            str(output_dir),
            "--every-n",
            "2",
            "--max-pairs",
            "3",
        ]
    )

    assert exit_code == 0
    assert len(list((output_dir / "left").glob("*.jpg"))) == 3
    assert len(list((output_dir / "right").glob("*.jpg"))) == 3


def test_calibration_cli_initializes_charuco_pair_review(tmp_path: Path) -> None:
    pairs_dir = tmp_path / "pairs"
    left_dir = pairs_dir / "left"
    right_dir = pairs_dir / "right"
    _write_warped_charuco_images(left_dir)
    shutil.copytree(left_dir, right_dir)
    output_dir = tmp_path / "accepted"

    exit_code = calibration_cli.main(
        [
            "capture",
            "review-charuco-pairs",
            "--pairs-dir",
            str(pairs_dir),
            "--output-dir",
            str(output_dir),
            "--init-only",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "review_manifest.json").exists()
    assert (output_dir / "left").is_dir()
    assert (output_dir / "right").is_dir()


def test_calibration_cli_generates_robust_stereo_html(tmp_path: Path) -> None:
    report_path = tmp_path / "robust_stereo_report.json"
    output_path = tmp_path / "robust_stereo.html"
    report_path.write_text(json.dumps(_minimal_robust_stereo_report()), encoding="utf-8")

    exit_code = calibration_cli.main(
        [
            "report",
            "robust-stereo-html",
            "--report",
            str(report_path),
            "--output",
            str(output_path),
            "--image-size",
            "640x480",
        ]
    )

    assert exit_code == 0
    assert "Robust Stereo Calibration Preview" in output_path.read_text(encoding="utf-8")


def test_calibration_cli_generates_rms_summary(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    _write_rms_summary_fixture(runs_root)
    output_path = tmp_path / "summary.md"
    json_path = tmp_path / "summary.json"

    exit_code = calibration_cli.main(
        [
            "report",
            "rms-summary",
            "--runs-root",
            str(runs_root),
            "--output",
            str(output_path),
            "--json-output",
            str(json_path),
        ]
    )

    assert exit_code == 0
    summary = output_path.read_text(encoding="utf-8")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert "Calibration Precision RMS Experiment Summary" in summary
    assert "Full-Board Active Pattern Compare" in summary
    assert "phase_photometric_fringe_xy_multifrequency" in summary
    assert payload["missing_sources"] == []
    assert len(payload["sections"]) == 7


def test_calibration_cli_runs_robust_stereo_ball_from_labels(tmp_path: Path) -> None:
    calibration_path = tmp_path / "seed_stereo.json"
    left_dir = tmp_path / "labels_left"
    right_dir = tmp_path / "labels_right"
    _write_robust_ball_label_fixture(calibration_path, left_dir, right_dir)
    output_path = tmp_path / "robust_ball_report.json"

    exit_code = calibration_cli.main(
        [
            "calibrate",
            "robust-stereo-ball",
            "--calibration",
            str(calibration_path),
            "--output",
            str(output_path),
            "--left-label-dir",
            str(left_dir),
            "--right-label-dir",
            str(right_dir),
            "--image-size",
            "640x480",
            "--iterations",
            "30",
            "--subset-size",
            "8",
            "--min-inliers",
            "8",
            "--inlier-angle-deg",
            "1.0",
            "--essential-threshold",
            "0.005",
            "--seed",
            "7",
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["match_count"] >= 12
    assert report["best_score"]["inliers"] >= 8


def test_calibration_cli_runs_mono_charuco_calibration(tmp_path: Path) -> None:
    image_dir = tmp_path / "charuco_images"
    _write_warped_charuco_images(image_dir)
    output_path = tmp_path / "mono_charuco.json"

    exit_code = calibration_cli.main(
        [
            "calibrate",
            "mono-charuco",
            "--image-dir",
            str(image_dir),
            "--output",
            str(output_path),
            "--min-images",
            "3",
            "--min-corners",
            "6",
        ]
    )

    assert exit_code == 0
    assert output_path.exists()


def test_calibration_cli_runs_stereo_charuco_calibration(tmp_path: Path) -> None:
    left_dir = tmp_path / "left_charuco"
    right_dir = tmp_path / "right_charuco"
    _write_warped_charuco_images(left_dir)
    shutil.copytree(left_dir, right_dir)
    output_path = tmp_path / "stereo_charuco.json"

    exit_code = calibration_cli.main(
        [
            "calibrate",
            "stereo-charuco",
            "--left-dir",
            str(left_dir),
            "--right-dir",
            str(right_dir),
            "--output",
            str(output_path),
            "--min-pairs",
            "3",
            "--min-corners",
            "6",
        ]
    )

    assert exit_code == 0
    assert output_path.exists()


def _write_tiny_video(path: Path, base_value: int) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (32, 24))
    assert writer.isOpened()
    try:
        for index in range(6):
            frame = np.full((24, 32, 3), base_value + index, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()


def _write_warped_charuco_images(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    board = cv2.aruco.CharucoBoard((7, 5), 0.04, 0.03, dictionary)
    texture = board.generateImage((700, 500), marginSize=30)
    source = np.float32([[0, 0], [699, 0], [699, 499], [0, 499]])
    quads = [
        [[80, 60], [560, 45], [585, 385], [95, 405]],
        [[70, 80], [575, 70], [550, 390], [105, 380]],
        [[105, 55], [545, 75], [570, 400], [70, 375]],
        [[90, 70], [590, 55], [570, 370], [80, 410]],
        [[65, 65], [550, 45], [600, 400], [110, 390]],
    ]
    canvas_size = (640, 480)
    full_mask = np.full_like(texture, 255)
    for index, quad in enumerate(quads):
        homography = cv2.getPerspectiveTransform(source, np.float32(quad))
        image = np.full((480, 640), 255, np.uint8)
        warped = cv2.warpPerspective(texture, homography, canvas_size, borderValue=255)
        mask = cv2.warpPerspective(full_mask, homography, canvas_size)
        image[mask > 0] = warped[mask > 0]
        cv2.imwrite(str(output_dir / f"view_{index:03d}.png"), image)


def _minimal_robust_stereo_report() -> dict:
    score = {
        "inliers": 12,
        "all_angle_rms_deg": 0.05,
        "inlier_angle_rms_deg": 0.03,
        "all_ray_distance_rms_m": 0.002,
        "inlier_ray_distance_rms_m": 0.001,
        "all_positive_depth_ratio": 1.0,
        "source": "unit_test",
    }
    return {
        "method": "robust stereo",
        "created_at": "2026-06-11T00:00:00Z",
        "match_count": 12,
        "seed_calibration": "seed.json",
        "baseline_m": 0.12,
        "seed_score": score,
        "best_score": {**score, "inliers": 14, "inlier_angle_rms_deg": 0.02},
        "seed_extrinsics": {"translation": [[0.12], [0.0], [0.0]]},
        "optimized_extrinsics": {
            "translation": [[0.12], [0.0], [0.0]],
            "rotation": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        },
        "settings": {
            "iterations": 10,
            "subset_size": 8,
            "right_frame_offset": 0,
            "auto_frame_offset_search_radius": 0,
            "min_inliers": 8,
            "inlier_angle_deg": 0.15,
        },
        "matches_preview": [
            {"left_xy": [100.0, 100.0], "right_xy": [110.0, 100.0]},
            {"left_xy": [200.0, 120.0], "right_xy": [210.0, 121.0]},
        ],
    }


def _write_rms_summary_fixture(runs_root: Path) -> None:
    _write_json(
        runs_root / "current_fullboard_homography_compare" / "phase" / "result.json",
        _minimal_fullboard_result("circular", 20.0, 0.004, 0.002, "all_frames"),
    )
    _write_json(
        runs_root / "current_fullboard_pattern_compare" / "fringe_xy_pitch20" / "result.json",
        _minimal_fullboard_result("fringe_xy", 20.0, 0.003, 0.0015, "all_frames"),
    )
    _write_json(
        runs_root / "current_phase_method_compare" / "result.json",
        _minimal_phase_methods_result(center_jitter_px=0.0),
    )
    _write_json(
        runs_root / "current_phase_fringe_multifrequency_compare_x4" / "result.json",
        _minimal_phase_methods_result(center_jitter_px=20.0),
    )
    _write_json(
        runs_root / "current_fullboard_multifrequency_fringe" / "result.json",
        _minimal_fullboard_result("fringe_xy_multifrequency", 20.0, 0.004, 0.004, "high_frequency_only"),
    )
    for name, strength in [
        ("baseline", 0.0),
        ("weak", 0.08),
        ("strong", 0.24),
    ]:
        _write_json(
            runs_root / f"current_fullboard_fringe_screen_refraction_{name}" / "result.json",
            _minimal_fullboard_result(
                "fringe_xy",
                20.0,
                0.004 + strength,
                0.004 + strength,
                "all_frames",
                observed_name="simple" if name == "baseline" else f"screen_refraction_{name}",
                screen_refraction_px=strength,
            ),
        )
    _write_json(
        runs_root / "example_multifrequency_fringe_xy_board_validation" / "result.json",
        {
            "accepted": True,
            "target": {
                "active_pattern": "fringe_xy_multifrequency",
                "phase_steps": 4,
                "high_ring_pitch_px": 20.0,
                "low_frequency_multiplier": 4.0,
            },
            "frame_checks": [{"index": index} for index in range(16)],
            "decode": {
                "method": "phase_photometric_fringe_xy_multifrequency_self_decode",
                "center_rms_px": 0.01,
                "center_p95_px": 0.011,
            },
        },
    )


def _minimal_fullboard_result(
    active_pattern: str,
    pitch_px: float,
    residual_after: float,
    center_rms: float,
    frame_policy: str,
    observed_name: str = "simple",
    screen_refraction_px: float = 0.0,
) -> dict:
    observed = {"name": observed_name}
    if screen_refraction_px:
        observed["screen_refraction_px"] = screen_refraction_px
    return {
        "run_config": {
            "active_pattern": active_pattern,
            "ring_pitch_px": pitch_px,
            "residual_mode": "intensity",
        },
        "observed_imaging": observed,
        "optimization": {
            "initial_residual_rms": 0.02,
            "final_residual_rms": residual_after,
            "frame_policy": {"photometric_residual_frames": frame_policy},
            "grid_consistency_gate": {"accepted": True},
            "grid_validation": {"fullboard_photometric": {"image_rms_px": 0.03}},
        },
        "methods": {
            "fullboard_photometric": {
                "center_rms_px": center_rms,
                "center_p95_px": center_rms * 2.0,
                "center_max_px": center_rms * 3.0,
                "corner_rms_px": center_rms * 4.0,
            }
        },
    }


def _minimal_phase_methods_result(center_jitter_px: float) -> dict:
    method_names = [
        "phase_circular_grating",
        "phase_concentric_lowfreq",
        "phase_concentric_multifrequency",
        "phase_fringe_xy",
        "phase_fringe_xy_lowfreq",
        "phase_fringe_xy_multifrequency",
        "phase_photometric_grating",
        "phase_photometric_fringe_xy",
        "phase_photometric_fringe_xy_multifrequency",
    ]
    conditions = []
    for defocus in [0.0, 2.0, 5.0]:
        methods = {}
        for index, name in enumerate(method_names, 1):
            base = 20.0 if center_jitter_px and name in {"phase_fringe_xy", "phase_photometric_fringe_xy"} else 0.001 * index
            if name == "phase_photometric_fringe_xy_multifrequency" and center_jitter_px and defocus == 5.0:
                base = 0.004
            methods[name] = {
                "center_rms_px": base + defocus * 0.0001,
                "center_p95_px": base + 0.001,
                "center_max_px": base + 0.002,
                "failure_rate": 0.0,
            }
        conditions.append({"condition": {"defocus_radius_px": defocus}, "methods": methods})
    return {"run_config": {"center_jitter_px": center_jitter_px}, "conditions": conditions}


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_robust_ball_label_fixture(calibration_path: Path, left_dir: Path, right_dir: Path) -> None:
    left_dir.mkdir(parents=True, exist_ok=True)
    right_dir.mkdir(parents=True, exist_ok=True)
    width, height = 640, 480
    fx = fy = 500.0
    cx, cy = 320.0, 240.0
    baseline = 0.12
    calibration_path.write_text(
        json.dumps(
            {
                "image_size": [width, height],
                "camera_matrix_left": [[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]],
                "dist_coeffs_left": [0.0, 0.0, 0.0, 0.0, 0.0],
                "camera_matrix_right": [[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]],
                "dist_coeffs_right": [0.0, 0.0, 0.0, 0.0, 0.0],
                "rotation": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
                "translation": [[-baseline], [0.0], [0.0]],
            }
        ),
        encoding="utf-8",
    )
    points = [
        (-0.45, -0.22, 2.2),
        (-0.28, 0.18, 2.5),
        (-0.12, -0.05, 2.8),
        (0.08, 0.20, 3.1),
        (0.32, -0.18, 2.7),
        (0.48, 0.06, 3.4),
        (-0.38, 0.26, 3.2),
        (-0.18, -0.24, 3.6),
        (0.14, 0.02, 2.4),
        (0.36, 0.24, 3.8),
        (-0.52, 0.04, 2.9),
        (0.54, -0.05, 3.3),
        (-0.05, 0.30, 2.6),
        (0.22, -0.28, 3.0),
    ]
    for frame_id, (x, y, z) in enumerate(points):
        left_xy = _project_point(x, y, z, fx, fy, cx, cy)
        right_xy = _project_point(x - baseline, y, z, fx, fy, cx, cy)
        left_name = left_dir / f"session_cam1_frame_{frame_id:06d}.txt"
        right_name = right_dir / f"session_cam2_frame_{frame_id:06d}.txt"
        left_name.write_text(_yolo_row(left_xy, width, height), encoding="utf-8")
        right_name.write_text(_yolo_row(right_xy, width, height), encoding="utf-8")


def _project_point(x: float, y: float, z: float, fx: float, fy: float, cx: float, cy: float) -> tuple[float, float]:
    return fx * x / z + cx, fy * y / z + cy


def _yolo_row(point: tuple[float, float], width: int, height: int) -> str:
    x, y = point
    return f"0 {x / width:.9f} {y / height:.9f} 0.020000000 0.020000000\n"


def test_calibration_cli_route_dry_run_uses_unified_subcommands(capsys) -> None:
    exit_code = calibration_cli.main(["route", "run", "--dry-run", "--skip-handoff"])

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "calibration_cli.py capture validate-batch" in output
    assert "calibration_cli.py calibrate mono-phase" in output
    assert "calibration_cli.py route readiness" in output
    assert "experiments/calibration_precision_rehearsal" not in output


def test_calibration_cli_exposes_real_charuco_refine_help(capsys) -> None:
    try:
        calibration_cli.main(["calibrate", "real-charuco-refine", "--help"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("argparse help should exit")

    output = capsys.readouterr().out
    assert "--image-dir" in output
    assert "--saddle-rounds" in output


def test_calibration_cli_runs_imaging_chain_sensitivity_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "imaging_chain"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "imaging-chain-sensitivity",
            "--output",
            str(output_dir),
            "--scenario",
            "matched_defocus2",
            "--repeats",
            "1",
            "--no-images",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_charuco_rehearsal_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "charuco_rehearsal"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "charuco-rehearsal",
            "--output",
            str(output_dir),
            "--width",
            "640",
            "--height",
            "360",
            "--num-views",
            "6",
            "--min-valid-views",
            "2",
            "--min-corners",
            "8",
            "--squares-x",
            "6",
            "--squares-y",
            "5",
            "--texture-square-px",
            "80",
            "--refinement",
            "none",
            "--no-images",
            "--no-shot-noise",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_board_warp_sensitivity_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "board_warp"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "board-warp-sensitivity",
            "--output",
            str(output_dir),
            "--profile",
            "wide",
            "--width",
            "640",
            "--height",
            "360",
            "--num-views",
            "6",
            "--squares-x",
            "6",
            "--squares-y",
            "5",
            "--sensitivity",
            "none",
            "--compensation-rounds",
            "1",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_warped_board_image_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "warped_board"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "warped-board-image",
            "--output",
            str(output_dir),
            "--width",
            "960",
            "--height",
            "540",
            "--num-views",
            "10",
            "--min-views",
            "4",
            "--min-corners",
            "8",
            "--mesh-subdiv",
            "3",
            "--compensation-rounds",
            "1",
            "--no-images",
            "--no-shot-noise",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_joint_board_bundle_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "joint_board"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "joint-board-bundle",
            "--output",
            str(output_dir),
            "--width",
            "960",
            "--height",
            "540",
            "--num-views",
            "10",
            "--min-views",
            "4",
            "--min-corners",
            "8",
            "--mesh-subdiv",
            "3",
            "--sequential-rounds",
            "1",
            "--joint-iterations",
            "1",
            "--no-images",
            "--no-shot-noise",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_circle_grid_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "circle_grid"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "circle-grid",
            "--output",
            str(output_dir),
            "--width",
            "640",
            "--height",
            "360",
            "--num-views",
            "8",
            "--min-views",
            "4",
            "--no-images",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_phase_pattern_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_pattern"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "phase-pattern",
            "--output",
            str(output_dir),
            "--defocus-radii",
            "0",
            "--repeats",
            "1",
            "--no-images",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_phase_grid_reprojection_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_grid"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "phase-grid-reprojection",
            "--output",
            str(output_dir),
            "--width",
            "480",
            "--height",
            "270",
            "--cols",
            "4",
            "--rows",
            "3",
            "--num-views",
            "3",
            "--refine-rounds",
            "0",
            "--no-shot-noise",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_phase_fullboard_photometric_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_fullboard"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "phase-fullboard-photometric",
            "--output",
            str(output_dir),
            "--width",
            "320",
            "--height",
            "180",
            "--cols",
            "4",
            "--rows",
            "3",
            "--board-spacing",
            "55",
            "--board-margin",
            "45",
            "--no-images",
            "--no-shot-noise",
            "--optimization-scales",
            "0.5",
            "--residual-stride",
            "8",
            "--grid-validation-patch",
            "32",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_phase_reprojection_validation_sweep_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "phase_validation_sweep"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "phase-reprojection-validation-sweep",
            "--output",
            str(output_dir),
            "--width",
            "480",
            "--height",
            "270",
            "--cols",
            "4",
            "--rows",
            "3",
            "--num-views",
            "3",
            "--repeats",
            "1",
            "--scenarios",
            "simple",
            "--cross-validation-folds",
            "0",
            "--refine-rounds",
            "0",
            "--no-shot-noise",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_pose_coverage_sensitivity_smoke(tmp_path: Path) -> None:
    output_dir = tmp_path / "pose_coverage"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "pose-coverage-sensitivity",
            "--output",
            str(output_dir),
            "--width",
            "480",
            "--height",
            "270",
            "--cols",
            "4",
            "--rows",
            "3",
            "--num-views",
            "4",
            "--scenario",
            "default_like",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "result.json").exists()


def test_calibration_cli_runs_discocal_integration_with_fake_binary(tmp_path: Path) -> None:
    image_dir = tmp_path / "images"
    image_dir.mkdir()
    fake_mono = tmp_path / "fake_mono.py"
    fake_mono.write_text(
        "\n".join(
            [
                "#!/usr/bin/env python3",
                "from pathlib import Path",
                "import re",
                "import sys",
                "config = Path(sys.argv[1]).read_text(encoding='utf-8')",
                "match = re.search(r'img_dir: \"([^\"]+)\"', config)",
                "image_dir = Path(match.group(1))",
                "result_dir = image_dir / 'calibration_results'",
                "result_dir.mkdir(parents=True, exist_ok=True)",
                "(result_dir / 'intrinsic_parameters.yaml').write_text('fx: 100.0\\nfy: 101.0\\ncx: 50.0\\ncy: 51.0\\nreprojection_error: 0.01\\n', encoding='utf-8')",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    fake_mono.chmod(0o755)
    output_dir = tmp_path / "discocal"

    exit_code = calibration_cli.main(
        [
            "experiment",
            "discocal-integration",
            "--image-dir",
            str(image_dir),
            "--output",
            str(output_dir),
            "--mono-bin",
            str(fake_mono),
            "--timeout-sec",
            "5",
        ]
    )

    assert exit_code == 0
    assert (output_dir / "discocal_result.json").exists()
