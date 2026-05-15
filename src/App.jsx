import { Canvas, useFrame } from '@react-three/fiber';
import { OrbitControls, PerspectiveCamera } from '@react-three/drei';
import { Play, RotateCcw, SlidersHorizontal, Trophy, Zap } from 'lucide-react';
import { useMemo, useRef, useState } from 'react';
import * as THREE from 'three';

const COURT_WIDTH = 10.97;
const COURT_LENGTH = 23.77;
const HALF_WIDTH = COURT_WIDTH / 2;
const HALF_LENGTH = COURT_LENGTH / 2;
const NET_HEIGHT = 0.92;

const EDGE_OPTIONS = [
  { value: 'near', label: '近端底线' },
  { value: 'far', label: '远端底线' },
  { value: 'left', label: '左侧边线' },
  { value: 'right', label: '右侧边线' },
];

const DEFAULT_PARAMS = {
  edge: 'near',
  edgePosition: 0,
  speed: 26,
  direction: 0,
  launchAngle: 12,
};

function linePoints(points) {
  return points.map(([x, z]) => new THREE.Vector3(x, 0.035, z));
}

function CourtLine({ points, color = '#f8fbf1', width = 3 }) {
  const geometry = useMemo(() => {
    const next = new THREE.BufferGeometry().setFromPoints(linePoints(points));
    return next;
  }, [points]);

  return (
    <line geometry={geometry}>
      <lineBasicMaterial color={color} linewidth={width} />
    </line>
  );
}

function TennisCourt() {
  const singlesHalfWidth = 8.23 / 2;
  const serviceLineZ = 6.4;

  return (
    <group>
      <mesh receiveShadow position={[0, -0.02, 0]}>
        <boxGeometry args={[COURT_WIDTH + 2.6, 0.04, COURT_LENGTH + 3.4]} />
        <meshStandardMaterial color="#3b8b55" roughness={0.82} />
      </mesh>
      <mesh receiveShadow position={[0, 0, 0]}>
        <boxGeometry args={[COURT_WIDTH, 0.045, COURT_LENGTH]} />
        <meshStandardMaterial color="#467fbd" roughness={0.68} />
      </mesh>

      <CourtLine points={[[-HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, -HALF_LENGTH]]} />
      <CourtLine points={[[-singlesHalfWidth, -HALF_LENGTH], [-singlesHalfWidth, HALF_LENGTH]]} />
      <CourtLine points={[[singlesHalfWidth, -HALF_LENGTH], [singlesHalfWidth, HALF_LENGTH]]} />
      <CourtLine points={[[-HALF_WIDTH, 0], [HALF_WIDTH, 0]]} color="#e9f4e7" width={2} />
      <CourtLine points={[[-singlesHalfWidth, -serviceLineZ], [singlesHalfWidth, -serviceLineZ]]} />
      <CourtLine points={[[-singlesHalfWidth, serviceLineZ], [singlesHalfWidth, serviceLineZ]]} />
      <CourtLine points={[[0, -serviceLineZ], [0, serviceLineZ]]} />
      <CourtLine points={[[0, -HALF_LENGTH], [0, -HALF_LENGTH + 0.55]]} />
      <CourtLine points={[[0, HALF_LENGTH], [0, HALF_LENGTH - 0.55]]} />

      <mesh position={[0, NET_HEIGHT / 2, 0]} castShadow>
        <boxGeometry args={[COURT_WIDTH + 0.45, NET_HEIGHT, 0.05]} />
        <meshStandardMaterial color="#263337" transparent opacity={0.42} roughness={0.55} />
      </mesh>
      <mesh position={[-HALF_WIDTH - 0.33, NET_HEIGHT / 2, 0]} castShadow>
        <cylinderGeometry args={[0.045, 0.045, NET_HEIGHT + 0.42, 16]} />
        <meshStandardMaterial color="#f4f1e8" />
      </mesh>
      <mesh position={[HALF_WIDTH + 0.33, NET_HEIGHT / 2, 0]} castShadow>
        <cylinderGeometry args={[0.045, 0.045, NET_HEIGHT + 0.42, 16]} />
        <meshStandardMaterial color="#f4f1e8" />
      </mesh>
    </group>
  );
}

function getLaunchStart(params) {
  const t = params.edgePosition / 100;
  if (params.edge === 'near') return new THREE.Vector3(THREE.MathUtils.lerp(-HALF_WIDTH, HALF_WIDTH, t), 0.32, -HALF_LENGTH - 0.2);
  if (params.edge === 'far') return new THREE.Vector3(THREE.MathUtils.lerp(HALF_WIDTH, -HALF_WIDTH, t), 0.32, HALF_LENGTH + 0.2);
  if (params.edge === 'left') return new THREE.Vector3(-HALF_WIDTH - 0.2, 0.32, THREE.MathUtils.lerp(HALF_LENGTH, -HALF_LENGTH, t));
  return new THREE.Vector3(HALF_WIDTH + 0.2, 0.32, THREE.MathUtils.lerp(-HALF_LENGTH, HALF_LENGTH, t));
}

function getBaseDirection(edge) {
  if (edge === 'near') return new THREE.Vector3(0, 0, 1);
  if (edge === 'far') return new THREE.Vector3(0, 0, -1);
  if (edge === 'left') return new THREE.Vector3(1, 0, 0);
  return new THREE.Vector3(-1, 0, 0);
}

function getLaunchVelocity(params) {
  const base = getBaseDirection(params.edge);
  const yaw = THREE.MathUtils.degToRad(params.direction);
  const horizontal = base.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), yaw).normalize();
  const angle = THREE.MathUtils.degToRad(params.launchAngle);
  const sceneSpeed = params.speed / 4.8;
  return new THREE.Vector3(
    horizontal.x * Math.cos(angle) * sceneSpeed,
    Math.sin(angle) * sceneSpeed,
    horizontal.z * Math.cos(angle) * sceneSpeed,
  );
}

function createTrajectory(params) {
  const start = getLaunchStart(params);
  const velocity = getLaunchVelocity(params);
  const gravity = 2.6;
  const points = [];

  for (let i = 0; i < 120; i += 1) {
    const time = i * 0.045;
    const point = start.clone().addScaledVector(velocity, time);
    point.y = Math.max(0.18, start.y + velocity.y * time - 0.5 * gravity * time * time);
    points.push(point);
    if (point.y <= 0.19 && i > 8) break;
  }

  return points;
}

function LaunchPreview({ params, launchTick }) {
  const ballRef = useRef(null);
  const startedAt = useRef(0);
  const trajectory = useMemo(() => createTrajectory(params), [params]);
  const curve = useMemo(() => new THREE.BufferGeometry().setFromPoints(trajectory), [trajectory]);

  useFrame(({ clock }) => {
    if (!ballRef.current) return;
    if (startedAt.current === 0) startedAt.current = clock.elapsedTime;
    const elapsed = (clock.elapsedTime - startedAt.current + launchTick * 0.001) % 3.4;
    const index = Math.min(trajectory.length - 1, Math.floor((elapsed / 3.4) * trajectory.length));
    ballRef.current.position.copy(trajectory[index]);
  });

  return (
    <group>
      <mesh ref={ballRef} castShadow>
        <sphereGeometry args={[0.22, 32, 32]} />
        <meshStandardMaterial color="#d9f24f" roughness={0.35} />
      </mesh>
      <line geometry={curve}>
        <lineBasicMaterial color="#d9f24f" transparent opacity={0.78} />
      </line>
      <mesh position={getLaunchStart(params)} castShadow>
        <sphereGeometry args={[0.14, 20, 20]} />
        <meshStandardMaterial color="#ff7a45" />
      </mesh>
    </group>
  );
}

function Scene({ params, launchTick }) {
  return (
    <Canvas shadows className="h-full w-full" style={{ position: 'absolute', inset: 0 }}>
      <PerspectiveCamera makeDefault position={[12, 14, 24]} fov={46} />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      <LaunchPreview params={params} launchTick={launchTick} />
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

function Field({ label, children, value }) {
  return (
    <label className="grid gap-2 text-sm text-stone-700">
      <span className="flex items-center justify-between">
        <span>{label}</span>
        {value ? <span className="font-medium text-stone-950">{value}</span> : null}
      </span>
      {children}
    </label>
  );
}

function App() {
  const [params, setParams] = useState(DEFAULT_PARAMS);
  const [launchTick, setLaunchTick] = useState(1);

  const updateParam = (key, value) => {
    setParams((current) => ({ ...current, [key]: value }));
  };

  const reset = () => {
    setParams(DEFAULT_PARAMS);
    setLaunchTick((value) => value + 1);
  };

  return (
    <main className="min-h-screen bg-[#f4f7f2] text-stone-950">
      <div className="grid min-h-screen grid-cols-1 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section className="relative h-[58vh] overflow-hidden border-b border-stone-300 bg-[#dbe7d1] lg:h-screen lg:border-b-0 lg:border-r">
          <Scene params={params} launchTick={launchTick} />
          <div className="pointer-events-none absolute left-5 top-5 rounded-md border border-white/55 bg-white/78 px-4 py-3 shadow-sm backdrop-blur">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Trophy size={17} />
              网球全景模拟
            </div>
            <p className="mt-1 text-xs text-stone-600">拖拽旋转，滚轮缩放，右键平移视角</p>
          </div>
        </section>

        <aside className="flex min-h-screen flex-col bg-[#fbfcf8]">
          <div className="border-b border-stone-200 px-6 py-5">
            <div className="flex items-center gap-2 text-base font-semibold">
              <SlidersHorizontal size={18} />
              发射参数
            </div>
            <p className="mt-1 text-sm text-stone-600">从球场边缘选择发球点，调节速度与方向。</p>
          </div>

          <div className="grid gap-6 px-6 py-6">
            <Field label="发射边缘">
              <select
                className="h-10 rounded-md border border-stone-300 bg-white px-3 text-sm outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
                value={params.edge}
                onChange={(event) => updateParam('edge', event.target.value)}
              >
                {EDGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="边缘位置" value={`${params.edgePosition}%`}>
              <input
                type="range"
                min="0"
                max="100"
                value={params.edgePosition}
                onChange={(event) => updateParam('edgePosition', Number(event.target.value))}
                className="accent-emerald-700"
              />
            </Field>

            <Field label="速度" value={`${params.speed} m/s`}>
              <input
                type="range"
                min="8"
                max="55"
                value={params.speed}
                onChange={(event) => updateParam('speed', Number(event.target.value))}
                className="accent-emerald-700"
              />
            </Field>

            <Field label="水平偏转" value={`${params.direction}°`}>
              <input
                type="range"
                min="-45"
                max="45"
                value={params.direction}
                onChange={(event) => updateParam('direction', Number(event.target.value))}
                className="accent-emerald-700"
              />
            </Field>

            <Field label="抛射角" value={`${params.launchAngle}°`}>
              <input
                type="range"
                min="0"
                max="35"
                value={params.launchAngle}
                onChange={(event) => updateParam('launchAngle', Number(event.target.value))}
                className="accent-emerald-700"
              />
            </Field>

            <div className="grid grid-cols-2 gap-3 pt-2">
              <button
                type="button"
                onClick={() => setLaunchTick((value) => value + 1)}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-md bg-emerald-700 px-3 text-sm font-semibold text-white transition hover:bg-emerald-800"
              >
                <Play size={16} />
                模拟
              </button>
              <button
                type="button"
                onClick={reset}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-md border border-stone-300 bg-white px-3 text-sm font-semibold text-stone-800 transition hover:bg-stone-100"
              >
                <RotateCcw size={16} />
                重置
              </button>
            </div>

            <div className="rounded-md border border-stone-200 bg-white p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
                <Zap size={16} />
                当前预览
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                <dt className="text-stone-500">边缘</dt>
                <dd className="text-right text-stone-900">{EDGE_OPTIONS.find((item) => item.value === params.edge)?.label}</dd>
                <dt className="text-stone-500">位置</dt>
                <dd className="text-right text-stone-900">{params.edgePosition}%</dd>
                <dt className="text-stone-500">速度</dt>
                <dd className="text-right text-stone-900">{params.speed} m/s</dd>
                <dt className="text-stone-500">偏转</dt>
                <dd className="text-right text-stone-900">{params.direction}°</dd>
              </dl>
            </div>
          </div>
        </aside>
      </div>
    </main>
  );
}

export default App;
