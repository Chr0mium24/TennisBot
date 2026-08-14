#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import shutil
import webbrowser
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ChArUco Pair Review</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f4f7f2;
      --scene: #dbe7d1;
      --panel: #fbfcf8;
      --panel-2: #ffffff;
      --text: #132018;
      --muted: #66745f;
      --line: #d8dfd2;
      --good: #047857;
      --bad: #b91c1c;
      --warn: #b45309;
      --focus: #047857;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    button {
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--panel-2);
      color: var(--text);
      min-height: 36px;
      padding: 0 14px;
      font-size: 14px;
      cursor: pointer;
    }
    button:hover { border-color: var(--focus); }
    button.primary { background: var(--good); border-color: var(--good); color: #ffffff; }
    button.danger { background: #fef2f2; border-color: #fecaca; color: var(--bad); }
    .shell {
      height: 100vh;
      display: grid;
      grid-template-rows: auto 1fr;
    }
    .toolbar {
      display: grid;
      grid-template-columns: 1fr auto auto;
      gap: 12px;
      align-items: center;
      padding: 10px 14px;
      background: var(--panel);
      border-bottom: 1px solid var(--line);
    }
    .title {
      display: flex;
      align-items: baseline;
      gap: 12px;
      min-width: 0;
    }
    .title strong {
      font-size: 16px;
      white-space: nowrap;
    }
    .title span {
      color: var(--muted);
      font-size: 13px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .stats {
      display: flex;
      gap: 8px;
      align-items: center;
      justify-content: flex-end;
      flex-wrap: wrap;
      color: var(--muted);
      font-size: 13px;
    }
    .pill {
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 4px 9px;
      background: var(--panel-2);
      white-space: nowrap;
    }
    .pill.good { color: var(--good); border-color: #bbf7d0; background: #ecfdf5; }
    .pill.bad { color: var(--bad); border-color: #fecaca; background: #fef2f2; }
    .pill.warn { color: var(--warn); border-color: #fde68a; background: #fffbeb; }
    .actions {
      display: flex;
      gap: 8px;
      align-items: center;
    }
    .main {
      min-height: 0;
      display: grid;
      grid-template-columns: 1fr 1fr 280px;
    }
    .view {
      min-width: 0;
      min-height: 0;
      display: grid;
      grid-template-rows: auto 1fr;
      border-right: 1px solid var(--line);
      background: var(--scene);
    }
    .view h2 {
      margin: 0;
      padding: 8px 12px;
      background: var(--panel);
      border-bottom: 1px solid var(--line);
      font-size: 14px;
      font-weight: 600;
    }
    .image-wrap {
      min-height: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: auto;
    }
    .image-wrap img {
      max-width: 100%;
      max-height: 100%;
      object-fit: contain;
      display: block;
    }
    .side {
      min-width: 0;
      overflow: auto;
      background: var(--panel);
      padding: 12px;
    }
    .meter {
      height: 8px;
      background: #eef4e9;
      border-radius: 999px;
      overflow: hidden;
      border: 1px solid var(--line);
      margin-bottom: 12px;
    }
    .meter > div {
      height: 100%;
      width: 0%;
      background: var(--good);
    }
    .kv {
      display: grid;
      grid-template-columns: 92px 1fr;
      gap: 8px;
      font-size: 13px;
      padding: 9px 0;
      border-bottom: 1px solid var(--line);
    }
    .kv span:first-child { color: var(--muted); }
    .pairs {
      margin-top: 12px;
      display: grid;
      gap: 6px;
    }
    .pair-row {
      width: 100%;
      display: grid;
      grid-template-columns: 34px 1fr auto;
      gap: 8px;
      align-items: center;
      text-align: left;
      padding: 7px 8px;
      min-height: 34px;
    }
    .pair-row.current { border-color: var(--focus); }
    .pair-row.keep { color: var(--good); }
    .pair-row.reject { color: var(--bad); }
    .pair-row small {
      color: var(--muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    @media (max-width: 1100px) {
      .toolbar { grid-template-columns: 1fr; }
      .stats, .actions { justify-content: flex-start; }
      .main { grid-template-columns: 1fr; grid-template-rows: 42vh 42vh auto; }
      .view { border-right: 0; border-bottom: 1px solid var(--line); }
      .side { max-height: 50vh; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <header class="toolbar">
      <div class="title">
        <strong id="position">0 / 0</strong>
        <span id="filename"></span>
      </div>
      <div class="stats">
        <span class="pill" id="status">未审核</span>
        <span class="pill" id="recommend">建议</span>
        <span class="pill" id="counts">L 0 / R 0 / C 0</span>
        <span class="pill" id="summary">保留 0 丢弃 0</span>
      </div>
      <div class="actions">
        <button id="prev">上一张</button>
        <button id="reject" class="danger">丢弃</button>
        <button id="keep" class="primary">保留</button>
        <button id="next">下一张</button>
      </div>
    </header>
    <main class="main">
      <section class="view">
        <h2>Left</h2>
        <div class="image-wrap"><img id="leftImage" alt="left"></div>
      </section>
      <section class="view">
        <h2>Right</h2>
        <div class="image-wrap"><img id="rightImage" alt="right"></div>
      </section>
      <aside class="side">
        <div class="meter"><div id="progress"></div></div>
        <div class="kv"><span>输出</span><span id="outputDir"></span></div>
        <div class="kv"><span>阈值</span><span id="thresholds"></span></div>
        <div class="kv"><span>左图</span><span id="leftStats"></span></div>
        <div class="kv"><span>右图</span><span id="rightStats"></span></div>
        <div class="kv"><span>共同角点</span><span id="commonStats"></span></div>
        <div class="pairs" id="pairList"></div>
      </aside>
    </main>
  </div>
  <script>
    let state = null;
    let current = 0;

    function cls(status) {
      if (status === "keep") return "keep";
      if (status === "reject") return "reject";
      return "";
    }

    function statusLabel(status) {
      if (status === "keep") return "已保留";
      if (status === "reject") return "已丢弃";
      return "未审核";
    }

    async function loadState() {
      const res = await fetch("/api/state");
      state = await res.json();
      document.getElementById("outputDir").textContent = state.output_dir;
      document.getElementById("thresholds").textContent =
        `corners >= ${state.min_corners}, common >= ${state.min_common}`;
      renderList();
      showPair(0);
    }

    function renderList() {
      const list = document.getElementById("pairList");
      list.innerHTML = "";
      state.pairs.forEach((pair, i) => {
        const row = document.createElement("button");
        row.className = `pair-row ${cls(pair.status)} ${i === current ? "current" : ""}`;
        row.innerHTML = `<span>${i + 1}</span><small>${pair.name}</small><span>${statusLabel(pair.status)}</span>`;
        row.addEventListener("click", () => showPair(i));
        list.appendChild(row);
      });
    }

    async function showPair(index) {
      if (!state || state.count === 0) return;
      current = Math.max(0, Math.min(index, state.count - 1));
      const res = await fetch(`/api/pair?index=${current}`);
      const pair = await res.json();
      state.pairs[current].status = pair.status;

      document.getElementById("position").textContent = `${current + 1} / ${state.count}`;
      document.getElementById("filename").textContent = pair.name;
      document.getElementById("leftImage").src = `/image/left?index=${current}&v=${pair.version}`;
      document.getElementById("rightImage").src = `/image/right?index=${current}&v=${pair.version}`;

      const status = document.getElementById("status");
      status.className = `pill ${pair.status === "keep" ? "good" : pair.status === "reject" ? "bad" : "warn"}`;
      status.textContent = statusLabel(pair.status);

      const recommend = document.getElementById("recommend");
      recommend.className = `pill ${pair.recommended ? "good" : "bad"}`;
      recommend.textContent = pair.recommended ? "建议保留" : "建议复查";

      document.getElementById("counts").textContent =
        `L ${pair.left.count} / R ${pair.right.count} / C ${pair.common_count}`;
      document.getElementById("summary").textContent =
        `保留 ${pair.summary.keep} 丢弃 ${pair.summary.reject} 未审 ${pair.summary.unreviewed}`;
      document.getElementById("leftStats").textContent =
        `${pair.left.count} corners, ${pair.left.marker_count} markers`;
      document.getElementById("rightStats").textContent =
        `${pair.right.count} corners, ${pair.right.marker_count} markers`;
      document.getElementById("commonStats").textContent = String(pair.common_count);
      document.getElementById("progress").style.width =
        `${100 * (pair.summary.keep + pair.summary.reject) / Math.max(1, state.count)}%`;
      renderList();
    }

    async function decide(decision) {
      const res = await fetch("/api/decision", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({index: current, decision})
      });
      const payload = await res.json();
      state.pairs[current].status = payload.pair.status;
      const next = state.pairs.findIndex((pair, i) => i > current && pair.status === "unreviewed");
      showPair(next >= 0 ? next : Math.min(current + 1, state.count - 1));
    }

    document.getElementById("prev").addEventListener("click", () => showPair(current - 1));
    document.getElementById("next").addEventListener("click", () => showPair(current + 1));
    document.getElementById("keep").addEventListener("click", () => decide("keep"));
    document.getElementById("reject").addEventListener("click", () => decide("reject"));
    document.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") showPair(current - 1);
      if (event.key === "ArrowRight") showPair(current + 1);
      if (event.key === " " || event.key.toLowerCase() === "k" || event.key.toLowerCase() === "y") {
        event.preventDefault();
        decide("keep");
      }
      if (event.key.toLowerCase() === "j" || event.key.toLowerCase() === "n" || event.key === "Delete") {
        event.preventDefault();
        decide("reject");
      }
    });

    loadState();
  </script>
</body>
</html>
"""


@dataclass(frozen=True)
class Pair:
    name: str
    left_path: Path
    right_path: Path


@dataclass
class Detection:
    count: int
    marker_count: int
    ids: list[int]
    corners: np.ndarray | None
    charuco_ids: np.ndarray | None
    marker_corners: tuple[np.ndarray, ...] | None
    marker_ids: np.ndarray | None
    width: int
    height: int


class ReviewApp:
    def __init__(
        self,
        *,
        left_dir: Path,
        right_dir: Path,
        output_dir: Path,
        squares_x: int,
        squares_y: int,
        square_length: float,
        marker_length: float,
        dictionary_name: str,
        min_corners: int,
        min_common: int,
        preview_max_width: int,
        export_mode: str,
    ) -> None:
        self.left_dir = left_dir
        self.right_dir = right_dir
        self.output_dir = output_dir
        self.min_corners = min_corners
        self.min_common = min_common
        self.preview_max_width = preview_max_width
        self.export_mode = export_mode
        self.version = 0

        dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary_name))
        self.board = cv2.aruco.CharucoBoard(
            (squares_x, squares_y),
            square_length,
            marker_length,
            dictionary,
        )
        self.detector = cv2.aruco.CharucoDetector(self.board)

        self.pairs = self._load_pairs(left_dir, right_dir)
        if not self.pairs:
            raise ValueError(f"No paired images found in {left_dir} and {right_dir}")

        self.manifest_path = self.output_dir / "review_manifest.json"
        self.decisions = self._load_decisions()
        self._detection_cache: dict[Path, Detection] = {}
        self._encoded_cache: dict[tuple[Path, str, int], bytes] = {}
        self._prepare_output()
        self.sync_all_exports()

    def _load_pairs(self, left_dir: Path, right_dir: Path) -> list[Pair]:
        left_files = {
            path.name: path
            for path in left_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        }
        right_files = {
            path.name: path
            for path in right_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        }
        names = sorted(set(left_files) & set(right_files))
        return [Pair(name=name, left_path=left_files[name], right_path=right_files[name]) for name in names]

    def _load_decisions(self) -> dict[str, str]:
        if not self.manifest_path.exists():
            return {}
        try:
            payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        raw_decisions = payload.get("decisions", {})
        return {
            str(name): str(decision)
            for name, decision in raw_decisions.items()
            if decision in {"keep", "reject"}
        }

    def _prepare_output(self) -> None:
        (self.output_dir / "left").mkdir(parents=True, exist_ok=True)
        (self.output_dir / "right").mkdir(parents=True, exist_ok=True)

    def _save_manifest(self) -> None:
        payload = {
            "left_dir": str(self.left_dir),
            "right_dir": str(self.right_dir),
            "output_dir": str(self.output_dir),
            "export_mode": self.export_mode,
            "decisions": self.decisions,
        }
        self.output_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.manifest_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.manifest_path)

    def detect(self, path: Path) -> Detection:
        cached = self._detection_cache.get(path)
        if cached is not None:
            return cached
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Cannot read image: {path}")

        corners, ids, marker_corners, marker_ids = self.detector.detectBoard(image)
        count = 0 if ids is None else len(ids)
        marker_count = 0 if marker_ids is None else len(marker_ids)
        id_list = [] if ids is None else [int(item) for item in ids.reshape(-1)]
        detection = Detection(
            count=count,
            marker_count=marker_count,
            ids=id_list,
            corners=corners,
            charuco_ids=ids,
            marker_corners=marker_corners,
            marker_ids=marker_ids,
            width=image.shape[1],
            height=image.shape[0],
        )
        self._detection_cache[path] = detection
        return detection

    def pair_payload(self, index: int) -> dict[str, Any]:
        pair = self.pairs[index]
        left = self.detect(pair.left_path)
        right = self.detect(pair.right_path)
        common_count = len(set(left.ids) & set(right.ids))
        recommended = (
            left.count >= self.min_corners
            and right.count >= self.min_corners
            and common_count >= self.min_common
        )
        return {
            "index": index,
            "name": pair.name,
            "status": self.decisions.get(pair.name, "unreviewed"),
            "recommended": recommended,
            "left": self._detection_payload(left),
            "right": self._detection_payload(right),
            "common_count": common_count,
            "summary": self.summary(),
            "version": self.version,
        }

    def _detection_payload(self, detection: Detection) -> dict[str, Any]:
        return {
            "count": detection.count,
            "marker_count": detection.marker_count,
            "width": detection.width,
            "height": detection.height,
            "ids": detection.ids,
        }

    def state_payload(self) -> dict[str, Any]:
        return {
            "count": len(self.pairs),
            "output_dir": str(self.output_dir),
            "min_corners": self.min_corners,
            "min_common": self.min_common,
            "summary": self.summary(),
            "pairs": [
                {
                    "name": pair.name,
                    "status": self.decisions.get(pair.name, "unreviewed"),
                }
                for pair in self.pairs
            ],
        }

    def summary(self) -> dict[str, int]:
        keep = sum(1 for decision in self.decisions.values() if decision == "keep")
        reject = sum(1 for decision in self.decisions.values() if decision == "reject")
        return {
            "keep": keep,
            "reject": reject,
            "unreviewed": len(self.pairs) - keep - reject,
        }

    def set_decision(self, index: int, decision: str) -> dict[str, Any]:
        if decision not in {"keep", "reject", "unreviewed"}:
            raise ValueError("decision must be keep, reject, or unreviewed")
        pair = self.pairs[index]
        if decision == "unreviewed":
            self.decisions.pop(pair.name, None)
        else:
            self.decisions[pair.name] = decision
        self.sync_pair_export(pair)
        self._save_manifest()
        self.version += 1
        return self.pair_payload(index)

    def sync_all_exports(self) -> None:
        known_names = {pair.name for pair in self.pairs}
        for pair in self.pairs:
            self.sync_pair_export(pair)
        for side in ("left", "right"):
            side_dir = self.output_dir / side
            if not side_dir.exists():
                continue
            for path in side_dir.iterdir():
                if path.name in known_names and self.decisions.get(path.name) != "keep":
                    path.unlink()
        self._save_manifest()

    def sync_pair_export(self, pair: Pair) -> None:
        left_target = self.output_dir / "left" / pair.name
        right_target = self.output_dir / "right" / pair.name
        if self.decisions.get(pair.name) != "keep":
            self._remove_if_exists(left_target)
            self._remove_if_exists(right_target)
            return
        self._export_file(pair.left_path, left_target)
        self._export_file(pair.right_path, right_target)

    def _export_file(self, source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        self._remove_if_exists(target)
        if self.export_mode == "symlink":
            target.symlink_to(source.resolve())
        else:
            shutil.copy2(source, target)

    def _remove_if_exists(self, path: Path) -> None:
        if path.exists() or path.is_symlink():
            path.unlink()

    def encoded_image(self, side: str, index: int) -> bytes:
        pair = self.pairs[index]
        path = pair.left_path if side == "left" else pair.right_path
        key = (path, side, self.version)
        cached = self._encoded_cache.get(key)
        if cached is not None:
            return cached

        detection = self.detect(path)
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Cannot read image: {path}")
        if detection.marker_corners is not None and detection.marker_ids is not None:
            cv2.aruco.drawDetectedMarkers(image, detection.marker_corners, detection.marker_ids)
        if detection.corners is not None and detection.charuco_ids is not None:
            cv2.aruco.drawDetectedCornersCharuco(
                image,
                detection.corners,
                detection.charuco_ids,
                (0, 255, 0),
            )

        if self.preview_max_width > 0 and image.shape[1] > self.preview_max_width:
            scale = self.preview_max_width / float(image.shape[1])
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        self._draw_overlay(image, side, detection)
        ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if not ok:
            raise RuntimeError(f"Failed to encode preview: {path}")
        payload = encoded.tobytes()
        self._encoded_cache[key] = payload
        return payload

    def _draw_overlay(self, image: np.ndarray, side: str, detection: Detection) -> None:
        ok = detection.count >= self.min_corners
        color = (67, 209, 122) if ok else (80, 80, 255)
        lines = [
            side.upper(),
            f"corners: {detection.count}",
            f"markers: {detection.marker_count}",
        ]
        font = cv2.FONT_HERSHEY_SIMPLEX
        x, y = 18, 32
        width = 230
        height = 28 + 28 * len(lines)
        cv2.rectangle(image, (8, 8), (8 + width, 8 + height), (0, 0, 0), -1)
        cv2.rectangle(image, (8, 8), (8 + width, 8 + height), color, 2)
        for offset, line in enumerate(lines):
            cv2.putText(
                image,
                line,
                (x, y + offset * 28),
                font,
                0.72,
                color if offset == 0 else (245, 245, 245),
                2,
                cv2.LINE_AA,
            )


class ReviewHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], handler: type[BaseHTTPRequestHandler], app: ReviewApp) -> None:
        super().__init__(server_address, handler)
        self.app = app


class ReviewHandler(BaseHTTPRequestHandler):
    server: ReviewHTTPServer

    def do_GET(self) -> None:
        try:
            self._handle_get()
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        try:
            self._handle_post()
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_bytes(INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/state":
            self._send_json(self.server.app.state_payload())
            return
        if parsed.path == "/api/pair":
            query = parse_qs(parsed.query)
            index = int(query.get("index", ["0"])[0])
            self._send_json(self.server.app.pair_payload(index))
            return
        if parsed.path in {"/image/left", "/image/right"}:
            side = parsed.path.rsplit("/", 1)[-1]
            query = parse_qs(parsed.query)
            index = int(query.get("index", ["0"])[0])
            payload = self.server.app.encoded_image(side, index)
            self._send_bytes(payload, "image/jpeg")
            return
        self._send_json({"error": "not found"}, status=HTTPStatus.NOT_FOUND)

    def _handle_post(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/decision":
            self._send_json({"error": "not found"}, status=HTTPStatus.NOT_FOUND)
            return
        payload = self._read_json()
        index = int(payload["index"])
        decision = str(payload["decision"])
        pair = self.server.app.set_decision(index, decision)
        self._send_json({"ok": True, "pair": pair, "summary": self.server.app.summary()})

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        data = self.rfile.read(length)
        return json.loads(data.decode("utf-8"))

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

    def _send_bytes(
        self,
        payload: bytes,
        content_type: str | None = None,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        return


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review paired ChArUco calibration images in a browser")
    parser.add_argument("--pairs-dir", help="Directory containing left/ and right/ subdirectories")
    parser.add_argument("--left-dir")
    parser.add_argument("--right-dir")
    parser.add_argument("--output-dir")
    parser.add_argument("--squares-x", type=int, default=7)
    parser.add_argument("--squares-y", type=int, default=5)
    parser.add_argument("--square-length", type=float, default=0.04)
    parser.add_argument("--marker-length", type=float, default=0.03)
    parser.add_argument("--dictionary", default="DICT_4X4_50")
    parser.add_argument("--min-corners", type=int, default=16)
    parser.add_argument("--min-common", type=int, default=12)
    parser.add_argument("--preview-max-width", type=int, default=1800)
    parser.add_argument("--export-mode", choices=["copy", "symlink"], default="copy")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--init-only", action="store_true", help="Initialize review outputs and exit without serving.")
    return validate_review_args(parser.parse_args(argv))


def validate_review_args(args: argparse.Namespace) -> argparse.Namespace:
    if args.pairs_dir:
        pairs_dir = Path(args.pairs_dir)
        args.left_dir = args.left_dir or str(pairs_dir / "left")
        args.right_dir = args.right_dir or str(pairs_dir / "right")
        args.output_dir = args.output_dir or str(pairs_dir.with_name(pairs_dir.name + "_accepted"))
    if not args.left_dir or not args.right_dir:
        raise ValueError("Use --pairs-dir or both --left-dir and --right-dir")
    if not args.output_dir:
        args.output_dir = str(Path(args.left_dir).resolve().parent.with_name(Path(args.left_dir).resolve().parent.name + "_accepted"))
    if args.square_length <= 0 or args.marker_length <= 0:
        raise ValueError("square and marker lengths must be positive")
    if args.marker_length >= args.square_length:
        raise ValueError("marker length must be smaller than square length")
    return args


def run_charuco_pair_review(args: argparse.Namespace) -> int:
    args = validate_review_args(args)
    app = ReviewApp(
        left_dir=Path(args.left_dir),
        right_dir=Path(args.right_dir),
        output_dir=Path(args.output_dir),
        squares_x=args.squares_x,
        squares_y=args.squares_y,
        square_length=args.square_length,
        marker_length=args.marker_length,
        dictionary_name=args.dictionary,
        min_corners=args.min_corners,
        min_common=args.min_common,
        preview_max_width=args.preview_max_width,
        export_mode=args.export_mode,
    )
    if getattr(args, "init_only", False):
        print(f"pairs={len(app.pairs)} output_dir={app.output_dir}", flush=True)
        print(f"manifest={app.manifest_path}", flush=True)
        return 0

    server = ReviewHTTPServer((args.host, args.port), ReviewHandler, app)
    url = f"http://{args.host}:{args.port}"
    print(f"review_url={url}", flush=True)
    print(f"pairs={len(app.pairs)} output_dir={app.output_dir}", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped", flush=True)
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    return run_charuco_pair_review(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
