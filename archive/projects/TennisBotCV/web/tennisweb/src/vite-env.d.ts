/// <reference types="vite/client" />

declare module 'virtual:local-stereo-videos' {
  import type { LocalStereoVideoPair } from './types.js';

  export const localStereoVideos: LocalStereoVideoPair[];
}

declare module 'virtual:local-trajectory-replays' {
  import type { LocalTrajectoryReplay } from './types.js';

  export const localTrajectoryReplays: LocalTrajectoryReplay[];
}
