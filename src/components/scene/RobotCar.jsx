import { forwardRef } from 'react';

export const RobotCar = forwardRef(function RobotCar(_, ref) {
  return (
    <group ref={ref}>
      <mesh castShadow position={[0, 0.18, 0]}>
        <boxGeometry args={[1.15, 0.32, 1.55]} />
        <meshStandardMaterial color="#f4b63f" roughness={0.48} />
      </mesh>
      <mesh castShadow position={[0, 0.42, 0.12]}>
        <boxGeometry args={[0.72, 0.34, 0.84]} />
        <meshStandardMaterial color="#24333a" roughness={0.38} />
      </mesh>
      <mesh castShadow position={[-0.28, 0.77, 0.46]}>
        <boxGeometry args={[0.28, 0.18, 0.22]} />
        <meshStandardMaterial color="#edf4ff" roughness={0.28} />
      </mesh>
      <mesh castShadow position={[0.28, 0.86, 0.5]}>
        <boxGeometry args={[0.22, 0.18, 0.34]} />
        <meshStandardMaterial color="#151f24" roughness={0.28} />
      </mesh>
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
