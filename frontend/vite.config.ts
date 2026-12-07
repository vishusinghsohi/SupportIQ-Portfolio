import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'react'
          if (/\/node_modules\/(recharts|d3-[^/]+|victory-vendor|lodash|react-smooth)\//.test(id)) return 'charts'
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': process.env.SUPPORTIQ_VITE_API_TARGET ?? 'http://127.0.0.1:8000',
    },
  },
})
