import { useEffect, useRef, useState } from 'react';
import { Trophy, Radio } from 'lucide-react';
import { TennisScene } from './components/scene/TennisScene.jsx';
import { ControlPanel } from './components/ui/ControlPanel.jsx';
import { CameraFeed } from './components/ui/CameraFeed.jsx';
import { DEFAULT_PARAMS } from './constants/simulation.js';
import { createRandomServe } from './utils/randomServe.js';
import { getFallbackFeeds } from './utils/getFallbackFeeds.js';
import { publishTargetPose } from './utils/rosBridge.js';
import {
  fetchBoardTrackingStatus,
  frameImageUrl,
  startBoardTracking,
  statusToTelemetry,
  stopBoardTracking,
  uploadTrackingVideos,
  type BoardTrackingStatus,
} from './utils/boardTracking.js';
import type { LaunchParams, TelemetryData, FallbackFeed, TrackingSourceMode } from './types';

function App() {
  const [params, setParams] = useState<LaunchParams>(DEFAULT_PARAMS);
  const [launchTick, setLaunchTick] = useState(1);
  const [autoMode, setAutoMode] = useState(false);
  const [paused, setPaused] = useState(false);
  const [telemetry, setTelemetry] = useState<TelemetryData | null>(null);
  const [sourceMode, setSourceMode] = useState<TrackingSourceMode>('simulation');
  const [boardStatus, setBoardStatus] = useState<BoardTrackingStatus | null>(null);
  const [boardMessage, setBoardMessage] = useState('等待启动板端跟踪');
  const [boardBusy, setBoardBusy] = useState(false);
  const lastPublishedTargetRef = useRef('');
  const widePreviewRef = useRef<HTMLDivElement>(null);
  const telePreviewRef = useRef<HTMLDivElement>(null);

  const updateParam = (key: string, value: number) => {
    setParams((current) => ({ ...current, edge: 'far', [key]: value }));
  };

  const reset = () => {
    setParams(DEFAULT_PARAMS);
    setLaunchTick((value) => value + 1);
  };

  const launch = () => {
    if (autoMode) {
      setParams(createRandomServe(params));
    }
    setLaunchTick((value) => value + 1);
  };

  const feeds = telemetry?.feeds ?? [];
  const boardTelemetry = statusToTelemetry(boardStatus, sourceMode);
  const effectiveTelemetry = sourceMode === 'simulation' ? telemetry : boardTelemetry;
  const fallbackFeeds: FallbackFeed[] = getFallbackFeeds();
  const externalFeeds = boardTelemetry?.feeds ?? [];
  const previewFeeds = sourceMode === 'simulation' ? feeds : externalFeeds;
  const wideFeed = previewFeeds.find((feed) => feed.id === 'wide') ?? fallbackFeeds.find((feed) => feed.id === 'wide');
  const teleFeed = previewFeeds.find((feed) => feed.id === 'tele') ?? fallbackFeeds.find((feed) => feed.id === 'tele');
  const cameraPreviewFeeds = [wideFeed, teleFeed].filter(
    (feed): feed is NonNullable<typeof feed> => Boolean(feed),
  );
  const leftFrameUrl = sourceMode === 'simulation' ? undefined : frameImageUrl('left', boardStatus);
  const rightFrameUrl = sourceMode === 'simulation' ? undefined : frameImageUrl('right', boardStatus);

  useEffect(() => {
    if (sourceMode === 'simulation') return undefined;

    let cancelled = false;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const status = await fetchBoardTrackingStatus();
        if (cancelled) return;
        setBoardStatus(status);
        setBoardMessage(status.message || '板端跟踪状态已更新');
        publishBoardTarget(status);
      } catch (error) {
        if (!cancelled) setBoardMessage(error instanceof Error ? error.message : String(error));
      }
    };

    void poll();
    timer = window.setInterval(poll, 90);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, [sourceMode]);

  const publishBoardTarget = (status: BoardTrackingStatus) => {
    if (!status.active || !status.healthy || !status.target) return;
    const target = status.target;
    const key = [
      target.frame_id,
      target.gazebo_position_m.x.toFixed(3),
      target.gazebo_position_m.y.toFixed(3),
      target.time_to_target_sec.toFixed(3),
    ].join(':');
    if (key === lastPublishedTargetRef.current) return;
    lastPublishedTargetRef.current = key;
    publishTargetPose(
      { x: target.gazebo_position_m.x, y: target.gazebo_position_m.y },
      target.time_to_target_sec,
    );
  };

  const startCameraTracking = async () => {
    setBoardBusy(true);
    try {
      await startBoardTracking('camera');
      const status = await fetchBoardTrackingStatus();
      setBoardStatus(status);
      setBoardMessage(status.message);
    } catch (error) {
      setBoardMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBoardBusy(false);
    }
  };

  const startUploadedTracking = async (left: File, right: File) => {
    setBoardBusy(true);
    try {
      const uploaded = await uploadTrackingVideos(left, right);
      if (!uploaded.upload_id) throw new Error('上传成功但缺少 upload_id');
      await startBoardTracking('upload', uploaded.upload_id);
      const status = await fetchBoardTrackingStatus();
      setBoardStatus(status);
      setBoardMessage(status.message);
    } catch (error) {
      setBoardMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBoardBusy(false);
    }
  };

  const stopTracking = async () => {
    setBoardBusy(true);
    try {
      await stopBoardTracking();
      const status = await fetchBoardTrackingStatus();
      setBoardStatus(status);
      setBoardMessage(status.message);
      lastPublishedTargetRef.current = '';
    } catch (error) {
      setBoardMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBoardBusy(false);
    }
  };

  const changeSourceMode = (mode: TrackingSourceMode) => {
    setSourceMode(mode);
    lastPublishedTargetRef.current = '';
    if (mode === 'simulation') {
      setBoardMessage('等待启动板端跟踪');
    }
  };

  return (
    <main className="min-h-screen max-w-[100vw] overflow-x-hidden bg-[#f4f7f2] text-stone-950">
      <div className="grid min-h-screen max-w-[100vw] min-w-0 grid-cols-1 overflow-x-hidden lg:grid-cols-[minmax(0,1fr)_420px]">
        <section className="relative h-[58vh] min-w-0 overflow-hidden border-b border-stone-300 bg-[#dbe7d1] lg:h-screen lg:border-b-0 lg:border-r">
      <TennisScene
        params={params}
        launchTick={launchTick}
        autoMode={autoMode}
        paused={paused || sourceMode !== 'simulation'}
        publishTargets={sourceMode === 'simulation'}
        cameraFeeds={sourceMode === 'simulation' ? cameraPreviewFeeds : []}
        cameraPreviewTargets={{ wide: widePreviewRef, tele: telePreviewRef }}
        onAutoServe={(nextParams: LaunchParams) => {
          setParams(nextParams);
          setLaunchTick((value) => value + 1);
        }}
        onTelemetry={setTelemetry}
      />
          <div className="pointer-events-none absolute left-5 top-5 rounded-md border border-white/55 bg-white/78 px-4 py-3 shadow-sm backdrop-blur">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Trophy size={17} />
              网球全景模拟
            </div>
            <p className="mt-1 text-xs text-stone-600">拖拽旋转，滚轮缩放，右键平移视角</p>
          </div>

          <div className="pointer-events-auto absolute left-5 bottom-5 flex w-[420px] flex-col gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-stone-600">
              <Radio size={14} />
              摄像头预览
            </div>
            <div className="flex flex-col gap-2">
              <CameraFeed ref={widePreviewRef} feed={wideFeed} imageSrc={leftFrameUrl} />
              <CameraFeed ref={telePreviewRef} feed={teleFeed} imageSrc={rightFrameUrl} />
            </div>
          </div>
        </section>

        <ControlPanel
          params={params}
          telemetry={effectiveTelemetry}
          sourceMode={sourceMode}
          boardTrackingActive={!!boardStatus?.active}
          boardTrackingMessage={boardMessage}
          boardTrackingBusy={boardBusy}
          autoMode={autoMode}
          paused={paused}
          onSourceModeChange={changeSourceMode}
          onStartCameraTracking={startCameraTracking}
          onStartUploadedTracking={startUploadedTracking}
          onStopBoardTracking={stopTracking}
          onAutoModeChange={setAutoMode}
          onPauseChange={setPaused}
          onParamChange={updateParam}
          onLaunch={launch}
          onReset={reset}
        />
      </div>
    </main>
  );
}

export default App;
