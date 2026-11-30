import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') },
  },
  server: {
    // Local dev: `make dev` exposes the API on localhost:8000
    proxy: { '/api': 'http://localhost:8000' },
  },
  build: {
    sourcemap: false,
  },
})
