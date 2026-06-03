interface CameraStatus {
  name: string;
  pid: number | null;
  running: boolean;
}

interface BoardStatus {
  mode: "idle" | "preview" | "record" | "calibration" | "tracking";
  cameras: CameraStatus[];
  recording_session: string | null;
  recording_start_time: number | null;
  health: BoardHealth | null;
}

interface BoardHealth {
  hostname: string;
  network_addresses: string[];
  disk: {
    path: string;
    total_bytes: number;
    used_bytes: number;
    free_bytes: number;
    used_percent: number;
  } | null;
  load_average: [number, number, number] | null;
  cpu_count: number | null;
  temperature_c: number | null;
}

interface ManagedServiceStatus {
  id: string;
  name: string;
  unit: string;
  active_state: string;
  sub_state: string;
  ok: boolean;
  message: string;
}

interface ServicesStatus {
  services: ManagedServiceStatus[];
}

const $ = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};

async function fetchStatus(): Promise<void> {
  try {
    const response = await fetch("/api/status", {cache: "no-store"});
    if (!response.ok) throw new Error(response.statusText);
    renderStatus(await response.json() as BoardStatus);
    await fetchServices();
  } catch (error) {
    $("statusDot").className = "status-dot error";
    $("statusText").textContent = "ERROR";
    $("currentMode").textContent = error instanceof Error ? error.message : String(error);
  }
}

function renderStatus(status: BoardStatus): void {
  $("statusDot").className = "status-dot " + status.mode;
  $("statusText").textContent = status.mode.toUpperCase();
  $("currentMode").textContent = modeLabel(status.mode);
  $("recordingSession").textContent = status.recording_session || "-";
  $("updatedAt").textContent = new Date().toLocaleTimeString();

  renderCamera("cam1Status", status.cameras.find((camera) => camera.name === "cam1"));
  renderCamera("cam2Status", status.cameras.find((camera) => camera.name === "cam2"));
  renderHealth(status.health);
  markActiveCard(status.mode);
}

function renderCamera(id: string, camera: CameraStatus | undefined): void {
  if (!camera) {
    $(id).textContent = "-";
    return;
  }
  $(id).textContent = camera.running ? `运行中 #${camera.pid ?? "-"}` : "空闲";
}

function markActiveCard(mode: BoardStatus["mode"]): void {
  const activePage = mode === "record" || mode === "preview" ? "record" : mode === "tracking" ? "live" : mode;
  document.querySelectorAll<HTMLElement>("[data-page]").forEach((card) => {
    card.classList.toggle("active", card.dataset.page === activePage);
  });
}

function renderHealth(health: BoardHealth | null): void {
  if (!health) {
    $("diskStatus").textContent = "-";
    $("thermalStatus").textContent = "-";
    $("networkStatus").textContent = "-";
    return;
  }

  $("diskStatus").textContent = health.disk
    ? `${formatBytes(health.disk.free_bytes)} free / ${health.disk.used_percent.toFixed(1)}%`
    : "-";

  const temp = typeof health.temperature_c === "number" ? `${health.temperature_c.toFixed(1)} C` : "-";
  const load = health.load_average ? health.load_average.map((value) => value.toFixed(2)).join(" ") : "-";
  $("thermalStatus").textContent = `${temp} / ${load}`;
  $("networkStatus").textContent = [health.hostname, ...health.network_addresses].filter(Boolean).join("  ");
}

async function fetchServices(): Promise<void> {
  const response = await fetch("/api/services/status", {cache: "no-store"});
  if (!response.ok) throw new Error(response.statusText);
  renderServices(await response.json() as ServicesStatus);
}

function renderServices(status: ServicesStatus): void {
  const container = $("serviceSummary");
  container.innerHTML = "";
  for (const service of status.services) {
    const item = document.createElement("a");
    item.className = `service-chip ${service.active_state === "active" ? "active" : service.ok ? "idle" : "error"}`;
    item.href = "/services";
    item.innerHTML = `
      <span>${escapeHtml(service.name)}</span>
      <strong>${escapeHtml(service.active_state)} / ${escapeHtml(service.sub_state)}</strong>
    `;
    container.appendChild(item);
  }
}

function modeLabel(mode: BoardStatus["mode"]): string {
  switch (mode) {
    case "idle":
      return "空闲";
    case "preview":
      return "预览";
    case "record":
      return "录制";
    case "calibration":
      return "标定";
    case "tracking":
      return "跟踪";
  }
}

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

void fetchStatus();
window.setInterval(() => void fetchStatus(), 2000);

export {};
