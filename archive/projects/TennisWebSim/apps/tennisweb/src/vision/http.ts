import type { VisionPipelineConfig } from './types.js';

export function normalizeVisionStreamUrl(value: string): string {
  if (!value.endsWith('/stream') && value.endsWith('/vision')) return `${value}/stream`;
  return value;
}

export function visionApiUrl(config: VisionPipelineConfig, path: string): string {
  const streamUrl = new URL(normalizeVisionStreamUrl(config.backendUrl));
  streamUrl.protocol = streamUrl.protocol === 'wss:' ? 'https:' : 'http:';
  streamUrl.pathname = path;
  streamUrl.search = '';
  return streamUrl.toString();
}
