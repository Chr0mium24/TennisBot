# 本机仿真 TennisWeb

这是本机电脑侧的 ROS2/Gazebo 网球接球仿真前端。它已经迁入
TennisBotCV 仓库，并作为 `@tennisbot/sim-tennisweb` workspace 运行。

## 与 packages 的关系

仿真端不再维护自己的通用坐标、ROS topic、rosbridge 封装和核心 3D 场景。
这些内容统一来自：

```text
packages/tennis-contracts   类型、坐标转换、ROS topic 常量
packages/tennis-ros         rosbridge 连接、订阅位姿、发布目标点
packages/tennis-scene       Three.js 球场、小车模型、相机挂载、场景舞台
```

仿真端只保留自己的适配层：

```text
web/tennisweb/src/
  components/scene/SimulationActors.tsx  仿真小球、轨迹和自动发球
  components/scene/TennisScene.tsx       仿真场景组合与双相机预览
  components/ui/                         本机仿真控制面板
  constants/simulation.ts                仿真参数
  utils/                                 发球物理、双相机投影、轨迹预测
```

## 启动

从仓库根目录运行：

```bash
bun install
bun run typecheck:sim-tennisweb
bun run build:sim-tennisweb
cd web/tennisweb
bun run dev
```

默认地址：

```text
http://localhost:5173/
```

## ROS/Gazebo 联动

只看浏览器仿真时不需要 ROS。需要和 Gazebo/rosbridge 联动时，仓库根目录下
已经内置 `Tennis_Robot_Chassis` Omni3 ROS workspace，`dev:all` 和
`scripts/set_ros_env.bash` 会自动检测它：

```bash
source scripts/set_ros_env.bash
ros2 launch rosbridge_server rosbridge_websocket_launch.xml
```

也可以显式设置 `OMNI3_WS=/path/to/omni3_ws` 使用外部 ROS workspace。

可复制 `.env.example` 为 `.env` 后修改：

```text
VITE_ROSBRIDGE_URL=ws://localhost:9090
VITE_ROBOT_POSE_TOPIC=/omni3_pose
VITE_TARGET_POSE_TOPIC=/omni3_api/target
```

`bun run dev:all` 是开发辅助 TUI，会同时启动 Vite、Gazebo/control stack 和
ROSBridge。

如果只要后端仿真、不打开 Gazebo GUI，可以用 headless Gazebo：

```bash
cd apps/tennisweb
bun run dev:all --headless-gazebo
```

也可以只启动 headless Gazebo/control stack：

```bash
cd apps/tennisweb
bash scripts/start-gazebo-headless.bash
```

## 共享协议

核心链路：

```text
React / Three.js
  -> @tennisbot/tennis-ros
  -> rosbridge_server
  -> /omni3_api/target
```

反馈链路：

```text
Gazebo /model_states
  -> /omni3_pose
  -> rosbridge_server
  -> @tennisbot/tennis-ros
  -> React / Three.js
```

通信细节见 `docs/communication-bridge.md`。
