import { useMemo } from 'react';
import { createVisionPipeline } from './pipeline.js';
import type { VisionPipeline, VisionPipelineConfig } from './types.js';

export function useVisionPipeline(config: VisionPipelineConfig): VisionPipeline {
  return useMemo(() => createVisionPipeline(config), [config]);
}
