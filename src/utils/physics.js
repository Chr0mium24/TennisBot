import * as THREE from 'three';
import { HALF_LENGTH, HALF_WIDTH } from '../constants/court.js';
import { BALL_RADIUS, GRAVITY, ROBOT_SIDE_MAX_Z } from '../constants/simulation.js';

const Y_AXIS = new THREE.Vector3(0, 1, 0);

export function getLaunchStart(params) {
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

export function getBaseDirection(edge) {
  if (edge === 'near') return new THREE.Vector3(0, 0, 1);
  if (edge === 'far') return new THREE.Vector3(0, 0, -1);
  if (edge === 'left') return new THREE.Vector3(1, 0, 0);
  return new THREE.Vector3(-1, 0, 0);
}

export function getLaunchVelocity(params) {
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

export function getFlightDuration(params, groundY = BALL_RADIUS) {
  const start = getLaunchStart(params);
  const velocity = getLaunchVelocity(params);
  return getFlightDurationFrom(start, velocity, groundY);
}

export function getProjectileState(params, time) {
  const start = getLaunchStart(params);
  const velocity = getLaunchVelocity(params);
  return getProjectileStateFrom(start, velocity, time);
}

export function getFlightDurationFrom(start, velocity, groundY = BALL_RADIUS) {
  return solveGroundTime(start.y, velocity.y, groundY);
}

export function getProjectileStateFrom(start, velocity, time) {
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

export function createTrajectory(params, steps = 120) {
  return createTrajectoryFrom(getLaunchStart(params), getLaunchVelocity(params), steps);
}

export function createTrajectoryFrom(start, velocity, steps = 120) {
  const flightDuration = getFlightDurationFrom(start, velocity);
  const points = [];

  for (let i = 0; i <= steps; i += 1) {
    const time = (flightDuration * i) / steps;
    points.push(getProjectileStateFrom(start, velocity, time).position);
  }

  return points;
}

export function predictLandingFromState(position, velocity) {
  const time = solveGroundTime(position.y, velocity.y, BALL_RADIUS);
  const landing = position.clone().addScaledVector(velocity, time);
  landing.y = BALL_RADIUS;
  return clampCourtPoint(landing);
}

export function clampCourtPoint(point) {
  point.x = THREE.MathUtils.clamp(point.x, -HALF_WIDTH, HALF_WIDTH);
  point.z = THREE.MathUtils.clamp(point.z, -HALF_LENGTH, HALF_LENGTH);
  return point;
}

export function clampRobotPoint(point) {
  point.x = THREE.MathUtils.clamp(point.x, -HALF_WIDTH + 0.45, HALF_WIDTH - 0.45);
  point.z = THREE.MathUtils.clamp(point.z, -HALF_LENGTH + 0.55, ROBOT_SIDE_MAX_Z);
  return point;
}

export function moveTowardXZ(current, target, maxDistance) {
  const delta = new THREE.Vector3(target.x - current.x, 0, target.z - current.z);
  const distance = delta.length();
  if (distance <= maxDistance || distance === 0) {
    current.x = target.x;
    current.z = target.z;
    return current;
  }

  delta.normalize().multiplyScalar(maxDistance);
  current.add(delta);
  return current;
}

export function solveGroundTime(y, vy, groundY) {
  const a = -0.5 * GRAVITY;
  const b = vy;
  const c = y - groundY;
  const discriminant = Math.max(0, b * b - 4 * a * c);
  const rootA = (-b - Math.sqrt(discriminant)) / (2 * a);
  const rootB = (-b + Math.sqrt(discriminant)) / (2 * a);
  return Math.max(rootA, rootB, 0.01);
}
