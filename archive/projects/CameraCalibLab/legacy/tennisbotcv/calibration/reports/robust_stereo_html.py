#!/usr/bin/env python3

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
from string import Template
from typing import Any


HTML_TEMPLATE = Template(
    """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Robust Stereo Calibration Preview</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f4f7f2;
      --panel: #fbfcf8;
      --surface: #ffffff;
      --scene: #dbe7d1;
      --line: #d8dfd2;
      --text: #132018;
      --muted: #66745f;
      --seed: #b45309;
      --best: #047857;
      --accent: #0e7490;
      --bad: #b91c1c;
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    .app {
      min-height: 100vh;
      display: grid;
      grid-template-rows: auto 1fr;
    }
    header {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 14px;
      align-items: center;
      padding: 12px 16px;
      background: var(--panel);
      border-bottom: 1px solid var(--line);
    }
    h1 {
      margin: 0;
      font-size: 19px;
      line-height: 1.2;
    }
    .subtitle {
      margin-top: 4px;
      color: var(--muted);
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    .status {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: flex-end;
      font-size: 13px;
    }
    .pill {
      border: 1px solid var(--line);
      background: var(--surface);
      border-radius: 999px;
      padding: 5px 9px;
      white-space: nowrap;
    }
    main {
      min-height: 0;
      display: grid;
      grid-template-columns: minmax(0, 1fr) 430px;
    }
    .stage {
      min-width: 0;
      min-height: 0;
      overflow: auto;
      padding: 16px;
    }
    .side {
      min-width: 0;
      min-height: 0;
      overflow: auto;
      background: var(--panel);
      border-left: 1px solid var(--line);
      padding: 16px;
    }
    section {
      border-top: 1px solid var(--line);
      padding-top: 14px;
      margin-top: 16px;
    }
    section:first-child {
      border-top: 0;
      margin-top: 0;
      padding-top: 0;
    }
    h2 {
      margin: 0 0 10px;
      font-size: 15px;
      line-height: 1.3;
    }
    .metrics {
      display: grid;
      grid-template-columns: repeat(4, minmax(150px, 1fr));
      gap: 10px;
    }
    .metric {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 11px;
      min-height: 86px;
    }
    .metric span {
      color: var(--muted);
      font-size: 12px;
    }
    .metric strong {
      display: block;
      margin-top: 8px;
      font-size: 22px;
      line-height: 1;
      overflow-wrap: anywhere;
    }
    .metric em {
      display: block;
      margin-top: 8px;
      color: var(--muted);
      font-style: normal;
      font-size: 12px;
    }
    .chart {
      display: grid;
      gap: 12px;
      max-width: 900px;
    }
    .bar-row {
      display: grid;
      grid-template-columns: 170px minmax(160px, 1fr) 96px;
      gap: 10px;
      align-items: center;
      font-size: 13px;
    }
    .track {
      height: 12px;
      border-radius: 999px;
      background: #e9efe4;
      border: 1px solid var(--line);
      overflow: hidden;
    }
    .bar {
      height: 100%;
      min-width: 2px;
      border-radius: 999px;
    }
    .seed { background: var(--seed); }
    .best { background: var(--best); }
    .accent { background: var(--accent); }
    .canvas-wrap {
      background: var(--scene);
      border: 1px solid var(--line);
      border-radius: 6px;
      overflow: hidden;
      height: min(56vh, 560px);
      min-height: 360px;
    }
    canvas {
      width: 100%;
      height: 100%;
      display: block;
    }
    .legend {
      display: flex;
      gap: 14px;
      flex-wrap: wrap;
      color: var(--muted);
      font-size: 13px;
      margin-top: 10px;
    }
    .legend span {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .dot {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      display: inline-block;
    }
    .kv {
      display: grid;
      grid-template-columns: 145px minmax(0, 1fr);
      gap: 8px;
      padding: 8px 0;
      border-bottom: 1px solid var(--line);
      font-size: 13px;
    }
    .kv span:first-child { color: var(--muted); }
    .kv span:last-child { overflow-wrap: anywhere; }
    table {
      width: 100%;
      border-collapse: collapse;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 6px;
      overflow: hidden;
      font-size: 12px;
    }
    th, td {
      border-bottom: 1px solid var(--line);
      padding: 7px 8px;
      text-align: right;
      font-variant-numeric: tabular-nums;
    }
    th:first-child, td:first-child { text-align: left; color: var(--muted); }
    tr:last-child td { border-bottom: 0; }
    pre {
      margin: 0;
      overflow: auto;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--surface);
      padding: 10px;
      font-size: 12px;
      line-height: 1.45;
    }
    @media (max-width: 1120px) {
      main { grid-template-columns: 1fr; }
      .side { border-left: 0; border-top: 1px solid var(--line); }
      .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 680px) {
      header { grid-template-columns: 1fr; }
      .status { justify-content: flex-start; }
      .metrics { grid-template-columns: 1fr; }
      .bar-row { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>Robust Stereo Calibration Preview</h1>
        <div class="subtitle">$report_path</div>
      </div>
      <div class="status">
        <span class="pill">$method</span>
        <span class="pill">$created_at</span>
      </div>
    </header>
    <main>
      <div class="stage">
        <section>
          <div class="metrics">$metric_cards</div>
        </section>
        <section>
          <h2>Before / After</h2>
          <div class="chart">$bars</div>
        </section>
        <section>
          <h2>Match Preview</h2>
          <div class="canvas-wrap"><canvas id="matches"></canvas></div>
          <div class="legend">
            <span><i class="dot seed"></i>left image points</span>
            <span><i class="dot best"></i>right image points</span>
            <span><i class="dot accent"></i>paired correspondence</span>
          </div>
        </section>
      </div>
      <aside class="side">
        <section>
          <h2>Run</h2>
          $run_kv
        </section>
        <section>
          <h2>Scores</h2>
          $score_table
        </section>
        <section>
          <h2>Translation</h2>
          $translation_table
        </section>
        <section>
          <h2>Optimized Rotation</h2>
          $rotation_table
        </section>
        <section>
          <h2>Settings</h2>
          <pre>$settings_json</pre>
        </section>
      </aside>
    </main>
  </div>
  <script>
    const report = $report_json;
    const imageSize = $image_size_json;
    const canvas = document.getElementById('matches');
    const ctx = canvas.getContext('2d');

    function resize() {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw(rect.width, rect.height);
    }

    function draw(width, height) {
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = '#dbe7d1';
      ctx.fillRect(0, 0, width, height);
      const pad = 24;
      const gap = 18;
      const panelW = (width - pad * 2 - gap) / 2;
      const panelH = height - pad * 2;
      drawImagePanel(pad, pad, panelW, panelH, 'left');
      drawImagePanel(pad + panelW + gap, pad, panelW, panelH, 'right');
      drawPoints(pad, pad, panelW, panelH, pad + panelW + gap, pad, panelW, panelH);
    }

    function drawImagePanel(x, y, w, h, label) {
      ctx.fillStyle = '#fbfcf8';
      ctx.strokeStyle = '#cbd6c4';
      ctx.lineWidth = 1;
      ctx.fillRect(x, y, w, h);
      ctx.strokeRect(x, y, w, h);
      ctx.fillStyle = '#66745f';
      ctx.font = '13px system-ui, sans-serif';
      ctx.fillText(label, x + 10, y + 20);
      const cols = 4;
      ctx.strokeStyle = '#edf2e9';
      for (let i = 1; i < cols; i += 1) {
        const px = x + (w * i) / cols;
        const py = y + (h * i) / cols;
        ctx.beginPath(); ctx.moveTo(px, y); ctx.lineTo(px, y + h); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x, py); ctx.lineTo(x + w, py); ctx.stroke();
      }
    }

    function mapPoint(point, x, y, w, h) {
      const scale = Math.min(w / imageSize[0], h / imageSize[1]);
      const ox = x + (w - imageSize[0] * scale) / 2;
      const oy = y + (h - imageSize[1] * scale) / 2;
      return [ox + point[0] * scale, oy + point[1] * scale];
    }

    function drawPoints(lx, ly, lw, lh, rx, ry, rw, rh) {
      const matches = report.matches_preview || [];
      ctx.lineWidth = 1.4;
      matches.forEach((match, index) => {
        const l = mapPoint(match.left_xy, lx, ly, lw, lh);
        const r = mapPoint(match.right_xy, rx, ry, rw, rh);
        ctx.strokeStyle = 'rgba(14, 116, 144, 0.28)';
        ctx.beginPath();
        ctx.moveTo(l[0], l[1]);
        ctx.lineTo(r[0], r[1]);
        ctx.stroke();
        drawDot(l[0], l[1], '#b45309', index + 1);
        drawDot(r[0], r[1], '#047857', index + 1);
      });
    }

    function drawDot(x, y, color, label) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#132018';
      ctx.font = '10px system-ui, sans-serif';
      ctx.fillText(String(label), x + 6, y - 6);
    }

    window.addEventListener('resize', resize);
    resize();
  </script>
</body>
</html>
"""
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a static HTML preview for a robust stereo calibration report.")
    parser.add_argument("--report", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--image-size", default="")
    parser.add_argument("--calibration", default="", help="Optional calibration JSON used to read image_size.")
    return parser.parse_args(argv)


def generate_robust_stereo_html(args: argparse.Namespace) -> int:
    report_path = Path(args.report)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    image_size = resolve_image_size(args, report)

    html = HTML_TEMPLATE.substitute(
        report_path=escape(str(report_path)),
        method=escape(str(report.get("method", "robust stereo"))),
        created_at=escape(str(report.get("created_at", ""))),
        metric_cards=metric_cards(report),
        bars=bars(report),
        run_kv=run_kv(report),
        score_table=score_table(report),
        translation_table=translation_table(report),
        rotation_table=matrix_table(report.get("optimized_extrinsics", {}).get("rotation", [])),
        settings_json=escape(json.dumps(report.get("settings", {}), indent=2)),
        report_json=json.dumps(report),
        image_size_json=json.dumps(image_size),
    )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    print(f"saved html={output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return generate_robust_stereo_html(parse_args(argv))


def resolve_image_size(args: argparse.Namespace, report: dict[str, Any]) -> list[int]:
    if args.image_size:
        return parse_image_size(args.image_size)
    if args.calibration:
        payload = json.loads(Path(args.calibration).read_text(encoding="utf-8"))
        values = payload.get("image_size")
        if isinstance(values, list) and len(values) == 2:
            return [int(values[0]), int(values[1])]
    return [3840, 2160]


def parse_image_size(value: str) -> list[int]:
    parts = value.lower().replace(",", "x").split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid image size: {value}")
    return [int(parts[0]), int(parts[1])]


def metric_cards(report: dict[str, Any]) -> str:
    seed = report["seed_score"]
    best = report["best_score"]
    items = [
        ("Matches", str(report.get("match_count", 0)), "stereo ball correspondences"),
        ("Inliers", str(best["inliers"]), f"seed {seed['inliers']}"),
        ("Angle RMS", f"{best['inlier_angle_rms_deg']:.4f} deg", f"seed {seed['inlier_angle_rms_deg']:.4f} deg"),
        ("Ray Distance RMS", f"{best['inlier_ray_distance_rms_m'] * 1000:.2f} mm", f"seed {seed['inlier_ray_distance_rms_m'] * 1000:.2f} mm"),
        ("Baseline", f"{report.get('baseline_m', 0.0) * 1000:.2f} mm", "fixed from seed calibration"),
        ("Positive Depth", f"{best['all_positive_depth_ratio'] * 100:.1f}%", f"seed {seed['all_positive_depth_ratio'] * 100:.1f}%"),
        ("Iterations", str(report.get("settings", {}).get("iterations", "")), "random subsets"),
        ("Subset Size", str(report.get("settings", {}).get("subset_size", "")), "matches per sample"),
    ]
    return "".join(
        f"<div class=\"metric\"><span>{escape(label)}</span><strong>{escape(value)}</strong><em>{escape(note)}</em></div>"
        for label, value, note in items
    )


def bars(report: dict[str, Any]) -> str:
    seed = report["seed_score"]
    best = report["best_score"]
    rows = [
        ("Seed inliers", seed["inliers"], max(seed["inliers"], best["inliers"]), "seed"),
        ("Best inliers", best["inliers"], max(seed["inliers"], best["inliers"]), "best"),
        ("Seed angle RMS", seed["inlier_angle_rms_deg"], max(seed["inlier_angle_rms_deg"], best["inlier_angle_rms_deg"]), "seed"),
        ("Best angle RMS", best["inlier_angle_rms_deg"], max(seed["inlier_angle_rms_deg"], best["inlier_angle_rms_deg"]), "best"),
        ("Seed ray distance", seed["inlier_ray_distance_rms_m"], max(seed["inlier_ray_distance_rms_m"], best["inlier_ray_distance_rms_m"]), "seed"),
        ("Best ray distance", best["inlier_ray_distance_rms_m"], max(seed["inlier_ray_distance_rms_m"], best["inlier_ray_distance_rms_m"]), "best"),
    ]
    html = []
    for label, value, max_value, cls in rows:
        width = 0.0 if max_value <= 0 else max(2.0, min(100.0, value / max_value * 100.0))
        display = format_bar_value(label, value)
        html.append(
            "<div class=\"bar-row\">"
            f"<span>{escape(label)}</span>"
            f"<div class=\"track\"><div class=\"bar {cls}\" style=\"width:{width:.2f}%\"></div></div>"
            f"<span>{escape(display)}</span>"
            "</div>"
        )
    return "".join(html)


def format_bar_value(label: str, value: float) -> str:
    if "distance" in label:
        return f"{value * 1000:.2f} mm"
    if "angle" in label:
        return f"{value:.4f} deg"
    return str(int(value))


def run_kv(report: dict[str, Any]) -> str:
    settings = report.get("settings", {})
    rows = [
        ("Seed calibration", report.get("seed_calibration", "")),
        ("Best source", report.get("best_score", {}).get("source", "")),
        ("Right offset", settings.get("right_frame_offset", "")),
        ("Offset search", settings.get("auto_frame_offset_search_radius", "")),
        ("Min inliers", settings.get("min_inliers", "")),
        ("Inlier angle", f"{settings.get('inlier_angle_deg', '')} deg"),
    ]
    return "".join(kv(label, value) for label, value in rows)


def kv(label: str, value: Any) -> str:
    return f"<div class=\"kv\"><span>{escape(str(label))}</span><span>{escape(str(value))}</span></div>"


def score_table(report: dict[str, Any]) -> str:
    seed = report["seed_score"]
    best = report["best_score"]
    rows = [
        ("Inliers", seed["inliers"], best["inliers"]),
        ("All angle RMS deg", seed["all_angle_rms_deg"], best["all_angle_rms_deg"]),
        ("Inlier angle RMS deg", seed["inlier_angle_rms_deg"], best["inlier_angle_rms_deg"]),
        ("All distance RMS m", seed["all_ray_distance_rms_m"], best["all_ray_distance_rms_m"]),
        ("Inlier distance RMS m", seed["inlier_ray_distance_rms_m"], best["inlier_ray_distance_rms_m"]),
        ("All positive depth", seed["all_positive_depth_ratio"], best["all_positive_depth_ratio"]),
    ]
    body = "".join(
        f"<tr><td>{escape(label)}</td><td>{format_float(seed_value)}</td><td>{format_float(best_value)}</td></tr>"
        for label, seed_value, best_value in rows
    )
    return f"<table><thead><tr><th>Metric</th><th>Seed</th><th>Best</th></tr></thead><tbody>{body}</tbody></table>"


def translation_table(report: dict[str, Any]) -> str:
    seed = flatten_vector(report.get("seed_extrinsics", {}).get("translation", []))
    best = flatten_vector(report.get("optimized_extrinsics", {}).get("translation", []))
    rows = []
    for axis, seed_value, best_value in zip(["x", "y", "z"], seed, best):
        rows.append(f"<tr><td>{axis}</td><td>{format_float(seed_value)}</td><td>{format_float(best_value)}</td></tr>")
    return f"<table><thead><tr><th>Axis</th><th>Seed</th><th>Best</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"


def matrix_table(matrix: list[list[float]]) -> str:
    rows = []
    for index, row in enumerate(matrix):
        cells = "".join(f"<td>{format_float(value)}</td>" for value in row)
        rows.append(f"<tr><td>r{index}</td>{cells}</tr>")
    return f"<table><tbody>{''.join(rows)}</tbody></table>"


def flatten_vector(values: list[Any]) -> list[float]:
    flat = []
    for value in values:
        if isinstance(value, list):
            flat.append(float(value[0]))
        else:
            flat.append(float(value))
    return flat


def format_float(value: Any) -> str:
    if isinstance(value, int):
        return str(value)
    try:
        return f"{float(value):.9g}"
    except (TypeError, ValueError):
        return escape(str(value))


if __name__ == "__main__":
    raise SystemExit(main())
