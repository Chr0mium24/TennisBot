import { useMemo } from 'react';
import * as THREE from 'three';

function linePoints(points) {
  return points.map(([x, z]) => new THREE.Vector3(x, 0.035, z));
}

export function CourtLine({ points, color = '#f8fbf1', width = 3 }) {
  const geometry = useMemo(() => new THREE.BufferGeometry().setFromPoints(linePoints(points)), [points]);

  return (
    <line geometry={geometry}>
      <lineBasicMaterial color={color} linewidth={width} />
    </line>
  );
}
