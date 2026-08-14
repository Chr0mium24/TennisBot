#!/usr/bin/env bun
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import * as THREE from 'three';
import {
  HALF_LENGTH,
  HALF_WIDTH,
  NET_CENTER_HEIGHT,
  SERVICE_LINE_Z,
  SINGLES_HALF_WIDTH,
} from '../packages/tennis-scene/src/court.ts';

interface LaunchParams {
  edge: 'near' | 'far' | 'left' | 'right';
  edgePosition: number;
  speed: number;
  direction: number;
  launchHeight: number;
}

interface ScenarioConfig {
  id: string;
  label: string;
  serveCount: number;
  fps: number;
  baselineM: number;
  rmsPx: number;
  noiseSeed: string;
}

interface Dataset {
  version: 1;
  generatedAt: string;
  cacheKey: string;
  config: ScenarioConfig;
  camera: {
    imageWidth: number;
    imageHeight: number;
    wideFovDeg: number;
    teleFovDeg: number;
    centerM: [number, number, number];
  };
  serves: ServeRecord[];
}

interface ServeRecord {
  index: number;
  params: LaunchParams;
  target: PlainVector;
  truthLanding: PlainVector;
  flightDuration: number;
  frames: FrameRecord[];
}

interface FrameRecord {
  frameId: number;
  time: number;
  truth: PlainVector;
  estimate: PlainVector | null;
  visibleBoth: boolean;
}

interface PlainVector {
  x: number;
  y: number;
  z: number;
}

interface PredictionRecord {
  time: number;
  landing: THREE.Vector3;
  errorM: number;
}

interface TrialEvaluation {
  serveIndex: number;
  predictionCount: number;
  firstPredictionTimeS: number | null;
  finalErrorM: number | null;
  medianErrorM: number | null;
  p90ErrorM: number | null;
  driftFromFirstM: number | null;
  maxStepDriftM: number | null;
}

interface AlgorithmSummary {
  scenarioId: string;
  algorithmId: string;
  algorithmLabel: string;
  recognizedServes: number;
  recognitionRate: number;
  firstPredictionStats: Stats;
  finalErrorStats: Stats;
  medianErrorStats: Stats;
  p90ErrorStats: Stats;
  driftStats: Stats;
  maxStepDriftStats: Stats;
}

interface RunSummary {
  generatedAt: string;
  runDir: string;
  datasets: Array<{
    scenarioId: string;
    label: string;
    cacheKey: string;
    path: string;
    reused: boolean;
  }>;
  summaries: AlgorithmSummary[];
}

interface Stats {
  n: number;
  mean: number | null;
  median: number | null;
  p90: number | null;
  max: number | null;
}

interface CameraMount {
  id: 'wide' | 'tele';
  fov: number;
  position: [number, number, number];
}

interface CameraPose {
  position: THREE.Vector3;
  forward: THREE.Vector3;
  right: THREE.Vector3;
  up: THREE.Vector3;
}

interface CameraProjection {
  x: number;
  y: number;
  nx: number;
  ny: number;
  depth: number;
  visible: boolean;
}

interface Detection {
  xPx: number;
  yPx: number;
}

interface CameraFeed {
  mount: CameraMount;
  pose: CameraPose;
  projection: CameraProjection;
  detection: Detection | null;
}

interface LsState {
  position: THREE.Vector3;
  velocity: THREE.Vector3;
  residualM: number;
  inliers: number;
}

interface KalmanState {
  x: number[];
  p: number[][];
  lastTime: number;
  seen: number;
}

type ProjectionMatrix = [
  [number, number, number, number],
  [number, number, number, number],
  [number, number, number, number],
];

type AlgorithmRunner = (serve: ServeRecord, scenario: ScenarioConfig) => PredictionRecord[];

const DEFAULT_PARAMS: LaunchParams = {
  edge: 'far',
  edgePosition: 18,
  speed: 45.4,
  direction: 18.7,
  launchHeight: 4.8,
};
const BALL_RADIUS = 0.18;
const GRAVITY = 2.6;
const CAMERA_IMAGE_SIZE = { width: 3840, height: 2160 } as const;
const WIDE_CAMERA_FOV = 96;
const TELE_CAMERA_FOV = 34;
const ASPECT = CAMERA_IMAGE_SIZE.width / CAMERA_IMAGE_SIZE.height;
const ROBOT = { position: new THREE.Vector3(0, 0, -5.8), yaw: 0 };
const CAMERA_CENTER: [number, number, number] = [0, 0.5, 0.48];
const NET_CLEARANCE = NET_CENTER_HEIGHT + BALL_RADIUS + 0.05;
const BASELINE_MARGIN = 0.45;
const SERVICE_BOX_MARGIN = 0.45;
const DATASET_DIR = path.resolve('runs/trajectory_prediction/datasets');
const RUNS_DIR = path.resolve('runs/trajectory_prediction/runs');
const REPORT_PATH = path.resolve('docs/trajectory_prediction_algorithm_report_20260615.md');

const SCENARIOS: ScenarioConfig[] = [
  {
    id: 'short_baseline_noisy_30fps',
    label: '2.8 cm baseline / 1 px RMS / 30 FPS failure control',
    serveCount: 120,
    fps: 30,
    baselineM: 0.028,
    rmsPx: 1,
    noiseSeed: 'trajectory-20260615-a',
  },
  {
    id: 'short_baseline_precise_30fps',
    label: '2.8 cm baseline / 0.001 px RMS / 30 FPS precision check',
    serveCount: 120,
    fps: 30,
    baselineM: 0.028,
    rmsPx: 0.001,
    noiseSeed: 'trajectory-20260615-a',
  },
  {
    id: 'minimum_candidate_20cm_01px_30fps',
    label: '20 cm baseline / 0.1 px RMS / 30 FPS minimum candidate',
    serveCount: 120,
    fps: 30,
    baselineM: 0.2,
    rmsPx: 0.1,
    noiseSeed: 'trajectory-20260615-a',
  },
  {
    id: 'recommended_50cm_01px_30fps',
    label: '50 cm baseline / 0.1 px RMS / 30 FPS recommended hardware check',
    serveCount: 120,
    fps: 30,
    baselineM: 0.5,
    rmsPx: 0.1,
    noiseSeed: 'trajectory-20260615-a',
  },
  {
    id: 'fps_compare_20cm_01px_60fps',
    label: '20 cm baseline / 0.1 px RMS / 60 FPS comparison',
    serveCount: 120,
    fps: 60,
    baselineM: 0.2,
    rmsPx: 0.1,
    noiseSeed: 'trajectory-20260615-a',
  },
];

const ALGORITHMS: Array<{ id: string; label: string; runner: AlgorithmRunner }> = [
  {
    id: 'two_frame',
    label: 'Two-frame velocity',
    runner: runTwoFrameVelocity,
  },
  {
    id: 'ls_fixed_g_w5',
    label: 'Sliding LS fixed gravity, window=5',
    runner: (serve) => runSlidingLeastSquares(serve, { windowSize: 5, minPoints: 4, weighted: false }),
  },
  {
    id: 'ls_fixed_g_w9',
    label: 'Sliding LS fixed gravity, window=9',
    runner: (serve) => runSlidingLeastSquares(serve, { windowSize: 9, minPoints: 5, weighted: false }),
  },
  {
    id: 'ls_fixed_g_300ms',
    label: 'Sliding LS fixed gravity, span=0.30s',
    runner: (serve) => runSlidingLeastSquares(serve, { windowSize: 24, maxAgeS: 0.3, minPoints: 5, weighted: false }),
  },
  {
    id: 'weighted_ls_fixed_g_w9',
    label: 'Weighted sliding LS fixed gravity, window=9',
    runner: (serve) => runSlidingLeastSquares(serve, { windowSize: 9, minPoints: 5, weighted: true }),
  },
  {
    id: 'weighted_ls_fixed_g_300ms',
    label: 'Weighted sliding LS fixed gravity, span=0.30s',
    runner: (serve) => runSlidingLeastSquares(serve, { windowSize: 24, maxAgeS: 0.3, minPoints: 5, weighted: true }),
  },
  {
    id: 'ransac_ls_fixed_g_w12',
    label: 'RANSAC LS fixed gravity, window=12',
    runner: (serve, scenario) => runRansacLeastSquares(serve, scenario, { windowSize: 12, minPoints: 6 }),
  },
  {
    id: 'ransac_ls_fixed_g_400ms',
    label: 'RANSAC LS fixed gravity, span=0.40s',
    runner: (serve, scenario) => runRansacLeastSquares(serve, scenario, { windowSize: 30, maxAgeS: 0.4, minPoints: 6 }),
  },
  {
    id: 'kalman_known_g',
    label: 'Kalman known gravity',
    runner: runKalmanKnownGravity,
  },
  {
    id: 'kalman_ls_init',
    label: 'Kalman known gravity, LS init',
    runner: runKalmanWithLsInit,
  },
];

async function main(): Promise<void> {
  const runStamp = makeRunStamp();
  const runDir = path.join(RUNS_DIR, runStamp);
  await mkdir(DATASET_DIR, { recursive: true });
  await mkdir(runDir, { recursive: true });

  const datasets: RunSummary['datasets'] = [];
  const summaries: AlgorithmSummary[] = [];

  for (const scenario of SCENARIOS) {
    const { dataset, path: datasetPath, reused } = await loadOrCreateDataset(scenario);
    datasets.push({
      scenarioId: scenario.id,
      label: scenario.label,
      cacheKey: dataset.cacheKey,
      path: datasetPath,
      reused,
    });

    for (const algorithm of ALGORITHMS) {
      const trials = dataset.serves.map((serve) => evaluateAlgorithm(serve, scenario, algorithm.runner));
      summaries.push(summarizeAlgorithm(dataset, algorithm.id, algorithm.label, trials));
    }
  }

  const runSummary: RunSummary = {
    generatedAt: new Date().toISOString(),
    runDir,
    datasets,
    summaries,
  };

  await writeFile(path.join(runDir, 'summary.json'), JSON.stringify(runSummary, null, 2), 'utf8');
  await writeFile(path.join(runDir, 'summary.csv'), renderSummaryCsv(summaries), 'utf8');
  await writeFile(REPORT_PATH, renderReport(runSummary), 'utf8');

  console.log(`Wrote ${REPORT_PATH}`);
  console.log(`Run data: ${runDir}`);
}

async function loadOrCreateDataset(scenario: ScenarioConfig): Promise<{ dataset: Dataset; path: string; reused: boolean }> {
  const cacheKey = datasetCacheKey(scenario);
  const datasetPath = path.join(DATASET_DIR, `${cacheKey}.json`);
  if (existsSync(datasetPath)) {
    const dataset = JSON.parse(await readFile(datasetPath, 'utf8')) as Dataset;
    return { dataset, path: datasetPath, reused: true };
  }

  const dataset = createDataset(scenario, cacheKey);
  await writeFile(datasetPath, JSON.stringify(dataset, null, 2), 'utf8');
  return { dataset, path: datasetPath, reused: false };
}

function datasetCacheKey(scenario: ScenarioConfig): string {
  const key = JSON.stringify({
    version: 1,
    scenario,
    camera: {
      image: CAMERA_IMAGE_SIZE,
      wideFov: WIDE_CAMERA_FOV,
      teleFov: TELE_CAMERA_FOV,
      center: CAMERA_CENTER,
    },
    physics: {
      gravity: GRAVITY,
      ballRadius: BALL_RADIUS,
    },
  });
  return `${scenario.id}_${createHash('sha256').update(key).digest('hex').slice(0, 12)}`;
}

function createDataset(scenario: ScenarioConfig, cacheKey: string): Dataset {
  const serves = createLegalServes(scenario.serveCount).map((serve) => createServeRecord(serve, scenario));
  return {
    version: 1,
    generatedAt: new Date().toISOString(),
    cacheKey,
    config: scenario,
    camera: {
      imageWidth: CAMERA_IMAGE_SIZE.width,
      imageHeight: CAMERA_IMAGE_SIZE.height,
      wideFovDeg: WIDE_CAMERA_FOV,
      teleFovDeg: TELE_CAMERA_FOV,
      centerM: CAMERA_CENTER,
    },
    serves,
  };
}

function createLegalServes(count: number): Array<{ index: number; params: LaunchParams; target: THREE.Vector3 }> {
  const rng = mulberry32(0x71a6ec15);
  const serves: Array<{ index: number; params: LaunchParams; target: THREE.Vector3 }> = [];

  for (let index = 0; index < count; index += 1) {
    const launchHeight = lerp(2.0, 4.8, rng());
    const serverSign = rng() < 0.5 ? -1 : 1;
    const serverX = serverSign * lerp(BASELINE_MARGIN, SINGLES_HALF_WIDTH - BASELINE_MARGIN, rng());
    const edgePosition = Number(xToFarEdgePosition(serverX).toFixed(2));
    const start = getLaunchStart({
      ...DEFAULT_PARAMS,
      edge: 'far',
      edgePosition,
      speed: 1,
      direction: 0,
      launchHeight,
    });
    const target = createLegalServiceTarget(start, launchHeight, -serverSign, rng);
    const flightTime = getHorizontalDropTime(launchHeight);
    const delta = target.clone().sub(start);
    const horizontalDistance = Math.hypot(delta.x, delta.z);
    const sceneSpeed = horizontalDistance / flightTime;
    const direction = THREE.MathUtils.radToDeg(Math.atan2(-delta.x, -delta.z));

    serves.push({
      index,
      params: {
        edge: 'far',
        edgePosition,
        speed: Number((sceneSpeed * 4.8).toFixed(3)),
        direction: Number(direction.toFixed(3)),
        launchHeight: Number(launchHeight.toFixed(3)),
      },
      target,
    });
  }

  return serves;
}

function createLegalServiceTarget(
  start: THREE.Vector3,
  launchHeight: number,
  targetSign: number,
  rng: () => number,
): THREE.Vector3 {
  const deepestZ = -SERVICE_LINE_Z + SERVICE_BOX_MARGIN;
  const shallowestZ = -getShallowestNetSafeDepth(start.z, launchHeight);
  const z = lerp(deepestZ, Math.min(shallowestZ, -SERVICE_BOX_MARGIN), rng());

  return new THREE.Vector3(
    targetSign * lerp(SERVICE_BOX_MARGIN, SINGLES_HALF_WIDTH - SERVICE_BOX_MARGIN, rng()),
    BALL_RADIUS,
    z,
  );
}

function createServeRecord(
  serve: { index: number; params: LaunchParams; target: THREE.Vector3 },
  scenario: ScenarioConfig,
): ServeRecord {
  const mounts = makeCameraMounts(scenario.baselineM);
  const start = getLaunchStart(serve.params);
  const velocity = getLaunchVelocity(serve.params);
  const flightDuration = getFlightDurationFrom(start, velocity);
  const truthLanding = predictLandingFromState(start, velocity);
  const frameDt = 1 / scenario.fps;
  const frames: FrameRecord[] = [];

  for (let frameId = 0; frameId <= Math.ceil(flightDuration / frameDt); frameId += 1) {
    const time = Number((frameId * frameDt).toFixed(6));
    const state = getProjectileStateFrom(start, velocity, time);
    const feeds = observeWithMounts(state.position, mounts, scenario, serve.index, frameId);
    const visibleBoth = feeds.filter((feed) => feed.detection && feed.projection.visible).length >= 2;
    const estimate = triangulate(feeds);
    frames.push({
      frameId,
      time,
      truth: vectorToPlain(state.position),
      estimate: estimate ? vectorToPlain(estimate) : null,
      visibleBoth,
    });
  }

  return {
    index: serve.index,
    params: serve.params,
    target: vectorToPlain(serve.target),
    truthLanding: vectorToPlain(truthLanding),
    flightDuration,
    frames,
  };
}

function observeWithMounts(
  ballPosition: THREE.Vector3,
  mounts: CameraMount[],
  scenario: ScenarioConfig,
  serveIndex: number,
  frameId: number,
): CameraFeed[] {
  return mounts.map((mount) => {
    const pose = getCameraPose(mount);
    const projection = projectToCamera(ballPosition, pose, mount.fov);
    const detection = makeDetection(projection, mount.id, scenario, serveIndex, frameId);
    return {
      mount,
      pose,
      projection: detection ? projectionFromDetection(detection, projection.depth) : projection,
      detection,
    };
  });
}

function makeDetection(
  projection: CameraProjection,
  cameraId: string,
  scenario: ScenarioConfig,
  serveIndex: number,
  frameId: number,
): Detection | null {
  if (!projection.visible) return null;
  const dx = gaussian(`${scenario.noiseSeed}:serve:${serveIndex}:frame:${frameId}:camera:${cameraId}:x`) * scenario.rmsPx;
  const dy = gaussian(`${scenario.noiseSeed}:serve:${serveIndex}:frame:${frameId}:camera:${cameraId}:y`) * scenario.rmsPx;
  const xPx = projection.x * CAMERA_IMAGE_SIZE.width + dx;
  const yPx = projection.y * CAMERA_IMAGE_SIZE.height + dy;
  if (
    xPx < 0 ||
    xPx > CAMERA_IMAGE_SIZE.width ||
    yPx < 0 ||
    yPx > CAMERA_IMAGE_SIZE.height
  ) {
    return null;
  }

  return { xPx, yPx };
}

function makeCameraMounts(baselineM: number): CameraMount[] {
  const half = baselineM / 2;
  return [
    { id: 'wide', fov: WIDE_CAMERA_FOV, position: [-half, CAMERA_CENTER[1], CAMERA_CENTER[2]] },
    { id: 'tele', fov: TELE_CAMERA_FOV, position: [half, CAMERA_CENTER[1], CAMERA_CENTER[2]] },
  ];
}

function getCameraPose(mount: CameraMount): CameraPose {
  const mountPosition = new THREE.Vector3(...mount.position);
  const rotatedOffset = rotateY(mountPosition, ROBOT.yaw);
  const basis = getCameraBasis(ROBOT.yaw, 0);
  return {
    position: ROBOT.position.clone().add(rotatedOffset),
    ...basis,
  };
}

function projectToCamera(point: THREE.Vector3, pose: CameraPose, fov: number): CameraProjection {
  const toPoint = point.clone().sub(pose.position);
  const depth = toPoint.dot(pose.forward);
  const horizontalFov = THREE.MathUtils.degToRad(fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  const nx = toPoint.dot(pose.right) / (Math.max(depth, 0.001) * Math.tan(horizontalFov / 2));
  const ny = toPoint.dot(pose.up) / (Math.max(depth, 0.001) * Math.tan(verticalFov / 2));

  return {
    x: 0.5 + nx * 0.5,
    y: 0.5 - ny * 0.5,
    nx,
    ny,
    depth,
    visible: depth > 0 && Math.abs(nx) <= 1 && Math.abs(ny) <= 1,
  };
}

function projectionFromDetection(detection: Detection, depth: number): CameraProjection {
  const x = detection.xPx / CAMERA_IMAGE_SIZE.width;
  const y = detection.yPx / CAMERA_IMAGE_SIZE.height;
  return {
    x,
    y,
    nx: (x - 0.5) * 2,
    ny: (0.5 - y) * 2,
    depth,
    visible: true,
  };
}

function triangulate(feeds: CameraFeed[]): THREE.Vector3 | null {
  const visible = feeds.filter((feed) => feed.detection && feed.projection.visible);
  if (visible.length < 2) return null;

  const rows: number[][] = [];
  const values: number[] = [];
  for (const feed of visible.slice(0, 2)) {
    const detection = feed.detection;
    if (!detection) continue;
    const projection = buildProjectionMatrix(feed.pose, feed.mount.fov);
    addTriangulationRow(rows, values, projection, 0, detection.xPx);
    addTriangulationRow(rows, values, projection, 1, detection.yPx);
  }

  const solved = solveLeastSquares3(rows, values);
  return solved ? new THREE.Vector3(solved[0], solved[1], solved[2]) : null;
}

function buildProjectionMatrix(pose: CameraPose, fov: number): ProjectionMatrix {
  const { fx, fy, cx, cy } = getIntrinsics(fov);
  const rowX = pose.right;
  const rowY = pose.up.clone().negate();
  const rowZ = pose.forward;
  const cameraCenter = pose.position;

  return [
    [
      fx * rowX.x + cx * rowZ.x,
      fx * rowX.y + cx * rowZ.y,
      fx * rowX.z + cx * rowZ.z,
      -(fx * rowX.dot(cameraCenter) + cx * rowZ.dot(cameraCenter)),
    ],
    [
      fy * rowY.x + cy * rowZ.x,
      fy * rowY.y + cy * rowZ.y,
      fy * rowY.z + cy * rowZ.z,
      -(fy * rowY.dot(cameraCenter) + cy * rowZ.dot(cameraCenter)),
    ],
    [rowZ.x, rowZ.y, rowZ.z, -rowZ.dot(cameraCenter)],
  ];
}

function addTriangulationRow(
  rows: number[][],
  values: number[],
  projection: ProjectionMatrix,
  imageAxis: 0 | 1,
  pixel: number,
): void {
  const pAxis = projection[imageAxis];
  const pDepth = projection[2];
  rows.push([
    pixel * pDepth[0] - pAxis[0],
    pixel * pDepth[1] - pAxis[1],
    pixel * pDepth[2] - pAxis[2],
  ]);
  values.push(pAxis[3] - pixel * pDepth[3]);
}

function evaluateAlgorithm(
  serve: ServeRecord,
  scenario: ScenarioConfig,
  runner: AlgorithmRunner,
): TrialEvaluation {
  const predictions = runner(serve, scenario);
  return summarizePredictions(serve.index, plainToVector(serve.truthLanding), predictions);
}

function runTwoFrameVelocity(serve: ServeRecord): PredictionRecord[] {
  const predictions: PredictionRecord[] = [];
  let lastEstimate: THREE.Vector3 | null = null;
  let lastTime: number | null = null;
  const truthLanding = plainToVector(serve.truthLanding);

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    const estimate = plainToVector(frame.estimate);
    if (lastEstimate && lastTime !== null) {
      const dt = Math.max(0.001, frame.time - lastTime);
      const velocity = estimate.clone().sub(lastEstimate).divideScalar(dt);
      const landing = predictLandingFromState(estimate, velocity);
      predictions.push({ time: frame.time, landing, errorM: distanceXZ(landing, truthLanding) });
    }
    lastEstimate = estimate;
    lastTime = frame.time;
  }

  return predictions;
}

function runSlidingLeastSquares(
  serve: ServeRecord,
  options: { windowSize: number; maxAgeS?: number; minPoints: number; weighted: boolean },
): PredictionRecord[] {
  const predictions: PredictionRecord[] = [];
  const history: Array<{ time: number; point: THREE.Vector3 }> = [];
  const truthLanding = plainToVector(serve.truthLanding);

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    history.push({ time: frame.time, point: plainToVector(frame.estimate) });
    const window = selectHistoryWindow(history, frame.time, options.windowSize, options.maxAgeS);
    if (window.length < options.minPoints) continue;
    const state = fitFixedGravity(window, options.weighted);
    if (!state) continue;
    const landing = predictLandingFromState(state.position, state.velocity);
    predictions.push({ time: frame.time, landing, errorM: distanceXZ(landing, truthLanding) });
  }

  return predictions;
}

function runRansacLeastSquares(
  serve: ServeRecord,
  scenario: ScenarioConfig,
  options: { windowSize: number; maxAgeS?: number; minPoints: number },
): PredictionRecord[] {
  const predictions: PredictionRecord[] = [];
  const history: Array<{ time: number; point: THREE.Vector3 }> = [];
  const truthLanding = plainToVector(serve.truthLanding);
  const thresholdM = Math.max(0.08, theoreticalDepthSigma(11.7, scenario.baselineM, scenario.rmsPx) * 1.25);

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    history.push({ time: frame.time, point: plainToVector(frame.estimate) });
    const window = selectHistoryWindow(history, frame.time, options.windowSize, options.maxAgeS);
    if (window.length < options.minPoints) continue;
    const state = fitRansacFixedGravity(window, thresholdM, `${scenario.id}:${serve.index}:${frame.frameId}`);
    if (!state) continue;
    const landing = predictLandingFromState(state.position, state.velocity);
    predictions.push({ time: frame.time, landing, errorM: distanceXZ(landing, truthLanding) });
  }

  return predictions;
}

function selectHistoryWindow(
  history: Array<{ time: number; point: THREE.Vector3 }>,
  currentTime: number,
  windowSize: number,
  maxAgeS: number | undefined,
): Array<{ time: number; point: THREE.Vector3 }> {
  const byCount = history.slice(-windowSize);
  if (maxAgeS === undefined) return byCount;
  return byCount.filter((sample) => currentTime - sample.time <= maxAgeS);
}

function runKalmanKnownGravity(serve: ServeRecord, scenario: ScenarioConfig): PredictionRecord[] {
  const predictions: PredictionRecord[] = [];
  const truthLanding = plainToVector(serve.truthLanding);
  let filter: KalmanState | null = null;

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    const measurement = plainToVector(frame.estimate);
    if (!filter) {
      filter = createKalmanState(measurement, frame.time, null);
    } else {
      predictKalman(filter, frame.time, scenario);
      updateKalman(filter, measurement, scenario);
    }
    filter.seen += 1;
    if (filter.seen < 4) continue;
    const landing = predictLandingFromState(
      new THREE.Vector3(filter.x[0], filter.x[1], filter.x[2]),
      new THREE.Vector3(filter.x[3], filter.x[4], filter.x[5]),
    );
    predictions.push({ time: frame.time, landing, errorM: distanceXZ(landing, truthLanding) });
  }

  return predictions;
}

function runKalmanWithLsInit(serve: ServeRecord, scenario: ScenarioConfig): PredictionRecord[] {
  const predictions: PredictionRecord[] = [];
  const truthLanding = plainToVector(serve.truthLanding);
  const history: Array<{ time: number; point: THREE.Vector3 }> = [];
  let filter: KalmanState | null = null;

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    const measurement = plainToVector(frame.estimate);
    history.push({ time: frame.time, point: measurement });

    if (!filter) {
      if (history.length < 5) continue;
      const init = fitFixedGravity(history.slice(-5), false);
      if (!init) continue;
      filter = createKalmanState(init.position, frame.time, init.velocity);
    } else {
      predictKalman(filter, frame.time, scenario);
      updateKalman(filter, measurement, scenario);
    }
    filter.seen += 1;
    if (filter.seen < 2) continue;
    const landing = predictLandingFromState(
      new THREE.Vector3(filter.x[0], filter.x[1], filter.x[2]),
      new THREE.Vector3(filter.x[3], filter.x[4], filter.x[5]),
    );
    predictions.push({ time: frame.time, landing, errorM: distanceXZ(landing, truthLanding) });
  }

  return predictions;
}

function fitFixedGravity(samples: Array<{ time: number; point: THREE.Vector3 }>, weighted: boolean): LsState | null {
  if (samples.length < 2) return null;
  const referenceTime = samples[samples.length - 1].time;
  const weights = samples.map((sample, index) => {
    if (!weighted) return 1;
    const age = referenceTime - sample.time;
    return Math.exp(-age / 0.18) * (0.6 + (index + 1) / samples.length);
  });
  const taus = samples.map((sample) => sample.time - referenceTime);
  const xFit = weightedLineFit(taus, samples.map((sample) => sample.point.x), weights);
  const zFit = weightedLineFit(taus, samples.map((sample) => sample.point.z), weights);
  const yValues = samples.map((sample, index) => sample.point.y + 0.5 * GRAVITY * taus[index] * taus[index]);
  const yFit = weightedLineFit(taus, yValues, weights);
  if (!xFit || !yFit || !zFit) return null;

  const position = new THREE.Vector3(xFit.intercept, yFit.intercept, zFit.intercept);
  const velocity = new THREE.Vector3(xFit.slope, yFit.slope, zFit.slope);
  const residualM = average(samples.map((sample) => trajectoryResidual(sample, referenceTime, position, velocity)));
  return { position, velocity, residualM, inliers: samples.length };
}

function fitRansacFixedGravity(
  samples: Array<{ time: number; point: THREE.Vector3 }>,
  thresholdM: number,
  seed: string,
): LsState | null {
  const fallback = fitFixedGravity(samples, false);
  if (samples.length < 6) return fallback;

  let best: LsState | null = null;
  let bestInliers: Array<{ time: number; point: THREE.Vector3 }> = [];
  const iterations = Math.min(42, samples.length * 5);

  for (let i = 0; i < iterations; i += 1) {
    const subset = pickSubset(samples, 4, `${seed}:ransac:${i}`);
    const model = fitFixedGravity(subset, false);
    if (!model) continue;
    const referenceTime = subset[subset.length - 1].time;
    const inliers = samples.filter((sample) => trajectoryResidual(sample, referenceTime, model.position, model.velocity) <= thresholdM);
    const refined = inliers.length >= 4 ? fitFixedGravity(inliers, false) : null;
    if (!refined) continue;

    if (
      !best ||
      inliers.length > bestInliers.length ||
      (inliers.length === bestInliers.length && refined.residualM < best.residualM)
    ) {
      best = refined;
      bestInliers = inliers;
    }
  }

  if (!best) return fallback;
  if (bestInliers.length < Math.max(4, Math.ceil(samples.length * 0.5))) return fallback;
  return best;
}

function trajectoryResidual(
  sample: { time: number; point: THREE.Vector3 },
  referenceTime: number,
  position: THREE.Vector3,
  velocity: THREE.Vector3,
): number {
  const dt = sample.time - referenceTime;
  const predicted = position.clone().addScaledVector(velocity, dt);
  predicted.y = position.y + velocity.y * dt - 0.5 * GRAVITY * dt * dt;
  return predicted.distanceTo(sample.point);
}

function weightedLineFit(xs: number[], ys: number[], weights: number[]): { intercept: number; slope: number } | null {
  let sw = 0;
  let sx = 0;
  let sy = 0;
  let sxx = 0;
  let sxy = 0;

  for (let i = 0; i < xs.length; i += 1) {
    const w = weights[i];
    sw += w;
    sx += w * xs[i];
    sy += w * ys[i];
    sxx += w * xs[i] * xs[i];
    sxy += w * xs[i] * ys[i];
  }

  const denom = sw * sxx - sx * sx;
  if (Math.abs(denom) < 1e-12) return null;
  const slope = (sw * sxy - sx * sy) / denom;
  const intercept = (sy - slope * sx) / sw;
  return { intercept, slope };
}

function createKalmanState(position: THREE.Vector3, time: number, velocity: THREE.Vector3 | null): KalmanState {
  return {
    x: [
      position.x,
      position.y,
      position.z,
      velocity?.x ?? 0,
      velocity?.y ?? 0,
      velocity?.z ?? 0,
    ],
    p: diagonal([0.08, 0.08, 0.08, velocity ? 0.5 : 25, velocity ? 0.5 : 25, velocity ? 0.5 : 25]),
    lastTime: time,
    seen: 0,
  };
}

function predictKalman(filter: KalmanState, time: number, scenario: ScenarioConfig): void {
  const dt = Math.max(0.001, time - filter.lastTime);
  const f = [
    [1, 0, 0, dt, 0, 0],
    [0, 1, 0, 0, dt, 0],
    [0, 0, 1, 0, 0, dt],
    [0, 0, 0, 1, 0, 0],
    [0, 0, 0, 0, 1, 0],
    [0, 0, 0, 0, 0, 1],
  ];
  const q = kalmanProcessNoise(dt, scenario);
  const next = multiplyMatrixVector(f, filter.x);
  next[1] -= 0.5 * GRAVITY * dt * dt;
  next[4] -= GRAVITY * dt;
  filter.x = next;
  filter.p = addMatrices(multiplyMatrices(multiplyMatrices(f, filter.p), transpose(f)), q);
  filter.lastTime = time;
}

function updateKalman(filter: KalmanState, measurement: THREE.Vector3, scenario: ScenarioConfig): void {
  const h = [
    [1, 0, 0, 0, 0, 0],
    [0, 1, 0, 0, 0, 0],
    [0, 0, 1, 0, 0, 0],
  ];
  const z = [measurement.x, measurement.y, measurement.z];
  const rStd = Math.max(0.015, theoreticalDepthSigma(11.7, scenario.baselineM, scenario.rmsPx) * 0.6);
  const r = diagonal([rStd * rStd, rStd * rStd, rStd * rStd]);
  const y = subtractVectors(z, multiplyMatrixVector(h, filter.x));
  const s = addMatrices(multiplyMatrices(multiplyMatrices(h, filter.p), transpose(h)), r);
  const sInv = invert3(s);
  if (!sInv) return;
  const k = multiplyMatrices(multiplyMatrices(filter.p, transpose(h)), sInv);
  filter.x = addVectors(filter.x, multiplyMatrixVector(k, y));
  const i = identity(6);
  filter.p = multiplyMatrices(subtractMatrices(i, multiplyMatrices(k, h)), filter.p);
}

function kalmanProcessNoise(dt: number, scenario: ScenarioConfig): number[][] {
  const accelerationStd = scenario.rmsPx >= 1 ? 2.5 : 0.45;
  const q = accelerationStd * accelerationStd;
  const dt2 = dt * dt;
  const dt3 = dt2 * dt;
  const dt4 = dt2 * dt2;
  const axis = [
    [0.25 * dt4 * q, 0.5 * dt3 * q],
    [0.5 * dt3 * q, dt2 * q],
  ];
  return [
    [axis[0][0], 0, 0, axis[0][1], 0, 0],
    [0, axis[0][0], 0, 0, axis[0][1], 0],
    [0, 0, axis[0][0], 0, 0, axis[0][1]],
    [axis[1][0], 0, 0, axis[1][1], 0, 0],
    [0, axis[1][0], 0, 0, axis[1][1], 0],
    [0, 0, axis[1][0], 0, 0, axis[1][1]],
  ];
}

function summarizePredictions(
  serveIndex: number,
  truthLanding: THREE.Vector3,
  predictions: PredictionRecord[],
): TrialEvaluation {
  if (!predictions.length) {
    return {
      serveIndex,
      predictionCount: 0,
      firstPredictionTimeS: null,
      finalErrorM: null,
      medianErrorM: null,
      p90ErrorM: null,
      driftFromFirstM: null,
      maxStepDriftM: null,
    };
  }

  const errors = predictions.map((prediction) => prediction.errorM);
  return {
    serveIndex,
    predictionCount: predictions.length,
    firstPredictionTimeS: predictions[0].time,
    finalErrorM: distanceXZ(predictions[predictions.length - 1].landing, truthLanding),
    medianErrorM: percentile(errors, 50),
    p90ErrorM: percentile(errors, 90),
    driftFromFirstM: maxDriftFromFirst(predictions),
    maxStepDriftM: maxStepDrift(predictions),
  };
}

function summarizeAlgorithm(
  dataset: Dataset,
  algorithmId: string,
  algorithmLabel: string,
  trials: TrialEvaluation[],
): AlgorithmSummary {
  const recognized = trials.filter((trial) => trial.predictionCount > 0);
  return {
    scenarioId: dataset.config.id,
    algorithmId,
    algorithmLabel,
    recognizedServes: recognized.length,
    recognitionRate: recognized.length / dataset.serves.length,
    firstPredictionStats: statsNotNull(recognized.map((trial) => trial.firstPredictionTimeS)),
    finalErrorStats: statsNotNull(recognized.map((trial) => trial.finalErrorM)),
    medianErrorStats: statsNotNull(recognized.map((trial) => trial.medianErrorM)),
    p90ErrorStats: statsNotNull(recognized.map((trial) => trial.p90ErrorM)),
    driftStats: statsNotNull(recognized.map((trial) => trial.driftFromFirstM)),
    maxStepDriftStats: statsNotNull(recognized.map((trial) => trial.maxStepDriftM)),
  };
}

function renderSummaryCsv(summaries: AlgorithmSummary[]): string {
  const rows = [
    [
      'scenario_id',
      'algorithm_id',
      'recognized_serves',
      'recognition_rate',
      'first_prediction_median_s',
      'final_error_median_m',
      'final_error_p90_m',
      'drift_median_m',
      'drift_p90_m',
      'max_step_drift_p90_m',
    ].join(','),
  ];

  for (const summary of summaries) {
    rows.push([
      summary.scenarioId,
      summary.algorithmId,
      summary.recognizedServes,
      formatNumber(summary.recognitionRate, 4),
      formatNullable(summary.firstPredictionStats.median, 4),
      formatNullable(summary.finalErrorStats.median, 4),
      formatNullable(summary.finalErrorStats.p90, 4),
      formatNullable(summary.driftStats.median, 4),
      formatNullable(summary.driftStats.p90, 4),
      formatNullable(summary.maxStepDriftStats.p90, 4),
    ].join(','));
  }

  return `${rows.join('\n')}\n`;
}

function renderReport(run: RunSummary): string {
  return `# 轨迹预测算法可行性实验报告 - 2026-06-15

## 技术结论

本轮实验用同一批可缓存仿真观测数据比较了 two-frame、滑动窗口最小二乘、加权最小
二乘、RANSAC 最小二乘、Kalman 和 LS 初始化 Kalman。数据保存在
\`${run.runDir}\`，同一配置的数据集会复用 \`runs/trajectory_prediction/datasets/\`
中的缓存文件，不会每次重新生成。

${renderTechnicalSummary(run)}

## 论文依据

${renderSourceTable()}

## 数据集缓存

${renderDatasetTable(run)}

## 算法对比结果

${renderScenarioTables(run)}

## 方法说明

- \`Two-frame velocity\`：当前前端算法，只用最近两帧三角测量点差分估计速度。
- \`Sliding LS fixed gravity\`：最近 N 个三角测量点拟合固定重力抛物线。
- \`Weighted sliding LS\`：同 LS，但新帧权重更高，降低滞后。
- \`RANSAC LS\`：在滑动窗口内抽样拟合并剔除离群点，再做 LS。
- \`Kalman known gravity\`：6 维状态 \`[x,y,z,vx,vy,vz]\`，重力是已知控制项。
- \`Kalman LS init\`：前 5 个点用 LS 初始化速度，再进入 Kalman。

## 限制

这次仿真仍然是无空气阻力、无旋转、无真实 YOLO 漏检/误检的前端数据。它可以回答
“多帧算法能否抑制两帧差分的漂移”，还不能证明真实网球场已经可用。真实落地前还要
加入真实 YOLO 检测、双目时间同步误差、标定残差、空气阻力和旋转。
`;
}

function renderTechnicalSummary(run: RunSummary): string {
  const minimumScenario = getScenarioSummary(run, 'minimum_candidate_20cm_01px_30fps');
  const recommendedScenario = getScenarioSummary(run, 'recommended_50cm_01px_30fps');
  const shortScenario = getScenarioSummary(run, 'short_baseline_noisy_30fps');
  const shortPreciseScenario = getScenarioSummary(run, 'short_baseline_precise_30fps');
  const fpsScenario = getScenarioSummary(run, 'fps_compare_20cm_01px_60fps');
  const minimumTwoFrame = minimumScenario.find((summary) => summary.algorithmId === 'two_frame');
  const minimumBest = bestBy(minimumScenario, (summary) => summary.finalErrorStats.median);
  const recommendedBestDrift = bestBy(recommendedScenario, (summary) => summary.driftStats.median);
  const shortBestDrift = bestBy(shortScenario, (summary) => summary.driftStats.median);
  const shortPreciseBest = bestBy(shortPreciseScenario, (summary) => summary.finalErrorStats.median);
  const shortPreciseBestDrift = bestBy(shortPreciseScenario, (summary) => summary.driftStats.median);
  const fpsBest = bestBy(fpsScenario, (summary) => summary.finalErrorStats.median);

  return `- **当前 two-frame 算法不适合作为真实接球预测核心。** 在 \`20 cm / 0.1 px / 30 FPS\` 场景下，two-frame 最终误差中位数为 \`${formatNullable(minimumTwoFrame?.finalErrorStats.median ?? null, 4)} m\`，但漂移中位数达到 \`${formatNullable(minimumTwoFrame?.driftStats.median ?? null, 4)} m\`。
- **首选落地候选是固定重力多帧 LS / RANSAC LS。** 同一 \`20 cm / 0.1 px / 30 FPS\` 场景下，最佳最终误差为 ${minimumBest?.algorithmLabel ?? 'n/a'}，中位数 \`${formatNullable(minimumBest?.finalErrorStats.median ?? null, 4)} m\`；RANSAC/LS 的漂移约为分米到米级，明显低于 two-frame。
- **真实硬件更建议 50 cm baseline + <0.1 px 级标定/检测。** \`50 cm / 0.1 px / 30 FPS\` 下，最低漂移方案为 ${recommendedBestDrift?.algorithmLabel ?? 'n/a'}，漂移中位数 \`${formatNullable(recommendedBestDrift?.driftStats.median ?? null, 4)} m\`。
- **2.8 cm / 1 px 即使换算法也不够稳。** 该失败对照下最低漂移算法为 ${shortBestDrift?.algorithmLabel ?? 'n/a'}，漂移中位数仍为 \`${formatNullable(shortBestDrift?.driftStats.median ?? null, 4)} m\`，说明硬件几何和检测精度必须先达标。
- **2.8 cm 如果达到 0.001 px RMS，仿真里可以救回最终落点，但漂移仍要看多帧算法。** \`2.8 cm / 0.001 px / 30 FPS\` 下，最佳最终误差为 ${shortPreciseBest?.algorithmLabel ?? 'n/a'}，中位数 \`${formatNullable(shortPreciseBest?.finalErrorStats.median ?? null, 4)} m\`；最低漂移为 ${shortPreciseBestDrift?.algorithmLabel ?? 'n/a'}，中位数 \`${formatNullable(shortPreciseBestDrift?.driftStats.median ?? null, 4)} m\`。
- **30 FPS 可以测试可行性，但窗口要按时间设计。** 60 FPS 对比中，最佳最终误差为 ${fpsBest?.algorithmLabel ?? 'n/a'}，中位数 \`${formatNullable(fpsBest?.finalErrorStats.median ?? null, 4)} m\`；高帧率如果还用固定 5/9 帧窗口，时间跨度会变短，漂移反而可能增加。`;
}

function renderSourceTable(): string {
  return `| 来源 | 本地文件 | 对实验设计的影响 |
| --- | --- | --- |
| Yang et al. 2023, [Ball tracking and trajectory prediction system for tennis robots](https://academic.oup.com/jcde/article/10/3/1176/7197436) | OUP PDF 下载 403，使用开放网页全文 | tennis robot 场景下采用 stereo vision + 运动方程预测 bound position，作为本项目目标量级参考 |
| Fazio et al. 2018, [Tennis Ball Tracking: 3D Trajectory Estimation using Smartphone Videos](https://web.stanford.edu/class/ee367/Winter2018/fazio_fisher_fujinami_ee367_win18_report.pdf) | \`docs/references/trajectory_prediction/fazio_2018_tennis_ball_tracking_stereo_smartphones.pdf\` | 支持“短基线和标定误差会限制 3D 轨迹”的实验假设 |
| Tamaki and Saito 2013, [Reconstruction of 3D Trajectories for Performance Analysis in Table Tennis](https://openaccess.thecvf.com/content_cvpr_workshops_2013/W19/html/Tamaki_Reconstruction_of_3D_2013_CVPR_paper.html) | \`docs/references/trajectory_prediction/tamaki_2013_table_tennis_3d_trajectory_reconstruction.pdf\` | 支持用几何/轨迹约束对抗缺帧和测量失败 |
| Achterhold et al. 2023, [Black-Box vs. Gray-Box](https://proceedings.mlr.press/v211/achterhold23a.html) | \`docs/references/trajectory_prediction/achterhold_2023_gray_box_table_tennis_prediction.pdf\` | 支持优先测试物理先验 + EKF/学习参数，而不是纯黑盒 |
| Bhise et al. 2020, [Target State Estimation and Prediction for High Speed Interception](https://arxiv.org/abs/2010.02512) | \`docs/references/trajectory_prediction/bhise_2020_high_speed_interception_ekf.pdf\` | 支持高速拦截中使用 EKF 融合视觉观测和运动模型 |`;
}

function getScenarioSummary(run: RunSummary, scenarioId: string): AlgorithmSummary[] {
  return run.summaries.filter((summary) => summary.scenarioId === scenarioId);
}

function bestBy(
  summaries: AlgorithmSummary[],
  pick: (summary: AlgorithmSummary) => number | null,
): AlgorithmSummary | null {
  const ranked = summaries
    .filter((summary) => summary.recognizedServes > 0 && pick(summary) !== null)
    .sort((a, b) => (pick(a) ?? Number.POSITIVE_INFINITY) - (pick(b) ?? Number.POSITIVE_INFINITY));
  return ranked[0] ?? null;
}

function renderDatasetTable(run: RunSummary): string {
  const rows = [
    '| 场景 | 缓存 | 是否复用 | 数据路径 |',
    '| --- | --- | ---: | --- |',
  ];

  for (const dataset of run.datasets) {
    rows.push(`| ${dataset.label} | \`${dataset.cacheKey}\` | ${dataset.reused ? '是' : '否'} | \`${dataset.path}\` |`);
  }

  return rows.join('\n');
}

function renderScenarioTables(run: RunSummary): string {
  return SCENARIOS.map((scenario) => {
    const summaries = run.summaries
      .filter((summary) => summary.scenarioId === scenario.id)
      .sort(compareAlgorithmSummary);
    const rows = [
      `### ${scenario.label}`,
      '',
      '| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |',
      '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ];

    for (const summary of summaries) {
      rows.push(
        `| ${summary.algorithmLabel} | ${summary.recognizedServes}/${scenario.serveCount} | ${formatNullable(summary.firstPredictionStats.median, 3)} s | ${formatNullable(summary.finalErrorStats.median, 4)} m | ${formatNullable(summary.finalErrorStats.p90, 4)} m | ${formatNullable(summary.driftStats.median, 4)} m | ${formatNullable(summary.driftStats.p90, 4)} m | ${formatNullable(summary.maxStepDriftStats.p90, 4)} m |`,
      );
    }

    return rows.join('\n');
  }).join('\n\n');
}

function compareAlgorithmSummary(a: AlgorithmSummary, b: AlgorithmSummary): number {
  const finalDelta = (a.finalErrorStats.median ?? Number.POSITIVE_INFINITY) - (b.finalErrorStats.median ?? Number.POSITIVE_INFINITY);
  if (Math.abs(finalDelta) > 1e-9) return finalDelta;
  return (a.driftStats.median ?? Number.POSITIVE_INFINITY) - (b.driftStats.median ?? Number.POSITIVE_INFINITY);
}

function statsNotNull(values: Array<number | null>): Stats {
  return stats(values.filter((value): value is number => value !== null && Number.isFinite(value)));
}

function stats(values: number[]): Stats {
  if (!values.length) return { n: 0, mean: null, median: null, p90: null, max: null };
  return {
    n: values.length,
    mean: average(values),
    median: percentile(values, 50),
    p90: percentile(values, 90),
    max: Math.max(...values),
  };
}

function percentile(values: number[], p: number): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1));
  return sorted[index];
}

function maxDriftFromFirst(predictions: PredictionRecord[]): number | null {
  if (!predictions.length) return null;
  const first = predictions[0].landing;
  return Math.max(...predictions.map((prediction) => distanceXZ(prediction.landing, first)));
}

function maxStepDrift(predictions: PredictionRecord[]): number | null {
  if (predictions.length < 2) return null;
  return Math.max(...predictions.slice(1).map((prediction, index) => distanceXZ(prediction.landing, predictions[index].landing)));
}

function theoreticalDepthSigma(depthM: number, baselineM: number, rmsPx: number): number {
  const wideFx = getIntrinsics(WIDE_CAMERA_FOV).fx;
  const teleFx = getIntrinsics(TELE_CAMERA_FOV).fx;
  const sigmaQ = rmsPx * Math.sqrt(1 / (wideFx * wideFx) + 1 / (teleFx * teleFx));
  return (depthM * depthM * sigmaQ) / baselineM;
}

function getIntrinsics(fov: number): { fx: number; fy: number; cx: number; cy: number } {
  const horizontalFov = THREE.MathUtils.degToRad(fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  return {
    fx: CAMERA_IMAGE_SIZE.width / (2 * Math.tan(horizontalFov / 2)),
    fy: CAMERA_IMAGE_SIZE.height / (2 * Math.tan(verticalFov / 2)),
    cx: CAMERA_IMAGE_SIZE.width / 2,
    cy: CAMERA_IMAGE_SIZE.height / 2,
  };
}

function solveLeastSquares3(rows: number[][], values: number[]): [number, number, number] | null {
  if (rows.length < 3) return null;
  const normal = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ];
  const rhs = [0, 0, 0];

  for (let rowIndex = 0; rowIndex < rows.length; rowIndex += 1) {
    const row = rows[rowIndex];
    for (let i = 0; i < 3; i += 1) {
      rhs[i] += row[i] * values[rowIndex];
      for (let j = 0; j < 3; j += 1) {
        normal[i][j] += row[i] * row[j];
      }
    }
  }

  return solve3x3(normal, rhs);
}

function solve3x3(matrix: number[][], values: number[]): [number, number, number] | null {
  const augmented = matrix.map((row, index) => [...row, values[index]]);

  for (let column = 0; column < 3; column += 1) {
    let pivot = column;
    for (let row = column + 1; row < 3; row += 1) {
      if (Math.abs(augmented[row][column]) > Math.abs(augmented[pivot][column])) pivot = row;
    }

    if (Math.abs(augmented[pivot][column]) < 1e-9) return null;
    [augmented[column], augmented[pivot]] = [augmented[pivot], augmented[column]];

    const pivotValue = augmented[column][column];
    for (let col = column; col < 4; col += 1) augmented[column][col] /= pivotValue;

    for (let row = 0; row < 3; row += 1) {
      if (row === column) continue;
      const factor = augmented[row][column];
      for (let col = column; col < 4; col += 1) augmented[row][col] -= factor * augmented[column][col];
    }
  }

  return [augmented[0][3], augmented[1][3], augmented[2][3]];
}

function invert3(matrix: number[][]): number[][] | null {
  const augmented = matrix.map((row, index) => [
    ...row,
    index === 0 ? 1 : 0,
    index === 1 ? 1 : 0,
    index === 2 ? 1 : 0,
  ]);

  for (let column = 0; column < 3; column += 1) {
    let pivot = column;
    for (let row = column + 1; row < 3; row += 1) {
      if (Math.abs(augmented[row][column]) > Math.abs(augmented[pivot][column])) pivot = row;
    }
    if (Math.abs(augmented[pivot][column]) < 1e-12) return null;
    [augmented[column], augmented[pivot]] = [augmented[pivot], augmented[column]];
    const pivotValue = augmented[column][column];
    for (let col = 0; col < 6; col += 1) augmented[column][col] /= pivotValue;
    for (let row = 0; row < 3; row += 1) {
      if (row === column) continue;
      const factor = augmented[row][column];
      for (let col = 0; col < 6; col += 1) augmented[row][col] -= factor * augmented[column][col];
    }
  }

  return augmented.map((row) => row.slice(3, 6));
}

function multiplyMatrices(a: number[][], b: number[][]): number[][] {
  const rows = a.length;
  const cols = b[0].length;
  const inner = b.length;
  const out = Array.from({ length: rows }, () => Array.from({ length: cols }, () => 0));
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      for (let k = 0; k < inner; k += 1) out[r][c] += a[r][k] * b[k][c];
    }
  }
  return out;
}

function multiplyMatrixVector(matrix: number[][], vector: number[]): number[] {
  return matrix.map((row) => row.reduce((sum, value, index) => sum + value * vector[index], 0));
}

function transpose(matrix: number[][]): number[][] {
  return matrix[0].map((_, column) => matrix.map((row) => row[column]));
}

function addMatrices(a: number[][], b: number[][]): number[][] {
  return a.map((row, r) => row.map((value, c) => value + b[r][c]));
}

function subtractMatrices(a: number[][], b: number[][]): number[][] {
  return a.map((row, r) => row.map((value, c) => value - b[r][c]));
}

function addVectors(a: number[], b: number[]): number[] {
  return a.map((value, index) => value + b[index]);
}

function subtractVectors(a: number[], b: number[]): number[] {
  return a.map((value, index) => value - b[index]);
}

function identity(size: number): number[][] {
  return Array.from({ length: size }, (_, row) => Array.from({ length: size }, (_unused, col) => (row === col ? 1 : 0)));
}

function diagonal(values: number[]): number[][] {
  return values.map((value, row) => values.map((_unused, col) => (row === col ? value : 0)));
}

function pickSubset<T>(values: T[], count: number, seed: string): T[] {
  const picks = new Set<number>();
  let attempt = 0;
  while (picks.size < Math.min(count, values.length) && attempt < 200) {
    picks.add(Math.floor(seededUnit(`${seed}:${attempt}`) * values.length));
    attempt += 1;
  }
  return [...picks].sort((a, b) => a - b).map((index) => values[index]);
}

function getLaunchStart(params: LaunchParams): THREE.Vector3 {
  const t = params.edgePosition / 100;
  const y = Math.max(BALL_RADIUS + 0.01, params.launchHeight);

  if (params.edge === 'near') {
    return new THREE.Vector3(THREE.MathUtils.lerp(-HALF_WIDTH, HALF_WIDTH, t), y, -HALF_LENGTH - 0.2);
  }

  if (params.edge === 'far') {
    return new THREE.Vector3(THREE.MathUtils.lerp(HALF_WIDTH, -HALF_WIDTH, t), y, HALF_LENGTH + 0.2);
  }

  if (params.edge === 'left') {
    return new THREE.Vector3(-HALF_WIDTH - 0.2, y, THREE.MathUtils.lerp(HALF_LENGTH, -HALF_LENGTH, t));
  }

  return new THREE.Vector3(HALF_WIDTH + 0.2, y, THREE.MathUtils.lerp(-HALF_LENGTH, HALF_LENGTH, t));
}

function getBaseDirection(edge: LaunchParams['edge']): THREE.Vector3 {
  if (edge === 'near') return new THREE.Vector3(0, 0, 1);
  if (edge === 'far') return new THREE.Vector3(0, 0, -1);
  if (edge === 'left') return new THREE.Vector3(1, 0, 0);
  return new THREE.Vector3(-1, 0, 0);
}

function getLaunchVelocity(params: LaunchParams): THREE.Vector3 {
  const base = getBaseDirection(params.edge);
  const yaw = THREE.MathUtils.degToRad(params.direction);
  const horizontal = base.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), yaw).normalize();
  const sceneSpeed = params.speed / 4.8;

  return new THREE.Vector3(
    horizontal.x * sceneSpeed,
    0,
    horizontal.z * sceneSpeed,
  );
}

function getFlightDurationFrom(start: THREE.Vector3, velocity: THREE.Vector3, groundY: number = BALL_RADIUS): number {
  return solveGroundTime(start.y, velocity.y, groundY);
}

function getProjectileStateFrom(
  start: THREE.Vector3,
  velocity: THREE.Vector3,
  time: number,
): { position: THREE.Vector3; velocity: THREE.Vector3; landed: boolean; flightDuration: number } {
  const flightDuration = getFlightDurationFrom(start, velocity);
  const clampedTime = Math.min(Math.max(time, 0), flightDuration);
  const position = start.clone().addScaledVector(velocity, clampedTime);

  position.y = Math.max(
    BALL_RADIUS,
    start.y + velocity.y * clampedTime - 0.5 * GRAVITY * clampedTime * clampedTime,
  );

  return {
    position,
    velocity: new THREE.Vector3(
      velocity.x,
      velocity.y - GRAVITY * clampedTime,
      velocity.z,
    ),
    landed: time >= flightDuration,
    flightDuration,
  };
}

function predictLandingFromState(position: THREE.Vector3, velocity: THREE.Vector3): THREE.Vector3 {
  const time = solveGroundTime(position.y, velocity.y, BALL_RADIUS);
  const landing = position.clone().addScaledVector(velocity, time);
  landing.y = BALL_RADIUS;
  return clampCourtPoint(landing);
}

function solveGroundTime(y: number, vy: number, groundY: number): number {
  const a = -0.5 * GRAVITY;
  const b = vy;
  const c = y - groundY;
  const discriminant = Math.max(0, b * b - 4 * a * c);
  const rootA = (-b - Math.sqrt(discriminant)) / (2 * a);
  const rootB = (-b + Math.sqrt(discriminant)) / (2 * a);
  return Math.max(rootA, rootB, 0.01);
}

function clampCourtPoint(point: THREE.Vector3): THREE.Vector3 {
  point.x = THREE.MathUtils.clamp(point.x, -HALF_WIDTH, HALF_WIDTH);
  point.z = THREE.MathUtils.clamp(point.z, -HALF_LENGTH, HALF_LENGTH);
  return point;
}

function getHorizontalDropTime(launchHeight: number): number {
  const height = Math.max(BALL_RADIUS + 0.01, launchHeight);
  return Math.sqrt((2 * (height - BALL_RADIUS)) / GRAVITY);
}

function getShallowestNetSafeDepth(startZ: number, launchHeight: number): number {
  const height = Math.max(NET_CLEARANCE + 0.01, launchHeight);
  const maxNetFraction = Math.sqrt((height - NET_CLEARANCE) / (height - BALL_RADIUS));
  const depth = startZ / maxNetFraction - startZ;
  return THREE.MathUtils.clamp(depth, SERVICE_BOX_MARGIN, SERVICE_LINE_Z - SERVICE_BOX_MARGIN);
}

function xToFarEdgePosition(x: number): number {
  return ((HALF_WIDTH - x) / (2 * HALF_WIDTH)) * 100;
}

function getCameraBasis(yaw: number, pitch: number): { forward: THREE.Vector3; right: THREE.Vector3; up: THREE.Vector3 } {
  const forward = new THREE.Vector3(
    Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    Math.cos(yaw) * Math.cos(pitch),
  ).normalize();
  const right = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw)).normalize();
  const up = forward.clone().cross(right).normalize();
  return { forward, right, up };
}

function rotateY(vector: THREE.Vector3, yaw: number): THREE.Vector3 {
  return new THREE.Vector3(
    vector.x * Math.cos(yaw) + vector.z * Math.sin(yaw),
    vector.y,
    -vector.x * Math.sin(yaw) + vector.z * Math.cos(yaw),
  );
}

function plainToVector(value: PlainVector): THREE.Vector3 {
  return new THREE.Vector3(value.x, value.y, value.z);
}

function vectorToPlain(value: THREE.Vector3): PlainVector {
  return {
    x: Number(value.x.toFixed(6)),
    y: Number(value.y.toFixed(6)),
    z: Number(value.z.toFixed(6)),
  };
}

function distanceXZ(a: THREE.Vector3, b: THREE.Vector3): number {
  return Math.hypot(a.x - b.x, a.z - b.z);
}

function average(values: number[]): number {
  return values.reduce((sum, value) => sum + value, 0) / Math.max(values.length, 1);
}

function gaussian(seed: string): number {
  const u1 = Math.max(1e-9, seededUnit(seed + ':a'));
  const u2 = seededUnit(seed + ':b');
  return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
}

function seededUnit(seed: string): number {
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  hash += hash << 13;
  hash ^= hash >>> 7;
  hash += hash << 3;
  hash ^= hash >>> 17;
  hash += hash << 5;
  return (hash >>> 0) / 4294967296;
}

function mulberry32(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state += 0x6d2b79f5;
    let value = state;
    value = Math.imul(value ^ (value >>> 15), value | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

function lerp(min: number, max: number, t: number): number {
  return min + (max - min) * t;
}

function formatNullable(value: number | null, digits: number): string {
  return value === null ? 'n/a' : formatNumber(value, digits);
}

function formatNumber(value: number, digits: number): string {
  return value.toFixed(digits).replace(/(?:\.0+|(?<digits>\.\d*?)0+)$/, '$<digits>');
}

function makeRunStamp(): string {
  const now = new Date();
  const pad = (value: number): string => String(value).padStart(2, '0');
  return [
    now.getFullYear(),
    pad(now.getMonth() + 1),
    pad(now.getDate()),
    '_',
    pad(now.getHours()),
    pad(now.getMinutes()),
    pad(now.getSeconds()),
  ].join('');
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
