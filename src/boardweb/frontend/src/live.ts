interface Vector3 {
  x: number;
  y: number;
  z: number;
}

interface TrackingObservation {
  position_m: Vector3;
  confidence: number;
  reprojection_error_px: number;
  epipolar_error_px: number;
  disparity_px: number;
}

interface TrackingState {
  position_m: Vector3;
  velocity_mps: Vector3;
  speed_mps: number;
  confidence: number;
  tracking_status: string;
}

interface TrackingPrediction {
  horizon_sec: number;
  future_position_m: Vector3;
  future_points_m: Vector3[];
}

interface TrackingStatus {
  active: boolean;
  healthy: boolean;
  message: string;
  coordinate_frame: string;
  frame_id: number | null;
  fps: number;
  latency_ms: number;
  left_detections: number;
  right_detections: number;
  matched: boolean;
  observation: TrackingObservation | null;
  state: TrackingState | null;
  prediction: TrackingPrediction | null;
  trail_m: Vector3[];
}

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

type Projector = (point: Vector3) => [number, number];

const $ = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};

const canvas = $("trajectoryCanvas") as HTMLCanvasElement;
const ctx = canvas.getContext("2d");
if (!ctx) throw new Error("Canvas is not available");

let lastStatus: TrackingStatus | null = null;

async function apiPost(url: string): Promise<void> {
  const response = await fetch(url, {method: "POST"});
  const data = await response.json();
  if (!data.ok) throw new Error(data.message || response.statusText);
}

async function startTracking(): Promise<void> {
  try {
    await apiPost("/api/tracking/start");
    await fetchStatus();
  } catch (error) {
    setMessage(error instanceof Error ? error.message : String(error), "error");
  }
}

async function stopTracking(): Promise<void> {
  try {
    await apiPost("/api/tracking/stop");
    await fetchStatus();
  } catch (error) {
    setMessage(error instanceof Error ? error.message : String(error), "error");
  }
}

async function fetchStatus(): Promise<void> {
  try {
    const response = await fetch("/api/tracking/status", {cache: "no-store"});
    const status = await response.json() as TrackingStatus;
    lastStatus = status;
    renderStatus(status);
    draw(status);
  } catch (error) {
    setMessage(error instanceof Error ? error.message : String(error), "error");
  }
}

function renderStatus(status: TrackingStatus): void {
  const dotClass = status.active ? (status.healthy ? "live" : "warn") : "";
  $("statusDot").className = "status-dot " + dotClass;
  $("statusText").textContent = status.active ? (status.healthy ? "跟踪中" : "等待") : "未启动";
  $("coordFrame").textContent = status.coordinate_frame || "rectified_left_camera";
  setMessage(status.message || "tracking stopped", status.healthy ? "live" : status.active ? "" : "error");
  $("btnStart").toggleAttribute("disabled", status.active);
  $("btnStop").toggleAttribute("disabled", !status.active);

  $("frameId").textContent = status.frame_id === null ? "-" : String(status.frame_id);
  $("fps").textContent = status.fps.toFixed(2);
  $("latency").textContent = status.latency_ms.toFixed(1) + " ms";
  $("match").textContent = status.matched ? `${status.left_detections}/${status.right_detections}` : "-";

  if (status.state) {
    $("position").textContent = formatVec(status.state.position_m);
    $("velocity").textContent = formatVec(status.state.velocity_mps);
    $("speed").textContent = status.state.speed_mps.toFixed(2);
    $("confidence").textContent = status.state.confidence.toFixed(3);
  } else {
    $("position").textContent = "-";
    $("velocity").textContent = "-";
    $("speed").textContent = "-";
    $("confidence").textContent = "-";
  }

  $("epipolar").textContent = status.observation ? status.observation.epipolar_error_px.toFixed(2) + " px" : "-";
  $("reprojection").textContent = status.observation ? status.observation.reprojection_error_px.toFixed(2) + " px" : "-";
  $("prediction").textContent = status.prediction
    ? `${status.prediction.horizon_sec.toFixed(2)}s -> ${formatVec(status.prediction.future_position_m)}`
    : "-";
}

function setMessage(text: string, state: "live" | "error" | ""): void {
  const message = $("message");
  message.textContent = text;
  message.className = "message " + state;
}

function formatVec(point: Vector3): string {
  return `x=${point.x.toFixed(2)}, y=${point.y.toFixed(2)}, z=${point.z.toFixed(2)}`;
}

function refreshFrameImages(): void {
  if (!lastStatus?.active) return;
  const stamp = Date.now();
  ($("leftFrame") as HTMLImageElement).src = `/api/tracking/frame/left?t=${stamp}`;
  ($("rightFrame") as HTMLImageElement).src = `/api/tracking/frame/right?t=${stamp}`;
}

function resizeCanvas(): void {
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * dpr));
  canvas.height = Math.max(1, Math.floor(rect.height * dpr));
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  draw(lastStatus);
}

function draw(status: TrackingStatus | null): void {
  const rect = canvas.getBoundingClientRect();
  ctx.clearRect(0, 0, rect.width, rect.height);
  ctx.fillStyle = "#0b0f17";
  ctx.fillRect(0, 0, rect.width, rect.height);

  const gutter = 18;
  const chartGap = 18;
  const chartWidth = (rect.width - gutter * 2 - chartGap) / 2;
  const chartHeight = rect.height - gutter * 2;
  const topRect = {x: gutter, y: gutter, w: chartWidth, h: chartHeight};
  const sideRect = {x: gutter + chartWidth + chartGap, y: gutter, w: chartWidth, h: chartHeight};

  drawChart(status, topRect, "Top view", "X right", "Z forward", point => [point.x, point.z]);
  drawChart(status, sideRect, "Side view", "Z forward", "Height -Y", point => [point.z, -point.y]);
}

function drawChart(
  status: TrackingStatus | null,
  rect: Rect,
  title: string,
  xLabel: string,
  yLabel: string,
  project: Projector,
): void {
  const trail = status?.trail_m || [];
  const future = status?.prediction?.future_points_m || [];
  const current = status?.state?.position_m || null;
  const observed = status?.observation?.position_m || null;
  const all = [...trail, ...future];
  if (current) all.push(current);
  if (observed) all.push(observed);

  const bounds = bounds2(all.map(project));
  drawGrid(rect, title, xLabel, yLabel);
  drawPolyline(trail, rect, bounds, project, "#2dd4bf", false);
  drawPolyline(future, rect, bounds, project, "#60a5fa", true);
  if (observed) drawPoint(observed, rect, bounds, project, "#22c55e", 5);
  if (current) drawPoint(current, rect, bounds, project, "#facc15", 7);
}

function drawGrid(rect: Rect, title: string, xLabel: string, yLabel: string): void {
  ctx.save();
  ctx.strokeStyle = "rgba(226, 232, 240, .16)";
  ctx.lineWidth = 1;
  ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
  for (let i = 1; i < 5; i++) {
    const x = rect.x + rect.w * i / 5;
    const y = rect.y + rect.h * i / 5;
    ctx.beginPath();
    ctx.moveTo(x, rect.y);
    ctx.lineTo(x, rect.y + rect.h);
    ctx.moveTo(rect.x, y);
    ctx.lineTo(rect.x + rect.w, y);
    ctx.stroke();
  }
  ctx.fillStyle = "rgba(241, 245, 249, .86)";
  ctx.font = "700 13px ui-sans-serif, system-ui";
  ctx.fillText(title, rect.x + 12, rect.y + 22);
  ctx.fillStyle = "rgba(203, 213, 225, .76)";
  ctx.font = "12px ui-sans-serif, system-ui";
  ctx.fillText(xLabel, rect.x + rect.w - 82, rect.y + rect.h - 12);
  ctx.fillText(yLabel, rect.x + 12, rect.y + 42);
  ctx.restore();
}

function drawPolyline(
  points: Vector3[],
  rect: Rect,
  bounds: Rect,
  project: Projector,
  color: string,
  dashed: boolean,
): void {
  if (points.length < 2) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 3;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  if (dashed) ctx.setLineDash([8, 7]);
  ctx.beginPath();
  points.forEach((point, index) => {
    const [x, y] = mapPoint(project(point), rect, bounds);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.restore();
}

function drawPoint(
  point: Vector3,
  rect: Rect,
  bounds: Rect,
  project: Projector,
  color: string,
  radius: number,
): void {
  const [x, y] = mapPoint(project(point), rect, bounds);
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = "#020617";
  ctx.stroke();
  ctx.restore();
}

function bounds2(points: [number, number][]): Rect {
  if (!points.length) return {x: -1, y: -1, w: 2, h: 2};
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  points.forEach(([x, y]) => {
    minX = Math.min(minX, x);
    maxX = Math.max(maxX, x);
    minY = Math.min(minY, y);
    maxY = Math.max(maxY, y);
  });
  const width = Math.max(maxX - minX, 0.5);
  const height = Math.max(maxY - minY, 0.5);
  const padX = Math.max(width * 0.12, 0.1);
  const padY = Math.max(height * 0.12, 0.1);
  return {x: minX - padX, y: minY - padY, w: width + padX * 2, h: height + padY * 2};
}

function mapPoint(point: [number, number], rect: Rect, bounds: Rect): [number, number] {
  const x = rect.x + ((point[0] - bounds.x) / bounds.w) * rect.w;
  const y = rect.y + rect.h - ((point[1] - bounds.y) / bounds.h) * rect.h;
  return [x, y];
}

$("btnStart").addEventListener("click", () => void startTracking());
$("btnStop").addEventListener("click", () => void stopTracking());
window.addEventListener("resize", resizeCanvas);
resizeCanvas();
fetchStatus();
setInterval(fetchStatus, 250);
setInterval(refreshFrameImages, 650);
