import { useEffect, useMemo, useRef } from 'react';
import { extend } from '@react-three/fiber';
import * as THREE from 'three';
import { RobotCar } from './RobotCar.jsx';
import { gazeboToThree } from '../../utils/coordinates.js';
import { subscribeRobotPose } from '../../utils/rosBridge.js';
import type { GazeboPose } from '../../types.js';
import type { BoardTrackingStatus, BoardVector } from '../../utils/boardTracking.js';

interface ExternalTrackingActorsProps {
  status: BoardTrackingStatus | null;
}

extend({ Line: THREE.Line });

const Line = 'line' as any;

export function ExternalTrackingActors({ status }: ExternalTrackingActorsProps) {
  const robotRef = useRef<THREE.Group>(null);
  const trailRef = useRef<THREE.Line>(null);
  const futureRef = useRef<THREE.Line>(null);

  useEffect(() => {
    const sub = subscribeRobotPose((pose: GazeboPose) => {
      const threePose = gazeboToThree(pose);
      if (!robotRef.current) return;
      robotRef.current.position.set(threePose.x, threePose.y, threePose.z);
      robotRef.current.rotation.set(0, threePose.yaw, 0);
    });
    return () => sub.unsubscribe();
  }, []);

  const current = status?.state?.position_m ? cameraToThree(status.state.position_m) : null;
  const observed = status?.observation?.position_m ? cameraToThree(status.observation.position_m) : null;
  const target = status?.target?.gazebo_position_m ? gazeboTargetToThree(status.target.gazebo_position_m) : null;
  const trail = useMemo(() => (status?.trail_m ?? []).map(cameraToThree), [status?.trail_m]);
  const future = useMemo(
    () => (status?.prediction?.future_points_m ?? []).map(cameraToThree),
    [status?.prediction?.future_points_m],
  );

  useEffect(() => {
    setLinePoints(trailRef.current, trail);
  }, [trail]);

  useEffect(() => {
    setLinePoints(futureRef.current, future);
  }, [future]);

  return (
    <group>
      <Line ref={trailRef}>
        <bufferGeometry />
        <lineBasicMaterial color="#14b8a6" transparent opacity={0.78} />
      </Line>
      <Line ref={futureRef}>
        <bufferGeometry />
        <lineBasicMaterial color="#60a5fa" transparent opacity={0.85} />
      </Line>
      {current ? (
        <mesh position={current} castShadow>
          <sphereGeometry args={[0.22, 32, 32]} />
          <meshStandardMaterial color="#d9f24f" roughness={0.35} />
        </mesh>
      ) : null}
      {observed ? (
        <mesh position={observed}>
          <sphereGeometry args={[0.12, 20, 20]} />
          <meshStandardMaterial color="#ffffff" emissive="#79c7ff" emissiveIntensity={0.65} />
        </mesh>
      ) : null}
      {target ? (
        <mesh position={target} rotation={[-Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.42, 0.035, 12, 36]} />
          <meshStandardMaterial color="#ff7a45" emissive="#ff4f1f" emissiveIntensity={0.38} />
        </mesh>
      ) : null}
      <RobotCar ref={robotRef} />
    </group>
  );
}

function cameraToThree(point: BoardVector): THREE.Vector3 {
  return new THREE.Vector3(point.x, Math.max(0.05, -point.y), point.z);
}

function gazeboTargetToThree(point: BoardVector): THREE.Vector3 {
  return new THREE.Vector3(point.y, 0.08, point.x);
}

function setLinePoints(line: THREE.Line | null, points: THREE.Vector3[]): void {
  if (!line) return;
  line.geometry.dispose();
  line.geometry = new THREE.BufferGeometry().setFromPoints(points.length > 1 ? points : []);
}
