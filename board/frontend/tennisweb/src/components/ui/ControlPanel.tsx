import { useState } from 'react';
import { Activity, Camera, Play, Square, Upload } from 'lucide-react';
import { TelemetryReadout } from './TelemetryReadout.jsx';
import type { TelemetryData, TrackingSourceMode } from '@tennisbot/tennis-contracts';
import type { ChangeEvent } from 'react';

interface ControlPanelProps {
  telemetry: TelemetryData | null;
  sourceMode: TrackingSourceMode;
  boardTrackingActive: boolean;
  boardTrackingMessage: string;
  boardTrackingBusy: boolean;
  onSourceModeChange: (value: TrackingSourceMode) => void;
  onStartCameraTracking: () => void;
  onStartUploadedTracking: (left: File, right: File) => void;
  onStopBoardTracking: () => void;
}

export function ControlPanel({
  telemetry,
  sourceMode,
  boardTrackingActive,
  boardTrackingMessage,
  boardTrackingBusy,
  onSourceModeChange,
  onStartCameraTracking,
  onStartUploadedTracking,
  onStopBoardTracking,
}: ControlPanelProps) {
  const [leftVideo, setLeftVideo] = useState<File | null>(null);
  const [rightVideo, setRightVideo] = useState<File | null>(null);

  return (
    <aside className="control-panel flex h-[42vh] min-w-0 flex-col overflow-hidden bg-[#fbfcf8] lg:h-screen">
      <div className="shrink-0 border-b border-stone-200 px-6 py-5">
        <div className="flex items-center gap-2 text-base font-semibold">
          <Activity size={18} />
          真实接球控制
        </div>
        <p className="mt-1 text-sm text-stone-600">使用板端真实相机或上传双目视频，解算落点并驱动车身移动。</p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <div className="grid min-w-0 gap-5 px-4 py-5 sm:px-6">
          <section className="rounded-md border border-stone-200 bg-white p-4">
            <div className="text-sm font-semibold text-stone-900">视频来源</div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {[
                { id: 'camera' as const, label: '真实相机', icon: Camera },
                { id: 'upload' as const, label: '上传视频', icon: Upload },
              ].map((item) => {
                const Icon = item.icon;
                const selected = sourceMode === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSourceModeChange(item.id)}
                    className={`inline-flex h-9 min-w-0 items-center justify-center gap-1 rounded px-1.5 text-sm font-medium transition ${
                      selected
                        ? 'bg-stone-950 text-white'
                        : 'bg-stone-100 text-stone-700 hover:bg-stone-200'
                    }`}
                  >
                    <Icon size={15} />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>

            {sourceMode === 'camera' ? (
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  disabled={boardTrackingBusy || boardTrackingActive}
                  onClick={onStartCameraTracking}
                  className="inline-flex h-9 flex-1 items-center justify-center gap-2 rounded-md bg-emerald-700 px-3 text-sm font-semibold text-white transition hover:bg-emerald-800 disabled:opacity-45"
                >
                  <Play size={15} />
                  开始真实跟踪
                </button>
                <StopButton busy={boardTrackingBusy} active={boardTrackingActive} onClick={onStopBoardTracking} />
              </div>
            ) : null}

            {sourceMode === 'upload' ? (
              <div className="mt-3 grid gap-2">
                <input
                  type="file"
                  accept="video/*,.h264"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => setLeftVideo(event.target.files?.[0] ?? null)}
                  className="min-w-0 text-sm text-stone-600 file:mr-3 file:rounded file:border-0 file:bg-stone-100 file:px-3 file:py-2 file:text-sm file:font-semibold file:text-stone-800"
                />
                <input
                  type="file"
                  accept="video/*,.h264"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => setRightVideo(event.target.files?.[0] ?? null)}
                  className="min-w-0 text-sm text-stone-600 file:mr-3 file:rounded file:border-0 file:bg-stone-100 file:px-3 file:py-2 file:text-sm file:font-semibold file:text-stone-800"
                />
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={boardTrackingBusy || boardTrackingActive || !leftVideo || !rightVideo}
                    onClick={() => {
                      if (leftVideo && rightVideo) onStartUploadedTracking(leftVideo, rightVideo);
                    }}
                    className="inline-flex h-9 flex-1 items-center justify-center gap-2 rounded-md bg-emerald-700 px-3 text-sm font-semibold text-white transition hover:bg-emerald-800 disabled:opacity-45"
                  >
                    <Upload size={15} />
                    上传并跟踪
                  </button>
                  <StopButton busy={boardTrackingBusy} active={boardTrackingActive} onClick={onStopBoardTracking} />
                </div>
              </div>
            ) : null}

            <div className="mt-3 rounded bg-stone-50 px-3 py-2 text-xs font-medium text-stone-600">
              {boardTrackingMessage}
            </div>
          </section>

          <TelemetryReadout telemetry={telemetry} />
        </div>
      </div>
    </aside>
  );
}

function StopButton({
  busy,
  active,
  onClick,
}: {
  busy: boolean;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={busy || !active}
      onClick={onClick}
      className="inline-flex h-9 items-center justify-center gap-2 rounded-md border border-stone-300 bg-white px-3 text-sm font-semibold text-stone-800 transition hover:bg-stone-100 disabled:opacity-45"
    >
      <Square size={14} />
      停止
    </button>
  );
}
