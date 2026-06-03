import type {
  PlainVector,
  RobotPose,
  TelemetryData,
  TennisWorldState,
  TrackingSourceMode,
  Vector3,
} from '@tennisbot/tennis-contracts';

export type BoardVector = Vector3;

export interface BoardTrackingTarget {
  frame_id: number;
  timestamp: number;
  camera_position_m: BoardVector;
  gazebo_position_m: BoardVector;
  time_to_target_sec: number;
  topic: string;
  target_frame_id: string;
}

export interface BoardTrackingStatus {
  active: boolean;
  healthy: boolean;
  message: string;
  source: TrackingSourceMode | null;
  upload_id: string | null;
  frame_id: number | null;
  timestamp: number | null;
  updated_at: number | null;
  fps: number;
  latency_ms: number;
  left_detections: number;
  right_detections: number;
  matched: boolean;
  observation: {
    position_m: BoardVector;
    confidence: number;
    reprojection_error_px: number;
    epipolar_error_px: number;
    disparity_px: number;
  } | null;
  state: {
    position_m: BoardVector;
    velocity_mps: BoardVector;
    speed_mps: number;
    confidence: number;
    tracking_status: string;
  } | null;
  prediction: {
    horizon_sec: number;
    future_position_m: BoardVector;
    future_points_m: BoardVector[];
  } | null;
  target: BoardTrackingTarget | null;
  target_phase: string;
  target_locked: boolean;
  target_message: string;
  target_observations: number;
  target_missing_frames: number;
  trail_m: BoardVector[];
}

export interface UploadResult {
  ok: boolean;
  message: string;
  upload_id: string | null;
}

export async function fetchBoardTrackingStatus(): Promise<BoardTrackingStatus> {
  const response = await fetch('/api/tracking/status', { cache: 'no-store' });
  if (!response.ok) throw new Error(response.statusText);
  return response.json() as Promise<BoardTrackingStatus>;
}

export async function startBoardTracking(source: TrackingSourceMode, uploadId?: string): Promise<void> {
  const response = await fetch('/api/tracking/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source, upload_id: uploadId ?? null }),
  });
  const data = await response.json() as { ok: boolean; message?: string };
  if (!data.ok) throw new Error(data.message || response.statusText);
}

export async function stopBoardTracking(): Promise<void> {
  const response = await fetch('/api/tracking/stop', { method: 'POST' });
  const data = await response.json() as { ok: boolean; message?: string };
  if (!data.ok) throw new Error(data.message || response.statusText);
}

export async function uploadTrackingVideos(left: File, right: File): Promise<UploadResult> {
  const form = new FormData();
  form.append('left', left);
  form.append('right', right);
  const response = await fetch('/api/tracking/upload', {
    method: 'POST',
    body: form,
  });
  const data = await response.json() as UploadResult;
  if (!data.ok) throw new Error(data.message || response.statusText);
  return data;
}

export function frameImageUrl(side: 'left' | 'right', status: BoardTrackingStatus | null): string | undefined {
  if (!status?.active && !status?.frame_id) return undefined;
  const stamp = status.updated_at ?? Date.now();
  return `/api/tracking/frame/${side}?t=${encodeURIComponent(String(stamp))}`;
}

export function statusToTelemetry(status: BoardTrackingStatus | null, mode: TrackingSourceMode): TelemetryData | null {
  if (!status) return null;
  const targetPoint = status.target?.camera_position_m ?? status.prediction?.future_position_m ?? null;
  const elapsed = status.frame_id !== null && status.fps > 0 ? status.frame_id / status.fps : 0;
  return {
    elapsed,
    phase: status.active ? 'serve' : 'idle',
    autoMode: false,
    landed: !status.active,
    caughtCount: 0,
    catchAttempt: {
      status: status.active ? 'tracking' : 'idle',
      arrivedAt: null,
      ballEventAt: null,
      leadTime: status.target?.time_to_target_sec ?? null,
      distance: null,
    },
    landingTime: status.target?.time_to_target_sec ?? status.prediction?.horizon_sec ?? 0,
    timeToLanding: status.target?.time_to_target_sec ?? 0,
    ball: toPlain(status.state?.position_m ?? null),
    estimate: toPlain(status.observation?.position_m ?? null),
    predicted: toPlain(targetPoint),
    observedVelocity: toPlain(status.state?.velocity_mps ?? null),
    car: {
      position: null,
      yaw: 0,
      speed: 0,
    },
    feeds: [
      {
        id: 'wide',
        label: mode === 'upload' ? '上传视频左路' : '真实相机 1',
        fov: 0,
        visible: status.left_detections > 0,
        x: 0,
        y: 0,
        depth: 0,
        pose: { position: null, forward: null, up: null },
      },
      {
        id: 'tele',
        label: mode === 'upload' ? '上传视频右路' : '真实相机 2',
        fov: 0,
        visible: status.right_detections > 0,
        x: 0,
        y: 0,
        depth: 0,
        pose: { position: null, forward: null, up: null },
      },
    ],
  };
}

export function statusToWorldState(
  status: BoardTrackingStatus | null,
  mode: TrackingSourceMode,
  robotPose: RobotPose | null,
): TennisWorldState | null {
  if (!status) return null;
  return {
    source: mode === 'upload' ? 'uploaded-video' : 'real-camera',
    ball: {
      position: status.state?.position_m ?? null,
      observation: status.observation?.position_m ?? null,
      velocity: status.state?.velocity_mps ?? null,
      trail: status.trail_m,
      prediction: status.prediction?.future_points_m ?? [],
    },
    target: {
      position: status.target?.gazebo_position_m ?? null,
      timeToTargetSec: status.target?.time_to_target_sec ?? null,
      locked: status.target_locked,
    },
    robot: {
      pose: robotPose,
    },
    status: {
      active: status.active,
      healthy: status.healthy,
      message: status.message,
      phase: status.target_phase,
    },
  };
}

function toPlain(vector: BoardVector | null): PlainVector | null {
  if (!vector) return null;
  return {
    x: Number(vector.x.toFixed(2)),
    y: Number(vector.y.toFixed(2)),
    z: Number(vector.z.toFixed(2)),
  };
}
