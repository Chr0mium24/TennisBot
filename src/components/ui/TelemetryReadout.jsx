import { Crosshair, MapPin } from 'lucide-react';

export function TelemetryReadout({ telemetry }) {
  return (
    <div className="rounded-md border border-stone-200 bg-white p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
        <Crosshair size={16} />
        追踪解算
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <dt className="text-stone-500">小球坐标</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.ball)}</dd>
        <dt className="text-stone-500">双目估算</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.estimate)}</dd>
        <dt className="text-stone-500">预测落点</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.predicted)}</dd>
        <dt className="text-stone-500">小车位置</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.car?.position)}</dd>
      </dl>
      <div className="mt-4 flex items-center justify-between rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
        <span className="inline-flex items-center gap-2">
          <MapPin size={15} />
          {telemetry?.landed ? '已到达落点' : '提前移动中'}
        </span>
        <span>{telemetry ? `${telemetry.elapsed.toFixed(1)}s` : '--'}</span>
      </div>
    </div>
  );
}

function formatVector(vector) {
  if (!vector) return '--';
  return `${vector.x}, ${vector.y}, ${vector.z}`;
}
