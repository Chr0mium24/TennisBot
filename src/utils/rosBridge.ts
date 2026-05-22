import { Ros, Topic } from 'roslib';
import type { GazeboPose } from '../types.js';

const BRIDGE_URL = 'ws://localhost:9090';
const RECONNECT_MS = 1000;

let ros: Ros | null = null;
let _url = BRIDGE_URL;

interface SubEntry {
  topic: Topic;
  cb: (msg: unknown) => void;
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

export function subscribe(name: string, type: string, cb: (msg: unknown) => void): Topic {
  const r = connect();
  const topic = new Topic({
    ros: r,
    name,
    messageType: type,
    throttle_rate: 50,
  });
  topic.subscribe(cb as (msg: unknown) => void);
  _subs.push({ topic, cb });
  return topic;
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

export function subscribeRobotPose(cb: (pose: GazeboPose) => void): Topic {
  return subscribe('/robot_pose', 'geometry_msgs/PoseStamped', (msg: unknown) => {
    const m = msg as { pose: { position: { x: number; y: number; z: number }; orientation: { w?: number; x?: number; y?: number; z?: number } } };
    cb({
      x: m.pose.position.x,
      y: m.pose.position.y,
      z: m.pose.position.z,
      yaw: yawFromQuat(m.pose.orientation),
    });
  });
}

export function publishTargetPose(gazebo: { x: number; y: number }, t: number): void {
  publish('/target_pose', 'geometry_msgs/PoseStamped', {
    header: { frame_id: 'world' },
    pose: {
      position: { x: gazebo.x, y: gazebo.y, z: t },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
  });
}

function yawFromQuat(q: { w?: number; x?: number; y?: number; z?: number } = {}): number {
  const siny = 2.0 * ((q.w || 1) * (q.z || 0) + (q.x || 0) * (q.y || 0));
  const cosy = 1.0 - 2.0 * ((q.y || 0) * (q.y || 0) + (q.z || 0) * (q.z || 0));
  return Math.atan2(siny, cosy);
}
