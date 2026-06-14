import { CAMERA_BASELINE_M, CAMERA_MOUNTS } from '../../constants/simulation.js';
import type { CameraRigOffset } from '../../types.js';

interface CameraRigReadoutProps {
  offset?: CameraRigOffset;
}

export function CameraRigReadout({ offset = { lateral: 0, height: 0 } }: CameraRigReadoutProps) {
  return (
    <div className="rounded-md border border-stone-200 bg-white p-4">
      <div className="text-sm font-semibold text-stone-900">相机外参</div>
      <dl className="mt-3 grid gap-2 text-sm">
        <div className="grid grid-cols-[54px_1fr] gap-3">
          <dt className="text-stone-500">基线</dt>
          <dd className="text-right text-stone-900">
            {`${CAMERA_BASELINE_M.toFixed(3)} m / ${(CAMERA_BASELINE_M * 100).toFixed(1)} cm`}
          </dd>
        </div>
        {CAMERA_MOUNTS.map((mount) => (
          <div key={mount.id} className="grid grid-cols-[54px_1fr] gap-3">
            <dt className="text-stone-500">{mount.label}</dt>
            <dd className="text-right text-stone-900">
              {`[${(mount.position[0] + offset.lateral).toFixed(3)}, ${(mount.position[1] + offset.height).toFixed(2)}, ${mount.position[2].toFixed(2)}] / ${mount.fov}°`}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
