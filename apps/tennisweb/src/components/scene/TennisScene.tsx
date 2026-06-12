import { useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { TennisSceneStage } from '@tennisbot/tennis-scene';
import { SimulationActors } from './SimulationActors.jsx';
import type { MutableRefObject, RefObject } from 'react';
import type { CameraRigOffset, LaunchParams, LocalTrajectoryReplay, PlainVector, ReplayOffset, TelemetryData, VideoReplayPrediction } from '../../types';
import type { VisionPipelineConfig } from '../../vision/types.js';
import type { BackendYoloFramePayload } from '../../vision/useBackendYoloFrameUpload.js';

interface CameraPreviewFeed {
  id?: string;
  fov?: number;
  pose?: {
    position: PlainVector | null;
    forward: PlainVector | null;
    up?: PlainVector | null;
  };
}

interface TennisSceneProps {
  params: LaunchParams;
  launchTick: number;
  autoMode: boolean;
  paused: boolean;
  cameraFeeds: CameraPreviewFeed[];
  cameraPreviewTargets: Record<string, RefObject<HTMLDivElement | null>>;
  cameraRigOffset: CameraRigOffset;
  visionConfig: VisionPipelineConfig;
  lockRobot: boolean;
  videoReplay: VideoReplayPrediction | null;
  selectedReplay: LocalTrajectoryReplay | null;
  showReplayTrajectory: boolean;
  replayOffset: ReplayOffset;
  captureCameraFrames: boolean;
  onCameraFrame?: (frame: BackendYoloFramePayload) => void;
  onAutoServe: (nextParams: LaunchParams) => void;
  onTelemetry: (data: TelemetryData) => void;
}

export function TennisScene({
  params,
  launchTick,
  autoMode,
  paused,
  cameraFeeds,
  cameraPreviewTargets,
  cameraRigOffset,
  visionConfig,
  lockRobot,
  videoReplay,
  selectedReplay,
  showReplayTrajectory,
  replayOffset,
  captureCameraFrames,
  onCameraFrame,
  onAutoServe,
  onTelemetry,
}: TennisSceneProps) {
  return (
    <TennisSceneStage>
      <SimulationActors
        params={params}
        launchTick={launchTick}
        autoMode={autoMode}
        paused={paused}
        cameraRigOffset={cameraRigOffset}
        visionConfig={visionConfig}
        lockRobot={lockRobot}
        videoReplay={videoReplay}
        selectedReplay={selectedReplay}
        showReplayTrajectory={showReplayTrajectory}
        replayOffset={replayOffset}
        onAutoServe={onAutoServe}
        onTelemetry={onTelemetry}
      />
      <CameraPreviewRenderer
        feeds={cameraFeeds}
        targets={cameraPreviewTargets}
        captureEnabled={captureCameraFrames}
        onCameraFrame={onCameraFrame}
      />
    </TennisSceneStage>
  );
}

function CameraPreviewRenderer({
  feeds,
  targets,
  captureEnabled,
  onCameraFrame,
}: {
  feeds: CameraPreviewFeed[];
  targets: Record<string, RefObject<HTMLDivElement | null>>;
  captureEnabled: boolean;
  onCameraFrame?: (frame: BackendYoloFramePayload) => void;
}) {
  const { gl, scene } = useThree();
  const camerasRef = useRef<Record<string, THREE.PerspectiveCamera>>({});
  const captureRef = useRef<CameraCaptureResources | null>(null);
  const lastCaptureAtRef = useRef(0);
  const captureFrameIdRef = useRef(0);

  useFrame((state) => {
    const oldAutoClear = gl.autoClear;
    gl.autoClear = true;
    gl.setScissorTest(false);
    gl.setViewport(0, 0, state.size.width, state.size.height);
    gl.render(scene, state.camera);

    gl.autoClear = true;
    for (const feed of feeds) {
      if (!feed.id || !feed.pose?.position || !feed.pose.forward) continue;
      const target = targets[feed.id]?.current;
      if (!target) continue;

      const rect = getRenderRect(target, gl.domElement);
      if (!rect) continue;

      const camera = getPreviewCamera(camerasRef.current, feed.id);
      const position = toVector(feed.pose.position);
      const forward = toVector(feed.pose.forward);
      camera.fov = feed.fov ?? 60;
      camera.aspect = rect.width / rect.height;
      camera.position.copy(position);
      camera.up.copy(feed.pose.up ? toVector(feed.pose.up) : new THREE.Vector3(0, 1, 0));
      camera.lookAt(position.add(forward));
      camera.updateProjectionMatrix();

      gl.setViewport(rect.left, rect.bottom, rect.width, rect.height);
      gl.setScissor(rect.left, rect.bottom, rect.width, rect.height);
      gl.setScissorTest(true);
      gl.render(scene, camera);

      if (
        captureEnabled &&
        onCameraFrame &&
        state.clock.elapsedTime - lastCaptureAtRef.current >= 0.1
      ) {
        const captured = captureCameraFrame(
          gl,
          scene,
          camera,
          feed.id,
          state.clock.elapsedTime,
          captureFrameIdRef,
          captureRef,
        );
        if (captured) onCameraFrame(captured);
      }
    }

    if (captureEnabled && state.clock.elapsedTime - lastCaptureAtRef.current >= 0.1) {
      lastCaptureAtRef.current = state.clock.elapsedTime;
    }

    gl.setScissorTest(false);
    gl.setViewport(0, 0, state.size.width, state.size.height);
    gl.autoClear = oldAutoClear;
  }, 1);

  return null;
}

interface CameraCaptureResources {
  renderTarget: THREE.WebGLRenderTarget;
  pixels: Uint8Array;
  canvas: HTMLCanvasElement;
}

const CAPTURE_WIDTH = 640;
const CAPTURE_HEIGHT = 360;

function captureCameraFrame(
  gl: THREE.WebGLRenderer,
  scene: THREE.Scene,
  camera: THREE.PerspectiveCamera,
  cameraId: string,
  timestampSec: number,
  frameIdRef: MutableRefObject<number>,
  resourcesRef: MutableRefObject<CameraCaptureResources | null>,
): BackendYoloFramePayload | null {
  const resources = getCaptureResources(resourcesRef);
  const oldRenderTarget = gl.getRenderTarget();
  const oldAutoClear = gl.autoClear;

  gl.setRenderTarget(resources.renderTarget);
  gl.setScissorTest(false);
  gl.setViewport(0, 0, CAPTURE_WIDTH, CAPTURE_HEIGHT);
  gl.autoClear = true;
  gl.clear();
  gl.render(scene, camera);
  gl.readRenderTargetPixels(resources.renderTarget, 0, 0, CAPTURE_WIDTH, CAPTURE_HEIGHT, resources.pixels);

  gl.setRenderTarget(oldRenderTarget);
  gl.autoClear = oldAutoClear;

  const context = resources.canvas.getContext('2d');
  if (!context) return null;

  const flipped = new Uint8ClampedArray(CAPTURE_WIDTH * CAPTURE_HEIGHT * 4);
  const rowSize = CAPTURE_WIDTH * 4;
  for (let y = 0; y < CAPTURE_HEIGHT; y += 1) {
    const sourceStart = (CAPTURE_HEIGHT - y - 1) * rowSize;
    const targetStart = y * rowSize;
    flipped.set(resources.pixels.subarray(sourceStart, sourceStart + rowSize), targetStart);
  }

  context.putImageData(new ImageData(flipped, CAPTURE_WIDTH, CAPTURE_HEIGHT), 0, 0);

  return {
    cameraId,
    frameId: frameIdRef.current++,
    timestampSec,
    imageWidth: CAPTURE_WIDTH,
    imageHeight: CAPTURE_HEIGHT,
    imageDataUrl: resources.canvas.toDataURL('image/jpeg', 0.72),
  };
}

function getCaptureResources(
  resourcesRef: MutableRefObject<CameraCaptureResources | null>,
): CameraCaptureResources {
  if (!resourcesRef.current) {
    resourcesRef.current = {
      renderTarget: new THREE.WebGLRenderTarget(CAPTURE_WIDTH, CAPTURE_HEIGHT, {
        depthBuffer: true,
        stencilBuffer: false,
      }),
      pixels: new Uint8Array(CAPTURE_WIDTH * CAPTURE_HEIGHT * 4),
      canvas: document.createElement('canvas'),
    };
    resourcesRef.current.canvas.width = CAPTURE_WIDTH;
    resourcesRef.current.canvas.height = CAPTURE_HEIGHT;
  }

  return resourcesRef.current;
}

function getPreviewCamera(cameras: Record<string, THREE.PerspectiveCamera>, id: string): THREE.PerspectiveCamera {
  if (!cameras[id]) {
    const camera = new THREE.PerspectiveCamera(60, 16 / 9, 0.05, 80);
    camera.layers.enable(0);
    camera.layers.disable(1);
    cameras[id] = camera;
  }
  return cameras[id];
}

function getRenderRect(target: HTMLElement, canvas: HTMLCanvasElement) {
  const targetRect = target.getBoundingClientRect();
  const canvasRect = canvas.getBoundingClientRect();
  const left = Math.max(targetRect.left, canvasRect.left) - canvasRect.left;
  const right = Math.min(targetRect.right, canvasRect.right) - canvasRect.left;
  const top = Math.max(targetRect.top, canvasRect.top) - canvasRect.top;
  const bottom = Math.min(targetRect.bottom, canvasRect.bottom) - canvasRect.top;
  const width = right - left;
  const height = bottom - top;
  if (width <= 0 || height <= 0) return null;

  return {
    left,
    bottom: canvasRect.height - bottom,
    width,
    height,
  };
}

function toVector(value: PlainVector): THREE.Vector3 {
  return new THREE.Vector3(value.x, value.y, value.z);
}
