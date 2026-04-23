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
            )
        )
    return samples


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")


def _optional_float(value):
    if value is None:
        return None
    return float(value)
