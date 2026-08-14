import { describe, expect, test } from 'bun:test';
import { cameraToThree, gazeboTargetToThree, gazeboToThree, threeToGazebo, yawFromQuaternion } from './index.js';

describe('coordinate transforms', () => {
  test('converts Gazebo pose to Three.js render pose', () => {
    expect(gazeboToThree({ x: 2, y: -1, z: 0.3, yaw: 0.5 })).toEqual({
      x: -1,
      y: 0,
      z: 2,
      yaw: 0.5,
    });
  });

  test('converts Three.js ground target to Gazebo target', () => {
    expect(threeToGazebo({ x: -0.5, z: 4 })).toEqual({ x: 4, y: -0.5 });
  });

  test('converts board camera points to render points', () => {
    expect(cameraToThree({ x: 1, y: -2, z: 3 })).toEqual({ x: 1, y: 2, z: 3 });
    expect(cameraToThree({ x: 1, y: 2, z: 3 })).toEqual({ x: 1, y: 0.05, z: 3 });
  });

  test('converts Gazebo target point to render target marker', () => {
    expect(gazeboTargetToThree({ x: 2, y: -1, z: 0 })).toEqual({ x: -1, y: 0.08, z: 2 });
  });

  test('extracts yaw from a quaternion', () => {
    const half = Math.sin(Math.PI / 4);
    expect(yawFromQuaternion({ x: 0, y: 0, z: half, w: half })).toBeCloseTo(Math.PI / 2, 5);
  });
});
