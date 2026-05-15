export const DEFAULT_PARAMS = {
  edge: 'far',
  edgePosition: 18,
  speed: 52,
  direction: -6,
  launchAngle: 22,
};

export const BALL_RADIUS = 0.18;
export const GRAVITY = 2.6;
export const ROBOT_TURN_RATE = 3.8;
export const ROBOT_SIDE_MAX_Z = -0.65;
export const RETURN_SPEED = 7.2;
export const RETURN_ANGLE = 18;

export const CAMERA_MOUNTS = [
  {
    id: 'wide',
    label: '广角',
    fov: 96,
    yaw: -4,
    pitch: 64,
    position: [-0.28, 2.35, 0.46],
  },
  {
    id: 'tele',
    label: '长焦',
    fov: 34,
    yaw: 4,
    pitch: 52,
    position: [0.28, 2.48, 0.5],
  },
];
