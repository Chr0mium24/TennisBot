import type { TrackingObservation } from '../types.js';
import type {
  VisionPipeline,
  VisionPipelineConfig,
  VisionPipelineObserveInput,
} from './types.js';
import { createBackendYoloPipeline } from './backendYoloPipeline.js';
import { createReplayReportPipeline } from './replayReportPipeline.js';
import { createTruthNoisyPipeline } from './truthNoisyPipeline.js';

export type VisionPipelineObserve = (input: VisionPipelineObserveInput) => TrackingObservation;

export function createVisionPipeline(config: VisionPipelineConfig): VisionPipeline {
  if (config.mode === 'backend-yolo') return createBackendYoloPipeline(config);
  if (config.mode === 'replay-report') return createReplayReportPipeline(config);
  return createTruthNoisyPipeline(config);
}
