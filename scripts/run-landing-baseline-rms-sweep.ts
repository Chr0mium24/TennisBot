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
  equivalentWideDisparityPx: number | null;
  theoreticalNormalizedDisparitySigma: number;
  theoreticalDepthSigmaM: number | null;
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
const WIDE_CAMERA_FOV = 96;
const TELE_CAMERA_FOV = 34;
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
      fov: WIDE_CAMERA_FOV,
      yaw: 0,
      pitch: 0,
      position: [-half, CAMERA_CENTER[1], CAMERA_CENTER[2]],
    },
    {
      id: 'tele',
      label: 'tele',
      fov: TELE_CAMERA_FOV,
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
  const theoreticalNormalizedDisparitySigma = normalizedDisparitySigma(rmsPx);
  const equivalentWideDisparityPx =
    medianDepthM === null
      ? null
      : equivalentWideDisparity(medianDepthM, baselineM);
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
    equivalentWideDisparityPx,
    theoreticalNormalizedDisparitySigma,
    theoreticalDepthSigmaM,
    observedDepthToTheoryRatio:
      depthErrorMedian !== null && theoreticalDepthSigmaM !== null && theoreticalDepthSigmaM > 0
        ? depthErrorMedian / theoreticalDepthSigmaM
        : null,
  };
}

function renderReport(serves: ServeCase[], groups: GroupSummary[], examples: TrialResult[]): string {
  const now = new Date().toISOString();
  const sampleSummary = summarizeServes(serves);
  const wideFx = getIntrinsics(WIDE_CAMERA_FOV).fx;
  const teleFx = getIntrinsics(TELE_CAMERA_FOV).fx;
  const calculationExample = groups.find((group) => group.baselineM === 0.028 && group.rmsPx === 1) ?? groups[0];
  if (!calculationExample) throw new Error('No experiment groups were generated.');

  return `# 双目基线与检测 RMS 落点误差计算报告 - 2026-06-15

## 结论

这份报告以公式计算为主，前端仿真只作为验证。也就是说，先用相机参数、基线
\`B\`、球到相机的参考深度 \`Z_ref\` 和检测中心 RMS \`sigma_px\` 直接算出深度
标准差 \`sigma_Z\`；再用同一组合法发球参数跑前端三角测量，检查仿真误差是否在
同一量级。

本轮 baseline 已按修正值测试：\`2.8 cm\`、\`5 cm\`、\`10 cm\`、\`20 cm\`，
不是 \`28 cm\` 或 \`50 cm\`。

没有使用 ROS/Gazebo 后端，也没有使用无后端本地机器人追球/接球分支。本实验只
使用前端物理轨迹、相机投影、带噪声的双目三角测量，以及由视觉估计点计算落点。

## 实验设置

- 生成时间：\`${now}\`
- 每组发球次数：\`${SERVE_COUNT}\`
- 基线：\`${BASELINES_M.map((value) => `${formatNumber(value * 100, 1)} cm`).join('、')}\`
- 检测中心 RMS：\`${RMS_VALUES_PX.join('、')} px\`
- 图像尺寸：\`${CAMERA_IMAGE_SIZE.width} x ${CAMERA_IMAGE_SIZE.height}\`
- 相机水平 FOV：\`wide=${WIDE_CAMERA_FOV} deg\`，\`tele=${TELE_CAMERA_FOV} deg\`
- 相机中心：\`[0, 0.5, 0.48] m\`
- 帧率：\`${FPS} Hz\`
- 噪声模型：每个相机的 x/y 像素中心点加入独立高斯噪声。这里不叠加其它前端偏置
  或随机项，目的是让结果可以直接和双目公式对照。

## 发球参数

每个 baseline/RMS 组合使用同一组 50 个确定性的合法发球。脚本先随机选择合法
发球点和合法发球区目标点，然后反解发球速度与方向，使球落在目标点上。

${sampleSummary}

## 公式计算方法

当前前端相机是 wide + tele，不是两个同焦距相机。因此报告使用归一化视差公式。
对同向平行双目，归一化视差为：

\`\`\`text
q = u_wide - u_tele = B / Z
Z = B / q
\`\`\`

检测中心 RMS 从像素坐标换算到归一化相机坐标后，视差噪声为：

\`\`\`text
sigma_q = sigma_px * sqrt(1 / f_wide^2 + 1 / f_tele^2)
sigma_Z ~= |dZ/dq| * sigma_q = Z^2 / B * sigma_q
\`\`\`

相机焦距由图像宽度和水平 FOV 直接算出：

\`\`\`text
f_wide = ${CAMERA_IMAGE_SIZE.width} / (2 * tan(${WIDE_CAMERA_FOV} deg / 2)) = ${formatNumber(wideFx, 1)} px
f_tele = ${CAMERA_IMAGE_SIZE.width} / (2 * tan(${TELE_CAMERA_FOV} deg / 2)) = ${formatNumber(teleFx, 1)} px
\`\`\`

\`Z_ref\` 使用该组可被双目重建帧的真实深度中位数。它是几何输入，不是从误差
拟合出来的数。表格中的 \`d_w\` 是为了便于读数给出的 wide 相机等效像素视差：
\`d_w = f_wide * B / Z_ref\`。

## 代入算例

${renderCalculationExample(calculationExample)}

## 公式计算表

${renderFormulaTable(groups)}

## 仿真验证表

下面这张表只用于验证公式量级。公式 \`sigma_Z\` 是深度标准差估计；仿真列是前端
带噪声三角测量得到的深度绝对误差中位数和 p90，所以它不是重新拟合公式。

${renderDepthValidationTable(groups)}

\`中位数 / sigma_Z\` 不需要等于 1：\`sigma_Z\` 是标准差，而表中仿真误差用的是
绝对误差中位数；另外前端三角测量使用 x/y 两轴最小二乘，和一维归一化视差公式
不是同一个统计量。这个比值用于检查量级是否一致。

## 落点预测验证

深度公式只直接计算单帧 3D 深度误差。落点误差还会经过“连续两帧位置差分求速度”
这个步骤放大，所以这里把落点误差列为前端算法验证结果，而不是深度公式本身。

${renderLandingTable(groups)}

## 主要发现

${renderObservationSummary(groups)}

## 2.8 cm / 1 px 示例发球

${renderExamples(examples)}
`;
}

function renderCalculationExample(group: GroupSummary): string {
  const depthM = group.medianDepthM ?? 0;
  const wideFx = getIntrinsics(WIDE_CAMERA_FOV).fx;
  const teleFx = getIntrinsics(TELE_CAMERA_FOV).fx;
  const sigmaQ = normalizedDisparitySigma(group.rmsPx);
  const q = group.baselineM / depthM;
  const wideDisparity = equivalentWideDisparity(depthM, group.baselineM);
  const sigmaZ = theoreticalDepthSigma(depthM, group.baselineM, group.rmsPx);

  return `以 \`${describeGroup(group)}\` 这一行为例，表中 \`Z_ref=${formatNumber(depthM, 3)} m\`：

\`\`\`text
B = ${formatNumber(group.baselineM, 3)} m
sigma_px = ${formatNumber(group.rmsPx, 3)} px
q = B / Z_ref = ${formatNumber(group.baselineM, 3)} / ${formatNumber(depthM, 3)} = ${formatNumber(q, 6)}
d_w = f_wide * q = ${formatNumber(wideFx, 1)} * ${formatNumber(q, 6)} = ${formatNumber(wideDisparity, 3)} px
sigma_q = sigma_px * sqrt(1 / f_wide^2 + 1 / f_tele^2)
        = ${formatNumber(group.rmsPx, 3)} * sqrt(1 / ${formatNumber(wideFx, 1)}^2 + 1 / ${formatNumber(teleFx, 1)}^2)
        = ${formatNumber(sigmaQ, 7)}
sigma_Z = Z_ref^2 / B * sigma_q
        = ${formatNumber(depthM, 3)}^2 / ${formatNumber(group.baselineM, 3)} * ${formatNumber(sigmaQ, 7)}
        = ${formatNumber(sigmaZ, 4)} m
\`\`\``;
}

function renderFormulaTable(groups: GroupSummary[]): string {
  const rows = [
    '| 基线 B | RMS sigma_px | Z_ref | wide 等效视差 d_w | 归一化视差噪声 sigma_q | 公式 sigma_Z |',
    '| ---: | ---: | ---: | ---: | ---: | ---: |',
  ];

  for (const group of groups) {
    rows.push(
      `| ${formatNumber(group.baselineCm, 1)} cm | ${formatNumber(group.rmsPx, 3)} px | ${formatNullable(group.medianDepthM, 3)} m | ${formatNullable(group.equivalentWideDisparityPx, 3)} px | ${formatNumber(group.theoreticalNormalizedDisparitySigma, 7)} | ${formatNullable(group.theoreticalDepthSigmaM, 4)} m |`,
    );
  }

  return rows.join('\n');
}

function renderDepthValidationTable(groups: GroupSummary[]): string {
  const rows = [
    '| 基线 B | RMS | 可重建发球 | 公式 sigma_Z | 仿真深度误差中位数 | 仿真深度误差 p90 | 中位数 / sigma_Z |',
    '| ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
  ];

  for (const group of groups) {
    rows.push(
      `| ${formatNumber(group.baselineCm, 1)} cm | ${formatNumber(group.rmsPx, 3)} px | ${group.recognizedServes}/${SERVE_COUNT} | ${formatNullable(group.theoreticalDepthSigmaM, 4)} m | ${formatNullable(group.depthErrorStats.median, 4)} m | ${formatNullable(group.depthErrorStats.p90, 4)} m | ${formatNullable(group.observedDepthToTheoryRatio, 2)} |`,
    );
  }

  return rows.join('\n');
}

function renderLandingTable(groups: GroupSummary[]): string {
  const rows = [
    '| 基线 B | RMS | 最终落点误差中位数 | 最终落点误差 p90 | 最终落点误差最大值 | 漂移中位数 | 漂移 p90 | 单步最大漂移 p90 |',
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
  const smallBaselineHighNoise = groups.find((group) => group.baselineM === 0.028 && group.rmsPx === 1);
  const wideBaselineHighNoise = groups.find((group) => group.baselineM === 0.2 && group.rmsPx === 1);
  const smallBaselineHighNoiseLabel = smallBaselineHighNoise
    ? describeGroup(smallBaselineHighNoise)
    : '2.8 cm / 1 px RMS';
  const wideBaselineHighNoiseLabel = wideBaselineHighNoise
    ? describeGroup(wideBaselineHighNoise)
    : '20 cm / 1 px RMS';

  return `- 公式计算不是“趋势判断”：每组的 \`sigma_Z\` 都由 \`Z_ref^2 / B * sigma_q\` 直接算出。
- 在约 \`11.7 m\` 深度处，${smallBaselineHighNoiseLabel} 的公式 \`sigma_Z\` 为 \`${formatNullable(smallBaselineHighNoise?.theoreticalDepthSigmaM ?? null, 4)} m\`；${wideBaselineHighNoiseLabel} 降到 \`${formatNullable(wideBaselineHighNoise?.theoreticalDepthSigmaM ?? null, 4)} m\`。
- 最低最终落点误差中位数：${describeGroup(bestFinal)}，\`${formatNullable(bestFinal.finalErrorStats.median, 4)} m\`。
- 最低漂移中位数：${describeGroup(bestDrift)}，\`${formatNullable(bestDrift.driftStats.median, 4)} m\`。
- 最高最终落点误差中位数：${describeGroup(worstFinal)}，\`${formatNullable(worstFinal.finalErrorStats.median, 4)} m\`。
- 落点漂移比单帧深度误差更敏感，因为前端用连续两帧三角测量点差分估计速度。`;
}

function renderExamples(examples: TrialResult[]): string {
  if (!examples.length) return '没有记录示例。';

  return examples
    .map((trial) => {
      return `### 发球 ${trial.serve.index}

- 参数：\`height=${trial.serve.params.launchHeight} m, speed=${trial.serve.params.speed}, direction=${trial.serve.params.direction}, edgePosition=${trial.serve.params.edgePosition}\`
- 真实落点：\`${formatVec(trial.truthLanding)}\`
- 双目可见帧：\`${trial.visibleBothFrames}/${trial.totalFrames}\`
- 三角测量帧：\`${trial.estimatedFrames}\`
- 产生落点预测的帧：\`${trial.predictionFrames}\`
- 最终视觉落点误差：\`${formatNullable(trial.finalErrorM, 4)} m\`
- 相对首次预测的漂移：\`${formatNullable(trial.driftFromFirstM, 4)} m\``;
    })
    .join('\n\n');
}

function summarizeServes(serves: ServeCase[]): string {
  const heights = serves.map((serve) => serve.params.launchHeight);
  const speeds = serves.map((serve) => serve.params.speed);
  const directions = serves.map((serve) => serve.params.direction);
  const edgePositions = serves.map((serve) => serve.params.edgePosition);

  return `- 发球高度范围：\`${formatNumber(Math.min(...heights), 3)}-${formatNumber(Math.max(...heights), 3)} m\`
- 速度参数范围：\`${formatNumber(Math.min(...speeds), 3)}-${formatNumber(Math.max(...speeds), 3)}\`
- 方向范围：\`${formatNumber(Math.min(...directions), 3)}-${formatNumber(Math.max(...directions), 3)} deg\`
- edgePosition 范围：\`${formatNumber(Math.min(...edgePositions), 3)}-${formatNumber(Math.max(...edgePositions), 3)}\``;
}

function theoreticalDepthSigma(depthM: number, baselineM: number, rmsPx: number): number {
  return (depthM * depthM * normalizedDisparitySigma(rmsPx)) / baselineM;
}

function normalizedDisparitySigma(rmsPx: number): number {
  const wideFx = getIntrinsics(WIDE_CAMERA_FOV).fx;
  const teleFx = getIntrinsics(TELE_CAMERA_FOV).fx;
  return rmsPx * Math.sqrt(1 / (wideFx * wideFx) + 1 / (teleFx * teleFx));
}

function equivalentWideDisparity(depthM: number, baselineM: number): number {
  return (getIntrinsics(WIDE_CAMERA_FOV).fx * baselineM) / depthM;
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
