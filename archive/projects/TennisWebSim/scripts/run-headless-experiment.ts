#!/usr/bin/env bun
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import process from 'node:process';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';

interface ExperimentConfig {
  name: string;
  outputDir: string;
  backendUrl: string;
  startYoloService: boolean;
  yoloModel?: string | null;
  frames: number;
  fps: number;
  cameras: Array<{
    id: string;
    width: number;
    height: number;
    ballStart: { x: number; y: number };
    ballVelocity: { x: number; y: number };
  }>;
  yolo: {
    enabled: boolean;
    confidenceThreshold: number;
    iouThreshold: number;
    maxDetections: number;
    targetClass: string;
  };
}

interface DetectionFrame {
  runId: string;
  cameraId: string;
  frameId: number;
  timestampSec: number;
  imageWidth: number;
  imageHeight: number;
  modelName: string;
  modelVersion: string;
  latencyMs: number;
  detections: Array<{
    classId: number;
    label: string;
    confidence: number;
    bbox: { x: number; y: number; width: number; height: number };
    center: { x: number; y: number };
  }>;
}

const DEFAULT_CONFIG: ExperimentConfig = {
  name: 'headless-yolo-smoke',
  outputDir: 'runs/headless-yolo-smoke',
  backendUrl: 'http://127.0.0.1:8765',
  startYoloService: true,
  yoloModel: process.env.TENNIS_YOLO_MODEL || null,
  frames: 24,
  fps: 12,
  cameras: [
    {
      id: 'wide',
      width: 640,
      height: 360,
      ballStart: { x: 130, y: 120 },
      ballVelocity: { x: 8, y: 2 },
    },
    {
      id: 'tele',
      width: 640,
      height: 360,
      ballStart: { x: 360, y: 115 },
      ballVelocity: { x: -5, y: 2.4 },
    },
  ],
  yolo: {
    enabled: true,
    confidenceThreshold: 0.25,
    iouThreshold: 0.45,
    maxDetections: 8,
    targetClass: 'sports ball',
  },
};

async function main(): Promise<void> {
  const args = parseArgs(process.argv.slice(2));
  if (args.help) {
    printHelp();
    return;
  }

  const config = await loadConfig(args.config);
  applyOverrides(config, args);

  const outputDir = path.resolve(config.outputDir);
  await mkdir(outputDir, { recursive: true });

  let service: ChildProcessWithoutNullStreams | null = null;
  try {
    if (config.startYoloService) {
      service = startYoloService(config);
    }

    await waitForHealth(config.backendUrl, 20_000);
    await postJson(config.backendUrl, '/vision/config', { yolo: config.yolo });
    await postJson(config.backendUrl, '/vision/start', {});

    const frames: DetectionFrame[] = [];
    const truthFrames: unknown[] = [];

    for (let frameId = 0; frameId < config.frames; frameId += 1) {
      const timestampSec = frameId / config.fps;
      for (const camera of config.cameras) {
        const truth = makeTruth(camera, frameId);
        const response = await postJson(config.backendUrl, '/vision/frame', {
          cameraId: camera.id,
          frameId,
          timestampSec,
          imageWidth: camera.width,
          imageHeight: camera.height,
          imageDataUrl: renderSyntheticCameraFrame(camera.width, camera.height, truth.x, truth.y),
        });
        frames.push(response as DetectionFrame);
        truthFrames.push({ cameraId: camera.id, frameId, timestampSec, imageWidth: camera.width, imageHeight: camera.height, ballCenter: truth });
      }
    }

    await postJson(config.backendUrl, '/vision/stop', {}).catch(() => undefined);

    const summary = summarize(config, frames);
    const manifest = {
      schemaVersion: 1,
      generatedAt: new Date().toISOString(),
      name: config.name,
      backendUrl: config.backendUrl,
      outputs: {
        config: 'config.json',
        frames: 'detections.json',
        truthFrames: 'truth_frames.json',
        summary: 'summary.md',
      },
      summary,
    };

    await writeJson(path.join(outputDir, 'config.json'), config);
    await writeJson(path.join(outputDir, 'detections.json'), { frames });
    await writeJson(path.join(outputDir, 'truth_frames.json'), { frames: truthFrames });
    await writeJson(path.join(outputDir, 'manifest.json'), manifest);
    await writeFile(path.join(outputDir, 'summary.md'), renderSummaryMarkdown(config, summary), 'utf8');

    console.log(`Wrote headless experiment to ${outputDir}`);
    console.log(`frames=${summary.frameCount} detections=${summary.detectionCount} avg_latency_ms=${summary.averageLatencyMs}`);
  } finally {
    if (service) {
      service.kill('SIGTERM');
      setTimeout(() => service?.kill('SIGKILL'), 2500).unref();
    }
  }
}

function parseArgs(argv: string[]): Record<string, string | boolean> {
  const args: Record<string, string | boolean> = {};
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '-h' || arg === '--help') {
      args.help = true;
      continue;
    }
    if (arg === '--no-start-yolo') {
      args.startYoloService = false;
      continue;
    }
    if (arg === '--start-yolo') {
      args.startYoloService = true;
      continue;
    }
    if (!arg.startsWith('--')) {
      throw new Error(`Unexpected argument: ${arg}`);
    }
    const key = arg.slice(2);
    const value = argv[index + 1];
    if (!value || value.startsWith('--')) {
      throw new Error(`Missing value for ${arg}`);
    }
    args[key] = value;
    index += 1;
  }
  return args;
}

async function loadConfig(configPath: string | boolean | undefined): Promise<ExperimentConfig> {
  if (!configPath || typeof configPath !== 'string') return structuredClone(DEFAULT_CONFIG);
  const content = await Bun.file(configPath).json();
  return mergeConfig(DEFAULT_CONFIG, content);
}

function mergeConfig(base: ExperimentConfig, override: Partial<ExperimentConfig>): ExperimentConfig {
  return {
    ...structuredClone(base),
    ...override,
    yolo: { ...base.yolo, ...(override.yolo ?? {}) },
    cameras: override.cameras ?? base.cameras,
  };
}

function applyOverrides(config: ExperimentConfig, args: Record<string, string | boolean>): void {
  if (typeof args.output === 'string') config.outputDir = args.output;
  if (typeof args.backendUrl === 'string') config.backendUrl = args.backendUrl;
  if (typeof args.frames === 'string') config.frames = Number(args.frames);
  if (typeof args.fps === 'string') config.fps = Number(args.fps);
  if (typeof args.model === 'string') config.yoloModel = args.model;
  if (typeof args.startYoloService === 'boolean') config.startYoloService = args.startYoloService;

  if (!Number.isFinite(config.frames) || config.frames <= 0) throw new Error('frames must be a positive number');
  if (!Number.isFinite(config.fps) || config.fps <= 0) throw new Error('fps must be a positive number');
}

function startYoloService(config: ExperimentConfig): ChildProcessWithoutNullStreams {
  const serviceRoot = path.resolve('apps/vision-yolo-service');
  const url = new URL(config.backendUrl);
  const host = url.hostname || '127.0.0.1';
  const port = url.port || (url.protocol === 'https:' ? '443' : '80');
  const child = spawn('uv', ['run', 'tennis-vision-yolo', '--host', host, '--port', port], {
    cwd: serviceRoot,
    env: {
      ...process.env,
      ...(config.yoloModel ? { TENNIS_YOLO_MODEL: config.yoloModel } : {}),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  child.stdout.on('data', (chunk) => process.stderr.write(`[yolo] ${chunk}`));
  child.stderr.on('data', (chunk) => process.stderr.write(`[yolo] ${chunk}`));
  return child;
}

async function waitForHealth(baseUrl: string, timeoutMs: number): Promise<void> {
  const started = Date.now();
  let lastError = '';
  while (Date.now() - started < timeoutMs) {
    try {
      const response = await fetch(new URL('/health', baseUrl));
      if (response.ok) return;
      lastError = `${response.status} ${response.statusText}`;
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
    await sleep(300);
  }
  throw new Error(`YOLO service did not become healthy at ${baseUrl}: ${lastError}`);
}

async function postJson(baseUrl: string, route: string, payload: unknown): Promise<unknown> {
  const response = await fetch(new URL(route, baseUrl), {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`${route} failed: ${response.status} ${await response.text()}`);
  }
  return response.json();
}

function makeTruth(camera: ExperimentConfig['cameras'][number], frameId: number): { x: number; y: number } {
  return {
    x: clamp(camera.ballStart.x + camera.ballVelocity.x * frameId, 0, camera.width - 1),
    y: clamp(camera.ballStart.y + camera.ballVelocity.y * frameId, 0, camera.height - 1),
  };
}

function renderSyntheticCameraFrame(width: number, height: number, ballX: number, ballY: number): string {
  const pixels = new Uint8Array(width * height * 3);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const offset = (y * width + x) * 3;
      const line = isCourtLine(x, y, width, height);
      pixels[offset] = line ? 238 : 42;
      pixels[offset + 1] = line ? 238 : 126;
      pixels[offset + 2] = line ? 228 : 75;
    }
  }

  drawCircle(pixels, width, height, Math.round(ballX), Math.round(ballY), 9, [222, 236, 48]);
  drawCircle(pixels, width, height, Math.round(ballX), Math.round(ballY), 5, [244, 255, 102]);

  const header = Buffer.from(`P6\n${width} ${height}\n255\n`, 'ascii');
  const body = Buffer.from(pixels);
  const ppm = Buffer.concat([header, body]).toString('base64');
  return `data:image/x-portable-pixmap;base64,${ppm}`;
}

function isCourtLine(x: number, y: number, width: number, height: number): boolean {
  const left = Math.round(width * 0.1);
  const right = Math.round(width * 0.9);
  const top = Math.round(height * 0.18);
  const bottom = Math.round(height * 0.82);
  const midX = Math.round(width * 0.5);
  const midY = Math.round(height * 0.5);
  const serviceTop = Math.round(height * 0.36);
  const serviceBottom = Math.round(height * 0.64);
  const thickness = 2;
  return (
    near(x, left, thickness) && y >= top && y <= bottom ||
    near(x, right, thickness) && y >= top && y <= bottom ||
    near(y, top, thickness) && x >= left && x <= right ||
    near(y, bottom, thickness) && x >= left && x <= right ||
    near(x, midX, thickness) && y >= serviceTop && y <= serviceBottom ||
    near(y, midY, thickness) && x >= left && x <= right ||
    near(y, serviceTop, thickness) && x >= left && x <= right ||
    near(y, serviceBottom, thickness) && x >= left && x <= right
  );
}

function drawCircle(
  pixels: Uint8Array,
  width: number,
  height: number,
  cx: number,
  cy: number,
  radius: number,
  color: [number, number, number],
): void {
  const r2 = radius * radius;
  for (let y = Math.max(0, cy - radius); y <= Math.min(height - 1, cy + radius); y += 1) {
    for (let x = Math.max(0, cx - radius); x <= Math.min(width - 1, cx + radius); x += 1) {
      const dx = x - cx;
      const dy = y - cy;
      if (dx * dx + dy * dy > r2) continue;
      const offset = (y * width + x) * 3;
      pixels[offset] = color[0];
      pixels[offset + 1] = color[1];
      pixels[offset + 2] = color[2];
    }
  }
}

function summarize(config: ExperimentConfig, frames: DetectionFrame[]) {
  const detectionCount = frames.reduce((total, frame) => total + frame.detections.length, 0);
  const latencies = frames.map((frame) => frame.latencyMs).filter((value) => Number.isFinite(value));
  return {
    frameCount: frames.length,
    cameraCount: config.cameras.length,
    configuredFrames: config.frames,
    detectionCount,
    framesWithDetections: frames.filter((frame) => frame.detections.length > 0).length,
    averageLatencyMs: latencies.length
      ? Number((latencies.reduce((total, value) => total + value, 0) / latencies.length).toFixed(3))
      : null,
    modelName: frames[0]?.modelName ?? null,
    modelVersion: frames[0]?.modelVersion ?? null,
  };
}

function renderSummaryMarkdown(config: ExperimentConfig, summary: ReturnType<typeof summarize>): string {
  return `# ${config.name}

Generated at: ${new Date().toISOString()}

## Summary

- Backend URL: \`${config.backendUrl}\`
- Cameras: ${summary.cameraCount}
- Configured frames per camera: ${summary.configuredFrames}
- Detection frames exported: ${summary.frameCount}
- Total detections: ${summary.detectionCount}
- Frames with detections: ${summary.framesWithDetections}
- Average latency: ${summary.averageLatencyMs ?? 'n/a'} ms
- Model: ${summary.modelName ?? 'n/a'} (${summary.modelVersion ?? 'n/a'})

## Outputs

- \`manifest.json\`
- \`config.json\`
- \`detections.json\`
- \`truth_frames.json\`
`;
}

async function writeJson(filePath: string, value: unknown): Promise<void> {
  await writeFile(filePath, `${JSON.stringify(value, null, 2)}\n`, 'utf8');
}

function near(value: number, target: number, tolerance: number): boolean {
  return Math.abs(value - target) <= tolerance;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function printHelp(): void {
  console.log(`Run a headless TennisWebSim YOLO experiment.

Usage:
  bun run experiment:headless [options]

Options:
  --config <path>        JSON config file
  --output <dir>         Override output directory
  --backendUrl <url>     YOLO backend URL, default http://127.0.0.1:8765
  --model <path>         Set TENNIS_YOLO_MODEL for the spawned service
  --frames <count>       Frames per camera
  --fps <fps>            Frame timestamps per second
  --start-yolo           Spawn apps/vision-yolo-service before running
  --no-start-yolo        Use an already-running YOLO service
  -h, --help             Show this help
`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
