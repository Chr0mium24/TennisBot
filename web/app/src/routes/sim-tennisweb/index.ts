import type { WorkbenchRoute } from '../types';

export const route: WorkbenchRoute = {
  id: 'sim-tennisweb',
  path: '/sim-tennisweb',
  title: '仿真 TennisWeb',
  badge: 'SIM',
  summary: '本机 ROS2/Gazebo 网球场景和发球仿真。',
  owner: 'web/tennisweb/',
  command: 'cd web/tennisweb && bun run dev',
  href: 'http://127.0.0.1:5173',
  serviceIds: ['sim-web', 'sim-gazebo', 'sim-rosbridge'],
  groupStart: true,
  status: 'ready',
};
