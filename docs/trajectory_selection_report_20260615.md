# 轨迹预测选型图表报告 - 2026-06-15

## 结论

这组图的目标是确认 baseline、检测/标定 RMS、球距离和算法如何共同影响落点精度。
结果很清楚：误差首先由双目几何决定，远场按 `Z^2 / B` 放大；算法负责把多帧噪声压
下来，但不能把糟糕的硬件几何变成可用硬件。

选型时优先看工程决策图，而不是先看普通热力图：`baseline × RMS` 的可用域图能直接
暴露“短 baseline 必须极低 RMS”这个耦合关系；`近/中/远场` 矩阵能暴露预测误差主要
集中在远场。

标准网球场全长是 `23.77m`，半场长度是
`11.885m`。本报告核心图用 `11.9` 和 `23.8` 作为半场/全场
两个选型边界，不再使用任意的 15m 阈值。

| 选型 | 建议 |
| --- | --- |
| 真实接球推荐 | 50cm baseline + <=0.1px 综合 RMS + Weighted LS9 主算法 + RANSAC 离群点保护 |
| 最低可继续验证 | 20cm baseline + <=0.1px 综合 RMS；半场稳，全场 23.77m 门槛略差一点 |
| 不推荐 | 2.8cm baseline + 1px RMS；远场和近场都会被几何误差拖垮 |
| 只适合理想验证 | 2.8cm baseline + 0.001px RMS；仿真很好，但真实 YOLO/标定很难达到 |

## 先看这四张

1. `00_selection_operating_envelope.svg`：最重要，直接看 baseline/RMS 组合是否进入真实球场可用域。
2. `00_selection_decision_matrix.svg`：最适合做硬件取舍，只显示颜色和最大可用距离数字。
3. `08_weighted_ls_near_mid_far_heatmap.svg`：仿真里 Weighted LS9 的近/中/远场落点误差。
4. `00b_baseline_rms_depth_error_full_court.svg`：标准全场 23.77m 下同一组合会被 `Z^2` 继续放大。

## 公式

当前采用更贴近 wide + tele 的归一化视差误差：

```text
sigma_q = sigma_px * sqrt(1 / f_wide^2 + 1 / f_tele^2)
sigma_Z = Z^2 / B * sigma_q
median_abs_Z ~= 0.67449 * sigma_Z
p90_abs_Z ~= 1.64485 * sigma_Z
```

本报告使用的相机参数：

| 参数 | 值 |
| --- | ---: |
| wide 水平 FOV | 96 deg |
| tele 水平 FOV | 34 deg |
| 图像尺寸 | 3840 x 2160 |
| wide fx / fy | 1,728.8 / 1,728.8 px |
| tele fx / fy | 6,280.0 / 6,280.0 px |

如果需要把单目 RMS、baseline 误差、外参角度误差和时间同步误差拆开看，见
[双目深度误差公式说明](stereo_error_math_intro_20260615.md)。

## 图表

### Baseline x RMS

![Baseline x RMS](trajectory_selection_figures_20260615/00_selection_operating_envelope.svg)

这张图用标准球场尺度替代任意 15m：半场 11.9m、全场 23.8m；曲线以上才满足对应距离的 <=10cm 深度误差目标。

### Max usable distance

![Max usable distance](trajectory_selection_figures_20260615/00_selection_decision_matrix.svg)

决策矩阵直接给结论：2.8cm / 0.1px 只能到 8.3m，20cm / 0.1px 可到 22.2m，50cm / 0.1px 可到 35.2m。

### Weighted LS9 在近/中/远场的落点误差

![Weighted LS9 在近/中/远场的落点误差](trajectory_selection_figures_20260615/08_weighted_ls_near_mid_far_heatmap.svg)

近场通常明显收敛；选型时要按远场和中场能否稳定给 ROS/Gazebo 提前量来判断。

### baseline × RMS 共同敏感性：11.9m 半场深度误差

![baseline × RMS 共同敏感性：11.9m 半场深度误差](trajectory_selection_figures_20260615/00a_baseline_rms_depth_error_half_court.svg)

同一 baseline 下 RMS 每差 10 倍，深度误差也差 10 倍；半场距离下 20cm / 0.1px 已经比较稳。

### baseline × RMS 共同敏感性：23.8m 全场深度误差

![baseline × RMS 共同敏感性：23.8m 全场深度误差](trajectory_selection_figures_20260615/00b_baseline_rms_depth_error_full_court.svg)

按全场尺度看，20cm / 0.1px 接近但略低于 10cm 深度误差门槛，50cm / 0.1px 更稳。

### baseline × RMS：保持 <=10cm 深度误差的最大距离

![baseline × RMS：保持 <=10cm 深度误差的最大距离](trajectory_selection_figures_20260615/00c_baseline_rms_max_10cm_distance.svg)

如果希望远场也有提前量，2.8cm / 0.1px 只能撑到约 8m；20cm / 0.1px 可到 22m，50cm / 0.1px 可到 35m。

### 理论深度误差随距离和 baseline 变化

![理论深度误差随距离和 baseline 变化](trajectory_selection_figures_20260615/01_theory_depth_error_by_baseline.svg)

baseline 越大，Z^2 带来的远场深度误差越容易压住；20cm 是可测试下限，50cm 更稳。

### 2.8cm baseline 对 RMS 极端敏感

![2.8cm baseline 对 RMS 极端敏感](trajectory_selection_figures_20260615/02_theory_depth_error_by_rms_2p8cm.svg)

2.8cm 只有在 0.001px 级理想误差下才像样；1px 级输入误差会直接变成米级远场深度误差。

### 公式计算与仿真深度误差对照

![公式计算与仿真深度误差对照](trajectory_selection_figures_20260615/03_formula_vs_sim_depth_error.svg)

仿真点和公式同阶，说明当前 wide + tele 归一化视差公式可以用于硬件初选。

### 20cm / 0.1px / 30FPS 下算法对距离误差的影响

![20cm / 0.1px / 30FPS 下算法对距离误差的影响](trajectory_selection_figures_20260615/04_landing_error_by_depth_20cm.svg)

20cm 基线已经能让多帧算法进入厘米级；two-frame 在远场明显放大速度噪声。

### 2.8cm / 0.001px / 30FPS 理想短基线算法曲线

![2.8cm / 0.001px / 30FPS 理想短基线算法曲线](trajectory_selection_figures_20260615/05_landing_error_by_depth_2p8cm_precise.svg)

短基线在理想 RMS 下也必须靠多帧拟合；two-frame 仍会比 LS/RANSAC 抖一个数量级以上。

### 不同硬件场景下的最终落点误差

![不同硬件场景下的最终落点误差](trajectory_selection_figures_20260615/06_final_error_by_algorithm.svg)

2.8cm / 1px 是硬件几何失败；20cm/50cm 配合多帧算法才是现实可选区间。

### 预测轨迹首次输出延迟

![预测轨迹首次输出延迟](trajectory_selection_figures_20260615/07_prediction_latency.svg)

Weighted LS9 可在约 0.13s 出弱置信预测，RANSAC12 约 0.17s；等满窗口分别约 0.27s 和 0.37s。


## 关键数值

### 公式计算：半场 11.885m 下的中位绝对深度误差

| baseline | 0.001px | 0.01px | 0.1px | 1px |
| --- | ---: | ---: | ---: | ---: |
| 2.8cm | 0.20cm | 2.04cm | 20.41cm | 204.14cm |
| 5cm | 0.11cm | 1.14cm | 11.43cm | 114.32cm |
| 10cm | 0.06cm | 0.57cm | 5.72cm | 57.16cm |
| 20cm | 0.03cm | 0.29cm | 2.86cm | 28.58cm |
| 50cm | 0.01cm | 0.11cm | 1.14cm | 11.43cm |

### 公式计算：全场 23.77m 下的中位绝对深度误差

| baseline | 0.001px | 0.01px | 0.1px | 1px |
| --- | ---: | ---: | ---: | ---: |
| 2.8cm | 0.82cm | 8.17cm | 81.66cm | 816.58cm |
| 5cm | 0.46cm | 4.57cm | 45.73cm | 457.28cm |
| 10cm | 0.23cm | 2.29cm | 22.86cm | 228.64cm |
| 20cm | 0.11cm | 1.14cm | 11.43cm | 114.32cm |
| 50cm | 0.05cm | 0.46cm | 4.57cm | 45.73cm |

### 公式反解：保持 <=10cm 中位绝对深度误差的最大距离

| baseline | 0.001px | 0.01px | 0.1px | 1px |
| --- | ---: | ---: | ---: | ---: |
| 2.8cm | 83.2m | 26.3m | 8.3m | 2.6m |
| 5cm | 111.2m | 35.2m | 11.1m | 3.5m |
| 10cm | 157.2m | 49.7m | 15.7m | 5.0m |
| 20cm | 222.3m | 70.3m | 22.2m | 7.0m |
| 50cm | 351.5m | 111.2m | 35.2m | 11.1m |

### Weighted LS9 近/中/远场落点误差中位数

| 场景 | 近场 <=5m | 中场 5-10m | 远场 >10m |
| --- | ---: | ---: | ---: |
| 2.8cm / 1px | 30.0cm | 150.1cm | 493.4cm |
| 2.8cm / 0.001px | 0.03cm | 0.17cm | 0.94cm |
| 20cm / 0.1px | 0.42cm | 2.4cm | 13.4cm |
| 50cm / 0.1px | 0.16cm | 0.99cm | 5.3cm |

### 最终落点误差中位数

| 场景 | Two-frame | Weighted LS9 | RANSAC12 |
| --- | ---: | ---: | ---: |
| 2.8cm / 1px | 193.6cm | 42.4cm | 48.9cm |
| 2.8cm / 0.001px | 3.7cm | 0.04cm | 0.05cm |
| 20cm / 0.1px | 4.7cm | 0.57cm | 0.66cm |
| 50cm / 0.1px | 3.8cm | 0.23cm | 0.22cm |

## 判断方式

- 如果目标是先在仿真里验证前端预测轨迹，`Weighted LS9` 是首选：30FPS 下约 `0.13s` 出第一条预测，等满 9 帧约 `0.27s` 更稳。
- 如果 YOLO 或双目三角测量会偶尔跳点，用 `RANSAC12` 做离群点保护：30FPS 下约 `0.17s` 出第一条预测，等满 12 帧约 `0.37s`。
- 如果要选真实硬件，优先看远场和中场误差，不要只看近场。近场通常会收敛，远场才决定机器人是否有足够提前量。
- 当前仿真没有空气阻力、旋转、真实 YOLO 漏检/误检、双目时间同步误差和真实标定板残差；这些会让真实结果比本报告更差。

## 数据来源

- 轨迹算法汇总：`/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/runs/20260615_104142/summary.json`
- 可复用仿真数据集：`runs/trajectory_prediction/datasets/*.json`
- 图表数据导出：`docs/trajectory_selection_figures_20260615/chart_data.json`
