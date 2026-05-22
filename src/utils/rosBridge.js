import * as ROSLIB from 'roslib';

const BRIDGE_URL = 'ws://localhost:9090';
const RECONNECT_MS = 1000;

let ros = null;
let _url = BRIDGE_URL;
const _subs = [];

export function connect(url = BRIDGE_URL) {
  _url = url;

  if (!ros) {
    ros = new ROSLIB.Ros({ url });

    ros.on('connection', () => {
      console.log('[rosBridge] connected');
      _subs.forEach((s) => {
        s.topic.unsubscribe();
        s.topic.subscribe(s.cb);
      });
    });

    ros.on('error', (err) => {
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

export function subscribe(name, type, cb) {
  const r = connect();
  const topic = new ROSLIB.Topic({
    ros: r,
    name,
    messageType: type,
    throttle_rate: 50,
  });
  topic.subscribe(cb);
  _subs.push({ topic, cb });
  return topic;
}

export function publish(name, type, msg) {
  const r = connect();
  new ROSLIB.Topic({
    ros: r,
    name,
    messageType: type,
  }).publish(msg);
}

export function disconnect() {
  _subs.forEach((s) => s.topic.unsubscribe());
  _subs.length = 0;
  if (ros) {
    ros.close();
    ros = null;
  }
}

export function subscribeRobotPose(cb) {
  return subscribe('/robot_pose', 'geometry_msgs/PoseStamped', (msg) => {
    cb({
      x: msg.pose.position.x,
      y: msg.pose.position.y,
      z: msg.pose.position.z,
      yaw: yawFromQuat(msg.pose.orientation),
    });
  });
}

export function publishTargetPose(gazebo, t) {
  publish('/target_pose', 'geometry_msgs/PoseStamped', {
    header: { frame_id: 'world' },
    pose: {
      position: { x: gazebo.x, y: gazebo.y, z: t },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
  });
}

function yawFromQuat(q = {}) {
  const siny = 2.0 * ((q.w || 1) * (q.z || 0) + (q.x || 0) * (q.y || 0));
  const cosy = 1.0 - 2.0 * ((q.y || 0) * (q.y || 0) + (q.z || 0) * (q.z || 0));
  return Math.atan2(siny, cosy);
}
