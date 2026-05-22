import { Radio } from 'lucide-react';
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import type { PlainVector } from '../../types';

interface FeedPose {
  position: PlainVector | null;
  forward: PlainVector | null;
}

interface FeedData {
  id?: string;
  fov?: number;
  label?: string;
  x?: number | null;
  y?: number | null;
  depth?: number | null;
  visible?: boolean;
  pose?: FeedPose;
}

interface CameraFeedProps {
  feed: FeedData | undefined;
  sharedScene: THREE.Scene | null;
}

function plainToVector(value: PlainVector | null | undefined): THREE.Vector3 {
  if (!value) return new THREE.Vector3();
  return new THREE.Vector3(value.x, value.y, value.z);
}

function formatImageCoord(value: number | undefined | null): string {
  if (typeof value !== 'number') return '--';
  return clamp(value, 0, 1).toFixed(2);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function CameraFeed({ feed, sharedScene }: CameraFeedProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const feedRef = useRef(feed);
  feedRef.current = feed;

  useEffect(() => {
    if (!sharedScene || !containerRef.current) return;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setClearColor('#dbe7d1');
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.domElement.style.display = 'block';
    containerRef.current.appendChild(renderer.domElement);

    const camera = new THREE.PerspectiveCamera(feed?.fov ?? 60, 16 / 9, 0.05, 80);
    camera.layers.enable(0);
    camera.layers.disable(1);

    let animId: number;

    const resize = () => {
      const container = containerRef.current;
      if (!container) return;
      const rect = container.getBoundingClientRect();
      const width = Math.round(rect.width);
      const height = Math.round(rect.height);
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };

    const ro = new ResizeObserver(resize);
    ro.observe(containerRef.current!);
    resize();

    const loop = () => {
      animId = requestAnimationFrame(loop);
      const currentFeed = feedRef.current;
      if (!currentFeed?.pose) return;

      const pos = plainToVector(currentFeed.pose.position);
      const forward = plainToVector(currentFeed.pose.forward);
      camera.fov = currentFeed.fov ?? 60;
      camera.position.copy(pos);
      camera.lookAt(pos.clone().add(forward));
      camera.updateProjectionMatrix();

      renderer.render(sharedScene, camera);
    };
    loop();

    return () => {
      cancelAnimationFrame(animId);
      ro.disconnect();
      if (containerRef.current && renderer.domElement.parentNode === containerRef.current) {
        containerRef.current.removeChild(renderer.domElement);
      }
      renderer.dispose();
      (renderer as any).forceContextLoss?.();
    };
  }, [sharedScene]);

  return (
    <div
      className="w-full min-w-0 overflow-hidden rounded-md border border-stone-200 bg-stone-950"
      style={{ maxWidth: 'calc(100vw - 3rem)' }}
    >
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-2 text-xs text-stone-100">
        <span className="inline-flex items-center gap-2 font-semibold">
          <Radio size={14} />
          {feed?.label ?? '相机'}
        </span>
        <span className="text-stone-300">{feed?.fov ?? 0}°</span>
      </div>
      <div ref={containerRef} className="aspect-video overflow-hidden bg-[#dbe7d1]" />
      <div className="grid grid-cols-3 gap-2 px-3 py-2 text-xs text-stone-300">
        <span>u {formatImageCoord(feed?.x)}</span>
        <span>v {formatImageCoord(feed?.y)}</span>
        <span>{feed?.visible ? `${feed.depth!.toFixed(1)}m` : '未追踪'}</span>
      </div>
    </div>
  );
}
