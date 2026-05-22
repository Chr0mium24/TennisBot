import { useEffect } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls, PerspectiveCamera } from '@react-three/drei';
import { TennisCourt } from './TennisCourt.jsx';
import { SimulationActors } from './SimulationActors.jsx';
import type * as THREE from 'three';
import type { LaunchParams, TelemetryData } from '../../types';

interface TennisSceneProps {
  params: LaunchParams;
  launchTick: number;
  autoMode: boolean;
  paused: boolean;
  onAutoServe: (nextParams: LaunchParams) => void;
  onTelemetry: (data: TelemetryData) => void;
  onSceneReady: (scene: THREE.Scene) => void;
}

function SceneGrabber({ onSceneReady }: { onSceneReady: (scene: THREE.Scene) => void }) {
  const { scene } = useThree();
  useEffect(() => {
    onSceneReady(scene);
  }, [scene, onSceneReady]);
  return null;
}

export function TennisScene({ params, launchTick, autoMode, paused, onAutoServe, onTelemetry, onSceneReady }: TennisSceneProps) {
  return (
    <Canvas shadows className="h-full w-full" style={{ position: 'absolute', inset: 0 }}>
      <SceneGrabber onSceneReady={onSceneReady} />
      <PerspectiveCamera
        makeDefault
        position={[12, 14, 24]}
        fov={46}
        onUpdate={(self) => self.layers.enableAll()}
      />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      <SimulationActors
        params={params}
        launchTick={launchTick}
        autoMode={autoMode}
        paused={paused}
        onAutoServe={onAutoServe}
        onTelemetry={onTelemetry}
      />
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
