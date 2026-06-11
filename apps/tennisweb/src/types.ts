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

export interface CameraImageSize {
  width: number;
  height: number;
}

export interface VisionNoiseModel {
  detectorCenterRmsPx: number;
  monoCalibrationBiasRmsPx: number;
  monoCalibrationResidualRmsPx: number;
  stereoCalibrationBiasRmsPx: number;
  stereoCalibrationResidualRmsPx: number;
  renderJitterRmsPx: number;
}

export interface SimulatedYoloDetection {
  source: 'simulated_detector';
  confidence: number;
  xPx: number;
  yPx: number;
  widthPx: number;
  heightPx: number;
  centerErrorPx: number;
}

export interface CameraFeedObs {
  id: string;
  label: string;
  fov: number;
  pose: CameraPose;
  projection: CameraProjection;
  detection: SimulatedYoloDetection | null;
  imageSize: CameraImageSize;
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
  frameId: number;
  pipeline: 'simulated_detector_triangulation';
  imageSize: CameraImageSize;
  noise: VisionNoiseModel;
  reprojectionErrorPx: number | null;
  epipolarErrorPx: number | null;
  disparityPx: number | null;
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

export type CameraInputMode = 'simulated' | 'real-video';

export interface CameraRigOffset {
  lateral: number;
  height: number;
}

export interface ReplayOffset {
  x: number;
  y: number;
  z: number;
}

export interface LocalStereoVideoPair {
  id: string;
  label: string;
  leftPath: string;
  rightPath: string;
  leftUrl: string;
  rightUrl: string;
}

export interface LocalTrajectoryReplayFrame {
  frameId: number;
  timestamp: number;
  point: PlainVector;
  velocity: PlainVector | null;
  confidence: number | null;
  reprojectionErrorPx: number | null;
}

export interface LocalTrajectoryReplay {
  id: string;
  leftPath: string;
  rightPath: string;
  createdAt: string;
  sourceMode: string;
  selectedFrames: number;
  matchRate: number | null;
  fps: number | null;
  bounceFrame: number | null;
  bounceTimestamp: number | null;
  bouncePosition: PlainVector | null;
  frames: LocalTrajectoryReplayFrame[];
}

export interface VideoReplayPrediction {
  active: boolean;
  frameId: number | null;
  timestamp: number;
  point: PlainVector | null;
  velocity: PlainVector | null;
  predicted: PlainVector | null;
  timeToLanding: number | null;
  confidence: number | null;
  reprojectionErrorPx: number | null;
  matchRate: number | null;
  sourceMode: string | null;
}

export type LaunchParamKey = keyof Pick<
  LaunchParams,
  'edgePosition' | 'speed' | 'direction' | 'launchHeight'
>;
