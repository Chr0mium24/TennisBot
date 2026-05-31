import type { WorkbenchRoute } from '../types';

export const route: WorkbenchRoute = {
  id: 'trajectory-viewer',
  path: '/trajectory-viewer',
  title: '轨迹报告',
  badge: '3D',
  summary: '从本机 cam1/cam2 视频运行 YOLO、三角化和固定重力反弹拟合。',
  owner: 'web/app',
  command: 'uv run python scripts/eval/run_stereo_video_trajectory_report.py --help',
  serviceIds: [],
  status: 'ready',
};
