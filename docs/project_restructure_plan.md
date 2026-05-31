# 项目重构规划

本文记录 TennisBotCV 后续整理目录和同步真实/仿真前端的重构方案。目标不是一次性大搬家，而是把项目边界、共享协议和迁移顺序先定清楚。

## 背景

当前仓库里有三类东西混在一起：

- 板端完整应用：FastAPI 后端、相机管线、板端静态页面、板端 React/Three 真实接球页、RK3576 部署脚本、硬件配置脚本。
- 本机 Web 应用和工具：仓库内 TennisWeb 仿真前端、YOLO 标注器、Charuco 帧对复核、轨迹 HTML 报告。
- 共享算法库和训练/评估脚本：`tennisbotcv` 双目、检测、状态估计、轨迹预测等核心逻辑，以及 YOLO 数据集脚本。

最容易失控的点是：板端 `/tennisweb` 和本机仿真 TennisWeb 都有 3D 网球场景、小车模型、轨迹、ROS/Gazebo 通信，但一个面对真实相机/上传视频，一个面对浏览器仿真/Gazebo。如果继续复制组件和协议，两边会慢慢漂移。

## 重构目标

1. 按项目边界组织目录，而不是按“前端/后端”一刀切。
2. 保留 `board` 作为板端完整项目，包含后端、前端、部署、硬件脚本和板端文档。
3. 保留 `web` 作为本机 Web 和浏览器工具集合。
4. 抽出共享 TS 包，让真实和仿真共用 3D 场景、坐标转换、ROS topic、消息协议和类型。
5. 抽出或保留 Python 核心算法包，让板端服务、评估脚本、训练工具继续共享同一套算法实现。
6. 迁移过程中保持板端打包和现有命令可用。

## 目标目录

建议目标结构：

```text
board/
  backend/
    app.py
    config.py
    models.py
    pipeline.py
    live_tracking.py
    services.py
    run_server.py

  frontend/
    routes/
      overview/
      record/
      calibration/
      live/
      tennisweb/
    shared/
    package.json
    tsconfig.json

  static/
    index.html
    record.html
    calibration.html
    live.html
    services.html
    dashboard.js
    live.js
    services.js
    tennisweb/

  scripts/
    board_web_svc.sh
    package_board_web.sh
    configure_rk3576_imx415_1080p60.sh
    enable_dual_uvc.sh
    record_board_stereo.sh

  hardware/
    driver/
    patches/rk3576/

  deploy/
    systemd/
      tennisbot-board.service

  docs/
    board_web_architecture.md
    rk3576_imx415_high_fps_kernel_notes.md

web/
  app/
  tennisweb/
  yolo-annotator/
  calibration-review/
  trajectory-viewer/

packages/
  tennisbotcv/             # Python 核心算法库
  tennis-contracts/        # TS 共享类型、协议、坐标系
  tennis-scene/            # TS/React/Three 共享 3D 场景组件
  tennis-ros/              # TS rosbridge 封装

scripts/
  data/
  eval/
  calibration/

docs/
  frontend_pages.md
  project_restructure_plan.md
```

当前 `refactor/project-structure` 分支已经完成主干迁移：板端项目进入 `board/`，本机浏览器入口进入 `web/`，Python 核心包进入 `packages/tennisbotcv/`，真实接球页开始引用共享 TS 包。`src/boardweb` 仅保留薄兼容入口，方便旧的 `boardweb.*` 导入在过渡期继续工作。

## 项目边界

### `board`

`board` 是板端完整项目，不只是前端加后端。它应包含：

- FastAPI 后端和 API 模型。
- GStreamer 相机预览、录制、标定和跟踪管线。
- 板端页面源码和静态产物。
- RK3576 服务安装、启动、重启脚本和 systemd unit。
- RK3576/IMX415 media graph 配置和 UVC 配置脚本。
- 板端打包脚本。
- 板端硬件文档、内核补丁说明。
- 对 YOLO 模型和双目标定文件的运行时依赖说明。

### `web`

`web` 是本机 Web 项目集合，包含：

- TennisWeb：完整仿真和 ROS/Gazebo 联动前端。
- app：本机统一工作台，聚合 YOLO、标定复核、轨迹报告和仿真 TennisWeb。
- YOLO 标注器：本机数据标注工具。
- Charuco 帧对复核：本机标定图人工复核工具。
- 轨迹报告：离线生成的交互式轨迹 HTML 查看器。

### `packages`

`packages` 放跨项目共享代码：

- `tennisbotcv`：Python 双目、检测、轨迹、状态估计核心库。
- `tennis-contracts`：前端共享类型、ROS topic、坐标系和单位约定。
- `tennis-scene`：React/Three 共享球场、小车、轨迹、目标点组件。
- `tennis-ros`：rosbridge 连接、订阅和发布封装。

## 真实和仿真如何保持同步

板端真实接球页和本机 TennisWeb 不应共享整页流程，而应共享“协议 + 坐标 + 场景组件”。

### 共享内容

- 球场和小车 3D 模型。
- 小球当前点、观测点、历史轨迹、预测轨迹、目标圈渲染。
- Gazebo 到 Three.js 的坐标转换。
- ROS topic 名称和消息格式。
- `Telemetry` / `WorldState` 类型。
- 目标点发布和机器人位姿订阅封装。

### 不共享内容

- 板端相机启停、上传视频、跟踪状态轮询。
- 本机浏览器侧发球模拟。
- 本机 Gazebo/control stack 启动方式。
- 板端录制、标定、文件下载页面。

### 统一状态模型

建议在 `packages/tennis-contracts` 中定义：

```ts
export interface Vector3 {
  x: number;
  y: number;
  z: number;
}

export interface RobotPose {
  x: number;
  y: number;
  z: number;
  yaw: number;
}

export interface TennisWorldState {
  source: 'real-camera' | 'uploaded-video' | 'simulation';
  ball: {
    position: Vector3 | null;
    observation: Vector3 | null;
    velocity: Vector3 | null;
    trail: Vector3[];
    prediction: Vector3[];
  };
  target: {
    position: Vector3 | null;
    timeToTargetSec: number | null;
    locked: boolean;
  };
  robot: {
    pose: RobotPose | null;
  };
}
```

板端和本机各自写 adapter：

```text
board/frontend/routes/tennisweb/
  BoardTrackingAdapter
    /api/tracking/status -> TennisWorldState

web/tennisweb/
  SimulationAdapter
    browser serve simulator + rosbridge -> TennisWorldState
```

共享场景只接受 `TennisWorldState`：

```tsx
<TennisScene state={worldState} />
```

### 统一 ROS 协议

建议在 `packages/tennis-contracts` 中固定：

```ts
export const ROBOT_POSE_TOPIC = '/omni3_pose';
export const LEGACY_ROBOT_POSE_TOPIC = '/robot_pose';
export const TARGET_POSE_TOPIC = '/omni3_api/target';
export const TARGET_FRAME_ID = 'world';
```

当前约定：

```text
message type: geometry_msgs/PoseStamped
frame_id: world
pose.position.x: gazebo target x
pose.position.y: gazebo target y
pose.position.z: time_to_target_sec
pose.orientation: identity quaternion
```

这个约定比较特殊，因为 `position.z` 临时承载了时间。如果后续后端也可改，建议升级为更明确的自定义消息或约定 topic，例如目标点和到达时间分 topic 发布。但在升级前，真实和仿真必须共用同一封装，避免一边改了另一边没改。

### 统一坐标转换

坐标转换必须只维护一份，建议放在：

```text
packages/tennis-contracts/src/coordinates.ts
```

至少包含：

- Gazebo/world -> Three.js。
- 板端 camera target -> Gazebo/world。
- Three.js 展示坐标的单位和朝向说明。

其中“板端 camera target -> Gazebo/world”如果仍依赖环境变量配置，应在 Python 后端和 TS 文档中同步说明。

## 后端类型同步

板端后端的真实 API 类型来自 `board/backend/models.py`。前端目前仍手写 `BoardTrackingStatus` adapter，长期容易漂移。

建议路线：

1. 保留 Pydantic model 作为后端源头。
2. 导出 FastAPI OpenAPI JSON。
3. 用 `openapi-typescript` 生成前端 API 类型。
4. `board/frontend` 和共享 contract 只引用生成类型或由生成类型转换出的稳定领域类型。

这样可以避免 `TrackingStatusResponse` 增删字段后，前端类型忘记更新。

## 迁移步骤

### 第 0 阶段：冻结清单

- 保持现有运行路径不变。
- 文档列清楚板端页面、本机工具页、本机仿真 TennisWeb、共享资产。
- 所有新改动继续 commit，保证随时可回退。

### 第 1 阶段：抽共享协议

- 新建 `packages/tennis-contracts`。
- 放入 `Vector3`、`RobotPose`、`TennisWorldState`、ROS topic 常量、坐标转换函数。
- 为坐标转换加单元测试。
- `board/frontend/tennisweb` 和本机 TennisWeb 同时引用这些共享定义。

### 第 2 阶段：抽共享 ROS 封装

- 新建 `packages/tennis-ros`。
- 迁移 `publishTargetPose`、`subscribeRobotPose`、rosbridge reconnect 逻辑。
- 两边前端只通过 `tennis-ros` 访问 rosbridge。

### 第 3 阶段：抽共享 3D 场景

- 新建 `packages/tennis-scene`。
- 迁移 `TennisCourt`、`RobotCar`、轨迹线、目标点、小球 actor。
- 场景组件只接受 `TennisWorldState`。
- 板端真实页和本机 TennisWeb 分别提供 adapter。

### 第 4 阶段：整理 board 项目

- 板端 `/` 已经是管理中心，展示关键健康信息、服务摘要和页面跳转。
- 已增加 `/services` 服务管理页、白名单 systemd API 和 `tennisbot-board.service`。
- 在不改变部署行为的前提下，继续把 `board/frontend` 内部整理为 `routes/*`。
- 拆出 `record`、`calibration` 内联脚本。
- 调整 bun build，让源码继续输出到 `board/static`。
- `board/backend` 已成为正式板端后端路径；`src/boardweb` 仅保留兼容层。

### 第 5 阶段：整理 web 项目

- 把受 git 管理的本机工具逐步归到 `web/`。
- 本机统一工作台已迁入 `web/app/`，并作为 `@tennisbot/local-workbench` workspace 运行；它包含 Vite UI 和 Bun 本机服务管理 API，可以启动和监视仿真 TennisWeb、YOLO 标注器和标定复核。
- 本机仿真 TennisWeb 已直接迁入 `web/tennisweb/`，并作为 `@tennisbot/sim-tennisweb` workspace 运行。
- 迁移后必须保留原有 `bun run dev`、`bun run build` 体验。

### 第 6 阶段：打包和 CI

- `package_board_web.sh` 已包含板端静态资源、后端、核心 Python 包和 systemd unit。
- README 和板端部署文档持续跟随当前目录。
- 增加最小验证命令：
  - `uv run pytest`
  - `cd board/frontend && bun run build`
  - `bun run build:sim-tennisweb`
  - shared package typecheck/test

## 风险和约束

- 板端路径和 `/userdata/board_web` 部署脚本对现场使用很敏感，不能一次性大改。
- 根目录 `TennisWeb/` 已删除，`.gitignore` 仍保留该路径用于防误提交；本机仿真 TennisWeb 的正式源码现在是 `web/tennisweb/`。
- `position.z = time_to_target_sec` 是临时通信约定，抽共享包时必须先保留现状。
- Python Pydantic 类型和 TS 类型必须有生成或测试约束，否则仍会漂移。
- 共享场景包不要依赖板端 API，也不要依赖仿真发球逻辑，否则会把两个应用重新耦合回去。

## 后续推荐最小改动

共享包和本机仿真迁入已经完成，后续推荐继续做：

1. 用 `openapi-typescript` 从 `board/backend/models.py`/FastAPI OpenAPI 生成前端 API 类型，替换手写 `BoardTrackingStatus`。
2. 把 `board/frontend` 的 `record`、`calibration` 内联脚本拆成 TypeScript route 源码。
3. 继续把 `record`、`calibration` 页的内联脚本拆进 `board/frontend/src`，让板端页面源码更一致。

这一阶段的重点从“同步漂移”和“入口统一”转为“类型生成”和“板端页面源码整理”。
