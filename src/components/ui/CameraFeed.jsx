import { Radio } from 'lucide-react';

export function CameraFeed({ feed }) {
  const markerStyle = feed
    ? {
        left: `${clamp(feed.x * 100, 3, 97)}%`,
        top: `${clamp(feed.y * 100, 6, 94)}%`,
      }
    : {};

  return (
    <div
      className="w-full min-w-0 overflow-hidden rounded-md border border-stone-200 bg-stone-950"
      style={{ maxWidth: 'calc(100vw - 3rem)' }}
    >
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-2 text-xs text-stone-100">
        <span className="inline-flex items-center gap-2 font-semibold">
          <Radio size={14} />
          {feed?.label ?? '相机'}
        </span>
        <span className="text-stone-300">{feed?.fov ?? 0}°</span>
      </div>
      <div className="relative aspect-video overflow-hidden bg-[#101c20]">
        <div className="absolute inset-x-0 top-1/2 h-px bg-emerald-300/25" />
        <div className="absolute left-1/2 top-0 h-full w-px bg-emerald-300/20" />
        <div className="absolute inset-x-4 bottom-6 h-px bg-white/15" />
        <div className="absolute inset-x-8 bottom-10 h-px bg-white/10" />
        <div className="absolute inset-x-12 bottom-14 h-px bg-white/10" />
        {feed?.visible ? (
          <span
            className="absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#d9f24f] shadow-[0_0_16px_rgba(217,242,79,0.9)]"
            style={markerStyle}
          />
        ) : (
          <span className="absolute right-3 top-3 rounded bg-stone-800/85 px-2 py-1 text-xs text-stone-300">
            目标出画
          </span>
        )}
      </div>
      <div className="grid grid-cols-3 gap-2 px-3 py-2 text-xs text-stone-300">
        <span>u {formatImageCoord(feed?.x)}</span>
        <span>v {formatImageCoord(feed?.y)}</span>
        <span>{feed?.visible ? `${feed.depth.toFixed(1)}m` : '无锁定'}</span>
      </div>
    </div>
  );
}

function formatImageCoord(value) {
  if (typeof value !== 'number') return '--';
  return clamp(value, 0, 1).toFixed(2);
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}
