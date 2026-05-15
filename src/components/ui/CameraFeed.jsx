import { Canvas, useFrame } from '@react-three/fiber';
import { Radio } from 'lucide-react';
import { useRef } from 'react';
import * as THREE from 'three';
import { TennisCourt } from '../scene/TennisCourt.jsx';

export function CameraFeed({ feed, telemetry }) {
  return (
    <div
      className="w-full min-w-0 overflow-hidden rounded-md border border-stone-200 bg-stone-950"
      style={{ maxWidth: 'calc(100vw - 3rem)' }}
    >
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-2 text-xs text-stone-100">
        <span className="inline-flex items-center gap-2 font-semibold">
          <Radio size={14} />
          {feed?.label ?? '相机'}
        </span>
        <span className="text-stone-300">{feed?.fov ?? 0}°</span>
      </div>
      <div className="aspect-video overflow-hidden bg-[#153322]">
        <Canvas shadows dpr={[1, 1.5]}>
          <CameraFeedScene feed={feed} telemetry={telemetry} />
        </Canvas>
      </div>
      <div className="grid grid-cols-3 gap-2 px-3 py-2 text-xs text-stone-300">
        <span>u {formatImageCoord(feed?.x)}</span>
        <span>v {formatImageCoord(feed?.y)}</span>
        <span>{feed?.visible ? `${feed.depth.toFixed(1)}m` : '未追踪'}</span>
      </div>
    </div>
  );
}

function CameraFeedScene({ feed, telemetry }) {
  const cameraRef = useRef(null);
  const ball = telemetry?.ball;

  useFrame(() => {
    if (!cameraRef.current || !feed?.pose) return;

    const camera = cameraRef.current;
    const position = plainToVector(feed.pose.position);
    const forward = plainToVector(feed.pose.forward);
    const up = plainToVector(feed.pose.up);

    camera.fov = feed.fov;
    camera.position.copy(position);
    camera.up.copy(up);
    camera.lookAt(position.clone().add(forward));
    camera.updateProjectionMatrix();
  });

  return (
    <>
      <perspectiveCamera ref={cameraRef} makeDefault fov={feed?.fov ?? 60} near={0.05} far={80} />
      <color attach="background" args={['#d9e8cf']} />
      <ambientLight intensity={0.9} />
      <directionalLight position={[5, 8, -4]} intensity={1.45} />
      <TennisCourt />
      {ball ? (
        <mesh position={[ball.x, ball.y, ball.z]} castShadow>
          <sphereGeometry args={[0.22, 24, 24]} />
          <meshStandardMaterial color="#d9f24f" emissive="#94b800" emissiveIntensity={0.18} roughness={0.35} />
        </mesh>
      ) : null}
    </>
  );
}

function plainToVector(value) {
  if (!value) return new THREE.Vector3();
  return new THREE.Vector3(value.x, value.y, value.z);
}

function formatImageCoord(value) {
  if (typeof value !== 'number') return '--';
  return clamp(value, 0, 1).toFixed(2);
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}
