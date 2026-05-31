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

void fetchStatus();
window.setInterval(() => void fetchStatus(), 2000);

export {};
