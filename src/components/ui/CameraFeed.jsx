import { Canvas, useFrame } from '@react-three/fiber';
import { Radio } from 'lucide-react';
import { useRef } from 'react';
import * as THREE from 'three';
import {
  COURT_LENGTH,
  COURT_WIDTH,
  HALF_LENGTH,
  HALF_WIDTH,
  NET_HEIGHT,
  SERVICE_LINE_Z,
  SINGLES_HALF_WIDTH,
} from '../../constants/court.js';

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
      <FeedCourt />
      {ball ? (
        <mesh position={[ball.x, ball.y, ball.z]} castShadow>
          <sphereGeometry args={[0.22, 24, 24]} />
          <meshStandardMaterial color="#d9f24f" emissive="#94b800" emissiveIntensity={0.18} roughness={0.35} />
        </mesh>
      ) : null}
    </>
  );
}

function FeedCourt() {
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.01, 0]}>
        <planeGeometry args={[COURT_WIDTH + 2.6, COURT_LENGTH + 3.4]} />
        <meshStandardMaterial color="#2f874f" side={THREE.DoubleSide} roughness={0.82} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <planeGeometry args={[COURT_WIDTH, COURT_LENGTH]} />
        <meshStandardMaterial color="#377cb8" side={THREE.DoubleSide} roughness={0.68} />
      </mesh>
      {courtSegments().map((segment, index) => (
        <CourtStripe key={index} from={segment[0]} to={segment[1]} />
      ))}
      <mesh position={[0, NET_HEIGHT / 2, 0]}>
        <boxGeometry args={[COURT_WIDTH + 0.45, NET_HEIGHT, 0.035]} />
        <meshStandardMaterial color="#263337" transparent opacity={0.52} roughness={0.55} />
      </mesh>
    </group>
  );
}

function CourtStripe({ from, to }) {
  const dx = to[0] - from[0];
  const dz = to[1] - from[1];
  const length = Math.hypot(dx, dz);
  const angle = Math.atan2(dz, dx);

  return (
    <mesh position={[(from[0] + to[0]) / 2, 0.018, (from[1] + to[1]) / 2]} rotation={[0, -angle, 0]}>
      <boxGeometry args={[length, 0.018, 0.045]} />
      <meshBasicMaterial color="#f8fbf1" />
    </mesh>
  );
}

function courtSegments() {
  return [
    [[-HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, -HALF_LENGTH]],
    [[HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, HALF_LENGTH]],
    [[HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, HALF_LENGTH]],
    [[-HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, -HALF_LENGTH]],
    [[-SINGLES_HALF_WIDTH, -HALF_LENGTH], [-SINGLES_HALF_WIDTH, HALF_LENGTH]],
    [[SINGLES_HALF_WIDTH, -HALF_LENGTH], [SINGLES_HALF_WIDTH, HALF_LENGTH]],
    [[-HALF_WIDTH, 0], [HALF_WIDTH, 0]],
    [[-SINGLES_HALF_WIDTH, -SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, -SERVICE_LINE_Z]],
    [[-SINGLES_HALF_WIDTH, SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, SERVICE_LINE_Z]],
    [[0, -SERVICE_LINE_Z], [0, SERVICE_LINE_Z]],
  ];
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
