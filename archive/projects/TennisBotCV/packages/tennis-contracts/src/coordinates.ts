import type { GazeboPose, ThreePose, Vector3 } from './types.js';

const ROBOT_RENDER_Y = 0.0;

export function yawFromQuaternion({ x, y, z, w }: { x: number; y: number; z: number; w: number }): number {
  const siny = 2.0 * (w * z + x * y);
  const cosy = 1.0 - 2.0 * (y * y + z * z);
  return Math.atan2(siny, cosy);
}

/**
 * Convert Gazebo pose to Three.js pose.
 *   Gazebo:  X=length, Y=width, Z=up, yaw=0 faces +X
 *   Three.js: X=width, Z=length, Y=up, yaw=0 faces +Z
 *
 * /robot_pose is a planar feedback topic for the app, so keep the visual car at
 * the same render height instead of treating pose.position.z as model altitude.
 */
export function gazeboToThree(pose: GazeboPose): ThreePose {
  return {
    x: pose.y,
    y: ROBOT_RENDER_Y,
    z: pose.x,
    yaw: pose.yaw,
  };
}

/**
 * Convert Three.js target (x, z) to Gazebo (x, y).
 */
export function threeToGazebo({ x, z }: { x: number; z: number }): { x: number; y: number } {
  return { x: z, y: x };
}

export function cameraToThree(point: Vector3): Vector3 {
  return { x: point.x, y: Math.max(0.05, -point.y), z: point.z };
}

export function gazeboTargetToThree(point: Vector3): Vector3 {
  return { x: point.y, y: 0.08, z: point.x };
}
