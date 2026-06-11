import { VISION_NOISE } from '../constants/simulation.js';
import type {
  VisionBackendStatus,
  VisionPipelineConfig,
  VisionPipelineMetrics,
} from './types.js';

export const DEFAULT_VISION_BACKEND_STATUS: VisionBackendStatus = {
  ok: true,
  mode: 'idle',
  modelName: 'truth-noisy',
  modelVersion: 'simulated',
  source: 'simulation',
  fps: 30,
  latencyMs: 0,
  message: '使用仿真真值投影和可调噪声。',
};

export const BACKEND_YOLO_PENDING_STATUS: VisionBackendStatus = {
  ok: false,
  mode: 'idle',
  modelName: null,
  modelVersion: null,
  source: null,
  fps: null,
  latencyMs: null,
  message: '后端 YOLO 服务尚未连接，当前阶段只提供前端配置框架。',
};

export const REPLAY_REPORT_STATUS: VisionBackendStatus = {
  ok: true,
  mode: 'video',
  modelName: 'replay-report',
  modelVersion: 'local',
  source: 'trajectory report',
  fps: null,
  latencyMs: 0,
  message: '使用本地轨迹报告回放，并通过相机模型显示观测。',
};

export const DEFAULT_VISION_PIPELINE_METRICS: VisionPipelineMetrics = {
  recentDetectionCount: null,
  triangulationSuccessRate: null,
};

export const DEFAULT_VISION_PIPELINE_CONFIG: VisionPipelineConfig = {
  mode: 'truth-noisy',
  backendUrl: 'ws://localhost:8765/vision',
  yolo: {
    enabled: false,
    confidenceThreshold: 0.35,
    iouThreshold: 0.5,
    maxDetections: 8,
    targetClass: 'tennis_ball',
  },
  noise: {
    enabled: true,
    ...VISION_NOISE,
  },
  overlays: {
    showBoxes: true,
    showCenters: true,
    showRays: true,
    showTrajectory: true,
    showPrediction: true,
  },
};
