import { Canvas } from '@react-three/fiber';
import { OrbitControls, PerspectiveCamera } from '@react-three/drei';
import { TennisCourt } from './TennisCourt.jsx';
import { SimulationActors } from './SimulationActors.jsx';

export function TennisScene({ params, launchTick, autoMode, onAutoServe, onTelemetry }) {
  return (
    <Canvas shadows className="h-full w-full" style={{ position: 'absolute', inset: 0 }}>
      <PerspectiveCamera makeDefault position={[12, 14, 24]} fov={46} />
      <color attach="background" args={['#dbe7d1']} />
      <ambientLight intensity={0.72} />
      <directionalLight position={[7, 12, 5]} intensity={1.85} castShadow shadow-mapSize={[2048, 2048]} />
      <TennisCourt />
      <SimulationActors
        params={params}
        launchTick={launchTick}
        autoMode={autoMode}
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
