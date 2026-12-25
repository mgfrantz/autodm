import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

const port = loadEnv("development", "..", "PORT").PORT || "8000"

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    allowedHosts: process.env.VITE_ALLOWED_HOSTS === 'true'
      ? true
      : process.env.VITE_ALLOWED_HOSTS?.split(','),
    proxy: {
      '/api': {
        target: process.env.API_URL || `http://127.0.0.1:${port}`,
        changeOrigin: true,
      },
    },
  },
})
