import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const api = process.env.API_TARGET || 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: process.env.VITE_HOST || '127.0.0.1',
    proxy: {
      '/api': { target: api, changeOrigin: true },
      '/ws':  { target: api.replace('http', 'ws'), ws: true }
    }
  }
})