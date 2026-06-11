from __future__ import annotations

from tennisbotcv.calibration.targets.phase_schema import (
    PhaseDisplaySpec,
    expected_frame_count,
    frame_specs_for_target,
    PhaseGeometrySpec,
    PhasePhysicalSizeSpec,
    PhaseTargetManifest,
    PhaseTargetSpec,
    phase_axis_groups,
    photometric_frame_policy,
    split_multifrequency_fringe_frames,
)


def test_multifrequency_frame_schema_defines_capture_order_and_photometric_policy() -> None:
    specs = frame_specs_for_target(
        active_pattern="fringe_xy_multifrequency",
        phase_steps=4,
        high_pitch_px=20.0,
        lowfreq_multiplier=4.0,
    )

    assert expected_frame_count("fringe_xy_multifrequency", 4) == 16
    assert len(specs) == 16
    assert specs[0] == {"frequency_role": "low", "axis": "x", "pitch_px": 80.0, "phase_step": 0}
    assert specs[7] == {"frequency_role": "low", "axis": "y", "pitch_px": 80.0, "phase_step": 3}
    assert specs[8] == {"frequency_role": "high", "axis": "x", "pitch_px": 20.0, "phase_step": 0}
    assert specs[15] == {"frequency_role": "high", "axis": "y", "pitch_px": 20.0, "phase_step": 3}

    frames = list(range(16))
    groups = phase_axis_groups(frames, "fringe_xy_multifrequency", 4)
    lowfreq, highfreq = split_multifrequency_fringe_frames(frames, 4)
    policy = photometric_frame_policy("fringe_xy_multifrequency", 4)

    assert groups == {
        "low_x": [0, 1, 2, 3],
        "low_y": [4, 5, 6, 7],
        "high_x": [8, 9, 10, 11],
        "high_y": [12, 13, 14, 15],
    }
    assert lowfreq == list(range(8))
    assert highfreq == list(range(8, 16))
    assert policy["photometric_residual_frames"] == "high_frequency_only"
    assert policy["frame_indices"] == list(range(8, 16))


def test_single_frequency_frame_schema_uses_all_frames_for_photometric_fit() -> None:
    specs = frame_specs_for_target(
        active_pattern="fringe_xy",
        phase_steps=4,
        high_pitch_px=20.0,
        lowfreq_multiplier=4.0,
    )

    assert expected_frame_count({"active_pattern": "fringe_xy", "phase_steps": 4}) == 8
    assert [spec["axis"] for spec in specs] == ["x", "x", "x", "x", "y", "y", "y", "y"]
    assert phase_axis_groups(list(range(8)), "fringe_xy", 4) == {
        "x": [0, 1, 2, 3],
        "y": [4, 5, 6, 7],
    }
    assert photometric_frame_policy("fringe_xy", 4)["frame_indices"] == list(range(8))


def test_phase_target_manifest_serializes_existing_manifest_shape() -> None:
    manifest = PhaseTargetManifest(
        created_at="2026-06-11T00:00:00+00:00",
        status="ready",
        target=PhaseTargetSpec(
            active_pattern="fringe_xy_multifrequency",
            cols=4,
            rows=3,
            control_points=12,
            texture_width_px=300,
            texture_height_px=220,
            board_spacing_px=64.0,
            board_margin_px=52.0,
            ring_pitch_px=20.0,
            high_ring_pitch_px=20.0,
            low_frequency_multiplier=4.0,
            low_ring_pitch_px=80.0,
            phase_steps=4,
            physical_size_from_ppi=PhasePhysicalSizeSpec(
                width_mm=47.625,
                height_mm=34.925,
                screen_ppi=160.0,
            ),
        ),
        display=PhaseDisplaySpec(
            frame_hold_ms=900,
            html="display.html",
            notes=["fullscreen"],
        ),
        geometry=PhaseGeometrySpec(
            centers_px=[[52.0, 52.0]],
            corners_px=[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        ),
        frames=[
            {
                "index": 0,
                "path": "frames/phase_00.png",
                "frequency_role": "low",
                "axis": "x",
                "pitch_px": 80.0,
                "phase_step": 0,
            }
        ],
        run_config={"active_pattern": "fringe_xy_multifrequency"},
    )

    payload = manifest.to_json_dict()

    assert payload["target"]["active_pattern"] == "fringe_xy_multifrequency"
    assert payload["target"]["physical_size_from_ppi"]["screen_ppi"] == 160.0
    assert payload["display"]["html"] == "display.html"
    assert payload["geometry"]["centers_px"] == [[52.0, 52.0]]
    assert payload["frames"][0]["frequency_role"] == "low"
