# TennisBotCV

TennisBotCV 目前聚焦一条实用路径：

```text
YOLO 网球检测 -> 双目匹配 -> 三角化 -> 3D 轨迹预测
```

DA3 相关模型和报告已经从项目中移除。采集数据、训练输出、模型权重和历史运行结果默认放在 Git 忽略目录中，避免把大文件和本地实验产物提交进仓库。

## 快速开始

项目使用 `uv` 管理 Python 环境，要求 Python 3.12 或更新版本。

```bash
uv sync
uv run pytest
```

常用检查：

```bash
uv run python -m py_compile $(rg --files -g '*.py')
uv run pytest
```

## 目录结构

```text
board/                       板端完整项目：后端、前端、静态产物、部署和硬件脚本
web/                         本机工作台、浏览器工具和仿真 TennisWeb
yolo/                        YOLO 数据集、标注、训练配置、模型权重和打包工作区
packages/
  tennisbotcv/               Python 双目、检测、三维轨迹核心包
  tennis-contracts/          TS 共享状态、坐标和 ROS topic 约定
  tennis-ros/                TS rosbridge 发布订阅封装
  tennis-scene/              TS/React/Three 共享网球场景组件
scripts/                     标定、采集、评估和流水线脚本
docs/                        工作流说明
data/raw/                    本地采集数据和打包数据，Git 忽略
runs/                        本地运行输出，Git 忽略
```

## YOLO 标注

本机浏览器工具统一入口会同时启动工作台 UI 和本机服务管理 API：

```bash
bun run dev:web
```

默认地址是 `http://127.0.0.1:5174/`。工作台可以直接启动、停止、重启并监视本机服务：

- 仿真 TennisWeb Web/Gazebo/ROSBridge
- YOLO 标注器
- Charuco 标定复核

推荐使用本地后端模式，保存更可靠：

```bash
uv run python yolo/scripts/serve_annotator.py
```

然后打开：

```text
http://127.0.0.1:8765
```

后端会从 `yolo/dataset/images` 读取图片，并把标签原子写入 `yolo/dataset/labels`。标注页面左侧会按视频段分组，显示每段视频的 `cam1` / `cam2` 总帧数和已标注数量；选择某个相机会自动加载该视频段该相机的第一张。

标注行为：

- 画新框后自动保存并跳到下一张。
- 拖动已有框角点后自动保存。
- 按 `D` 保存空 label 并进入下一张，适合无球负样本。
- `Delete`、`Backspace` 或 `Clear` 会清空当前框并保存空 label。

也可以静态打开 `web/yolo-annotator/index.html`，用 Chrome 或 Edge 选择图片目录和标签目录；这个模式作为备用，但优先使用后端模式。

更多 YOLO 流程见 [yolo/README.md](yolo/README.md)。

## YOLO 数据集和训练

抽取视频帧：

```bash
uv run python yolo/scripts/extract_frames.py
```

缩放图片：

```bash
uv run python yolo/scripts/resize_images.py
```

打包前 700 个 `cam1` 已标注样本：

```bash
uv run python yolo/scripts/make_yolo_zip.py --camera cam1 --limit 700
```

生成亮度 / 对比度增强数据：

```bash
uv run python yolo/scripts/augment_brightness_contrast.py
```

在 CUDA 机器上训练：

```bash
./yolo/scripts/train_cu128.sh --allow-fewer
```

合并当前标注和低码率备份标注后训练 YOLOv8n：

```bash
uv run python yolo/scripts/build_current_backup_dataset.py
./yolo/scripts/train_yolov8n_current_backup.sh
```

按相机分别训练两个 YOLOv8n 模型：

```bash
uv run python yolo/scripts/build_current_backup_dataset.py --camera cam1
uv run python yolo/scripts/build_current_backup_dataset.py --camera cam2
./yolo/scripts/train_yolov8n_current_backup_cam1.sh
./yolo/scripts/train_yolov8n_current_backup_cam2.sh
```

训练输出默认写入 `yolo/runs/`。

### RK3576 YOLO NPU 量化

当前 `tennisbotcv` 检测器默认加载 Ultralytics `.pt` 权重；这可以在板端
Python/CPU 路径上尝试运行，但不等于使用 RK3576 NPU。要走 NPU，需要把训练后的
YOLO 权重导出为 ONNX，再用 RKNN-Toolkit2 做训练后量化并生成 `.rknn`：

```bash
uv run --with rknn-toolkit2 --with torchvision==0.19.0 --with onnx==1.17.0 \
  python yolo/scripts/export_yolov8n_rknn_ptq.py \
  --model yolo/models/yolo/best.pt \
  --target-platform rk3576 \
  --calibration-count 200
```

输出位于 `yolo/runs/rknn_ptq/`。后续板端真正调用 NPU 时，还需要把运行时检测器
从 `ultralytics.YOLO` 切到 RKNN Runtime / RKNN-Toolkit-Lite2，并按 RKNN 输出适配
YOLO 后处理。

## 双目标定

生成 ChArUco 标定板：

```bash
uv run python scripts/calibration/calibration_cli.py target generate-charuco \
  --output data/calibration/charuco_board.png
```

从左右视频抽取同步标定帧：

```bash
uv run python scripts/calibration/calibration_cli.py capture extract-stereo-pairs \
  --left-video data/raw/stereo_sessions/session_001/left.mp4 \
  --right-video data/raw/stereo_sessions/session_001/right.mp4 \
  --output-dir data/calibration/session_001_charuco_pairs \
  --every-n 15 \
  --max-pairs 40
```

人工复核帧对：

```bash
uv run python scripts/calibration/calibration_cli.py capture review-charuco-pairs \
  --pairs-dir data/calibration/session_001_charuco_pairs
```

执行双目标定：

```bash
uv run python scripts/calibration/calibration_cli.py calibrate stereo-charuco \
  --left-dir data/calibration/session_001_charuco_pairs/left \
  --right-dir data/calibration/session_001_charuco_pairs/right \
  --output data/calibration/stereo_session_001.json
```

详细说明见 [docs/stereo_calibration_workflow.md](docs/stereo_calibration_workflow.md)。

## 视频采集

在本机从两个设备采集：

```bash
uv run python scripts/data/record_stereo_video.py \
  --left-device /dev/video0 \
  --right-device /dev/video1 \
  --fps 30 \
  --width 1920 \
  --height 1080 \
  --duration 10 \
  --output-dir data/raw/stereo_sessions/session_001
```

在 RK 板端采集：

```bash
bash board/scripts/record_board_stereo.sh /data/stereo/session_001
```

## 板端 Web 控制

板端 Web 服务位于 `board/`，后端在 `board/backend/`，前端源码在 `board/frontend/`，静态产物在 `board/static/`。根路径 `/` 是板端总览，录制页在 `/record`，标定页在 `/calibration`，真实接球场景页在 `/tennisweb`，服务管理页在 `/services`。`/tennisweb` 当前保留共享 3D 场景和 rosbridge 小车位姿显示；板端 OpenCV tracking/upload API 已下线。`/services` 只管理后端白名单里的 systemd unit，不能执行任意 shell 命令。架构说明见 [board/docs/board_web_architecture.md](board/docs/board_web_architecture.md)，全仓库浏览器页面清单见 [docs/frontend_pages.md](docs/frontend_pages.md)，后续项目重构规划见 [docs/project_restructure_plan.md](docs/project_restructure_plan.md)。

服务脚本：

```bash
sh board/scripts/board_web_svc.sh status
sh board/scripts/board_web_svc.sh start
sh board/scripts/board_web_svc.sh stop
```

打包要搬到 RK3576 的板端目录：

```bash
sh board/scripts/package_board_web.sh
```

这会生成 `dist/board_web_rk3576/` 和 `dist/board_web_rk3576.tar.gz`，目录内包含板端后端服务、它依赖的 `tennisbotcv` 模块、静态页面、默认 YOLO 模型和默认双目标定文件。拷到板子的 `/userdata/board_web` 后运行：

```bash
sh /userdata/board_web/board_web_svc.sh install
sh /userdata/board_web/board_web_svc.sh restart
```

systemd 镜像也可以安装正式 unit：

```bash
cp /userdata/board_web/deploy/systemd/tennisbot-board.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now tennisbot-board.service
```

本地开发机没有 `/userdata` 时可以覆盖目录：

```bash
TENNISBOT_RECORDING_DIR=/tmp/tennisbot_recordings \
TENNISBOT_CALIBRATION_DIR=/tmp/tennisbot_calibration \
uv run uvicorn board.backend.app:app --host 127.0.0.1 --port 8000
```

## 双目 YOLO 流水线

先编辑 [yolo/configs/experiments/stereo_video_pair.yaml](yolo/configs/experiments/stereo_video_pair.yaml)，设置左右视频、标定文件和 YOLO 模型路径。

运行：

```bash
uv run python scripts/pipeline/run_stereo_pipeline.py \
  --config yolo/configs/experiments/stereo_video_pair.yaml
```

输出写入 `runs/<run_id>/`，常见文件包括：

- `events.jsonl`
- `metrics.csv`
- `debug_video.mp4`

## YOLO Label 轨迹评估

本机工作台可以直接从已有双目视频生成轨迹报告：

```bash
bun run dev:web
```

打开 `http://127.0.0.1:5174/trajectory-viewer`，选择本机 `cam1`/`cam2`
视频、双目标定文件和两个相机的 YOLO 模型。后端会运行 YOLO 检测、双目
三角化、`g=9.81` 固定重力拟合和反弹点预测，输出写入
`runs/trajectory_reports/`。

对于已经人工确认的 YOLO 标签，可以用左右相机的 label 中心做三角化，并拟合当前的弹道模型：

```bash
uv run python scripts/eval/stereo_yolo_labels_trajectory.py \
  --left-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam1.mp4 \
  --right-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam2.mp4 \
  --calibration data/calibration/current_stereo_charuco_20260525_021047_16pairs.json \
  --left-labels yolo/dataset/labels/cam1 \
  --right-labels yolo/dataset/labels/cam2 \
  --output-dir runs/stereo_094552_yolo_labels_trajectory
```

生成交互式 HTML 轨迹视图：

```bash
uv run python scripts/eval/generate_trajectory_html.py \
  --trajectory-csv runs/stereo_094552_yolo_labels_trajectory/trajectory_yolo_labels_main.csv \
  --fit-csv runs/stereo_094552_yolo_labels_trajectory/trajectory_yolo_labels_main_ballistic_fit.csv \
  --left-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam1.mp4 \
  --right-video data/raw/stereo_sessions/mp4/session_20260515_094552_cam2.mp4 \
  --output-html runs/stereo_094552_yolo_labels_trajectory/trajectory_3d_interactive.html
```

## 数据和提交约定

建议提交：

- 源码、配置、脚本、文档。
- `yolo/dataset/labels` 下的人工标注结果。
- 小型、必要的示例配置或说明文件。

不要提交：

- 原始视频、抽帧图片、训练输出、运行结果。
- `.pt`、`.safetensors` 等模型权重。
- 本地第三方 checkout 或临时实验目录。

这些内容已经通过 `.gitignore` 归入 `data/raw/`、`runs/`、`yolo/models/`、`yolo/dataset/images/`、`yolo/runs/` 等忽略路径。
