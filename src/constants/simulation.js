export const DEFAULT_PARAMS = {
  edge: 'near',
  edgePosition: 18,
  speed: 31,
  direction: -6,
  launchAngle: 14,
};

export const BALL_RADIUS = 0.18;
export const GRAVITY = 2.6;
export const ROBOT_SPEED = 5.4;
export const ROBOT_TURN_RATE = 3.8;

export const CAMERA_MOUNTS = [
  {
    id: 'wide',
    label: '广角',
    fov: 96,
    yaw: -4,
    pitch: 8,
    position: [-0.28, 0.82, 0.46],
  },
  {
    id: 'tele',
    label: '长焦',
    fov: 34,
    yaw: 4,
    pitch: 7,
    position: [0.28, 0.9, 0.5],
  },
];
