import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

// Konfigurasi standar untuk dijalankan lokal (versi Figma Make bergantung pada .figma/make/site.json).
// Semua request /api diteruskan ke backend FastAPI di port 8000.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, './src') } },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: { '/api': { target: process.env.VITE_API_PROXY || 'http://127.0.0.1:8000', changeOrigin: true } },
  },
  preview: { host: '0.0.0.0', port: 5173 },
})
