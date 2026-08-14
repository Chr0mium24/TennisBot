import { useFrame, extend } from '@react-three/fiber';
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import {
  getLaunchStart,
  getProjectileStateFrom,
} from '../../utils/physics.js';
import { createRandomServe } from '../../utils/randomServe.js';
import {
  CATCH_RADIUS,
  createRunState,
  getPredictedLanding,
  shouldReturnBall,
  startReturn,
  syncTrajectory,
} from '../../utils/robotSimulation.js';
import { getRobotStart, rayFromProjection } from '../../utils/tracking.js';
import { vectorToPlain } from '../../utils/vector.js';
import { useVisionPipeline } from '../../vision/useVisionPipeline.js';
import { RobotCar } from '@tennisbot/tennis-scene';
import { connect, publishTargetPose, subscribeRobotPose } from '@tennisbot/tennis-ros';
import { gazeboToThree, threeToGazebo } from '@tennisbot/tennis-contracts';
import type {
  LaunchParams,
  SimState,
  TelemetryData,
  GazeboPose,
  CameraFeedObs,
  CameraRigOffset,
  LocalTrajectoryReplay,
  ReplayOffset,
  TrackingObservation,
  VideoReplayPrediction,
} from '../../types';
import type { VisionPipelineConfig } from '../../vision/types.js';

extend({ Line: THREE.Line });

const Line = 'line' as any;

const AUTO_DELAY = 0.9;
const TARGET_UPDATE_HZ = 40;
const TARGET_MIN_DIST = 0.02;
const TARGET_MIN_INTERVAL = 1 / TARGET_UPDATE_HZ;
const TARGET_HEARTBEAT_INTERVAL = 0.4;

interface SimulationActorsProps {
  params: LaunchParams;
  launchTick: number;
  autoMode: boolean;
  paused: boolean;
  cameraRigOffset: CameraRigOffset;
  visionConfig: VisionPipelineConfig;
  lockRobot: boolean;
  videoReplay: VideoReplayPrediction | null;
  selectedReplay: LocalTrajectoryReplay | null;
  showReplayTrajectory: boolean;
  replayOffset: ReplayOffset;
  onAutoServe: (nextParams: LaunchParams) => void;
  onTelemetry: (data: TelemetryData) => void;
}

export function SimulationActors({
  params,
  launchTick,
  autoMode,
  paused,
  cameraRigOffset,
  visionConfig,
  lockRobot,
  videoReplay,
  selectedReplay,
  showReplayTrajectory,
  replayOffset,
  onAutoServe,
  onTelemetry,
}: SimulationActorsProps) {
  const ballRef = useRef<THREE.Mesh>(null);
  const robotRef = useRef<THREE.Group>(null);
  const predictedRef = useRef<THREE.Mesh>(null);
  const estimateRef = useRef<THREE.Mesh>(null);
  const trajectoryRef = useRef<THREE.Line>(null);
  const rayWideRef = useRef<THREE.Line>(null);
  const rayTeleRef = useRef<THREE.Line>(null);
  const simRef = useRef<SimState>(createRunState(params, 0));
  const pausedRef = useRef(paused);
  const logOnceRef = useRef(false);
  pausedRef.current = paused;
  const gazeboPoseRef = useRef<GazeboPose | null>(null);
  const lastTargetRef = useRef<{ x: number; y: number; t: number }>({ x: NaN, y: NaN, t: 0 });
  const lastTargetSentAt = useRef(0);
  const staticRobot = useRef(getRobotStart());
  const visionPipeline = useVisionPipeline(visionConfig);

  useEffect(() => {
    connect();
    const sub = subscribeRobotPose((pose: GazeboPose) => {
      gazeboPoseRef.current = pose;
    });
    return () => { sub.unsubscribe(); };
  }, []);

  useEffect(() => {
    simRef.current = createRunState(params, 0);
    syncTrajectory(trajectoryRef.current, simRef.current);
    lastTargetRef.current = { x: NaN, y: NaN, t: 0 };
  }, [params, launchTick]);

  const inReplayMode = videoReplay !== null;

  useEffect(() => {
    if (!inReplayMode) return;
    const line = trajectoryRef.current;
    if (!line) return;

    if (showReplayTrajectory && selectedReplay?.frames.length) {
      const frames = selectedReplay.frames;
      const MAX_POINTS = 300;
      const step = Math.max(1, Math.ceil(frames.length / MAX_POINTS));
      const points: THREE.Vector3[] = [];
      for (let i = 0; i < frames.length; i += step) {
        const f = frames[i];
        points.push(new THREE.Vector3(f.point.x + replayOffset.x, f.point.y + replayOffset.y, f.point.z - replayOffset.z));
      }
      line.geometry.dispose();
      line.geometry = new THREE.BufferGeometry().setFromPoints(points);
    } else {
      line.geometry.dispose();
      line.geometry = new THREE.BufferGeometry();
    }
  }, [inReplayMode, showReplayTrajectory, selectedReplay, replayOffset]);

  useFrame(({ clock }, delta) => {
    const sim = simRef.current;
    if (sim.phaseStartedAt === 0) sim.phaseStartedAt = clock.elapsedTime;

    const gzPose = gazeboPoseRef.current;
    if (lockRobot) {
      sim.robotPosition.copy(staticRobot.current.position);
      sim.robotYaw = staticRobot.current.yaw;
    } else if (gzPose) {
      const threePose = gazeboToThree(gzPose);
      sim.robotPosition.set(threePose.x, threePose.y, threePose.z);
      sim.robotYaw = threePose.yaw;
    }

    if (lockRobot && videoReplay) {
      const replayBall = videoReplay.point
        ? new THREE.Vector3(videoReplay.point.x + replayOffset.x, videoReplay.point.y + replayOffset.y, videoReplay.point.z - replayOffset.z)
        : null;
      const replayPredicted = videoReplay.predicted
        ? new THREE.Vector3(videoReplay.predicted.x + replayOffset.x, videoReplay.predicted.y + replayOffset.y, videoReplay.predicted.z - replayOffset.z)
        : null;
      const replayVelocity = videoReplay.velocity
        ? new THREE.Vector3(videoReplay.velocity.x, videoReplay.velocity.y, videoReplay.velocity.z)
        : null;
      const replayObservation = replayBall
        ? visionPipeline.observe({
            truthBall: replayBall,
            robot: { position: sim.robotPosition, yaw: sim.robotYaw },
            cameraRigOffset,
            enableNoise: false,
            timestamp: videoReplay.timestamp,
            noiseRunId: launchTick,
          })
        : visionPipeline.observe({
            truthBall: new THREE.Vector3(0, 0, 1000),
            robot: { position: sim.robotPosition, yaw: sim.robotYaw },
            cameraRigOffset,
            enableNoise: false,
            timestamp: videoReplay.timestamp,
            noiseRunId: launchTick,
          });
      const trackingObservation = replayBall
        ? replayObservation
        : { ...replayObservation, estimatedBall: null, reprojectionErrorPx: null, epipolarErrorPx: null, disparityPx: null };

      updateObjects({
        ballRef,
        robotRef,
        predictedRef,
        estimateRef,
        trajectoryRef,
        rayWideRef,
        rayTeleRef,
        ball: replayBall,
        estimate: trackingObservation.estimatedBall ?? replayBall,
        predicted: replayPredicted,
        sim,
        trackingObservation,
        overlays: visionConfig.overlays,
      });

      onTelemetry(createReplayTelemetry(sim, trackingObservation, replayBall, replayVelocity, replayPredicted, videoReplay));
      return;
    }

    if (pausedRef.current) {
      sim.phaseStartedAt += delta;
      const phaseTime = Math.max(0, clock.elapsedTime - sim.phaseStartedAt);
      const state = getProjectileStateFrom(sim.ballStart, sim.ballVelocity, phaseTime);
      const trackingObservation = visionPipeline.observe({
        truthBall: state.position,
        robot: {
          position: sim.robotPosition,
          yaw: sim.robotYaw,
        },
        cameraRigOffset,
        timestamp: phaseTime,
        noiseRunId: launchTick,
      });
      const trackingEnabled = sim.phase === 'serve';
      const estimate = trackingEnabled ? (trackingObservation.estimatedBall ?? sim.lastEstimate) : null;
      const predicted = trackingEnabled
        ? getPredictedLanding(sim, estimate, phaseTime)
        : sim.predictedLanding;
      updateObjects({ ballRef, robotRef, predictedRef, estimateRef, trajectoryRef, rayWideRef, rayTeleRef, ball: state.position, estimate, predicted, sim, trackingObservation, overlays: visionConfig.overlays });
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
      onAutoServe(createRandomServe(params));
      return;
    }

    const phaseTime = Math.max(0, clock.elapsedTime - sim.phaseStartedAt);
    const state = getProjectileStateFrom(sim.ballStart, sim.ballVelocity, phaseTime);
    const trackingObservation = visionPipeline.observe({
      truthBall: state.position,
      robot: {
        position: sim.robotPosition,
        yaw: sim.robotYaw,
      },
      cameraRigOffset,
      timestamp: phaseTime,
      noiseRunId: launchTick,
    });
    const trackingEnabled = sim.phase === 'serve';
    const estimate = trackingEnabled ? (trackingObservation.estimatedBall ?? sim.lastEstimate) : null;
    const predicted = trackingEnabled
      ? getPredictedLanding(sim, estimate, phaseTime)
      : sim.predictedLanding;
    const remainingTime = Math.max(0.05, sim.flightDuration - phaseTime);

    sim.robotSpeed = 0;
    markRobotArrival(sim, predicted, phaseTime);

    if (!lockRobot && trackingEnabled && predicted && gzPose) {
      const gzTarget = threeToGazebo({ x: predicted.x, z: predicted.z });
      const prev = lastTargetRef.current;
      const dt = clock.elapsedTime - lastTargetSentAt.current;
      const dist = Math.hypot(gzTarget.x - prev.x, gzTarget.y - prev.y);
      const firstTarget = Number.isNaN(prev.x);
      const targetMoved = dist > TARGET_MIN_DIST && dt >= TARGET_MIN_INTERVAL;
      const heartbeatDue = dt >= TARGET_HEARTBEAT_INTERVAL;
      if (firstTarget || targetMoved || heartbeatDue) {
        lastTargetRef.current = { x: gzTarget.x, y: gzTarget.y, t: remainingTime };
        lastTargetSentAt.current = clock.elapsedTime;
        publishTargetPose(gzTarget, remainingTime);
      }
    }

    if (shouldReturnBall(sim, state)) {
      markCatchResult(sim, 'caught', phaseTime, horizontalDistance(state.position, sim.robotPosition));
      startReturn(sim, state, clock.elapsedTime);
      syncTrajectory(trajectoryRef.current, sim);
    } else if (state.landed && !sim.done) {
      if (sim.phase === 'serve') {
        markCatchResult(sim, 'missed', phaseTime, horizontalDistance(state.position, sim.robotPosition));
      }
      sim.done = true;
      sim.nextAutoAt = clock.elapsedTime + AUTO_DELAY;
    }

    updateObjects({ ballRef, robotRef, predictedRef, estimateRef, trajectoryRef, rayWideRef, rayTeleRef, ball: state.position, estimate, predicted, sim, trackingObservation, overlays: visionConfig.overlays });

    if (clock.elapsedTime - sim.lastTelemetryAt > 0.016) {
      sim.lastTelemetryAt = clock.elapsedTime;
      onTelemetry(createTelemetry(sim, state, trackingObservation, estimate, predicted, phaseTime, autoMode));
    }
  });

  const start = getLaunchStart(params);

  return (
    <group>
      <Line ref={trajectoryRef} onUpdate={(self: any) => self.layers.set(1)}>
        <bufferGeometry />
        <lineBasicMaterial color="#d9f24f" transparent opacity={0.72} />
      </Line>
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
      <Line ref={rayWideRef} onUpdate={(self: any) => self.layers.set(1)}>
        <bufferGeometry />
        <lineBasicMaterial color="#10b981" transparent opacity={0.9} />
      </Line>
      <Line ref={rayTeleRef} onUpdate={(self: any) => self.layers.set(1)}>
        <bufferGeometry />
        <lineBasicMaterial color="#f43f5e" transparent opacity={0.9} />
      </Line>
      <RobotCar ref={robotRef} />
    </group>
  );
}

interface UpdateObjectsParams {
  ballRef: React.RefObject<THREE.Mesh | null>;
  robotRef: React.RefObject<THREE.Group | null>;
  predictedRef: React.RefObject<THREE.Mesh | null>;
  estimateRef: React.RefObject<THREE.Mesh | null>;
  trajectoryRef: React.RefObject<THREE.Line | null>;
  rayWideRef: React.RefObject<THREE.Line | null>;
  rayTeleRef: React.RefObject<THREE.Line | null>;
  ball: THREE.Vector3 | null;
  estimate: THREE.Vector3 | null;
  predicted: THREE.Vector3 | null;
  sim: SimState;
  trackingObservation: TrackingObservation;
  overlays: VisionPipelineConfig['overlays'];
}

function updateObjects({
  ballRef, robotRef, predictedRef, estimateRef, trajectoryRef, rayWideRef, rayTeleRef,
  ball, estimate, predicted, sim, trackingObservation, overlays,
}: UpdateObjectsParams): void {
  if (ballRef.current) {
    ballRef.current.visible = Boolean(ball);
    if (ball) ballRef.current.position.copy(ball);
  }
  robotRef.current?.position.copy(sim.robotPosition);
  robotRef.current?.rotation.set(0, sim.robotYaw, 0);
  if (predictedRef.current) {
    predictedRef.current.visible = overlays.showPrediction && Boolean(predicted);
    if (predicted) predictedRef.current.position.set(predicted.x, 0.08, predicted.z);
  }

  if (trajectoryRef.current) {
    trajectoryRef.current.visible = overlays.showTrajectory;
  }

  if (estimateRef.current && estimate && overlays.showCenters) {
    estimateRef.current.visible = true;
    estimateRef.current.position.copy(estimate);
  } else if (estimateRef.current) {
    estimateRef.current.visible = false;
  }

  updateRay(rayWideRef.current, trackingObservation?.feeds?.find((f: CameraFeedObs) => f.id === 'wide') ?? null, overlays.showRays);
  updateRay(rayTeleRef.current, trackingObservation?.feeds?.find((f: CameraFeedObs) => f.id === 'tele') ?? null, overlays.showRays);
}

function updateRay(
  line: THREE.Line | null,
  feed: CameraFeedObs | null | undefined,
  showRays: boolean,
): void {
  if (!line) return;
  line.visible = showRays;
  if (!showRays || !feed?.projection?.visible) {
    line.geometry.dispose();
    line.geometry = new THREE.BufferGeometry();
    return;
  }
  const { origin, direction } = rayFromProjection(feed);
  const target = origin.clone().addScaledVector(direction, Math.max(1, feed.projection.depth));
  line.geometry.dispose();
  line.geometry = new THREE.BufferGeometry().setFromPoints([origin, target]);
}

function markRobotArrival(sim: SimState, predicted: THREE.Vector3, phaseTime: number): void {
  if (sim.phase !== 'serve' || sim.catchAttempt.arrivedAt !== null) return;

  const distance = horizontalDistance(predicted, sim.robotPosition);
  if (distance <= CATCH_RADIUS) {
    sim.catchAttempt.arrivedAt = phaseTime;
    sim.catchAttempt.distance = Number(distance.toFixed(2));
  }
}

function markCatchResult(
  sim: SimState,
  status: 'caught' | 'missed',
  phaseTime: number,
  distance: number,
): void {
  if (sim.catchAttempt.status !== 'tracking') return;

  if (sim.catchAttempt.arrivedAt === null && status === 'caught') {
    sim.catchAttempt.arrivedAt = phaseTime;
  }

  const leadTime =
    sim.catchAttempt.arrivedAt === null
      ? null
      : Math.max(0, phaseTime - sim.catchAttempt.arrivedAt);

  sim.catchAttempt = {
    status,
    arrivedAt: sim.catchAttempt.arrivedAt,
    ballEventAt: phaseTime,
    leadTime: leadTime === null ? null : Number(leadTime.toFixed(2)),
    distance: Number(distance.toFixed(2)),
  };
}

function horizontalDistance(a: THREE.Vector3, b: THREE.Vector3): number {
  return Math.hypot(a.x - b.x, a.z - b.z);
}

function createTelemetry(
  sim: SimState,
  state: { position: THREE.Vector3; velocity: THREE.Vector3; landed: boolean },
  observation: TrackingObservation,
  estimate: THREE.Vector3 | null,
  predicted: THREE.Vector3,
  phaseTime: number,
  autoMode: boolean,
): TelemetryData {
  return {
    elapsed: phaseTime,
    phase: sim.phase,
    autoMode,
    landed: state.landed,
    caughtCount: sim.caughtCount,
    catchAttempt: { ...sim.catchAttempt },
    landingTime: Number(sim.flightDuration.toFixed(2)),
    timeToLanding: Number(Math.max(0, sim.flightDuration - phaseTime).toFixed(2)),
    ball: vectorToPlain(state.position),
    estimate: vectorToPlain(estimate),
    predicted: vectorToPlain(predicted),
    observedVelocity: sim.observedVelocity ? vectorToPlain(sim.observedVelocity) : null,
    car: {
      position: vectorToPlain(sim.robotPosition),
      yaw: Number(THREE.MathUtils.radToDeg(sim.robotYaw).toFixed(1)),
      speed: Number(sim.robotSpeed.toFixed(2)),
    },
    vision: createVisionTelemetry(observation),
    feeds: observation.feeds.map((feed) => createFeedTelemetry(feed, sim.phase === 'serve' && feed.projection.visible)),
  };
}

function createReplayTelemetry(
  sim: SimState,
  observation: TrackingObservation,
  point: THREE.Vector3 | null,
  velocity: THREE.Vector3 | null,
  predicted: THREE.Vector3 | null,
  replay: VideoReplayPrediction,
): TelemetryData {
  return {
    elapsed: replay.timestamp,
    phase: 'video-replay',
    autoMode: false,
    landed: false,
    caughtCount: sim.caughtCount,
    catchAttempt: {
      status: 'idle',
      arrivedAt: null,
      ballEventAt: null,
      leadTime: null,
      distance: null,
    },
    landingTime:
      typeof replay.timeToLanding === 'number'
        ? Number((replay.timestamp + replay.timeToLanding).toFixed(2))
        : 0,
    timeToLanding: typeof replay.timeToLanding === 'number' ? Number(replay.timeToLanding.toFixed(2)) : 0,
    ball: vectorToPlain(point),
    estimate: vectorToPlain(observation.estimatedBall),
    predicted: vectorToPlain(predicted),
    observedVelocity: vectorToPlain(velocity),
    car: {
      position: vectorToPlain(sim.robotPosition),
      yaw: Number(THREE.MathUtils.radToDeg(sim.robotYaw).toFixed(1)),
      speed: 0,
    },
    vision: {
      ...createVisionTelemetry(observation),
      pipeline: replay.sourceMode ?? 'video_replay_report',
      reprojectionErrorPx: replay.reprojectionErrorPx ?? observation.reprojectionErrorPx,
    },
    feeds: observation.feeds.map((feed) => createFeedTelemetry(feed, feed.projection.visible)),
  };
}

function createVisionTelemetry(observation: TrackingObservation): NonNullable<TelemetryData['vision']> {
  const monoCalibrationRmsPx = combinedRms(
    observation.noise.monoCalibrationBiasRmsPx,
    observation.noise.monoCalibrationResidualRmsPx,
  );
  const stereoCalibrationRmsPx = combinedRms(
    observation.noise.stereoCalibrationBiasRmsPx,
    observation.noise.stereoCalibrationResidualRmsPx,
  );

  return {
    pipeline: observation.pipeline,
    frameId: observation.frameId,
    imageWidth: observation.imageSize.width,
    imageHeight: observation.imageSize.height,
    detectorCenterRmsPx: observation.noise.detectorCenterRmsPx,
    monoCalibrationRmsPx,
    monoCalibrationBiasRmsPx: observation.noise.monoCalibrationBiasRmsPx,
    monoCalibrationResidualRmsPx: observation.noise.monoCalibrationResidualRmsPx,
    stereoCalibrationRmsPx,
    stereoCalibrationBiasRmsPx: observation.noise.stereoCalibrationBiasRmsPx,
    stereoCalibrationResidualRmsPx: observation.noise.stereoCalibrationResidualRmsPx,
    renderJitterRmsPx: observation.noise.renderJitterRmsPx,
    reprojectionErrorPx: nullableFixed(observation.reprojectionErrorPx, 3),
    epipolarErrorPx: nullableFixed(observation.epipolarErrorPx, 3),
    disparityPx: nullableFixed(observation.disparityPx, 3),
  };
}

function createFeedTelemetry(
  feed: CameraFeedObs,
  visible: boolean,
): TelemetryData['feeds'][number] {
  return {
    id: feed.id,
    label: feed.label,
    fov: feed.fov,
    visible,
    x: feed.projection.x,
    y: feed.projection.y,
    depth: feed.projection.depth,
    detection: feed.detection
      ? {
          source: feed.detection.source,
          confidence: Number(feed.detection.confidence.toFixed(3)),
          xPx: Number(feed.detection.xPx.toFixed(2)),
          yPx: Number(feed.detection.yPx.toFixed(2)),
          widthPx: Number(feed.detection.widthPx.toFixed(2)),
          heightPx: Number(feed.detection.heightPx.toFixed(2)),
          centerErrorPx: Number(feed.detection.centerErrorPx.toFixed(3)),
        }
      : null,
    pose: {
      position: vectorToPlain(feed.pose.position),
      forward: vectorToPlain(feed.pose.forward),
      up: vectorToPlain(feed.pose.up),
    },
  };
}

function nullableFixed(value: number | null, digits: number): number | null {
  return typeof value === 'number' ? Number(value.toFixed(digits)) : null;
}

function combinedRms(...values: number[]): number {
  return Number(Math.sqrt(values.reduce((sum, value) => sum + value * value, 0)).toFixed(3));
}
