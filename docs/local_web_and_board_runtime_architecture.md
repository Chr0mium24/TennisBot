# 本机 Web 和板端运行架构

本文记录 TennisBotCV 在本机电脑和板端设备上的产品边界、启动方式和页面入口。结论是：本机项目可以统一成一个本机工作台，板端项目必须作为独立设备开机自启，并通过 Web 管理页面完成服务管理和页面跳转。

## 核心结论

1. 本机电脑侧项目应该统一到 `web/`，作为数据、标注、仿真和离线分析工作台。
2. 板端项目继续保持在 `board/`，作为包含后端、前端、部署脚本和硬件脚本的完整板端应用。
3. 本机电脑不应该默认运行板端真实相机项目，因为电脑上没有板端相机、硬件服务和现场 systemd 环境。
4. 板端不应该依赖连接电脑后手动输入命令启动。板子开机后应自动启动管理后台。
5. 板端根路径 `/` 应该是管理中心页面，负责状态总览、服务控制和功能入口跳转。
6. TUI 只适合作为开发者辅助入口，不应作为板端现场使用的主入口。

## 本机电脑侧

本机电脑负责开发、标注、复核、仿真和离线分析，不负责直接承载真实板端运行时。

建议本机 Web 统一为一个工作台项目：

```text
web/
  app/
    routes/
      yolo-annotator/
      calibration-review/
      trajectory-viewer/
      sim-tennisweb/
    shared/
    package.json
    tsconfig.json

  yolo-annotator/
  calibration-review/
  trajectory-viewer/
  tennisweb/
```

当前 `web/tennisweb/` 已是可运行的 TypeScript/Bun 仿真前端；其他本机工具仍以独立入口或说明目录存在。后续可以把 `web/` 升级为真正的统一工作台，把各工具纳入统一导航。

本机工作台应包含：

- YOLO 标注器：读取 `yolo/dataset/images`，写入 `yolo/dataset/labels` 和 `yolo/dataset/excluded_images.txt`。
- Charuco 标定帧对复核：用于人工接受或拒绝左右标定帧对。
- 轨迹/实验报告查看器：查看三角化、弹道拟合和评估结果。
- 仿真 TennisWeb：连接 ROS2/Gazebo，保留浏览器侧自动/手动发球和仿真流程。

本机工作台不应该默认包含：

- 板端真实相机采集服务。
- 板端硬件配置脚本入口。
- 板端 systemd 服务管理。
- 依赖 RK3576、IMX415、UVC 或现场设备路径的运行流程。

如需在电脑上调试板端页面，可以提供 mock/debug 模式，但它应该被明确标记为开发调试，不应成为普通本机入口。

## 板端侧

板端应该是一个独立 appliance，用户不需要 SSH 到板子上手动启动服务。

建议板端结构保持为：

```text
board/
  backend/
    app.py
    config.py
    models.py
    pipeline.py
    live_tracking.py
    services.py

  frontend/
    routes/
      overview/
      record/
      calibration/
      live/
      tennisweb/
      services/
    shared/
    package.json
    tsconfig.json

  static/
    index.html
    record.html
    calibration.html
    live.html
    tennisweb/

  scripts/
    package_board_web.sh
    board_web_svc.sh

  deploy/
    systemd/
      tennisbot-board.service

  hardware/
  docs/
```

板端开机后应由 systemd 自动启动主服务：

```text
tennisbot-board.service
```

该服务负责启动 FastAPI 管理后台，默认监听板端局域网地址。用户只需要在浏览器打开：

```text
http://<board-ip>/
```

## 板端页面入口

板端根路径 `/` 应该是管理中心，不只是一个静态首页。它负责把板端做成可独立操作的设备。

建议页面结构：

```text
/
  管理中心
  - 当前模式
  - 相机状态
  - tracking 状态
  - rosbridge 状态
  - 录制状态
  - 磁盘空间
  - 温度/负载
  - 网络地址
  - 功能菜单

/record
  录制
  - 左右相机预览
  - 开始/停止录制
  - 快照
  - 录制文件管理

/calibration
  标定
  - Charuco 预览
  - 稳定检测
  - 保存左右图
  - 标定结果检查

/live
  实时跟踪
  - 跟踪启停
  - 左右叠加帧
  - 轨迹 canvas
  - 当前检测/三角化/预测状态

/tennisweb
  真实接球 3D 页面
  - 真实相机或上传双目视频
  - 落点预测
  - 发布 ROS 目标
  - 显示小车和网球状态

/services
  服务管理
  - tracking 服务启停
  - camera/recorder 服务启停
  - rosbridge 状态
  - 日志查看
  - 重启板端主服务
```

## 服务管理边界

板端后端可以管理板端服务，但应避免让网页变成无限制 shell。

推荐方式：

- 后端提供白名单 API，例如 `/api/services/status`、`/api/services/start`、`/api/services/stop`、`/api/services/restart`。
- 每个可管理服务在后端有显式定义，包括 systemd unit 名称、显示名称、是否允许停止、是否允许重启。
- 服务命令只调用白名单内的 `systemctl` 操作，不接受前端传入任意命令。
- 日志读取限制在白名单服务，例如调用 `journalctl -u <unit>`，并限制行数。

示例服务：

```text
tennisbot-board.service       板端管理后台
tennisbot-tracking.service    实时跟踪服务
rosbridge.service             ROS bridge
camera-recorder.service       相机录制服务
```

如果某些功能仍在同一个 FastAPI 进程内运行，也可以先把它们抽象成后端内部 service controller。等边界稳定后，再拆成独立 systemd unit。

## 本机和板端的同步方式

本机仿真 TennisWeb 和板端真实 TennisWeb 不应该复制协议和坐标逻辑。两者应该共享：

```text
packages/
  tennis-contracts/   状态类型、坐标定义、ROS topic 约定
  tennis-ros/         rosbridge 发布订阅封装
  tennis-scene/       React/Three 网球场景、小车模型、球场、相机挂载、场景舞台
```

差异保留在各自适配层：

```text
本机仿真 TennisWeb
  - Gazebo/ROS 仿真状态输入
  - 浏览器侧发球模拟
  - 仿真目标发布

板端真实 TennisWeb
  - 板端 `/api/tracking/*`
  - 真实相机或上传双目视频
  - 真实落点预测和小车目标发布
```

这样能保证两边视觉、坐标和通信协议同步，同时不把仿真逻辑塞进板端，也不把真实硬件依赖塞进本机工作台。

## TUI 的定位

TUI 可以保留为开发者工具，但不作为产品主入口。

适合 TUI 的场景：

- 本机开发时快速启动 YOLO 标注器、仿真 TennisWeb 或测试命令。
- 开发者在 SSH 到板端后做维护诊断。
- 查看端口占用、服务状态、日志摘要。

不适合 TUI 的场景：

- 板端日常操作主入口。
- 现场用户启动板端服务。
- 替代板端管理页面。

因此，TUI 的优先级低于板端 Web 管理中心和 systemd 开机自启。

## 推荐迁移顺序

1. 确认 `board/` 和 `web/` 的职责边界，不再把板端真实运行时放进本机入口。
2. 在板端 `/` 管理中心补齐服务状态、菜单跳转和关键健康信息。
3. 增加 `board/deploy/systemd/tennisbot-board.service`，让板端开机自启管理后台。
4. 增加板端后端服务管理 API，先只支持白名单状态查询和安全重启。
5. 把 `web/` 升级为本机统一工作台，统一 YOLO、标定复核、轨迹报告和仿真 TennisWeb 的入口。
6. 持续把真实和仿真共用的类型、坐标、ROS topic 和 3D 场景收敛到 `packages/`。

## 最终形态

最终应该形成两个清晰入口：

```text
本机电脑：
  cd /home/cr/Codes/TennisBotCV/web/app
  bun run dev

板端设备：
  开机自动启动 tennisbot-board.service
  浏览器打开 http://<board-ip>/
```

一个是本机研发和数据工作台，一个是板端现场管理后台。两者共享协议和组件，但运行边界清楚，不互相拖着对方的硬件依赖。
