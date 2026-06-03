# 前端页面清单

本文列出当前仓库里所有需要用浏览器打开的页面，并区分板端页面、本机工具页、源码入口和生成报告。这样讨论前端架构时，不会把板端部署页面和本机数据工具混在一起。

## 板端 Web 页面

这些页面由 `board/backend/app.py` 的 FastAPI 服务托管，运行在板端，也可以在本机用 uvicorn 启动调试。

| 路径 | 页面 | 服务文件 | 源码入口 | 说明 |
| --- | --- | --- | --- | --- |
| `/` | 板端总览 | `board/static/index.html` | `board/frontend/public/index.html` + `board/frontend/src/dashboard.ts` | 当前模式、相机状态、各功能入口 |
| `/record` | 录制模式 | `board/static/record.html` | `board/frontend/public/record.html` | 预览、录制、快照、录制文件管理 |
| `/calibration` | 标定模式 | `board/static/calibration.html` | `board/frontend/public/calibration.html` | Charuco 预览、稳定检测、保存双图 |
| `/live` | 实时跟踪 | `board/static/live.html` + `board/static/live.js` | `board/frontend/public/live.html` + `board/frontend/src/live.ts` | 跟踪启停、轨迹 canvas、左右叠加帧 |
| `/tennisweb` | 真实接球 | `board/static/tennisweb/index.html` | `board/frontend/tennisweb/index.html` | React/Three 真实接球场景，发布 ROS 目标 |
| `/services` | 服务管理 | `board/static/services.html` + `board/static/services.js` | `board/frontend/public/services.html` + `board/frontend/src/services.ts` | 白名单 systemd 状态、启停/重启和日志 |

启动方式：

```sh
TENNISBOT_RECORDING_DIR=/tmp/tennisbot_recordings \
TENNISBOT_CALIBRATION_DIR=/tmp/tennisbot_calibration \
uv run uvicorn board.backend.app:app --host 127.0.0.1 --port 8000
```

## 板端前端源码入口

这些不是额外产品页面，而是板端页面的源码或构建入口。

| 入口 | 产物 | 说明 |
| --- | --- | --- |
| `board/frontend/public/*.html` | `board/static/*.html` | 板端轻量页面的 HTML 源码 |
| `board/frontend/public/board.css` | `board/static/board.css` | 板端轻量页面共享样式 |
| `board/frontend/src/dashboard.ts` | `board/static/dashboard.js` | `/` 总览页脚本 |
| `board/frontend/src/live.ts` | `board/static/live.js` | `/live` 实时跟踪页脚本 |
| `board/frontend/src/services.ts` | `board/static/services.js` | `/services` 服务管理页脚本 |
| `board/frontend/tennisweb/index.html` | `board/static/tennisweb/index.html` | `/tennisweb` 的 Vite 开发入口 |

构建方式：

```sh
cd board/frontend
bun run build
```

`tennisweb` 在开发时也可以单独跑：

```sh
cd board/frontend/tennisweb
bun run dev
```

这时它是 `/tennisweb` 同一个真实接球应用的开发服务器形态，不算第六个板端功能页。

## 本机工具页

这些页面主要给数据处理、标注、标定复核或离线分析使用，不属于板端运行界面。

本机统一入口是：

```sh
bun run dev:web
```

默认访问 `http://127.0.0.1:5174/`，页面源码在 `web/app/`。该入口不是静态文档页，会同时启动 `http://127.0.0.1:5175/` 本机 API，用于启动、停止、重启和监视下列服务。

| 页面 | 入口 | 默认访问方式 | 说明 |
| --- | --- | --- | --- |
| YOLO 标注器 | `web/yolo-annotator/index.html` | `uv run python yolo/scripts/serve_annotator.py` 后打开 `http://127.0.0.1:8765` | 读取 `yolo/dataset/images`，写入 `yolo/dataset/labels` 和 `excluded_images.txt` |
| YOLO 标注器静态备用模式 | `web/yolo-annotator/index.html` | 直接用 Chrome/Edge 打开 HTML | 使用浏览器 File System Access API 手动选择 images/labels 目录 |
| Charuco 帧对复核 | `scripts/calibration/review_charuco_pairs.py` 内置 HTML | `uv run python scripts/calibration/review_charuco_pairs.py --pairs-dir ...` 后打开脚本打印的 URL | 人工接受/拒绝左右标定帧对 |
| 轨迹报告 | `web/app/src/trajectory.ts` + `scripts/eval/run_stereo_video_trajectory_report.py` | 打开 `http://127.0.0.1:5174/trajectory-viewer` | 从后端选择本机 cam1/cam2 视频，运行 YOLO、三角化、`g=9.81` 拟合和反弹点预测 |
| 轨迹 HTML 报告旧入口 | `scripts/eval/generate_trajectory_html.py` 生成 | 运行脚本后打开输出的 `trajectory_3d_interactive.html` | 离线查看已经生成的 CSV 轨迹结果 |

工作台默认端口：

- 仿真 TennisWeb：`http://127.0.0.1:5173/`
- YOLO 标注器：`http://127.0.0.1:8765/`
- Charuco 标定复核：`http://127.0.0.1:8766/`

注意：YOLO 标注器和 Charuco 帧对复核默认端口都是 `8765`，不能同时占用同一个端口；需要同时运行时给其中一个传 `--port`。

## 本机仿真 TennisWeb

本机仿真 TennisWeb 已迁入当前仓库：

| 路径 | 默认访问方式 | 说明 |
| --- | --- | --- |
| `web/tennisweb/` | `cd web/tennisweb && bun run dev`，默认 `http://localhost:5173/` | 本机 ROS/Gazebo 仿真前端 |

根目录 `TennisWeb/` 已删除；`.gitignore` 仍保留该路径，防止以后临时 checkout 被误提交。旧的仓库外 `/home/cr/Codes/TennisWeb/` 可作为历史来源参考，但当前正式源码在 `web/tennisweb/`。

这个 TennisWeb 是完整的 React/Three/Vite 可视化与 ROS2/Gazebo 联动前端，保留浏览器侧自动/手动发球和仿真联动流程。板端 `/tennisweb` 是真实相机版本，去掉了浏览器侧发球模拟，改为调用板端 `/api/tracking/*` 和上传双目视频。两边通过 `packages/tennis-contracts`、`packages/tennis-ros`、`packages/tennis-scene` 共享协议、坐标、ROS topic、rosbridge 封装、球场和小车 3D 场景。

## 数量总结

按“用户可见功能页面”计数：

- 板端 Web：6 个页面，分别是 `/`、`/record`、`/calibration`、`/live`、`/tennisweb`、`/services`。
- 本机工具：3 类页面，分别是 YOLO 标注器、Charuco 帧对复核、轨迹报告。
- 本机工作台：1 个仓库内 Bun/Vite 应用，路径是 `web/app/`。
- 本机仿真 TennisWeb：1 个仓库内 Bun/Vite 应用，路径是 `web/tennisweb/`。

按“仓库里的 HTML 文件”计数：

- `board/frontend/public/index.html`
- `board/frontend/public/record.html`
- `board/frontend/public/calibration.html`
- `board/frontend/public/live.html`
- `board/frontend/public/services.html`
- `board/static/index.html`
- `board/static/record.html`
- `board/static/calibration.html`
- `board/static/live.html`
- `board/static/services.html`
- `board/static/tennisweb/index.html`
- `board/frontend/tennisweb/index.html`
- `web/app/index.html`
- `web/yolo-annotator/index.html`
- `web/tennisweb/index.html`

其中 `board/frontend/tennisweb/index.html` 是 Vite 源码入口，`board/static/tennisweb/index.html` 是它的构建产物；它们对应同一个真实接球页面。

不计入受 git 跟踪 HTML 文件的本机路径：旧的 `/home/cr/Codes/TennisWeb/` 外部 checkout。
