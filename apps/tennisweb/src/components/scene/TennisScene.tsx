import { useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { TennisSceneStage } from '@tennisbot/tennis-scene';
import { SimulationActors } from './SimulationActors.jsx';
import type { RefObject } from 'react';
import type { CameraRigOffset, LaunchParams, LocalTrajectoryReplay, PlainVector, ReplayOffset, TelemetryData, VideoReplayPrediction } from '../../types';
import type { VisionPipelineConfig } from '../../vision/types.js';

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
      <CameraPreviewRenderer feeds={cameraFeeds} targets={cameraPreviewTargets} />
    </TennisSceneStage>
  );
}

function CameraPreviewRenderer({
  feeds,
  targets,
}: {
  feeds: CameraPreviewFeed[];
  targets: Record<string, RefObject<HTMLDivElement | null>>;
}) {
  const { gl, scene } = useThree();
  const camerasRef = useRef<Record<string, THREE.PerspectiveCamera>>({});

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
    }

    gl.setScissorTest(false);
    gl.setViewport(0, 0, state.size.width, state.size.height);
    gl.autoClear = oldAutoClear;
  }, 1);

  return null;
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
