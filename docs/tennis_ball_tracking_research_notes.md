# 网球检测、三维解算与轨迹预测研究笔记

更新时间：2026-05-28

## 结论摘要

当前项目已经有一个可工作的 baseline：

```text
双路视频 -> 图像校正/rectify -> YOLO 检测左右球心 -> 双目配对 -> 三角化 -> Kalman -> 简单抛体预测
```

但这里最关键的限制是：runtime 里三角化出来的 3D 点仍然在左相机的 rectified camera coordinate system 里，不是球场世界坐标系。也就是说，当前 `x/y/z` 不是“球场左右/前后/离地高度”，所以 `landing_z=0` 这类落点计算目前没有严格物理意义。

学界和工程系统通常会多做两件事：

- 检测层面：用连续帧 heatmap/point tracking 来找球心，而不是只用单帧检测框。
- 几何层面：把相机坐标转换到球场世界坐标，然后在世界坐标里做重力、落点、反弹和旋转估计。

因此比较稳的下一步不是先换复杂模型，而是先补齐球场世界坐标标定。

## 当前项目现状

### 运行时双目流程

相关代码：

- [`packages/tennisbotcv/src/tennisbotcv/stereo_pipeline.py`](../packages/tennisbotcv/src/tennisbotcv/stereo_pipeline.py)
- [`packages/tennisbotcv/src/tennisbotcv/stereo_geometry.py`](../packages/tennisbotcv/src/tennisbotcv/stereo_geometry.py)
- [`packages/tennisbotcv/src/tennisbotcv/stereo_fusion.py`](../packages/tennisbotcv/src/tennisbotcv/stereo_fusion.py)
- [`packages/tennisbotcv/src/tennisbotcv/state_estimator_3d.py`](../packages/tennisbotcv/src/tennisbotcv/state_estimator_3d.py)
- [`packages/tennisbotcv/src/tennisbotcv/predictor_3d.py`](../packages/tennisbotcv/src/tennisbotcv/predictor_3d.py)

当前 runtime 的主要步骤：

1. 用 `StereoCalibration.rectify_pair()` 对左右画面做校正。
2. 对校正后的左右画面分别运行 YOLO。
3. `StereoDetectionFuser` 用 y 方向极线误差、视差范围、检测置信度和上一帧位置做左右匹配。
4. `triangulate_rectified_point()` 用 `cv2.triangulatePoints()` 得到 3D 点。
5. `KalmanStateEstimator3D` 用常速度模型平滑位置和速度。
6. `ProjectilePredictor3D` 在预测阶段临时套用 `z -= 0.5*g*t^2`。

### 当前坐标系问题

OpenCV 文档说明：如果 `triangulatePoints()` 使用 `stereoRectify()` 生成的 projection matrix，那么返回点在第一个相机的 rectified coordinate system 里。

所以当前 runtime 中：

```text
point_3d = triangulate_rectified_point(P_left_rectified, P_right_rectified, ...)
```

得到的不是球场世界坐标。它更像：

```text
X_rectified_left_camera
```

而不是：

```text
X_court_world = [court_left_right, court_forward, height]
```

这会影响：

- `z` 不能当离地高度。
- `gravity_mps2=9.81` 的方向不一定沿当前 `-z`。
- `landing_z=0` 不等于落到地面。
- `landing_x/landing_y` 不是球场平面上的真实落点。

### 当前标定观察

当前可见标定文件：

```text
data/calibration/current_stereo_charuco_20260525_021047_16pairs.json
```

其中：

```text
image_size = 3840x2160
translation ~= [0.0275, -0.0015, 0.0080] m
stereo_error ~= 6.27 px
```

translation 向量长度约 2.9 cm。如果单位确实是米，这个 baseline 对远距离网球的深度误差会比较敏感。商业或论文系统常用更大 baseline、多相机和轨迹优化来降低误差。

## 现成模型评测结果

测试对象：

```text
session_20260527_172312_cam1
278 frames
199 positive labels
79 negative labels
```

输出位置：

```text
yolo/runs/external_model_eval/session_20260527_172312_cam1/
```

简表：

| Model | 类型 | IoU>=0.5 recall | 中心 <=20px recall | 无球帧误报 |
| --- | --- | ---: | ---: | ---: |
| RJTPP YOLOv8n | box | 68.8% | 69.3% | 79/79 |
| Maxwelli YOLOv8n | box | 68.8% | 69.3% | 79/79 |
| Folefac RT-DETR R101 | box | 19.6% | 31.2% | 79/79 |
| yastrebksv TrackNet | point | N/A | 27.1% | 3/79 |

备注：

- `RJTPP` 和 `Maxwelli` 权重哈希相同，结果完全一样。
- YOLO 能作为自动标注/候选生成器，但无球帧误报严重，需要轨迹约束或训练负样本。
- TrackNet 输出点，不输出框。它误报少，但在这批数据上漏检较多。出了预测时点通常比较准。

## 学界和工程系统怎么做

### 1. 2D 检测：从框检测走向球心 heatmap

#### TrackNet

论文：TrackNet: A Deep Learning Network for Tracking High-speed and Tiny Objects in Sports Applications

链接：https://arxiv.org/abs/1907.03698

核心思路：

- 输入单帧或连续多帧。
- 输出检测 heatmap。
- heatmap 最亮位置就是球心。
- 重点处理小球、高速、运动模糊、拖影、短暂不可见。

TrackNet 比 YOLO 更贴近“只要球心”的目标。YOLO 学的是框，球心是框中心的副产品；TrackNet 学的直接就是球心位置。

#### TrackNetV4

论文：TrackNetV4: Enhancing Fast Sports Object Tracking with Motion Attention Maps

链接：https://arxiv.org/abs/2409.14543

核心思路：

- 在 TrackNet 系列基础上加入 motion attention。
- 用帧差/运动提示强调小球运动区域。
- 解决纯视觉特征在遮挡、低可见度下不稳定的问题。

这和我们标注工具里的“运动差分 + HSV 找球”直觉是一致的，只是论文把运动信息变成可学习模块。

#### Tennis Robot 系统

论文：Ball tracking and trajectory prediction system for tennis robots

链接：https://academic.oup.com/jcde/article/10/3/1176/7197436

相关做法：

- 用 CNN/U-Net 类结构检测球。
- 输入多帧，输出 2D Gaussian 球位置图。
- 后续把球位置变成世界坐标，再做轨迹预测。

这说明对我们的目标而言，标球心或 heatmap 比框更自然。

### 2. 3D 解算：多相机、双目、或单目学习 lifting

#### 多相机网球广播系统

论文：Ball Tracking and Virtual Replays for Innovative Tennis Broadcasts

链接：https://www.nokia.com/bell-labs/publications-and-media/publications/ball-tracking-and-virtual-replays-for-innovative-tennis-broadcasts/

系统特点：

- 多个高速相机。
- 按相机对进行运动、强度、形状跟踪。
- 做 stereo matching 得到 3D 轨迹。
- 目标是实时广播和虚拟回放。

这类系统的经验是：小球 3D 很依赖相机布置、同步、baseline 和多视角冗余。

#### 无预先几何/时间校准的 3D 轨迹重建

论文：Ball 3D Trajectory Reconstruction Without Preliminary Temporal and Geometrical Camera Calibration

链接：https://openaccess.thecvf.com/content_cvpr_2017_workshops/w2/papers/Miyata_Ball_3D_Trajectory_CVPR_2017_paper.pdf

思路：

- 从 2D 图像中找球候选。
- 建立 2D 轨迹。
- 估计相机之间的时间和几何关系。
- 再恢复 3D 轨迹。

我们项目已经有显式双目标定，因此不需要走这条复杂路线，但它说明轨迹级优化很重要。

#### 单目 2D 到 3D lifting

论文：Where Is The Ball: 3D Ball Trajectory Estimation From 2D Monocular Tracking

链接：https://arxiv.org/abs/2506.05763

思路：

- 输入 2D tracking sequence。
- 用 LSTM 和 canonical 3D representation 估计 3D 轨迹。
- 用中间表示约束视角不变性和 reprojection consistency。

这适合只有单目视频的情况。我们已有双目，优先走几何三角化更直接。

### 3. 预测：从简单抛体到物理约束优化/Factor Graph

#### 多相机 + Factor Graph + Spin

论文：Multi-Camera Asynchronous Ball Localization and Trajectory Prediction with Factor Graphs and Human Poses

链接：https://arxiv.org/abs/2401.17185

思路：

- 多相机异步 3D 定位。
- Factor graph 同时估计位置、速度、旋转等隐藏状态。
- 用人体姿态估计早期 spin prior。
- 显式考虑 Magnus effect 和 bounce dynamics。

这是比 Kalman + 简单抛体高级很多的系统。我们现阶段不一定需要一步到这里，但可以借鉴两个点：

- 多帧联合优化比逐帧三角化稳定。
- 轨迹预测最好在世界坐标里加入物理模型。

## 和当前项目的主要差距

| 模块 | 当前项目 | 学界/成熟系统常见做法 | 风险 |
| --- | --- | --- | --- |
| 2D 检测 | YOLO 框，中心取 bbox center | 连续帧 heatmap/point detector、运动注意力 | 小球、模糊、无球帧误报 |
| 左右匹配 | 极线 y 差 + 视差 + 上帧距离 | 多假设、轨迹级约束、全局优化 | 错配会导致 3D 点飞掉 |
| 3D 解算 | rectified 双目三角化 | 双目/多目三角化 + 世界坐标外参 | 当前不是球场世界坐标 |
| 滤波 | 常速度 Kalman | 物理模型 EKF/UKF/factor graph | 重力没有进入状态转移 |
| 预测 | 简单抛体，默认 z 为高度 | 空气阻力、Magnus、反弹、地面约束 | 当前 `landing_z=0` 不可信 |
| 坐标系 | rectified left camera | court/world coordinate | 不能直接给机器人/落点使用 |

## 推荐的世界坐标定义

建议定义球场坐标系：

```text
X_world: 球场左右方向，向右为正
Y_world: 球场前后方向，从本方底线指向对方为正
Z_world: 竖直向上
地面: Z_world = 0
单位: meter
```

球心落地条件应是：

```text
Z_world = ball_radius
```

网球半径约：

```text
0.0335 m
```

而不是 `Z_world = 0`，因为 `Z=0` 是地面平面，球心接触地面时高于地面一个半径。

## 如何从当前相机坐标转世界坐标

### 方案 A：保留 rectified 三角化

当前 runtime 已经得到：

```text
X_rectified_left
```

需要补两个变换：

1. rectified left camera -> raw left camera
2. raw left camera -> court world

近似关系：

```python
X_left_raw = R_rect_left.T @ X_left_rectified
X_world = R_cw.T @ (X_left_raw - t_cw)
```

其中 `R_cw, t_cw` 是 `solvePnP` 求出的 world -> raw left camera 外参。

### 方案 B：改成 raw 点三角化

更干净：

1. 在原图检测左右球心。
2. 对点做 `cv2.undistortPoints()`。
3. 用 raw stereo 外参 `[I|0]` 和 `[R|t]` 三角化。
4. 得到 raw left camera 坐标。
5. 再转 world。

项目的离线脚本已经有类似 helper：

- [`scripts/eval/stereo_eval_geometry.py`](../scripts/eval/stereo_eval_geometry.py)

这条路线坐标含义更清楚，也更方便和 `solvePnP` 外参对接。

## 需要新增的标定数据

需要在 cam1 图像里点选球场已知点。至少 4 个共面点可以解平面 PnP，但建议 8 个以上：

- 单打/双打边线与底线角点
- 发球线与中线交点
- 发球线与边线交点
- 网中心或网柱点，如果可见

已知世界坐标来自网球场尺寸。示例：

```text
court_length = 23.77 m
singles_width = 8.23 m
doubles_width = 10.97 m
service_line_distance_from_net = 6.40 m
net_height_center = 0.914 m
net_height_posts = 1.07 m
```

保存文件可以设计为：

```text
data/calibration/court_world_cam1.json
```

建议内容：

```json
{
  "world_frame": {
    "x": "court right",
    "y": "toward opposite baseline",
    "z": "up",
    "unit": "meter"
  },
  "camera": "cam1",
  "image_size": [3840, 2160],
  "points": [
    {
      "name": "near_left_baseline_corner",
      "world": [-4.115, 0.0, 0.0],
      "image": [1234.5, 1888.2]
    }
  ],
  "rvec_world_to_cam": [0.0, 0.0, 0.0],
  "tvec_world_to_cam": [0.0, 0.0, 0.0],
  "reprojection_error_px": 0.0
}
```

OpenCV `solvePnP` 文档说明：它用 3D world/object 点和 2D image 点估计 pose，返回的 `rvec/tvec` 是 world -> camera 的变换。

参考：

- https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html
- https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html

## 推荐实现路线

### 第一步：球场世界坐标标定

新增：

```text
scripts/calibration/calibrate_court_world.py
scripts/calibration/review_court_points.py
packages/tennisbotcv/src/tennisbotcv/world_calib.py
```

功能：

- 读取 cam1 静态图。
- 点选球场关键点。
- 用 `cv2.solvePnPRansac()` 估计 `R_cw, t_cw`。
- 保存 world calibration JSON。
- 输出重投影误差。

### 第二步：runtime 输出 world 坐标

新增或修改：

```text
packages/tennisbotcv/src/tennisbotcv/stereo_pipeline.py
packages/tennisbotcv/src/tennisbotcv/stereo_types.py
```

目标：

```text
BallObservation3D:
  camera_x/y/z
  world_x/y/z
  coordinate_frame
```

或者直接新增：

```text
BallObservationWorld3D
BallStateWorld3D
PredictionWorld3D
```

### 第三步：Kalman 改成物理状态转移

当前状态：

```text
[x, y, z, vx, vy, vz]
```

建议在 world 坐标中使用固定重力加速度：

```text
x' = x + vx*dt
y' = y + vy*dt
z' = z + vz*dt - 0.5*g*dt^2
vx' = vx
vy' = vy
vz' = vz - g*dt
```

这样重力进入滤波预测，而不是只在 `ProjectilePredictor3D` 里临时扣一下。

### 第四步：落点预测

求解：

```text
z(t) = ball_radius
```

得到 `t_landing` 后：

```text
landing_x = x + vx*t
landing_y = y + vy*t
```

之后再判断：

- 是否在界内
- 是否过网
- 是否接近球场边线
- 是否需要加入反弹模型

### 第五步：检测模型升级

短期：

- 继续用 YOLO 作为候选生成器。
- 加负样本训练，压无球帧误报。
- 加左右一致性和轨迹连续性过滤。

中期：

- 添加 point/heatmap 标注模式。
- 训练 TrackNet-style detector。
- 目标输出球心和 visibility，而不是框。

建议标注格式可以是：

```text
frame_id,cx_norm,cy_norm,visibility
```

或者每张图一个点标签：

```text
0 cx cy visibility
```

其中 `visibility` 可定义：

```text
0 = 无球
1 = 可见
2 = 部分遮挡/出界但球心可估
```

## 短期优先级

我建议按这个顺序做：

1. 补球场世界坐标标定。
2. 把 runtime 的 3D 输出改成 world coordinate。
3. 在 world coordinate 中修正 Kalman 和 landing prediction。
4. 用现有 YOLO/标注数据跑端到端误差视频。
5. 再考虑 heatmap/TrackNet-style 训练。

如果只先训练更强检测器，但三维仍在相机坐标里，后面的落点和机器人控制还是会卡住。

## 端到端双目 Transformer 设想

可以训练一个端到端模型，输入两个相机的图像序列和网球坐标序列，输出当前 3D 位置、未来轨迹或落点。但这个问题最好分两层看：

```text
目标 A：端到端输出当前球心/3D 位置
目标 B：端到端输出未来轨迹/落点
```

理论上可以做：

```text
双相机图像序列 + 球坐标序列 -> Transformer -> 未来网球坐标序列
```

但从当前数据量、标注量和可解释性来看，不建议一开始做完全黑盒。更稳的是 hybrid transformer：保留几何骨架，让学习模块处理检测噪声、时间连续性和未来预测。

### 推荐总体架构

```text
cam1 image seq ┐
               ├─ Shared CNN/ViT encoder -> per-frame visual tokens ┐
cam2 image seq ┘                                                     │
                                                                     ├─ Stereo temporal transformer
2D ball coords seq cam1/cam2 ----------------------------------------┘
                                      │
                                      ├─ head 1: 当前/历史 3D ball position
                                      ├─ head 2: future trajectory points
                                      └─ head 3: visibility/confidence
```

输入可以设计为：

```text
T frames, for example T=8 or T=16

cam1_images: [T, 3, H, W]
cam2_images: [T, 3, H, W]

cam1_ball_2d: [T, 3]  # x, y, visible/confidence
cam2_ball_2d: [T, 3]

camera/calibration tokens:
K1, K2, R, t, optional world transform
```

输出：

```text
current_3d: [T, 3] or last-frame [3]
future_3d: [K, 3]   # future K frames
landing: [x, y, t]
visibility: [T] or [K]
```

### 更实际的第一版：ROI + 坐标序列

不建议第一版直接输入 4K 整图。原因：

- 球在 4K 图里仍然很小。
- Transformer token 大量浪费在背景上。
- 训练和推理算力都会很重。
- 数据量不足时，模型容易学背景捷径。

更实际的版本：

```text
1. 用 YOLO/TrackNet/HSV 先给候选球心
2. 从两个相机裁剪球附近 ROI
3. Transformer 输入 ROI 序列 + 2D 坐标序列 + 双目标定
4. 输出 3D 轨迹/未来落点
```

也就是：

```text
full image -> candidate/crop -> sequence model
```

推荐结构：

```text
For each t:
  cam1_roi_t -> small CNN -> visual embedding e1_t
  cam2_roi_t -> same CNN -> visual embedding e2_t

  coord token:
    [x1, y1, conf1, x2, y2, conf2, disparity, epipolar_error]

  stereo token:
    concat(e1_t, e2_t, coord_token)

Temporal Transformer over t=1..T

Heads:
  3D position head
  velocity head
  future trajectory head
  landing head
```

这个版本比“整图端到端 Transformer”更容易训练，也更容易 debug。

### 为什么要输入坐标序列

当前项目已经有球坐标标注，坐标是强信号。如果只输入图像，让模型自己学会：

```text
找球 -> 左右匹配 -> 三角化 -> 物理预测
```

需要的数据量会大很多，而且一旦失败很难判断错在什么环节。

加入 2D 坐标序列后，模型主要学习：

```text
视觉局部细节 + 双目几何误差 + 时间动力学 -> 3D/未来轨迹
```

这比纯黑盒更贴近当前项目的数据条件。

### 训练标签设计

理想训练标签：

```text
每帧 cam1 2D 球心
每帧 cam2 2D 球心
每帧 world 3D 球心
visibility
是否反弹
未来 K 帧 world 3D 球心
落点 x, y, t
```

如果暂时没有人工 world 3D，可以先用双目三角化生成 pseudo-label。但前提是先完成球场世界坐标标定，否则模型学到的是相机坐标，不知道地面在哪里。

### Loss 设计

总体：

```text
L = L_2d + L_3d + L_future + L_physics + L_visibility
```

可以包括：

```text
L_3d = SmoothL1(pred_3d, gt_3d)
L_future = SmoothL1(pred_future_xyz, gt_future_xyz)
L_landing = SmoothL1(pred_landing_xy, gt_landing_xy)
L_visibility = BCE(pred_visible, gt_visible)
```

物理约束：

```text
gravity_loss:
  second_derivative_z ~= -9.81

smoothness_loss:
  velocity changes smoothly

reprojection_loss:
  project(pred_3d) back to cam1/cam2, compare with labeled 2D point
```

`reprojection_loss` 很重要，因为它可以把 2D 标注用于约束 3D，即使 3D pseudo-label 有噪声。

### 数据量判断

粗略判断：

- ROI + 坐标 transformer：几千到几万帧可以开始试。
- 完全端到端整图 transformer：通常需要更多数据，几万帧也可能不稳。
- 要泛化到不同场地、光照、球速：需要更多视频和数据增强。

当前项目的数据规模更适合：

```text
YOLO/TrackNet 找球心
+
几何三角化
+
世界坐标 Kalman/物理预测
+
Temporal transformer 做轨迹修正/落点预测
```

### 分阶段路线

推荐分阶段：

```text
阶段 1：
  训练或改造 2D 球心检测器，输出 cam1/cam2 球心

阶段 2：
  补世界坐标标定
  2D -> stereo triangulation -> world 3D

阶段 3：
  训练 temporal transformer
  输入过去 8-16 帧的 2D/3D/置信度序列
  输出未来轨迹和落点

阶段 4：
  再把 ROI 图像 token 加进去
```

不要一开始就做纯端到端。纯端到端听起来很直接，但调试时很难知道错误来自检测、匹配、深度、坐标系还是物理预测。当前项目更适合“几何骨架 + 学习模块补强”。

## 参考资料

- TrackNet: A Deep Learning Network for Tracking High-speed and Tiny Objects in Sports Applications  
  https://arxiv.org/abs/1907.03698
- TrackNetV4: Enhancing Fast Sports Object Tracking with Motion Attention Maps  
  https://arxiv.org/abs/2409.14543
- Ball tracking and trajectory prediction system for tennis robots  
  https://academic.oup.com/jcde/article/10/3/1176/7197436
- Multi-Camera Asynchronous Ball Localization and Trajectory Prediction with Factor Graphs and Human Poses  
  https://arxiv.org/abs/2401.17185
- Where Is The Ball: 3D Ball Trajectory Estimation From 2D Monocular Tracking  
  https://arxiv.org/abs/2506.05763
- Ball 3D Trajectory Reconstruction Without Preliminary Temporal and Geometrical Camera Calibration  
  https://openaccess.thecvf.com/content_cvpr_2017_workshops/w2/papers/Miyata_Ball_3D_Trajectory_CVPR_2017_paper.pdf
- Ball Tracking and Virtual Replays for Innovative Tennis Broadcasts  
  https://www.nokia.com/bell-labs/publications-and-media/publications/ball-tracking-and-virtual-replays-for-innovative-tennis-broadcasts/
- OpenCV solvePnP documentation  
  https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html
- OpenCV Camera Calibration and 3D Reconstruction documentation  
  https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html
