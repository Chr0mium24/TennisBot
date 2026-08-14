import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

function manualChunks(id: string) {
  if (!id.includes('/node_modules/')) return undefined;

  if (
    id.includes('/node_modules/react/') ||
    id.includes('/node_modules/react-dom/') ||
    id.includes('/node_modules/scheduler/')
  ) {
    return 'react';
  }

  if (id.includes('/node_modules/three/examples/jsm/') || id.includes('/node_modules/three/addons/')) {
    return 'three-addons';
  }

  if (id.includes('/node_modules/three/build/three.core.js')) {
    return 'three-core';
  }

  if (id.includes('/node_modules/three/build/three.module.js')) {
    return 'three-renderer';
  }

  if (id.includes('/node_modules/three/')) {
    return 'three';
  }

  if (
    id.includes('/node_modules/@react-three/') ||
    id.includes('/node_modules/@use-gesture/') ||
    id.includes('/node_modules/maath/') ||
    id.includes('/node_modules/zustand/') ||
    id.includes('/node_modules/suspend-react/') ||
    id.includes('/node_modules/use-sync-external-store/')
  ) {
    return 'r3f';
  }

  if (
    id.includes('/node_modules/roslib/') ||
    id.includes('/node_modules/@foxglove/') ||
    id.includes('/node_modules/eventemitter3/') ||
    id.includes('/node_modules/cbor-js/')
  ) {
    return 'ros';
  }

  if (id.includes('/node_modules/lucide-react/') || id.includes('/node_modules/lucide/')) {
    return 'icons';
  }

  return 'vendor';
}

export default defineConfig({
  base: '/static/tennisweb/',
  plugins: [react(), tailwindcss()],
  optimizeDeps: {
    exclude: ['@tennisbot/tennis-scene'],
    include: ['@tennisbot/tennis-ros', 'roslib'],
  },
  build: {
    outDir: '../../dist/board-embed',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        manualChunks,
      },
    },
  },
});
