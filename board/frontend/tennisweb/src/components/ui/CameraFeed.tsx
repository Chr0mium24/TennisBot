import { forwardRef } from 'react';
import { Radio } from 'lucide-react';
import type { PlainVector } from '@tennisbot/tennis-contracts';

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
  pose?: FeedPose;
}

interface CameraFeedProps {
  feed: FeedData | undefined;
  imageSrc?: string;
}

function formatImageCoord(value: number | undefined | null): string {
  if (typeof value !== 'number') return '--';
  return clamp(value, 0, 1).toFixed(2);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export const CameraFeed = forwardRef<HTMLDivElement, CameraFeedProps>(function CameraFeed({ feed, imageSrc }, ref) {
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
        <span className="text-stone-300">{feed?.fov ?? 0}°</span>
      </div>
      <div ref={ref} className="aspect-video overflow-hidden bg-transparent">
        {imageSrc ? (
          <img
            src={imageSrc}
            alt={feed?.label ?? 'camera feed'}
            className="h-full w-full object-contain"
          />
        ) : null}
      </div>
      <div className="grid grid-cols-3 gap-2 bg-stone-950 px-3 py-2 text-xs text-stone-300">
        <span>u {formatImageCoord(feed?.x)}</span>
        <span>v {formatImageCoord(feed?.y)}</span>
        <span>{feed?.visible && typeof feed.depth === 'number' ? `${feed.depth.toFixed(1)}m` : '未追踪'}</span>
      </div>
    </div>
  );
});
