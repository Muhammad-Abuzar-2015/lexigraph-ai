import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// FastAPI serves dist/ at /static, so the running app needs neither Node nor a CDN.
export default defineConfig({
  base: '/static/',
  plugins: [react()],
  build: { outDir: 'dist', assetsInlineLimit: 0, chunkSizeWarningLimit: 700 },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
});
