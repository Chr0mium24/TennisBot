import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Trophy, Radio } from 'lucide-react';
import { TennisScene } from './components/scene/TennisScene.jsx';
import { ControlPanel } from './components/ui/ControlPanel.jsx';
import { CameraFeed } from './components/ui/CameraFeed.jsx';
import { DEFAULT_PARAMS } from './constants/simulation.js';
import { DEFAULT_VISION_PIPELINE_CONFIG } from './vision/config.js';
import { useBackendYoloFrameUpload } from './vision/useBackendYoloFrameUpload.js';
import { useBackendYoloStream } from './vision/useBackendYoloStream.js';
import { createRandomServe } from './utils/randomServe.js';
import { getFallbackFeeds } from './utils/getFallbackFeeds.js';
import { localStereoVideos } from 'virtual:local-stereo-videos';
import { localTrajectoryReplays } from 'virtual:local-trajectory-replays';
import type {
  CameraInputMode,
  CameraRigOffset,
  LaunchParams,
  ReplayOffset,
  TelemetryData,
  FallbackFeed,
  LocalTrajectoryReplay,
  VideoReplayPrediction,
} from './types';
import type { VisionPipelineConfig } from './vision/types.js';
import type { BackendYoloFramePayload } from './vision/useBackendYoloFrameUpload.js';

const DEFAULT_CAMERA_RIG_OFFSET: CameraRigOffset = {
  lateral: 0,
  height: 0,
};

const DEFAULT_REPLAY_OFFSET: ReplayOffset = { x: 0, y: 0, z: 0 };

function App() {
  const [params, setParams] = useState<LaunchParams>(DEFAULT_PARAMS);
  const [launchTick, setLaunchTick] = useState(1);
  const [autoMode, setAutoMode] = useState(false);
  const [paused, setPaused] = useState(false);
  const [telemetry, setTelemetry] = useState<TelemetryData | null>(null);
  const [cameraInputMode, setCameraInputMode] = useState<CameraInputMode>('simulated');
  const [cameraRigOffset, setCameraRigOffset] = useState<CameraRigOffset>(DEFAULT_CAMERA_RIG_OFFSET);
  const [visionConfig, setVisionConfig] = useState<VisionPipelineConfig>(DEFAULT_VISION_PIPELINE_CONFIG);
  const [replayOffset, setReplayOffset] = useState<ReplayOffset>(DEFAULT_REPLAY_OFFSET);
  const [selectedVideoId, setSelectedVideoId] = useState(localStereoVideos[0]?.id ?? '');
  const [videoPlaying, setVideoPlaying] = useState(false);
  const [videoCurrentTime, setVideoCurrentTime] = useState(0);
  const [videoDuration, setVideoDuration] = useState(0);
  const [showReplayTrajectory, setShowReplayTrajectory] = useState(true);
  const backendYoloStream = useBackendYoloStream(visionConfig);
  const widePreviewRef = useRef<HTMLDivElement>(null);
  const telePreviewRef = useRef<HTMLDivElement>(null);
  const wideVideoRef = useRef<HTMLVideoElement>(null);
  const teleVideoRef = useRef<HTMLVideoElement>(null);
  const simulatedCameraFramesRef = useRef<Record<string, BackendYoloFramePayload>>({});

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

  const videoPairs = localStereoVideos;
  const selectedVideo = useMemo(
    () => videoPairs.find((pair) => pair.id === selectedVideoId) ?? videoPairs[0] ?? null,
    [selectedVideoId, videoPairs],
  );
  const selectedReplay = useMemo(
    () =>
      localTrajectoryReplays.find(
        (replay) =>
          replay.leftPath === selectedVideo?.leftPath &&
          replay.rightPath === selectedVideo?.rightPath,
      ) ?? null,
    [selectedVideo],
  );
  const videoPrediction = useMemo<VideoReplayPrediction>(() => {
    if (!selectedReplay) {
      return {
        active: false,
        frameId: null,
        timestamp: videoCurrentTime,
        point: null,
        velocity: null,
        predicted: null,
        timeToLanding: null,
        confidence: null,
        reprojectionErrorPx: null,
        matchRate: null,
        sourceMode: null,
      };
    }

    const interpolated = interpolateReplayFrame(selectedReplay, videoCurrentTime);
    const predicted = selectedReplay.bouncePosition;
    return {
      active: Boolean(interpolated && predicted),
      frameId: interpolated?.frameId ?? null,
      timestamp: videoCurrentTime,
      point: interpolated?.point ?? null,
      velocity: interpolated?.velocity ?? null,
      predicted,
      timeToLanding:
        typeof selectedReplay.bounceTimestamp === 'number'
          ? Math.max(0, selectedReplay.bounceTimestamp - videoCurrentTime)
          : null,
      confidence: interpolated?.confidence ?? null,
      reprojectionErrorPx: interpolated?.reprojectionErrorPx ?? null,
      matchRate: selectedReplay.matchRate,
      sourceMode: selectedReplay.sourceMode,
    };
  }, [selectedReplay, videoCurrentTime]);

  useEffect(() => {
    if (!selectedVideo && videoPairs[0]) setSelectedVideoId(videoPairs[0].id);
  }, [selectedVideo, videoPairs]);

  useEffect(() => {
    if (cameraInputMode !== 'real-video') {
      setVideoPlaying(false);
      return;
    }
    const videos = [wideVideoRef.current, teleVideoRef.current].filter(
      (video): video is HTMLVideoElement => Boolean(video),
    );
    if (videos.length === 0) return;

    void Promise.all(
      videos.map((video) => {
        if (videoPlaying) return video.play().catch(() => undefined);
        video.pause();
        return Promise.resolve();
      }),
    );
  }, [cameraInputMode, videoPlaying, selectedVideoId]);

  useEffect(() => {
    setVideoCurrentTime(0);
    setVideoDuration(0);
    setVideoPlaying(false);
    for (const video of [wideVideoRef.current, teleVideoRef.current]) {
      if (!video) continue;
      video.pause();
      video.currentTime = 0;
    }
  }, [selectedVideoId]);

  const syncVideoTime = (value: number) => {
    setVideoCurrentTime(value);
  };

  const commitVideoTime = (value: number) => {
    setVideoCurrentTime(value);
    for (const video of [wideVideoRef.current, teleVideoRef.current]) {
      if (!video) continue;
      if (Math.abs(video.currentTime - value) > 0.05) {
        video.currentTime = value;
      }
    }
  };

  const handleLoadedMetadata = (duration: number) => {
    if (Number.isFinite(duration) && duration > 0) {
      setVideoDuration((current) => (current > 0 ? Math.min(current, duration) : duration));
    }
  };

  const feeds = telemetry?.feeds ?? [];
  const fallbackFeeds: FallbackFeed[] = getFallbackFeeds(cameraRigOffset);
  const wideFeed = feeds.find((feed) => feed.id === 'wide') ?? fallbackFeeds.find((feed) => feed.id === 'wide');
  const teleFeed = feeds.find((feed) => feed.id === 'tele') ?? fallbackFeeds.find((feed) => feed.id === 'tele');
  const cameraPreviewFeeds = [wideFeed, teleFeed].filter(
    (feed): feed is NonNullable<typeof feed> => Boolean(feed),
  );
  const backendYoloUploadEnabled =
    visionConfig.mode === 'backend-yolo' &&
    visionConfig.yolo.enabled &&
    (cameraInputMode === 'simulated' || Boolean(selectedVideo));
  const backendYoloUploadCameras = useMemo(
    () => [
      { cameraId: 'wide', videoRef: wideVideoRef },
      { cameraId: 'tele', videoRef: teleVideoRef },
    ],
    [],
  );
  useBackendYoloFrameUpload({
    config: visionConfig,
    enabled: backendYoloUploadEnabled,
    source: cameraInputMode === 'real-video' ? 'video' : 'simulated',
    cameras: backendYoloUploadCameras,
    simulatedFramesRef: simulatedCameraFramesRef,
  });
  const handleSimulatedCameraFrame = useCallback((frame: BackendYoloFramePayload) => {
    simulatedCameraFramesRef.current[frame.cameraId] = frame;
  }, []);

  return (
    <main className="min-h-screen max-w-[100vw] overflow-x-hidden bg-[#f4f7f2] text-stone-950">
      <div className="grid min-h-screen max-w-[100vw] min-w-0 grid-cols-1 overflow-x-hidden lg:grid-cols-[minmax(0,1fr)_420px]">
        <section className="relative h-[58vh] min-w-0 overflow-hidden border-b border-stone-300 bg-[#dbe7d1] lg:h-screen lg:border-b-0 lg:border-r">
          <TennisScene
            params={params}
            launchTick={launchTick}
            autoMode={autoMode}
            paused={paused}
            cameraFeeds={cameraPreviewFeeds}
            cameraPreviewTargets={{ wide: widePreviewRef, tele: telePreviewRef }}
            cameraRigOffset={cameraRigOffset}
            visionConfig={visionConfig}
            captureCameraFrames={
              visionConfig.mode === 'backend-yolo' &&
              visionConfig.yolo.enabled &&
              cameraInputMode === 'simulated'
            }
            onCameraFrame={handleSimulatedCameraFrame}
            lockRobot={cameraInputMode === 'real-video'}
            videoReplay={cameraInputMode === 'real-video' ? videoPrediction : null}
            selectedReplay={selectedReplay}
            showReplayTrajectory={showReplayTrajectory}
            replayOffset={replayOffset}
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
            <p className="mt-1 text-xs text-stone-600">
              {cameraInputMode === 'real-video' ? '主场景固定小车与相机位姿，左下角切到真实双目视频。' : '拖拽旋转，滚轮缩放，右键平移视角'}
            </p>
          </div>

          {cameraInputMode === 'real-video' ? (
            <div className="pointer-events-none absolute right-5 top-5 rounded-md border border-white/55 bg-white/82 px-4 py-3 text-sm shadow-sm backdrop-blur">
              <div className="font-semibold text-stone-900">实时落点预测</div>
              <div className="mt-2 grid gap-1 text-xs text-stone-600">
                <div>帧 {videoPrediction.frameId ?? '--'}</div>
                <div>剩余 {formatSeconds(videoPrediction.timeToLanding)}</div>
                <div>落点 {formatGroundPoint(videoPrediction.predicted)}</div>
              </div>
            </div>
          ) : null}

          <div className="pointer-events-auto absolute left-5 bottom-5 flex w-[420px] flex-col gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-stone-600">
              <Radio size={14} />
              {cameraInputMode === 'real-video' ? '真实双目视频' : '摄像头预览'}
            </div>
            <div className="flex flex-col gap-2">
              <CameraFeed
                ref={widePreviewRef}
                feed={wideFeed}
                mode={cameraInputMode}
                videoUrl={selectedVideo?.leftUrl}
                detectionFrame={backendYoloStream.latestFramesByCamera.wide}
                showBoxes={backendYoloUploadEnabled && visionConfig.overlays.showBoxes}
                showCenters={backendYoloUploadEnabled && visionConfig.overlays.showCenters}
                videoRef={wideVideoRef}
                onLoadedMetadata={handleLoadedMetadata}
                onTimeUpdate={(time) => {
                  if (cameraInputMode === 'real-video') setVideoCurrentTime(time);
                }}
              />
              <CameraFeed
                ref={telePreviewRef}
                feed={teleFeed}
                mode={cameraInputMode}
                videoUrl={selectedVideo?.rightUrl}
                detectionFrame={backendYoloStream.latestFramesByCamera.tele}
                showBoxes={backendYoloUploadEnabled && visionConfig.overlays.showBoxes}
                showCenters={backendYoloUploadEnabled && visionConfig.overlays.showCenters}
                videoRef={teleVideoRef}
                onLoadedMetadata={handleLoadedMetadata}
              />
            </div>
          </div>
        </section>

        <ControlPanel
          params={params}
          telemetry={telemetry}
          autoMode={autoMode}
          paused={paused}
          onAutoModeChange={setAutoMode}
          onPauseChange={setPaused}
          onParamChange={updateParam}
          onLaunch={launch}
          onReset={reset}
          cameraInputMode={cameraInputMode}
          onCameraInputModeChange={setCameraInputMode}
          cameraRigOffset={cameraRigOffset}
          onCameraRigOffsetChange={setCameraRigOffset}
          visionConfig={visionConfig}
          onVisionConfigChange={setVisionConfig}
          visionBackendStatus={backendYoloStream.status}
          visionBackendDetectionCount={backendYoloStream.recentDetectionCount}
          videoPairs={videoPairs}
          selectedVideoId={selectedVideo?.id ?? ''}
          onSelectedVideoIdChange={setSelectedVideoId}
          videoPlaying={videoPlaying}
          onVideoPlayingChange={setVideoPlaying}
          videoDuration={videoDuration}
          videoCurrentTime={videoCurrentTime}
          onVideoScrub={syncVideoTime}
          onVideoCommit={commitVideoTime}
          videoPrediction={videoPrediction}
          selectedReplay={selectedReplay}
          showReplayTrajectory={showReplayTrajectory}
          onShowReplayTrajectoryChange={setShowReplayTrajectory}
          replayOffset={replayOffset}
          onReplayOffsetChange={setReplayOffset}
        />
      </div>
    </main>
  );
}

export default App;

function interpolateReplayFrame(
  replay: LocalTrajectoryReplay,
  currentTime: number,
): LocalTrajectoryReplay['frames'][number] | null {
  const frames = replay.frames;
  if (!frames.length) return null;

  // Clamp to range boundaries
  if (currentTime <= frames[0].timestamp) return frames[0];
  if (currentTime >= frames[frames.length - 1].timestamp) return frames[frames.length - 1];

  // Binary search: first frame with timestamp >= currentTime
  let lo = 0;
  let hi = frames.length - 1;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (frames[mid].timestamp < currentTime) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }

  // currentTime is between frames[lo-1] and frames[lo]
  const a = frames[lo - 1];
  const b = frames[lo];
  const dt = b.timestamp - a.timestamp;
  const t = Math.min(1, Math.max(0, (currentTime - a.timestamp) / dt));

  const lerpPos = (k: 'x' | 'y' | 'z') =>
    a.point[k] + (b.point[k] - a.point[k]) * t;

  const lerpVel = (k: 'x' | 'y' | 'z') => {
    if (a.velocity && b.velocity) {
      return a.velocity[k] + (b.velocity[k] - a.velocity[k]) * t;
    }
    return (a.velocity ?? b.velocity)?.[k] ?? 0;
  };

  return {
    frameId: t < 0.5 ? a.frameId : b.frameId,
    timestamp: currentTime,
    point: { x: lerpPos('x'), y: lerpPos('y'), z: lerpPos('z') },
    velocity: { x: lerpVel('x'), y: lerpVel('y'), z: lerpVel('z') },
    confidence: t < 0.5 ? a.confidence : b.confidence,
    reprojectionErrorPx: t < 0.5 ? a.reprojectionErrorPx : b.reprojectionErrorPx,
  };
}

function formatSeconds(value: number | null): string {
  if (typeof value !== 'number') return '--';
  return `${value.toFixed(2)} s`;
}

function formatGroundPoint(value: VideoReplayPrediction['predicted']): string {
  if (!value) return '--';
  return `${value.x.toFixed(2)}, ${value.z.toFixed(2)} m`;
}
