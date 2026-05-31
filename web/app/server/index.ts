import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync, statSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createServer, type ServerResponse } from 'node:http';
import net from 'node:net';
import path from 'node:path';
import process from 'node:process';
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

const MAX_LINES = 800;
const STOP_TIMEOUT_MS = 2500;
const FORCE_STOP_TIMEOUT_MS = 6500;
const APP_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const REPO_ROOT = path.resolve(APP_ROOT, '../..');
const TENNISWEB_ROOT = path.join(REPO_ROOT, 'web', 'tennisweb');
const STATIC_DIR = path.join(APP_ROOT, 'dist');
const BUN_BIN = process.execPath;
const DEV_PORT = 5175;
const STATIC_PORT = 5174;
const SERVE_STATIC = process.argv.includes('--static');
const PORT = Number(process.env.TENNISBOT_WORKBENCH_PORT ?? (SERVE_STATIC ? STATIC_PORT : DEV_PORT));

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

const routes = new Map<string, string[]>([
  ['sim-tennisweb', ['sim-web', 'sim-gazebo', 'sim-rosbridge']],
  ['yolo-annotator', ['yolo-annotator']],
  ['calibration-review', ['calibration-review']],
  ['trajectory-viewer', []],
]);

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', `http://${req.headers.host ?? `127.0.0.1:${PORT}`}`);
  const response = url.pathname.startsWith('/api/')
    ? await handleApi(url)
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

async function handleApi(url: URL): Promise<Response> {
  try {
    if (url.pathname === '/api/status') {
      return json({ routes: await routeStatuses(), services: await serviceStatuses() });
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
