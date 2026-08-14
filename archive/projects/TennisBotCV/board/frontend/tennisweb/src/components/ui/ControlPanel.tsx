import { Activity, Radio } from 'lucide-react';
import { TelemetryReadout } from './TelemetryReadout.jsx';
import type { RobotPose, TelemetryData } from '@tennisbot/tennis-contracts';

interface ControlPanelProps {
  telemetry: TelemetryData | null;
  rosMessage: string;
  robotPose: RobotPose | null;
}

export function ControlPanel({ telemetry, rosMessage, robotPose }: ControlPanelProps) {
  return (
    <aside className="control-panel flex h-[42vh] min-w-0 flex-col overflow-hidden bg-[#fbfcf8] lg:h-screen">
      <div className="shrink-0 border-b border-stone-200 px-6 py-5">
        <div className="flex items-center gap-2 text-base font-semibold">
          <Activity size={18} />
          真实接球控制
        </div>
        <p className="mt-1 text-sm text-stone-600">接球跟踪后端已下线；当前页面只显示 ROS 小车位姿。</p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <div className="grid min-w-0 gap-5 px-4 py-5 sm:px-6">
          <section className="rounded-md border border-stone-200 bg-white p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
              <Radio size={16} />
              ROS bridge
            </div>
            <div className="mt-3 rounded bg-stone-50 px-3 py-2 text-xs font-medium text-stone-600">{rosMessage}</div>
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              <dt className="text-stone-500">x</dt>
              <dd className="text-right text-stone-900">{formatNumber(robotPose?.x)}</dd>
              <dt className="text-stone-500">y</dt>
              <dd className="text-right text-stone-900">{formatNumber(robotPose?.y)}</dd>
              <dt className="text-stone-500">yaw</dt>
              <dd className="text-right text-stone-900">{formatNumber(robotPose?.yaw)}</dd>
            </dl>
          </section>

          <TelemetryReadout telemetry={telemetry} />
        </div>
      </div>
    </aside>
  );
}

function formatNumber(value: number | undefined): string {
  return typeof value === 'number' ? value.toFixed(2) : '--';
}
