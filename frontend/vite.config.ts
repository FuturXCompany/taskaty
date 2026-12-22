import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The API process serves the compiled bundle from frontend/dist, so the build
// output directory is fixed and must not be changed without updating the server.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
      '/healthz': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
})
