// src/services.ts
var $ = (id) => {
  const element = document.getElementById(id);
  if (!element)
    throw new Error(`Missing element: ${id}`);
  return element;
};
var currentServices = [];
var selectedServiceId = "board";
async function fetchServices() {
  try {
    const response = await fetch("/api/services/status", { cache: "no-store" });
    if (!response.ok)
      throw new Error(response.statusText);
    const status = await response.json();
    currentServices = status.services;
    if (!currentServices.some((service) => service.id === selectedServiceId)) {
      selectedServiceId = currentServices[0]?.id ?? "";
    }
    renderServices(currentServices);
    renderSummary(currentServices);
    if (selectedServiceId)
      await fetchLogs(selectedServiceId);
  } catch (error) {
    $("statusDot").className = "status-dot error";
    $("statusText").textContent = "ERROR";
    $("serviceList").innerHTML = `<div class="empty">${escapeHtml(messageOf(error))}</div>`;
  }
}
function renderSummary(services) {
  const active = services.filter((service) => service.active_state === "active").length;
  const failed = services.filter((service) => !service.ok || service.active_state === "failed").length;
  $("statusDot").className = "status-dot " + (failed > 0 ? "warn" : active > 0 ? "ready" : "idle");
  $("statusText").textContent = failed > 0 ? `${failed} 异常` : `${active} active`;
  $("updatedAt").textContent = new Date().toLocaleTimeString();
}
function renderServices(services) {
  const container = $("serviceList");
  container.innerHTML = "";
  for (const service of services) {
    const card = document.createElement("article");
    card.className = `service-card ${service.id === selectedServiceId ? "selected" : ""}`;
    card.innerHTML = `
      <div class="service-main">
        <button class="service-select" data-select="${escapeHtml(service.id)}">
          <span class="pill ${stateClass(service)}">${escapeHtml(service.active_state)}</span>
          <strong>${escapeHtml(service.name)}</strong>
          <small>${escapeHtml(service.unit)}</small>
        </button>
        <p>${escapeHtml(service.description)}</p>
        <div class="service-meta">
          <span>load: ${escapeHtml(service.load_state)}</span>
          <span>sub: ${escapeHtml(service.sub_state)}</span>
          <span>enabled: ${escapeHtml(service.enabled_state)}</span>
          <span>pid: ${service.main_pid ?? "-"}</span>
        </div>
        ${service.message ? `<div class="message ${service.ok ? "" : "error"}">${escapeHtml(service.message)}</div>` : ""}
      </div>
      <div class="service-actions">
        <button class="btn-light" data-action="start" data-service="${escapeHtml(service.id)}" ${service.can_start ? "" : "disabled"}>Start</button>
        <button class="btn-light" data-action="stop" data-service="${escapeHtml(service.id)}" ${service.can_stop ? "" : "disabled"}>Stop</button>
        <button class="btn-primary" data-action="restart" data-service="${escapeHtml(service.id)}" ${service.can_restart ? "" : "disabled"}>Restart</button>
      </div>
    `;
    container.appendChild(card);
  }
  container.querySelectorAll("[data-select]").forEach((button) => {
    button.addEventListener("click", () => {
      selectedServiceId = button.dataset.select ?? selectedServiceId;
      renderServices(currentServices);
      fetchLogs(selectedServiceId);
    });
  });
  container.querySelectorAll("[data-action]").forEach((button) => {
    button.addEventListener("click", () => {
      const serviceId = button.dataset.service;
      const action = button.dataset.action;
      if (!serviceId || !action)
        return;
      runAction(serviceId, action);
    });
  });
}
async function runAction(serviceId, action) {
  const response = await fetch(`/api/services/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ service_id: serviceId })
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    $("logView").textContent = data.message || response.statusText;
  }
  await fetchServices();
}
async function fetchLogs(serviceId) {
  const response = await fetch(`/api/services/logs?service_id=${encodeURIComponent(serviceId)}&lines=120`, {
    cache: "no-store"
  });
  const data = await response.json();
  $("logTitle").textContent = data.unit;
  $("logView").textContent = data.ok ? data.lines.join(`
`) || "No logs" : data.message || "No logs";
}
function stateClass(service) {
  if (!service.ok || service.active_state === "failed")
    return "bad";
  if (service.active_state === "active")
    return "good";
  return "warn";
}
function messageOf(error) {
  return error instanceof Error ? error.message : String(error);
}
function escapeHtml(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}
fetchServices();
window.setInterval(() => void fetchServices(), 5000);
