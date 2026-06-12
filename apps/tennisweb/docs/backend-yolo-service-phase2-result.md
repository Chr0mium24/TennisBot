# 后端 YOLO Service 阶段 2 实施结果

日期：2026-06-12

## 范围

本次完成后端 YOLO service 骨架，并把 TennisWeb 的 `backend-yolo` 模式接到在线 WebSocket detection stream。

## 已完成

- 新增 `apps/vision-yolo-service` Python 服务，使用 `uv` 管理依赖。
- 提供 HTTP API：
  - `GET /health`
  - `GET /vision/status`
  - `POST /vision/config`
  - `POST /vision/source/video`
  - `POST /vision/source/camera`
  - `POST /vision/start`
  - `POST /vision/stop`
- 提供 WebSocket stream：
  - `ws://localhost:8765/vision/stream`
  - 兼容 `ws://localhost:8765/vision`
- 服务新增 `POST /vision/frame`，由前端上传当前仿真相机帧或真实视频帧，后端按帧广播检测结果。
- 前端新增 `useBackendYoloStream()`，在 `backend-yolo` 模式连接后端，推送 YOLO 配置，按开关启动/停止检测流。
- 前端新增 `useBackendYoloFrameUpload()`，在 `后端 YOLO + YOLO 推理开启` 时上传当前图像帧。
- 仿真模式下，`CameraPreviewRenderer` 会把广角/长焦预览相机画面渲染到离屏 640x360 target，再上传给后端。
- `CameraFeed` 支持显示后端检测框和中心点 overlay。
- 根目录新增脚本：
  - `bun run dev:yolo-service`
  - `bun run test:yolo-service`

## 运行方式

```bash
cd apps/vision-yolo-service
uv sync
uv run tennis-vision-yolo --host 0.0.0.0 --port 8765
```

另一个终端：

```bash
bun run dev:tennisweb
```

打开 TennisWeb 后，在 `视觉` tab 选择 `后端 YOLO`，开启 `YOLO 推理`。
仿真相机和真实视频模式都会向后端发送当前图像帧。

## 验证

```bash
cd apps/vision-yolo-service
uv run pytest

bun run typecheck:tennisweb
bun run build:tennisweb

curl -s http://127.0.0.1:8765/health
curl -s -X POST http://127.0.0.1:8765/vision/start
curl -s http://127.0.0.1:8765/vision/status
```

结果：通过。

备注：`bun run build:tennisweb` 仍输出现有 manual chunk 循环提示，但 Vite 构建成功生成产物。

## 暂未完成

- 默认未携带模型时只接收帧并返回空检测；真实 YOLO 需要 `uv sync --extra yolo` 和 `TENNIS_YOLO_MODEL=/path/to/best.pt`。
- detection JSONL 落盘、三角化闭环属于阶段 3。
