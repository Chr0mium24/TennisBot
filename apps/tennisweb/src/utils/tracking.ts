import * as THREE from 'three';
import {
  BALL_RADIUS,
  CAMERA_IMAGE_SIZE,
  CAMERA_MOUNTS,
  VISION_NOISE,
  VISION_SAMPLE_RATE_HZ,
} from '../constants/simulation.js';
import type {
  CameraFeedObs,
  CameraImageSize,
  CameraMountDef,
  CameraPose,
  CameraProjection,
  CameraRigOffset,
  RobotState,
  SimulatedYoloDetection,
  TrackingObservation,
  VisionNoiseModel,
} from '../types.js';

const ASPECT = 16 / 9;

interface ObserveBallOptions {
  timestamp?: number;
  frameId?: number;
  enableNoise?: boolean;
  noise?: Partial<VisionNoiseModel>;
  noiseRunId?: number | string;
}

type ProjectionMatrix = [
  [number, number, number, number],
  [number, number, number, number],
  [number, number, number, number],
];

interface RectifiedPixel {
  x: number;
  y: number;
}

interface PixelNoise {
  dxPx: number;
  dyPx: number;
}

export function getRobotStart(): RobotState {
  return { position: new THREE.Vector3(0, 0.0, -5.8), yaw: 0 };
}

export function observeBall(
  ballPosition: THREE.Vector3,
  robot: RobotState,
  cameraRigOffset: CameraRigOffset = { lateral: 0, height: 0 },
  options: ObserveBallOptions = {},
): TrackingObservation {
  const frameId = getVisionFrameId(options);
  const noiseRunId = String(options.noiseRunId ?? 'default');
  const noise = { ...VISION_NOISE, ...options.noise };
  const enableNoise = options.enableNoise !== false;
  const stereoNoise = enableNoise ? sampleStereoPairNoise(frameId, noiseRunId, noise) : zeroPixelNoise();

  const feeds = CAMERA_MOUNTS.map((mount, index) => {
    const pose = getCameraPose(robot, mount, cameraRigOffset);
    const idealProjection = projectToCamera(ballPosition, pose, mount.fov);
    const monoBias = enableNoise ? sampleMonoCalibrationBias(mount.id, noiseRunId, noise) : zeroPixelNoise();
    const detection = createSimulatedYoloDetection(
      ballPosition,
      idealProjection,
      pose,
      mount,
      index,
      frameId,
      noise,
      monoBias,
      stereoNoise,
      enableNoise,
    );
    const projection = detection
      ? projectionFromDetection(detection, idealProjection.depth, mount.fov, CAMERA_IMAGE_SIZE)
      : idealProjection;
    return {
      ...mount,
      pose,
      projection,
      detection,
      imageSize: CAMERA_IMAGE_SIZE,
    } as CameraFeedObs;
  });

  const estimatedBall = triangulateYoloDetections(feeds);

  return {
    feeds,
    estimatedBall,
    frameId,
    pipeline: 'simulated_detector_triangulation',
    imageSize: CAMERA_IMAGE_SIZE,
    noise,
    reprojectionErrorPx: estimatedBall ? reprojectionErrorPx(feeds, estimatedBall) : null,
    epipolarErrorPx: epipolarErrorPx(feeds),
    disparityPx: disparityPx(feeds),
  };
}

export function getCameraPose(
  robot: RobotState,
  mount: CameraMountDef,
  cameraRigOffset: CameraRigOffset = { lateral: 0, height: 0 },
): CameraPose {
  const mountPosition = new THREE.Vector3(
    mount.position[0] + cameraRigOffset.lateral,
    mount.position[1] + cameraRigOffset.height,
    mount.position[2],
  );
  const rotatedOffset = rotateY(mountPosition, robot.yaw);
  const yaw = robot.yaw + THREE.MathUtils.degToRad(mount.yaw);
  const pitch = -THREE.MathUtils.degToRad(mount.pitch);
  const basis = getCameraBasis(yaw, pitch);
  return {
    position: robot.position.clone().add(rotatedOffset),
    yaw,
    pitch,
    ...basis,
  };
}

export function projectToCamera(point: THREE.Vector3, pose: CameraPose, fov: number): CameraProjection {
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

export function triangulateYoloDetections(feeds: CameraFeedObs[]): THREE.Vector3 | null {
  const visible = feeds.filter((feed) => feed.detection && feed.projection.visible);
  if (visible.length < 2) return null;

  const rows: number[][] = [];
  const values: number[] = [];
  for (const feed of visible.slice(0, 2)) {
    const detection = feed.detection;
    if (!detection) continue;

    const projection = buildProjectionMatrix(feed.pose, feed.fov, feed.imageSize);
    addTriangulationRow(rows, values, projection, 0, detection.xPx);
    addTriangulationRow(rows, values, projection, 1, detection.yPx);
  }

  const solved = solveLeastSquares3(rows, values);
  return solved ? new THREE.Vector3(solved[0], solved[1], solved[2]) : null;
}

export function rayFromProjection(feed: CameraFeedObs): { origin: THREE.Vector3; direction: THREE.Vector3 } {
  const horizontalFov = THREE.MathUtils.degToRad(feed.fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  const direction = feed.pose.forward
    .clone()
    .addScaledVector(feed.pose.right, feed.projection.nx * Math.tan(horizontalFov / 2))
    .addScaledVector(feed.pose.up, feed.projection.ny * Math.tan(verticalFov / 2))
    .normalize();

  return { origin: feed.pose.position, direction };
}

function createSimulatedYoloDetection(
  ballPosition: THREE.Vector3,
  idealProjection: CameraProjection,
  pose: CameraPose,
  mount: CameraMountDef,
  mountIndex: number,
  frameId: number,
  noise: VisionNoiseModel,
  monoBias: PixelNoise,
  stereoNoise: PixelNoise,
  enableNoise: boolean,
): SimulatedYoloDetection | null {
  if (!idealProjection.visible) return null;

  const idealX = idealProjection.x * CAMERA_IMAGE_SIZE.width;
  const idealY = idealProjection.y * CAMERA_IMAGE_SIZE.height;
  const baseSeed = hashParts(frameId, mount.id);
  const independentDx = enableNoise
    ? monoBias.dxPx + sampleFrameCenterNoisePx(baseSeed, 'x', noise)
    : 0;
  const independentDy = enableNoise
    ? monoBias.dyPx + sampleFrameCenterNoisePx(baseSeed, 'y', noise)
    : 0;
  const pairSign = mountIndex === 0 ? -0.5 : 0.5;
  const dx = independentDx + pairSign * stereoNoise.dxPx;
  const dy = independentDy + pairSign * stereoNoise.dyPx;
  const xPx = idealX + dx;
  const yPx = idealY + dy;
  const boxSizePx = Math.max(4, getProjectedBallRadiusPx(ballPosition, pose, mount.fov) * 2);
  const centerErrorPx = Math.hypot(dx, dy);

  return {
    source: 'simulated_detector',
    confidence: clamp(0.97 - centerErrorPx / 24 - idealProjection.depth / 100, 0.2, 0.99),
    xPx,
    yPx,
    widthPx: boxSizePx,
    heightPx: boxSizePx,
    centerErrorPx,
  };
}

function sampleFrameCenterNoisePx(baseSeed: number, axis: 'x' | 'y', noise: VisionNoiseModel): number {
  return (
    gaussian(`${baseSeed}:detector:${axis}`) * noise.detectorCenterRmsPx +
    gaussian(`${baseSeed}:mono-residual:${axis}`) * noise.monoCalibrationResidualRmsPx +
    gaussian(`${baseSeed}:render:${axis}`) * noise.renderJitterRmsPx
  );
}

function sampleMonoCalibrationBias(mountId: string, noiseRunId: string, noise: VisionNoiseModel): PixelNoise {
  return {
    dxPx: gaussian(`mono-bias:${noiseRunId}:${mountId}:x`) * noise.monoCalibrationBiasRmsPx,
    dyPx: gaussian(`mono-bias:${noiseRunId}:${mountId}:y`) * noise.monoCalibrationBiasRmsPx,
  };
}

function sampleStereoPairNoise(frameId: number, noiseRunId: string, noise: VisionNoiseModel): PixelNoise {
  return {
    dxPx:
      gaussian(`stereo-bias:${noiseRunId}:x`) * noise.stereoCalibrationBiasRmsPx +
      gaussian(`stereo-residual:${frameId}:x`) * noise.stereoCalibrationResidualRmsPx,
    dyPx:
      gaussian(`stereo-bias:${noiseRunId}:y`) * noise.stereoCalibrationBiasRmsPx +
      gaussian(`stereo-residual:${frameId}:y`) * noise.stereoCalibrationResidualRmsPx,
  };
}

function zeroPixelNoise(): PixelNoise {
  return { dxPx: 0, dyPx: 0 };
}

function projectionFromDetection(
  detection: SimulatedYoloDetection,
  depth: number,
  fov: number,
  imageSize: CameraImageSize,
): CameraProjection {
  const x = detection.xPx / imageSize.width;
  const y = detection.yPx / imageSize.height;
  return {
    x,
    y,
    nx: (x - 0.5) * 2,
    ny: (0.5 - y) * 2,
    depth,
    visible:
      depth > 0 &&
      detection.xPx >= 0 &&
      detection.xPx <= imageSize.width &&
      detection.yPx >= 0 &&
      detection.yPx <= imageSize.height &&
      Number.isFinite(fov),
  };
}

function getProjectedBallRadiusPx(point: THREE.Vector3, pose: CameraPose, fov: number): number {
  const intrinsics = getIntrinsics(fov, CAMERA_IMAGE_SIZE);
  const depth = Math.max(0.001, point.clone().sub(pose.position).dot(pose.forward));
  return intrinsics.fx * BALL_RADIUS / depth;
}

function buildProjectionMatrix(pose: CameraPose, fov: number, imageSize: CameraImageSize): ProjectionMatrix {
  const { fx, fy, cx, cy } = getIntrinsics(fov, imageSize);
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

function reprojectionErrorPx(feeds: CameraFeedObs[], point: THREE.Vector3): number | null {
  const visible = feeds.filter((feed) => feed.detection && feed.projection.visible);
  if (visible.length < 2) return null;

  const errors = visible.slice(0, 2).map((feed) => {
    const detection = feed.detection;
    if (!detection) return 0;
    const projected = projectPointToPixel(point, feed.pose, feed.fov, feed.imageSize);
    return Math.hypot(projected.x - detection.xPx, projected.y - detection.yPx);
  });
  return average(errors);
}

function epipolarErrorPx(feeds: CameraFeedObs[]): number | null {
  const rectified = getRectifiedPair(feeds);
  if (!rectified) return null;
  return Math.abs(rectified.left.y - rectified.right.y);
}

function disparityPx(feeds: CameraFeedObs[]): number | null {
  const rectified = getRectifiedPair(feeds);
  if (!rectified) return null;
  return rectified.left.x - rectified.right.x;
}

function getRectifiedPair(feeds: CameraFeedObs[]): { left: RectifiedPixel; right: RectifiedPixel } | null {
  const visible = feeds.filter((feed) => feed.detection && feed.projection.visible);
  if (visible.length < 2) return null;

  const commonFov = visible[0].fov;
  return {
    left: toRectifiedPixel(visible[0], commonFov),
    right: toRectifiedPixel(visible[1], commonFov),
  };
}

function toRectifiedPixel(feed: CameraFeedObs, commonFov: number): RectifiedPixel {
  const feedHorizontalFov = THREE.MathUtils.degToRad(feed.fov);
  const feedVerticalFov = 2 * Math.atan(Math.tan(feedHorizontalFov / 2) / ASPECT);
  const commonHorizontalFov = THREE.MathUtils.degToRad(commonFov);
  const commonVerticalFov = 2 * Math.atan(Math.tan(commonHorizontalFov / 2) / ASPECT);
  const tanX = feed.projection.nx * Math.tan(feedHorizontalFov / 2);
  const tanY = feed.projection.ny * Math.tan(feedVerticalFov / 2);

  return {
    x: (0.5 + (tanX / Math.tan(commonHorizontalFov / 2)) * 0.5) * feed.imageSize.width,
    y: (0.5 - (tanY / Math.tan(commonVerticalFov / 2)) * 0.5) * feed.imageSize.height,
  };
}

function projectPointToPixel(
  point: THREE.Vector3,
  pose: CameraPose,
  fov: number,
  imageSize: CameraImageSize,
): { x: number; y: number } {
  const projection = projectToCamera(point, pose, fov);
  return {
    x: projection.x * imageSize.width,
    y: projection.y * imageSize.height,
  };
}

function getIntrinsics(fov: number, imageSize: CameraImageSize): { fx: number; fy: number; cx: number; cy: number } {
  const horizontalFov = THREE.MathUtils.degToRad(fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / (imageSize.width / imageSize.height));
  return {
    fx: imageSize.width / (2 * Math.tan(horizontalFov / 2)),
    fy: imageSize.height / (2 * Math.tan(verticalFov / 2)),
    cx: imageSize.width / 2,
    cy: imageSize.height / 2,
  };
}

function getVisionFrameId(options: ObserveBallOptions): number {
  if (typeof options.frameId === 'number') return Math.max(0, Math.round(options.frameId));
  return Math.max(0, Math.round((options.timestamp ?? 0) * VISION_SAMPLE_RATE_HZ));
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

function average(values: number[]): number {
  return values.reduce((sum, value) => sum + value, 0) / Math.max(values.length, 1);
}

function gaussian(seed: string): number {
  const u1 = Math.max(1e-9, seededUnit(`${seed}:a`));
  const u2 = seededUnit(`${seed}:b`);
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

function hashParts(...parts: Array<string | number>): number {
  return Math.round(seededUnit(parts.join(':')) * 2 ** 31);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
