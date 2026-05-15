import { useFrame } from '@react-three/fiber';
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import {
  createTrajectoryFrom,
  getLaunchStart,
  getProjectileStateFrom,
} from '../../utils/physics.js';
import { createRandomServe } from '../../utils/randomServe.js';
import {
  createRunState,
  getPredictedLanding,
  shouldReturnBall,
  startReturn,
  steerRobot,
} from '../../utils/robotSimulation.js';
import { observeBall } from '../../utils/tracking.js';
import { vectorToPlain } from '../../utils/vector.js';
import { RobotCar } from './RobotCar.jsx';

const AUTO_DELAY = 0.9;

export function SimulationActors({ params, launchTick, autoMode, paused, onAutoServe, onTelemetry }) {
  const ballRef = useRef(null);
  const robotRef = useRef(null);
  const predictedRef = useRef(null);
  const estimateRef = useRef(null);
  const trajectoryRef = useRef(null);
  const simRef = useRef(createRunState(params, 0));
  const pausedRef = useRef(paused);
  const logOnceRef = useRef(false);
  pausedRef.current = paused;

  useEffect(() => {
    simRef.current = createRunState(params, 0);
    syncTrajectory(trajectoryRef.current, simRef.current);
  }, [params, launchTick]);

  useFrame(({ clock }, delta) => {
    const sim = simRef.current;
    if (sim.phaseStartedAt === 0) sim.phaseStartedAt = clock.elapsedTime;

    if (pausedRef.current) {
      sim.phaseStartedAt += delta;
      const phaseTime = Math.max(0, clock.elapsedTime - sim.phaseStartedAt);
      const state = getProjectileStateFrom(sim.ballStart, sim.ballVelocity, phaseTime);
      const trackingObservation = observeBall(state.position, {
        position: sim.robotPosition,
        yaw: sim.robotYaw,
      });
      const trackingEnabled = sim.phase === 'serve';
      const estimate = trackingEnabled ? trackingObservation.estimatedBall ?? sim.lastEstimate : null;
      const predicted = trackingEnabled
        ? getPredictedLanding(sim, estimate, phaseTime)
        : sim.predictedLanding;
      updateObjects({ ballRef, robotRef, predictedRef, estimateRef, ball: state.position, estimate, predicted, sim });
      if (!logOnceRef.current) {
        logOnceRef.current = true;
        console.log('=== PAUSED DEBUG ===', {
          phaseTime,
          ball: vectorToPlain(state.position),
          ballVelocity: vectorToPlain(state.velocity),
          trackingEnabled,
          feeds: trackingObservation.feeds.map((f) => ({
            id: f.id,
            visible: f.projection.visible,
            x: f.projection.x,
            y: f.projection.y,
            depth: f.projection.depth,
            pose: {
              position: vectorToPlain(f.pose.position),
              forward: vectorToPlain(f.pose.forward),
              up: vectorToPlain(f.pose.up),
            },
          })),
          estimatedBall: trackingObservation.estimatedBall
            ? vectorToPlain(trackingObservation.estimatedBall)
            : null,
          lastEstimate: sim.lastEstimate ? vectorToPlain(sim.lastEstimate) : null,
          observedVelocity: sim.observedVelocity ? vectorToPlain(sim.observedVelocity) : null,
          predictedLanding: vectorToPlain(predicted),
          robotPosition: vectorToPlain(sim.robotPosition),
          robotYaw: sim.robotYaw,
          robotSpeed: sim.robotSpeed,
        });
      }
      return;
    } else {
      logOnceRef.current = false;
    }

    if (autoMode && sim.done && clock.elapsedTime >= sim.nextAutoAt && !sim.autoRequested) {
      sim.autoRequested = true;
      onAutoServe(createRandomServe());
      return;
    }

    const phaseTime = Math.max(0, clock.elapsedTime - sim.phaseStartedAt);
    const state = getProjectileStateFrom(sim.ballStart, sim.ballVelocity, phaseTime);
    const trackingObservation = observeBall(state.position, {
      position: sim.robotPosition,
      yaw: sim.robotYaw,
    });
    const trackingEnabled = sim.phase === 'serve';
    const estimate = trackingEnabled ? trackingObservation.estimatedBall ?? sim.lastEstimate : null;
    const predicted = trackingEnabled
      ? getPredictedLanding(sim, estimate, phaseTime)
      : sim.predictedLanding;
    const remainingTime = Math.max(0.05, sim.flightDuration - phaseTime);

    if (trackingEnabled) {
      steerRobot(sim, estimate ?? state.position, predicted, remainingTime, delta);
    } else {
      sim.robotSpeed = 0;
    }

    if (shouldReturnBall(sim, state)) {
      startReturn(sim, state, clock.elapsedTime);
      syncTrajectory(trajectoryRef.current, sim);
    } else if (state.landed && !sim.done) {
      sim.done = true;
      sim.nextAutoAt = clock.elapsedTime + AUTO_DELAY;
    }

    updateObjects({ ballRef, robotRef, predictedRef, estimateRef, ball: state.position, estimate, predicted, sim });

    const cameraObservation = observeBall(state.position, {
      position: sim.robotPosition,
      yaw: sim.robotYaw,
    });

    if (clock.elapsedTime - sim.lastTelemetryAt > 0.016) {
      sim.lastTelemetryAt = clock.elapsedTime;
      onTelemetry(createTelemetry(sim, state, cameraObservation, estimate, predicted, phaseTime, autoMode));
    }
  });

  const start = getLaunchStart(params);

  return (
    <group>
      <line ref={trajectoryRef} onUpdate={(self) => self.layers.set(1)}>
        <bufferGeometry />
        <lineBasicMaterial color="#d9f24f" transparent opacity={0.72} />
      </line>
      <mesh ref={ballRef} castShadow>
        <sphereGeometry args={[0.22, 32, 32]} />
        <meshStandardMaterial color="#d9f24f" roughness={0.35} />
      </mesh>
      <mesh ref={estimateRef} onUpdate={(self) => self.layers.set(1)}>
        <sphereGeometry args={[0.11, 18, 18]} />
        <meshStandardMaterial color="#ffffff" emissive="#79c7ff" emissiveIntensity={0.65} />
      </mesh>
      <mesh position={start} castShadow>
        <sphereGeometry args={[0.14, 20, 20]} />
        <meshStandardMaterial color="#ff7a45" />
      </mesh>
      <mesh ref={predictedRef} rotation={[-Math.PI / 2, 0, 0]} onUpdate={(self) => self.layers.set(1)}>
        <torusGeometry args={[0.42, 0.035, 12, 36]} />
        <meshStandardMaterial color="#ff7a45" emissive="#ff4f1f" emissiveIntensity={0.38} />
      </mesh>
      <RobotCar ref={robotRef} />
    </group>
  );
}

function syncTrajectory(line, sim) {
  if (!line) return;
  line.geometry.dispose();
  line.geometry = new THREE.BufferGeometry().setFromPoints(
    createTrajectoryFrom(sim.ballStart, sim.ballVelocity, 100),
  );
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

function createTelemetry(sim, state, observation, estimate, predicted, phaseTime, autoMode) {
  return {
    elapsed: phaseTime,
    phase: sim.phase,
    autoMode,
    landed: state.landed,
    caughtCount: sim.caughtCount,
    ball: vectorToPlain(state.position),
    estimate: vectorToPlain(estimate),
    predicted: vectorToPlain(predicted),
    car: {
      position: vectorToPlain(sim.robotPosition),
      yaw: Number(THREE.MathUtils.radToDeg(sim.robotYaw).toFixed(1)),
      speed: Number(sim.robotSpeed.toFixed(2)),
    },
    feeds: observation.feeds.map((feed) => ({
      id: feed.id,
      label: feed.label,
      fov: feed.fov,
      visible: sim.phase === 'serve' && feed.projection.visible,
      x: feed.projection.x,
      y: feed.projection.y,
      depth: feed.projection.depth,
      pose: {
        position: vectorToPlain(feed.pose.position),
        forward: vectorToPlain(feed.pose.forward),
        up: vectorToPlain(feed.pose.up),
      },
    })),
  };
}
