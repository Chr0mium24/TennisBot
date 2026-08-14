from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

from camera_calib_lab.contracts.experiment import ExperimentResult


def experiment_review_html(result: ExperimentResult, relative_links: dict[str, str] | None = None) -> str:
    links = relative_links or {}
    payload = result.to_json_dict()
    method_rows = payload.get("metrics", {}).get("method_rows", [])
    title = f"{result.experiment_id} review"
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '  <meta charset="utf-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1">',
            f"  <title>{escape(title)}</title>",
            "  <style>",
            "    :root { color-scheme: light; font-family: system-ui, sans-serif; }",
            "    body { margin: 32px; color: #1f2933; background: #f7f8fa; }",
            "    main { max-width: 1080px; margin: 0 auto; }",
            "    h1, h2 { margin: 0 0 12px; }",
            "    section { margin: 24px 0; }",
            "    table { width: 100%; border-collapse: collapse; background: white; }",
            "    th, td { padding: 10px 12px; border-bottom: 1px solid #d8dee8; text-align: left; }",
            "    th { background: #e9edf3; font-size: 0.9rem; }",
            "    code, pre { background: #eef2f7; border-radius: 4px; }",
            "    code { padding: 2px 4px; }",
            "    pre { padding: 14px; overflow: auto; }",
            "    .facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }",
            "    .fact { background: white; border: 1px solid #d8dee8; border-radius: 6px; padding: 12px; }",
            "    .fact b { display: block; font-size: 0.78rem; color: #52616f; text-transform: uppercase; }",
            "    a { color: #005ea8; }",
            "  </style>",
            "</head>",
            "<body>",
            "  <main>",
            f"    <h1>{escape(result.experiment_id)}</h1>",
            render_facts(payload),
            render_links(links),
            render_rankings(payload.get("rankings", [])),
            render_method_rows(method_rows),
            render_failures(payload.get("failures", [])),
            render_caveats(payload.get("caveats", [])),
            "    <section>",
            "      <h2>Raw Result</h2>",
            f"      <pre>{escape(json.dumps(payload, indent=2, sort_keys=True))}</pre>",
            "    </section>",
            "  </main>",
            "</body>",
            "</html>",
            "",
        ]
    )


def write_experiment_review_html(
    result: ExperimentResult,
    output_path: Path,
    relative_links: dict[str, str] | None = None,
) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(experiment_review_html(result, relative_links), encoding="utf-8")
    return {"kind": "html_review", "path": str(output_path), "description": "Static experiment review HTML"}


def render_facts(payload: dict[str, Any]) -> str:
    facts = {
        "status": payload.get("status", "unknown"),
        "run": payload.get("run_id", "unknown"),
        "recommendation": payload.get("recommendation") or "n/a",
        "methods": len(payload.get("methods", [])),
    }
    rows = ['    <section class="facts">']
    for label, value in facts.items():
        rows.append(f'      <div class="fact"><b>{escape(str(label))}</b>{escape(str(value))}</div>')
    rows.append("    </section>")
    return "\n".join(rows)


def render_links(links: dict[str, str]) -> str:
    if not links:
        return ""
    rows = ["    <section>", "      <h2>Files</h2>", "      <ul>"]
    for label, href in links.items():
        rows.append(f'        <li><a href="{escape(href)}">{escape(label)}</a></li>')
    rows.extend(["      </ul>", "    </section>"])
    return "\n".join(rows)


def render_rankings(rankings: list[dict[str, Any]]) -> str:
    rows = [
        "    <section>",
        "      <h2>Rankings</h2>",
        "      <table>",
        "        <thead><tr><th>Rank</th><th>Method</th><th>Primary Metric</th><th>Score</th></tr></thead>",
        "        <tbody>",
    ]
    for row in rankings:
        rows.append(
            "          <tr>"
            f"<td>{escape(str(row.get('rank', '')))}</td>"
            f"<td><code>{escape(str(row.get('method', '')))}</code></td>"
            f"<td>{escape(str(row.get('primary_metric', '')))}</td>"
            f"<td>{format_number(row.get('score'))}</td>"
            "</tr>"
        )
    if not rankings:
        rows.append('          <tr><td colspan="4">No ranked methods.</td></tr>')
    rows.extend(["        </tbody>", "      </table>", "    </section>"])
    return "\n".join(rows)


def render_method_rows(method_rows: list[dict[str, Any]]) -> str:
    rows = [
        "    <section>",
        "      <h2>Method Metrics</h2>",
        "      <table>",
        "        <thead><tr><th>Method</th><th>Status</th><th>Metrics</th></tr></thead>",
        "        <tbody>",
    ]
    for row in method_rows:
        metrics = json.dumps(row.get("metrics", {}), sort_keys=True)
        rows.append(
            "          <tr>"
            f"<td><code>{escape(str(row.get('method', '')))}</code></td>"
            f"<td>{escape(str(row.get('status', '')))}</td>"
            f"<td><code>{escape(metrics)}</code></td>"
            "</tr>"
        )
    if not method_rows:
        rows.append('          <tr><td colspan="3">No method metrics.</td></tr>')
    rows.extend(["        </tbody>", "      </table>", "    </section>"])
    return "\n".join(rows)


def render_failures(failures: list[dict[str, Any]]) -> str:
    if not failures:
        return ""
    rows = ["    <section>", "      <h2>Failures</h2>", "      <ul>"]
    rows.extend(f"        <li><code>{escape(json.dumps(item, sort_keys=True))}</code></li>" for item in failures)
    rows.extend(["      </ul>", "    </section>"])
    return "\n".join(rows)


def render_caveats(caveats: list[str]) -> str:
    if not caveats:
        return ""
    rows = ["    <section>", "      <h2>Caveats</h2>", "      <ul>"]
    rows.extend(f"        <li>{escape(str(item))}</li>" for item in caveats)
    rows.extend(["      </ul>", "    </section>"])
    return "\n".join(rows)


def format_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return escape(str(value or ""))
    return escape(f"{number:.6g}")
