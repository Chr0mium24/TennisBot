import { forwardRef, useEffect, useMemo } from 'react';
import { useGLTF } from '@react-three/drei';
import * as THREE from 'three';
import { CAMERA_MOUNTS } from '../../constants/simulation.js';

const SCALE = 8.0;

interface RimDef {
  position: [number, number, number];
  rotation: [number, number, number];
}

const RIM_DEFS: RimDef[] = [
  { position: [0.02, 0, -0.03464101615], rotation: [Math.PI / 2, 0, Math.PI / 3] },
  { position: [-0.04, 0, 0], rotation: [Math.PI / 2, 0, Math.PI] },
  { position: [0.02, 0, 0.03464101615], rotation: [Math.PI / 2, 0, -Math.PI / 3] },
];

const MODEL_SRC = '/models/base.glb';
const RIM_SRC = '/models/rim.glb';

const BASE_MATERIAL = new THREE.MeshStandardMaterial({
  color: '#f4b63f',
  roughness: 0.48,
});

const RIM_MATERIAL = new THREE.MeshStandardMaterial({
  color: '#151f24',
  roughness: 0.62,
});

function setLayer(self: THREE.Object3D) {
  self.traverse((child) => {
    if ((child as THREE.Mesh).isMesh || (child as THREE.Line).isLine) child.layers.set(1);
  });
}

function applyMaterial(scene: THREE.Object3D, mat: THREE.Material) {
  scene.traverse((child) => {
    if ((child as THREE.Mesh).isMesh) {
      (child as THREE.Mesh).material = mat;
    }
  });
}

export const RobotCar = forwardRef<THREE.Group>(function RobotCar(_, ref) {
  const { scene: baseScene } = useGLTF(MODEL_SRC);
  const { scene: rimScene } = useGLTF(RIM_SRC);

  const baseClone = useMemo(() => {
    const c = baseScene.clone(true);
    applyMaterial(c, BASE_MATERIAL);
    return c;
  }, [baseScene]);

  const rimClones = useMemo(
    () =>
      RIM_DEFS.map(() => {
        const c = rimScene.clone(true);
        applyMaterial(c, RIM_MATERIAL);
        return c;
      }),
    [rimScene],
  );

  useEffect(() => {
    return () => {
      BASE_MATERIAL.dispose();
      RIM_MATERIAL.dispose();
    };
  }, []);

  return (
    <group
      ref={ref}
      onUpdate={(self) => setLayer(self)}
    >
      <group scale={[SCALE, SCALE, SCALE]}>
        <group position={[0, 0.01905, 0]}>
          <primitive object={baseClone} />
        </group>

        {RIM_DEFS.map((rim, i) => (
          <group key={i} position={rim.position} rotation={rim.rotation}>
            <primitive object={rimClones[i]} />
          </group>
        ))}
      </group>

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
    </group>
  );
});
