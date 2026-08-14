# 轨迹预测算法调研与实验计划 - 2026-06-15

## 目标

当前 WebSim 的在线视觉落点预测使用“相邻两帧三角测量点差分求速度”，噪声会被
`1 / dt` 放大，所以落点会明显漂移。本计划把预测算法升级为可比较、可复用的
多帧轨迹评测流程：先缓存同一批仿真观测数据，再用不同算法在相同观测上预测落点。

## 本地参考论文

| 文件 | 主题 | 对本项目的启发 |
| --- | --- | --- |
| `docs/references/trajectory_prediction/fazio_2018_tennis_ball_tracking_stereo_smartphones.pdf` | 双手机 stereo tennis ball 3D trajectory estimation | 双目重建、相机标定、短基线误差对 3D 轨迹的影响 |
| `docs/references/trajectory_prediction/tamaki_2013_table_tennis_3d_trajectory_reconstruction.pdf` | table tennis 3D trajectory reconstruction | 用几何/分段轨迹假设提高缺帧和噪声下的稳健性 |
| `docs/references/trajectory_prediction/achterhold_2023_gray_box_table_tennis_prediction.pdf` | gray-box / EKF / learning for table tennis prediction | 物理先验 + EKF/学习参数比纯黑盒更适合拦截任务 |
| `docs/references/trajectory_prediction/bhise_2020_high_speed_interception_ekf.pdf` | high-speed target interception with EKF | 高速目标拦截可用 EKF 将视觉观测和运动模型融合 |

另外，Yang et al. 2023 的 tennis robot 论文开放全文可读，但 OUP PDF 对命令行下载
返回 403；报告中引用网页来源，并记录 PDF 下载失败。

## 候选算法

首轮实验只使用当前仿真中的无空气阻力抛物线模型，先解决“多帧比两帧是否更稳”的问题。

| 算法 | 在线性 | 说明 | 首轮结论预期 |
| --- | --- | --- | --- |
| Two-frame velocity | 在线 | 当前算法：最近两帧差分速度后预测落点 | 基线，预计漂移最大 |
| Sliding least squares, fixed gravity | 在线 | 最近 N 帧拟合 `x=x0+vx*t`、`z=z0+vz*t`、`y=y0+vy*t-0.5*g*t^2` | 应明显降低速度噪声 |
| Weighted sliding least squares | 在线 | 越新的帧权重越高，兼顾响应速度和稳态噪声 | 可能比普通 LS 更适合实时 |
| RANSAC least squares | 在线 | 对最近 N 帧做小样本拟合，剔除离群三角测量点 | 对 YOLO 偶发错误更稳 |
| Kalman filter, known gravity | 在线 | 状态 `[x,y,z,vx,vy,vz]`，重力作为控制项，观测为 3D 点 | 平滑但需要调过程噪声/观测噪声 |
| Kalman + sliding LS init | 在线 | 前几帧先 LS 初始化速度，再进入 Kalman | 解决早期速度初值不稳 |

后续可扩展但首轮不做：

- EKF/UKF + drag/spin：真实网球更重要，但当前仿真没有空气阻力和旋转，首轮无法公平评估。
- Particle filter：能处理非高斯和多峰，但在当前 3D 观测问题上计算复杂度偏高。
- RTS smoother：离线很强，但使用未来帧，不适合实时接球控制，只能作为上限参考。
- 神经网络/灰盒学习：需要真实或高保真数据；当前先建立基准数据和物理模型基线。

## 可复用数据设计

每次实验先生成或复用同一份观测数据：

- 缓存目录：`runs/trajectory_prediction/datasets/`
- 单次运行目录：`runs/trajectory_prediction/runs/<timestamp>/`
- 数据内容：合法发球参数、真实轨迹、每帧 noisy stereo 三角测量点、真实落点。
- 缓存键：`serve_count`、`fps`、`baseline_m`、`rms_px`、`noise_seed`、相机 FOV、图像尺寸。
- 默认配置：`serve_count=120`、`fps=30`、`baseline=0.2m`、`rms=0.1px`，再加 `0.028m` 和 `1px` 作为失败对照。

`runs/` 目录被 `.gitignore` 忽略，所以每次跑出来的数据会保留在本机，不污染仓库。
脚本会在 Markdown 报告中写入具体数据路径，方便复用和追溯。

## 首轮评测指标

| 指标 | 定义 |
| --- | --- |
| recognition_rate | 至少产生一次视觉落点预测的发球比例 |
| final_error_m | 最后一帧预测落点与真实落点的 x/z 距离 |
| median_error_m | 该发球所有预测帧的落点误差中位数 |
| p90_error_m | 该发球所有预测帧的落点误差 p90 |
| drift_from_first_m | 预测落点相对首次预测的最大 x/z 漂移 |
| max_step_drift_m | 相邻两次预测落点最大跳变 |
| first_prediction_time_s | 第一次可输出预测的时间 |

首轮目标不是证明真实场可用，而是筛掉明显不适合的算法，并找出需要进入前端实时链路的
最小候选集。

## 实施顺序

1. 下载并索引参考论文。
2. 新增 `scripts/run-trajectory-prediction-algorithm-sweep.ts`。
3. 生成可复用仿真数据缓存，不重复跑同一数据。
4. 在同一数据上比较 two-frame、LS、weighted LS、RANSAC LS、Kalman。
5. 输出 `docs/trajectory_prediction_algorithm_report_20260615.md`。
6. 根据结果选择一个算法进入前端实时预测实现。
