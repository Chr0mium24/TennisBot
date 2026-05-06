# TENNISBOTCV

## 项目概述

TennisBotCV 面向接球机器人场景，目标是基于视觉输入完成网球检测、轨迹估计、落点预测，并将结果输出给 ROS2 底盘控制模块，用于仿真和后续真机验证。

当前系统信息：

- SoC：`RK3576`
- 内存：`LPDDR5 8GB`
- 摄像头：`IMX415`
- 镜头方案：广角 `FOV 116° x 61°`，长焦 `FOV 42° x 24°`
- 其他硬件：底盘和通信方式待定

## 当前方向

- 视觉侧优先采用固定机位方案
- 推荐逐步升级为长焦加广角双视角协同
- 检测模型优先部署在 NPU
- 跟踪、状态估计、预测和 ROS2 通信主要运行在 CPU 侧

## 当前运行时架构摘要

当前推荐先按最小闭环推进，早期运行时架构为：

`/camera/image_raw -> /visual_perception_core -> /ball/state -> /ball/prediction -> /intercept_planner -> /robot/target_pose`

其中：

- `visual_perception_core` 内部包含检测、跟踪、状态估计
- 视觉内部保留模块边界，但早期不全部拆成 ROS2 长链
- 对外优先只暴露稳定接口：`/ball/state`、`/ball/prediction`
- 最小闭环先在离线固定机位视频上跑通，再接实时相机、ROS2 planner 和控制

后续扩展顺序建议为：

1. 相机与机位方案确定
2. 相机标定与坐标系建立
3. 离线最小闭环跑通
4. ROS2 planner 与控制链路接入
5. 双相机切换或融合
6. 仿真验证
7. 真机场地验证

详细研发流程、测试流程、首批开发项和迭代策略见：

- [docs/project_principles_and_usage.md](/Users/cr/Codes/TennisBotCV/docs/project_principles_and_usage.md)
- [docs/pipeline_and_test_plan.md](/home/cr/Codes/TennisBotCV/docs/pipeline_and_test_plan.md)

文档中已补充：

- 当前标定、预测、motion_hsv、YOLO 对照和合成仿真的运行命令
- 当前投影坐标的物理含义，以及真实落点输出的边界
- ROS2 当前是否需要接入的判断
- 分阶段系统设计与消融测试方案
- 模块拆分与 ROS2 通信建议
- Python / C++ / ROS2 / NPU 的技术栈建议
- `pybind11` 是否需要引入的时机
- 各环节调试、日志、评测和可观测性建议
- 已定版的日志目录、结构化字段、调试视频和 rosbag2 录制规范

## 最小闭环

仓库中已经搭好一个纯 Python 标准库版本的最小离线环路，用来先验证工程骨架、日志输出和接口形状：

`sample track -> detector -> tracker -> state_estimator -> predictor -> logs/metrics/debug_frames`

`metrics.csv` 中除了逐帧记录，还会追加一行 `record_type=summary` 的汇总指标，方便先做最基础的离线评测。

当前 detection 输出已经统一成更接近真实模型的结构：`bbox + center + confidence + source`。

tracker 现在显式消费“每帧 detection 列表”，最小外部检测样例里也包含了 distractor 候选，用来验证基本的目标选择和轨迹连续性。

运行方式：

```bash
python scripts/pipeline/run_minimal_pipeline.py
```

图像序列模式：

```bash
python scripts/data/generate_sample_image_sequence.py
python scripts/pipeline/run_minimal_pipeline.py --config configs/experiments/minimal_image_sequence.yaml
```

帧目录加外部检测结果模式：

```bash
python scripts/data/generate_sample_image_sequence.py
python scripts/data/generate_frame_directory_sample.py
python scripts/pipeline/run_minimal_pipeline.py --config configs/experiments/minimal_external_detections.yaml
```

真实记录视频加手动球场标定：

```bash
python scripts/calibration/calibrate_court.py \
  --video data/samples/record/VID_20260504_100653.mp4 \
  --output /tmp/record_court.yaml \
  --experiment-output configs/experiments/record_video_court.yaml

python scripts/pipeline/run_minimal_pipeline.py --config configs/experiments/record_video_court.yaml
```

该标定工具支持点击任意已知的场内白线交点，不要求全场四角都可见。当前 `record_video_court` 配置使用双打场坐标：`x=0..10.97m`，`y=0..23.77m`，`world_x/world_y` 表示球心像素投影到该球场平面后的米制坐标，`pred_world_x/pred_world_y` 表示短时预测点投影到球场平面后的米制坐标。

真实视频配置默认使用 YOLO `sports ball` 检测。首次运行会下载 `yolov8n.pt`，如果后续有自训网球权重，把 `configs/experiments/record_video_court.yaml` 里的 `model_path` 改成对应 `.pt` 文件即可。

标定窗口打开后，左侧是视频帧，右侧是双打场俯视示意图。先在左侧点击一个白线交点，再在右侧示意图中点击对应交点圆点，该点才会加入标定。常用快捷键：`u` 撤销或取消待选点、`r` 重置、`s` 保存、`q` 退出；鼠标右键可取消当前待匹配的视频点。

默认配置文件：

- [configs/experiments/minimal_offline.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_offline.yaml)
- [configs/experiments/minimal_image_sequence.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_image_sequence.yaml)
- [configs/experiments/minimal_external_detections.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_external_detections.yaml)
- [configs/experiments/record_video_court.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/record_video_court.yaml)

默认样例输入：

- [data/samples/minimal_track.jsonl](/home/cr/Codes/TennisBotCV/data/samples/minimal_track.jsonl)
- `data/samples/image_sequence/` 下的 PPM 图像序列
- `data/samples/frame_directory/` 下的 `frames/ + frames.jsonl + detections.jsonl`

代码入口：

- [scripts/pipeline/run_minimal_pipeline.py](/home/cr/Codes/TennisBotCV/scripts/pipeline/run_minimal_pipeline.py)
- [scripts/pipeline/run_stereo_pipeline.py](/home/cr/Codes/TennisBotCV/scripts/pipeline/run_stereo_pipeline.py)
- [src/tennisbotcv_minimal/cli.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/cli.py)
- [src/tennisbotcv_minimal/pipeline.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/pipeline.py)
- [src/tennisbotcv_minimal/stereo_pipeline.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/stereo_pipeline.py)
- [src/tennisbotcv_minimal/datasets.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/datasets.py)
- [src/tennisbotcv_minimal/detectors.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/detectors.py)

## 双目使用流程

当前仓库已经新增一条不依赖 ROS2 的双目离线链路，用于：

- 双目标定
- 双路录像
- 左右路检测合并
- 三角化恢复球的 3D 空间位置
- 3D 速度估计与落点预测

推荐按下面顺序使用。

### 1. 先用 ChArUco 做双目标定

准备左右相机同步拍摄的 ChArUco 图片目录：

```bash
uv run python scripts/calibration/calibrate_stereo_charuco.py \
  --left-dir data/calib/left \
  --right-dir data/calib/right \
  --output data/calibration/stereo_front_10cm.json
```

脚本会打印：

- 每对图像检测到的角点数
- 有效配对数
- 左右单目标定误差
- 双目标定误差
- 估计出的基线长度

### 2. 录制左右双视频

```bash
uv run python scripts/record_stereo_video.py \
  --left-device /dev/video0 \
  --right-device /dev/video1 \
  --fps 30 \
  --width 1920 \
  --height 1080 \
  --duration 10 \
  --output-dir data/recordings/session_001
```

输出：

- `data/recordings/session_001/left.mp4`
- `data/recordings/session_001/right.mp4`
- `data/recordings/session_001/session_meta.json`

录制过程中会持续打印：

- 已录制时长
- 左右帧数
- 左右丢帧数

如果当前硬件仍然使用单 UVC gadget 对外导出，那么 PC 侧无法直接同时拿到两路画面。这种情况下需要在板端本机直接录制两路 ISP 输出：

```bash
bash scripts/record_board_stereo.sh /data/stereo/session_001
```

可通过环境变量覆盖默认设备和参数：

```bash
LEFT_DEVICE=/dev/video22 \
RIGHT_DEVICE=/dev/video31 \
WIDTH=3840 HEIGHT=2160 FPS=30 DURATION=10 \
bash scripts/record_board_stereo.sh /data/stereo/session_001
```

这个脚本必须运行在板端 Linux 上，它直接读取板端的 `/dev/video22` 和 `/dev/video31`，绕过单路 USB UVC 导出限制。输出同样是：

- `left.mp4`
- `right.mp4`
- `session_meta.json`
- `left_gst.log`
- `right_gst.log`

真实双目标定和板端采集的完整流程已经拆到：

- [docs/stereo_calibration_workflow.md](/home/cr/Codes/TennisBotCV/docs/stereo_calibration_workflow.md)

### 3. 跑双目识别、三角化和轨迹预测

把配置文件中的视频和标定路径改成你的数据：

- [configs/experiments/stereo_video_pair.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/stereo_video_pair.yaml)

然后运行：

```bash
uv run python scripts/pipeline/run_stereo_pipeline.py \
  --config configs/experiments/stereo_video_pair.yaml
```

输出目录里会包含：

- `app.log`：人类可读运行日志
- `events.jsonl`：结构化逐帧事件
- `metrics.csv`：逐帧结果和汇总统计
- `debug_video.mp4`：左右拼接调试视频

日志中会看到这些关键状态：

- 标定文件是否成功加载
- 每帧左右检测数
- 是否完成左右配对
- 当前视差和极线误差
- 三角化后的 3D 位置和重投影误差
- 3D 跟踪状态
- 预测落点和落地时间

### 4. 没有实拍时先跑合成双目验证

先生成一组双目合成数据和对应标定：

```bash
uv run python scripts/generate_synthetic_stereo.py \
  --output-dir data/samples/stereo_synthetic
```

再直接跑：

```bash
uv run python scripts/pipeline/run_stereo_pipeline.py \
  --config configs/experiments/stereo_synthetic.yaml
```

第一版双目 pipeline 已经在这套合成数据上验证通过，可用于先检查环境、日志、目录结构和整体链路是否正常。

## 当前里程碑

1. 先完成稳定的视觉观测闭环
2. 再完成落点预测闭环
3. 最后完成机器人拦截闭环

## 当前进度

- 文档规划阶段已完成
- 阶段 1 的最小检测骨架已完成
- 阶段 2 的最小离线检测加跟踪闭环已完成
- 当前结果仍然是工程 baseline，下一步重点是换成真实采集帧和真实 detector 输出

## TODO

1. 完成相机标定并固定机位方案
2. 采集固定机位测试数据并验证成像条件
3. 用真实采集帧替换当前样例数据并完成阶段 2 实测评估
4. 明确统一 `ball/state` 和 `ball/prediction` 接口
5. 进入阶段 3：手动球场标定与平面坐标映射
6. 在阶段 3/4 稳定后接入 ROS2 planner 与控制链路
