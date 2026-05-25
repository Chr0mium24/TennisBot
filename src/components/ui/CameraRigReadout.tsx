import { CAMERA_MOUNTS } from '../../constants/simulation.js';

export function CameraRigReadout() {
  return (
    <div className="rounded-md border border-stone-200 bg-white p-4">
      <div className="text-sm font-semibold text-stone-900">相机外参</div>
      <dl className="mt-3 grid gap-2 text-sm">
        {CAMERA_MOUNTS.map((mount) => (
          <div key={mount.id} className="grid grid-cols-[54px_1fr] gap-3">
            <dt className="text-stone-500">{mount.label}</dt>
            <dd className="text-right text-stone-900">
              [{mount.position.map((value: number) => value.toFixed(2)).join(', ')}] / {mount.fov}°
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
