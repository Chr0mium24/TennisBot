const $ = (id) => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element;
};

async function fetchStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error(response.statusText);
    renderStatus(await response.json());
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
    default:
      return mode;
  }
}

void fetchStatus();
window.setInterval(() => void fetchStatus(), 2000);

export {};
