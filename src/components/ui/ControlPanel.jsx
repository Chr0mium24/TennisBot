import { Play, RotateCcw, SlidersHorizontal } from 'lucide-react';
import { EDGE_OPTIONS } from '../../constants/court.js';
import { CameraFeed } from './CameraFeed.jsx';
import { CameraRigReadout } from './CameraRigReadout.jsx';
import { Field } from './Field.jsx';
import { TelemetryReadout } from './TelemetryReadout.jsx';

export function ControlPanel({ params, telemetry, onParamChange, onLaunch, onReset }) {
  const feeds = telemetry?.feeds ?? [];

  return (
    <aside className="flex min-h-screen w-full max-w-[100vw] min-w-0 flex-col overflow-x-hidden overflow-y-auto bg-[#fbfcf8] lg:max-w-none">
      <div className="border-b border-stone-200 px-6 py-5">
        <div className="flex items-center gap-2 text-base font-semibold">
          <SlidersHorizontal size={18} />
          发射与视觉参数
        </div>
        <p className="mt-1 text-sm text-stone-600">双摄像头锁定小球，预测落点并驱动车身提前移动。</p>
      </div>

      <div className="grid min-w-0 gap-5 px-4 py-6 sm:px-6">
        <div className="grid gap-3">
          <CameraFeed feed={feeds.find((feed) => feed.id === 'wide')} />
          <CameraFeed feed={feeds.find((feed) => feed.id === 'tele')} />
        </div>

        <TelemetryReadout telemetry={telemetry} />
        <CameraRigReadout />

        <Field label="发射边缘">
          <select
            className="h-10 rounded-md border border-stone-300 bg-white px-3 text-sm outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
            value={params.edge}
            onChange={(event) => onParamChange('edge', event.target.value)}
          >
            {EDGE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="边缘位置" value={`${params.edgePosition}%`}>
          <input
            type="range"
            min="0"
            max="100"
            value={params.edgePosition}
            onChange={(event) => onParamChange('edgePosition', Number(event.target.value))}
            className="accent-emerald-700"
          />
        </Field>

        <Field label="速度" value={`${params.speed} m/s`}>
          <input
            type="range"
            min="8"
            max="55"
            value={params.speed}
            onChange={(event) => onParamChange('speed', Number(event.target.value))}
            className="accent-emerald-700"
          />
        </Field>

        <Field label="水平偏转" value={`${params.direction}°`}>
          <input
            type="range"
            min="-45"
            max="45"
            value={params.direction}
            onChange={(event) => onParamChange('direction', Number(event.target.value))}
            className="accent-emerald-700"
          />
        </Field>

        <Field label="抛射角" value={`${params.launchAngle}°`}>
          <input
            type="range"
            min="0"
            max="35"
            value={params.launchAngle}
            onChange={(event) => onParamChange('launchAngle', Number(event.target.value))}
            className="accent-emerald-700"
          />
        </Field>

        <div className="grid grid-cols-2 gap-3 pt-1">
          <button
            type="button"
            onClick={onLaunch}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-md bg-emerald-700 px-3 text-sm font-semibold text-white transition hover:bg-emerald-800"
          >
            <Play size={16} />
            发球
          </button>
          <button
            type="button"
            onClick={onReset}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-md border border-stone-300 bg-white px-3 text-sm font-semibold text-stone-800 transition hover:bg-stone-100"
          >
            <RotateCcw size={16} />
            重置
          </button>
        </div>
      </div>
    </aside>
  );
}
