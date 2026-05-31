export interface PlainVector {
  x: number;
  y: number;
  z: number;
}

export type CatchAttemptStatus = 'idle' | 'tracking' | 'caught' | 'missed';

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

export type TrackingSourceMode = 'camera' | 'upload';
