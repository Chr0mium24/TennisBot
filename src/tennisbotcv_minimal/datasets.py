from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tennisbotcv_minimal.io_utils import load_frame_directory, load_image_sequence, load_samples
from tennisbotcv_minimal.types import FrameSample


@dataclass
class DatasetSpec:
    mode: str
    path: Path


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


def build_dataset(spec: DatasetSpec) -> FrameDataset:
    if spec.mode == "track_jsonl":
        return TrackJsonlDataset(spec.path)
    if spec.mode == "image_sequence":
        return ImageSequenceDataset(spec.path)
    if spec.mode == "frame_directory":
        return FrameDirectoryDataset(spec.path)
    raise ValueError(f"Unsupported dataset mode: {spec.mode}")
