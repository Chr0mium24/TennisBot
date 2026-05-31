import { Canvas } from '@react-three/fiber';
import { OrbitControls, PerspectiveCamera } from '@react-three/drei';
import { TennisCourt } from './TennisCourt.jsx';
import { ExternalTrackingActors } from './ExternalTrackingActors.jsx';
import type { BoardTrackingStatus } from '../../utils/boardTracking.js';

interface TennisSceneProps {
  trackingStatus: BoardTrackingStatus | null;
}

export function TennisScene({ trackingStatus }: TennisSceneProps) {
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
        onUpdate={(self) => self.layers.enableAll()}
      />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      <ExternalTrackingActors status={trackingStatus} />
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
