export interface RobotCameraMountDef {
  id: string;
  label: string;
  fov: number;
  position: [number, number, number];
}

export const ROBOT_CAMERA_MOUNTS: RobotCameraMountDef[] = [
  { id: 'wide', label: '广角', fov: 96, position: [-0.28, 0.5, 0.46] },
  { id: 'tele', label: '长焦', fov: 34, position: [0.28, 0.5, 0.5] },
];
