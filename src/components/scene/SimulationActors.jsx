import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { ROBOT_SPEED, ROBOT_TURN_RATE } from '../../constants/simulation.js';
import {
  clampCourtPoint,
  createTrajectory,
  getLaunchStart,
  getProjectileState,
  moveTowardXZ,
  predictLandingFromState,
} from '../../utils/physics.js';
import {
  angleToPoint,
  getRobotStart,
  observeBall,
  rotateYawToward,
} from '../../utils/tracking.js';
import { vectorToPlain } from '../../utils/vector.js';
import { RobotCar } from './RobotCar.jsx';

const SIM_PAD_SECONDS = 1.2;

export function SimulationActors({ params, launchTick, onTelemetry }) {
  const ballRef = useRef(null);
  const robotRef = useRef(null);
  const predictedRef = useRef(null);
  const estimateRef = useRef(null);
  const simRef = useRef(createRunState(params, 0));
  const trajectory = useMemo(() => createTrajectory(params), [params]);
  const trajectoryGeometry = useMemo(
    () => new THREE.BufferGeometry().setFromPoints(trajectory),
    [trajectory],
  );

  useEffect(() => {
    simRef.current = createRunState(params, 0);
  }, [params, launchTick]);

  useFrame(({ clock }, delta) => {
    const sim = simRef.current;
    if (sim.startedAt === 0) sim.startedAt = clock.elapsedTime;

    const elapsed = Math.min(
      clock.elapsedTime - sim.startedAt,
      sim.flightDuration + SIM_PAD_SECONDS,
    );
    const state = getProjectileState(params, elapsed);
    const observation = observeBall(state.position, {
      position: sim.robotPosition,
      yaw: sim.robotYaw,
    });
    const estimate = observation.estimatedBall ?? sim.lastEstimate;
    const predicted = getPredictedLanding(sim, estimate, elapsed);

    steerRobot(sim, estimate ?? state.position, predicted, delta);
    updateObjects({
      ballRef,
      robotRef,
      predictedRef,
      estimateRef,
      ball: state.position,
      estimate,
      predicted,
      sim,
    });

    if (clock.elapsedTime - sim.lastTelemetryAt > 0.08) {
      sim.lastTelemetryAt = clock.elapsedTime;
      onTelemetry(createTelemetry(sim, state, observation, estimate, predicted, elapsed));
    }
  });

  const start = getLaunchStart(params);

  return (
    <group>
      <line geometry={trajectoryGeometry}>
        <lineBasicMaterial color="#d9f24f" transparent opacity={0.72} />
      </line>
      <mesh ref={ballRef} castShadow>
        <sphereGeometry args={[0.22, 32, 32]} />
        <meshStandardMaterial color="#d9f24f" roughness={0.35} />
      </mesh>
      <mesh ref={estimateRef}>
        <sphereGeometry args={[0.11, 18, 18]} />
        <meshStandardMaterial color="#ffffff" emissive="#79c7ff" emissiveIntensity={0.65} />
      </mesh>
      <mesh position={start} castShadow>
        <sphereGeometry args={[0.14, 20, 20]} />
        <meshStandardMaterial color="#ff7a45" />
      </mesh>
      <mesh ref={predictedRef} rotation={[-Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.42, 0.035, 12, 36]} />
        <meshStandardMaterial color="#ff7a45" emissive="#ff4f1f" emissiveIntensity={0.38} />
      </mesh>
      <RobotCar ref={robotRef} />
    </group>
  );
}

function createRunState(params, startedAt) {
  const robot = getRobotStart(params.edge);
  const landing = trajectoryLanding(params);

  return {
    startedAt,
    flightDuration: getProjectileState(params, 999).flightDuration,
    robotPosition: robot.position,
    robotYaw: robot.yaw,
    lastEstimate: null,
    lastEstimateAt: null,
    observedVelocity: null,
    predictedLanding: landing,
    lastTelemetryAt: 0,
  };
}

function getPredictedLanding(sim, estimate, elapsed) {
  if (!estimate) return sim.predictedLanding;

  if (sim.lastEstimate && sim.lastEstimateAt !== null) {
    const dt = Math.max(0.016, elapsed - sim.lastEstimateAt);
    sim.observedVelocity = estimate.clone().sub(sim.lastEstimate).divideScalar(dt);
    sim.predictedLanding = predictLandingFromState(estimate, sim.observedVelocity);
  }

  sim.lastEstimate = estimate.clone();
  sim.lastEstimateAt = elapsed;
  return sim.predictedLanding;
}

function steerRobot(sim, lookAt, target, delta) {
  const nextYaw = angleToPoint(sim.robotPosition, lookAt);
  sim.robotYaw = rotateYawToward(sim.robotYaw, nextYaw, ROBOT_TURN_RATE * delta);
  moveTowardXZ(sim.robotPosition, target, ROBOT_SPEED * delta);
  clampCourtPoint(sim.robotPosition);
}

function updateObjects({ ballRef, robotRef, predictedRef, estimateRef, ball, estimate, predicted, sim }) {
  ballRef.current?.position.copy(ball);
  robotRef.current?.position.copy(sim.robotPosition);
  robotRef.current?.rotation.set(0, sim.robotYaw, 0);
  predictedRef.current?.position.set(predicted.x, 0.08, predicted.z);

  if (estimateRef.current && estimate) {
    estimateRef.current.visible = true;
    estimateRef.current.position.copy(estimate);
  } else if (estimateRef.current) {
    estimateRef.current.visible = false;
  }
}

function createTelemetry(sim, state, observation, estimate, predicted, elapsed) {
  return {
    elapsed,
    landed: state.landed,
    ball: vectorToPlain(state.position),
    estimate: vectorToPlain(estimate),
    predicted: vectorToPlain(predicted),
    car: {
      position: vectorToPlain(sim.robotPosition),
      yaw: Number(THREE.MathUtils.radToDeg(sim.robotYaw).toFixed(1)),
    },
    feeds: observation.feeds.map((feed) => ({
      id: feed.id,
      label: feed.label,
      fov: feed.fov,
      visible: feed.projection.visible,
      x: feed.projection.x,
      y: feed.projection.y,
      depth: feed.projection.depth,
    })),
  };
}

function trajectoryLanding(params) {
  const points = createTrajectory(params, 80);
  return points[points.length - 1].clone();
}
