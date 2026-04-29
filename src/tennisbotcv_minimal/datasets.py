from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2

from tennisbotcv_minimal.io_utils import load_frame_directory, load_image_sequence, load_samples
from tennisbotcv_minimal.types import FrameSample


@dataclass
class DatasetSpec:
    mode: str
    path: Path
    fps: float | None = None


class FrameDataset:
    def load(self) -> list[FrameSample]:
        raise NotImplementedError


class TrackJsonlDataset(FrameDataset):
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[FrameSample]:
        return load_samples(self.path)


class ImageSequenceDataset(FrameDataset):
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[FrameSample]:
        return load_image_sequence(self.path)


class FrameDirectoryDataset(ImageSequenceDataset):
    def load(self) -> list[FrameSample]:
        return load_frame_directory(self.path)


class VideoDataset(FrameDataset):
    def __init__(self, path: Path, fps: float | None = None) -> None:
        self.path = path
        self.frame_rate = fps

    def load(self) -> list[FrameSample]:
        cap = cv2.VideoCapture(str(self.path))
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {self.path}")

        fps = self.frame_rate or cap.get(cv2.CAP_PROP_FPS) or 25.0
        samples: list[FrameSample] = []
        frame_id = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break
            samples.append(
                FrameSample(
                    frame_id=frame_id,
                    timestamp=frame_id / fps,
                    ball_x=None,
                    ball_y=None,
                    image_path=None,
                    pixels=frame,
                )
            )
            frame_id += 1

        cap.release()
        return samples


def build_dataset(spec: DatasetSpec) -> FrameDataset:
    if spec.mode == "track_jsonl":
        return TrackJsonlDataset(spec.path)
    if spec.mode == "image_sequence":
        return ImageSequenceDataset(spec.path)
    if spec.mode == "frame_directory":
        return FrameDirectoryDataset(spec.path)
    if spec.mode == "video_file":
        return VideoDataset(spec.path, spec.fps)
    raise ValueError(f"Unsupported dataset mode: {spec.mode}")
