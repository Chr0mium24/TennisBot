import { forwardRef, useEffect, useMemo } from 'react';
import { useGLTF } from '@react-three/drei/core/Gltf.js';
import * as THREE from 'three';
import { ROBOT_CAMERA_MOUNTS } from './cameraRig.js';
import baseModelUrl from './assets/base.glb?url';
import rimModelUrl from './assets/rim.glb?url';
import rollerModelUrl from './assets/roller.glb?url';

const SCALE = 8.0;
const URDF_TO_THREE_ROTATION: [number, number, number] = [-Math.PI / 2, 0, -Math.PI / 2];

interface RimDef {
  position: [number, number, number];
  rotation: [number, number, number];
}

const RIM_DEFS: RimDef[] = [
  { position: [-0.03464101615, 0.02, 0], rotation: [Math.PI / 2, 0, Math.PI / 3] },
  { position: [0, -0.04, 0], rotation: [Math.PI / 2, 0, Math.PI] },
  { position: [0.03464101615, 0.02, 0], rotation: [Math.PI / 2, 0, -Math.PI / 3] },
];

const ROLLER_DEFS: RimDef[] = [
  { position: [0.01355, 0, 0.0055], rotation: [-Math.PI / 2, 0, 0] },
  { position: [0.00958129689, 0.00958129689, -0.0055], rotation: [-Math.PI / 2, 0, Math.PI / 4] },
  { position: [0, 0.01355, 0.0055], rotation: [-Math.PI / 2, 0, Math.PI / 2] },
  { position: [-0.00958129689, 0.00958129689, -0.0055], rotation: [-Math.PI / 2, 0, (3 * Math.PI) / 4] },
  { position: [-0.01355, 0, 0.0055], rotation: [-Math.PI / 2, 0, Math.PI] },
  { position: [-0.00958129689, -0.00958129689, -0.0055], rotation: [-Math.PI / 2, 0, (-3 * Math.PI) / 4] },
  { position: [0, -0.01355, 0.0055], rotation: [-Math.PI / 2, 0, -Math.PI / 2] },
  { position: [0.00958129689, -0.00958129689, -0.0055], rotation: [-Math.PI / 2, 0, -Math.PI / 4] },
];

const MODEL_SRC = baseModelUrl;
const RIM_SRC = rimModelUrl;
const ROLLER_SRC = rollerModelUrl;
const CAMERA_SUPPORT_RADIUS = 0.006;
const CAMERA_BODY_SIZE: [number, number, number] = [0.018, 0.055, 0.018];
const CAMERA_LENS_RADIUS = 0.006;
const CAMERA_LENS_DEPTH = 0.012;

const BASE_MATERIAL = new THREE.MeshStandardMaterial({
  color: '#f4b63f',
  roughness: 0.48,
});

const RIM_MATERIAL = new THREE.MeshStandardMaterial({
  color: '#151f24',
  roughness: 0.62,
});

const ROLLER_MATERIAL = new THREE.MeshStandardMaterial({
  color: '#090c0e',
  roughness: 0.66,
});

function setLayer(self: THREE.Object3D) {
  self.traverse((child) => {
    if ((child as THREE.Mesh).isMesh || (child as THREE.Line).isLine) child.layers.set(1);
  });
}

function prepareModel(scene: THREE.Object3D, mat: THREE.Material): THREE.Object3D {
  const clone = scene.clone(true);
  clone.traverse((child) => {
    if ((child as THREE.Mesh).isMesh) {
      const mesh = child as THREE.Mesh;
      mesh.geometry = mesh.geometry.clone();
      mesh.geometry.computeVertexNormals();
      mesh.geometry.computeBoundingBox();
      mesh.geometry.computeBoundingSphere();
      mesh.material = mat;
    }
  });
  return clone;
}

export const RobotCar = forwardRef<THREE.Group>(function RobotCar(_, ref) {
  const { scene: baseScene } = useGLTF(MODEL_SRC);
  const { scene: rimScene } = useGLTF(RIM_SRC);
  const { scene: rollerScene } = useGLTF(ROLLER_SRC);

  const baseClone = useMemo(() => {
    return prepareModel(baseScene, BASE_MATERIAL);
  }, [baseScene]);

  const rimClones = useMemo(
    () =>
      RIM_DEFS.map(() => {
        return prepareModel(rimScene, RIM_MATERIAL);
      }),
    [rimScene],
  );

  const rollerClones = useMemo(
    () =>
      RIM_DEFS.map(() =>
        ROLLER_DEFS.map(() => {
          return prepareModel(rollerScene, ROLLER_MATERIAL);
        }),
      ),
    [rollerScene],
  );

  useEffect(() => {
    return () => {
      BASE_MATERIAL.dispose();
      RIM_MATERIAL.dispose();
      ROLLER_MATERIAL.dispose();
    };
  }, []);

  return (
    <group
      ref={ref}
      onUpdate={(self) => setLayer(self)}
    >
      <group rotation={URDF_TO_THREE_ROTATION} scale={[SCALE, SCALE, SCALE]}>
        <group position={[0, 0, 0.01905]}>
          <primitive object={baseClone} />

          {RIM_DEFS.map((rim, i) => (
            <group key={i} position={rim.position} rotation={rim.rotation}>
              <primitive object={rimClones[i]} />
              {ROLLER_DEFS.map((roller, j) => (
                <group key={j} position={roller.position} rotation={roller.rotation}>
                  <primitive object={rollerClones[i][j]} />
                </group>
              ))}
            </group>
          ))}
        </group>
      </group>

      {ROBOT_CAMERA_MOUNTS.map((mount) => (
        <group key={mount.id} position={mount.position}>
          <mesh castShadow position={[0, -mount.position[1] / 2 + 0.48, 0]}>
            <cylinderGeometry args={[CAMERA_SUPPORT_RADIUS, CAMERA_SUPPORT_RADIUS, mount.position[1] - 0.42, 12]} />
            <meshStandardMaterial color="#20262a" roughness={0.45} />
          </mesh>
          <mesh castShadow rotation={[0, 0, 0]}>
            <boxGeometry args={CAMERA_BODY_SIZE} />
            <meshStandardMaterial color={mount.id === 'wide' ? '#edf4ff' : '#151f24'} roughness={0.28} />
          </mesh>
          <mesh castShadow position={[0, 0, 0.016]} rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[CAMERA_LENS_RADIUS, CAMERA_LENS_RADIUS, CAMERA_LENS_DEPTH, 18]} />
            <meshStandardMaterial color="#090c0e" roughness={0.2} />
          </mesh>
        </group>
      ))}
    </group>
  );
});
