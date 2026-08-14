# 共享场景摄像头方案 Plan

## 分支名
`shared-scene-cameras`

---

## 背景与问题

### 当前方案的问题
目前 `CameraFeed` 使用独立的 R3F `<Canvas>`，内部重新构建了一套简化的 `FeedCourt`（球场、线条、球网、球）。

这导致：
- 网球场总共画了 **3 遍**（主场景 + 2个摄像头各1遍）
- 摄像头画面和主场景**不是同一个对象**，只是长得很像的"复制品"
- 之前出现 "网不动 + 跟踪崩" 的 bug，就是因为 `feed.pose` 同步链条断裂

### 目标
改为 "**1 个真实球场 + 多台摄像机**" 的架构，摄像头画面直接渲染**主场景的同一个 `THREE.Scene`**。

---

## 方案对比

| 方案 | 原理 | 风险 | 结论 |
|------|------|------|------|
| `primitive object={scene}`（R3F 共享） | 用 `<primitive object={sharedScene} />` 把主场景共享给第二个 R3F Canvas | R3F 的自动清理机制（dispose）会误伤共享对象 | ❌ 放弃 |
| `drei/View` | 单 Canvas，用 `View` 映射到不同 DOM rect | v10 兼容性不确定 | ❌ 放弃 |
| **手动 WebGLRenderer（Offscreen 渲染）** | R3F 管主场景，手动 `renderer.render(scene, camera)` 管预览 | 零生命周期冲突，和参考代码完全一致 | ✅ 采用 |

---

## 核心架构

```
App.jsx
├── TennisScene (R3F <Canvas>) ──→ 主视图
│     ├── TennisCourt + SimulationActors + OrbitControls
│     └── scene (THREE.Scene) ──→ 通过 ref/callback 暴露给父组件
│
└── ControlPanel
      └── CameraFeed #1 (手动 WebGLRenderer) ──→ 渲染同一个 sharedScene
      └── CameraFeed #2 (手动 WebGLRenderer) ──→ 渲染同一个 sharedScene
```

**关键**：`CameraFeed` 不再是 R3F 的 `<Canvas>`，而是一个普通 React 组件，内部用原生 `new THREE.WebGLRenderer()` 创建 canvas，每帧调用 `renderer.render(sharedScene, camera)`。

---

## 实施步骤

### 1. Git 操作
```bash
git checkout -b shared-scene-cameras
```

### 2. `TennisScene.jsx` — 暴露 `scene`
用 `useThree()` 获取 R3F 的 `scene` 实例，通过 callback 暴露给 `App.jsx`：
```jsx
useThree(({ scene }) => {
  onSceneReady(scene);
});
```

### 3. `App.jsx` — 持有 `sceneRef`
新增 `const [sharedScene, setSharedScene] = useState(null);`，传给：
- `TennisScene`：`onSceneReady={setSharedScene}`
- `ControlPanel`：`sharedScene={sharedScene}`

### 4. `ControlPanel.jsx` — 透传 `sharedScene`
在 `CameraFeed` 调用处传入 `sharedScene`：
```jsx
<CameraFeed feed={wideFeed} telemetry={telemetry} sharedScene={sharedScene} />
```

### 5. `CameraFeed.jsx` — 彻底重构（核心改动）

**移除**：
- `import { Canvas, useFrame } from '@react-three/fiber'`
- `CameraFeedScene` 子组件
- `FeedCourt`、`CourtStripe`、`courtSegments`
- 独立灯光（共享主场景灯光）

**改为**：
- 容器 `<div ref={containerRef} className="aspect-video overflow-hidden bg-[#dbe7d1]">`
- `useEffect` 创建 `THREE.WebGLRenderer({ antialias: true })`
- `ResizeObserver` 监听尺寸变化，计算 DPR（方案 B）
- `requestAnimationFrame` 驱动渲染循环
- 每帧同步相机：`position.copy(feed.pose.position)`，`lookAt(position + forward)`，`fov = feed.fov`
- `renderer.setClearColor('#dbe7d1')`
- unmount 时 `cancelAnimationFrame` + `renderer.dispose()` + 移除 canvas

**相机图层过滤**：
```js
camera.layers.enable(0);
camera.layers.disable(1);
```

**Resize 方案 B（DPR 感知）**：
```js
const dpr = Math.min(window.devicePixelRatio, 2);
renderer.setSize(rect.width, rect.height, false);
renderer.domElement.style.width = '100%';
renderer.domElement.style.height = '100%';
canvas.width = rect.width * dpr;
canvas.height = rect.height * dpr;
```

### 6. `SimulationActors.jsx` — 调试元素移入 Layer 1
给以下对象设置 `layers.set(1)`，使其不出现在摄像头画面：
- `estimateRef`（白色估算球）
- `predictedRef`（橙色预测环）
- `trajectoryRef`（黄色轨迹线）

主场景相机默认看 layer 0，不受影响。

### 7. 背景色统一
- 主场景：`#dbe7d1`（已有）
- `CameraFeed`：手动 renderer `setClearColor('#dbe7d1')`

---

## 验证清单

- [ ] 构建通过 `npm run build`
- [ ] 主视图正常（拖拽旋转、滚轮缩放、OrbitControls）
- [ ] 两个摄像头预览画面和主场景内容**完全一致**
- [ ] 小车移动时，摄像头画面里网**相对移动**
- [ ] 白色估算球、橙色预测环、黄色轨迹线**不出现在**摄像头画面
- [ ] 跟踪数据正常（u、v、visible、depth）
- [ ] 切换 Tab（摄像头/追踪/发射）不导致画面崩溃或内存泄漏

---

## 关键代码模式

### `TennisScene.jsx` — 暴露 scene
```jsx
import { useThree } from '@react-three/fiber';

export function TennisScene({ onSceneReady, ... }) {
  useThree(({ scene }) => {
    onSceneReady(scene);
  });
  // ... 原有内容不变
}
```

### `App.jsx` — 状态传递
```jsx
const [sharedScene, setSharedScene] = useState(null);

<TennisScene onSceneReady={setSharedScene} ... />
<ControlPanel sharedScene={sharedScene} ... />
```

### `CameraFeed.jsx` — 手动 renderer
```jsx
export function CameraFeed({ feed, telemetry, sharedScene }) {
  const containerRef = useRef(null);

  useEffect(() => {
    if (!sharedScene || !containerRef.current) return;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    const camera = new THREE.PerspectiveCamera(feed?.fov ?? 60, 16/9, 0.05, 80);
    // layers filter
    camera.layers.enable(0);
    camera.layers.disable(1);

    const container = containerRef.current;
    container.appendChild(renderer.domElement);

    let animId;
    const loop = () => {
      animId = requestAnimationFrame(loop);
      if (!feed?.pose) return;

      const pos = plainToVector(feed.pose.position);
      const fwd = plainToVector(feed.pose.forward);
      camera.position.copy(pos);
      camera.lookAt(pos.clone().add(fwd));
      camera.fov = feed.fov;
      camera.updateProjectionMatrix();

      renderer.render(sharedScene, camera);
    };
    loop();

    return () => {
      cancelAnimationFrame(animId);
      renderer.dispose();
      container.removeChild(renderer.domElement);
    };
  }, [sharedScene, feed]);

  return <div ref={containerRef} className="aspect-video overflow-hidden bg-[#dbe7d1]" />;
}
```

---

## 决策记录

| 决策 | 理由 |
|------|------|
| 手动 Offscreen 而非 `primitive` | 100% 规避 R3F 生命周期冲突 |
| 相机图层过滤（`layers`） | 不破坏现有调试元素，摄像头画面干净 |
| Resize 方案 B（DPR 感知） | 高 DPR 屏幕下画面清晰，和 R3F 行为一致 |
| 不显示调试元素 | 用户需求：摄像头画面只显示球场、网、球、小车 |
| 背景色 `#dbe7d1` | 和主场景一致 |

---

*文档版本: v1.0*  
*创建日期: 2026-05-15*
