type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };
type JsonObject = { [key: string]: JsonValue };

type LoadedDocument = {
  name: string;
  kind: DocumentKind;
  payload: JsonObject;
};

type DocumentKind =
  | "experiment"
  | "package"
  | "verification"
  | "capture"
  | "observations"
  | "calibration"
  | "unknown";

const state: { docs: LoadedDocument[]; selected: number } = {
  docs: [],
  selected: -1,
};

const app = document.querySelector<HTMLDivElement>("#app");
if (!app) {
  throw new Error("missing app root");
}

render();

function render(): void {
  const selected = state.docs[state.selected] ?? state.docs[0];
  app.innerHTML = `
    <section class="shell">
      <aside class="sidebar">
        <header class="brand">
          <div>
            <h1>CameraCalibLab</h1>
            <p>Review</p>
          </div>
          <label class="iconButton" title="Open JSON files">
            <span>Open</span>
            <input id="fileInput" type="file" multiple accept=".json,application/json" />
          </label>
        </header>
        <div id="dropZone" class="dropZone">
          ${state.docs.length === 0 ? "<div class=\"empty\">No files loaded</div>" : renderFileList()}
        </div>
      </aside>
      <section class="workspace">
        ${selected ? renderDocument(selected) : renderEmptyWorkspace()}
      </section>
    </section>
  `;
  bindEvents();
}

function bindEvents(): void {
  const input = document.querySelector<HTMLInputElement>("#fileInput");
  input?.addEventListener("change", () => {
    void loadFiles(input.files);
  });
  document.querySelectorAll<HTMLButtonElement>("[data-doc-index]").forEach((button) => {
    button.addEventListener("click", () => {
      state.selected = Number(button.dataset.docIndex);
      render();
    });
  });
  const dropZone = document.querySelector<HTMLDivElement>("#dropZone");
  dropZone?.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropZone.classList.add("isDragging");
  });
  dropZone?.addEventListener("dragleave", () => dropZone.classList.remove("isDragging"));
  dropZone?.addEventListener("drop", (event) => {
    event.preventDefault();
    dropZone.classList.remove("isDragging");
    void loadFiles(event.dataTransfer?.files ?? null);
  });
}

async function loadFiles(files: FileList | null): Promise<void> {
  if (!files) {
    return;
  }
  const loaded: LoadedDocument[] = [];
  for (const file of Array.from(files)) {
    const text = await file.text();
    const payload = JSON.parse(text) as JsonValue;
    if (isObject(payload)) {
      loaded.push({ name: file.name, kind: classify(payload), payload });
    }
  }
  state.docs = [...state.docs, ...loaded];
  if (state.selected < 0 && state.docs.length > 0) {
    state.selected = 0;
  }
  render();
}

function classify(payload: JsonObject): DocumentKind {
  if (typeof payload.experiment_id === "string" && isObject(payload.metrics)) return "experiment";
  if (typeof payload.package_id === "string" && Array.isArray(payload.files)) return "package";
  if (typeof payload.accepted === "boolean" && Array.isArray(payload.missing_files)) return "verification";
  if (typeof payload.session_root === "string" && typeof payload.frame_count === "number") return "capture";
  if (typeof payload.observation_id === "string" && Array.isArray(payload.views)) return "observations";
  if (typeof payload.result_id === "string" && typeof payload.topology === "string") return "calibration";
  return "unknown";
}

function renderFileList(): string {
  return `
    <div class="fileList">
      ${state.docs
        .map(
          (doc, index) => `
            <button class="fileRow ${index === state.selected ? "selected" : ""}" data-doc-index="${index}">
              <span class="fileName">${escapeHtml(doc.name)}</span>
              <span class="kind">${doc.kind}</span>
            </button>
          `,
        )
        .join("")}
    </div>
  `;
}

function renderEmptyWorkspace(): string {
  return `
    <div class="toolbar">
      <h2>Review Workspace</h2>
    </div>
    <div class="emptyState">
      <span>No data</span>
    </div>
  `;
}

function renderDocument(doc: LoadedDocument): string {
  const title = documentTitle(doc);
  return `
    <div class="toolbar">
      <div>
        <h2>${escapeHtml(title)}</h2>
        <p>${escapeHtml(doc.name)} · ${doc.kind}</p>
      </div>
      ${renderStatusBadge(doc.payload)}
    </div>
    ${renderSummary(doc)}
    ${renderDetail(doc)}
  `;
}

function documentTitle(doc: LoadedDocument): string {
  const payload = doc.payload;
  return String(
    payload.experiment_id ??
      payload.package_id ??
      payload.session_id ??
      payload.observation_id ??
      payload.result_id ??
      doc.name,
  );
}

function renderStatusBadge(payload: JsonObject): string {
  const status = String(payload.status ?? (payload.accepted === true ? "accepted" : payload.accepted === false ? "blocked" : "unknown"));
  return `<span class="status ${statusClass(status)}">${escapeHtml(status)}</span>`;
}

function statusClass(status: string): string {
  if (["ready", "accepted", "true"].includes(status)) return "good";
  if (["partial", "unknown"].includes(status)) return "warn";
  return "bad";
}

function renderSummary(doc: LoadedDocument): string {
  const facts = summaryFacts(doc);
  return `
    <section class="metricGrid">
      ${facts
        .map(
          ([label, value]) => `
          <div class="metric">
            <span>${escapeHtml(label)}</span>
            <strong>${escapeHtml(value)}</strong>
          </div>
        `,
        )
        .join("")}
    </section>
  `;
}

function summaryFacts(doc: LoadedDocument): Array<[string, string]> {
  const payload = doc.payload;
  if (doc.kind === "experiment") {
    const rows = methodRows(payload);
    return [
      ["recommendation", stringValue(payload.recommendation)],
      ["methods", String(rows.length || arrayLength(payload.methods))],
      ["rankings", String(arrayLength(payload.rankings))],
      ["failures", String(arrayLength(payload.failures))],
    ];
  }
  if (doc.kind === "package") {
    return [
      ["method", stringValue(payload.method_id)],
      ["topology", stringValue(payload.topology)],
      ["files", String(arrayLength(payload.files))],
      ["source", stringValue(payload.source_run)],
    ];
  }
  if (doc.kind === "capture") {
    return [
      ["target", nestedString(payload, ["target", "target_id"])],
      ["camera", nestedString(payload, ["camera", "camera_id"])],
      ["frames", stringValue(payload.frame_count)],
      ["dry run", stringValue(payload.dry_run)],
    ];
  }
  if (doc.kind === "observations") {
    const views = Array.isArray(payload.views) ? payload.views : [];
    const accepted = views.filter((view) => isObject(view) && view.accepted === true).length;
    return [
      ["target", stringValue(payload.target_type)],
      ["topology", stringValue(payload.topology)],
      ["views", String(views.length)],
      ["accepted", String(accepted)],
    ];
  }
  if (doc.kind === "verification") {
    return [
      ["accepted", stringValue(payload.accepted)],
      ["missing", String(arrayLength(payload.missing_files))],
      ["method", stringValue(payload.method_id)],
      ["topology", stringValue(payload.topology)],
    ];
  }
  if (doc.kind === "calibration") {
    return [
      ["method", stringValue(payload.method_id)],
      ["topology", stringValue(payload.topology)],
      ["metric count", String(Object.keys(asObject(payload.metrics)).length)],
      ["image", Array.isArray(payload.image_size) ? payload.image_size.join(" x ") : "n/a"],
    ];
  }
  return [["keys", String(Object.keys(payload).length)]];
}

function renderDetail(doc: LoadedDocument): string {
  if (doc.kind === "experiment") return renderExperiment(doc.payload);
  if (doc.kind === "package") return renderPackage(doc.payload);
  if (doc.kind === "capture") return renderCapture(doc.payload);
  if (doc.kind === "observations") return renderObservations(doc.payload);
  if (doc.kind === "calibration") return renderCalibration(doc.payload);
  return renderJson(doc.payload);
}

function renderExperiment(payload: JsonObject): string {
  const rows = methodRows(payload);
  return `
    <section class="section">
      <h3>Method Metrics</h3>
      <table>
        <thead>
          <tr><th>method</th><th>status</th><th>primary</th><th>metrics</th></tr>
        </thead>
        <tbody>
          ${rows
            .map((row) => {
              const metrics = asObject(row.metrics);
              return `
                <tr>
                  <td>${escapeHtml(stringValue(row.method))}</td>
                  <td>${escapeHtml(stringValue(row.status))}</td>
                  <td>${escapeHtml(primaryMetric(metrics))}</td>
                  <td>${renderMetricChips(metrics)}</td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    </section>
    ${renderJson(payload)}
  `;
}

function renderPackage(payload: JsonObject): string {
  const files = Array.isArray(payload.files) ? payload.files : [];
  return `
    <section class="section">
      <h3>Files</h3>
      <div class="fileNames">${files.map((file) => `<span>${escapeHtml(String(file))}</span>`).join("")}</div>
    </section>
    ${renderJson(payload)}
  `;
}

function renderCapture(payload: JsonObject): string {
  const frames = Array.isArray(payload.frames) ? payload.frames.filter(isObject) : [];
  return `
    <section class="section">
      <h3>Frames</h3>
      <table>
        <thead><tr><th>view</th><th>camera</th><th>role</th><th>path</th></tr></thead>
        <tbody>
          ${frames
            .map(
              (frame) => `
              <tr>
                <td>${escapeHtml(stringValue(frame.view_id))}</td>
                <td>${escapeHtml(stringValue(frame.camera_id))}</td>
                <td>${escapeHtml(stringValue(frame.frame_role))}</td>
                <td>${escapeHtml(firstPath(frame))}</td>
              </tr>
            `,
            )
            .join("")}
        </tbody>
      </table>
    </section>
    ${renderJson(payload)}
  `;
}

function renderObservations(payload: JsonObject): string {
  const views = Array.isArray(payload.views) ? payload.views.filter(isObject) : [];
  return `
    <section class="section">
      <h3>Observation Views</h3>
      <table>
        <thead><tr><th>view</th><th>camera</th><th>accepted</th><th>points</th><th>reason</th></tr></thead>
        <tbody>
          ${views
            .map(
              (view) => `
              <tr>
                <td>${escapeHtml(stringValue(view.view_id))}</td>
                <td>${escapeHtml(stringValue(view.camera_id))}</td>
                <td>${escapeHtml(stringValue(view.accepted))}</td>
                <td>${Array.isArray(view.image_points) ? view.image_points.length : 0}</td>
                <td>${escapeHtml(stringValue(view.rejection_reason))}</td>
              </tr>
            `,
            )
            .join("")}
        </tbody>
      </table>
    </section>
    ${renderJson(payload)}
  `;
}

function renderCalibration(payload: JsonObject): string {
  return `
    <section class="section">
      <h3>Calibration Metrics</h3>
      <div class="chips">${renderMetricChips(asObject(payload.metrics))}</div>
    </section>
    ${renderJson(payload)}
  `;
}

function renderJson(payload: JsonObject): string {
  return `
    <section class="section">
      <h3>JSON</h3>
      <pre>${escapeHtml(JSON.stringify(payload, null, 2))}</pre>
    </section>
  `;
}

function methodRows(payload: JsonObject): JsonObject[] {
  const metrics = asObject(payload.metrics);
  const rows = metrics.method_rows;
  return Array.isArray(rows) ? rows.filter(isObject) : [];
}

function primaryMetric(metrics: JsonObject): string {
  const candidates = [
    "validation_rms_px",
    "rectification_y_p95_px",
    "decode_center_rms_px",
    "stereo_rms_px",
    "calibration_rms_px",
    "detection_success_rate",
  ];
  for (const key of candidates) {
    if (metrics[key] !== undefined) {
      return `${key}=${formatValue(metrics[key])}`;
    }
  }
  const first = Object.entries(metrics)[0];
  return first ? `${first[0]}=${formatValue(first[1])}` : "n/a";
}

function renderMetricChips(metrics: JsonObject): string {
  return Object.entries(metrics)
    .slice(0, 8)
    .map(([key, value]) => `<span class="chip">${escapeHtml(key)}=${escapeHtml(formatValue(value))}</span>`)
    .join("");
}

function formatValue(value: JsonValue | undefined): string {
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return String(value);
    if (Math.abs(value) >= 1000) return value.toFixed(0);
    if (Math.abs(value) >= 10) return value.toFixed(2);
    return value.toFixed(4);
  }
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return `${value.length} items`;
  return "object";
}

function firstPath(frame: JsonObject): string {
  const paths = frame.paths;
  if (Array.isArray(paths) && paths.length > 0) return String(paths[0]);
  const framePaths = frame.frame_paths;
  if (Array.isArray(framePaths) && framePaths.length > 0) return String(framePaths[0]);
  return "n/a";
}

function stringValue(value: JsonValue | undefined): string {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "object") return Array.isArray(value) ? `${value.length} items` : "object";
  return String(value);
}

function nestedString(payload: JsonObject, path: string[]): string {
  let value: JsonValue | undefined = payload;
  for (const key of path) {
    if (!isObject(value)) return "n/a";
    value = value[key];
  }
  return stringValue(value);
}

function arrayLength(value: JsonValue | undefined): number {
  return Array.isArray(value) ? value.length : 0;
}

function asObject(value: JsonValue | undefined): JsonObject {
  return isObject(value) ? value : {};
}

function isObject(value: JsonValue | undefined): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
