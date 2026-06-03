import * as THREE from 'three';
import { HALF_WIDTH, NET_CENTER_HEIGHT, SERVICE_LINE_Z, SINGLES_HALF_WIDTH } from '@tennisbot/tennis-scene';
import { BALL_RADIUS, GRAVITY } from '../constants/simulation.js';
import { getLaunchStart } from './physics.js';
import type { LaunchParams } from '../types.js';

const DEFAULT_HEIGHT = 4.8;
const MIN_LEGAL_HEIGHT = 2.0;
const BASELINE_MARGIN = 0.45;
const SERVICE_BOX_MARGIN = 0.45;
const NET_CLEARANCE = NET_CENTER_HEIGHT + BALL_RADIUS + 0.05;

export function createRandomServe(base?: Pick<LaunchParams, 'launchHeight'>): LaunchParams {
  const launchHeight = Math.max(MIN_LEGAL_HEIGHT, base?.launchHeight ?? DEFAULT_HEIGHT);
  const serverSign = Math.random() < 0.5 ? -1 : 1;
  const serverX = serverSign * randomInRange(BASELINE_MARGIN, SINGLES_HALF_WIDTH - BASELINE_MARGIN);
  const edgePosition = Number(xToFarEdgePosition(serverX).toFixed(1));
  const start = getLaunchStart({
    edge: 'far',
    edgePosition,
    speed: 1,
    direction: 0,
    launchHeight,
  });
  const target = createLegalServiceTarget(start, launchHeight, -serverSign);
  const flightTime = getHorizontalDropTime(launchHeight);
  const delta = target.clone().sub(start);
  const horizontalDistance = Math.hypot(delta.x, delta.z);
  const sceneSpeed = horizontalDistance / flightTime;
  const direction = THREE.MathUtils.radToDeg(Math.atan2(-delta.x, -delta.z));

  return {
    edge: 'far',
    edgePosition,
    speed: Number((sceneSpeed * 4.8).toFixed(1)),
    direction: Number(direction.toFixed(1)),
    launchHeight,
  };
}

function createLegalServiceTarget(start: THREE.Vector3, launchHeight: number, targetSign: number): THREE.Vector3 {
  const deepestZ = -SERVICE_LINE_Z + SERVICE_BOX_MARGIN;
  const shallowestZ = -getShallowestNetSafeDepth(start.z, launchHeight);
  const z = randomInRange(deepestZ, Math.min(shallowestZ, -SERVICE_BOX_MARGIN));

  return new THREE.Vector3(
    targetSign * randomInRange(SERVICE_BOX_MARGIN, SINGLES_HALF_WIDTH - SERVICE_BOX_MARGIN),
    BALL_RADIUS,
    z,
  );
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

function randomInRange(min: number, max: number): number {
  return THREE.MathUtils.lerp(min, max, Math.random());
}
