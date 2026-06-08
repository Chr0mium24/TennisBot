#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from string import Template

import cv2


HTML_TEMPLATE = Template(
    """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Interactive 3D Ball Trajectory</title>
  <style>
    :root {
      --bg: #f4f7f2;
      --scene: #dbe7d1;
      --panel: #fbfcf8;
      --panel-2: #ffffff;
      --line: #d8dfd2;
      --text: #132018;
      --muted: #66745f;
      --accent: #f59e0b;
      --fit: #047857;
      --fit-2: #0e7490;
      --obs: #16a34a;
      --danger: #b91c1c;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    .app {
      height: 100vh;
      display: grid;
      grid-template-rows: auto 1fr;
    }
    header {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 16px;
      align-items: center;
      padding: 10px 14px;
      background: var(--panel);
      border-bottom: 1px solid var(--line);
    }
    h1 {
      margin: 0;
      font-size: 18px;
      font-weight: 700;
    }
    .subtitle {
      margin-top: 3px;
      color: var(--muted);
      font-size: 13px;
    }
    .buttons {
      display: flex;
      gap: 8px;
      align-items: center;
    }
    button {
      height: 36px;
      padding: 0 12px;
      border-radius: 6px;
      border: 1px solid var(--line);
      background: var(--panel-2);
      color: var(--text);
      cursor: pointer;
      font-size: 14px;
    }
    button:hover { border-color: var(--accent); }
    main {
      min-height: 0;
      display: grid;
      grid-template-columns: minmax(520px, 1fr) 420px;
    }
    .stage {
      min-width: 0;
      min-height: 0;
      display: grid;
      grid-template-rows: 1fr auto;
      border-right: 1px solid var(--line);
      background: var(--scene);
    }
    canvas {
      width: 100%;
      height: 100%;
      display: block;
      cursor: grab;
    }
    canvas:active { cursor: grabbing; }
    .legend {
      display: flex;
      gap: 18px;
      align-items: center;
      padding: 9px 14px;
      background: var(--panel);
      border-top: 1px solid var(--line);
      color: var(--muted);
      font-size: 13px;
    }
    .legend span {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      white-space: nowrap;
    }
    .swatch {
      width: 16px;
      height: 16px;
      border-radius: 50%;
      border: 2px solid #fbfcf8;
      display: inline-block;
    }
    .swatch.line {
      width: 26px;
      height: 4px;
      border: 0;
      border-radius: 999px;
    }
    .swatch.fit {
      background: var(--fit);
    }
    .swatch.future {
      background: var(--fit-2);
    }
    .side {
      min-width: 0;
      min-height: 0;
      overflow: auto;
      background: var(--panel);
      padding: 14px;
    }
    .frame-title {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
      margin-bottom: 10px;
    }
    .frame-title strong { font-size: 18px; }
    .frame-title span { color: var(--muted); font-size: 13px; }
    .preview {
      width: 100%;
      border: 1px solid var(--line);
      background: #eef4e9;
      border-radius: 6px;
      overflow: hidden;
      margin-bottom: 12px;
    }
    .preview img {
      width: 100%;
      display: block;
    }
    .kv {
      display: grid;
      grid-template-columns: 128px 1fr;
      gap: 8px;
      border-bottom: 1px solid var(--line);
      padding: 8px 0;
      font-size: 13px;
    }
    .kv span:first-child { color: var(--muted); }
    .point-list {
      margin-top: 13px;
      display: grid;
      gap: 6px;
    }
    .point-row {
      width: 100%;
      display: grid;
      grid-template-columns: 48px 1fr auto;
      gap: 8px;
      align-items: center;
      text-align: left;
      min-height: 34px;
    }
    .point-row.current {
      border-color: var(--accent);
      color: var(--accent);
    }
    .point-row small {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: var(--muted);
    }
    @media (max-width: 980px) {
      .app { height: auto; min-height: 100vh; }
      header { grid-template-columns: 1fr; }
      main { grid-template-columns: 1fr; grid-template-rows: 68vh auto; }
      .stage { border-right: 0; border-bottom: 1px solid var(--line); }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div>
        <h1>Interactive 3D Ball Trajectory</h1>
        <div class="subtitle">Drag to rotate, wheel to zoom, click a point to inspect its original left/right video crop.</div>
      </div>
      <div class="buttons">
        <button id="prevBtn">Prev</button>
        <button id="nextBtn">Next</button>
        <button id="resetBtn">Reset View</button>
      </div>
    </header>
    <main>
      <section class="stage">
        <canvas id="canvas"></canvas>
        <div class="legend">
          <span><i class="swatch" style="background: var(--obs)"></i> observed stereo points</span>
          <span><i class="swatch line fit"></i> $fit_label_text</span>
          $bounce_legend_html
          <span><i class="swatch line future"></i> selected-history future</span>
          <span><i class="swatch" style="background: var(--accent)"></i> selected frame</span>
        </div>
      </section>
      <aside class="side">
        <div class="frame-title">
          <strong id="frameTitle">Frame</strong>
          <span id="timeText"></span>
        </div>
        <div class="preview">
          <img id="previewImage" alt="left/right original video crop">
        </div>
        <div id="details"></div>
        <div class="point-list" id="pointList"></div>
      </aside>
    </main>
  </div>

  <script>
    const points = $points_json;
    const fit = $fit_json;
    const meta = $meta_json;
    const fitMeta = meta.fit_meta || {};
    const gravityMps2 = fitMeta.gravity_mps2 || 9.81;
    const gravityDisplay = Array.isArray(fitMeta.gravity_display_mps2) && fitMeta.gravity_display_mps2.length >= 3
      ? fitMeta.gravity_display_mps2
      : [0, 0, -gravityMps2];

    const canvas = document.getElementById('canvas');
    const ctx = canvas.getContext('2d');
    const frameTitle = document.getElementById('frameTitle');
    const timeText = document.getElementById('timeText');
    const previewImage = document.getElementById('previewImage');
    const details = document.getElementById('details');
    const pointList = document.getElementById('pointList');

    let selected = Math.min(10, points.length - 1);
    let yaw = -0.72;
    let pitch = 0.42;
    let zoom = 1.0;
    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    let projectedPoints = [];
    let currentPrediction = null;

    function worldPoint(p) {
      return {x: p.x3d, y: p.z3d, z: -p.y3d};
    }

    function bounds() {
      const bounce = bounceWorldPoint();
      const all = points.map(worldPoint).concat(fit.map(p => ({x:p.x, y:p.z, z:-p.y})));
      if (bounce) all.push(bounce);
      const min = {x: Infinity, y: Infinity, z: Infinity};
      const max = {x: -Infinity, y: -Infinity, z: -Infinity};
      for (const p of all) {
        min.x = Math.min(min.x, p.x); min.y = Math.min(min.y, p.y); min.z = Math.min(min.z, p.z);
        max.x = Math.max(max.x, p.x); max.y = Math.max(max.y, p.y); max.z = Math.max(max.z, p.z);
      }
      return {min, max, center: {
        x: (min.x + max.x) * 0.5,
        y: (min.y + max.y) * 0.5,
        z: (min.z + max.z) * 0.5
      }};
    }

    const sceneBounds = bounds();

    function resize() {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    function rotate(p) {
      const c = sceneBounds.center;
      let x = p.x - c.x;
      let y = p.y - c.y;
      let z = p.z - c.z;
      const cy = Math.cos(yaw), sy = Math.sin(yaw);
      const cp = Math.cos(pitch), sp = Math.sin(pitch);
      const x1 = cy * x + sy * y;
      const y1 = -sy * x + cy * y;
      const z1 = z;
      return {
        x: x1,
        y: cp * y1 - sp * z1,
        z: sp * y1 + cp * z1
      };
    }

    function project(p) {
      const rect = canvas.getBoundingClientRect();
      const r = rotate(p);
      const span = Math.max(
        sceneBounds.max.x - sceneBounds.min.x,
        sceneBounds.max.y - sceneBounds.min.y,
        sceneBounds.max.z - sceneBounds.min.z,
        1
      );
      const scale = Math.min(rect.width, rect.height) * 0.72 * zoom / span;
      return {
        x: rect.width * 0.5 + r.x * scale,
        y: rect.height * 0.54 - r.z * scale,
        depth: r.y
      };
    }

    function draw() {
      const rect = canvas.getBoundingClientRect();
      ctx.clearRect(0, 0, rect.width, rect.height);
      drawGrid(rect);
      drawAllPointFit();
      drawFuturePrediction();
      drawBouncePoint();
      drawObservedPoints();
      drawLabels();
    }

    function drawGrid(rect) {
      ctx.save();
      ctx.lineWidth = 1;
      ctx.strokeStyle = 'rgba(69, 86, 65, 0.24)';
      ctx.fillStyle = 'rgba(28, 42, 31, 0.64)';
      const min = sceneBounds.min;
      const max = sceneBounds.max;
      const zBase = min.z - 0.02;
      const xSteps = 5;
      const ySteps = 5;
      for (let i = 0; i <= xSteps; i++) {
        const x = min.x + (max.x - min.x) * i / xSteps;
        line3({x, y:min.y, z:zBase}, {x, y:max.y, z:zBase});
      }
      for (let i = 0; i <= ySteps; i++) {
        const y = min.y + (max.y - min.y) * i / ySteps;
        line3({x:min.x, y, z:zBase}, {x:max.x, y, z:zBase});
      }
      drawAxis({x:min.x, y:min.y, z:zBase}, {x:max.x + 0.12, y:min.y, z:zBase}, 'X right');
      drawAxis({x:min.x, y:min.y, z:zBase}, {x:min.x, y:max.y + 0.35, z:zBase}, 'Z forward');
      drawAxis({x:min.x, y:min.y, z:zBase}, {x:min.x, y:min.y, z:max.z + 0.12}, 'vertical');
      ctx.restore();
    }

    function line3(a, b) {
      const pa = project(a);
      const pb = project(b);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
    }

    function drawAxis(a, b, label) {
      ctx.strokeStyle = 'rgba(28, 42, 31, 0.42)';
      ctx.lineWidth = 2;
      line3(a, b);
      const pb = project(b);
      ctx.fillStyle = 'rgba(28, 42, 31, 0.72)';
      ctx.fillText(label, pb.x + 6, pb.y - 6);
    }

    function drawAllPointFit() {
      if (fit.length < 2) return;
      ctx.save();
      ctx.strokeStyle = getCss('--fit');
      ctx.lineWidth = 4;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.beginPath();
      fit.forEach((p, i) => {
        const pp = project({x:p.x, y:p.z, z:-p.y});
        if (i === 0) ctx.moveTo(pp.x, pp.y);
        else ctx.lineTo(pp.x, pp.y);
      });
      ctx.stroke();
      ctx.restore();
    }

    function bounceWorldPoint() {
      const p = fitMeta.bounce_position_camera_m;
      if (!p || p.length < 3) return null;
      return {x: p[0], y: p[2], z: -p[1]};
    }

    function drawBouncePoint() {
      const bounce = bounceWorldPoint();
      if (!bounce) return;
      const pp = project(bounce);
      ctx.save();
      ctx.translate(pp.x, pp.y);
      ctx.rotate(Math.PI / 4);
      ctx.fillStyle = getCss('--danger');
      ctx.strokeStyle = '#fbfcf8';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.rect(-8, -8, 16, 16);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
      ctx.save();
      ctx.fillStyle = 'rgba(28, 42, 31, 0.86)';
      ctx.font = '12px ui-sans-serif, system-ui';
      ctx.fillText('bounce ~' + (fitMeta.bounce_frame_float || fitMeta.bounce_frame || '').toString(), pp.x + 12, pp.y + 4);
      ctx.restore();
    }

    function drawFuturePrediction() {
      if (!currentPrediction || currentPrediction.future.length < 2) return;
      ctx.save();
      ctx.strokeStyle = getCss('--fit-2');
      ctx.lineWidth = 4;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.setLineDash([10, 7]);
      ctx.beginPath();
      currentPrediction.future.forEach((p, i) => {
        const pp = project(p);
        if (i === 0) ctx.moveTo(pp.x, pp.y);
        else ctx.lineTo(pp.x, pp.y);
      });
      ctx.stroke();
      ctx.setLineDash([]);
      const end = project(currentPrediction.future[currentPrediction.future.length - 1]);
      ctx.beginPath();
      ctx.arc(end.x, end.y, 5, 0, Math.PI * 2);
      ctx.fillStyle = getCss('--fit-2');
      ctx.fill();
      ctx.restore();
    }

    function drawObservedPoints() {
      projectedPoints = points.map((p, i) => ({...project(worldPoint(p)), index: i}));
      const ordered = [...projectedPoints].sort((a, b) => a.depth - b.depth);
      for (const pp of ordered) {
        const p = points[pp.index];
        const isSelected = pp.index === selected;
        ctx.save();
        ctx.beginPath();
        ctx.arc(pp.x, pp.y, isSelected ? 12 : 8, 0, Math.PI * 2);
        ctx.fillStyle = isSelected ? getCss('--accent') : getCss('--obs');
        ctx.fill();
        ctx.lineWidth = isSelected ? 4 : 2;
        ctx.strokeStyle = '#fbfcf8';
        ctx.stroke();
        ctx.fillStyle = '#132018';
        ctx.font = '12px ui-sans-serif, system-ui';
        ctx.fillText(String(p.frame_id), pp.x + 12, pp.y - 10);
        ctx.restore();
      }
    }

    function drawLabels() {
      const rect = canvas.getBoundingClientRect();
      ctx.save();
      ctx.fillStyle = 'rgba(28, 42, 31, 0.78)';
      ctx.font = '13px ui-sans-serif, system-ui';
      ctx.fillText('Camera-frame 3D trajectory, units: meters', 18, 26);
      ctx.fillStyle = 'rgba(102, 116, 95, 0.86)';
      ctx.fillText('Orange: ' + (meta.fit_label || 'fitted trajectory') + '. Blue: selected-history future.', 18, 46);
      ctx.fillText('frames ' + points[0].frame_id + '-' + points[points.length - 1].frame_id, rect.width - 118, 26);
      ctx.restore();
    }

    function getCss(name) {
      return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    }

    function selectPoint(index) {
      selected = Math.max(0, Math.min(points.length - 1, index));
      currentPrediction = buildFuturePrediction(selected);
      const p = points[selected];
      frameTitle.textContent = 'Frame ' + p.frame_id;
      timeText.textContent = p.timestamp.toFixed(3) + 's';
      previewImage.src = p.image;
      const rows = [
        kv('3D point', 'x=' + p.x3d.toFixed(4) + ' m, y=' + p.y3d.toFixed(4) + ' m, z=' + p.z3d.toFixed(4) + ' m'),
        kv('Video frames', 'left=' + p.frame_id + ', right=' + p.right_frame_id),
        kv('Left pixel', p.left_x.toFixed(1) + ', ' + p.left_y.toFixed(1)),
        kv('Right pixel', p.right_x.toFixed(1) + ', ' + p.right_y.toFixed(1)),
        kv('Epipolar error', p.epipolar_error_px.toFixed(3) + ' px'),
        kv('Reprojection error', p.reprojection_error_px.toFixed(3) + ' px'),
        kv('Confidence', p.confidence.toFixed(4)),
        kv('Source crop', p.image),
      ];
      if (fitMeta.bounce_timestamp !== undefined) {
        rows.splice(1, 0, kv('All-point fit', 'bounce~frame ' + Number(fitMeta.bounce_frame_float || fitMeta.bounce_frame).toFixed(2) + ', rms=' + Number(fitMeta.rms_residual_total_m || 0).toFixed(3) + ' m'));
      }
      if (currentPrediction) {
        rows.splice(1, 0, kv('Future model', 'history=' + currentPrediction.historyCount + ', g=' + gravityMps2.toFixed(3) + ' m/s^2, rms=' + currentPrediction.rms.toFixed(3) + ' m'));
        rows.splice(2, 0, kv('Future end', 'frame~' + currentPrediction.endFrame.toFixed(1) + ', x=' + currentPrediction.endCamera.x.toFixed(3) + ' m, y=' + currentPrediction.endCamera.y.toFixed(3) + ' m, z=' + currentPrediction.endCamera.z.toFixed(3) + ' m'));
      } else {
        rows.splice(1, 0, kv('Future model', 'need at least 4 selected-history points'));
      }
      details.innerHTML = rows.join('');
      renderPointList();
      draw();
    }

    function kv(k, v) {
      return '<div class="kv"><span>' + k + '</span><span>' + v + '</span></div>';
    }

    function buildFuturePrediction(index) {
      const history = points.slice(0, index + 1);
      if (history.length < 4) return null;
      const anchor = points[index];
      const anchorTime = anchor.timestamp;
      const taus = history.map(p => p.timestamp - anchorTime);
      const historyDisplay = history.map(worldPoint);
      const fitX = fitFixedGravityComponent(taus, historyDisplay.map(p => p.x), gravityDisplay[0]);
      const fitForward = fitFixedGravityComponent(taus, historyDisplay.map(p => p.y), gravityDisplay[1]);
      const fitHeight = fitFixedGravityComponent(taus, historyDisplay.map(p => p.z), gravityDisplay[2]);
      if (!fitX || !fitForward || !fitHeight) return null;

      const vx = fitX.slope;
      const vForward = fitForward.slope;
      const vh = fitHeight.slope;
      const anchorDisplay = worldPoint(anchor);
      const lastTime = points[points.length - 1].timestamp;
      const horizon = Math.min(1.25, Math.max(0.35, lastTime - anchorTime));
      const steps = 90;
      const future = [];
      for (let i = 0; i <= steps; i++) {
        const t = horizon * i / steps;
        future.push({
          x: anchorDisplay.x + vx * t + 0.5 * gravityDisplay[0] * t * t,
          y: anchorDisplay.y + vForward * t + 0.5 * gravityDisplay[1] * t * t,
          z: anchorDisplay.z + vh * t + 0.5 * gravityDisplay[2] * t * t
        });
      }
      const rms = historyRms(history, taus, fitX, fitForward, fitHeight);
      const end = future[future.length - 1];
      return {
        future,
        historyCount: history.length,
        vx,
        vForward,
        vh,
        rms,
        endFrame: anchor.frame_id + horizon / Math.max(frameDt(), 1e-6),
        endCamera: {x: end.x, y: -end.z, z: end.y}
      };
    }

    function frameDt() {
      if (points.length < 2) return 1 / 30;
      const deltas = [];
      for (let i = 1; i < points.length; i++) {
        const dt = points[i].timestamp - points[i - 1].timestamp;
        if (dt > 0) deltas.push(dt);
      }
      if (!deltas.length) return 1 / 30;
      deltas.sort((a, b) => a - b);
      return deltas[Math.floor(deltas.length * 0.5)];
    }

    function fitLinear(t, y) {
      const n = t.length;
      let st = 0, sy = 0, stt = 0, sty = 0;
      for (let i = 0; i < n; i++) {
        st += t[i];
        sy += y[i];
        stt += t[i] * t[i];
        sty += t[i] * y[i];
      }
      const denom = n * stt - st * st;
      if (Math.abs(denom) < 1e-12) return null;
      const slope = (n * sty - st * sy) / denom;
      const intercept = (sy - slope * st) / n;
      return {intercept, slope};
    }

    function fitFixedGravityComponent(t, y, accel) {
      const adjusted = y.map((value, i) => value - 0.5 * accel * t[i] * t[i]);
      const fit = fitLinear(t, adjusted);
      if (!fit) return null;
      return {intercept: fit.intercept, slope: fit.slope, accel};
    }

    function fitQuadratic(t, y) {
      let s0 = t.length, s1 = 0, s2 = 0, s3 = 0, s4 = 0;
      let y0 = 0, y1 = 0, y2 = 0;
      for (let i = 0; i < t.length; i++) {
        const ti = t[i];
        const ti2 = ti * ti;
        s1 += ti;
        s2 += ti2;
        s3 += ti2 * ti;
        s4 += ti2 * ti2;
        y0 += y[i];
        y1 += y[i] * ti;
        y2 += y[i] * ti2;
      }
      const solved = solve3x3([[s0, s1, s2], [s1, s2, s3], [s2, s3, s4]], [y0, y1, y2]);
      if (!solved) return null;
      return {a: solved[0], b: solved[1], c: solved[2]};
    }

    function solve3x3(matrix, vector) {
      const a = matrix.map((row, i) => row.concat(vector[i]));
      for (let col = 0; col < 3; col++) {
        let pivot = col;
        for (let row = col + 1; row < 3; row++) {
          if (Math.abs(a[row][col]) > Math.abs(a[pivot][col])) pivot = row;
        }
        if (Math.abs(a[pivot][col]) < 1e-12) return null;
        const tmp = a[col];
        a[col] = a[pivot];
        a[pivot] = tmp;
        const div = a[col][col];
        for (let j = col; j < 4; j++) a[col][j] /= div;
        for (let row = 0; row < 3; row++) {
          if (row === col) continue;
          const factor = a[row][col];
          for (let j = col; j < 4; j++) a[row][j] -= factor * a[col][j];
        }
      }
      return [a[0][3], a[1][3], a[2][3]];
    }

    function historyRms(history, taus, fitX, fitForward, fitHeight) {
      let sum = 0;
      history.forEach((p, i) => {
        const t = taus[i];
        const wp = worldPoint(p);
        const dx = wp.x - (fitX.intercept + fitX.slope * t + 0.5 * fitX.accel * t * t);
        const dy = wp.y - (fitForward.intercept + fitForward.slope * t + 0.5 * fitForward.accel * t * t);
        const dz = wp.z - (fitHeight.intercept + fitHeight.slope * t + 0.5 * fitHeight.accel * t * t);
        sum += dx * dx + dy * dy + dz * dz;
      });
      return Math.sqrt(sum / Math.max(history.length, 1));
    }

    function renderPointList() {
      pointList.innerHTML = '';
      points.forEach((p, i) => {
        const btn = document.createElement('button');
        btn.className = 'point-row ' + (i === selected ? 'current' : '');
        btn.innerHTML = '<span>' + p.frame_id + '</span><small>z=' + p.z3d.toFixed(2) + 'm, reproj=' + p.reprojection_error_px.toFixed(1) + 'px</small><span>' + p.timestamp.toFixed(3) + 's</span>';
        btn.addEventListener('click', () => selectPoint(i));
        pointList.appendChild(btn);
      });
    }

    canvas.addEventListener('pointerdown', (event) => {
      dragging = true;
      lastX = event.clientX;
      lastY = event.clientY;
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointermove', (event) => {
      if (!dragging) return;
      yaw += (event.clientX - lastX) * 0.008;
      pitch += (event.clientY - lastY) * 0.006;
      pitch = Math.max(-1.25, Math.min(1.25, pitch));
      lastX = event.clientX;
      lastY = event.clientY;
      draw();
    });
    canvas.addEventListener('pointerup', () => { dragging = false; });
    canvas.addEventListener('wheel', (event) => {
      event.preventDefault();
      zoom *= event.deltaY < 0 ? 1.08 : 0.92;
      zoom = Math.max(0.45, Math.min(3.2, zoom));
      draw();
    }, {passive: false});
    canvas.addEventListener('click', (event) => {
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      let best = null;
      for (const pp of projectedPoints) {
        const dist = Math.hypot(pp.x - x, pp.y - y);
        if (dist < 18 && (!best || dist < best.dist)) best = {index: pp.index, dist};
      }
      if (best) selectPoint(best.index);
    });

    document.getElementById('prevBtn').addEventListener('click', () => selectPoint(selected - 1));
    document.getElementById('nextBtn').addEventListener('click', () => selectPoint(selected + 1));
    document.getElementById('resetBtn').addEventListener('click', () => {
      yaw = -0.72;
      pitch = 0.42;
      zoom = 1.0;
      draw();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowLeft') selectPoint(selected - 1);
      if (event.key === 'ArrowRight') selectPoint(selected + 1);
    });
    window.addEventListener('resize', resize);
    resize();
    selectPoint(selected);
  </script>
</body>
</html>
"""
)


def main() -> int:
    args = parse_args()
    obs_rows = read_csv(Path(args.trajectory_csv))
    fit_rows = read_csv(Path(args.fit_csv))
    output_html = Path(args.output_html)
    assets_dir = output_html.with_suffix("").with_name(output_html.stem + "_assets")
    assets_dir.mkdir(parents=True, exist_ok=True)

    points = []
    for row in obs_rows:
        frame_id = int(row["frame_id"])
        right_frame_id = int(row.get("right_frame_id") or frame_id)
        image_path = assets_dir / f"frame_{frame_id:03d}_right_{right_frame_id:03d}_pair.jpg"
        save_pair_crop(
            left_video=Path(args.left_video),
            right_video=Path(args.right_video),
            row=row,
            output_path=image_path,
            crop_size=args.crop_size,
        )
        points.append(
            {
                "frame_id": frame_id,
                "right_frame_id": right_frame_id,
                "timestamp": float(row["timestamp"]),
                "left_x": float(row["left_x"]),
                "left_y": float(row["left_y"]),
                "right_x": float(row["right_x"]),
                "right_y": float(row["right_y"]),
                "x3d": float(row["x3d"]),
                "y3d": float(row["y3d"]),
                "z3d": float(row["z3d"]),
                "epipolar_error_px": float(row["epipolar_error_px"]),
                "reprojection_error_px": float(row["reprojection_error_px"]),
                "confidence": float(row["confidence"]),
                "image": image_path.relative_to(output_html.parent).as_posix(),
            }
        )

    fit = [
        {
            "segment_id": row.get("segment_id") or "fit",
            "segment_label": row.get("segment_label") or "fit",
            "timestamp": float(row["timestamp"]),
            "x": float(row["x_fit"]),
            "y": float(row["y_fit"]),
            "z": float(row["z_fit"]),
            "speed": float(row["speed_fit_mps"]),
        }
        for row in fit_rows
    ]
    fit_meta = read_optional_json(Path(args.fit_csv).with_suffix(".json"))
    fit_mode = fit_meta.get("fit_mode", "")
    fit_label = (
        "fixed-gravity bounce fit"
        if fit_mode == "fixed-gravity-bounce"
        else "image reprojection fit"
        if fit_mode == "reprojection-single"
        else "piecewise fitted trajectory"
        if fit_mode == "piecewise-bounce"
        else "fitted trajectory"
    )

    html = HTML_TEMPLATE.substitute(
        points_json=json.dumps(points),
        fit_json=json.dumps(fit),
        fit_label_text=fit_label,
        bounce_legend_html=(
            '<span><i class="swatch" style="background: var(--danger)"></i> fitted bounce</span>'
            if fit_meta.get("bounce_position_camera_m")
            else ""
        ),
        meta_json=json.dumps(
            {
                "trajectory_csv": str(Path(args.trajectory_csv)),
                "fit_csv": str(Path(args.fit_csv)),
                "left_video": str(Path(args.left_video)),
                "right_video": str(Path(args.right_video)),
                "fit_mode": fit_mode,
                "fit_label": fit_label,
                "fit_meta": fit_meta,
            }
        ),
    )
    output_html.write_text(html, encoding="utf-8")
    print(f"html={output_html}")
    print(f"assets={assets_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a standalone interactive HTML trajectory viewer.")
    parser.add_argument("--trajectory-csv", required=True)
    parser.add_argument("--fit-csv", required=True)
    parser.add_argument("--left-video", required=True)
    parser.add_argument("--right-video", required=True)
    parser.add_argument("--output-html", required=True)
    parser.add_argument("--crop-size", type=int, default=620)
    return parser.parse_args()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_optional_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_pair_crop(
    *,
    left_video: Path,
    right_video: Path,
    row: dict[str, str],
    output_path: Path,
    crop_size: int,
) -> None:
    frame_id = int(row["frame_id"])
    right_frame_id = int(row.get("right_frame_id") or frame_id)
    left = read_video_frame(left_video, frame_id)
    right = read_video_frame(right_video, right_frame_id)
    left_crop = crop_with_marker(left, float(row["left_x"]), float(row["left_y"]), crop_size, f"LEFT {frame_id}")
    right_crop = crop_with_marker(right, float(row["right_x"]), float(row["right_y"]), crop_size, f"RIGHT {right_frame_id}")
    height = max(left_crop.shape[0], right_crop.shape[0])
    left_crop = pad_to_height(left_crop, height)
    right_crop = pad_to_height(right_crop, height)
    pair = cv2.hconcat([left_crop, right_crop])
    label = (
        f"left {frame_id} / right {right_frame_id}  "
        f"t={float(row['timestamp']):.3f}s  z={float(row['z3d']):.2f}m"
    )
    cv2.rectangle(pair, (0, 0), (pair.shape[1], 44), (0, 0, 0), -1)
    cv2.putText(pair, label, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (245, 245, 245), 2, cv2.LINE_AA)
    if not cv2.imwrite(str(output_path), pair):
        raise RuntimeError(f"Failed to write {output_path}")


def read_video_frame(video_path: Path, frame_id: int):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id)
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError(f"Cannot read frame={frame_id} from {video_path}")
        return frame
    finally:
        cap.release()


def crop_with_marker(frame, x: float, y: float, size: int, label: str):
    h, w = frame.shape[:2]
    size = min(size, w, h)
    half = size // 2
    cx = int(round(x))
    cy = int(round(y))
    x0 = max(0, min(w - size, cx - half))
    y0 = max(0, min(h - size, cy - half))
    crop = frame[y0 : y0 + size, x0 : x0 + size].copy()
    local = (cx - x0, cy - y0)
    cv2.circle(crop, local, 38, (0, 230, 255), 7, cv2.LINE_AA)
    cv2.circle(crop, local, 8, (0, 230, 255), -1, cv2.LINE_AA)
    text_size, _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.72, 2)
    label_width = min(crop.shape[1], text_size[0] + 20)
    cv2.rectangle(crop, (0, 0), (label_width, 34), (0, 0, 0), -1)
    cv2.putText(crop, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (245, 245, 245), 2, cv2.LINE_AA)
    return crop


def pad_to_height(image, height: int):
    if image.shape[0] == height:
        return image
    pad = height - image.shape[0]
    return cv2.copyMakeBorder(image, 0, pad, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))


if __name__ == "__main__":
    raise SystemExit(main())
