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
- 默认 runtime 为 `fixture-yolo`，输出双路相机检测帧，字段与前端 `DetectionFrame` 契约一致。
- 前端新增 `useBackendYoloStream()`，在 `backend-yolo` 模式连接后端，推送 YOLO 配置，按开关启动/停止检测流。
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

- 真实 YOLO 模型加载与推理尚未接入。
- 本地双目视频逐帧读取、检测 JSONL 落盘、三角化闭环属于阶段 3。
