import { defineConfig } from 'vite';

const usePolling = process.env.CHOKIDAR_USEPOLLING === '1';
const pollingInterval = Number(process.env.CHOKIDAR_INTERVAL ?? '250');

export default defineConfig({
  server: {
    host: '127.0.0.1',
    port: 5174,
    watch: {
      usePolling,
      interval: Number.isFinite(pollingInterval) ? pollingInterval : 250,
      ignored: ['**/dist/**', '**/node_modules/.vite/**', '**/node_modules/.vite-temp/**'],
    },
    proxy: {
      '/api': 'http://127.0.0.1:5175',
    },
  },
});
