import type { RobotCameraMountDef } from '@tennisbot/tennis-contracts';

export const ROBOT_CAMERA_MOUNTS: RobotCameraMountDef[] = [
  { id: 'wide', label: '广角', fov: 96, yaw: 0, pitch: 0, position: [-0.28, 0.5, 0.46] },
  { id: 'tele', label: '长焦', fov: 34, yaw: 0, pitch: 0, position: [0.28, 0.5, 0.5] },
];
