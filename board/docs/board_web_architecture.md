# 板端 Web 架构

本文记录 `board/` 的当前架构、页面入口、运行时数据流和后续扩展约定。板端服务面向 RK3576 部署，优先保持依赖少、启动快、现场可诊断。

全仓库的浏览器页面清单，包括本机标注和复核工具，见 [../../docs/frontend_pages.md](../../docs/frontend_pages.md)。

## 总体结构

板端 Web 是一个 FastAPI 应用，负责两类事情：

- 托管静态前端页面和构建产物。
- 提供相机预览、录制、标定、实时跟踪、上传视频跟踪、文件下载等 HTTP API。

核心目录：

```text
board/
  backend/
    app.py                FastAPI 应用、页面路由和 API 路由
    config.py             板端相机、GStreamer、标定、跟踪配置
    models.py             API 请求和响应模型
    pipeline.py           预览、录制、标定相关进程和 MJPEG 流
    live_tracking.py      双目跟踪线程、YOLO 检测、三角化、落点预测
    run_server.py         RK3576 服务启动入口
  static/                 板端直接托管的前端构建产物
  frontend/
    public/               轻量页面的 HTML/CSS 源码
    src/                  轻量页面的 TypeScript 源码
    tennisweb/            React + Vite + Three.js 真实接球前端
  scripts/                板端服务、打包、采集和硬件配置脚本
  hardware/               RK3576/相机辅助文件和内核补丁
  deploy/systemd/         systemd 开机自启 unit
  docs/                   板端文档
```

## 页面入口

| 路径 | 页面 | 技术形态 | 主要职责 |
| --- | --- | --- | --- |
| `/` | 板端总览 | HTML + `dashboard.ts` 构建产物 | 查看当前模式、相机状态，并进入各工作页面 |
| `/record` | 录制模式 | HTML + 内联 JS | 双路预览、开始/停止录制、快照、录制文件管理 |
| `/calibration` | 标定模式 | HTML + 内联 JS | Charuco 预览、稳定状态检测、保存双目标定图 |
| `/live` | 实时跟踪 | HTML + `live.ts` 构建产物 | 启停跟踪、显示 2D/3D 轨迹状态和左右相机叠加帧 |
| `/tennisweb` | 真实接球 | React + Vite + Three.js | 3D 场景、上传/真实相机跟踪、预测落点发布到 ROS |
| `/services` | 服务管理 | HTML + `services.ts` 构建产物 | 查询白名单 systemd 服务、执行启停/重启、查看日志 |

`/static` 由 FastAPI 直接挂载。轻量页面的 HTML/CSS 源码位于 `board/frontend/public/`，构建时复制到 `board/static/`。`tennisweb` 的 Vite `base` 是 `/static/tennisweb/`，生产构建输出到 `board/static/tennisweb/`。

## 后端运行时边界

### `ProcessManager`

`board/backend/pipeline.py` 中的 `ProcessManager` 管板端工作模式和相机相关子进程：

- `idle`：空闲。
- `preview`：低带宽 MJPEG 预览。
- `record`：双路 H264 录制。
- `calibration`：Charuco 标定预览和稳定状态分析。
- `tracking`：实时跟踪占用相机输入。

它负责构建 GStreamer 命令、启动/停止子进程、输出 MJPEG 分片、捕获快照、保存标定图，并保证录制、标定、跟踪这些互斥模式不会同时占用同一路相机资源。

### `LiveTrackingManager`

`board/backend/live_tracking.py` 中的 `LiveTrackingManager` 用后台线程执行双目跟踪：

1. 从真实相机或上传的左右视频读取帧。
2. 加载双目标定文件并进行去畸变/极线校正。
3. 使用 YOLO 检测左右图中的网球。
4. 匹配左右检测框并三角化到左相机 rectified 坐标系。
5. 使用 3D 状态估计器平滑位置和速度。
6. 根据配置的重力向量预测未来轨迹和首次落地目标。
7. 更新 `TrackingStatusResponse`，并缓存左右叠加 JPEG 帧。

跟踪线程通过 `/api/tracking/status` 暴露结构化状态，通过 `/api/tracking/frame/{left|right}` 暴露最新 JPEG 帧。

## API 分组

当前 API 仍集中在 `board/backend/app.py`，但职责可以按下面分组理解：

- 状态：`GET /api/status`
- 跟踪：`POST /api/tracking/start`、`POST /api/tracking/stop`、`GET /api/tracking/status`、`POST /api/tracking/upload`、`GET /api/tracking/frame/{side}`
- 预览：`POST /api/preview/start`、`POST /api/preview/stop`、`GET /api/preview/{cam}/stream`
- 录制：`POST /api/record/start`、`POST /api/record/stop`
- 标定：`POST /api/calibration/start`、`POST /api/calibration/stop`、`GET /api/calibration/status`、`GET /api/calibration/{cam}/stream`、`POST /api/calibration/save`
- 文件：`GET /api/recordings`、`GET /api/download/{filename}`、`GET /api/convert/{filename}`、`GET /api/play/{filename}`、`GET|POST /api/download_zip`、`POST /api/delete`
- 服务：`GET /api/services/status`、`POST /api/services/start|stop|restart`、`GET /api/services/logs`

后续如果 API 继续增长，应优先把这些分组拆成 FastAPI routers，而不是继续扩大 `app.py`。

## 前端数据流

### 总览页

`board/frontend/src/dashboard.ts` 轮询 `/api/status`，更新当前模式、录制会话、相机运行状态、磁盘、温度、负载和网络地址；同时轮询 `/api/services/status` 展示服务摘要。它只做导航和状态聚合，不直接启停硬件流程。

### 服务管理页

`board/frontend/src/services.ts` 调用白名单服务 API。后端只接受固定 `service_id`，每个服务对应显式 systemd unit；前端不能传入任意 shell 命令。日志也只允许读取白名单 unit，并限制行数。

### 录制页

录制页直接调用录制、预览、快照、文件管理 API。预览画面由 `<img>` 指向 MJPEG 流接口，文件预览通过 `/api/play/{filename}` 让后端用 ffmpeg 转成可播放 MP4 流。

### 标定页

标定页启动标定模式后，左右 `<img>` 分别连接标定 MJPEG 流。后端在每帧上进行 Charuco 检测并叠加可视化结果，页面每秒轮询标定状态，达到稳定条件后允许保存双图。

### 实时跟踪页

`board/frontend/src/live.ts` 轮询 `/api/tracking/status`，用 canvas 绘制俯视和侧视轨迹，同时定时刷新左右相机叠加 JPEG。它是板端调试和监控界面。

### 真实接球页

`board/frontend/tennisweb` 是独立的 React/Vite 应用。它轮询 `/api/tracking/status`，将板端响应转换为 `TennisWorldState`，再交给共享 `packages/tennis-scene` 渲染 3D 场景。ROS 通信通过共享 `packages/tennis-ros` 连接 rosbridge：

- 订阅 `/omni3_pose`，回退 `/robot_pose`，更新小车模型位置。
- 发布 `/omni3_api/target`，把后端预测的 Gazebo 平面目标发给小车。

## 构建和部署

前端构建入口：

```sh
cd board/frontend
bun run build
```

该命令会：

- 复制 `board/frontend/public/` 到 `board/static/`
- 构建 `dashboard.ts` 到 `board/static/dashboard.js`
- 构建 `live.ts` 到 `board/static/live.js`
- 构建 `services.ts` 到 `board/static/services.js`
- 构建 `tennisweb` 到 `board/static/tennisweb/`

板端打包入口：

```sh
sh board/scripts/package_board_web.sh
```

打包脚本会先尝试运行前端构建，再复制板端后端服务、`tennisbotcv` 模块、静态资源、默认 YOLO 模型和默认标定文件到 `dist/board_web_rk3576/`。

systemd 开机自启 unit 位于：

```sh
board/deploy/systemd/tennisbot-board.service
```

打包后可复制到 `/etc/systemd/system/` 并执行：

```sh
systemctl daemon-reload
systemctl enable --now tennisbot-board.service
```

本地开发运行：

```sh
TENNISBOT_RECORDING_DIR=/tmp/tennisbot_recordings \
TENNISBOT_CALIBRATION_DIR=/tmp/tennisbot_calibration \
uv run uvicorn board.backend.app:app --host 127.0.0.1 --port 8000
```

## 扩展约定

- 新增板端轻量页面时，HTML/CSS 源码放在 `board/frontend/public/`，动态逻辑放在 `board/frontend/src/*.ts`，再用 bun 构建到 `board/static/`。
- 复杂交互、3D 场景或长期维护的应用继续放在 `board/frontend/tennisweb` 这类独立 Vite 应用中。
- 新增 API 响应结构时先写入 `board/backend/models.py`，让前后端字段保持显式。
- 新增相机占用流程时必须经过 `ProcessManager` 的模式切换，避免预览、录制、标定、跟踪同时抢设备。
- 后续整理重点是把 `app.py` 按 API 分组拆 router，把 `ProcessManager` 中的录制、预览、标定服务继续拆小。
