import { observeBall } from '../utils/tracking.js';
import type { VisionPipeline } from './types.js';
import { DEFAULT_VISION_BACKEND_STATUS } from './config.js';
import type { VisionPipelineConfig } from './types.js';

export function createTruthNoisyPipeline(config: VisionPipelineConfig): VisionPipeline {
  return {
    status: DEFAULT_VISION_BACKEND_STATUS,
    latestDetectionFrame: null,
    metrics: {
      recentDetectionCount: null,
      triangulationSuccessRate: null,
    },
    observe(input) {
      return observeBall(input.truthBall, input.robot, input.cameraRigOffset, {
        timestamp: input.timestamp,
        frameId: input.frameId,
        noiseRunId: input.noiseRunId,
        enableNoise: config.noise.enabled && input.enableNoise !== false,
        noise: config.noise,
      });
    },
  };
}
