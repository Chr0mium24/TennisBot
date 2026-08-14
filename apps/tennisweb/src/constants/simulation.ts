import { ROBOT_CAMERA_BASELINE_M, ROBOT_CAMERA_MOUNTS } from '@tennisbot/tennis-scene';
import type { LaunchParams } from '@tennisbot/tennis-contracts';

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
export const CAMERA_IMAGE_SIZE = { width: 3840, height: 2160 } as const;
export const VISION_SAMPLE_RATE_HZ = 30;
export const VISION_NOISE = {
  detectorCenterRmsPx: 0.6,
  monoCalibrationBiasRmsPx: 1,
  monoCalibrationResidualRmsPx: 0,
  stereoCalibrationBiasRmsPx: 6,
  stereoCalibrationResidualRmsPx: 0,
  renderJitterRmsPx: 0.7,
} as const;

export const CAMERA_MOUNTS = ROBOT_CAMERA_MOUNTS;
export const CAMERA_BASELINE_M = ROBOT_CAMERA_BASELINE_M;
