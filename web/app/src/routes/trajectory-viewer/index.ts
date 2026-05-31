import type { WorkbenchRoute } from '../types';

export const route: WorkbenchRoute = {
  id: 'trajectory-viewer',
  path: '/trajectory-viewer',
  title: '轨迹报告',
  badge: '3D',
  summary: '三角化、弹道拟合和生成的交互报告入口。',
  owner: 'runs/',
  command: 'uv run python scripts/eval/generate_trajectory_html.py --help',
  serviceIds: [],
  status: 'generated',
};
