import { useEffect, useMemo, useState } from 'react';
import { Crosshair, LayoutDashboard, Settings } from 'lucide-react';
import { TennisScene } from '@tennisbot/tennis-scene';
import { subscribeRobotPose } from '@tennisbot/tennis-ros';
import { ControlPanel } from './components/ui/ControlPanel.jsx';
import type { RobotPose, TelemetryData, TennisWorldState } from '@tennisbot/tennis-contracts';

function App() {
  const [robotPose, setRobotPose] = useState<RobotPose | null>(null);
  const worldState = useMemo(() => createWorldState(robotPose), [robotPose]);
  const telemetry = useMemo(() => createTelemetry(robotPose), [robotPose]);
  const rosMessage = robotPose
    ? `小车位姿 x=${robotPose.x.toFixed(2)}, y=${robotPose.y.toFixed(2)}, yaw=${robotPose.yaw.toFixed(2)}`
    : '等待 rosbridge 小车位姿';

  useEffect(() => {
    const sub = subscribeRobotPose(setRobotPose);
    return () => sub.unsubscribe();
  }, []);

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
            <p className="mt-1 text-xs text-stone-600">当前保留 ROS 小车位姿可视化，接球跟踪后端待接入。</p>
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

        </section>

        <ControlPanel telemetry={telemetry} rosMessage={rosMessage} robotPose={robotPose} />
      </div>
    </main>
  );
}

function createWorldState(robotPose: RobotPose | null): TennisWorldState {
  return {
    source: 'real-camera',
    ball: {
      position: null,
      observation: null,
      velocity: null,
      trail: [],
      prediction: [],
    },
    target: {
      position: null,
      timeToTargetSec: null,
      locked: false,
    },
    robot: {
      pose: robotPose,
    },
    status: {
      active: robotPose !== null,
      healthy: robotPose !== null,
      message: robotPose ? 'rosbridge pose received' : 'waiting for rosbridge pose',
      phase: robotPose ? 'robot-pose' : 'idle',
    },
  };
}

function createTelemetry(robotPose: RobotPose | null): TelemetryData | null {
  return {
    elapsed: 0,
    phase: robotPose ? 'robot-pose' : 'idle',
    autoMode: false,
    landed: false,
    caughtCount: 0,
    catchAttempt: {
      status: 'idle',
      arrivedAt: null,
      ballEventAt: null,
      leadTime: null,
      distance: null,
    },
    landingTime: 0,
    timeToLanding: 0,
    ball: null,
    estimate: null,
    predicted: null,
    observedVelocity: null,
    car: {
      position: robotPose ? { x: robotPose.x, y: robotPose.y, z: robotPose.z } : null,
      yaw: robotPose?.yaw ?? 0,
      speed: 0,
    },
    feeds: [],
  };
}

export default App;
