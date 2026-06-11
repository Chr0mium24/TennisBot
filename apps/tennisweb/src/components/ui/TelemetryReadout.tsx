import { Crosshair, MapPin } from 'lucide-react';
import type { CatchAttempt, TelemetryData, PlainVector } from '../../types';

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
        <dt className="text-stone-500">视觉链路</dt>
        <dd className="text-right text-stone-900">{formatVisionPipeline(telemetry?.vision?.pipeline)}</dd>
        <dt className="text-stone-500">标定 bias</dt>
        <dd className="text-right text-stone-900">{formatCalibrationBias(telemetry?.vision)}</dd>
        <dt className="text-stone-500">标定 residual</dt>
        <dd className="text-right text-stone-900">{formatCalibrationResidual(telemetry?.vision)}</dd>
        <dt className="text-stone-500">渲染扰动</dt>
        <dd className="text-right text-stone-900">{formatPixels(telemetry?.vision?.renderJitterRmsPx)}</dd>
        <dt className="text-stone-500">重投影</dt>
        <dd className="text-right text-stone-900">{formatPixels(telemetry?.vision?.reprojectionErrorPx)}</dd>
        <dt className="text-stone-500">预测落点</dt>
        <dd className="text-right text-stone-900">{formatGroundPoint(telemetry?.predicted ?? null)}</dd>
        <dt className="text-stone-500">预计落地</dt>
        <dd className="text-right text-stone-900">{formatTime(telemetry?.landingTime)}</dd>
        <dt className="text-stone-500">剩余时间</dt>
        <dd className="text-right text-stone-900">{formatTime(telemetry?.timeToLanding)}</dd>
        <dt className="text-stone-500">小车位置</dt>
        <dd className="text-right text-stone-900">{formatVector(telemetry?.car?.position ?? null)}</dd>
        <dt className="text-stone-500">小车速度</dt>
        <dd className="text-right text-stone-900">{formatSpeed(telemetry?.car?.speed)}</dd>
        <dt className="text-stone-500">回击次数</dt>
        <dd className="text-right text-stone-900">{telemetry?.caughtCount ?? '--'}</dd>
        <dt className="text-stone-500">本次接球</dt>
        <dd className={`text-right font-semibold ${getCatchStatusClass(telemetry?.catchAttempt ?? null)}`}>
          {formatCatchStatus(telemetry?.catchAttempt ?? null)}
        </dd>
        <dt className="text-stone-500">提前到达</dt>
        <dd className="text-right text-stone-900">{formatLeadTime(telemetry?.catchAttempt ?? null)}</dd>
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

function formatGroundPoint(vector: PlainVector | null): string {
  if (!vector) return '--';
  return `${vector.x}, ${vector.z}`;
}

function formatSpeed(speed: number | undefined): string {
  if (typeof speed !== 'number') return '--';
  return `${speed.toFixed(2)} m/s`;
}

function formatTime(time: number | undefined): string {
  if (typeof time !== 'number') return '--';
  return `${time.toFixed(2)} s`;
}

function formatVisionPipeline(value: string | undefined): string {
  if (!value) return '--';
  if (value === 'simulated_detector_triangulation') return '检测 -> 三角化';
  return value;
}

function formatCalibrationBias(
  vision: TelemetryData['vision'] | undefined,
): string {
  if (!vision) return '--';
  return `${vision.monoCalibrationBiasRmsPx.toFixed(1)} / ${vision.stereoCalibrationBiasRmsPx.toFixed(1)} px`;
}

function formatCalibrationResidual(
  vision: TelemetryData['vision'] | undefined,
): string {
  if (!vision) return '--';
  return `${vision.monoCalibrationResidualRmsPx.toFixed(1)} / ${vision.stereoCalibrationResidualRmsPx.toFixed(1)} px`;
}

function formatPixels(value: number | null | undefined): string {
  if (typeof value !== 'number') return '--';
  return `${value.toFixed(2)} px`;
}

function formatCatchStatus(catchAttempt: CatchAttempt | null): string {
  if (!catchAttempt) return '--';
  if (catchAttempt.status === 'idle') return '--';
  if (catchAttempt.status === 'caught') return '接到';
  if (catchAttempt.status === 'missed') return '未接到';
  return catchAttempt.arrivedAt === null ? '接球中' : '已到位';
}

function getCatchStatusClass(catchAttempt: CatchAttempt | null): string {
  if (!catchAttempt) return 'text-stone-900';
  if (catchAttempt.status === 'caught') return 'text-emerald-700';
  if (catchAttempt.status === 'missed') return 'text-rose-700';
  return catchAttempt.arrivedAt === null ? 'text-stone-900' : 'text-sky-700';
}

function formatLeadTime(catchAttempt: CatchAttempt | null): string {
  if (!catchAttempt) return '--';
  if (typeof catchAttempt.leadTime === 'number') return `${catchAttempt.leadTime.toFixed(2)} s`;
  if (catchAttempt.status === 'missed') return '未到位';
  if (catchAttempt.arrivedAt !== null) return '等待球到达';
  return '--';
}

function getStatus(telemetry: TelemetryData | null): string {
  if (!telemetry) return '等待观测';
  if (telemetry.phase === 'video-replay') {
    return telemetry.timeToLanding > 0 ? '视频回放预测中' : '视频已到预测落点';
  }
  if (telemetry.catchAttempt.status === 'caught') return '本次已接到';
  if (telemetry.catchAttempt.status === 'missed') return '本次未接到';
  if (telemetry.phase === 'return') return '已接球，弹回中';
  if (telemetry.landed) return telemetry.autoMode ? '等待下一次随机发球' : '已到达落点';
  return telemetry.autoMode ? '自动接球中' : '提前移动中';
}
