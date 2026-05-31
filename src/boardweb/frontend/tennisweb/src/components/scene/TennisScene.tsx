import { useRef } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls, PerspectiveCamera } from '@react-three/drei';
import * as THREE from 'three';
import { TennisCourt } from './TennisCourt.jsx';
import { SimulationActors } from './SimulationActors.jsx';
import type { RefObject } from 'react';
import type { LaunchParams, PlainVector, TelemetryData } from '../../types';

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
  publishTargets: boolean;
  cameraFeeds: CameraPreviewFeed[];
  cameraPreviewTargets: Record<string, RefObject<HTMLDivElement | null>>;
  onAutoServe: (nextParams: LaunchParams) => void;
  onTelemetry: (data: TelemetryData) => void;
}

export function TennisScene({
  params,
  launchTick,
  autoMode,
  paused,
  publishTargets,
  cameraFeeds,
  cameraPreviewTargets,
  onAutoServe,
  onTelemetry,
}: TennisSceneProps) {
  return (
    <Canvas
      shadows
      dpr={[1, 1]}
      gl={{
        antialias: false,
        depth: true,
        failIfMajorPerformanceCaveat: false,
        powerPreference: 'default',
        preserveDrawingBuffer: false,
        stencil: false,
      }}
      className="h-full w-full"
      style={{ position: 'absolute', inset: 0 }}
    >
      <PerspectiveCamera
        makeDefault
        position={[12, 14, 24]}
        fov={46}
        onUpdate={(self) => self.layers.enableAll()}
      />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      <SimulationActors
        params={params}
        launchTick={launchTick}
        autoMode={autoMode}
        paused={paused}
        publishTargets={publishTargets}
        onAutoServe={onAutoServe}
        onTelemetry={onTelemetry}
      />
      <CameraPreviewRenderer feeds={cameraFeeds} targets={cameraPreviewTargets} />
      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        minDistance={8}
        maxDistance={32}
        maxPolarAngle={Math.PI / 2.08}
        target={[0, 0, 0]}
      />
    </Canvas>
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
