import { observeBall } from '../utils/tracking.js';
import { BACKEND_YOLO_PENDING_STATUS } from './config.js';
import type { VisionPipeline, VisionPipelineConfig } from './types.js';

export function createBackendYoloPipeline(config: VisionPipelineConfig): VisionPipeline {
  return {
    status: {
      ...BACKEND_YOLO_PENDING_STATUS,
      message: `${BACKEND_YOLO_PENDING_STATUS.message} (${config.backendUrl})`,
    },
    latestDetectionFrame: null,
    metrics: {
      recentDetectionCount: null,
      triangulationSuccessRate: null,
    },
    observe(input) {
      const cameraObservation = observeBall(input.truthBall, input.robot, input.cameraRigOffset, {
        timestamp: input.timestamp,
        frameId: input.frameId,
        noiseRunId: input.noiseRunId,
        enableNoise: false,
        noise: config.noise,
      });

      return {
        ...cameraObservation,
        feeds: cameraObservation.feeds.map((feed) => ({
          ...feed,
          detection: null,
        })),
        estimatedBall: null,
        pipeline: 'backend_yolo_pending',
        reprojectionErrorPx: null,
        epipolarErrorPx: null,
        disparityPx: null,
      };
    },
  };
}
