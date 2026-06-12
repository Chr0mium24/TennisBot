import { useEffect, useMemo, useState } from 'react';
import { BACKEND_YOLO_PENDING_STATUS } from './config.js';
import type {
  DetectionFrame,
  VisionBackendStatus,
  VisionPipelineConfig,
  VisionStreamMessage,
} from './types.js';

interface BackendYoloStreamState {
  status: VisionBackendStatus;
  latestFramesByCamera: Record<string, DetectionFrame>;
  latestDetectionFrame: DetectionFrame | null;
  recentDetectionCount: number | null;
  connected: boolean;
}

export function useBackendYoloStream(config: VisionPipelineConfig): BackendYoloStreamState {
  const [status, setStatus] = useState<VisionBackendStatus>(BACKEND_YOLO_PENDING_STATUS);
  const [latestFramesByCamera, setLatestFramesByCamera] = useState<Record<string, DetectionFrame>>({});
  const [connected, setConnected] = useState(false);

  const latestDetectionFrame = useMemo(() => {
    const frames = Object.values(latestFramesByCamera);
    if (!frames.length) return null;
    return frames.reduce((latest, frame) => (frame.timestampSec > latest.timestampSec ? frame : latest), frames[0]);
  }, [latestFramesByCamera]);

  const recentDetectionCount = useMemo(() => {
    const frames = Object.values(latestFramesByCamera);
    if (!frames.length) return null;
    return frames.reduce((count, frame) => count + frame.detections.length, 0);
  }, [latestFramesByCamera]);

  useEffect(() => {
    if (config.mode !== 'backend-yolo') {
      setStatus(BACKEND_YOLO_PENDING_STATUS);
      setLatestFramesByCamera({});
      setConnected(false);
      return undefined;
    }

    let closed = false;
    const ws = new WebSocket(normalizeStreamUrl(config.backendUrl));

    void pushBackendConfig(config).catch(() => undefined);

    ws.addEventListener('open', () => {
      if (closed) return;
      setConnected(true);
      void readBackendStatus(config).then((nextStatus) => {
        if (nextStatus && !closed) setStatus(nextStatus);
      });
      void setBackendRunning(config).catch(() => undefined);
    });

    ws.addEventListener('message', (event) => {
      const message = parseVisionMessage(event.data);
      if (!message || closed) return;
      if (message.type === 'status') {
        setStatus(message.status);
        return;
      }
      if (message.type === 'detection') {
        setLatestFramesByCamera((current) => ({
          ...current,
          [message.frame.cameraId]: message.frame,
        }));
      }
    });

    ws.addEventListener('close', () => {
      if (closed) return;
      setConnected(false);
      setStatus({
        ...BACKEND_YOLO_PENDING_STATUS,
        message: `后端 YOLO WebSocket 已断开 (${config.backendUrl})`,
      });
    });

    ws.addEventListener('error', () => {
      if (closed) return;
      setConnected(false);
      setStatus({
        ...BACKEND_YOLO_PENDING_STATUS,
        message: `无法连接后端 YOLO 服务 (${config.backendUrl})`,
      });
    });

    return () => {
      closed = true;
      ws.close();
    };
  }, [config]);

  return {
    status,
    latestFramesByCamera,
    latestDetectionFrame,
    recentDetectionCount,
    connected,
  };
}

function normalizeStreamUrl(value: string): string {
  if (!value.endsWith('/stream') && value.endsWith('/vision')) return `${value}/stream`;
  return value;
}

function apiUrl(config: VisionPipelineConfig, path: string): string {
  const streamUrl = new URL(normalizeStreamUrl(config.backendUrl));
  streamUrl.protocol = streamUrl.protocol === 'wss:' ? 'https:' : 'http:';
  streamUrl.pathname = path;
  streamUrl.search = '';
  return streamUrl.toString();
}

async function pushBackendConfig(config: VisionPipelineConfig): Promise<void> {
  await fetch(apiUrl(config, '/vision/config'), {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ yolo: config.yolo }),
  });
}

async function readBackendStatus(config: VisionPipelineConfig): Promise<VisionBackendStatus | null> {
  const response = await fetch(apiUrl(config, '/vision/status'));
  if (!response.ok) return null;
  return (await response.json()) as VisionBackendStatus;
}

async function setBackendRunning(config: VisionPipelineConfig): Promise<void> {
  await fetch(apiUrl(config, config.yolo.enabled ? '/vision/start' : '/vision/stop'), {
    method: 'POST',
  });
}

function parseVisionMessage(value: unknown): VisionStreamMessage | null {
  if (typeof value !== 'string') return null;
  try {
    return JSON.parse(value) as VisionStreamMessage;
  } catch {
    return null;
  }
}
