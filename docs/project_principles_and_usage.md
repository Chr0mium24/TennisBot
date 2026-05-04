# TennisBotCV 原理与运行说明

本文档记录当前仓库真实可运行的链路、标定与预测脚本、合成仿真脚本，以及现阶段 ROS2 是否需要接入。

## 当前推荐主链路

当前项目是一个离线 Python 最小闭环：

```text
video/frame input -> detector -> tracker -> state_estimator -> predictor -> metrics/debug video
```

真实视频主实验推荐使用 `motion_hsv`：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/record_video_motion_hsv.yaml
```

YOLO 配置保留为对照实验：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/record_video_court.yaml
```

每次运行会生成一个目录：

```text
logs/runs/<run_id>/
  app.log
  events.jsonl
  metrics.csv
  run_meta.yaml
  debug_video.mp4
  debug_frames/
```

重点看：

- `metrics.csv`：逐帧检测、跟踪、预测、投影指标。
- `debug_video.mp4`：检测框、track、预测点可视化。
- `events.jsonl`：结构化事件日志。

## 标定怎么跑

手动球场标定脚本是：

```bash
uv run python scripts/calibrate_court.py \
  --video data/samples/record/VID_20260504_100653.mp4 \
  --output /tmp/record_court.yaml \
  --experiment-output configs/experiments/record_video_court.yaml
```

窗口左侧是视频首帧，右侧是球场俯视图。操作方式：

- 先点左侧视频里的已知白线交点。
- 再点右侧球场示意图中对应的交点。
- 至少 4 对点后按 `s` 保存。
- `u` 撤销，`r` 重置，`q` 退出。

如果要让 motion_hsv 使用同一套标定，可以把生成配置里的 `court.pixel_points` 和 `court.world_points` 同步到：

```text
configs/experiments/record_video_motion_hsv.yaml
```

当前标定使用的是平面单应性 homography：把图像像素点投影到球场地面平面。它适合表达“这个像素射线打到地面后在哪里”，不等于空中网球的真实 3D 坐标。

## 预测怎么跑

预测由 `pipeline.predictor` 配置决定。

真实视频配置现在是短时线性预测：

```yaml
predictor:
  type: linear
  horizon_frames: 6
```

运行：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/record_video_motion_hsv.yaml
```

输出字段含义：

- `landing_x` / `landing_y`：当前代码里是像素坐标的未来预测点，名字历史遗留，并不一定是真正落点。
- `pred_world_x` / `pred_world_y`：未来预测点经球场平面 homography 投影后的米制坐标。
- `pred_landing_x` / `pred_landing_y`：只有 `projectile` predictor 能算出落地时间时才会有值。
- `pred_time_to_landing`：projectile predictor 估计的落地剩余秒数。

真实视频的 `linear` predictor 不会输出真正物理落点，只输出 `horizon_frames` 之后的短时位置。若要真正落点，需要切到 `projectile`，并给出适合该相机视角的像素重力 `gravity` 和地面像素线 `y_ground`，或者改成更完整的 3D/落地点模型。

## 预测落点要几帧

代码层面分两种情况：

- `linear` predictor：只要 tracker 产生第一个 track，就会输出短时未来点。motion_hsv 因为需要上一帧做帧差，理论上最快第 2 帧有 detection，第 2 帧就能有短时 prediction。
- `projectile` predictor：同样只要有 state 就会运行，但真正 `pred_landing_x/y` 需要当前像素状态满足抛物线落地方程有正时间解。

实际可信度上，至少需要 2 个有效检测帧才能估计非零速度；如果使用 Kalman，前几帧速度会逐步稳定。更稳的工程判断通常是拿到 3 到 5 个连续检测后再相信落点。

当前 `SimpleBallTracker` 在没有检测时会 coast，`KalmanStateEstimator` 也可能继续预测状态，所以 metrics 里 `predict_available=1` 不代表当前帧一定检测到了真实球。

## 当前 detector 原理

### motion_hsv

`MotionHsvBallDetector` 的当前设计是“两阶段检测”：

1. 用相邻帧灰度差分生成 motion mask。
2. motion 连通域只负责确定候选 ROI。
3. 在当前帧 ROI 内做 HSV/亮度 mask。
4. 从 HSV 小连通域里选择最像球的 blob。
5. detection 的中心和 bbox 来自 HSV blob，不来自 motion blob 中心。
6. 时序分只影响候选排序和置信度，不直接改检测坐标。

这能避免把上一帧残影、运动边缘或大 motion blob 中心当成球心。它仍然可能被背景中颜色相近且有运动的高光干扰，所以真实视频要继续用 debug video 和 contact sheet 检查。

### YOLO

YOLO 配置仍在：

```text
configs/experiments/record_video_court.yaml
```

它现在主要用于对照。通用 `yolov8n.pt` 的 `sports ball` 对这种远距离小网球不一定稳定，后续如果有自训网球模型，可以替换 `model_path`。

## 投影和坐标原理

当前投影链路在 `CourtCalibrator.pixel_to_world()` 中：

```text
pixel point -> homography -> court ground plane point
```

这意味着：

- 当球在地面上，或者预测的是落地点，投影坐标比较有物理意义。
- 当球在空中，直接把球心像素投到地面，只是“该像素射线与地面平面的交点”，不是球的真实 3D 位置。
- 当前 `world_x/world_y` 是 track 中心点的地面平面投影。
- 当前 `pred_world_x/pred_world_y` 是短时预测像素点的地面平面投影。
- 当前 `pred_landing_x/pred_landing_y` 是 projectile predictor 的像素落点再投影到地面。

所以接机器人时，最应该对外输出的是稳定后的“预测落点地面坐标”，不是空中球心的平面投影。

## 合成视频和仿真怎么跑

当前“仿真”不是 ROS/Gazebo 仿真，而是一个 OpenCV 合成视频生成器：它用简单 3D 抛体轨迹、针孔相机投影和球场绘制生成视频与 ground truth。

生成默认合成视频：

```bash
uv run python scripts/generate_synthetic_video.py --output data/samples/synthetic.mp4
```

然后跑合成视频配置：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/synthetic.yaml
```

自动球场检测版本：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/synthetic_auto.yaml
```

批量评估不同相机视角：

```bash
uv run python scripts/batch_eval_cameras.py
```

`batch_eval_cameras.py` 会为多组相机位置生成临时合成视频，运行 pipeline，并把预测落点和 3D ground truth 落点做对比。这个脚本用于验证“像素预测落点再经 homography 转地面坐标”的基础假设。

## ROS2 现在是否必要

现阶段不必要把视觉内部拆成 ROS2 长链。原因：

- 当前核心问题仍是检测稳定性、标定语义和落点预测质量。
- 离线 pipeline 更容易快速复现实验、生成 debug video、检查 metrics。
- 对机器人侧真正需要的接口很小：最终只需要输出预测落点坐标、置信度和时间戳。

推荐当前保持：

```text
single Python visual_perception_core -> predicted landing point
```

等落点在真实视频上稳定后，再加一个很薄的 ROS2 wrapper，对外发布类似：

```text
/ball/prediction
  landing_x_m
  landing_y_m
  time_to_landing_s
  confidence
  frame_id
  stamp
```

也就是说，ROS2 最后用于“把结果传出去”，不应该在当前阶段增加检测、跟踪、预测调试的复杂度。

## 常用检查命令

跑单元测试：

```bash
uv run pytest -q
```

确认 motion_hsv 是否主要输出：

```bash
uv run python scripts/run_minimal_pipeline.py --config configs/experiments/record_video_motion_hsv.yaml
```

然后查看最新 run 的：

```text
logs/runs/<run_id>/metrics.csv
logs/runs/<run_id>/debug_video.mp4
```

`metrics.csv` 中 `detection_source` 应主要是 `motion_hsv`。debug video 里黄色检测框应该贴近当前帧可见网球，而不是 motion 区域中心、上一帧残影、人或背景高光。
