type BoardMode = "idle" | "preview" | "record" | "calibration";

interface CommandResponse {
  ok: boolean;
  message?: string;
}

interface StatusResponse {
  mode: BoardMode;
}

interface RecordingInfo {
  filename: string;
  size_bytes: number;
  mtime: number;
}

interface RecordingsResponse {
  recordings?: RecordingInfo[];
}

interface RecordingSession {
  files: RecordingInfo[];
  size: number;
  label: string;
}

const AUTO_PREVIEW_KEY = "tennisbot-board-auto-preview";

let currentMode: BoardMode = "idle";
let previewLive = false;
let sessions: Record<string, RecordingSession> = {};
let visibleSessionKeys: string[] = [];
let selectedSessions: Record<string, boolean> = {};
let pendingDownloadKeys: string[] = [];
let autoPreview = localStorage.getItem(AUTO_PREVIEW_KEY) !== "false";

const $ = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) => {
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

function selectedSessionList(): string[] {
  return Object.keys(selectedSessions).filter((key) => selectedSessions[key] && sessions[key]);
}

function filesForSessions(keys: string[]): string[] {
  const files: string[] = [];
  keys.forEach((key) => {
    const session = sessions[key];
    if (!session) return;
    session.files.forEach((file) => files.push(file.filename));
  });
  return files;
}

function updateUI(mode: BoardMode): void {
  currentMode = mode;
  $("statusDot").className = `status-dot ${mode}`;
  $("statusText").textContent = mode.toUpperCase();
  const recordButton = $("btnRecord") as HTMLButtonElement;
  recordButton.textContent = mode === "record" ? "Stop Record" : "Start Record";
  recordButton.className = mode === "record" ? "btn-record is-recording" : "btn-record";
  recordButton.disabled = mode === "calibration";
  ($("btnPreview") as HTMLButtonElement).disabled = mode === "calibration";
  ($("btnSnap") as HTMLButtonElement).disabled = mode === "record" || mode === "calibration";
  updatePreviewButton();
  updateBatchButtons();
  updateRowButtons();
}

function updatePreviewButton(): void {
  $("btnPreview").textContent = previewLive ? "Stop Preview" : "Live Preview";
}

function setAutoPreview(enabled: boolean): void {
  autoPreview = enabled;
  localStorage.setItem(AUTO_PREVIEW_KEY, enabled ? "true" : "false");
}

function initAutoPreviewToggle(): void {
  ($("autoPreviewToggle") as HTMLInputElement).checked = autoPreview;
}

function updateBatchButtons(): void {
  const count = selectedSessionList().length;
  ($("btnDownload") as HTMLButtonElement).disabled = count === 0;
  ($("btnDelete") as HTMLButtonElement).disabled = count === 0 || currentMode === "record";
  const allSelected = visibleSessionKeys.length > 0 && visibleSessionKeys.every((key) => selectedSessions[key]);
  $("btnSelectAll").textContent = allSelected ? "Clear Selection" : "Select All";
}

function updateRowButtons(): void {
  document.querySelectorAll<HTMLButtonElement>("[data-preview-key]").forEach((button) => {
    button.disabled = currentMode !== "idle";
  });
  document.querySelectorAll<HTMLButtonElement>("[data-delete-key]").forEach((button) => {
    button.disabled = currentMode === "record";
  });
}

function clearPreviewImages(): void {
  $("cam1img").removeAttribute("src");
  $("cam2img").removeAttribute("src");
}

function setSessionSelected(key: string, checked: boolean): void {
  if (checked) selectedSessions[key] = true;
  else delete selectedSessions[key];
  updateBatchButtons();
}

function toggleSelectAll(): void {
  const allSelected = visibleSessionKeys.length > 0 && visibleSessionKeys.every((key) => selectedSessions[key]);
  visibleSessionKeys.forEach((key) => {
    if (allSelected) delete selectedSessions[key];
    else selectedSessions[key] = true;
  });
  void fetchRecordings();
}

async function apiPost(url: string): Promise<CommandResponse> {
  try {
    const response = await fetch(url, {method: "POST"});
    const data = await response.json() as CommandResponse;
    if (!data.ok && data.message) alert(data.message);
    void fetchStatus();
    return data;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    alert(`Error: ${message}`);
    return {ok: false, message};
  }
}

async function postJson(url: string, payload: unknown): Promise<Response> {
  const response = await fetch(url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || response.statusText);
  }
  return response;
}

async function refreshSnapshots(): Promise<void> {
  if (previewLive) await stopPreview(false);
  const stamp = Date.now();
  ($("cam1img") as HTMLImageElement).src = `/api/snapshot/cam1?t=${stamp}`;
  ($("cam2img") as HTMLImageElement).src = `/api/snapshot/cam2?t=${stamp}`;
}

async function togglePreview(): Promise<void> {
  if (previewLive) await stopPreview();
  else await startPreview();
}

async function startPreview(): Promise<void> {
  const data = await apiPost("/api/preview/start");
  if (!data.ok) return;
  previewLive = true;
  updatePreviewButton();
  const stamp = Date.now();
  ($("cam1img") as HTMLImageElement).src = `/api/preview/cam1/stream?t=${stamp}`;
  ($("cam2img") as HTMLImageElement).src = `/api/preview/cam2/stream?t=${stamp}`;
}

async function stopPreview(loadSnapshot = true): Promise<void> {
  previewLive = false;
  clearPreviewImages();
  updatePreviewButton();
  await apiPost("/api/preview/stop");
  if (loadSnapshot && currentMode !== "record") await refreshSnapshots();
}

async function startRecord(): Promise<void> {
  const now = new Date();
  const pad = (value: number): string => value < 10 ? `0${value}` : String(value);
  const session = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_` +
    `${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
  const data = await apiPost(`/api/record/start?session=${encodeURIComponent(session)}`);
  if (data.ok && autoPreview && !previewLive) await startPreview();
}

async function stopRecord(): Promise<void> {
  await apiPost("/api/record/stop");
  window.setTimeout(() => void fetchRecordings(), 600);
}

function toggleRecord(): void {
  if (currentMode === "record") void stopRecord();
  else void startRecord();
}

function downloadSelected(): void {
  openFormatModal(selectedSessionList());
}

function downloadSession(key: string): void {
  openFormatModal([key]);
}

function openFormatModal(keys: string[]): void {
  pendingDownloadKeys = keys.filter((key) => sessions[key]);
  if (pendingDownloadKeys.length === 0) return;
  const fileCount = filesForSessions(pendingDownloadKeys).length;
  $("formatSummary").textContent = `Download ${pendingDownloadKeys.length} recording item(s), ${fileCount} file(s), as a ZIP file.`;
  $("formatModal").className = "modal";
}

function closeFormatModal(): void {
  pendingDownloadKeys = [];
  $("formatModal").className = "modal hidden";
}

function previewSession(key: string): void {
  if (currentMode !== "idle") {
    alert("Recording preview is only available when idle");
    return;
  }
  const session = sessions[key];
  if (!session) return;
  $("recordingPreviewTitle").textContent = `Preview ${session.label}`;
  $("recordingVideos").innerHTML = session.files.map((file) => {
    const cam = file.filename.match(/cam\d+/);
    const label = cam ? cam[0].toUpperCase() : file.filename;
    const filename = encodeURIComponent(file.filename);
    return `<div class="video-panel"><h4>${escapeHtml(label)}</h4>` +
      `<div class="video-view"><video controls preload="metadata" src="/api/play/${filename}?t=${Date.now()}"></video></div></div>`;
  }).join("");
  $("previewModal").className = "modal";
}

function closeRecordingPreview(): void {
  document.querySelectorAll<HTMLVideoElement>("#recordingVideos video").forEach((video) => {
    video.pause();
    video.removeAttribute("src");
    video.load();
  });
  $("recordingVideos").innerHTML = "";
  $("previewModal").className = "modal hidden";
}

function confirmDownload(format: string): void {
  const files = filesForSessions(pendingDownloadKeys);
  if (files.length === 0) return;
  const query = files.map((name) => `filenames=${encodeURIComponent(name)}`).join("&") +
    `&format=${encodeURIComponent(format)}`;
  closeFormatModal();
  window.location.href = `/api/download_zip?${query}`;
}

async function deleteSession(key: string): Promise<void> {
  if (currentMode === "record") {
    alert("Stop recording before deleting files");
    return;
  }
  if (!sessions[key]) return;
  if (!confirm("Delete this recording item?")) return;
  await deleteKeys([key]);
}

async function deleteSelected(): Promise<void> {
  const keys = selectedSessionList();
  if (keys.length === 0) return;
  if (!confirm(`Delete ${keys.length} selected recording item(s)?`)) return;
  await deleteKeys(keys);
}

async function deleteKeys(keys: string[]): Promise<void> {
  try {
    const files = filesForSessions(keys);
    const response = await postJson("/api/delete", {filenames: files});
    const data = await response.json() as CommandResponse;
    keys.forEach((key) => delete selectedSessions[key]);
    await fetchRecordings();
    alert(data.message || "Deleted");
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    alert(`Delete failed: ${message}`);
  }
}

async function fetchStatus(): Promise<void> {
  try {
    const response = await fetch("/api/status");
    const data = await response.json() as StatusResponse;
    updateUI(data.mode);
  } catch {
    // Keep the current UI state when a transient status poll fails.
  }
}

function renderRecordings(): void {
  const keys = Object.keys(sessions).sort().reverse();
  visibleSessionKeys = keys;
  if (keys.length === 0) {
    $("recList").className = "empty";
    $("recList").innerHTML = "No recordings";
    selectedSessions = {};
    updateBatchButtons();
    return;
  }

  $("recList").className = "table-wrap";
  $("recList").innerHTML = "<table><thead><tr>" +
    '<th class="check-cell"></th><th>Recording Item</th><th>Files</th><th>Size</th><th style="text-align:right">Actions</th>' +
    "</tr></thead><tbody>" + keys.map((key) => {
      const session = sessions[key];
      const checked = selectedSessions[key] ? " checked" : "";
      const tags = session.files.map((file) => {
        const cam = file.filename.match(/cam\d+/);
        const label = cam ? cam[0].toUpperCase() : file.filename;
        return `<span class="file-tag">${escapeHtml(label)}</span>`;
      }).join("");
      const safeKey = escapeHtml(key);
      return "<tr>" +
        `<td class="check-cell"><input class="rec-check" type="checkbox"${checked} data-select-key="${safeKey}"></td>` +
        `<td><div class="session-time">${escapeHtml(session.label)}</div><div class="muted">${session.files.length} camera file(s)</div></td>` +
        `<td><div class="file-tags">${tags}</div></td>` +
        `<td>${formatBytes(session.size)}</td>` +
        '<td><div class="row-actions">' +
        `<button class="btn-light" data-preview-key="${safeKey}">Preview</button>` +
        `<button class="btn-light" data-download-key="${safeKey}">Download</button>` +
        `<button class="btn-danger" data-delete-key="${safeKey}">Delete</button>` +
        "</div></td></tr>";
    }).join("") + "</tbody></table>";

  Object.keys(selectedSessions).forEach((key) => {
    if (!sessions[key]) delete selectedSessions[key];
  });
  updateBatchButtons();
  updateRowButtons();
}

async function fetchRecordings(): Promise<void> {
  try {
    const response = await fetch("/api/recordings");
    const data = await response.json() as RecordingsResponse;
    sessions = {};
    (data.recordings || []).forEach((recording) => {
      const match = recording.filename.match(/^session_(\d{8}_\d{6})_cam\d+\.mp4$/);
      if (!match) return;
      const key = match[1];
      if (!sessions[key]) {
        sessions[key] = {
          files: [],
          size: 0,
          label: key.replace(/(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/, "$1-$2-$3 $4:$5:$6"),
        };
      }
      sessions[key].files.push(recording);
      sessions[key].size += recording.size_bytes;
    });
    Object.keys(sessions).forEach((key) => {
      sessions[key].files.sort((a, b) => a.filename.localeCompare(b.filename));
    });
    renderRecordings();
  } catch {
    // Keep the last visible list on transient polling failures.
  }
}

function wireEvents(): void {
  $("btnRecord").addEventListener("click", toggleRecord);
  $("btnPreview").addEventListener("click", () => void togglePreview());
  $("btnSnap").addEventListener("click", () => void refreshSnapshots());
  $("btnSelectAll").addEventListener("click", toggleSelectAll);
  $("btnDownload").addEventListener("click", downloadSelected);
  $("btnDelete").addEventListener("click", () => void deleteSelected());
  $("btnCloseFormatModal").addEventListener("click", closeFormatModal);
  $("btnCloseRecordingPreview").addEventListener("click", closeRecordingPreview);
  $("autoPreviewToggle").addEventListener("change", (event) => {
    const target = event.target;
    if (target instanceof HTMLInputElement) setAutoPreview(target.checked);
  });

  document.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;

    const formatButton = target.closest("[data-download-format]") as HTMLElement | null;
    if (formatButton?.dataset.downloadFormat) {
      confirmDownload(formatButton.dataset.downloadFormat);
      return;
    }

    const previewButton = target.closest("[data-preview-key]") as HTMLElement | null;
    if (previewButton?.dataset.previewKey) {
      previewSession(previewButton.dataset.previewKey);
      return;
    }

    const downloadButton = target.closest("[data-download-key]") as HTMLElement | null;
    if (downloadButton?.dataset.downloadKey) {
      downloadSession(downloadButton.dataset.downloadKey);
      return;
    }

    const deleteButton = target.closest("[data-delete-key]") as HTMLElement | null;
    if (deleteButton?.dataset.deleteKey) {
      void deleteSession(deleteButton.dataset.deleteKey);
    }
  });

  document.addEventListener("change", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) return;
    const key = target.dataset.selectKey;
    if (key) setSessionSelected(key, target.checked);
  });
}

wireEvents();
initAutoPreviewToggle();
void fetchStatus();
void fetchRecordings();
window.setInterval(() => void fetchStatus(), 3000);
window.setInterval(() => void fetchRecordings(), 5000);

export {};
