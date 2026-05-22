import { Crosshair, MapPin } from 'lucide-react';
import type { TelemetryData, PlainVector } from '../../types';

interface TelemetryReadoutProps {
  telemetry: TelemetryData | null;
}

export function TelemetryReadout({ telemetry }: TelemetryReadoutProps) {
  return (
    <div className="rounded-md border border-stone-200 bg-white p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
        <Crosshair size={16} />
        追踪解算
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <dt className="text-stone-500">小球坐标</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.ball ?? null)}</dd>
        <dt className="text-stone-500">双目估算</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.estimate ?? null)}</dd>
        <dt className="text-stone-500">预测落点</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.predicted ?? null)}</dd>
        <dt className="text-stone-500">小车位置</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.car?.position ?? null)}</dd>
        <dt className="text-stone-500">小车速度</dt>
        <dd className="text-right text-stone-900">{formatSpeed(telemetry?.car?.speed)}</dd>
        <dt className="text-stone-500">回击次数</dt>
        <dd className="text-right text-stone-900">{telemetry?.caughtCount ?? '--'}</dd>
      </dl>
      <div className="mt-4 flex items-center justify-between rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
        <span className="inline-flex items-center gap-2">
          <MapPin size={15} />
          {getStatus(telemetry)}
        </span>
        <span>{telemetry ? `${telemetry.elapsed.toFixed(1)}s` : '--'}</span>
      </div>
    </div>
  );
}

function formatVector(vector: PlainVector | null): string {
  if (!vector) return '--';
  return `${vector.x}, ${vector.y}, ${vector.z}`;
}

function formatSpeed(speed: number | undefined): string {
  if (typeof speed !== 'number') return '--';
  return `${speed.toFixed(2)} m/s`;
}

function getStatus(telemetry: TelemetryData | null): string {
  if (!telemetry) return '等待观测';
  if (telemetry.phase === 'return') return '已接球，弹回中';
  if (telemetry.landed) return telemetry.autoMode ? '等待下一次随机发球' : '已到达落点';
  return telemetry.autoMode ? '自动接球中' : '提前移动中';
}
