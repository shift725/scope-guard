import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const django = {
  target: process.env.SCOPEGUARD_BACKEND_URL || 'http://127.0.0.1:8000',
  // Django compares the browser's Origin header with the original Host for CSRF.
  changeOrigin: false,
}

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api/': django,
      '/api-auth/': django,
      '/static/': django,
    },
  },
})
