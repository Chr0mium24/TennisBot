import { useEffect, useRef } from 'react';
import { visionApiUrl } from './http.js';
import type { VisionPipelineConfig } from './types.js';
import type { MutableRefObject, RefObject } from 'react';

export interface BackendYoloFramePayload {
  cameraId: string;
  frameId: number;
  timestampSec: number;
  imageWidth: number;
  imageHeight: number;
  imageDataUrl: string;
}

interface CameraVideoInput {
  cameraId: string;
  videoRef: RefObject<HTMLVideoElement | null>;
}

interface UseBackendYoloFrameUploadOptions {
  config: VisionPipelineConfig;
  enabled: boolean;
  source: 'simulated' | 'video';
  cameras: CameraVideoInput[];
  simulatedFramesRef?: RefObject<Record<string, BackendYoloFramePayload>>;
  fps?: number;
}

export function useBackendYoloFrameUpload({
  config,
  enabled,
  source,
  cameras,
  simulatedFramesRef,
  fps = 10,
}: UseBackendYoloFrameUploadOptions): void {
  const frameIdRef = useRef(0);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!enabled || config.mode !== 'backend-yolo' || !config.yolo.enabled) return undefined;

    const intervalMs = Math.max(50, Math.round(1000 / fps));
    const interval = window.setInterval(() => {
      if (source === 'video') {
        for (const camera of cameras) {
          void uploadVideoFrame(config, camera, frameIdRef, canvasRef);
        }
        return;
      }

      void uploadSimulatedFrames(config, simulatedFramesRef);
    }, intervalMs);

    return () => window.clearInterval(interval);
  }, [cameras, config, enabled, fps, simulatedFramesRef, source]);
}

async function uploadVideoFrame(
  config: VisionPipelineConfig,
  camera: CameraVideoInput,
  frameIdRef: MutableRefObject<number>,
  canvasRef: MutableRefObject<HTMLCanvasElement | null>,
): Promise<void> {
  const video = camera.videoRef.current;
  if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
  if (!video.videoWidth || !video.videoHeight) return;

  const canvas = canvasRef.current ?? document.createElement('canvas');
  canvasRef.current = canvas;
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;

  const context = canvas.getContext('2d');
  if (!context) return;
  context.drawImage(video, 0, 0, canvas.width, canvas.height);

  const imageDataUrl = canvas.toDataURL('image/jpeg', 0.72);
  await fetch(visionApiUrl(config, '/vision/frame'), {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      cameraId: camera.cameraId,
      frameId: frameIdRef.current++,
      timestampSec: video.currentTime,
      imageWidth: video.videoWidth,
      imageHeight: video.videoHeight,
      imageDataUrl,
    }),
  }).catch(() => undefined);
}

async function uploadSimulatedFrames(
  config: VisionPipelineConfig,
  simulatedFramesRef: RefObject<Record<string, BackendYoloFramePayload>> | undefined,
): Promise<void> {
  const frames = simulatedFramesRef?.current;
  if (!frames) return;

  for (const frame of Object.values(frames)) {
    await fetch(visionApiUrl(config, '/vision/frame'), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(frame),
    }).catch(() => undefined);
  }
}
