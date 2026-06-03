import { useEffect, useRef, useState } from 'react';
import { Crosshair, LayoutDashboard, Radio, Settings } from 'lucide-react';
import { TennisScene } from '@tennisbot/tennis-scene';
import { publishTargetPose, subscribeRobotPose } from '@tennisbot/tennis-ros';
import { ControlPanel } from './components/ui/ControlPanel.jsx';
import { CameraFeed } from './components/ui/CameraFeed.jsx';
import {
  fetchBoardTrackingStatus,
  frameImageUrl,
  startBoardTracking,
  statusToTelemetry,
  statusToWorldState,
  stopBoardTracking,
  uploadTrackingVideos,
  type BoardTrackingStatus,
} from './utils/boardTracking.js';
import type { RobotPose, TrackingSourceMode } from '@tennisbot/tennis-contracts';

function App() {
  const [sourceMode, setSourceMode] = useState<TrackingSourceMode>('camera');
  const [boardStatus, setBoardStatus] = useState<BoardTrackingStatus | null>(null);
  const [boardMessage, setBoardMessage] = useState('等待启动板端跟踪');
  const [boardBusy, setBoardBusy] = useState(false);
  const [robotPose, setRobotPose] = useState<RobotPose | null>(null);
  const lastPublishedTargetRef = useRef('');

  const telemetry = statusToTelemetry(boardStatus, sourceMode);
  const worldState = statusToWorldState(boardStatus, sourceMode, robotPose);
  const feeds = telemetry?.feeds ?? [];
  const wideFeed = feeds.find((feed) => feed.id === 'wide');
  const teleFeed = feeds.find((feed) => feed.id === 'tele');
  const leftFrameUrl = frameImageUrl('left', boardStatus);
  const rightFrameUrl = frameImageUrl('right', boardStatus);

  useEffect(() => {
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
  }, []);

  useEffect(() => {
    const sub = subscribeRobotPose(setRobotPose);
    return () => sub.unsubscribe();
  }, []);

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
  };

  return (
    <main className="min-h-screen max-w-[100vw] overflow-x-hidden bg-[#f4f7f2] text-stone-950">
      <div className="grid min-h-screen max-w-[100vw] min-w-0 grid-cols-1 overflow-x-hidden lg:grid-cols-[minmax(0,1fr)_420px]">
        <section className="relative h-[58vh] min-w-0 overflow-hidden border-b border-stone-300 bg-[#dbe7d1] lg:h-screen lg:border-b-0 lg:border-r">
          <TennisScene state={worldState} />
          <div className="pointer-events-none absolute left-5 top-5 rounded-md border border-white/55 bg-white/78 px-4 py-3 shadow-sm backdrop-blur">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Crosshair size={17} />
              真实接球场景
            </div>
            <p className="mt-1 text-xs text-stone-600">板端视频解算小球轨迹，预测落点并发送小车目标。</p>
          </div>

          <nav className="absolute right-5 top-5 flex gap-2">
            <a className="nav-chip" href="/">
              <LayoutDashboard size={16} />
              总览
            </a>
            <a className="nav-chip" href="/services">
              <Settings size={16} />
              服务
            </a>
          </nav>

          <div className="pointer-events-auto absolute left-5 bottom-5 flex w-[420px] max-w-[calc(100vw-2.5rem)] flex-col gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-stone-600">
              <Radio size={14} />
              摄像头预览
            </div>
            <div className="flex flex-col gap-2">
              <CameraFeed feed={wideFeed} imageSrc={leftFrameUrl} />
              <CameraFeed feed={teleFeed} imageSrc={rightFrameUrl} />
            </div>
          </div>
        </section>

        <ControlPanel
          telemetry={telemetry}
          sourceMode={sourceMode}
          boardTrackingActive={!!boardStatus?.active}
          boardTrackingMessage={boardMessage}
          boardTrackingBusy={boardBusy}
          onSourceModeChange={changeSourceMode}
          onStartCameraTracking={startCameraTracking}
          onStartUploadedTracking={startUploadedTracking}
          onStopBoardTracking={stopTracking}
        />
      </div>
    </main>
  );
}

export default App;
