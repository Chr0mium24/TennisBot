export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };
export type JsonObject = { [key: string]: JsonValue };

export type LoadedDocument = {
  name: string;
  kind: DocumentKind;
  payload: JsonObject;
};

export type DocumentKind =
  | "experiment"
  | "package"
  | "verification"
  | "capture"
  | "observations"
  | "calibration"
  | "unknown";

export type CaptureFramePreview = {
  viewId: string;
  cameraId: string;
  role: string;
  path: string;
  src: string;
};

export function classifyArtifact(payload: JsonObject): DocumentKind {
  if (typeof payload.experiment_id === "string" && isObject(payload.metrics)) return "experiment";
  if (typeof payload.package_id === "string" && Array.isArray(payload.files)) return "package";
  if (typeof payload.accepted === "boolean" && Array.isArray(payload.missing_files)) return "verification";
  if (typeof payload.session_root === "string" && typeof payload.frame_count === "number") return "capture";
  if (typeof payload.observation_id === "string" && Array.isArray(payload.views)) return "observations";
  if (typeof payload.result_id === "string" && typeof payload.topology === "string") return "calibration";
  return "unknown";
}

export function summaryFacts(doc: LoadedDocument): Array<[string, string]> {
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

export function methodRows(payload: JsonObject): JsonObject[] {
  const metrics = asObject(payload.metrics);
  const rows = metrics.method_rows;
  return Array.isArray(rows) ? rows.filter(isObject) : [];
}

export function captureFramePreviews(payload: JsonObject): CaptureFramePreview[] {
  const frames = Array.isArray(payload.frames) ? payload.frames.filter(isObject) : [];
  return frames
    .map((frame) => {
      const path = firstPath(frame);
      if (!path) return null;
      return {
        viewId: stringValue(frame.view_id),
        cameraId: stringValue(frame.camera_id),
        role: stringValue(frame.frame_role),
        path,
        src: artifactPathToUrl(path),
      };
    })
    .filter((preview): preview is CaptureFramePreview => preview !== null);
}

export function artifactPathToUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://") || path.startsWith("data:") || path.startsWith("/")) {
    return path;
  }
  if (path.startsWith("./")) {
    return path.slice(1);
  }
  return `/${path}`;
}

export function asObject(value: JsonValue | undefined): JsonObject {
  return isObject(value) ? value : {};
}

export function isObject(value: JsonValue | undefined): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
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

function stringValue(value: JsonValue | undefined): string {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "object") return Array.isArray(value) ? `${value.length} items` : "object";
  return String(value);
}

function firstPath(frame: JsonObject): string {
  const paths = frame.paths;
  if (Array.isArray(paths) && paths.length > 0) return String(paths[0]);
  const framePaths = frame.frame_paths;
  if (Array.isArray(framePaths) && framePaths.length > 0) return String(framePaths[0]);
  return "";
}
