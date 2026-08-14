#!/usr/bin/env bun
import { spawn } from 'node:child_process';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const MAX_LINES = 3000;
const SHUTDOWN_TIMEOUT_MS = 2500;
const FORCE_KILL_TIMEOUT_MS = 6500;
const ROOT = fileURLToPath(new URL('..', import.meta.url));

const argv = new Set(process.argv.slice(2));
const gazeboHeadless = argv.has('--headless-gazebo') || process.env.TENNIS_GAZEBO_HEADLESS === '1';

const processes = [
  {
    id: 'web',
    title: 'Web',
    shortTitle: 'WEB',
    command: 'bun',
    args: ['run', 'dev'],
    cwd: ROOT,
  },
  {
    id: 'gazebo',
    title: 'Gazebo',
    shortTitle: 'GAZEBO',
    command: 'bash',
    args: gazeboHeadless
      ? ['-lc', 'bash scripts/start-gazebo-headless.bash']
      : [
          '-lc',
          'source scripts/set_ros_env.bash && ros2 launch omni3_sim_bringup gazebo_sim.launch.py start_control_stack:=true',
        ],
    cwd: ROOT,
  },
  {
    id: 'rosbridge',
    title: 'ROSBridge',
    shortTitle: 'BRIDGE',
    command: 'bash',
    args: ['-lc', 'source scripts/set_ros_env.bash && ros2 launch rosbridge_server rosbridge_websocket_launch.xml'],
    cwd: ROOT,
  },
].map((config) => ({
  ...config,
  child: null,
  startedAt: null,
  status: 'pending',
  exitCode: null,
  signal: null,
  lines: [],
  partial: '',
  scroll: 0,
}));

if (argv.has('--help') || argv.has('-h')) {
  printHelp();
  process.exit(0);
}

if (argv.has('--print-commands')) {
  for (const proc of processes) {
    console.log(`${proc.title}: ${formatCommand(proc)}`);
  }
  process.exit(0);
}

if (!process.stdin.isTTY || !process.stdout.isTTY) {
  console.error('dev:tui needs an interactive TTY. Run it from a terminal.');
  process.exit(1);
}

let activeIndex = 0;
let shuttingDown = false;
let renderQueued = false;
let resizeTimer = null;

setupTui();
processes.forEach(startProcess);
render();

function startProcess(proc) {
  appendLine(proc, `$ ${formatCommand(proc)}`);
  proc.status = 'starting';
  proc.exitCode = null;
  proc.signal = null;
  proc.startedAt = Date.now();

  const child = spawn(proc.command, proc.args, {
    cwd: proc.cwd,
    detached: true,
    env: buildProcessEnv(proc),
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  proc.child = child;
  proc.status = 'running';
  appendLine(proc, `[tui] started pid ${child.pid}`);

  child.stdout.on('data', (chunk) => appendChunk(proc, chunk));
  child.stderr.on('data', (chunk) => appendChunk(proc, chunk));
  child.on('error', (error) => {
    proc.status = 'error';
    appendLine(proc, `[tui] failed to start: ${error.message}`);
  });
  child.on('exit', (code, signal) => {
    flushPartial(proc);
    proc.status = shuttingDown ? 'stopped' : 'exited';
    proc.exitCode = code;
    proc.signal = signal;
    proc.child = null;
    appendLine(proc, `[tui] exited code=${code ?? '-'} signal=${signal ?? '-'}`);
  });
}

function setupTui() {
  process.stdin.setRawMode(true);
  process.stdin.resume();
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', onKey);

  process.stdout.write('\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H');
  process.stdout.on('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(render, 50);
  });

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
  process.on('SIGHUP', shutdown);
  process.on('uncaughtException', (error) => {
    teardownTui();
    console.error(error);
    shutdown(1);
  });
}

function onKey(key) {
  if (shuttingDown) return;

  if (key === '\u0003' || key === 'q' || key === 'Q') {
    shutdown();
    return;
  }

  if (key === '\t') {
    setActive((activeIndex + 1) % processes.length);
    return;
  }

  if (key === '\u001b[Z') {
    setActive((activeIndex - 1 + processes.length) % processes.length);
    return;
  }

  if (key === '\u001b[C') {
    setActive((activeIndex + 1) % processes.length);
    return;
  }

  if (key === '\u001b[D') {
    setActive((activeIndex - 1 + processes.length) % processes.length);
    return;
  }

  if (key >= '1' && key <= String(processes.length)) {
    setActive(Number(key) - 1);
    return;
  }

  if (key === 'r' || key === 'R') {
    restartActive();
    return;
  }

  const proc = processes[activeIndex];
  if (key === '\u001b[A') {
    proc.scroll = Math.min(proc.scroll + 1, maxScroll(proc));
    render();
    return;
  }

  if (key === '\u001b[B') {
    proc.scroll = Math.max(proc.scroll - 1, 0);
    render();
    return;
  }

  if (key === '\u001b[5~') {
    proc.scroll = Math.min(proc.scroll + viewportHeight(), maxScroll(proc));
    render();
    return;
  }

  if (key === '\u001b[6~') {
    proc.scroll = Math.max(proc.scroll - viewportHeight(), 0);
    render();
    return;
  }

  if (key === '\u001b[H' || key === '\u001b[1~') {
    proc.scroll = maxScroll(proc);
    render();
    return;
  }

  if (key === '\u001b[F' || key === '\u001b[4~') {
    proc.scroll = 0;
    render();
  }
}

function setActive(index) {
  activeIndex = index;
  render();
}

function restartActive() {
  const proc = processes[activeIndex];
  appendLine(proc, '[tui] restart requested');

  if (!proc.child) {
    startProcess(proc);
    return;
  }

  const child = proc.child;
  const restart = () => {
    child.off('exit', restart);
    startProcess(proc);
  };
  child.once('exit', restart);
  killProcessGroup(proc, 'SIGINT');
}

function appendChunk(proc, chunk) {
  const clean = sanitizeLogOutput(String(chunk)).replace(/\r/g, '\n');
  const parts = clean.split('\n');
  parts[0] = proc.partial + parts[0];
  proc.partial = parts.pop() ?? '';

  for (const line of parts) {
    appendLine(proc, line);
  }
}

function flushPartial(proc) {
  if (!proc.partial) return;
  appendLine(proc, proc.partial);
  proc.partial = '';
}

function appendLine(proc, line) {
  proc.lines.push(line.replace(/\t/g, '  '));
  if (proc.lines.length > MAX_LINES) {
    proc.lines.splice(0, proc.lines.length - MAX_LINES);
  }
  queueRender();
}

function queueRender() {
  if (renderQueued) return;
  renderQueued = true;
  setTimeout(() => {
    renderQueued = false;
    render();
  }, 33);
}

function render() {
  if (shuttingDown) return;

  const width = process.stdout.columns || 100;
  const height = process.stdout.rows || 30;
  const active = processes[activeIndex];
  const bodyHeight = Math.max(1, height - 4);
  const wrappedLines = wrapLines(active.lines, width);
  const maxOffset = Math.max(0, wrappedLines.length - bodyHeight);
  const offset = Math.max(0, maxOffset - active.scroll);
  const visible = wrappedLines.slice(offset, offset + bodyHeight);

  const output = [
    '\x1b[H',
    '\x1b[2K',
    renderTabs(width),
    '\n',
    '\x1b[2K',
    renderProcessLine(active, width),
    '\n',
  ];

  for (let i = 0; i < bodyHeight; i += 1) {
    output.push('\x1b[2K', padLine(visible[i] ?? '', width), '\n');
  }

  output.push(
    '\x1b[2K',
    renderHelpLine(active, width),
    '\x1b[J',
  );

  process.stdout.write(output.join(''));
}

function renderTabs(width) {
  const tabs = processes.map((proc, index) => {
    const selected = index === activeIndex;
    const status = statusLabel(proc);
    const label = ` ${index + 1}:${proc.shortTitle} ${status} `;
    return selected ? inverse(label) : dim(label);
  });
  return padLine(` ${tabs.join('')}`, width);
}

function renderProcessLine(proc, width) {
  const uptime = proc.startedAt ? `up ${formatDuration(Date.now() - proc.startedAt)}` : 'not started';
  const scroll = proc.scroll > 0 ? ` | scroll +${proc.scroll}` : '';
  return padLine(
    bold(` ${proc.title}`) + dim(` | ${formatCommand(proc)} | ${uptime}${scroll}`),
    width,
  );
}

function renderHelpLine(proc, width) {
  const lines = wrapLines(proc.lines, width);
  const position = `${Math.min(lines.length, viewportHeight())}/${lines.length || 0}`;
  return padLine(
    dim(` 1-3 switch | Tab/←/→ tabs | ↑/↓ PgUp/PgDn scroll | r restart tab | q/Ctrl-C quit | ${position}`),
    width,
  );
}

function viewportHeight() {
  return Math.max(1, (process.stdout.rows || 30) - 4);
}

function maxScroll(proc) {
  const width = process.stdout.columns || 100;
  return Math.max(0, wrapLines(proc.lines, width).length - viewportHeight());
}

function wrapLines(lines, width) {
  const usableWidth = Math.max(10, width);
  const wrapped = [];

  for (const line of lines) {
    wrapped.push(...wrapAnsiLine(line, usableWidth));
  }

  return wrapped;
}

function wrapAnsiLine(line, width) {
  if (stripAnsi(line).length === 0) return [''];

  const wrapped = [];
  let current = '';
  let activeStyle = '';
  let visible = 0;
  let index = 0;

  while (index < line.length) {
    const ansi = readAnsiAt(line, index);
    if (ansi) {
      current += ansi.sequence;
      if (isSgr(ansi.sequence)) {
        activeStyle = nextActiveStyle(activeStyle, ansi.sequence);
      }
      index += ansi.sequence.length;
      continue;
    }

    const codePoint = line.codePointAt(index);
    const char = String.fromCodePoint(codePoint);
    const charWidth = displayWidth(char);

    if (visible > 0 && visible + charWidth > width) {
      wrapped.push(current);
      current = activeStyle;
      visible = 0;
    }

    current += char;
    visible += charWidth;
    index += char.length;
  }

  wrapped.push(current);
  return wrapped;
}

function statusLabel(proc) {
  if (proc.status === 'running') return 'RUN';
  if (proc.status === 'starting') return 'START';
  if (proc.status === 'exited') return proc.exitCode === 0 ? 'DONE' : `EXIT ${proc.exitCode ?? proc.signal ?? '?'}`;
  if (proc.status === 'error') return 'ERR';
  if (proc.status === 'stopped') return 'STOP';
  return 'PEND';
}

function formatCommand(proc) {
  return [proc.command, ...proc.args.map(shellQuote)].join(' ');
}

function shellQuote(value) {
  if (/^[\w./:=@+-]+$/.test(value)) return value;
  return `'${value.replace(/'/g, "'\\''")}'`;
}

function formatDuration(ms) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (minutes < 60) return `${minutes}:${String(seconds).padStart(2, '0')}`;

  const hours = Math.floor(minutes / 60);
  return `${hours}:${String(minutes % 60).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

function stripAnsi(value) {
  return value
    .replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, '')
    .replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, '')
    .replace(/\x1b[PX^_].*?\x1b\\/g, '')
    .replace(/\x1b[@-_]/g, '');
}

function padLine(value, width) {
  const plainLength = stripAnsi(value).length;
  const reset = value.includes('\x1b[') ? '\x1b[0m' : '';
  if (plainLength >= width) return value + reset;
  return value + reset + ' '.repeat(width - plainLength);
}

function sanitizeLogOutput(value) {
  return value
    .replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, '')
    .replace(/\x1b[PX^_].*?\x1b\\/g, '')
    .replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, (sequence) => (isSgr(sequence) ? sequence : ''))
    .replace(/\x1b[\x40-\x5a\x5c-\x5f]/g, '');
}

function readAnsiAt(value, index) {
  if (value[index] !== '\x1b') return null;

  const csiMatch = value.slice(index).match(/^\x1b\[[0-?]*[ -/]*[@-~]/);
  if (csiMatch) return { sequence: csiMatch[0] };

  const oscMatch = value.slice(index).match(/^\x1b\][^\x07]*(?:\x07|\x1b\\)/);
  if (oscMatch) return { sequence: oscMatch[0] };

  return { sequence: value.slice(index, index + 2) };
}

function isSgr(sequence) {
  return /^\x1b\[[0-9;]*m$/.test(sequence);
}

function nextActiveStyle(activeStyle, sequence) {
  const params = sequence.slice(2, -1);
  const codes = params === '' ? ['0'] : params.split(';');
  if (codes.includes('0')) return '';
  return activeStyle + sequence;
}

function displayWidth(char) {
  return /[\u1100-\u115f\u2329\u232a\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe10-\ufe19\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6]/u.test(char)
    ? 2
    : 1;
}

function buildProcessEnv(proc) {
  const env = {
    ...process.env,
    FORCE_COLOR: '1',
  };

  if (proc.id !== 'web') {
    removeCondaFromEnv(env);
    delete env.PYTHONHOME;
    delete env.PYTHONPATH;
  }

  return env;
}

function removeCondaFromEnv(env) {
  const condaRoots = new Set();
  const condaPrefixes = new Set();

  for (const [key, value] of Object.entries(env)) {
    if (!value) continue;
    if (key === 'CONDA_PREFIX' || /^CONDA_PREFIX_\d+$/.test(key)) {
      condaPrefixes.add(value);
      condaRoots.add(condaRootFromPrefix(value));
    }
  }

  if (env.CONDA_EXE) {
    condaRoots.add(path.dirname(path.dirname(env.CONDA_EXE)));
  }

  env.PATH = (env.PATH || '')
    .split(path.delimiter)
    .filter((entry) => entry && !isCondaPathEntry(entry, condaRoots, condaPrefixes))
    .join(path.delimiter);

  for (const key of Object.keys(env)) {
    if (key.startsWith('CONDA_') || key === '_CE_CONDA' || key === '_CE_M') {
      delete env[key];
    }
  }
}

function condaRootFromPrefix(prefix) {
  const envsMarker = `${path.sep}envs${path.sep}`;
  const index = prefix.indexOf(envsMarker);
  return index === -1 ? prefix : prefix.slice(0, index);
}

function isCondaPathEntry(entry, roots, prefixes) {
  for (const prefix of prefixes) {
    if (entry === path.join(prefix, 'bin')) return true;
  }

  for (const root of roots) {
    if (entry === path.join(root, 'bin')) return true;
    if (entry === path.join(root, 'condabin')) return true;
    if (entry.startsWith(path.join(root, 'envs') + path.sep) && entry.endsWith(`${path.sep}bin`)) {
      return true;
    }
  }

  return false;
}

function inverse(value) {
  return `\x1b[7m${value}\x1b[27m`;
}

function bold(value) {
  return `\x1b[1m${value}\x1b[22m`;
}

function dim(value) {
  return `\x1b[2m${value}\x1b[22m`;
}

function killProcessGroup(proc, signal) {
  if (!proc.child?.pid) return;

  try {
    process.kill(-proc.child.pid, signal);
  } catch (error) {
    if (error.code !== 'ESRCH') {
      appendLine(proc, `[tui] ${signal} failed: ${error.message}`);
    }
  }
}

function shutdown(exitCode = 0) {
  if (shuttingDown) return;
  shuttingDown = true;

  for (const proc of processes) {
    flushPartial(proc);
    appendLine(proc, '[tui] shutting down');
    killProcessGroup(proc, 'SIGINT');
  }

  setTimeout(() => {
    for (const proc of processes) killProcessGroup(proc, 'SIGTERM');
  }, SHUTDOWN_TIMEOUT_MS).unref();

  setTimeout(() => {
    for (const proc of processes) killProcessGroup(proc, 'SIGKILL');
    finish(exitCode);
  }, FORCE_KILL_TIMEOUT_MS).unref();

  const waitForExit = setInterval(() => {
    if (processes.every((proc) => !proc.child)) {
      clearInterval(waitForExit);
      finish(exitCode);
    }
  }, 100);
  waitForExit.unref();
}

function finish(exitCode) {
  teardownTui();
  process.exit(exitCode);
}

function teardownTui() {
  process.stdin.off('data', onKey);
  if (process.stdin.isTTY) {
    process.stdin.setRawMode(false);
  }
  process.stdout.write('\x1b[?25h\x1b[?1049l');
}

function printHelp() {
  console.log(`Usage: bun run dev:all

Starts and monitors:
  1. Web       bun run dev
  2. Gazebo    ROS 2 Gazebo/control launch
  3. ROSBridge rosbridge websocket launch

Keys:
  1/2/3, Tab, Left, Right  switch tabs
  Up/Down, PgUp/PgDn       scroll active output
  r                        restart active process
  q or Ctrl-C              stop all processes and exit

Options:
  --print-commands          print managed commands and exit
  --headless-gazebo         run Gazebo backend through gzserver without GUI
  -h, --help                show this help
`);
}
