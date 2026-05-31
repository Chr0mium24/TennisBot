import { useEffect, useMemo, useRef } from 'react';
import { extend } from '@react-three/fiber';
import * as THREE from 'three';
import {
  cameraToThree,
  gazeboTargetToThree,
  gazeboToThree,
  type TennisWorldState,
  type Vector3,
} from '@tennisbot/tennis-contracts';
import { RobotCar } from './RobotCar.js';

interface TrackingActorsProps {
  state: TennisWorldState | null;
}

extend({ Line: THREE.Line });

const Line = 'line' as any;

export function TrackingActors({ state }: TrackingActorsProps) {
  const robotRef = useRef<THREE.Group>(null);
  const trailRef = useRef<THREE.Line>(null);
  const futureRef = useRef<THREE.Line>(null);

  const robotPose = state?.robot.pose ? gazeboToThree(state.robot.pose) : null;

  useEffect(() => {
    if (!robotRef.current || !robotPose) return;
    robotRef.current.position.set(robotPose.x, robotPose.y, robotPose.z);
    robotRef.current.rotation.set(0, robotPose.yaw, 0);
  }, [robotPose]);

  const current = state?.ball.position ? toThreeVector(cameraToThree(state.ball.position)) : null;
  const observed = state?.ball.observation ? toThreeVector(cameraToThree(state.ball.observation)) : null;
  const target = state?.target.position ? toThreeVector(gazeboTargetToThree(state.target.position)) : null;
  const trail = useMemo(() => (state?.ball.trail ?? []).map((point) => toThreeVector(cameraToThree(point))), [state]);
  const future = useMemo(
    () => (state?.ball.prediction ?? []).map((point) => toThreeVector(cameraToThree(point))),
    [state],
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

function toThreeVector(point: Vector3): THREE.Vector3 {
  return new THREE.Vector3(point.x, point.y, point.z);
}

function setLinePoints(line: THREE.Line | null, points: THREE.Vector3[]): void {
  if (!line) return;
  line.geometry.dispose();
  line.geometry = new THREE.BufferGeometry().setFromPoints(points.length > 1 ? points : []);
}
