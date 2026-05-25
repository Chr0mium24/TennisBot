import { useState } from 'react';
import { Pause, Play, RotateCcw, SlidersHorizontal, Activity } from 'lucide-react';
import { TelemetryReadout } from './TelemetryReadout.jsx';
import { Field } from './Field.jsx';
import type { LaunchParams, TelemetryData } from '../../types';
import type { ChangeEvent } from 'react';

interface ControlPanelProps {
  params: LaunchParams;
  telemetry: TelemetryData | null;
  autoMode: boolean;
  paused: boolean;
  onAutoModeChange: (value: boolean) => void;
  onPauseChange: (value: boolean) => void;
  onParamChange: (key: string, value: number) => void;
  onLaunch: () => void;
  onReset: () => void;
}

export function ControlPanel({
  params,
  telemetry,
  autoMode,
  paused,
  onAutoModeChange,
  onPauseChange,
  onParamChange,
  onLaunch,
  onReset,
}: ControlPanelProps) {
  const [activeTab, setActiveTab] = useState('tracking');
  const tabs = [
    { id: 'tracking', label: '追踪', icon: Activity },
    { id: 'launch', label: '发射', icon: SlidersHorizontal },
  ];

  return (
    <aside className="control-panel flex h-[42vh] min-w-0 flex-col overflow-hidden bg-[#fbfcf8] lg:h-screen">
      <div className="shrink-0 border-b border-stone-200 px-6 py-5">
        <div className="flex items-center gap-2 text-base font-semibold">
          <SlidersHorizontal size={18} />
          发射与视觉参数
        </div>
        <p className="mt-1 text-sm text-stone-600">双摄像头锁定小球，预测落点并驱动车身提前移动。</p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <div className="grid min-w-0 gap-5 px-4 py-5 sm:px-6">
          {activeTab === 'tracking' ? <TelemetryReadout telemetry={telemetry} /> : null}

          {activeTab === 'launch' ? (
            <>
              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold text-stone-900">发球来源</div>
                    <p className="mt-1 text-sm text-stone-500">底线后发出，落入对角发球区</p>
                  </div>
                  <span className="rounded bg-emerald-50 px-2.5 py-1 text-sm font-medium text-emerald-800">
                    对侧
                  </span>
                </div>
              </div>

              <label className="flex items-center justify-between gap-3 rounded-md border border-stone-200 bg-white p-4 text-sm">
                <span>
                  <span className="block font-semibold text-stone-900">自动模式</span>
                  <span className="mt-1 block text-stone-500">随机发球，小车接球弹回后继续下一球</span>
                </span>
                <input
                  type="checkbox"
                  checked={autoMode}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => onAutoModeChange(event.target.checked)}
                  className="h-5 w-5 accent-emerald-700"
                />
              </label>

              <Field label="边缘位置" value={`${params.edgePosition}%`}>
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={params.edgePosition}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => onParamChange('edgePosition', Number(event.target.value))}
                  className="accent-emerald-700"
                />
              </Field>

              <Field label="水平速度" value={`${params.speed} m/s`}>
                <input
                  type="range"
                  min="8"
                  max="160"
                  step="0.1"
                  value={params.speed}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => onParamChange('speed', Number(event.target.value))}
                  className="accent-emerald-700"
                />
              </Field>

              <Field label="水平偏转" value={`${params.direction}°`}>
                <input
                  type="range"
                  min="-45"
                  max="45"
                  value={params.direction}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => onParamChange('direction', Number(event.target.value))}
                  className="accent-emerald-700"
                />
              </Field>

              <Field label="发球高度" value={`${params.launchHeight.toFixed(1)} m`}>
                <input
                  type="range"
                  min="2"
                  max="8"
                  step="0.1"
                  value={params.launchHeight}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => onParamChange('launchHeight', Number(event.target.value))}
                  className="accent-emerald-700"
                />
              </Field>
            </>
          ) : null}
        </div>
      </div>

      <div className="shrink-0 border-b border-stone-200 px-3 py-3 sm:px-6">
        <div
          className="grid min-w-0 gap-1 rounded-md bg-stone-100 p-1 sm:gap-2"
          style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}
        >
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const selected = activeTab === tab.id;

            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex h-9 min-w-0 items-center justify-center gap-1 rounded px-1.5 text-sm font-medium transition sm:gap-2 sm:px-2 ${
                  selected
                    ? 'bg-white text-stone-950 shadow-sm'
                    : 'text-stone-600 hover:bg-white/65 hover:text-stone-900'
                }`}
              >
                <Icon size={15} />
                <span className="truncate">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        className="grid shrink-0 gap-2 border-t border-stone-200 px-3 py-4 sm:gap-3 sm:px-6"
        style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}
      >
          <button
            type="button"
            onClick={onLaunch}
            className="inline-flex h-10 min-w-0 items-center justify-center gap-2 rounded-md bg-emerald-700 px-2 text-sm font-semibold text-white transition hover:bg-emerald-800 sm:px-3"
          >
            <Play size={16} />
            <span className="truncate">{autoMode ? '立即下一球' : '发球'}</span>
          </button>
          <button
            type="button"
            onClick={() => onPauseChange(!paused)}
            className={`inline-flex h-10 min-w-0 items-center justify-center gap-2 rounded-md border px-2 text-sm font-semibold transition sm:px-3 ${
              paused
                ? 'border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100'
                : 'border-stone-300 bg-white text-stone-800 hover:bg-stone-100'
            }`}
          >
            <Pause size={16} />
            <span className="truncate">{paused ? '继续' : '暂停'}</span>
          </button>
          <button
            type="button"
            onClick={onReset}
            className="inline-flex h-10 min-w-0 items-center justify-center gap-2 rounded-md border border-stone-300 bg-white px-2 text-sm font-semibold text-stone-800 transition hover:bg-stone-100 sm:px-3"
          >
            <RotateCcw size={16} />
            <span className="truncate">重置</span>
          </button>
      </div>
    </aside>
  );
}
