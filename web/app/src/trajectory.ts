type JobState = 'queued' | 'running' | 'complete' | 'error' | 'cancelled';

interface FileOption {
  path: string;
  name: string;
  stem: string;
  bytes: number;
  mtimeMs: number;
}

interface VideoOption extends FileOption {
  camera: string;
  session: string;
  label: string;
}

interface VideoPair {
  id: string;
  session: string;
  left: VideoOption;
  right: VideoOption;
}

interface TrajectoryOptions {
  videos: VideoOption[];
  pairs: VideoPair[];
  calibrations: FileOption[];
  models: FileOption[];
  labelRoots: FileOption[];
  defaults: {
    pairId: string;
    leftVideo: string;
    rightVideo: string;
    calibration: string;
    leftModel: string;
    rightModel: string;
    labelRoot: string;
    confidence: number;
    classId: number;
    stride: number;
  };
}

interface TrajectoryConfig {
  sourceMode: 'video' | 'labels';
  labelRoot: string;
  pairId: string;
  leftVideo: string;
  rightVideo: string;
  calibration: string;
  leftModel: string;
  rightModel: string;
  confidence: number;
  classId: number;
  imgsz: number;
  frameStart: number;
  frameEnd: number;
  stride: number;
  maxFrames: number;
  select: 'longest' | 'all' | 'range';
  preprocessMode: 'raw' | 'outlier' | 'kalman';
  maxReprojectionErrorPx: number;
}

interface TrajectoryJob {
  id: string;
  state: JobState;
  progress: {
    stage: string;
    processed: number;
    total: number;
    matched: number;
    message: string;
  };
  outputDir: string;
  reportReady: boolean;
  lastLine: string;
}

interface TrajectoryDiagnostics {
  jobId: string;
  state: JobState;
  exitCode: number | null;
  outputDir: string;
  summary: {
    allFrames: number;
    filteredFrames: number;
    threshold: number;
    withinThresholdFrames: number;
    longestRun: number;
    requiredFitPoints: number;
  };
  topFrames: TrajectoryFrame[];
  keptFrames: TrajectoryFrame[];
  lastLines: string[];
  reason: string;
}

interface TrajectoryFrame {
  frameId: number;
  timestamp: number;
  left: PixelDetection;
  right: PixelDetection;
  point: Vec3;
  velocity: Vec3 & { speed: number | null };
  epipolarErrorPx: number;
  reprojectionErrorPx: number;
  confidence: number;
}

interface PixelDetection {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface Point2 {
  x: number;
  y: number;
}

interface TrajectoryFitPoint {
  segmentId: string;
  segmentLabel: string;
  timestamp: number;
  point: Vec3;
}

interface TrajectoryReport {
  summary: Record<string, unknown>;
  videos: {
    left: { path: string; width: number; height: number; fps: number; duration: number; frames: number };
    right: { path: string; width: number; height: number; fps: number; duration: number; frames: number };
  };
  inputs: Record<string, unknown>;
  all_frames: TrajectoryFrame[];
  frames: TrajectoryFrame[];
  fit: TrajectoryFitPoint[];
  fit_meta: Record<string, unknown>;
  outputs: Record<string, unknown>;
}

type SceneBounds = ReturnType<typeof sceneBounds>;

interface TrajectoryDerived {
  allObserved: Vec3[];
  observed: Vec3[];
  fit: Vec3[];
  bounce: Vec3 | null;
  bounds: SceneBounds;
  frameTimes: number[];
}

let options: TrajectoryOptions | null = null;
let loadingOptions = false;
let config: TrajectoryConfig | null = null;
let job: TrajectoryJob | null = null;
let report: TrajectoryReport | null = null;
let derived: TrajectoryDerived | null = null;
let diagnostics: TrajectoryDiagnostics | null = null;
let selectedIndex = 0;
let busy = false;
let errorMessage = '';
let pollTimer: number | null = null;
let syncingVideo = false;
let keyboardWired = false;
let draggingScrubber = false;
let pendingVideoSync = 0;
let plotYaw = -0.68;
let plotPitch = 0.45;
let plotZoom = 1;
let draggingPlot: { x: number; y: number } | null = null;
let plotLayers = {
  allObserved: true,
  selectedObserved: true,
  fit: true,
};

export function renderTrajectoryPanel(): string {
  if (!options) {
    return `
      <section class="trajectory-panel">
        <div class="trajectory-loading">${loadingOptions ? '加载本机视频和模型...' : '等待本机轨迹 API'}</div>
      </section>
    `;
  }

  const cfg = config ?? configFromDefaults(options);
  const progressPct = job?.progress.total
    ? Math.round((job.progress.processed / Math.max(job.progress.total, 1)) * 100)
    : 0;
  const selected = report?.frames[selectedIndex];

  return `
    <section class="trajectory-panel">
      <div class="trajectory-controls">
        <label>
          <span>数据来源</span>
          <select data-traj-field="sourceMode">
            ${option('video', '视频 YOLO', cfg.sourceMode)}
            ${option('labels', '现有 labels', cfg.sourceMode)}
          </select>
        </label>
        <label>
          <span>视频对</span>
          <select data-traj-field="pairId">
            ${options.pairs.map((pair) => option(pair.id, pair.session, cfg.pairId)).join('')}
          </select>
        </label>
        <label>
          <span>cam1</span>
          <select data-traj-field="leftVideo">
            ${videoOptions('cam1', cfg.leftVideo)}
          </select>
        </label>
        <label>
          <span>cam2</span>
          <select data-traj-field="rightVideo">
            ${videoOptions('cam2', cfg.rightVideo)}
          </select>
        </label>
        <label>
          <span>标定</span>
          <select data-traj-field="calibration">
            ${options.calibrations.map((item) => option(item.path, compactPath(item.path), cfg.calibration)).join('')}
          </select>
        </label>
        ${cfg.sourceMode === 'labels' ? `
          <label>
            <span>labels 根目录</span>
            <select data-traj-field="labelRoot">
              ${options.labelRoots.map((item) => option(item.path, compactPath(item.path), cfg.labelRoot)).join('')}
            </select>
          </label>
        ` : ''}
        ${cfg.sourceMode === 'video' ? `
          <label>
            <span>cam1 模型</span>
            <select data-traj-field="leftModel">
              ${options.models.map((item) => option(item.path, compactPath(item.path), cfg.leftModel)).join('')}
            </select>
          </label>
          <label>
            <span>cam2 模型</span>
            <select data-traj-field="rightModel">
              ${options.models.map((item) => option(item.path, compactPath(item.path), cfg.rightModel)).join('')}
            </select>
          </label>
          <label>
            <span>置信度</span>
            <input data-traj-field="confidence" type="number" min="0.01" max="0.99" step="0.01" value="${cfg.confidence}">
          </label>
        ` : `
          <div class="trajectory-source-note">
            <strong>labels 模式</strong>
            <span>直接读取 yolo/dataset/labels/cam1 和 cam2 中与当前视频 stem 匹配的标注点。</span>
          </div>
        `}
        <label>
          <span>类别</span>
          <input data-traj-field="classId" type="number" min="-1" max="1000" step="1" value="${cfg.classId}">
        </label>
        ${cfg.sourceMode === 'video' ? `
          <label>
            <span>步长</span>
            <input data-traj-field="stride" type="number" min="1" max="120" step="1" value="${cfg.stride}">
          </label>
        ` : ''}
        <label>
          <span>起始帧</span>
          <input data-traj-field="frameStart" type="number" min="0" step="1" value="${cfg.frameStart}">
        </label>
        <label>
          <span>结束帧</span>
          <input data-traj-field="frameEnd" type="number" min="0" step="1" value="${cfg.frameEnd}">
        </label>
        <label>
          <span>最多帧</span>
          <input data-traj-field="maxFrames" type="number" min="0" step="1" value="${cfg.maxFrames}">
        </label>
        ${cfg.sourceMode === 'video' ? `
          <label>
            <span>imgsz</span>
            <input data-traj-field="imgsz" type="number" min="0" step="32" value="${cfg.imgsz}">
          </label>
        ` : ''}
        <label>
          <span>片段</span>
          <select data-traj-field="select">
            ${option('longest', '最长连续轨迹', cfg.select)}
            ${option('all', '全部有效点', cfg.select)}
            ${option('range', '帧范围', cfg.select)}
          </select>
        </label>
        <label>
          <span>预处理</span>
          <select data-traj-field="preprocessMode">
            ${option('kalman', '卡尔曼 + 剔除跳点', cfg.preprocessMode)}
            ${option('outlier', '只剔除跳点', cfg.preprocessMode)}
            ${option('raw', '原始三角化点', cfg.preprocessMode)}
          </select>
        </label>
        <label>
          <span>重投影阈值</span>
          <input data-traj-field="maxReprojectionErrorPx" type="number" min="0" max="1000" step="1" value="${cfg.maxReprojectionErrorPx}">
        </label>
        <div class="trajectory-run-actions">
          <button class="primary-link" data-traj-run ${busy ? 'disabled' : ''}>运行识别</button>
          ${job && job.state === 'running' ? `<button class="secondary-link" data-traj-cancel ${busy ? 'disabled' : ''}>取消</button>` : ''}
        </div>
      </div>

      ${errorMessage ? `<div class="trajectory-error">${escapeHtml(errorMessage)}</div>` : ''}

      ${job ? `
        <section class="trajectory-progress">
          <div>
            <strong>${escapeHtml(job.state)}</strong>
            <span>${escapeHtml(job.progress.stage)} · ${job.progress.processed}/${job.progress.total || '-'} · matched ${job.progress.matched}</span>
          </div>
          <progress max="100" value="${progressPct}"></progress>
          <code>${escapeHtml(job.lastLine || job.progress.message)}</code>
        </section>
      ` : ''}

      ${report ? renderReport(selected) : renderNoReport()}
    </section>
  `;
}

export function wireTrajectoryPanel(root: HTMLElement, rerender: () => void): void {
  if (!options && !loadingOptions) void loadTrajectoryOptions(rerender);
  root.querySelectorAll<HTMLInputElement | HTMLSelectElement>('[data-traj-field]').forEach((field) => {
    field.addEventListener('change', () => {
      updateConfigField(field);
      rerender();
    });
  });
  root.querySelectorAll<HTMLInputElement>('[data-traj-layer]').forEach((field) => {
    field.addEventListener('change', () => {
      const key = field.dataset.trajLayer as keyof typeof plotLayers;
      plotLayers[key] = field.checked;
      drawTrajectoryView();
    });
  });

  root.querySelector<HTMLButtonElement>('[data-traj-run]')?.addEventListener('click', () => {
    void runTrajectoryJob(rerender);
  });
  root.querySelector<HTMLButtonElement>('[data-traj-cancel]')?.addEventListener('click', () => {
    void cancelTrajectoryJob(rerender);
  });

  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('pointerdown', () => {
    draggingScrubber = true;
  });
  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('input', (event) => {
    const value = Number((event.currentTarget as HTMLInputElement).value);
    selectFrame(value, false);
  });
  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('change', (event) => {
    const value = Number((event.currentTarget as HTMLInputElement).value);
    draggingScrubber = false;
    selectFrame(value, true);
  });
  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('pointerup', (event) => {
    const value = Number((event.currentTarget as HTMLInputElement).value);
    draggingScrubber = false;
    selectFrame(value, true);
  });
  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('pointercancel', () => {
    draggingScrubber = false;
  });
  root.querySelector<HTMLInputElement>('#trajectoryFrameRange')?.addEventListener('blur', () => {
    draggingScrubber = false;
  });
  root.querySelectorAll<HTMLVideoElement>('.trajectory-video').forEach((video) => {
    video.addEventListener('timeupdate', () => {
      if (syncingVideo || draggingScrubber || !report) return;
      const side = video.id.includes('-left-') ? 'left' : 'right';
      const next = nearestFrameIndex(video.currentTime, report.videos[side].fps);
      if (next !== selectedIndex) selectFrame(next, false);
    });
    video.addEventListener('loadedmetadata', drawTrajectoryView);
    video.addEventListener('resize', drawTrajectoryView);
  });
  wireTrajectoryKeyboard();
  wirePlotInteraction(root);
  requestAnimationFrame(drawTrajectoryView);
}

export function stopTrajectoryPolling(): void {
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  pollTimer = null;
}

async function loadTrajectoryOptions(rerender: () => void): Promise<void> {
  loadingOptions = true;
  errorMessage = '';
  rerender();
  try {
    const payload = await fetchJson<Partial<TrajectoryOptions>>('/api/trajectory/options');
    options = normalizeTrajectoryOptions(payload);
    config = configFromDefaults(options);
  } catch (error) {
    errorMessage = error instanceof Error ? error.message : String(error);
  } finally {
    loadingOptions = false;
    rerender();
  }
}

function normalizeTrajectoryOptions(payload: Partial<TrajectoryOptions>): TrajectoryOptions {
  const videos = payload.videos ?? [];
  const pairs = payload.pairs ?? [];
  const calibrations = payload.calibrations ?? [];
  const models = payload.models ?? [];
  const labelRoots = payload.labelRoots ?? [];
  const defaults = payload.defaults ?? {
    pairId: '',
    leftVideo: '',
    rightVideo: '',
    calibration: '',
    leftModel: '',
    rightModel: '',
    labelRoot: '',
    confidence: 0.25,
    classId: 0,
    stride: 1,
  };
  return {
    videos,
    pairs,
    calibrations,
    models,
    labelRoots,
    defaults: {
      pairId: defaults.pairId ?? pairs[0]?.id ?? '',
      leftVideo: defaults.leftVideo ?? pairs[0]?.left?.path ?? videos.find((item) => item.camera === 'cam1')?.path ?? '',
      rightVideo: defaults.rightVideo ?? pairs[0]?.right?.path ?? videos.find((item) => item.camera === 'cam2')?.path ?? '',
      calibration: defaults.calibration ?? calibrations[0]?.path ?? '',
      leftModel: defaults.leftModel ?? models[0]?.path ?? '',
      rightModel: defaults.rightModel ?? models[0]?.path ?? '',
      labelRoot: defaults.labelRoot ?? labelRoots[0]?.path ?? 'yolo/dataset/labels',
      confidence: defaults.confidence ?? 0.25,
      classId: defaults.classId ?? 0,
      stride: defaults.stride ?? 1,
    },
  };
}

function configFromDefaults(payload: TrajectoryOptions): TrajectoryConfig {
  return {
    sourceMode: 'video',
    labelRoot: payload.defaults.labelRoot,
    pairId: payload.defaults.pairId,
    leftVideo: payload.defaults.leftVideo,
    rightVideo: payload.defaults.rightVideo,
    calibration: payload.defaults.calibration,
    leftModel: payload.defaults.leftModel,
    rightModel: payload.defaults.rightModel,
    confidence: payload.defaults.confidence,
    classId: payload.defaults.classId,
    imgsz: 0,
    frameStart: 0,
    frameEnd: 0,
    stride: payload.defaults.stride,
    maxFrames: 0,
    select: 'longest',
    preprocessMode: 'kalman',
    maxReprojectionErrorPx: 20,
  };
}

function updateConfigField(field: HTMLInputElement | HTMLSelectElement): void {
  if (!config || !options) return;
  const key = field.dataset.trajField as keyof TrajectoryConfig;
  const raw = field.value;
  if (key === 'pairId') {
    const pair = options.pairs.find((item) => item.id === raw);
    config.pairId = raw;
    if (pair) {
      config.leftVideo = pair.left.path;
      config.rightVideo = pair.right.path;
    }
    return;
  }
  if (key === 'sourceMode') {
    config.sourceMode = raw === 'labels' ? 'labels' : 'video';
    return;
  }
  if (key === 'labelRoot') {
    config.labelRoot = raw;
    return;
  }
  if (['confidence', 'maxReprojectionErrorPx'].includes(key)) {
    (config[key] as number) = Number(raw);
    return;
  }
  if (['classId', 'imgsz', 'frameStart', 'frameEnd', 'stride', 'maxFrames'].includes(key)) {
    (config[key] as number) = Math.trunc(Number(raw) || 0);
    return;
  }
  (config[key] as string) = raw;
}

async function runTrajectoryJob(rerender: () => void): Promise<void> {
  if (!config) return;
  busy = true;
  errorMessage = '';
  report = null;
  derived = null;
  diagnostics = null;
  selectedIndex = 0;
  stopTrajectoryPolling();
  rerender();
  try {
    const payload = await fetchJson<{ job: TrajectoryJob }>('/api/trajectory/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    });
    job = payload.job;
    schedulePoll(rerender);
  } catch (error) {
    errorMessage = error instanceof Error ? error.message : String(error);
  } finally {
    busy = false;
    rerender();
  }
}

async function cancelTrajectoryJob(rerender: () => void): Promise<void> {
  if (!job) return;
  busy = true;
  try {
    const payload = await fetchJson<{ job: TrajectoryJob }>(`/api/trajectory/jobs/${encodeURIComponent(job.id)}/cancel`, {
      method: 'POST',
    });
    job = payload.job;
  } catch (error) {
    errorMessage = error instanceof Error ? error.message : String(error);
  } finally {
    busy = false;
    rerender();
  }
}

function schedulePoll(rerender: () => void): void {
  stopTrajectoryPolling();
  if (!job || !['queued', 'running'].includes(job.state)) return;
  pollTimer = window.setTimeout(() => void pollTrajectoryJob(rerender), 900);
}

async function pollTrajectoryJob(rerender: () => void): Promise<void> {
  if (!job) return;
  try {
    const payload = await fetchJson<{ job: TrajectoryJob }>(`/api/trajectory/jobs/${encodeURIComponent(job.id)}`);
    job = payload.job;
    if (job.reportReady && job.state === 'complete') await loadReport(job.id);
    if (job.state === 'error') await loadDiagnostics(job.id);
  } catch (error) {
    errorMessage = error instanceof Error ? error.message : String(error);
  } finally {
    rerender();
    schedulePoll(rerender);
  }
}

async function loadReport(jobId: string): Promise<void> {
  const payload = await fetchJson<{ report: TrajectoryReport }>(`/api/trajectory/reports/${encodeURIComponent(jobId)}`);
  report = payload.report;
  derived = deriveReport(report);
  diagnostics = null;
  selectedIndex = Math.min(selectedIndex, Math.max(0, report.frames.length - 1));
}

async function loadDiagnostics(jobId: string): Promise<void> {
  const payload = await fetchJson<{ diagnostics: TrajectoryDiagnostics }>(`/api/trajectory/jobs/${encodeURIComponent(jobId)}/diagnostics`);
  diagnostics = payload.diagnostics;
}

function deriveReport(nextReport: TrajectoryReport): TrajectoryDerived {
  const allObserved = (nextReport.all_frames?.length ? nextReport.all_frames : nextReport.frames).map((frame) => world(frame.point));
  const observed = nextReport.frames.map((frame) => world(frame.point));
  const fit = nextReport.fit.map((item) => world(item.point));
  const bounceRaw = nextReport.fit_meta.bounce_position_camera_m;
  const bounce = Array.isArray(bounceRaw) && bounceRaw.length >= 3
    ? world({ x: Number(bounceRaw[0]), y: Number(bounceRaw[1]), z: Number(bounceRaw[2]) })
    : null;
  return {
    allObserved,
    observed,
    fit,
    bounce,
    bounds: sceneBounds([...allObserved, ...observed, ...fit, ...(bounce ? [bounce] : [])]),
    frameTimes: nextReport.frames.map((frame) => frame.timestamp),
  };
}

function renderNoReport(): string {
  if (diagnostics) return renderDiagnostics();
  return `
    <section class="trajectory-empty">
      <strong>轨迹报告</strong>
      <span>选择本机 cam1/cam2 视频后运行识别。</span>
    </section>
  `;
}

function renderDiagnostics(): string {
  if (!diagnostics) return '';
  return `
    <section class="trajectory-diagnostics">
      <div class="trajectory-diagnostics-head">
        <strong>拟合失败诊断</strong>
        <code>${escapeHtml(diagnostics.outputDir)}</code>
      </div>
      <div class="trajectory-summary">
        <span>all ${diagnostics.summary.allFrames}</span>
        <span>fit ${diagnostics.summary.filteredFrames}</span>
        <span>under ${diagnostics.summary.withinThresholdFrames}/${diagnostics.summary.threshold}px</span>
        <span>run ${diagnostics.summary.longestRun}</span>
      </div>
      <p class="trajectory-diagnostics-reason">${escapeHtml(diagnostics.reason)}</p>
      <div class="trajectory-diagnostics-table">
        <table>
          <thead>
            <tr>
              <th>frame</th>
              <th>time</th>
              <th>reproj</th>
              <th>epi</th>
              <th>conf</th>
              <th>cam1</th>
              <th>cam2</th>
            </tr>
          </thead>
          <tbody>
            ${diagnostics.topFrames.map((frame) => `
              <tr>
                <td>${frame.frameId}</td>
                <td>${frame.timestamp.toFixed(3)}s</td>
                <td>${frame.reprojectionErrorPx.toFixed(2)}</td>
                <td>${frame.epipolarErrorPx.toFixed(2)}</td>
                <td>${frame.confidence.toFixed(3)}</td>
                <td>${frame.left.x.toFixed(1)}, ${frame.left.y.toFixed(1)}</td>
                <td>${frame.right.x.toFixed(1)}, ${frame.right.y.toFixed(1)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
      <details class="trajectory-log-details">
        <summary>最后日志</summary>
        <pre>${escapeHtml(diagnostics.lastLines.join('\n'))}</pre>
      </details>
    </section>
  `;
}

function renderReport(selected: TrajectoryFrame | undefined): string {
  if (!report || !selected) return renderNoReport();
  const maxIndex = Math.max(0, report.frames.length - 1);
  const allCount = Number(report.summary.valid_triangulated_frames ?? report.all_frames?.length ?? report.frames.length);
  const selectedCount = report.frames.length;
  return `
    <section class="trajectory-report">
      <div class="trajectory-summary">
        <span>all ${allCount}</span>
        <span>fit ${selectedCount}</span>
        <span>match ${Number(report.summary.match_rate ?? 0).toFixed(3)}</span>
        <span>g ${Number(report.summary.gravity_mps2 ?? 9.81).toFixed(2)}</span>
        <span>bounce ${report.summary.bounce_frame ?? '-'}</span>
        <code>${escapeHtml(String(report.outputs.dir ?? ''))}</code>
      </div>
      <div class="trajectory-layer-toggles">
        <label class="trajectory-toggle">
          <input type="checkbox" data-traj-layer="allObserved" ${plotLayers.allObserved ? 'checked' : ''}>
          <span class="trajectory-swatch trajectory-swatch-all"></span>
          <span>完整观测</span>
        </label>
        <label class="trajectory-toggle">
          <input type="checkbox" data-traj-layer="selectedObserved" ${plotLayers.selectedObserved ? 'checked' : ''}>
          <span class="trajectory-swatch trajectory-swatch-selected"></span>
          <span>拟合输入</span>
        </label>
        <label class="trajectory-toggle">
          <input type="checkbox" data-traj-layer="fit" ${plotLayers.fit ? 'checked' : ''}>
          <span class="trajectory-swatch trajectory-swatch-fit"></span>
          <span>拟合曲线</span>
        </label>
      </div>
      <div class="trajectory-view-grid">
        ${videoPane('left', report.videos.left.path)}
        ${videoPane('right', report.videos.right.path)}
        <div class="trajectory-plot">
          <canvas id="trajectory3dCanvas"></canvas>
        </div>
      </div>
      <div class="trajectory-scrubber">
        <input id="trajectoryFrameRange" type="range" min="0" max="${maxIndex}" step="1" value="${selectedIndex}">
      </div>
      <div class="trajectory-frame-title">
        <strong id="trajectoryFrameTitle">Frame ${selected.frameId}</strong>
        <span id="trajectoryTimeText">${selected.timestamp.toFixed(3)}s</span>
      </div>
      <div class="trajectory-frame-readout">
        <span>${selected.timestamp.toFixed(3)}s</span>
        <span>cam1 ${selected.left.x.toFixed(1)}, ${selected.left.y.toFixed(1)}</span>
        <span>cam2 ${selected.right.x.toFixed(1)}, ${selected.right.y.toFixed(1)}</span>
        <span>3D ${selected.point.x.toFixed(3)}, ${selected.point.y.toFixed(3)}, ${selected.point.z.toFixed(3)} m</span>
        <span>reproj ${selected.reprojectionErrorPx.toFixed(2)} px</span>
      </div>
    </section>
  `;
}

function videoPane(side: 'left' | 'right', videoPath: string): string {
  return `
    <div class="trajectory-video-pane">
      <video id="trajectory-${side}-video" class="trajectory-video" muted playsinline preload="metadata" src="/api/trajectory/video?path=${encodeURIComponent(videoPath)}"></video>
      <canvas id="trajectory-${side}-overlay" class="trajectory-overlay"></canvas>
      <span>${side === 'left' ? 'cam1' : 'cam2'}</span>
    </div>
  `;
}

function selectFrame(index: number, sync: boolean): void {
  if (!report) return;
  selectedIndex = Math.max(0, Math.min(report.frames.length - 1, index));
  const range = document.querySelector<HTMLInputElement>('#trajectoryFrameRange');
  if (range) range.value = String(selectedIndex);
  const frame = report.frames[selectedIndex];
  if (sync) syncVideos(frame);
  updateFrameReadout(frame);
  drawTrajectoryView();
}

function syncVideos(frame: TrajectoryFrame): void {
  if (!report) return;
  if (pendingVideoSync) window.clearTimeout(pendingVideoSync);
  syncingVideo = true;
  for (const video of document.querySelectorAll<HTMLVideoElement>('.trajectory-video')) {
    video.pause();
    const side = video.id.includes('-left-') ? 'left' : 'right';
    const fps = report.videos[side].fps;
    const targetTime = frameDisplayTime(frame.frameId, fps);
    if (Number.isFinite(video.duration)) video.currentTime = Math.max(0, Math.min(targetTime, video.duration));
  }
  pendingVideoSync = window.setTimeout(() => {
    syncingVideo = false;
    pendingVideoSync = 0;
  }, 220);
}

function nearestFrameIndex(time: number, fps: number): number {
  if (!report?.frames.length) return 0;
  const times = report.frames.map((frame) => frameDisplayTime(frame.frameId, fps));
  let low = 0;
  let high = times.length - 1;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (times[mid] < time) low = mid + 1;
    else high = mid;
  }
  const previous = Math.max(0, low - 1);
  return Math.abs(times[previous] - time) <= Math.abs(times[low] - time) ? previous : low;
}

function frameDisplayTime(frameId: number, fps: number): number {
  const safeFps = Number.isFinite(fps) && fps > 0 ? fps : 30;
  return (frameId + 0.5) / safeFps;
}

function updateFrameReadout(frame: TrajectoryFrame): void {
  const title = document.querySelector<HTMLElement>('#trajectoryFrameTitle');
  const time = document.querySelector<HTMLElement>('#trajectoryTimeText');
  if (title) title.textContent = `Frame ${frame.frameId}`;
  if (time) time.textContent = `${frame.timestamp.toFixed(3)}s`;
  const readout = document.querySelector<HTMLElement>('.trajectory-frame-readout');
  if (!readout) return;
  readout.innerHTML = `
    <span>${frame.timestamp.toFixed(3)}s</span>
    <span>cam1 ${frame.left.x.toFixed(1)}, ${frame.left.y.toFixed(1)}</span>
    <span>cam2 ${frame.right.x.toFixed(1)}, ${frame.right.y.toFixed(1)}</span>
    <span>3D ${frame.point.x.toFixed(3)}, ${frame.point.y.toFixed(3)}, ${frame.point.z.toFixed(3)} m</span>
    <span>reproj ${frame.reprojectionErrorPx.toFixed(2)} px</span>
  `;
}

function drawTrajectoryView(): void {
  if (!report?.frames.length) return;
  const frame = report.frames[selectedIndex] ?? report.frames[0];
  drawOverlay('left', frame.left, report.videos.left.width, report.videos.left.height);
  drawOverlay('right', frame.right, report.videos.right.width, report.videos.right.height);
  drawPlot(frame);
}

function drawOverlay(side: 'left' | 'right', detection: PixelDetection, sourceWidth: number, sourceHeight: number): void {
  const canvas = document.querySelector<HTMLCanvasElement>(`#trajectory-${side}-overlay`);
  const video = document.querySelector<HTMLVideoElement>(`#trajectory-${side}-video`);
  if (!canvas || !video) return;
  const rect = video.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  resizeCanvas(canvas, rect.width, rect.height, dpr);
  canvas.style.width = `${rect.width}px`;
  canvas.style.height = `${rect.height}px`;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);
  const scale = Math.min(rect.width / Math.max(sourceWidth, 1), rect.height / Math.max(sourceHeight, 1));
  const drawWidth = sourceWidth * scale;
  const drawHeight = sourceHeight * scale;
  const ox = (rect.width - drawWidth) * 0.5;
  const oy = (rect.height - drawHeight) * 0.5;
  const x = ox + detection.x * scale;
  const y = oy + detection.y * scale;
  const w = detection.w * scale;
  const h = detection.h * scale;
  ctx.strokeStyle = '#f59e0b';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(x, y, Math.max(6, Math.min(24, Math.max(w, h) * 0.55)), 0, Math.PI * 2);
  ctx.stroke();
}

function drawPlot(selected: TrajectoryFrame): void {
  const canvas = document.querySelector<HTMLCanvasElement>('#trajectory3dCanvas');
  const plot = derived ?? (report ? deriveReport(report) : null);
  if (!canvas || !report || !plot) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  resizeCanvas(canvas, rect.width, rect.height, dpr);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);

  const future = futureFromSelected();
  const bounds = plot.bounds;
  const project = (point: Vec3) => projectWorld(point, bounds, rect.width, rect.height);

  ctx.fillStyle = '#dbe7d1';
  ctx.fillRect(0, 0, rect.width, rect.height);
  drawPlotGrid(ctx, bounds, project);
  if (plotLayers.fit) drawPolyline(ctx, plot.fit, project, '#047857', 4, []);
  drawPolyline(ctx, future, project, '#0e7490', 3, [9, 7]);
  if (plotLayers.allObserved) {
    for (const point of plot.allObserved) drawPoint(ctx, project(point), 'rgba(20, 83, 45, 0.42)', 4);
  }
  if (plotLayers.selectedObserved) {
    for (const point of plot.observed) drawPoint(ctx, project(point), '#16a34a', 5);
  }
  drawPoint(ctx, project(world(selected.point)), '#f59e0b', 9);
  if (plot.bounce) drawDiamond(ctx, project(plot.bounce), '#b91c1c');
  ctx.fillStyle = '#1c2a1f';
  ctx.font = '12px ui-sans-serif, system-ui';
  ctx.fillText('3D trajectory', 14, 22);
}

function wireTrajectoryKeyboard(): void {
  if (keyboardWired) return;
  keyboardWired = true;
  window.addEventListener('keydown', (event) => {
    if (!report?.frames.length || !document.querySelector('#trajectoryFrameRange')) return;
    const target = event.target as HTMLElement | null;
    const control = target?.closest('input, select, textarea, button') as HTMLElement | null;
    if (control && control.id !== 'trajectoryFrameRange') return;
    if (event.key === 'ArrowLeft') {
      event.preventDefault();
      selectFrame(selectedIndex - 1, true);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      selectFrame(selectedIndex + 1, true);
    }
  });
}

function resizeCanvas(canvas: HTMLCanvasElement, cssWidth: number, cssHeight: number, dpr: number): void {
  const width = Math.max(1, Math.floor(cssWidth * dpr));
  const height = Math.max(1, Math.floor(cssHeight * dpr));
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
}

function wirePlotInteraction(root: HTMLElement): void {
  const canvas = root.querySelector<HTMLCanvasElement>('#trajectory3dCanvas');
  if (!canvas || canvas.dataset.plotWired === '1') return;
  canvas.dataset.plotWired = '1';
  canvas.addEventListener('pointerdown', (event) => {
    draggingPlot = { x: event.clientX, y: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!draggingPlot) return;
    const dx = event.clientX - draggingPlot.x;
    const dy = event.clientY - draggingPlot.y;
    draggingPlot = { x: event.clientX, y: event.clientY };
    plotYaw += dx * 0.008;
    plotPitch = Math.max(-1.1, Math.min(1.1, plotPitch + dy * 0.006));
    drawTrajectoryView();
  });
  canvas.addEventListener('pointerup', (event) => {
    draggingPlot = null;
    canvas.releasePointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointercancel', () => {
    draggingPlot = null;
  });
  canvas.addEventListener('wheel', (event) => {
    event.preventDefault();
    plotZoom = Math.max(0.55, Math.min(2.6, plotZoom * (event.deltaY > 0 ? 0.9 : 1.1)));
    drawTrajectoryView();
  }, { passive: false });
}

function futureFromSelected(): Vec3[] {
  if (!report || selectedIndex < 3) return [];
  const windowStart = Math.max(0, selectedIndex - 35);
  const history = report.frames.slice(windowStart, selectedIndex + 1);
  const anchor = history[history.length - 1];
  const gravityRaw = report.fit_meta.gravity_display_mps2;
  const gravity = Array.isArray(gravityRaw) && gravityRaw.length >= 3
    ? { x: Number(gravityRaw[0]), y: Number(gravityRaw[1]), z: Number(gravityRaw[2]) }
    : { x: 0, y: 0, z: -9.81 };
  const anchorWorld = world(anchor.point);
  const times = history.map((frame) => frame.timestamp - anchor.timestamp);
  const points = history.map((frame) => world(frame.point));
  const fitX = fitFixedGravity(times, points.map((point) => point.x), gravity.x);
  const fitY = fitFixedGravity(times, points.map((point) => point.y), gravity.y);
  const fitZ = fitFixedGravity(times, points.map((point) => point.z), gravity.z);
  if (!fitX || !fitY || !fitZ) return [];
  const output: Vec3[] = [];
  for (let i = 0; i <= 70; i += 1) {
    const t = i / 70;
    output.push({
      x: anchorWorld.x + fitX.slope * t + 0.5 * gravity.x * t * t,
      y: anchorWorld.y + fitY.slope * t + 0.5 * gravity.y * t * t,
      z: anchorWorld.z + fitZ.slope * t + 0.5 * gravity.z * t * t,
    });
  }
  return output;
}

function fitFixedGravity(t: number[], y: number[], accel: number): { slope: number } | null {
  const adjusted = y.map((value, index) => value - 0.5 * accel * t[index] * t[index]);
  const n = t.length;
  let st = 0;
  let sy = 0;
  let stt = 0;
  let sty = 0;
  for (let i = 0; i < n; i += 1) {
    st += t[i];
    sy += adjusted[i];
    stt += t[i] * t[i];
    sty += t[i] * adjusted[i];
  }
  const denom = n * stt - st * st;
  if (Math.abs(denom) < 1e-9) return null;
  return { slope: (n * sty - st * sy) / denom };
}

function world(point: Vec3): Vec3 {
  return { x: point.x, y: point.z, z: -point.y };
}

function sceneBounds(points: Vec3[]) {
  const min = { x: Infinity, y: Infinity, z: Infinity };
  const max = { x: -Infinity, y: -Infinity, z: -Infinity };
  for (const point of points.length ? points : [{ x: 0, y: 0, z: 0 }]) {
    min.x = Math.min(min.x, point.x);
    min.y = Math.min(min.y, point.y);
    min.z = Math.min(min.z, point.z);
    max.x = Math.max(max.x, point.x);
    max.y = Math.max(max.y, point.y);
    max.z = Math.max(max.z, point.z);
  }
  const center = { x: (min.x + max.x) * 0.5, y: (min.y + max.y) * 0.5, z: (min.z + max.z) * 0.5 };
  return { min, max, center };
}

function projectWorld(point: Vec3, bounds: ReturnType<typeof sceneBounds>, width: number, height: number): Point2 {
  const yaw = plotYaw;
  const pitch = plotPitch;
  const x = point.x - bounds.center.x;
  const y = point.y - bounds.center.y;
  const z = point.z - bounds.center.z;
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const x1 = cy * x + sy * y;
  const y1 = -sy * x + cy * y;
  const z1 = cp * z - sp * y1;
  const span = Math.max(bounds.max.x - bounds.min.x, bounds.max.y - bounds.min.y, bounds.max.z - bounds.min.z, 1);
  const scale = Math.min(width, height) * 0.72 * plotZoom / span;
  return { x: width * 0.5 + x1 * scale, y: height * 0.56 - z1 * scale };
}

function drawPlotGrid(ctx: CanvasRenderingContext2D, bounds: ReturnType<typeof sceneBounds>, project: (point: Vec3) => Point2): void {
  ctx.strokeStyle = 'rgba(69, 86, 65, .24)';
  ctx.lineWidth = 1;
  const z = bounds.min.z - 0.02;
  for (let i = 0; i <= 5; i += 1) {
    const x = bounds.min.x + (bounds.max.x - bounds.min.x) * i / 5;
    line(ctx, project({ x, y: bounds.min.y, z }), project({ x, y: bounds.max.y, z }));
    const y = bounds.min.y + (bounds.max.y - bounds.min.y) * i / 5;
    line(ctx, project({ x: bounds.min.x, y, z }), project({ x: bounds.max.x, y, z }));
  }
}

function drawPolyline(
  ctx: CanvasRenderingContext2D,
  points: Vec3[],
  project: (point: Vec3) => Point2,
  color: string,
  width: number,
  dash: number[],
): void {
  if (points.length < 2) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.setLineDash(dash);
  ctx.beginPath();
  points.forEach((point, index) => {
    const projected = project(point);
    if (index === 0) ctx.moveTo(projected.x, projected.y);
    else ctx.lineTo(projected.x, projected.y);
  });
  ctx.stroke();
  ctx.restore();
}

function drawPoint(ctx: CanvasRenderingContext2D, point: Point2, color: string, radius: number): void {
  ctx.beginPath();
  ctx.arc(point.x, point.y, radius, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = '#fbfcf8';
  ctx.stroke();
}

function drawDiamond(ctx: CanvasRenderingContext2D, point: Point2, color: string): void {
  ctx.save();
  ctx.translate(point.x, point.y);
  ctx.rotate(Math.PI / 4);
  ctx.fillStyle = color;
  ctx.fillRect(-8, -8, 16, 16);
  ctx.strokeStyle = '#fbfcf8';
  ctx.lineWidth = 2;
  ctx.strokeRect(-8, -8, 16, 16);
  ctx.restore();
}

function line(ctx: CanvasRenderingContext2D, a: Point2, b: Point2): void {
  ctx.beginPath();
  ctx.moveTo(a.x, a.y);
  ctx.lineTo(b.x, b.y);
  ctx.stroke();
}

function videoOptions(camera: string, selected: string): string {
  if (!options) return '';
  return options.videos
    .filter((item) => !camera || item.camera === camera)
    .map((item) => option(item.path, compactPath(item.path), selected))
    .join('');
}

function option(value: string, label: string, selected: string): string {
  return `<option value="${escapeHtml(value)}" ${value === selected ? 'selected' : ''}>${escapeHtml(label)}</option>`;
}

function compactPath(value: string): string {
  const parts = value.split('/');
  if (parts.length <= 3) return value;
  return `${parts.slice(0, 2).join('/')}/.../${parts.slice(-2).join('/')}`;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.message || response.statusText);
  return data as T;
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}
