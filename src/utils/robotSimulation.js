import * as THREE from 'three';
import { HALF_LENGTH } from '../constants/court.js';
import { RETURN_ANGLE, RETURN_SPEED, ROBOT_TURN_RATE } from '../constants/simulation.js';
import {
  clampRobotPoint,
  getLaunchStart,
  getLaunchVelocity,
  getProjectileStateFrom,
  moveTowardXZ,
  predictLandingFromState,
} from './physics.js';
import { angleToPoint, getRobotStart, rotateYawToward } from './tracking.js';

const CATCH_RADIUS = 0.85;

export function createRunState(params, phaseStartedAt) {
  const robot = getRobotStart();
  const ballStart = getLaunchStart({ ...params, edge: 'far' });
  const ballVelocity = getLaunchVelocity({ ...params, edge: 'far' });
  const flightDuration = getProjectileStateFrom(ballStart, ballVelocity, 999).flightDuration;

  return {
    phase: 'serve',
    phaseStartedAt,
    ballStart,
    ballVelocity,
    flightDuration,
    robotPosition: robot.position,
    robotYaw: robot.yaw,
    robotSpeed: 0,
    caughtCount: 0,
    lastEstimate: null,
    lastEstimateAt: null,
    observedVelocity: null,
    predictedLanding: predictLandingFromState(ballStart, ballVelocity),
    lastTelemetryAt: 0,
    done: false,
    nextAutoAt: Number.POSITIVE_INFINITY,
    autoRequested: false,
  };
}

export function getPredictedLanding(sim, estimate, phaseTime) {
  if (!estimate) return sim.predictedLanding;

  // 如果 estimate 和 lastEstimate 是同一个引用，说明没有新的观测数据，
  // 只是沿用了上一次的估计值。此时不应重新计算速度，否则速度会变成零向量，
  // 导致 predictedLanding 突变到当前球的位置。
  if (sim.lastEstimate && estimate === sim.lastEstimate) {
    return sim.predictedLanding;
  }

  if (sim.lastEstimateAt !== null) {
    const dt = Math.max(0.016, phaseTime - sim.lastEstimateAt);
    sim.observedVelocity = estimate.clone().sub(sim.lastEstimate).divideScalar(dt);
    sim.predictedLanding = predictLandingFromState(estimate, sim.observedVelocity);
  }

  sim.lastEstimate = estimate.clone();
  sim.lastEstimateAt = phaseTime;
  return sim.predictedLanding;
}

export function steerRobot(sim, lookAt, target, remainingTime, delta) {
  const nextYaw = angleToPoint(sim.robotPosition, lookAt);
  const targetAtRobotHeight = new THREE.Vector3(target.x, sim.robotPosition.y, target.z);
  const distance = sim.robotPosition.distanceTo(targetAtRobotHeight);

  sim.robotYaw = rotateYawToward(sim.robotYaw, nextYaw, ROBOT_TURN_RATE * delta);
  sim.robotSpeed = distance / remainingTime;
  moveTowardXZ(sim.robotPosition, target, sim.robotSpeed * delta);
  clampRobotPoint(sim.robotPosition);
}

export function shouldReturnBall(sim, state) {
  if (sim.phase !== 'serve' || state.velocity.y > 0 || state.position.z > -0.25) return false;

  const dx = state.position.x - sim.robotPosition.x;
  const dz = state.position.z - sim.robotPosition.z;
  return Math.hypot(dx, dz) < CATCH_RADIUS && state.position.y < 0.9;
}

export function startReturn(sim, state, now) {
  const target = new THREE.Vector3(-state.position.x * 0.55, 0.18, HALF_LENGTH - 1.6);
  const direction = target.sub(state.position).setY(0).normalize();
  const angle = THREE.MathUtils.degToRad(RETURN_ANGLE);

  sim.phase = 'return';
  sim.phaseStartedAt = now;
  sim.ballStart = state.position.clone();
  sim.ballVelocity = new THREE.Vector3(
    direction.x * Math.cos(angle) * RETURN_SPEED,
    Math.sin(angle) * RETURN_SPEED,
    direction.z * Math.cos(angle) * RETURN_SPEED,
  );
  sim.flightDuration = getProjectileStateFrom(sim.ballStart, sim.ballVelocity, 999).flightDuration;
  sim.predictedLanding = predictLandingFromState(sim.ballStart, sim.ballVelocity);
  sim.caughtCount += 1;
  sim.lastEstimate = null;
  sim.lastEstimateAt = null;
}
