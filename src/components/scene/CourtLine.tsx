import { useMemo } from 'react';
import * as THREE from 'three';
import { extend } from '@react-three/fiber';

extend({ Line: THREE.Line });

interface CourtLineProps {
  points: [number, number][];
  color?: string;
  width?: number;
}

function linePoints(points: [number, number][]): THREE.Vector3[] {
  return points.map(([x, z]) => new THREE.Vector3(x, 0.035, z));
}

const Line = 'line' as any;

export function CourtLine({ points, color = '#f8fbf1', width = 3 }: CourtLineProps) {
  const geometry = useMemo(() => new THREE.BufferGeometry().setFromPoints(linePoints(points)), [points]);

  return (
    <Line geometry={geometry}>
      <lineBasicMaterial color={color} linewidth={width} />
    </Line>
  );
}
