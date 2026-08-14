# 视觉噪声拆分计划与验证

日期：2026-06-12

## 目标

把仿真视觉链路里的标定 RMS 从单一随机像素偏移，拆成更接近真实系统的固定 bias 和每帧 residual：

- 单目标定 fixed bias：每轮仿真、每个相机固定，默认 `1px RMS`；
- 单目标定 frame residual：每帧独立，默认 `0px RMS`；
- 双目标定 fixed pair bias：每轮仿真固定，左右相机各分一半，默认相对误差 `6px RMS`；
- 双目标定 frame residual：每帧独立，左右相机各分一半，默认 `0px RMS`；
- 检测中心误差和渲染扰动保持每帧随机。

## 实现计划

1. 更新 `VISION_NOISE` 配置，把 mono/stereo calibration RMS 拆成 bias 与 residual。
2. 在 `observeBall()` 中增加 `noiseRunId`，让固定 bias 在同一次发球内保持不变，不同发球可重新采样。
3. 单目 bias 按相机 ID 采样；双目 pair bias 采样一次后左相机 `-0.5`、右相机 `+0.5`。
4. 遥测继续提供合成 RMS，同时显示 bias/residual 拆分。

## 验证结果

已运行：

```bash
bun run typecheck
bun run build
bun test packages/tennis-contracts/src/coordinates.test.ts
```

结果：

- `bun run typecheck` 通过；
- `bun run build` 通过；
- `bun test packages/tennis-contracts/src/coordinates.test.ts` 通过，5 个 coordinate transform 测试通过；
- `bun run build` 仍显示既有 Vite manual chunk circular warning，本次改动没有处理 chunk 策略。
