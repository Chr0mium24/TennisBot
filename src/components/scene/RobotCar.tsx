import { forwardRef } from 'react';
import { CAMERA_MOUNTS } from '../../constants/simulation.js';
import type * as THREE from 'three';

export const RobotCar = forwardRef<THREE.Group>(function RobotCar(_, ref) {
  return (
    <group
      ref={ref}
      onUpdate={(self) => {
        self.traverse((child) => {
          if ((child as THREE.Mesh).isMesh || (child as THREE.Line).isLine) child.layers.set(1);
        });
      }}
    >
      <mesh castShadow position={[0, 0.18, 0]}>
        <boxGeometry args={[1.15, 0.32, 1.55]} />
        <meshStandardMaterial color="#f4b63f" roughness={0.48} />
      </mesh>
      <mesh castShadow position={[0, 0.42, 0.12]}>
        <boxGeometry args={[0.72, 0.34, 0.84]} />
        <meshStandardMaterial color="#24333a" roughness={0.38} />
      </mesh>
      {CAMERA_MOUNTS.map((mount) => (
        <group key={mount.id} position={mount.position}>
          <mesh castShadow position={[0, -mount.position[1] / 2 + 0.48, 0]}>
            <cylinderGeometry args={[0.025, 0.025, mount.position[1] - 0.42, 12]} />
            <meshStandardMaterial color="#20262a" roughness={0.45} />
          </mesh>
          <mesh castShadow rotation={[0, 0, 0]}>
            <boxGeometry args={mount.id === 'wide' ? [0.32, 0.2, 0.26] : [0.24, 0.2, 0.42]} />
            <meshStandardMaterial color={mount.id === 'wide' ? '#edf4ff' : '#151f24'} roughness={0.28} />
          </mesh>
          <mesh castShadow position={[0, 0, 0.18]} rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.07, 0.07, 0.05, 18]} />
            <meshStandardMaterial color="#090c0e" roughness={0.2} />
          </mesh>
        </group>
      ))}
      {[-0.48, 0.48].map((x) =>
        [-0.48, 0.48].map((z) => (
          <mesh key={`${x}-${z}`} castShadow position={[x, 0.03, z]} rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.18, 0.18, 0.16, 18]} />
            <meshStandardMaterial color="#20262a" roughness={0.62} />
          </mesh>
        )),
      )}
    </group>
  );
});
