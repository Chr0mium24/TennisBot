import type * as THREE from 'three';
import type {
  CatchAttempt,
  LaunchParams,
  PlainVector,
  RobotCameraMountDef,
} from '@tennisbot/tennis-contracts';

export type {
  CatchAttempt,
  GazeboPose,
  LaunchParams,
  PlainVector,
  TelemetryData,
  ThreePose,
} from '@tennisbot/tennis-contracts';

export type CameraMountDef = RobotCameraMountDef;

export interface ProjectileState {
  position: THREE.Vector3;
  velocity: THREE.Vector3;
  landed: boolean;
  flightDuration: number;
}

export interface CameraPose {
  position: THREE.Vector3;
  yaw: number;
  pitch: number;
  forward: THREE.Vector3;
  right: THREE.Vector3;
  up: THREE.Vector3;
}

export interface CameraProjection {
  x: number;
  y: number;
  nx: number;
  ny: number;
  depth: number;
  visible: boolean;
}

export interface CameraFeedObs {
  id: string;
  label: string;
  fov: number;
  pose: CameraPose;
  projection: CameraProjection;
}

export interface RobotState {
  position: THREE.Vector3;
  yaw: number;
}

export interface SimState {
  phase: string;
  phaseStartedAt: number;
  ballStart: THREE.Vector3;
  ballVelocity: THREE.Vector3;
  flightDuration: number;
  robotPosition: THREE.Vector3;
  robotYaw: number;
  robotSpeed: number;
  caughtCount: number;
  lastEstimate: THREE.Vector3 | null;
  lastEstimateAt: number | null;
  observedVelocity: THREE.Vector3 | null;
  predictedLanding: THREE.Vector3;
  catchAttempt: CatchAttempt;
  lastTelemetryAt: number;
  done: boolean;
  nextAutoAt: number;
  autoRequested: boolean;
}

export interface TrackingObservation {
  feeds: CameraFeedObs[];
  estimatedBall: THREE.Vector3 | null;
}

export interface FallbackFeed {
  id: string;
  label: string;
  fov: number;
  visible: boolean;
  x: null;
  y: null;
  depth: null;
  pose: {
    position: PlainVector | null;
    forward: PlainVector | null;
    up: PlainVector | null;
  };
}

export type LaunchParamKey = keyof Pick<
  LaunchParams,
  'edgePosition' | 'speed' | 'direction' | 'launchHeight'
>;
