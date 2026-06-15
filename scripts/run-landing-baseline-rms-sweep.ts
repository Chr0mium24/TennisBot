#!/usr/bin/env bun
import { writeFile } from 'node:fs/promises';
import path from 'node:path';
import * as THREE from 'three';
import {
  BALL_RADIUS,
  CAMERA_IMAGE_SIZE,
  DEFAULT_PARAMS,
  GRAVITY,
} from '../apps/tennisweb/src/constants/simulation.ts';
import {
  getFlightDurationFrom,
  getLaunchStart,
  getLaunchVelocity,
  getProjectileStateFrom,
  predictLandingFromState,
} from '../apps/tennisweb/src/utils/physics.ts';
import {
  HALF_WIDTH,
  NET_CENTER_HEIGHT,
  SERVICE_LINE_Z,
  SINGLES_HALF_WIDTH,
} from '../packages/tennis-scene/src/court.ts';
import type { LaunchParams } from '../apps/tennisweb/src/types.ts';

interface CameraMount {
  id: 'wide' | 'tele';
  label: string;
  fov: number;
  yaw: number;
  pitch: number;
  position: [number, number, number];
}

interface CameraPose {
  position: THREE.Vector3;
  yaw: number;
  pitch: number;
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
  centerErrorPx: number;
}

interface CameraFeed {
  mount: CameraMount;
  pose: CameraPose;
  projection: CameraProjection;
  detection: Detection | null;
}

interface ServeCase {
  index: number;
  params: LaunchParams;
  target: THREE.Vector3;
}

interface PredictionSample {
  time: number;
  prediction: THREE.Vector3;
  errorM: number;
}

interface TrialResult {
  serve: ServeCase;
  truthLanding: THREE.Vector3;
  flightDuration: number;
  totalFrames: number;
  visibleBothFrames: number;
  estimatedFrames: number;
  predictionFrames: number;
  firstEstimateAt: number | null;
  firstVelocityAt: number | null;
  finalErrorM: number | null;
  meanErrorM: number | null;
  driftFromFirstM: number | null;
  maxStepDriftM: number | null;
  depthSamples: DepthSample[];
}

interface DepthSample {
  trueDepthM: number;
  estimatedDepthM: number;
  absDepthErrorM: number;
  trueDistanceM: number;
  estimatedErrorM: number;
}

interface GroupSummary {
  baselineM: number;
  baselineCm: number;
  rmsPx: number;
  recognizedServes: number;
  recognitionRate: number;
  estimatedFrameStats: Stats;
  finalErrorStats: Stats;
  meanErrorStats: Stats;
  driftStats: Stats;
  maxStepDriftStats: Stats;
  depthStats: Stats;
  depthErrorStats: Stats;
  pointErrorStats: Stats;
  medianDepthM: number | null;
  theoreticalDepthSigmaM: number | null;
  theoreticalDisparitySigmaPx: number;
  observedDepthToTheoryRatio: number | null;
}

interface Stats {
  n: number;
  mean: number | null;
  median: number | null;
  p90: number | null;
  max: number | null;
}

type ProjectionMatrix = [
  [number, number, number, number],
  [number, number, number, number],
  [number, number, number, number],
];

const BASELINES_M = [0.028, 0.05, 0.1, 0.2];
const RMS_VALUES_PX = [1, 0.1, 0.01, 0.001];
const SERVE_COUNT = 50;
const FPS = 60;
const FRAME_DT = 1 / FPS;
const REPORT_PATH = path.resolve('docs/landing_baseline_rms_report_20260615.md');
const ASPECT = CAMERA_IMAGE_SIZE.width / CAMERA_IMAGE_SIZE.height;
const ROBOT = { position: new THREE.Vector3(0, 0, -5.8), yaw: 0 };
const CAMERA_CENTER: [number, number, number] = [0, 0.5, 0.48];
const NET_CLEARANCE = NET_CENTER_HEIGHT + BALL_RADIUS + 0.05;
const BASELINE_MARGIN = 0.45;
const SERVICE_BOX_MARGIN = 0.45;

async function main(): Promise<void> {
  const serves = createLegalServes(SERVE_COUNT);
  const groups: GroupSummary[] = [];
  const examples: TrialResult[] = [];

  for (const baselineM of BASELINES_M) {
    for (const rmsPx of RMS_VALUES_PX) {
      const trials = serves.map((serve) => runTrial(serve, baselineM, rmsPx));
      groups.push(summarizeGroup(trials, baselineM, rmsPx));

      if (baselineM === 0.028 && rmsPx === 1) {
        examples.push(...trials.slice(0, 3));
      }
    }
  }

  await writeFile(REPORT_PATH, renderReport(serves, groups, examples), 'utf8');
  console.log(`Wrote ${REPORT_PATH}`);
}

function createLegalServes(count: number): ServeCase[] {
  const rng = mulberry32(0x5eed2026);
  const serves: ServeCase[] = [];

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

function runTrial(serve: ServeCase, baselineM: number, rmsPx: number): TrialResult {
  const mounts = makeCameraMounts(baselineM);
  const start = getLaunchStart(serve.params);
  const velocity = getLaunchVelocity(serve.params);
  const flightDuration = getFlightDurationFrom(start, velocity);
  const truthLanding = predictLandingFromState(start, velocity);
  const predictionSamples: PredictionSample[] = [];
  const depthSamples: DepthSample[] = [];
  let visibleBothFrames = 0;
  let estimatedFrames = 0;
  let firstEstimateAt: number | null = null;
  let firstVelocityAt: number | null = null;
  let totalFrames = 0;
  let lastEstimate: THREE.Vector3 | null = null;
  let lastEstimateAt: number | null = null;

  for (let frameId = 0; frameId <= Math.ceil(flightDuration / FRAME_DT); frameId += 1) {
    const time = frameId * FRAME_DT;
    const state = getProjectileStateFrom(start, velocity, time);
    const feeds = observeWithMounts(state.position, mounts, rmsPx, serve.index, frameId);
    const visible = feeds.filter((feed) => feed.detection && feed.projection.visible);
    const estimated = triangulate(feeds);
    totalFrames += 1;

    if (visible.length >= 2) visibleBothFrames += 1;
    if (!estimated) continue;

    estimatedFrames += 1;
    if (firstEstimateAt === null) firstEstimateAt = time;
    depthSamples.push(makeDepthSample(state.position, estimated, feeds[0]));

    if (lastEstimate && lastEstimateAt !== null) {
      const dt = Math.max(0.016, time - lastEstimateAt);
      const observedVelocity = estimated.clone().sub(lastEstimate).divideScalar(dt);
      const predicted = predictLandingFromState(estimated, observedVelocity);
      const errorM = distanceXZ(predicted, truthLanding);
      predictionSamples.push({ time, prediction: predicted, errorM });
      if (firstVelocityAt === null) firstVelocityAt = time;
    }

    lastEstimate = estimated.clone();
    lastEstimateAt = time;
  }

  return {
    serve,
    truthLanding,
    flightDuration,
    totalFrames,
    visibleBothFrames,
    estimatedFrames,
    predictionFrames: predictionSamples.length,
    firstEstimateAt,
    firstVelocityAt,
    finalErrorM: predictionSamples.length ? predictionSamples[predictionSamples.length - 1].errorM : null,
    meanErrorM: predictionSamples.length
      ? average(predictionSamples.map((sample) => sample.errorM))
      : null,
    driftFromFirstM: maxDriftFromFirst(predictionSamples),
    maxStepDriftM: maxStepDrift(predictionSamples),
    depthSamples,
  };
}

function makeCameraMounts(baselineM: number): CameraMount[] {
  const half = baselineM / 2;
  return [
    {
      id: 'wide',
      label: 'wide',
      fov: 96,
      yaw: 0,
      pitch: 0,
      position: [-half, CAMERA_CENTER[1], CAMERA_CENTER[2]],
    },
    {
      id: 'tele',
      label: 'tele',
      fov: 34,
      yaw: 0,
      pitch: 0,
      position: [half, CAMERA_CENTER[1], CAMERA_CENTER[2]],
    },
  ];
}

function observeWithMounts(
  ballPosition: THREE.Vector3,
  mounts: CameraMount[],
  rmsPx: number,
  serveIndex: number,
  frameId: number,
): CameraFeed[] {
  return mounts.map((mount) => {
    const pose = getCameraPose(mount);
    const projection = projectToCamera(ballPosition, pose, mount.fov);
    const detection = makeDetection(projection, mount.id, rmsPx, serveIndex, frameId);
    return {
      mount,
      pose,
      projection: detection
        ? projectionFromDetection(detection, projection.depth)
        : projection,
      detection,
    };
  });
}

function makeDetection(
  projection: CameraProjection,
  cameraId: string,
  rmsPx: number,
  serveIndex: number,
  frameId: number,
): Detection | null {
  if (!projection.visible) return null;
  const dx = gaussian(`serve:${serveIndex}:frame:${frameId}:camera:${cameraId}:x`) * rmsPx;
  const dy = gaussian(`serve:${serveIndex}:frame:${frameId}:camera:${cameraId}:y`) * rmsPx;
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

  return {
    xPx,
    yPx,
    centerErrorPx: Math.hypot(dx, dy),
  };
}

function getCameraPose(mount: CameraMount): CameraPose {
  const mountPosition = new THREE.Vector3(...mount.position);
  const rotatedOffset = rotateY(mountPosition, ROBOT.yaw);
  const yaw = ROBOT.yaw + THREE.MathUtils.degToRad(mount.yaw);
  const pitch = -THREE.MathUtils.degToRad(mount.pitch);
  const basis = getCameraBasis(yaw, pitch);
  return {
    position: ROBOT.position.clone().add(rotatedOffset),
    yaw,
    pitch,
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
    [
      rowZ.x,
      rowZ.y,
      rowZ.z,
      -rowZ.dot(cameraCenter),
    ],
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
      if (Math.abs(augmented[row][column]) > Math.abs(augmented[pivot][column])) {
        pivot = row;
      }
    }

    if (Math.abs(augmented[pivot][column]) < 1e-9) return null;
    [augmented[column], augmented[pivot]] = [augmented[pivot], augmented[column]];

    const pivotValue = augmented[column][column];
    for (let col = column; col < 4; col += 1) {
      augmented[column][col] /= pivotValue;
    }

    for (let row = 0; row < 3; row += 1) {
      if (row === column) continue;
      const factor = augmented[row][column];
      for (let col = column; col < 4; col += 1) {
        augmented[row][col] -= factor * augmented[column][col];
      }
    }
  }

  return [augmented[0][3], augmented[1][3], augmented[2][3]];
}

function makeDepthSample(truePoint: THREE.Vector3, estimatedPoint: THREE.Vector3, wideFeed: CameraFeed): DepthSample {
  const trueDepthM = truePoint.clone().sub(wideFeed.pose.position).dot(wideFeed.pose.forward);
  const estimatedDepthM = estimatedPoint.clone().sub(wideFeed.pose.position).dot(wideFeed.pose.forward);
  return {
    trueDepthM,
    estimatedDepthM,
    absDepthErrorM: Math.abs(estimatedDepthM - trueDepthM),
    trueDistanceM: truePoint.distanceTo(wideFeed.pose.position),
    estimatedErrorM: estimatedPoint.distanceTo(truePoint),
  };
}

function summarizeGroup(trials: TrialResult[], baselineM: number, rmsPx: number): GroupSummary {
  const recognized = trials.filter((trial) => trial.predictionFrames > 0);
  const depthSamples = trials.flatMap((trial) => trial.depthSamples);
  const depthValues = depthSamples.map((sample) => sample.trueDepthM);
  const depthErrors = depthSamples.map((sample) => sample.absDepthErrorM);
  const pointErrors = depthSamples.map((sample) => sample.estimatedErrorM);
  const medianDepthM = percentile(depthValues, 50);
  const theoreticalDisparitySigmaPx = Math.sqrt(2) * rmsPx;
  const theoreticalDepthSigmaM =
    medianDepthM === null
      ? null
      : theoreticalDepthSigma(medianDepthM, baselineM, rmsPx);
  const depthErrorMedian = percentile(depthErrors, 50);

  return {
    baselineM,
    baselineCm: baselineM * 100,
    rmsPx,
    recognizedServes: recognized.length,
    recognitionRate: recognized.length / trials.length,
    estimatedFrameStats: stats(trials.map((trial) => trial.estimatedFrames)),
    finalErrorStats: statsNotNull(recognized.map((trial) => trial.finalErrorM)),
    meanErrorStats: statsNotNull(recognized.map((trial) => trial.meanErrorM)),
    driftStats: statsNotNull(recognized.map((trial) => trial.driftFromFirstM)),
    maxStepDriftStats: statsNotNull(recognized.map((trial) => trial.maxStepDriftM)),
    depthStats: stats(depthValues),
    depthErrorStats: stats(depthErrors),
    pointErrorStats: stats(pointErrors),
    medianDepthM,
    theoreticalDepthSigmaM,
    theoreticalDisparitySigmaPx,
    observedDepthToTheoryRatio:
      depthErrorMedian !== null && theoreticalDepthSigmaM !== null && theoreticalDepthSigmaM > 0
        ? depthErrorMedian / theoreticalDepthSigmaM
        : null,
  };
}

function renderReport(serves: ServeCase[], groups: GroupSummary[], examples: TrialResult[]): string {
  const now = new Date().toISOString();
  const sampleSummary = summarizeServes(serves);

  return `# Landing Prediction Baseline/RMS Sweep - 2026-06-15

## Goal

Compare frontend stereo landing prediction against the simple stereo depth-error
math for multiple camera baselines and detector center RMS values.

No ROS/Gazebo backend was used, and no local robot chase fallback was used. The
experiment only uses frontend physics, camera projection, noisy stereo
triangulation, and landing prediction from visual estimates.

## Experiment Setup

- Generated at: \`${now}\`
- Serves per group: \`${SERVE_COUNT}\`
- Baselines: \`${BASELINES_M.map((value) => `${formatNumber(value * 100, 1)} cm`).join(', ')}\`
- Detector RMS values: \`${RMS_VALUES_PX.join(', ')} px\`
- Camera image size: \`${CAMERA_IMAGE_SIZE.width} x ${CAMERA_IMAGE_SIZE.height}\`
- Camera FOVs: \`wide=96 deg\`, \`tele=34 deg\`
- Camera center: \`[0, 0.5, 0.48] m\`
- Frame rate: \`${FPS} Hz\`
- Noise model for this sweep: independent Gaussian detector center noise on
  each camera x/y pixel coordinate. Other frontend noise/bias terms are not used
  in this sweep so the result maps directly to the stereo formula.

## Serve Set

The same 50 deterministic legal serves are used for every baseline/RMS group.
Each serve is generated by choosing a legal server position and service-box
target, then solving launch speed/direction so the ball lands on that target.

${sampleSummary}

## Math Reference

For a rectified stereo pair:

\`\`\`text
Z = f * B / d
sigma_d = sqrt(2) * sigma_px
sigma_Z ~= Z^2 / (f * B) * sigma_d
\`\`\`

Where:

- \`Z\` is depth from the camera.
- \`f\` is focal length in pixels.
- \`B\` is baseline in meters.
- \`d\` is disparity in pixels.
- \`sigma_px\` is one-camera center RMS in pixels.
- \`sigma_d\` is disparity RMS if both cameras have independent equal noise.

This report uses the wide camera focal length as a simple reference:

\`\`\`text
f_wide = imageWidth / (2 * tan(96 deg / 2)) = ${formatNumber(getIntrinsics(96).fx, 1)} px
\`\`\`

The math predicts linear improvement when baseline increases and linear
improvement when pixel RMS decreases. For the same depth, doubling baseline
halves depth RMS; reducing RMS from \`1 px\` to \`0.1 px\` reduces depth RMS by
10x.

## Group Results

${renderGroupTable(groups)}

## Landing Error And Drift

${renderLandingTable(groups)}

## Best And Worst Observations

${renderObservationSummary(groups)}

## Example Trials At 2.8 cm / 1 px

${renderExamples(examples)}

## Interpretation

The measured depth errors follow the same direction as the stereo formula:
larger baselines and lower pixel RMS reduce 3D depth error. The simple formula is
not expected to match exactly because this simulator uses non-identical FOVs and
general two-view triangulation instead of an ideal rectified equal-camera stereo
pair. Still, the formula correctly explains the scale problem: at tennis-ball
distances, \`2.8 cm\` baseline with \`1 px\` center RMS produces meter-scale
depth uncertainty.

Landing prediction amplifies 3D point noise because velocity is estimated from
differences between consecutive noisy 3D points. This is why small depth noise
can become large landing-marker drift. Increasing the baseline from \`2.8 cm\`
to \`10-20 cm\`, or reducing detector RMS toward \`0.01 px\`, makes both final
landing error and drift much smaller.

## Practical Takeaways

- \`2.8 cm\` baseline is very sensitive. It needs extremely low pixel error or a
  stronger temporal filter before trusting visual landing predictions.
- \`5 cm\` improves over \`2.8 cm\`, but still shows large drift at \`1 px\`.
- \`10 cm\` and \`20 cm\` are much more forgiving.
- If the physical baseline must stay near \`2.8 cm\`, the frontend should filter
  or fit trajectory over many frames instead of predicting landing from two
  consecutive noisy estimates.
- The UI should clearly label vision-derived landing markers before any
  downstream command uses them. This experiment does not add or simulate
  no-backend robot movement.
`;
}

function renderGroupTable(groups: GroupSummary[]): string {
  const rows = [
    '| Baseline | RMS | Recognized | Median depth | Theoretical sigma_Z | Median observed depth error | Obs/Theory |',
    '| ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
  ];

  for (const group of groups) {
    rows.push(
      `| ${formatNumber(group.baselineCm, 1)} cm | ${formatNumber(group.rmsPx, 3)} px | ${group.recognizedServes}/${SERVE_COUNT} | ${formatNullable(group.medianDepthM, 3)} m | ${formatNullable(group.theoreticalDepthSigmaM, 4)} m | ${formatNullable(group.depthErrorStats.median, 4)} m | ${formatNullable(group.observedDepthToTheoryRatio, 2)} |`,
    );
  }

  return rows.join('\n');
}

function renderLandingTable(groups: GroupSummary[]): string {
  const rows = [
    '| Baseline | RMS | Final error median | Final error p90 | Final error max | Drift median | Drift p90 | Max step drift p90 |',
    '| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
  ];

  for (const group of groups) {
    rows.push(
      `| ${formatNumber(group.baselineCm, 1)} cm | ${formatNumber(group.rmsPx, 3)} px | ${formatNullable(group.finalErrorStats.median, 4)} m | ${formatNullable(group.finalErrorStats.p90, 4)} m | ${formatNullable(group.finalErrorStats.max, 4)} m | ${formatNullable(group.driftStats.median, 4)} m | ${formatNullable(group.driftStats.p90, 4)} m | ${formatNullable(group.maxStepDriftStats.p90, 4)} m |`,
    );
  }

  return rows.join('\n');
}

function renderObservationSummary(groups: GroupSummary[]): string {
  const recognized = groups.filter((group) => group.recognizedServes > 0);
  const byFinalMedian = [...recognized].sort(
    (a, b) => (a.finalErrorStats.median ?? Number.POSITIVE_INFINITY) - (b.finalErrorStats.median ?? Number.POSITIVE_INFINITY),
  );
  const byDriftMedian = [...recognized].sort(
    (a, b) => (a.driftStats.median ?? Number.POSITIVE_INFINITY) - (b.driftStats.median ?? Number.POSITIVE_INFINITY),
  );
  const bestFinal = byFinalMedian[0];
  const bestDrift = byDriftMedian[0];
  const worstFinal = byFinalMedian[byFinalMedian.length - 1];

  return `- Best median final error: ${describeGroup(bestFinal)} with median ${formatNullable(bestFinal.finalErrorStats.median, 4)} m.
- Best median drift: ${describeGroup(bestDrift)} with median ${formatNullable(bestDrift.driftStats.median, 4)} m.
- Worst median final error: ${describeGroup(worstFinal)} with median ${formatNullable(worstFinal.finalErrorStats.median, 4)} m.
- Recognition is mostly geometry-driven and does not change much with RMS, but
  prediction stability changes strongly with RMS and baseline.`;
}

function renderExamples(examples: TrialResult[]): string {
  if (!examples.length) return 'No examples captured.';

  return examples
    .map((trial) => {
      return `### Serve ${trial.serve.index}

- params: \`height=${trial.serve.params.launchHeight} m, speed=${trial.serve.params.speed}, direction=${trial.serve.params.direction}, edgePosition=${trial.serve.params.edgePosition}\`
- truth landing: \`${formatVec(trial.truthLanding)}\`
- visible frames: \`${trial.visibleBothFrames}/${trial.totalFrames}\`
- estimated frames: \`${trial.estimatedFrames}\`
- prediction frames: \`${trial.predictionFrames}\`
- final visual landing error: \`${formatNullable(trial.finalErrorM, 4)} m\`
- drift from first prediction: \`${formatNullable(trial.driftFromFirstM, 4)} m\``;
    })
    .join('\n\n');
}

function summarizeServes(serves: ServeCase[]): string {
  const heights = serves.map((serve) => serve.params.launchHeight);
  const speeds = serves.map((serve) => serve.params.speed);
  const directions = serves.map((serve) => serve.params.direction);
  const edgePositions = serves.map((serve) => serve.params.edgePosition);

  return `- launch height range: \`${formatNumber(Math.min(...heights), 3)}-${formatNumber(Math.max(...heights), 3)} m\`
- speed range: \`${formatNumber(Math.min(...speeds), 3)}-${formatNumber(Math.max(...speeds), 3)}\`
- direction range: \`${formatNumber(Math.min(...directions), 3)}-${formatNumber(Math.max(...directions), 3)} deg\`
- edgePosition range: \`${formatNumber(Math.min(...edgePositions), 3)}-${formatNumber(Math.max(...edgePositions), 3)}\``;
}

function theoreticalDepthSigma(depthM: number, baselineM: number, rmsPx: number): number {
  const fx = getIntrinsics(96).fx;
  const disparitySigmaPx = Math.sqrt(2) * rmsPx;
  return (depthM * depthM * disparitySigmaPx) / (fx * baselineM);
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

function average(values: number[]): number {
  return values.reduce((sum, value) => sum + value, 0) / Math.max(values.length, 1);
}

function maxDriftFromFirst(samples: PredictionSample[]): number | null {
  if (!samples.length) return null;
  const first = samples[0].prediction;
  return Math.max(...samples.map((sample) => distanceXZ(sample.prediction, first)));
}

function maxStepDrift(samples: PredictionSample[]): number | null {
  if (samples.length < 2) return null;
  return Math.max(...samples.slice(1).map((sample, index) => distanceXZ(sample.prediction, samples[index].prediction)));
}

function distanceXZ(a: THREE.Vector3, b: THREE.Vector3): number {
  return Math.hypot(a.x - b.x, a.z - b.z);
}

function formatVec(vector: THREE.Vector3): string {
  return `[${formatNumber(vector.x, 3)}, ${formatNumber(vector.y, 3)}, ${formatNumber(vector.z, 3)}]`;
}

function describeGroup(group: GroupSummary): string {
  return `${formatNumber(group.baselineCm, 1)} cm / ${formatNumber(group.rmsPx, 3)} px RMS`;
}

function formatNullable(value: number | null, digits: number): string {
  return value === null ? 'n/a' : formatNumber(value, digits);
}

function formatNumber(value: number, digits: number): string {
  return value.toFixed(digits).replace(/(?:\\.0+|(?<digits>\\.\\d*?)0+)$/, '$<digits>');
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

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
