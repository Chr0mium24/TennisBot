import { useRef, useState } from 'react';
import { Trophy, Radio } from 'lucide-react';
import { TennisScene } from './components/scene/TennisScene.jsx';
import { ControlPanel } from './components/ui/ControlPanel.jsx';
import { CameraFeed } from './components/ui/CameraFeed.jsx';
import { DEFAULT_PARAMS } from './constants/simulation.js';
import { createRandomServe } from './utils/randomServe.js';
import { getFallbackFeeds } from './utils/getFallbackFeeds.js';
import type { LaunchParams, TelemetryData, FallbackFeed } from './types';

function App() {
  const [params, setParams] = useState<LaunchParams>(DEFAULT_PARAMS);
  const [launchTick, setLaunchTick] = useState(1);
  const [autoMode, setAutoMode] = useState(false);
  const [paused, setPaused] = useState(false);
  const [telemetry, setTelemetry] = useState<TelemetryData | null>(null);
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
  const fallbackFeeds: FallbackFeed[] = getFallbackFeeds();
  const wideFeed = feeds.find((feed) => feed.id === 'wide') ?? fallbackFeeds.find((feed) => feed.id === 'wide');
  const teleFeed = feeds.find((feed) => feed.id === 'tele') ?? fallbackFeeds.find((feed) => feed.id === 'tele');
  const cameraPreviewFeeds = [wideFeed, teleFeed].filter(
    (feed): feed is NonNullable<typeof feed> => Boolean(feed),
  );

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
              <CameraFeed ref={widePreviewRef} feed={wideFeed} />
              <CameraFeed ref={telePreviewRef} feed={teleFeed} />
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
        />
      </div>
    </main>
  );
}

export default App;
