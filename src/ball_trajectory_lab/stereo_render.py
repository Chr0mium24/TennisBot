from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ball_trajectory_lab.stereo_types import BallState3D, Prediction3D, StereoDetectionMatch, StereoFrameSample


class StereoVideoRenderer:
    def __init__(self, output_path: Path, fps: float, frame_size: tuple[int, int]) -> None:
        width, height = frame_size
        self.writer = cv2.VideoWriter(
            str(output_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (width * 2, height),
        )

    def render(
        self,
        sample: StereoFrameSample,
        left_frame: np.ndarray,
        right_frame: np.ndarray,
        match: StereoDetectionMatch | None,
        state: BallState3D | None,
        prediction: Prediction3D | None,
    ) -> None:
        left_overlay = left_frame.copy()
        right_overlay = right_frame.copy()

        if match is not None:
            lx, ly = int(match.left_detection.x), int(match.left_detection.y)
            rx, ry = int(match.right_detection.x), int(match.right_detection.y)
            cv2.circle(left_overlay, (lx, ly), 5, (0, 220, 255), -1)
            cv2.circle(right_overlay, (rx, ry), 5, (0, 220, 255), -1)
            cv2.putText(
                left_overlay,
                f"disp={match.disparity_px:.2f} epi={match.epipolar_error_px:.2f}",
                (8, 24),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (220, 220, 220),
                1,
            )

        if state is not None:
            text = f"xyz=({state.x:.2f},{state.y:.2f},{state.z:.2f}) v=({state.vx:.2f},{state.vy:.2f},{state.vz:.2f})"
            cv2.putText(left_overlay, text, (8, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 255, 120), 1)
            cv2.putText(right_overlay, state.tracking_status, (8, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 255, 120), 1)

        if prediction is not None and prediction.time_to_landing is not None:
            cv2.putText(
                left_overlay,
                f"landing=({prediction.landing_x:.2f},{prediction.landing_y:.2f}) t={prediction.time_to_landing:.2f}s",
                (8, 72),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (80, 80, 255),
                1,
            )

        cv2.putText(
            left_overlay,
            f"left frame={sample.frame_id} t={sample.timestamp:.3f}s",
            (8, left_overlay.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (220, 220, 220),
            1,
        )
        cv2.putText(
            right_overlay,
            f"right frame={sample.frame_id} t={sample.timestamp:.3f}s",
            (8, right_overlay.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (220, 220, 220),
            1,
        )

        combined = np.hstack([left_overlay, right_overlay])
        self.writer.write(combined)

    def release(self) -> None:
        self.writer.release()
