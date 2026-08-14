from __future__ import annotations

from camera_calib_lab.contracts.experiment import ExperimentResult


def experiment_summary_markdown(result: ExperimentResult) -> str:
    lines = [
        f"# {result.experiment_id}",
        "",
        f"- status: {result.status}",
        f"- run: {result.run_id}",
        f"- recommendation: {result.recommendation or 'n/a'}",
        "",
        "## Rankings",
        "",
        "| rank | method | primary metric | score |",
        "|---:|---|---|---:|",
    ]
    for row in result.rankings:
        lines.append(
            f"| {row['rank']} | {row['method']} | {row['primary_metric']} | {float(row['score']):.6f} |"
        )
    if result.artifacts:
        lines.extend(["", "## Artifacts", "", "| kind | path | description |", "|---|---|---|"])
        for artifact in result.artifacts:
            lines.append(f"| {artifact.kind} | {artifact.path} | {artifact.description or 'n/a'} |")
    if result.failures:
        lines.extend(["", "## Failures", ""])
        lines.extend(f"- {item}" for item in result.failures)
    if result.caveats:
        lines.extend(["", "## Caveats", ""])
        lines.extend(f"- {item}" for item in result.caveats)
    lines.append("")
    return "\n".join(lines)
