# TennisWeb

> [!NOTE]
> This repository is archived and no longer maintained. Its final snapshot is
> preserved in the public [TennisBot archive](https://github.com/Chr0mium24/TennisBot),
> together with an April–August 2026 project history.

网球接球机器人可视化与 ROS2/Gazebo 联动前端。项目用 React、Three.js 和 Vite 构建三维球场、小球轨迹、双摄像头预览和小车接球状态，并通过 rosbridge 与 ROS2 后端交换目标点和位姿反馈。

## 功能概览

- 三维网球场、小球轨迹和 Omni3 小车模型展示
- 双摄像头追踪预览和预测落点可视化
- 自动发球与手动发球控制
- 本次接球结果显示：是否接到、提前到达时间
- 前端通过 rosbridge 发布 `/omni3_api/target`
- ROS2/Gazebo 通过 `/omni3_pose` 向前端反馈小车位姿
- `bun run dev:all` 一键启动 Web、Gazebo/control stack、ROSBridge，并在 TUI 中切换日志

## 环境要求

前端：

- Bun 1.3 或更高版本

ROS/Gazebo 联动：

- Ubuntu + ROS2 Humble
- Gazebo Classic
- `rosbridge_server`
- 本仓库子模块 `Tennis_Robot_Chassis`

首次克隆建议带子模块：

```bash
git clone --recurse-submodules <repo-url>
cd TennisWeb
```

已有仓库补齐子模块：

```bash
git submodule update --init --recursive
```

## 安装依赖

```bash
bun install
```

## 只运行前端

适合只看浏览器里的 Three.js 仿真，不连接 ROS。

```bash
bun run dev
```

默认地址：

```text
http://localhost:5173/
```

## 一键运行完整联动

```bash
bun run dev:all
```

这个命令会启动一个 TUI，同时管理三个进程：

```text
1 Web        Vite 前端
2 Gazebo     ROS2 Gazebo 仿真和控制栈
3 ROSBridge  rosbridge WebSocket
```

TUI 快捷键：

```text
1/2/3 或 Tab/←/→  切换进程日志
↑/↓ PgUp/PgDn     滚动当前日志
r                 重启当前进程
q 或 Ctrl-C        停止全部进程并退出
```

`scripts/set_ros_env.bash` 会在 ROS 子进程启动前清理 conda/PYTHONPATH，避免 Humble 的 Python 3.10 被 conda Python 污染。

## 手动启动 ROS/Gazebo

如果不使用 TUI，也可以分终端启动。

终端 1：

```bash
source scripts/set_ros_env.bash
ros2 launch omni3_sim_bringup gazebo_sim.launch.py start_control_stack:=true
```

终端 2：

```bash
source scripts/set_ros_env.bash
ros2 launch rosbridge_server rosbridge_websocket_launch.xml
```

终端 3：

```bash
bun run dev
```

## 环境变量

可复制 `.env.example` 为 `.env` 后修改：

```bash
cp .env.example .env
```

支持的变量：

```text
VITE_ROSBRIDGE_URL=ws://localhost:9090
VITE_ROBOT_POSE_TOPIC=/omni3_pose
VITE_TARGET_POSE_TOPIC=/omni3_api/target
```

如果前端运行在另一台机器上，`VITE_ROSBRIDGE_URL` 需要指向运行 rosbridge 的主机地址。

## 发球与接球逻辑

- 发球来源固定在远端底线
- 发球初速度是水平速度，垂直初速度固定为 0
- `发球高度` 决定小球自由下落时间
- 自动发球会随机生成场地内、网后半场的合法落点，再反推水平速度和方向
- 前端根据摄像头观测估算小球位置，预测落点，并向 ROS2 发布目标点
- 追踪面板会显示本次是否接到，以及小车提前到达预测落点的时间

## 常用命令

```bash
bun run dev        # 启动前端开发服务器
bun run dev:all    # 启动三进程 TUI
bun run typecheck  # TypeScript 类型检查
bun run build      # 生产构建
bun run preview    # 预览生产构建
```

## 项目结构

```text
src/
  components/scene/      Three.js 场景、小车、球场和仿真对象
  components/ui/         控制面板、追踪读数、摄像头预览
  constants/             球场和仿真常量
  utils/                 物理、追踪、坐标转换、ROS bridge
public/models/           Omni3 GLB 模型
scripts/                 一键 TUI、ROS 环境脚本、模型转换脚本
docs/                    设计和通信文档
Tennis_Robot_Chassis/    ROS2/Gazebo 子模块
```

## 通信协议

前后端通信细节见：

```text
docs/communication-bridge.md
```

核心链路：

```text
React / Three.js
  -> roslib WebSocket
  -> rosbridge_server
  -> /omni3_api/target
  -> omni3_api / omni3_control
  -> Gazebo / 小车控制
```

反馈链路：

```text
Gazebo /model_states
  -> omni3_hub
  -> /omni3_pose
  -> rosbridge_server
  -> React / Three.js
```

## 排错

如果 `rclpy` 报 Python 版本不匹配，先退出 conda 环境，或使用项目脚本：

```bash
source scripts/set_ros_env.bash
```

如果浏览器无法连接 ROS：

- 确认 rosbridge 正在监听 `9090`
- 确认 `.env` 中 `VITE_ROSBRIDGE_URL` 地址正确
- 确认浏览器访问的主机能连到 rosbridge 主机

如果 Gazebo 里模型路径警告很多，确认子模块已构建并 source 了正确 workspace：

```bash
cd Tennis_Robot_Chassis
source /opt/ros/humble/setup.bash
colcon build --symlink-install
```
