import type * as THREE from 'three';

export interface LaunchParams {
  edge: string;
  edgePosition: number;
  speed: number;
  direction: number;
  launchHeight: number;
}

export interface ProjectileState {
  position: THREE.Vector3;
  velocity: THREE.Vector3;
  landed: boolean;
  flightDuration: number;
}

export interface CameraMountDef {
  id: string;
  label: string;
  fov: number;
  yaw: number;
  pitch: number;
  position: [number, number, number];
}

export interface PlainVector {
  x: number;
  y: number;
  z: number;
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

export type CatchAttemptStatus = 'tracking' | 'caught' | 'missed';

export interface CatchAttempt {
  status: CatchAttemptStatus;
  arrivedAt: number | null;
  ballEventAt: number | null;
  leadTime: number | null;
  distance: number | null;
}

export interface GazeboPose {
  x: number;
  y: number;
  z: number;
  yaw: number;
}

export interface ThreePose {
  x: number;
  y: number;
  z: number;
  yaw: number;
}

export interface TrackingObservation {
  feeds: CameraFeedObs[];
  estimatedBall: THREE.Vector3 | null;
}

export interface TelemetryData {
  elapsed: number;
  phase: string;
  autoMode: boolean;
  landed: boolean;
  caughtCount: number;
  catchAttempt: CatchAttempt;
  landingTime: number;
  timeToLanding: number;
  ball: PlainVector | null;
  estimate: PlainVector | null;
  predicted: PlainVector | null;
  observedVelocity: PlainVector | null;
  car: {
    position: PlainVector | null;
    yaw: number;
    speed: number;
  };
  feeds: TelemetryFeedPayload[];
}

export interface TelemetryFeedPayload {
  id: string;
  label: string;
  fov: number;
  visible: boolean;
  x: number;
  y: number;
  depth: number;
  pose: {
    position: PlainVector | null;
    forward: PlainVector | null;
    up: PlainVector | null;
  };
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

export type TrackingSourceMode = 'simulation' | 'camera' | 'upload';
