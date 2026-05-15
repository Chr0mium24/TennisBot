import {
  COURT_LENGTH,
  COURT_WIDTH,
  HALF_LENGTH,
  HALF_WIDTH,
  NET_HEIGHT,
  SERVICE_LINE_Z,
  SINGLES_HALF_WIDTH,
} from '../../constants/court.js';
import { CourtLine } from './CourtLine.jsx';

export function TennisCourt() {
  return (
    <group>
      <mesh receiveShadow position={[0, -0.02, 0]}>
        <boxGeometry args={[COURT_WIDTH + 2.6, 0.04, COURT_LENGTH + 3.4]} />
        <meshStandardMaterial color="#2f874f" roughness={0.82} />
      </mesh>
      <mesh receiveShadow position={[0, 0, 0]}>
        <boxGeometry args={[COURT_WIDTH, 0.045, COURT_LENGTH]} />
        <meshStandardMaterial color="#377cb8" roughness={0.68} />
      </mesh>

      <CourtLine points={[[-HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, -HALF_LENGTH], [HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, HALF_LENGTH], [-HALF_WIDTH, -HALF_LENGTH]]} />
      <CourtLine points={[[-SINGLES_HALF_WIDTH, -HALF_LENGTH], [-SINGLES_HALF_WIDTH, HALF_LENGTH]]} />
      <CourtLine points={[[SINGLES_HALF_WIDTH, -HALF_LENGTH], [SINGLES_HALF_WIDTH, HALF_LENGTH]]} />
      <CourtLine points={[[-HALF_WIDTH, 0], [HALF_WIDTH, 0]]} color="#e9f4e7" width={2} />
      <CourtLine points={[[-SINGLES_HALF_WIDTH, -SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, -SERVICE_LINE_Z]]} />
      <CourtLine points={[[-SINGLES_HALF_WIDTH, SERVICE_LINE_Z], [SINGLES_HALF_WIDTH, SERVICE_LINE_Z]]} />
      <CourtLine points={[[0, -SERVICE_LINE_Z], [0, SERVICE_LINE_Z]]} />
      <CourtLine points={[[0, -HALF_LENGTH], [0, -HALF_LENGTH + 0.55]]} />
      <CourtLine points={[[0, HALF_LENGTH], [0, HALF_LENGTH - 0.55]]} />

      <mesh position={[0, NET_HEIGHT / 2, 0]} castShadow>
        <boxGeometry args={[COURT_WIDTH + 0.45, NET_HEIGHT, 0.05]} />
        <meshStandardMaterial color="#263337" transparent opacity={0.42} roughness={0.55} />
      </mesh>
      <mesh position={[-HALF_WIDTH - 0.33, NET_HEIGHT / 2, 0]} castShadow>
        <cylinderGeometry args={[0.045, 0.045, NET_HEIGHT + 0.42, 16]} />
        <meshStandardMaterial color="#f4f1e8" />
      </mesh>
      <mesh position={[HALF_WIDTH + 0.33, NET_HEIGHT / 2, 0]} castShadow>
        <cylinderGeometry args={[0.045, 0.045, NET_HEIGHT + 0.42, 16]} />
        <meshStandardMaterial color="#f4f1e8" />
      </mesh>
    </group>
  );
}
