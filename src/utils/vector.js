import * as THREE from 'three';

export function vectorToPlain(vector) {
  if (!vector) return null;
  return {
    x: Number(vector.x.toFixed(2)),
    y: Number(vector.y.toFixed(2)),
    z: Number(vector.z.toFixed(2)),
  };
}

export function plainToVector(value) {
  return new THREE.Vector3(value.x, value.y, value.z);
}
