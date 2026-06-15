# 轨迹预测算法可行性实验报告 - 2026-06-15

## 技术结论

本轮实验用同一批可缓存仿真观测数据比较了 two-frame、滑动窗口最小二乘、加权最小
二乘、RANSAC 最小二乘、Kalman 和 LS 初始化 Kalman。数据保存在
`/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/runs/20260615_104142`，同一配置的数据集会复用 `runs/trajectory_prediction/datasets/`
中的缓存文件，不会每次重新生成。

- **当前 two-frame 算法不适合作为真实接球预测核心。** 在 `20 cm / 0.1 px / 30 FPS` 场景下，two-frame 最终误差中位数为 `0.0466 m`，但漂移中位数达到 `4.2022 m`。
- **首选落地候选是固定重力多帧 LS / RANSAC LS。** 同一 `20 cm / 0.1 px / 30 FPS` 场景下，最佳最终误差为 Weighted sliding LS fixed gravity, window=9，中位数 `0.0057 m`；RANSAC/LS 的漂移约为分米到米级，明显低于 two-frame。
- **真实硬件更建议 50 cm baseline + <0.1 px 级标定/检测。** `50 cm / 0.1 px / 30 FPS` 下，最低漂移方案为 RANSAC LS fixed gravity, window=12，漂移中位数 `0.1425 m`。
- **2.8 cm / 1 px 即使换算法也不够稳。** 该失败对照下最低漂移算法为 Kalman known gravity, LS init，漂移中位数仍为 `1.2778 m`，说明硬件几何和检测精度必须先达标。
- **2.8 cm 如果达到 0.001 px RMS，仿真里可以救回最终落点，但漂移仍要看多帧算法。** `2.8 cm / 0.001 px / 30 FPS` 下，最佳最终误差为 Weighted sliding LS fixed gravity, window=9，中位数 `0.0004 m`；最低漂移为 RANSAC LS fixed gravity, window=12，中位数 `0.0257 m`。
- **30 FPS 可以测试可行性，但窗口要按时间设计。** 60 FPS 对比中，最佳最终误差为 Kalman known gravity, LS init，中位数 `0.0056 m`；高帧率如果还用固定 5/9 帧窗口，时间跨度会变短，漂移反而可能增加。

## 论文依据

| 来源 | 本地文件 | 对实验设计的影响 |
| --- | --- | --- |
| Yang et al. 2023, [Ball tracking and trajectory prediction system for tennis robots](https://academic.oup.com/jcde/article/10/3/1176/7197436) | OUP PDF 下载 403，使用开放网页全文 | tennis robot 场景下采用 stereo vision + 运动方程预测 bound position，作为本项目目标量级参考 |
| Fazio et al. 2018, [Tennis Ball Tracking: 3D Trajectory Estimation using Smartphone Videos](https://web.stanford.edu/class/ee367/Winter2018/fazio_fisher_fujinami_ee367_win18_report.pdf) | `docs/references/trajectory_prediction/fazio_2018_tennis_ball_tracking_stereo_smartphones.pdf` | 支持“短基线和标定误差会限制 3D 轨迹”的实验假设 |
| Tamaki and Saito 2013, [Reconstruction of 3D Trajectories for Performance Analysis in Table Tennis](https://openaccess.thecvf.com/content_cvpr_workshops_2013/W19/html/Tamaki_Reconstruction_of_3D_2013_CVPR_paper.html) | `docs/references/trajectory_prediction/tamaki_2013_table_tennis_3d_trajectory_reconstruction.pdf` | 支持用几何/轨迹约束对抗缺帧和测量失败 |
| Achterhold et al. 2023, [Black-Box vs. Gray-Box](https://proceedings.mlr.press/v211/achterhold23a.html) | `docs/references/trajectory_prediction/achterhold_2023_gray_box_table_tennis_prediction.pdf` | 支持优先测试物理先验 + EKF/学习参数，而不是纯黑盒 |
| Bhise et al. 2020, [Target State Estimation and Prediction for High Speed Interception](https://arxiv.org/abs/2010.02512) | `docs/references/trajectory_prediction/bhise_2020_high_speed_interception_ekf.pdf` | 支持高速拦截中使用 EKF 融合视觉观测和运动模型 |

## 数据集缓存

| 场景 | 缓存 | 是否复用 | 数据路径 |
| --- | --- | ---: | --- |
| 2.8 cm baseline / 1 px RMS / 30 FPS failure control | `short_baseline_noisy_30fps_ac6ae05480c9` | 是 | `/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/datasets/short_baseline_noisy_30fps_ac6ae05480c9.json` |
| 2.8 cm baseline / 0.001 px RMS / 30 FPS precision check | `short_baseline_precise_30fps_e9a6e54cf50d` | 是 | `/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/datasets/short_baseline_precise_30fps_e9a6e54cf50d.json` |
| 20 cm baseline / 0.1 px RMS / 30 FPS minimum candidate | `minimum_candidate_20cm_01px_30fps_1d0a1a36823f` | 是 | `/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/datasets/minimum_candidate_20cm_01px_30fps_1d0a1a36823f.json` |
| 50 cm baseline / 0.1 px RMS / 30 FPS recommended hardware check | `recommended_50cm_01px_30fps_c5458c348e05` | 是 | `/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/datasets/recommended_50cm_01px_30fps_c5458c348e05.json` |
| 20 cm baseline / 0.1 px RMS / 60 FPS comparison | `fps_compare_20cm_01px_60fps_364ea516992f` | 是 | `/home/cr/Codes/TennisBot/TennisWebSim/runs/trajectory_prediction/datasets/fps_compare_20cm_01px_60fps_364ea516992f.json` |

## 算法对比结果

### 2.8 cm baseline / 1 px RMS / 30 FPS failure control

| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weighted sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.3517 m | 3.7831 m | 20.0131 m | 22.793 m | 22.4301 m |
| Sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.4179 m | 3.8568 m | 20.2382 m | 23.1612 m | 21.5633 m |
| Weighted sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.4244 m | 3.9892 m | 20.5884 m | 22.793 m | 22.3013 m |
| RANSAC LS fixed gravity, span=0.40s | 58/120 | 0.167 s | 0.4275 m | 4.3745 m | 17.9494 m | 22.6035 m | 21.8151 m |
| RANSAC LS fixed gravity, window=12 | 60/120 | 0.167 s | 0.4891 m | 3.3798 m | 17.9574 m | 22.5797 m | 21.8151 m |
| Sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.5538 m | 4.0247 m | 20.1133 m | 22.9887 m | 21.3064 m |
| Sliding LS fixed gravity, window=5 | 65/120 | 0.1 s | 0.7099 m | 5.0857 m | 21.7968 m | 23.5219 m | 22.9734 m |
| Kalman known gravity | 65/120 | 0.1 s | 1.7066 m | 13.4977 m | 11.6339 m | 15.6214 m | 8.553 m |
| Two-frame velocity | 75/120 | 0.033 s | 1.9362 m | 17.1352 m | 21.5059 m | 24.1786 m | 23.3744 m |
| Kalman known gravity, LS init | 60/120 | 0.167 s | 4.466 m | 17.6894 m | 1.2778 m | 5.5157 m | 2.5117 m |

### 2.8 cm baseline / 0.001 px RMS / 30 FPS precision check

| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weighted sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.0004 m | 0.009 m | 0.0341 m | 0.0796 m | 0.0533 m |
| RANSAC LS fixed gravity, window=12 | 60/120 | 0.167 s | 0.0005 m | 0.0057 m | 0.0257 m | 0.052 m | 0.0278 m |
| Kalman known gravity, LS init | 60/120 | 0.167 s | 0.0005 m | 0.0028 m | 0.0714 m | 0.1335 m | 0.1337 m |
| Kalman known gravity | 65/120 | 0.1 s | 0.0005 m | 0.0104 m | 0.0622 m | 0.1714 m | 0.0999 m |
| RANSAC LS fixed gravity, span=0.40s | 58/120 | 0.167 s | 0.0005 m | 0.0083 m | 0.0258 m | 0.0535 m | 0.0273 m |
| Sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.0005 m | 0.0083 m | 0.0333 m | 0.0758 m | 0.039 m |
| Weighted sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.0005 m | 0.0107 m | 0.0341 m | 0.0796 m | 0.054 m |
| Sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.0006 m | 0.0082 m | 0.0307 m | 0.0757 m | 0.0398 m |
| Sliding LS fixed gravity, window=5 | 65/120 | 0.1 s | 0.0008 m | 0.019 m | 0.0716 m | 0.1328 m | 0.079 m |
| Two-frame velocity | 75/120 | 0.033 s | 0.0369 m | 0.1343 m | 0.3308 m | 1.5906 m | 1.5271 m |

### 20 cm baseline / 0.1 px RMS / 30 FPS minimum candidate

| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weighted sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.0057 m | 0.1257 m | 0.4726 m | 1.0805 m | 0.7459 m |
| RANSAC LS fixed gravity, window=12 | 61/120 | 0.167 s | 0.0066 m | 0.0577 m | 0.3764 m | 0.812 m | 0.7305 m |
| Kalman known gravity, LS init | 61/120 | 0.167 s | 0.0069 m | 0.043 m | 0.7587 m | 1.2592 m | 1.1219 m |
| Weighted sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.0072 m | 0.1539 m | 0.4726 m | 1.0805 m | 0.7614 m |
| RANSAC LS fixed gravity, span=0.40s | 58/120 | 0.167 s | 0.0072 m | 0.1838 m | 0.3756 m | 0.9376 m | 0.6377 m |
| Sliding LS fixed gravity, window=9 | 63/120 | 0.133 s | 0.0072 m | 0.1078 m | 0.4271 m | 0.9857 m | 0.5416 m |
| Sliding LS fixed gravity, span=0.30s | 62/120 | 0.133 s | 0.008 m | 0.113 m | 0.415 m | 0.9957 m | 0.5461 m |
| Kalman known gravity | 65/120 | 0.1 s | 0.0082 m | 0.1385 m | 0.702 m | 2.0627 m | 1.2558 m |
| Sliding LS fixed gravity, window=5 | 65/120 | 0.1 s | 0.0104 m | 0.2455 m | 0.9715 m | 1.8565 m | 1.1287 m |
| Two-frame velocity | 75/120 | 0.033 s | 0.0466 m | 1.0246 m | 4.2022 m | 6.7748 m | 7.8944 m |

### 50 cm baseline / 0.1 px RMS / 30 FPS recommended hardware check

| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RANSAC LS fixed gravity, window=12 | 61/120 | 0.167 s | 0.0022 m | 0.0301 m | 0.1425 m | 0.2972 m | 0.1563 m |
| Weighted sliding LS fixed gravity, window=9 | 64/120 | 0.133 s | 0.0023 m | 0.0472 m | 0.1804 m | 0.4357 m | 0.2907 m |
| Sliding LS fixed gravity, window=9 | 64/120 | 0.133 s | 0.0025 m | 0.0423 m | 0.1697 m | 0.4093 m | 0.2196 m |
| Kalman known gravity, LS init | 61/120 | 0.167 s | 0.0028 m | 0.0233 m | 0.4119 m | 0.7248 m | 0.7352 m |
| Sliding LS fixed gravity, span=0.30s | 61/120 | 0.133 s | 0.003 m | 0.0548 m | 0.1772 m | 0.4156 m | 0.2228 m |
| Kalman known gravity | 67/120 | 0.1 s | 0.003 m | 0.0806 m | 0.2891 m | 0.8032 m | 0.4836 m |
| Weighted sliding LS fixed gravity, span=0.30s | 61/120 | 0.133 s | 0.0033 m | 0.0645 m | 0.1922 m | 0.4357 m | 0.3026 m |
| RANSAC LS fixed gravity, span=0.40s | 57/120 | 0.167 s | 0.0034 m | 0.058 m | 0.1475 m | 0.2915 m | 0.1556 m |
| Sliding LS fixed gravity, window=5 | 67/120 | 0.1 s | 0.0036 m | 0.0926 m | 0.3727 m | 0.7328 m | 0.4337 m |
| Two-frame velocity | 73/120 | 0.033 s | 0.0375 m | 0.3042 m | 1.7163 m | 2.8916 m | 3.3114 m |

### 20 cm baseline / 0.1 px RMS / 60 FPS comparison

| 算法 | 可预测发球 | 首次预测中位时间 | 最终误差中位数 | 最终误差 p90 | 漂移中位数 | 漂移 p90 | 单步跳变 p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Kalman known gravity, LS init | 69/120 | 0.083 s | 0.0056 m | 0.1035 m | 1.0976 m | 2.0344 m | 1.3704 m |
| Kalman known gravity | 75/120 | 0.05 s | 0.0058 m | 0.0889 m | 1.5099 m | 4.2594 m | 2.8037 m |
| RANSAC LS fixed gravity, span=0.40s | 68/120 | 0.083 s | 0.0062 m | 0.1284 m | 0.8804 m | 1.9663 m | 1.3847 m |
| RANSAC LS fixed gravity, window=12 | 69/120 | 0.083 s | 0.0067 m | 0.1375 m | 1.1458 m | 2.2128 m | 1.3847 m |
| Sliding LS fixed gravity, span=0.30s | 70/120 | 0.067 s | 0.0067 m | 0.1007 m | 0.8638 m | 1.8255 m | 1.2473 m |
| Sliding LS fixed gravity, window=9 | 71/120 | 0.067 s | 0.0071 m | 0.099 m | 1.109 m | 2.1562 m | 1.2473 m |
| Weighted sliding LS fixed gravity, window=9 | 71/120 | 0.067 s | 0.0078 m | 0.2003 m | 1.1833 m | 2.3219 m | 1.699 m |
| Weighted sliding LS fixed gravity, span=0.30s | 70/120 | 0.067 s | 0.0079 m | 0.0792 m | 1.0019 m | 2.2829 m | 1.699 m |
| Sliding LS fixed gravity, window=5 | 75/120 | 0.05 s | 0.016 m | 0.2889 m | 2.2487 m | 4.4016 m | 2.5659 m |
| Two-frame velocity | 77/120 | 0.017 s | 0.0436 m | 1.6631 m | 11.6148 m | 18.2015 m | 20.8507 m |

## 方法说明

- `Two-frame velocity`：当前前端算法，只用最近两帧三角测量点差分估计速度。
- `Sliding LS fixed gravity`：最近 N 个三角测量点拟合固定重力抛物线。
- `Weighted sliding LS`：同 LS，但新帧权重更高，降低滞后。
- `RANSAC LS`：在滑动窗口内抽样拟合并剔除离群点，再做 LS。
- `Kalman known gravity`：6 维状态 `[x,y,z,vx,vy,vz]`，重力是已知控制项。
- `Kalman LS init`：前 5 个点用 LS 初始化速度，再进入 Kalman。

## 限制

这次仿真仍然是无空气阻力、无旋转、无真实 YOLO 漏检/误检的前端数据。它可以回答
“多帧算法能否抑制两帧差分的漂移”，还不能证明真实网球场已经可用。真实落地前还要
加入真实 YOLO 检测、双目时间同步误差、标定残差、空气阻力和旋转。
