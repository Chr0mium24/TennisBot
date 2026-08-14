import { observeBall } from '../utils/tracking.js';
import { REPLAY_REPORT_STATUS } from './config.js';
import type { VisionPipeline, VisionPipelineConfig } from './types.js';

export function createReplayReportPipeline(config: VisionPipelineConfig): VisionPipeline {
  return {
    status: REPLAY_REPORT_STATUS,
    latestDetectionFrame: null,
    metrics: {
      recentDetectionCount: null,
      triangulationSuccessRate: null,
    },
    observe(input) {
      const observation = observeBall(input.truthBall, input.robot, input.cameraRigOffset, {
        timestamp: input.timestamp,
        frameId: input.frameId,
        noiseRunId: input.noiseRunId,
        enableNoise: false,
        noise: config.noise,
      });

      return {
        ...observation,
        pipeline: 'replay_report_projection',
      };
    },
  };
}
