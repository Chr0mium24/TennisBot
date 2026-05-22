import type { LaunchParams } from '../types.js';

export function createRandomServe(): LaunchParams {
  return {
    edge: 'far',
    edgePosition: Math.round(18 + Math.random() * 64),
    speed: Math.round(30 + Math.random() * 10),
    direction: Math.round(-10 + Math.random() * 20),
    launchAngle: Math.round(20 + Math.random() * 8),
  };
}
