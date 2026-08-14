import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import type { Connect, Plugin } from 'vite';

const MEDIA_ROUTE_PREFIX = '/__tennisbot-media/';
const VIRTUAL_VIDEO_CATALOG_ID = 'virtual:local-stereo-videos';
const RESOLVED_VIRTUAL_VIDEO_CATALOG_ID = '\0virtual:local-stereo-videos';
const VIRTUAL_TRAJECTORY_REPLAYS_ID = 'virtual:local-trajectory-replays';
const RESOLVED_VIRTUAL_TRAJECTORY_REPLAYS_ID = '\0virtual:local-trajectory-replays';
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
const stereoVideoRoot = path.resolve(repoRoot, 'data/raw/stereo_sessions');
const trajectoryReportsRoot = path.resolve(repoRoot, 'runs/trajectory_reports');

interface LocalStereoVideoPair {
  id: string;
  label: string;
  leftPath: string;
  rightPath: string;
  leftUrl: string;
  rightUrl: string;
}

interface LocalTrajectoryReplay {
  id: string;
  leftPath: string;
  rightPath: string;
  createdAt: string;
  sourceMode: string;
  selectedFrames: number;
  matchRate: number | null;
  fps: number | null;
  bounceFrame: number | null;
  bounceTimestamp: number | null;
  bouncePosition: { x: number; y: number; z: number } | null;
  frames: Array<{
    frameId: number;
    timestamp: number;
    point: { x: number; y: number; z: number };
    velocity: { x: number; y: number; z: number } | null;
    confidence: number | null;
    reprojectionErrorPx: number | null;
  }>;
}

function manualChunks(id: string) {
  if (!id.includes('/node_modules/')) return undefined;

  if (
    id.includes('/node_modules/react/') ||
    id.includes('/node_modules/react-dom/') ||
    id.includes('/node_modules/scheduler/')
  ) {
    return 'react';
  }

  if (id.includes('/node_modules/three/examples/jsm/') || id.includes('/node_modules/three/addons/')) {
    return 'three-addons';
  }

  if (id.includes('/node_modules/three/build/three.core.js')) {
    return 'three-core';
  }

  if (id.includes('/node_modules/three/build/three.module.js')) {
    return 'three-renderer';
  }

  if (id.includes('/node_modules/three/')) {
    return 'three';
  }

  if (
    id.includes('/node_modules/@react-three/') ||
    id.includes('/node_modules/@use-gesture/') ||
    id.includes('/node_modules/maath/') ||
    id.includes('/node_modules/zustand/') ||
    id.includes('/node_modules/suspend-react/') ||
    id.includes('/node_modules/use-sync-external-store/')
  ) {
    return 'r3f';
  }

  if (
    id.includes('/node_modules/roslib/') ||
    id.includes('/node_modules/@foxglove/') ||
    id.includes('/node_modules/eventemitter3/') ||
    id.includes('/node_modules/cbor-js/')
  ) {
    return 'ros';
  }

  if (id.includes('/node_modules/lucide-react/') || id.includes('/node_modules/lucide/')) {
    return 'icons';
  }

  return 'vendor';
}

function localStereoVideoPlugin(): Plugin {
  const pairs = listStereoVideoPairs();
  const replays = listTrajectoryReplays();

  return {
    name: 'tennisbot-local-stereo-videos',
    resolveId(source) {
      if (source === VIRTUAL_VIDEO_CATALOG_ID) return RESOLVED_VIRTUAL_VIDEO_CATALOG_ID;
      if (source === VIRTUAL_TRAJECTORY_REPLAYS_ID) return RESOLVED_VIRTUAL_TRAJECTORY_REPLAYS_ID;
      return null;
    },
    load(id) {
      if (id === RESOLVED_VIRTUAL_VIDEO_CATALOG_ID) {
        return `export const localStereoVideos = ${JSON.stringify(pairs, null, 2)};\n`;
      }
      if (id === RESOLVED_VIRTUAL_TRAJECTORY_REPLAYS_ID) {
        return `export const localTrajectoryReplays = ${JSON.stringify(replays, null, 2)};\n`;
      }
      return null;
    },
    configureServer(server) {
      server.middlewares.use(createMediaMiddleware());
    },
    configurePreviewServer(server) {
      server.middlewares.use(createMediaMiddleware());
    },
  };
}

function listTrajectoryReplays(): LocalTrajectoryReplay[] {
  if (!fs.existsSync(trajectoryReportsRoot)) return [];

  const reports = walkFiles(trajectoryReportsRoot)
    .filter((entry) => entry.endsWith('report.json'))
    .sort((a, b) => a.localeCompare(b));
  const bestByPair = new Map<string, LocalTrajectoryReplay>();

  for (const relativeReportPath of reports) {
    const absoluteReportPath = path.join(trajectoryReportsRoot, relativeReportPath);
    const parsed = parseTrajectoryReplay(absoluteReportPath, relativeReportPath);
    if (!parsed) continue;
    const key = `${parsed.leftPath}::${parsed.rightPath}`;
    const current = bestByPair.get(key);
    if (!current || shouldPreferReplay(parsed, current)) {
      bestByPair.set(key, parsed);
    }
  }

  return Array.from(bestByPair.values()).sort((a, b) => a.leftPath.localeCompare(b.leftPath));
}

function parseTrajectoryReplay(absoluteReportPath: string, relativeReportPath: string): LocalTrajectoryReplay | null {
  try {
    const payload = JSON.parse(fs.readFileSync(absoluteReportPath, 'utf8'));
    const leftPath = payload?.videos?.left?.path;
    const rightPath = payload?.videos?.right?.path;
    const frames = Array.isArray(payload?.frames) ? payload.frames : [];
    if (typeof leftPath !== 'string' || typeof rightPath !== 'string' || frames.length === 0) return null;

    return {
      id: relativeReportPath.replaceAll(path.sep, '__').replace(/\.json$/, ''),
      leftPath,
      rightPath,
      createdAt: String(payload?.summary?.created_at ?? ''),
      sourceMode: String(payload?.summary?.source_mode ?? 'video'),
      selectedFrames: Number(payload?.summary?.selected_frames ?? frames.length),
      matchRate: numberOrNull(payload?.summary?.match_rate),
      fps: numberOrNull(payload?.summary?.fps),
      bounceFrame: numberOrNull(payload?.summary?.bounce_frame),
      bounceTimestamp: numberOrNull(payload?.summary?.bounce_timestamp),
      bouncePosition: arrayVectorToPlain(payload?.summary?.bounce_position_camera_m),
      frames: frames
        .map((frame: any) => ({
          frameId: Number(frame?.frameId ?? frame?.frame_id),
          timestamp: Number(frame?.timestamp ?? 0),
          point: {
            x: Number(frame?.point?.x ?? 0),
            y: Number(frame?.point?.y ?? 0),
            z: Number(frame?.point?.z ?? 0),
          },
          velocity:
            frame?.velocity && typeof frame.velocity === 'object'
              ? {
                  x: Number(frame.velocity.x ?? 0),
                  y: Number(frame.velocity.y ?? 0),
                  z: Number(frame.velocity.z ?? 0),
                }
              : null,
          confidence: numberOrNull(frame?.confidence),
          reprojectionErrorPx: numberOrNull(frame?.reprojectionErrorPx),
        }))
        .filter((frame: { frameId: number; timestamp: number }) => Number.isFinite(frame.frameId) && Number.isFinite(frame.timestamp)),
    };
  } catch {
    return null;
  }
}

function shouldPreferReplay(next: LocalTrajectoryReplay, current: LocalTrajectoryReplay): boolean {
  if (next.selectedFrames !== current.selectedFrames) return next.selectedFrames > current.selectedFrames;
  return next.createdAt > current.createdAt;
}

function arrayVectorToPlain(value: unknown): { x: number; y: number; z: number } | null {
  if (!Array.isArray(value) || value.length < 3) return null;
  return {
    x: Number(value[0] ?? 0),
    y: Number(value[1] ?? 0),
    z: Number(value[2] ?? 0),
  };
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function listStereoVideoPairs(): LocalStereoVideoPair[] {
  if (!fs.existsSync(stereoVideoRoot)) return [];

  const files = walkFiles(stereoVideoRoot)
    .filter((entry) => entry.endsWith('.mp4'))
    .sort((a, b) => a.localeCompare(b));
  const groups = new Map<string, { left?: string; right?: string }>();

  for (const relativePath of files) {
    const basename = path.basename(relativePath);
    const camMatch = basename.match(/^(.*)_cam([12])\.mp4$/);
    if (camMatch) {
      const key = camMatch[1];
      const group = groups.get(key) ?? {};
      if (camMatch[2] === '1') group.left = relativePath;
      if (camMatch[2] === '2') group.right = relativePath;
      groups.set(key, group);
      continue;
    }

    if (basename === 'left.mp4' || basename === 'right.mp4') {
      const key = path.dirname(relativePath);
      const group = groups.get(key) ?? {};
      if (basename === 'left.mp4') group.left = relativePath;
      if (basename === 'right.mp4') group.right = relativePath;
      groups.set(key, group);
    }
  }

  return Array.from(groups.entries())
    .filter(([, value]) => value.left && value.right)
    .map(([key, value]) => {
      const leftRelativePath = value.left!;
      const rightRelativePath = value.right!;
      return {
        id: key.replaceAll(path.sep, '__'),
        label: path.basename(key),
        leftPath: path.posix.join('data/raw/stereo_sessions', leftRelativePath.split(path.sep).join('/')),
        rightPath: path.posix.join('data/raw/stereo_sessions', rightRelativePath.split(path.sep).join('/')),
        leftUrl: toMediaUrl(leftRelativePath),
        rightUrl: toMediaUrl(rightRelativePath),
      };
    })
    .sort((a, b) => a.label.localeCompare(b.label));
}

function walkFiles(root: string, parent = ''): string[] {
  const directory = path.join(root, parent);
  const entries = fs.readdirSync(directory, { withFileTypes: true });
  const files: string[] = [];

  for (const entry of entries) {
    const relativePath = parent ? path.join(parent, entry.name) : entry.name;
    if (entry.isDirectory()) {
      files.push(...walkFiles(root, relativePath));
      continue;
    }
    files.push(relativePath);
  }

  return files;
}

function toMediaUrl(relativePath: string): string {
  const normalized = relativePath.split(path.sep).map(encodeURIComponent).join('/');
  return `${MEDIA_ROUTE_PREFIX}${normalized}`;
}

function createMediaMiddleware() {
  return (req: Connect.IncomingMessage, res: Connect.ServerResponse, next: Connect.NextFunction) => {
    const url = req.url ?? '';
    if (!url.startsWith(MEDIA_ROUTE_PREFIX)) {
      next();
      return;
    }

    const relativeUrl = decodeURIComponent(url.slice(MEDIA_ROUTE_PREFIX.length).split('?')[0] ?? '');
    const filePath = path.resolve(stereoVideoRoot, relativeUrl);

    if (!filePath.startsWith(stereoVideoRoot)) {
      res.statusCode = 403;
      res.end('forbidden');
      return;
    }

    if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
      res.statusCode = 404;
      res.end('not found');
      return;
    }

    res.setHeader('Content-Type', 'video/mp4');
    fs.createReadStream(filePath).pipe(res);
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), localStereoVideoPlugin()],
  optimizeDeps: {
    exclude: ['@tennisbot/tennis-scene'],
    include: ['@tennisbot/tennis-ros', 'roslib'],
  },
  server: {
    watch: {
      usePolling: true,
      interval: 250,
      ignored: ['**/dist/**', '**/.vite/**'],
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks,
      },
    },
  },
});
