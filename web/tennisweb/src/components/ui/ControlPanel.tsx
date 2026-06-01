import { useMemo, useState } from 'react';
import { Pause, Play, RotateCcw, SlidersHorizontal, Activity, Video, Camera } from 'lucide-react';
import { TelemetryReadout } from './TelemetryReadout.jsx';
import { CameraRigReadout } from './CameraRigReadout.jsx';
import { Field } from './Field.jsx';
import type {
  CameraInputMode,
  CameraRigOffset,
  LaunchParams,
  LocalStereoVideoPair,
  LocalTrajectoryReplay,
  ReplayOffset,
  TelemetryData,
  VideoReplayPrediction,
} from '../../types';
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
  cameraInputMode: CameraInputMode;
  onCameraInputModeChange: (value: CameraInputMode) => void;
  cameraRigOffset: CameraRigOffset;
  onCameraRigOffsetChange: (value: CameraRigOffset) => void;
  videoPairs: LocalStereoVideoPair[];
  selectedVideoId: string;
  onSelectedVideoIdChange: (value: string) => void;
  videoPlaying: boolean;
  onVideoPlayingChange: (value: boolean) => void;
  videoDuration: number;
  videoCurrentTime: number;
  onVideoScrub: (value: number) => void;
  onVideoCommit: (value: number) => void;
  videoPrediction: VideoReplayPrediction;
  selectedReplay: LocalTrajectoryReplay | null;
  showReplayTrajectory: boolean;
  onShowReplayTrajectoryChange: (value: boolean) => void;
  replayOffset: ReplayOffset;
  onReplayOffsetChange: (value: ReplayOffset) => void;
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
  cameraInputMode,
  onCameraInputModeChange,
  cameraRigOffset,
  onCameraRigOffsetChange,
  videoPairs,
  selectedVideoId,
  onSelectedVideoIdChange,
  videoPlaying,
  onVideoPlayingChange,
  videoDuration,
  videoCurrentTime,
  onVideoScrub,
  onVideoCommit,
  videoPrediction,
  selectedReplay,
  showReplayTrajectory,
  onShowReplayTrajectoryChange,
  replayOffset,
  onReplayOffsetChange,
}: ControlPanelProps) {
  const [activeTab, setActiveTab] = useState('tracking');
  const tabs = [
    { id: 'tracking', label: '追踪', icon: Activity },
    { id: 'launch', label: '发射', icon: SlidersHorizontal },
    { id: 'video', label: '视频', icon: Video },
  ];
  const selectedVideo = useMemo(
    () => videoPairs.find((pair) => pair.id === selectedVideoId) ?? videoPairs[0] ?? null,
    [selectedVideoId, videoPairs],
  );
  const clampedDuration = Number.isFinite(videoDuration) ? videoDuration : 0;
  const sliderMax = clampedDuration > 0 ? clampedDuration : 1;
  const sliderValue = Math.min(videoCurrentTime, sliderMax);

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

          {activeTab === 'video' ? (
            <>
              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
                  <Camera size={16} />
                  观测来源
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 rounded-md bg-stone-100 p-1">
                  <button
                    type="button"
                    onClick={() => onCameraInputModeChange('simulated')}
                    className={`inline-flex h-9 items-center justify-center rounded px-2 text-sm font-medium transition ${
                      cameraInputMode === 'simulated'
                        ? 'bg-white text-stone-950 shadow-sm'
                        : 'text-stone-600 hover:bg-white/65 hover:text-stone-900'
                    }`}
                  >
                    仿真相机
                  </button>
                  <button
                    type="button"
                    onClick={() => onCameraInputModeChange('real-video')}
                    className={`inline-flex h-9 items-center justify-center rounded px-2 text-sm font-medium transition ${
                      cameraInputMode === 'real-video'
                        ? 'bg-white text-stone-950 shadow-sm'
                        : 'text-stone-600 hover:bg-white/65 hover:text-stone-900'
                    }`}
                  >
                    真实视频
                  </button>
                </div>
                <p className="mt-3 text-sm text-stone-500">
                  真实视频模式下，主场景保留静止的小车与相机位姿，预览窗改为本机双目视频。
                </p>
              </div>

              <Field label="视频对" value={selectedVideo?.label ?? '未发现'}>
                <select
                  value={selectedVideoId}
                  onChange={(event: ChangeEvent<HTMLSelectElement>) => onSelectedVideoIdChange(event.target.value)}
                  className="h-10 w-full rounded-md border border-stone-300 bg-white px-3 text-sm text-stone-900 outline-none transition focus:border-emerald-700"
                  disabled={videoPairs.length === 0}
                >
                  {videoPairs.length === 0 ? <option value="">未找到本机双目视频</option> : null}
                  {videoPairs.map((pair) => (
                    <option key={pair.id} value={pair.id}>
                      {pair.label}
                    </option>
                  ))}
                </select>
              </Field>

              <div className="rounded-md border border-stone-200 bg-white p-4">
                <label className="flex items-center justify-between gap-3 text-sm cursor-pointer">
                  <div>
                    <div className="font-semibold text-stone-900">显示回放轨迹</div>
                    <p className="mt-1 text-stone-500">在 3D 场景中绘制全部回放帧轨迹线，方便对齐外参。</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={showReplayTrajectory}
                    onChange={(event: ChangeEvent<HTMLInputElement>) => onShowReplayTrajectoryChange(event.target.checked)}
                    className="h-5 w-5 accent-emerald-700"
                  />
                </label>
              </div>

              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold text-stone-900">视频回放</div>
                    <p className="mt-1 text-sm text-stone-500">两个预览窗共用同一时间轴。</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onVideoPlayingChange(!videoPlaying)}
                    className="inline-flex h-10 items-center justify-center gap-2 rounded-md border border-stone-300 bg-white px-3 text-sm font-semibold text-stone-800 transition hover:bg-stone-100"
                    disabled={cameraInputMode !== 'real-video' || !selectedVideo}
                  >
                    {videoPlaying ? <Pause size={16} /> : <Play size={16} />}
                    <span>{videoPlaying ? '暂停' : '播放'}</span>
                  </button>
                </div>
                <div className="mt-4">
                  <input
                    type="range"
                    min="0"
                    max={sliderMax}
                    step="0.01"
                    value={sliderValue}
                    onChange={(event: ChangeEvent<HTMLInputElement>) => onVideoScrub(Number(event.target.value))}
                    onMouseUp={(event: React.MouseEvent<HTMLInputElement>) => onVideoCommit(Number(event.currentTarget.value))}
                    onTouchEnd={(event: React.TouchEvent<HTMLInputElement>) => onVideoCommit(Number(event.currentTarget.value))}
                    className="w-full accent-emerald-700"
                    disabled={cameraInputMode !== 'real-video' || clampedDuration <= 0}
                  />
                  <div className="mt-2 flex items-center justify-between text-xs text-stone-500">
                    <span>{formatVideoTime(videoCurrentTime)}</span>
                    <span>{formatVideoTime(clampedDuration)}</span>
                  </div>
                </div>
              </div>

              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="text-sm font-semibold text-stone-900">实时预测</div>
                <p className="mt-1 text-sm text-stone-500">
                  播放视频时按照当前时间轴回放预计算轨迹，展示预计反弹点和剩余时间。
                </p>
                <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                  <dt className="text-stone-500">当前帧</dt>
                  <dd className="text-right text-stone-900">{videoPrediction.frameId ?? '--'}</dd>
                  <dt className="text-stone-500">剩余时间</dt>
                  <dd className="text-right text-stone-900">{formatPredictionSeconds(videoPrediction.timeToLanding)}</dd>
                  <dt className="text-stone-500">预计落点</dt>
                  <dd className="text-right text-stone-900">{formatPredictionPoint(videoPrediction.predicted)}</dd>
                  <dt className="text-stone-500">当前 3D 点</dt>
                  <dd className="text-right text-stone-900">{formatPredictionVector(videoPrediction.point)}</dd>
                  <dt className="text-stone-500">报告来源</dt>
                  <dd className="text-right text-stone-900">{selectedReplay?.sourceMode ?? '--'}</dd>
                  <dt className="text-stone-500">match rate</dt>
                  <dd className="text-right text-stone-900">{formatRatio(videoPrediction.matchRate)}</dd>
                </dl>
              </div>

              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="text-sm font-semibold text-stone-900">回放坐标偏移</div>
                <p className="mt-1 text-sm text-stone-500">
                  平移回放轨迹数据在 3D 场景中的世界坐标，用于校准三角测量偏移。
                </p>
                <Field label="X 偏移" value={`${replayOffset.x.toFixed(2)} m`}>
                  <input
                    type="range"
                    min="-5"
                    max="5"
                    step="0.01"
                    value={replayOffset.x}
                    onChange={(event: ChangeEvent<HTMLInputElement>) =>
                      onReplayOffsetChange({ ...replayOffset, x: Number(event.target.value) })
                    }
                    className="accent-emerald-700"
                  />
                </Field>
                <Field label="Y 偏移" value={`${replayOffset.y.toFixed(2)} m`}>
                  <input
                    type="range"
                    min="-5"
                    max="5"
                    step="0.01"
                    value={replayOffset.y}
                    onChange={(event: ChangeEvent<HTMLInputElement>) =>
                      onReplayOffsetChange({ ...replayOffset, y: Number(event.target.value) })
                    }
                    className="accent-emerald-700"
                  />
                </Field>
                <Field label="Z 偏移" value={`${replayOffset.z.toFixed(2)} m`}>
                  <input
                    type="range"
                    min="-5"
                    max="5"
                    step="0.01"
                    value={replayOffset.z}
                    onChange={(event: ChangeEvent<HTMLInputElement>) =>
                      onReplayOffsetChange({ ...replayOffset, z: Number(event.target.value) })
                    }
                    className="accent-emerald-700"
                  />
                </Field>
                <div className="mt-3 text-xs text-stone-500">
                  当前偏移 [{replayOffset.x.toFixed(2)}, {replayOffset.y.toFixed(2)}, {replayOffset.z.toFixed(2)}]
                </div>
              </div>

              <div className="rounded-md border border-stone-200 bg-white p-4">
                <div className="text-sm font-semibold text-stone-900">相机位姿微调</div>
                <p className="mt-1 text-sm text-stone-500">
                  两个滑块同时平移双目挂载，方便把静止相机和真实视频视角对齐。
                </p>
                <Field label="横向偏移" value={`${cameraRigOffset.lateral.toFixed(2)} m`}>
                  <input
                    type="range"
                    min="-0.8"
                    max="0.8"
                    step="0.01"
                    value={cameraRigOffset.lateral}
                    onChange={(event: ChangeEvent<HTMLInputElement>) =>
                      onCameraRigOffsetChange({ ...cameraRigOffset, lateral: Number(event.target.value) })
                    }
                    className="accent-emerald-700"
                  />
                </Field>
                <Field label="高度偏移" value={`${cameraRigOffset.height.toFixed(2)} m`}>
                  <input
                    type="range"
                    min="-0.5"
                    max="0.8"
                    step="0.01"
                    value={cameraRigOffset.height}
                    onChange={(event: ChangeEvent<HTMLInputElement>) =>
                      onCameraRigOffsetChange({ ...cameraRigOffset, height: Number(event.target.value) })
                    }
                    className="accent-emerald-700"
                  />
                </Field>
              </div>

              <CameraRigReadout offset={cameraRigOffset} />

              {selectedVideo ? (
                <div className="rounded-md border border-stone-200 bg-white p-4 text-sm text-stone-600">
                  <div className="font-semibold text-stone-900">当前视频路径</div>
                  <div className="mt-3 grid gap-2">
                    <div>
                      <div className="text-xs uppercase tracking-wide text-stone-400">cam1</div>
                      <div className="break-all">{selectedVideo.leftPath}</div>
                    </div>
                    <div>
                      <div className="text-xs uppercase tracking-wide text-stone-400">cam2</div>
                      <div className="break-all">{selectedVideo.rightPath}</div>
                    </div>
                  </div>
                </div>
              ) : null}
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

function formatVideoTime(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0:00';
  const totalSeconds = Math.max(0, Math.floor(value));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function formatPredictionSeconds(value: number | null): string {
  if (typeof value !== 'number') return '--';
  return `${value.toFixed(2)} s`;
}

function formatPredictionPoint(
  value: VideoReplayPrediction['predicted'],
): string {
  if (!value) return '--';
  return `${value.x.toFixed(2)}, ${value.z.toFixed(2)} m`;
}

function formatPredictionVector(
  value: VideoReplayPrediction['point'],
): string {
  if (!value) return '--';
  return `${value.x.toFixed(2)}, ${value.y.toFixed(2)}, ${value.z.toFixed(2)}`;
}

function formatRatio(value: number | null): string {
  if (typeof value !== 'number') return '--';
  return value.toFixed(3);
}
