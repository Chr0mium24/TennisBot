#!/usr/bin/env python3

from pathlib import Path
import json
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from tennisbotcv_minimal.render import FrameRenderer
from tennisbotcv_minimal.types import FrameSample


def main() -> int:
    output_dir = REPO_ROOT / "data" / "samples" / "image_sequence"
    output_dir.mkdir(parents=True, exist_ok=True)

    renderer = FrameRenderer(width=64, height=36)
    samples = [
        (0, 0.00, 8, 24),
        (1, 0.04, 14, 22),
        (2, 0.08, 20, 20),
        (3, 0.12, 27, 18),
        (4, 0.16, 35, 17),
        (5, 0.20, 43, 17),
        (6, 0.24, 50, 18),
        (7, 0.28, 56, 20),
    ]

    metadata_rows = []
    for frame_id, timestamp, x, y in samples:
        file_name = f"frame_{frame_id:04d}.ppm"
        renderer.render(
            output_dir / file_name,
            FrameSample(frame_id=frame_id, timestamp=timestamp, ball_x=x, ball_y=y),
            detection=None,
            track=None,
            state=None,
            prediction=None,
        )
        metadata_rows.append(
            {
                "frame_id": frame_id,
                "timestamp": timestamp,
                "file_name": file_name,
                "ball": {"x": x, "y": y},
            }
        )

    with (output_dir / "frames.jsonl").open("w", encoding="utf-8") as handle:
        for row in metadata_rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
