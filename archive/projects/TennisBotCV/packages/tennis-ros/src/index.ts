import { Ros, Topic } from 'roslib';
import {
  LEGACY_ROBOT_POSE_TOPIC,
  POSE_STAMPED_MESSAGE_TYPE,
  ROBOT_POSE_TOPIC,
  TARGET_FRAME_ID,
  TARGET_POSE_TOPIC,
  yawFromQuaternion,
  type GazeboPose,
} from '@tennisbot/tennis-contracts';

type ViteImportMeta = ImportMeta & {
  env?: Record<string, string | undefined>;
};

const env = (import.meta as ViteImportMeta).env ?? {};

const DEFAULT_BRIDGE_URL =
  typeof window === 'undefined'
    ? 'ws://localhost:9090'
    : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.hostname}:9090`;
const BRIDGE_URL = env.VITE_ROSBRIDGE_URL ?? DEFAULT_BRIDGE_URL;
const ROBOT_POSE_TOPIC_NAME = env.VITE_ROBOT_POSE_TOPIC ?? ROBOT_POSE_TOPIC;
const TARGET_POSE_TOPIC_NAME = env.VITE_TARGET_POSE_TOPIC ?? TARGET_POSE_TOPIC;
const RECONNECT_MS = 1000;

let ros: Ros | null = null;
let _url = BRIDGE_URL;

interface SubEntry {
  topic: Topic;
  cb: (msg: unknown) => void;
}

export interface RosSubscription {
  unsubscribe: () => void;
}

const _subs: SubEntry[] = [];

export function connect(url: string = BRIDGE_URL): Ros {
  _url = url;

  if (!ros) {
    ros = new Ros({ url });

    ros.on('connection', () => {
      console.log('[rosBridge] connected');
      _subs.forEach((s) => {
        s.topic.unsubscribe();
        s.topic.subscribe(s.cb as (msg: unknown) => void);
      });
    });

    ros.on('error', (err: unknown) => {
      console.warn('[rosBridge] error:', err);
    });

    ros.on('close', () => {
      console.warn('[rosBridge] disconnected, reconnecting in', RECONNECT_MS, 'ms');
      setTimeout(() => {
        if (ros) ros.connect(_url);
      }, RECONNECT_MS);
    });
  }

  return ros;
}

export function subscribe(name: string, type: string, cb: (msg: unknown) => void): RosSubscription {
  const r = connect();
  const topic = new Topic({
    ros: r,
    name,
    messageType: type,
    throttle_rate: 25,
  });
  topic.subscribe(cb as (msg: unknown) => void);
  const entry = { topic, cb };
  _subs.push(entry);
  return {
    unsubscribe: () => {
      topic.unsubscribe();
      const index = _subs.indexOf(entry);
      if (index !== -1) _subs.splice(index, 1);
    },
  };
}

export function publish(name: string, type: string, msg: Record<string, unknown>): void {
  const r = connect();
  const t = new Topic({
    ros: r,
    name,
    messageType: type,
  });
  t.publish(msg);
}

export function disconnect(): void {
  _subs.forEach((s) => s.topic.unsubscribe());
  _subs.length = 0;
  if (ros) {
    ros.close();
    ros = null;
  }
}

export function subscribeRobotPose(cb: (pose: GazeboPose) => void): RosSubscription {
  const topics = unique([ROBOT_POSE_TOPIC_NAME, LEGACY_ROBOT_POSE_TOPIC]);
  let primarySeenAt = Number.NEGATIVE_INFINITY;

  const subs = topics.map((topicName, index) => {
    return subscribe(topicName, POSE_STAMPED_MESSAGE_TYPE, (msg: unknown) => {
      const pose = parsePoseStamped(msg);
      if (!pose) return;

      if (index === 0) {
        primarySeenAt = nowMs();
        cb(pose);
        return;
      }

      if (nowMs() - primarySeenAt > RECONNECT_MS) {
        cb(pose);
      }
    });
  });

  return {
    unsubscribe: () => {
      subs.forEach((sub) => sub.unsubscribe());
    },
  };
}

export function publishTargetPose(gazebo: { x: number; y: number }, t: number): void {
  publish(TARGET_POSE_TOPIC_NAME, POSE_STAMPED_MESSAGE_TYPE, {
    header: { frame_id: TARGET_FRAME_ID },
    pose: {
      position: { x: gazebo.x, y: gazebo.y, z: t },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
  });
}

function parsePoseStamped(msg: unknown): GazeboPose | null {
  const m = msg as {
    pose?: {
      position?: { x?: number; y?: number; z?: number };
      orientation?: { w?: number; x?: number; y?: number; z?: number };
    };
  };
  const x = Number(m.pose?.position?.x);
  const y = Number(m.pose?.position?.y);
  const z = Number(m.pose?.position?.z ?? 0);
  if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return null;

  return {
    x,
    y,
    z,
    yaw: yawFromQuat(m.pose?.orientation),
  };
}

function unique(values: string[]): string[] {
  return Array.from(new Set(values.filter(Boolean)));
}

function yawFromQuat(q: { w?: number; x?: number; y?: number; z?: number } = {}): number {
  return yawFromQuaternion({
    x: q.x ?? 0,
    y: q.y ?? 0,
    z: q.z ?? 0,
    w: q.w ?? 1,
  });
}

function nowMs(): number {
  return typeof performance === 'undefined' ? Date.now() : performance.now();
}
