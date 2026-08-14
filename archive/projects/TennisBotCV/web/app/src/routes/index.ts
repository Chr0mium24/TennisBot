import { route as calibrationReview } from './calibration-review';
import { route as simTennisweb } from './sim-tennisweb';
import { route as trajectoryViewer } from './trajectory-viewer';
import type { WorkbenchRoute } from './types';
import { route as yoloAnnotator } from './yolo-annotator';

export const routes: WorkbenchRoute[] = [
  yoloAnnotator,
  calibrationReview,
  trajectoryViewer,
  simTennisweb,
];
