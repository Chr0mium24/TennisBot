from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .dataset import DatasetReport, validate_dataset


def write_markdown_eval(report: DatasetReport, output: Path, *, title: str = "Evaluation Report") -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    issue_lines = "\n".join(
        f"- `{issue.path}`: {issue.message}" for issue in report.issues[:50]
    ) or "- No validation issues."
    if len(report.issues) > 50:
        issue_lines += f"\n- ... {len(report.issues) - 50} more issues omitted."

    camera_lines = "\n".join(
        f"- `{camera}`: {count} labels" for camera, count in sorted(report.cameras.items())
    ) or "- No camera labels found."

    text = f"""# {title}

Generated: {datetime.now(timezone.utc).isoformat()}

## Dataset Summary

- Dataset root: `{report.dataset_root}`
- Images: {report.images}
- Labels: {report.labels}
- Positive labels: {report.positives}
- Empty negative labels: {report.negatives}
- Labels missing matching images: {report.missing_images}
- Validation status: {"PASS" if report.valid else "FAIL"}

## Labels By Camera

{camera_lines}

## Validation Issues

{issue_lines}
"""
    output.write_text(text, encoding="utf-8")


def write_eval_outputs(dataset_root: Path, output_dir: Path, *, require_images: bool) -> DatasetReport:
    output_dir.mkdir(parents=True, exist_ok=True)
    report = validate_dataset(dataset_root, require_images=require_images)
    metrics = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": report.to_dict(),
    }
    (output_dir / "eval_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    write_markdown_eval(report, output_dir / "eval_report.md")
    return report
