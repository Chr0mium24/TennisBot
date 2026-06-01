import * as THREE from 'three';
import { CAMERA_MOUNTS } from '../constants/simulation.js';
import { vectorToPlain } from './vector.js';
import type {
  CameraMountDef,
  CameraPose,
  CameraProjection,
  CameraFeedObs,
  CameraRigOffset,
  RobotState,
  TrackingObservation,
} from '../types.js';

const ASPECT = 16 / 9;

export function getRobotStart(): RobotState {
  return { position: new THREE.Vector3(0, 0.0, -5.8), yaw: 0 };
}

export function observeBall(
  ballPosition: THREE.Vector3,
  robot: RobotState,
  cameraRigOffset: CameraRigOffset = { lateral: 0, height: 0 },
): TrackingObservation {
  const feeds = CAMERA_MOUNTS.map((mount) => {
    const pose = getCameraPose(robot, mount, cameraRigOffset);
    const projection = projectToCamera(ballPosition, pose, mount.fov);
    return { ...mount, pose, projection } as CameraFeedObs;
  });

  return {
    feeds,
    estimatedBall: triangulateFromFeeds(feeds),
  };
}

export function getCameraPose(
  robot: RobotState,
  mount: CameraMountDef,
  cameraRigOffset: CameraRigOffset = { lateral: 0, height: 0 },
): CameraPose {
  const mountPosition = new THREE.Vector3(
    mount.position[0] + cameraRigOffset.lateral,
    mount.position[1] + cameraRigOffset.height,
    mount.position[2],
  );
  const rotatedOffset = rotateY(mountPosition, robot.yaw);
  const yaw = robot.yaw + THREE.MathUtils.degToRad(mount.yaw);
  const pitch = -THREE.MathUtils.degToRad(mount.pitch);
  const basis = getCameraBasis(yaw, pitch);
  return {
    position: robot.position.clone().add(rotatedOffset),
    yaw,
    pitch,
    ...basis,
  };
}

export function projectToCamera(point: THREE.Vector3, pose: CameraPose, fov: number): CameraProjection {
  const toPoint = point.clone().sub(pose.position);
  const depth = toPoint.dot(pose.forward);
  const horizontalFov = THREE.MathUtils.degToRad(fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  const nx = toPoint.dot(pose.right) / (Math.max(depth, 0.001) * Math.tan(horizontalFov / 2));
  const ny = toPoint.dot(pose.up) / (Math.max(depth, 0.001) * Math.tan(verticalFov / 2));

  return {
    x: 0.5 + nx * 0.5,
    y: 0.5 - ny * 0.5,
    nx,
    ny,
    depth,
    visible: depth > 0 && Math.abs(nx) <= 1 && Math.abs(ny) <= 1,
  };
}

export function triangulateFromFeeds(feeds: CameraFeedObs[]): THREE.Vector3 | null {
  const visible = feeds.filter((feed) => feed.projection.visible);
  if (visible.length < 2) return null;

  const rayA = rayFromProjection(visible[0]);
  const rayB = rayFromProjection(visible[1]);
  return closestPointBetweenRays(rayA.origin, rayA.direction, rayB.origin, rayB.direction);
}

export function rayFromProjection(feed: CameraFeedObs): { origin: THREE.Vector3; direction: THREE.Vector3 } {
  const horizontalFov = THREE.MathUtils.degToRad(feed.fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  const direction = feed.pose.forward
    .clone()
    .addScaledVector(feed.pose.right, feed.projection.nx * Math.tan(horizontalFov / 2))
    .addScaledVector(feed.pose.up, feed.projection.ny * Math.tan(verticalFov / 2))
    .normalize();

  return { origin: feed.pose.position, direction };
}

function closestPointBetweenRays(
  originA: THREE.Vector3,
  directionA: THREE.Vector3,
  originB: THREE.Vector3,
  directionB: THREE.Vector3,
): THREE.Vector3 | null {
  const w0 = originA.clone().sub(originB);
  const a = directionA.dot(directionA);
  const b = directionA.dot(directionB);
  const c = directionB.dot(directionB);
  const d = directionA.dot(w0);
  const e = directionB.dot(w0);
  const denominator = a * c - b * b;

  if (Math.abs(denominator) < 0.0001) return null;

  const s = (b * e - c * d) / denominator;
  const t = (a * e - b * d) / denominator;
  const pointA = originA.clone().addScaledVector(directionA, s);
  const pointB = originB.clone().addScaledVector(directionB, t);
  return pointA.add(pointB).multiplyScalar(0.5);
}

function getCameraBasis(yaw: number, pitch: number): { forward: THREE.Vector3; right: THREE.Vector3; up: THREE.Vector3 } {
  const forward = new THREE.Vector3(
    Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    Math.cos(yaw) * Math.cos(pitch),
  ).normalize();
  const right = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw)).normalize();
  const up = forward.clone().cross(right).normalize();
  return { forward, right, up };
}

function rotateY(vector: THREE.Vector3, yaw: number): THREE.Vector3 {
  return new THREE.Vector3(
    vector.x * Math.cos(yaw) + vector.z * Math.sin(yaw),
    vector.y,
    -vector.x * Math.sin(yaw) + vector.z * Math.cos(yaw),
  );
}
