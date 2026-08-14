import type { ReactNode } from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei/core/OrbitControls.js';
import { PerspectiveCamera } from '@react-three/drei/core/PerspectiveCamera.js';
import { TennisCourt } from './TennisCourt.js';

interface TennisSceneStageProps {
  children: ReactNode;
}

export function TennisSceneStage({ children }: TennisSceneStageProps) {
  return (
    <Canvas
      shadows
      dpr={[1, 1]}
      gl={{
        antialias: false,
        depth: true,
        failIfMajorPerformanceCaveat: false,
        powerPreference: 'default',
        preserveDrawingBuffer: false,
        stencil: false,
      }}
      className="h-full w-full"
      style={{ position: 'absolute', inset: 0 }}
    >
      <PerspectiveCamera
        makeDefault
        position={[12, 14, 24]}
        fov={46}
        onUpdate={(self) => {
          self.layers.enableAll();
          self.lookAt(0, 0, 0);
        }}
      />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      {children}
      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        minDistance={8}
        maxDistance={32}
        maxPolarAngle={Math.PI / 2.08}
        target={[0, 0, 0]}
      />
    </Canvas>
  );
}
