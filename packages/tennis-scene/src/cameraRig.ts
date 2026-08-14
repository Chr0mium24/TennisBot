import type { RobotCameraMountDef } from '@tennisbot/tennis-contracts';

export const ROBOT_CAMERA_BASELINE_M = 0.028;
export const ROBOT_CAMERA_CENTER_M: [number, number, number] = [0, 0.5, 0.48];

const HALF_BASELINE_M = ROBOT_CAMERA_BASELINE_M / 2;

export const ROBOT_CAMERA_MOUNTS: RobotCameraMountDef[] = [
  {
    id: 'wide',
    label: '广角',
    fov: 96,
    yaw: 0,
    pitch: 0,
    position: [-HALF_BASELINE_M, ROBOT_CAMERA_CENTER_M[1], ROBOT_CAMERA_CENTER_M[2]],
  },
  {
    id: 'tele',
    label: '长焦',
    fov: 34,
    yaw: 0,
    pitch: 0,
    position: [HALF_BASELINE_M, ROBOT_CAMERA_CENTER_M[1], ROBOT_CAMERA_CENTER_M[2]],
  },
];
