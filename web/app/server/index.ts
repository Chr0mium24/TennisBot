import { spawn, type ChildProcess } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { createReadStream, existsSync, readdirSync, statSync } from 'node:fs';
import { mkdir, readFile, readdir } from 'node:fs/promises';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import net from 'node:net';
import path from 'node:path';
import process from 'node:process';
import { Readable } from 'node:stream';
import { fileURLToPath } from 'node:url';

type ServiceState = 'stopped' | 'starting' | 'running' | 'external' | 'exited' | 'error';

interface ServiceDef {
  id: string;
  title: string;
  routeId: string;
  command: string;
  args: string[];
  cwd: string;
  url?: string;
  tcpPort?: number;
  description: string;
  cleanEnv?: boolean;
}

interface ManagedProcess {
  child: ChildProcess | null;
  startedAt: number | null;
  state: ServiceState;
  exitCode: number | null;
  signal: NodeJS.Signals | null;
  lines: string[];
  partial: string;
}

type TrajectoryJobState = 'queued' | 'running' | 'complete' | 'error' | 'cancelled';

interface TrajectoryJob {
  id: string;
  state: TrajectoryJobState;
  child: ChildProcess | null;
  startedAt: number;
  finishedAt: number | null;
  exitCode: number | null;
  signal: NodeJS.Signals | null;
  progress: TrajectoryProgress;
  lines: string[];
  outputDir: string;
  reportPath: string;
  request: TrajectoryJobRequest;
}

interface TrajectoryProgress {
  stage: string;
  processed: number;
  total: number;
  matched: number;
  message: string;
}

interface TrajectoryJobRequest {
  sourceMode?: 'video' | 'labels';
  labelRoot?: string;
  leftVideo?: string;
  rightVideo?: string;
  calibration?: string;
  leftModel?: string;
  rightModel?: string;
    confidence?: number;
  classId?: number;
  imgsz?: number;
  device?: string;
  frameStart?: number;
  frameEnd?: number;
  stride?: number;
  maxFrames?: number;
  select?: 'longest' | 'all' | 'range';
  preprocessMode?: 'raw' | 'outlier' | 'kalman';
  maxReprojectionErrorPx?: number;
}

interface DiagnosticFrame {
  frameId: number;
  timestamp: number;
  left: { x: number; y: number; w: number; h: number };
  right: { x: number; y: number; w: number; h: number };
  point: { x: number; y: number; z: number };
  epipolarErrorPx: number;
  reprojectionErrorPx: number;
  confidence: number;
}

const MAX_LINES = 800;
const STOP_TIMEOUT_MS = 2500;
const FORCE_STOP_TIMEOUT_MS = 6500;
const APP_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const REPO_ROOT = path.resolve(APP_ROOT, '../..');
const TENNISWEB_ROOT = path.join(REPO_ROOT, 'web', 'tennisweb');
const STATIC_DIR = path.join(APP_ROOT, 'dist');
const TRAJECTORY_RUNS_ROOT = path.join(REPO_ROOT, 'runs', 'trajectory_reports');
const BUN_BIN = process.execPath;
const DEV_PORT = 5175;
const STATIC_PORT = 5174;
const SERVE_STATIC = process.argv.includes('--static');
const PORT = Number(process.env.TENNISBOT_WORKBENCH_PORT ?? (SERVE_STATIC ? STATIC_PORT : DEV_PORT));
const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.mkv', '.avi', '.webm']);
const MODEL_EXTENSIONS = new Set(['.pt', '.onnx', '.engine']);
const PREPROCESS_MODES = ['raw', 'outlier', 'kalman'] as const;

const services: ServiceDef[] = [
  {
    id: 'sim-web',
    title: '仿真 Web',
    routeId: 'sim-tennisweb',
    command: BUN_BIN,
    args: ['run', 'dev', '--', '--host', '127.0.0.1', '--port', '5173'],
    cwd: TENNISWEB_ROOT,
    url: 'http://127.0.0.1:5173/',
    description: 'React/Three 仿真前端',
  },
  {
    id: 'sim-gazebo',
    title: 'Gazebo',
    routeId: 'sim-tennisweb',
    command: 'bash',
    args: ['-lc', 'source scripts/set_ros_env.bash && ros2 launch omni3_sim_bringup gazebo_sim.launch.py start_control_stack:=true'],
    cwd: TENNISWEB_ROOT,
    description: 'ROS2/Gazebo 仿真和控制栈',
    cleanEnv: true,
  },
  {
    id: 'sim-rosbridge',
    title: 'ROSBridge',
    routeId: 'sim-tennisweb',
    command: 'bash',
    args: ['-lc', 'source scripts/set_ros_env.bash && ros2 launch rosbridge_server rosbridge_websocket_launch.xml'],
    cwd: TENNISWEB_ROOT,
    tcpPort: 9090,
    description: '浏览器到 ROS2 的 websocket bridge',
    cleanEnv: true,
  },
  {
    id: 'yolo-annotator',
    title: 'YOLO 标注器',
    routeId: 'yolo-annotator',
    command: 'uv',
    args: ['run', 'python', 'yolo/scripts/serve_annotator.py', '--host', '127.0.0.1', '--port', '8765'],
    cwd: REPO_ROOT,
    url: 'http://127.0.0.1:8765/',
    description: '读取 yolo/dataset/images，写入 labels 和 excluded_images.txt',
  },
  {
    id: 'calibration-review',
    title: '标定复核',
    routeId: 'calibration-review',
    command: 'uv',
    args: [
      'run',
      'python',
      'scripts/calibration/review_charuco_pairs.py',
      '--pairs-dir',
      process.env.TENNISBOT_CALIBRATION_REVIEW_PAIRS ?? 'data/calibration/board_charuco_pairs',
      '--host',
      '127.0.0.1',
      '--port',
      '8766',
      '--no-browser',
    ],
    cwd: REPO_ROOT,
    url: 'http://127.0.0.1:8766/',
    description: 'Charuco 左右帧对筛选和接受/拒绝',
  },
];

const processes = new Map<string, ManagedProcess>(
  services.map((service) => [service.id, {
    child: null,
    startedAt: null,
    state: 'stopped',
    exitCode: null,
    signal: null,
    lines: [],
    partial: '',
  }]),
);

const trajectoryJobs = new Map<string, TrajectoryJob>();

const routes = new Map<string, string[]>([
  ['sim-tennisweb', ['sim-web', 'sim-gazebo', 'sim-rosbridge']],
  ['yolo-annotator', ['yolo-annotator']],
  ['calibration-review', ['calibration-review']],
  ['trajectory-viewer', []],
]);

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', `http://${req.headers.host ?? `127.0.0.1:${PORT}`}`);
  const response = url.pathname.startsWith('/api/')
    ? await handleApi(url, req)
    : SERVE_STATIC
      ? await serveStatic(url.pathname)
      : json({ ok: false, message: 'Workbench API is running. Use Vite dev server for the UI.' }, 404);
  await writeNodeResponse(res, response);
});

server.listen(PORT, '127.0.0.1', () => {
  appendSystemLine(`workbench api listening on http://127.0.0.1:${PORT}`);
});
process.on('SIGINT', () => void shutdown(0));
process.on('SIGTERM', () => void shutdown(0));

async function handleApi(url: URL, req: IncomingMessage): Promise<Response> {
  try {
    if (url.pathname === '/api/status') {
      return json({ routes: await routeStatuses(), services: await serviceStatuses() });
    }

    if (url.pathname === '/api/trajectory/options') {
      return json({ ok: true, ...(await trajectoryOptions()) });
    }

    if (url.pathname === '/api/trajectory/jobs' && req.method === 'POST') {
      const body = await readJsonBody<TrajectoryJobRequest>(req);
      return json({ ok: true, job: await startTrajectoryJob(body) });
    }

    const trajectoryJobAction = url.pathname.match(/^\/api\/trajectory\/jobs\/([^/]+)(?:\/(cancel|logs))?$/);
    if (trajectoryJobAction) {
      const [, id, action] = trajectoryJobAction;
      if (action === 'cancel') return json({ ok: true, job: cancelTrajectoryJob(id) });
      if (action === 'logs') return json(trajectoryJobLogs(id));
      return json({ ok: true, job: trajectoryJobPayload(requireTrajectoryJob(id)) });
    }

    const trajectoryDiagnostics = url.pathname.match(/^\/api\/trajectory\/jobs\/([^/]+)\/diagnostics$/);
    if (trajectoryDiagnostics) {
      const [, id] = trajectoryDiagnostics;
      return json({ ok: true, diagnostics: await readTrajectoryDiagnostics(id) });
    }

    const trajectoryReport = url.pathname.match(/^\/api\/trajectory\/reports\/([^/]+)$/);
    if (trajectoryReport) {
      const [, id] = trajectoryReport;
      return json({ ok: true, report: await readTrajectoryReport(id) });
    }

    if (url.pathname === '/api/trajectory/video') {
      return serveTrajectoryVideo(url, req);
    }

    const serviceAction = url.pathname.match(/^\/api\/services\/([^/]+)\/(start|stop|restart|logs)$/);
    if (serviceAction) {
      const [, id, action] = serviceAction;
      if (action === 'logs') return json(logPayload(id));
      return json(await runServiceAction(id, action as 'start' | 'stop' | 'restart'));
    }

    const routeAction = url.pathname.match(/^\/api\/routes\/([^/]+)\/(start|stop|restart)$/);
    if (routeAction) {
      const [, id, action] = routeAction;
      return json(await runRouteAction(id, action as 'start' | 'stop' | 'restart'));
    }

    return json({ ok: false, message: 'not found' }, 404);
  } catch (error) {
    return json({ ok: false, message: error instanceof Error ? error.message : String(error) }, 500);
  }
}

async function trajectoryOptions() {
  const [videos, calibrations, models] = await Promise.all([
    listVideos(),
    listFiles(path.join(REPO_ROOT, 'data', 'calibration'), new Set(['.json'])),
    listModelFiles(),
  ]);
  const pairs = videoPairs(videos);
  const defaultPair = preferredVideoPair(pairs, 'session_20260515_094552');
  const labelRoots = await listLabelRoots();
  const defaultLabelRoot = preferredLabelRoot(labelRoots, defaultPair?.session ?? '');
  return {
    videos,
    pairs,
    calibrations,
    models,
    labelRoots,
    defaults: {
      pairId: defaultPair?.id ?? '',
      leftVideo: defaultPair?.left?.path ?? videos.find((item) => item.camera === 'cam1')?.path ?? '',
      rightVideo: defaultPair?.right?.path ?? videos.find((item) => item.camera === 'cam2')?.path ?? '',
      calibration: calibrations.find((item) => item.path.includes('current_stereo'))?.path ?? calibrations[0]?.path ?? '',
      leftModel: preferredModel(models, 'cam1'),
      rightModel: preferredModel(models, 'cam2'),
      labelRoot: defaultLabelRoot?.path ?? '',
      confidence: 0.25,
      classId: 0,
      stride: 1,
    },
  };
}

async function listVideos() {
  const root = path.join(REPO_ROOT, 'data', 'raw', 'stereo_sessions');
  const files = await listFiles(root, VIDEO_EXTENSIONS);
  return files
    .map((file) => ({
      ...file,
      camera: cameraFromStem(file.stem),
      session: sessionFromStem(file.stem),
      label: `${sessionFromStem(file.stem)} ${cameraFromStem(file.stem)}`.trim(),
    }))
    .sort((a, b) => b.path.localeCompare(a.path));
}

async function listModelFiles() {
  const candidates = [
    ...(await listFiles(path.join(REPO_ROOT, 'yolo', 'models'), MODEL_EXTENSIONS)),
    ...(await listFiles(path.join(REPO_ROOT, 'yolo', 'runs', 'training'), MODEL_EXTENSIONS)),
  ];
  const unique = new Map(candidates.map((item) => [item.path, item]));
  return Array.from(unique.values()).sort((a, b) => a.path.localeCompare(b.path));
}

async function listLabelRoots() {
  const roots = await listFiles(path.join(REPO_ROOT, 'yolo'), new Set(['.txt']));
  const labels = new Map<string, { path: string; name: string; stem: string; bytes: number; mtimeMs: number }>();
  for (const item of roots) {
    const match = item.path.match(/^(yolo\/.+\/labels)\/cam[12]\/.+\.txt$/);
    if (!match) continue;
    const rootPath = match[1];
    if (!labels.has(rootPath)) {
      labels.set(rootPath, {
        path: rootPath,
        name: path.basename(rootPath),
        stem: path.basename(rootPath),
        bytes: 0,
        mtimeMs: item.mtimeMs,
      });
    }
  }
  return Array.from(labels.values()).sort((a, b) => a.path.localeCompare(b.path));
}

async function listFiles(root: string, extensions: Set<string>) {
  if (!existsSync(root)) return [];
  const output: Array<{
    path: string;
    name: string;
    stem: string;
    bytes: number;
    mtimeMs: number;
  }> = [];

  async function visit(dir: string) {
    const entries = await readdir(dir, { withFileTypes: true });
    for (const entry of entries) {
      const absolute = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        await visit(absolute);
        continue;
      }
      if (!entry.isFile() || !extensions.has(path.extname(entry.name).toLowerCase())) continue;
      const stats = statSync(absolute);
      output.push({
        path: path.relative(REPO_ROOT, absolute).split(path.sep).join('/'),
        name: entry.name,
        stem: path.basename(entry.name, path.extname(entry.name)),
        bytes: stats.size,
        mtimeMs: stats.mtimeMs,
      });
    }
  }

  await visit(root);
  return output;
}

function videoPairs(videos: Awaited<ReturnType<typeof listVideos>>) {
  const groups = new Map<string, { id: string; session: string; left: (typeof videos)[number] | null; right: (typeof videos)[number] | null }>();
  for (const video of videos) {
    const session = video.session;
    if (!session) continue;
    const group = groups.get(session) ?? { id: session, session, left: null, right: null };
    if (video.camera === 'cam1') group.left = video;
    if (video.camera === 'cam2') group.right = video;
    groups.set(session, group);
  }
  return Array.from(groups.values())
    .filter((group) => group.left && group.right)
    .sort((a, b) => b.session.localeCompare(a.session));
}

function preferredVideoPair(
  pairs: ReturnType<typeof videoPairs>,
  preferredSession: string,
) {
  return pairs.find((pair) => pair.session === preferredSession) ?? pairs[0] ?? null;
}

function preferredLabelRoot(
  labelRoots: Awaited<ReturnType<typeof listLabelRoots>>,
  session: string,
) {
  if (session) {
    const prefixCam1 = `${session}_cam1_frame_`;
    const prefixCam2 = `${session}_cam2_frame_`;
    const match = labelRoots.find((root) => {
      const cam1 = path.join(REPO_ROOT, root.path, 'cam1');
      const cam2 = path.join(REPO_ROOT, root.path, 'cam2');
      return existsSync(cam1) && existsSync(cam2)
        && directoryContainsPrefix(cam1, prefixCam1)
        && directoryContainsPrefix(cam2, prefixCam2);
    });
    if (match) return match;
  }
  return labelRoots[0] ?? null;
}

function directoryContainsPrefix(dir: string, prefix: string) {
  try {
    return statSync(dir).isDirectory() && readdirSync(dir).some((name) => name.startsWith(prefix));
  } catch {
    return false;
  }
}

function cameraFromStem(stem: string) {
  if (/_cam1(?:$|_)/.test(stem) || stem === 'left') return 'cam1';
  if (/_cam2(?:$|_)/.test(stem) || stem === 'right') return 'cam2';
  return '';
}

function sessionFromStem(stem: string) {
  if (stem === 'left' || stem === 'right') return 'board_test_001';
  return stem.replace(/_cam[12].*$/, '');
}

function preferredModel(
  models: Awaited<ReturnType<typeof listModelFiles>>,
  camera: 'cam1' | 'cam2',
) {
  return (
    models.find((model) => model.path.includes(`_${camera}/weights/best.pt`))?.path
    ?? models.find((model) => model.path.includes(`${camera}`) && model.path.endsWith('/best.pt'))?.path
    ?? models.find((model) => model.path === 'yolo/models/yolo/best.pt')?.path
    ?? models[0]?.path
    ?? ''
  );
}

async function startTrajectoryJob(body: TrajectoryJobRequest) {
  const request = normalizeTrajectoryRequest(body);
  const id = `${timestampSlug()}_${safeSlug(path.basename(request.leftVideo ?? 'trajectory'))}_${randomUUID().slice(0, 8)}`;
  const outputDir = path.join(TRAJECTORY_RUNS_ROOT, id);
  await mkdir(outputDir, { recursive: true });

  const script = request.sourceMode === 'labels'
    ? 'scripts/eval/run_stereo_label_trajectory_report.py'
    : 'scripts/eval/run_stereo_video_trajectory_report.py';
  const args = [
    'run',
    'python',
    script,
    '--left-video',
    request.leftVideo!,
    '--right-video',
    request.rightVideo!,
    '--calibration',
    request.calibration!,
    '--output-dir',
    path.relative(REPO_ROOT, outputDir),
    '--class-id',
    String(request.classId ?? 0),
    '--frame-start',
    String(request.frameStart ?? 0),
    '--select',
    request.select ?? 'longest',
    '--preprocess-mode',
    request.preprocessMode ?? 'kalman',
    '--max-reprojection-error-px',
    String(request.maxReprojectionErrorPx ?? 20),
  ];
  if (request.sourceMode !== 'labels') {
    args.push('--left-model', request.leftModel!, '--right-model', request.rightModel!);
    args.push('--confidence', String(request.confidence ?? 0.25));
    args.push('--stride', String(request.stride ?? 1));
  } else {
    args.push('--left-labels', `${request.labelRoot}/cam1`, '--right-labels', `${request.labelRoot}/cam2`);
  }
  if ((request.frameEnd ?? 0) > 0) args.push('--frame-end', String(request.frameEnd));
  if ((request.maxFrames ?? 0) > 0) args.push('--max-frames', String(request.maxFrames));
  if (request.sourceMode !== 'labels') {
    if ((request.imgsz ?? 0) > 0) args.push('--imgsz', String(request.imgsz));
    if (request.device) args.push('--device', request.device);
  }

  const job: TrajectoryJob = {
    id,
    state: 'running',
    child: null,
    startedAt: Date.now(),
    finishedAt: null,
    exitCode: null,
    signal: null,
    progress: {
      stage: 'queued',
      processed: 0,
      total: 0,
      matched: 0,
      message: 'queued',
    },
    lines: [`$ uv ${args.map(shellQuote).join(' ')}`],
    outputDir,
    reportPath: path.join(outputDir, 'report.json'),
    request,
  };
  trajectoryJobs.set(id, job);

  const child = spawn('uv', args, {
    cwd: REPO_ROOT,
    detached: true,
    env: buildEnv({ cleanEnv: true } as ServiceDef),
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  job.child = child;
  appendTrajectoryLine(job, `[workbench] started pid ${child.pid}`);
  child.stdout?.on('data', (chunk) => appendTrajectoryChunk(job, chunk));
  child.stderr?.on('data', (chunk) => appendTrajectoryChunk(job, chunk));
  child.on('error', (error) => {
    job.state = 'error';
    job.child = null;
    job.finishedAt = Date.now();
    appendTrajectoryLine(job, `[workbench] failed to start: ${error.message}`);
  });
  child.on('exit', (code, signal) => {
    job.child = null;
    job.exitCode = code;
    job.signal = signal;
    job.finishedAt = Date.now();
    if (job.state !== 'cancelled') job.state = code === 0 ? 'complete' : 'error';
    appendTrajectoryLine(job, `[workbench] exited code=${code ?? '-'} signal=${signal ?? '-'}`);
  });

  return trajectoryJobPayload(job);
}

function normalizeTrajectoryRequest(body: TrajectoryJobRequest): TrajectoryJobRequest & Required<Pick<TrajectoryJobRequest, 'leftVideo' | 'rightVideo' | 'calibration'>> {
  const sourceMode = body.sourceMode === 'labels' ? 'labels' : 'video';
  const leftVideo = requireRelativeFile(body.leftVideo, VIDEO_EXTENSIONS, ['data/raw/stereo_sessions']);
  const rightVideo = requireRelativeFile(body.rightVideo, VIDEO_EXTENSIONS, ['data/raw/stereo_sessions']);
  const calibration = requireRelativeFile(body.calibration, new Set(['.json']), ['data/calibration']);
  const leftModel = sourceMode === 'labels'
    ? undefined
    : requireRelativeFile(body.leftModel, MODEL_EXTENSIONS, ['yolo/models', 'yolo/runs/training']);
  const rightModel = sourceMode === 'labels'
    ? undefined
    : requireRelativeFile(body.rightModel, MODEL_EXTENSIONS, ['yolo/models', 'yolo/runs/training']);
  const labelRoot = sourceMode === 'labels'
    ? requireLabelRoot(body.labelRoot)
    : undefined;
  return {
    ...body,
    sourceMode,
    labelRoot,
    leftVideo,
    rightVideo,
    calibration,
    leftModel,
    rightModel,
    confidence: clampNumber(body.confidence, 0.01, 0.99, 0.25),
    classId: Math.trunc(clampNumber(body.classId, -1, 1000, 0)),
    imgsz: Math.trunc(clampNumber(body.imgsz, 0, 4096, 0)),
    frameStart: Math.trunc(clampNumber(body.frameStart, 0, 1_000_000, 0)),
    frameEnd: Math.trunc(clampNumber(body.frameEnd, 0, 1_000_000, 0)),
    stride: Math.trunc(clampNumber(body.stride, 1, 120, 1)),
    maxFrames: Math.trunc(clampNumber(body.maxFrames, 0, 100_000, 0)),
    select: body.select ?? 'longest',
    preprocessMode: normalizeChoice(body.preprocessMode, PREPROCESS_MODES, 'kalman'),
    maxReprojectionErrorPx: clampNumber(body.maxReprojectionErrorPx, 0, 1000, 20),
  };
}

function normalizeChoice<T extends string>(value: unknown, choices: readonly T[], fallback: T): T {
  return choices.includes(value as T) ? (value as T) : fallback;
}

function requireRelativeFile(
  requested: string | undefined,
  extensions: Set<string>,
  allowedRoots: string[],
) {
  if (!requested) throw new Error('missing file path');
  const normalized = requested.replace(/\\/g, '/').replace(/^\/+/, '');
  const absolute = path.resolve(REPO_ROOT, normalized);
  if (!absolute.startsWith(REPO_ROOT + path.sep)) throw new Error(`path escapes repo: ${requested}`);
  const relative = path.relative(REPO_ROOT, absolute).split(path.sep).join('/');
  if (!allowedRoots.some((root) => relative === root || relative.startsWith(`${root}/`))) {
    throw new Error(`path is outside allowed roots: ${requested}`);
  }
  if (!extensions.has(path.extname(relative).toLowerCase())) throw new Error(`unsupported file type: ${requested}`);
  if (!existsSync(absolute) || !statSync(absolute).isFile()) throw new Error(`file does not exist: ${requested}`);
  return relative;
}

function requireLabelRoot(requested: string | undefined) {
  if (!requested) throw new Error('missing label root');
  const normalized = requested.replace(/\\/g, '/').replace(/^\/+/, '');
  const absolute = path.resolve(REPO_ROOT, normalized);
  if (!absolute.startsWith(REPO_ROOT + path.sep)) throw new Error(`label root escapes repo: ${requested}`);
  const relative = path.relative(REPO_ROOT, absolute).split(path.sep).join('/');
  if (!(relative === 'yolo/labels' || relative.startsWith('yolo/'))) {
    throw new Error(`label root is outside yolo/: ${requested}`);
  }
  const cam1 = path.join(absolute, 'cam1');
  const cam2 = path.join(absolute, 'cam2');
  if (!existsSync(cam1) || !statSync(cam1).isDirectory() || !existsSync(cam2) || !statSync(cam2).isDirectory()) {
    throw new Error(`label root must contain cam1 and cam2 directories: ${requested}`);
  }
  return relative;
}

function clampNumber(value: unknown, min: number, max: number, fallback: number) {
  const number = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.min(max, Math.max(min, number));
}

function trajectoryJobPayload(job: TrajectoryJob) {
  return {
    id: job.id,
    state: job.state,
    progress: job.progress,
    startedAt: job.startedAt,
    finishedAt: job.finishedAt,
    exitCode: job.exitCode,
    signal: job.signal,
    outputDir: path.relative(REPO_ROOT, job.outputDir).split(path.sep).join('/'),
    reportReady: existsSync(job.reportPath),
    request: job.request,
    lastLine: job.lines.at(-1) ?? '',
  };
}

function requireTrajectoryJob(id: string) {
  const job = trajectoryJobs.get(id);
  if (!job) throw new Error(`Unknown trajectory job: ${id}`);
  return job;
}

function cancelTrajectoryJob(id: string) {
  const job = requireTrajectoryJob(id);
  if (job.child) {
    killProcessGroup(job.child, 'SIGINT');
    job.child = null;
  }
  job.state = 'cancelled';
  job.finishedAt = Date.now();
  appendTrajectoryLine(job, '[workbench] cancelled');
  return trajectoryJobPayload(job);
}

function trajectoryJobLogs(id: string) {
  const job = requireTrajectoryJob(id);
  return { ok: true, id: job.id, lines: job.lines.slice(-300) };
}

async function readTrajectoryReport(id: string) {
  const job = requireTrajectoryJob(id);
  if (!existsSync(job.reportPath)) throw new Error(`Report is not ready for job: ${id}`);
  return JSON.parse(await readFile(job.reportPath, 'utf-8'));
}

async function readTrajectoryDiagnostics(id: string) {
  const job = requireTrajectoryJob(id);
  const allCsv = path.join(job.outputDir, 'trajectory_yolo_video_all.csv');
  const filteredCsv = path.join(job.outputDir, 'trajectory_yolo_video_main.csv');
  const allFrames = existsSync(allCsv) ? await readTrajectoryCsv(allCsv) : [];
  const filteredFrames = existsSync(filteredCsv) ? await readTrajectoryCsv(filteredCsv) : [];
  const threshold = job.request.maxReprojectionErrorPx ?? 20;
  const withinThreshold = allFrames.filter((frame) => frame.reprojectionErrorPx <= threshold);
  const topFrames = [...allFrames]
    .sort((a, b) => b.reprojectionErrorPx - a.reprojectionErrorPx)
    .slice(0, 12);
  const longestRun = longestConsecutiveFrameRun(allFrames);
  const requiredFitPoints = 10;
  const summary = {
    allFrames: allFrames.length,
    filteredFrames: filteredFrames.length,
    threshold,
    withinThresholdFrames: withinThreshold.length,
    longestRun,
    requiredFitPoints,
  };
  return {
    jobId: job.id,
    state: job.state,
    exitCode: job.exitCode,
    outputDir: path.relative(REPO_ROOT, job.outputDir).split(path.sep).join('/'),
    summary,
    topFrames,
    keptFrames: filteredFrames.slice(0, 80),
    lastLines: job.lines.slice(-40),
    reason: buildTrajectoryDiagnosticReason(summary),
  };
}

async function readTrajectoryCsv(csvPath: string): Promise<DiagnosticFrame[]> {
  const text = await readFile(csvPath, 'utf-8');
  const lines = text.split(/\r?\n/).filter(Boolean);
  if (lines.length <= 1) return [];
  const header = lines[0].split(',');
  const rows: DiagnosticFrame[] = [];
  for (const line of lines.slice(1)) {
    const cells = line.split(',');
    if (cells.length !== header.length) continue;
    const row = Object.fromEntries(header.map((key, index) => [key, cells[index]]));
    rows.push({
      frameId: Number(row.frame_id),
      timestamp: Number(row.timestamp),
      left: {
        x: Number(row.left_x),
        y: Number(row.left_y),
        w: Number(row.left_w),
        h: Number(row.left_h),
      },
      right: {
        x: Number(row.right_x),
        y: Number(row.right_y),
        w: Number(row.right_w),
        h: Number(row.right_h),
      },
      point: {
        x: Number(row.x3d),
        y: Number(row.y3d),
        z: Number(row.z3d),
      },
      epipolarErrorPx: Number(row.epipolar_error_px),
      reprojectionErrorPx: Number(row.reprojection_error_px),
      confidence: Number(row.confidence),
    });
  }
  return rows;
}

function longestConsecutiveFrameRun(frames: DiagnosticFrame[]) {
  let best = 0;
  let current = 0;
  let previous: number | null = null;
  for (const frame of [...frames].sort((a, b) => a.frameId - b.frameId)) {
    if (previous === null || frame.frameId === previous + 1) current += 1;
    else current = 1;
    previous = frame.frameId;
    if (current > best) best = current;
  }
  return best;
}

function buildTrajectoryDiagnosticReason(summary: {
  allFrames: number;
  filteredFrames: number;
  threshold: number;
  withinThresholdFrames: number;
  longestRun: number;
  requiredFitPoints: number;
}) {
  if (summary.allFrames === 0) {
    return '没有形成任何有效的双目三角化点。';
  }
  if (summary.filteredFrames === 0) {
    return `检测到了双目点，但重投影过滤后没有留下可拟合点。当前阈值为 ${summary.threshold}px。`;
  }
  if (summary.filteredFrames < summary.requiredFitPoints) {
    return `过滤后只剩 ${summary.filteredFrames} 个点，少于反弹拟合通常需要的 ${summary.requiredFitPoints} 个点。`;
  }
  if (summary.longestRun < summary.requiredFitPoints) {
    return `连续轨迹太短，最长只形成 ${summary.longestRun} 帧连续段，不足以稳定估计反弹。`;
  }
  return '检测点已生成，但分布或质量不足以完成当前拟合。';
}

function appendTrajectoryChunk(job: TrajectoryJob, chunk: Buffer | string) {
  for (const line of sanitizeLog(String(chunk)).replace(/\r/g, '\n').split('\n')) {
    if (line) appendTrajectoryLine(job, line);
  }
}

function appendTrajectoryLine(job: TrajectoryJob, line: string) {
  job.lines.push(line.replace(/\t/g, '  '));
  if (job.lines.length > MAX_LINES) job.lines.splice(0, job.lines.length - MAX_LINES);
  const progress = line.match(/^PROGRESS_JSON\s+(.+)$/);
  if (!progress) return;
  try {
    job.progress = JSON.parse(progress[1]) as TrajectoryProgress;
  } catch {
    // Keep the raw log line; the next progress line will repair the structured state.
  }
}

async function serveTrajectoryVideo(url: URL, req: IncomingMessage): Promise<Response> {
  const requested = url.searchParams.get('path') ?? '';
  const relative = requireRelativeFile(requested, VIDEO_EXTENSIONS, ['data/raw/stereo_sessions']);
  const absolute = path.join(REPO_ROOT, relative);
  const stats = statSync(absolute);
  const range = req.headers.range;
  const headers = new Headers({
    'Content-Type': videoMimeType(absolute),
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'no-store',
  });

  if (range) {
    const parsed = range.match(/bytes=(\d*)-(\d*)/);
    if (parsed) {
      const start = parsed[1] ? Number(parsed[1]) : 0;
      const end = parsed[2] ? Math.min(Number(parsed[2]), stats.size - 1) : stats.size - 1;
      headers.set('Content-Range', `bytes ${start}-${end}/${stats.size}`);
      headers.set('Content-Length', String(end - start + 1));
      return new Response(Readable.toWeb(createReadStream(absolute, { start, end })) as ReadableStream, {
        status: 206,
        headers,
      });
    }
  }

  headers.set('Content-Length', String(stats.size));
  return new Response(Readable.toWeb(createReadStream(absolute)) as ReadableStream, { headers });
}

async function serviceStatuses() {
  return Promise.all(services.map((service) => serviceStatus(service)));
}

async function serviceStatus(service: ServiceDef) {
  const proc = stateFor(service.id);
  const reachable = await isReachable(service);
  let state = proc.state;
  if (proc.child) state = 'running';
  else if (reachable) state = 'external';
  else if (state === 'running' || state === 'starting' || state === 'external') state = 'stopped';

  return {
    id: service.id,
    routeId: service.routeId,
    title: service.title,
    description: service.description,
    command: formatCommand(service),
    cwd: path.relative(REPO_ROOT, service.cwd) || '.',
    url: service.url ?? null,
    state,
    reachable,
    managed: !!proc.child,
    pid: proc.child?.pid ?? null,
    uptimeMs: proc.startedAt && proc.child ? Date.now() - proc.startedAt : null,
    exitCode: proc.exitCode,
    signal: proc.signal,
    lastLine: proc.lines.at(-1) ?? '',
  };
}

async function routeStatuses() {
  const statuses = await serviceStatuses();
  return Array.from(routes.entries()).map(([id, serviceIds]) => {
    const members = statuses.filter((service) => serviceIds.includes(service.id));
    return {
      id,
      serviceIds,
      running: members.filter((service) => service.state === 'running' || service.state === 'external').length,
      total: members.length,
      states: members.map((service) => service.state),
    };
  });
}

async function runRouteAction(routeId: string, action: 'start' | 'stop' | 'restart') {
  const serviceIds = routes.get(routeId);
  if (!serviceIds) return { ok: false, message: `Unknown route: ${routeId}` };
  const results = [];
  for (const serviceId of serviceIds) {
    results.push(await runServiceAction(serviceId, action));
  }
  return { ok: results.every((result) => result.ok), results };
}

async function runServiceAction(serviceId: string, action: 'start' | 'stop' | 'restart') {
  const service = serviceById(serviceId);
  if (!service) return { ok: false, message: `Unknown service: ${serviceId}` };
  if (action === 'start') return startService(service);
  if (action === 'stop') return stopService(service);
  await stopService(service);
  return startService(service);
}

async function startService(service: ServiceDef) {
  const proc = stateFor(service.id);
  if (proc.child) return { ok: true, message: `${service.title} is already running` };
  if (await isReachable(service)) {
    proc.state = 'external';
    appendLine(proc, `[workbench] ${service.title} is already reachable outside this workbench`);
    return { ok: true, message: `${service.title} is already reachable`, external: true };
  }

  proc.state = 'starting';
  proc.startedAt = Date.now();
  proc.exitCode = null;
  proc.signal = null;
  proc.partial = '';
  appendLine(proc, `$ ${formatCommand(service)}`);

  const child = spawn(service.command, service.args, {
    cwd: service.cwd,
    detached: true,
    env: buildEnv(service),
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  proc.child = child;
  proc.state = 'running';
  appendLine(proc, `[workbench] started pid ${child.pid}`);
  child.stdout?.on('data', (chunk) => appendChunk(proc, chunk));
  child.stderr?.on('data', (chunk) => appendChunk(proc, chunk));
  child.on('error', (error) => {
    proc.state = 'error';
    proc.child = null;
    appendLine(proc, `[workbench] failed to start: ${error.message}`);
  });
  child.on('exit', (code, signal) => {
    flushPartial(proc);
    proc.child = null;
    proc.exitCode = code;
    proc.signal = signal;
    proc.state = code === 0 ? 'exited' : 'error';
    appendLine(proc, `[workbench] exited code=${code ?? '-'} signal=${signal ?? '-'}`);
  });

  return { ok: true, message: `${service.title} started`, pid: child.pid };
}

async function stopService(service: ServiceDef) {
  const proc = stateFor(service.id);
  if (!proc.child) {
    if (await isReachable(service)) {
      appendLine(proc, '[workbench] reachable service is external; stop skipped');
      return { ok: false, message: `${service.title} is external; stop it from the process that started it` };
    }
    proc.state = 'stopped';
    return { ok: true, message: `${service.title} is already stopped` };
  }

  const child = proc.child;
  appendLine(proc, '[workbench] stopping');
  killProcessGroup(child, 'SIGINT');

  await waitForExit(proc, STOP_TIMEOUT_MS);
  if (proc.child) killProcessGroup(child, 'SIGTERM');
  await waitForExit(proc, FORCE_STOP_TIMEOUT_MS - STOP_TIMEOUT_MS);
  if (proc.child) killProcessGroup(child, 'SIGKILL');
  proc.child = null;
  proc.state = 'stopped';
  return { ok: true, message: `${service.title} stopped` };
}

function logPayload(serviceId: string) {
  const service = serviceById(serviceId);
  if (!service) return { ok: false, message: `Unknown service: ${serviceId}`, lines: [] };
  const proc = stateFor(service.id);
  return {
    ok: true,
    id: service.id,
    title: service.title,
    lines: proc.lines.slice(-300),
  };
}

function appendChunk(proc: ManagedProcess, chunk: Buffer | string) {
  const parts = sanitizeLog(String(chunk)).replace(/\r/g, '\n').split('\n');
  parts[0] = proc.partial + parts[0];
  proc.partial = parts.pop() ?? '';
  for (const line of parts) appendLine(proc, line);
}

function flushPartial(proc: ManagedProcess) {
  if (!proc.partial) return;
  appendLine(proc, proc.partial);
  proc.partial = '';
}

function appendLine(proc: ManagedProcess, line: string) {
  proc.lines.push(line.replace(/\t/g, '  '));
  if (proc.lines.length > MAX_LINES) proc.lines.splice(0, proc.lines.length - MAX_LINES);
}

function appendSystemLine(line: string) {
  for (const service of services) appendLine(stateFor(service.id), `[workbench] ${line}`);
  console.log(line);
}

function stateFor(serviceId: string): ManagedProcess {
  const proc = processes.get(serviceId);
  if (!proc) throw new Error(`Unknown service state: ${serviceId}`);
  return proc;
}

function serviceById(serviceId: string): ServiceDef | undefined {
  return services.find((service) => service.id === serviceId);
}

async function isReachable(service: ServiceDef): Promise<boolean> {
  if (service.url) return checkHttp(service.url);
  if (service.tcpPort) return checkTcp('127.0.0.1', service.tcpPort);
  return false;
}

async function checkHttp(url: string): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 600);
  try {
    const response = await fetch(url, { signal: controller.signal });
    return response.status < 500;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

function checkTcp(host: string, port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host, port });
    const timer = setTimeout(() => {
      socket.destroy();
      resolve(false);
    }, 500);
    socket.once('connect', () => {
      clearTimeout(timer);
      socket.end();
      resolve(true);
    });
    socket.once('error', () => {
      clearTimeout(timer);
      resolve(false);
    });
  });
}

function formatCommand(service: ServiceDef): string {
  return [service.command, ...service.args.map(shellQuote)].join(' ');
}

function shellQuote(value: string): string {
  if (/^[\w./:=@+-]+$/.test(value)) return value;
  return `'${value.replace(/'/g, "'\\''")}'`;
}

function buildEnv(service: ServiceDef): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    FORCE_COLOR: '1',
    BROWSER: 'none',
  };
  if (service.cleanEnv) {
    removeCondaFromEnv(env);
    delete env.PYTHONHOME;
    delete env.PYTHONPATH;
  }
  return env;
}

function removeCondaFromEnv(env: NodeJS.ProcessEnv) {
  const condaRoots = new Set<string>();
  const condaPrefixes = new Set<string>();
  for (const [key, value] of Object.entries(env)) {
    if (!value) continue;
    if (key === 'CONDA_PREFIX' || /^CONDA_PREFIX_\d+$/.test(key)) {
      condaPrefixes.add(value);
      condaRoots.add(condaRootFromPrefix(value));
    }
  }
  if (env.CONDA_EXE) condaRoots.add(path.dirname(path.dirname(env.CONDA_EXE)));
  env.PATH = (env.PATH || '')
    .split(path.delimiter)
    .filter((entry) => entry && !isCondaPathEntry(entry, condaRoots, condaPrefixes))
    .join(path.delimiter);
  for (const key of Object.keys(env)) {
    if (key.startsWith('CONDA_') || key === '_CE_CONDA' || key === '_CE_M') delete env[key];
  }
}

function condaRootFromPrefix(prefix: string): string {
  const envsMarker = `${path.sep}envs${path.sep}`;
  const index = prefix.indexOf(envsMarker);
  return index === -1 ? prefix : prefix.slice(0, index);
}

function isCondaPathEntry(entry: string, roots: Set<string>, prefixes: Set<string>) {
  for (const prefix of prefixes) {
    if (entry === path.join(prefix, 'bin')) return true;
  }
  for (const root of roots) {
    if (entry === path.join(root, 'bin')) return true;
    if (entry === path.join(root, 'condabin')) return true;
    if (entry.startsWith(path.join(root, 'envs') + path.sep) && entry.endsWith(`${path.sep}bin`)) return true;
  }
  return false;
}

function killProcessGroup(child: ChildProcess, signal: NodeJS.Signals) {
  if (!child.pid) return;
  try {
    process.kill(-child.pid, signal);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ESRCH') console.error(error);
  }
}

async function waitForExit(proc: ManagedProcess, timeoutMs: number) {
  const start = Date.now();
  while (proc.child && Date.now() - start < timeoutMs) {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}

async function shutdown(exitCode: number) {
  for (const job of trajectoryJobs.values()) {
    if (job.child) killProcessGroup(job.child, 'SIGINT');
  }
  await Promise.all(services.map((service) => stopService(service)));
  server.close();
  process.exit(exitCode);
}

function sanitizeLog(value: string): string {
  return value
    .replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, '')
    .replace(/\x1b[PX^_].*?\x1b\\/g, '')
    .replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, '')
    .replace(/\x1b[\x40-\x5a\x5c-\x5f]/g, '');
}

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
    },
  });
}

function readJsonBody<T>(req: IncomingMessage): Promise<T> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    req.on('data', (chunk) => chunks.push(Buffer.from(chunk)));
    req.on('end', () => {
      const text = Buffer.concat(chunks).toString('utf-8').trim();
      if (!text) {
        resolve({} as T);
        return;
      }
      try {
        resolve(JSON.parse(text) as T);
      } catch (error) {
        reject(error);
      }
    });
    req.on('error', reject);
  });
}

function timestampSlug() {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  return [
    date.getFullYear(),
    pad(date.getMonth() + 1),
    pad(date.getDate()),
    '_',
    pad(date.getHours()),
    pad(date.getMinutes()),
    pad(date.getSeconds()),
  ].join('');
}

function safeSlug(value: string) {
  return value
    .replace(/\.[^.]+$/, '')
    .replace(/[^a-zA-Z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 48) || 'trajectory';
}

async function serveStatic(pathname: string): Promise<Response> {
  const filePath = resolveStaticPath(pathname);
  if (!filePath) return new Response('Not found', { status: 404 });
  if (!existsSync(filePath)) return new Response('Not found', { status: 404 });
  const content = await readFile(filePath);
  return new Response(content, { headers: { 'Content-Type': mimeType(filePath) } });
}

function resolveStaticPath(pathname: string): string | null {
  const requestPath = pathname === '/' ? '/index.html' : pathname;
  const normalized = path.normalize(requestPath).replace(/^(\.\.(\/|\\|$))+/, '');
  const candidate = path.resolve(STATIC_DIR, `.${normalized}`);
  if (!candidate.startsWith(STATIC_DIR)) return null;
  if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  return path.join(STATIC_DIR, 'index.html');
}

async function writeNodeResponse(res: ServerResponse, response: Response) {
  res.statusCode = response.status;
  response.headers.forEach((value, key) => res.setHeader(key, value));
  if (!response.body) {
    res.end();
    return;
  }
  res.end(Buffer.from(await response.arrayBuffer()));
}

function mimeType(filePath: string): string {
  switch (path.extname(filePath)) {
    case '.html':
      return 'text/html; charset=utf-8';
    case '.js':
      return 'text/javascript; charset=utf-8';
    case '.css':
      return 'text/css; charset=utf-8';
    case '.svg':
      return 'image/svg+xml';
    case '.json':
      return 'application/json; charset=utf-8';
    default:
      return 'application/octet-stream';
  }
}

function videoMimeType(filePath: string): string {
  switch (path.extname(filePath).toLowerCase()) {
    case '.mp4':
      return 'video/mp4';
    case '.webm':
      return 'video/webm';
    case '.mov':
      return 'video/quicktime';
    case '.mkv':
      return 'video/x-matroska';
    case '.avi':
      return 'video/x-msvideo';
    default:
      return 'application/octet-stream';
  }
}
