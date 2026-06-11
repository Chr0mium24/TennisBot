from __future__ import annotations

import csv
import math
from html import escape
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.experiment import ExperimentResult


def write_ranking_csv(result: ExperimentResult, output_path: Path) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["rank", "method", "primary_metric", "score"])
        writer.writeheader()
        for row in result.rankings:
            writer.writerow(
                {
                    "rank": row.get("rank", ""),
                    "method": row.get("method", ""),
                    "primary_metric": row.get("primary_metric", ""),
                    "score": row.get("score", ""),
                }
            )
    return {"kind": "ranking_csv", "path": str(output_path), "description": "Method ranking table"}


def ranking_svg(result: ExperimentResult, width: int = 960, row_height: int = 44) -> str:
    rows = list(result.rankings)
    chart_height = max(1, len(rows)) * row_height
    height = 104 + chart_height
    label_width = 300
    plot_width = max(120, width - label_width - 80)
    finite_scores = [float(row["score"]) for row in rows if is_finite_number(row.get("score"))]
    max_score = max(finite_scores) if finite_scores else 1.0
    metric = str(rows[0].get("primary_metric", "score")) if rows else "score"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#f7f8fa"/>',
        f'<text x="24" y="34" font-family="system-ui, sans-serif" font-size="22" font-weight="700" fill="#1f2933">{escape(result.experiment_id)}</text>',
        f'<text x="24" y="60" font-family="system-ui, sans-serif" font-size="14" fill="#52616f">Ranking by {escape(metric)}; lower is better.</text>',
    ]
    if not rows:
        parts.append('<text x="24" y="104" font-family="system-ui, sans-serif" font-size="16" fill="#52616f">No ranked methods.</text>')
    for index, row in enumerate(rows):
        y = 92 + index * row_height
        score = float(row["score"]) if is_finite_number(row.get("score")) else max_score
        bar_width = max(2, int(round(plot_width * score / max(max_score, 1e-12))))
        parts.extend(
            [
                f'<text x="24" y="{y + 24}" font-family="system-ui, sans-serif" font-size="14" fill="#1f2933">#{escape(str(row.get("rank", "")))}</text>',
                f'<text x="66" y="{y + 24}" font-family="system-ui, sans-serif" font-size="14" fill="#1f2933">{escape(str(row.get("method", "")))}</text>',
                f'<rect x="{label_width}" y="{y + 6}" width="{plot_width}" height="24" fill="#e1e7ef"/>',
                f'<rect x="{label_width}" y="{y + 6}" width="{bar_width}" height="24" fill="#2f80ed"/>',
                f'<text x="{label_width + plot_width + 12}" y="{y + 24}" font-family="system-ui, sans-serif" font-size="13" fill="#1f2933">{format_score(row.get("score"))}</text>',
            ]
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write_ranking_svg(result: ExperimentResult, output_path: Path) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(ranking_svg(result), encoding="utf-8")
    return {"kind": "ranking_svg", "path": str(output_path), "description": "Method ranking SVG"}


def write_ranking_artifacts(result: ExperimentResult, artifact_dir: Path) -> list[dict[str, Any]]:
    return [
        write_ranking_csv(result, artifact_dir / "ranking.csv"),
        write_ranking_svg(result, artifact_dir / "ranking.svg"),
    ]


def is_finite_number(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def format_score(value: Any) -> str:
    if not is_finite_number(value):
        return "n/a"
    return f"{float(value):.6g}"
