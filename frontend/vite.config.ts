import { defineConfig } from 'vite';
export default defineConfig({
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' },
  },
  build: { outDir: 'dist' },
  // The recognizer finds its .wasm next to its own file, which pre-bundling and an iife worker break.
  optimizeDeps: { exclude: ['@sherpaw/kws'] },
  worker: { format: 'es' },
});
