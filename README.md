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

- [docs/pipeline_and_test_plan.md](/home/cr/Codes/TennisBotCV/docs/pipeline_and_test_plan.md)

文档中已补充：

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
python scripts/run_minimal_pipeline.py
```

图像序列模式：

```bash
python scripts/generate_sample_image_sequence.py
python scripts/run_minimal_pipeline.py --config configs/experiments/minimal_image_sequence.yaml
```

帧目录加外部检测结果模式：

```bash
python scripts/generate_sample_image_sequence.py
python scripts/generate_frame_directory_sample.py
python scripts/run_minimal_pipeline.py --config configs/experiments/minimal_external_detections.yaml
```

默认配置文件：

- [configs/experiments/minimal_offline.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_offline.yaml)
- [configs/experiments/minimal_image_sequence.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_image_sequence.yaml)
- [configs/experiments/minimal_external_detections.yaml](/home/cr/Codes/TennisBotCV/configs/experiments/minimal_external_detections.yaml)

默认样例输入：

- [data/samples/minimal_track.jsonl](/home/cr/Codes/TennisBotCV/data/samples/minimal_track.jsonl)
- `data/samples/image_sequence/` 下的 PPM 图像序列
- `data/samples/frame_directory/` 下的 `frames/ + frames.jsonl + detections.jsonl`

代码入口：

- [scripts/run_minimal_pipeline.py](/home/cr/Codes/TennisBotCV/scripts/run_minimal_pipeline.py)
- [src/tennisbotcv_minimal/cli.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/cli.py)
- [src/tennisbotcv_minimal/pipeline.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/pipeline.py)
- [src/tennisbotcv_minimal/datasets.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/datasets.py)
- [src/tennisbotcv_minimal/detectors.py](/home/cr/Codes/TennisBotCV/src/tennisbotcv_minimal/detectors.py)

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
