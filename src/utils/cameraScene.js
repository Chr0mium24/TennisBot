import * as THREE from 'three';
import {
  HALF_LENGTH,
  HALF_WIDTH,
  NET_HEIGHT,
  SERVICE_LINE_Z,
  SINGLES_HALF_WIDTH,
} from '../constants/court.js';
import { projectToCamera } from './tracking.js';

const COURT_SEGMENTS = [
  [[-HALF_WIDTH, 0.04, -HALF_LENGTH], [HALF_WIDTH, 0.04, -HALF_LENGTH]],
  [[HALF_WIDTH, 0.04, -HALF_LENGTH], [HALF_WIDTH, 0.04, HALF_LENGTH]],
  [[HALF_WIDTH, 0.04, HALF_LENGTH], [-HALF_WIDTH, 0.04, HALF_LENGTH]],
  [[-HALF_WIDTH, 0.04, HALF_LENGTH], [-HALF_WIDTH, 0.04, -HALF_LENGTH]],
  [[-SINGLES_HALF_WIDTH, 0.04, -HALF_LENGTH], [-SINGLES_HALF_WIDTH, 0.04, HALF_LENGTH]],
  [[SINGLES_HALF_WIDTH, 0.04, -HALF_LENGTH], [SINGLES_HALF_WIDTH, 0.04, HALF_LENGTH]],
  [[-HALF_WIDTH, 0.04, 0], [HALF_WIDTH, 0.04, 0]],
  [[-SINGLES_HALF_WIDTH, 0.04, -SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, 0.04, -SERVICE_LINE_Z]],
  [[-SINGLES_HALF_WIDTH, 0.04, SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, 0.04, SERVICE_LINE_Z]],
  [[0, 0.04, -SERVICE_LINE_Z], [0, 0.04, SERVICE_LINE_Z]],
];

const NET_SEGMENTS = [
  [[-HALF_WIDTH, 0.04, 0], [HALF_WIDTH, 0.04, 0]],
  [[-HALF_WIDTH, NET_HEIGHT, 0], [HALF_WIDTH, NET_HEIGHT, 0]],
  [[-HALF_WIDTH, 0.04, 0], [-HALF_WIDTH, NET_HEIGHT, 0]],
  [[HALF_WIDTH, 0.04, 0], [HALF_WIDTH, NET_HEIGHT, 0]],
];

export function projectCourtScene(feed) {
  return {
    court: projectSegments(COURT_SEGMENTS, feed),
    net: projectSegments(NET_SEGMENTS, feed),
  };
}

function projectSegments(segments, feed) {
  return segments
    .map(([from, to]) => ({
      from: projectPoint(from, feed),
      to: projectPoint(to, feed),
    }))
    .filter((segment) => segment.from.depth > 0 || segment.to.depth > 0);
}

function projectPoint(point, feed) {
  const projection = projectToCamera(
    new THREE.Vector3(point[0], point[1], point[2]),
    feed.pose,
    feed.fov,
  );

  return {
    x: projection.x,
    y: projection.y,
    depth: projection.depth,
  };
}
