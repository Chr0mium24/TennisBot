from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from camera_calib_lab.contracts.session import FrameSet
from camera_calib_lab.detection.phase.decode import read_phase_frames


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
