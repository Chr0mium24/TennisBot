import { useState } from 'react';
import { Camera, Crosshair, Play, RotateCcw, SlidersHorizontal } from 'lucide-react';
import { EDGE_OPTIONS } from '../../constants/court.js';
import { CameraFeed } from './CameraFeed.jsx';
import { CameraRigReadout } from './CameraRigReadout.jsx';
import { Field } from './Field.jsx';
import { TelemetryReadout } from './TelemetryReadout.jsx';

export function ControlPanel({ params, telemetry, onParamChange, onLaunch, onReset }) {
  const feeds = telemetry?.feeds ?? [];
  const [activeTab, setActiveTab] = useState('cameras');
  const tabs = [
    { id: 'cameras', label: '摄像头', icon: Camera },
    { id: 'tracking', label: '追踪', icon: Crosshair },
    { id: 'launch', label: '发射', icon: SlidersHorizontal },
  ];

  return (
    <aside className="flex h-[42vh] w-full max-w-[100vw] min-w-0 flex-col overflow-hidden bg-[#fbfcf8] lg:h-screen lg:max-w-none">
      <div className="shrink-0 border-b border-stone-200 px-6 py-5">
        <div className="flex items-center gap-2 text-base font-semibold">
          <SlidersHorizontal size={18} />
          发射与视觉参数
        </div>
        <p className="mt-1 text-sm text-stone-600">双摄像头锁定小球，预测落点并驱动车身提前移动。</p>
      </div>

      <div className="shrink-0 border-b border-stone-200 px-4 py-3 sm:px-6">
        <div className="grid grid-cols-3 gap-2 rounded-md bg-stone-100 p-1">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const selected = activeTab === tab.id;

            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex h-9 items-center justify-center gap-2 rounded px-2 text-sm font-medium transition ${
                  selected
                    ? 'bg-white text-stone-950 shadow-sm'
                    : 'text-stone-600 hover:bg-white/65 hover:text-stone-900'
                }`}
              >
                <Icon size={15} />
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <div className="grid min-w-0 gap-5 px-4 py-5 sm:px-6">
          {activeTab === 'cameras' ? (
            <>
              <div className="grid gap-3">
                <CameraFeed feed={feeds.find((feed) => feed.id === 'wide')} />
                <CameraFeed feed={feeds.find((feed) => feed.id === 'tele')} />
              </div>
              <CameraRigReadout />
            </>
          ) : null}

          {activeTab === 'tracking' ? <TelemetryReadout telemetry={telemetry} /> : null}

          {activeTab === 'launch' ? (
            <>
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
            </>
          ) : null}
        </div>
      </div>

      <div className="grid shrink-0 grid-cols-2 gap-3 border-t border-stone-200 px-4 py-4 sm:px-6">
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
    </aside>
  );
}
