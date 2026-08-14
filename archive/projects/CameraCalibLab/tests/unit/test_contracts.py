from __future__ import annotations

from pathlib import Path

from camera_calib_lab.contracts import (
    ArtifactStatus,
    CameraSpec,
    CaptureSession,
    FrameSet,
    ObservationSet,
    ObservationView,
    TargetSpec,
)


def test_capture_session_serializes_paths_and_status_values() -> None:
    target = TargetSpec(target_id="charuco.board", target_type="charuco")
    camera = CameraSpec(camera_id="cam1", width_px=640, height_px=480)
    frames = (
        FrameSet(
            view_id="view001",
            camera_id="cam1",
            frame_paths=(Path("captures/local/session/cam1/view001/image.png"),),
            frame_role="passive",
        ),
    )

    session = CaptureSession(
        session_id="session001",
        topology="mono",
        target=target,
        camera=camera,
        frames=frames,
    )

    payload = session.to_json_dict()

    assert payload["session_id"] == "session001"
    assert payload["target"]["target_type"] == "charuco"
    assert payload["frames"][0]["frame_paths"][0].endswith("image.png")


def test_observation_set_filters_accepted_views() -> None:
    accepted = ObservationView(
        view_id="view001",
        camera_id="cam1",
        frame_paths=(Path("image.png"),),
        object_points=((0.0, 0.0, 0.0),),
        image_points=((10.0, 10.0),),
    )
    rejected = ObservationView(
        view_id="view002",
        camera_id="cam1",
        frame_paths=(Path("bad.png"),),
        object_points=(),
        image_points=(),
        accepted=False,
        rejection_reason="no target detected",
    )
    observations = ObservationSet(
        observation_id="obs001",
        target_type="charuco",
        topology="mono",
        image_size=(640, 480),
        views=(accepted, rejected),
    )

    assert observations.accepted_views() == (accepted,)
    assert observations.to_json_dict()["views"][1]["accepted"] is False


def test_artifact_status_is_json_ready_string() -> None:
    assert str(ArtifactStatus.READY) == "ready"
