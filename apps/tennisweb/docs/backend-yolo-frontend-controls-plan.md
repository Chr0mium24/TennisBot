# 后端 YOLO 与前端调参框架计划

日期：2026-06-12

## 目标

把当前 TennisWeb 的 `truth + noise` 仿真视觉链路升级成可切换的视觉管线框架：

- 后端负责真实 YOLO 推理、检测日志和可复现实验输入；
- 前端负责选择视觉来源、调整参数、展示 overlay、显示指标；
- 继续保留 `truth-noisy` 模式，用于几何和坐标链路敏感性分析；
- 真实视频、后端 YOLO、回放报告、仿真噪声使用统一的检测/三角化数据契约。

## 当前问题

当前 simulated 模式的数据流是：

```text
仿真球真值
  -> 虚拟相机投影
  -> 像素噪声
  -> simulated detection
  -> 三角化
  -> 落点预测
```

这能验证坐标、投影、噪声敏感性和 ROSBridge 控制链路，但不能验证真实图像识别。

要验证真实算法，目标数据流应变成：

```text
双目视频或相机帧
  -> 后端 YOLO
  -> detection stream
  -> 双目匹配 / 三角化
  -> 轨迹拟合 / 落点预测
  -> 前端显示与调参
```

## 管线模式

前端统一使用 `VisionPipelineMode`：

```ts
type VisionPipelineMode =
  | 'truth-noisy'
  | 'backend-yolo'
  | 'replay-report';
```

暂不把 `frontend-yolo` 作为主实现。可以保留未来插槽，但默认不启用，避免把浏览器推理误认为真实机器人链路。

## 后端职责

后端建议作为独立 Python 服务或由检测项目导出的 runtime 包实现，使用 `uv` 管理。

职责：

1. 加载 YOLO 模型包。
2. 读取输入源：
   - 本地双目视频；
   - 真实双目相机；
   - 已保存的 frame sequence。
3. 对每路相机逐帧推理，输出检测框。
4. 保留 frame id、timestamp、camera id、模型版本、推理耗时。
5. 提供 WebSocket detection stream 给前端。
6. 保存检测日志，供 BallTrajectoryLab 复现三角化和落点评估。

不建议后端把完整 4K 帧持续推给前端。前端只需要检测框、缩略图或可选预览流。

## 数据契约

### 后端状态

```ts
interface VisionBackendStatus {
  ok: boolean;
  mode: 'idle' | 'video' | 'camera';
  modelName: string | null;
  modelVersion: string | null;
  source: string | null;
  fps: number | null;
  latencyMs: number | null;
  message: string;
}
```

### 检测帧

```ts
interface DetectionFrame {
  runId: string;
  cameraId: 'wide' | 'tele' | string;
  frameId: number;
  timestampSec: number;
  imageWidth: number;
  imageHeight: number;
  modelName: string;
  modelVersion: string;
  latencyMs: number;
  detections: Detection[];
}

interface Detection {
  classId: number;
  label: string;
  confidence: number;
  bbox: {
    x: number;
    y: number;
    width: number;
    height: number;
  };
  center: {
    x: number;
    y: number;
  };
}
```

### 前端视觉配置

```ts
interface VisionPipelineConfig {
  mode: VisionPipelineMode;
  backendUrl: string;
  yolo: {
    enabled: boolean;
    confidenceThreshold: number;
    iouThreshold: number;
    maxDetections: number;
    targetClass: string;
  };
  noise: {
    enabled: boolean;
    detectorCenterRmsPx: number;
    monoCalibrationBiasRmsPx: number;
    monoCalibrationResidualRmsPx: number;
    stereoCalibrationBiasRmsPx: number;
    stereoCalibrationResidualRmsPx: number;
    renderJitterRmsPx: number;
  };
  overlays: {
    showBoxes: boolean;
    showCenters: boolean;
    showRays: boolean;
    showTrajectory: boolean;
    showPrediction: boolean;
  };
}
```

## 前端调参 UI

在 `ControlPanel` 增加一个独立的 `视觉` tab，不再把视频来源和视觉参数混在一起。

控制项：

- 管线模式：`truth-noisy`、`backend-yolo`、`replay-report`；
- 后端地址：默认 `ws://localhost:8765/vision`;
- YOLO 开关：仅在 `backend-yolo` 下启用；
- confidence threshold；
- IoU threshold；
- max detections；
- target class；
- 是否启用模拟误差；
- detector center RMS；
- mono bias / mono residual；
- stereo bias / stereo residual；
- render jitter；
- overlay 开关。

前端应显示：

- backend 状态；
- 当前模型名和版本；
- 输入源；
- 每路相机 FPS；
- 推理 latency；
- 最近检测框数量；
- 三角化成功率；
- 重投影误差；
- epipolar error；
- 落点预测。

## 前端代码架构

建议新增：

```text
apps/tennisweb/src/vision/
  types.ts
  config.ts
  pipeline.ts
  truthNoisyPipeline.ts
  backendYoloPipeline.ts
  replayReportPipeline.ts
  useVisionPipeline.ts
```

目标是让 `SimulationActors` 不再直接调用 `observeBall()`，而是调用统一管线：

```ts
const observation = visionPipeline.observe({
  truthBall,
  robot,
  timestamp,
  frameId,
});
```

不同模式内部决定：

- `truth-noisy`：使用真值投影加噪声；
- `backend-yolo`：消费后端 detection stream，再三角化；
- `replay-report`：读取已有轨迹报告。

## 后端 API 草案

HTTP：

```text
GET  /health
GET  /vision/status
POST /vision/config
POST /vision/source/video
POST /vision/source/camera
POST /vision/start
POST /vision/stop
```

WebSocket：

```text
ws://localhost:8765/vision/stream
```

消息类型：

```ts
type VisionStreamMessage =
  | { type: 'status'; status: VisionBackendStatus }
  | { type: 'detection'; frame: DetectionFrame }
  | { type: 'error'; message: string };
```

## 实施阶段

### 阶段 1：前端框架，不接真实 YOLO

1. 新增 `VisionPipelineConfig`。
2. 把当前噪声参数从常量变成 React state。
3. 把 `observeBall()` 包进 `truthNoisyPipeline`。
4. 新增视觉 tab 和调参 UI。
5. 保证当前仿真行为不回退。

验证：

```bash
bun run typecheck
bun run build
```

### 阶段 2：后端 YOLO service 骨架

1. 新建 Python 后端服务，使用 `uv`。
2. 提供 `/health`、`/vision/status` 和 WebSocket stream。
3. 先用 fixture detection frame 验证前后端连接。
4. 前端能显示 backend 状态和检测框 overlay。

验证：

```bash
uv sync
uv run pytest
bun run typecheck
bun run build
```

### 阶段 3：真实 YOLO 推理

1. 接入 TennisBallDetectorLab 导出的模型包。
2. 支持本地双目视频推理。
3. 支持 confidence / IoU / max detections 参数。
4. 输出 detection JSONL。
5. 前端 overlay 检测框，并把 detection 转为三角化输入。

验证：

- 记录同一视频在不同阈值下的检测数量、漏检率、误检样例；
- 保存 Markdown 实验结果；
- 导出 detection JSONL 给 BallTrajectoryLab 复现。

### 阶段 4：轨迹评估闭环

1. 用 detection stream 生成 3D 点。
2. 与 BallTrajectoryLab 的轨迹/落点评估结果对齐。
3. 前端展示预测误差、重投影误差、epipolar error 和落点偏差。
4. 形成可复现实验报告。

## 关键风险

- 双目帧同步必须靠 frame id / timestamp 约束，不能只按到达顺序配对。
- 4K 视频如果直接传前端会造成性能和网络压力。
- YOLO 检测误差不是高斯噪声，必须保存真实误检/漏检样例。
- 标定 bias 是系统性误差，不应每帧重采样。
- 如果后端、BallTrajectoryLab、TennisWeb 同时各自定义检测格式，会很快失控；需要先固定契约。

## 推荐下一步

先做阶段 1：把前端调参框架和 `VisionPipelineConfig` 建起来，但不接真实 YOLO。这样可以马上把误差参数从硬编码改为 UI 可调，同时给后端 YOLO 留出稳定接口。
