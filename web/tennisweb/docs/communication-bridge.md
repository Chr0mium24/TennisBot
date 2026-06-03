# 前后端通信与桥接层

本文档记录 TennisWeb 前端、rosbridge、ROS2 后端桥接层之间的真实通信协议。

## 总链路

```text
React / Three.js
  -> roslib WebSocket
  -> rosbridge_server ws://localhost:9090
  -> /omni3_api/target        geometry_msgs/PoseStamped
  -> ROS2 bridge node         校验并转发
  -> /target_pose             geometry_msgs/PoseStamped
  -> omni3_control            规划 /cmd_vel
```

反馈链路：

```text
Gazebo /model_states
  -> ROS2 bridge node
  -> /omni3_pose              geometry_msgs/PoseStamped
  -> rosbridge_server
  -> React / Three.js
```

## 协议不是字符串拆数字

前端发给后端的是标准 ROS 消息 `geometry_msgs/PoseStamped`，不是字符串，也不是硬解码前三位数字。

目标 topic：

```text
/omni3_api/target
```

字段约定：

```text
pose.position.x = target_x_gazebo [m]
pose.position.y = target_y_gazebo [m]
pose.position.z = time_budget_T [s]
```

注意：这里 `position.z` 临时约定为时间预算 `T`，不是高度。

反馈 topic：

```text
/omni3_pose
```

字段约定：

```text
pose.position.x = robot_x_gazebo [m]
pose.position.y = robot_y_gazebo [m]
pose.position.z = 0
pose.orientation = yaw quaternion
```

## 坐标转换

前端 Three.js：

```text
x = 球场宽度方向
z = 球场长度方向
y = 高度
```

Gazebo：

```text
X = 球场长度方向
Y = 球场宽度方向
Z = 高度
```

所以前端预测落点发送前会转换。转换函数统一在
`packages/tennis-contracts/src/coordinates.ts`：

```ts
export function threeToGazebo({ x, z }: { x: number; z: number }): { x: number; y: number } {
  return { x: z, y: x };
}
```

例如：

```text
Three.js 落点: x=0.70, z=-4.20
Gazebo 目标:   X=-4.20, Y=0.70
```

## rosbridge WebSocket 原始包

roslib 最终会通过 rosbridge 发类似这样的 JSON：

```json
{
  "op": "publish",
  "topic": "/omni3_api/target",
  "msg": {
    "header": {
      "frame_id": "world"
    },
    "pose": {
      "position": {
        "x": -4.2,
        "y": 0.7,
        "z": 1.35
      },
      "orientation": {
        "x": 0,
        "y": 0,
        "z": 0,
        "w": 1
      }
    }
  }
}
```

含义：

```text
x=-4.2  目标 Gazebo X
y=0.7   目标 Gazebo Y
z=1.35  到达时间预算 T，单位秒
```

## 前端发送入口

当前前端发送入口在 `packages/tennis-ros/src/index.ts`：

```ts
export function publishTargetPose(gazebo: { x: number; y: number }, t: number): void {
  publish(TARGET_POSE_TOPIC_NAME, POSE_STAMPED_MESSAGE_TYPE, {
    header: { frame_id: TARGET_FRAME_ID },
    pose: {
      position: { x: gazebo.x, y: gazebo.y, z: t },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
  });
}
```

调用处在 `src/components/scene/SimulationActors.tsx`：

```ts
const gzTarget = threeToGazebo({ x: predicted.x, z: predicted.z });
publishTargetPose(gzTarget, remainingTime);
```

`remainingTime` 是球预计落地前剩余时间，后端控制器把它当作到达目标点的时间预算。

## 后端桥接层真实通信代码

桥接层是 ROS2 Python 节点，订阅 `/omni3_api/target`，校验 `T`，再转发到 `/target_pose`。

```py
#!/usr/bin/env python3

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.node import Node


class Omni3TargetBridge(Node):
    def __init__(self) -> None:
        super().__init__('omni3_target_bridge')

        self.declare_parameter('api_target_topic', '/omni3_api/target')
        self.declare_parameter('target_pose_topic', '/target_pose')

        api_target_topic = str(self.get_parameter('api_target_topic').value)
        target_pose_topic = str(self.get_parameter('target_pose_topic').value)

        self._target_pub = self.create_publisher(PoseStamped, target_pose_topic, 10)
        self.create_subscription(PoseStamped, api_target_topic, self._on_api_target, 10)

        self.get_logger().info(f'{api_target_topic} -> {target_pose_topic}')

    def _on_api_target(self, msg: PoseStamped) -> None:
        t_sec = msg.pose.position.z
        if t_sec <= 0.0:
            self.get_logger().warn('Ignored target: position.z must be T [s] > 0')
            return

        out = PoseStamped()
        out.header.stamp = self.get_clock().now().to_msg()
        out.header.frame_id = msg.header.frame_id or 'world'
        out.pose = msg.pose
        self._target_pub.publish(out)

        self.get_logger().info(
            f'Forwarded target x={msg.pose.position.x:.3f} '
            f'y={msg.pose.position.y:.3f} '
            f'T={msg.pose.position.z:.2f}s'
        )


def main(args=None) -> None:
    rclpy.init(args=args)
    node = Omni3TargetBridge()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
```

真实项目里的桥接实现是 `omni3_api/omni3_hub.py`，它还负责把 Gazebo `/model_states` 转成 `/omni3_pose`。

反馈桥接核心逻辑：

```py
import math

from gazebo_msgs.msg import ModelStates
from geometry_msgs.msg import PoseStamped


def yaw_from_quaternion(x: float, y: float, z: float, w: float) -> float:
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    return math.atan2(siny_cosp, cosy_cosp)


def quat_from_yaw(yaw: float) -> tuple[float, float, float, float]:
    half = 0.5 * yaw
    return 0.0, 0.0, math.sin(half), math.cos(half)


def publish_omni3_pose(node, pose_pub, model_states: ModelStates, model_name: str = 'omni3') -> None:
    try:
        idx = model_states.name.index(model_name)
    except ValueError:
        return

    p = model_states.pose[idx].position
    q = model_states.pose[idx].orientation
    yaw = yaw_from_quaternion(q.x, q.y, q.z, q.w)
    qx, qy, qz, qw = quat_from_yaw(yaw)

    out = PoseStamped()
    out.header.stamp = node.get_clock().now().to_msg()
    out.header.frame_id = 'world'
    out.pose.position.x = p.x
    out.pose.position.y = p.y
    out.pose.position.z = 0.0
    out.pose.orientation.x = qx
    out.pose.orientation.y = qy
    out.pose.orientation.z = qz
    out.pose.orientation.w = qw

    pose_pub.publish(out)
```

## CLI 测试

启动 rosbridge：

```bash
source scripts/set_ros_env.bash
ros2 launch rosbridge_server rosbridge_websocket_launch.xml
```

启动仿真和控制栈：

```bash
source scripts/set_ros_env.bash
ros2 launch omni3_sim_bringup gazebo_sim.launch.py start_control_stack:=true
```

直接发布目标：

```bash
ros2 topic pub --once /omni3_api/target geometry_msgs/msg/PoseStamped \
"{
  header: {frame_id: world},
  pose: {
    position: {x: -4.2, y: 0.7, z: 1.35},
    orientation: {w: 1.0}
  }
}"
```

观察桥接输出：

```bash
ros2 topic echo /target_pose
```

观察机器人反馈：

```bash
ros2 topic echo /omni3_pose --field pose
```

## 后续建议

当前协议复用了 `PoseStamped.position.z` 放时间预算，方便 rosbridge 和 ROS 工具链快速联调。长期更清晰的做法是定义自定义消息：

```text
float64 x
float64 y
float64 t
```

或者将目标点和时间预算拆成两个 topic。
