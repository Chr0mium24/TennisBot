from __future__ import annotations

from pathlib import Path

from tennisbotcv.calibration.targets import phase_assets as asset_validator
from tennisbotcv.calibration.targets import phase_asset_generator as generator
from tennisbotcv.calibration.workflows import phase_capture_sequence as capture_validator


def test_multifrequency_fringe_asset_and_capture_self_validation(tmp_path: Path) -> None:
    output_dir = tmp_path / "target"
    args = generator.parse_args_from(
        [
            "--output",
            str(output_dir),
            "--active-pattern",
            "fringe_xy_multifrequency",
            "--cols",
            "4",
            "--rows",
            "3",
            "--board-spacing",
            "64",
            "--board-margin",
            "52",
            "--ring-pitch",
            "20",
            "--lowfreq-multiplier",
            "4",
            "--phase-steps",
            "4",
        ]
    )
    manifest = generator.generate_assets(args)
    manifest_path = output_dir / "manifest.json"

    assert manifest["target"]["active_pattern"] == "fringe_xy_multifrequency"
    assert len(manifest["frames"]) == 16
    assert manifest["frames"][0]["frequency_role"] == "low"
    assert manifest["frames"][8]["frequency_role"] == "high"

    asset_report = asset_validator.validate_assets(
        manifest_path=manifest_path,
        manifest=asset_validator.load_manifest(manifest_path),
        patch_size_px=48,
        max_decode_rms_px=0.05,
        max_decode_p95_px=0.08,
        max_clip_fraction=0.005,
    )

    assert asset_report["accepted"] is True
    assert asset_report["decode"]["method"] == "phase_photometric_fringe_xy_multifrequency_self_decode"

    capture_report, rectified = capture_validator.validate_capture_sequence(
        manifest_path=manifest_path,
        manifest=asset_validator.load_manifest(manifest_path),
        capture_glob="",
        frames_dir=None,
        image_corners_arg="",
        patch_size_px=48,
        max_decode_rms_px=0.05,
        max_decode_p95_px=0.08,
        max_clip_fraction=0.02,
        max_mean_residual_gray=6.0,
        min_phase_contrast_ratio=0.45,
        min_phase_axis_balance=0.92,
    )

    assert len(rectified) == 16
    assert capture_report["accepted"] is True
    assert capture_report["decode"]["method"] == "phase_photometric_fringe_xy_multifrequency_self_decode"
    assert set(capture_report["phase_contrast_check"]["observed"]["axes"]) == {
        "high_x",
        "high_y",
        "low_x",
        "low_y",
    }
