export interface Vector3 {
  x: number;
  y: number;
  z: number;
}

export type PlainVector = Vector3;

export type LaunchEdge = 'near' | 'far' | 'left' | 'right';

export interface LaunchParams {
  edge: LaunchEdge;
  edgePosition: number;
  speed: number;
  direction: number;
  launchHeight: number;
}

export interface RobotCameraMountDef {
  id: string;
  label: string;
  fov: number;
  yaw: number;
  pitch: number;
  position: [number, number, number];
}

export type CatchAttemptStatus = 'idle' | 'tracking' | 'caught' | 'missed';

export interface CatchAttempt {
  status: CatchAttemptStatus;
  arrivedAt: number | null;
  ballEventAt: number | null;
  leadTime: number | null;
  distance: number | null;
}

export interface RobotPose {
  x: number;
  y: number;
  z: number;
  yaw: number;
}

export type GazeboPose = RobotPose;
export type ThreePose = RobotPose;

export type TennisWorldSource = 'real-camera' | 'uploaded-video' | 'simulation';

export interface TennisWorldState {
  source: TennisWorldSource;
  ball: {
    position: Vector3 | null;
    observation: Vector3 | null;
    velocity: Vector3 | null;
    trail: Vector3[];
    prediction: Vector3[];
  };
  target: {
    position: Vector3 | null;
    timeToTargetSec: number | null;
    locked: boolean;
  };
  robot: {
    pose: RobotPose | null;
  };
  status: {
    active: boolean;
    healthy: boolean;
    message: string;
    phase: string;
  };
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
  vision?: TelemetryVisionPayload;
  feeds: TelemetryFeedPayload[];
}

export interface TelemetryVisionPayload {
  pipeline: string;
  frameId: number;
  imageWidth: number;
  imageHeight: number;
  detectorCenterRmsPx: number;
  monoCalibrationRmsPx: number;
  monoCalibrationBiasRmsPx: number;
  monoCalibrationResidualRmsPx: number;
  stereoCalibrationRmsPx: number;
  stereoCalibrationBiasRmsPx: number;
  stereoCalibrationResidualRmsPx: number;
  renderJitterRmsPx: number;
  reprojectionErrorPx: number | null;
  epipolarErrorPx: number | null;
  disparityPx: number | null;
}

export interface TelemetryYoloDetectionPayload {
  source: string;
  confidence: number;
  xPx: number;
  yPx: number;
  widthPx: number;
  heightPx: number;
  centerErrorPx: number;
}

export interface TelemetryFeedPayload {
  id: string;
  label: string;
  fov: number;
  visible: boolean;
  x: number;
  y: number;
  depth: number;
  detection?: TelemetryYoloDetectionPayload | null;
  pose: {
    position: PlainVector | null;
    forward: PlainVector | null;
    up: PlainVector | null;
  };
}

export type TrackingSourceMode = 'camera' | 'upload';
