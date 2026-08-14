from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2

from ball_trajectory_lab.stereo_types import StereoFrameSample


@dataclass
class StereoDatasetSpec:
    mode: str
    left_path: Path
    right_path: Path
    fps: float | None = None


class StereoDataset:
    def iter_samples(self):
        raise NotImplementedError


class StereoVideoPairDataset(StereoDataset):
    def __init__(self, left_path: Path, right_path: Path, fps: float | None = None) -> None:
        self.left_path = left_path
        self.right_path = right_path
        self.frame_rate = fps
        self.actual_fps: float | None = None
        self.left_size: tuple[int, int] | None = None
        self.right_size: tuple[int, int] | None = None

    def iter_samples(self):
        left_cap = cv2.VideoCapture(str(self.left_path))
        right_cap = cv2.VideoCapture(str(self.right_path))
        if not left_cap.isOpened():
            raise ValueError(f"Cannot open left video: {self.left_path}")
        if not right_cap.isOpened():
            raise ValueError(f"Cannot open right video: {self.right_path}")

        try:
            fps = self.frame_rate or left_cap.get(cv2.CAP_PROP_FPS) or right_cap.get(cv2.CAP_PROP_FPS) or 25.0
            self.actual_fps = float(fps)
            self.left_size = (
                int(left_cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
                int(left_cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
            )
            self.right_size = (
                int(right_cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
                int(right_cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
            )

            frame_id = 0
            while True:
                left_ok, left_frame = left_cap.read()
                right_ok, right_frame = right_cap.read()
                if not left_ok or not right_ok:
                    break

                yield StereoFrameSample(
                    frame_id=frame_id,
                    timestamp=frame_id / fps,
                    left_pixels=left_frame,
                    right_pixels=right_frame,
                )
                frame_id += 1
        finally:
            left_cap.release()
            right_cap.release()


def build_stereo_dataset(spec: StereoDatasetSpec) -> StereoDataset:
    if spec.mode == "stereo_video_pair":
        return StereoVideoPairDataset(spec.left_path, spec.right_path, spec.fps)
    raise ValueError(f"Unsupported stereo dataset mode: {spec.mode}")
