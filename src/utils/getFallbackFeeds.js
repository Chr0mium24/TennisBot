import { CAMERA_MOUNTS } from '../constants/simulation.js';
import { getCameraPose, getRobotStart } from './tracking.js';
import { vectorToPlain } from './vector.js';

export function getFallbackFeeds() {
  const robot = getRobotStart();

  return CAMERA_MOUNTS.map((mount) => {
    const pose = getCameraPose(robot, mount);

    return {
      ...mount,
      visible: false,
      x: null,
      y: null,
      depth: null,
      pose: {
        position: vectorToPlain(pose.position),
        forward: vectorToPlain(pose.forward),
        up: vectorToPlain(pose.up),
      },
    };
  });
}
