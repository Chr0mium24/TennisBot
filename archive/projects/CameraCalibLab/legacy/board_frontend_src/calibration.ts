interface CommandResponse {
  ok: boolean;
  message?: string;
}

interface CalibrationStatusResponse {
  active: boolean;
  message: string;
}

interface CalibrationImageSample {
  stage: string;
  camera: string;
  filename: string;
  image_url: string;
}

interface CalibrationPairSample {
  stage: string;
  filename: string;
  cameras?: CalibrationImageSample[];
}

interface CalibrationImagesResponse {
  pairs?: CalibrationPairSample[];
}

interface PhaseTargetFrame {
  index: number;
  filename: string;
  image_url: string;
  path: string;
}

interface PhaseTargetResponse extends CommandResponse {
  manifest_path?: string;
  frame_hold_ms?: number;
  target?: Record<string, unknown>;
  frames?: PhaseTargetFrame[];
}

interface PhaseCaptureCameraResult {
  camera: string;
  side: string;
  ok: boolean;
  filename?: string;
  path?: string;
  message?: string;
}

interface PhaseCaptureResponse extends CommandResponse {
  frame_index?: number;
  frame_filename?: string;
  camera_mode?: string;
  results?: PhaseCaptureCameraResult[];
}

type CameraName = "cam1" | "cam2";
type PreviewMode = CameraName | "stereo";
type PhaseCameraMode = CameraName | "stereo";

let calibrationLive = false;
let saving = false;
let activePreview: PreviewMode | null = null;
let phaseFrames: PhaseTargetFrame[] = [];
let phaseFrameIndex = 0;
let phaseOverlayLive = false;
let phaseCapturing = false;
let phasePreviewActive = false;
let phaseAdvanceTimer: number | null = null;

const cameraNames = ["cam1", "cam2"] as const;

const $ = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};

async function apiPost(url: string): Promise<CommandResponse> {
  try {
    const response = await fetch(url, {method: "POST"});
    const data = await response.json() as CommandResponse;
    if (!data.ok && data.message) setMessage(data.message, false);
    return data;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    setMessage(`请求失败: ${message}`, false);
    return {ok: false, message};
  }
}

function streamUrl(cam: CameraName): string {
  return `/api/calibration/${encodeURIComponent(cam)}/stream?t=${Date.now()}`;
}

function setImage(id: string, cam: CameraName): void {
  const img = document.getElementById(id) as HTMLImageElement | null;
  if (img) img.src = streamUrl(cam);
}

function clearImage(id: string): void {
  const img = document.getElementById(id) as HTMLImageElement | null;
  if (img) img.removeAttribute("src");
}

function clearStreams(): void {
  ["cam1img", "cam2img", "stereoCam1img", "stereoCam2img"].forEach(clearImage);
}

function clearPhaseCameraPreview(): void {
  clearImage("phaseCameraPreview");
}

function setMessage(text: string, ready: boolean): void {
  $("stableMessage").textContent = text;
  $("stableMessage").className = `message ${ready ? "ready" : "waiting"}`;
}

function previewMode(mode: PreviewMode): void {
  if (!calibrationLive) {
    setMessage("请先启动标定", false);
    return;
  }
  if (phasePreviewActive) stopPhaseCameraPreview();
  clearStreams();
  activePreview = mode;
  if (mode === "cam1") setImage("cam1img", "cam1");
  if (mode === "cam2") setImage("cam2img", "cam2");
  if (mode === "stereo") {
    setImage("stereoCam1img", "cam1");
    setImage("stereoCam2img", "cam2");
  }
  setActiveStep(mode);
  updateButtons();
}

function setActiveStep(step: PreviewMode): void {
  document.querySelectorAll<HTMLElement>(".calibration-step").forEach((element) => {
    element.classList.toggle("active", element.dataset.step === step);
  });
}

function updateButtons(): void {
  ($("btnStart") as HTMLButtonElement).disabled = calibrationLive;
  ($("btnStop") as HTMLButtonElement).disabled = !calibrationLive;
  document.querySelectorAll<HTMLButtonElement>("[data-preview], [data-save-camera], #btnSaveStereo").forEach((button) => {
    button.disabled = !calibrationLive || saving;
  });
  ($("btnPhasePreview") as HTMLButtonElement).disabled = saving || phaseCapturing;
  ($("btnPhasePreviewStop") as HTMLButtonElement).disabled = !phasePreviewActive;
  ($("btnPhaseFullscreen") as HTMLButtonElement).disabled = saving || phaseCapturing || phaseFrames.length === 0;
}

async function startCalibration(manual: boolean): Promise<void> {
  const data = await apiPost("/api/calibration/start");
  if (!data.ok) {
    updateButtons();
    return;
  }
  calibrationLive = true;
  updateButtons();
  await fetchCalibrationStatus();
  if (manual) setMessage("已启动，先预览单个相机并保存内参图", true);
  previewMode(activePreview || "cam1");
}

async function stopCalibration(): Promise<void> {
  calibrationLive = false;
  activePreview = null;
  clearStreams();
  stopPhaseCameraPreview();
  updateButtons();
  await apiPost("/api/calibration/stop");
  await fetchCalibrationStatus();
}

function renderStatus(data: CalibrationStatusResponse): void {
  calibrationLive = !!data.active;
  const dotClass = data.active ? "ready" : "";
  $("statusDot").className = `status-dot ${dotClass}`;
  $("statusText").textContent = data.active ? "标定中" : "未启动";
  setMessage(data.message || "先启动标定，再按步骤采集", !!data.active);
  updateButtons();
}

function escapeHtml(value: string): string {
  return String(value).replace(/[&<>"']/g, (ch) => {
    const entities: Record<string, string> = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    };
    return entities[ch] ?? ch;
  });
}

function stageLabel(stage: string): string {
  if (stage === "phase") return "相位法";
  return stage === "stereo" ? "外参双目" : "内参单目";
}

function sampleCell(sample: CalibrationImageSample | null): string {
  if (!sample) return '<div class="sample-card missing"><span class="muted">未保存</span></div>';
  const imageUrl = encodeURI(sample.image_url);
  const previewLabel = `${escapeHtml(sample.camera)} ${escapeHtml(sample.filename)}`;
  return [
    '<div class="sample-card">',
    '<div class="sample-preview-slot">',
    '<button class="btn-light sample-preview-button" ' +
      `data-sample-preview-url="${escapeHtml(imageUrl)}" ` +
      `data-sample-preview-alt="${previewLabel}">加载预览</button>`,
    "</div>",
    '<div class="sample-meta">',
    `<strong>${escapeHtml(sample.camera)}</strong>`,
    `<span class="pill good">${stageLabel(sample.stage)}</span>`,
    `<small>${escapeHtml(sample.filename)}</small>`,
    '<div class="sample-actions">',
    `<a href="${escapeHtml(imageUrl)}" target="_blank" rel="noopener">打开原图</a>`,
    '<button class="btn-danger" ' +
      `data-delete-stage="${escapeHtml(sample.stage)}" ` +
      `data-delete-camera="${escapeHtml(sample.camera)}" ` +
      `data-delete-file="${escapeHtml(sample.filename)}">删除</button>`,
    "</div>",
    "</div>",
    "</div>",
  ].join("");
}

function sampleFor(row: CalibrationPairSample, name: CameraName): CalibrationImageSample | null {
  return (row.cameras || []).find((sample) => sample.camera === name) || null;
}

function renderCalibrationImages(data: CalibrationImagesResponse): void {
  const rows = data.pairs || [];
  const intrinsics = rows.filter((row) => row.stage === "intrinsics");
  const stereo = rows.filter((row) => row.stage === "stereo");
  const camCounts: Record<CameraName, number> = {cam1: 0, cam2: 0};

  intrinsics.forEach((row) => {
    (row.cameras || []).forEach((sample) => {
      if (sample.camera === "cam1" || sample.camera === "cam2") {
        camCounts[sample.camera] += 1;
      }
    });
  });

  $("cam1Count").textContent = `${camCounts.cam1 || 0} 张`;
  $("cam2Count").textContent = `${camCounts.cam2 || 0} 张`;
  $("stereoCount").textContent = `${stereo.length} 组`;
  $("sampleSummary").textContent = `${intrinsics.length} 张 / ${stereo.length} 组`;

  if (!rows.length) {
    $("sampleList").className = "empty";
    $("sampleList").textContent = "还没有保存标定图片";
    return;
  }

  const tableRows = rows.slice().reverse().map((row) => {
    const cells = cameraNames.map((name) => `<td>${sampleCell(sampleFor(row, name))}</td>`).join("");
    return `<tr><td class="session-time">${stageLabel(row.stage)}<br><small>${escapeHtml(row.filename)}</small></td>${cells}</tr>`;
  }).join("");

  $("sampleList").className = "table-wrap";
  $("sampleList").innerHTML = [
    '<table class="sample-table">',
    "<thead><tr><th>阶段</th><th>Cam1</th><th>Cam2</th></tr></thead><tbody>",
    tableRows,
    "</tbody></table>",
  ].join("");
}

async function fetchCalibrationImages(): Promise<void> {
  try {
    const response = await fetch("/api/calibration/images");
    const data = await response.json() as CalibrationImagesResponse;
    renderCalibrationImages(data);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    $("sampleList").className = "empty";
    $("sampleList").textContent = `样本加载失败: ${message}`;
  }
}

async function fetchCalibrationStatus(): Promise<void> {
  try {
    const response = await fetch("/api/calibration/status");
    const data = await response.json() as CalibrationStatusResponse;
    renderStatus(data);
  } catch {
    // Keep the current status visible through transient polling failures.
  }
}

function currentPhaseFrame(): PhaseTargetFrame | null {
  if (!phaseFrames.length) return null;
  return phaseFrames[Math.max(0, Math.min(phaseFrameIndex, phaseFrames.length - 1))] || null;
}

function setPhaseLog(text: string): void {
  $("phaseLog").textContent = text;
  $("phaseInlineStatus").textContent = text;
}

function updatePhaseFrame(): void {
  const frame = currentPhaseFrame();
  $("phaseFrameCounter").textContent = frame ? `${phaseFrameIndex + 1} / ${phaseFrames.length}` : "0 / 0";
  const inline = $("phaseInlineImage") as HTMLImageElement;
  const fullscreen = $("phaseTargetImage") as HTMLImageElement;
  if (!frame) {
    inline.removeAttribute("src");
    fullscreen.removeAttribute("src");
    return;
  }
  inline.src = frame.image_url;
  fullscreen.src = frame.image_url;
  inline.alt = frame.filename;
  fullscreen.alt = frame.filename;
}

async function fetchPhaseTarget(): Promise<void> {
  try {
    const response = await fetch("/api/calibration/phase-target");
    const data = await response.json() as PhaseTargetResponse;
    if (!data.ok || !data.frames?.length) {
      phaseFrames = [];
      phaseFrameIndex = 0;
      updatePhaseFrame();
      setPhaseLog(data.message || "相位 target 未就绪");
      updateButtons();
      return;
    }
    phaseFrames = data.frames.slice().sort((left, right) => left.index - right.index);
    phaseFrameIndex = 0;
    updatePhaseFrame();
    setPhaseLog(`相位 target 就绪 ${phaseFrames.length} 张`);
    updateButtons();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    phaseFrames = [];
    phaseFrameIndex = 0;
    updatePhaseFrame();
    setPhaseLog(`相位 target 加载失败: ${message}`);
    updateButtons();
  }
}

function selectedPhaseCameraMode(): PhaseCameraMode {
  const select = $("phaseCameraMode") as HTMLSelectElement;
  return isPhaseCameraMode(select.value) ? select.value : "stereo";
}

function isPhaseCameraMode(value: string): value is PhaseCameraMode {
  return value === "stereo" || value === "cam1" || value === "cam2";
}

function phaseModeLabel(value: PhaseCameraMode): string {
  return value === "stereo" ? "双目" : value;
}

function phasePreviewCameraForMode(value: PhaseCameraMode): CameraName {
  return value === "cam2" ? "cam2" : "cam1";
}

async function startPhaseCameraPreview(): Promise<void> {
  if (!calibrationLive) {
    await startCalibration(false);
  }
  if (!calibrationLive) {
    $("phaseCameraPreviewStatus").textContent = "相机未启动";
    setPhaseLog("USB 相机预览失败: 相机未启动");
    return;
  }
  clearStreams();
  activePreview = null;
  const camera = phasePreviewCameraForMode(selectedPhaseCameraMode());
  setImage("phaseCameraPreview", camera);
  phasePreviewActive = true;
  $("phaseCameraPreviewStatus").textContent = `预览 ${camera}`;
  setPhaseLog(`USB 相机预览 ${camera}`);
  updateButtons();
}

function stopPhaseCameraPreview(): void {
  clearPhaseCameraPreview();
  phasePreviewActive = false;
  $("phaseCameraPreviewStatus").textContent = "未预览";
  updateButtons();
}

function selectedPhaseViewName(): string {
  const input = $("phaseViewName") as HTMLInputElement;
  const value = input.value.trim() || "view001";
  input.value = value;
  return value;
}

async function enterPhaseFullscreen(): Promise<void> {
  if (!phaseFrames.length) {
    await fetchPhaseTarget();
  }
  if (!phaseFrames.length) return;
  if (!calibrationLive) {
    await startCalibration(false);
  }
  stopPhaseCameraPreview();
  clearStreams();
  phaseOverlayLive = true;
  const overlay = $("phaseFullscreen");
  overlay.hidden = false;
  updatePhaseFrame();
  const frame = currentPhaseFrame();
  const mode = selectedPhaseCameraMode();
  setPhaseLog(frame ? `就绪 ${phaseModeLabel(mode)} ${selectedPhaseViewName()} ${frame.filename}` : "就绪");
  try {
    await overlay.requestFullscreen?.();
  } catch {
    // Browser fullscreen can be blocked; the fixed overlay still provides the capture surface.
  }
}

function exitPhaseFullscreen(leaveBrowserFullscreen = true): void {
  phaseOverlayLive = false;
  phaseCapturing = false;
  if (phaseAdvanceTimer !== null) {
    window.clearTimeout(phaseAdvanceTimer);
    phaseAdvanceTimer = null;
  }
  $("phaseFullscreen").hidden = true;
  updateButtons();
  if (leaveBrowserFullscreen && document.fullscreenElement) {
    void document.exitFullscreen().catch(() => undefined);
  }
}

async function captureCurrentPhaseFrame(): Promise<void> {
  if (!phaseOverlayLive || phaseCapturing) return;
  const frame = currentPhaseFrame();
  if (!frame) {
    setPhaseLog("没有相位帧");
    return;
  }
  if (!calibrationLive) {
    await startCalibration(false);
    if (!calibrationLive) {
      setPhaseLog("相机模式未启动");
      return;
    }
  }

  phaseCapturing = true;
  updateButtons();
  const mode = selectedPhaseCameraMode();
  setPhaseLog(`读取相机画面 ${phaseModeLabel(mode)} ${selectedPhaseViewName()} ${frame.filename}`);
  try {
    const response = await fetch("/api/calibration/phase-capture", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        camera_mode: mode,
        view_name: selectedPhaseViewName(),
        frame_index: frame.index,
        frame_filename: frame.filename,
      }),
    });
    const data = await response.json() as PhaseCaptureResponse;
    if (!data.ok) {
      const detail = (data.results || []).map((item) => `${item.camera}:${item.message || "失败"}`).join(" ");
      setPhaseLog(`未保存 ${frame.filename} ${detail || data.message || ""}`.trim());
      phaseCapturing = false;
      updateButtons();
      return;
    }
    const saved = (data.results || [])
      .filter((item) => item.ok)
      .map((item) => `${item.camera}:${item.filename}`)
      .join(" ");
    setPhaseLog(`已保存 ${frame.filename} ${saved}`);
    phaseAdvanceTimer = window.setTimeout(() => {
      const completedRound = phaseFrameIndex >= phaseFrames.length - 1;
      phaseCapturing = false;
      phaseAdvanceTimer = null;
      if (completedRound) {
        const completedCount = phaseFrames.length;
        phaseFrameIndex = 0;
        updatePhaseFrame();
        setPhaseLog(`已完成一轮 ${completedCount} 张，采集停止`);
        updateButtons();
        exitPhaseFullscreen();
        return;
      }
      phaseFrameIndex += 1;
      updatePhaseFrame();
      const next = currentPhaseFrame();
      const nextMode = selectedPhaseCameraMode();
      setPhaseLog(next ? `就绪 ${phaseModeLabel(nextMode)} ${selectedPhaseViewName()} ${next.filename}` : "就绪");
      updateButtons();
    }, 1000);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    setPhaseLog(`读取相机画面失败 ${frame.filename}: ${message}`);
    phaseCapturing = false;
    updateButtons();
  }
}

async function saveCamera(camera: string, stage: string): Promise<void> {
  if (!calibrationLive || saving) return;
  saving = true;
  updateButtons();
  const data = await apiPost(`/api/calibration/save/${encodeURIComponent(camera)}?stage=${encodeURIComponent(stage)}`);
  saving = false;
  updateButtons();
  if (!data.ok) return;
  setMessage(`已保存 ${camera} 内参图`, true);
  await fetchCalibrationImages();
  if (activePreview) previewMode(activePreview);
}

async function saveStereo(): Promise<void> {
  if (!calibrationLive || saving) return;
  saving = true;
  updateButtons();
  const data = await apiPost("/api/calibration/save?stage=stereo");
  saving = false;
  updateButtons();
  if (!data.ok) return;
  setMessage("已保存双目外参图", true);
  await fetchCalibrationImages();
  if (activePreview) previewMode(activePreview);
}

async function deleteCalibrationImage(stage: string, camera: string, filename: string): Promise<void> {
  if (!confirm(`删除 ${stageLabel(stage)} / ${camera} / ${filename} ?`)) return;
  const url = `/api/calibration/images/${encodeURIComponent(stage)}/${encodeURIComponent(camera)}/${encodeURIComponent(filename)}`;
  const response = await fetch(url, {method: "DELETE"});
  if (!response.ok) {
    const text = await response.text();
    setMessage(`删除失败: ${text}`, false);
    return;
  }
  await fetchCalibrationImages();
}

function loadSamplePreview(button: HTMLElement): void {
  const imageUrl = button.dataset.samplePreviewUrl;
  if (!imageUrl) return;
  const slot = button.closest(".sample-preview-slot");
  if (!(slot instanceof HTMLElement)) return;

  button.textContent = "加载中";
  (button as HTMLButtonElement).disabled = true;

  const image = new Image();
  image.alt = button.dataset.samplePreviewAlt || "标定样本预览";
  image.decoding = "async";
  image.onload = () => {
    slot.replaceChildren(image);
  };
  image.onerror = () => {
    button.textContent = "重试预览";
    (button as HTMLButtonElement).disabled = false;
    setMessage("预览图加载失败", false);
  };
  image.src = `${imageUrl}?t=${Date.now()}`;
}

function isPreviewMode(value: string): value is PreviewMode {
  return value === "cam1" || value === "cam2" || value === "stereo";
}

function wireEvents(): void {
  document.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;

    const previewButton = target.closest("[data-preview]") as HTMLElement | null;
    if (previewButton?.dataset.preview && isPreviewMode(previewButton.dataset.preview)) {
      previewMode(previewButton.dataset.preview);
      return;
    }

    const samplePreviewButton = target.closest("[data-sample-preview-url]") as HTMLElement | null;
    if (samplePreviewButton) {
      loadSamplePreview(samplePreviewButton);
      return;
    }

    const saveButton = target.closest("[data-save-camera]") as HTMLElement | null;
    if (saveButton?.dataset.saveCamera) {
      void saveCamera(saveButton.dataset.saveCamera, saveButton.dataset.stage || "intrinsics");
      return;
    }

    if (target.closest("#btnSaveStereo")) {
      void saveStereo();
      return;
    }

    if (target.closest("#btnPhaseFullscreen")) {
      void enterPhaseFullscreen();
      return;
    }

    if (target.closest("#btnPhasePreview")) {
      void startPhaseCameraPreview();
      return;
    }

    if (target.closest("#btnPhasePreviewStop")) {
      stopPhaseCameraPreview();
      return;
    }

    if (target.closest("#btnPhaseExit")) {
      exitPhaseFullscreen();
      return;
    }

    const deleteButton = target.closest("[data-delete-file]") as HTMLElement | null;
    if (deleteButton?.dataset.deleteFile) {
      void deleteCalibrationImage(
        deleteButton.dataset.deleteStage || "intrinsics",
        deleteButton.dataset.deleteCamera || "",
        deleteButton.dataset.deleteFile,
      );
    }
  });

  $("btnStart").addEventListener("click", () => void startCalibration(true));
  $("btnStop").addEventListener("click", () => void stopCalibration());
  $("btnRefreshSamples").addEventListener("click", () => void fetchCalibrationImages());
  $("phaseCameraMode").addEventListener("change", () => {
    const frame = currentPhaseFrame();
    const mode = selectedPhaseCameraMode();
    setPhaseLog(frame ? `就绪 ${phaseModeLabel(mode)} ${selectedPhaseViewName()} ${frame.filename}` : "就绪");
    if (phasePreviewActive) void startPhaseCameraPreview();
  });
  $("phaseViewName").addEventListener("change", () => {
    const frame = currentPhaseFrame();
    const mode = selectedPhaseCameraMode();
    setPhaseLog(frame ? `就绪 ${phaseModeLabel(mode)} ${selectedPhaseViewName()} ${frame.filename}` : "就绪");
  });

  window.addEventListener("keydown", (event) => {
    if (!phaseOverlayLive) return;
    if (event.code === "Space") {
      event.preventDefault();
      void captureCurrentPhaseFrame();
    }
    if (event.code === "Escape") {
      exitPhaseFullscreen();
    }
  });

  document.addEventListener("fullscreenchange", () => {
    if (phaseOverlayLive && !document.fullscreenElement) {
      exitPhaseFullscreen(false);
    }
  });

  window.addEventListener("beforeunload", () => {
    clearPhaseCameraPreview();
    if (calibrationLive) navigator.sendBeacon("/api/calibration/stop");
  });
}

wireEvents();
window.setInterval(() => void fetchCalibrationStatus(), 1000);
void fetchCalibrationStatus().then(() => {
  void startCalibration(false);
});
void fetchCalibrationImages();
void fetchPhaseTarget();

export {};
