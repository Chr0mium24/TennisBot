import { forwardRef } from 'react';
import { Radio } from 'lucide-react';
import type { CameraInputMode, PlainVector } from '../../types';
import type { RefObject } from 'react';

interface FeedPose {
  position: PlainVector | null;
  forward: PlainVector | null;
}

interface FeedData {
  id?: string;
  fov?: number;
  label?: string;
  x?: number | null;
  y?: number | null;
  depth?: number | null;
  visible?: boolean;
  detection?: {
    confidence: number;
  } | null;
  pose?: FeedPose;
}

interface CameraFeedProps {
  feed: FeedData | undefined;
  mode: CameraInputMode;
  videoUrl?: string;
  videoRef?: RefObject<HTMLVideoElement | null>;
  onLoadedMetadata?: (duration: number) => void;
  onTimeUpdate?: (time: number) => void;
}

function formatImageCoord(value: number | undefined | null): string {
  if (typeof value !== 'number') return '--';
  return clamp(value, 0, 1).toFixed(2);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export const CameraFeed = forwardRef<HTMLDivElement, CameraFeedProps>(function CameraFeed(
  { feed, mode, videoUrl, videoRef, onLoadedMetadata, onTimeUpdate },
  ref,
) {
  const isVideoMode = mode === 'real-video';

  return (
    <div
      className="w-full min-w-0 overflow-hidden rounded-md border border-stone-200 bg-transparent shadow-sm"
      style={{ maxWidth: 'calc(100vw - 3rem)' }}
    >
      <div className="flex items-center justify-between border-b border-white/10 bg-stone-950 px-3 py-2 text-xs text-stone-100">
        <span className="inline-flex items-center gap-2 font-semibold">
          <Radio size={14} />
          {feed?.label ?? '相机'}
        </span>
        <span className="text-stone-300">{isVideoMode ? '真实视频' : `${feed?.fov ?? 0}°`}</span>
      </div>
      {isVideoMode ? (
        <div className="aspect-video overflow-hidden bg-black">
          {videoUrl ? (
            <video
              ref={videoRef}
              src={videoUrl}
              muted
              playsInline
              preload="metadata"
              className="h-full w-full object-cover"
              onLoadedMetadata={(event) => onLoadedMetadata?.(event.currentTarget.duration)}
              onTimeUpdate={(event) => onTimeUpdate?.(event.currentTarget.currentTime)}
            />
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-stone-400">未选择视频</div>
          )}
        </div>
      ) : (
        <div ref={ref} className="aspect-video overflow-hidden bg-transparent" />
      )}
      <div className="grid grid-cols-3 gap-2 bg-stone-950 px-3 py-2 text-xs text-stone-300">
        {isVideoMode ? (
          <>
            <span>pose x {feed?.pose?.position?.x?.toFixed(2) ?? '--'}</span>
            <span>pose y {feed?.pose?.position?.y?.toFixed(2) ?? '--'}</span>
            <span>{videoUrl ? '本机视频' : '未就绪'}</span>
          </>
        ) : (
          <>
            <span>u {formatImageCoord(feed?.x)}</span>
            <span>v {formatImageCoord(feed?.y)}</span>
            <span>{feed?.visible ? `conf ${formatConfidence(feed?.detection?.confidence)}` : '未追踪'}</span>
          </>
        )}
      </div>
    </div>
  );
});

function formatConfidence(value: number | undefined | null): string {
  if (typeof value !== 'number') return '--';
  return value.toFixed(2);
}
