import type { WorkbenchRoute } from '../types';

export const route: WorkbenchRoute = {
  id: 'calibration-review',
  path: '/calibration-review',
  title: '标定复核',
  badge: 'CAL',
  summary: 'Charuco 双目标定帧对筛选和接受/拒绝。',
  owner: 'scripts/calibration/',
  command: 'uv run python scripts/calibration/review_charuco_pairs.py --pairs-dir data/calibration/charuco_pairs',
  href: 'http://127.0.0.1:8766',
  serviceIds: ['calibration-review'],
  status: 'external',
};
