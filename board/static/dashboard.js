// src/dashboard.ts
var $ = (id) => {
  const element = document.getElementById(id);
  if (!element)
    throw new Error(`Missing element: ${id}`);
  return element;
};
async function fetchStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok)
      throw new Error(response.statusText);
    renderStatus(await response.json());
    await fetchServices();
  } catch (error) {
    $("statusDot").className = "status-dot error";
    $("statusText").textContent = "ERROR";
    $("currentMode").textContent = error instanceof Error ? error.message : String(error);
  }
}
function renderStatus(status) {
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
function renderCamera(id, camera) {
  if (!camera) {
    $(id).textContent = "-";
    return;
  }
  $(id).textContent = camera.running ? `运行中 #${camera.pid ?? "-"}` : "空闲";
}
function markActiveCard(mode) {
  const activePage = mode === "record" || mode === "preview" ? "record" : mode === "tracking" ? "live" : mode;
  document.querySelectorAll("[data-page]").forEach((card) => {
    card.classList.toggle("active", card.dataset.page === activePage);
  });
}
function renderHealth(health) {
  if (!health) {
    $("diskStatus").textContent = "-";
    $("thermalStatus").textContent = "-";
    $("networkStatus").textContent = "-";
    return;
  }
  $("diskStatus").textContent = health.disk ? `${formatBytes(health.disk.free_bytes)} free / ${health.disk.used_percent.toFixed(1)}%` : "-";
  const temp = typeof health.temperature_c === "number" ? `${health.temperature_c.toFixed(1)} C` : "-";
  const load = health.load_average ? health.load_average.map((value) => value.toFixed(2)).join(" ") : "-";
  $("thermalStatus").textContent = `${temp} / ${load}`;
  $("networkStatus").textContent = [health.hostname, ...health.network_addresses].filter(Boolean).join("  ");
}
async function fetchServices() {
  const response = await fetch("/api/services/status", { cache: "no-store" });
  if (!response.ok)
    throw new Error(response.statusText);
  renderServices(await response.json());
}
function renderServices(status) {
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
function modeLabel(mode) {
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
function formatBytes(bytes) {
  if (bytes >= 1024 * 1024 * 1024)
    return `${(bytes / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (bytes >= 1024 * 1024)
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  if (bytes >= 1024)
    return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}
function escapeHtml(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}
fetchStatus();
window.setInterval(() => void fetchStatus(), 2000);
