import * as THREE from 'three';
import { HALF_LENGTH } from '@tennisbot/tennis-scene';
import { RETURN_ANGLE, RETURN_SPEED } from '../constants/simulation.js';
import {
  createTrajectoryFrom,
  getLaunchStart,
  getLaunchVelocity,
  getProjectileStateFrom,
  predictLandingFromState,
} from './physics.js';
import { getRobotStart } from './tracking.js';
import type { LaunchParams, ProjectileState, SimState } from '../types.js';

export const CATCH_RADIUS = 0.85;

export function createRunState(params: LaunchParams, phaseStartedAt: number): SimState {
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
    catchAttempt: {
      status: 'tracking',
      arrivedAt: null,
      ballEventAt: null,
      leadTime: null,
      distance: null,
    },
    lastTelemetryAt: 0,
    done: false,
    nextAutoAt: Number.POSITIVE_INFINITY,
    autoRequested: false,
  };
}

export function getPredictedLanding(sim: SimState, estimate: THREE.Vector3 | null, phaseTime: number): THREE.Vector3 {
  if (!estimate) return sim.predictedLanding;

  if (sim.lastEstimate && estimate === sim.lastEstimate) {
    return sim.predictedLanding;
  }

  if (sim.lastEstimateAt !== null && sim.lastEstimate) {
    const dt = Math.max(0.016, phaseTime - sim.lastEstimateAt);
    sim.observedVelocity = estimate.clone().sub(sim.lastEstimate).divideScalar(dt);
    sim.predictedLanding = predictLandingFromState(estimate, sim.observedVelocity);
  }

  sim.lastEstimate = estimate.clone();
  sim.lastEstimateAt = phaseTime;
  return sim.predictedLanding;
}

export function shouldReturnBall(sim: SimState, state: ProjectileState): boolean {
  if (sim.phase !== 'serve' || state.velocity.y > 0 || state.position.z > -0.25) return false;

  const dx = state.position.x - sim.robotPosition.x;
  const dz = state.position.z - sim.robotPosition.z;
  return Math.hypot(dx, dz) < CATCH_RADIUS && state.position.y < 0.9;
}

export function startReturn(sim: SimState, state: ProjectileState, now: number): void {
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

export function syncTrajectory(line: { geometry: THREE.BufferGeometry } | null, sim: SimState): void {
  if (!line) return;
  line.geometry.dispose();
  line.geometry = new THREE.BufferGeometry().setFromPoints(
    createTrajectoryFrom(sim.ballStart, sim.ballVelocity, 100),
  );
}
