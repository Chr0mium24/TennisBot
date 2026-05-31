import type { WorkbenchRoute } from '../types';

export const route: WorkbenchRoute = {
  id: 'yolo-annotator',
  path: '/yolo-annotator',
  title: 'YOLO 标注器',
  badge: 'YOLO',
  summary: '本机数据集图片、标签和排除样本管理。',
  owner: 'yolo/',
  command: 'uv run python yolo/scripts/serve_annotator.py',
  href: 'http://127.0.0.1:8765',
  serviceIds: ['yolo-annotator'],
  status: 'external',
};
