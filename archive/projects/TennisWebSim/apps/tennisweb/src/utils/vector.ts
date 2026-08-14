import * as THREE from 'three';
import type { PlainVector } from '@tennisbot/tennis-contracts';

export function vectorToPlain(vector: THREE.Vector3 | null | undefined): PlainVector | null {
  if (!vector) return null;
  return {
    x: Number(vector.x.toFixed(2)),
    y: Number(vector.y.toFixed(2)),
    z: Number(vector.z.toFixed(2)),
  };
}

export function plainToVector(value: PlainVector): THREE.Vector3 {
  return new THREE.Vector3(value.x, value.y, value.z);
}
