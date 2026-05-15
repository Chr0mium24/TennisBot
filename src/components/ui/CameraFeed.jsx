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
      <div className="relative aspect-video overflow-hidden bg-[#153322]">
        <div className="absolute inset-0 bg-[linear-gradient(#1f7a46_0_42%,#2b79b7_42%_100%)] opacity-70" />
        <svg className="absolute inset-0 h-full w-full" viewBox="0 0 100 56.25" preserveAspectRatio="none">
          <rect x="0" y="0" width="100" height="56.25" fill="rgba(12,34,28,0.16)" />
          <polygon points="16,52 84,52 72,21 28,21" fill="rgba(43,121,183,0.34)" stroke="rgba(245,255,245,0.45)" strokeWidth="0.35" />
          <line x1="22" y1="42" x2="78" y2="42" stroke="rgba(245,255,245,0.42)" strokeWidth="0.3" />
          <line x1="28" y1="31" x2="72" y2="31" stroke="rgba(245,255,245,0.42)" strokeWidth="0.3" />
          <line x1="50" y1="21" x2="50" y2="52" stroke="rgba(245,255,245,0.36)" strokeWidth="0.25" />
          <line x1="12" y1="35" x2="88" y2="35" stroke="rgba(15,24,28,0.85)" strokeWidth="0.75" />
          {(feed?.scene?.court ?? []).map((segment, index) => (
            <line
              key={`court-${index}`}
              x1={segment.from.x * 100}
              y1={segment.from.y * 56.25}
              x2={segment.to.x * 100}
              y2={segment.to.y * 56.25}
              stroke="rgba(245,255,245,0.78)"
              strokeWidth="0.35"
            />
          ))}
          {(feed?.scene?.net ?? []).map((segment, index) => (
            <line
              key={`net-${index}`}
              x1={segment.from.x * 100}
              y1={segment.from.y * 56.25}
              x2={segment.to.x * 100}
              y2={segment.to.y * 56.25}
              stroke="rgba(20,30,38,0.88)"
              strokeWidth="0.65"
            />
          ))}
          <line x1="50" y1="0" x2="50" y2="56.25" stroke="rgba(90,220,170,0.22)" strokeWidth="0.25" />
          <line x1="0" y1="28.125" x2="100" y2="28.125" stroke="rgba(90,220,170,0.22)" strokeWidth="0.25" />
        </svg>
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
