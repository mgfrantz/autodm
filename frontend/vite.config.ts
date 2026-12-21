import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

const port = loadEnv("development", "..", "PORT").PORT || "8000"

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.API_URL || `http://127.0.0.1:${port}`,
        changeOrigin: true,
      },
    },
  },
})
