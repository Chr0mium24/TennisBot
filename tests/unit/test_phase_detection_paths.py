from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from camera_calib_lab.contracts.session import FrameSet
from camera_calib_lab.detection.phase.decode import (
    phase_acceptance_threshold_px,
    phase_geometry_for_decode,
    read_phase_frames,
)
from camera_calib_lab.registries.loader import load_builtin_plugins
from camera_calib_lab.registries.methods import method_registry
from camera_calib_lab.registries.targets import target_registry
from camera_calib_lab.simulation.render_phase import render_camera_model_phase_session


def test_phase_frame_reader_uses_existing_repo_relative_capture_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    frame_path = Path("captures/local/phase_session/cam1/view001/phase_00.png")
    frame_path.parent.mkdir(parents=True)
    assert cv2.imwrite(str(frame_path), np.full((12, 16), 127, dtype=np.uint8))
    frame_set = FrameSet(
        view_id="view001",
        camera_id="cam1",
        frame_paths=(frame_path,),
        frame_role="phase_sequence",
    )

    frames = read_phase_frames(frame_set, Path("captures/local/phase_session"))

    assert len(frames) == 1
    assert frames[0].shape == (12, 16)


def test_phase_geometry_can_infer_image_homography_from_active_sequence() -> None:
    frame_a = np.zeros((120, 160), dtype=np.uint8)
    frame_b = np.zeros((120, 160), dtype=np.uint8)
    frame_a[30:100, 20:125] = 40
    frame_b[30:100, 20:125] = 220
    manifest = {
        "source_size_px": [100, 80],
        "geometry": {
            "centers_px": [[25.0, 20.0], [75.0, 60.0]],
        },
    }

    geometry = phase_geometry_for_decode(manifest, [frame_a, frame_b])

    assert geometry["homography_source"] == "inferred_from_phase_sequence"
    assert "source_to_image_homography" in geometry
    assert "image_quad_px" in geometry
    assert geometry["centers_px"] != manifest["geometry"]["centers_px"]
    assert geometry["phase_reference_px"] == manifest["geometry"]["centers_px"]


def test_real_inferred_phase_homography_uses_image_scaled_acceptance_gate() -> None:
    threshold = phase_acceptance_threshold_px(
        configured_threshold_px=1.0,
        geometry={"homography_source": "inferred_from_phase_sequence"},
        image_size=(3840, 2160),
        session_source="real",
    )

    assert threshold == 96.0


def test_synthetic_phase_homography_keeps_configured_acceptance_gate() -> None:
    threshold = phase_acceptance_threshold_px(
        configured_threshold_px=1.0,
        geometry={"homography_source": "inferred_from_phase_sequence"},
        image_size=(640, 360),
        session_source="synthetic",
    )

    assert threshold == 1.0


def test_photometric_phase_method_uses_refinement_detector() -> None:
    load_builtin_plugins()

    method = method_registry.get("phase.mono.photometric_candidate_reprojection")

    assert method.detector_id == "phase.multifrequency_decode.photometric_refined"


def test_rendered_phase_can_force_inferred_geometry_manifest(tmp_path: Path) -> None:
    load_builtin_plugins()
    spec = target_registry.get("phase.screen").default_spec()

    render_camera_model_phase_session(
        spec,
        tmp_path / "rendered_phase",
        view_count=1,
        source_size=(320, 180),
        image_size=(320, 180),
        manifest_geometry_mode="inferred",
        temporal_blend=0.2,
    )

    manifest = json.loads((tmp_path / "rendered_phase" / "cam1" / "view001" / "manifest.json").read_text(encoding="utf-8"))
    assert "source_to_image_homography" not in manifest["geometry"]
    assert "render_truth_source_to_image_homography" in manifest["geometry"]
