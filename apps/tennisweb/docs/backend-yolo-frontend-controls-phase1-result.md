# 后端 YOLO 与前端调参框架阶段 1 实施结果

日期：2026-06-12

## 范围

本次完成 `backend-yolo-frontend-controls-plan.md` 的阶段 1：前端视觉管线框架，不接真实 YOLO。

## 已完成

- 新增 `apps/tennisweb/src/vision/` 管线目录，包含统一类型、默认配置、管线工厂和三个模式入口。
- 新增 `VisionPipelineConfig`，覆盖管线模式、后端地址、YOLO 参数、模拟误差参数和 overlay 开关。
- 将原本硬编码的视觉噪声参数提升为 React state，并通过 `truth-noisy` 管线传入现有 `observeBall()`。
- `SimulationActors` 改为通过统一 `visionPipeline.observe()` 取观测结果。
- `ControlPanel` 新增 `视觉` tab，集中展示模式选择、后端状态、YOLO 参数、噪声滑块、overlay 开关和当前视觉指标。
- 默认模式保持 `truth-noisy`，未改变现有仿真视觉链路。

## 暂未完成

- 未连接真实后端 YOLO WebSocket。
- `backend-yolo` 当前只显示未连接状态，并使用无噪声仿真观测作为前端占位。
- `showBoxes` 已进入配置契约，真实检测框 overlay 将在后续后端检测帧接入时实现。

## 验证

```bash
bun run typecheck:tennisweb
bun run build:tennisweb
```

结果：通过。

备注：`bun run build:tennisweb` 输出了现有 manual chunk 循环提示，但 Vite 构建成功生成产物。
