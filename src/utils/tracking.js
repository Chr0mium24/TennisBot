import * as THREE from 'three';
import { CAMERA_MOUNTS } from '../constants/simulation.js';

const ASPECT = 16 / 9;

export function getRobotStart(edge) {
  if (edge === 'near') return { position: new THREE.Vector3(0, 0.2, 5.6), yaw: Math.PI };
  if (edge === 'far') return { position: new THREE.Vector3(0, 0.2, -5.6), yaw: 0 };
  if (edge === 'left') return { position: new THREE.Vector3(2.6, 0.2, 0), yaw: -Math.PI / 2 };
  return { position: new THREE.Vector3(-2.6, 0.2, 0), yaw: Math.PI / 2 };
}

export function observeBall(ballPosition, robot) {
  const feeds = CAMERA_MOUNTS.map((mount) => {
    const pose = getCameraPose(robot, mount);
    const projection = projectToCamera(ballPosition, pose, mount.fov);
    return { ...mount, pose, projection };
  });

  return {
    feeds,
    estimatedBall: triangulateFromFeeds(feeds),
  };
}

export function getCameraPose(robot, mount) {
  const mountPosition = new THREE.Vector3(...mount.position);
  const rotatedOffset = rotateY(mountPosition, robot.yaw);
  const yaw = robot.yaw + THREE.MathUtils.degToRad(mount.yaw);
  const pitch = THREE.MathUtils.degToRad(mount.pitch);
  const basis = getCameraBasis(yaw, pitch);

  return {
    position: robot.position.clone().add(rotatedOffset),
    yaw,
    pitch,
    ...basis,
  };
}

export function projectToCamera(point, pose, fov) {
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

export function triangulateFromFeeds(feeds) {
  const visible = feeds.filter((feed) => feed.projection.visible);
  if (visible.length < 2) return null;

  const rayA = rayFromProjection(visible[0]);
  const rayB = rayFromProjection(visible[1]);
  return closestPointBetweenRays(rayA.origin, rayA.direction, rayB.origin, rayB.direction);
}

export function angleToPoint(from, to) {
  return Math.atan2(to.x - from.x, to.z - from.z);
}

export function rotateYawToward(current, target, maxStep) {
  const delta = Math.atan2(Math.sin(target - current), Math.cos(target - current));
  return current + THREE.MathUtils.clamp(delta, -maxStep, maxStep);
}

function rayFromProjection(feed) {
  const horizontalFov = THREE.MathUtils.degToRad(feed.fov);
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  const direction = feed.pose.forward
    .clone()
    .addScaledVector(feed.pose.right, feed.projection.nx * Math.tan(horizontalFov / 2))
    .addScaledVector(feed.pose.up, feed.projection.ny * Math.tan(verticalFov / 2))
    .normalize();

  return { origin: feed.pose.position, direction };
}

function closestPointBetweenRays(originA, directionA, originB, directionB) {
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

function getCameraBasis(yaw, pitch) {
  const forward = new THREE.Vector3(
    Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    Math.cos(yaw) * Math.cos(pitch),
  ).normalize();
  const right = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw)).normalize();
  const up = forward.clone().cross(right).normalize();
  return { forward, right, up };
}

function rotateY(vector, yaw) {
  return new THREE.Vector3(
    vector.x * Math.cos(yaw) + vector.z * Math.sin(yaw),
    vector.y,
    -vector.x * Math.sin(yaw) + vector.z * Math.cos(yaw),
  );
}
