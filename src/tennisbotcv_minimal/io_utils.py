from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from tennisbotcv_minimal.types import FrameSample


def load_samples(path: Path) -> list[FrameSample]:
    samples: list[FrameSample] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        ball = payload.get("ball") or {}
        samples.append(
            FrameSample(
                frame_id=int(payload["frame_id"]),
                timestamp=float(payload["timestamp"]),
                ball_x=_optional_float(ball.get("x")),
                ball_y=_optional_float(ball.get("y")),
                image_path=None,
            )
        )
    return samples


def load_image_sequence(path: Path) -> list[FrameSample]:
    metadata_path = path / "frames.jsonl"
    samples: list[FrameSample] = []
    for line in metadata_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        samples.append(
            FrameSample(
                frame_id=int(payload["frame_id"]),
                timestamp=float(payload["timestamp"]),
                ball_x=_optional_float((payload.get("ball") or {}).get("x")),
                ball_y=_optional_float((payload.get("ball") or {}).get("y")),
                image_path=str(path / payload["file_name"]),
            )
        )
    return samples


def load_frame_directory(path: Path) -> list[FrameSample]:
    metadata_path = path / "frames.jsonl"
    frames_root = path / "frames"
    samples: list[FrameSample] = []
    for line in metadata_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        samples.append(
            FrameSample(
                frame_id=int(payload["frame_id"]),
                timestamp=float(payload["timestamp"]),
                ball_x=_optional_float((payload.get("ball") or {}).get("x")),
                ball_y=_optional_float((payload.get("ball") or {}).get("y")),
                image_path=str(frames_root / payload["file_name"]),
            )
        )
    return samples


def load_detection_map(path: Path) -> dict[int, dict]:
    detections: dict[int, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        detections[int(payload["frame_id"])] = payload
    return detections


def load_ppm_pixels(path: Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    with path.open("rb") as handle:
        magic = handle.readline().strip()
        if magic not in {b"P3", b"P6"}:
            raise ValueError(f"Unsupported PPM format: {magic!r}")

        tokens: list[bytes] = []
        while len(tokens) < 3:
            line = handle.readline()
            if not line:
                break
            line = line.split(b"#", 1)[0].strip()
            if not line:
                continue
            tokens.extend(line.split())

        width = int(tokens[0])
        height = int(tokens[1])
        max_value = int(tokens[2])
        if max_value != 255:
            raise ValueError("Only max value 255 is supported for PPM parsing.")

        if magic == b"P6":
            data = handle.read(width * height * 3)
            pixels = [
                (data[index], data[index + 1], data[index + 2])
                for index in range(0, len(data), 3)
            ]
            return width, height, pixels

        text = handle.read().decode("ascii")
        values = [int(value) for value in text.split()]
        pixels = [
            (values[index], values[index + 1], values[index + 2])
            for index in range(0, len(values), 3)
        ]
        return width, height, pixels


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")


def _optional_float(value):
    if value is None:
        return None
    return float(value)
