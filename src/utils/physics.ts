import * as THREE from 'three';
import { HALF_LENGTH, HALF_WIDTH } from '../constants/court.js';
import { BALL_RADIUS, GRAVITY } from '../constants/simulation.js';
import type { LaunchParams, ProjectileState } from '../types.js';

const Y_AXIS = new THREE.Vector3(0, 1, 0);

export function getLaunchStart(params: LaunchParams): THREE.Vector3 {
  const t = params.edgePosition / 100;

  if (params.edge === 'near') {
    return new THREE.Vector3(THREE.MathUtils.lerp(-HALF_WIDTH, HALF_WIDTH, t), 0.32, -HALF_LENGTH - 0.2);
  }

  if (params.edge === 'far') {
    return new THREE.Vector3(THREE.MathUtils.lerp(HALF_WIDTH, -HALF_WIDTH, t), 0.32, HALF_LENGTH + 0.2);
  }

  if (params.edge === 'left') {
    return new THREE.Vector3(-HALF_WIDTH - 0.2, 0.32, THREE.MathUtils.lerp(HALF_LENGTH, -HALF_LENGTH, t));
  }

  return new THREE.Vector3(HALF_WIDTH + 0.2, 0.32, THREE.MathUtils.lerp(-HALF_LENGTH, HALF_LENGTH, t));
}

export function getBaseDirection(edge: string): THREE.Vector3 {
  if (edge === 'near') return new THREE.Vector3(0, 0, 1);
  if (edge === 'far') return new THREE.Vector3(0, 0, -1);
  if (edge === 'left') return new THREE.Vector3(1, 0, 0);
  return new THREE.Vector3(-1, 0, 0);
}

export function getLaunchVelocity(params: LaunchParams): THREE.Vector3 {
  const base = getBaseDirection(params.edge);
  const yaw = THREE.MathUtils.degToRad(params.direction);
  const horizontal = base.clone().applyAxisAngle(Y_AXIS, yaw).normalize();
  const angle = THREE.MathUtils.degToRad(params.launchAngle);
  const sceneSpeed = params.speed / 4.8;

  return new THREE.Vector3(
    horizontal.x * Math.cos(angle) * sceneSpeed,
    Math.sin(angle) * sceneSpeed,
    horizontal.z * Math.cos(angle) * sceneSpeed,
  );
}

export function getFlightDuration(params: LaunchParams, groundY: number = BALL_RADIUS): number {
  const start = getLaunchStart(params);
  const velocity = getLaunchVelocity(params);
  return getFlightDurationFrom(start, velocity, groundY);
}

export function getProjectileState(params: LaunchParams, time: number): ProjectileState {
  const start = getLaunchStart(params);
  const velocity = getLaunchVelocity(params);
  return getProjectileStateFrom(start, velocity, time);
}

export function getFlightDurationFrom(start: THREE.Vector3, velocity: THREE.Vector3, groundY: number = BALL_RADIUS): number {
  return solveGroundTime(start.y, velocity.y, groundY);
}

export function getProjectileStateFrom(start: THREE.Vector3, velocity: THREE.Vector3, time: number): ProjectileState {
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

export function createTrajectory(params: LaunchParams, steps: number = 120): THREE.Vector3[] {
  return createTrajectoryFrom(getLaunchStart(params), getLaunchVelocity(params), steps);
}

export function createTrajectoryFrom(start: THREE.Vector3, velocity: THREE.Vector3, steps: number = 120): THREE.Vector3[] {
  const flightDuration = getFlightDurationFrom(start, velocity);
  const points: THREE.Vector3[] = [];

  for (let i = 0; i <= steps; i += 1) {
    const time = (flightDuration * i) / steps;
    points.push(getProjectileStateFrom(start, velocity, time).position);
  }

  return points;
}

export function predictLandingFromState(position: THREE.Vector3, velocity: THREE.Vector3): THREE.Vector3 {
  const time = solveGroundTime(position.y, velocity.y, BALL_RADIUS);
  const landing = position.clone().addScaledVector(velocity, time);
  landing.y = BALL_RADIUS;
  return clampCourtPoint(landing);
}

export function clampCourtPoint(point: THREE.Vector3): THREE.Vector3 {
  point.x = THREE.MathUtils.clamp(point.x, -HALF_WIDTH, HALF_WIDTH);
  point.z = THREE.MathUtils.clamp(point.z, -HALF_LENGTH, HALF_LENGTH);
  return point;
}

export function solveGroundTime(y: number, vy: number, groundY: number): number {
  const a = -0.5 * GRAVITY;
  const b = vy;
  const c = y - groundY;
  const discriminant = Math.max(0, b * b - 4 * a * c);
  const rootA = (-b - Math.sqrt(discriminant)) / (2 * a);
  const rootB = (-b + Math.sqrt(discriminant)) / (2 * a);
  return Math.max(rootA, rootB, 0.01);
}
