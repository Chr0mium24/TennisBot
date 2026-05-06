#!/usr/bin/env python3

from pathlib import Path
import json
import shutil


REPO_ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    src_dir = REPO_ROOT / "data" / "samples" / "image_sequence"
    dst_dir = REPO_ROOT / "data" / "samples" / "frame_directory"
    frames_dir = dst_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    metadata_rows = []
    detection_rows = []

    for src_path in sorted(src_dir.glob("frame_*.ppm")):
        dst_path = frames_dir / src_path.name
        shutil.copyfile(src_path, dst_path)

    frames_jsonl = src_dir / "frames.jsonl"
    for line in frames_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        metadata_rows.append(payload)
        ball = payload.get("ball") or {}
        detection_rows.append(
            {
                "frame_id": payload["frame_id"],
                "timestamp": payload["timestamp"],
                "detections": [
                    {
                        "x": ball.get("x"),
                        "y": ball.get("y"),
                        "bbox_x": float(ball.get("x", 0) - 2),
                        "bbox_y": float(ball.get("y", 0) - 2),
                        "bbox_w": 4.0,
                        "bbox_h": 4.0,
                        "confidence": 0.92,
                        "source": "sample_external_file",
                    },
                    {
                        "x": float((ball.get("x", 0) or 0) + 14),
                        "y": float(max(2, (ball.get("y", 0) or 0) - 10)),
                        "bbox_x": float((ball.get("x", 0) or 0) + 12),
                        "bbox_y": float(max(0, (ball.get("y", 0) or 0) - 12)),
                        "bbox_w": 5.0,
                        "bbox_h": 5.0,
                        "confidence": 0.88,
                        "source": "sample_distractor",
                    },
                ],
            }
        )

    with (dst_dir / "frames.jsonl").open("w", encoding="utf-8") as handle:
        for row in metadata_rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

    with (dst_dir / "detections.jsonl").open("w", encoding="utf-8") as handle:
        for row in detection_rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
