# 前端页面清单

本文列出当前仓库里所有需要用浏览器打开的页面，并区分板端页面、本机工具页、源码入口和生成报告。这样讨论前端架构时，不会把板端部署页面和本机数据工具混在一起。

## 板端 Web 页面

这些页面由 `src/boardweb/app.py` 的 FastAPI 服务托管，运行在板端，也可以在本机用 uvicorn 启动调试。

| 路径 | 页面 | 文件 | 说明 |
| --- | --- | --- | --- |
| `/` | 板端总览 | `src/boardweb/static/index.html` | 当前模式、相机状态、各功能入口 |
| `/record` | 录制模式 | `src/boardweb/static/record.html` | 预览、录制、快照、录制文件管理 |
| `/calibration` | 标定模式 | `src/boardweb/static/calibration.html` | Charuco 预览、稳定检测、保存双图 |
| `/live` | 实时跟踪 | `src/boardweb/static/live.html` + `src/boardweb/static/live.js` | 跟踪启停、轨迹 canvas、左右叠加帧 |
| `/tennisweb` | 真实接球 | `src/boardweb/static/tennisweb/index.html` | React/Three 真实接球场景，发布 ROS 目标 |

启动方式：

```sh
TENNISBOT_RECORDING_DIR=/tmp/tennisbot_recordings \
TENNISBOT_CALIBRATION_DIR=/tmp/tennisbot_calibration \
PYTHONPATH=src uv run uvicorn boardweb.app:app --host 127.0.0.1 --port 8000
```

## 板端前端源码入口

这些不是额外产品页面，而是板端页面的源码或构建入口。

| 入口 | 产物 | 说明 |
| --- | --- | --- |
| `src/boardweb/frontend/src/dashboard.ts` | `src/boardweb/static/dashboard.js` | `/` 总览页脚本 |
| `src/boardweb/frontend/src/live.ts` | `src/boardweb/static/live.js` | `/live` 实时跟踪页脚本 |
| `src/boardweb/frontend/tennisweb/index.html` | `src/boardweb/static/tennisweb/index.html` | `/tennisweb` 的 Vite 开发入口 |

构建方式：

```sh
cd src/boardweb/frontend
bun run build
```

`tennisweb` 在开发时也可以单独跑：

```sh
cd src/boardweb/frontend/tennisweb
bun run dev
```

这时它是 `/tennisweb` 同一个真实接球应用的开发服务器形态，不算第六个板端功能页。

## 本机工具页

这些页面主要给数据处理、标注、标定复核或离线分析使用，不属于板端运行界面。

| 页面 | 入口 | 默认访问方式 | 说明 |
| --- | --- | --- | --- |
| YOLO 标注器 | `yolo/annotator/index.html` | `uv run python yolo/scripts/serve_annotator.py` 后打开 `http://127.0.0.1:8765` | 读取 `yolo/dataset/images`，写入 `yolo/dataset/labels` 和 `excluded_images.txt` |
| YOLO 标注器静态备用模式 | `yolo/annotator/index.html` | 直接用 Chrome/Edge 打开 HTML | 使用浏览器 File System Access API 手动选择 images/labels 目录 |
| Charuco 帧对复核 | `scripts/calibration/review_charuco_pairs.py` 内置 HTML | `uv run python scripts/calibration/review_charuco_pairs.py --pairs-dir ...` 后打开脚本打印的 URL | 人工接受/拒绝左右标定帧对 |
| 轨迹 HTML 报告 | `scripts/eval/generate_trajectory_html.py` 生成 | 运行脚本后打开输出的 `trajectory_3d_interactive.html` | 离线查看 YOLO 标签三角化和弹道拟合结果 |

注意：YOLO 标注器和 Charuco 帧对复核默认端口都是 `8765`，不能同时占用同一个端口；需要同时运行时给其中一个传 `--port`。

## 本机独立 TennisWeb

当前机器上还有独立 TennisWeb 项目：

| 路径 | 默认访问方式 | 说明 |
| --- | --- | --- |
| `TennisWeb/` | `cd TennisWeb && bun run dev`，默认 `http://localhost:5173/` | 本仓库工作区内的本地 checkout，已被 `.gitignore` 排除，不随 TennisBotCV 提交 |
| `/home/cr/Codes/TennisWeb/` | `cd /home/cr/Codes/TennisWeb && bun run dev`，默认 `http://localhost:5173/` | 仓库外的独立项目路径 |

这个独立 TennisWeb 是完整的 React/Three/Vite 可视化与 ROS2/Gazebo 联动前端，保留浏览器侧自动/手动发球和仿真联动流程。板端 `/tennisweb` 是从它拆出来并集成进 `boardweb` 的真实场景版本，去掉了浏览器侧发球模拟，改为调用板端 `/api/tracking/*` 和上传双目视频。

## 数量总结

按“用户可见功能页面”计数：

- 板端 Web：5 个页面，分别是 `/`、`/record`、`/calibration`、`/live`、`/tennisweb`。
- 本机工具：3 类页面，分别是 YOLO 标注器、Charuco 帧对复核、轨迹 HTML 报告。
- 本机独立 TennisWeb：1 个独立应用，有仓库内忽略目录 `TennisWeb/` 和仓库外 `/home/cr/Codes/TennisWeb/` 两个本机路径。

按“仓库里的 HTML 文件”计数：

- `src/boardweb/static/index.html`
- `src/boardweb/static/record.html`
- `src/boardweb/static/calibration.html`
- `src/boardweb/static/live.html`
- `src/boardweb/static/tennisweb/index.html`
- `src/boardweb/frontend/tennisweb/index.html`
- `yolo/annotator/index.html`

其中 `src/boardweb/frontend/tennisweb/index.html` 是 Vite 源码入口，`src/boardweb/static/tennisweb/index.html` 是它的构建产物；它们对应同一个真实接球页面。

不计入受 git 跟踪 HTML 文件的本机路径：

- `TennisWeb/index.html`
- `TennisWeb/dist/index.html`
- `/home/cr/Codes/TennisWeb/index.html`
- `/home/cr/Codes/TennisWeb/dist/index.html`
