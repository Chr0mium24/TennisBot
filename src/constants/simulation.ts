import type { LaunchParams, CameraMountDef } from '../types.js';

export const DEFAULT_PARAMS: LaunchParams = {
  edge: 'far',
  edgePosition: 18,
  speed: 45.4,
  direction: 18.7,
  launchHeight: 4.8,
};

export const BALL_RADIUS = 0.18;
export const GRAVITY = 2.6;
export const ROBOT_TURN_RATE = 3.8;
export const ROBOT_SIDE_MAX_Z = -0.65;
export const RETURN_SPEED = 7.2;
export const RETURN_ANGLE = 18;

export const CAMERA_MOUNTS: CameraMountDef[] = [
  {
    id: 'wide' as const,
    label: '广角',
    fov: 96,
    yaw: 0,
    pitch: 0,
    position: [-0.28, 0.50, 0.46] as [number, number, number],
  },
  {
    id: 'tele' as const,
    label: '长焦',
    fov: 34,
    yaw: 0,
    pitch: 0,
    position: [0.28, 0.50, 0.50] as [number, number, number],
  },
];
