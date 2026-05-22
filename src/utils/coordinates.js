export function yawFromQuaternion({ x, y, z, w }) {
  const siny = 2.0 * (w * z + x * y);
  const cosy = 1.0 - 2.0 * (y * y + z * z);
  return Math.atan2(siny, cosy);
}

/**
 * Convert Gazebo pose to Three.js pose.
 *   Gazebo:  X=length, Y=width, Z=up, yaw=0 faces +X
 *   Three.js: X=width, Z=length, Y=up, yaw=0 faces +Z
 */
export function gazeboToThree(pose) {
  return {
    x: pose.y,
    y: pose.z,
    z: pose.x,
    yaw: pose.yaw,
  };
}

/**
 * Convert Three.js target (x, z) to Gazebo (x, y).
 */
export function threeToGazebo({ x, z }) {
  return { x: z, y: x };
}
