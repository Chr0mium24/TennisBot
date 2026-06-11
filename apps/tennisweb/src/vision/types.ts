import type * as THREE from 'three';
import type {
  CameraRigOffset,
  RobotState,
  TrackingObservation,
  VisionNoiseModel,
} from '../types.js';

export type VisionPipelineMode = 'truth-noisy' | 'backend-yolo' | 'replay-report';

export interface VisionBackendStatus {
  ok: boolean;
  mode: 'idle' | 'video' | 'camera';
  modelName: string | null;
  modelVersion: string | null;
  source: string | null;
  fps: number | null;
  latencyMs: number | null;
  message: string;
}

export interface Detection {
  classId: number;
  label: string;
  confidence: number;
  bbox: {
    x: number;
    y: number;
    width: number;
    height: number;
  };
  center: {
    x: number;
    y: number;
  };
}

export interface DetectionFrame {
  runId: string;
  cameraId: 'wide' | 'tele' | string;
  frameId: number;
  timestampSec: number;
  imageWidth: number;
  imageHeight: number;
  modelName: string;
  modelVersion: string;
  latencyMs: number;
  detections: Detection[];
}

export interface VisionPipelineConfig {
  mode: VisionPipelineMode;
  backendUrl: string;
  yolo: {
    enabled: boolean;
    confidenceThreshold: number;
    iouThreshold: number;
    maxDetections: number;
    targetClass: string;
  };
  noise: VisionNoiseModel & {
    enabled: boolean;
  };
  overlays: {
    showBoxes: boolean;
    showCenters: boolean;
    showRays: boolean;
    showTrajectory: boolean;
    showPrediction: boolean;
  };
}

export interface VisionPipelineMetrics {
  recentDetectionCount: number | null;
  triangulationSuccessRate: number | null;
}

export interface VisionPipelineObserveInput {
  truthBall: THREE.Vector3;
  robot: RobotState;
  cameraRigOffset: CameraRigOffset;
  timestamp?: number;
  frameId?: number;
  noiseRunId?: number | string;
  enableNoise?: boolean;
}

export interface VisionPipeline {
  status: VisionBackendStatus;
  latestDetectionFrame: DetectionFrame | null;
  metrics: VisionPipelineMetrics;
  observe(input: VisionPipelineObserveInput): TrackingObservation;
}

export type VisionStreamMessage =
  | { type: 'status'; status: VisionBackendStatus }
  | { type: 'detection'; frame: DetectionFrame }
  | { type: 'error'; message: string };
