from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from camera_calib_lab.capture.phase_quality import audit_phase_photometric_session
from camera_calib_lab.cli import main
from camera_calib_lab.contracts.camera import CameraSpec
from camera_calib_lab.contracts.session import CaptureSession, FrameSet
from camera_calib_lab.contracts.target import TargetSpec
from camera_calib_lab.io.json_io import write_json


def test_phase_photometric_audit_accepts_midrange_frames(tmp_path: Path) -> None:
    session = phase_session_with_constant_frames(tmp_path, 128)

    audit = audit_phase_photometric_session(session)

    assert audit["status"] == "ready"
    assert audit["summary"]["white_clip_max_pct"] == 0.0
    assert audit["summary"]["black_clip_max_pct"] == 0.0
    assert all(gate["accepted"] for gate in audit["gates"])


def test_phase_photometric_audit_flags_white_and_black_clipping(tmp_path: Path) -> None:
    white_session = phase_session_with_constant_frames(tmp_path / "white", 255)
    black_session = phase_session_with_constant_frames(tmp_path / "black", 0)

    white_audit = audit_phase_photometric_session(white_session)
    black_audit = audit_phase_photometric_session(black_session)

    assert white_audit["status"] == "partial"
    assert "white_clip_ok" in failed_gate_names(white_audit)
    assert white_audit["summary"]["white_clip_max_pct"] == 100.0
    assert black_audit["status"] == "partial"
    assert "black_clip_ok" in failed_gate_names(black_audit)
    assert black_audit["summary"]["black_clip_max_pct"] == 100.0


def test_capture_audit_phase_cli_writes_artifact(tmp_path: Path, capsys) -> None:
    session = phase_session_with_constant_frames(tmp_path / "session", 128)
    session_root = tmp_path / "session"
    write_json(session_root / "session.json", session.to_json_dict())
    output = tmp_path / "phase_audit.json"

    exit_code = main(["capture", "audit-phase", "--session", str(session_root), "--output", str(output)])

    assert exit_code == 0
    assert output.is_file()
    assert '"status": "ready"' in capsys.readouterr().out


def failed_gate_names(audit: dict[str, object]) -> set[str]:
    return {str(gate["name"]) for gate in audit["gates"] if not gate["accepted"]}  # type: ignore[index]


def phase_session_with_constant_frames(root: Path, value: int) -> CaptureSession:
    root.mkdir(parents=True, exist_ok=True)
    frame_paths = []
    for index in range(16):
        path = root / "cam1" / "view001" / f"phase_{index:02d}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        image = np.full((24, 32), int(value), dtype=np.uint8)
        assert cv2.imwrite(str(path), image)
        frame_paths.append(path)
    return CaptureSession(
        session_id=root.name,
        topology="mono",
        target=TargetSpec(
            target_id="phase.screen",
            target_type="phase_screen",
            parameters={
                "active_pattern": "fringe_xy_multifrequency",
                "phase_steps": 4,
                "high_pitch_px": 28.0,
                "low_frequency_multiplier": 4.0,
                "cols": 6,
                "rows": 4,
                "board_margin_px": 72.0,
            },
            physical_units="screen_px_or_m_from_ppi",
        ),
        camera=CameraSpec(camera_id="cam1", width_px=32, height_px=24, fps=30.0),
        frames=(
            FrameSet(
                view_id="view001",
                camera_id="cam1",
                frame_paths=tuple(frame_paths),
                frame_role="phase_sequence",
            ),
        ),
        source="real",
    )
